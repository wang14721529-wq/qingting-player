# -*- coding: utf-8 -*-
"""Platform-specific desktop integrations (Windows DWM/hotkeys/taskbar/autostart).

On non-Windows platforms every function gracefully degrades to a safe no-op so
the package can be imported, tested, and run on Linux/macOS as well.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QAbstractNativeEventFilter

from . import APP_NAME

IS_WINDOWS = sys.platform == "win32"

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

WM_HOTKEY = 0x0312
WM_COMMAND = 0x0111
THBN_CLICKED = 0x1800

MOD_ALT, MOD_CONTROL, MOD_SHIFT = 1, 2, 4
MOD_NOREPEAT = 0x4000
VK_LEFT, VK_RIGHT, VK_SPACE, VK_H, VK_R = 0x25, 0x27, 0x20, 0x48, 0x52
VK_MEDIA_NEXT, VK_MEDIA_PREV = 0xB0, 0xB1
VK_MEDIA_STOP, VK_MEDIA_PLAY = 0xB2, 0xB3

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2

CLSID_TaskbarList = "{56FDF344-FD6D-11d0-958A-006097C9A090}"
IID_TASKBAR_LIST = [
    "{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEA84}",
    "{C43DC798-95D1-4BEA-9030-BB99E2983A1A}",
]
THB_ICON, THB_TOOLTIP, THB_FLAGS = 0x2, 0x4, 0x8
THBF_ENABLED = 0x0
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x10

if IS_WINDOWS:
    import winreg
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _ole32 = ctypes.windll.ole32

    class _ACCENT_POLICY(ctypes.Structure):
        _fields_ = [
            ("AccentState", ctypes.c_int),
            ("AccentFlags", ctypes.c_int),
            ("GradientColor", ctypes.c_uint32),
            ("AnimationId", ctypes.c_int),
        ]

    class _WINCOMPDATA(ctypes.Structure):
        _fields_ = [
            ("Attribute", ctypes.c_int),
            ("Data", ctypes.c_void_p),
            ("SizeOfData", ctypes.c_size_t),
        ]

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _THUMBBUTTON(ctypes.Structure):
        _fields_ = [
            ("dwMask", ctypes.c_uint32),
            ("iId", ctypes.c_uint),
            ("iBitmap", ctypes.c_uint),
            ("hIcon", wintypes.HICON),
            ("szTip", ctypes.c_wchar * 260),
            ("dwFlags", ctypes.c_uint32),
        ]
else:
    winreg = None  # type: ignore[assignment]
    wintypes = None  # type: ignore[assignment]
    _user32 = None
    _ole32 = None


def exe_path() -> str:
    """Return the running executable or package entry path."""
    if getattr(sys, "frozen", False):
        return sys.executable
    return os.path.abspath(sys.argv[0] or __file__)


def autostart_cmd() -> str:
    """Build the Windows autostart command line."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --silent'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    return f'"{pyw}" -m qingting --silent'


def get_autostart() -> Tuple[bool, Optional[str]]:
    """Return ``(enabled, command)`` from Windows HKCU Run registry key."""
    if not IS_WINDOWS or winreg is None:
        return False, None
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE
        ) as k:
            val, _ = winreg.QueryValueEx(k, APP_NAME)
            return True, str(val)
    except (FileNotFoundError, OSError):
        return False, None


def set_autostart(enable: bool) -> bool:
    """Enable or disable Windows autostart via HKCU Run registry key."""
    if not IS_WINDOWS or winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as k:
            if enable:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, autostart_cmd())
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def heal_autostart_path() -> bool:
    """Repair autostart registry path if a frozen exe was moved."""
    if not IS_WINDOWS or not getattr(sys, "frozen", False):
        return False
    ok, val = get_autostart()
    if ok and val != autostart_cmd():
        return set_autostart(True)
    return False


