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
    with (
        patch.object(windows_actions.urllib.request, "urlopen", side_effect=OSError("offline")),
        patch.object(windows_actions, "find_window", return_value=None),
    ):
        result = engine._search_music("青花瓷", "网易云音乐")
    assert result["fallback"] == "browser-search", result
    assert result["ok"] is True
    assert result["reply"] and "浏览器" in result["reply"]
    assert result["song"] is None


def test_search_music_in_app_hover_click_fallback():
    engine = make_engine()
    clicks = []
    pasted = []
    keys = []
    engine._hover_and_click = lambda x, y, hover_s=0.14, double=False, duration=0.14: clicks.append((x, y, hover_s, double))
    fake_win = object()
    ocr_calls = [
        [{"text": "大家都在搜 稻香", "score": 0.96, "cx": 420, "cy": 135, "rect": (300, 120, 540, 150)}],
        [{"text": "稻花香", "score": 0.95, "cx": 400, "cy": 380, "rect": (340, 368, 460, 392)}],
    ]
    with (
        patch.object(windows_actions.urllib.request, "urlopen", side_effect=OSError("offline")),
        patch.object(windows_actions, "find_window", return_value=fake_win),
        patch.object(windows_actions, "focus_window", return_value=True),
        patch.object(windows_actions, "_window_visible_rect", return_value=(100, 100, 1200, 800)),
        patch.object(windows_actions, "_iter_tree", return_value=[]),
        patch.object(windows_actions, "_ocr_region", side_effect=ocr_calls),
        patch.object(windows_actions, "_press_keys", side_effect=lambda k, **_kw: keys.append(k)),
        patch.object(windows_actions, "_paste_text", side_effect=lambda t, **_kw: pasted.append(t)),
        patch.object(windows_actions, "window_info", return_value={"name": "稻花香 - 网易云音乐"}),
        patch.object(windows_actions.time, "sleep", return_value=None),
    ):
        result = engine._search_music("稻花香", "网易云音乐")
    assert result["ok"] is True and result["verified"] is True, result
    assert result["searchMethod"] == "ocr", result
    assert pasted == ["稻花香"], pasted
    assert "enter" in keys, keys
    # Must hover into the search box before clicking, then double-click the matched song row.
    assert len(clicks) >= 3 and clicks[0][0] == 420 and clicks[0][2] > 0.1, clicks
    assert clicks[-1][3] is True and clicks[-1][:2] == (400, 380), clicks


def test_ui_click_ocr_fallback_for_search_box():
    engine = make_engine()
    clicks = []
    engine._hover_and_click = lambda x, y, hover_s=0.14, double=False, duration=0.14: clicks.append((x, y, hover_s, double))
    fake_win = object()
    with (
        patch.object(windows_actions, "foreground_window", return_value=fake_win),
        patch.object(windows_actions, "_iter_tree", return_value=[]),
        patch.object(windows_actions, "_window_visible_rect", return_value=(0, 0, 1200, 800)),
        patch.object(windows_actions, "_ocr_region", return_value=[
            {"text": "搜索音乐", "score": 0.94, "cx": 360, "cy": 42, "rect": (280, 28, 440, 56)},
        ]),
    ):
        result = engine._ui_click("搜索")
    assert result["ok"] is True, result
    assert "视觉识别" in result["message"], result
    assert clicks == [(360, 42, 0.16, False)], clicks


def test_pick_song_penalizes_covers():
    songs = [
        {"id": 1, "name": "稻花香 (钢琴翻唱版)", "artists": [{"name": "某人"}], "pop": 100},
        {"id": 2, "name": "稻花香", "artists": [{"name": "原唱歌手"}], "pop": 90},
    ]
    chosen = _pick_song("稻花香", songs)
    assert chosen["id"] == 2, chosen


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


