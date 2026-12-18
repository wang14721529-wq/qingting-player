# -*- coding: utf-8 -*-
"""Cross-platform configuration management for Qingting (轻听).

Configuration directory resolution priority:
1. Explicit ``config_dir`` argument (e.g., from ``--config-dir`` CLI flag)
2. ``QINGTING_CONFIG_DIR`` environment variable
3. Windows: ``%APPDATA%/Qingting``
4. POSIX (Linux/macOS): ``$XDG_CONFIG_HOME/qingting`` or ``~/.config/qingting``

Note: Tray balloon popups are intentionally disabled and unsupported.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from . import APP_NAME

DEFAULT_ASR: Dict[str, Any] = {
    "base_url": "http://127.0.0.1:7880",
    "device": "cpu",
    "stream": True,
    "partial_ms": 400,
    "chunk_ms": 480,
    "stream_device": "cuda:0",
    "service_script": "",
    "service_python": "",
    "hotwords": "放歌 播放音乐 来首歌 静音 下一首 上一首 声音大一点 声音小一点 暂停 继续",
}


def default_config() -> Dict[str, Any]:
    """Return a fresh copy of the default configuration dictionary."""
    return {
        "folders": [],
        "last_file": "",
        "last_pos_ms": 0,
        "positions": {},
        "volume": 70,
        "mode": 1,
        "autostart": False,
        "geometry": None,
        "favorites": [],
        "hidden": [],
        "theme": "auto",
        "mini": False,
        "mini_geom": None,
        "ontop": False,
        "blur": True,
        "playlists": {},
        "active_list": "",
        "unchecked": [],
        "custom_order": [],
        "asr": copy.deepcopy(DEFAULT_ASR),
        "rec_dir": "",
        "input_device": "",
        "ffmpeg_path": "",
        "lang": "zh",
        "custom_hotkeys": {},
        "ab_bookmarks": [],
        "macros": {"睡前": ["音量 30", "定时关闭 30", "随机播放"]},
        "llm": {
            "enabled": True,
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-flash",
            "api_key": "",
            "timeout": 15,
        },
        "wake": {"enabled": False, "words": ["小匠", "你好轻听"]},
        "cmd_whitelist_only": False,
        "fade_sleep": True,
        "edge_snap": True,
        "tts": {"enabled": True, "url": "http://127.0.0.1:7870", "duck": 0.25},
        "auto_listen": False,
        "listen_pause_on_play": False,
        "warmup": False,
        "audio": {"silence_sec": 0.6, "min_sec": 0.3, "input_device": ""},
        "echo_cancel": {"enabled": False, "device": "", "strength": 0.9},
        "ui": {"panel_opacity": 1.0},
    }


def get_config_dir(
    config_dir: Optional[str | os.PathLike[str]] = None,
    *,
    create: bool = True,
) -> Path:
    """Resolve the Qingting configuration directory cleanly across OSes."""
    if config_dir is not None and str(config_dir).strip():
        base = Path(config_dir).expanduser()
    elif os.environ.get("QINGTING_CONFIG_DIR", "").strip():
        base = Path(os.environ["QINGTING_CONFIG_DIR"]).expanduser()
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA") or str(Path.home())
        base = Path(appdata) / APP_NAME
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg:
            base = Path(xdg).expanduser() / APP_NAME.lower()
        else:
            base = Path.home() / ".config" / APP_NAME.lower()

    if create:
        base.mkdir(parents=True, exist_ok=True)
    return base


def config_path(config_dir: Optional[str | os.PathLike[str]] = None) -> Path:
    """Return the path to ``config.json``."""
    return get_config_dir(config_dir, create=True) / "config.json"


def recordings_dir(
    cfg: Optional[Dict[str, Any]] = None,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> Path:
    """Resolve the recordings output directory."""
    custom = (cfg or {}).get("rec_dir", "").strip()
    if custom:
        return Path(custom).expanduser()
    return get_config_dir(config_dir, create=True) / "recordings"


def find_ffmpeg(cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Locate an ffmpeg executable via config, ``QINGTING_FFMPEG``, or ``PATH``."""
    candidates = [
        (cfg or {}).get("ffmpeg_path", ""),
        os.environ.get("QINGTING_FFMPEG", ""),
    ]
    for cand in candidates:
        cand = str(cand or "").strip()
        if cand and os.path.isfile(cand):
            return cand
    return shutil.which("ffmpeg")


def _default_music_folders() -> list[str]:
    env_dir = os.environ.get("QINGTING_MUSIC_DIR", "").strip()
    if env_dir:
        return [str(Path(env_dir).expanduser())]
    return []


def load_config(config_dir: Optional[str | os.PathLike[str]] = None) -> Dict[str, Any]:
    """Load ``config.json`` merged onto defaults, migrating legacy fields."""
    cfg = default_config()
    p = config_path(config_dir)
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            # Migrate legacy single-folder key -> folders list
            if "folder" in data and "folders" not in data:
                data["folders"] = [data["folder"]] if data["folder"] else []
            # Merge nested dicts conservatively so new keys keep defaults
            for nested in ("asr", "llm", "wake", "tts", "audio", "echo_cancel", "ui"):
                if isinstance(data.get(nested), dict) and isinstance(cfg.get(nested), dict):
                    merged = dict(cfg[nested])
                    merged.update(data[nested])
                    data[nested] = merged
            cfg.update(data)
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        pass

    # Drop legacy/unsupported keys (tray popups are strictly disabled)
    cfg.pop("folder", None)
    cfg.pop("tray_tip", None)

    if not cfg.get("folders"):
        cfg["folders"] = _default_music_folders()
    return cfg


def save_config(
    cfg: Dict[str, Any],
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> bool:
    """Persist configuration to ``config.json``."""
    to_save = dict(cfg)
    to_save.pop("folder", None)
    to_save.pop("tray_tip", None)
    p = config_path(config_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(to_save, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False