def system_is_dark() -> bool:
    """Detect whether the OS prefers dark theme (Windows registry)."""
    if not IS_WINDOWS or winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            0,
            winreg.KEY_QUERY_VALUE,
        ) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def apply_acrylic(
    hwnd: int, rgb: Tuple[int, int, int], alpha: int, enable: bool = True
) -> bool:
    """Apply Windows 10/11 acrylic blur-behind to a frameless window."""
    if not IS_WINDOWS or _user32 is None or wintypes is None:
        return False
    try:
        fn = getattr(_user32, "SetWindowCompositionAttribute", None)
        if not fn:
            return False
        fn.argtypes = [wintypes.HWND, ctypes.POINTER(_WINCOMPDATA)]
        fn.restype = ctypes.c_int
        r, g, b = rgb
        if enable:
            color = (int(alpha) << 24) | (b << 16) | (g << 8) | r
            policy = _ACCENT_POLICY(ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, color, 0)
        else:
            policy = _ACCENT_POLICY(ACCENT_DISABLED, 0, 0, 0)
        data = _WINCOMPDATA(
            WCA_ACCENT_POLICY,
            ctypes.cast(ctypes.byref(policy), ctypes.c_void_p),
            ctypes.sizeof(policy),
        )
        return bool(fn(wintypes.HWND(hwnd), ctypes.byref(data)))
    except Exception:
        return False


def apply_round_corner(hwnd: int) -> bool:
    """Apply Windows 11 DWM rounded corners (no-op on older/non-Windows)."""
    if not IS_WINDOWS or wintypes is None:
        return False
    try:
        dwm = ctypes.windll.dwmapi
        pref = ctypes.c_int(DWMWCP_ROUND)
        return (
            dwm.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(pref),
                ctypes.sizeof(pref),
            )
            == 0
        )
    except Exception:
        return False


def apply_dark_titlebar(hwnd: int, dark: bool) -> bool:
    """Sync Windows DWM dark frame/shadow attribute."""
    if not IS_WINDOWS or wintypes is None:
        return False
    try:
        dwm = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if dark else 0)
        return (
            dwm.DwmSetWindowAttribute(
                wintypes.HWND(hwnd), 20, ctypes.byref(val), ctypes.sizeof(val)
            )
            == 0
        )
    except Exception:
        return False


def register_hotkey(hwnd: int, hid: int, mod: int, vk: int) -> bool:
    if not IS_WINDOWS or _user32 is None or wintypes is None:
        return False
    try:
        return bool(_user32.RegisterHotKey(wintypes.HWND(hwnd), hid, mod, vk))
    except Exception:
        return False


def unregister_hotkey(hwnd: int, hid: int) -> bool:
    if not IS_WINDOWS or _user32 is None or wintypes is None:
        return False
    try:
        return bool(_user32.UnregisterHotKey(wintypes.HWND(hwnd), hid))
    except Exception:
        return False


class NativeFilter(QAbstractNativeEventFilter):
    """Handle Windows ``WM_HOTKEY`` and taskbar ``THBN_CLICKED`` messages."""

    def __init__(
        self,
        hotkey_handler: Callable[[int], None],
        thumb_handler: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__()
        self._hk = hotkey_handler
        self._thumb = thumb_handler

    def nativeEventFilter(self, eventType, message):
        if not IS_WINDOWS or wintypes is None:
            return False, 0
        try:
            if bytes(eventType) == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._hk(msg.wParam)
                    return True, 0
                if msg.message == WM_COMMAND and self._thumb:
                    hi = (msg.wParam >> 16) & 0xFFFF
                    lo = msg.wParam & 0xFFFF
                    if hi == THBN_CLICKED:
                        self._thumb(lo)
                        return True, 0
        except Exception:
            pass
        return False, 0


def _guid(text: str):
    g = _GUID()
    _ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g))
    return g


