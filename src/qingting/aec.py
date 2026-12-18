# -*- coding: utf-8 -*-
"""Optional microphone Acoustic Echo Cancellation (NLMS + WASAPI loopback).

Optional dependencies: ``numpy`` and ``soundcard``. When either is unavailable,
``make_aec()`` cleanly returns ``None`` and recording proceeds unfiltered.
"""

from __future__ import annotations

import collections
import threading
from typing import Any, Callable, Dict, Optional

from PyQt6.QtCore import QThread, pyqtSignal

try:
    import numpy as np

    _HAS_NP = True
except Exception:
    np = None  # type: ignore[assignment]
    _HAS_NP = False

try:
    import soundcard as _sc

    _HAS_SC = True
except Exception:
    _sc = None
    _HAS_SC = False

RATE = 16000
LOOP_RATE = 48000


class LoopbackThread(QThread):
    """Capture speaker output via loopback as the echo reference signal."""

    sig_state = pyqtSignal(str)

    def __init__(self, device_name: str = "") -> None:
        super().__init__()
        self.device_name = str(device_name or "").strip()
        self.buf = collections.deque(maxlen=RATE * 2)
        self._running = False
        self.ok = False
        self._rec = None
        self.speaker_name = ""
        self.last_error = ""

    def run(self) -> None:
        if not (_HAS_SC and _HAS_NP):
            self.sig_state.emit("回声消除：缺少 soundcard 或 numpy，已停用")
            return
        try:
            sp = self._pick()
        except Exception as exc:
            self.last_error = repr(exc)
            self.sig_state.emit(f"回声消除：找不到音响设备（{exc}）")
            return
        try:
            mic = _sc.get_microphone(id=str(sp.id), include_loopback=True)
            rec_cm = mic.recorder(samplerate=LOOP_RATE, channels=1)
        except Exception as exc:
            self.last_error = "open: " + repr(exc)
            self.sig_state.emit(f"回声消除：环回打开失败（{exc}）")
            return
        self.ok = True
        self._running = True
        self.speaker_name = str(sp.name)
        self.sig_state.emit(f"回声消除：已监听音响「{sp.name[:24]}」")
        try:
            with rec_cm as rec:
                self._rec = rec
                while self._running:
                    try:
                        data = rec.record(numframes=1024)
                        mono = data[:, 0] if data.ndim > 1 else data
                        ds = self._downsample(mono)
                        self.buf.extend(ds.tolist())
                    except Exception as exc:
                        self.last_error = "record: " + repr(exc)
                        break
        except Exception as exc:
            self.last_error = "ctx: " + repr(exc)
            self.sig_state.emit(f"回声消除：环回打开失败（{exc}）")
        try:
            if self._rec is not None:
                self._rec.close()
        except Exception:
            pass

    def _pick(self):
        cands = []
        try:
            cands = list(_sc.all_speakers())
        except Exception:
            cands = []
        if self.device_name:
            for sp in cands:
                if self.device_name.lower() in sp.name.lower():
                    return sp
        if cands:
            return cands[0]
        return _sc.default_speaker()

    @staticmethod
    def _downsample(x):
        n = (len(x) // 3) * 3
        if n <= 0:
            return np.zeros(0, dtype=np.float32)
        return x[:n].reshape(-1, 3).mean(axis=1).astype(np.float32)

    def stop(self) -> None:
        self._running = False


class EchoCanceller:
    """Normalized block-LMS echo canceller operating on 16 kHz mono PCM16 frames."""

    TAPS = 1024
    SEARCH = 4096
    REF_FLOOR = 0.02

    def __init__(self, loopback: Optional[LoopbackThread] = None, strength: float = 0.9) -> None:
        if not _HAS_NP:
            raise RuntimeError("numpy is required for EchoCanceller")
        self.loopback = loopback
        self.mu = float(max(0.05, min(1.0, strength)))
        self.w = np.zeros(self.TAPS, dtype=np.float32)
        self._lag: Optional[int] = None
        self._lag_count = 0
        self._passed = 0
        self._filtered = 0

    @property
    def ready(self) -> bool:
        return bool(self.loopback and self.loopback.ok and self.loopback.isRunning())

    def _reference(self, n: int):
        if not self.loopback or not self.loopback.buf:
            return np.zeros(n, dtype=np.float32)
        b = self.loopback.buf
        if len(b) < n:
            pad = np.zeros(n - len(b), dtype=np.float32)
            return np.concatenate([pad, np.asarray(b, dtype=np.float32)])
        return np.asarray(list(b)[-n:], dtype=np.float32)

    def process(self, pcm16_bytes: bytes) -> bytes:
        """Filter 16 kHz mono int16 PCM bytes using the speaker loopback reference."""
        d = np.frombuffer(pcm16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if not self.ready:
            return pcm16_bytes
        ref = self._reference(len(d) + self.SEARCH + self.TAPS)
        if len(ref) == 0 or float(np.sqrt((ref * ref).mean())) < self.REF_FLOOR:
            self._passed += 1
            return pcm16_bytes
        self._filtered += 1
        L = len(d)
        if self._lag is None or self._lag_count >= 33:
            seg = ref[-(self.SEARCH + L - 1) :]
            if len(seg) >= L:
                xc = np.correlate(seg, d, mode="valid")
                if len(xc):
                    j = int(np.argmax(np.abs(xc)))
                    self._lag = max(0, min(self.SEARCH, (len(seg) - L) - j))
            self._lag_count = 0
        self._lag_count += 1
        lag = self._lag or 0
        need = lag + L + self.TAPS - 1
        R = ref[-need:] if need <= len(ref) else ref
        if len(R) < need:
            R = np.concatenate([np.zeros(need - len(R), dtype=np.float32), R])
        y = np.convolve(R, self.w)[self.TAPS - 1 : self.TAPS - 1 + L]
        e = d - y
        grad = np.correlate(R, e, mode="valid")[self.TAPS - 1 :: -1]
        denom = float(R.dot(R)) + 1e-6
        step = (self.mu * L) / (self.TAPS * max(denom, 1e-6))
        w_new = self.w + step * grad
        norm = float(np.linalg.norm(w_new))
        if not np.isfinite(norm) or norm > 20.0:
            w_new = self.w * 0.5
        self.w = w_new.astype(np.float32)
        e = np.clip(e * 32768.0, -32768, 32767)
        return e.astype(np.int16).tobytes()

    def stats(self) -> Dict[str, Any]:
        return {
            "passed": self._passed,
            "filtered": self._filtered,
            "w_norm": round(float(np.linalg.norm(self.w)), 3),
        }

    def describe(self) -> Dict[str, Any]:
        sp = getattr(self.loopback, "speaker_name", "") or ""
        info: Dict[str, Any] = {
            "enabled": True,
            "ready": bool(self.ready),
            "speaker": sp,
            "thread_alive": bool(self.loopback and self.loopback.isRunning()),
            "last_error": str(getattr(self.loopback, "last_error", "") or ""),
            "strength": round(self.mu, 2),
        }
        try:
            b = self.loopback.buf if self.loopback else []
            info["buf_len"] = len(b)
            if len(b):
                tail = np.asarray(list(b)[-1600:], dtype=np.float32)
                info["ref_rms"] = round(float(np.sqrt((tail * tail).mean())), 5)
        except Exception:
            pass
        info.update(self.stats())
        return info


def make_aec(
    cfg: Optional[Dict[str, Any]] = None,
    on_log: Optional[Callable[[str], None]] = None,
) -> Optional[EchoCanceller]:
    """Create an ``EchoCanceller`` from config; returns ``None`` if unavailable."""
    c = cfg or {}
    if not c.get("enabled", False):
        return None
    if not _HAS_NP:
        if on_log:
            on_log("回声消除：缺少 numpy，已停用")
        return None
    if not _HAS_SC:
        if on_log:
            on_log("回声消除：缺少 soundcard（pip install soundcard），已停用")
        return None
    lb = LoopbackThread(c.get("device", ""))
    if on_log:
        lb.sig_state.connect(lambda m: on_log(str(m)))
    lb.start()
    for _ in range(40):
        if lb.ok or lb.isFinished():
            break
        threading.Event().wait(0.05)
    if not lb.ok:
        try:
            lb.stop()
            lb.wait(1000)
        except Exception:
            pass
        if on_log:
            on_log("回声消除未启用：当前找不到可用音响设备")
        return None
    if on_log:
        on_log("回声消除：已启用")
    return EchoCanceller(lb, strength=float(c.get("strength", 0.9)))
