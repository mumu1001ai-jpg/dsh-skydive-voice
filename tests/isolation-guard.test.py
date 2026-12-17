#!/usr/bin/env python3
"""Checks the service-side fail-closed rule for media isolation."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from skydive_service import MEDIA_GUARD_WINDOW_SECONDS, VoiceService  # noqa: E402


class FakeIsolator:
    def __init__(self, status):
        self._status = status

    def status(self):
        return dict(self._status)


def make_service(isolator, *, error=None):
    service = VoiceService.__new__(VoiceService)
    service._media_isolator = isolator
    service._media_isolation_error = error
    service._media_seen_monotonic = time.monotonic()
    service.no_mic = False
    return service


def healthy():
    return {
        "active": True,
        "error": None,
        "referenceFresh": True,
        "settling": False,
    }


def main():
    # No recent media detection: microphone audio is allowed, regardless of
    # loopback idle state (loopback normally stops when nothing is playing).
    service = make_service(None)
    service._media_seen_monotonic = time.monotonic() - MEDIA_GUARD_WINDOW_SECONDS - 1
    assert service._should_drop_for_isolation() is False

    # Media is audible but the isolation reference is missing/unusable.
    service = make_service(None)
    assert service._should_drop_for_isolation() is True
    service = make_service(FakeIsolator(healthy()), error="runtime failure")
    assert service._should_drop_for_isolation() is True
    for patch in (
        {"active": False},
        {"error": "aec failure"},
        {"referenceFresh": False},
        {"settling": True},
    ):
        status = healthy()
        status.update(patch)
        assert make_service(FakeIsolator(status))._should_drop_for_isolation() is True

    # A settled, fresh reference with working AEC may pass near-end speech.
    assert make_service(FakeIsolator(healthy()))._should_drop_for_isolation() is False

    # The snapshot field the Host uses for its own guard must match.
    service = make_service(FakeIsolator(healthy()))
    assert service._media_isolation_status()["speechBlocked"] is False
    degraded = healthy()
    degraded["referenceFresh"] = False
    service = make_service(FakeIsolator(degraded))
    snapshot = service._media_isolation_status()
    assert snapshot["ok"] is True
    assert snapshot["speechBlocked"] is True

    print("isolation guard tests passed: fail closed, resume with fresh reference")


if __name__ == "__main__":
    main()
