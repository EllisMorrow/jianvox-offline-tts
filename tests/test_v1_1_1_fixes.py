"""Regression tests for JianVox v1.1.1:
- P0: First-run auto-load, data_root path sync, 0.6B first-run install
- P1: Download source URL alignment, real HTTP Range speedtest, weighted recommendation
- P2: Stop-reading preserves worker process without unnecessary model reload
"""
from __future__ import annotations

import http.server
import queue
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import model_worker
import reader_core
import resource_manager
import settings
import source_speedtest as sst


class _FakeOutput:
    available = True

    def ensure_available(self, timeout=3):
        return True

    def close(self):
        return True


class _FakeModel:
    started_paths: list[str] = []
    fail_paths: set[str] = set()

    def __init__(self, model_path):
        self.model_path = str(model_path)
        self.available = False

    def start(self, active=None):
        type(self).started_paths.append(self.model_path)
        if self.model_path in type(self).fail_paths:
            raise model_worker.ModelFailure("missing_model")
        self.available = True
        return True

    def stream(self, text, speaker, style, active=None):
        yield [0.1, 0.2], 24000, {"total_steps_so_far": 1}

    def close(self):
        self.available = False


def _wait_event(q: queue.Queue, wanted: str, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        try:
            ev = q.get(timeout=0.05)
            seen.append(ev)
            if ev[0] == wanted:
                return ev, seen
        except queue.Empty:
            pass
    return None, seen


class FirstRunAndLifecycleTests(unittest.TestCase):
    def setUp(self):
        _FakeModel.started_paths = []
        _FakeModel.fail_paths = set()

    def test_first_run_ensure_loaded_and_data_root_path_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = Path(tmp) / "old_root" / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            new_dir = Path(tmp) / "new_root" / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            new_dir.mkdir(parents=True)
            (new_dir / "config.json").write_text("{}", encoding="utf-8")

            current_dir = [old_dir]
            events = queue.Queue()
            with mock.patch.object(reader_core, "model_directory", side_effect=lambda mid=None: current_dir[0]):
                reader = reader_core.Reader(
                    events,
                    model_factory=_FakeModel,
                    output_factory=lambda ev, cb: _FakeOutput(),
                    model_enabled=False,
                    model_id="customvoice_1_7b",
                )
                self.addCleanup(reader.close)
                self.assertEqual(Path(reader.model_path), old_dir)

                # Simulate user changing data_root and installing resources
                current_dir[0] = new_dir
                reader.sync_model_path()
                self.assertEqual(Path(reader.model_path), new_dir)

                state = reader.ensure_loaded(model_id="customvoice_1_7b")
                self.assertEqual(state, "loading")
                ev, _ = _wait_event(events, "ready")
                self.assertIsNotNone(ev)
                self.assertTrue(reader.ready)
                self.assertEqual(reader.loaded_model_id, "customvoice_1_7b")
                self.assertEqual(_FakeModel.started_paths, [str(new_dir)])

                # Duplicate ensure_loaded is idempotent and does not reload
                self.assertEqual(reader.ensure_loaded(model_id="customvoice_1_7b"), "already_ready")
                self.assertEqual(len(_FakeModel.started_paths), 1)

    def test_ensure_loaded_with_path_does_not_block_future_data_root_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_a = Path(tmp) / "root_a" / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            dir_b = Path(tmp) / "root_b" / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            dir_a.mkdir(parents=True)
            dir_b.mkdir(parents=True)
            (dir_a / "config.json").write_text("{}", encoding="utf-8")
            (dir_b / "config.json").write_text("{}", encoding="utf-8")

            current_dir = [dir_a]
            events = queue.Queue()
            with mock.patch.object(reader_core, "model_directory", side_effect=lambda mid=None: current_dir[0]):
                reader = reader_core.Reader(
                    events,
                    model_factory=_FakeModel,
                    output_factory=lambda ev, cb: _FakeOutput(),
                    model_enabled=False,
                    model_id="customvoice_1_7b",
                )
                self.addCleanup(reader.close)
                # First install passes model_path=dir_a (must NOT permanently pin _explicit_model_path)
                reader.ensure_loaded(model_id="customvoice_1_7b", model_path=dir_a)
                ev, _ = _wait_event(events, "ready")
                self.assertIsNotNone(ev)
                self.assertEqual(Path(reader.model_path), dir_a)

                # Simulate data_root changed to B
                current_dir[0] = dir_b
                synced = reader.sync_model_path()
                self.assertEqual(synced, dir_b)
                self.assertEqual(Path(reader.model_path), dir_b)

    def test_first_run_install_0_6b_auto_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            dir_06b = Path(tmp) / "models" / "Qwen3-TTS-12Hz-0.6B-CustomVoice"
            dir_06b.mkdir(parents=True)
            (dir_06b / "config.json").write_text("{}", encoding="utf-8")

            events = queue.Queue()
            reader = reader_core.Reader(
                events,
                model_factory=_FakeModel,
                output_factory=lambda ev, cb: _FakeOutput(),
                model_enabled=False,
                model_id="customvoice_1_7b",
            )
            self.addCleanup(reader.close)
            state = reader.ensure_loaded(model_id="customvoice_0_6b", model_path=dir_06b)
            self.assertEqual(state, "loading")
            ev, _ = _wait_event(events, "ready")
            self.assertIsNotNone(ev)
            self.assertTrue(reader.ready)
            self.assertEqual(reader.model_id, "customvoice_0_6b")
            self.assertEqual(reader.loaded_model_id, "customvoice_0_6b")
            self.assertEqual(_FakeModel.started_paths, [str(dir_06b)])

    def test_disabled_model_preference_respected_on_switch(self):
        events = queue.Queue()
        reader = reader_core.Reader(
            events,
            model_factory=_FakeModel,
            output_factory=lambda ev, cb: _FakeOutput(),
            model_enabled=False,
            model_id="customvoice_1_7b",
        )
        self.addCleanup(reader.close)
        reader.switch_model("customvoice_0_6b", Path("dummy_06b"), enable_if_disabled=False)
        ev, _ = _wait_event(events, "model_switched")
        self.assertEqual(ev, ("model_switched", ("customvoice_0_6b", False)))
        self.assertFalse(reader.ready)
        self.assertEqual(_FakeModel.started_paths, [])

    def test_submit_reports_load_failure_instead_of_preparing(self):
        _FakeModel.fail_paths.add("bad_path")
        events = queue.Queue()
        reader = reader_core.Reader(
            events,
            model_path="bad_path",
            model_factory=_FakeModel,
            output_factory=lambda ev, cb: _FakeOutput(),
            model_enabled=True,
        )
        self.addCleanup(reader.close)
        ev, _ = _wait_event(events, "issue")
        self.assertIsNotNone(ev)
        with self.assertRaises(ValueError) as caught:
            reader.submit("你好")
        self.assertIn("模型加载失败", str(caught.exception))


class _SpeedTestHandler(http.server.BaseHTTPRequestHandler):
    disable_nagle_algorithm = True
    payload = b"X" * (256 * 1024)
    closed_events: list[threading.Event] = []

    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/range206":
            rng = self.headers.get("Range", "")
            end = len(self.payload) - 1
            if rng.startswith("bytes=0-"):
                end = min(end, int(rng.split("-")[1]))
            body = self.payload[: end + 1]
            self.send_response(206)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Range", f"bytes 0-{end}/{len(self.payload)}")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/ignore_range_200":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(self.payload)))
            self.end_headers()
            try:
                self.wfile.write(self.payload)
            except OSError:
                pass
        elif self.path == "/drip_1b_100ms":
            ev = threading.Event()
            type(self).closed_events.append(ev)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "10")
            self.end_headers()
            try:
                for _ in range(10):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass
            finally:
                ev.set()
        elif self.path == "/pause_300ms_then_10b":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "10")
            self.end_headers()
            time.sleep(0.3)
            try:
                self.wfile.write(b"0123456789")
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/headers_then_hang":
            ev = threading.Event()
            type(self).closed_events.append(ev)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "65536")
            self.end_headers()
            try:
                for _ in range(20):
                    time.sleep(0.05)
                    # Probe peer liveness without sending body; exits once client closes
                    if self.connection.fileno() < 0:
                        break
            except OSError:
                pass
            finally:
                ev.set()
        elif self.path == "/slow_drip":
            self.send_response(206)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "65536")
            self.send_header("Content-Range", "bytes 0-65535/65536")
            self.end_headers()
            try:
                for _ in range(8):
                    time.sleep(0.3)
                    self.wfile.write(b"Z" * 8192)
                    self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/trunc_200":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(2 * 1024 * 1024))
            self.end_headers()
            try:
                self.wfile.write(b"A" * 1024)
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/trunc_206":
            self.send_response(206)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(2 * 1024 * 1024))
            self.send_header("Content-Range", f"bytes 0-{2 * 1024 * 1024 - 1}/{10 * 1024 * 1024}")
            self.end_headers()
            try:
                self.wfile.write(b"B" * 2048)
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/no_cl_tiny":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()
            try:
                self.wfile.write(b"C" * 512)
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/chunked_ok":
            self.protocol_version = "HTTP/1.1"
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                chunk = b"D" * (32 * 1024)
                for _ in range(4):  # 128 KiB total
                    self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/valid_partial_deadline":
            self.send_response(206)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(256 * 1024))
            self.send_header("Content-Range", f"bytes 0-{256 * 1024 - 1}/{10 * 1024 * 1024}")
            self.end_headers()
            try:
                # Send 96 KiB immediately (>= 64 KiB min valid partial), then pause past deadline
                self.wfile.write(b"E" * (96 * 1024))
                self.wfile.flush()
                time.sleep(0.5)
                self.wfile.write(b"E" * (160 * 1024))
                self.wfile.flush()
            except OSError:
                pass
        elif self.path == "/html_error":
            body = b"<html><body>Access Denied</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


