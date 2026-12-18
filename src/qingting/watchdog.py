# -*- coding: utf-8 -*-
"""Process watchdog: automatically restarts Qingting on unexpected exit."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from typing import List, Optional

from .platform_win import IS_WINDOWS, RUN_KEY

KEY_NAME = "QingtingWatchdog"


def default_log_path() -> str:
    return os.path.join(tempfile.gettempdir(), "qingting_watchdog.log")


def log_message(msg: str, log_path: Optional[str] = None) -> str:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    target = log_path or default_log_path()
    try:
        with open(target, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    try:
        print(line)
    except Exception:
        pass
    return line


def resolve_target_cmd(target: Optional[str] = None) -> List[str]:
    """Build the command line that the watchdog will supervise."""
    if target:
        if target.lower().endswith(".py"):
            return [sys.executable, target]
        return [target]
    return [sys.executable, "-m", "qingting"]


def set_watchdog_autostart(enable: bool = True) -> bool:
    """Register or remove the watchdog in Windows HKCU Run."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as k:
            if enable:
                cmd = f'"{sys.executable}" -m qingting.watchdog'
                winreg.SetValueEx(k, KEY_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, KEY_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="qingting-watchdog",
        description="Crash-restart watchdog for Qingting (轻听).",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Optional executable or .py script to supervise (defaults to python -m qingting).",
    )
    parser.add_argument(
        "--max",
        dest="max_restarts",
        type=int,
        default=0,
        help="Maximum restart count (0 = unlimited).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="Seconds to wait before restarting (default: 3.0).",
    )
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Register watchdog in Windows startup and exit.",
    )
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="Remove watchdog from Windows startup and exit.",
    )
    args = parser.parse_args(argv)

    if args.autostart:
        ok = set_watchdog_autostart(True)
        log_message(f"Autostart {'enabled' if ok else 'failed'}: {KEY_NAME}")
        return 0 if ok else 1
    if args.no_autostart:
        ok = set_watchdog_autostart(False)
        log_message(f"Autostart {'removed' if ok else 'failed'}: {KEY_NAME}")
        return 0 if ok else 1

    cmd = resolve_target_cmd(args.target)
    limit = args.max_restarts or "unlimited"
    log_message(f"Watchdog started for: {' '.join(cmd)} (max restarts: {limit})")

    restarts = 0
    while True:
        t0 = time.time()
        try:
            proc = subprocess.Popen(cmd)
            proc.wait()
            code = proc.returncode
        except Exception as exc:
            log_message(f"Launch failed: {exc}")
            code = -1
        alive = time.time() - t0
        log_message(f"Process exited code={code}, uptime={alive:.0f}s")
        if code == 0 and alive > 10:
            log_message("Clean exit detected; watchdog stopping.")
            return 0
        restarts += 1
        if args.max_restarts and restarts > args.max_restarts:
            log_message("Maximum restart count reached; watchdog exiting.")
            return 1
        time.sleep(max(0.1, args.delay))
        log_message(f"Restart #{restarts}...")


if __name__ == "__main__":
    sys.exit(main())
