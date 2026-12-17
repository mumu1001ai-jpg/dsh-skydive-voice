"""Whitelisted Windows actions for the Skydive voice plugin.

The planner (the DSH model) only ever emits JSON action objects.  This module
validates those objects and turns them into a small set of local operations.
There is no arbitrary command execution and no shell interpolation.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import queue
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from typing import Any

import psutil

from windows_apps import (
    HOMEPAGE,
    AppNotFound,
    AppResolver,
    find_window,
    focus_window,
    foreground_window,
    list_top_windows,
    open_or_focus,
    window_rect_basic,
    window_info,
)

SEARCH_ENGINES = {
    "baidu": "https://www.baidu.com/s?wd=",
    "bing": "https://www.bing.com/search?q=",
    "google": "https://www.google.com/search?q=",
}

NETEASE_CLOUDSEARCH_ENDPOINT = "https://music.163.com/api/cloudsearch/pc"
NETEASE_SEARCH_ENDPOINT = "https://music.163.com/api/search/get/web"

_COVER_VARIANT_WORDS = (
    "翻唱", "伴奏", "钢琴", "纯音乐", "铃声", "dj", "remix", "live", "现场", "吉他", "古筝", "二胡", "粤语", "cover",
)


def _song_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def _pick_song(query: str, songs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the closest usable NetEase song result, preferring originals over covers."""
    raw_query = str(query or "").strip()
    wanted = _song_text(raw_query)
    raw_query_lower = raw_query.lower()
    tokens = [
        _song_text(token) for token in re.split(r"\s+", raw_query) if _song_text(token)
    ]
    best: tuple[float, int, dict[str, Any]] | None = None
    for index, song in enumerate(songs):
        if not isinstance(song, dict):
            continue
        song_id = song.get("id")
        if isinstance(song_id, bool) or not isinstance(song_id, (int, str)):
            continue
        if isinstance(song_id, str) and not song_id.isdigit():
            continue
        name = str(song.get("name") or "").strip()
        if not name:
            continue
        name_lower = name.lower()
        title = _song_text(name)
        artists = song.get("artists") or song.get("ar") or []
        artist_names = [
            str(item.get("name") or "").strip()
            for item in artists
            if isinstance(item, dict) and item.get("name")
        ]
        artist_text = _song_text(" ".join(artist_names))
        score = 0.0
        if wanted:
            if title == wanted:
                score += 1000.0
            elif wanted in title or (title and title in wanted):
                score += 420.0
            for token in tokens:
                if token in title:
                    score += 60.0
                if token and token in artist_text:
                    score += 140.0
            if artist_text and (artist_text in wanted or wanted in artist_text):
                score += 360.0
        # Penalize cover / piano / DJ / live variants unless user asked for them.
        combined_lower = f"{name_lower} {' '.join(artist_names).lower()}"
        for tag in _COVER_VARIANT_WORDS:
            if tag in combined_lower and tag not in raw_query_lower:
                score -= 180.0
        if "原唱" in name_lower and "原唱" not in raw_query_lower:
            score -= 220.0
        popularity = song.get("pop")
        if isinstance(popularity, (int, float)):
            score += float(popularity) * 0.8
        # Prefer NetEase's earlier hits when names are otherwise equivalent.
        score -= index * 0.05
        candidate = (score, -index, song)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    return best[2] if best else None

MEDIA_KEYS = {
    "playpause": ("playpause", "播放/暂停"),
    "nexttrack": ("nexttrack", "下一首"),
    "prevtrack": ("prevtrack", "上一首"),
    "stop": ("stop", "停止播放"),
    "volumeup": ("volumeup", "调大音量"),
    "volumedown": ("volumedown", "调小音量"),
    "mute": ("volumemute", "静音"),
}

MEDIA_ALIASES = {
    "play": "playpause",
    "pause": "playpause",
    "play_pause": "playpause",
    "toggle": "playpause",
    "toggle_play_pause": "playpause",
    "next": "nexttrack",
    "next_song": "nexttrack",
    "nextsong": "nexttrack",
    "prev": "prevtrack",
    "previous": "prevtrack",
    "prev_song": "prevtrack",
    "prevsong": "prevtrack",
    "volume_up": "volumeup",
    "louder": "volumeup",
    "volume_down": "volumedown",
    "quieter": "volumedown",
    "volumemute": "mute",
    "volume_mute": "mute",
}

ACTION_TYPES = {
    "open_app", "focus_app", "media", "play_music", "pause_music",
    "open_url", "search_web", "press_key", "type_text", "wait",
    "ui_click", "open_comments", "wechat_reply", "search_music",
}

ACTION_FIELDS: dict[str, set[str]] = {
    "open_app": {"app"},
    "focus_app": {"app"},
    "media": {"key"},
    "play_music": {"app"},
    "pause_music": {"app"},
    "open_url": {"url"},
    "search_web": {"query", "engine"},
    "press_key": {"keys"},
    "type_text": {"text"},
    "wait": {"ms"},
    "ui_click": {"name", "app", "control_type", "exact"},
    "open_comments": {"app"},
    "wechat_reply": {"contact", "message"},
    "search_music": {"query", "app"},
}


class ActionError(Exception):
    """A user-readable action validation or execution failure."""


# --------------------------------------------------------------- validation


def _text(
    data: dict[str, Any],
    field: str,
    *,
    max_len: int,
    required: bool = True,
    allow_empty: bool = False,
) -> str | None:
    value = data.get(field)
    if value is None:
        if required:
            raise ActionError(f"动作缺少参数：{field}")
        return None
    if not isinstance(value, str):
        raise ActionError(f"参数 {field} 必须是文字。")
    value = value.strip()
    if not value and not allow_empty:
        raise ActionError(f"参数 {field} 不能为空。")
    if len(value) > max_len:
        raise ActionError(f"参数 {field} 太长了（最多 {max_len} 个字符）。")
    return value


def _integer(data: dict[str, Any], field: str, *, minimum: int, maximum: int) -> int:
    value = data.get(field)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ActionError(f"参数 {field} 必须是整数。") from None
    if number < minimum or number > maximum:
        raise ActionError(f"参数 {field} 超出范围（{minimum}–{maximum}）。")
    return number


def _normalize_keys(value: str) -> list[str]:
    tokens = [token.strip().lower() for token in re.split(r"[+\s]+", value.strip()) if token.strip()]
    if not tokens:
        raise ActionError("没有提供要按的键。")
    if len(tokens) > 4:
        raise ActionError("一次最多按 4 个键的组合。")
    aliases = {
        "control": "ctrl",
        "ctl": "ctrl",
        "windows": "winleft",
        "win": "winleft",
        "meta": "winleft",
        "return": "enter",
        "escape": "esc",
        "del": "delete",
    }
    normalized = [aliases.get(token, token) for token in tokens]
    for token in normalized:
        if not re.fullmatch(r"[a-z0-9_]+", token):
            raise ActionError(f"不支持的按键：{token}")
    try:
        import pyautogui
        known = set(pyautogui.KEYBOARD_KEYS)
    except Exception:
        known = set()
    if known:
        for token in normalized:
            if token not in known:
                raise ActionError(f"不支持的按键：{token}")
    return normalized


