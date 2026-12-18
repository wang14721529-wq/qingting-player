# -*- coding: utf-8 -*-
"""Optional Voice Studio panel: recording, VAD segmentation, waveform, ASR/TTS HTTP client."""

from __future__ import annotations

import array
import datetime
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
import wave
from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import (
    QByteArray,
    QRectF,
    Qt,
    QThread,
    QTimer,
    QUrl,
    QVariant,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QTextCursor
from PyQt6.QtNetwork import (
    QHttpMultiPart,
    QHttpPart,
    QNetworkAccessManager,
    QNetworkProxy,
    QNetworkReply,
    QNetworkRequest,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .audio_meta import wav_duration_sec
from .commands import apply_punctuation, clean_fillers, format_srt, is_music_command
from .config import find_ffmpeg, get_config_dir, recordings_dir
from .platform_win import IS_WINDOWS, open_directory
from .wakeword import WakeGate

CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
RATE = 16000
FRAME = 480  # 30 ms @ 16 kHz


def _err_log(
    where: str,
    exc: Optional[BaseException] = None,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> None:
    try:
        log_file = get_config_dir(config_dir, create=True) / "rec_error.log"
        detail = traceback.format_exc() if exc is None else str(exc)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {where}\n{detail}\n")
    except Exception:
        pass


class WaveformWidget(QWidget):
    """Min/max amplitude envelope visualizer rendered via ``QPainter``."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(46)
        self._pairs: List[Tuple[float, float]] = []
        self._color = "#5B9DF0"

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def set_wav(self, path: str) -> None:
        try:
            with wave.open(path, "rb") as w:
                n = w.getnframes()
                sw = w.getsampwidth()
                ch = w.getnchannels()
                raw = w.readframes(n)
            if sw != 2:
                return
            samples = array.array("h")
            samples.frombytes(raw)
            if ch > 1:
                samples = samples[::ch]
            if not samples:
                return
            buckets = 140
            step = max(1, len(samples) // buckets)
            pairs: List[Tuple[float, float]] = []
            for i in range(0, len(samples), step):
                seg = samples[i : i + step]
                if not seg:
                    break
                pairs.append((min(seg) / 32768.0, max(seg) / 32768.0))
            self._pairs = pairs[-buckets:]
            self.update()
        except Exception:
            pass

    def clear(self) -> None:
        self._pairs = []
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        mid = h / 2.0
        if not self._pairs:
            p.setPen(QPen(QColor(128, 140, 160, 90), 1))
            p.drawLine(0, int(mid), w, int(mid))
            return
        p.setPen(QPen(QColor(self._color), 1))
        n = max(1, len(self._pairs))
        bw = max(1.0, w / float(n))
        for i, (lo, hi) in enumerate(self._pairs):
            x = int(i * bw)
            y1 = int(mid - hi * mid * 0.92)
            y2 = int(mid - lo * mid * 0.92)
            if y1 == y2:
                y2 = y1 + 1
            p.drawLine(x, y1, x, y2)


class RecorderThread(QThread):
    """Background microphone capture with PyAudio + WebRTC VAD segmentation."""

    sig_level = pyqtSignal(float)
    sig_state = pyqtSignal(str)
    sig_segment = pyqtSignal(str)
    sig_info = pyqtSignal(str)
    sig_partial = pyqtSignal(str)

    def __init__(
        self,
        input_device: str = "",
        config_dir: Optional[str | os.PathLike[str]] = None,
    ) -> None:
        super().__init__()
        self.input_device = str(input_device or "").strip()
        self._config_dir = config_dir
        self._mode = "hold"
        self._state = "idle"
        self._frames: List[bytes] = []
        self._silence_run = 0
        self._speech_run = 0
        self._noise = 200.0
        self._noise_s = 500.0
        self._silence_sec = 0.6
        self._min_sec = 0.3
        self._agc_target = 2500.0
        self._agc_max = 6.0
        self._agc_gain = 1.0
        self._stream_on = True
        self._stream_ok = True
        self._sbusy = False
        self._sid = ""
        self._sbuf = bytearray()
        self._sfinal = False
        self._pcm_all = bytearray()
        self._partial_inflight = False
        self._partial_ms = 400
        self._chunk_ms = 480
        self._pbase = "http://127.0.0.1:7880"
        self._pdevice = "cpu"
        self._sdevice = "cuda:0"
        self._pnam = None
        self.aec = None
        self._out_dir = ""
        self.dev_name = ""
        self._pa = None
        self._stream = None
        self._timer = None
        self._vad = None

    @pyqtSlot(str)
    def set_mode(self, mode: str) -> None:
        self._mode = mode

    @pyqtSlot()
    def start_hold(self) -> None:
        if self._state == "idle":
            self._state = "recording"
            self._frames = []
            self.sig_state.emit("录音中…（再点一次结束）")

    @pyqtSlot()
    def stop_hold(self) -> None:
        if self._state == "recording":
            self._finalize()

    @pyqtSlot()
    def shutdown(self) -> None:
        self._mode = "hold"
        if self._state == "recording":
            self._finalize()
        self.quit()

    def run(self) -> None:
        try:
            self._run_inner()
        except Exception as exc:
            _err_log("RecorderThread.run()", exc, self._config_dir)
            self.sig_info.emit(f"录音线程异常：{exc}")
            try:
                self.sig_state.emit(f"录音异常：{str(exc)[:40]}")
            except Exception:
                pass

    def _run_inner(self) -> None:
        try:
            import pyaudio
            import webrtcvad
        except ImportError as exc:
            self.sig_info.emit(
                f"缺少可选录音依赖（pip install qingting-player[voice]）：{exc}"
            )
            self.sig_state.emit("缺少录音依赖")
            return

        self._vad = webrtcvad.Vad(2)
        self._pa = pyaudio.PyAudio()
        dev = self._resolve_device()
        try:
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=RATE,
                input=True,
                input_device_index=dev,
                frames_per_buffer=FRAME,
            )
        except Exception as exc:
            self.sig_info.emit(f"麦克风打开失败: {exc}")
            self.sig_state.emit("麦克风不可用")
            self._pa.terminate()
            return
        self._timer = QTimer()
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        if self._state == "idle":
            self.sig_state.emit("就绪")
        try:
            self._pnam = QNetworkAccessManager()
            self._pnam.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        except Exception:
            self._pnam = None
        self.exec()
        try:
            self._stream.stop_stream()
            self._stream.close()
            self._pa.terminate()
        except Exception:
            pass

    def _resolve_device(self) -> Optional[int]:
        kw = self.input_device
        try:
            if kw:
                for i in range(self._pa.get_device_count()):
                    info = self._pa.get_device_info_by_index(i)
                    if info.get("maxInputChannels", 0) > 0 and kw in str(
                        info.get("name", "")
                    ):
                        self.dev_name = str(info.get("name", ""))
                        return i
            info = self._pa.get_default_input_device_info()
            self.dev_name = str(info.get("name", ""))
            return int(info["index"])
        except Exception:
            return None

    def _tick(self) -> None:
        try:
            avail = self._stream.get_read_available()
            if avail <= 0:
                return
            data = self._stream.read(avail, exception_on_overflow=False)
        except Exception:
            return
        if not data:
            return
        if self.aec is not None:
            try:
                data = self.aec.process(data)
            except Exception:
                pass
        raw_rms = self._rms_of(data)
        gain = self._update_gain(raw_rms)
        if abs(gain - 1.0) > 0.05:
            try:
                data = self._scale(data, gain)
            except Exception:
                pass
        rms = self._rms_of(data)
        self.sig_level.emit(min(1.0, rms / 3000.0))

        speech = False
        off = 0
        while off + FRAME * 2 <= len(data):
            fr = data[off : off + FRAME * 2]
            off += FRAME * 2
            try:
                if self._vad.is_speech(fr, RATE):
                    speech = True
                    break
            except Exception:
                pass

        if rms < self._noise_s * 2.2 + 200:
            self._noise_s = 0.97 * self._noise_s + 0.03 * rms
        st = self._state
        if st == "idle" and self._mode == "auto":
            if raw_rms < self._noise * 2.0 + 100:
                self._noise = 0.97 * self._noise + 0.03 * raw_rms
            gate = max(180.0, self._noise_s * 1.8)
            if speech and rms > gate:
                self._speech_run += 1
            else:
                self._speech_run = 0
            if self._speech_run >= 3:
                self._state = "recording"
                self._frames = [data]
                self._silence_run = 0
                self._pcm_all = bytearray(data)
                self._partial_inflight = False
                self._sid = uuid.uuid4().hex
                self._sbuf = bytearray()
                self._sfinal = False
                self.sig_state.emit("听到声音，录音中…")
            return

        if st == "recording":
            self._frames.append(data)
            if self._mode == "auto":
                self._pcm_all.extend(data)
                if self._stream_on and self._stream_ok:
                    self._sbuf.extend(data)
                    self._pump_stream()
                else:
                    need = int(self._partial_ms * RATE * 2 / 1000)
                    if (
                        self._stream_on
                        and self._pnam is not None
                        and not self._partial_inflight
                        and len(self._pcm_all) >= need
                    ):
                        try:
                            self._post_partial()
                        except Exception as exc:
                            _err_log("_post_partial", exc, self._config_dir)
                            self._partial_inflight = False
                if speech and rms > self._noise_s * 1.2:
                    self._silence_run = 0
                else:
                    self._silence_run += 1
                if self._silence_run >= max(8, int(self._silence_sec * 1000 / 30)):
                    try:
                        if self._stream_on and self._stream_ok and self._sid:
                            self._sfinal = True
                            self._pump_stream()
                        self._finalize()
                    except Exception as exc:
                        _err_log("_finalize", exc, self._config_dir)
                        self._state = "idle"
                        self._frames = []
            elif sum(len(f) for f in self._frames) >= 15 * RATE * 2:
                self._finalize()

    @staticmethod
    def _rms_of(data: bytes) -> float:
        a = array.array("h")
        a.frombytes(data[: (len(data) // 2) * 2])
        if not len(a):
            return 0.0
        s = 0
        for v in a:
            s += v * v
        return (s / len(a)) ** 0.5

    def _update_gain(self, rms: float) -> float:
        if rms > 40.0:
            want = min(max(self._agc_target / rms, 1.0), self._agc_max)
            self._agc_gain = self._agc_gain * 0.85 + want * 0.15
        return self._agc_gain

    @staticmethod
    def _scale(data: bytes, gain: float) -> bytes:
        a = array.array("h")
        a.frombytes(data[: (len(data) // 2) * 2])
        if not len(a):
            return data
        for i in range(len(a)):
            v = int(a[i] * gain)
            a[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
        return a.tobytes()

    def _pump_stream(self) -> None:
        if not self._stream_ok or self._pnam is None or not self._sid or self._sbusy:
            return
        need = int(RATE * self._chunk_ms / 1000) * 2
        if len(self._sbuf) < need and not self._sfinal:
            return
        if not self._sbuf and not self._sfinal:
            return
        chunk = bytes(self._sbuf)
        self._sbuf = bytearray()
        final = self._sfinal
        self._sfinal = False
        self._sbusy = True
        mp = QHttpMultiPart(QHttpMultiPart.ContentType.FormDataType)
        part = QHttpPart()
        part.setHeader(
            QNetworkRequest.KnownHeaders.ContentDispositionHeader,
            QVariant(QByteArray(b'form-data; name="file"; filename="p.pcm"')),
        )
        part.setBody(QByteArray(chunk))
        mp.append(part)
        for k, v in (
            ("sid", self._sid),
            ("final", "1" if final else "0"),
            ("device", self._sdevice),
        ):
            pd = QHttpPart()
            pd.setHeader(
                QNetworkRequest.KnownHeaders.ContentDispositionHeader,
                QVariant(QByteArray(f'form-data; name="{k}"'.encode())),
            )
            pd.setBody(QByteArray(v.encode()))
            mp.append(pd)
        try:
            req = QNetworkRequest(QUrl(self._pbase + "/api/stream/feed"))
            reply = self._pnam.post(req, mp)
            mp.setParent(reply)
            reply.finished.connect(lambda: self._on_stream(reply))
        except Exception as exc:
            _err_log("_pump_stream", exc, self._config_dir)
            self._sbusy = False

    def _on_stream(self, reply) -> None:
        self._sbusy = False
        try:
            body = bytes(reply.readAll()).decode("utf-8", "replace")
            reply.deleteLater()
            j = json.loads(body)
            if not j.get("ok"):
                self._stream_ok = False
                return
            t = (j.get("text") or "").strip()
            if t:
                self.sig_partial.emit(t)
        except Exception:
            self._stream_ok = False

    def _post_partial(self) -> None:
        if self._partial_inflight or self._pnam is None:
            return
        pcm = bytes(self._pcm_all)
        if len(pcm) < RATE * 2 * 0.2:
            return
        self._partial_inflight = True
        mp = QHttpMultiPart(QHttpMultiPart.ContentType.FormDataType)
        part = QHttpPart()
        part.setHeader(
            QNetworkRequest.KnownHeaders.ContentDispositionHeader,
            QVariant(QByteArray(b'form-data; name="file"; filename="p.wav"')),
        )
        part.setHeader(
            QNetworkRequest.KnownHeaders.ContentTypeHeader,
            QVariant(QByteArray(b"audio/wav")),
        )
        part.setBody(QByteArray(self._wrap_wav(pcm)))
        mp.append(part)
        pd = QHttpPart()
        pd.setHeader(
            QNetworkRequest.KnownHeaders.ContentDispositionHeader,
            QVariant(QByteArray(b'form-data; name="device"')),
        )
        pd.setBody(QByteArray(self._pdevice.encode()))
        mp.append(pd)
        req = QNetworkRequest(QUrl(self._pbase + "/api/partial"))
        reply = self._pnam.post(req, mp)
        mp.setParent(reply)
        reply.finished.connect(lambda: self._on_partial(reply))

    @staticmethod
    def _wrap_wav(pcm: bytes) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        return buf.getvalue()

    def _on_partial(self, reply) -> None:
        self._partial_inflight = False
        try:
            body = bytes(reply.readAll()).decode("utf-8", "replace")
            reply.deleteLater()
            j = json.loads(body)
            if j.get("ok"):
                t = (j.get("text") or "").strip()
                if t:
                    self.sig_partial.emit(t)
        except Exception:
            pass

    def _finalize(self) -> None:
        if self._state != "recording":
            return
        self._state = "idle"
        self._speech_run = 0
        self._silence_run = 0
        self._pcm_all = bytearray()
        if not self._frames:
            self.sig_state.emit("就绪")
            return
        pcm = b"".join(self._frames)
        self._frames = []
        dur = len(pcm) / 2.0 / RATE
        if dur < self._min_sec:
            self.sig_info.emit(f"说话太短（{dur:.1f}s），已忽略")
            self.sig_state.emit("就绪")
            return
        os.makedirs(self._out_dir, exist_ok=True)
        name = f"rec_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.wav"
        path = os.path.join(self._out_dir, name)
        n = 1
        while os.path.exists(path):
            path = os.path.join(self._out_dir, name.replace(".wav", f"_{n}.wav"))
            n += 1
        try:
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(pcm)
        except Exception as exc:
            self.sig_info.emit(f"保存失败: {exc}")
            self.sig_state.emit("就绪")
            return
        self.sig_state.emit("就绪")
        self.sig_segment.emit(path)


class AsrThread(QThread):
    """Background HTTP client for a local FunASR-compatible transcription service."""

    sig_text = pyqtSignal(str)
    sig_fail = pyqtSignal(str)
    sig_log = pyqtSignal(str)

    def __init__(self, wav_path: str, asr_cfg: Optional[Dict[str, Any]]) -> None:
        super().__init__()
        self.wav_path = wav_path
        self.cfg = asr_cfg or {}
        self.base = (self.cfg.get("base_url") or "http://127.0.0.1:7880").rstrip("/")
        self._nam = None
        self._reply = None
        self._tid = ""
        self._done = False
        self._state = "submit"

    @staticmethod
    def _port_open(host: str = "127.0.0.1", port: int = 7880, timeout: float = 2.0) -> bool:
        try:
            socket.create_connection((host, port), timeout=timeout).close()
            return True
        except Exception:
            return False

    def _ensure_service(self) -> bool:
        parsed = QUrl(self.base)
        host = parsed.host() or "127.0.0.1"
        port = parsed.port(7880)
        if self._port_open(host, port):
            return True
        script = self.cfg.get("service_script", "")
        py = self.cfg.get("service_python", "")
        if not (os.path.isfile(script) and os.path.isfile(py)):
            self.sig_log.emit("ASR 服务未运行，且未配置自动启动路径")
            return False
        self.sig_log.emit("ASR 服务未运行，正在启动…")
        try:
            kwargs: Dict[str, Any] = {
                "cwd": os.path.dirname(script),
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "stdin": subprocess.DEVNULL,
            }
            if IS_WINDOWS:
                kwargs["creationflags"] = CREATE_NO_WINDOW
            subprocess.Popen([py, script], **kwargs)
        except Exception as exc:
            self.sig_log.emit(f"启动失败: {exc}")
            return False
        deadline = time.time() + 120
        while time.time() < deadline:
            time.sleep(2)
            if self._port_open(host, port):
                self.sig_log.emit("ASR 服务已就绪")
                return True
        self.sig_log.emit("等待 ASR 服务超时（120 秒）")
        return False

    def run(self) -> None:
        if not os.path.isfile(self.wav_path):
            self.sig_fail.emit("音频文件不存在")
            return
        if not self._ensure_service():
            self.sig_fail.emit("ASR 服务不可用")
            return
        with open(self.wav_path, "rb") as f:
            wav_bytes = f.read()
        self._nam = QNetworkAccessManager()
        self._nam.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self._nam.finished.connect(self._on_finished)
        self._submit(wav_bytes)
        QTimer.singleShot(300000, self._timeout)
        self.exec()
        if self._reply is not None:
            self._reply.abort()
            self._reply.deleteLater()
            self._reply = None

    def _submit(self, wav_bytes: bytes) -> None:
        mp = QHttpMultiPart(QHttpMultiPart.ContentType.FormDataType)

        def add_part(name: str, filename: str, ctype: str, body: bytes) -> None:
            p = QHttpPart()
            p.setHeader(
                QNetworkRequest.KnownHeaders.ContentDispositionHeader,
                QVariant(
                    QByteArray(
                        f'form-data; name="{name}"; filename="{filename}"'.encode(
                            "utf-8"
                        )
                    )
                ),
            )
            p.setHeader(
                QNetworkRequest.KnownHeaders.ContentTypeHeader,
                QVariant(QByteArray(ctype.encode("utf-8"))),
            )
            p.setBody(QByteArray(body))
            mp.append(p)

        add_part("file", "voice.wav", "audio/wav", wav_bytes)
        add_part("device", "", "text/plain", (self.cfg.get("device") or "cpu").encode())
        add_part("timestamp", "", "text/plain", b"0")
        if self.cfg.get("hotwords"):
            add_part(
                "hotword",
                "",
                "text/plain",
                str(self.cfg["hotwords"]).encode("utf-8"),
            )
        req = QNetworkRequest(QUrl(self.base + "/api/transcribe"))
        self._reply = self._nam.post(req, mp)
        mp.setParent(self._reply)

    def _on_finished(self, reply) -> None:
        if self._done:
            return
        err = reply.error()
        body = bytes(reply.readAll()).decode("utf-8", "replace")
        reply.deleteLater()
        if self._reply is reply:
            self._reply = None
        if err != QNetworkReply.NetworkError.NoError:
            self._fail(f"网络错误: {err}")
            return
        try:
            j = json.loads(body)
        except Exception:
            self._fail(f"响应解析失败: {body[:80]}")
            return
        if self._state == "submit":
            if not j.get("ok"):
                self._fail(f"提交失败: {j.get('error')}")
                return
            self._tid = j.get("tid", "")
            self._state = "poll"
            QTimer.singleShot(60, self._poll)
        elif self._state == "poll":
            st = j.get("status")
            if st == "done":
                self._state = "result"
                self._get_result()
            elif st == "error":
                self._fail(f"识别出错: {j.get('message')}")
            else:
                QTimer.singleShot(60, self._poll)
        elif self._state == "result":
            text = (j.get("plain") or "").strip()
            self._done = True
            self.sig_text.emit(text)
            self.quit()

    def _poll(self) -> None:
        if not self._done and self._nam is not None:
            self._reply = self._nam.get(
                QNetworkRequest(QUrl(f"{self.base}/api/progress/{self._tid}"))
            )

    def _get_result(self) -> None:
        if self._nam is not None:
            self._reply = self._nam.get(
                QNetworkRequest(QUrl(f"{self.base}/api/result/{self._tid}"))
            )

    def _fail(self, msg: str) -> None:
        self._done = True
        self.sig_fail.emit(msg)
        self.quit()

    def _timeout(self) -> None:
        if not self._done:
            self._fail("识别超时（300 秒）")


def make_silence_wav(sec: float = 0.3, path: Optional[str] = None) -> str:
    """Create a short silent 16 kHz mono WAV file for ASR warmup."""
    out = path or os.path.join(tempfile.gettempdir(), "qingting_asr_warmup.wav")
    n = int(RATE * sec)
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"\x00\x00" * n)
    return out


class WarmupThread(QThread):
    """Pre-warm an external ASR HTTP service in the background."""

    sig_log = pyqtSignal(str)

    def __init__(self, asr_cfg: Optional[Dict[str, Any]]) -> None:
        super().__init__()
        self.asr_cfg = asr_cfg or {}

    def run(self) -> None:
        try:
            path = make_silence_wav(0.3)
            th = AsrThread(path, self.asr_cfg)
            th.sig_log.connect(self.sig_log.emit)
            th.sig_text.connect(lambda _t: self.sig_log.emit("预热完成"))
            th.sig_fail.connect(lambda m: self.sig_log.emit(f"预热失败: {m}"))
            th.start()
            th.wait()
        except Exception as exc:
            self.sig_log.emit(f"预热异常: {exc}")


class ConvertThread(QThread):
    """Batch-convert recorded WAV files to 128k MP3 via ``ffmpeg``."""

    sig_log = pyqtSignal(str)
    sig_done = pyqtSignal(int, int)

    def __init__(
        self, rec_dir: str, cfg: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__()
        self.rec_dir = rec_dir
        self._cfg = cfg or {}

    def run(self) -> None:
        ff = find_ffmpeg(self._cfg)
        if not ff:
            self.sig_log.emit(
                "找不到 ffmpeg（请将 ffmpeg 加入 PATH，或在 config.json 中设置 ffmpeg_path）"
            )
            self.sig_done.emit(0, 0)
            return
        files = (
            [f for f in os.listdir(self.rec_dir) if f.lower().endswith(".wav")]
            if os.path.isdir(self.rec_dir)
            else []
        )
        total = len(files)
        done = 0
        for fn in files:
            src = os.path.join(self.rec_dir, fn)
            dst = src[:-4] + ".mp3"
            if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
                done += 1
                continue
            try:
                subprocess.run(
                    [ff, "-y", "-i", src, "-b:a", "128k", dst],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=600,
                )
                if os.path.isfile(dst) and os.path.getsize(dst) > 1024:
                    done += 1
                    self.sig_log.emit(f"已转换 {os.path.basename(dst)}")
            except Exception as exc:
                self.sig_log.emit(f"转换失败 {fn}: {exc}")
        self.sig_done.emit(done, total)


class VoicePanel(QWidget):
    """Floating Voice Studio panel for recording, live ASR, voice commands, and exports."""

    def __init__(
        self,
        cfg: Dict[str, Any],
        command_cb: Optional[Callable[[str], Optional[str]]] = None,
        tts_cb: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
        realtime_default: bool = False,
        config_dir: Optional[str | os.PathLike[str]] = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._config_dir = config_dir
        self.command_cb = command_cb
        self.tts_cb = tts_cb
        self.asr_cfg = cfg.get("asr") or {}
        self.rec_dir = str(recordings_dir(cfg, config_dir))
        self._rec_on = False
        self._t0 = 0.0
        self._asr: Optional[AsrThread] = None
        self._conv: Optional[ConvertThread] = None
        self._seg_meta: List[Tuple[datetime.datetime, float, str]] = []
        self._last_text = ""
        self._corner = False
        self._silence_sec = float((cfg.get("audio") or {}).get("silence_sec", 0.6))
        self._min_sec = float((cfg.get("audio") or {}).get("min_sec", 0.3))
        ui = cfg.get("ui") or {}
        self._opacity = max(0.5, min(1.0, float(ui.get("panel_opacity", 1.0))))
        self._dark = True
        self._wake_gate = WakeGate(cfg.get("wake") or {})
        self._whitelist = bool(cfg.get("cmd_whitelist_only", False))

        self.setWindowTitle("轻听 · 录音室")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(440, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(7)

        row = QHBoxLayout()
        lab = QLabel("录音室")
        lab.setStyleSheet("font-size:15px;font-weight:bold;")
        row.addWidget(lab)
        self.lab_now = QLabel("")
        self.lab_now.setStyleSheet("font-size:11px;color:#8A94A3;")
        row.addWidget(self.lab_now, 1)
        self.lab_timer = QLabel("00:00")
        self.lab_timer.setStyleSheet("font-size:13px;color:#9BA5B2;")
        row.addWidget(self.lab_timer)
        root.addLayout(row)

        row2 = QHBoxLayout()
        self.btn_rec = QPushButton("● 开始录音")
        self.btn_rec.setMinimumHeight(38)
        self.btn_rec.clicked.connect(self._toggle_rec)
        row2.addWidget(self.btn_rec, 2)
        self.ck_realtime = QCheckBox("实时转写")
        self.ck_realtime.setChecked(bool(realtime_default))
        self.ck_realtime.setToolTip("勾选：说话停顿自动分段并实时出文字；不勾选：点击起停录整段")
        row2.addWidget(self.ck_realtime)
        root.addLayout(row2)

        row2b = QHBoxLayout()
        self.ck_wake = QCheckBox("唤醒词门控")
        self.ck_wake.setChecked(self._wake_gate.enabled)
        self.ck_wake.setToolTip("开启后：只有说出唤醒词才执行指令，其余只记录")
        row2b.addWidget(self.ck_wake)
        self.ck_white = QCheckBox("仅执行音乐指令")
        self.ck_white.setChecked(self._whitelist)
        self.ck_white.setToolTip("开启后：只执行音乐类指令，闲聊不会误触发")
        row2b.addWidget(self.ck_white)
        row2b.addStretch(1)
        root.addLayout(row2b)

        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setValue(0)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(6)
        root.addWidget(self.level)
        self.wave = WaveformWidget()
        root.addWidget(self.wave)

        self.lab_state = QLabel("就绪")
        self.lab_state.setStyleSheet("font-size:12px;color:#9BA5B2;")
        root.addWidget(self.lab_state)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText(
            "转写内容会显示在这里…\n说话含“放歌/暂停/下一首”等指令会直接控制播放"
        )
        root.addWidget(self.transcript)

        row3 = QHBoxLayout()
        self.btn_mp3 = QPushButton("导出MP3")
        self.btn_mp3.clicked.connect(self._export_mp3)
        self.btn_txt = QPushButton("导出文本")
        self.btn_txt.clicked.connect(self._export_txt)
        self.btn_srt = QPushButton("导出SRT")
        self.btn_srt.clicked.connect(self._export_srt)
        row3.addWidget(self.btn_mp3)
        row3.addWidget(self.btn_txt)
        row3.addWidget(self.btn_srt)
        root.addLayout(row3)

        row4 = QHBoxLayout()
        self.btn_speak = QPushButton("朗读剪贴板")
        self.btn_speak.clicked.connect(self._speak_clipboard)
        self.btn_corner = QPushButton("角落常驻")
        self.btn_corner.clicked.connect(self._toggle_corner)
        row4.addWidget(self.btn_speak)
        row4.addWidget(self.btn_corner)
        row4.addStretch(1)
        root.addLayout(row4)

        row5 = QHBoxLayout()
        btn_open = QPushButton("打开文件夹")
        btn_open.clicked.connect(self._open_dir)
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(self.transcript.clear)
        row5.addWidget(btn_open)
        row5.addWidget(btn_clear)
        row5.addStretch(1)
        self.btn_hide = QPushButton("收起")
        self.btn_hide.clicked.connect(self.hide)
        row5.addWidget(self.btn_hide)
        root.addLayout(row5)

        self.aec = None
        if (cfg.get("echo_cancel") or {}).get("enabled", False):
            try:
                from .aec import make_aec

                self.aec = make_aec(
                    cfg.get("echo_cancel") or {},
                    on_log=lambda m: self._append_info(m),
                )
            except Exception as exc:
                self._append_info(f"回声消除不可用: {exc}")

        dev = cfg.get("input_device") or (cfg.get("audio") or {}).get("input_device", "")
        self.rec = RecorderThread(dev, config_dir=config_dir)
        self.rec.aec = self.aec
        st = cfg.get("asr") or {}
        self.rec._stream_on = bool(st.get("stream", True))
        self.rec._partial_ms = int(st.get("partial_ms", 400))
        self.rec._pbase = (st.get("base_url") or "http://127.0.0.1:7880").rstrip("/")
        self.rec._pdevice = st.get("device", "cpu")
        self.rec._sdevice = st.get("stream_device", "cuda:0")
        self.rec._chunk_ms = int(st.get("chunk_ms", 480))
        self.rec._out_dir = self.rec_dir
        self.rec._silence_sec = self._silence_sec
        self.rec._min_sec = self._min_sec
        self.rec.sig_level.connect(self._on_level)
        self.rec.sig_state.connect(self._on_state)
        self.rec.sig_segment.connect(self._on_segment)
        self.rec.sig_info.connect(self._append_info)

        self._tick = QTimer(self)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._on_tick_timer)

        self._apply_theme("dark")

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12, 12
        )
        base = QColor(22, 25, 30) if self._dark else QColor(246, 247, 250)
        base.setAlphaF(self._opacity)
        p.fillPath(path, QBrush(base))
        p.setPen(
            QPen(
                QColor(255, 255, 255, 28) if self._dark else QColor(0, 0, 0, 26),
                1,
            )
        )
        p.drawPath(path)

    def _apply_theme(self, theme: str) -> None:
        self._dark = theme != "light"
        if theme == "light":
            self.setStyleSheet(
                "QWidget{background:transparent;}"
                "QTextEdit{background:#FFFFFF;color:#22282F;"
                "border:1px solid rgba(0,0,0,0.10);border-radius:8px;font-size:13px;}"
                "QPushButton{background:#F2F4F8;color:#22282F;"
                "border:1px solid rgba(0,0,0,0.12);border-radius:8px;padding:4px 10px;}"
                "QPushButton:hover{background:#ffffff;}"
                "QProgressBar{background:rgba(0,0,0,0.08);border-radius:3px;}"
                "QProgressBar::chunk{background:#2F6BD8;border-radius:3px;}"
            )
            self.wave.set_color("#2F6BD8")
        else:
            self.setStyleSheet(
                "QWidget{background:transparent;}"
                "QTextEdit{background:#22262D;color:#E4E8EE;"
                "border:1px solid rgba(255,255,255,0.10);border-radius:8px;font-size:13px;}"
                "QPushButton{background:#2C323B;color:#E4E8EE;"
                "border:1px solid rgba(255,255,255,0.12);border-radius:8px;padding:4px 10px;}"
                "QPushButton:hover{background:rgba(60,66,76,0.9);}"
                "QProgressBar{background:rgba(255,255,255,0.08);border-radius:3px;}"
                "QProgressBar::chunk{background:#5B9DF0;border-radius:3px;}"
            )
            self.wave.set_color("#5B9DF0")

    def set_now_playing(self, name: str, playing: bool = True) -> None:
        if name:
            self.lab_now.setText(("▶ " if playing else "⏸ ") + name)
            self.lab_now.setToolTip(name)
        else:
            self.lab_now.setText("")

    def start_auto(self) -> None:
        if self._rec_on:
            return
        self.ck_realtime.setChecked(True)
        self._toggle_rec()

    def stop_auto(self) -> None:
        if self._rec_on:
            self._toggle_rec()

    def _toggle_rec(self) -> None:
        if not self._rec_on:
            self._rec_on = True
            self.btn_rec.setText("■ 停止")
            realtime = self.ck_realtime.isChecked()
            self.rec.set_mode("auto" if realtime else "hold")
            self.rec.start()
            if not realtime:
                self.rec.start_hold()
                self.lab_state.setText("录音中…（再点一次结束）")
            self._t0 = time.time()
            self._tick.start()
            self._append_info(
                f"开始录音（{'实时转写' if realtime else '整段模式'}）"
            )
        else:
            self._rec_on = False
            self.btn_rec.setText("● 开始录音")
            if self.ck_realtime.isChecked():
                self.rec.set_mode("hold")
            else:
                self.rec.stop_hold()
            self._tick.stop()
            self.lab_timer.setText("00:00")
            self.level.setValue(0)

    def _open_dir(self) -> None:
        if not open_directory(self.rec_dir):
            self._append_info("打开文件夹失败")

    def _toggle_corner(self) -> None:
        self._corner = not self._corner
        if self._corner:
            scr = QApplication.primaryScreen().availableGeometry()
            self.resize(340, 300)
            self.move(
                scr.right() - self.width() - 16,
                scr.bottom() - self.height() - 16,
            )
            self.btn_corner.setText("退出角落")
        else:
            self.resize(440, 520)
            self.btn_corner.setText("角落常驻")

    def _on_level(self, v: float) -> None:
        self.level.setValue(int(v * 100))

    def _on_state(self, s: str) -> None:
        self.lab_state.setText(s)

    def _on_tick_timer(self) -> None:
        if self._rec_on:
            dt = int(time.time() - self._t0)
            self.lab_timer.setText(f"{dt // 60:02d}:{dt % 60:02d}")

    def _on_segment(self, path: str) -> None:
        dur = wav_duration_sec(path)
        self.wave.set_wav(path)
        self._append_line(f"♪ 已录一段 {dur:.1f}s -> {os.path.basename(path)}")
        self._seg_meta.append((datetime.datetime.now(), dur, ""))
        if self._asr is not None and self._asr.isRunning():
            self._append_info("上一段还在识别，本段排队跳过")
            return
        self._asr = AsrThread(path, self.asr_cfg)
        self._asr.sig_text.connect(self._on_asr_text)
        self._asr.sig_fail.connect(self._on_asr_fail)
        self._asr.sig_log.connect(self._append_info)
        self.lab_state.setText("识别中…")
        self._asr.start()

    def _on_asr_text(self, text: str) -> None:
        self.lab_state.setText("就绪")
        if not text:
            self._append_line("（未识别到语音）")
            return
        text = clean_fillers(apply_punctuation(text))
        self._last_text = text
        if self._seg_meta:
            t0, dur, _ = self._seg_meta[-1]
            self._seg_meta[-1] = (t0, dur, text)
        self._append_line(text)
        if not self.command_cb:
            return
        self._wake_gate.enabled = self.ck_wake.isChecked()
        if not self._wake_gate.hit(text):
            self._append_line("→ （未说唤醒词，仅记录）")
            return
        if self._wake_gate.enabled:
            text = self._wake_gate.strip(text)
            if not text:
                self._append_line("→ 已唤醒，请接着说指令")
                return
        if self.ck_white.isChecked() and not is_music_command(text):
            self._append_line("→ （非音乐指令，仅记录）")
            return
        try:
            reply = self.command_cb(text)
            if reply:
                self._append_line(f"→ {reply}")
        except Exception as exc:
            self._append_line(f"→ 指令执行失败: {exc}")

    def _on_asr_fail(self, msg: str) -> None:
        self.lab_state.setText("就绪")
        self._append_line(f"× 识别失败: {msg}")

    def _export_mp3(self) -> None:
        if self._conv is not None and self._conv.isRunning():
            self._append_info("正在转换中…")
            return
        os.makedirs(self.rec_dir, exist_ok=True)
        self._conv = ConvertThread(self.rec_dir, self.cfg)
        self._conv.sig_log.connect(self._append_info)
        self._conv.sig_done.connect(
            lambda d, t: self._append_line(f"♪ MP3 导出完成：{d}/{t}")
        )
        self._conv.start()
        self._append_info("开始导出 MP3（ffmpeg 转码）…")

    def _export_txt(self) -> None:
        if not self.transcript.toPlainText().strip():
            self._append_info("没有可导出的转写内容")
            return
        os.makedirs(self.rec_dir, exist_ok=True)
        name = f"transcript_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        path = os.path.join(self.rec_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.transcript.toPlainText())
        self._append_line(f"♪ 已导出 {name}")

    def _export_srt(self) -> None:
        srt = format_srt(self._seg_meta)
        if not srt:
            self._append_info("没有可导出的字幕段落（需要实时转写产生的文本）")
            return
        os.makedirs(self.rec_dir, exist_ok=True)
        name = f"transcript_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.srt"
        path = os.path.join(self.rec_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(srt)
        self._append_line(f"♪ 已导出 {name}（时间码按段落时长估算）")

    def _speak_clipboard(self) -> None:
        try:
            text = QApplication.clipboard().text() or ""
        except Exception:
            text = ""
        if not text.strip():
            self._append_info("剪贴板是空的，先复制一段文字")
            return
        if self.tts_cb:
            self._append_info(f"朗读剪贴板（{len(text)} 字）…")
            self.tts_cb(text[:500])
        else:
            self._append_info("未接入 TTS 服务")

    def _append_line(self, text: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.transcript.append(f"[{ts}] {text}")
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)

    def _append_info(self, msg: str) -> None:
        self._append_line(f"· {msg}")

    def closeEvent(self, event) -> None:
        try:
            self.rec.shutdown()
            self.rec.wait(1000)
            if self._asr is not None and self._asr.isRunning():
                self._asr.wait(3000)
        except Exception:
            pass
        event.accept()
