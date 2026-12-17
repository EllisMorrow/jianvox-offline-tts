"""Pure-NumPy loudness measurement and segment-level stabilization for 24 kHz speech.

Implements:
1. ITU-R BS.1770-4 K-weighting + gated Integrated LUFS at 24 kHz (zero extra dependencies).
2. Clipping-safe median-reference constant-gain solver (inspired by HAW Hamburg long-form TTS).
3. Disk-backed two-pass SegmentLoudnessNormalizer for MP3 export (constant RAM even for 1M chars).
4. Conservative stateful StreamingLoudnessMatcher for low-latency live playback.
"""
from __future__ import annotations

import math
import tempfile
import numpy as np

SAMPLE_RATE = 24000
MAX_CORRECTION_DB = 4.0
STREAM_MAX_CORRECTION_DB = 4.0
MIN_VALID_SECONDS = 0.5
CEILING_DBFS = -1.0
CEILING_LINEAR = 10.0 ** (CEILING_DBFS / 20.0)  # ~0.89125


def _biquad_24k_k_weighting():
    """Exact ITU-R BS.1770-4 Stage 1 (pre-filter) & Stage 2 (RLB high-pass) coefficients for 24 kHz."""
    fs = float(SAMPLE_RATE)

    # Stage 1: High-shelf pre-filter (+4 dB above ~1681.97 Hz)
    f0 = 1681.974450955533
    G = 3.999843853973347
    Q = 0.7071752369554196
    K = math.tan(math.pi * f0 / fs)
    Vh = 10.0 ** (G / 20.0)
    Vb = Vh ** 0.4996667741545416
    a0 = 1.0 + K / Q + K * K
    b1 = np.array([(Vh + Vb * K / Q + K * K) / a0,
                   2.0 * (K * K - Vh) / a0,
                   (Vh - Vb * K / Q + K * K) / a0], dtype=np.float64)
    a1 = np.array([1.0,
                   2.0 * (K * K - 1.0) / a0,
                   (1.0 - K / Q + K * K) / a0], dtype=np.float64)

    # Stage 2: High-pass RLB weighting (~38.135 Hz)
    f0_hp = 38.13547087602444
    Q_hp = 0.5003270373238773
    K_hp = math.tan(math.pi * f0_hp / fs)
    a0_hp = 1.0 + K_hp / Q_hp + K_hp * K_hp
    b2 = np.array([1.0 / a0_hp, -2.0 / a0_hp, 1.0 / a0_hp], dtype=np.float64)
    a2 = np.array([1.0,
                   2.0 * (K_hp * K_hp - 1.0) / a0_hp,
                   (1.0 - K_hp / Q_hp + K_hp * K_hp) / a0_hp], dtype=np.float64)
    return (b1, a1), (b2, a2)


_STAGE1, _STAGE2 = _biquad_24k_k_weighting()


