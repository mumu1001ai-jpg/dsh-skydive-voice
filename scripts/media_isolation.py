"""Acoustic media isolation for the Skydive voice service.

The microphone picks up whatever comes out of the speakers.  A wake phrase
alone cannot prevent song lyrics from being recognized as input, and the user
asked to keep voice commands wake-free while media is playing.  This module
therefore processes the microphone signal with a WebRTC echo canceller and the
system-output loopback as the far-end reference.

The system audio is fed into the canceller as a reference, then discarded.
It is never transcribed, saved, or sent to the model.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

import numpy as np

SAMPLE_RATE = 16000
FRAME_SAMPLES = 160
FRAME_MS = 10
REFERENCE_FRESH_SECONDS = 0.06
REFERENCE_SETTLE_SECONDS = 1.0

_COM_THREAD = threading.local()


class MediaIsolationError(RuntimeError):
    """The audio path for media isolation could not be initialized."""


def _rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def _lowpass(n_taps: int, cutoff_hz: float, sample_rate: int) -> np.ndarray:
    """Small windowed-sinc low-pass filter (keeps the module scipy-free)."""
    n = np.arange(n_taps, dtype=np.float64) - (n_taps - 1) / 2.0
    fc = cutoff_hz / float(sample_rate)
    coeffs = np.sinc(2.0 * fc * n)
    coeffs *= np.hamming(n_taps)
    return (coeffs / np.sum(coeffs)).astype(np.float32)


def _ensure_com_initialized() -> None:
    """Initialize COM once for the current thread when pycaw is queried."""
    if getattr(_COM_THREAD, "attempted", False):
        return
    _COM_THREAD.attempted = True
    try:
        import comtypes

        comtypes.CoInitialize()
        _COM_THREAD.initialized = True
    except Exception:
        _COM_THREAD.initialized = False


def _uninitialize_com_thread() -> None:
    if not getattr(_COM_THREAD, "initialized", False):
        return
    try:
        import comtypes

        comtypes.CoUninitialize()
    except Exception:
        pass
    _COM_THREAD.initialized = False


def _default_render_identity() -> tuple[str | None, str | None]:
    """Return the Windows multimedia-role render endpoint id and friendly name."""
    _ensure_com_initialized()
    from pycaw.utils import AudioUtilities

    speakers = AudioUtilities.GetSpeakers()
    endpoint_id = str(getattr(speakers, "id", "") or "").strip() or None
    name = str(getattr(speakers, "FriendlyName", "") or "").strip() or None
    return endpoint_id, name


def _select_loopback_info(pa: Any, default_name: str | None) -> dict[str, Any]:
    """Map the multimedia-role default endpoint to its WASAPI loopback device.

    PyAudioWPatch and pycaw can resolve different Windows default-device roles
    (console vs. multimedia).  The voice media monitor and the broadcast app
    both use the multimedia default, so the reference must be selected from
    that endpoint rather than trusting PyAudio's own default.
    """
    target = str(default_name or "").strip().casefold()
    if target:
        candidates = list(pa.get_loopback_device_info_generator())
        exact = f"{target} [loopback]"
        for info in candidates:
            if str(info.get("name", "")).strip().casefold() == exact:
                return info
        for info in candidates:
            name = str(info.get("name", "")).strip().casefold()
            if name.startswith(f"{target} (") or name.startswith(f"{target} ["):
                return info
    return pa.get_default_wasapi_loopback()


def estimate_echo_delay_ms(
    near: np.ndarray,
    far: np.ndarray,
    *,
    max_delay_ms: float = 300.0,
    downsample: int = 8,
) -> tuple[int | None, float]:
    """Estimate the continuation delay (near delayed relative to far).

    Both arrays are 16 kHz mono and approximately time-aligned by capture
    timestamps.  The result is used as a hint for WebRTC AEC's stream delay.
    Returns ``(delay_ms, confidence)``; ``delay_ms`` is ``None`` when the
    correlation peak is not credible.
    """
    near = np.asarray(near, dtype=np.float32)
    far = np.asarray(far, dtype=np.float32)
    n = min(len(near), len(far))
    if n < SAMPLE_RATE // 2 or downsample < 1:
        return None, 0.0
    n -= n % downsample
    near_ds = near[:n].reshape(-1, downsample).mean(axis=1).astype(np.float32)
    far_ds = far[:n].reshape(-1, downsample).mean(axis=1).astype(np.float32)
    near_ds -= float(np.mean(near_ds))
    far_ds -= float(np.mean(far_ds))
    if _rms(near_ds) < 1e-5 or _rms(far_ds) < 1e-5:
        return None, 0.0
    rate_ds = SAMPLE_RATE / float(downsample)
    max_lag = max(1, min(len(far_ds) // 2, int(round(max_delay_ms * rate_ds / 1000.0))))
    best_lag = 0
    best_score = -1.0
    for lag in range(max_lag + 1):
        a = near_ds[lag:]
        b = far_ds[:len(a)]
        denom = float(np.sqrt(np.dot(a, a) * np.dot(b, b)))
        if denom <= 1e-9:
            continue
        score = float(np.dot(a, b) / denom)
        if score > best_score:
            best_score = score
            best_lag = lag
    if best_score < 0.25:
        return None, round(best_score, 3)
    return int(round(best_lag * 1000.0 / rate_ds)), round(best_score, 3)


class AecProcessor:
    """WebRTC AEC with delay estimation and an optional residual-echo gate."""

    def __init__(
        self,
        *,
        initial_delay_ms: int = 40,
        gate_enabled: bool = True,
        gate_ratio: float = 0.06,
        gate_floor: float = 0.0025,
        media_floor: float = 0.006,
        delay_history_frames: int = 160,
    ) -> None:
        from aec_audio_processing import AudioProcessor

        self._aec = AudioProcessor(
            enable_aec=True,
            enable_ns=True,
            enable_agc=False,
            enable_vad=False,
        )
        self._aec.set_stream_format(SAMPLE_RATE, 1, SAMPLE_RATE, 1)
        self._aec.set_reverse_stream_format(SAMPLE_RATE, 1)
        self._aec.set_stream_delay(int(initial_delay_ms))
        self._stream_delay_ms = int(initial_delay_ms)
        self._gate_enabled = bool(gate_enabled)
        self._gate_ratio = float(gate_ratio)
        self._gate_floor = float(gate_floor)
        self._media_floor = float(media_floor)
        self._near_history: deque[np.ndarray] = deque(maxlen=delay_history_frames)
        self._far_history: deque[np.ndarray] = deque(maxlen=delay_history_frames)
        self._last_delay_update = 0.0
        self._delay_confidence = 0.0
        self._frames = 0
        self._gated_frames = 0
        self._last_far_rms = 0.0
        self._last_out_rms = 0.0
        self._closed = False
        self._error: str | None = None

    # ------------------------------------------------------------------ status
    @property
    def delay_ms(self) -> int:
        return self._stream_delay_ms

    @property
    def delay_confidence(self) -> float:
        return self._delay_confidence

    @property
    def gate_enabled(self) -> bool:
        return self._gate_enabled

    def status(self) -> dict[str, Any]:
        return {
            "engine": "webrtc-aec3",
            "frames": self._frames,
            "gatedFrames": self._gated_frames,
            "delayMs": self._stream_delay_ms,
            "delayConfidence": round(self._delay_confidence, 3),
            "gate": self._gate_enabled,
            "gateRatio": self._gate_ratio,
            "lastFarRms": round(self._last_far_rms, 4),
            "lastOutRms": round(self._last_out_rms, 4),
            "error": self._error,
        }

    # --------------------------------------------------------------- processing
    def process(
        self,
        near: np.ndarray,
        far_frames: list[np.ndarray],
        *,
        now: float | None = None,
    ) -> np.ndarray:
        """Cancel echo from a 16 kHz near-end block.

        ``near`` is float32 in [-1, 1], normally 800 samples (50 ms).
        ``far_frames`` are 10 ms int16/float arrays that correspond to the
        near-end frames; missing frames are replaced with silence.
        """
        if self._closed:
            return np.asarray(near, dtype=np.float32)
        near_arr = np.asarray(near, dtype=np.float32).reshape(-1)
        if near_arr.size == 0:
            return near_arr
        # The recognizer expects fixed 50 ms blocks.  Keep the contract even if
        # a device delivered a short final block by padding internally.
        residual = near_arr.size % FRAME_SAMPLES
        if residual:
            near_arr = np.concatenate(
                [near_arr, np.zeros(FRAME_SAMPLES - residual, dtype=np.float32)]
            )
        frame_count = near_arr.size // FRAME_SAMPLES
        outputs: list[np.ndarray] = []
        far_frames = list(far_frames or [])
        for index in range(frame_count):
            near_frame = near_arr[index * FRAME_SAMPLES:(index + 1) * FRAME_SAMPLES]
            if index < len(far_frames) and far_frames[index] is not None:
                far_source = np.asarray(far_frames[index]).reshape(-1)
                if far_source.dtype.kind in "iu":
                    far_frame = far_source.astype(np.float32) / 32768.0
                else:
                    far_frame = far_source.astype(np.float32)
                if far_frame.size < FRAME_SAMPLES:
                    far_frame = np.pad(far_frame, (0, FRAME_SAMPLES - far_frame.size))
                far_frame = far_frame[:FRAME_SAMPLES]
            else:
                far_frame = np.zeros(FRAME_SAMPLES, dtype=np.float32)

            far_i16 = (np.clip(far_frame, -1.0, 1.0) * 32767.0).astype(np.int16)
            near_i16 = (np.clip(near_frame, -1.0, 1.0) * 32767.0).astype(np.int16)
            far_rms = _rms(far_frame)
            self._last_far_rms = far_rms
            self._near_history.append(near_frame.copy())
            self._far_history.append(far_frame.copy())
            try:
                self._aec.process_reverse_stream(far_i16.tobytes())
                output = self._aec.process_stream(near_i16.tobytes())
            except Exception as exc:  # noqa: BLE001
                # On a codec failure, return the raw near-end audio.  The
                # service records the error; it must not silently feed lyrics.
                self._error = f"{type(exc).__name__}: {exc}"
                outputs.append(near_frame)
                continue
            if not output:
                out_frame = np.zeros(FRAME_SAMPLES, dtype=np.float32)
            else:
                out_frame = np.frombuffer(output, dtype=np.int16).astype(np.float32) / 32768.0
                if out_frame.size < FRAME_SAMPLES:
                    out_frame = np.pad(out_frame, (0, FRAME_SAMPLES - out_frame.size))
                out_frame = out_frame[:FRAME_SAMPLES]
            out_rms = _rms(out_frame)
            self._last_out_rms = out_rms
            if (
                self._gate_enabled
                and far_rms > self._media_floor
                and out_rms < max(self._gate_floor, far_rms * self._gate_ratio)
            ):
                # The AEC output is still mostly playback residual.  Keeping it
                # in the recognizer would make song lyrics look like user input.
                out_frame = np.zeros_like(out_frame)
                self._gated_frames += 1
            outputs.append(out_frame)
            self._frames += 1
        self._maybe_update_delay(now)
        result = np.concatenate(outputs) if outputs else near_arr
        return result[:near_arr.size].astype(np.float32, copy=False)

    def _maybe_update_delay(self, now: float | None = None) -> None:
        if len(self._near_history) < 80:  # at least 0.8 s of aligned audio
            return
        timestamp = time.monotonic() if now is None else float(now)
        if timestamp - self._last_delay_update < 1.5:
            return
        self._last_delay_update = timestamp
        near = np.concatenate(list(self._near_history))
        far = np.concatenate(list(self._far_history))
        if _rms(far) < 1e-4 or _rms(near) < 1e-4:
            return
        delay, confidence = estimate_echo_delay_ms(near, far)
        self._delay_confidence = confidence
        if delay is None:
            return
        if abs(delay - self._stream_delay_ms) > 4:
            try:
                self._aec.set_stream_delay(int(delay))
            except Exception:
                return
            self._stream_delay_ms = int(delay)

    def close(self) -> None:
        self._closed = True
        self._aec = None


class LoopbackCapture:
    """WASAPI loopback capture, decimated to 16 kHz mono reference frames."""

    def __init__(
        self,
        *,
        frames_per_buffer: int | None = None,
        device_index: int | None = None,
        follow_default: bool = True,
    ) -> None:
        self._frames_per_buffer = frames_per_buffer
        self._requested_device_index = device_index
        self._follow_default = bool(follow_default and device_index is None)
        self._pa = None
        self._stream = None
        self._device: dict[str, Any] | None = None
        self._rate = 0
        self._state = np.zeros(0, dtype=np.float32)
        self._filter = np.zeros(0, dtype=np.float32)
        self._duration = 0.01
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._frames: deque[tuple[float, np.ndarray]] = deque(maxlen=600)
        self._closed = False
        self._last_error: str | None = None
        self._callback_count = 0
        self._control_lock = threading.RLock()
        self._generation = 0
        self._watch_thread: threading.Thread | None = None
        self._watch_stop = threading.Event()
        self._current_default_id: str | None = None
        self._settle_until = 0.0
        self._watch_error: str | None = None
        self._switch_count = 0
        self._last_switch_at: int | None = None

    @property
    def device_name(self) -> str:
        return str((self._device or {}).get("name", ""))

    @property
    def device_rate(self) -> int:
        return self._rate

    def start(self) -> None:
        with self._control_lock:
            if self._stream is not None:
                return
            self._closed = False
            default_id: str | None = None
            default_name: str | None = None
            if self._follow_default:
                try:
                    default_id, default_name = _default_render_identity()
                except Exception as exc:  # noqa: BLE001
                    self._watch_error = f"{type(exc).__name__}: {exc}"
            self._open_stream_locked(default_name=default_name, default_id=default_id)
            if self._follow_default:
                self._watch_stop.clear()
                self._watch_thread = threading.Thread(
                    target=self._watch_default_output_loop,
                    name="skydive-loopback-device-watch",
                    daemon=True,
                )
                self._watch_thread.start()

    def _open_stream_locked(
        self,
        *,
        default_name: str | None = None,
        default_id: str | None = None,
    ) -> None:
        import pyaudiowpatch as pyaudio

        pa = pyaudio.PyAudio()
        stream = None
        try:
            if self._requested_device_index is not None:
                info = pa.get_device_info_by_index(int(self._requested_device_index))
                if not info.get("isLoopbackDevice"):
                    raise MediaIsolationError(
                        f"设备 {self._requested_device_index} 不是 WASAPI loopback 设备。"
                    )
            else:
                info = _select_loopback_info(pa, default_name)
            rate = int(info.get("defaultSampleRate") or 48000)
            # The plugin's AEC path works at 48 kHz.  WASAPI shared mode can
            # normally resample 16 kHz sources, but loopback devices reject some
            # rates; opening at the native 48 kHz path is the most compatible.
            if rate != 48000:
                try:
                    probe = pa.open(
                        format=pyaudio.paInt16,
                        channels=1,
                        rate=48000,
                        input=True,
                        input_device_index=int(info["index"]),
                        frames_per_buffer=480,
                    )
                    probe.close()
                    rate = 48000
                except Exception:
                    pass
            frames = self._frames_per_buffer or max(1, rate // 100)
            filter_coeffs = _lowpass(65, min(7200.0, rate * 0.45), rate)
            filter_state = np.zeros(len(filter_coeffs) - 1, dtype=np.float32)
            with self._condition:
                self._frames.clear()
                self._closed = False
                self._condition.notify_all()
            self._generation += 1
            generation = self._generation
            self._device = info
            self._rate = rate
            self._duration = frames / float(rate)
            self._filter = filter_coeffs
            self._state = filter_state
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=rate,
                input=True,
                input_device_index=int(info["index"]),
                frames_per_buffer=frames,
                stream_callback=self._make_callback(generation),
            )
            stream.start_stream()
            self._pa = pa
            self._stream = stream
            self._current_default_id = default_id
            self._settle_until = time.monotonic() + REFERENCE_SETTLE_SECONDS
            self._last_error = None
        except Exception:
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass
            try:
                pa.terminate()
            except Exception:
                pass
            raise

    def _close_stream_locked(self) -> None:
        self._generation += 1
        stream, pa = self._stream, self._pa
        self._stream = None
        self._pa = None
        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass
        with self._condition:
            self._frames.clear()
            self._condition.notify_all()

    def _make_callback(self, generation: int):
        def callback(in_data, frame_count, time_info, status):
            return self._callback(
                in_data, frame_count, time_info, status, generation=generation
            )

        return callback

    def _watch_default_output_loop(self) -> None:
        """Follow Windows' multimedia-role default output device."""
        _ensure_com_initialized()
        try:
            while not self._watch_stop.wait(0.5):
                if self._closed:
                    break
                self._follow_default_once()
        finally:
            _uninitialize_com_thread()

    def _follow_default_once(self) -> bool:
        """Check the current default endpoint once and rebind if necessary."""
        try:
            endpoint_id, name = _default_render_identity()
        except Exception as exc:  # noqa: BLE001
            with self._condition:
                self._watch_error = f"{type(exc).__name__}: {exc}"
            return False
        if not endpoint_id:
            return False
        if endpoint_id == self._current_default_id and self._stream is not None:
            return False
        with self._control_lock:
            if self._closed:
                return False
            if endpoint_id == self._current_default_id and self._stream is not None:
                return False
            try:
                self._close_stream_locked()
                self._open_stream_locked(default_name=name, default_id=endpoint_id)
            except Exception as exc:  # noqa: BLE001
                with self._condition:
                    self._watch_error = f"{type(exc).__name__}: {exc}"
                return False
            self._switch_count += 1
            self._last_switch_at = int(time.time() * 1000)
            with self._condition:
                self._watch_error = None
            return True

    def _resample(self, samples: np.ndarray) -> np.ndarray:
        if self._rate == 48000:
            data = np.concatenate([self._state, samples.astype(np.float32)])
            filtered = np.convolve(data, self._filter, mode="valid")
            self._state = data[-(len(self._filter) - 1):]
            # 48 kHz -> 16 kHz.  The callback size is a multiple of three; use
            # a final sample instead of dropping the remainder on odd devices.
            return filtered[::3].astype(np.float32)
        # Fallback for uncommon devices: simple linear interpolation to 16 kHz.
        if not len(samples):
            return samples.astype(np.float32)
        out_len = max(1, int(round(len(samples) * SAMPLE_RATE / float(self._rate))))
        source_x = np.linspace(0.0, 1.0, len(samples), endpoint=False)
        target_x = np.linspace(0.0, 1.0, out_len, endpoint=False)
        return np.interp(target_x, source_x, samples).astype(np.float32)

    def _callback(self, in_data, frame_count, time_info, status, *, generation: int | None = None):  # noqa: ANN001
        import pyaudiowpatch as pyaudio

        if self._closed or (generation is not None and generation != self._generation):
            return (None, pyaudio.paComplete)
        if status:
            self._last_error = str(status)
        try:
            raw = np.frombuffer(in_data, dtype=np.int16)
            if raw.size == 0:
                return (None, pyaudio.paContinue)
            amplitudes = raw.astype(np.float32) / 32768.0
            down = self._resample(amplitudes)
            down_i16 = (np.clip(down, -1.0, 1.0) * 32767.0).astype(np.int16)
            now = time.perf_counter()
            frames = max(1, len(down_i16) // FRAME_SAMPLES)
            if len(down_i16) < FRAME_SAMPLES:
                down_i16 = np.pad(down_i16, (0, FRAME_SAMPLES - len(down_i16)))
            else:
                down_i16 = down_i16[:frames * FRAME_SAMPLES]
            with self._condition:
                for index in range(frames):
                    frame = down_i16[index * FRAME_SAMPLES:(index + 1) * FRAME_SAMPLES]
                    end_time = now - (frames - index - 1) * (FRAME_MS / 1000.0)
                    self._frames.append((end_time, frame))
                self._callback_count += 1
                self._condition.notify_all()
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"{type(exc).__name__}: {exc}"
        return (None, pyaudio.paContinue)

    def wait_frames(
        self,
        *,
        near_end_time: float,
        count: int,
        timeout: float = 0.05,
    ) -> list[np.ndarray]:
        if count <= 0:
            return []
        zeros = lambda: [np.zeros(FRAME_SAMPLES, dtype=np.int16) for _ in range(count)]
        deadline = time.monotonic() + timeout
        with self._condition:
            # WASAPI loopback stops delivering callbacks when no stream is
            # audible.  In that state, do not make the recognition loop wait
            # for frames that may only arrive when playback starts again.
            if not self._frames or (time.perf_counter() - self._frames[-1][0]) > REFERENCE_FRESH_SECONDS:
                return zeros()
            while not self._closed:
                if self._frames and self._frames[-1][0] >= near_end_time + 0.015:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(min(0.03, remaining))
            frames = list(self._frames)
        if not frames or (time.perf_counter() - frames[-1][0]) > 0.12:
            return zeros()
        timestamps = [item[0] for item in frames]
        from bisect import bisect_left

        selected: list[np.ndarray] = []
        for index in range(count):
            target = near_end_time - (count - index - 1) * (FRAME_MS / 1000.0)
            pos = bisect_left(timestamps, target)
            if pos <= 0:
                chosen = frames[0]
            elif pos >= len(frames):
                chosen = frames[-1]
            else:
                before = frames[pos - 1]
                after = frames[pos]
                chosen = before if abs(before[0] - target) <= abs(after[0] - target) else after
            selected.append(chosen[1])
        return selected

    def close(self) -> None:
        self._closed = True
        self._watch_stop.set()
        thread, self._watch_thread = self._watch_thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        with self._control_lock:
            self._close_stream_locked()
        with self._condition:
            self._frames.clear()
            self._condition.notify_all()

    def status(self) -> dict[str, Any]:
        now = time.perf_counter()
        with self._lock:
            frame_count = len(self._frames)
            latest = self._frames[-1][0] if self._frames else None
            age_ms = round((now - latest) * 1000.0, 1) if latest else None
            closed = self._closed
            stream_present = self._stream is not None
        fresh = bool(
            not closed
            and stream_present
            and latest is not None
            and (now - latest) <= REFERENCE_FRESH_SECONDS
        )
        return {
            "device": self.device_name,
            "deviceIndex": int(self._device.get("index", -1)) if self._device else None,
            "followDefault": self._follow_default,
            "rate": self._rate,
            "framesBuffered": frame_count,
            "callbacks": self._callback_count,
            "lastFrameAgeMs": age_ms,
            "referenceFresh": fresh,
            "settling": time.monotonic() < self._settle_until,
            "switches": self._switch_count,
            "lastSwitchAt": self._last_switch_at,
            "watchError": self._watch_error,
            "error": self._last_error,
        }


class MediaIsolator:
    """Loopback reference capture plus WebRTC echo cancellation."""

    def __init__(self, *, gate_enabled: bool = True, follow_default: bool = True) -> None:
        self._capture: LoopbackCapture | None = None
        self._aec: AecProcessor | None = None
        self._started = False
        self._error: str | None = None
        self._gate_enabled = bool(gate_enabled)
        self._follow_default = bool(follow_default)

    @property
    def started(self) -> bool:
        return self._started

    @property
    def error(self) -> str | None:
        return self._error

    def start(self) -> None:
        self._error = None
        try:
            self._aec = AecProcessor(gate_enabled=self._gate_enabled)
            capture = LoopbackCapture(follow_default=self._follow_default)
            capture.start()
            self._capture = capture
            self._started = True
        except Exception as exc:  # noqa: BLE001
            self._error = f"{type(exc).__name__}: {exc}"
            self.close()
            raise MediaIsolationError(self._error) from exc

    def process_near(self, samples: np.ndarray, near_end_time: float) -> np.ndarray:
        if not self._started or self._aec is None or self._capture is None:
            return np.asarray(samples, dtype=np.float32)
        near = np.asarray(samples, dtype=np.float32).reshape(-1)
        count = max(1, (int(near.size) + FRAME_SAMPLES - 1) // FRAME_SAMPLES)
        far_frames = self._capture.wait_frames(near_end_time=near_end_time, count=count)
        return self._aec.process(near, far_frames)

    def status(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "active": self._started,
            "error": self._error,
            "gate": self._gate_enabled,
        }
        if self._aec is not None:
            base.update(self._aec.status())
        if self._capture is not None:
            loopback = self._capture.status()
            base["loopback"] = loopback
            base["referenceFresh"] = bool(loopback.get("referenceFresh"))
            base["settling"] = bool(loopback.get("settling"))
        else:
            base["referenceFresh"] = False
            base["settling"] = False
        return base

    def close(self) -> None:
        self._started = False
        aec, capture = self._aec, self._capture
        self._aec = None
        self._capture = None
        if capture is not None:
            capture.close()
        if aec is not None:
            aec.close()