def validate_action(raw: Any) -> dict[str, Any]:
    """Return a normalized action, or raise ActionError.

    Unknown action types and unknown fields are rejected so that a mistaken
    model response cannot smuggle a shell-like payload into the executor.
    """
    if not isinstance(raw, dict):
        raise ActionError("动作必须是一个 JSON 对象。")
    kind = raw.get("type")
    if not isinstance(kind, str) or kind not in ACTION_TYPES:
        raise ActionError(f"不支持的动作类型：{kind!r}")
    extra = set(raw) - {"type"} - ACTION_FIELDS[kind]
    if extra:
        raise ActionError(f"动作 {kind} 包含不支持的字段：{', '.join(sorted(extra))}")
    action: dict[str, Any] = {"type": kind}

    if kind in ("open_app", "focus_app", "open_comments"):
        action["app"] = _text(raw, "app", max_len=80)
    elif kind == "media":
        key = _text(raw, "key", max_len=30, required=True).lower()
        key = MEDIA_ALIASES.get(key, key)
        if key not in MEDIA_KEYS:
            raise ActionError(f"不支持的媒体键：{raw.get('key')!r}")
        action["key"] = key
    elif kind in ("play_music", "pause_music"):
        app = _text(raw, "app", max_len=80, required=False)
        if app:
            action["app"] = app
    elif kind == "open_url":
        url = _text(raw, "url", max_len=2000)
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ActionError("只能打开 http 或 https 网页。")
        action["url"] = url
    elif kind == "search_web":
        action["query"] = _text(raw, "query", max_len=200)
        engine = _text(raw, "engine", max_len=20, required=False)
        if engine:
            engine = engine.lower()
            if engine not in SEARCH_ENGINES:
                raise ActionError("搜索引擎只能是 baidu、bing 或 google。")
            action["engine"] = engine
    elif kind == "search_music":
        action["query"] = _text(raw, "query", max_len=200)
        app = _text(raw, "app", max_len=80, required=False)
        if app:
            action["app"] = app
    elif kind == "press_key":
        keys = _text(raw, "keys", max_len=80)
        normalized = _normalize_keys(keys)
        action["keys"] = "+".join(normalized)
    elif kind == "type_text":
        action["text"] = _text(raw, "text", max_len=2000)
    elif kind == "wait":
        action["ms"] = _integer(raw, "ms", minimum=50, maximum=5000)
    elif kind == "ui_click":
        action["name"] = _text(raw, "name", max_len=80)
        app = _text(raw, "app", max_len=80, required=False)
        if app:
            action["app"] = app
        control_type = _text(raw, "control_type", max_len=40, required=False)
        if control_type:
            action["control_type"] = control_type.lower().removesuffix("control")
        exact = raw.get("exact")
        if exact is not None:
            if not isinstance(exact, bool):
                raise ActionError("参数 exact 必须是布尔值。")
            action["exact"] = exact
    elif kind == "wechat_reply":
        action["contact"] = _text(raw, "contact", max_len=60)
        action["message"] = _text(raw, "message", max_len=500)
    return action


def action_label(action: dict[str, Any]) -> str:
    """A short Chinese summary shown in the plugin history."""
    kind = action["type"]
    if kind == "open_app":
        return f"打开{action['app']}"
    if kind == "focus_app":
        return f"切换到{action['app']}"
    if kind == "media":
        return f"媒体控制：{MEDIA_KEYS[action['key']][1]}"
    if kind == "play_music":
        return f"播放音乐：{action.get('app') or '当前音乐软件'}"
    if kind == "pause_music":
        return "暂停音乐"
    if kind == "open_url":
        return "打开网页"
    if kind == "search_web":
        query = action["query"]
        return f"搜索「{query[:28]}{'…' if len(query) > 28 else ''}」"
    if kind == "search_music":
        query = action["query"]
        return f"在{action.get('app') or '网易云音乐'}搜索并播放「{query[:24]}{'…' if len(query) > 24 else ''}」"
    if kind == "press_key":
        return f"按键 {action['keys']}"
    if kind == "type_text":
        return "输入文字"
    if kind == "wait":
        return f"等待 {action['ms']} 毫秒"
    if kind == "ui_click":
        return f"点击「{action['name']}」"
    if kind == "open_comments":
        return f"打开{action['app']}的评论"
    if kind == "wechat_reply":
        return f"微信回复 {action['contact']}"
    return kind


# ------------------------------------------------------------------- worker


class _AutomationWorker:
    """A single daemon thread with COM initialized for UI Automation."""

    def __init__(self, name: str = "skydive-automation") -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            import comtypes
            comtypes.CoInitializeEx(comtypes.COINIT_APARTMENTTHREADED)
        except Exception:
            pass
        while True:
            item = self._queue.get()
            if item is None:
                return
            fn, future = item
            try:
                future.set_result(fn())
            except BaseException as exc:  # noqa: BLE001 - reported to the caller
                try:
                    future.set_exception(exc)
                except Exception:
                    pass

    def submit(self, fn, timeout: float):
        future: concurrent.futures.Future = concurrent.futures.Future()
        self._queue.put((fn, future))
        return future.result(timeout=timeout)


# --------------------------------------------------------------- UI helpers


def _uia():
    import uiautomation as auto
    return auto


def _rect(node: Any) -> tuple[int, int, int, int]:
    try:
        rect = node.BoundingRectangle
        return int(rect.left), int(rect.top), int(rect.width()), int(rect.height())
    except Exception:
        return 0, 0, 0, 0


def _iter_tree(root: Any, *, max_nodes: int = 600, max_depth: int = 10, budget: float = 2.5):
    """Breadth-first traversal with hard node/depth/time limits."""
    deadline = time.monotonic() + budget
    queue: deque[tuple[Any, int]] = deque([(root, 0)])
    seen = 0
    while queue and seen < max_nodes:
        if time.monotonic() > deadline:
            return
        node, depth = queue.popleft()
        seen += 1
        yield node
        if depth >= max_depth:
            continue
        try:
            children = node.GetChildren()
        except Exception:
            children = []
        for child in list(children or [])[:80]:
            queue.append((child, depth + 1))


def _control_enabled(node: Any) -> bool:
    try:
        return bool(node.IsEnabled)
    except Exception:
        return True


def _visible(node: Any) -> bool:
    left, top, width, height = _rect(node)
    if width <= 0 or height <= 0:
        return False
    try:
        if node.IsOffscreen():
            return False
    except Exception:
        pass
    return True


def _paste_text(text: str, settle: float = 0.25) -> None:
    import pyautogui
    import pyperclip

    old = None
    try:
        previous = pyperclip.paste()
        if isinstance(previous, str) and previous:
            old = previous
    except Exception:
        old = None
    pyperclip.copy(text)
    time.sleep(0.04)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(settle)
    # Restore text clipboards so the assistant is less disruptive.  A
    # non-text clipboard is left alone because pyperclip cannot preserve it.
    if old:
        try:
            pyperclip.copy(old)
        except Exception:
            pass


def _press_keys(keys: str, repeat: int = 1, gap: float = 0.04) -> None:
    import pyautogui

    tokens = keys.split("+")
    for _ in range(max(1, repeat)):
        if len(tokens) == 1:
            pyautogui.press(tokens[0])
        else:
            pyautogui.hotkey(*tokens)
        if gap:
            time.sleep(gap)


def _window_for_hint(hint: dict[str, Any], timeout: float = 0.0):
    return find_window(hint, timeout=timeout)


def _focus_hint_window(hint: dict[str, Any], timeout: float = 0.0) -> bool:
    window = _window_for_hint(hint, timeout=timeout)
    if window is None:
        return False
    return focus_window(window, settle=0.15)


