#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Skydive local voice service for Windows.

The service owns a local streaming Mandarin recognizer (optionally followed by
an offline whole-utterance refine) and the Windows action executor.  The DSH
Host plugin starts and stops it, consumes transcript events through a
token-protected loopback HTTP API, and applies its own model-based planner to
final transcripts.  Audio never leaves this process.
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import hmac
import io
import json
import os
import queue
import signal
import sys
import threading
import time
import traceback
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import psutil
import sherpa_onnx
import sounddevice as sd
import soundfile as sf

from windows_actions import ActionEngine
from windows_apps import foreground_window_basic
from media_isolation import MediaIsolator
from cursor_follow import WindowCursorFollower
from llm_asr import (
    DEFAULT_MAX_NEW_TOKENS,
    BaseLlmAsrRecognizer,
    audio_has_speech,
    clamp_max_new_tokens,
    create_llm_asr_recognizer,
    is_likely_silence_hallucination,
)

SERVICE_NAME = "skydive-voice"
SERVICE_VERSION = "0.1.2"
SAMPLE_RATE = 16000
BLOCK_SAMPLES = 800  # 50 ms capture frames; the selected model uses 160/480 ms chunks.
MEDIA_SAMPLE_INTERVAL_SECONDS = 0.8
MEDIA_HOLD_SECONDS = 3.0
MEDIA_GUARD_WINDOW_SECONDS = 1.2


def log(message: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


class EventBus:
    """A bounded event log with long-poll support for the Host plugin."""

    def __init__(self, limit: int = 256) -> None:
        self._condition = threading.Condition()
        self._events: deque[dict[str, Any]] = deque(maxlen=limit)
        self._next_seq = 1

    def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._condition:
            event = {"seq": self._next_seq, **event}
            self._next_seq += 1
            self._events.append(event)
            self._condition.notify_all()
            return event

    def wait_since(self, since: int, timeout: float) -> list[dict[str, Any]]:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._condition:
            while True:
                pending = [event for event in self._events if event["seq"] > since]
                if pending:
                    return pending
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return []
                self._condition.wait(remaining)


def _read_json(handler: BaseHTTPRequestHandler, limit: int) -> dict[str, Any]:
    length_header = handler.headers.get("Content-Length", "")
    try:
        length = int(length_header)
    except (TypeError, ValueError):
        raise ValueError("缺少 Content-Length。")
    if length <= 0:
        raise ValueError("请求体为空。")
    if length > limit:
        raise ValueError("请求体太大。")
    raw = handler.rfile.read(length)
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"JSON 无法解析：{exc}") from None
    if not isinstance(data, dict):
        raise ValueError("请求体必须是 JSON 对象。")
    return data


