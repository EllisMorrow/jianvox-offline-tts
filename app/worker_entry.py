"""Self-contained Qwen3-TTS inference worker launched by the private Python 3.12 runtime.

Has ZERO imports from JianVox's app/ package so it works identically whether
invoked from source or from a PyInstaller frozen _internal/app/ directory.
Uses length-prefixed pickle frames over stdin/stdout with zero network ports.
"""
from __future__ import annotations

import logging
import os
import pickle
import struct
import sys
import warnings
from pathlib import Path


class _WorkerFault(Exception):
    def __init__(self, code: str, fatal: bool = False):
        self.code, self.fatal = code, fatal


def _error_category(error: Exception) -> tuple[str, bool]:
    if isinstance(error, _WorkerFault):
        return error.code, error.fatal
    detail = str(error).lower()
    if type(error).__name__ == "OutOfMemoryError" or "out of memory" in detail:
        return "out_of_memory", True
    if any(v in detail for v in ("cuda", "cublas", "cudnn", "device-side assert")):
        return "gpu_failure", True
    return "generation_failed", True


def _close_iterator(iterator) -> bool:
    if iterator is not None:
        try:
            iterator.close()
        except Exception:
            return False
    return True


def _send(stream, obj) -> None:
    payload = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    stream.write(struct.pack("<I", len(payload)))
    stream.write(payload)
    stream.flush()


def _recv(stream):
    header = stream.read(4)
    if not header or len(header) < 4:
        raise EOFError
    size = struct.unpack("<I", header)[0]
    data = stream.read(size)
    if len(data) < size:
        raise EOFError
    return pickle.loads(data)


def main() -> None:
    raw_in = sys.stdin.buffer
    raw_out = sys.stdout.buffer
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)

    hf_home = os.environ.get("JIANVOX_HF_HOME") or str(
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "JianVox" / "cache" / "huggingface"
    )
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        GRADIO_ANALYTICS_ENABLED="False",
        DO_NOT_TRACK="1",
        HF_HOME=hf_home,
        OMP_NUM_THREADS="4",
        MKL_NUM_THREADS="4",
    )

    iterator = None
    try:
        command = _recv(raw_in)
        if command[0] != "load":
            return
        model_path = Path(command[1])
        if not (model_path / "config.json").is_file():
            raise _WorkerFault("missing_model", True)
        import numpy as np
        import torch
        from faster_qwen3_tts import FasterQwen3TTS

        torch.set_num_threads(4)
        torch.set_num_interop_threads(1)
        if not torch.cuda.is_available():
            raise _WorkerFault("gpu_unavailable", True)
        model = FasterQwen3TTS.from_pretrained(
            str(model_path),
            device="cuda",
            dtype=torch.bfloat16,
            attn_implementation="sdpa",
            max_seq_len=2048,
            local_files_only=True,
        )
        model.warmup(prefill_len=100)
        with torch.inference_mode():
            for _ in model.generate_custom_voice_streaming(
                text="你好，声音已经准备好了。",
                speaker="serena",
                language="Chinese",
                chunk_size=8,
                max_new_tokens=150,
            ):
                pass
        _send(raw_out, ("ready",))
        while True:
            command = _recv(raw_in)
            kind = command[0]
            if kind in {"close", "cancel"}:
                closed = _close_iterator(iterator)
                iterator = None
                if kind == "close":
                    return
                if not closed:
                    _send(raw_out, ("error", "generation_failed", True))
                    return
                _send(raw_out, ("cancelled",))
            elif kind == "stream" and iterator is None:
                _, text, speaker, style = command
                try:
                    iterator = model.generate_custom_voice_streaming(
                        text=text,
                        speaker=speaker,
                        language="Auto",
                        instruct=style,
                        chunk_size=8,
                        max_new_tokens=1800,
                        temperature=0.7,
                        top_p=0.95,
                    )
                    _send(raw_out, ("started",))
                finally:
                    text = speaker = style = command = None
            elif kind == "next" and iterator is not None:
                try:
                    with torch.inference_mode():
                        wave, rate, metadata = next(iterator)
                    steps = int(metadata.get("total_steps_so_far", 0))
                    if steps >= 1800:
                        raise _WorkerFault("generation_limit")
                    if rate != 24000:
                        raise _WorkerFault("sample_rate")
                    wave = np.asarray(wave, dtype=np.float32).reshape(-1)
                    if not np.isfinite(wave).all():
                        raise _WorkerFault("invalid_audio")
                    _send(raw_out, ("wave", wave, rate, {"total_steps_so_far": steps}))
                    wave = metadata = None
                except StopIteration:
                    iterator = None
                    graph = model.talker_graph
                    if int(graph.cache_position.item()) >= graph.max_seq_len - 2:
                        _send(raw_out, ("error", "cache_limit", False))
                    else:
                        _send(raw_out, ("done",))
                except Exception as error:
                    code, fatal = _error_category(error)
                    fatal = not _close_iterator(iterator) or fatal
                    iterator = None
                    _send(raw_out, ("error", code, fatal))
                    if fatal:
                        return
            else:
                _send(raw_out, ("error", "worker_protocol", True))
                return
    except (EOFError, BrokenPipeError, ConnectionResetError):
        pass
    except Exception as error:
        code, _ = _error_category(error)
        try:
            _send(raw_out, ("error", code, True))
        except (OSError, EOFError):
            pass
    finally:
        _close_iterator(iterator)


if __name__ == "__main__":
    main()
