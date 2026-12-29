"""Exercise local connectors with synthetic requests and controlled interruptions."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from bench_presets import COMPATIBLE
from bench_runtime import BenchError
from bench_web import BenchServer
from llm_bench import benchmark, replay_result
from task_eval import Ollama, compatible_task, render


class LocalServer(BaseHTTPRequestHandler):
    """Simulate a server that drops a measured request after streaming some text."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"test","owned_by":"llamacpp"}]}')

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/chat":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"private runtime details")
            return
        self.server.bodies.append(body)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'data: {"choices":[{"delta":{"content":"Answer"}}]}\n\n')
        if len(self.server.bodies) != 3:
            self.wfile.write(b'data: [DONE]\n\n')


class ConnectorTests(unittest.TestCase):
    """Check reporting, recovery and tool simulation without running a model."""

    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalServer)
        self.server.bodies = []
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    @patch("llm_bench.read_hardware", return_value={})
    def test_disconnect_retry_and_replay(self, _hardware: object) -> None:
        # Exercise the real file locks in isolation from live dashboard benchmarks.
        with (TemporaryDirectory() as directory,
              patch.object(Path, "home", return_value=Path(directory))):
            root = Path(directory) / "speed"
            port = self.server.server_port
            first = benchmark("test", port, root, preset_id=COMPATIBLE)
            partial = json.loads((first / "result.json").read_bytes())
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["summary"]["completed"], 1)
            second = benchmark("test", port, root, preset_id=COMPATIBLE)
            report = replay_result(second / "result.json")
            self.assertIn("5 of 5 completed", report)
            self.assertIn("llama.cpp", report)
            self.assertNotIn("Ollama", report)
            self.assertEqual(report, (second / "summary.md").read_text(encoding="utf8"))
            with BenchServer(0, 0, root) as app:
                self.assertEqual(len(app.history()), 2)
            prompts = [body["messages"][0]["content"] for body in self.server.bodies[-6:]]
            self.assertEqual(len(set(prompts)), 6)

    def test_quality_only_report_omits_unmeasured_timings(self) -> None:
        report = render([{
            "model": {"name": "demo"}, "runtime": "Basalt", "run_id": "trial",
            "pack": {"name": "sample", "sha256": "123"}, "settings": {"think_policy": "off"},
            "results": [{"id": "simple", "group": "format", "score": 1,
                         "checks": [], "status": "ok"}],
        }])
        self.assertIn("Basalt", report)
        self.assertIn("| simple | format | 100 |", report)
        self.assertNotIn("TTFT", report)
        self.assertNotIn("VRAM", report)

    def test_report_matches_dashboard_at_half_points(self) -> None:
        """The dashboard displays 12.5 percent as 13 on its 100-point scale."""
        report = render([{
            "model": {"name": "starter"}, "runtime": "Basalt", "run_id": "trial",
            "pack": {"name": "sample", "sha256": "123"}, "settings": {"think_policy": "off"},
            "results": [{"id": "simple", "group": "format", "score": 0.125,
                         "checks": [], "status": "ok"}],
        }])
        self.assertIn("| starter | 13 | 13 | 0 |", report)
        self.assertIn("| simple | format | 13 |", report)

    def test_quality_hides_server_error_body(self) -> None:
        client = Ollama(f"http://127.0.0.1:{self.server.server_port}", 2)
        with self.assertRaises(BenchError) as caught:
            list(client.stream("/api/chat", {}))
        self.assertNotIn("private", str(caught.exception))

    def test_quality_uses_canned_tools_and_matching_ids(self) -> None:
        tool = {"id": "call-7", "function": {"name": "find", "arguments": "{}"}}
        task = {"prompt": "Find it", "options": {"num_predict": 64},
                "tools": [{"function": {"name": "find"}}], "mock": {"find": {"found": True}}}
        replies = []
        for reason, message in [("tool_calls", {"tool_calls": [tool]}),
                                ("stop", {"content": "Found"})]:
            choice = {"message": message, "finish_reason": reason}
            replies.append([json.dumps({"choices": [choice]}).encode()])
        with patch("bench_compatible.request", side_effect=replies) as request:
            output = compatible_task(1234, "LM Studio", "test", task)
        self.assertEqual(output["text"], "Found")
        sent = request.call_args.args[2]["messages"][-1]
        self.assertEqual(sent["tool_call_id"], "call-7")
        self.assertEqual(json.loads(sent["content"]), {"found": True})
