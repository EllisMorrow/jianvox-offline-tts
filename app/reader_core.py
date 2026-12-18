"""Offline inference and bounded, cancellable streaming playback."""
from __future__ import annotations
import os
import re
import time
import logging
import threading
from pathlib import Path
from collections import deque
from dataclasses import dataclass
from settings import LOCAL, DEFAULT_STYLE, model_directory
from model_registry import DEFAULT_MODEL_ID, get_model, resolve_model_id
from export_plan import build_export_plan, ExportPlan
from model_worker import ModelClient, ModelFailure
from audio_output import AudioOutput, AudioOutputError
from runtime_errors import describe_error, RuntimeIssue
from audio_gain import apply_volume

ROOT = Path(__file__).resolve().parent
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                  HF_HUB_DISABLE_TELEMETRY="1", GRADIO_ANALYTICS_ENABLED="False",
                  DO_NOT_TRACK="1", HF_HOME=str(LOCAL / "cache" / "huggingface"),
                  OMP_NUM_THREADS="4", MKL_NUM_THREADS="4")

VOICES = {"Serena · 温柔女声（中文）": "serena", "Vivian · 明亮女声（中文）": "vivian",
          "Uncle Fu · 成熟男声（中文）": "uncle_fu", "Dylan · 北京男声": "dylan",
          "Eric · 四川男声": "eric", "Ryan · 男声（英语）": "ryan",
          "Aiden · 男声（英语）": "aiden", "Ono Anna · 女声（日语）": "ono_anna",
          "Sohee · 女声（韩语）": "sohee"}


def split_text(text: str, limit: int = 300, max_chars: int = 20000) -> list[str]:
    text = re.sub(r"[\t\r ]+", " ", text).strip()
    if not text:
        raise ValueError("没有可朗读的文字。请先选中文字，或把文字粘贴到窗口中。")
    if len(text) > max_chars:
        raise ValueError(f"一次最多处理 {max_chars} 字，请分次选择。")
    parts = []
    start = 0
    while start < len(text):
        window = text[start:start+limit]
        cut = len(window)
        if len(window) == limit:
            sentence_ends = [m.end() for m in re.finditer(r"[。！？!?；;]|[.!?](?=\s|$)", window)]
            safe_cut = sentence_ends[-1] if sentence_ends else 0
            if safe_cut < limit // 3:
                whitespace_ends = [m.end() for m in re.finditer(r"\s+", window)]
                safe_cut = whitespace_ends[-1] if whitespace_ends else 0
            if safe_cut >= limit // 3:
                cut = safe_cut
        part = window[:cut]
        if part:
            parts.append(part)
        start += cut
    return parts


def check_generation_limit(metadata: dict, limit: int = 1800) -> None:
    if metadata.get("total_steps_so_far", 0) >= limit:
        raise GenerationLimitError("单段声音生成达到模型上限，请缩短这段文字后重试。")


def check_cache_limit(model) -> None:
    # The pinned backend exposes the last graph position but no EOS reason.
    # Conservatively refuse boundary-touching output instead of claiming completeness.
    graph = model.talker_graph
    if int(graph.cache_position.item()) >= graph.max_seq_len - 2:
        raise GenerationLimitError("单段声音触及模型缓存边界，无法确认完整，请缩短文字后重试。")


class GenerationLimitError(RuntimeError):
    code = "generation_limit"


@dataclass
class Request:
    number: int
    parts: list[str]
    speaker: str
    style: str
    started: float
    speed: float = 1.0
    output: Path | None = None
    probe: bool = False
    plan: ExportPlan | None = None
    encoded_probe: bool = False


