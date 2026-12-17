"""Windows application discovery, launching, and window targeting helpers.

This module is intentionally limited to *starting* and *focusing* applications.
Every executable or shortcut it starts comes from a static allow-list,
Windows' Start Menu, the uninstall registry, an installed Start App, or the
user's own apps.json.  No shell strings are accepted from a model.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import webbrowser
import winreg
from pathlib import Path
from typing import Any

import psutil

HOMEPAGE = "https://www.baidu.com/"

# canonical key -> allowed facts.  Strings are normalized for matching; the
# executable/process lists are lowercase on purpose.
KNOWN_APPS: dict[str, dict[str, Any]] = {
    "网易云音乐": {
        "processes": ["cloudmusic.exe"],
        "exe_names": ["cloudmusic.exe"],
        "paths": [
            r"F:\CloudMusic\cloudmusic.exe",
            r"C:\Program Files (x86)\NetEase\CloudMusic\cloudmusic.exe",
            r"C:\Program Files\NetEase\CloudMusic\cloudmusic.exe",
        ],
        "launch_args": ["--force-renderer-accessibility"],
        "shortcut_names": ["网易云音乐", "网易云"],
        "titles": ["网易云音乐", "cloudmusic"],
    },
    "QQ音乐": {
        "processes": ["qqmusic.exe"],
        "exe_names": ["QQMusic.exe"],
        "shortcut_names": ["QQ音乐", "QQMusic"],
        "titles": ["QQ音乐"],
    },
    "微信": {
        "processes": ["weixin.exe", "wechat.exe"],
        "exe_names": ["Weixin.exe", "WeChat.exe"],
        "paths": [
            r"C:\Program Files\Tencent\Weixin\Weixin.exe",
            r"C:\Program Files (x86)\Tencent\WeChat\WeChat.exe",
            r"C:\Program Files\Tencent\WeChat\WeChat.exe",
            r"D:\Program Files\Tencent\WeChat\WeChat.exe",
            r"D:\Program Files (x86)\Tencent\WeChat\WeChat.exe",
        ],
        "shortcut_names": ["微信", "WeChat", "Weixin"],
        "titles": ["微信", "Weixin", "WeChat"],
    },
    "QQ": {
        "processes": ["qq.exe"],
        "exe_names": ["QQScLauncher.exe", "QQ.exe"],
        "shortcut_names": ["腾讯QQ", "QQ"],
        "titles": ["QQ"],
    },
    "Google Chrome": {
        "processes": ["chrome.exe"],
        "exe_names": ["chrome.exe"],
        "paths": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "shortcut_names": ["Google Chrome", "Chrome"],
        "titles": ["Google Chrome", "Chrome"],
    },
    "Microsoft Edge": {
        "processes": ["msedge.exe"],
        "exe_names": ["msedge.exe"],
        "paths": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
        "shortcut_names": ["Microsoft Edge", "Edge"],
        "titles": ["Microsoft Edge", "Edge"],
    },
    "记事本": {
        "processes": ["notepad.exe"],
        "exe_names": ["notepad.exe"],
        "shortcut_names": ["记事本", "Notepad"],
        "titles": ["记事本", "Notepad"],
    },
    "计算器": {
        "processes": ["calculatorapp.exe", "calculator.exe", "calc.exe"],
        "exe_names": ["calc.exe"],
        "shortcut_names": ["计算器", "Calculator"],
        "titles": ["计算器", "Calculator"],
    },
    "画图": {
        "processes": ["mspaint.exe"],
        "exe_names": ["mspaint.exe"],
        "shortcut_names": ["画图", "Paint"],
        "titles": ["画图", "Paint"],
    },
    "文件资源管理器": {
        "processes": ["explorer.exe"],
        "exe_names": ["explorer.exe"],
        "shortcut_names": ["文件资源管理器", "资源管理器"],
        "titles": ["文件资源管理器", "资源管理器", "文件管理器"],
        "class_names": ["cabinetwclass"],
    },
    "任务管理器": {
        "processes": ["taskmgr.exe"],
        "exe_names": ["taskmgr.exe"],
        "shortcut_names": ["任务管理器", "Task Manager"],
        "titles": ["任务管理器", "Task Manager"],
    },
    "设置": {
        "processes": ["systemsettings.exe"],
        "uri": "ms-settings:",
        "shortcut_names": ["设置", "Settings"],
        "titles": ["设置", "Settings"],
    },
    "终端": {
        "processes": ["windowsterminal.exe", "openconsole.exe", "wt.exe"],
        "exe_names": ["wt.exe"],
        "shortcut_names": ["终端", "Terminal", "Windows Terminal"],
        "titles": ["终端", "Terminal"],
    },
    "命令提示符": {
        "processes": ["cmd.exe", "conhost.exe"],
        "exe_names": ["cmd.exe"],
        "shortcut_names": ["命令提示符", "Command Prompt"],
        "titles": ["命令提示符", "Command Prompt", "管理员: 命令提示符"],
    },
    "红果短剧": {
        "processes": [],
        "exe_names": [],
        "shortcut_names": ["红果短剧", "红果免费短剧", "红果"],
        "titles": ["红果短剧", "红果免费短剧", "红果"],
    },
    "微信开发者工具": {
        "processes": ["wechatdevtools.exe"],
        "exe_names": ["微信开发者工具.exe"],
        "shortcut_names": ["微信开发者工具"],
        "titles": ["微信开发者工具"],
    },
}

# Input variants -> canonical key.  Keys and values are compared after `_norm`.
ALIASES: dict[str, str] = {
    "网易云": "网易云音乐",
    "网易云音乐": "网易云音乐",
    "cloudmusic": "网易云音乐",
    "neteasemusic": "网易云音乐",
    "音乐": "网易云音乐",
    "音乐软件": "网易云音乐",
    "qq音乐": "QQ音乐",
    "qqmusic": "QQ音乐",
    "微信": "微信",
    "wechat": "微信",
    "weixin": "微信",
    "qq": "QQ",
    "chrome": "Google Chrome",
    "googlechrome": "Google Chrome",
    "谷歌浏览器": "Google Chrome",
    "谷歌": "Google Chrome",
    "edge": "Microsoft Edge",
    "microsoftedge": "Microsoft Edge",
    "浏览器": "浏览器",
    "默认浏览器": "浏览器",
    "browser": "浏览器",
    "记事本": "记事本",
    "notepad": "记事本",
    "计算器": "计算器",
    "calculator": "计算器",
    "画图": "画图",
    "paint": "画图",
    "资源管理器": "文件资源管理器",
    "文件资源管理器": "文件资源管理器",
    "我的电脑": "文件资源管理器",
    "explorer": "文件资源管理器",
    "任务管理器": "任务管理器",
    "taskmanager": "任务管理器",
    "设置": "设置",
    "settings": "设置",
    "终端": "终端",
    "terminal": "终端",
    "命令提示符": "命令提示符",
    "cmd": "命令提示符",
    "红果": "红果短剧",
    "红果短剧": "红果短剧",
    "红果免费短剧": "红果短剧",
    "微信开发者工具": "微信开发者工具",
}

_EXCLUDE_WORDS = (
    "卸载", "uninstall", "帮助", "help", "readme", "更新", "update", "安装",
    "crash", "崩溃", "报告", "report", "修复", "repair", "启动器", "launcher",
)
_GENERIC_WORDS = (
    "免费", "短剧", "专业版", "桌面版", "客户端", "电脑版", "官方版", "最新版",
    "软件", "应用",
)


def _norm(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[\s\u3000]+", "", text)
    return text


def _simple(name: Any) -> str:
    text = _norm(name)
    for word in _GENERIC_WORDS:
        text = text.replace(word, "")
    return text


def _looks_like_exe(path: Any) -> bool:
    try:
        return bool(path and str(path).lower().endswith(".exe") and os.path.isfile(str(path)))
    except OSError:
        return False


class AppNotFound(Exception):
    """Raised when no launchable application or window can be found."""


def _boot_app_hint(name: str, entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "processes": [p.lower() for p in entry.get("processes", [])],
        "exe_names": [p.lower() for p in entry.get("exe_names", [])],
        "paths": list(entry.get("paths", [])),
        "launch_args": list(entry.get("launch_args", [])),
        "shortcut_names": list(entry.get("shortcut_names", [])) or [name],
        "titles": list(entry.get("titles", [])) or [name],
        "class_names": [c.lower() for c in entry.get("class_names", [])],
        "uri": entry.get("uri"),
        "homepage": bool(entry.get("homepage")),
    }


def _score(name: str, query: str) -> int:
    candidate = _norm(name)
    wanted = _norm(query)
    if not candidate or not wanted:
        return 0
    if candidate == wanted:
        return 100
    candidate_simple = _simple(name)
    wanted_simple = _simple(query)
    if wanted_simple and candidate_simple and candidate_simple == wanted_simple:
        return 96
    if candidate.startswith(wanted) or wanted.startswith(candidate):
        return 86
    if wanted in candidate:
        return 78
    if candidate_simple and wanted_simple and (
        candidate_simple.startswith(wanted_simple)
        or wanted_simple.startswith(candidate_simple)
        or wanted_simple in candidate_simple
    ):
        return 74
    if candidate_simple and wanted_simple and len(wanted_simple) >= 2 and wanted_simple[0] == candidate_simple[0]:
        # "红果" vs "红果免费短剧" without generic suffixes is already handled
        # above; this keeps a small fallback for names with extra tails.
        if candidate_simple[:2] == wanted_simple[:2]:
            return 56
    return 0


def _excluded(name: str, query: str) -> bool:
    candidate = _norm(name)
    wanted = _norm(query)
    for word in _EXCLUDE_WORDS:
        if word in candidate and word not in wanted:
            return True
    if "开发者工具" in candidate and "开发者" not in wanted:
        return True
    return False


class AppResolver:
    """Resolve a spoken app name to a launch target and window hints.

    The resolver is created by the voice service and used from its single
    automation worker thread.  All disk/registry scans are cached.
    """

    def __init__(self, data_dir: str | None = None) -> None:
        self._custom = self._load_custom(data_dir)
        self._shortcuts: list[tuple[str, str]] | None = None
        self._registry: list[dict[str, str]] | None = None
        self._startapps: list[dict[str, str]] | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ index

    def _load_custom(self, data_dir: str | None) -> dict[str, dict[str, Any]]:
        candidates: list[Path] = []
        if data_dir:
            candidates.append(Path(data_dir) / "apps.json")
        env = os.environ.get("DSH_HOME")
        if env:
            candidates.append(Path(env) / "skydive-voice" / "apps.json")
        for path in candidates:
            try:
                if not path.is_file():
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
                apps = data.get("apps", data)
                if not isinstance(apps, dict):
                    continue
                result: dict[str, dict[str, Any]] = {}
                for name, value in apps.items():
                    if isinstance(value, dict):
                        result[_norm(name)] = {"name": str(name), **value}
                    elif isinstance(value, str):
                        result[_norm(name)] = {"name": str(name), "exe": value}
                return result
            except Exception:
                # A malformed user file must not stop the service.  The
                # resolver falls back to Windows discovery.
                continue
        return {}

    @staticmethod
    def _clean_shortcut_label(stem: str) -> str:
        text = re.sub(r"\s*[-–—]\s*(?:快捷方式|Shortcut)\s*$", "", str(stem or ""), flags=re.IGNORECASE).strip()
        text = re.sub(r"\.exe$", "", text, flags=re.IGNORECASE).strip()
        return text or str(stem or "").strip()

    @staticmethod
    def _desktop_dirs() -> list[Path]:
        dirs: list[Path] = []
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            dirs.append(Path(userprofile) / "Desktop")
        public = os.environ.get("PUBLIC")
        if public:
            dirs.append(Path(public) / "Desktop")
        return [d for d in dirs if d.is_dir()]

    def _get_shortcuts(self) -> list[tuple[str, str]]:
        with self._lock:
            if self._shortcuts is not None:
                return self._shortcuts
            roots = [
                Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
                Path(os.environ.get("ProgramData", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            ]
            found: list[tuple[str, str]] = []
            for root in roots:
                try:
                    if not root.is_dir():
                        continue
                    for dirpath, _dirs, files in os.walk(root):
                        for filename in files:
                            if filename.lower().endswith(".lnk"):
                                found.append((self._clean_shortcut_label(filename[:-4]), os.path.join(dirpath, filename)))
                except OSError:
                    continue
            # Also scan top-level Desktop shortcuts (.lnk / .url) so Desktop-only apps
            # such as WeChat / QQMusic / Steam are found reliably.
            for desktop in self._desktop_dirs():
                try:
                    for item in desktop.iterdir():
                        if not item.is_file():
                            continue
                        low = item.name.lower()
                        if low.endswith((".lnk", ".url")):
                            found.append((self._clean_shortcut_label(item.stem), str(item)))
                except OSError:
                    continue
            self._shortcuts = found
            return found

    def _resolve_desktop_file(self, raw_name: str) -> dict[str, Any] | None:
        match = re.match(r"^(?:桌面上的|桌面里的|桌面的|桌面上|桌面)\s*(.+)$", raw_name.strip())
        if not match:
            return None
        wanted = match.group(1).strip()
        if not wanted:
            return None
        best: tuple[int, str, str] | None = None
        for desktop in self._desktop_dirs():
            try:
                for item in desktop.iterdir():
                    if not item.is_file():
                        continue
                    if _excluded(item.stem, wanted):
                        continue
                    score = max(_score(item.stem, wanted), _score(item.name, wanted))
                    if score < 60:
                        continue
                    if best is None or score > best[0]:
                        best = (score, item.name, str(item))
            except OSError:
                continue
        if best is None:
            return None
        _score_val, filename, full_path = best
        return {
            "name": filename,
            "processes": [],
            "titles": [Path(filename).stem, filename],
            "class_names": [],
            "shortcut_names": [filename],
            "launch": {"kind": "file", "target": full_path},
        }

    def _get_registry(self) -> list[dict[str, str]]:
        with self._lock:
            if self._registry is not None:
                return self._registry
            rows: list[dict[str, str]] = []
            locations = (
                (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            )
            for hive, subkey in locations:
                try:
                    key = winreg.OpenKey(hive, subkey)
                except OSError:
                    continue
                try:
                    index = 0
                    while True:
                        try:
                            child_name = winreg.EnumKey(key, index)
                            index += 1
                        except OSError:
                            break
                        try:
                            child = winreg.OpenKey(key, child_name)
                            values: dict[str, str] = {}
                            for value_name in ("DisplayName", "InstallLocation", "DisplayIcon", "UninstallString"):
                                try:
                                    value, _kind = winreg.QueryValueEx(child, value_name)
                                    if value:
                                        values[value_name] = str(value)
                                except OSError:
                                    pass
                            winreg.CloseKey(child)
                            if values.get("DisplayName"):
                                rows.append(values)
                        except OSError:
                            continue
                finally:
                    winreg.CloseKey(key)
            self._registry = rows
            return rows

    def _get_startapps(self) -> list[dict[str, str]]:
        with self._lock:
            if self._startapps is not None:
                return self._startapps
            rows: list[dict[str, str]] = []
            try:
                script = (
                    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress -Depth 3"
                )
                proc = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                    capture_output=True,
                    timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                text = proc.stdout.decode("utf-8", errors="replace").lstrip("\ufeff").strip()
                if text:
                    data = json.loads(text)
                    if isinstance(data, dict):
                        data = [data]
                    if isinstance(data, list):
                        rows = [
                            {"name": str(item.get("Name", "")), "appid": str(item.get("AppID", ""))}
                            for item in data
                            if isinstance(item, dict) and item.get("Name")
                        ]
            except Exception:
                rows = []
            self._startapps = rows
            return rows

    # ------------------------------------------------------------------ public

    def resolve(self, raw_name: str) -> dict[str, Any]:
        name = str(raw_name or "").strip()
        key = _norm(name)
        if not key:
            raise AppNotFound("没有说明要打开哪个应用。")
        if key in ("浏览器", "默认浏览器", "browser", "打开浏览器"):
            return {
                "name": "浏览器",
                "processes": [],
                "titles": [],
                "class_names": [],
                "shortcut_names": [],
                "homepage": True,
                "launch": {"kind": "browser", "target": HOMEPAGE},
            }

        canonical = ALIASES.get(key, name)
        custom = self._custom.get(_norm(canonical)) or self._custom.get(key)
        if custom:
            return self._hint_from_custom(custom)

        known = KNOWN_APPS.get(canonical)
        if known is not None:
            hint = _boot_app_hint(canonical, known)
            self._complete_hint(hint, canonical)
            return hint

        # Try a direct known-name match after stripping generic suffixes.
        for known_name, entry in KNOWN_APPS.items():
            if _score(known_name, name) >= 96:
                hint = _boot_app_hint(known_name, entry)
                self._complete_hint(hint, known_name)
                return hint

        # Desktop files explicitly requested by user ("桌面的贪吃蛇", "桌面上的xxx").
        desktop_file = self._resolve_desktop_file(name)
        if desktop_file is not None:
            return desktop_file

        # Start Menu & Desktop shortcuts.
        best: tuple[int, str, str] | None = None
        for display, path in self._get_shortcuts():
            if _excluded(display, name):
                continue
            score = _score(display, name)
            if score < 60:
                continue
            if best is None or score > best[0]:
                best = (score, display, path)
        if best is not None:
            _score_value, display, path = best
            hint = {
                "name": display,
                "processes": [],
                "titles": [display, name],
                "class_names": [],
                "shortcut_names": [display],
                "launch": {"kind": "shortcut", "target": path},
            }
            self._merge_known_aliases(hint, display)
            return hint

        # Installed programs registry.
        registry_best: tuple[int, dict[str, str]] | None = None
        for entry in self._get_registry():
            display = entry.get("DisplayName", "")
            if _excluded(display, name):
                continue
            score = _score(display, name)
            if score < 60:
                continue
            if registry_best is None or score > registry_best[0]:
                registry_best = (score, entry)
        if registry_best is not None:
            _score_value, entry = registry_best
            target = self._target_from_registry(entry)
            if target:
                hint = {
                    "name": entry.get("DisplayName", name),
                    "processes": [Path(target).name.lower()],
                    "titles": [entry.get("DisplayName", name), name],
                    "class_names": [],
                    "shortcut_names": [entry.get("DisplayName", name)],
                    "launch": {"kind": "exe", "target": target},
                }
                self._merge_known_aliases(hint, entry.get("DisplayName", name))
                return hint

        # Packaged/Store Start Apps.
        app_best: tuple[int, dict[str, str]] | None = None
        for entry in self._get_startapps():
            display = entry.get("name", "")
            if _excluded(display, name):
                continue
            score = _score(display, name)
            if score < 60:
                continue
            if app_best is None or score > app_best[0]:
                app_best = (score, entry)
        if app_best is not None:
            _score_value, entry = app_best
            appid = entry.get("appid", "")
            target = appid
            kind = "appid"
            if _looks_like_exe(appid):
                kind, target = "exe", appid
            hint = {
                "name": entry.get("name", name),
                "processes": [Path(target).name.lower()] if kind == "exe" else [],
                "titles": [entry.get("name", name), name],
                "class_names": [],
                "shortcut_names": [entry.get("name", name)],
                "launch": {"kind": kind, "target": target},
            }
            self._merge_known_aliases(hint, entry.get("name", name))
            return hint

        # No launch target.  A known process may still be running without an
        # installed entry; return a focus-only hint in that case.
        for known_name, entry in KNOWN_APPS.items():
            if _score(known_name, name) >= 60:
                hint = _boot_app_hint(known_name, entry)
                if hint["processes"] and self.process_running(hint["processes"]):
                    return hint
                break
        raise AppNotFound(
            f"这台电脑没有找到「{name}」。请先安装它，或在 apps.json 里配置启动路径。"
        )

    def identify_process(self, process_name: str, title: str = "") -> str:
        """Return a short label for a foreground process/window."""
        proc = str(process_name or "").lower().strip()
        title_text = str(title or "").strip()
        title_lower = title_text.lower()
        for name, entry in KNOWN_APPS.items():
            processes = [str(p).lower() for p in entry.get("processes", [])]
            if proc and proc in processes:
                return name
        for entry in self._custom.values():
            hint = self._hint_from_custom(entry)
            if proc and proc in hint.get("processes", []):
                return hint["name"]
        for name, entry in KNOWN_APPS.items():
            labels = [name, *entry.get("titles", [])]
            if title_lower and any(str(label).lower() in title_lower for label in labels if label):
                return name
        for entry in self._custom.values():
            hint = self._hint_from_custom(entry)
            if title_lower and any(
                str(label).lower() in title_lower for label in hint.get("titles", []) if label
            ):
                return hint["name"]
        if title_text:
            return title_text[:60]
        return proc.rsplit(".", 1)[0] if proc else "未识别"

    def _hint_from_custom(self, entry: dict[str, Any]) -> dict[str, Any]:
        name = str(entry.get("name") or entry.get("app") or "自定义应用")
        process = entry.get("process") or entry.get("processes") or []
        if isinstance(process, str):
            processes = [process.lower()]
        elif isinstance(process, list):
            processes = [str(p).lower() for p in process]
        else:
            processes = []
        titles = entry.get("titles") or [name]
        if isinstance(titles, str):
            titles = [titles]
        hint: dict[str, Any] = {
            "name": name,
            "processes": processes,
            "titles": [str(t) for t in titles],
            "class_names": [],
            "shortcut_names": [name],
        }
        exe = entry.get("exe") or entry.get("path")
        uri = entry.get("uri")
        shortcut = entry.get("shortcut")
        if _looks_like_exe(exe):
            hint["launch"] = {"kind": "exe", "target": str(exe)}
            if not processes:
                hint["processes"] = [Path(str(exe)).name.lower()]
        elif shortcut and os.path.isfile(str(shortcut)):
            hint["launch"] = {"kind": "shortcut", "target": str(shortcut)}
        elif uri:
            hint["launch"] = {"kind": "uri", "target": str(uri)}
        elif entry.get("homepage"):
            hint["launch"] = {"kind": "browser", "target": str(entry.get("homepage"))}
        else:
            raise AppNotFound(f"apps.json 里的「{name}」没有可用的 exe、shortcut 或 uri。")
        return hint

    def _complete_hint(self, hint: dict[str, Any], canonical: str) -> None:
        """Find the best launch target for a known application."""
        if hint.get("uri"):
            hint["launch"] = {"kind": "uri", "target": str(hint["uri"])}
            return
        if hint.get("homepage"):
            hint["launch"] = {"kind": "browser", "target": HOMEPAGE}
            return

        # Direct configured paths.
        for path in hint.get("paths", []):
            if _looks_like_exe(path):
                hint["launch"] = {"kind": "exe", "target": path}
                return

        # Executables available on PATH or in System32.
        exe_names = [n for n in hint.get("exe_names", []) if n]
        for exe_name in exe_names:
            found = shutil.which(exe_name)
            if found and _looks_like_exe(found):
                hint["launch"] = {"kind": "exe", "target": found}
                return
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        for exe_name in exe_names:
            path = os.path.join(system_root, "System32", exe_name)
            if _looks_like_exe(path):
                hint["launch"] = {"kind": "exe", "target": path}
                return

        # Start Menu shortcuts (the most reliable way to launch desktop apps
        # without relying on their installation paths).
        wanted_names = hint.get("shortcut_names", []) + [canonical]
        shortcuts = self._get_shortcuts()
        for target_name in wanted_names:
            target = _norm(target_name)
            for display, path in shortcuts:
                if _excluded(display, canonical):
                    continue
                if _norm(display) == target:
                    hint["launch"] = {"kind": "shortcut", "target": path}
                    return
        # Then try a high-confidence fuzzy shortcut.
        best: tuple[int, str] | None = None
        for target_name in wanted_names:
            for display, path in shortcuts:
                if _excluded(display, canonical):
                    continue
                score = _score(display, target_name)
                if score >= 90 and (best is None or score > best[0]):
                    best = (score, path)
        if best is not None:
            hint["launch"] = {"kind": "shortcut", "target": best[1]}
            return

        # Registry.
        best_registry: tuple[int, dict[str, str]] | None = None
        for entry in self._get_registry():
            display = entry.get("DisplayName", "")
            if _excluded(display, canonical):
                continue
            for target_name in wanted_names:
                score = _score(display, target_name)
                if score >= 90 and (best_registry is None or score > best_registry[0]):
                    best_registry = (score, entry)
        if best_registry is not None:
            target = self._target_from_registry(best_registry[1])
            if target:
                hint["launch"] = {"kind": "exe", "target": target}
                if not hint["processes"]:
                    hint["processes"] = [Path(target).name.lower()]
                return

        # Start Apps.
        for entry in self._get_startapps():
            display = entry.get("name", "")
            if _excluded(display, canonical):
                continue
            if any(_score(display, target_name) >= 96 for target_name in wanted_names):
                appid = entry.get("appid", "")
                if _looks_like_exe(appid):
                    hint["launch"] = {"kind": "exe", "target": appid}
                    if not hint["processes"]:
                        hint["processes"] = [Path(appid).name.lower()]
                elif appid:
                    hint["launch"] = {"kind": "appid", "target": appid}
                return

    def _merge_known_aliases(self, hint: dict[str, Any], display: str) -> None:
        canonical = ALIASES.get(_norm(display))
        if canonical is None:
            for known_name in KNOWN_APPS:
                if _norm(known_name) == _norm(display):
                    canonical = known_name
                    break
        if canonical and canonical in KNOWN_APPS:
            known = KNOWN_APPS[canonical]
            hint["processes"] = sorted(set(hint.get("processes", []) + [p.lower() for p in known.get("processes", [])]))
            hint["titles"] = list(dict.fromkeys(hint.get("titles", []) + list(known.get("titles", []))))

    def _target_from_registry(self, entry: dict[str, str]) -> str | None:
        icon = entry.get("DisplayIcon", "")
        icon = icon.strip().strip('"')
        icon = icon.split(",")[0].strip().strip('"')
        if _looks_like_exe(icon):
            return icon
        location = entry.get("InstallLocation", "").strip().strip('"')
        if not location or not os.path.isdir(location):
            return None
        candidates: list[str] = []
        try:
            for root, dirs, files in os.walk(location):
                depth = len(Path(root).relative_to(Path(location)).parts)
                if depth > 2:
                    dirs[:] = []
                    continue
                dirs[:] = [d for d in dirs if not _excluded(d, "")]
                for filename in files:
                    low = filename.lower()
                    if not low.endswith(".exe"):
                        continue
                    if _excluded(filename, ""):
                        continue
                    candidates.append(os.path.join(root, filename))
        except OSError:
            return None
        if not candidates:
            return None
        wanted = _simple(entry.get("DisplayName", ""))
        def preference(path: str) -> tuple[int, int, int]:
            stem = _simple(Path(path).stem)
            exact = 10 if stem and stem == wanted else 0
            related = 5 if stem and wanted and (stem in wanted or wanted in stem) else 0
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            # Prefer top-level, non-helper executables.
            depth_penalty = -len(Path(path).relative_to(Path(location)).parts)
            return exact, related, depth_penalty, size

        candidates.sort(key=preference, reverse=True)
        return candidates[0]

    # ------------------------------------------------------------ process/windows

    def process_running(self, processes: list[str]) -> bool:
        names = {p.lower() for p in processes if p}
        if not names:
            return False
        try:
            for proc in psutil.process_iter(["name"]):
                try:
                    if (proc.info.get("name") or "").lower() in names:
                        return True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            return False
        return False

    def launch(self, hint: dict[str, Any]) -> str:
        launch = hint.get("launch")
        if not launch:
            raise AppNotFound(
                f"找不到「{hint.get('name', '应用')}」的启动方式。请先安装它，或在 apps.json 里配置 exe 路径。"
            )
        kind = launch.get("kind")
        target = str(launch.get("target") or "")
        if kind == "browser":
            webbrowser.open_new_tab(target or HOMEPAGE)
            return "launch"
        if kind == "uri":
            os.startfile(target)
            return "launch"
        if kind in ("shortcut", "file"):
            if not os.path.isfile(target):
                raise AppNotFound(f"文件或快捷方式不存在：{target}")
            os.startfile(target)
            return "launch"
        if kind == "exe":
            if not _looks_like_exe(target):
                raise AppNotFound(f"可执行文件不存在：{target}")
            launch_args = [str(arg) for arg in (hint.get("launch_args") or []) if arg]
            subprocess.Popen(
                [target, *launch_args],
                cwd=os.path.dirname(target) or None,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            return "launch"
        if kind == "appid":
            appid = target
            if _looks_like_exe(appid):
                subprocess.Popen(
                    [appid],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
            else:
                subprocess.Popen(
                    ["explorer.exe", "shell:AppsFolder\\" + appid],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
            return "launch"
        raise AppNotFound(f"不支持的启动类型：{kind}")


# --------------------------------------------------------------------- windows


def _uia():
    import uiautomation as auto
    return auto


def _process_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name().lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return ""


def _window_rect(window: Any):
    try:
        rect = window.BoundingRectangle
        return int(rect.left), int(rect.top), int(rect.width()), int(rect.height())
    except Exception:
        return 0, 0, 0, 0


def list_top_windows() -> list[Any]:
    try:
        auto = _uia()
        root = auto.GetRootControl()
        windows = root.GetChildren()
        return list(windows or [])
    except Exception:
        return []


def window_info(window: Any) -> dict[str, Any]:
    try:
        pid = int(window.ProcessId)
    except Exception:
        pid = 0
    left, top, width, height = _window_rect(window)
    try:
        name = str(window.Name or "")
        class_name = str(window.ClassName or "")
    except Exception:
        name, class_name = "", ""
    return {
        "control": window,
        "pid": pid,
        "process": _process_name(pid),
        "name": name,
        "class_name": class_name.lower(),
        "area": max(0, width) * max(0, height),
        "hwnd": _safe_hwnd(window),
    }


def _safe_hwnd(window: Any) -> int:
    try:
        return int(window.NativeWindowHandle)
    except Exception:
        return 0


def find_window(hint: dict[str, Any], timeout: float = 0.0) -> Any | None:
    processes = {p.lower() for p in hint.get("processes", []) if p}
    title_hints = [_norm(t) for t in [hint.get("name", ""), *hint.get("titles", [])] if _norm(t)]
    class_names = {c.lower() for c in hint.get("class_names", []) if c}
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        candidates: list[tuple[int, int, Any]] = []
        foreground = None
        try:
            auto = _uia()
            fg = auto.GetForegroundControl()
            foreground = fg.GetTopLevelControl() if fg else None
        except Exception:
            foreground = None
        foreground_hwnd = _safe_hwnd(foreground) if foreground is not None else 0
        for window in list_top_windows():
            info = window_info(window)
            if not info["name"] and info["class_name"] not in class_names:
                continue
            if info["name"] in ("Program Manager", "任务栏"):
                continue
            if info["area"] <= 0 and info["class_name"] not in class_names and not (processes and info["process"] in processes):
                continue
            score = 0
            if processes and info["process"] in processes:
                score += 70
            if class_names and info["class_name"] in class_names:
                score += 65
            title = _norm(info["name"])
            if title_hints and any(h and h in title for h in title_hints):
                score += 45
            if score == 0:
                continue
            if info["hwnd"] and info["hwnd"] == foreground_hwnd:
                score += 5
            if info["area"] > 0:
                score += 10
            candidates.append((score, info["area"], window))
        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return candidates[0][2]
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.12)


def focus_window(window: Any, settle: float = 0.25) -> bool:
    """Restore and foreground a top-level window; returns observed success."""
    if window is None:
        return False
    try:
        hwnd = int(window.NativeWindowHandle)
    except Exception:
        return False
    try:
        if window.IsMinimize():
            window.Restore(waitTime=0.05)
        window.SwitchToThisWindow(waitTime=0.12)
    except Exception:
        pass
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd_ptr = ctypes.c_void_p(hwnd)
        rect = window_rect_basic(hwnd)
        hidden_or_minimized = bool(
            user32.IsIconic(hwnd_ptr)
            or rect is None
            or (rect[2] - rect[0]) <= 0
            or (rect[3] - rect[1]) <= 0
            or rect[0] <= -30000
            or rect[1] <= -30000
        )
        if hidden_or_minimized:
            user32.ShowWindow(hwnd_ptr, 9)  # SW_RESTORE
            user32.ShowWindow(hwnd_ptr, 5)  # SW_SHOW
            time.sleep(0.12)
        if user32.GetForegroundWindow() != hwnd:
            # Briefly injecting an Alt press makes Windows accept
            # SetForegroundWindow from a background automation process.
            try:
                import pyautogui
                pyautogui.press("alt")
            except Exception:
                pass
            try:
                window.SetActive(waitTime=0.12)
            except Exception:
                pass
            try:
                user32.BringWindowToTop(hwnd_ptr)
            except Exception:
                pass
            user32.SetForegroundWindow(hwnd_ptr)
        time.sleep(settle)
        return bool(user32.GetForegroundWindow() == hwnd)
    except Exception:
        return False


def foreground_window() -> Any | None:
    try:
        auto = _uia()
        control = auto.GetForegroundControl()
        return control.GetTopLevelControl() if control else None
    except Exception:
        return None


_WIN32_API: dict[str, Any] | None = None


def _win32_api() -> dict[str, Any]:
    """Fast ctypes access to the foreground window and its bounds."""
    global _WIN32_API
    if _WIN32_API is not None:
        return _WIN32_API
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetForegroundWindow.argtypes = []
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    _WIN32_API = {
        "ctypes": ctypes,
        "wintypes": wintypes,
        "user32": user32,
    }
    return _WIN32_API


def window_rect_basic(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return ``(left, top, right, bottom)`` for one window handle."""
    try:
        api = _win32_api()
        rect = api["wintypes"].RECT()
        if not api["user32"].GetWindowRect(api["wintypes"].HWND(hwnd), api["ctypes"].byref(rect)):
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception:
        return None


