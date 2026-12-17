#!/usr/bin/env python3
"""Focused checks for the media-playback detection path.

These tests use mocked audio peaks, so they do not play or record sound.
"""

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from windows_actions import ActionEngine  # noqa: E402
from skydive_service import VoiceService  # noqa: E402


class FakeResolver:
    def resolve(self, _app):
        return {"processes": ["cloudmusic.exe"]}

    def process_running(self, processes):
        return "cloudmusic.exe" in processes


def test_audio_peak_detection():
    engine = ActionEngine()
    engine._audio_peak = lambda processes=None, sample_seconds=0.38: 0.25
    state = engine.media_state(timeout=2.0)
    assert state["measured"] is True, state
    assert state["active"] is True, state
    assert state["source"] == "audio", state

    engine._audio_peak = lambda processes=None, sample_seconds=0.38: 0.0
    state = engine.media_state(timeout=2.0)
    assert state["measured"] is True, state
    assert state["active"] is False, state


def test_music_app_fallback():
    engine = ActionEngine()
    engine.resolver = FakeResolver()

    def unavailable(**_kwargs):
        raise RuntimeError("audio meter unavailable")

    engine._audio_peak = unavailable
    state = engine.media_state(timeout=2.0)
    assert state["measured"] is False, state
    assert state["active"] is True, state
    assert state["source"] == "music-app", state


def test_monitor_hold_and_release():
    class FakeEngine:
        def __init__(self):
            self.calls = 0

        def media_state(self, timeout=1.2):
            self.calls += 1
            if self.calls == 1:
                return {"active": True, "measured": True, "peak": 0.3, "source": "audio"}
            return {"active": False, "measured": True, "peak": 0.0, "source": None}

    service = VoiceService.__new__(VoiceService)
    service._stop_event = threading.Event()
    service.engine = FakeEngine()
    service._media_hold_until = 0.0
    service._state_lock = threading.Lock()
    service._media_active = False
    service._media_peak = 0.0
    service._media_source = None
    service._media_available = False
    service._media_checked_at = None

    thread = threading.Thread(target=service._media_monitor_loop, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and not service._media_active:
            time.sleep(0.02)
        assert service._media_active is True, "the monitor should report detected media"
        assert service._media_source == "audio"

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and service._media_active:
            time.sleep(0.05)
        assert service._media_active is False, "the hold should expire after playback stops"
        assert service._media_source is None
    finally:
        service._stop_event.set()
        thread.join(timeout=1.5)
        assert not thread.is_alive(), "the monitor should stop promptly"


def main():
    test_audio_peak_detection()
    test_music_app_fallback()
    test_monitor_hold_and_release()
    print("media monitor tests passed: audio probe, music-app fallback, hold/release")


if __name__ == "__main__":
    main()
