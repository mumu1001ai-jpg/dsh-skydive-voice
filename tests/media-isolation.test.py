#!/usr/bin/env python3
"""Offline checks for the acoustic media-isolation pipeline.

These tests synthesize echo; they never open a microphone, speaker, or other
audio device.
"""

import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from media_isolation import (  # noqa: E402
    AecProcessor,
    FRAME_SAMPLES,
    LoopbackCapture,
    _select_loopback_info,
    SAMPLE_RATE,
    estimate_echo_delay_ms,
)


def rms(samples):
    return float(np.sqrt(np.mean(np.asarray(samples, dtype=np.float64) ** 2)))


def synthetic_pair(seconds=5, echo_delay_ms=70, seed=7):
    rng = np.random.default_rng(seed)
    total = SAMPLE_RATE * seconds
    x = rng.normal(0, 1, total)
    x = np.convolve(x, np.ones(7) / 7, mode="same")
    envelope = 0.15 + 0.85 * np.abs(
        np.sin(2 * np.pi * np.arange(total) / (SAMPLE_RATE * 0.23))
    ) ** 3
    far = (x * envelope / np.max(np.abs(x * envelope)) * 0.8).astype(np.float32)
    delay = int(SAMPLE_RATE * echo_delay_ms / 1000.0)
    echo = np.zeros(total, dtype=np.float32)
    echo[delay:] = far[:-delay] * 0.5
    near = (echo + rng.normal(0, 0.002, total)).astype(np.float32)
    return far, near, echo


def run_processor(far, near, *, gate, initial_delay_ms=0):
    processor = AecProcessor(initial_delay_ms=initial_delay_ms, gate_enabled=gate)
    output = []
    simulated_time = 10.0
    block = SAMPLE_RATE // 20
    for start in range(0, len(near) - block + 1, block):
        far_frames = [
            far[start + index * FRAME_SAMPLES:start + (index + 1) * FRAME_SAMPLES]
            for index in range(5)
        ]
        simulated_time += 0.05
        output.append(
            processor.process(
                near[start:start + block],
                far_frames,
                now=simulated_time,
            )
        )
    return processor, np.concatenate(output)


def test_echo_delay_estimation():
    far, near, _echo = synthetic_pair(seconds=2, echo_delay_ms=80)
    delay, confidence = estimate_echo_delay_ms(near, far)
    assert delay is not None and abs(delay - 80) <= 2, (delay, confidence)
    assert confidence > 0.8


def test_aec_reduces_echo_and_estimates_delay():
    far, near, _echo = synthetic_pair()
    processor, output = run_processor(far, near, gate=False)
    start = SAMPLE_RATE * 2
    reduction_db = 20 * np.log10(
        max(rms(near[start:len(output)]), 1e-9) / max(rms(output[start:]), 1e-9)
    )
    assert processor.delay_ms == 70, processor.delay_ms
    assert reduction_db > 15, round(reduction_db, 2)


def test_gate_removes_echo_only_segments():
    far, near, _echo = synthetic_pair()
    processor, output = run_processor(far, near, gate=True)
    start = SAMPLE_RATE * 2
    assert processor.status()["gatedFrames"] > 100
    assert rms(output[start:]) < 0.005, rms(output[start:])


def test_far_silence_preserves_near_voice():
    # A speech-like frequency-modulated tone passes WebRTC's noise
    # suppressor much better than white noise, so this checks the near-end
    # path rather than the noise suppressor itself.
    total = SAMPLE_RATE * 2
    time_axis = np.arange(total) / float(SAMPLE_RATE)
    frequency = 150.0 + 40.0 * np.sin(2 * np.pi * 2.0 * time_axis)
    near = (0.15 * np.sin(2 * np.pi * frequency * time_axis)).astype(np.float32)
    far = np.zeros(total, dtype=np.float32)
    processor, output = run_processor(far, near, gate=True)
    assert rms(output) > rms(near) * 0.5, (rms(output), rms(near))


def test_idle_loopback_does_not_block_recognition():
    capture = LoopbackCapture()
    started = time.monotonic()
    frames = capture.wait_frames(near_end_time=time.perf_counter(), count=5)
    elapsed = time.monotonic() - started
    assert len(frames) == 5 and all(not frame.any() for frame in frames)
    assert elapsed < 0.03, elapsed


def test_default_loopback_uses_multimedia_role_name():
    class FakePA:
        def get_loopback_device_info_generator(self):
            return iter([
                {"name": "耳机 (High Definition Audio Device) [Loopback]", "index": 21},
                {"name": "扬声器 (USBAudio2.0) [Loopback]", "index": 20},
            ])

        def get_default_wasapi_loopback(self):
            return {"name": "wrong-device", "index": 999}

    pa = FakePA()
    selected = _select_loopback_info(pa, "扬声器 (USBAudio2.0)")
    assert selected["index"] == 20, selected
    selected = _select_loopback_info(pa, "耳机 (High Definition Audio Device)")
    assert selected["index"] == 21, selected
    assert _select_loopback_info(pa, None)["index"] == 999


def test_reference_freshness_and_settling_status():
    capture = LoopbackCapture(follow_default=False)
    capture._closed = False
    capture._stream = object()
    capture._device = {"name": "test loopback", "index": 20}
    capture._rate = 48000
    capture._settle_until = time.monotonic() - 1.0
    with capture._condition:
        capture._frames.append((time.perf_counter(), np.zeros(160, dtype=np.int16)))
    status = capture.status()
    assert status["referenceFresh"] is True
    assert status["settling"] is False
    with capture._condition:
        capture._frames.clear()
        capture._frames.append((time.perf_counter() - 0.2, np.zeros(160, dtype=np.int16)))
    assert capture.status()["referenceFresh"] is False
    capture._settle_until = time.monotonic() + 1.0
    with capture._condition:
        capture._frames.clear()
        capture._frames.append((time.perf_counter(), np.zeros(160, dtype=np.int16)))
    assert capture.status()["settling"] is True


def test_default_device_change_triggers_rebind():
    capture = LoopbackCapture(follow_default=True)
    capture._closed = False
    capture._stream = object()
    capture._current_default_id = "endpoint-headphone"
    calls = []

    def fake_close():
        calls.append("close")

    def fake_open(*, default_name=None, default_id=None):
        calls.append((default_name, default_id))
        capture._current_default_id = default_id
        capture._stream = object()

    with (
        patch.object(capture, "_close_stream_locked", side_effect=fake_close),
        patch.object(capture, "_open_stream_locked", side_effect=fake_open),
        patch(
            "media_isolation._default_render_identity",
            return_value=("endpoint-speaker", "扬声器 (USBAudio2.0)"),
        ),
    ):
        assert capture._follow_default_once() is True
        assert capture._switch_count == 1
        assert calls == ["close", ("扬声器 (USBAudio2.0)", "endpoint-speaker")]
        assert capture._follow_default_once() is False


def main():
    test_echo_delay_estimation()
    test_aec_reduces_echo_and_estimates_delay()
    test_gate_removes_echo_only_segments()
    test_far_silence_preserves_near_voice()
    test_idle_loopback_does_not_block_recognition()
    test_default_loopback_uses_multimedia_role_name()
    test_reference_freshness_and_settling_status()
    test_default_device_change_triggers_rebind()
    print(
        "media isolation tests passed: echo delay, AEC reduction, gate, near-voice passthrough, "
        "idle loopback, default-device follow"
    )


if __name__ == "__main__":
    main()
