#!/usr/bin/env python3
"""Offline checks for the window-following cursor worker (no real mouse)."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cursor_follow  # noqa: E402
from cursor_follow import WindowCursorFollower  # noqa: E402


class Screen:
    def __init__(self):
        self.hwnd = 10
        self.rect = (100, 100, 600, 500)
        self.cursor = (150, 150)
        self.left_down = False
        self.moves = []

    def set_cursor(self, x, y):
        self.cursor = (x, y)
        self.moves.append((x, y))
        return True


def test_follow_move_resize_and_no_fight():
    screen = Screen()
    follower = WindowCursorFollower(interval=0.02)
    with (
        patch.object(cursor_follow, "foreground_hwnd_basic", lambda: screen.hwnd),
        patch.object(cursor_follow, "window_rect_basic", lambda _hwnd: screen.rect),
        patch.object(cursor_follow, "cursor_position_basic", lambda: screen.cursor),
        patch.object(cursor_follow, "set_cursor_position_basic", screen.set_cursor),
        patch.object(cursor_follow, "left_mouse_button_down", lambda: screen.left_down),
    ):
        follower._tick()  # establish the initial geometry; no jump
        assert screen.moves == []

        screen.rect = (140, 130, 640, 530)
        follower._tick()
        assert screen.cursor == (190, 180), screen.cursor
        assert screen.moves == [(190, 180)]

        screen.rect = (140, 130, 840, 530)
        follower._tick()
        assert screen.cursor == (210, 180), screen.cursor

        screen.left_down = True
        screen.rect = (200, 150, 900, 550)
        follower._tick()
        assert screen.cursor == (210, 180), "holding the left button must not add a second move"

        screen.left_down = False
        screen.hwnd = 20
        screen.rect = (0, 0, 800, 600)
        screen.cursor = (300, 300)
        follower._tick()  # do not jump on becoming the foreground window
        assert screen.cursor == (300, 300)

        screen.rect = (30, 20, 830, 620)
        follower._tick()
        assert screen.cursor == (330, 320), screen.cursor

        follower.set_enabled(False)
        screen.rect = (80, 70, 880, 670)
        follower._tick()
        assert screen.moves[-1] == (330, 320), "disabled tracking must not move the mouse"

    assert follower.status()["moves"] == 3, follower.status()


def main():
    test_follow_move_resize_and_no_fight()
    print("cursor follow tests passed: move, resize, drag skip, foreground change, disable")


if __name__ == "__main__":
    main()
