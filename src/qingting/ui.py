# -*- coding: utf-8 -*-
"""Main PyQt6 desktop window for Qingting (轻听).

Design constraint: system tray balloon/toast popups (``QSystemTrayIcon.showMessage``)
are intentionally never used.
"""

from __future__ import annotations

import datetime
import json
import os
import random
import tempfile
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QRectF, QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QPainter,
    QPainterPath,
)
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import APP_DISPLAY_NAME, VERSION, i18n, pinyin, stats
from .audio_meta import AUDIO_EXTS, format_ms, probe_duration_ms, scan_folders
from .commands import parse_ipc_command, parse_voice_rule
from .config import get_config_dir, save_config
from .icons import make_app_icon, make_icon
from .ipc import IpcServer
from .llm import LlmClient
from .platform_win import (
    IS_WINDOWS,
    MOD_NOREPEAT,
    VK_MEDIA_NEXT,
    VK_MEDIA_PLAY,
    VK_MEDIA_PREV,
    VK_MEDIA_STOP,
    TaskbarThumbs,
    apply_acrylic,
    apply_dark_titlebar,
    apply_round_corner,
    get_autostart,
    heal_autostart_path,
    make_thumb_buttons,
    open_directory,
    register_hotkey,
    reveal_in_file_manager,
    set_autostart,
    system_is_dark,
    unregister_hotkey,
)
from .playlist import (
    MODES,
    allowed_indices,
    build_track_view,
    export_json,
    export_m3u,
    format_macros_text,
    import_playlist,
    next_index,
    parse_macros_text,
    unique_playlist_name,
)
from .voice_panel import VoicePanel, WarmupThread

THEMES: Dict[str, Dict[str, Any]] = {
    "light": {
        "bg": "rgba(246,247,250,0.78)",
        "card": "rgba(255,255,255,0.64)",
        "text": "#22282F",
        "sub": "#5F6873",
        "border": "rgba(0,0,0,0.10)",
        "hover": "rgba(0,0,0,0.05)",
        "sel": "rgba(47,107,216,0.20)",
        "seltext": "#0F2A5C",
        "accent": "#2F6BD8",
        "fg": "#3C3C3C",
        "groove": "rgba(0,0,0,0.14)",
        "solid": "#F5F6F8",
        "acrylic": (245, 246, 250, 0xC8),
        "bg_rgba": (246, 247, 250, 216),
    },
    "dark": {
        "bg": "rgba(22,25,30,0.80)",
        "card": "rgba(40,45,53,0.62)",
        "text": "#E4E8EE",
        "sub": "#9BA5B2",
        "border": "rgba(255,255,255,0.10)",
        "hover": "rgba(255,255,255,0.07)",
        "sel": "rgba(91,157,240,0.28)",
        "seltext": "#EAF2FF",
        "accent": "#5B9DF0",
        "fg": "#C9D1DB",
        "groove": "rgba(255,255,255,0.14)",
        "solid": "#1B1E23",
        "acrylic": (24, 28, 34, 0xD2),
        "bg_rgba": (22, 25, 30, 224),
    },
}

WIN_RADIUS = 10.0


class ScanWorker(QThread):
    """Background music library folder scanner."""

    sig_done = pyqtSignal(list)

    def __init__(self, folders: List[str], hidden: Optional[List[str]]) -> None:
        super().__init__()
        self._folders = list(folders)
        self._hidden = set(hidden or [])

    def run(self) -> None:
        rows = scan_folders(self._folders, hidden=self._hidden)
        self.sig_done.emit(rows)


