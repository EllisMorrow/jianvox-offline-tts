"""Unit and regression tests for pure-NumPy LUFS loudness stabilization."""
import math
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import loudness


def _tone(seconds=2.0, freq=440.0, amp=0.1, sr=24000):
    t = np.arange(int(seconds * sr), dtype=np.float32) / sr
    return (amp * np.sin(2.0 * math.pi * freq * t)).astype(np.float32)


def test_measure_lufs_scaling_and_silence():
    assert loudness.measure_lufs(np.zeros(24000, dtype=np.float32)) == float("-inf")
    w1 = _tone(2.0, 1000.0, amp=0.1)
    w2 = _tone(2.0, 1000.0, amp=0.2)  # +6.02 dB
    l1 = loudness.measure_lufs(w1)
    l2 = loudness.measure_lufs(w2)
    assert math.isfinite(l1) and math.isfinite(l2)
    assert abs((l2 - l1) - 6.0206) < 0.1


def test_compute_segment_gains_median_and_clipping_safe():
    # 4 segments within +-4 dB of median (-25.5 LUFS)
    lufs = [-29.0, -26.0, -25.0, -22.0]
    peaks = [0.20, 0.35, 0.40, 0.65]
    gains, target = loudness.compute_segment_gains(lufs, peaks)
    # Median is -25.5 LUFS; none should clip above CEILING_LINEAR
    for l_val, p_val, g in zip(lufs, peaks, gains):
        assert p_val * g <= loudness.CEILING_LINEAR + 1e-4
        adjusted = l_val + 20.0 * math.log10(g)
        assert abs(adjusted - target) < 0.05

    # Outlier beyond +-4 dB is clamped to MAX_CORRECTION_DB (4.0 dB)
    gains_clamped, target2 = loudness.compute_segment_gains([-32.0, -25.0, -25.0], [0.1, 0.3, 0.3])
    assert abs(20.0 * math.log10(gains_clamped[0]) - loudness.MAX_CORRECTION_DB) < 0.05


def test_segment_normalizer_preserves_internal_dynamics(tmp_path):
    # Segment 1 has quiet first half and loud second half (2:1 ratio)
    seg1 = np.concatenate([_tone(1.0, 500.0, 0.05), _tone(1.0, 500.0, 0.10)])
    # Segment 2 is ~6 dB louder overall (within +-4 dB per segment around midpoint)
    seg2 = _tone(2.0, 500.0, 0.16)

    norm = loudness.SegmentLoudnessNormalizer(temp_dir=tmp_path)
    norm.add_chunk(seg1)
    norm.end_segment()
    norm.add_chunk(seg2)
    norm.end_segment()

    written = []
    class FakeWriter:
        def write(self, block):
            written.append(block.copy())

    gains, _ = norm.flush_to(FakeWriter())
    norm.close()
    assert len(gains) == 2
    out = np.concatenate(written)
    out1, out2 = out[:len(seg1)], out[len(seg1):]
    # Segment 1 internal ratio (loud half / quiet half) must remain exactly 2.0
    ratio_before = float(np.max(np.abs(seg1[24000:])) / np.max(np.abs(seg1[:24000])))
    ratio_after = float(np.max(np.abs(out1[24000:])) / np.max(np.abs(out1[:24000])))
    assert abs(ratio_before - ratio_after) < 1e-3
    # Inter-segment LUFS difference must be < 0.15 LU
    assert abs(loudness.measure_lufs(out1) - loudness.measure_lufs(out2)) < 0.15


def test_streaming_matcher_zero_latency_and_convergence():
    m = loudness.StreamingLoudnessMatcher()
    # Segment 1 at amp=0.10 plays at unity gain (1.0)
    m.begin_segment()
    s1 = _tone(2.0, 600.0, 0.10)
    out1 = m.process_chunk(s1)
    assert np.allclose(out1, s1)
    m.end_segment()

    # Segment 2 at amp=0.15 (+3.5 dB, within +-4 dB limit) should converge after 2.5s refinement
    m.begin_segment()
    chunks = [_tone(0.4, 600.0, 0.15) for _ in range(10)]
    outs = [m.process_chunk(c) for c in chunks]
    rem = m.finish_segment()
    if len(rem):
        outs.append(rem)
    # Tail chunks after 2.5s refinement + 0.4s ramp should closely match segment 1's loudness
    l1 = loudness.measure_lufs(out1)
    l2_tail = loudness.measure_lufs(np.concatenate(outs[8:]))
    assert abs(l2_tail - l1) < 0.5