class VoiceService:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.token = args.token
        self.host = args.host
        self.port = args.port
        self.model_id = args.model_id or "custom"
        self.model_dir = args.model_dir
        self.model_label = args.model_label or os.path.basename(os.path.normpath(args.model_dir))
        self.model_chunk_ms = args.chunk_ms
        self.refine_model_id = args.refine_model_id or "x-asr-offline"
        self.refine_model_dir = args.refine_model_dir or None
        self.refine_model_label = (
            args.refine_model_label
            or (os.path.basename(os.path.normpath(args.refine_model_dir)) if args.refine_model_dir else "")
        )
        self.refine_engine = (getattr(args, "refine_engine", None) or "sherpa-onnx").strip().lower()
        self.refine_family = (getattr(args, "refine_family", None) or "").strip().lower()
        self.refine_prefer_quant = (getattr(args, "refine_quant", None) or "q8").strip().lower()
        self.refine_max_new_tokens = clamp_max_new_tokens(
            getattr(args, "refine_max_tokens", DEFAULT_MAX_NEW_TOKENS),
            DEFAULT_MAX_NEW_TOKENS,
        )
        self.llama_server_path = getattr(args, "llama_server", None) or None
        self.endpoint_silence = args.endpoint_silence
        self.threads = max(1, min(8, int(args.threads)))
        self.no_mic = bool(args.no_mic)
        self.input_device = args.input_device
        self._cursor_follow_requested = bool(getattr(args, "cursor_follow", True))
        self._cursor_follow_enabled = self._cursor_follow_requested and not self.no_mic
        self._cursor_follower: WindowCursorFollower | None = None

        self.engine = ActionEngine(
            args.data_dir,
            music_app=args.music_app,
            search_engine=args.search_engine,
        )
        self.engine.cursor_follow = self._cursor_follow_enabled
        self.events = EventBus()
        self.server: ThreadingHTTPServer | None = None
        self.recognizer = None
        self.refine_recognizer = None
        self._llm_asr: BaseLlmAsrRecognizer | None = None
        self.recognizer_lock = threading.RLock()
        self.stream = None
        self._utt_audio: list[np.ndarray] = []
        self._preroll_audio: deque[np.ndarray] = deque(maxlen=6)
        self._input_stream = None
        self._audio_queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._initialized = False
        self._started_at = time.time()
        self._model_load_ms = 0.0
        self._refine_model_load_ms = 0.0
        self._phase = "starting"
        self._mic: dict[str, Any] = {
            "ok": False,
            "disabled": self.no_mic,
            "name": None,
            "samplerate": SAMPLE_RATE,
            "error": None,
        }
        self._utt_id = 1
        self._utt_samples = 0
        self._decode_seconds = 0.0
        self._decode_calls = 0
        self._last_partial = ""
        self._last_final = ""
        self._metrics: dict[str, Any] | None = None
        self._partial_count = 0
        self._final_count = 0
        self._first_partial_at: float | None = None
        self._utterance_started_at: float | None = None
        self._watchdog_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._media_thread: threading.Thread | None = None
        self._media_active = False
        self._media_peak = 0.0
        self._media_source: str | None = None
        self._media_available = False
        self._media_checked_at: int | None = None
        self._media_hold_until = 0.0
        self._media_seen_monotonic = 0.0
        self._media_isolator: MediaIsolator | None = None
        self._media_isolation_error: str | None = None
        self._isolation_blocked = False
        self._last_silent_refine_text = ""
        self._last_silent_refine_at = 0.0
        self._tag_thread: threading.Thread | None = None
        self._tag: dict[str, Any] = {
            "name": "未识别",
            "recognized": False,
            "process": None,
            "title": None,
            "hwnd": None,
            "at": int(time.time() * 1000),
        }
        self._plugin_process_names: set[str] = set()
        try:
            parent_pid = args.parent_pid or os.getppid()
            parent_name = psutil.Process(parent_pid).name().lower()
            if parent_name:
                self._plugin_process_names.add(parent_name)
        except Exception:
            pass
        try:
            music_hint = self.engine.resolver.resolve(self.engine.music_app)
            self._music_tag_hint = music_hint
        except Exception:
            self._music_tag_hint = {}

    # -------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._worker_thread = threading.Thread(
            target=self._initialize, name="skydive-init", daemon=True
        )
        self._worker_thread.start()
        self._media_thread = threading.Thread(
            target=self._media_monitor_loop, name="skydive-media-monitor", daemon=True
        )
        self._media_thread.start()
        self._tag_thread = threading.Thread(
            target=self._foreground_tag_loop, name="skydive-tag-monitor", daemon=True
        )
        self._tag_thread.start()
        if not self.no_mic:
            self._cursor_follower = WindowCursorFollower()
            self._cursor_follower.set_enabled(self._cursor_follow_enabled)
            self._cursor_follower.start()
            self.engine.cursor_follower = self._cursor_follower
        self._start_watchdog()

    def _media_monitor_loop(self) -> None:
        """Continuously sample system output without capturing its audio."""
        previous_active: bool | None = None
        while not self._stop_event.is_set():
            try:
                probe = self.engine.media_state(timeout=1.2)
            except Exception as exc:  # noqa: BLE001
                probe = {"active": False, "measured": False, "error": str(exc)}
            now = time.monotonic()
            detected = bool(probe.get("active"))
            if detected:
                self._media_hold_until = max(self._media_hold_until, now + MEDIA_HOLD_SECONDS)
            active = detected or now < self._media_hold_until
            with self._state_lock:
                self._media_active = active
                self._media_available = bool(probe.get("measured"))
                self._media_checked_at = int(time.time() * 1000)
                if detected:
                    self._media_seen_monotonic = now
                    self._media_peak = float(probe.get("peak") or 0.0)
                    self._media_source = probe.get("source")
                elif not active:
                    self._media_peak = 0.0
                    self._media_source = None
            if previous_active is not None and active != previous_active:
                message = (
                    f"media playback {'detected' if active else 'ended'}"
                    f"{' (source=' + str(self._media_source) + ')' if active else ''}"
                )
                if active:
                    message += f" | isolation {self._isolation_summary()}"
                log(message)
            previous_active = active
            if self._stop_event.wait(MEDIA_SAMPLE_INTERVAL_SECONDS):
                return

    def _isolation_summary(self) -> str:
        status = self._media_isolation_status()
        loopback = status.get("loopback") if isinstance(status.get("loopback"), dict) else {}
        return (
            f"device={loopback.get('device')!r}, fresh={loopback.get('referenceFresh')}, "
            f"settling={loopback.get('settling')}, switches={loopback.get('switches', 0)}, "
            f"watchError={loopback.get('watchError')!r}, "
            f"delay={status.get('delayMs')}ms/conf={status.get('delayConfidence')}, "
            f"far={status.get('lastFarRms')}, out={status.get('lastOutRms')}, "
            f"gated={status.get('gatedFrames')}/{status.get('frames')}, "
            f"blocked={status.get('speechBlocked')}"
        )

    def _foreground_tag_loop(self) -> None:
        """Keep one lightweight label for the current foreground application."""
        while not self._stop_event.wait(0.3):
            try:
                window = foreground_window_basic()
            except Exception:
                window = None
            now = int(time.time() * 1000)
            if not window:
                tag = {
                    "name": "未识别",
                    "recognized": False,
                    "process": None,
                    "title": None,
                    "hwnd": None,
                    "at": now,
                }
            else:
                process = str(window.get("process") or "").lower()
                title = str(window.get("name") or "").strip()
                if process in self._plugin_process_names:
                    tag = {
                        "name": "未识别",
                        "recognized": False,
                        "process": process or None,
                        "title": title or None,
                        "hwnd": window.get("hwnd"),
                        "at": now,
                    }
                else:
                    music_processes = {
                        str(p).lower() for p in self._music_tag_hint.get("processes", []) if p
                    }
                    if process and process in music_processes:
                        name = self._music_tag_hint.get("name") or self.engine.music_app
                    else:
                        name = self.engine.resolver.identify_process(process, title)
                    tag = {
                        "name": name,
                        "recognized": True,
                        "process": process or None,
                        "title": title or None,
                        "hwnd": window.get("hwnd"),
                        "at": now,
                    }
            with self._state_lock:
                self._tag = tag
            self._sync_cursor_follower()

    def _sync_cursor_follower(self) -> None:
        follower = self._cursor_follower
        if follower is None:
            return
        follower.set_enabled(self._cursor_follow_enabled)

    def set_cursor_follow(self, enabled: bool) -> None:
        self._cursor_follow_requested = bool(enabled)
        self._cursor_follow_enabled = self._cursor_follow_requested and not self.no_mic
        self.engine.cursor_follow = self._cursor_follow_enabled
        self._sync_cursor_follower()

    def _initialize(self) -> None:
        try:
            self._set_phase("loading_model")
            self._load_model()
            self._worker_thread_recognition = threading.Thread(
                target=self._recognition_loop, name="skydive-asr", daemon=True
            )
            self._worker_thread_recognition.start()
            self._set_phase("opening_mic")
            self._open_microphone()
            self._initialized = True
            log(
                f"ready (model={self.model_label}, load={self._model_load_ms:.0f}ms, "
                f"refine={self.refine_model_label or 'off'}, "
                f"mic={'disabled' if self.no_mic else (self._mic.get('name') or 'unavailable')})"
            )
        except Exception as exc:  # noqa: BLE001 - reported through /health and log
            log(f"initialization failed: {type(exc).__name__}: {exc}")
            print(traceback.format_exc(), file=sys.stderr, flush=True)
            self._set_phase("error", error=f"{type(exc).__name__}: {exc}")

    def _load_model(self) -> None:
        started = time.perf_counter()
        files = self._model_files()
        log(f"loading model from {self.model_dir}")
        recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=files["tokens"],
            encoder=files["encoder"],
            decoder=files["decoder"],
            joiner=files["joiner"],
            num_threads=self.threads,
            sample_rate=SAMPLE_RATE,
            feature_dim=80,
            decoding_method="greedy_search",
            max_active_paths=4,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=2.4,
            rule2_min_trailing_silence=self.endpoint_silence,
            rule3_min_utterance_length=20.0,
        )
        self.recognizer = recognizer
        self.stream = recognizer.create_stream()
        if self.refine_model_dir:
            refine_started = time.perf_counter()
            if self.refine_engine == "llm-asr":
                log(
                    f"loading LLM-ASR model ({self.refine_family or self.refine_model_id}) "
                    f"from {self.refine_model_dir} (max_new_tokens={self.refine_max_new_tokens})"
                )
                self._llm_asr = create_llm_asr_recognizer(
                    self.refine_model_dir,
                    family=self.refine_family or "qwen3-asr",
                    max_new_tokens=self.refine_max_new_tokens,
                    prefer_quant=self.refine_prefer_quant,
                    llama_server_path=self.llama_server_path,
                    log_fn=log,
                )
                self._refine_model_load_ms = (time.perf_counter() - refine_started) * 1000.0
                log(
                    f"LLM-ASR ready: backend={self._llm_asr.backend}, quant={self._llm_asr.quant}, "
                    f"max_new_tokens={self._llm_asr.max_new_tokens}, load={self._refine_model_load_ms:.0f}ms"
                )
            else:
                log(f"loading offline refine model from {self.refine_model_dir}")
                refine_files = self._refine_model_files()
                self.refine_recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
                    tokens=refine_files["tokens"],
                    encoder=refine_files["encoder"],
                    decoder=refine_files["decoder"],
                    joiner=refine_files["joiner"],
                    num_threads=self.threads,
                    sample_rate=SAMPLE_RATE,
                    feature_dim=80,
                    decoding_method="greedy_search",
                    max_active_paths=4,
                )
                self._refine_model_load_ms = (time.perf_counter() - refine_started) * 1000.0
        self._model_load_ms = (time.perf_counter() - started) * 1000.0

    def _model_files(self) -> dict[str, str]:
        if not os.path.isdir(self.model_dir):
            raise FileNotFoundError(f"模型目录不存在：{self.model_dir}")

        def pick(*names: str) -> str | None:
            for name in names:
                path = os.path.join(self.model_dir, name)
                if os.path.isfile(path):
                    return path
            return None

        encoder = pick("encoder.int8.onnx", "encoder.onnx")
        decoder = pick("decoder.onnx", "decoder.int8.onnx")
        joiner = pick("joiner.int8.onnx", "joiner.onnx")
        tokens = pick("tokens.txt")
        missing = [
            label for label, path in (
                ("encoder", encoder), ("decoder", decoder), ("joiner", joiner), ("tokens.txt", tokens)
            ) if not path
        ]
        if missing:
            raise FileNotFoundError(
                f"模型目录缺少文件：{', '.join(missing)}（{self.model_dir}）"
            )
        return {
            "encoder": encoder,  # type: ignore[dict-item]
            "decoder": decoder,  # type: ignore[dict-item]
            "joiner": joiner,  # type: ignore[dict-item]
            "tokens": tokens,  # type: ignore[dict-item]
        }

    def _refine_model_files(self) -> dict[str, str]:
        if not self.refine_model_dir or not os.path.isdir(self.refine_model_dir):
            raise FileNotFoundError(f"离线重识别模型目录不存在：{self.refine_model_dir}")
        names = sorted(os.listdir(self.refine_model_dir))

        def pick(*patterns: str) -> str | None:
            for pattern in patterns:
                for name in names:
                    if not fnmatch.fnmatch(name, pattern):
                        continue
                    path = os.path.join(self.refine_model_dir, name)
                    if os.path.isfile(path):
                        return path
            return None

        encoder = pick("encoder*.int8.onnx", "encoder*.onnx")
        decoder = pick("decoder*.onnx", "decoder*.int8.onnx")
        joiner = pick("joiner*.int8.onnx", "joiner*.onnx")
        tokens = pick("tokens.txt")
        missing = [
            label for label, path in (
                ("encoder", encoder), ("decoder", decoder), ("joiner", joiner), ("tokens.txt", tokens)
            ) if not path
        ]
        if missing:
            raise FileNotFoundError(
                f"离线重识别模型目录缺少文件：{', '.join(missing)}（{self.refine_model_dir}）"
            )
        return {
            "encoder": encoder,  # type: ignore[dict-item]
            "decoder": decoder,  # type: ignore[dict-item]
            "joiner": joiner,  # type: ignore[dict-item]
            "tokens": tokens,  # type: ignore[dict-item]
        }

    # ---------------------------------------------------------------- state

    def attach_server(self, server: ThreadingHTTPServer) -> None:
        self.server = server

    def _set_phase(self, phase: str, *, error: str | None = None) -> None:
        with self._state_lock:
            self._phase = phase
            if error is not None:
                self._init_error = error
        if phase not in ("starting", "loading_model", "opening_mic"):
            log(f"phase={phase}" + (f" error={error}" if error else ""))

    @property
    def phase(self) -> str:
        with self._state_lock:
            return self._phase

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "service": SERVICE_NAME,
                "version": SERVICE_VERSION,
                "pid": os.getpid(),
                "phase": self._phase,
                "initialized": self._initialized,
                "uptimeMs": round((time.time() - self._started_at) * 1000.0, 1),
                "model": {
                    "id": self.model_id,
                    "name": self.model_label,
                    "kind": (
                        "llm-refine"
                        if (self.refine_model_dir and self.refine_engine == "llm-asr")
                        else ("hybrid" if self.refine_model_dir else "streaming")
                    ),
                    "ready": self.recognizer is not None and (
                        not self.refine_model_dir
                        or self.refine_recognizer is not None
                        or self._llm_asr is not None
                    ),
                    "loadMs": round(self._model_load_ms, 1),
                    "chunkMs": self.model_chunk_ms,
                    "threads": self.threads,
                    "refine": {
                        "id": self.refine_model_id,
                        "name": self.refine_model_label,
                        "engine": self.refine_engine,
                        "ready": (
                            self._llm_asr is not None
                            if self.refine_engine == "llm-asr"
                            else self.refine_recognizer is not None
                        ),
                        "loadMs": round(self._refine_model_load_ms, 1),
                        **(self._llm_asr.info() if self._llm_asr is not None else (
                            {"maxNewTokens": self.refine_max_new_tokens}
                            if self.refine_engine == "llm-asr" else {}
                        )),
                    } if self.refine_model_dir else None,
                },
                "mic": dict(self._mic),
                "endpointSilenceMs": round(self.endpoint_silence * 1000.0),
                "media": {
                    "active": self._media_active,
                    "peak": round(self._media_peak, 4),
                    "source": self._media_source,
                    "available": self._media_available,
                    "checkedAt": self._media_checked_at,
                    "holdMs": round(MEDIA_HOLD_SECONDS * 1000.0),
                },
                "mediaIsolation": self._media_isolation_status(),
                "tag": dict(self._tag),
                "cursorFollow": {
                    "requested": self._cursor_follow_requested,
                    "enabled": self._cursor_follow_enabled,
                    "tracking": bool(
                        self._cursor_follower is not None and self._cursor_follower.enabled
                    ),
                    "moves": (
                        self._cursor_follower.status().get("moves", 0)
                        if self._cursor_follower is not None else 0
                    ),
                },
                "lastPartial": self._last_partial,
                "lastFinal": self._last_final,
                "metrics": self._metrics,
                "counters": {
                    "partials": self._partial_count,
                    "finals": self._final_count,
                },
                "initError": getattr(self, "_init_error", None),
            }

    # --------------------------------------------------------------- audio

    def _audio_callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        if self._stop_event.is_set():
            return
        if status:
            # PortAudio can report overflow when a machine is busy.  Recognition
            # remains usable, so do not spam one line per buffer.
            self._audio_status = str(status)
        try:
            self._audio_queue.put_nowait((time.perf_counter(), indata[:, 0].copy()))
        except Exception:
            pass

    # ------------------------------------------------------- media isolation

    def _start_media_isolation(self) -> None:
        if self._media_isolator is not None:
            return
        try:
            isolator = MediaIsolator(gate_enabled=True)
            isolator.start()
            self._media_isolator = isolator
            self._media_isolation_error = None
            status = isolator.status()
            loopback = status.get("loopback") or {}
            log(
                "media isolation active "
                f"(loopback={loopback.get('device') or 'default output'}, "
                f"delay={status.get('delayMs', '?')}ms)"
            )
        except Exception as exc:  # noqa: BLE001
            self._media_isolator = None
            self._media_isolation_error = f"{type(exc).__name__}: {exc}"
            log(f"media isolation unavailable: {self._media_isolation_error}")

    def _close_media_isolation(self) -> None:
        isolator, self._media_isolator = self._media_isolator, None
        if isolator is not None:
            try:
                isolator.close()
            except Exception:
                pass

    def _media_isolation_status(self) -> dict[str, Any]:
        if self.no_mic:
            return {
                "enabled": False,
                "active": False,
                "ok": False,
                "engine": "webrtc-aec3",
                "gate": True,
                "error": "麦克风未启用（测试模式）。",
                "speechBlocked": False,
            }
        isolator = self._media_isolator
        if isolator is None:
            return {
                "enabled": True,
                "active": False,
                "ok": False,
                "engine": "webrtc-aec3",
                "gate": True,
                "error": self._media_isolation_error or "尚未初始化。",
                "speechBlocked": self._should_drop_for_isolation(),
            }
        status = isolator.status()
        status["enabled"] = True
        if self._media_isolation_error:
            status["error"] = self._media_isolation_error
        status["ok"] = bool(status.get("active")) and not status.get("error")
        status["speechBlocked"] = self._should_drop_for_isolation()
        return status

    def _open_microphone(self) -> None:
        if self.no_mic:
            with self._state_lock:
                self._mic = {
                    "ok": False,
                    "disabled": True,
                    "name": None,
                    "samplerate": SAMPLE_RATE,
                    "error": None,
                }
                self._phase = "idle"
            return
        if self._input_stream is not None:
            try:
                if self._input_stream.active:
                    return
            except Exception:
                pass
        try:
            self._start_media_isolation()
            device = self.input_device if self.input_device else None
            info = sd.query_devices(device, "input")
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCK_SAMPLES,
                latency="low",
                device=device,
                callback=self._audio_callback,
            )
            stream.start()
            self._input_stream = stream
            with self._state_lock:
                self._mic = {
                    "ok": True,
                    "disabled": False,
                    "name": str(info.get("name", "默认麦克风")).strip(),
                    "samplerate": SAMPLE_RATE,
                    "error": None,
                }
                self._phase = "listening"
            log(f"microphone open: {info.get('name', 'default input')}")
        except Exception as exc:  # noqa: BLE001
            self._close_media_isolation()
            with self._state_lock:
                self._mic = {
                    "ok": False,
                    "disabled": False,
                    "name": None,
                    "samplerate": SAMPLE_RATE,
                    "error": self._mic_error_text(exc),
                }
                self._phase = "mic_error"
            log(f"microphone unavailable: {type(exc).__name__}: {exc}")

    @staticmethod
    def _mic_error_text(exc: Exception) -> str:
        text = f"{type(exc).__name__}: {exc}"
        lower = text.lower()
        if "permission" in lower or "access" in lower or "denied" in lower:
            return (
                "无法访问麦克风。请到 Windows 设置 → 隐私和安全性 → 麦克风，"
                "打开“允许桌面应用访问麦克风”，然后点击“重试麦克风”。"
                f"（{text}）"
            )
        if "device unavailable" in lower or "busy" in lower or "invalid device" in lower:
            return f"麦克风不可用或正被占用。请检查输入设备后重试。（{text}）"
        return f"无法打开麦克风：{text}"

    def retry_microphone(self) -> dict[str, Any]:
        if self.no_mic:
            return self.snapshot()
        try:
            if self._input_stream is not None:
                try:
                    self._input_stream.stop()
                    self._input_stream.close()
                except Exception:
                    pass
                self._input_stream = None
        finally:
            self._close_media_isolation()
        self._open_microphone()
        return self.snapshot()

    # ------------------------------------------------------------- recognition

    def _should_drop_for_isolation(self) -> bool:
        """Fail closed when media is audible but the echo reference is unusable."""
        if time.monotonic() - self._media_seen_monotonic > MEDIA_GUARD_WINDOW_SECONDS:
            return False
        if self._media_isolation_error:
            return True
        isolator = self._media_isolator
        if isolator is None:
            return True
        try:
            status = isolator.status()
        except Exception:
            return True
        if not status.get("active") or status.get("error"):
            return True
        if status.get("settling"):
            return True
        return not bool(status.get("referenceFresh"))

    def _discard_utterance(self) -> None:
        recognizer = self.recognizer
        with self.recognizer_lock:
            self.stream = recognizer.create_stream() if recognizer is not None else None
            self._utt_audio = []
            with self._state_lock:
                self._utt_id += 1
                utt_id = self._utt_id
                self._utt_samples = 0
                self._decode_seconds = 0.0
                self._decode_calls = 0
                self._last_partial = ""
                self._first_partial_at = None
                self._utterance_started_at = None
        self.events.publish(
            {
                "type": "discard",
                "uttId": utt_id,
                "at": int(time.time() * 1000),
            }
        )

    def _recognition_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                block = self._audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if block is None:
                return
            timestamp, samples = block
            isolator = self._media_isolator
            if isolator is not None:
                try:
                    samples = isolator.process_near(samples, timestamp)
                except Exception as exc:  # noqa: BLE001
                    message = f"{type(exc).__name__}: {exc}"
                    if message != self._media_isolation_error:
                        self._media_isolation_error = message
                        log(f"media isolation step failed: {message}")
            if self._should_drop_for_isolation():
                if not self._isolation_blocked:
                    self._isolation_blocked = True
                    self._discard_utterance()
                    log(f"recognition paused by media isolation: {self._isolation_summary()}")
                continue
            if self._isolation_blocked:
                self._isolation_blocked = False
                log(f"recognition resumed after media isolation: {self._isolation_summary()}")
            try:
                self._process_audio(samples)
            except Exception as exc:  # noqa: BLE001
                log(f"recognition step failed: {type(exc).__name__}: {exc}")
                time.sleep(0.15)

    def _process_audio(self, samples: np.ndarray) -> None:
        recognizer = self.recognizer
        if recognizer is None:
            return
        with self.recognizer_lock:
            if self.stream is None:
                self.stream = recognizer.create_stream()
            if self._utterance_started_at is None:
                self._utterance_started_at = time.time()
                self._first_partial_at = None
            self._utt_samples += int(len(samples))
            has_refiner = self.refine_recognizer is not None or self._llm_asr is not None
            if has_refiner:
                if not self._utt_audio and self._preroll_audio:
                    self._utt_audio.extend(self._preroll_audio)
                self._utt_audio.append(samples.copy())
                # Keep at most 25 seconds of audio per desktop utterance.
                if len(self._utt_audio) > 500:
                    del self._utt_audio[:-500]
            self._preroll_audio.append(samples.copy())
            self.stream.accept_waveform(SAMPLE_RATE, samples.astype(np.float32, copy=False))
            decode_started = time.perf_counter()
            while recognizer.is_ready(self.stream):
                recognizer.decode_stream(self.stream)
                self._decode_calls += 1
            self._decode_seconds += time.perf_counter() - decode_started
            text = recognizer.get_result(self.stream).strip()
            if text and text != self._last_partial:
                if self._first_partial_at is None:
                    self._first_partial_at = time.time()
                self._emit_partial(text)
            if recognizer.is_endpoint(self.stream):
                final_text = text
                finalize_started = time.perf_counter()
                refine_ms = 0.0
                refine_used = False
                had_streaming_text = bool(text)
                if had_streaming_text:
                    self._last_silent_refine_text = ""
                if has_refiner and (had_streaming_text or self._utt_samples >= int(SAMPLE_RATE * 0.45)):
                    try:
                        refined, refine_ms = self._refine_utterance(
                            had_streaming_text=had_streaming_text
                        )
                        if refined and not had_streaming_text:
                            now_mono = time.monotonic()
                            if is_likely_silence_hallucination(refined):
                                refined = ""
                            elif (
                                refined == self._last_silent_refine_text
                                and (now_mono - self._last_silent_refine_at) < 8.0
                            ):
                                refined = ""
                            else:
                                self._last_silent_refine_text = refined
                                self._last_silent_refine_at = now_mono
                        if refined:
                            final_text = refined
                            refine_used = True
                    except Exception as exc:  # noqa: BLE001
                        log(f"offline refinement failed: {type(exc).__name__}: {exc}")
                finalize_ms = (time.perf_counter() - finalize_started) * 1000.0
                if final_text:
                    self._emit_final(
                        final_text,
                        finalize_ms,
                        refine_ms=refine_ms,
                        refine_used=refine_used,
                    )
                # Start the next utterance; any residual samples in this 50 ms
                # block are intentionally dropped.
                self.stream = recognizer.create_stream()
                self._utt_audio = []
                with self._state_lock:
                    self._utt_id += 1
                    self._utt_samples = 0
                    self._decode_seconds = 0.0
                    self._decode_calls = 0
                    self._last_partial = ""
                    self._first_partial_at = None
                    self._utterance_started_at = None

    @staticmethod
    def _trim_silence(samples: np.ndarray) -> np.ndarray:
        """Trim long leading/trailing silence while preserving whispers & margins."""
        mono = np.asarray(samples, dtype=np.float32).reshape(-1)
        if mono.size <= int(SAMPLE_RATE * 0.6):
            return mono
        frame = 320  # 20 ms
        n_frames = mono.size // frame
        if n_frames <= 10:
            return mono
        reshaped = mono[: n_frames * frame].reshape(n_frames, frame)
        rms = np.sqrt(np.mean(reshaped * reshaped, axis=1) + 1e-12)
        peak = float(np.max(rms))
        if peak < 0.0025:
            return mono[:0]
        noise_floor = min(float(np.percentile(rms, 20)), 0.015)
        threshold = max(0.004, min(peak * 0.12, noise_floor * 2.5 + 0.003))
        voiced = np.flatnonzero(rms >= threshold)
        if voiced.size == 0:
            return mono[:0]
        start_frame = max(0, int(voiced[0]) - 13)  # 260 ms pre-margin
        end_frame = min(n_frames, int(voiced[-1]) + 13)  # 260 ms post-margin
        trimmed = mono[start_frame * frame : end_frame * frame]
        return trimmed if trimmed.size >= int(SAMPLE_RATE * 0.25) else mono

    def _decode_offline(
        self,
        samples: np.ndarray,
        *,
        had_streaming_text: bool = False,
    ) -> tuple[str, float]:
        if not audio_has_speech(samples, SAMPLE_RATE, had_streaming_text=had_streaming_text):
            return "", 0.0
        if self._llm_asr is not None:
            trimmed = self._trim_silence(samples)
            if trimmed.size == 0:
                return "", 0.0
            return self._llm_asr.transcribe(
                trimmed,
                sample_rate=SAMPLE_RATE,
                had_streaming_text=had_streaming_text,
            )
        recognizer = self.refine_recognizer
        if recognizer is None:
            return "", 0.0
        started = time.perf_counter()
        stream = recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, np.asarray(samples, dtype=np.float32))
        recognizer.decode_stream(stream)
        result = stream.result
        text = getattr(result, "text", None)
        if text is None and isinstance(result, dict):
            text = result.get("text", "")
        return str(text or "").strip(), (time.perf_counter() - started) * 1000.0

    def _refine_utterance(self, *, had_streaming_text: bool = False) -> tuple[str, float]:
        if (self.refine_recognizer is None and self._llm_asr is None) or not self._utt_audio:
            return "", 0.0
        samples = np.concatenate(self._utt_audio).astype(np.float32, copy=False)
        return self._decode_offline(samples, had_streaming_text=had_streaming_text)

    def _emit_partial(self, text: str) -> None:
        with self._state_lock:
            self._last_partial = text
            self._partial_count += 1
            utt_id = self._utt_id
        self.events.publish(
            {
                "type": "partial",
                "text": text,
                "uttId": utt_id,
                "at": int(time.time() * 1000),
            }
        )

    def _emit_final(
        self,
        text: str,
        finalize_ms: float,
        *,
        refine_ms: float = 0.0,
        refine_used: bool = False,
    ) -> None:
        with self._state_lock:
            self._last_partial = ""
            self._last_final = text
            self._final_count += 1
            utt_id = self._utt_id
            audio_ms = self._utt_samples / (SAMPLE_RATE / 1000.0)
            decode_ms = self._decode_seconds * 1000.0
            decode_calls = self._decode_calls
            final_metrics = {
                "audioMs": round(audio_ms, 1),
                "decodeMs": round(decode_ms, 1),
                "decodeCalls": decode_calls,
                "finalizeMs": round(finalize_ms, 1),
                "refineMs": round(refine_ms, 1),
                "refineUsed": refine_used,
                "endpointSilenceMs": round(self.endpoint_silence * 1000.0),
                "threads": self.threads,
                "chunkMs": self.model_chunk_ms,
                "at": int(time.time() * 1000),
            }
            self._metrics = final_metrics
        event = {
            "type": "final",
            "text": text,
            "uttId": utt_id,
            "at": int(time.time() * 1000),
            "metrics": final_metrics,
        }
        self.events.publish(event)
        log(
            f"final utt={utt_id} audio={final_metrics['audioMs']:.0f}ms "
            f"decode={final_metrics['decodeMs']:.0f}ms calls={decode_calls} "
            f"refine={final_metrics['refineMs']:.0f}ms{'*' if refine_used else ''} "
            f"chars={len(text)}"
        )

    # ------------------------------------------------------------ test helpers

    def transcribe_base64_wav(self, payload: str) -> dict[str, Any]:
        if "," in payload and payload.lstrip().startswith("data:"):
            payload = payload.split(",", 1)[1]
        raw = base64.b64decode(payload, validate=False)
        wav, sr = sf.read(io.BytesIO(raw), always_2d=True, dtype="float32")
        samples = wav[:, 0]
        if sr != SAMPLE_RATE:
            duration = len(samples) / float(sr)
            count = max(1, int(round(duration * SAMPLE_RATE)))
            old_positions = np.linspace(0.0, 1.0, len(samples), endpoint=False)
            new_positions = np.linspace(0.0, 1.0, count, endpoint=False)
            samples = np.interp(new_positions, old_positions, samples).astype(np.float32)
        if len(samples) > SAMPLE_RATE * 30:
            raise ValueError("测试音频过长（最多 30 秒）。")
        recognizer = self.recognizer
        if recognizer is None:
            raise RuntimeError("模型还没有加载完成。")
        started = time.perf_counter()
        streaming_text = ""
        refine_text = ""
        refine_ms = 0.0
        refine_error: str | None = None
        with self.recognizer_lock:
            stream = recognizer.create_stream()
            for offset in range(0, len(samples), BLOCK_SAMPLES):
                stream.accept_waveform(SAMPLE_RATE, samples[offset : offset + BLOCK_SAMPLES])
                while recognizer.is_ready(stream):
                    recognizer.decode_stream(stream)
            # Silence lets the model flush its final tokens without requiring
            # the live endpoint detector.
            stream.accept_waveform(SAMPLE_RATE, np.zeros(8000, dtype=np.float32))
            try:
                stream.input_finished()
            except Exception:
                pass
            while recognizer.is_ready(stream):
                recognizer.decode_stream(stream)
            streaming_text = recognizer.get_result(stream).strip()
            if self.refine_recognizer is not None or self._llm_asr is not None:
                try:
                    refine_text, refine_ms = self._decode_offline(
                        samples,
                        had_streaming_text=bool(streaming_text),
                    )
                except Exception as exc:  # noqa: BLE001
                    refine_error = f"{type(exc).__name__}: {exc}"
                    log(f"offline refinement failed in test decode: {refine_error}")
        text = refine_text or streaming_text
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return {
            "ok": True,
            "text": text,
            "streamingText": streaming_text,
            "refineText": refine_text,
            "refineUsed": bool(refine_text),
            "refineMs": round(refine_ms, 1),
            **({"refineError": refine_error} if refine_error else {}),
            "audioMs": round(len(samples) / SAMPLE_RATE * 1000.0, 1),
            "elapsedMs": round(elapsed_ms, 1),
        }

    def context(self, app: str | None = None) -> dict[str, Any]:
        return self.engine.context(app=app)

    def execute_action(self, raw: Any) -> dict[str, Any]:
        return self.engine.execute(raw)

    # -------------------------------------------------------------- shutdown

    def request_shutdown(self, *, code: int = 0, wait: float = 0.05) -> None:
        if self._stop_event.is_set():
            return
        self._stop_event.set()

        def stop() -> None:
            time.sleep(wait)
            if self.server is not None:
                try:
                    self.server.shutdown()
                except Exception:
                    pass

        threading.Thread(target=stop, name="skydive-shutdown", daemon=True).start()

    def close(self) -> None:
        self._stop_event.set()
        llm_asr, self._llm_asr = self._llm_asr, None
        if llm_asr is not None:
            try:
                llm_asr.close()
            except Exception:
                pass
        follower, self._cursor_follower = self._cursor_follower, None
        if follower is not None:
            try:
                follower.close()
            except Exception:
                pass
        if self._input_stream is not None:
            try:
                self._input_stream.stop()
                self._input_stream.close()
            except Exception:
                pass
            self._input_stream = None
        self._close_media_isolation()
        try:
            self._audio_queue.put_nowait(None)
        except Exception:
            pass
        if self.server is not None:
            try:
                self.server.server_close()
            except Exception:
                pass

    def _start_watchdog(self) -> None:
        parent_pid = self.args.parent_pid
        if not parent_pid:
            return
        parent_created = None
        try:
            parent_created = psutil.Process(parent_pid).create_time()
        except Exception:
            parent_created = None

        def watch() -> None:
            while not self._stop_event.wait(2.0):
                alive = False
                try:
                    proc = psutil.Process(parent_pid)
                    alive = bool(proc.is_running())
                    if parent_created is not None:
                        alive = alive and abs(proc.create_time() - parent_created) < 0.01
                except Exception:
                    alive = False
                if not alive:
                    log("parent process ended; shutting down")
                    self.request_shutdown()
                    return

        self._watchdog_thread = threading.Thread(target=watch, name="skydive-watchdog", daemon=True)
        self._watchdog_thread.start()


