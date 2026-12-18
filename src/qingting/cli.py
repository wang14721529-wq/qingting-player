# -*- coding: utf-8 -*-
"""CLI and GUI application entry point for Qingting (轻听)."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

# Cap OpenBLAS/OpenMP threads before any optional numpy import to keep memory low.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("MKL_NUM_THREADS", "4")

from . import APP_DISPLAY_NAME, VERSION  # noqa: E402
from .audio_meta import AUDIO_EXTS  # noqa: E402
from .config import get_config_dir, load_config, save_config  # noqa: E402
from .platform_win import (  # noqa: E402
    exe_path,
    get_autostart,
    rss_mb,
    set_autostart,
)

FEATURES_SUMMARY = (
    "[features] Media keys / Windows taskbar toolbar / System tray (no popups) / "
    "A-B loop & bookmarks / Fade in-out / Sleep timer / Auto-light-dark themes / "
    "Mini mode / Multi-folder library / Pure-stdlib duration probing / Drag-and-drop / "
    "Favorites pinning / Pinyin initials search / Play statistics / M3U & JSON playlists / "
    "Custom hotkeys / Macros / Bilingual zh-EN UI / Single-instance IPC & CLI / "
    "Optional Voice Studio, ASR, TTS & DeepSeek fallback"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qingting",
        description=f"Qingting ({APP_DISPLAY_NAME}) {VERSION} — lightweight local desktop music player.",
    )
    parser.add_argument(
        "--version", action="version", version=f"Qingting ({APP_DISPLAY_NAME}) {VERSION}"
    )
    parser.add_argument(
        "--silent",
        action="store_true",
        help="Start minimized in the system tray without showing the main window.",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Print library, config, autostart, and memory status then exit.",
    )
    parser.add_argument(
        "--features",
        action="store_true",
        help="Print supported features summary then exit.",
    )
    parser.add_argument(
        "--cli",
        nargs="?",
        const="state",
        default=None,
        metavar="CMD",
        help="Send an IPC command to a running instance (e.g. state, toggle, next, prev, play:<kw>, vol:<0-100>).",
    )
    parser.add_argument(
        "--config-dir",
        default=None,
        help="Override configuration directory (or set QINGTING_CONFIG_DIR).",
    )
    parser.add_argument(
        "--folder",
        action="append",
        default=[],
        help="Add/scan a music folder on startup (repeatable).",
    )
    parser.add_argument(
        "--ipc-name",
        default=None,
        help="Override local IPC socket name (or set QINGTING_IPC_NAME).",
    )
    parser.add_argument(
        "--screenshot",
        default=None,
        metavar="PATH",
        help="Render the main window in demo state, save a PNG screenshot, and exit.",
    )
    parser.add_argument(
        "--play-test",
        default=None,
        metavar="FILE",
        help="Verify audio playback on a single local audio file for up to 6 seconds.",
    )
    parser.add_argument(
        "--autostart",
        choices=["on", "off"],
        default=None,
        help="Enable or disable Windows login autostart and exit.",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.autostart is not None:
        enable = args.autostart == "on"
        ok = set_autostart(enable)
        cur, val = get_autostart()
        print(
            f"[autostart] set={enable} -> {'ok' if ok else 'unsupported/failed'}; "
            f"current={cur} {val or ''}".strip()
        )
        return 0 if ok else 1

    if args.features:
        print(FEATURES_SUMMARY)
        return 0

    if args.cli is not None:
        from .ipc import send_ipc_command

        reply = send_ipc_command(args.cli, ipc_name=args.ipc_name)
        if reply is None:
            print("[cli] Qingting is not running or did not respond.")
            return 1
        print(reply)
        return 0

    if args.probe:
        cfg = load_config(args.config_dir)
        folders = list(cfg.get("folders", []))
        for extra in args.folder:
            if extra and extra not in folders:
                folders.append(extra)
        count = 0
        for folder in folders:
            if os.path.isdir(folder):
                for _r, _d, names in os.walk(folder):
                    count += sum(
                        1
                        for x in names
                        if os.path.splitext(x)[1].lower() in AUDIO_EXTS
                    )
        boot, val = get_autostart()
        print(f"[probe] config_dir: {get_config_dir(args.config_dir, create=False)}")
        print(f"[probe] folders: {len(folders)} -> {folders}")
        print(
            f"[probe] tracks: {count} | favorites: {len(cfg.get('favorites', []))} | "
            f"hidden: {len(cfg.get('hidden', []))}"
        )
        print(f"[probe] theme: {cfg.get('theme')} | mini: {cfg.get('mini')}")
        print(f"[probe] autostart: {'on' if boot else 'off'} {val or ''}".strip())
        print(f"[probe] frozen={getattr(sys, 'frozen', False)} exe={exe_path()}")
        print(f"[probe] working_set_mb: {rss_mb():.1f}")
        return 0

    if args.play_test:
        from PyQt6.QtCore import QTimer, QUrl
        from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
        from PyQt6.QtWidgets import QApplication

        target = args.play_test
        if not os.path.exists(target):
            print(f"[play-test] File not found: {target}")
            return 1
        app = QApplication(sys.argv[:1])
        player = QMediaPlayer()
        audio = QAudioOutput()
        player.setAudioOutput(audio)
        audio.setVolume(0.7)
        done = [False]

        def on_pos(pos: int) -> None:
            if pos > 800 and not done[0]:
                done[0] = True
                print(
                    f"[play-test] pos={pos}ms / dur={player.duration()}ms / state={player.playbackState()}"
                )
                app.quit()

        player.positionChanged.connect(on_pos)
        player.setSource(QUrl.fromLocalFile(target))
        player.play()
        QTimer.singleShot(
            6000,
            lambda: (
                print(
                    f"[play-test] 6s pos={player.position()}ms state={player.playbackState()}"
                ),
                app.quit(),
            ),
        )
        app.exec()
        return 0

    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QPixmapCache
    from PyQt6.QtWidgets import QApplication

    from .ipc import SingleInstanceGuard
    from .platform_win import NativeFilter
    from .ui import MainWindow

    guard = None
    if not args.screenshot:
        guard = SingleInstanceGuard(ipc_name=args.ipc_name)
        ok, reason = guard.acquire_or_activate()
        if not ok:
            print(f"[instance] Already running ({reason}); activated existing window.")
            return 0

    app = QApplication(sys.argv[:1])
    try:
        QPixmapCache.setCacheLimit(4096)
    except Exception:
        pass
    app.setQuitOnLastWindowClosed(False)

    cfg = load_config(args.config_dir)
    if args.folder:
        folders = list(cfg.get("folders", []))
        for extra in args.folder:
            if extra and extra not in folders:
                folders.append(extra)
        cfg["folders"] = folders
        save_config(cfg, args.config_dir)

    win = MainWindow(
        cfg,
        silent=args.silent,
        config_dir=args.config_dir,
        ipc_name=args.ipc_name,
    )
    win.start_ipc()

    hk_filter = NativeFilter(win.on_hotkey, win.on_thumb_click)
    app.installNativeEventFilter(hk_filter)
    win._hk_filter = hk_filter

    if args.screenshot:
        win.show()
        QTimer.singleShot(500, win.demo_state)

        def _capture() -> None:
            win.grab().save(args.screenshot)
            print(f"[screenshot] Saved {args.screenshot}")
            win.cleanup()
            app.quit()

        QTimer.singleShot(1400, _capture)
    elif args.silent:
        print("[silent] Running in system tray.")
    else:
        win.show()

    code = app.exec()
    if guard is not None:
        guard.release()
    return int(code)