def _foreground_hint() -> tuple[dict[str, Any] | None, Any | None]:
    window = foreground_window()
    if window is None:
        return None, None
    info = window_info(window)
    hint = {
        "name": info["name"],
        "processes": [info["process"]] if info["process"] else [],
        "titles": [info["name"]] if info["name"] else [],
        "class_names": [info["class_name"]] if info["class_name"] else [],
    }
    return hint, window


_OCR_ENGINE: Any = None
_OCR_INIT_FAILED = False
_OCR_LOCK = threading.Lock()


def _get_ocr_engine():
    """Lazily initialize local RapidOCR for CEF/Electron/canvas visual fallback."""
    global _OCR_ENGINE, _OCR_INIT_FAILED
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    if _OCR_INIT_FAILED:
        return None
    with _OCR_LOCK:
        if _OCR_ENGINE is not None:
            return _OCR_ENGINE
        if _OCR_INIT_FAILED:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
            return _OCR_ENGINE
        except Exception:
            _OCR_INIT_FAILED = True
            return None


def _ocr_region(bbox: tuple[int, int, int, int]) -> list[dict[str, Any]]:
    """Capture a screen bounding box and return recognized text boxes in screen coords."""
    left, top, right, bottom = (int(v) for v in bbox)
    if right - left < 16 or bottom - top < 16:
        return []
    ocr = _get_ocr_engine()
    if ocr is None:
        return []
    try:
        import numpy as np
        from PIL import ImageGrab

        img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        arr = np.asarray(img.convert("RGB"))
        result, _elapse = ocr(arr)
    except Exception:
        return []
    if not result:
        return []
    items: list[dict[str, Any]] = []
    for entry in result:
        if not entry or len(entry) < 3:
            continue
        box, text, score = entry[0], str(entry[1] or "").strip(), float(entry[2] or 0.0)
        if not text or score < 0.45:
            continue
        try:
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
            x1 = left + int(round(min(xs)))
            y1 = top + int(round(min(ys)))
            x2 = left + int(round(max(xs)))
            y2 = top + int(round(max(ys)))
            items.append({
                "text": text,
                "score": score,
                "cx": (x1 + x2) // 2,
                "cy": (y1 + y2) // 2,
                "rect": (x1, y1, x2, y2),
            })
        except Exception:
            continue
    return items


def _window_visible_rect(window: Any) -> tuple[int, int, int, int] | None:
    try:
        hwnd = int(window.NativeWindowHandle)
        rect = window_rect_basic(hwnd)
        if rect and (rect[2] - rect[0]) > 40 and (rect[3] - rect[1]) > 40 and rect[0] > -30000 and rect[1] > -30000:
            return rect
    except Exception:
        pass
    left, top, width, height = _rect(window)
    if width > 40 and height > 40 and left > -30000 and top > -30000:
        return left, top, left + width, top + height
    return None


def _is_search_control_name(name: str, control_type: str | None = None) -> bool:
    if (control_type or "").lower().removesuffix("control") == "edit":
        return True
    low = str(name or "").lower()
    return any(k in low for k in ("搜索", "查找", "输入框", "search", "find"))


# ============================================================== ActionEngine


