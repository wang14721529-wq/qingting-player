# -*- coding: utf-8 -*-
"""Lightweight Chinese/English UI localization table."""

from __future__ import annotations

_LANG = "zh"

_ZH = {
    "app_title": "轻听 {ver} · 轻量音乐播放器",
    "play": "播放/暂停",
    "prev": "上一首",
    "next": "下一首",
    "mode_order": "顺序播放",
    "mode_loop": "列表循环",
    "mode_loop1": "单曲循环",
    "mode_shuffle": "随机播放",
    "search_ph": "搜索歌名 / 拼音首字母（如 yg）",
    "add_folder": "添加文件夹",
    "rescan": "重新扫描",
    "favorites": "收藏",
    "playlist": "歌单",
    "recorder": "录音室（Ctrl+Alt+R）",
    "hotkeys": "快捷键设置…",
    "macros": "宏命令编辑…",
    "sleep": "定时关闭",
    "theme": "切换主题",
    "mini": "迷你模式",
    "stats": "播放统计",
    "export_m3u": "导出歌单为 m3u…",
    "export_json": "导出歌单为 json…",
    "import_list": "导入歌单（m3u/json）…",
    "show": "显示主窗口",
    "quit": "退出",
    "settings": "设置",
    "start_rec": "● 开始录音",
    "stop_rec": "■ 停止",
    "realtime": "实时转写",
    "transcript_ph": "转写内容会显示在这里…",
    "clear": "清空",
    "hide": "收起",
    "minimize": "最小化到托盘",
    "open_folder": "打开文件夹",
    "ready": "就绪",
    "recording": "录音中…",
    "language": "English",
    "now": "正在播放",
}

_EN = {
    "app_title": "Qingting {ver} · Light Music Player",
    "play": "Play/Pause",
    "prev": "Previous",
    "next": "Next",
    "mode_order": "In order",
    "mode_loop": "Repeat all",
    "mode_loop1": "Repeat one",
    "mode_shuffle": "Shuffle",
    "search_ph": "Search title / pinyin initials (e.g. yg)",
    "add_folder": "Add folder",
    "rescan": "Rescan",
    "favorites": "Favorites",
    "playlist": "Playlist",
    "recorder": "Voice Studio (Ctrl+Alt+R)",
    "hotkeys": "Hotkeys…",
    "macros": "Macros…",
    "sleep": "Sleep timer",
    "theme": "Toggle theme",
    "mini": "Mini mode",
    "stats": "Play statistics",
    "export_m3u": "Export playlist as m3u…",
    "export_json": "Export playlist as json…",
    "import_list": "Import playlist (m3u/json)…",
    "show": "Show window",
    "quit": "Quit",
    "settings": "Settings",
    "start_rec": "● Start recording",
    "stop_rec": "■ Stop",
    "realtime": "Live transcription",
    "transcript_ph": "Transcript appears here…",
    "clear": "Clear",
    "hide": "Collapse",
    "minimize": "Minimize to tray",
    "open_folder": "Open folder",
    "ready": "Ready",
    "recording": "Recording…",
    "language": "中文",
    "now": "Now playing",
}


def set_lang(language: str | None) -> None:
    global _LANG
    _LANG = "en" if str(language or "").lower().startswith("en") else "zh"


def lang() -> str:
    return _LANG


def is_en() -> bool:
    return _LANG == "en"


def tr(key: str, **kw: object) -> str:
    table = _EN if _LANG == "en" else _ZH
    text = table.get(key) or _ZH.get(key) or key
    if kw:
        try:
            return text.format(**kw)
        except Exception:
            return text
    return text
