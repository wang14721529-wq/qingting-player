# -*- coding: utf-8 -*-
"""Offscreen PyQt6 GUI smoke tests and tray-balloon prohibition checks."""

from __future__ import annotations

import json
import os
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

import qingting
from qingting import cli, config, icons, watchdog
from qingting.ui import MainWindow


def _write_wav(path: Path, seconds: float = 1.0, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


def test_no_tray_balloon_showmessage_anywhere_in_source():
    """Owner constraint: Qingting must NEVER call QSystemTrayIcon.showMessage."""
    import ast

    pkg_dir = Path(qingting.__file__).resolve().parent
    offenders = []
    for py_file in pkg_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "showMessage":
                offenders.append(f"{py_file.name}:{node.lineno}")
            elif isinstance(node, ast.Name) and node.id == "showMessage":
                offenders.append(f"{py_file.name}:{node.lineno}")
    assert offenders == [], f"Unexpected tray balloon call in: {offenders}"


@pytest.mark.gui
def test_vector_icons_render_offscreen(qapp):
    for name in icons.PAINTERS:
        ico = icons.make_icon(name, size=24, color="#3C3C3C")
        assert not ico.isNull(), f"Icon {name} failed to render"
    app_ico = icons.make_app_icon(64)
    assert not app_ico.isNull()


@pytest.mark.gui
def test_main_window_offscreen_smoke(qapp, tmp_path, monkeypatch):
    # Guard at runtime: any call to QSystemTrayIcon.showMessage fails immediately
    def _forbid_balloon(*args, **kwargs):
        raise AssertionError("QSystemTrayIcon.showMessage must NEVER be called!")

    monkeypatch.setattr(QSystemTrayIcon, "showMessage", _forbid_balloon)

    music_dir = tmp_path / "music"
    music_dir.mkdir()
    w1 = music_dir / "月光奏鸣曲.wav"
    w2 = music_dir / "Canon.wav"
    _write_wav(w1, seconds=2.0)
    _write_wav(w2, seconds=3.0)

    cfg_dir = tmp_path / "cfg"
    cfg = config.default_config()
    cfg["folders"] = [str(music_dir)]
    cfg["theme"] = "dark"

    win = MainWindow(cfg, silent=True, config_dir=cfg_dir, ipc_name="qingting_smoke_ipc")
    try:
        # Wait for ScanWorker thread to populate the list
        if win._scan is not None:
            win._scan.wait(5000)
        qapp.processEvents()

        assert len(win.files) == 2
        assert win.list.count() == 2

        # Pinyin initials search filters list cleanly
        win.search.setText("yg")
        qapp.processEvents()
        visible = [
            win.list.item(i).data(256)  # Qt.ItemDataRole.UserRole == 256
            for i in range(win.list.count())
            if not win.list.item(i).isHidden()
        ]
        assert visible == [str(w1)]
        win.search.clear()
        qapp.processEvents()

        # Favorite pinning
        win.toggle_fav(str(w1))
        assert win.files[0] == str(w1)

        # IPC dispatch checks (no audio hardware needed for state/vol/mode/cmd)
        assert win._ipc_dispatch("vol:42") == "vol 42"
        assert win.slider_vol.value() == 42

        assert win._ipc_dispatch("cmd:音量 55") == "音量 55"
        assert win.slider_vol.value() == 55

        state = json.loads(win._ipc_dispatch("state") or "{}")
        assert state["ok"] is True
        assert state["files"] == 2
        assert state["vol"] == 55
        assert state["fav"] == 1

        # Mini mode, theme cycle, language toggle, demo state
        win.set_mini(True)
        assert win._mini_on is True
        win.set_mini(False)
        assert win._mini_on is False
        win.cycle_theme()
        win._toggle_lang()
        win.demo_state()

        # VoicePanel waveform render smoke test
        win.voice.wave.set_wav(str(w1))
        assert len(win.voice.wave._pairs) > 0
    finally:
        win.cleanup()
        win.close()
        qapp.processEvents()


def test_cli_features_and_probe_and_watchdog(tmp_path, capsys):
    assert cli.main(["--features"]) == 0
    out_feat = capsys.readouterr().out
    assert "[features]" in out_feat
    assert "no popups" in out_feat

    music_dir = tmp_path / "songs"
    music_dir.mkdir()
    _write_wav(music_dir / "sample.wav", seconds=1.0)
    cfg_dir = tmp_path / "probe_cfg"

    assert (
        cli.main(["--probe", "--config-dir", str(cfg_dir), "--folder", str(music_dir)])
        == 0
    )
    out_probe = capsys.readouterr().out
    assert "[probe] tracks: 1" in out_probe

    assert watchdog.resolve_target_cmd()[1:] == ["-m", "qingting"]
    assert watchdog.resolve_target_cmd("custom.exe") == ["custom.exe"]