class SourceAndSpeedtestTests(unittest.TestCase):
    def test_six_source_profiles_url_resolution(self):
        sample_manifest = {
            "schema": 1,
            "files": [
                {
                    "path": "模型/Qwen3-TTS-12Hz-1.7B-CustomVoice/model.safetensors",
                    "size": 100,
                    "sha256": "abc",
                    "urls": ["https://modelscope.cn/api/v1/models/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/repo?FilePath=model.safetensors"],
                },
                {
                    "path": "安装包/wheels/torch-2.7.1+cu128-cp312-cp312-win_amd64.whl",
                    "size": 200,
                    "sha256": "def",
                    "urls": ["https://mirrors.nju.edu.cn/pytorch/whl/cu128/torch-2.7.1%2Bcu128-cp312-cp312-win_amd64.whl"],
                },
                {
                    "path": "安装包/wheels/accelerate-1.12.0-py3-none-any.whl",
                    "size": 300,
                    "sha256": "ghi",
                    "urls": [
                        "https://mirrors.aliyun.com/pypi/packages/9f/d2/accelerate-1.12.0-py3-none-any.whl",
                        "https://mirrors.huaweicloud.com/repository/pypi/packages/9f/d2/accelerate-1.12.0-py3-none-any.whl",
                    ],
                },
            ],
        }
        off_hf = resource_manager.resolve_manifest_for_source(sample_manifest, "official_hf")["files"]
        self.assertIn("huggingface.co", off_hf[0]["urls"][0])
        self.assertIn("download.pytorch.org", off_hf[1]["urls"][0])
        self.assertIn("files.pythonhosted.org", off_hf[2]["urls"][0])
        self.assertEqual(off_hf[2]["sha256"], "ghi")

        cn_edu = resource_manager.resolve_manifest_for_source(sample_manifest, "cn_edu")["files"]
        self.assertIn("modelscope.cn", cn_edu[0]["urls"][0])
        self.assertIn("mirrors.nju.edu.cn", cn_edu[1]["urls"][0])
        self.assertIn("mirrors.nju.edu.cn/pypi/web/packages/", cn_edu[2]["urls"][0])

    def test_sample_url_speed_http_206_200_html_404_and_cancel(self):
        server = socketserver.TCPServer(("127.0.0.1", 0), _SpeedTestHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        base = f"http://127.0.0.1:{port}"
        r206 = sst.sample_url_speed(f"{base}/range206", sample_bytes=32 * 1024, chunk_bytes=8 * 1024)
        self.assertTrue(r206.ok)
        self.assertEqual(r206.status, 206)
        self.assertEqual(r206.bytes_read, 32 * 1024)
        self.assertGreater(r206.bps, 0)

        # Server ignores Range (200) -> still strictly capped at sample_bytes
        r200 = sst.sample_url_speed(f"{base}/ignore_range_200", sample_bytes=16 * 1024, chunk_bytes=8 * 1024)
        self.assertTrue(r200.ok)
        self.assertEqual(r200.status, 200)
        self.assertEqual(r200.bytes_read, 16 * 1024)

        r_html = sst.sample_url_speed(f"{base}/html_error", sample_bytes=16 * 1024)
        self.assertFalse(r_html.ok)
        self.assertIn("异常页面", r_html.error)

        r_404 = sst.sample_url_speed(f"{base}/missing", sample_bytes=16 * 1024)
        self.assertFalse(r_404.ok)
        self.assertIn("404", r_404.error)

        cancel = threading.Event()
        cancel.set()
        r_cancel = sst.sample_url_speed(f"{base}/range206", sample_bytes=16 * 1024, cancel=cancel)
        self.assertFalse(r_cancel.ok)
        self.assertTrue(r_cancel.cancelled)

    def test_slow_server_respects_cancel_and_hard_timeout_promptly(self):
        class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True

        server = ThreadedServer(("127.0.0.1", 0), _SpeedTestHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{port}"

        # Cancel at 0.15s with max_seconds=0.25s -> must return cancelled=True, ok=False promptly
        cancel = threading.Event()
        threading.Timer(0.15, cancel.set).start()
        t0 = time.monotonic()
        res = sst.sample_url_speed(
            f"{base}/slow_drip",
            sample_bytes=65536,
            connect_timeout=5.0,
            max_seconds=0.25,
            cancel=cancel,
        )
        elapsed = time.monotonic() - t0
        self.assertFalse(res.ok)
        self.assertTrue(res.cancelled)
        self.assertLess(elapsed, 0.55)

        # Without cancel, stalled before first byte with max_seconds=0.20 -> must fail timeout promptly
        t1 = time.monotonic()
        res_to = sst.sample_url_speed(
            f"{base}/slow_drip",
            sample_bytes=65536,
            connect_timeout=5.0,
            max_seconds=0.20,
        )
        elapsed_to = time.monotonic() - t1
        self.assertFalse(res_to.ok)
        self.assertFalse(res_to.cancelled)
        self.assertLess(elapsed_to, 0.55)

    def test_codex_experiments_a_b_c_and_headers_hang(self):
        class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True

        _SpeedTestHandler.closed_events = []
        server = ThreadedServer(("127.0.0.1", 0), _SpeedTestHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{port}"

        # Experiment A: HTTP 200, 1B every 0.1s x 10, sample_bytes=10, max_seconds=0.25, cancel at 0.15s
        cancel = threading.Event()
        threading.Timer(0.15, cancel.set).start()
        t0 = time.monotonic()
        res_a = sst.sample_url_speed(f"{base}/drip_1b_100ms", sample_bytes=10, max_seconds=0.25, cancel=cancel)
        elapsed_a = time.monotonic() - t0
        self.assertFalse(res_a.ok)
        self.assertTrue(res_a.cancelled)
        self.assertLess(elapsed_a, 0.45)

        # Experiment B: HTTP 200, 1B every 0.1s x 10, sample_bytes=10, max_seconds=0.25, no cancel
        t0 = time.monotonic()
        res_b = sst.sample_url_speed(f"{base}/drip_1b_100ms", sample_bytes=10, max_seconds=0.25)
        elapsed_b = time.monotonic() - t0
        self.assertFalse(res_b.ok)
        self.assertFalse(res_b.cancelled)
        self.assertEqual(res_b.error, "测速超时")
        self.assertLess(elapsed_b, 0.45)

        # Experiment C: HTTP 200, headers then 0.3s pause then 10B at once, sample_bytes=10, max_seconds=2.0
        t0 = time.monotonic()
        res_c = sst.sample_url_speed(f"{base}/pause_300ms_then_10b", sample_bytes=10, max_seconds=2.0)
        elapsed_c = time.monotonic() - t0
        self.assertTrue(res_c.ok)
        self.assertEqual(res_c.bytes_read, 10)
        self.assertGreater(res_c.bps, 0)
        self.assertLess(elapsed_c, 1.5)

        # Headers returned then long silence -> must timeout cleanly without misreporting connection failure
        t0 = time.monotonic()
        res_hang = sst.sample_url_speed(f"{base}/headers_then_hang", sample_bytes=65536, max_seconds=0.25)
        elapsed_hang = time.monotonic() - t0
        self.assertFalse(res_hang.ok)
        self.assertFalse(res_hang.cancelled)
        self.assertEqual(res_hang.error, "测速超时")
        self.assertLess(elapsed_hang, 0.50)

        # Fast download of full 256 KiB payload succeeds cleanly
        res_fast = sst.sample_url_speed(f"{base}/range206", sample_bytes=256 * 1024, max_seconds=2.0)
        self.assertTrue(res_fast.ok)
        self.assertEqual(res_fast.bytes_read, 256 * 1024)
        self.assertGreater(res_fast.bps, 0)

    def test_early_truncation_chunked_and_valid_partial_samples(self):
        class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True

        server = ThreadedServer(("127.0.0.1", 0), _SpeedTestHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{port}"

        # 1. HTTP 200 declares 2 MiB, sends 1 KiB then closes -> must fail (NOT ok=True!)
        r_t200 = sst.sample_url_speed(f"{base}/trunc_200", sample_bytes=2 * 1024 * 1024, max_seconds=2.0)
        self.assertFalse(r_t200.ok)
        self.assertEqual(r_t200.error, "连接提前断开")
        self.assertEqual(r_t200.bps, 0.0)

        # 2. HTTP 206 Content-Range declares 2 MiB, sends 2 KiB then closes -> must fail
        r_t206 = sst.sample_url_speed(f"{base}/trunc_206", sample_bytes=2 * 1024 * 1024, max_seconds=2.0)
        self.assertFalse(r_t206.ok)
        self.assertEqual(r_t206.error, "连接提前断开")

        # 3. No Content-Length, tiny 512B body -> below min valid threshold -> must fail
        r_tiny = sst.sample_url_speed(f"{base}/no_cl_tiny", sample_bytes=2 * 1024 * 1024, max_seconds=2.0)
        self.assertFalse(r_tiny.ok)
        self.assertEqual(r_tiny.error, "连接提前断开")

        short = sst.sample_url_speed(f"{base}/pause_300ms_then_10b", sample_bytes=2 * 1024 * 1024)
        self.assertFalse(short.ok)
        self.assertEqual(short.error, "测速样本过小")

        # 4. Normal chunked transfer (128 KiB) -> succeeds cleanly
        r_chunked = sst.sample_url_speed(f"{base}/chunked_ok", sample_bytes=128 * 1024, max_seconds=2.0)
        self.assertTrue(r_chunked.ok)
        self.assertEqual(r_chunked.bytes_read, 128 * 1024)
        self.assertGreater(r_chunked.bps, 0)

        # 5. Deadline reached after >= min valid partial sample (96 KiB >= 64 KiB of 256 KiB) -> valid partial
        r_partial = sst.sample_url_speed(f"{base}/valid_partial_deadline", sample_bytes=256 * 1024, max_seconds=0.25)
        self.assertTrue(r_partial.ok)
        self.assertGreaterEqual(r_partial.bytes_read, 96 * 1024)
        self.assertGreater(r_partial.bps, 0)

        # 6. Truncated/failed sample must NOT participate in recommendation
        def fake_sampler(url, **kwargs):
            if "mirrors.aliyun.com" in url:
                return r_t200  # failed truncated sample
            return sst.EndpointSample(url=url, ok=True, bytes_read=256 * 1024, elapsed=0.1, bps=10 * 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp:
            rep = sst.run_source_speedtest(model_id="customvoice_1_7b", data_root=Path(tmp), sampler=fake_sampler)
            self.assertNotEqual(rep.recommended_key, "cn_aliyun")
            self.assertIsNotNone(rep.recommended_key)

    def test_speedtest_and_formal_download_mutual_exclusion(self):
        from reader_app import App
        app = App.__new__(App)
        errors = []
        app.show_error = errors.append
        app.res_preparing = False
        app.speedtest_running = True
        app.start_prepare_resources(model_id="customvoice_1_7b", mode="full")
        self.assertFalse(app.res_preparing)
        self.assertEqual(len(errors), 1)
        self.assertIn("测速", errors[0])

        errors.clear()
        app.res_preparing = True
        app.speedtest_running = False
        app.start_source_speedtest()
        self.assertFalse(app.speedtest_running)
        self.assertEqual(len(errors), 1)
        self.assertIn("下载", errors[0])

    def test_run_source_speedtest_dedup_weighted_eta_and_fallback(self):
        called_urls: list[str] = []

        def fake_sampler(url, **kwargs):
            called_urls.append(url)
            if "huggingface.co" in url:
                return sst.EndpointSample(url=url, ok=True, bytes_read=1024, elapsed=0.1, bps=10 * 1024 * 1024)
            if "modelscope.cn" in url:
                return sst.EndpointSample(url=url, ok=True, bytes_read=1024, elapsed=0.1, bps=20 * 1024 * 1024)
            if "mirrors.aliyun.com" in url:
                return sst.EndpointSample(url=url, ok=True, bytes_read=1024, elapsed=0.1, bps=40 * 1024 * 1024)
            if "mirrors.nju.edu.cn" in url:
                return sst.EndpointSample(url=url, ok=True, bytes_read=1024, elapsed=0.1, bps=15 * 1024 * 1024)
            return sst.EndpointSample(url=url, ok=False, error="连接超时")

        with tempfile.TemporaryDirectory() as tmp:
            progress_events = []
            report = sst.run_source_speedtest(
                model_id="customvoice_0_6b",
                data_root=Path(tmp),
                sampler=fake_sampler,
                on_progress=progress_events.append,
            )
            self.assertFalse(report.cancelled)
            # Progress events include specific endpoint names and live partial results
            self.assertTrue(any("ModelScope" in p.get("endpoint", "") for p in progress_events))
            self.assertTrue(any(p.get("results") for p in progress_events))
            # Deduplication: only 5 unique URLs (2 model + 3 torch) across 6 profiles!
            self.assertEqual(len(called_urls), len(set(called_urls)))
            self.assertLessEqual(len(called_urls), 5)
            # cn_aliyun has fastest torch (40 MB/s) + ModelScope (20 MB/s) -> recommended
            self.assertEqual(report.recommended_key, "cn_aliyun")
            # Official profiles failed torch -> eta is None
            off_ms = next(r for r in report.results if r.source_key == "official_modelscope")
            self.assertIsNone(off_ms.eta_seconds)

        # All failed -> no fake recommendation
        with tempfile.TemporaryDirectory() as tmp:
            report_fail = sst.run_source_speedtest(
                model_id="customvoice_1_7b",
                data_root=Path(tmp),
                sampler=lambda url, **kw: sst.EndpointSample(url=url, ok=False, error="连接失败"),
            )
            self.assertIsNone(report_fail.recommended_key)
            self.assertIn("失败", report_fail.summary)


def _slow_chunk_worker(connection):
    _, _ = connection.recv()
    connection.send(("ready",))
    text = None
    count = 0
    while True:
        cmd = connection.recv()
        if cmd[0] == "close":
            return
        if cmd[0] == "stream":
            text = cmd[1]
            count = 0
            connection.send(("started",))
        elif cmd[0] == "next":
            count += 1
            if text == "slow_chunk" and count == 1:
                time.sleep(0.25)
                connection.send(("wave", [0.1] * 240, 24000, {"total_steps_so_far": 1}))
            elif count <= 2:
                connection.send(("wave", [0.2 if text == "fresh" else 0.1] * 240, 24000, {"total_steps_so_far": count}))
            else:
                connection.send(("done",))
        elif cmd[0] == "cancel":
            connection.send(("cancelled",))


class StopReadingOptimizationTests(unittest.TestCase):
    def test_default_cancel_timeout_is_generous_but_bounded(self):
        timings = model_worker.ModelTimings()
        self.assertGreaterEqual(timings.cancel, 5.0)
        self.assertLess(timings.cancel, timings.chunk)

    def test_closing_aborts_cancel_wait_immediately(self):
        timings = model_worker.ModelTimings(startup=4, chunk=2.0, cancel=8.0, shutdown=0.5, poll=0.01)
        client = model_worker.ModelClient("normal", worker_target=_slow_chunk_worker, timings=timings)
        self.addCleanup(client.close)
        self.assertTrue(client.start())

        active = [True]
        closing = [False]
        it = client.stream("slow_chunk", "serena", "", active=lambda: active[0], closing=lambda: closing[0])
        def trigger_exit():
            active[0] = False
            closing[0] = True
        threading.Timer(0.05, trigger_exit).start()
        t0 = time.monotonic()
        list(it)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 1.5)
        self.assertFalse(client.available)

    def test_stop_during_slow_chunk_keeps_worker_alive_and_isolates_next_task(self):
        timings = model_worker.ModelTimings(startup=4, chunk=2.0, cancel=1.5, shutdown=0.5, poll=0.01)
        client = model_worker.ModelClient("normal", worker_target=_slow_chunk_worker, timings=timings)
        self.addCleanup(client.close)
        self.assertTrue(client.start())
        pid_before = client._process.pid

        active = [True]
        it = client.stream("slow_chunk", "serena", "", active=lambda: active[0])
        # Trigger stop while worker is inside 0.25s chunk generation
        threading.Timer(0.05, lambda: active.__setitem__(0, False)).start()
        chunks = list(it)
        self.assertEqual(chunks, [])
        # Worker process must still be alive (same PID, no reload!)
        self.assertTrue(client.available)
        self.assertEqual(client._process.pid, pid_before)

        # Next request receives only fresh audio (0.2), never stale 0.1
        fresh_chunks = list(client.stream("fresh", "serena", ""))
        self.assertEqual(len(fresh_chunks), 2)
        self.assertAlmostEqual(float(fresh_chunks[0][0][0]), 0.2, places=3)


if __name__ == "__main__":
    unittest.main()