def cursor_position_basic() -> tuple[int, int] | None:
    try:
        api = _win32_api()
        point = api["wintypes"].POINT()
        if not api["user32"].GetCursorPos(api["ctypes"].byref(point)):
            return None
        return int(point.x), int(point.y)
    except Exception:
        return None


def set_cursor_position_basic(x: int, y: int) -> bool:
    try:
        api = _win32_api()
        return bool(api["user32"].SetCursorPos(int(x), int(y)))
    except Exception:
        return False


def left_mouse_button_down() -> bool:
    try:
        api = _win32_api()
        return bool(api["user32"].GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False


def foreground_hwnd_basic() -> int | None:
    try:
        hwnd = _win32_api()["user32"].GetForegroundWindow()
        return int(hwnd) if hwnd else None
    except Exception:
        return None


def foreground_window_basic() -> dict[str, Any] | None:
    """Return the foreground window's process/title/rect without UI Automation."""
    try:
        api = _win32_api()
        user32 = api["user32"]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = max(0, int(user32.GetWindowTextLengthW(hwnd)))
        title_buffer = api["ctypes"].create_unicode_buffer(length + 1)
        if length:
            user32.GetWindowTextW(hwnd, title_buffer, length + 1)
        class_buffer = api["ctypes"].create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buffer, 256)
        pid_value = api["wintypes"].DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, api["ctypes"].byref(pid_value))
        pid = int(pid_value.value)
        try:
            process = psutil.Process(pid).name().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            process = ""
        rect = window_rect_basic(int(hwnd))
        return {
            "hwnd": int(hwnd),
            "pid": pid,
            "process": process,
            "name": title_buffer.value,
            "class_name": class_buffer.value,
            "rect": rect,
        }
    except Exception:
        return None


