"""Verify model screening and inventory fallbacks independently of hardware."""

from contextlib import nullcontext
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from bench_catalog import (
    GIB, STARTER, catalog_matches, coding_references, model_fit, model_guide,
)
from bench_hardware import read_hardware, windows_adapters
from bench_web import BenchServer, guide_scores, ollama_installation_found, reopen_from_console


class CatalogTests(unittest.TestCase):
    def test_large_models_use_separate_memory_budgets(self) -> None:
        """Allow high-memory options without assuming GPU or long-context fit."""
        with patch("bench_catalog.read_hardware", return_value={}):
            rows = model_guide()["models"]
        models = {r["tag"]: r for r in rows}
        self.assertEqual(models["muse-glimmer-1.5:30b-q4_K"]["listed_context_k"], 1024)
        q4 = models["nemotron-3-super:120b-a12b-q4_K_M"]["download_bytes"]
        q8 = models["nemotron-3-super:120b-a12b-q8_0"]["download_bytes"]
        mac = dict(memory_kind="unified", ram_total_bytes=128 * GIB)
        self.assertEqual(model_fit(q4, mac)[0], "May run slowly")
        self.assertEqual(model_fit(q8, mac)[0], "Probably too large")
        mac["ram_total_bytes"] = 256 * GIB
        self.assertEqual(model_fit(q8, mac)[0], "Good starting point")
        pc = dict(ram_total_bytes=128 * GIB, adapters=[dict(dedicated_bytes=16 * GIB)])
        self.assertEqual(model_fit(q4, pc)[0], "May run slowly")
        self.assertEqual(model_fit(q8, pc)[0], "Probably too large")

    def test_external_memory_is_separate_and_never_pools_gpus(self) -> None:
        gpu = {"adapters": [{"dedicated_bytes": 24 * GIB}] * 2}
        mac = {"memory_kind": "unified", "ram_total_bytes": 48 * GIB}
        for hardware, expected in [(gpu, [False, False, True, True]),
                                   (mac, [False, False, True, True]), ({}, [None] * 4)]:
            rows = coding_references(hardware)["variants"]
            self.assertEqual([row["fits"] for row in rows], expected)
        self.assertEqual(coding_references(mac)["budget"], 36 * GIB)
        self.assertEqual(coding_references(gpu)["budget"], 24 * GIB)

    def test_guide_requires_complete_matching_attempts(self) -> None:
        task = dict(group="programs", id="count", rep=1, status="ok", score=1, text="private")
        first = dict(digest="a" * 64, tasks=[task])
        second = dict(digest="b" * 64, tasks=[dict(task, score=0.5)])
        state = dict(status="complete", runtime="Ollama", report="/report", profile="programs",
                     pack={"tasks": 1}, reps=1, results=[first, second], think="off")
        grades = guide_scores(state)
        self.assertNotIn("private", str(grades))
        self.assertEqual(grades["scores"][first["digest"]]["programs"], [1, 1])
        self.assertEqual(grades["scores"][second["digest"]]["programs"], [0, 1])
        for change in (dict(status="stopped"), dict(runtime="other"), dict(reps=2),
                       dict(results=[first, first]), dict(results=[dict(first, digest="a")])):
            self.assertEqual(guide_scores({**state, **change}), {})
        for change in (dict(output_limit=True), dict(id="other"), dict(status="error"),
                       dict(rep=2), dict(score=None)):
            second["tasks"] = [dict(task, **change)]
            self.assertEqual(guide_scores(state), {})

    """Exercise the guide's evidence limits and installed model matching."""

    def test_speed_and_quality_share_one_job_slot(self) -> None:
        with TemporaryDirectory() as folder, patch("bench_web.Thread"):
            with BenchServer(0, 11434, Path(folder) / "speed") as dashboard:
                self.assertTrue(dashboard.start_eval(["model"], "quick", 1, "off"))
                self.assertFalse(dashboard.start("model"))
                self.assertIsNone(dashboard.compatible_test("model", 8000))
                dashboard.eval_state = {"status": "complete"}
                self.assertTrue(dashboard.start("model"))
                self.assertFalse(dashboard.start_eval(["model"], "quick", 1, "off"))

    def test_console_reopen_issues_a_fresh_link_for_each_request(self) -> None:
        dashboard = Mock()
        dashboard.browser_entry.side_effect = ["file:///first.html", "file:///second.html"]
        with patch("builtins.input", side_effect=["", "", EOFError]), patch("bench_web.webbrowser.open") as open_tab:
            reopen_from_console(dashboard, "http://127.0.0.1:8765")
        self.assertEqual(dashboard.browser_entry.call_count, 2)
        self.assertEqual([args[0][0] for args in open_tab.call_args_list],
                         ["file:///first.html", "file:///second.html"])

    def test_ollama_detection_uses_windows_install_location_without_path(self) -> None:
        with TemporaryDirectory() as directory, patch("bench_web.shutil.which", return_value=None):
            with patch("bench_web.sys.platform", "win32"), patch.dict(
                "bench_web.os.environ", {"LOCALAPPDATA": directory, "ProgramFiles": ""},
            ):
                self.assertFalse(ollama_installation_found())
                program = Path(directory) / "Programs" / "Ollama" / "ollama.exe"
                program.parent.mkdir(parents=True)
                program.touch()
                self.assertTrue(ollama_installation_found())

    def test_ollama_detection_uses_mac_app_bundle(self) -> None:
        with TemporaryDirectory() as directory, patch("bench_web.shutil.which", return_value=None):
            home = Path(directory)
            with patch("bench_web.sys.platform", "darwin"), patch(
                "bench_web.Path.home", return_value=home,
            ):
                app = home / "Applications" / "Ollama.app" / "Contents" / "Info.plist"
                app.parent.mkdir(parents=True)
                app.touch()
                self.assertTrue(ollama_installation_found())

    def test_capacity_is_not_pooled_across_adapters(self) -> None:
        hardware = {"adapters": [{"dedicated_bytes": 4 * GIB, "shared_limit_bytes": 12 * GIB}] * 2,
                    "ram_available_bytes": 8 * GIB}
        self.assertEqual(model_fit(4 * GIB, hardware), ("May run slowly", 5 * GIB))
        hardware["ram_available_bytes"] = 2 * GIB
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Probably too large")
        hardware["adapters"] = None
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Fit unknown")
        hardware["adapters"] = [{"dedicated_bytes": 5 * GIB}]
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Good starting point")

    def test_cpu_only_uses_available_system_memory(self) -> None:
        hardware = {"memory_kind": "system", "adapters": [], "ram_available_bytes": 5 * GIB}
        self.assertEqual(model_fit(4 * GIB, hardware), ("May run slowly", 5 * GIB))
        self.assertEqual(model_fit(5 * GIB, hardware)[0], "Probably too large")

    def test_live_ram_pressure_does_not_change_installed_model_fit(self) -> None:
        hardware = {"adapters": [{"dedicated_bytes": 16 * GIB}],
                    "ram_total_bytes": 64 * GIB, "ram_available_bytes": 14 * GIB}
        with patch("bench_catalog.read_hardware", return_value=hardware):
            guide = model_guide()
        qwen = next(row for row in guide["models"] if row["tag"] == "qwen4:35b-a3b-q4_K_M")
        self.assertEqual(qwen["fit"], "May run slowly")
        self.assertIn("available right now is below", qwen["fit_reason"])
        hardware["ram_available_bytes"] = 56 * GIB
        self.assertEqual(model_fit(qwen["download_bytes"], hardware)[0], qwen["fit"])

    def test_apple_silicon_uses_one_memory_pool_and_leaves_headroom(self) -> None:
        hardware = {"memory_kind": "unified", "ram_total_bytes": 8 * GIB, "adapters": []}
        self.assertEqual(model_fit(4 * GIB, hardware), ("Good starting point", 5 * GIB))
        self.assertEqual(model_fit(6 * GIB, hardware)[0], "May run slowly")
        self.assertEqual(model_fit(8 * GIB, hardware)[0], "Probably too large")
        with patch("bench_catalog.read_hardware", return_value=hardware):
            guide = model_guide()
        self.assertEqual(guide["context"], 2048)
        starter = next(row for row in guide["models"] if row["tag"] == STARTER)
        self.assertEqual(starter["budget_bytes"], 6 * GIB)
        self.assertIn("unified memory pool", starter["fit_reason"])
        self.assertEqual(model_fit(GIB, {"memory_kind": "unified"})[0], "Fit unknown")

    def test_reserved_ram_is_not_a_hard_limit(self) -> None:
        hardware = {"ram_total_bytes": 8 * GIB, "adapters": []}
        self.assertEqual(model_fit(4 * GIB, hardware)[0], "Fit unknown")
        self.assertEqual(model_fit(8 * GIB, hardware)[0], "Probably too large")

    def test_catalog_sources_and_aliases(self) -> None:
        with patch("bench_catalog.read_hardware", return_value={}):
            rows = model_guide()["models"]
        self.assertIn("deepseek-r1:8b", {row["tag"] for row in rows})
        for row in rows:
            with self.subTest(tag=row["tag"]):
                self.assertEqual(row["source"], f"https://ollama.com/library/{row['tag']}")
                self.assertTrue(row["publisher_card"].startswith("https://huggingface.co/"))
                self.assertRegex(row["checked_digest"], r"^[0-9a-f]{12}$")
                alias = {"name": "local", "digest": row["checked_digest"] + "0" * 52}
                self.assertEqual(catalog_matches([alias]), {row["tag"]: "local"})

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

    def test_apple_silicon_inventory_includes_cpu_gpu_and_installed_memory(self) -> None:
        outputs = [str(16 * GIB), "Apple M2", "1",
                   '{"SPDisplaysDataType":[{"sppci_model":"Apple M2"}]}']
        results = [Mock(stdout=output) for output in outputs]
        with patch("bench_hardware.platform.system", return_value="Darwin"), patch(
            "bench_hardware.platform.machine", return_value="x86_64"
        ), patch("bench_hardware.subprocess.run", side_effect=results) as run:
            snapshot = read_hardware()
        self.assertEqual(snapshot, {
            "system": "Darwin", "architecture": "arm64", "cpu": "Apple M2",
            "graphics": "Apple M2", "memory_kind": "unified", "ram_total_bytes": 16 * GIB,
            "ram_available_bytes": None, "adapters": None,
        })
        self.assertEqual(run.call_count, 4)
        self.assertTrue(all(call.kwargs["timeout"] <= 3 for call in run.call_args_list))

    def test_failed_mac_probes_keep_unknown_facts(self) -> None:
        outcomes = [subprocess.TimeoutExpired("sysctl", 1), Mock(stdout="Apple M4"),
                    Mock(stdout='{"SPDisplaysDataType": "unexpected"}')]
        with patch("bench_hardware.platform.system", return_value="Darwin"), patch(
            "bench_hardware.platform.machine", return_value="arm64"
        ), patch("bench_hardware.subprocess.run", side_effect=outcomes):
            snapshot = read_hardware()
        self.assertEqual(snapshot["memory_kind"], "unified")
        self.assertEqual(snapshot["cpu"], "Apple M4")
        self.assertIsNone(snapshot["graphics"])
        self.assertIsNone(snapshot["ram_total_bytes"])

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
            with patch("bench_web.metadata", return_value={"version": "0.35.0"}), patch(
                "bench_web.ollama_request", return_value=nullcontext(stream)
            ) as request:
                with patch("bench_web.installed_models", return_value=[{"name": tag}]):
                    self.assertTrue(server.start_pull(tag))
                    deadline = time.monotonic() + 2
                    while server.snapshot()["pull"]["status"] == "running":
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.01)
            body = {"model": tag, "stream": True}
            request.assert_called_once_with(server.server_port, "/api/pull", body)
            self.assertEqual(server.snapshot()["pull"], {"status": "complete", "model": tag})

    def test_qwen4_download_requires_model_specific_ollama_version(self) -> None:
        tag = "qwen4:35b-a3b-q4_K_M"
        with TemporaryDirectory() as directory, BenchServer(0, 0, Path(directory)) as server:
            server.ollama_port = server.server_port
            with patch("bench_web.metadata", return_value={"version": "0.40.20"}), patch(
                "bench_web.ollama_request"
            ) as request:
                server.download(tag)
                request.assert_not_called()
                pull = server.snapshot()["pull"]
                self.assertEqual(pull["minimum_ollama_version"], "0.40.21")
                self.assertNotIn("update_required", pull)
            stream = [b'{"status":"success"}\n']
            with patch("bench_web.metadata", return_value={"version": "0.40.21"}), patch(
                "bench_web.ollama_request", return_value=nullcontext(stream)
            ) as request, patch("bench_web.installed_models", return_value=[{"name": tag}]):
                server.download(tag)
                request.assert_called_once()
                self.assertEqual(server.snapshot()["pull"]["status"], "complete")

    def test_catalog_download_blocks_outdated_or_unverified_ollama(self) -> None:
        tag = "gemma3:4b-it-q4_K_M"
        with TemporaryDirectory() as directory, BenchServer(0, 0, Path(directory)) as server:
            for version in ("0.32.5", "0.35.0-rc1", None):
                with self.subTest(version=version), patch(
                    "bench_web.metadata", return_value={"version": version}
                ), patch("bench_web.ollama_request") as request:
                    server.ollama_port = server.server_port
                    server.download(tag)
                    request.assert_not_called()
                    pull = server.snapshot()["pull"]
                    self.assertEqual(pull["status"], "failed")
                    self.assertTrue(pull["update_required"])


if __name__ == "__main__":
    unittest.main()