class TitleBar(QWidget):
    """Custom frameless title bar with app icon, title, pin/minimize/close, and drag."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self._off = None
        self.setFixedHeight(34)
        self.setObjectName("TitleBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(6)

        self.icon = QLabel(self)
        self.icon.setPixmap(make_app_icon(18).pixmap(18, 18))
        self.icon.setFixedSize(18, 18)
        lay.addWidget(self.icon)

        self.title = QLabel(APP_DISPLAY_NAME, self)
        self.title.setObjectName("TitleText")
        lay.addWidget(self.title)
        lay.addStretch(1)

        self.btn_pin = self._btn("pin", "窗口置顶（固定在最前）")
        self.btn_pin.clicked.connect(win.toggle_ontop)
        lay.addWidget(self.btn_pin)

        self.btn_min = self._btn("minimize", "最小化到任务栏")
        self.btn_min.clicked.connect(lambda: win.showMinimized())
        lay.addWidget(self.btn_min)

        self.btn_close = self._btn("close", "最小化到托盘（关闭窗口）")
        self.btn_close.setObjectName("BtnClose")
        self.btn_close.clicked.connect(win.close)
        lay.addWidget(self.btn_close)

    def _btn(self, icon: str, tip: str) -> QToolButton:
        b = QToolButton(self)
        b.setAutoRaise(True)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setIconSize(QSize(16, 16))
        b.setFixedSize(30, 26)
        b.setProperty("ic", icon)
        return b

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._off = e.globalPosition().toPoint() - self.win.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e) -> None:
        if self._off is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self.win.move(e.globalPosition().toPoint() - self._off)
            e.accept()

    def mouseReleaseEvent(self, e) -> None:
        self._off = None
        e.accept()

    def mouseDoubleClickEvent(self, e) -> None:
        self.win.set_mini(not getattr(self.win, "_mini_on", False))
        e.accept()


class MainWindow(QWidget):
    """Qingting main player window."""

    EDGE = 6
    HK_MODS = ["Ctrl+Alt", "Ctrl+Shift", "Alt+Shift", "Ctrl+Alt+Shift"]
    HK_KEYS = ["Space", "Left", "Right", "H", "R", "P", "N", "M", "F8", "F9", "F10"]
    HK_VK = {
        "Space": 0x20,
        "Left": 0x25,
        "Right": 0x27,
        "H": 0x48,
        "R": 0x52,
        "P": 0x50,
        "N": 0x4E,
        "M": 0x4D,
        "F8": 0x77,
        "F9": 0x78,
        "F10": 0x79,
    }
    HK_MOD = {"Ctrl+Alt": 3, "Ctrl+Shift": 6, "Alt+Shift": 5, "Ctrl+Alt+Shift": 7}

    def __init__(
        self,
        cfg: Dict[str, Any],
        silent: bool = False,
        *,
        config_dir: Optional[str | os.PathLike[str]] = None,
        ipc_name: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.config_dir = config_dir
        self._ipc_name = ipc_name
        i18n.set_lang(cfg.get("lang") or "zh")
        self.silent = silent
        self.files: List[str] = []
        self.durs: List[int] = []
        self.root_of: List[str] = []
        self._rows_all: List[Tuple[str, int, str]] = []
        self.cur = -1
        self._cur_name = ""
        self._ctx_keyword = ""
        self._seeking = False
        self._quit = False
        self._mini_on = False

        # A-B loop state
        self._ab_a: Optional[int] = None
        self._ab_b: Optional[int] = None
        self._ab_guard = 0.0

        # Fade state
        self._fade_timer: Optional[QTimer] = None
        self._fade_from = 0.0
        self._fade_to = 0.0
        self._fade_steps = 1
        self._fade_i = 0
        self._fade_cb = None

        # Sleep timer & per-track resume persistence
        self._sleep_left = 0
        self._pending_seek = 0
        self._resume_from = 0
        self._pos_timer = QTimer(self)
        self._pos_timer.setInterval(3000)
        self._pos_timer.timeout.connect(self._save_pos)

        self._sleep_tick = QTimer(self)
        self._sleep_tick.setInterval(1000)
        self._sleep_tick.timeout.connect(self._sleep_tick_fn)

        # Frameless resize state
        self._rs_edge = ""
        self._rs_start = None
        self._rs_geom = None

        self.setObjectName("Root")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setWindowTitle(f"{APP_DISPLAY_NAME} {VERSION} · 轻量音乐播放器")
        self.setWindowIcon(make_app_icon(64))
        self.resize(470, 740)
        self.setMinimumSize(380, 120)
        self.setAcceptDrops(True)
        if cfg.get("ontop"):
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self._vol_target = max(0.0, min(1.0, int(cfg.get("volume", 70)) / 100.0))
        self.audio.setVolume(self._vol_target)

        self._icon_specs: List[Tuple[QToolButton, str, int, str]] = []
        self._theme: Optional[str] = None
        self._tb: Optional[TaskbarThumbs] = None
        self._tb_ready_tried = False
        self._scan: Optional[ScanWorker] = None
        self._ipc_server: Optional[IpcServer] = None

        self._build_ui()
        self._build_tray()
        self._connect()
        self._apply_theme()

        try:
            heal_autostart_path()
            ok, _v = get_autostart()
            if self.cfg.get("autostart") != ok:
                self.cfg["autostart"] = ok
                self._persist()
        except Exception:
            pass

        self.voice = VoicePanel(
            cfg,
            command_cb=self.voice_command,
            tts_cb=self._tts_speak,
            config_dir=self.config_dir,
        )
        self.voice.hide()
        if cfg.get("warmup", False):
            self._warm = WarmupThread(cfg.get("asr") or {})
            self._warm.sig_log.connect(lambda m: self._voice_log("· " + str(m)))
            self._warm.start()
        if cfg.get("auto_listen", False):
            QTimer.singleShot(1500, self._start_resident_listen)

        geom_key = "mini_geom" if cfg.get("mini") else "geometry"
        geom = cfg.get(geom_key)
        if geom:
            try:
                self.restoreGeometry(bytes.fromhex(geom))
            except Exception:
                pass
        if cfg.get("mini"):
            QTimer.singleShot(0, lambda: self.set_mini(True, persist=False))

        self._hot_ids = self._build_hot_ids()
        self._hot_done = False

        self.rescan(cfg.get("folders", []))

    def _persist(self) -> None:
        save_config(self.cfg, self.config_dir)

    # ---------- Theme & Frameless Glass ----------

    def _theme_name(self) -> str:
        t = self.cfg.get("theme", "auto")
        if t == "auto":
            return "dark" if system_is_dark() else "light"
        return "dark" if t == "dark" else "light"

    def _apply_theme(self) -> None:
        name = self._theme_name()
        self._theme = name
        t = THEMES[name]
        self._bg_rgba = t["bg_rgba"]
        self.setStyleSheet(
            f"""
            QWidget{{font-family:"Microsoft YaHei","Segoe UI",sans-serif;font-size:12px;color:{t['text']};}}
            QWidget#TitleBar{{background:transparent;}}
            QLabel#TitleText{{color:{t['sub']};font-size:12px;}}
            QListWidget{{border:1px solid {t['border']};border-radius:8px;background:{t['card']};}}
            QListWidget::item{{padding:7px 8px;border-radius:5px;}}
            QListWidget::item:selected{{background:{t['sel']};color:{t['seltext']};}}
            QListWidget::item:hover{{background:{t['hover']};}}
            QLineEdit{{border:1px solid {t['border']};border-radius:7px;padding:5px 8px;
                       background:{t['card']};color:{t['text']};}}
            QToolButton{{border:none;border-radius:6px;padding:5px;}}
            QToolButton:hover{{background:{t['hover']};}}
            QToolButton:pressed{{background:{t['border']};}}
            QToolButton#BtnClose:hover{{background:#E81123;}}
            QSlider::groove:horizontal{{height:4px;background:{t['groove']};border-radius:2px;}}
            QSlider::sub-page:horizontal{{background:{t['accent']};border-radius:2px;}}
            QSlider::add-page:horizontal{{background:{t['groove']};border-radius:2px;}}
            QSlider::handle:horizontal{{width:12px;height:12px;margin:-5px 0;border-radius:7px;
                                        background:#FFFFFF;border:1.5px solid {t['accent']};}}
            QCheckBox{{spacing:6px;}}
            QMenu{{background:{t['solid']};color:{t['text']};border:1px solid {t['border']};padding:4px;}}
            QMenu::item{{padding:5px 18px;border-radius:4px;}}
            QMenu::item:selected{{background:{t['sel']};color:{t['seltext']};}}
            """
        )
        self.lab_now.setStyleSheet(f"color:{t['accent']};font-weight:bold;")
        self.lab_time.setStyleSheet(f"color:{t['sub']};font-family:Consolas,monospace;")
        try:
            old = getattr(self, "_search_act", None)
            if old is not None:
                self.search.removeAction(old)
            self._search_act = self.search.addAction(
                make_icon("search", 16, t["sub"]),
                QLineEdit.ActionPosition.LeadingPosition,
            )
        except Exception:
            pass
        if hasattr(self, "w_title"):
            for b in (self.w_title.btn_pin, self.w_title.btn_min, self.w_title.btn_close):
                b.setIcon(make_icon(b.property("ic"), 16, t["fg"], 1.5))
            self._refresh_pin_btn()
        for btn, ic, sz, tag in self._icon_specs:
            if tag == "play":
                playing = (
                    self.player.playbackState()
                    == QMediaPlayer.PlaybackState.PlayingState
                )
                btn.setIcon(
                    make_icon("pause" if playing else "play", sz, t["accent"], 1.6)
                )
            elif tag == "mode":
                m = self.cfg.get("mode", 1) % len(MODES)
                btn.setIcon(make_icon(MODES[m][0], sz, t["fg"]))
                btn.setText(MODES[m][1])
            else:
                btn.setIcon(make_icon(ic, sz, t["fg"], 1.5))
        self._refresh_ab_btn()
        self._refresh_theme_btn()
        self._refresh_list_btn()
        self._refresh_items()
        QTimer.singleShot(60, self._apply_glass)

    def _apply_glass(self) -> None:
        if not IS_WINDOWS or self._theme is None:
            return
        try:
            hwnd = int(self.winId())
            apply_dark_titlebar(hwnd, self._theme == "dark")
            apply_round_corner(hwnd)
            if self.cfg.get("blur", True):
                r, g, b, a = THEMES[self._theme]["acrylic"]
                if not apply_acrylic(hwnd, (r, g, b), a, True):
                    apply_acrylic(hwnd, (0, 0, 0), 0, False)
            else:
                apply_acrylic(hwnd, (0, 0, 0), 0, False)
        except Exception:
            pass
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            WIN_RADIUS,
            WIN_RADIUS,
        )
        p.fillPath(path, QColor(*getattr(self, "_bg_rgba", (245, 246, 250, 220))))

    def setWindowTitle(self, text: str) -> None:
        super().setWindowTitle(text)
        if hasattr(self, "w_title") and text:
            short = text.replace("· 轻量音乐播放器", "").strip(" ·")
            self.w_title.title.setText(short)

    def toggle_ontop(self) -> None:
        on = not bool(self.cfg.get("ontop"))
        self.cfg["ontop"] = on
        self._persist()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.show()
        self._refresh_pin_btn()

    def _refresh_pin_btn(self) -> None:
        if not hasattr(self, "w_title") or self._theme is None:
            return
        t = THEMES[self._theme]
        on = bool(self.cfg.get("ontop"))
        self.w_title.btn_pin.setIcon(
            make_icon("pin", 16, t["accent"] if on else t["fg"], 1.7 if on else 1.5)
        )
        self.w_title.btn_pin.setToolTip(
            "已置顶（点击取消）" if on else "窗口置顶（固定在最前）"
        )
        self.w_title.btn_pin.setStyleSheet(
            f"QToolButton{{background:{t['sel']};border-radius:6px;}}" if on else ""
        )

    def cycle_theme(self) -> None:
        order = ["auto", "light", "dark"]
        cur = self.cfg.get("theme", "auto")
        self.cfg["theme"] = order[(order.index(cur) + 1) % 3] if cur in order else "auto"
        self._persist()
        self._apply_theme()

    def _refresh_theme_btn(self) -> None:
        if self._theme is None:
            return
        t = THEMES[self._theme]
        mode = self.cfg.get("theme", "auto")
        icon = "moon" if self._theme == "dark" else "sun"
        self.btn_theme.setIcon(make_icon(icon, 24, t["fg"], 1.5))
        label = {"auto": "跟随系统", "light": "浅色", "dark": "深色"}.get(mode, "跟随系统")
        self.btn_theme.setToolTip(f"主题：{label}（点击切换 跟随系统/浅色/深色）")

    # ---------- UI Construction ----------

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.w_title = TitleBar(self)
        outer.addWidget(self.w_title)

        body = QWidget(self)
        body.setObjectName("Body")
        outer.addWidget(body, 1)
        root = QVBoxLayout(body)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(8)

        # Top bar: search + folders + mode
        self.w_top = QWidget(self)
        top = QHBoxLayout(self.w_top)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        self.search = QLineEdit(self.w_top)
        self.search.setPlaceholderText(i18n.tr("search_ph"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)

        self.btn_folder = self._tool_btn("folder", "音乐文件夹（添加/移除/重扫）")
        self.btn_folder.clicked.connect(self._folder_menu)
        top.addWidget(self.btn_folder)

        self.btn_mode = self._tool_btn(None, "播放模式")
        self.btn_mode.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        mode_idx = self.cfg.get("mode", 1) % len(MODES)
        self._icon_specs.append((self.btn_mode, MODES[mode_idx][0], 24, "mode"))
        self.btn_mode.clicked.connect(self.cycle_mode)
        top.addWidget(self.btn_mode)
        root.addWidget(self.w_top)

        # Track list
        self.list = QListWidget(self)
        self.list.setAlternatingRowColors(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.itemDoubleClicked.connect(self._on_double_click)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.model().rowsMoved.connect(self._on_rows_moved)
        root.addWidget(self.list, 1)

        # Now playing + exit mini
        self.w_now = QWidget(self)
        now_row = QHBoxLayout(self.w_now)
        now_row.setContentsMargins(0, 0, 0, 0)
        now_row.setSpacing(4)
        self.lab_now = QLabel("未播放", self.w_now)
        now_row.addWidget(self.lab_now, 1)
        self.btn_expand = self._tool_btn("expand", "退出迷你模式")
        self.btn_expand.clicked.connect(lambda: self.set_mini(False))
        self.btn_expand.hide()
        now_row.addWidget(self.btn_expand)
        root.addWidget(self.w_now)

        # Seek slider
        self.w_seek = QWidget(self)
        seek_row = QHBoxLayout(self.w_seek)
        seek_row.setContentsMargins(0, 0, 0, 0)
        self.slider_seek = QSlider(Qt.Orientation.Horizontal, self.w_seek)
        self.slider_seek.setRange(0, 0)
        self.slider_seek.sliderPressed.connect(self._seek_press)
        self.slider_seek.sliderReleased.connect(self._seek_release)
        seek_row.addWidget(self.slider_seek, 1)
        self.lab_time = QLabel("00:00 / 00:00", self.w_seek)
        seek_row.addWidget(self.lab_time)
        root.addWidget(self.w_seek)

        # Transport controls
        self.w_ctrl = QWidget(self)
        ctrl = QHBoxLayout(self.w_ctrl)
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(4)
        ctrl.addStretch(1)
        self.btn_prev = self._tool_btn("prev", "上一首")
        self.btn_play = self._tool_btn("play", "播放/暂停", big=True, tag="play")
        self.btn_next = self._tool_btn("next", "下一首")
        self.btn_prev.clicked.connect(self.prev)
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_next.clicked.connect(self.next)
        ctrl.addWidget(self.btn_prev)
        ctrl.addWidget(self.btn_play)
        ctrl.addWidget(self.btn_next)
        self.btn_mute = self._tool_btn("volume", "静音开关")
        self.btn_mute.clicked.connect(self.toggle_mute)
        ctrl.addWidget(self.btn_mute)
        self.slider_vol = QSlider(Qt.Orientation.Horizontal, self.w_ctrl)
        self.slider_vol.setFixedWidth(90)
        self.slider_vol.setRange(0, 100)
        self.slider_vol.setValue(int(self.cfg.get("volume", 70)))
        self.slider_vol.valueChanged.connect(self._vol_changed)
        ctrl.addWidget(self.slider_vol)
        ctrl.addStretch(1)
        root.addWidget(self.w_ctrl)

        # Footer: autostart + playlist + shuffle order + sleep + theme + mini
        self.w_foot = QWidget(self)
        foot = QHBoxLayout(self.w_foot)
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(4)
        self.chk_boot = QCheckBox("开机自动启动", self.w_foot)
        self.chk_boot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        ok, _v = get_autostart()
        self.chk_boot.blockSignals(True)
        self.chk_boot.setChecked(ok)
        self.chk_boot.blockSignals(False)
        self.chk_boot.toggled.connect(self._boot_toggled)
        if not IS_WINDOWS:
            self.chk_boot.setEnabled(False)
            self.chk_boot.setToolTip("仅 Windows 支持注册表开机自启动")
        foot.addWidget(self.chk_boot)
        foot.addStretch(1)

        self.btn_list = self._tool_btn(None, "歌单：选择/新建/管理，勾选决定听哪些")
        self.btn_list.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_list.clicked.connect(self._playlist_menu)
        foot.addWidget(self.btn_list)

        self.btn_shuffle_order = self._tool_btn(
            "dice", "打乱当前列表顺序（再点一次重新打乱；右键恢复默认排序）"
        )
        self.btn_shuffle_order.clicked.connect(self.shuffle_order)
        self.btn_shuffle_order.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.btn_shuffle_order.customContextMenuRequested.connect(self._shuffle_menu)
        foot.addWidget(self.btn_shuffle_order)

        self.btn_sleep = self._tool_btn("clock", "定时关闭")
        self.btn_sleep.clicked.connect(self._sleep_menu)
        foot.addWidget(self.btn_sleep)

        self.btn_theme = self._tool_btn(None, "主题")
        self.btn_theme.clicked.connect(self.cycle_theme)
        foot.addWidget(self.btn_theme)

        self.btn_mini = self._tool_btn("mini", "迷你模式（收成小控制条）")
        self.btn_mini.clicked.connect(lambda: self.set_mini(True))
        foot.addWidget(self.btn_mini)
        root.addWidget(self.w_foot)

    def _tool_btn(
        self, icon: Optional[str], tip: str, big: bool = False, tag: str = "normal"
    ) -> QToolButton:
        b = QToolButton(self)
        b.setAutoRaise(True)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        sz = 40 if big else 28
        b.setIconSize(QSize(sz, sz))
        if icon:
            b.setIcon(make_icon(icon, sz - 6, "#3C3C3C", 1.5))
            self._icon_specs.append((b, icon, sz - 6, tag))
        return b

    def _build_tray(self) -> None:
        # Note: Tray balloon popups are strictly never triggered (no showMessage calls).
        self.tray = QSystemTrayIcon(make_app_icon(64), self)
        self.tray.setToolTip(f"{APP_DISPLAY_NAME} · 未播放")
        menu = QMenu()
        self.act_now = QAction("未播放", self)
        self.act_now.setEnabled(False)
        menu.addAction(self.act_now)
        menu.addSeparator()
        self.act_play = QAction(i18n.tr("play"), self, triggered=self.toggle_play)
        self.act_prev = QAction(i18n.tr("prev"), self, triggered=self.prev)
        self.act_next = QAction(i18n.tr("next"), self, triggered=self.next)
        self.act_show = QAction(i18n.tr("show"), self, triggered=self._show_win)
        self.act_boot = QAction("开机自启动", self, checkable=True)
        ok, _v = get_autostart()
        self.act_boot.blockSignals(True)
        self.act_boot.setChecked(ok)
        self.act_boot.blockSignals(False)
        self.act_boot.toggled.connect(self._boot_toggled)
        self.act_boot.setEnabled(IS_WINDOWS)
        self.act_quit = QAction(i18n.tr("quit"), self, triggered=self.real_quit)
        for act in (self.act_play, self.act_prev, self.act_next):
            menu.addAction(act)
        menu.addSeparator()
        menu.addAction(self.act_show)
        menu.addAction(self.act_boot)
        self.act_voice = QAction(i18n.tr("recorder"), self, triggered=self._show_voice)
        menu.addAction(self.act_voice)

        tools = menu.addMenu("工具")
        tools.addAction("播放统计 TOP10", self._show_stats)
        tools.addAction("清除全部播放断点", self._clear_all_pos)
        tools.addSeparator()
        tools.addAction("导出歌单为 m3u…", lambda: self._export_playlist("m3u"))
        tools.addAction("导出歌单为 json…", lambda: self._export_playlist("json"))
        tools.addAction("导入歌单（m3u/json）…", self._import_playlist)
        tools.addSeparator()
        tools.addAction("快捷键设置…", self._edit_hotkeys)
        tools.addAction("宏命令编辑…", self._edit_macros)
        tools.addAction("设置 DeepSeek 密钥…", self._edit_llm_key)
        tools.addAction("中英双语切换", self._toggle_lang)
        books = self.cfg.get("ab_bookmarks") or []
        if books:
            bkm = tools.addMenu("A-B 书签")
            for b in books:
                bkm.addAction(
                    b.get("name") or "?",
                    lambda _=False, x=b: self._apply_ab_bookmark(x),
                )
        menu.addSeparator()
        menu.addAction(self.act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_clicked)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _connect(self) -> None:
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.playbackStateChanged.connect(self._on_state)

    # ---------- Tray & Lifecycle ----------

    def _tray_clicked(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._show_win()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.toggle_play()

    def _show_win(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def cleanup(self) -> None:
        """Stop background timers, workers, IPC server, and native resources."""
        self._stop_fade()
        self._pos_timer.stop()
        self._sleep_tick.stop()
        self._unreg_hotkeys()
        if self._scan is not None and self._scan.isRunning():
            self._scan.wait(2000)
        if self._ipc_server is not None:
            self._ipc_server.stop()
        if self._tb:
            try:
                self._tb.set_progress_state(0)
                self._tb.release()
            except Exception:
                pass
            self._tb = None
        try:
            self.voice.close()
        except Exception:
            pass
        self.tray.hide()

    def real_quit(self) -> None:
        self._quit = True
        self._save_state()
        self.cleanup()
        QApplication.quit()

    def _boot_toggled(self, on: bool) -> None:
        if set_autostart(bool(on)):
            self.cfg["autostart"] = bool(on)
            self._persist()
        else:
            on = bool(self.cfg.get("autostart", False))
        self.chk_boot.blockSignals(True)
        self.chk_boot.setChecked(on)
        self.chk_boot.blockSignals(False)
        self.act_boot.blockSignals(True)
        self.act_boot.setChecked(on)
        self.act_boot.blockSignals(False)

    # ---------- Library Folders & Scanning ----------

    def _folder_menu(self) -> None:
        m = QMenu(self)
        m.addAction("＋ 添加文件夹…", self.add_folder)
        m.addAction("重新扫描", lambda: self.rescan(self.cfg.get("folders", [])))
        if self.cfg.get("hidden"):
            m.addAction(
                f"恢复隐藏的 {len(self.cfg['hidden'])} 首", self._restore_hidden
            )
        m.addSeparator()
        folders = self.cfg.get("folders", [])
        if not folders:
            act = m.addAction("（尚未添加文件夹）")
            act.setEnabled(False)
        for folder in folders:
            sub = m.addMenu(os.path.basename(folder.rstrip("\\/")) or folder)
            sub.addAction("移除此文件夹", lambda _=False, p=folder: self._remove_folder(p))
            sub.addAction("只保留此文件夹", lambda _=False, p=folder: self.rescan([p]))
            sub.addAction("打开所在位置", lambda _=False, p=folder: open_directory(p))
        m.addSeparator()
        m.addAction("全部重新扫描", lambda: self.rescan(self.cfg.get("folders", [])))
        m.exec(self.btn_folder.mapToGlobal(self.btn_folder.rect().bottomLeft()))

    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "添加音乐文件夹", "")
        if not d:
            return
        folders = list(self.cfg.get("folders", []))
        if d not in folders:
            folders.append(d)
        self.rescan(folders)

    def _remove_folder(self, folder: str) -> None:
        folders = [f for f in self.cfg.get("folders", []) if f != folder]
        self.rescan(folders)

    def _restore_hidden(self) -> None:
        self.cfg["hidden"] = []
        self._persist()
        self.rescan(self.cfg.get("folders", []))

    def rescan(self, folders: List[str]) -> None:
        self.cfg["folders"] = [f for f in (folders or []) if f]
        self._persist()
        if not self.cfg["folders"]:
            self._rows_all = []
            self.files, self.durs, self.root_of = [], [], []
            self.list.clear()
            self.setWindowTitle(f"{APP_DISPLAY_NAME} {VERSION} · 无文件夹")
            return
        if self._scan is not None and self._scan.isRunning():
            self._scan.wait(1000)
        self._scan = ScanWorker(self.cfg["folders"], self.cfg.get("hidden", []))
        self._scan.sig_done.connect(self._on_scan_done)
        self._scan.start()

    def _on_scan_done(self, rows: List[Tuple[str, int, str]]) -> None:
        self._rows_all = list(rows)
        self._rebuild_view()
        lf = self.cfg.get("last_file", "")
        if lf and lf in self.files:
            i = self.files.index(lf)
            self.list.setCurrentRow(i)
            lpos = int(self.cfg.get("last_pos_ms", 0) or 0)
            total = self.durs[i] if i < len(self.durs) else 0
            if lpos > 1500 and (not total or lpos < total - 2000):
                self._load(i, lpos, autoplay=False, resume=True)
            else:
                self._load(i, 0, autoplay=False, resume=True)
        self.setWindowTitle(f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首")

    def _rebuild_view(self) -> None:
        rows = build_track_view(
            self._rows_all,
            active_list=self.cfg.get("active_list", ""),
            playlists=self.cfg.get("playlists", {}),
            custom_order=self.cfg.get("custom_order", []),
            favorites=self.cfg.get("favorites", []),
        )
        cur_file = self.files[self.cur] if 0 <= self.cur < len(self.files) else None
        self.files = [r[0] for r in rows]
        self.durs = [r[1] for r in rows]
        self.root_of = [r[2] for r in rows]
        self.cur = self.files.index(cur_file) if cur_file in self.files else -1
        self._refresh_items()
        self._refresh_list_btn()

    def _item_text(self, i: int) -> Tuple[str, str]:
        p = self.files[i]
        root = self.root_of[i] if i < len(self.root_of) else ""
        try:
            rel = os.path.relpath(p, root) if root else os.path.basename(p)
        except Exception:
            rel = os.path.basename(p)
        star = "★ " if p in set(self.cfg.get("favorites", [])) else ""
        dur = format_ms(self.durs[i]) if i < len(self.durs) and self.durs[i] else "--:--"
        return f"{star}{rel}", dur

    def _refresh_items(self) -> None:
        keep = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        unchecked = set(self.cfg.get("unchecked", []))
        favs = set(self.cfg.get("favorites", []))
        theme_accent = THEMES[self._theme or "light"]["accent"]
        for i in range(len(self.files)):
            text, dur = self._item_text(i)
            it = QListWidgetItem(f"{text}    {dur}")
            it.setToolTip(self.files[i])
            it.setData(Qt.ItemDataRole.UserRole, self.files[i])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(
                Qt.CheckState.Unchecked
                if self.files[i] in unchecked
                else Qt.CheckState.Checked
            )
            if self.files[i] in favs:
                it.setForeground(QColor(theme_accent))
            self.list.addItem(it)
        self.list.blockSignals(False)
        if 0 <= keep < self.list.count():
            self.list.setCurrentRow(keep)
        self._filter(self.search.text())

    def _filter(self, text: str) -> None:
        t = text.strip()
        for i in range(self.list.count()):
            it = self.list.item(i)
            p = it.data(Qt.ItemDataRole.UserRole) or ""
            name = os.path.basename(str(p))
            it.setHidden(bool(t) and not pinyin.match(t, name))

    def _on_item_changed(self, it: QListWidgetItem) -> None:
        p = it.data(Qt.ItemDataRole.UserRole)
        if not p:
            return
        unchecked = list(self.cfg.get("unchecked", []))
        if it.checkState() == Qt.CheckState.Checked:
            if p in unchecked:
                unchecked.remove(p)
        else:
            if p not in unchecked:
                unchecked.append(p)
        self.cfg["unchecked"] = unchecked
        self._persist()
        self.setWindowTitle(
            f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首（勾选 {self._checked_count()}）"
        )

    def _checked_count(self) -> int:
        return len(self._allowed_indices())

    def _allowed_indices(self) -> List[int]:
        return allowed_indices(self.files, self.cfg.get("unchecked", []))

    # ---------- Drag Reorder / Stats / Export-Import / Hotkeys / Macros ----------

    def _on_rows_moved(self, parent, start, end, dest, row) -> None:
        if self.cfg.get("active_list"):
            self._toast("歌单视图不支持拖拽排序，请切到「全部歌曲」")
            QTimer.singleShot(0, self._rebuild_view)
            return
        order: List[str] = []
        for i in range(self.list.count()):
            p = self.list.item(i).data(Qt.ItemDataRole.UserRole)
            if p and p not in order:
                order.append(p)
        for p in self.files:
            if p not in order:
                order.append(p)
        self.cfg["custom_order"] = order
        self._persist()
        QTimer.singleShot(0, self._rebuild_view)

    def _stats_text(self) -> str:
        return stats.format_stats_summary(10, config_dir=self.config_dir)

    def _show_stats(self) -> None:
        rows = stats.summary(10, config_dir=self.config_dir)
        if not rows:
            QMessageBox.information(self, "播放统计", "还没有播放记录")
            return
        QMessageBox.information(self, "播放统计 TOP10", self._stats_text())

    def _quick_export(self) -> str:
        if not self.files:
            return "列表是空的"
        out = get_config_dir(self.config_dir, create=True) / "playlist_export.m3u"
        count = export_m3u(self.files, out)
        return f"已导出 {count} 首 → {out}"

    def _export_playlist(self, fmt: str = "m3u") -> None:
        if not self.files:
            self._toast("列表是空的")
            return
        ext = "m3u" if fmt == "m3u" else "json"
        default = os.path.join(os.path.expanduser("~"), f"qingting_playlist.{ext}")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出歌单", default, "m3u 歌单 (*.m3u);;json (*.json)"
        )
        if not path:
            return
        try:
            n = (
                export_m3u(self.files, path)
                if fmt == "m3u"
                else export_json(self.files, path)
            )
            self._toast(f"已导出 {n} 首 → {os.path.basename(path)}")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def _import_playlist(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入歌单", "", "歌单 (*.m3u *.m3u8 *.json)"
        )
        if not path:
            return
        try:
            name, paths = import_playlist(path)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        paths = [p for p in paths if os.path.isfile(p)]
        if not paths:
            QMessageBox.warning(self, "导入失败", "歌单里没有可用的歌曲文件")
            return
        pls = dict(self.cfg.get("playlists") or {})
        unique_name = unique_playlist_name(name, pls.keys())
        pls[unique_name] = paths
        self.cfg["playlists"] = pls
        self.cfg["active_list"] = unique_name
        self._persist()
        self.rescan(self.cfg.get("folders", []))
        self._toast(f"已导入「{unique_name}」{len(paths)} 首（库外文件需先添加所在文件夹）")

    def _edit_hotkeys(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("快捷键设置")
        lay = QVBoxLayout(dlg)
        form = QFormLayout()
        combos = {}
        labels = {
            "1": "播放/暂停",
            "2": "下一首",
            "3": "上一首",
            "4": "显示/隐藏",
            "5": "录音室",
        }
        cur = self.cfg.get("custom_hotkeys") or {}
        for hid, lab in labels.items():
            row = QHBoxLayout()
            cb_m = QComboBox()
            cb_m.addItems(self.HK_MODS)
            cb_k = QComboBox()
            cb_k.addItems(self.HK_KEYS)
            m, k = cur.get(hid, [None, None])
            if m in self.HK_MODS:
                cb_m.setCurrentText(m)
            if k in self.HK_KEYS:
                cb_k.setCurrentText(k)
            row.addWidget(cb_m)
            row.addWidget(cb_k)
            w = QWidget()
            w.setLayout(row)
            form.addRow(lab, w)
            combos[hid] = (cb_m, cb_k)
        lay.addLayout(form)
        btns = QHBoxLayout()
        ok = QPushButton("保存并应用")
        cancel = QPushButton("取消")
        btns.addStretch(1)
        btns.addWidget(ok)
        btns.addWidget(cancel)
        lay.addLayout(btns)
        ok.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.cfg["custom_hotkeys"] = {
            hid: [cb_m.currentText(), cb_k.currentText()]
            for hid, (cb_m, cb_k) in combos.items()
        }
        self._persist()
        self._apply_hotkeys()
        self._toast("快捷键已更新")

    def _apply_hotkeys(self) -> None:
        self._unreg_hotkeys()
        self._hot_ids = self._build_hot_ids()
        self._reg_hotkeys()

    def _build_hot_ids(self) -> Dict[int, Tuple[int, int]]:
        cur = self.cfg.get("custom_hotkeys") or {}
        default = {1: (3, 0x20), 2: (3, 0x27), 3: (3, 0x25), 4: (3, 0x48), 5: (3, 0x52)}
        ids: Dict[int, Tuple[int, int]] = {}
        for hid, (m0, v0) in default.items():
            mm, kk = cur.get(str(hid), [None, None])
            ids[hid] = (self.HK_MOD.get(mm, m0), self.HK_VK.get(kk, v0))
        ids[11] = (MOD_NOREPEAT, VK_MEDIA_PLAY)
        ids[12] = (MOD_NOREPEAT, VK_MEDIA_NEXT)
        ids[13] = (MOD_NOREPEAT, VK_MEDIA_PREV)
        ids[14] = (MOD_NOREPEAT, VK_MEDIA_STOP)
        return ids

    def _edit_macros(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("宏命令编辑")
        dlg.resize(520, 360)
        lay = QVBoxLayout(dlg)
        lay.addWidget(
            QLabel(
                "每行一条宏：宏名 = 指令1；指令2\n"
                "指令可写：放歌 / 下一首 / 音量 30 / 定时关闭 30 / 随机播放 / 睡前"
            )
        )
        edit = QPlainTextEdit()
        edit.setPlainText(format_macros_text(self.cfg.get("macros") or {}))
        lay.addWidget(edit)
        btns = QHBoxLayout()
        ok = QPushButton("保存")
        cancel = QPushButton("取消")
        btns.addStretch(1)
        btns.addWidget(ok)
        btns.addWidget(cancel)
        lay.addLayout(btns)
        ok.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        macros = parse_macros_text(edit.toPlainText())
        self.cfg["macros"] = macros
        self._persist()
        self._toast(f"宏命令已保存（{len(macros)} 条）")

    def _save_ab_bookmark(self) -> None:
        if not (0 <= self.cur < len(self.files)):
            self._toast("先播放一首歌")
            return
        if self._ab_a is None or self._ab_b is None:
            QMessageBox.information(self, "A-B 书签", "先在列表右键菜单里设置 A 点和 B 点")
            return
        default = os.path.splitext(os.path.basename(self.files[self.cur]))[0]
        name, ok = QInputDialog.getText(self, "A-B 书签", "书签名称：", text=default)
        if not ok or not name.strip():
            return
        book = {
            "name": name.strip(),
            "path": self.files[self.cur],
            "a": int(self._ab_a),
            "b": int(self._ab_b),
        }
        arr = [
            b
            for b in (self.cfg.get("ab_bookmarks") or [])
            if not (b.get("name") == book["name"] and b.get("path") == book["path"])
        ]
        arr.append(book)
        self.cfg["ab_bookmarks"] = arr
        self._persist()
        self._toast(f"已保存 A-B 书签：{book['name']}")

    def _apply_ab_bookmark(self, book: Dict[str, Any]) -> None:
        p = book.get("path")
        if p not in self.files:
            self._toast("书签对应的歌曲不在当前列表")
            return
        i = self.files.index(p)
        self._load(i, int(book.get("a", 0)), autoplay=True)
        self._ab_a = int(book.get("a", 0))
        self._ab_b = int(book.get("b", 0))
        self._refresh_ab_btn()
        self._toast(f"已恢复书签：{book.get('name')}")

    def _toggle_lang(self) -> None:
        i18n.set_lang("zh" if i18n.is_en() else "en")
        self.cfg["lang"] = i18n.lang()
        self._persist()
        self._retranslate()

    def _retranslate(self) -> None:
        try:
            self.act_play.setText(i18n.tr("play"))
            self.act_prev.setText(i18n.tr("prev"))
            self.act_next.setText(i18n.tr("next"))
            self.act_show.setText(i18n.tr("show"))
            self.act_quit.setText(i18n.tr("quit"))
            self.act_voice.setText(i18n.tr("recorder"))
            self.search.setPlaceholderText(i18n.tr("search_ph"))
            self.setWindowTitle(
                i18n.tr("app_title", ver=VERSION) + f" · {len(self.files)} 首"
            )
        except Exception:
            pass

    # ---------- Optional LLM Fallback & TTS ----------

    def _edit_llm_key(self) -> None:
        cur = (self.cfg.get("llm") or {}).get("api_key", "")
        key, ok = QInputDialog.getText(
            self,
            "DeepSeek API Key",
            "粘贴你的 DeepSeek API Key（留空=清除）：\n"
            "模型 deepseek-flash，Base https://api.deepseek.com",
            text=cur,
        )
        if not ok:
            return
        d = dict(self.cfg.get("llm") or {})
        d["api_key"] = key.strip()
        d.setdefault("base_url", "https://api.deepseek.com")
        d.setdefault("model", "deepseek-flash")
        d.setdefault("enabled", True)
        self.cfg["llm"] = d
        self._persist()
        if hasattr(self, "_llm"):
            self._llm.key = d["api_key"]
        self._toast("DeepSeek 密钥已保存" if key.strip() else "已清除密钥")

    def _voice_log(self, msg: str) -> None:
        try:
            self.voice._append_line(msg)
        except Exception:
            pass

    def _llm_parse(self, text: str) -> bool:
        if not (self.cfg.get("llm") or {}).get("enabled", True):
            return False
        if not hasattr(self, "_llm"):
            self._llm = LlmClient(self.cfg.get("llm") or {}, self)
            self._llm.sig_intent.connect(self._exec_intent)
            self._llm.sig_error.connect(
                lambda m: self._voice_log(f"× DeepSeek: {m}")
            )
        if not self._llm.available():
            return False
        self._voice_log("… 规则没命中，交给 DeepSeek 理解")
        return self._llm.parse(text)

    def _exec_intent(self, it: Dict[str, Any]) -> None:
        a = str(it.get("action") or "").lower()
        if a == "play":
            r = self.cmd_play(str(it.get("keyword") or "")) or "没找到匹配的歌曲"
        elif a == "next":
            self.next()
            r = "下一首"
        elif a == "prev":
            self.prev()
            r = "上一首"
        elif a == "pause":
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
                r = "已暂停"
            else:
                r = "当前未在播放"
        elif a == "resume":
            if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
            r = "继续播放"
        elif a == "volume":
            r = self.cmd_vol(int(it.get("delta") or 0))
        elif a == "mute":
            self.toggle_mute()
            r = "静音切换"
        elif a == "fav":
            r = self.cmd_fav()
        elif a == "favplay":
            r = self.cmd_favplay()
        elif a == "shuffle":
            r = self.cmd_shuffle()
        elif a == "sleep":
            r = self._schedule_min(int(it.get("minutes") or 0), "pause")
        elif a == "mode":
            v = str(it.get("value") or "")
            names = [m[0] for m in MODES]
            if v in names:
                idx = names.index(v)
                self.cfg["mode"] = idx
                self._persist()
                icon, text = MODES[idx]
                t = THEMES[self._theme or "light"]
                self.btn_mode.setIcon(make_icon(icon, 24, t["fg"]))
                self.btn_mode.setText(text)
                r = "模式：" + text
            else:
                r = "模式参数不对"
        elif a == "search":
            kw = str(it.get("keyword") or "")
            self.search.setText(kw)
            self._toast(f"已搜索：{kw}")
            r = f"已搜索：{kw}"
        elif a == "stats":
            self._show_stats()
            r = "已打开播放统计"
        elif a == "export":
            self._export_playlist("m3u")
            r = "导出歌单…"
        else:
            r = "这条没听懂"
        self._voice_log(f"→ [DeepSeek] {r}")

    def _schedule_min(self, minutes: int, action: str = "pause") -> str:
        if minutes <= 0:
            return "分钟数不对"
        ms = int(minutes * 60 * 1000)
        QTimer.singleShot(ms, lambda: self._do_scheduled(action))
        if action == "pause":
            return f"{minutes} 分钟后暂停"
        if action == "duck":
            return f"{minutes} 分钟后自动调小音量"
        return f"{minutes} 分钟后停止"

    def _do_scheduled(self, action: str) -> None:
        playing = (
            self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )
        if action in ("pause", "stop"):
            if playing and self.cfg.get("fade_sleep", True):
                self._start_fade(
                    0.0,
                    1200,
                    lambda: (
                        self.player.pause(),
                        self.audio.setVolume(self._target_vol()),
                    ),
                )
            elif playing:
                self.player.pause()
            self._voice_log("· 定时到：已暂停")
        elif action == "duck":
            self.slider_vol.setValue(max(10, self.slider_vol.value() // 3))
            self._voice_log("· 定时到：音量已调小")

    def _tts_speak(self, text: str) -> None:
        tts = self.cfg.get("tts") or {}
        if not tts.get("enabled", True):
            self._voice_log("· TTS 已关闭（config.json → tts.enabled）")
            return
        base = (tts.get("url") or "http://127.0.0.1:7870").rstrip("/")
        if not hasattr(self, "_tts_nam"):
            self._tts_nam = QNetworkAccessManager(self)
            self._tts_nam.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            self._tts_nam.finished.connect(self._tts_on_finished)
            self._tts_player = QMediaPlayer(self)
            self._tts_out = QAudioOutput(self)
            self._tts_player.setAudioOutput(self._tts_out)
            self._tts_player.mediaStatusChanged.connect(self._tts_status)
        self._tts_base = base
        self._tts_step = "json"
        self._tts_temp = os.path.join(tempfile.gettempdir(), "qingting_tts.wav")
        req = QNetworkRequest(QUrl(base + "/api/tts"))
        req.setHeader(
            QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json"
        )
        body = json.dumps(
            {"text": str(text)[:300], "text_lang": "zh"}, ensure_ascii=False
        ).encode("utf-8")
        self._tts_nam.post(req, body)
        self._voice_log("· 合成语音中…")

    def _tts_on_finished(self, reply) -> None:
        body = bytes(reply.readAll())
        reply.deleteLater()
        step = getattr(self, "_tts_step", "")
        try:
            if step == "json":
                j = json.loads(body.decode("utf-8", "replace"))
                if not j.get("ok"):
                    self._voice_log(f"× TTS: {j.get('error') or '合成失败'}")
                    return
                self._tts_step = "audio"
                self._tts_nam.get(
                    QNetworkRequest(
                        QUrl(
                            self._tts_base
                            + "/api/audio/"
                            + urllib.parse.quote(j.get("file") or "")
                        )
                    )
                )
            elif step == "audio":
                with open(self._tts_temp, "wb") as f:
                    f.write(body)
                self._tts_prev_vol = self.slider_vol.value()
                duck = int(
                    self._tts_prev_vol
                    * float((self.cfg.get("tts") or {}).get("duck", 0.25))
                )
                self.audio.setVolume(max(0.0, duck / 100.0))
                self._tts_player.setSource(QUrl.fromLocalFile(self._tts_temp))
                self._tts_player.play()
                self._voice_log("· 朗读中…")
        except Exception as exc:
            self._voice_log(f"× TTS 处理失败: {exc}")

    def _tts_status(self, st) -> None:
        if st == QMediaPlayer.MediaStatus.EndOfMedia:
            self.audio.setVolume(self._target_vol())
            self._voice_log("· 朗读结束")

    # ---------- Window Edge Snap & Status Label ----------

    def _snap_to_edge(self) -> None:
        if not self.cfg.get("edge_snap", True):
            return
        try:
            scr = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        except Exception:
            return
        g = self.frameGeometry()
        x, y = g.x(), g.y()
        margin = 14
        snapx = snapy = None
        if abs(x - scr.left()) <= margin:
            snapx = scr.left()
        elif abs(scr.right() - (x + g.width())) <= margin:
            snapx = scr.right() - g.width()
        if abs(y - scr.top()) <= margin:
            snapy = scr.top()
        elif abs(scr.bottom() - (y + g.height())) <= margin:
            snapy = scr.bottom() - g.height()
        if snapx is not None or snapy is not None:
            self.move(
                snapx if snapx is not None else x,
                snapy if snapy is not None else y,
            )

    def _toast(self, msg: str) -> None:
        """Show a temporary inline message in the status label (never a tray popup)."""
        try:
            self.lab_now.setText(str(msg)[:60])
            QTimer.singleShot(
                4000,
                lambda: self.lab_now.setText(
                    (
                        "播放中："
                        if self.player.playbackState()
                        == QMediaPlayer.PlaybackState.PlayingState
                        else "未播放"
                    )
                    + (self._cur_name or "")
                ),
            )
        except Exception:
            pass

    # ---------- Playlists ----------

    def _refresh_list_btn(self) -> None:
        if self._theme is None:
            return
        t = THEMES[self._theme]
        active = self.cfg.get("active_list", "")
        name = active if active else "全部"
        self.btn_list.setIcon(make_icon("list", 20, t["fg"], 1.5))
        self.btn_list.setText(name)
        self.btn_list.setToolTip(f"歌单：{name}（点击选择/新建，勾选决定听哪些）")

    def _playlist_menu(self) -> None:
        m = QMenu(self)
        pls = self.cfg.get("playlists", {})
        act = self.cfg.get("active_list", "")

        def switch(name: str) -> None:
            self.cfg["active_list"] = name
            self._persist()
            self._rebuild_view()
            self.setWindowTitle(
                f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首（勾选 {self._checked_count()}）"
            )

        m.addAction(("● " if not act else "　 ") + "全部歌曲", lambda: switch(""))
        for name in list(pls.keys()):
            sub = m.addMenu(
                ("● " if name == act else "　 ") + name + f"（{len(pls[name])} 首）"
            )
            sub.addAction("切换到该歌单", lambda _=False, n=name: switch(n))
            sub.addAction("重命名…", lambda _=False, n=name: self._rename_list(n))
            sub.addAction("删除歌单", lambda _=False, n=name: self._del_list(n))
        m.addSeparator()
        m.addAction("＋ 新建歌单（从全部歌曲里挑）…", self._new_list_from_all)
        m.addAction("＋ 用当前列表（勾选的歌）新建歌单…", self._new_list_from_checked)
        m.addSeparator()
        m.addAction("全选（当前列表全部参与播放）", lambda: self._set_all_checked(True))
        m.addAction("全部取消勾选", lambda: self._set_all_checked(False))
        m.addSeparator()
        m.addAction("重新打乱顺序", self.shuffle_order)
        m.addAction("恢复默认排序", self.reset_order)
        m.exec(self.btn_list.mapToGlobal(self.btn_list.rect().topLeft()))

    def _set_all_checked(self, on: bool) -> None:
        unchecked = set(self.cfg.get("unchecked", []))
        for f in self.files:
            if on:
                unchecked.discard(f)
            else:
                unchecked.add(f)
        self.cfg["unchecked"] = list(unchecked)
        self._persist()
        self._refresh_items()
        self.setWindowTitle(
            f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首（勾选 {self._checked_count()}）"
        )

    def _new_list_from_checked(self) -> None:
        name, ok = QInputDialog.getText(self, "新建歌单", "歌单名称：", text="我的歌单")
        name = (name or "").strip()
        if not ok or not name:
            return
        checked = [f for f in self.files if f not in set(self.cfg.get("unchecked", []))]
        if not checked:
            return
        pls = dict(self.cfg.get("playlists", {}))
        pls[name] = checked
        self.cfg["playlists"] = pls
        self.cfg["active_list"] = name
        self._persist()
        self._rebuild_view()

    def _new_list_from_all(self) -> None:
        name, ok = QInputDialog.getText(self, "新建歌单", "歌单名称：", text="我的歌单")
        name = (name or "").strip()
        if not ok or not name:
            return
        pls = dict(self.cfg.get("playlists", {}))
        pls[name] = [r[0] for r in self._rows_all]
        self.cfg["playlists"] = pls
        self.cfg["active_list"] = name
        self._persist()
        self._rebuild_view()

    def _rename_list(self, old: str) -> None:
        name, ok = QInputDialog.getText(self, "重命名歌单", "新名称：", text=old)
        name = (name or "").strip()
        if not ok or not name or name == old:
            return
        pls = dict(self.cfg.get("playlists", {}))
        pls[name] = pls.pop(old)
        self.cfg["playlists"] = pls
        if self.cfg.get("active_list") == old:
            self.cfg["active_list"] = name
        self._persist()
        self._rebuild_view()

    def _del_list(self, name: str) -> None:
        pls = dict(self.cfg.get("playlists", {}))
        pls.pop(name, None)
        self.cfg["playlists"] = pls
        if self.cfg.get("active_list") == name:
            self.cfg["active_list"] = ""
        self._persist()
        self._rebuild_view()

    def _add_to_list(self, name: str, paths: List[str]) -> None:
        pls = dict(self.cfg.get("playlists", {}))
        cur = list(pls.get(name, []))
        for p in paths:
            if p not in cur:
                cur.append(p)
        pls[name] = cur
        self.cfg["playlists"] = pls
        self._persist()
        if self.cfg.get("active_list") == name:
            self._rebuild_view()

    def _remove_from_list(self, name: str, paths: List[str]) -> None:
        pls = dict(self.cfg.get("playlists", {}))
        pls[name] = [p for p in pls.get(name, []) if p not in set(paths)]
        self.cfg["playlists"] = pls
        self._persist()
        if self.cfg.get("active_list") == name:
            self._rebuild_view()

    # ---------- Track Context Menu ----------

    def _list_menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if not it:
            return
        i = self.list.row(it)
        if not (0 <= i < len(self.files)):
            return
        p = self.files[i]
        is_fav = p in (self.cfg.get("favorites") or [])
        m = QMenu(self)
        m.addAction("▶ 播放", lambda: self._switch_track(i))
        m.addAction("★ 取消收藏" if is_fav else "☆ 收藏", lambda: self.toggle_fav(p))
        pls = self.cfg.get("playlists", {})
        act = self.cfg.get("active_list", "")
        sub = m.addMenu("加入歌单")
        if not pls:
            a = sub.addAction("（还没有歌单，先在底部建一个）")
            a.setEnabled(False)
        for name in pls:
            sub.addAction(name, lambda _=False, n=name, x=p: self._add_to_list(n, [x]))
        if act:
            m.addAction(f"从「{act}」移除", lambda: self._remove_from_list(act, [p]))
        m.addSeparator()
        m.addAction("在文件夹中显示", lambda: reveal_in_file_manager(p))
        m.addAction("只播放此文件夹", lambda: self._only_folder(p))
        ab = m.addMenu("A-B 段落循环")
        ab.addAction(f"设为 A 点（当前 {format_ms(self.player.position())}）", self._set_ab_a)
        ab.addAction(f"设为 B 点（当前 {format_ms(self.player.position())}）", self._set_ab_b)
        if self._ab_a is not None:
            ab.addAction("取消 A-B", self._clear_ab)
        ab.addAction("保存为 A-B 书签…", self._save_ab_bookmark)
        books = self.cfg.get("ab_bookmarks") or []
        if books:
            bk = m.addMenu("A-B 书签（应用）")
            for b in books:
                bk.addAction(
                    b.get("name") or "?",
                    lambda _=False, x=b: self._apply_ab_bookmark(x),
                )
        m.addSeparator()
        saved = (self.cfg.get("positions") or {}).get(p, 0)
        if saved:
            m.addAction(
                f"⏱ 上次听到 {format_ms(saved)}（双击继续）",
                lambda: self._switch_track(i),
            )
        m.addAction("⏱ 从头播放（忽略断点）", lambda: self._play_from_start(p))
        if saved:
            m.addAction(
                f"清除本曲记忆（{format_ms(saved)}）", lambda: self._clear_pos(p)
            )
        m.addSeparator()
        m.addAction("播放统计 TOP10", self._show_stats)
        m.addAction("导出歌单为 m3u…", lambda: self._export_playlist("m3u"))
        m.addAction("导入歌单（m3u/json）…", self._import_playlist)
        m.addSeparator()
        m.addAction("从列表移除（可恢复）", lambda: self._hide_file(p))
        m.exec(self.list.mapToGlobal(pos))

    def _set_ab_a(self) -> None:
        self._ab_a = self.player.position()
        self._ab_b = None
        self._refresh_ab_btn()
        self.lab_now.setText(f"A 点 = {format_ms(self._ab_a)}（再右键设 B 点）")

    def _set_ab_b(self) -> None:
        if self._ab_a is None:
            self._set_ab_a()
            return
        pos = self.player.position()
        if pos <= self._ab_a + 300:
            return
        self._ab_b = pos
        self._refresh_ab_btn()
        self.lab_now.setText(
            f"A-B 循环 {format_ms(self._ab_a)} → {format_ms(self._ab_b)}"
        )

    def _clear_ab(self) -> None:
        self._ab_a = self._ab_b = None
        self._refresh_ab_btn()

    def toggle_fav(self, p: str) -> None:
        favs = list(self.cfg.get("favorites", []))
        if p in favs:
            favs.remove(p)
        else:
            favs.append(p)
        self.cfg["favorites"] = favs
        self._persist()
        self._rebuild_view()

    def _only_folder(self, p: str) -> None:
        root = self.root_of[self.files.index(p)] if p in self.files else None
        if root:
            self.rescan([root])

    def _hide_file(self, p: str) -> None:
        hidden = list(self.cfg.get("hidden", []))
        if p not in hidden:
            hidden.append(p)
        self.cfg["hidden"] = hidden
        self._persist()
        self._rows_all = [r for r in self._rows_all if r[0] != p]
        self._rebuild_view()
        self.setWindowTitle(f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首")

    # ---------- Drag & Drop ----------

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        dirs = [p for p in paths if os.path.isdir(p)]
        audios = [
            p
            for p in paths
            if os.path.isfile(p) and os.path.splitext(p)[1].lower() in AUDIO_EXTS
        ]
        if dirs:
            folders = list(self.cfg.get("folders", []))
            for d in dirs:
                if d not in folders:
                    folders.append(d)
            self.rescan(folders)
            return
        if audios:
            p = audios[0]
            if p in self.files:
                self._switch_track(self.files.index(p))
            else:
                self.files.append(p)
                self.durs.append(probe_duration_ms(p))
                self.root_of.append(os.path.dirname(p))
                self._refresh_items()
                self._switch_track(len(self.files) - 1)

    # ---------- Mini Mode ----------

    def set_mini(self, on: bool, persist: bool = True) -> None:
        on = bool(on)
        if on == self._mini_on:
            return
        self._mini_on = on
        if on:
            if persist:
                self.cfg["geometry"] = bytes(self.saveGeometry()).hex()
            self.w_top.hide()
            self.list.hide()
            self.w_foot.hide()
            self.btn_expand.show()
            self.resize(max(self.width(), 400), 152)
        else:
            if persist:
                self.cfg["mini_geom"] = bytes(self.saveGeometry()).hex()
            self.w_top.show()
            self.list.show()
            self.w_foot.show()
            self.btn_expand.hide()
            g = self.cfg.get("geometry")
            try:
                if g:
                    self.restoreGeometry(bytes.fromhex(g))
                else:
                    self.resize(470, 720)
            except Exception:
                self.resize(470, 720)
        if persist:
            self.cfg["mini"] = on
            self._persist()

    # ---------- Playback & Fade ----------

    def _target_vol(self) -> float:
        return max(0.0, min(1.0, int(self.cfg.get("volume", 70)) / 100.0))

    def _stop_fade(self) -> None:
        if self._fade_timer:
            self._fade_timer.stop()
            self._fade_timer = None
        self._fade_cb = None

    def _start_fade(self, target: float, ms: int = 200, on_done=None) -> None:
        self._stop_fade()
        self._fade_from = self.audio.volume()
        self._fade_to = max(0.0, min(1.0, float(target)))
        self._fade_steps = max(1, int(ms / 20))
        self._fade_i = 0
        self._fade_cb = on_done
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(20)
        self._fade_timer.timeout.connect(self._fade_tick)
        self._fade_timer.start()

    def _fade_tick(self) -> None:
        self._fade_i += 1
        k = self._fade_i / self._fade_steps
        self.audio.setVolume(self._fade_from + (self._fade_to - self._fade_from) * k)
        if self._fade_i >= self._fade_steps:
            self.audio.setVolume(self._fade_to)
            cb = self._fade_cb
            self._stop_fade()
            if cb:
                cb()

    def _load(
        self, i: int, pos_ms: int = 0, autoplay: bool = False, resume: bool = True
    ) -> None:
        if i < 0 or i >= len(self.files):
            return
        prev = self.files[self.cur] if 0 <= self.cur < len(self.files) else ""
        if prev and prev != self.files[i]:
            self._save_pos()
        self.cur = i
        p = self.files[i]
        self._resume_from = 0
        if pos_ms <= 0 and resume:
            got = int((self.cfg.get("positions") or {}).get(p, 0) or 0)
            if got > 2000:
                total = self.durs[i] if i < len(self.durs) else 0
                if not total or got < total - 3000:
                    pos_ms = got
                    self._resume_from = got
        elif pos_ms > 0:
            self._resume_from = pos_ms
        self.player.setSource(QUrl.fromLocalFile(p))
        self._pending_seek = int(pos_ms) if pos_ms > 0 else 0
        self.list.setCurrentRow(i)
        name = os.path.splitext(os.path.basename(p))[0]
        hint = f"　⏱ 续播 {format_ms(self._resume_from)}" if self._resume_from else ""
        self.lab_now.setText(("播放中：" if autoplay else "已加载：") + name + hint)
        self.tray.setToolTip(f"{APP_DISPLAY_NAME} · {name}")
        self.act_now.setText(f"♪ {name}")
        self._ab_a = self._ab_b = None
        self._refresh_ab_btn()
        self._cur_name = name
        try:
            self.voice.set_now_playing(name, bool(autoplay))
        except Exception:
            pass
        if autoplay:
            self.audio.setVolume(0.0)
            self.player.play()
            self._start_fade(self._target_vol(), 220)
            try:
                stats.record(
                    p,
                    self.durs[i] if i < len(self.durs) else 0,
                    config_dir=self.config_dir,
                )
            except Exception:
                pass

    def _switch_track(self, i: int, pos: int = 0, resume: bool = True) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._start_fade(0.0, 130, lambda: self._load(i, pos, True, resume))
        else:
            self._load(i, pos, True, resume)

    def _play_from_start(self, p: str) -> None:
        if p in self.files:
            self._clear_pos(p)
            self._switch_track(self.files.index(p), 0, resume=False)

    def _on_double_click(self, item: QListWidgetItem) -> None:
        i = self.list.row(item)
        if 0 <= i < len(self.files):
            self._switch_track(i)

    def toggle_play(self) -> None:
        st = self.player.playbackState()
        if st == QMediaPlayer.PlaybackState.PlayingState:
            self._start_fade(
                0.0,
                160,
                lambda: (
                    self.player.pause(),
                    self.audio.setVolume(self._target_vol()),
                ),
            )
        else:
            if self.cur < 0 and self.files:
                self._load(0, 0, autoplay=True)
            elif self.cur >= 0:
                self.audio.setVolume(0.0)
                self.player.play()
                self._start_fade(self._target_vol(), 200)

    def next(self) -> None:
        self._step(1)

    def prev(self) -> None:
        if self.player.position() > 3000 and self.cur >= 0:
            self.player.setPosition(0)
            return
        self._step(-1)

    def _step(self, delta: int) -> None:
        if not self.files:
            return
        allowed = self._allowed_indices()
        if not allowed:
            self.player.pause()
            self.lab_now.setText("没有勾选任何歌曲（在歌单里勾选要听的）")
            return
        idx = next_index(
            self.files,
            self.cur,
            delta,
            mode=int(self.cfg.get("mode", 1)),
            unchecked=self.cfg.get("unchecked", []),
        )
        if 0 <= idx < len(self.files):
            self._switch_track(idx)

    def cycle_mode(self) -> None:
        self.cfg["mode"] = (int(self.cfg.get("mode", 1)) + 1) % len(MODES)
        self._persist()
        t = THEMES[self._theme or "light"]
        icon, text = MODES[self.cfg["mode"]]
        self.btn_mode.setIcon(make_icon(icon, 24, t["fg"]))
        self.btn_mode.setText(text)
        self.btn_mode.setToolTip("播放模式：" + text)

    def _vol_changed(self, v: int) -> None:
        self._stop_fade()
        self.cfg["volume"] = v
        self.audio.setVolume(v / 100.0)
        t = THEMES[self._theme or "light"]
        self.btn_mute.setIcon(make_icon("volume" if v > 0 else "mute", 24, t["fg"], 1.5))

    def toggle_mute(self) -> None:
        v = self.slider_vol.value()
        if v > 0:
            self._last_vol = v
            self.slider_vol.setValue(0)
        else:
            self.slider_vol.setValue(getattr(self, "_last_vol", 70))

    # ---------- A-B Loop & Order Shuffle ----------

    def toggle_ab(self) -> None:
        pos = self.player.position()
        if self._ab_a is None:
            self._ab_a = pos
        elif self._ab_b is None:
            if pos > self._ab_a + 500:
                self._ab_b = pos
            else:
                self._ab_a = pos
        else:
            self._ab_a = self._ab_b = None
        self._refresh_ab_btn()

    def _refresh_ab_btn(self) -> None:
        btn = getattr(self, "btn_ab", None)
        if btn is None or self._theme is None:
            return
        t = THEMES[self._theme]
        if self._ab_a is None:
            btn.setIcon(make_icon("ab", 22, t["fg"], 1.5))
        else:
            btn.setIcon(make_icon("ab", 22, t["accent"], 1.8))

    def shuffle_order(self) -> None:
        if len(self.files) < 2:
            return
        order = list(self.files)
        random.shuffle(order)
        self.cfg["custom_order"] = order
        self._persist()
        self._rebuild_view()
        self.setWindowTitle(
            f"{APP_DISPLAY_NAME} {VERSION} · {len(self.files)} 首（勾选 {self._checked_count()}）"
        )

    def reset_order(self) -> None:
        self.cfg["custom_order"] = []
        self._persist()
        self._rebuild_view()

    def _shuffle_menu(self) -> None:
        m = QMenu(self)
        m.addAction("重新打乱", self.shuffle_order)
        m.addAction("恢复默认排序", self.reset_order)
        m.exec(
            self.btn_shuffle_order.mapToGlobal(
                self.btn_shuffle_order.rect().bottomLeft()
            )
        )

    def _check_ab(self, pos: int) -> None:
        if self._ab_a is None or self._ab_b is None:
            return
        if time.time() - self._ab_guard < 0.4:
            return
        if pos >= self._ab_b - 30:
            self._ab_guard = time.time()
            self.player.setPosition(int(self._ab_a))

    # ---------- Sleep Timer ----------

    def _sleep_menu(self) -> None:
        m = QMenu(self)
        for mins in (15, 30, 60, 90, 120):
            m.addAction(f"{mins} 分钟后停止", lambda _=False, x=mins: self.set_sleep(x))
        if self._sleep_left > 0:
            m.addSeparator()
            m.addAction("取消定时", self.cancel_sleep)
        m.exec(self.btn_sleep.mapToGlobal(self.btn_sleep.rect().bottomLeft()))

    def set_sleep(self, minutes: int) -> None:
        self._sleep_left = int(minutes * 60)
        self._sleep_tick.start()
        self._refresh_sleep_btn()

    def cancel_sleep(self) -> None:
        self._sleep_left = 0
        self._sleep_tick.stop()
        self._refresh_sleep_btn()

    def _refresh_sleep_btn(self) -> None:
        if self._theme is None:
            return
        t = THEMES[self._theme]
        if self._sleep_left > 0:
            self.btn_sleep.setIcon(make_icon("clock", 22, t["accent"], 1.7))
            self.btn_sleep.setToolTip(
                f"定时关闭：剩余 {self._sleep_left // 60} 分 {self._sleep_left % 60} 秒"
            )
        else:
            self.btn_sleep.setIcon(make_icon("clock", 22, t["fg"], 1.5))
            self.btn_sleep.setToolTip("定时关闭（15/30/60/90/120 分钟）")

    def _sleep_tick_fn(self) -> None:
        if self._sleep_left <= 0:
            self._sleep_tick.stop()
            return
        self._sleep_left -= 1
        if self._sleep_left == 0:
            self._sleep_tick.stop()
            self._sleep_fire()
        elif self._sleep_left % 30 == 0:
            self._refresh_sleep_btn()

    def _sleep_fire(self) -> None:
        self._refresh_sleep_btn()
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._start_fade(
                0.0,
                1200,
                lambda: (
                    self.player.pause(),
                    self.audio.setVolume(self._target_vol()),
                ),
            )
        self.lab_now.setText("定时已触发，已停止播放")

    # ---------- Media Player Signals ----------

    def _on_position(self, pos: int) -> None:
        if not self._seeking:
            self.slider_seek.setValue(pos)
        self.lab_time.setText(f"{format_ms(pos)} / {format_ms(self.player.duration())}")
        self._check_ab(pos)
        if self._tb:
            d = self.player.duration()
            if d > 0:
                try:
                    self._tb.set_progress(pos, d)
                except Exception:
                    pass

    def _on_duration(self, d: int) -> None:
        self.slider_seek.setRange(0, int(d))

    def _on_media_status(self, st) -> None:
        if st == QMediaPlayer.MediaStatus.LoadedMedia and self._pending_seek > 0:
            pos, self._pending_seek = self._pending_seek, 0
            self.player.setPosition(int(pos))
        if st == QMediaPlayer.MediaStatus.EndOfMedia:
            if 0 <= self.cur < len(self.files):
                self._clear_pos(self.files[self.cur])
            if self._ab_a is not None and self._ab_b is not None:
                self.player.setPosition(int(self._ab_a))
                self.player.play()
                return
            mode = int(self.cfg.get("mode", 1))
            if mode == 2:
                self.player.setPosition(0)
                self.audio.setVolume(0.0)
                self.player.play()
                self._start_fade(self._target_vol(), 250)
            else:
                self.next()

    def _on_state(self, st) -> None:
        playing = st == QMediaPlayer.PlaybackState.PlayingState
        t = THEMES[self._theme or "light"]
        self.btn_play.setIcon(
            make_icon("pause" if playing else "play", 34, t["accent"], 1.6)
        )
        self.act_play.setText("暂停" if playing else "播放")
        try:
            if playing:
                self._pos_timer.start()
            else:
                self._pos_timer.stop()
                self._save_pos()
        except Exception:
            pass
        if 0 <= self.cur < len(self.files):
            name = os.path.splitext(os.path.basename(self.files[self.cur]))[0]
            if playing:
                hint = (
                    f"　⏱ 续播 {format_ms(self._resume_from)}"
                    if self._resume_from
                    else ""
                )
                self.lab_now.setText("播放中：" + name + hint)
            self.act_now.setText(("♪ " if playing else "❚❚ ") + name)
        self._update_thumb_buttons(playing)
        if self.cfg.get("listen_pause_on_play") and getattr(self, "voice", None):
            try:
                if playing and self.voice._rec_on:
                    self.voice.stop_auto()
                elif (
                    not playing
                    and self.cfg.get("auto_listen", False)
                    and not self.voice._rec_on
                ):
                    self.voice.start_auto()
            except Exception:
                pass
        if self._tb:
            try:
                self._tb.set_progress_state(2 if playing else 1)
            except Exception:
                pass

    def _seek_press(self) -> None:
        self._seeking = True

    def _seek_release(self) -> None:
        self._seeking = False
        self.player.setPosition(self.slider_seek.value())

    # ---------- Taskbar Thumbnails (Windows) ----------

    def init_taskbar_thumbs(self) -> None:
        if not IS_WINDOWS or self._tb_ready_tried:
            return
        self._tb_ready_tried = True
        try:
            self._tb = TaskbarThumbs(int(self.winId()))
            self._tb.add_buttons(make_thumb_buttons(playing=False))
            self._tb.set_tooltip(f"{APP_DISPLAY_NAME} {VERSION}")
            self._update_thumb_buttons(False)
        except Exception:
            self._tb = None

    def _update_thumb_buttons(self, playing: bool) -> None:
        if not self._tb:
            return
        try:
            self._tb.update_buttons(make_thumb_buttons(playing))
        except Exception:
            pass

    def on_thumb_click(self, bid: int) -> None:
        if bid == 1:
            self.prev()
        elif bid == 2:
            self.toggle_play()
        elif bid == 3:
            self.next()

    # ---------- Frameless Edge Resize ----------

    def _edge_at(self, pos) -> str:
        r = self.rect()
        x, y = pos.x(), pos.y()
        left, right = x <= self.EDGE, x >= r.width() - self.EDGE
        top, bottom = y <= self.EDGE, y >= r.height() - self.EDGE
        if top and left:
            return "tl"
        if top and right:
            return "tr"
        if bottom and left:
            return "bl"
        if bottom and right:
            return "br"
        if left:
            return "l"
        if right:
            return "r"
        if top:
            return "t"
        if bottom:
            return "b"
        return ""

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            edge = self._edge_at(e.position().toPoint())
            if edge:
                self._rs_edge = edge
                self._rs_start = e.globalPosition().toPoint()
                self._rs_geom = self.geometry()
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._rs_edge and (e.buttons() & Qt.MouseButton.LeftButton):
            self._do_resize(e.globalPosition().toPoint())
            e.accept()
            return
        if not self._rs_edge:
            edge = self._edge_at(e.position().toPoint())
            cur = {
                "l": Qt.CursorShape.SizeHorCursor,
                "r": Qt.CursorShape.SizeHorCursor,
                "t": Qt.CursorShape.SizeVerCursor,
                "b": Qt.CursorShape.SizeVerCursor,
                "tl": Qt.CursorShape.SizeFDiagCursor,
                "br": Qt.CursorShape.SizeFDiagCursor,
                "tr": Qt.CursorShape.SizeBDiagCursor,
                "bl": Qt.CursorShape.SizeBDiagCursor,
            }.get(edge, Qt.CursorShape.ArrowCursor)
            self.setCursor(cur)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self._rs_edge:
            self._rs_edge = ""
            self._rs_start = None
            self._rs_geom = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            e.accept()
            return
        self._snap_to_edge()
        super().mouseReleaseEvent(e)

    def _do_resize(self, gp) -> None:
        if not self._rs_start or not self._rs_geom:
            return
        dx = gp.x() - self._rs_start.x()
        dy = gp.y() - self._rs_start.y()
        g = self._rs_geom
        l, t, r, b = g.left(), g.top(), g.right(), g.bottom()
        mw, mh = self.minimumWidth(), self.minimumHeight()
        if "l" in self._rs_edge:
            l = min(l + dx, r - mw)
        if "r" in self._rs_edge:
            r = max(r + dx, l + mw)
        if "t" in self._rs_edge:
            t = min(t + dy, b - mh)
        if "b" in self._rs_edge:
            b = max(b + dy, t + mh)
        self.setGeometry(l, t, max(mw, r - l + 1), max(mh, b - t + 1))

    # ---------- Window Events & Position Persistence ----------

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if not self._hot_done:
            self._reg_hotkeys()
            self._hot_done = True
        QTimer.singleShot(120, self._apply_glass)
        QTimer.singleShot(600, self.init_taskbar_thumbs)

    def _reg_hotkeys(self) -> None:
        if not IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            for hid, (mod, vk) in self._hot_ids.items():
                register_hotkey(hwnd, hid, mod, vk)
        except Exception:
            pass

    def _unreg_hotkeys(self) -> None:
        if not IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            for hid in self._hot_ids:
                unregister_hotkey(hwnd, hid)
        except Exception:
            pass

    def closeEvent(self, e) -> None:
        if self._quit:
            e.accept()
            return
        e.ignore()
        self.hide()
        self._save_state()

    def _save_pos(self, persist: bool = True) -> None:
        try:
            if not (0 <= self.cur < len(self.files)):
                return
            p = self.files[self.cur]
            pos = int(self.player.position())
            total = int(self.player.duration() or 0)
            self.cfg["last_file"] = p
            if pos >= 0:
                self.cfg["last_pos_ms"] = pos
            if pos < 1500:
                if persist:
                    self._persist()
                return
            if total and pos > total - 3000:
                self._clear_pos(p, persist=False)
                self.cfg["last_pos_ms"] = 0
                if persist:
                    self._persist()
                return
            mp = dict(self.cfg.get("positions") or {})
            mp[p] = pos
            self.cfg["positions"] = mp
            if persist:
                self._persist()
        except Exception:
            pass

    def _clear_pos(self, p: str, persist: bool = True) -> None:
        try:
            mp = dict(self.cfg.get("positions") or {})
            if p and mp.pop(p, None) is not None:
                self.cfg["positions"] = mp
                if persist:
                    self._persist()
        except Exception:
            pass

    def _clear_all_pos(self) -> None:
        self.cfg["positions"] = {}
        self._persist()
        self.lab_now.setText("已清除全部播放断点")

    def _save_state(self) -> None:
        try:
            self._save_pos(persist=False)
            self.cfg["last_file"] = (
                self.files[self.cur] if 0 <= self.cur < len(self.files) else ""
            )
            self.cfg["last_pos_ms"] = int(self.player.position())
            self.cfg["volume"] = self.slider_vol.value()
            key = "mini_geom" if self._mini_on else "geometry"
            self.cfg[key] = bytes(self.saveGeometry()).hex()
            self._persist()
        except Exception:
            pass

    # ---------- Hotkeys & IPC ----------

    def on_hotkey(self, hid: int) -> None:
        if hid in (1, 11):
            self.toggle_play()
        elif hid in (2, 12):
            self.next()
        elif hid in (3, 13):
            self.prev()
        elif hid == 14:
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._start_fade(
                    0.0,
                    150,
                    lambda: (
                        self.player.pause(),
                        self.audio.setVolume(self._target_vol()),
                    ),
                )
        elif hid == 4:
            if self.isVisible():
                self._save_state()
                self.hide()
            else:
                self._show_win()
        elif hid == 5:
            if self.voice.isVisible():
                self.voice.hide()
            else:
                self._show_voice()

    def start_ipc(self) -> bool:
        self._ipc_server = IpcServer(
            self._ipc_dispatch, ipc_name=self._ipc_name, parent=self
        )
        return self._ipc_server.start()

    def _ipc_dispatch(self, cmd: str) -> Optional[str]:
        verb, arg = parse_ipc_command(cmd)
        if verb == "show":
            self._show_win()
            self.set_mini(False)
            return None
        if verb == "quit":
            self.real_quit()
            return None
        if verb == "toggle":
            self.toggle_play()
            return None
        if verb == "rec":
            self._show_voice()
            return "ok"
        if verb == "asr":
            self._show_voice()
            self.voice.ck_realtime.setChecked(True)
            if not self.voice._rec_on:
                self.voice._toggle_rec()
            return "ok"
        if verb == "cmd":
            return self.voice_command(arg) or "未识别指令"
        if verb == "play":
            return self.cmd_play(arg) or "nomatch"
        if verb == "next":
            self.next()
            return "ok"
        if verb == "prev":
            self.prev()
            return "ok"
        if verb in ("pause", "stop"):
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
            return "ok"
        if verb == "resume":
            if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
            return "ok"
        if verb == "vol":
            try:
                v = max(0, min(100, int(float(arg))))
                self.slider_vol.setValue(v)
                return f"vol {v}"
            except Exception:
                return "bad"
        if verb == "volup":
            return self.cmd_vol(5)
        if verb == "voldown":
            return self.cmd_vol(-5)
        if verb == "mute":
            self.toggle_mute()
            return "ok"
        if verb == "fav":
            return self.cmd_fav()
        if verb == "favplay":
            return self.cmd_favplay()
        if verb == "shuffle":
            return self.cmd_shuffle()
        if verb == "state":
            return json.dumps(self._ipc_state(), ensure_ascii=False)
        return None

    def _ipc_state(self) -> Dict[str, Any]:
        playing = (
            self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )
        name = self._track_name(self.cur)
        return {
            "ok": True,
            "playing": playing,
            "name": name,
            "vol": self.slider_vol.value(),
            "mode": self.cfg.get("mode", 1),
            "pos_ms": int(self.player.position()),
            "dur_ms": int(self.player.duration()),
            "files": len(self.files),
            "fav": len(self.cfg.get("favorites") or []),
            "rec": getattr(self.voice, "_rec_on", False),
            "mini": self._mini_on,
        }

    # ---------- Voice / Text Command Dispatcher ----------

    def voice_command(self, text: str) -> Optional[str]:
        rule = parse_voice_rule(text)
        if rule is None:
            if self._llm_parse(str(text or "")):
                return "正在理解…"
            return None

        action = rule["action"]
        if action == "play":
            kw = rule.get("keyword", "")
            r = self.cmd_play(kw)
            return r or (f"没找到“{kw}”" if kw else "音乐库是空的")
        if action == "play_similar":
            kw = self._ctx_keyword
            if kw:
                r = self.cmd_play(kw, avoid_current=True)
                return r or f"没有更多「{kw}」的歌了"
            self.next()
            return "下一首"
        if action == "next":
            self.next()
            return "下一首"
        if action == "prev":
            self.prev()
            return "上一首"
        if action == "pause":
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
                return "已暂停"
            return "当前未在播放"
        if action == "resume":
            if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.toggle_play()
                return "继续播放"
            return "正在播放中"
        if action == "volume_delta":
            return self.cmd_vol(int(rule["delta"]))
        if action == "volume_set":
            v = int(rule["value"])
            self.slider_vol.setValue(v)
            return f"音量 {v}"
        if action == "mute":
            self.toggle_mute()
            return "静音切换"
        if action == "fav":
            return self.cmd_fav()
        if action == "favplay":
            return self.cmd_favplay()
        if action == "shuffle":
            return self.cmd_shuffle()
        if action == "time_now":
            return datetime.datetime.now().strftime("现在 %H点%M分")
        if action == "date_now":
            w = "一二三四五六日"[datetime.datetime.now().weekday()]
            return datetime.datetime.now().strftime("今天 %Y年%m月%d日 星期") + w
        if action == "cycle_mode":
            self.cycle_mode()
            return "模式：" + MODES[int(self.cfg.get("mode", 1)) % len(MODES)][1]
        if action == "schedule":
            return self._schedule_min(int(rule["minutes"]), str(rule["kind"]))
        if action == "schedule_invalid":
            return "没听清时间"
        if action == "macro":
            mname = str(rule["name"])
            for sub_cmd in (self.cfg.get("macros") or {}).get(mname, []):
                self.voice_command(sub_cmd)
            return "睡前模式：音量调小 + 定时关闭 + 随机播放"
        if action == "tts_clipboard":
            txt = QGuiApplication.clipboard().text() or ""
            if not txt.strip():
                return "剪贴板是空的"
            self._tts_speak(txt[:500])
            return "正在朗读剪贴板"
        if action == "stats":
            return self._stats_text()
        if action == "quick_export":
            return self._quick_export()
        if action == "toggle_lang":
            self._toggle_lang()
            return "界面语言已切换"
        if action == "hint":
            return str(rule["message"])
        return None

    def _track_name(self, i: int) -> str:
        if 0 <= i < len(self.files):
            return os.path.splitext(os.path.basename(self.files[i]))[0]
        return ""

    def cmd_play(self, kw: str, avoid_current: bool = False) -> Optional[str]:
        if not self.files:
            return "音乐库是空的（先添加文件夹）"
        kw = (kw or "").strip()
        if not kw:
            allowed = self._allowed_indices()
            if not allowed:
                return "没有勾选任何歌曲"
            i = random.choice(allowed)
            self._switch_track(i)
            self._ctx_keyword = ""
            return f"随机播放：{self._track_name(i)}"
        k = kw.lower().replace(" ", "")
        hits = [
            i for i, p in enumerate(self.files) if pinyin.match(kw, os.path.basename(p))
        ]
        if not hits:
            hits = [
                i
                for i, p in enumerate(self.files)
                if k in os.path.basename(p).lower().replace(" ", "")
            ]
        if not hits:
            return None
        self._ctx_keyword = kw
        cur_path = self.files[self.cur] if 0 <= self.cur < len(self.files) else None
        if avoid_current and len(hits) > 1:
            hits = [i for i in hits if self.files[i] != cur_path] or hits
        i = hits[0] if not avoid_current else random.choice(hits)
        self._switch_track(i)
        return f"正在播放：{self._track_name(i)}"

    def cmd_vol(self, delta: int) -> str:
        v = max(0, min(100, self.slider_vol.value() + delta))
        self.slider_vol.setValue(v)
        return f"音量 {v}"

    def cmd_fav(self) -> str:
        if not (0 <= self.cur < len(self.files)):
            return "没有正在播放的歌曲"
        p = self.files[self.cur]
        self.toggle_fav(p)
        on = p in (self.cfg.get("favorites") or [])
        return ("已收藏：" if on else "已取消收藏：") + self._track_name(self.cur)

    def cmd_favplay(self) -> str:
        favs = [p for p in (self.cfg.get("favorites") or []) if os.path.isfile(p)]
        if not favs:
            return "收藏夹是空的（先说“这首好听”）"
        p = random.choice(favs)
        if p in self.files:
            self._switch_track(self.files.index(p))
        else:
            self._play_path(p)
        return f"播放收藏：{os.path.splitext(os.path.basename(p))[0]}"

    def cmd_shuffle(self) -> str:
        if not self.files:
            return "音乐库是空的"
        self.cfg["mode"] = 3
        self._persist()
        icon, text = MODES[3]
        t = THEMES[self._theme or "light"]
        self.btn_mode.setIcon(make_icon(icon, 24, t["fg"]))
        self.btn_mode.setText(text)
        allowed = self._allowed_indices()
        if allowed:
            self._switch_track(random.choice(allowed))
            return f"随机播放：{self._track_name(self.cur)}"
        return "没有勾选任何歌曲"

    def _play_path(self, p: str) -> None:
        self.player.setSource(QUrl.fromLocalFile(p))
        self.audio.setVolume(self._target_vol())
        self.player.play()
        name = os.path.splitext(os.path.basename(p))[0]
        self.lab_now.setText("播放中：" + name)
        self.tray.setToolTip(f"{APP_DISPLAY_NAME} · {name}")
        self.act_now.setText(f"♪ {name}")
        self._ab_a = self._ab_b = None
        self._refresh_ab_btn()

    def _start_resident_listen(self) -> None:
        try:
            self.voice.start_auto()
            self._voice_log("· 语音常驻监听已启动")
        except Exception as exc:
            self._voice_log(f"× 常驻监听启动失败: {exc}")

    def _show_voice(self) -> None:
        try:
            self.voice._apply_theme(self._theme or "dark")
        except Exception:
            pass
        self.voice.show()
        self.voice.raise_()

    def demo_state(self) -> None:
        """Populate a deterministic visual state for screenshot smoke tests."""
        if self.files:
            i = max(0, self.cur)
            p = self.files[i]
            name = os.path.splitext(os.path.basename(p))[0]
            self.lab_now.setText("播放中：" + name)
            self.tray.setToolTip(f"{APP_DISPLAY_NAME} · {name}")
            self.act_now.setText("♪ " + name)
            d = self.durs[i] if i < len(self.durs) and self.durs[i] else 0
            if d:
                self.slider_seek.setRange(0, int(d))
                self.slider_seek.setValue(int(d * 0.42))
                self.lab_time.setText(f"{format_ms(d * 0.42)} / {format_ms(d)}")
            self.btn_play.setIcon(
                make_icon("pause", 34, THEMES[self._theme or "light"]["accent"], 1.6)
            )
            self._ab_a, self._ab_b = int(d * 0.3), int(d * 0.6)
            self._refresh_ab_btn()
            self.set_sleep(60)
            self._sleep_left = 42 * 60
