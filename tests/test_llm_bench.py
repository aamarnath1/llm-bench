"""Exercise streamed measurements and report replay without a GPU or Ollama."""

from base64 import b64decode
import gzip
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from contextlib import ExitStack, nullcontext
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit
from urllib.request import url2pathname
import unittest
from unittest.mock import patch

import bench_compatible
import bench_lm_studio
from bench_runtime import BenchError
from bench_lm_studio import run_trial as run_lm_studio_trial
from bench_report import memory_reading, prompt_cache_evidence, summarize, trial_metrics
from bench_presets import ANSWER, COLD, DEEP, LM_STUDIO, PRESETS, SHORT, VISION, thinking_request
from bench_web import BenchHandler, BenchServer, mark_unsupported
from llm_bench import benchmark, local_job, run_trial


class ReportTests(unittest.TestCase):
    """Check that missing data and short outputs cannot inflate rates."""

    def test_compatible_thinking_and_length(self) -> None:
        for owner in ("llamacpp", "basalt", "custom"):
            inventory = {"data": [{"id": "test", "owned_by": owner}]}
            stream = [b'data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":"length"}]}',
                      b'data: [DONE]']
            replies = [[json.dumps(inventory).encode()], stream]
            with patch("bench_compatible.request", side_effect=replies) as request:
                result = bench_compatible.quick_text(8080, "test")
            self.assertTrue(result["limited"])
            body = request.call_args.args[2]
            if owner == "llamacpp":
                self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
            else:
                self.assertNotIn("chat_template_kwargs", body)

    def test_reasoning_is_not_an_answer(self) -> None:
        replies = [[b'{"data":[{"id":"test"}]}'],
                   [b'data: {"choices":[{"delta":{"reasoning":"Hi"},"finish_reason":"length"}]}']]
        with patch("bench_compatible.request", side_effect=replies):
            with self.assertRaisesRegex(BenchError, "token limit"):
                bench_compatible.quick_text(8080, "test")

    def test_lm_reasoning_preference_reaches_stream(self) -> None:
        frame = b'data: {"type":"chat.end","result":{"model_instance_id":"test"}}\n\n'
        for supported in (True, False):
            model = {"name": "test", "can_disable_reasoning": supported}
            streams = [nullcontext(BytesIO(frame)) for _ in range(6)]
            with (
                TemporaryDirectory() as folder,
                patch.object(Path, "home", return_value=Path(folder)),
                patch("llm_bench.read_hardware", return_value={}),
                patch("bench_lm_studio.models", return_value={"test": model}),
                patch("bench_lm_studio.request", side_effect=streams) as request,
            ):
                result = benchmark("test", 1234, Path(folder), preset_id=LM_STUDIO)
                self.assertEqual(request.call_count, 6)
                for call in request.call_args_list:
                    self.assertEqual(call.args[1].get("reasoning"), "off" if supported else None)
                report = (result / "summary.md").read_text(encoding="utf8")
                self.assertIn("off requested" if supported else "model default", report)

    def test_lm_reasoning_capabilities(self) -> None:
        for options in (["off", "on"], ["on"], None):
            entry = {"type": "llm", "format": "gguf", "key": "test"}
            if options:
                entry["capabilities"] = {"reasoning": {"allowed_options": options}}
            inventory = BytesIO(json.dumps({"models": [entry]}).encode())
            with patch("bench_lm_studio.request", return_value=nullcontext(inventory)):
                model = bench_lm_studio.models()["test"]
            self.assertEqual(model["can_disable_reasoning"], options == ["off", "on"])

    def test_memory_reading_uses_measured_residency_only(self) -> None:
        gib = 1024 ** 3
        trial = {"phase": "measure", "status": "complete",
                 "residency": {"size": 6 * gib, "size_vram": 4 * gib, "context_length": 2048}}
        run = {"model": {"package_bytes": 4 * gib}, "preset": {"id": SHORT},
               "trials": [dict(trial, phase="warmup", residency={}), trial]}
        reading = memory_reading(run)
        self.assertIn("6.00 GiB", reading)
        self.assertIn("4.00 GiB", reading)
        self.assertIn("2.00 GiB", reading)
        self.assertIn("5.00 GiB", reading)
        trial["residency"]["context_length"] = 4096
        self.assertNotIn("5.00 GiB", memory_reading(run))
        trial["residency"]["size_vram"] = 7 * gib
        self.assertIsNone(memory_reading(run))
        trial["residency"] = {}
        self.assertIsNone(memory_reading(run))

    def test_three_model_quality_limit(self) -> None:
        """Allow three distinct models without starting a real benchmark."""
        with patch.object(BenchHandler, "respond_json") as reply, patch.object(
                BenchServer, "start_eval", return_value=True) as start:
            handler = object.__new__(BenchHandler)
            handler.server = object.__new__(BenchServer)
            for names in (["a", "b", "a"], ["a", "b", "c", "d"]):
                handler.start_eval_request({"models": names})
                self.assertEqual(reply.call_args.args[0], 400)
            start.assert_not_called()
            handler.start_eval_request({"models": ["a", "b", "c"]})
            self.assertEqual(reply.call_args.args[0], 202)
            start.assert_called_once()

    def test_unsupported_requires_three_pieces_of_evidence(self) -> None:
        """Keep ordinary failures, unknown capabilities and wrong answers distinct."""
        task = dict(group="agents", id="lookup", tools=["lookup"])
        error = dict(group="agents", id="lookup", status="error",
                     error="Ollama /api/chat returned HTTP 400")
        for caps in (None, [], ["completion", "tools"], ["completion"]):
            rows = [dict(error), dict(error, id="math"), dict(error, status="ok"),
                    dict(error, error="Timeout")]
            mark_unsupported({"tasks": rows}, {"capabilities": caps}, {"tasks": [task]})
            self.assertEqual(["unsupported" in r for r in rows],
                             [caps == ["completion"], False, False, False])

    def test_saved_quality_is_separate_from_running_job(self) -> None:
        """Only list readable, correctly associated reports without returning replies."""
        with TemporaryDirectory() as temp, BenchServer(0, 0, Path(temp) / "speed") as server:
            server.eval_state = {"status": "running"}
            identifier = "a" * 32
            folder = server.eval_output / identifier
            folder.mkdir(parents=True)
            path = folder / "dashboard.json"
            report = dict(status="stopped", pack=dict(sha256="f" * 64), profile="quick",
                          report=f"/eval-reports/{identifier}/report.md",
                          results=[dict(model="demo", summary={}, tasks=[dict(text="private")])])
            path.write_text(json.dumps(report), encoding="utf8")
            self.assertEqual(server.saved_quality(identifier), report)
            items = server.quality_history()
            self.assertEqual(items[0]["models"], ["demo"])
            self.assertNotIn("private", json.dumps(items))
            self.assertIsNone(server.saved_quality("../escape"))
            for change in ({"status": "running"}, {"report": "/elsewhere"}, {"results": []}):
                path.write_text(json.dumps({**report, **change}), encoding="utf8")
                self.assertEqual(server.quality_history(), [])
            path.write_bytes(b"{")
            self.assertEqual(server.quality_history(), [])
            self.assertEqual(server.restore_eval(), {"status": "idle"})
            self.assertEqual(server.eval_state, {"status": "running"})

    def test_basalt_discovery_uses_selected_loopback_port(self) -> None:
        with TemporaryDirectory() as directory, BenchServer(0, 0, Path(directory)) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for key, port in (("basalt", 8080), ("basalt-alt", 18080)):
                    with patch("bench_compatible.models", return_value=["model"]) as models:
                        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        connection.request("GET", f"/api/compatible/models/{key}", headers={
                            "X-LLM-Bench-Session": server.credential,
                        })
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertEqual(json.load(response)["port"], port)
                        models.assert_called_once_with(port)
                        connection.close()
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_dashboard_credentials_expire_with_server(self) -> None:
        with TemporaryDirectory() as directory:
            output = Path(directory)
            with BenchServer(0, 11434, output) as first:
                first.browser_entry(f"http://127.0.0.1:{first.server_port}")
                stale_capability, = first.bootstraps
                stale_credential = first.credential
            with BenchServer(0, 11434, output) as second:
                self.assertNotEqual(second.credential, stale_credential)
                self.assertFalse(second.claim_bootstrap(stale_capability))
                worker = Thread(target=second.serve_forever, daemon=True)
                worker.start()
                try:
                    for credential, expected in (
                        (stale_credential, 403), (second.credential, 200),
                    ):
                        connection = HTTPConnection("127.0.0.1", second.server_port, timeout=5)
                        try:
                            connection.request("GET", "/api/history", headers={
                                "X-LLM-Bench-Session": credential,
                            })
                            response = connection.getresponse()
                            self.assertEqual(response.status, expected)
                            response.read()
                        finally:
                            connection.close()
                finally:
                    second.shutdown()
                    worker.join(timeout=5)

    def test_dashboard_browser_authenticates_requests_and_report_downloads(self) -> None:
        source = (Path(__file__).parent.parent.joinpath("web") / "app.js").read_text(encoding="utf-8")
        self.assertIn('sessionStorage.getItem("llm-bench-credential")', source)
        self.assertIn("url.origin !== window.location.origin", source)
        self.assertIn('headers.set("X-LLM-Bench-Session", credential)', source)
        self.assertIn("dashboardFetch(link.dataset.reportPath)", source)

    def test_dashboard_transfers_only_changed_evidence(self) -> None:
        with (TemporaryDirectory() as directory,
              BenchServer(0, 11434, Path(directory)) as server,
              ExitStack() as cleanup):
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            cleanup.callback(worker.join)
            cleanup.callback(server.shutdown)
            task = {"text": "answer" * 1000, "turn_evidence": [{"wall_s": 1.5}]}
            server.eval_state = {"status": "complete", "report": "/first",
                                 "results": [{"tasks": [task]}]}

            def fetch(encoding: str, headers: dict) -> dict:
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    conn.request("GET", "/api/eval", headers={
                        "X-LLM-Bench-Session": server.credential,
                        "Accept-Encoding": encoding, **headers})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    body = response.read()
                    self.assertEqual(len(body), int(response.getheader("Content-Length")))
                    if response.getheader("Content-Encoding") == "gzip":
                        self.assertIn("gzip", encoding.split(", "))
                        self.assertLess(len(body), 1000)
                        body = gzip.decompress(body)
                    return json.loads(body)
                finally:
                    conn.close()

            view = {"X-LLM-Bench-View": "quality"}
            self.assertEqual(fetch("br, gzip", view)["results"][0]["tasks"][0],
                             {"text": task["text"]})
            cached = server.quality_cache
            self.assertIsNotNone(cached)
            self.assertEqual(fetch("gzip", view), fetch("identity", view))
            self.assertIs(server.quality_cache, cached)
            known = {**view, "X-LLM-Bench-Report": "/first"}
            self.assertNotIn("results", fetch("gzip", known))
            server.eval_state["report"] = "/next"
            server.eval_state["results"] = [{"tasks": [dict(task, text="new answer")]}]
            changed = fetch("gzip", known)
            self.assertEqual(changed["results"][0]["tasks"][0]["text"], "new answer")
            self.assertEqual(changed["report"], "/next")
            task = server.eval_state["results"][0]["tasks"][0]
            self.assertEqual(fetch("gzip;q=0", {})["results"][0]["tasks"][0], task)
            server.publish(b'{}')
            rev = server.snapshot()["checkpoint"]
            self.assertTrue(server.snapshot(rev)["unchanged"])
            server.publish(b'{"trials":[]}')
            self.assertEqual(server.snapshot(rev)["result"], {"trials": []})

    def test_dashboard_keeps_private_routes_same_origin(self) -> None:
        with TemporaryDirectory() as directory, BenchServer(0, 11434, Path(directory)) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            entry = server.browser_entry(origin)
            bridge = Path(url2pathname(urlsplit(entry).path))
            capability, = server.bootstraps
            self.assertNotIn(capability, entry)
            self.assertIn(f"{origin}/bootstrap/{capability}", bridge.read_text(encoding="utf-8"))
            if os.name != "nt":
                self.assertEqual(bridge.stat().st_mode & 0o077, 0)
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request("GET", f"/bootstrap/{capability}")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIsNone(response.getheader("Set-Cookie"))
                self.assertIn("script-src 'nonce-", response.getheader("Content-Security-Policy"))
                body = response.read().decode("utf-8")
                self.assertIn("sessionStorage.setItem('llm-bench-credential'", body)
                self.assertIn(server.credential, body)
            finally:
                connection.close()
            self.assertFalse(bridge.exists())
            session = {"X-LLM-Bench-Session": server.credential}
            missing_report = f"/reports/{'0' * 32}/result.json"
            cases = [
                ("GET", f"/bootstrap/{capability}", {}, 403),
                ("GET", "/api/history", {}, 403),
                ("GET", "/api/history", {"X-LLM-Bench-Session": "A" * 43}, 403),
                ("GET", missing_report, {}, 403),
                ("POST", "/api/run/stop", {"X-LLM-Bench": "1"}, 403),
                ("GET", "/api/history", session, 200),
                ("GET", missing_report, session, 404),
                ("GET", "/api/history", {
                    **session, "Sec-Fetch-Site": "same-origin",
                }, 200),
                ("GET", "/api/history", {
                    **session, "Origin": "https://example.invalid",
                }, 403),
                ("GET", "/api/history", {
                    **session, "Sec-Fetch-Site": "cross-site",
                }, 403),
                ("GET", "/api/history", {
                    **session, "Sec-Fetch-Site": "same-site",
                }, 403),
                ("GET", "/api/lm-studio/models", {
                    **session, "Sec-Fetch-Site": "cross-site",
                }, 403),
                ("GET", "/", {"Sec-Fetch-Site": "cross-site"}, 200),
                ("GET", "/favicon.ico", {}, 204),
                ("GET", "/", {"Host": "example.invalid"}, 403),
                ("POST", "/api/run/stop", {**session, "Origin": origin}, 403),
                ("POST", "/api/run/stop", {
                    **session, "Origin": origin, "X-LLM-Bench": "1",
                }, 409),
            ]
            try:
                for method, path, headers, expected in cases:
                    with self.subTest(method=method, path=path, headers=headers):
                        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                        try:
                            connection.request(method, path, headers=headers)
                            response = connection.getresponse()
                            self.assertEqual(response.status, expected)
                            if response.status == 200:
                                self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
                            response.read()
                        finally:
                            connection.close()
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_lm_studio_measures_visible_text_and_preserves_native_rate(self) -> None:
        frames = [
            {"type": "reasoning.delta", "content": "thinking"},
            {"type": "message.delta", "content": "   "},
            {"type": "message.delta", "content": "visible"},
            {"type": "chat.end", "result": {"model_instance_id": "test", "stats": {
                "total_output_tokens": 150, "tokens_per_second": 25, "input_tokens": 10,
            }}},
        ]
        stream = BytesIO(b"".join(
            f"data: {json.dumps(frame)}\r\n\r\n".encode() for frame in frames
        ))
        preset = PRESETS[LM_STUDIO]
        with patch("bench_lm_studio.request", return_value=nullcontext(stream)) as request:
            trial = run_lm_studio_trial({"name": "test"}, 1, preset, capture_answer=True)
        self.assertEqual(trial["status"], "complete")
        self.assertEqual(trial["answer_excerpt"], "visible")
        self.assertLessEqual(trial["client"]["first_thinking_ns"], trial["client"]["first_text_ns"])
        self.assertFalse(request.call_args.args[1]["store"])
        self.assertEqual(trial["ollama"], {})
        self.assertEqual(trial_metrics(trial, 128)["decode_tps"], 25)
        self.assertIsNone(trial_metrics(trial, 128)["prefill_tps"])
        with patch("bench_lm_studio.request", return_value=nullcontext(BytesIO())):
            truncated = run_lm_studio_trial({"name": "test"}, 1, preset, capture_answer=True)
        self.assertEqual(truncated["status"], "error")
        self.assertIsNone(trial_metrics(truncated, 128)["decode_tps"])

    def test_answer_preset_requests_supported_thinking(self) -> None:
        self.assertIs(thinking_request({"capabilities": ["thinking"]}), False)
        self.assertIs(thinking_request({"thinking": {"values": [True, False]}}), False)
        self.assertEqual(thinking_request({"thinking": {"values": ["low", "high"]}}), "low")
        self.assertIsNone(thinking_request({"thinking": {"values": ["medium"]}}))
        self.assertIsNone(thinking_request({"capabilities": ["completion"]}))
        frames = [b'{"response":"visible"}',
                  b'{"done":true,"eval_count":45,"eval_duration":1000000}']
        preset = {**PRESETS[ANSWER], "think_requested": False}
        model = {"name": "test", "digest": "fixture"}
        with patch("llm_bench.ollama_request", return_value=nullcontext(frames)) as request:
            with patch("llm_bench.observe_residency", return_value={}):
                trial = run_trial(11434, model, 1, preset)
                body = request.call_args.args[2]
                self.assertIs(body["think"], False)
                self.assertEqual(body["options"]["num_predict"], 768)
                self.assertEqual(trial["status"], "complete")
                self.assertIsNotNone(trial["client"]["first_text_ns"])
                run_trial(11434, model, 1, PRESETS[SHORT])
                self.assertNotIn("think", request.call_args.args[2])

    def test_rates_require_valid_counters(self) -> None:
        trial = {"status": "complete", "ollama": {
            "eval_count": 256, "eval_duration": 2_000_000_000,
            "prompt_eval_count": 200, "prompt_eval_cached_count": 50,
            "prompt_eval_duration": 300_000_000,
        }, "client": {"elapsed_ns": 3_000_000_000}}
        self.assertEqual(trial_metrics(trial, 128), {
            "decode_tps": 128, "prefill_tps": 500, "first_text_ms": None, "wall_ms": 3000,
        })
        for invalid in (None, 0, -1, True):
            trial["ollama"]["eval_duration"] = invalid
            self.assertIsNone(trial_metrics(trial, 128)["decode_tps"])
        for invalid in (None, 200, 201, -1, True):
            trial["ollama"]["prompt_eval_cached_count"] = invalid
            self.assertIsNone(trial_metrics(trial, 128)["prefill_tps"])

    def test_answer_excerpt_is_bounded_and_excludes_thinking(self) -> None:
        frames = [b'{"thinking":"thinking only"}',
                  json.dumps({"response": "Visible. " * 100}).encode(),
                  b'{"done":true,"eval_count":256,"eval_duration":2000000000}']
        model = {"name": "test", "digest": "fixture"}
        with patch("llm_bench.ollama_request", return_value=nullcontext(frames)):
            with patch("llm_bench.observe_residency", return_value={}):
                trial = run_trial(11434, model, 1, PRESETS[SHORT])
                next_trial = run_trial(11434, model, 2, PRESETS[SHORT], capture_answer=False)
        self.assertEqual(trial["answer_excerpt"], ("Visible. " * 100)[:480].strip())
        self.assertNotIn("answer_excerpt", next_trial)

    def test_new_presets_send_distinct_inputs_and_record_image_provenance(self) -> None:
        frames = [b'{"response":"Chart description."}',
                  b'{"done":true,"eval_count":32,"eval_duration":1000000}']
        model = {"name": "test", "digest": "fixture"}
        with patch("llm_bench.ollama_request", return_value=nullcontext(frames)) as request:
            with patch("llm_bench.observe_residency", return_value={}):
                for index in range(PRESETS[DEEP]["repetitions"] + 1):
                    run_trial(11434, model, index, PRESETS[DEEP])
                prompts = [call.args[2]["prompt"] for call in request.call_args_list]
                self.assertEqual(len(set(prompts)), 9)
                self.assertGreater(len(prompts[0]), 2000)
                self.assertEqual(request.call_args.args[2]["options"]["num_ctx"], 4096)
                trial = run_trial(11434, model, 1, PRESETS[VISION])
                image, = request.call_args.args[2]["images"]
                raw = b64decode(image, validate=True)
                self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(trial["image_sha256"], sha256(raw).hexdigest())
                self.assertEqual(trial["status"], "complete")

    def test_cold_requires_residency_and_keeps_startup_out_of_warm_medians(self) -> None:
        preset = PRESETS[COLD]
        model = {"name": "test", "digest": "fixture"}
        frames = [b'{"response":"visible"}', b'{"done":true,"eval_count":256,'
                  b'"eval_duration":1000000,"load_duration":2000000}']
        resident = {"name": "alias", "digest": model["digest"]}
        with patch("llm_bench.ollama_request", return_value=nullcontext(frames)) as request:
            with patch("llm_bench.observe_residency", return_value={}):
                with patch("llm_bench.metadata", return_value={"models": [resident]}):
                    refused = run_trial(11434, model, 0, preset)
                    self.assertIn("empty Ollama model list", refused["error"])
                    request.assert_not_called()
                    warm = run_trial(11434, model, 1, preset)
                with patch("llm_bench.metadata", return_value={"models": []}):
                    cold = run_trial(11434, model, 0, preset)
                    lost = run_trial(11434, model, 2, preset)
                with patch("llm_bench.metadata", return_value={}):
                    unknown = run_trial(11434, model, 0, preset)
        self.assertEqual(request.call_count, 2)
        self.assertIn("not the only resident", lost["error"])
        self.assertIn("Could not verify", unknown["error"])
        cold["client"]["elapsed_ns"] = 10_000_000
        warm["client"]["elapsed_ns"] = 3_000_000
        run = {"schema_version": 1, "preset": preset, "status": "partial", "trials": [cold, warm]}
        summary = summarize(run)
        self.assertEqual(summary["startup"]["load_ms"], 2)
        self.assertEqual(summary["startup"]["wall_ms"], 10)
        self.assertEqual(summary["metrics"]["wall_ms"]["median"], 3)
        cold["resident_before"]["model_count"] = 1
        with self.assertRaisesRegex(ValueError, "residency evidence"):
            summarize(run)

    def test_cli_stream_and_replay(self) -> None:
        requests = []
        split = {"name": "test:latest", "digest": "fake", "size": 100, "size_vram": 80,
                 "context_length": 2048}

        class Ollama(BaseHTTPRequestHandler):
            """Small Ollama stand-in with normal, short, and incomplete streams."""

            def log_message(self, format: str, *args: object) -> None:
                """Suppress fixture HTTP logs."""

            def do_GET(self) -> None:
                """Provide version, installed model, and placement metadata."""
                value = {"/api/version": {"version": "fixture"}, "/api/tags": {"models": [split]},
                         "/api/ps": {"models": [split]}}[self.path]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())

            def do_POST(self) -> None:
                """Provide model capabilities or stream a fixture inference result."""
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                if self.path == "/api/show":
                    self.wfile.write(b'{"capabilities":["completion"],"system":"fixture secret"}')
                    return
                requests.append(body)
                self.wfile.write(b'{"thinking":"private output"}\n{"response":" "}\n')
                self.wfile.write(b'{"response":"vis')
                self.wfile.write(b'ible"}\n')
                if len(requests) == 3:
                    return
                if len(requests) == 4:
                    self.wfile.write(b'{"done":true}\n')
                    return
                output = 12 if len(requests) == 2 else body["options"]["num_predict"]
                final = {"done": True, "done_reason": "stop", "eval_count": output,
                         "eval_duration": 2_000_000_000, "prompt_eval_count": 200,
                         "prompt_eval_duration": 300_000_000}
                if len(requests) > 3:
                    final["prompt_eval_cached_count"] = 50
                    final["done_reason"] = "length"
                self.wfile.write((json.dumps(final) + "\n").encode())

        script = Path(__file__).parent.parent.joinpath("llm_bench.py")
        cli = [sys.executable, "-B", str(script)]
        with (TemporaryDirectory() as directory,
              patch.dict(os.environ, {"HOME": directory, "USERPROFILE": directory}),
              HTTPServer(("127.0.0.1", 0), Ollama) as server):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                command = ["--model", "test", "--port", str(server.server_port), "--out", directory]
                busy_output = Path(directory) / "busy"
                with local_job(server.server_port):
                    busy = subprocess.run(cli + command[:-1] + [str(busy_output)],
                                          capture_output=True, timeout=10, check=False)
                self.assertNotEqual(busy.returncode, 0)
                busy_result, = busy_output.glob("*/result.json")
                self.assertIn("Another LLM Bench job", busy_result.read_text())
                self.assertFalse(requests)
                result = subprocess.run(cli + command, capture_output=True, timeout=10, check=False)
            finally:
                server.shutdown()
                thread.join(timeout=5)

            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(len(requests), 6)
            self.assertTrue(all(request["stream"] for request in requests))
            self.assertEqual({request["model"] for request in requests}, {"test:latest"})
            self.assertEqual(requests[0]["options"]["num_predict"], 32)
            self.assertEqual({request["options"]["num_predict"] for request in requests[1:]}, {256})
            self.assertEqual(len({request["prompt"] for request in requests}), 6)

            path, = Path(directory).glob("*/result.json")
            raw = path.read_text(encoding="utf-8")
            run = json.loads(raw)
            self.assertEqual(run["status"], "partial")
            self.assertIn("before its final frame", run["trials"][2]["error"])
            self.assertIn("without valid generation counters", run["trials"][3]["error"])
            self.assertNotIn("private output", raw)
            self.assertNotIn("fixture secret", raw)
            self.assertEqual(len(run["model"]["configuration_sha256"]["system"]), 64)
            self.assertEqual(prompt_cache_evidence(run), {"reported_trials": 2, "hit_trials": 2})
            for trial in run["trials"]:
                client = trial["client"]
                self.assertLessEqual(client["first_thinking_ns"], client["first_text_ns"])
                self.assertLessEqual(client["first_text_ns"], client["elapsed_ns"])

            summary = run["summary"]
            self.assertEqual(summarize(run), summary)
            self.assertEqual(summary["completed"], 3)
            self.assertEqual(summary["short_outputs"], 1)
            self.assertEqual(summary["placement"], ["mixed"])
            self.assertEqual(summary["metrics"]["decode_tps"]["median"], 128)
            self.assertEqual(summary["metrics"]["decode_tps"]["n"], 2)
            self.assertEqual(summary["metrics"]["prefill_tps"]["median"], 500)
            self.assertEqual(summary["metrics"]["prefill_tps"]["n"], 2)

            with self.assertRaisesRegex(ValueError, "Completed trial count"):
                summarize({**run, "status": "complete"})

            invalid = json.loads(raw)
            invalid["trials"][-1]["ollama"]["eval_count"] = 0
            with self.assertRaisesRegex(ValueError, "valid generation counters"):
                summarize(invalid)
            invalid = json.loads(raw)
            timing = invalid["trials"][-1]["client"]
            timing["first_text_ns"] = timing["elapsed_ns"] + 1
            with self.assertRaisesRegex(ValueError, "outside the request"):
                summarize(invalid)

            replay = cli + ["--replay", str(path)]
            verified = subprocess.run(replay, capture_output=True, timeout=10, check=True)
            self.assertEqual(verified.stdout.decode().splitlines(),
                             path.with_name("summary.md").read_text().splitlines())
            self.assertIn(b"Visible text: 3 of 3 completed trials", verified.stdout)
            self.assertIn(b"streamed thinking in 3 of 3 completed trials", verified.stdout)
            self.assertIn(b"stopped at the output limit in 2 of 3 completed trials", verified.stdout)
            run["trials"][-1]["ollama"]["eval_count"] = 128
            path.write_text(json.dumps(run), encoding="utf-8")
            corrupted = subprocess.run(replay, capture_output=True, timeout=10, check=False)
            self.assertEqual(corrupted.returncode, 1)
            self.assertIn(b"disagree with the raw measurements", corrupted.stderr)

            folder = Path(directory) / ("a" * 32)
            folder.mkdir()
            recovered = {**json.loads(raw), "status": "running", "run_id": folder.name}
            (folder / "result.json").write_text(json.dumps(recovered), encoding="utf-8")
            newer = path.stat().st_mtime + 10
            os.utime(path, (newer, newer))
            with BenchServer(0, 11434, Path(directory)) as dashboard:
                state = dashboard.snapshot()
                self.assertFalse(state["running"])
                self.assertEqual(state["result"]["run_id"], folder.name)
                self.assertEqual(state["exports"], ["result.json", "summary.md"])
                history = dashboard.history()
                self.assertEqual([row["run_id"] for row in history], [folder.name])
                self.assertNotIn("trials", history[0])
                self.assertTrue(history[0]["markdown"])
                self.assertEqual(state["memory"], history[0]["memory"])
                self.assertIn("loaded model memory", state["memory"])
                thread = Thread(target=dashboard.serve_forever, daemon=True)
                thread.start()
                try:
                    connection = HTTPConnection("127.0.0.1", dashboard.server_port, timeout=5)
                    try:
                        connection.request("GET", f"/reports/{folder.name}/summary.md", headers={
                            "X-LLM-Bench-Session": dashboard.credential,
                        })
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertIn(b"Checkpoint saved during the run", response.read())
                        revision, rows = dashboard.history_snapshot()
                        self.assertEqual(rows, history)
                        connection.request("GET", "/api/history", headers={
                            "X-LLM-Bench-Session": dashboard.credential,
                            "X-LLM-Bench-History": revision,
                        })
                        self.assertEqual(json.loads(connection.getresponse().read()),
                                         dict(unchanged=True, revision=revision))
                    finally:
                        connection.close()
                    self.assertFalse((folder / "summary.md").exists())
                finally:
                    dashboard.shutdown()
                    thread.join(timeout=5)
                dashboard.running = True
                self.assertEqual(dashboard.history(), [])
                dashboard.running = False
                self.assertEqual(dashboard.history(), history)
                checkpoint = folder / "result.json"
                stamp = checkpoint.stat().st_mtime_ns
                checkpoint.write_bytes(b"!" * checkpoint.stat().st_size)
                os.utime(checkpoint, ns=(stamp, stamp))
                new_revision, rows = dashboard.history_snapshot()
                self.assertNotEqual(new_revision, revision)
                self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