class ActionEngine:
    def __init__(
        self,
        data_dir: str | None = None,
        *,
        music_app: str = "网易云音乐",
        search_engine: str = "baidu",
    ) -> None:
        self.resolver = AppResolver(data_dir)
        self.music_app = music_app or "网易云音乐"
        self.search_engine = search_engine if search_engine in SEARCH_ENGINES else "baidu"
        self.cursor_follow = True
        self.cursor_follower: Any = None
        self._worker = _AutomationWorker()
        # Audio metering uses a separate COM thread so periodic media
        # probes never delay UI Automation or action execution.
        self._audio_worker = _AutomationWorker("skydive-audio-meter")

    def _pause_cursor_follower(self, seconds: float = 1.2) -> None:
        follower = getattr(self, "cursor_follower", None)
        if follower is not None and hasattr(follower, "pause_for"):
            try:
                follower.pause_for(seconds)
            except Exception:
                pass

    def _hover_and_click(
        self,
        x: int,
        y: int,
        *,
        hover_s: float = 0.14,
        double: bool = False,
        duration: float = 0.14,
    ) -> None:
        """Move the real cursor into a target, wait for hover activation, then click.

        Apps like NetEase Cloud Music PC (CEF) require the pointer to enter
        the search bar or song row before clicking accepts focus/play.
        """
        import pyautogui

        self._pause_cursor_follower(max(1.2, duration + hover_s + 0.6))
        try:
            pyautogui.moveTo(int(x), int(y), duration=duration)
        except Exception:
            from windows_apps import set_cursor_position_basic
            set_cursor_position_basic(int(x), int(y))
        if hover_s > 0:
            time.sleep(hover_s)
        if double:
            pyautogui.doubleClick(int(x), int(y))
        else:
            pyautogui.click(int(x), int(y))

    # ------------------------------------------------------------- public API

    def execute(self, raw: Any) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            action = validate_action(raw)
        except ActionError as exc:
            return self._failure(None, str(exc), started)
        label = action_label(action)
        try:
            result = self._worker.submit(lambda a=action: self._run(a), timeout=22.0)
            if not isinstance(result, dict):
                result = {"ok": True}
            result.setdefault("ok", True)
            result.setdefault("label", label)
            result["type"] = action["type"]
            result["ms"] = round((time.perf_counter() - started) * 1000.0, 1)
            result.setdefault("verified", True)
            return result
        except concurrent.futures.TimeoutError:
            return self._failure(action["type"], "动作执行超时。", started, label)
        except AppNotFound as exc:
            return self._failure(action["type"], str(exc), started, label)
        except ActionError as exc:
            return self._failure(action["type"], str(exc), started, label)
        except Exception as exc:  # noqa: BLE001 - kept as a user-readable message
            return self._failure(action["type"], f"执行失败：{exc}", started, label)

    def context(self, *, timeout: float = 2.2, app: str | None = None) -> dict[str, Any]:
        try:
            return self._worker.submit(lambda: self._collect_context(app=app), timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "elements": []}

    def media_state(self, *, timeout: float = 1.2) -> dict[str, Any]:
        """Report whether system media output is audible (metadata only)."""
        try:
            result = self._audio_worker.submit(self._media_probe, timeout=timeout)
            return result if isinstance(result, dict) else {"active": False}
        except Exception as exc:  # noqa: BLE001
            return {
                "active": False,
                "playing": False,
                "measured": False,
                "source": None,
                "error": f"{type(exc).__name__}: {exc}",
            }

    # ------------------------------------------------------------- internals

    @staticmethod
    def _failure(kind: str | None, message: str, started: float, label: str = "") -> dict[str, Any]:
        return {
            "ok": False,
            "type": kind,
            "label": label,
            "error": message,
            "message": message,
            "ms": round((time.perf_counter() - started) * 1000.0, 1),
            "verified": False,
        }

    def _run(self, action: dict[str, Any]) -> dict[str, Any]:
        kind = action["type"]
        if kind == "open_app":
            return self._open_app(action["app"])
        if kind == "focus_app":
            return self._focus_app(action["app"])
        if kind == "media":
            return self._media(action["key"])
        if kind == "play_music":
            return self._play_music(action.get("app"))
        if kind == "pause_music":
            return self._pause_music(action.get("app"))
        if kind == "open_url":
            return self._open_url(action["url"])
        if kind == "search_web":
            return self._search_web(action["query"], action.get("engine"))
        if kind == "search_music":
            return self._search_music(action["query"], action.get("app"))
        if kind == "press_key":
            return self._press_key(action["keys"])
        if kind == "type_text":
            return self._type_text(action["text"])
        if kind == "wait":
            time.sleep(action["ms"] / 1000.0)
            return {"ok": True, "message": f"等待了 {action['ms']} 毫秒"}
        if kind == "ui_click":
            return self._ui_click(
                action["name"],
                app=action.get("app"),
                control_type=action.get("control_type"),
                exact=bool(action.get("exact", False)),
            )
        if kind == "open_comments":
            return self._open_comments(action["app"])
        if kind == "wechat_reply":
            return self._wechat_reply(action["contact"], action["message"])
        raise ActionError(f"不支持的动作类型：{kind}")

    # ---------------------------------------------------------- apps & media

    def _open_app(self, app: str) -> dict[str, Any]:
        hint, outcome = open_or_focus(self.resolver, app)
        self._move_cursor_to_window(hint, timeout=0.8)
        name = hint.get("name", app)
        if outcome == "focused":
            return {"ok": True, "message": f"「{name}」已在运行，已切换过去。"}
        return {"ok": True, "message": f"已请求打开「{name}」。"}

    def _focus_app(self, app: str) -> dict[str, Any]:
        hint = self.resolver.resolve(app)
        window = _window_for_hint(hint, timeout=0.35)
        if window is None:
            raise ActionError(f"没有找到「{hint.get('name', app)}」的窗口。")
        focus_window(window, settle=0.15)
        self._move_cursor_to_window(hint, timeout=0.2)
        return {"ok": True, "message": f"已切换到「{hint.get('name', app)}」。"}

    def _media(self, key: str) -> dict[str, Any]:
        import pyautogui

        pyautogui_key, label = MEDIA_KEYS[key]
        if key in ("volumeup", "volumedown"):
            for _ in range(4):
                try:
                    pyautogui.press(pyautogui_key)
                except Exception:
                    pass
                time.sleep(0.035)
        elif key == "mute":
            pyautogui.press(pyautogui_key)
        else:
            pyautogui.press(pyautogui_key)
        time.sleep(0.05)
        return {"ok": True, "message": f"已发送媒体键：{label}。"}

    def _move_cursor_to_window(self, hint: dict[str, Any], *, timeout: float = 0.8) -> None:
        if not getattr(self, "cursor_follow", True):
            return
        try:
            window = _window_for_hint(hint, timeout=timeout)
            if window is None:
                return
            rect = window_rect_basic(int(window.NativeWindowHandle))
            if rect is None:
                return
            left, top, right, bottom = rect
            if right <= left or bottom <= top:
                return
            x = (left + right) // 2
            y = (top + bottom) // 2
            try:
                import pyautogui
                pyautogui.moveTo(x, y, duration=0.25)
            except Exception:
                from windows_apps import set_cursor_position_basic
                set_cursor_position_basic(x, y)
        except Exception:
            pass

    def _audio_peak(self, processes: list[str] | None = None, sample_seconds: float = 0.38) -> float:
        """Return the highest audio peak for matching app sessions.

        `processes=None` observes every audio session (used by "pause music"
        without a named app).  Pycaw is optional at runtime; callers handle an
        unavailable measurement themselves.
        """
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        names = {p.lower() for p in (processes or []) if p}
        meters: list[Any] = []
        for session in AudioUtilities.GetAllSessions():
            process = session.Process
            if process is None:
                continue
            try:
                name = process.name().lower()
            except Exception:
                continue
            if names and name not in names:
                continue
            if not names and name in ("audiodg.exe",):
                continue
            try:
                meters.append(session._ctl.QueryInterface(IAudioMeterInformation))
            except Exception:
                continue
        if not meters:
            return 0.0
        peak = 0.0
        deadline = time.monotonic() + sample_seconds
        while time.monotonic() < deadline:
            for meter in meters:
                try:
                    peak = max(peak, float(meter.GetPeakValue()))
                except Exception:
                    continue
            time.sleep(0.04)
        return peak

    def _media_probe(self) -> dict[str, Any]:
        """Measure system audio peaks; fall back to a running music app."""
        threshold = 0.004
        measured = False
        peak = 0.0
        error: str | None = None
        try:
            peak = self._audio_peak(processes=None, sample_seconds=0.2)
            measured = True
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
        if measured:
            playing = peak > threshold
            return {
                "active": playing,
                "playing": playing,
                "measured": True,
                "peak": round(peak, 4),
                "source": "audio" if playing else None,
                "musicAppRunning": None,
                "error": None,
            }
        music_running = False
        try:
            hint = self.resolver.resolve(self.music_app)
            music_running = self.resolver.process_running(hint.get("processes", []))
        except Exception:
            pass
        return {
            "active": music_running,
            "playing": music_running,
            "measured": False,
            "peak": 0.0,
            "source": "music-app" if music_running else None,
            "musicAppRunning": music_running,
            "error": error,
        }

    def _music_hint(self, app: str | None) -> dict[str, Any] | None:
        if app:
            return self.resolver.resolve(app)
        if not self.resolver.process_running(self.resolver.resolve(self.music_app).get("processes", [])):
            return None
        return self.resolver.resolve(self.music_app)

    def _ensure_music_app(self, app: str | None) -> dict[str, Any]:
        target = app or self.music_app
        hint, _outcome = open_or_focus(self.resolver, target, wait_window=3.5)
        # Give player UI/audio engines a brief moment after launch.
        if not _focus_hint_window(hint, timeout=0.2):
            time.sleep(0.25)
        self._move_cursor_to_window(hint, timeout=0.6)
        time.sleep(0.35)
        return hint

    def _play_music(self, app: str | None) -> dict[str, Any]:
        hint = self._ensure_music_app(app)
        target_name = hint.get("name", app or self.music_app)
        processes = hint.get("processes", [])
        try:
            peak = self._audio_peak(processes)
            if peak > 0.004:
                return {"ok": True, "message": f"「{target_name}」正在播放。"}
            _press_keys("playpause")
            time.sleep(0.2)
            return {
                "ok": True,
                "message": f"已在「{target_name}」发送播放键。" + self._playback_note(),
                "verified": False,
            }
        except Exception:
            # No measurement available: toggle once as the conservative
            # fallback for an explicit "play music" request.
            _press_keys("playpause")
            time.sleep(0.2)
            return {
                "ok": True,
                "message": f"已在「{target_name}」发送播放/暂停键。" + self._playback_note(),
                "verified": False,
            }

    def _pause_music(self, app: str | None) -> dict[str, Any]:
        processes: list[str] | None = None
        target_name = "当前音乐"
        if app:
            hint = self.resolver.resolve(app)
            target_name = hint.get("name", app)
            processes = hint.get("processes", [])
            if processes and not self.resolver.process_running(processes):
                return {"ok": True, "message": f"「{target_name}」当前没有在运行。"}
        else:
            hint = self._music_hint(None)
            if hint is None:
                return {"ok": True, "message": "当前没有在播放音乐。"}
            processes = hint.get("processes", []) or None
        try:
            peak = self._audio_peak(processes)
        except Exception:
            peak = None
        if peak is not None and peak <= 0.004:
            return {"ok": True, "message": f"「{target_name}」当前没有在播放。"}
        _press_keys("playpause")
        time.sleep(0.15)
        return {
            "ok": True,
            "message": f"已向「{target_name}」发送暂停键。" + ("" if peak is not None else self._playback_note()),
            "verified": peak is not None,
        }

    @staticmethod
    def _playback_note() -> str:
        return "（无法读取播放状态，结果未核实）"

    @staticmethod
    def _result_note() -> str:
        return "（动作已发送，结果未核实）"

    # ------------------------------------------------------------ web/keys

    def _open_url(self, url: str) -> dict[str, Any]:
        opened = webbrowser.open_new_tab(url)
        if not opened:
            raise ActionError("系统没有成功打开浏览器。")
        return {"ok": True, "message": "已在默认浏览器打开网页。"}

    def _search_web(self, query: str, engine: str | None) -> dict[str, Any]:
        engine_name = engine or self.search_engine
        base = SEARCH_ENGINES.get(engine_name, SEARCH_ENGINES[self.search_engine])
        url = base + urllib.parse.quote_plus(query)
        opened = webbrowser.open_new_tab(url)
        if not opened:
            raise ActionError("系统没有成功打开浏览器。")
        return {
            "ok": True,
            "message": f"已在浏览器搜索：{query}",
        }

    def _query_netease_songs(self, query: str) -> list[dict[str, Any]]:
        params = urllib.parse.urlencode({"s": query, "type": 1, "limit": 12, "offset": 0})
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Referer": "https://music.163.com/",
        }
        last_exc: Exception | None = None
        for endpoint in (NETEASE_CLOUDSEARCH_ENDPOINT, NETEASE_SEARCH_ENDPOINT):
            request = urllib.request.Request(f"{endpoint}?{params}", headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=7.0) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                result = payload.get("result") if isinstance(payload, dict) else None
                songs = result.get("songs") if isinstance(result, dict) else None
                if isinstance(songs, list) and songs:
                    return songs
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                continue
        if last_exc is not None:
            raise last_exc
        return []

    def _find_netease_search_box(
        self,
        window: Any,
        win_rect: tuple[int, int, int, int],
    ) -> tuple[int, int, str]:
        """Locate NetEase Cloud Music's top search box via UIA -> RapidOCR -> DPI anchor."""
        left, top, right, bottom = win_rect
        width = right - left
        height = bottom - top

        # Tier 1: UI Automation (works when CEF accessibility is enabled).
        try:
            for node in _iter_tree(window, max_nodes=220, max_depth=8, budget=0.8):
                try:
                    ctype = str(node.ControlTypeName or "").lower()
                    name = str(node.Name or "").lower()
                except Exception:
                    continue
                if ctype != "editcontrol" and "搜索" not in name and "search" not in name:
                    continue
                if not _visible(node) or not _control_enabled(node):
                    continue
                nl, nt, nw, nh = _rect(node)
                if nw >= 80 and nh >= 18 and nt <= top + 140:
                    return nl + nw // 2, nt + nh // 2, "uia"
        except Exception:
            pass

        # Tier 2: RapidOCR on the top header bar (fast: crops only top ~100 px).
        header_bottom = min(bottom, top + max(96, min(130, int(height * 0.14))))
        ocr_items = _ocr_region((left, top, right, header_bottom))
        search_band_x1 = left + int(width * 0.14)
        search_band_x2 = left + int(width * 0.68)
        best_ocr: tuple[int, int, int] | None = None
        for item in ocr_items:
            cx, cy = item["cx"], item["cy"]
            if not (search_band_x1 <= cx <= search_band_x2 and top + 10 <= cy <= top + 92):
                continue
            text = item["text"].lower()
            prio = 0
            if any(k in text for k in ("大家都在搜", "搜索", "热搜", "单曲", "歌手", "音乐", "search")):
                prio += 100
            else:
                # NetEase search box often displays a trending song placeholder inside the bar.
                prio += 40
            if best_ocr is None or prio > best_ocr[0]:
                best_ocr = (prio, cx, cy)
        if best_ocr is not None:
            return best_ocr[1], best_ocr[2], "ocr"

        # Tier 3: DPI-aware proportional top-bar anchor for NetEase PC 2.x / 3.x.
        anchor_x = left + min(max(int(width * 0.34), 230), 460)
        anchor_y = top + min(max(int(height * 0.05), 28), 48)
        return anchor_x, anchor_y, "anchor"

    def _play_netease_search_result_ocr(
        self,
        win_rect: tuple[int, int, int, int],
        query: str,
    ) -> bool:
        """Use RapidOCR on NetEase's search result area to click Play All or double-click top match."""
        left, top, right, bottom = win_rect
        width = right - left
        height = bottom - top
        body_top = top + min(max(int(height * 0.12), 85), 140)
        body_bottom = bottom - min(max(int(height * 0.10), 70), 110)
        if body_bottom <= body_top + 60:
            return False
        ocr_items = _ocr_region((left + int(width * 0.12), body_top, right - 20, body_bottom))
        if not ocr_items:
            return False

        wanted = _song_text(query)
        tokens = [_song_text(t) for t in re.split(r"\s+", query.strip()) if _song_text(t)]

        # Option A: Locate the matched song row and double-click it (most direct in NetEase PC).
        song_candidates: list[tuple[int, int, dict[str, Any]]] = []
        play_all_btn: dict[str, Any] | None = None
        for item in ocr_items:
            text_norm = _song_text(item["text"])
            if not text_norm:
                continue
            if "播放全部" in item["text"] and play_all_btn is None:
                play_all_btn = item
            # Skip header tabs like "单曲", "歌手", "专辑", "搜索"
            if item["cy"] < body_top + 60:
                continue
            score = 0
            if wanted and text_norm == wanted:
                score += 100
            elif wanted and (wanted in text_norm or (len(text_norm) >= 2 and text_norm in wanted)):
                score += 70
            elif tokens and any(len(tok) >= 2 and tok in text_norm for tok in tokens):
                score += 45
            if score > 0:
                # Prefer higher-ranked (smaller y) song rows.
                song_candidates.append((score, -item["cy"], item))

        if song_candidates:
            song_candidates.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
            chosen = song_candidates[0][2]
            self._hover_and_click(chosen["cx"], chosen["cy"], hover_s=0.14, double=True)
            return True

        if play_all_btn is not None:
            self._hover_and_click(play_all_btn["cx"], play_all_btn["cy"], hover_s=0.14, double=False)
            return True
        return False

    def _search_netease_in_app(self, hint: dict[str, Any], query: str) -> dict[str, Any] | None:
        """Search and start playback directly inside NetEase Cloud Music using mouse hover-click."""
        window = find_window(hint, timeout=1.2)
        if window is None:
            return None
        focus_window(window, settle=0.2)
        win_rect = _window_visible_rect(window)
        if win_rect is None:
            return None

        sx, sy, method = self._find_netease_search_box(window, win_rect)
        # Hover the real cursor into the search box before clicking so CEF hover-gated
        # search inputs expand and accept keyboard focus reliably.
        self._hover_and_click(sx, sy, hover_s=0.16, double=False, duration=0.14)
        time.sleep(0.12)
        # Second click inside the same coordinates guarantees caret focus if the first
        # click only activated the window/search bar.
        self._hover_and_click(sx, sy, hover_s=0.05, double=False, duration=0.04)
        time.sleep(0.08)
        _press_keys("ctrl+a")
        time.sleep(0.04)
        _press_keys("backspace")
        time.sleep(0.04)
        _paste_text(query, settle=0.18)
        _press_keys("enter")
        time.sleep(0.95)

        played = self._play_netease_search_result_ocr(win_rect, query)
        if played:
            time.sleep(0.65)
        verified = False
        try:
            refreshed = find_window(hint, timeout=0.6) or window
            current_title = str(window_info(refreshed).get("name") or "")
            verified = bool(_song_text(query) and _song_text(query) in _song_text(current_title))
        except Exception:
            verified = False
        if not verified and played:
            try:
                peak = self._audio_peak(hint.get("processes", []), sample_seconds=0.32)
                verified = peak > 0.004
            except Exception:
                verified = False

        reply = (
            f"已在网易云搜索并播放《{query}》。"
            if (played and verified)
            else (
                f"已在网易云搜索《{query}》并尝试点击播放。"
                if played
                else f"已在网易云搜索框输入并搜索《{query}》，请在列表中确认播放。"
            )
        )
        return {
            "ok": True,
            "verified": verified,
            "label": f"网易云搜索《{query}》",
            "message": reply,
            "reply": reply,
            "query": query,
            "song": None,
            "fallback": None,
            "searchMethod": method,
        }

    def _search_music(self, query: str, app: str | None) -> dict[str, Any]:
        target = app or self.music_app
        if _song_text(target) not in {"网易云音乐", "网易云", "cloudmusic", "neteasemusic"}:
            raise ActionError("search_music 当前只支持网易云音乐。")
        hint = self._ensure_music_app(app)
        api_error: str | None = None
        songs: list[dict[str, Any]] = []
        try:
            songs = self._query_netease_songs(query)
        except Exception as exc:  # noqa: BLE001
            api_error = type(exc).__name__

        chosen = _pick_song(query, songs) if songs else None
        if chosen:
            song_id = str(chosen.get("id", ""))
            if song_id.isdigit():
                song_name = str(chosen.get("name") or query).strip()
                artists = chosen.get("artists") or chosen.get("ar") or []
                artist_names = [
                    str(item.get("name") or "").strip()
                    for item in artists
                    if isinstance(item, dict) and item.get("name")
                ]
                artist_text = "、".join(artist_names)
                uri = f"orpheus://song/{song_id}/?autoplay=1"
                try:
                    os.startfile(uri)
                except Exception:
                    uri = ""
                if uri:
                    time.sleep(0.9)
                    verified = False
                    try:
                        window = find_window(hint, timeout=1.0)
                        if window is not None:
                            current_title = str(window_info(window).get("name") or "")
                            verified = bool(
                                _song_text(song_name)
                                and _song_text(song_name) in _song_text(current_title)
                            )
                    except Exception:
                        verified = False
                    if verified:
                        title = f"《{song_name}》" + (f" - {artist_text}" if artist_text else "")
                        reply = f"已在网易云播放{title}。"
                        return {
                            "ok": True,
                            "verified": True,
                            "label": f"网易云播放{title}",
                            "message": reply,
                            "reply": reply,
                            "query": query,
                            "song": {"id": int(song_id), "name": song_name, "artists": artist_names},
                            "fallback": None,
                        }
                    # If orpheus:// did not switch the live client track, fall through to
                    # real mouse-hover in-app search so the NetEase search box works reliably.
                    in_app = self._search_netease_in_app(hint, query)
                    if in_app is not None:
                        return in_app
                    title = f"《{song_name}》" + (f" - {artist_text}" if artist_text else "")
                    reply = f"已在网易云播放{title}。（请确认是否开始播放）"
                    return {
                        "ok": True,
                        "verified": False,
                        "label": f"网易云播放{title}",
                        "message": reply,
                        "reply": reply,
                        "query": query,
                        "song": {"id": int(song_id), "name": song_name, "artists": artist_names},
                        "fallback": None,
                    }

        # Public API failed or returned no usable song: try direct in-app search first.
        in_app = self._search_netease_in_app(hint, query)
        if in_app is not None:
            return in_app

        reason = (
            f"网易云搜索失败（{api_error}），已改用浏览器搜索。"
            if api_error
            else "网易云没有搜到这首歌，已改用浏览器搜索。"
        )
        return self._music_fallback(query, reason)

    def _music_fallback(self, query: str, prefix: str) -> dict[str, Any]:
        response = self._search_web(query, None)
        message = f"{prefix} {response.get('message') or ''}".strip()
        return {
            "ok": True,
            "verified": True,
            "label": "回退到浏览器搜索",
            "message": message,
            "reply": message,
            "query": query,
            "song": None,
            "fallback": "browser-search",
        }

    def _press_key(self, keys: str) -> dict[str, Any]:
        tokens = _normalize_keys(keys)
        _press_keys("+".join(tokens))
        return {"ok": True, "message": f"已发送按键 {keys}。"}

    def _type_text(self, text: str) -> dict[str, Any]:
        _paste_text(text)
        return {"ok": True, "message": "已通过剪贴板输入文字。", "verified": False}

    # ------------------------------------------------------------------- UIA

    def _find_ui_control(
        self,
        root_window: Any,
        name: str,
        *,
        control_type: str | None = None,
        exact: bool = False,
        budget: float = 2.4,
    ) -> Any | None:
        wanted = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(name or ""))).lower()
        if not wanted:
            return None
        wanted_type = (control_type or "").lower().removesuffix("control")
        candidates: list[tuple[int, Any]] = []
        for node in _iter_tree(root_window, max_nodes=600, max_depth=10, budget=budget):
            try:
                node_name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(node.Name or ""))).lower()
            except Exception:
                continue
            if not node_name:
                continue
            if exact:
                if node_name != wanted:
                    continue
            else:
                # "评论" should match "评论 1.2万"; avoid matching an unrelated
                # short fragment inside a long title.
                if wanted not in node_name:
                    continue
            try:
                node_type = str(node.ControlTypeName or "").lower().removesuffix("control")
            except Exception:
                node_type = ""
            if wanted_type and node_type != wanted_type:
                continue
            if not _control_enabled(node) or not _visible(node):
                continue
            priority = 0
            if node_name == wanted:
                priority += 20
            if node_type in ("button", "hyperlink", "tabitem", "listitem", "menuitem",
                             "splitbutton", "checkbox", "radiobutton", "treeitem"):
                priority += 10
            try:
                rect = _rect(node)
                priority += min(5, (rect[2] * rect[3]) // 50000)
            except Exception:
                pass
            candidates.append((priority, node))
            if len(candidates) >= 24:
                break
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _find_text_on_window_ocr(
        self,
        window: Any,
        name: str,
        *,
        exact: bool = False,
    ) -> dict[str, Any] | None:
        win_rect = _window_visible_rect(window)
        if win_rect is None:
            return None
        wanted = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(name or ""))).lower()
        if not wanted:
            return None
        items = _ocr_region(win_rect)
        best: tuple[int, float, dict[str, Any]] | None = None
        for item in items:
            candidate = re.sub(r"\s+", "", unicodedata.normalize("NFKC", item["text"])).lower()
            if not candidate:
                continue
            if exact:
                if candidate != wanted:
                    continue
                prio = 100
            else:
                if candidate == wanted:
                    prio = 100
                elif wanted in candidate:
                    prio = 70 - min(30, len(candidate) - len(wanted))
                elif len(candidate) >= 2 and candidate in wanted:
                    prio = 45
                else:
                    continue
            row = (prio, item["score"], item)
            if best is None or row[:2] > best[:2]:
                best = row
        return best[2] if best else None

    def _activate_control(self, node: Any, *, prefer_hover_click: bool = False) -> str:
        if prefer_hover_click:
            left, top, width, height = _rect(node)
            if width > 4 and height > 4 and left > -30000 and top > -30000:
                self._hover_and_click(left + width // 2, top + height // 2, hover_s=0.14)
                return "hover-click"
        auto = _uia()
        try:
            pattern = node.GetPattern(auto.PatternId.InvokePattern)
            if pattern is not None:
                if pattern.Invoke(waitTime=0.08):
                    return "invoke"
        except Exception:
            pass
        try:
            node.SetFocus()
        except Exception:
            pass
        try:
            node.Click(waitTime=0.08, simulateMove=False)
            return "click"
        except TypeError:
            try:
                node.Click(waitTime=0.08)
                return "click"
            except Exception as exc:
                raise ActionError(f"找到了控件，但无法点击：{exc}") from None
        except Exception as exc:
            raise ActionError(f"找到了控件，但无法点击：{exc}") from None

    def _target_window(self, hint: dict[str, Any] | None) -> Any | None:
        if hint is None:
            return foreground_window()
        window = find_window(hint, timeout=0.35)
        if window is not None:
            focus_window(window, settle=0.1)
        return window

    def _ui_click(
        self,
        name: str,
        *,
        app: str | None = None,
        control_type: str | None = None,
        exact: bool = False,
        hint: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if hint is None and app:
            hint = self.resolver.resolve(app)
        if hint is not None:
            window = find_window(hint, timeout=0.35)
            if window is None:
                raise ActionError(f"没有找到「{hint.get('name', app or '目标应用')}」的窗口。")
            focus_window(window, settle=0.12)
        else:
            window = foreground_window()
        if window is None:
            raise ActionError("没有可操作的前台窗口。")
        is_search = _is_search_control_name(name, control_type)
        node = self._find_ui_control(window, name, control_type=control_type, exact=exact)
        if node is not None:
            how = self._activate_control(node, prefer_hover_click=is_search)
            return {
                "ok": True,
                "message": f"已{('调用' if how == 'invoke' else '点击')}「{name}」。" + self._result_note(),
                "verified": False,
            }
        # Visual OCR fallback for CEF / Electron / DirectUI windows without UIA trees.
        ocr_hit = self._find_text_on_window_ocr(window, name, exact=exact)
        if ocr_hit is not None:
            self._hover_and_click(ocr_hit["cx"], ocr_hit["cy"], hover_s=0.16 if is_search else 0.10)
            return {
                "ok": True,
                "message": f"已通过视觉识别悬停并点击「{ocr_hit['text']}」。" + self._result_note(),
                "verified": False,
            }
        # NetEase search box fallback when user explicitly asks to click "搜索框" / "搜索".
        info = window_info(window)
        if is_search and info.get("process") == "cloudmusic.exe":
            win_rect = _window_visible_rect(window)
            if win_rect is not None:
                sx, sy, _method = self._find_netease_search_box(window, win_rect)
                self._hover_and_click(sx, sy, hover_s=0.16)
                return {
                    "ok": True,
                    "message": "已将鼠标移入并点击网易云搜索框。" + self._result_note(),
                    "verified": False,
                }
        raise ActionError(
            f"没有在当前窗口找到「{name}」控件或文字。请确认目标可见且未被遮挡。"
        )

    def _open_comments(self, app: str) -> dict[str, Any]:
        hint, _outcome = open_or_focus(self.resolver, app, wait_window=4.0)
        time.sleep(0.9)
        if not _focus_hint_window(hint, timeout=0.8):
            raise ActionError(f"没能找到「{hint.get('name', app)}」的窗口。")
        result = self._ui_click("评论", hint=hint)
        return {
            "ok": True,
            "message": result["message"],
            "verified": False,
        }

    def _edit_candidates(self, window: Any) -> list[tuple[int, Any]]:
        candidates: list[tuple[int, Any]] = []
        for node in _iter_tree(window, max_nodes=900, max_depth=12, budget=3.0):
            try:
                if str(node.ControlTypeName or "") != "EditControl":
                    continue
            except Exception:
                continue
            if not _control_enabled(node) or not _visible(node):
                continue
            left, top, width, height = _rect(node)
            if width < 30 or height < 15:
                continue
            candidates.append((width * height, node))
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates

    def _tree_has_name(self, window: Any, text: str, budget: float = 1.6) -> bool:
        wanted = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).lower()
        if not wanted:
            return False
        for node in _iter_tree(window, max_nodes=900, max_depth=12, budget=budget):
            try:
                name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(node.Name or ""))).lower()
            except Exception:
                continue
            if wanted and wanted in name:
                return True
        return False

    @staticmethod
    def _wechat_base_contact(contact: str) -> str:
        raw = str(contact or "").strip()
        stripped = re.sub(r"[（(]\d+[)）]\s*$", "", raw).strip()
        return stripped or raw

    @staticmethod
    def _ocr_text_matches_contact(text: str, full_contact: str, base_contact: str) -> bool:
        cand = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).lower()
        if not cand:
            return False
        cand_no_count = re.sub(r"\(\d+\)$", "", cand)
        for target in (full_contact, base_contact):
            needle = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(target or ""))).lower()
            if not needle:
                continue
            if cand == needle or cand_no_count == needle:
                return True
            if len(needle) >= 2 and needle in cand:
                return True
            if cand.endswith(("...", "…")):
                prefix = cand.rstrip(".…")
                if len(prefix) >= 3 and needle.startswith(prefix):
                    return True
        return False

    def _wechat_header_has_contact_ocr(
        self,
        win_rect: tuple[int, int, int, int] | None,
        full_contact: str,
        base_contact: str,
    ) -> bool:
        if win_rect is None:
            return False
        left, top, right, bottom = win_rect
        width = right - left
        height = bottom - top
        if width < 320 or height < 240:
            return False
        header_bbox = (
            left + int(width * 0.28),
            top,
            right,
            min(bottom, top + max(84, min(116, int(height * 0.16)))),
        )
        for item in _ocr_region(header_bbox):
            if self._ocr_text_matches_contact(item["text"], full_contact, base_contact):
                return True
        return False

    def _wechat_click_visible_chat_ocr(
        self,
        win_rect: tuple[int, int, int, int] | None,
        full_contact: str,
        base_contact: str,
    ) -> bool:
        """Click a matching chat directly in WeChat's left chat list when visible."""
        if win_rect is None:
            return False
        left, top, right, bottom = win_rect
        width = right - left
        height = bottom - top
        if width < 320 or height < 240:
            return False
        list_bbox = (
            left + 44,
            top + 48,
            left + int(width * 0.44),
            bottom - 12,
        )
        for item in _ocr_region(list_bbox):
            if self._ocr_text_matches_contact(item["text"], full_contact, base_contact):
                self._hover_and_click(item["cx"], item["cy"], hover_s=0.10, double=False)
                return True
        return False

    def _wechat_focus_compose_box(self, window: Any, win_rect: tuple[int, int, int, int] | None) -> bool:
        edits = self._edit_candidates(window)
        if edits:
            # Prefer bottom-right compose edit boxes over top-left search box.
            chosen = edits[0][1]
            if win_rect is not None:
                left, top, right, bottom = win_rect
                width = right - left
                right_edits = []
                for area, node in edits:
                    nl, nt, nw, nh = _rect(node)
                    if nl + nw // 2 >= left + int(width * 0.28) and nt >= top + 90:
                        right_edits.append((area, node))
                if right_edits:
                    chosen = right_edits[0][1]
            try:
                chosen.Click(waitTime=0.08, simulateMove=False)
                return True
            except TypeError:
                try:
                    chosen.Click(waitTime=0.08)
                    return True
                except Exception:
                    pass
            except Exception:
                pass
            try:
                chosen.SetFocus()
                return True
            except Exception:
                pass

        # WeChat 4.0 (Qt) often exposes no UIA EditControl; locate compose box visually.
        if win_rect is None:
            return False
        left, top, right, bottom = win_rect
        width = right - left
        height = bottom - top
        if width < 360 or height < 280:
            return False
        compose_bbox = (
            left + int(width * 0.30),
            top + int(height * 0.62),
            right,
            bottom,
        )
        send_hit = None
        for item in _ocr_region(compose_bbox):
            label = re.sub(r"\s+", "", item["text"]).lower()
            if label in ("发送", "发送(s)", "发送（s）", "send") or label.startswith("发送("):
                if item["cx"] >= left + int(width * 0.68) and item["cy"] >= bottom - 120:
                    send_hit = item
                    break
        if send_hit is not None:
            click_x = left + int(width * 0.56)
            click_y = max(top + int(height * 0.68), send_hit["cy"] - 72)
        else:
            click_x = left + int(width * 0.58)
            click_y = bottom - min(115, max(70, int(height * 0.14)))
        self._hover_and_click(click_x, click_y, hover_s=0.08, double=False, duration=0.10)
        return True

    def _wechat_reply(self, contact: str, message: str) -> dict[str, Any]:
        hint, outcome = open_or_focus(self.resolver, "微信", wait_window=4.0)
        time.sleep(0.35 if outcome == "focused" else 0.7)
        window = find_window(hint, timeout=1.2)
        if window is None:
            raise ActionError("没能找到微信窗口。请确认微信已经启动并登录。")
        focus_window(window, settle=0.25)
        win_rect = _window_visible_rect(window)
        base_contact = self._wechat_base_contact(contact)

        # Fast path 1: Chat is already open in the right-pane header.
        chat_confirmed = self._wechat_header_has_contact_ocr(win_rect, contact, base_contact)

        # Fast path 2: Contact/group is already visible in the left chat list.
        if not chat_confirmed:
            if self._wechat_click_visible_chat_ocr(win_rect, contact, base_contact):
                time.sleep(0.45)
                window = find_window(hint, timeout=0.6) or window
                win_rect = _window_visible_rect(window) or win_rect
                chat_confirmed = (
                    self._wechat_header_has_contact_ocr(win_rect, contact, base_contact)
                    or self._tree_has_name(window, base_contact)
                )

        # Standard path: WeChat global search (Ctrl+F) using stripped group name.
        if not chat_confirmed:
            _press_keys("ctrl+f")
            time.sleep(0.25)
            _paste_text(base_contact, settle=0.45)
            time.sleep(0.25)
            _press_keys("enter")
            time.sleep(0.85)
            window = find_window(hint, timeout=0.8) or window
            win_rect = _window_visible_rect(window) or win_rect
            chat_confirmed = (
                self._tree_has_name(window, base_contact)
                or self._wechat_header_has_contact_ocr(win_rect, contact, base_contact)
            )

        if not chat_confirmed:
            raise ActionError(
                f"无法确认微信已打开与「{contact}」的聊天，所以没有发送消息。"
            )
        if not self._wechat_focus_compose_box(window, win_rect):
            raise ActionError("已打开微信搜索，但没有可靠地找到聊天输入框，因此没有发送消息。")
        time.sleep(0.15)
        _paste_text(message, settle=0.25)
        time.sleep(0.18)
        _press_keys("enter")
        time.sleep(0.25)
        return {
            "ok": True,
            "message": f"已在微信中向「{contact}」发送。请在微信里确认消息是否发出。",
            "verified": False,
        }

    # --------------------------------------------------------------- context

    def _collect_context(self, app: str | None = None) -> dict[str, Any]:
        window = None
        resolved_target: str | None = None
        if app and str(app).strip():
            try:
                hint = self.resolver.resolve(str(app).strip())
                window = find_window(hint, timeout=0.25)
                if window is not None:
                    resolved_target = str(hint.get("name") or app).strip()
            except Exception:
                window = None
        used_foreground = False
        if window is None:
            window = foreground_window()
            used_foreground = True
        if window is None:
            return {"ok": True, "active": None, "elements": [], "targetApp": resolved_target, "at": int(time.time() * 1000)}
        info = window_info(window)
        music_processes: set[str] = set()
        try:
            hint = self.resolver.resolve(self.music_app)
            music_processes = {
                str(name).lower() for name in hint.get("processes", []) if name
            }
        except Exception:
            music_processes = set()
        process_name = str(info.get("process") or "").lower()
        title = str(info.get("name") or "")
        # Never send visible lyric lines into the planner as screen context.
        # Acoustic media isolation handles microphone echo separately.
        if process_name in music_processes or re.search(r"歌词|\blyrics?\b", title, re.IGNORECASE):
            return {
                "ok": True,
                "active": {
                    "title": info["name"],
                    "app": info["process"],
                    "pid": info["pid"],
                    "hwnd": info["hwnd"],
                },
                "elements": [],
                "targetApp": resolved_target,
                "filtered": "media-app",
                "at": int(time.time() * 1000),
            }
        elements: list[dict[str, str]] = []
        focused_name = ""
        if used_foreground:
            focused = None
            try:
                auto = _uia()
                focused = auto.GetForegroundControl()
            except Exception:
                focused = None
            if focused is not None:
                try:
                    focused_name = str(focused.Name or "")[:120]
                except Exception:
                    focused_name = ""
        deadline = time.monotonic() + 0.55
        count = 0
        for node in _iter_tree(window, max_nodes=260, max_depth=6, budget=0.55):
            if time.monotonic() > deadline or count >= 30:
                break
            try:
                name = str(node.Name or "").strip()
            except Exception:
                continue
            if not name:
                continue
            name = re.sub(r"\s+", " ", name).strip()
            if len(name) > 120:
                name = name[:119] + "…"
            try:
                control_type = str(node.ControlTypeName or "")
            except Exception:
                control_type = ""
            if not control_type:
                continue
            # Prefer the focused control and nearby interactive controls.
            if focused_name and name == focused_name:
                elements.insert(0, {"type": control_type, "name": name})
            else:
                elements.append({"type": control_type, "name": name})
            count += 1
        # Keep the focused control visible in the bounded snippet.
        if focused_name and not any(item["name"] == focused_name for item in elements[:1]):
            elements.insert(0, {"type": "Focused", "name": focused_name})
        # When UIA returns sparse nodes (typical of CEF / Electron / Qt WeChat 4.0),
        # enrich context with local OCR text labels so the planner sees visible UI items.
        ocr_threshold = 12 if process_name in ("weixin.exe", "wechat.exe") else 5
        if len(elements) <= ocr_threshold:
            win_rect = _window_visible_rect(window)
            if win_rect is not None:
                for hit in _ocr_region(win_rect)[:24]:
                    label = hit["text"][:100]
                    if label and not any(item["name"] == label for item in elements):
                        elements.append({"type": "OcrText", "name": label})
        return {
            "ok": True,
            "active": {
                "title": info["name"],
                "app": info["process"],
                "pid": info["pid"],
                "hwnd": info["hwnd"],
            },
            "elements": elements[:30],
            "targetApp": resolved_target,
            "at": int(time.time() * 1000),
        }