class AudioBuffer:
    """Only the active request can supply audio; cancellation invalidates old chunks."""
    def __init__(self, events):
        self.events = events
        self.lock = threading.Lock()
        self.chunks = deque()
        self.current = None
        self.offset = 0
        self.number = 0
        self.first = False
        self.finished = False
        self.started = 0.0
        self.has_played = False
        self.gaps = 0
        self.gap_active = False
        self.paused = False
        self.active = False
        self.volume = .85

    def begin(self, number, started, active=True):
        with self.lock:
            self.number = number
            self.started = started
            self.chunks.clear()
            self.current = None
            self.offset = 0
            self.first = self.finished = self.has_played = self.gap_active = False
            self.gaps = 0
            self.paused = False
            self.active = active

    def toggle_pause(self):
        with self.lock:
            if not self.active:
                return None
            self.paused = not self.paused
            return self.paused

    def needs_output(self):
        with self.lock:
            return self.active and not self.paused

    def set_volume(self, volume):
        with self.lock:
            self.volume = min(1.5, max(0.0, float(volume)))

    def get_volume(self):
        with self.lock:
            return self.volume

    def put(self, number, wave):
        with self.lock:
            if number != self.number:
                return False
            self.chunks.append(wave)
            return True

    def end(self, number):
        with self.lock:
            if self.number == number:
                self.finished = True

    def seconds(self):
        with self.lock:
            frames = sum(len(w) for w in self.chunks)
            if self.current is not None:
                frames += len(self.current) - self.offset
            return frames / 24000

    def callback(self, output, frames, timing, status):
        output.fill(0)
        position = 0
        with self.lock:
            if self.paused:
                return
            if status.output_underflow:
                self.events.put(("audio_warning", "声卡输出发生短暂延迟"))
            while position < frames:
                if self.current is None:
                    if not self.chunks:
                        break
                    self.current = self.chunks.popleft()
                    self.offset = 0
                count = min(frames - position, len(self.current) - self.offset)
                output[position:position+count, 0] = apply_volume(
                    self.current[self.offset:self.offset+count], self.volume)
                position += count
                self.offset += count
                if self.offset == len(self.current):
                    self.current = None
                if not self.first:
                    self.first = True
                    self.events.put(("first_audio", (self.number, time.perf_counter()-self.started)))
            if position:
                self.has_played = True
                self.gap_active = False
            if position < frames and self.has_played and not self.finished and not self.gap_active:
                self.gaps += 1
                self.gap_active = True
            if self.finished and self.current is None and not self.chunks:
                self.finished = self.has_played = False
                self.active = False
                self.events.put(("played", (self.number, self.gaps)))