class TaskbarThumbs:
    """Windows ``ITaskbarList3`` COM wrapper for taskbar thumbnail toolbar & progress."""

    def __init__(self, hwnd: int) -> None:
        if not IS_WINDOWS or _ole32 is None or wintypes is None:
            raise OSError("Taskbar thumbnails are only available on Windows")
        self.hwnd = hwnd
        self.ptr = ctypes.c_void_p()
        clsid = _guid(CLSID_TaskbarList)
        err = None
        try:
            _ole32.CoInitializeEx(None, 2)
        except Exception:
            pass
        for iid_str in IID_TASKBAR_LIST:
            iid = _guid(iid_str)
            p = ctypes.c_void_p()
            hr = _ole32.CoCreateInstance(
                ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(p)
            )
            if hr == 0 and p:
                self.ptr = p
                break
            err = f"{iid_str} hr=0x{hr & 0xFFFFFFFF:X}"
        if not self.ptr:
            raise OSError(f"CoCreateInstance failed: {err}")
        self._call(3, [])  # HrInit

    def _fn(self, idx: int, argtypes):
        vt = ctypes.cast(
            self.ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        ).contents
        proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
        return proto(vt[idx])

    def _call(self, idx: int, argtypes, *args):
        return self._fn(idx, argtypes)(self.ptr, *args)

    def add_buttons(self, buttons) -> None:
        arr = (_THUMBBUTTON * len(buttons))(*buttons)
        hr = self._call(
            15,
            [wintypes.HWND, ctypes.c_uint, ctypes.POINTER(_THUMBBUTTON)],
            wintypes.HWND(self.hwnd),
            len(buttons),
            arr,
        )
        if hr < 0:
            raise OSError(f"ThumbBarAddButtons hr=0x{hr & 0xFFFFFFFF:X}")
        self._btn = arr

    def update_buttons(self, buttons) -> None:
        arr = (_THUMBBUTTON * len(buttons))(*buttons)
        self._call(
            16,
            [wintypes.HWND, ctypes.c_uint, ctypes.POINTER(_THUMBBUTTON)],
            wintypes.HWND(self.hwnd),
            len(buttons),
            arr,
        )
        self._btn = arr

    def set_tooltip(self, text: str) -> None:
        self._call(
            19, [wintypes.HWND, ctypes.c_wchar_p], wintypes.HWND(self.hwnd), text
        )

    def set_progress(self, done: int, total: int) -> None:
        self._call(
            9,
            [wintypes.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong],
            wintypes.HWND(self.hwnd),
            int(done),
            int(total),
        )

    def set_progress_state(self, flag: int) -> None:
        self._call(
            10, [wintypes.HWND, ctypes.c_int], wintypes.HWND(self.hwnd), flag
        )

    def release(self) -> None:
        try:
            self._call(2, [])
        except Exception:
            pass
        self.ptr = ctypes.c_void_p()


def hicon_from_name(name: str, size: int = 16):
    """Render a vector icon to a temp ``.ico`` and load it as a Windows ``HICON``."""
    if not IS_WINDOWS or _user32 is None:
        return None
    from .icons import make_icon

    px = make_icon(name, size, "#FFFFFF", 1.6).pixmap(size, size)
    p = os.path.join(tempfile.gettempdir(), f"qingting_thumb_{name}.ico")
    if not px.save(p, "ICO"):
        return None
    return _user32.LoadImageW(None, p, IMAGE_ICON, size, size, LR_LOADFROMFILE)


def make_thumb_buttons(playing: bool):
    """Build the 3 Windows taskbar thumbnail buttons (Prev / Play-Pause / Next)."""
    if not IS_WINDOWS:
        return []
    specs = [
        (1, "prev", "上一首"),
        (2, "pause" if playing else "play", "播放/暂停"),
        (3, "next", "下一首"),
    ]
    out = []
    for bid, icon_name, tip in specs:
        btn = _THUMBBUTTON()
        btn.dwMask = THB_ICON | THB_TOOLTIP | THB_FLAGS
        btn.iId = bid
        btn.iBitmap = 0
        btn.hIcon = hicon_from_name(icon_name, 16)
        btn.szTip = tip
        btn.dwFlags = THBF_ENABLED
        out.append(btn)
    return out


def rss_mb() -> float:
    """Return current process RSS / WorkingSetSize in MiB without ``psutil``."""
    if IS_WINDOWS and wintypes is not None:
        try:
            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            cnt = _PMC()
            cnt.cb = ctypes.sizeof(_PMC)
            get_proc = ctypes.windll.kernel32.GetCurrentProcess
            get_proc.restype = wintypes.HANDLE
            get_mem = ctypes.windll.psapi.GetProcessMemoryInfo
            get_mem.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
            get_mem.restype = wintypes.BOOL
            if get_mem(get_proc(), ctypes.byref(cnt), cnt.cb):
                return cnt.WorkingSetSize / 1024.0 / 1024.0
            return -1.0
        except Exception:
            return -1.0
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return kb / 1024.0
    except Exception:
        pass
    return -1.0


def reveal_in_file_manager(path: str) -> bool:
    """Open the containing folder and highlight ``path`` when supported."""
    try:
        if IS_WINDOWS:
            subprocess.Popen(["explorer.exe", f"/select,{path}"])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path) or "."])
        return True
    except Exception:
        return False


def open_directory(path: str) -> bool:
    """Open a directory in the OS file manager."""
    try:
        os.makedirs(path, exist_ok=True)
        if IS_WINDOWS:
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False
