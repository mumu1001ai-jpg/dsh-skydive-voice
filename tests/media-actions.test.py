#!/usr/bin/env python3
"""Offline checks for tag labels and the NetEase song-search action."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import windows_actions  # noqa: E402
from windows_actions import ActionEngine, ActionError, _pick_song, validate_action  # noqa: E402
from windows_apps import AppResolver  # noqa: E402


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self._payload, ensure_ascii=False).encode("utf-8")


def test_tag_labels():
    resolver = AppResolver()
    assert resolver.identify_process("cloudmusic.exe", "再次爱上你 - 金润吉") == "网易云音乐"
    assert resolver.identify_process("chrome.exe", "青花瓷 - Google Chrome") == "Google Chrome"
    assert resolver.identify_process("notepad.exe", "未命名 - 记事本") == "记事本"
    assert resolver.identify_process("unknown.exe", "某个窗口") == "某个窗口"


def test_pick_song_prefers_query_artist():
    songs = [
        {"id": 1, "name": "青花瓷", "artists": [{"name": "翻唱者"}], "pop": 10},
        {"id": 2, "name": "青花瓷", "artists": [{"name": "周杰伦"}], "pop": 95},
    ]
    chosen = _pick_song("青花瓷 周杰伦", songs)
    assert chosen["id"] == 2, chosen


def test_search_music_action_validation():
    action = validate_action({"type": "search_music", "query": "青花瓷", "app": "网易云音乐"})
    assert action == {"type": "search_music", "query": "青花瓷", "app": "网易云音乐"}
    try:
        validate_action({"type": "search_music", "query": "青花瓷", "unexpected": 1})
    except ActionError:
        pass
    else:
        raise AssertionError("unknown fields must be rejected")
    try:
        validate_action({"type": "search_music", "app": "网易云音乐"})
    except ActionError:
        pass
    else:
        raise AssertionError("query is required")


def make_engine():
    engine = ActionEngine.__new__(ActionEngine)
    engine.music_app = "网易云音乐"
    engine.search_engine = "baidu"
    engine.cursor_follow = False
    engine._ensure_music_app = lambda _app: {"name": "网易云音乐", "processes": ["cloudmusic.exe"]}
    return engine


def test_search_music_falls_back_to_browser():
    engine = make_engine()
    engine._search_web = lambda query, _engine: {"ok": True, "message": f"已在浏览器搜索：{query}"}
    with patch.object(windows_actions.urllib.request, "urlopen", side_effect=OSError("offline")):
        result = engine._search_music("青花瓷", "网易云音乐")
    assert result["fallback"] == "browser-search", result
    assert result["ok"] is True
    assert result["reply"] and "浏览器" in result["reply"]
    assert result["song"] is None


def test_search_music_uses_orpheus_song_id():
    engine = make_engine()
    payload = {
        "result": {
            "songs": [
                {"id": 259138, "name": "青花瓷", "artists": [{"name": "刘芳"}]},
            ]
        }
    }
    opened = []
    with (
        patch.object(windows_actions.urllib.request, "urlopen", return_value=FakeResponse(payload)),
        patch.object(windows_actions.os, "startfile", side_effect=opened.append),
        patch.object(windows_actions, "find_window", return_value=object()),
        patch.object(windows_actions, "window_info", return_value={"name": "青花瓷 - 刘芳"}),
        patch.object(windows_actions.time, "sleep", return_value=None),
    ):
        result = engine._search_music("青花瓷", "网易云音乐")
    assert opened == ["orpheus://song/259138/?autoplay=1"], opened
    assert result["fallback"] is None
    assert result["ok"] is True and result["verified"] is True
    assert "青花瓷" in result["reply"] and "刘芳" in result["reply"]


def test_ensure_music_app_moves_cursor():
    engine = make_engine()
    del engine._ensure_music_app  # use the real method for this check
    engine.cursor_follow = True
    engine.resolver = object()
    moved = []
    engine._move_cursor_to_window = lambda hint, timeout=0.8: moved.append(hint)
    hint = {"name": "网易云音乐", "processes": ["cloudmusic.exe"]}
    with (
        patch.object(windows_actions, "open_or_focus", return_value=(hint, "focused")),
        patch.object(windows_actions, "_focus_hint_window", return_value=True),
        patch.object(windows_actions.time, "sleep", return_value=None),
    ):
        result = engine._ensure_music_app("网易云音乐")
    assert result is hint
    assert moved == [hint]


def main():
    test_tag_labels()
    test_pick_song_prefers_query_artist()
    test_search_music_action_validation()
    test_search_music_falls_back_to_browser()
    test_search_music_uses_orpheus_song_id()
    test_ensure_music_app_moves_cursor()
    print("media action tests passed: tag labels, song ranking, validation, browser fallback, orpheus playback, cursor-on-open")


if __name__ == "__main__":
    main()
