"""Verify model screening and inventory fallbacks independently of hardware."""

from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from bench_catalog import GIB, STARTER, catalog_matches, model_fit
from bench_hardware import read_hardware, windows_adapters
from bench_web import BenchServer


class CatalogTests(unittest.TestCase):
    """Exercise the guide's evidence limits and installed model matching."""

    def test_capacity_is_not_pooled_across_adapters(self) -> None:
        hardware = {"adapters": [{"dedicated_bytes": 4 * GIB, "shared_limit_bytes": 12 * GIB}] * 2,
                    "ram_available_bytes": 8 * GIB}
        self.assertEqual(model_fit(4 * GIB, hardware), ("Check placement with a run", 5 * GIB))
        hardware["ram_available_bytes"] = 2 * GIB
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Limited memory headroom")
        hardware["adapters"] = None
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Fit unverified")
        hardware["adapters"] = [{"dedicated_bytes": 5 * GIB}]
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "GPU capacity candidate")

    def test_catalog_accepts_existing_alias_by_digest(self) -> None:
        alias = {"name": "my-starter:latest", "digest": "sha256:a8b0c5157701" + "0" * 52}
        self.assertEqual(catalog_matches([alias]), {STARTER: alias["name"]})
        exact = {"name": STARTER, "digest": "changed"}
        self.assertEqual(catalog_matches([alias, exact]), {STARTER: STARTER})

    def test_non_windows_probes_are_unavailable(self) -> None:
        with patch("bench_hardware.platform.system", return_value="Linux"):
            snapshot = read_hardware()
        self.assertIsNone(snapshot["adapters"])
        self.assertIsNone(snapshot["ram_available_bytes"])

    def test_adapter_description_failure_rejects_incomplete_inventory(self) -> None:
        factory = Mock()
        factory.CreateDXGIFactory1.return_value = 0
        describe = Mock(side_effect=[0, -1])
        release = Mock()
        methods = {12: Mock(return_value=0), 10: describe, 2: release}
        with patch("bench_hardware.C.WinDLL", return_value=factory, create=True):
            with patch("bench_hardware._method", side_effect=lambda _, slot, *args: methods[slot]):
                with self.assertRaisesRegex(OSError, "adapter description unavailable"):
                    windows_adapters()
        self.assertEqual(describe.call_count, 2)
        self.assertEqual(release.call_count, 3)

    def test_catalog_download_verifies_the_selected_tag(self) -> None:
        tag = "gemma3:4b-it-q4_K_M"
        stream = [b'{"status":"success"}\n']
        with TemporaryDirectory() as directory, BenchServer(0, 0, Path(directory)) as server:
            server.ollama_port = server.server_port
            with patch("bench_web.ollama_request", return_value=nullcontext(stream)) as request:
                with patch("bench_web.installed_models", return_value=[{"name": tag}]):
                    self.assertTrue(server.start_pull(tag))
                    deadline = time.monotonic() + 2
                    while server.snapshot()["pull"]["status"] == "running":
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.01)
            body = {"model": tag, "stream": True}
            request.assert_called_once_with(server.server_port, "/api/pull", body)
            self.assertEqual(server.snapshot()["pull"], {"status": "complete", "model": tag})


if __name__ == "__main__":
    unittest.main()
