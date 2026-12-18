# -*- coding: utf-8 -*-
"""Tests for cross-platform configuration management."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from qingting import config as cfg_mod


def test_default_config_has_no_personal_paths_or_tray_popups():
    cfg = cfg_mod.default_config()
    assert cfg["folders"] == []
    assert "tray_tip" not in cfg
    assert cfg["volume"] == 70
    assert cfg["mode"] == 1
    assert cfg["llm"]["api_key"] == ""


def test_get_config_dir_explicit_and_env(tmp_path, monkeypatch):
    explicit = tmp_path / "custom_cfg"
    assert cfg_mod.get_config_dir(explicit) == explicit
    assert explicit.is_dir()

    env_dir = tmp_path / "env_cfg"
    monkeypatch.setenv("QINGTING_CONFIG_DIR", str(env_dir))
    assert cfg_mod.get_config_dir() == env_dir
    assert env_dir.is_dir()


def test_get_config_dir_xdg_on_linux(tmp_path, monkeypatch):
    monkeypatch.delenv("QINGTING_CONFIG_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    xdg = tmp_path / "xdg_root"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    resolved = cfg_mod.get_config_dir(create=False)
    assert resolved == xdg / "qingting"


def test_get_config_dir_appdata_on_windows(tmp_path, monkeypatch):
    monkeypatch.delenv("QINGTING_CONFIG_DIR", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    appdata = tmp_path / "AppData"
    monkeypatch.setenv("APPDATA", str(appdata))
    resolved = cfg_mod.get_config_dir(create=False)
    assert resolved == appdata / "Qingting"


def test_load_save_roundtrip_and_legacy_migration(tmp_path, monkeypatch):
    monkeypatch.delenv("QINGTING_MUSIC_DIR", raising=False)
    legacy = {
        "folder": str(tmp_path / "music"),
        "volume": 55,
        "tray_tip": True,
        "llm": {"model": "custom-model"},
    }
    p = tmp_path / "config.json"
    p.write_text(json.dumps(legacy), encoding="utf-8")

    loaded = cfg_mod.load_config(tmp_path)
    assert loaded["folders"] == [str(tmp_path / "music")]
    assert loaded["volume"] == 55
    assert "folder" not in loaded
    assert "tray_tip" not in loaded
    # Nested defaults preserved during merge
    assert loaded["llm"]["model"] == "custom-model"
    assert loaded["llm"]["base_url"] == "https://api.deepseek.com"

    loaded["volume"] = 82
    assert cfg_mod.save_config(loaded, tmp_path) is True
    reloaded = cfg_mod.load_config(tmp_path)
    assert reloaded["volume"] == 82


def test_music_dir_env_fallback_and_find_ffmpeg(tmp_path, monkeypatch):
    music = tmp_path / "lib"
    music.mkdir()
    monkeypatch.setenv("QINGTING_MUSIC_DIR", str(music))
    loaded = cfg_mod.load_config(tmp_path / "empty_cfg")
    assert loaded["folders"] == [str(music)]

    fake_ff = tmp_path / "ffmpeg_bin"
    fake_ff.write_bytes(b"stub")
    assert cfg_mod.find_ffmpeg({"ffmpeg_path": str(fake_ff)}) == str(fake_ff)
    monkeypatch.setenv("QINGTING_FFMPEG", str(fake_ff))
    assert cfg_mod.find_ffmpeg({}) == str(fake_ff)
