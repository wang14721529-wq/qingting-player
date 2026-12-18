# -*- coding: utf-8 -*-
"""Vector icons drawn purely with ``QPainter`` (zero external image assets)."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

BASE = 24.0


def _ln(p: QPainter, x1: float, y1: float, x2: float, y2: float) -> None:
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _play(p: QPainter) -> None:
    path = QPainterPath()
    path.moveTo(9.0, 6.5)
    path.lineTo(19.0, 12.0)
    path.lineTo(9.0, 17.5)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))


def _pause(p: QPainter) -> None:
    _ln(p, 9.5, 6.0, 9.5, 18.0)
    _ln(p, 14.5, 6.0, 14.5, 18.0)


def _prev(p: QPainter) -> None:
    _ln(p, 7.0, 6.0, 7.0, 18.0)
    path = QPainterPath()
    path.moveTo(17.0, 6.0)
    path.lineTo(17.0, 18.0)
    path.lineTo(10.0, 12.0)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))


def _next(p: QPainter) -> None:
    _ln(p, 17.0, 6.0, 17.0, 18.0)
    path = QPainterPath()
    path.moveTo(7.0, 6.0)
    path.lineTo(7.0, 18.0)
    path.lineTo(14.0, 12.0)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))


def _loop(p: QPainter) -> None:
    p.drawArc(QRectF(6, 6, 12, 12), 40 * 16, 290 * 16)
    path = QPainterPath()
    path.moveTo(17.5, 5.5)
    path.lineTo(19.5, 9.5)
    path.lineTo(15.0, 10.0)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))


def _loop1(p: QPainter) -> None:
    _loop(p)
    p.drawText(QRectF(6, 6, 12, 12), Qt.AlignmentFlag.AlignCenter, "1")


def _shuffle(p: QPainter) -> None:
    _ln(p, 4.0, 18.0, 8.5, 18.0)
    path = QPainterPath()
    path.moveTo(8.5, 18.0)
    path.cubicTo(13.0, 18.0, 13.0, 6.0, 20.0, 6.0)
    p.drawPath(path)
    _ln(p, 4.0, 6.0, 8.5, 6.0)
    path2 = QPainterPath()
    path2.moveTo(8.5, 6.0)
    path2.cubicTo(13.0, 6.0, 13.0, 18.0, 20.0, 18.0)
    p.drawPath(path2)
    for cx, cy, dx, dy in [(20.0, 6.0, -1.2, 2.6), (20.0, 18.0, -1.2, -2.6)]:
        arr = QPainterPath()
        arr.moveTo(cx, cy)
        arr.lineTo(cx + 3.2, cy + dy)
        arr.lineTo(cx + dx, cy + dy + 1.6)
        arr.closeSubpath()
        p.fillPath(arr, QBrush(p.pen().color()))


def _order(p: QPainter) -> None:
    _ln(p, 4.0, 8.0, 17.0, 8.0)
    a = QPainterPath()
    a.moveTo(17.0, 8.0)
    a.lineTo(14.0, 5.6)
    a.lineTo(14.0, 10.4)
    a.closeSubpath()
    p.fillPath(a, QBrush(p.pen().color()))
    _ln(p, 4.0, 16.0, 13.0, 16.0)
    b = QPainterPath()
    b.moveTo(13.0, 16.0)
    b.lineTo(10.0, 13.6)
    b.lineTo(10.0, 18.4)
    b.closeSubpath()
    p.fillPath(b, QBrush(p.pen().color()))


def _folder(p: QPainter) -> None:
    _ln(p, 3.0, 7.5, 9.0, 7.5)
    _ln(p, 9.0, 7.5, 11.0, 5.5)
    _ln(p, 11.0, 5.5, 21.0, 5.5)
    _ln(p, 21.0, 5.5, 21.0, 18.5)
    _ln(p, 21.0, 18.5, 3.0, 18.5)
    _ln(p, 3.0, 18.5, 3.0, 7.5)


def _search(p: QPainter) -> None:
    p.drawEllipse(QRectF(4.5, 4.5, 11, 11))
    _ln(p, 13.5, 13.5, 19.5, 19.5)


def _volume(p: QPainter) -> None:
    path = QPainterPath()
    path.moveTo(4.0, 9.0)
    path.lineTo(7.5, 9.0)
    path.lineTo(11.5, 5.0)
    path.lineTo(11.5, 19.0)
    path.lineTo(7.5, 15.0)
    path.lineTo(4.0, 15.0)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))
    p.drawArc(QRectF(13, 8, 5, 8), -50 * 16, 100 * 16)
    p.drawArc(QRectF(16, 5.5, 5, 13), -50 * 16, 100 * 16)


def _mute(p: QPainter) -> None:
    path = QPainterPath()
    path.moveTo(4.0, 9.0)
    path.lineTo(7.5, 9.0)
    path.lineTo(11.5, 5.0)
    path.lineTo(11.5, 19.0)
    path.lineTo(7.5, 15.0)
    path.lineTo(4.0, 15.0)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))
    _ln(p, 14.5, 9.5, 20.0, 15.0)
    _ln(p, 20.0, 9.5, 14.5, 15.0)


def _note(p: QPainter) -> None:
    p.drawEllipse(QRectF(4.5, 14.5, 6, 5))
    _ln(p, 9.8, 15.5, 9.8, 4.5)
    path = QPainterPath()
    path.moveTo(9.8, 4.5)
    path.quadTo(16.0, 5.5, 17.0, 10.0)
    path.lineTo(17.0, 12.5)
    path.lineTo(9.8, 9.5)
    p.drawPath(path)


def _note2(p: QPainter) -> None:
    p.drawEllipse(QRectF(3.5, 13.5, 6, 5))
    _ln(p, 9.0, 14.5, 9.0, 4.0)
    path = QPainterPath()
    path.moveTo(9.0, 4.0)
    path.quadTo(15.5, 5.0, 16.5, 9.5)
    path.lineTo(16.5, 11.5)
    path.lineTo(9.0, 8.5)
    p.drawPath(path)
    p.drawEllipse(QRectF(13.5, 15.5, 6, 5))
    _ln(p, 19.0, 16.5, 19.0, 6.5)
    _ln(p, 16.5, 9.5, 19.0, 6.5)


def _power(p: QPainter) -> None:
    p.drawArc(QRectF(6, 6, 12, 12), 45 * 16, 270 * 16)
    _ln(p, 12.0, 3.0, 12.0, 9.5)


def _exit(p: QPainter) -> None:
    _ln(p, 4.0, 4.0, 4.0, 20.0)
    _ln(p, 4.0, 4.0, 10.0, 4.0)
    _ln(p, 10.0, 4.0, 10.0, 20.0)
    _ln(p, 4.0, 20.0, 10.0, 20.0)
    _ln(p, 12.5, 12.0, 20.0, 12.0)
    a = QPainterPath()
    a.moveTo(17.5, 8.5)
    a.lineTo(21.0, 12.0)
    a.lineTo(17.5, 15.5)
    a.closeSubpath()
    p.fillPath(a, QBrush(p.pen().color()))


def _window(p: QPainter) -> None:
    p.drawRect(QRectF(4.5, 5.0, 15, 12))
    _ln(p, 4.5, 9.0, 19.5, 9.0)
    _ln(p, 8.0, 20.5, 16.0, 20.5)


def _star_path() -> QPainterPath:
    cx, cy, R, r = 12.0, 12.6, 8.6, 3.7
    path = QPainterPath()
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = R if i % 2 == 0 else r
        x, y = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    return path


def _star(p: QPainter) -> None:
    p.fillPath(_star_path(), QBrush(p.pen().color()))


def _star_o(p: QPainter) -> None:
    p.drawPath(_star_path())


def _clock(p: QPainter) -> None:
    p.drawEllipse(QRectF(3.5, 4.0, 17, 17))
    _ln(p, 12.0, 8.0, 12.0, 13.0)
    _ln(p, 12.0, 13.0, 15.5, 15.0)


def _sun(p: QPainter) -> None:
    p.drawEllipse(QRectF(8.5, 8.5, 7, 7))
    for i in range(8):
        ang = i * math.pi / 4
        x1, y1 = 12 + 8.6 * math.cos(ang), 12 + 8.6 * math.sin(ang)
        x2, y2 = 12 + 10.8 * math.cos(ang), 12 + 10.8 * math.sin(ang)
        _ln(p, x1, y1, x2, y2)


def _moon(p: QPainter) -> None:
    outer = QPainterPath()
    outer.addEllipse(QRectF(5.5, 3.0, 15.5, 15.5))
    inner = QPainterPath()
    inner.addEllipse(QRectF(10.5, 0.8, 13.5, 13.5))
    p.fillPath(outer.subtracted(inner), QBrush(p.pen().color()))


def _ab(p: QPainter) -> None:
    f = QFont("Segoe UI", 7)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(2.0, 7.5, 7.5, 10.0), Qt.AlignmentFlag.AlignCenter, "A")
    p.drawText(QRectF(14.5, 7.5, 7.5, 10.0), Qt.AlignmentFlag.AlignCenter, "B")
    _ln(p, 10.2, 12.3, 13.8, 12.3)
    a = QPainterPath()
    a.moveTo(10.9, 9.9)
    a.lineTo(9.6, 12.3)
    a.lineTo(10.9, 14.7)
    p.drawPath(a)
    b = QPainterPath()
    b.moveTo(13.1, 9.9)
    b.lineTo(14.4, 12.3)
    b.lineTo(13.1, 14.7)
    p.drawPath(b)


def _mini(p: QPainter) -> None:
    a = QPainterPath()
    a.moveTo(7.0, 7.5)
    a.lineTo(12.0, 12.5)
    a.lineTo(17.0, 7.5)
    p.drawPath(a)
    _ln(p, 5.0, 16.5, 19.0, 16.5)


def _expand(p: QPainter) -> None:
    a = QPainterPath()
    a.moveTo(7.0, 13.5)
    a.lineTo(12.0, 8.5)
    a.lineTo(17.0, 13.5)
    p.drawPath(a)
    _ln(p, 5.0, 18.0, 19.0, 18.0)


def _pin(p: QPainter) -> None:
    path = QPainterPath()
    path.moveTo(9.0, 3.5)
    path.lineTo(15.0, 3.5)
    path.lineTo(15.0, 5.5)
    path.lineTo(16.2, 8.5)
    path.lineTo(17.5, 9.8)
    path.lineTo(17.5, 11.5)
    path.lineTo(6.5, 11.5)
    path.lineTo(6.5, 9.8)
    path.lineTo(7.8, 8.5)
    path.lineTo(9.0, 5.5)
    path.closeSubpath()
    p.fillPath(path, QBrush(p.pen().color()))
    _ln(p, 12.0, 11.5, 12.0, 20.0)


def _minimize(p: QPainter) -> None:
    _ln(p, 5.0, 12.0, 19.0, 12.0)


def _close(p: QPainter) -> None:
    _ln(p, 6.5, 6.5, 17.5, 17.5)
    _ln(p, 17.5, 6.5, 6.5, 17.5)


def _list(p: QPainter) -> None:
    for y in (6.5, 12.0, 17.5):
        p.drawEllipse(QRectF(4.0, y - 1.1, 2.2, 2.2))
        _ln(p, 9.0, y, 19.5, y)


def _check(p: QPainter) -> None:
    a = QPainterPath()
    a.moveTo(5.0, 12.5)
    a.lineTo(10.0, 17.5)
    a.lineTo(19.0, 6.5)
    p.drawPath(a)


def _dice(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 3.5, 3.5)
    for cx, cy in [
        (8.4, 8.4),
        (15.6, 8.4),
        (12.0, 12.0),
        (8.4, 15.6),
        (15.6, 15.6),
    ]:
        p.drawEllipse(QRectF(cx - 1.15, cy - 1.15, 2.3, 2.3))


PAINTERS = {
    "play": _play,
    "pause": _pause,
    "prev": _prev,
    "next": _next,
    "loop": _loop,
    "loop1": _loop1,
    "shuffle": _shuffle,
    "order": _order,
    "folder": _folder,
    "search": _search,
    "volume": _volume,
    "mute": _mute,
    "note": _note,
    "note2": _note2,
    "power": _power,
    "exit": _exit,
    "window": _window,
    "star": _star,
    "star_o": _star_o,
    "clock": _clock,
    "sun": _sun,
    "moon": _moon,
    "ab": _ab,
    "mini": _mini,
    "expand": _expand,
    "pin": _pin,
    "minimize": _minimize,
    "close": _close,
    "list": _list,
    "check": _check,
    "dice": _dice,
}


def draw_icon(
    painter: QPainter,
    name: str,
    rect: QRectF,
    color: str = "#3C3C3C",
    stroke: float = 1.55,
) -> None:
    fn = PAINTERS.get(name)
    if not fn:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.left(), rect.top())
    scale = min(rect.width(), rect.height()) / BASE
    painter.scale(scale, scale)
    pen = QPen(
        QColor(color),
        stroke,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    fn(painter)
    painter.restore()


_ICON_CACHE = {}
_ICON_CACHE_MAX = 96


def _pixmap_canvas(size: int, dpr: float) -> QPixmap:
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)
    return px


def make_icon(
    name: str,
    size: int = 24,
    color: str = "#3C3C3C",
    stroke: float = 1.55,
    dpr: float = 1.0,
) -> QIcon:
    """Create a vector ``QIcon`` with an LRU cache."""
    key = (name, size, color, stroke, dpr)
    ico = _ICON_CACHE.get(key)
    if ico is not None:
        _ICON_CACHE.pop(key, None)
        _ICON_CACHE[key] = ico
        return ico
    px = _pixmap_canvas(size, dpr)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw_icon(
        p, name, QRectF(0, 0, px.width() / dpr, px.height() / dpr), color, stroke
    )
    p.end()
    ico = QIcon(px)
    if len(_ICON_CACHE) >= _ICON_CACHE_MAX:
        _ICON_CACHE.pop(next(iter(_ICON_CACHE)), None)
    _ICON_CACHE[key] = ico
    return ico


def make_app_icon(size: int = 64) -> QIcon:
    """Render the Qingting blue gradient rounded-square app icon."""
    px = _pixmap_canvas(size, 1.0)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    m = max(0.5, size * 0.02)
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    path = QPainterPath()
    path.addRoundedRect(r, size * 0.225, size * 0.225)
    grad = QLinearGradient(0, 0, size * 0.3, size)
    grad.setColorAt(0.0, QColor("#5B9DF0"))
    grad.setColorAt(0.55, QColor("#3D7FE8"))
    grad.setColorAt(1.0, QColor("#2A5FC8"))
    p.fillPath(path, QBrush(grad))
    p.save()
    p.setClipPath(path)
    hi = QPainterPath()
    hi.addRoundedRect(
        QRectF(m, m, size - 2 * m, (size - 2 * m) * 0.5),
        size * 0.225,
        size * 0.225,
    )
    p.fillPath(hi, QBrush(QColor(255, 255, 255, 28)))
    p.restore()
    name = "note" if size <= 32 else "note2"
    pad = size * 0.185
    draw_icon(
        p, name, QRectF(pad, pad, size - 2 * pad, size - 2 * pad), "#FFFFFF", 1.7
    )
    p.end()
    return QIcon(px)