def open_or_focus(resolver: AppResolver, app_name: str, *, wait_window: float = 0.0) -> tuple[dict[str, Any], str]:
    """Open an application, or focus it when it is already running.

    Returns (hint, outcome), where outcome is 'focused' or 'launched'.  Raises
    AppNotFound with a readable Chinese message on failure.
    """
    hint = resolver.resolve(app_name)
    existing_window = find_window(hint, timeout=0.0)
    if existing_window is not None and not hint.get("homepage"):
        focus_window(existing_window, settle=0.15)
        hwnd = _safe_hwnd(existing_window)
        rect = window_rect_basic(hwnd) if hwnd else None
        visible_now = bool(rect and (rect[2] - rect[0]) > 20 and (rect[3] - rect[1]) > 20 and rect[0] > -30000)
        if visible_now or not hint.get("launch"):
            return hint, "focused"
    if not hint.get("launch"):
        raise AppNotFound(
            f"找不到「{hint.get('name', app_name)}」的启动方式。请先安装它，或在 apps.json 里配置启动路径。"
        )
    resolver.launch(hint)
    if wait_window > 0:
        window = find_window(hint, timeout=wait_window)
        if window is not None:
            focus_window(window, settle=0.15)
    return hint, "launched"


def default_browser_hint(resolver: AppResolver | None = None) -> dict[str, Any]:
    return {
        "name": "浏览器",
        "processes": [],
        "titles": [],
        "class_names": [],
        "homepage": True,
        "launch": {"kind": "browser", "target": HOMEPAGE},
    }