def _apply_biquad(x: np.ndarray, b: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Direct Form II Transposed biquad filter in pure NumPy/Python."""
    x64 = np.asarray(x, dtype=np.float64)
    if len(x64) == 0:
        return x64
    # Vectorized FFT-based IIR? For 24 kHz speech segments (~2-20s), scipy isn't guaranteed in GUI venv,
    # so we use fast frequency-domain H(e^jw) multiplication for blocks >= 512 samples!
    n = len(x64)
    # Pad by 256 samples to avoid circular wraparound of the short IIR impulse response (~30 samples at 24kHz)
    nfft = 1 << (n + 256 - 1).bit_length()
    w = np.fft.rfftfreq(nfft, d=1.0) * (2.0 * math.pi)
    ejw1 = np.exp(-1j * w)
    ejw2 = ejw1 * ejw1
    H = (b[0] + b[1] * ejw1 + b[2] * ejw2) / (a[0] + a[1] * ejw1 + a[2] * ejw2)
    X = np.fft.rfft(x64, n=nfft)
    y = np.fft.irfft(X * H, n=nfft)[:n]
    return y


def k_weight(wave: np.ndarray) -> np.ndarray:
    """Apply ITU-R BS.1770 K-weighting at 24 kHz."""
    y = _apply_biquad(wave, *_STAGE1)
    return _apply_biquad(y, *_STAGE2)


def measure_lufs(wave: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
    """Measure gated Integrated LUFS (ITU-R BS.1770-4) for a mono float32 waveform.

    Returns -inf if the waveform is empty or effectively silent.
    """
    x = np.asarray(wave, dtype=np.float64).reshape(-1)
    if len(x) < int(sample_rate * 0.05):
        return float("-inf")
    kw = k_weight(x)
    # 400 ms blocks with 75% overlap (100 ms hop) per ITU-R BS.1770-4
    block = int(round(sample_rate * 0.4))
    hop = int(round(sample_rate * 0.1))
    if len(kw) < block:
        ms = float(np.mean(kw * kw))
        return -0.691 + 10.0 * math.log10(ms) if ms > 1e-12 else float("-inf")

    # Compute mean-square energy per overlapping 400 ms block
    n_blocks = 1 + (len(kw) - block) // hop
    sq = kw * kw
    csum = np.concatenate(([0.0], np.cumsum(sq)))
    starts = np.arange(n_blocks) * hop
    block_ms = (csum[starts + block] - csum[starts]) / block

    # Absolute gate: -70 LUFS
    valid_abs = block_ms > 10.0 ** ((-70.0 + 0.691) / 10.0)
    if not np.any(valid_abs):
        return float("-inf")
    ungated_ms = float(np.mean(block_ms[valid_abs]))
    if ungated_ms <= 1e-12:
        return float("-inf")
    ungated_lufs = -0.691 + 10.0 * math.log10(ungated_ms)

    # Relative gate: -10 LU below ungated loudness
    rel_thresh_ms = 10.0 ** ((ungated_lufs - 10.0 + 0.691) / 10.0)
    valid_rel = valid_abs & (block_ms >= rel_thresh_ms)
    if not np.any(valid_rel):
        return ungated_lufs
    gated_ms = float(np.mean(block_ms[valid_rel]))
    return -0.691 + 10.0 * math.log10(gated_ms) if gated_ms > 1e-12 else float("-inf")


def compute_segment_gains(
    lufs_list: list[float],
    peak_list: list[float],
    *,
    max_correction_db: float = MAX_CORRECTION_DB,
    ceiling_linear: float = CEILING_LINEAR,
) -> tuple[list[float], float]:
    """Compute clipping-safe constant linear gains for each segment using median LUFS reference.

    Returns (linear_gains, effective_target_lufs).
    """
    n = len(lufs_list)
    if n == 0:
        return [], float("-inf")

    valid_idx = [i for i in range(n) if math.isfinite(lufs_list[i]) and lufs_list[i] > -60.0 and peak_list[i] > 1e-4]
    if len(valid_idx) <= 1:
        return [1.0] * n, (lufs_list[valid_idx[0]] if valid_idx else float("-inf"))

    target_lufs = float(np.median([lufs_list[i] for i in valid_idx]))

    # Check if any segment would clip above ceiling_linear at target_lufs;
    # lower the shared target_lufs by at most 3.0 dB so a single extreme-peak outlier
    # cannot crush the entire document's loudness; individual outliers are peak-capped below.
    ceiling_db = 20.0 * math.log10(ceiling_linear)
    safe_target = target_lufs
    for i in valid_idx:
        peak_db = 20.0 * math.log10(max(peak_list[i], 1e-9))
        max_gain_db = ceiling_db - peak_db
        desired_gain_db = max(-max_correction_db, min(max_correction_db, target_lufs - lufs_list[i]))
        if desired_gain_db > max_gain_db:
            safe_target = min(safe_target, max(target_lufs - 3.0, lufs_list[i] + max_gain_db))

    gains = []
    for i in range(n):
        if i not in valid_idx:
            gains.append(1.0)
            continue
        gain_db = max(-max_correction_db, min(max_correction_db, safe_target - lufs_list[i]))
        gain = 10.0 ** (gain_db / 20.0)
        if peak_list[i] * gain > ceiling_linear:
            gain = ceiling_linear / peak_list[i]
        gains.append(float(gain))
    return gains, float(safe_target)


class SegmentLoudnessNormalizer:
    """Disk-backed two-pass segment loudness normalizer for MP3 export.

    Writes float32 PCM to an OS-cleaned TemporaryFile during synthesis (zero RAM growth),
    then applies one constant clipping-safe gain per independent generated segment on flush.
    """

    def __init__(self, temp_dir=None):
        self._temp = tempfile.TemporaryFile(mode="w+b", prefix=".jianvox-pcm-", dir=temp_dir)
        self._segments: list[tuple[int, int, float, float]] = []  # (byte_offset, sample_count, lufs, peak)
        self._current_chunks: list[np.ndarray] = []
        self._byte_offset = 0

    def add_chunk(self, wave: np.ndarray):
        arr = np.asarray(wave, dtype=np.float32).reshape(-1)
        if len(arr):
            self._current_chunks.append(arr)

    def end_segment(self):
        if not self._current_chunks:
            return
        seg = np.concatenate(self._current_chunks) if len(self._current_chunks) > 1 else self._current_chunks[0]
        self._current_chunks.clear()
        lufs = measure_lufs(seg) if len(seg) >= int(SAMPLE_RATE * MIN_VALID_SECONDS) else float("-inf")
        peak = float(np.max(np.abs(seg))) if len(seg) else 0.0
        raw = seg.astype(np.float32, copy=False).tobytes()
        self._temp.write(raw)
        self._segments.append((self._byte_offset, len(seg), lufs, peak))
        self._byte_offset += len(raw)

    def flush_to(self, writer, active=None, block_samples: int = 24000 * 4) -> tuple[list[float], float]:
        """Apply constant per-segment gains and stream balanced PCM into `writer.write()`."""
        self.end_segment()
        if not self._segments:
            return [], float("-inf")
        lufs_list = [s[2] for s in self._segments]
        peak_list = [s[3] for s in self._segments]
        gains, target_lufs = compute_segment_gains(lufs_list, peak_list)

        self._temp.seek(0)
        for (byte_offset, sample_count, _lufs, _peak), gain in zip(self._segments, gains):
            self._temp.seek(byte_offset)
            remaining = sample_count
            while remaining > 0:
                if active is not None and not active():
                    return gains, target_lufs
                n = min(remaining, block_samples)
                raw = self._temp.read(n * 4)
                if not raw:
                    break
                block = np.frombuffer(raw, dtype=np.float32)
                if abs(gain - 1.0) > 1e-4:
                    block = np.clip(block * gain, -1.0, 1.0)
                writer.write(block)
                remaining -= len(block)
        return gains, target_lufs

    def close(self):
        self._current_chunks.clear()
        if self._temp is not None:
            try:
                self._temp.close()
            finally:
                self._temp = None


class StreamingLoudnessMatcher:
    """Conservative, stateful loudness matcher for real-time streaming playback.

    - Segment 1 plays at unity gain (1.0) with ZERO added first-audio latency while establishing
      the reference LUFS.
    - Subsequent segments pre-buffer their first ~0.6s (while previous audio is already playing in
      AudioBuffer), apply a damped initial gain (50%, capped at +-2.5 dB) to avoid over-attenuation
      from loud opening words/numbers, then once >= 2.5s of audio has naturally arrived (zero
      forced wait) refine once via a smooth 0.4s cosine ramp to the final constant gain (+-4 dB).
    """

    PREBUFFER_SAMPLES = int(SAMPLE_RATE * 0.6)
    REFINE_SAMPLES = int(SAMPLE_RATE * 2.5)
    RAMP_SAMPLES = int(SAMPLE_RATE * 0.4)

    def __init__(self, *, max_correction_db: float = STREAM_MAX_CORRECTION_DB, init_damping: float = 0.5):
        self.max_correction_db = max_correction_db
        self.init_damping = init_damping
        self._history_lufs: list[float] = []
        self._seg_buf: list[np.ndarray] = []
        self._seg_samples = 0
        self._prebuf: list[np.ndarray] = []
        self._prebuf_samples = 0
        self._seg_gain = 1.0
        self._resolved = True
        self._refined = True
        self._ramp_from = 1.0
        self._ramp_to = 1.0
        self._ramp_pos = self.RAMP_SAMPLES

    @property
    def reference_lufs(self) -> float | None:
        if not self._history_lufs:
            return None
        return float(np.median(self._history_lufs[-8:]))

    def begin_segment(self):
        self._seg_buf.clear()
        self._seg_samples = 0
        self._prebuf.clear()
        self._prebuf_samples = 0
        self._seg_gain = 1.0
        self._ramp_from = 1.0
        self._ramp_to = 1.0
        self._ramp_pos = self.RAMP_SAMPLES
        has_ref = self.reference_lufs is not None
        self._resolved = not has_ref
        self._refined = not has_ref

    def _safe_gain(self, lufs: float, peak: float, ref: float, *, damping: float = 1.0, max_db: float | None = None) -> float:
        limit = self.max_correction_db if max_db is None else max_db
        if not (math.isfinite(lufs) and lufs > -55.0 and peak > 1e-3):
            return 1.0
        gain_db = max(-limit, min(limit, (ref - lufs) * damping))
        gain = 10.0 ** (gain_db / 20.0)
        if peak * gain > CEILING_LINEAR:
            gain = CEILING_LINEAR / peak
        return float(gain)

    def _apply_gain(self, x: np.ndarray) -> np.ndarray:
        if self._ramp_pos < self.RAMP_SAMPLES:
            n = len(x)
            k = min(n, self.RAMP_SAMPLES - self._ramp_pos)
            t = np.linspace(self._ramp_pos, self._ramp_pos + k, k, endpoint=False, dtype=np.float32) / self.RAMP_SAMPLES
            alpha = 0.5 - 0.5 * np.cos(np.pi * t)
            g = self._ramp_from + (self._ramp_to - self._ramp_from) * alpha
            out = x.copy()
            out[:k] = np.clip(out[:k] * g, -1.0, 1.0)
            if k < n:
                out[k:] = np.clip(out[k:] * self._ramp_to, -1.0, 1.0)
            self._ramp_pos += k
            self._seg_gain = self._ramp_to if self._ramp_pos >= self.RAMP_SAMPLES else float(g[-1])
            return out
        if abs(self._seg_gain - 1.0) > 1e-4:
            return np.clip(x * self._seg_gain, -1.0, 1.0)
        return x

    def _resolve_prebuf(self) -> np.ndarray:
        if not self._prebuf:
            self._resolved = True
            return np.empty(0, dtype=np.float32)
        joined = np.concatenate(self._prebuf) if len(self._prebuf) > 1 else self._prebuf[0]
        self._prebuf.clear()
        self._prebuf_samples = 0
        ref = self.reference_lufs
        if ref is not None and len(joined) >= int(SAMPLE_RATE * MIN_VALID_SECONDS):
            lufs = measure_lufs(joined)
            peak = float(np.max(np.abs(joined)))
            self._seg_gain = self._safe_gain(
                lufs, peak, ref, damping=self.init_damping, max_db=min(2.5, self.max_correction_db)
            )
        self._resolved = True
        return self._apply_gain(joined)

    def process_chunk(self, wave: np.ndarray) -> np.ndarray:
        x = np.asarray(wave, dtype=np.float32).reshape(-1)
        if len(x) == 0:
            return x
        self._seg_buf.append(x)
        self._seg_samples += len(x)
        if not self._resolved:
            self._prebuf.append(x)
            self._prebuf_samples += len(x)
            if self._prebuf_samples < self.PREBUFFER_SAMPLES:
                return np.empty(0, dtype=np.float32)
            return self._resolve_prebuf()
        if not self._refined and self._seg_samples >= self.REFINE_SAMPLES:
            ref = self.reference_lufs
            joined = np.concatenate(self._seg_buf) if len(self._seg_buf) > 1 else self._seg_buf[0]
            lufs = measure_lufs(joined)
            peak = float(np.max(np.abs(joined)))
            target_gain = self._safe_gain(lufs, peak, ref, damping=1.0, max_db=self.max_correction_db)
            self._refined = True
            if abs(20.0 * math.log10(max(target_gain, 1e-6) / max(self._seg_gain, 1e-6))) >= 0.4:
                self._ramp_from = self._seg_gain
                self._ramp_to = target_gain
                self._ramp_pos = 0
        return self._apply_gain(x)

    def finish_segment(self) -> np.ndarray:
        """Flush any remaining pre-buffered audio (for short segments < 0.6s) and update history."""
        rem = self._resolve_prebuf() if not self._resolved else np.empty(0, dtype=np.float32)
        if self._seg_buf:
            joined = np.concatenate(self._seg_buf) if len(self._seg_buf) > 1 else self._seg_buf[0]
            if len(joined) >= int(SAMPLE_RATE * MIN_VALID_SECONDS):
                lufs = measure_lufs(joined)
                if math.isfinite(lufs) and lufs > -55.0:
                    self._history_lufs.append(lufs)
        self._seg_buf.clear()
        return rem

    def end_segment(self):
        self.finish_segment()