# --------------------------------------------------------------------- HTTP


def make_handler(service: VoiceService):
    token = service.token

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):  # noqa: ANN001
            # Keep the service log focused on startup, model and recognition.
            return

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _authorized(self) -> bool:
            supplied = self.headers.get("X-Skydive-Token", "")
            if not token or not hmac.compare_digest(str(supplied), str(token)):
                self._send(401, {"ok": False, "error": "unauthorized"})
                return False
            return True

        def do_GET(self):  # noqa: N802
            if not self._authorized():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path in ("/health", "/state"):
                snapshot = service.snapshot()
                if path == "/health":
                    snapshot = {"ok": True, **snapshot}
                self._send(200, snapshot)
                return
            if path == "/events":
                query = parse_qs(parsed.query)
                try:
                    since = int(query.get("since", ["0"])[0])
                except ValueError:
                    since = 0
                try:
                    wait = float(query.get("wait", ["0"])[0])
                except ValueError:
                    wait = 0.0
                wait = max(0.0, min(5.0, wait))
                events = service.events.wait_since(since, wait)
                self._send(
                    200,
                    {
                        "ok": True,
                        "now": int(time.time() * 1000),
                        "events": events,
                        "state": service.snapshot(),
                    },
                )
                return
            if path == "/context":
                query = parse_qs(parsed.query)
                target_app = (query.get("app", [""])[0] or "").strip() or None
                self._send(200, service.context(app=target_app))
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._authorized():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path == "/action":
                    body = _read_json(self, 64 * 1024)
                    self._send(200, service.execute_action(body))
                    return
                if path == "/test/transcribe":
                    body = _read_json(self, 12 * 1024 * 1024)
                    audio = body.get("audioBase64")
                    if not isinstance(audio, str) or not audio:
                        raise ValueError("缺少 audioBase64。")
                    self._send(200, service.transcribe_base64_wav(audio))
                    return
                if path == "/mic/retry":
                    self._send(200, {"ok": True, "state": service.retry_microphone()})
                    return
                if path == "/options":
                    body = _read_json(self, 8 * 1024)
                    if "cursorFollow" in body:
                        if not isinstance(body["cursorFollow"], bool):
                            raise ValueError("cursorFollow 必须是布尔值。")
                        service.set_cursor_follow(body["cursorFollow"])
                    self._send(200, {"ok": True, **service.snapshot()})
                    return
                if path == "/shutdown":
                    self._send(200, {"ok": True})
                    service.request_shutdown()
                    return
            except ValueError as exc:
                self._send(400, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
                return
            self._send(404, {"ok": False, "error": "not found"})

    return Handler


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--model-id", default="")
    parser.add_argument("--model-label", default="")
    parser.add_argument("--refine-model-dir", default=None)
    parser.add_argument("--refine-model-id", default="")
    parser.add_argument("--refine-model-label", default="")
    parser.add_argument("--refine-engine", default="sherpa-onnx")
    parser.add_argument("--refine-family", default="")
    parser.add_argument("--refine-quant", default="q8")
    parser.add_argument("--refine-max-tokens", type=int, default=DEFAULT_MAX_NEW_TOKENS)
    parser.add_argument("--llama-server", default=None)
    parser.add_argument("--chunk-ms", type=int, default=160)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--endpoint-silence", type=float, default=0.9)
    parser.add_argument("--parent-pid", type=int, default=None)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--input-device", default=None)
    parser.add_argument("--music-app", default="网易云音乐")
    parser.add_argument("--search-engine", default="baidu")
    parser.add_argument("--no-mic", action="store_true")
    parser.add_argument("--cursor-follow", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--token", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    args.token = os.environ.get("SKYDIVE_TOKEN") or args.token
    if not args.token:
        print("SKYDIVE_TOKEN environment variable is required", file=sys.stderr, flush=True)
        return 2
    if args.port < 1 or args.port > 65535:
        print("invalid port", file=sys.stderr, flush=True)
        return 2

    service = VoiceService(args)
    try:
        server = ThreadingHTTPServer((args.host, args.port), make_handler(service))
    except OSError as exc:
        print(f"cannot bind {args.host}:{args.port}: {exc}", file=sys.stderr, flush=True)
        return 2
    server.daemon_threads = True
    service.attach_server(server)
    service.start()

    def on_signal(_signum, _frame):  # noqa: ANN001
        service.request_shutdown()

    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                signal.signal(sig, on_signal)
            except Exception:
                pass

    log(f"listening HTTP on {args.host}:{args.port} pid={os.getpid()}")
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