class Reader:
    PLAYBACK_RECOVERY_SECONDS = 15.0

    def __init__(self, events, model_path=None, *, model_factory=None, output_factory=None,
                 model_enabled=True, model_id=None):
        self.events = events
        self.lock = threading.Lock()
        self.condition = threading.Condition(self.lock)
        self.number = 0
        self.pending = None
        self.closed = False
        self.ready = False
        self.export_number = None
        self.probe_number = None
        self.running_number = None
        self.audio = AudioBuffer(events)
        self.output = None
        self.restart_pending = False
        self.model_enabled = model_enabled
        self.loading = model_enabled
        self.switching = False
        self._switch_target = None
        self.model_id = resolve_model_id(model_id)
        self.loaded_model_id = None
        self.last_load_error = None
        self.audio_missing_since = None
        self.model_factory = model_factory or ModelClient
        self.output_factory = output_factory or (
            lambda events, callback: AudioOutput(events, callback, activity=self.audio.needs_output))
        self._explicit_model_path = model_path is not None
        self._one_shot_model_path = None
        self.model_path = Path(model_path) if model_path is not None else model_directory(self.model_id)
        self.thread = threading.Thread(target=self._run, name="offline-tts", daemon=True)
        self.thread.start()

    def submit(self, text, speaker="serena", style=DEFAULT_STYLE, started=None, speed=1.0,
               output=None, *, chaptered=False):
        parts = split_text(text, max_chars=1000000 if output else 20000)
        plan = build_export_plan(parts, output, chaptered=chaptered) if output else None
        if not .75 <= speed <= 1.5:
            raise ValueError("语速范围为 0.75–1.50 倍。")
        with self.condition:
            if (getattr(self, "export_number", None) is not None
                    or getattr(self, "probe_number", None) is not None):
                raise ValueError("正在导出或估算音频，请等待完成或停止后再开始。")
            if not self.ready:
                if not self.thread.is_alive():
                    raise ValueError("声音工作线程已停止，请退出程序后重新打开。")
                if getattr(self, "last_load_error", None) is not None:
                    raise ValueError(f"模型加载失败：{self.last_load_error.message}")
                if getattr(self, "switching", False):
                    raise ValueError("正在切换语音模型，请等待切换完成。")
                if getattr(self, "loading", False) or getattr(self, "restart_pending", False):
                    raise ValueError("声音仍在准备中，请等待窗口显示“已就绪”。")
                if not getattr(self, "model_enabled", True):
                    raise ValueError("请先在设置中开启语音模型。")
                raise ValueError("声音暂未就绪，请先确认资源已安装，或点击“重新加载声音”。")
            self.number += 1
            eff_style = style if get_model(getattr(self, "model_id", DEFAULT_MODEL_ID)).supports_instruct else ""
            request = Request(self.number, parts, speaker, eff_style, started or time.perf_counter(), speed,
                              Path(output) if output else None, plan=plan)
            if output:
                self.export_number = request.number
            self.audio.begin(request.number, request.started, active=not output)
            self.pending = request
            self.condition.notify()
        return request.number

    def probe(self, text, speaker="serena", style=DEFAULT_STYLE, *, parts=None, speed=None):
        normalized = re.sub(r"[\t\r ]+", " ", text).strip()
        if not normalized:
            raise ValueError("没有可用于估算的文字。")
        samples = list(parts) if parts is not None else [normalized]
        if not 1 <= len(samples) <= (5 if speed is not None else 3) or any(not p.strip() or len(p) > 320 for p in samples):
            raise ValueError("估算文字最多 320 字。")
        with self.condition:
            if (not self.ready or getattr(self, "export_number", None) is not None
                    or getattr(self, "probe_number", None) is not None
                    or self.pending is not None or getattr(self, "running_number", None) is not None):
                raise ValueError("请在没有朗读或导出任务时进行估算。")
            with self.audio.lock:
                if self.audio.active:
                    raise ValueError("请在没有朗读或导出任务时进行估算。")
                self.number += 1
                eff_style = style if get_model(getattr(self, "model_id", DEFAULT_MODEL_ID)).supports_instruct else ""
                request = Request(self.number, samples, speaker, eff_style,
                                  time.perf_counter(), speed=speed or 1.0, output=None, probe=True,
                                  encoded_probe=speed is not None)
                self.probe_number = request.number
                self.pending = request
                self.condition.notify()
        return request.number

    def stop(self, *, expected_number=None):
        with self.condition:
            if expected_number is not None and self.number != expected_number:
                return False
            pending_export = self.pending and self.pending.output
            pending_probe = self.pending and getattr(self.pending, "probe", False)
            if pending_export:
                self.events.put(("export_cancelled", self.pending.number))
                self.export_number = None
            if pending_probe:
                self.events.put(("probe_cancelled", self.pending.number))
                self.probe_number = None
                self.pending.parts.clear()
            self.number += 1
            self.pending = None
            self.audio.begin(self.number, time.perf_counter(), active=False)
            self.condition.notify()
        self.events.put(("stopped", None))
        return True

    def toggle_pause(self):
        paused = self.audio.toggle_pause()
        if paused is not None:
            self.events.put(("paused", (self.number, paused)))
        return paused

    def close(self):
        self.stop()
        with self.condition:
            self.closed = True
            self.condition.notify()

    def _resolve_current_model_path(self, model_id: str | None = None) -> Path:
        target_id = resolve_model_id(model_id) if model_id is not None else self.model_id
        if self._explicit_model_path and target_id == self.model_id:
            return Path(self.model_path)
        return model_directory(target_id)

    def sync_model_path(self, model_path: Path | None = None, *, explicit: bool = False) -> Path:
        with self.condition:
            if model_path is not None:
                self._explicit_model_path = bool(explicit)
                self.model_path = Path(model_path)
            elif not self._explicit_model_path:
                self.model_path = model_directory(self.model_id)
            return Path(self.model_path)

    def ensure_loaded(
        self,
        model_id: str | None = None,
        model_path: Path | None = None,
        *,
        explicit_path: bool = False,
    ) -> str:
        """Idempotently ensure the requested model is loaded using the latest path."""
        target_id = resolve_model_id(model_id) if model_id is not None else self.model_id
        with self.condition:
            if self.closed:
                raise ValueError("程序正在退出。")
            if not self.thread.is_alive():
                raise ValueError("声音工作线程已停止，请退出程序后重新打开。")
            target_path = Path(model_path) if model_path is not None else self._resolve_current_model_path(target_id)
            if (self.ready and self.loaded_model_id == target_id
                    and str(self.model_path) == str(target_path)):
                return "already_ready"
            if self.loading or self.switching or self.restart_pending:
                if (self.switching and self._switch_target == (target_id, target_path)) or (
                        not self.switching and self.model_id == target_id
                        and str(self.model_path) == str(target_path) and self.model_enabled):
                    return "already_loading"
                raise ValueError("声音正在准备或切换中，请等待当前操作完成。")
            if (self.pending is not None or self.running_number is not None
                    or self.export_number is not None or self.probe_number is not None
                    or self.audio.active):
                raise ValueError("请先停止当前朗读、导出或预估，再加载声音。")
            self.model_enabled = True
            self.ready = False
            self.last_load_error = None
            if self.loaded_model_id is not None and (
                    target_id != self.model_id or str(target_path) != str(self.model_path)):
                self.switching = True
                self.loading = True
                self._switch_target = (target_id, target_path)
                self.condition.notify()
                return "switching"
            self.model_id = target_id
            self.model_path = target_path
            if model_path is not None:
                if explicit_path:
                    self._explicit_model_path = True
                else:
                    self._one_shot_model_path = target_path
            self.loading = True
            self.restart_pending = True
            self.condition.notify()
            return "loading"

    def set_model_enabled(self, enabled):
        with self.condition:
            if (self.closed or self.loading or self.switching or self.restart_pending
                    or self.pending is not None or self.running_number is not None
                    or self.export_number is not None or self.probe_number is not None or self.audio.active):
                raise ValueError("请等声音准备完成，或停止当前任务后再切换模型。")
            if not self.thread.is_alive():
                raise ValueError("声音工作线程已停止，请退出程序后重新打开。")
            self.model_enabled = enabled
            self.ready = False
            self.last_load_error = None
            if enabled and not self._explicit_model_path:
                self.model_path = model_directory(self.model_id)
            self.restart_pending = True
            self.condition.notify()

    def switch_model(self, target_model_id: str, target_model_path: Path | None = None, *, enable_if_disabled: bool = False):
        target_id = resolve_model_id(target_model_id)
        target_path = Path(target_model_path) if target_model_path is not None else model_directory(target_id)
        with self.condition:
            if (self.closed or self.loading or self.switching or self.restart_pending
                    or self.pending is not None or self.running_number is not None
                    or self.export_number is not None or self.probe_number is not None or self.audio.active):
                raise ValueError("请先停止当前任务，再切换语音模型。")
            if not self.thread.is_alive():
                raise ValueError("声音工作线程已停止，请退出程序后重新打开。")
            if not self.model_enabled and not enable_if_disabled:
                self.model_id = target_id
                self.model_path = target_path
                self.events.put(("model_switched", (target_id, False)))
                return
            self.model_enabled = True
            self.ready = False
            self.last_load_error = None
            self.switching = True
            self.loading = True
            self._switch_target = (target_id, target_path)
            self.condition.notify()

    def restart(self):
        with self.condition:
            if not self.model_enabled:
                raise ValueError("请先在设置中开启语音模型。")
            if self.closed:
                raise ValueError("程序正在退出。")
            if self.loading or self.switching:
                raise ValueError("声音正在准备中，请等待当前准备完成。")
            if not self.thread.is_alive():
                raise ValueError("声音工作线程已停止，请退出程序后重新打开。")
            if (self.pending is not None or self.running_number is not None
                    or self.export_number is not None or self.probe_number is not None
                    or self.audio.active):
                raise ValueError("请先停止当前朗读、导出或预估，再重新加载声音。")
            self.ready = False
            self.last_load_error = None
            if not self._explicit_model_path:
                self.model_path = model_directory(self.model_id)
            self.restart_pending = True
            self.condition.notify()

    def _active(self, number):
        with self.lock:
            return not self.closed and self.number == number

    def _playback_expired(self):
        with self.audio.lock:
            playing, number = self.audio.active and not self.audio.paused, self.audio.number
        if not playing or self.output.available:
            self.audio_missing_since = None
            return None
        if self.audio_missing_since is None or self.audio_missing_since[0] != number:
            self.audio_missing_since = (number, time.monotonic())
        if time.monotonic() - self.audio_missing_since[1] >= self.PLAYBACK_RECOVERY_SECONDS:
            return number
        return None

    def _open_stream(self, model, text, speaker, style, active):
        if isinstance(model, ModelClient):
            return model.stream(text, speaker, style, active=active, closing=lambda: self.closed)
        return model.stream(text, speaker, style, active=active)

    def _run_probe_request(self, model, request, np):
        started = time.perf_counter()
        if getattr(request, "encoded_probe", False):
            import io
            import soundfile as sf
            from mp3_export import MP3_ENCODING
            buffer = io.BytesIO()
            with sf.SoundFile(buffer, "w", 24000, 1, **MP3_ENCODING) as writer:
                self._render_parts(model, request, request.parts, np, writer, 0, started)
            elapsed = time.perf_counter()-started
            if self._active(request.number):
                size = buffer.getbuffer().nbytes
                buffer.seek(0)
                return elapsed, sf.info(buffer).duration, size
            return None
        audio_seconds = 0.0
        for part in request.parts:
            if not self._active(request.number):
                break
            iterator = self._open_stream(model, part, request.speaker, request.style,
                                         lambda: self._active(request.number))
            try:
                for wave, rate, metadata in iterator:
                    if not self._active(request.number):
                        break
                    check_generation_limit(metadata)
                    if rate != 24000:
                        raise RuntimeError(f"声音采样率与播放设备不匹配：{rate}")
                    wave = np.asarray(wave, dtype=np.float32).reshape(-1)
                    if not np.isfinite(wave).all():
                        raise RuntimeError("模型生成了无效声音，请重试。")
                    audio_seconds += len(wave) / rate
            finally:
                iterator.close()
        if self._active(request.number):
            return time.perf_counter()-started, audio_seconds
        return None

    def _finish_probe_request(self, number, result):
        with self.condition:
            active = not self.closed and self.number == number
            if getattr(self, "running_number", None) == number:
                self.running_number = None
            if getattr(self, "probe_number", None) == number:
                self.probe_number = None
            if result is not None and active:
                self.events.put(("probe_done", (number, *result)))
            else:
                self.events.put(("probe_cancelled", number))

    def _export_waves(self, model, request, part, np, active, depth=0):
        # Commit audio only after this segment succeeds. A failed attempt may
        # already have produced speech, so streaming it to MP3 would duplicate it.
        waves = []
        iterator = self._open_stream(model, part, request.speaker, request.style, active)
        failure = None
        try:
            for wave, rate, metadata in iterator:
                if not active():
                    return
                check_generation_limit(metadata)
                if rate != 24000:
                    raise ModelFailure("sample_rate")
                wave = np.asarray(wave, dtype=np.float32).reshape(-1)
                if not np.isfinite(wave).all():
                    raise ModelFailure("invalid_audio")
                waves.append((wave, 24000, {"volume": self.audio.get_volume()}))
        except ModelFailure as exc:
            if exc.code not in {"audio_stalled", "generation_limit", "cache_limit"} or not active():
                raise
            failure = exc
        finally:
            iterator.close()
        if failure is None:
            yield from waves
            return
        waves.clear()
        if depth >= 2 or len(part.strip()) < 2 or not model.available:
            raise failure
        if not request.probe:
            self.events.put(("export_retry", request.number))
        midpoint = len(part) // 2
        cuts = [m.end() for m in re.finditer(r"[。！？；，!?;\n]|\s+", part)
                if len(part)//4 <= m.end() <= 3*len(part)//4
                and part[:m.end()].strip() and part[m.end():].strip()]
        cut = min(cuts, key=lambda n: abs(n-midpoint), default=midpoint)
        for piece in (part[:cut], part[cut:]):
            if active() and piece.strip():
                yield from self._export_waves(model, request, piece, np, active, depth+1)

    def _render_parts(self, model, request, parts, np, writer, completed, started):
        from tempo import Tempo
        from loudness import SegmentLoudnessNormalizer, StreamingLoudnessMatcher
        active = lambda: self._active(request.number)
        total = sum(map(len, request.parts))
        last_activity = 0.0
        export_volume = self.audio.get_volume() if writer else None
        use_normalizer = bool(writer and not request.probe and len(parts) > 1)
        normalizer = SegmentLoudnessNormalizer(
            temp_dir=getattr(getattr(writer, "target", None), "parent", None)
        ) if use_normalizer else None
        matcher = StreamingLoudnessMatcher() if not writer else None
        try:
            for part in parts:
                if not active():
                    break
                if matcher is not None:
                    matcher.begin_segment()
                tempo = Tempo(request.speed)
                iterator = self._export_waves(model, request, part, np, active) if writer else self._open_stream(
                    model, part, request.speaker, request.style, active)
                try:
                    for wave, rate, metadata in iterator:
                        if not active():
                            break
                        check_generation_limit(metadata)
                        if rate != 24000:
                            raise ModelFailure("sample_rate")
                        wave = np.asarray(wave, dtype=np.float32).reshape(-1)
                        if not np.isfinite(wave).all():
                            raise ModelFailure("invalid_audio")
                        wave = tempo.process(wave)
                        if len(wave):
                            if writer:
                                scaled = apply_volume(wave, export_volume)
                                if normalizer is not None:
                                    normalizer.add_chunk(scaled)
                                else:
                                    writer.write(scaled)
                                now = time.perf_counter()
                                if not request.probe and now - last_activity >= .5:
                                    self.events.put(("export_activity", (
                                        request.number, completed, total)))
                                    last_activity = now
                            else:
                                out_chunk = matcher.process_chunk(wave)
                                if len(out_chunk):
                                    self.audio.put(request.number, out_chunk)
                        # Backpressure is independent of model IPC: the child waits
                        # for the next chunk request instead of queuing more audio.
                        while not writer and self.audio.seconds() > 8 and active():
                            if self._playback_expired() is not None:
                                raise AudioOutputError("Playback device did not recover")
                            with self.condition:
                                self.condition.wait(timeout=.05)
                finally:
                    iterator.close()
                if active():
                    tail = tempo.process(np.empty(0, dtype=np.float32), final=True)
                    if len(tail):
                        if writer:
                            scaled_tail = apply_volume(tail, export_volume)
                            if normalizer is not None:
                                normalizer.add_chunk(scaled_tail)
                            else:
                                writer.write(scaled_tail)
                        else:
                            out_tail = matcher.process_chunk(tail)
                            if len(out_tail):
                                self.audio.put(request.number, out_tail)
                    if normalizer is not None:
                        normalizer.end_segment()
                    if matcher is not None:
                        rem = matcher.finish_segment()
                        if len(rem):
                            self.audio.put(request.number, rem)
                    completed += len(part)
                    if writer and not request.probe:
                        elapsed = time.perf_counter() - started
                        eta = elapsed * (total-completed) / max(1, completed)
                        self.events.put(("export_progress", (request.number, completed, total, eta)))
            if normalizer is not None and active():
                normalizer.flush_to(writer, active=active)
        finally:
            if normalizer is not None:
                normalizer.close()
        return completed

    def _run(self):
        model = None
        try:
            from mp3_export import MP3Export, ExportCancelled
            import numpy as np
            model = self.model_factory(self.model_path)
            current_model_path = str(self.model_path)
            self.output = self.output_factory(self.events, self.audio.callback)
            with self.condition:
                load_requested = self.model_enabled
                if load_requested:
                    self.restart_pending = False
            while True:
                if load_requested:
                    self.ready = False
                    self.loading = True
                    self.last_load_error = None
                    if self._one_shot_model_path is not None:
                        self.model_path = self._one_shot_model_path
                        self._one_shot_model_path = None
                    elif not self._explicit_model_path:
                        self.model_path = model_directory(self.model_id)
                    if current_model_path != str(self.model_path):
                        try:
                            model.close()
                        except Exception:
                            pass
                        model = self.model_factory(self.model_path)
                        current_model_path = str(self.model_path)
                    self.events.put(("engine_loading", None))
                    try:
                        if model.start(active=lambda: not self.closed):
                            self.ready = True
                            self.loaded_model_id = self.model_id
                            self.last_load_error = None
                            self.events.put(("ready", ""))
                    except Exception as exc:
                        issue = describe_error(exc)
                        self.loaded_model_id = None
                        self.last_load_error = issue
                        self.events.put(("issue", issue))
                    finally:
                        self.loading = False
                    load_requested = False
                with self.condition:
                    woke = self.condition.wait_for(
                        lambda: self.closed or self.restart_pending or self._switch_target is not None or self.pending is not None, timeout=.25)
                    if self.closed:
                        break
                    if self._switch_target is not None:
                        target_id, target_path = self._switch_target
                        self._switch_target = None
                        prev_id, prev_path = self.model_id, self.model_path
                        prev_loaded = self.loaded_model_id
                        try:
                            model.close()
                        except ModelFailure as exc:
                            self.switching = False
                            self.loading = False
                            self.loaded_model_id = None
                            self.events.put(("model_switch_failed", (target_id, describe_error(exc))))
                            continue
                        self.loaded_model_id = None
                        self.events.put(("model_switching", target_id))
                        new_model = self.model_factory(target_path)
                        try:
                            if new_model.start(active=lambda: not self.closed):
                                model = new_model
                                self.model_id = target_id
                                self.model_path = target_path
                                current_model_path = str(target_path)
                                self.loaded_model_id = target_id
                                self.ready = True
                                self.switching = False
                                self.loading = False
                                self.events.put(("model_switched", (target_id, True)))
                                self.events.put(("ready", ""))
                            else:
                                new_model.close()
                                self.switching = False
                                self.loading = False
                        except Exception as exc:
                            try:
                                new_model.close()
                            except Exception:
                                pass
                            issue = describe_error(exc)
                            # Try once to recover previous working model if it differed
                            if prev_loaded and prev_id != target_id and not self.closed:
                                try:
                                    fallback = self.model_factory(prev_path)
                                    if fallback.start(active=lambda: not self.closed):
                                        model = fallback
                                        self.model_id = prev_id
                                        self.model_path = prev_path
                                        self.loaded_model_id = prev_id
                                        self.ready = True
                                        self.events.put(("ready", ""))
                                except Exception:
                                    pass
                            self.switching = False
                            self.loading = False
                            self.events.put(("model_switch_failed", (target_id, issue)))
                        continue
                    if self.restart_pending:
                        self.restart_pending = False
                        self.loading = self.model_enabled
                        if self._one_shot_model_path is None and not self._explicit_model_path:
                            self.model_path = model_directory(self.model_id)
                        try:
                            model.close()
                        except ModelFailure as exc:
                            self.loading = False
                            self.loaded_model_id = None
                            self.events.put(("issue", describe_error(exc)))
                            continue
                        self.loaded_model_id = None
                        if not self.model_enabled:
                            self.events.put(("model_disabled", None))
                        load_requested = self.model_enabled
                        continue
                    if woke:
                        request = self.pending
                        self.pending = None
                        self.running_number = request.number
                if not woke:
                    expired_number = self._playback_expired()
                    if expired_number is not None and self.stop(expected_number=expired_number):
                        self.events.put(("issue", describe_error(AudioOutputError())))
                    continue
                is_probe = request.probe
                started = time.perf_counter()
                completed = saved_chapters = 0
                exported = False
                probe_result = None
                try:
                    if not self.ready:
                        raise ModelFailure("worker_unavailable")
                    if is_probe:
                        probe_result = self._run_probe_request(model, request, np)
                    elif request.output:
                        # Only completed, explicitly requested MP3s survive.
                        # No resume manifest, source text or hidden audio is saved.
                        for chapter in request.plan.chapters:
                            if not self._active(request.number):
                                break
                            with MP3Export(chapter.target) as writer:
                                completed = self._render_parts(model, request, chapter.parts, np,
                                                               writer, completed, started)
                                if not self._active(request.number):
                                    raise ExportCancelled()
                                writer.commit(lambda: self._active(request.number))
                            saved_chapters += 1
                            if request.plan.chaptered:
                                self.events.put(("chapter_saved", (
                                    request.number, saved_chapters, len(request.plan.chapters))))
                        exported = completed == sum(map(len, request.parts)) and self._active(request.number)
                    else:
                        self.output.ensure_available(timeout=3)
                        self._render_parts(model, request, request.parts, np, None, completed, started)
                        if self._active(request.number):
                            self.audio.end(request.number)
                            self.events.put(("generated", (request.number, time.perf_counter()-started)))
                except ExportCancelled:
                    pass
                except Exception as exc:
                    if self.stop(expected_number=request.number):
                        issue = describe_error(exc, exporting=bool(request.output))
                        if request.output and issue.code == "audio_stalled":
                            issue = RuntimeIssue(issue.code, "模型在当前片段持续输出空白，拆短重试后仍无法完整生成。导出已停止，请缩短出错位置附近的文字后重试。")
                        if saved_chapters and request.plan.chaptered:
                            issue = RuntimeIssue(issue.code, issue.message + f" 已完成的 {saved_chapters} 个分章文件已保留。")
                        self.events.put(("issue", issue))
                finally:
                    if request.output:
                        with self.condition:
                            if self.export_number == request.number:
                                self.export_number = None
                        if exported:
                            self.events.put(("export_done", (request.number, str(request.output))))
                        else:
                            self.events.put(("export_cancelled", request.number))
                    request_number = request.number
                    request.parts.clear()
                    request = chapter = writer = None
                    if is_probe:
                        self._finish_probe_request(request_number, probe_result)
                    else:
                        with self.condition:
                            if self.running_number == request_number:
                                self.running_number = None
                    # A failed or unresponsive child is replaced once, without
                    # replaying failed text. Another load failure waits for the
                    # explicit recovery button rather than retrying forever.
                    if not model.available and not self.closed:
                        load_requested = self.model_enabled
                        self.ready = False
                        self.events.put(("status", "正在恢复本地声音，本次失败的任务不会自动重放…"))
        except Exception as exc:
            self.events.put(("issue", describe_error(exc)))
        finally:
            self.ready = False
            self.loading = False
            if model is not None:
                try:
                    model.close()
                except Exception as exc:
                    self.events.put(("issue", describe_error(exc)))
            if self.output is not None and not self.output.close():
                self.events.put(("issue", RuntimeIssue("audio_unavailable", "播放设备未能及时关闭，请退出后重开程序。")))
