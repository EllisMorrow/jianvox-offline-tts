"""Supervised local-only audio.cpp server client for Audio8 TTS."""
from __future__ import annotations

import ctypes
import http.client
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from settings import is_valid_voice_id, model_file_path, server_executable, voices_directory
from version import SAMPLE_RATE


@dataclass(frozen=True)
class ModelTimings:
    startup: float = 90.0
    chunk: float = 45.0
    cancel: float = 2.0
    shutdown: float = 3.0
    poll: float = .15

    def __post_init__(self):
        if any(value <= 0 for value in (self.startup, self.chunk, self.cancel,
                                        self.shutdown, self.poll)):
            raise ValueError("Model time limits must be positive.")


class ModelFailure(RuntimeError):
    """Only a fixed error category crosses the process boundary."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _AudioProgress:
    """Inspect raw model output before volume/tempo/playback."""
    MAX_EMPTY_CHUNKS = 8
    MAX_SILENCE_SECONDS = 12.0
    SILENCE_PEAK = 1e-5
    MAX_NOISE_RMS = 1e-4
    MAX_NOISE_PEAK = 1e-3
    RELATIVE_NOISE_RMS = .005
    RELATIVE_NOISE_PEAK = .05

    def __init__(self, expected_rate=SAMPLE_RATE):
        self.expected_rate = expected_rate
        self.empty_chunks = 0
        self.silent_seconds = 0.0
        self.heard_sound = False
        self.reference_rms = 0.0

    def observe(self, wave, rate):
        import numpy as np
        if rate != self.expected_rate:
            raise ModelFailure("sample_rate")
        data = np.asarray(wave, dtype=np.float32).reshape(-1)
        if not np.isfinite(data).all():
            raise ModelFailure("invalid_audio")
        if not data.size:
            self.empty_chunks += 1
            if self.empty_chunks >= self.MAX_EMPTY_CHUNKS:
                raise ModelFailure("audio_stalled")
            return
        self.empty_chunks = 0
        peak = float(np.max(np.abs(data)))
        rms = float(np.sqrt(np.mean(data * data)))
        self.reference_rms = max(self.reference_rms, rms)
        rms_limit = max(self.SILENCE_PEAK, min(
            self.MAX_NOISE_RMS, self.reference_rms * self.RELATIVE_NOISE_RMS))
        peak_limit = max(self.SILENCE_PEAK, min(
            self.MAX_NOISE_PEAK, self.reference_rms * self.RELATIVE_NOISE_PEAK))
        if rms <= rms_limit and peak <= peak_limit:
            self.silent_seconds += data.size / rate
            if self.silent_seconds >= self.MAX_SILENCE_SECONDS:
                raise ModelFailure("audio_stalled")
        else:
            self.heard_sound = True
            self.silent_seconds = 0.0

    def finish(self):
        if not self.heard_sound:
            raise ModelFailure("audio_stalled")


class _WindowsJob:
    """Kill the inference process even if its parent exits without Python cleanup."""
    def __init__(self, process_id):
        self.handle = None
        if os.name != "nt":
            return
        from ctypes import wintypes as w

        class BasicLimits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                        ("flags", w.DWORD), ("minimum", ctypes.c_size_t),
                        ("maximum", ctypes.c_size_t), ("active", w.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", w.DWORD),
                        ("scheduling", w.DWORD)]

        class IOCounts(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in
                        ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("basic", BasicLimits), ("io", IOCounts),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        kernel.CreateJobObjectW.restype = w.HANDLE
        kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        kernel.SetInformationJobObject.restype = w.BOOL
        kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        kernel.OpenProcess.restype = w.HANDLE
        kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        kernel.AssignProcessToJobObject.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]
        kernel.CloseHandle.restype = w.BOOL
        self.kernel = kernel
        handle = kernel.CreateJobObjectW(None, None)
        if not handle:
            raise ModelFailure("worker_supervision")
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        process = None
        try:
            if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ModelFailure("worker_supervision")
            process = kernel.OpenProcess(0x100000 | 0x100 | 0x1, False, process_id)
            if not process or not kernel.AssignProcessToJobObject(handle, process):
                raise ModelFailure("worker_supervision")
            self.handle = handle
        finally:
            if process:
                kernel.CloseHandle(process)
            if self.handle is None:
                kernel.CloseHandle(handle)

    def close(self):
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def _pick_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class _WavHeaderStripper:
    """Streaming RIFF/WAVE header stripper that never assumes a fixed 44-byte header
    and safely passes through raw PCM unchanged."""
    def __init__(self):
        self._buf = bytearray()
        self._state = "init"  # "init" | "chunks" | "skip" | "done"
        self._skip_remaining = 0

    def feed(self, data: bytes) -> bytes:
        if not data:
            return b""
        if self._state == "done":
            return data
        self._buf.extend(data)
        while True:
            if self._state == "init":
                if len(self._buf) < 12:
                    return b""
                if self._buf[:4] != b"RIFF" or self._buf[8:12] != b"WAVE":
                    self._state = "done"
                    out = bytes(self._buf)
                    self._buf.clear()
                    return out
                del self._buf[:12]
                self._state = "chunks"
            elif self._state == "chunks":
                if len(self._buf) < 8:
                    return b""
                chunk_id = bytes(self._buf[:4])
                chunk_size = int.from_bytes(self._buf[4:8], "little")
                del self._buf[:8]
                if chunk_id == b"data":
                    self._state = "done"
                    out = bytes(self._buf)
                    self._buf.clear()
                    return out
                # RIFF chunks are word-aligned (padded to even byte count)
                self._skip_remaining = chunk_size + (chunk_size & 1)
                self._state = "skip"
            elif self._state == "skip":
                if len(self._buf) < self._skip_remaining:
                    self._skip_remaining -= len(self._buf)
                    self._buf.clear()
                    return b""
                del self._buf[:self._skip_remaining]
                self._skip_remaining = 0
                self._state = "chunks"


class ModelClient:
    """Single-owner local audio.cpp server session bound strictly to 127.0.0.1."""
    MODEL_ID = "audio8"
    PCM_CHUNK_BYTES = 8192  # 4096 int16 samples (~93ms at 44.1 kHz)
    FADE_SAMPLES = 220      # 5ms click-free fade-in/out at segment boundaries

    def __init__(self, model_path=None, *, timings=None, server_path=None, backend="cuda"):
        self.model_path = Path(model_path) if model_path else model_file_path()
        self.backend = backend if backend in {"cuda", "cpu"} else "cuda"
        self.server_path = Path(server_path) if server_path else server_executable(self.backend)
        self.timings = timings or ModelTimings()
        self._process = None
        self._job = None
        self._port = None
        self.available = False

    def _resolve_model_file(self) -> Path:
        path = Path(self.model_path)
        if path.is_file():
            return path
        if path.is_dir():
            ggufs = sorted(path.glob("*.gguf"))
            if ggufs:
                return ggufs[0]
        return model_file_path()

    def _resolve_server_exe(self) -> Path:
        path = Path(self.server_path)
        if path.is_file() and not path.is_symlink():
            return path
        return server_executable(self.backend)

    def _health_ok(self) -> bool:
        if not self._port:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self._port}/v1/models", timeout=1.5) as resp:
                if resp.status != 200:
                    return False
                data = json.loads(resp.read().decode("utf-8"))
                return any(m.get("id") == self.MODEL_ID and m.get("loaded") for m in data.get("data", []))
        except Exception:
            return False

    def start(self, active=None):
        if self.available and self._process is not None and self._process.poll() is None:
            return True
        self.close()
        if active is not None and not active():
            return False

        model_file = self._resolve_model_file()
        if not model_file.is_file():
            raise ModelFailure("missing_model")

        exe = self._resolve_server_exe()
        if not exe.is_file():
            raise ModelFailure("dependencies")

        self._port = _pick_loopback_port()
        vdir = voices_directory()
        cmd = [
            str(exe),
            "--host", "127.0.0.1",
            "--port", str(self._port),
            "--no-ui",
            "--backend", self.backend,
            "--model", str(model_file),
            "--family", "audio8_tts",
            "--model-id", self.MODEL_ID,
            "--max-loaded-models", "1",
            "--session-option", "reference_cache_slots=6",
        ]
        if vdir.is_dir():
            cmd.extend(["--voice-dir", str(vdir)])
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            self._process = subprocess.Popen(
                cmd,
                cwd=str(exe.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            self._job = _WindowsJob(self._process.pid)
        except ModelFailure:
            self._terminate()
            raise
        except OSError:
            self._terminate()
            raise ModelFailure("dependencies") from None

        deadline = time.monotonic() + self.timings.startup
        while True:
            if active is not None and not active():
                self._terminate()
                return False
            if self._process.poll() is not None:
                self._terminate()
                raise ModelFailure("gpu_failure" if self.backend == "cuda" else "generation_failed")
            if self._health_ok():
                self.available = True
                return True
            if time.monotonic() >= deadline:
                self._terminate()
                raise ModelFailure("startup_timeout")
            time.sleep(self.timings.poll)

    def stream(self, text, speaker="default", style="", active=None, *,
               temperature=0.7, top_p=0.90, top_k=50, seed=42):
        import numpy as np
        if not self.available or self._process is None or self._process.poll() is not None:
            self.available = False
            raise ModelFailure("worker_unavailable")
        if active is not None and not active():
            return

        body = {
            "model": self.MODEL_ID,
            "input": text,
            "response_format": "pcm",
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "seed": seed,
        }
        if speaker and speaker != "default" and is_valid_voice_id(speaker):
            vdir = voices_directory()
            wav_path = vdir / f"{speaker}.wav"
            txt_path = vdir / f"{speaker}.txt"
            if wav_path.is_file() and not wav_path.is_symlink() and txt_path.is_file() and not txt_path.is_symlink():
                body["voice"] = speaker
                body["reference_text"] = txt_path.read_text(encoding="utf-8").strip()
        payload = json.dumps(body).encode("utf-8")

        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=self.timings.chunk)
        progress = _AudioProgress(expected_rate=SAMPLE_RATE)
        leftover = b""
        completed = False
        try:
            conn.request(
                "POST",
                "/v1/audio/speech",
                body=payload,
                headers={"Content-Type": "application/json", "Connection": "close"},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                if resp.status in (503, 504):
                    raise ModelFailure("worker_timeout")
                raise ModelFailure("generation_failed")

            stripper = _WavHeaderStripper()
            first_pcm = True
            while active is None or active():
                raw = resp.read(self.PCM_CHUNK_BYTES)
                if not raw:
                    break
                stripped = stripper.feed(raw)
                if not stripped:
                    continue
                buf = leftover + stripped
                usable = len(buf) - (len(buf) % 2)
                leftover = buf[usable:]
                if not usable:
                    continue
                pcm = np.frombuffer(buf[:usable], dtype="<i2").astype(np.float32) / 32768.0
                if first_pcm and len(pcm) > 0:
                    first_pcm = False
                    n = min(self.FADE_SAMPLES, len(pcm))
                    if n > 1:
                        pcm = pcm.copy()
                        pcm[:n] *= np.linspace(0.0, 1.0, n, dtype=np.float32)
                progress.observe(pcm, SAMPLE_RATE)
                yield pcm, SAMPLE_RATE, {}
            if active is None or active():
                progress.finish()
                completed = True
        except ModelFailure:
            if self._process is None or self._process.poll() is not None:
                self._terminate()
            raise
        except socket.timeout:
            if self._process is None or self._process.poll() is not None:
                self._terminate()
                raise ModelFailure("worker_crashed") from None
            raise ModelFailure("worker_timeout") from None
        except (OSError, http.client.HTTPException):
            if self._process is None or self._process.poll() is not None:
                self._terminate()
                raise ModelFailure("worker_crashed") from None
            if active is not None and not active():
                return
            raise ModelFailure("generation_failed") from None
        finally:
            try:
                conn.close()
            except Exception:
                pass
            if not completed and self._process is not None and self._process.poll() is not None:
                self._terminate()

    def _terminate(self):
        self.available = False
        proc = self._process
        if proc is not None:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=self.timings.shutdown)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=self.timings.shutdown)
                    except subprocess.TimeoutExpired:
                        raise ModelFailure("worker_cleanup")
        self._process = None
        self._port = None
        if self._job is not None:
            self._job.close()
            self._job = None

    def close(self):
        self._terminate()