def test_wechat_reply_ocr_fallback_group_name():
    engine = make_engine()
    engine.resolver = AppResolver()
    clicks = []
    pasted = []
    keys = []
    engine._hover_and_click = lambda x, y, hover_s=0.14, double=False, duration=0.14: clicks.append((x, y, hover_s, double))
    fake_win = object()
    hint = {"name": "微信", "processes": ["weixin.exe", "wechat.exe"]}

    # Simulate WeChat 4.0 (Qt) with empty UIA tree:
    # 1. Header OCR check -> different chat ("文件传输助手")
    # 2. Left chat list OCR -> finds "今晚打游戏(7)" and clicks it
    # 3. Header OCR check after click -> now shows "今晚打游戏(7)"
    # 4. Compose area OCR -> finds "发送(S)" button
    ocr_sequence = [
        [{"text": "文件传输助手", "score": 0.95, "cx": 520, "cy": 42, "rect": (460, 28, 580, 56)}],
        [{"text": "今晚打游戏(7)", "score": 0.96, "cx": 180, "cy": 210, "rect": (110, 198, 250, 222)}],
        [{"text": "今晚打游戏(7)", "score": 0.97, "cx": 520, "cy": 42, "rect": (460, 28, 580, 56)}],
        [{"text": "发送(S)", "score": 0.96, "cx": 930, "cy": 680, "rect": (890, 666, 970, 694)}],
    ]
    with (
        patch.object(windows_actions, "open_or_focus", return_value=(hint, "focused")),
        patch.object(windows_actions, "find_window", return_value=fake_win),
        patch.object(windows_actions, "focus_window", return_value=True),
        patch.object(windows_actions, "_window_visible_rect", return_value=(0, 0, 1000, 720)),
        patch.object(windows_actions, "_iter_tree", return_value=[]),
        patch.object(windows_actions, "_ocr_region", side_effect=ocr_sequence),
        patch.object(windows_actions, "_press_keys", side_effect=lambda k, **_kw: keys.append(k)),
        patch.object(windows_actions, "_paste_text", side_effect=lambda t, **_kw: pasted.append(t)),
        patch.object(windows_actions.time, "sleep", return_value=None),
    ):
        result = engine._wechat_reply("今晚打游戏(7)", "这个回复是我用 AI 自己识别的")
    assert result["ok"] is True, result
    assert pasted == ["这个回复是我用 AI 自己识别的"], pasted
    assert keys == ["enter"], keys
    # First click selects "今晚打游戏(7)" in left list; second click focuses compose box above "发送(S)".
    assert len(clicks) == 2, clicks
    assert clicks[0][:2] == (180, 210), clicks
    assert clicks[1][0] > 400 and clicks[1][1] < 660, clicks


def test_wechat_reply_rejects_unconfirmed_contact():
    engine = make_engine()
    engine.resolver = AppResolver()
    fake_win = object()
    hint = {"name": "微信", "processes": ["weixin.exe", "wechat.exe"]}
    with (
        patch.object(windows_actions, "open_or_focus", return_value=(hint, "focused")),
        patch.object(windows_actions, "find_window", return_value=fake_win),
        patch.object(windows_actions, "focus_window", return_value=True),
        patch.object(windows_actions, "_window_visible_rect", return_value=(0, 0, 1000, 720)),
        patch.object(windows_actions, "_iter_tree", return_value=[]),
        patch.object(windows_actions, "_ocr_region", return_value=[{"text": "文件传输助手", "score": 0.95, "cx": 520, "cy": 42, "rect": (460, 28, 580, 56)}]),
        patch.object(windows_actions, "_press_keys", return_value=None),
        patch.object(windows_actions, "_paste_text", return_value=None),
        patch.object(windows_actions.time, "sleep", return_value=None),
    ):
        try:
            engine._wechat_reply("张三", "测试")
        except ActionError as exc:
            assert "无法确认微信已打开" in str(exc), str(exc)
        else:
            raise AssertionError("unconfirmed WeChat contact must fail safely")


def test_collect_context_targets_locked_app_window():
    engine = make_engine()
    engine.resolver = AppResolver()
    fake_wechat = object()
    with (
        patch.object(windows_actions, "find_window", return_value=fake_wechat),
        patch.object(windows_actions, "foreground_window", side_effect=AssertionError("should inspect locked app window, not foreground")),
        patch.object(windows_actions, "window_info", return_value={"name": "微信", "process": "Weixin.exe", "pid": 123, "hwnd": 456}),
        patch.object(windows_actions, "_iter_tree", return_value=[]),
        patch.object(windows_actions, "_window_visible_rect", return_value=(0, 0, 1000, 720)),
        patch.object(windows_actions, "_ocr_region", return_value=[
            {"text": "今晚打游戏(7)", "score": 0.96, "cx": 180, "cy": 210, "rect": (110, 198, 250, 222)},
        ]),
    ):
        ctx = engine._collect_context(app="微信")
    assert ctx["ok"] is True, ctx
    assert ctx["targetApp"] == "微信", ctx
    assert ctx["active"]["app"] == "Weixin.exe", ctx
    assert any(el["name"] == "今晚打游戏(7)" and el["type"] == "OcrText" for el in ctx["elements"]), ctx


def main():
    test_tag_labels()
    test_pick_song_prefers_query_artist()
    test_pick_song_penalizes_covers()
    test_search_music_action_validation()
    test_search_music_falls_back_to_browser()
    test_search_music_in_app_hover_click_fallback()
    test_ui_click_ocr_fallback_for_search_box()
    test_search_music_uses_orpheus_song_id()
    test_ensure_music_app_moves_cursor()
    test_wechat_reply_ocr_fallback_group_name()
    test_wechat_reply_rejects_unconfirmed_contact()
    test_collect_context_targets_locked_app_window()
    print("media action tests passed: tag labels, song ranking, cover penalty, validation, browser fallback, in-app hover search, OCR ui_click, orpheus playback, cursor-on-open, WeChat OCR reply, locked-app context")


if __name__ == "__main__":
    main()
