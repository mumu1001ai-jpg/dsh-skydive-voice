"""Keep the real mouse cursor attached to the foreground window's geometry.

The worker moves the cursor by the same delta as a window move (or scales the
relative position on resize).  It does not fight the user's own mouse motion:
when the window is stationary the pointer is left alone, and while the left
button is held (for example during a title-bar drag) the OS already moves the
pointer with the window.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from windows_apps import (
    cursor_position_basic,
    foreground_hwnd_basic,
    left_mouse_button_down,
    set_cursor_position_basic,
    window_rect_basic,
)


def _geometry(rect: tuple[int, int, int, int] | None) -> tuple[int, int, int, int] | None:
    if rect is None:
        return None
    left, top, right, bottom = rect
    width = right - left
    height = bottom - top
    if width <= 0 or height <= 0:
        return None
    # Minimized windows live far outside the desktop.
    if left <= -30000 or top <= -30000:
        return None
    return int(left), int(top), int(width), int(height)


class WindowCursorFollower:
    """A small polling worker that follows the active window's geometry."""

    def __init__(self, *, interval: float = 0.02) -> None:
        self._interval = max(0.008, float(interval))
        self._enabled = True
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_hwnd: int | None = None
        self._last_geometry: tuple[int, int, int, int] | None = None
        self._moves = 0
        self._last_move_at: float | None = None
        self._last_error: str | None = None
        self._pause_until: float = 0.0

    def pause_for(self, seconds: float) -> None:
        """Temporarily suspend automatic pointer moves during scripted clicks."""
        with self._lock:
            self._pause_until = max(self._pause_until, time.monotonic() + max(0.0, float(seconds)))
            self._last_hwnd = None
            self._last_geometry = None

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            value = bool(enabled)
            if value == self._enabled:
                return
            self._enabled = value
            self._last_hwnd = None
            self._last_geometry = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, name="skydive-cursor-follow", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None:
            thread.join(timeout=1.0)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "moves": self._moves,
                "lastMoveAt": self._last_move_at,
                "error": self._last_error,
            }

    def _loop(self) -> None:
        while not self._stop_event.wait(self._interval):
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001 - keep the tracker alive
                with self._lock:
                    self._last_error = f"{type(exc).__name__}: {exc}"

    def _tick(self) -> None:
        with self._lock:
            enabled = self._enabled
            paused = time.monotonic() < self._pause_until
        if not enabled or paused:
            self._reset_tracking()
            return
        hwnd = foreground_hwnd_basic()
        if not hwnd:
            self._reset_tracking()
            return
        geometry = _geometry(window_rect_basic(hwnd))
        cursor = cursor_position_basic()
        if geometry is None or cursor is None:
            self._reset_tracking()
            return
        move_to: tuple[int, int] | None = None
        if hwnd == self._last_hwnd and self._last_geometry is not None:
            old_left, old_top, old_width, old_height = self._last_geometry
            new_left, new_top, new_width, new_height = geometry
            if (
                old_left != new_left or old_top != new_top
                or old_width != new_width or old_height != new_height
            ) and not left_mouse_button_down():
                if old_width != new_width or old_height != new_height:
                    # Preserve the normalized pointer position as the window
                    # resizes (including maximize/restore).
                    relative_x = (cursor[0] - old_left) / float(old_width)
                    relative_y = (cursor[1] - old_top) / float(old_height)
                    target_x = new_left + relative_x * new_width
                    target_y = new_top + relative_y * new_height
                else:
                    target_x = cursor[0] + (new_left - old_left)
                    target_y = cursor[1] + (new_top - old_top)
                rounded = int(round(target_x)), int(round(target_y))
                if rounded != cursor and set_cursor_position_basic(*rounded):
                    move_to = rounded
        with self._lock:
            self._last_hwnd = hwnd
            self._last_geometry = geometry
            if move_to is not None:
                self._moves += 1
                self._last_move_at = int(time.time() * 1000)
                self._last_error = None

    def _reset_tracking(self) -> None:
        with self._lock:
            self._last_hwnd = None
            self._last_geometry = None
