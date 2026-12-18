# -*- coding: utf-8 -*-
"""Optional OpenAI-compatible (DeepSeek) async voice-intent fallback client.

API key is supplied by the user in ``config.json`` (``llm.api_key``) or via the
``DEEPSEEK_API_KEY`` environment variable. No key is ever bundled.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from PyQt6.QtCore import QByteArray, QObject, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest

from .commands import extract_json_object

SYSTEM_PROMPT = """你是一个本地音乐播放器的语音指令解析器。用户说一句中文，你输出一行 JSON。
可用动作（只输出 JSON，不要解释、不要代码块）：
{"action":"play","keyword":"歌名或歌手，可为空字符串"}
{"action":"next"} {"action":"prev"} {"action":"pause"} {"action":"resume"}
{"action":"volume","delta":整数,-30到30} {"action":"mute"}
{"action":"fav"} {"action":"favplay"} {"action":"shuffle"}
{"action":"sleep","minutes":整数}
{"action":"mode","value":"order|loop|loop1|shuffle"}
{"action":"search","keyword":"..."} {"action":"stats"} {"action":"export"}
{"action":"none"}
规则：放歌类一律 play；调音量用 volume；说不清楚用 none。
示例：用户说「随便来点钢琴的」-> {"action":"play","keyword":"钢琴"}"""


class LlmClient(QObject):
    """Non-blocking HTTP client for OpenAI-compatible chat completions."""

    sig_intent = pyqtSignal(dict)
    sig_error = pyqtSignal(str)

    def __init__(
        self, cfg: Optional[Dict[str, Any]], parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        c = cfg or {}
        self.base = (c.get("base_url") or "https://api.deepseek.com").rstrip("/")
        self.model = c.get("model") or "deepseek-flash"
        self.key = (
            c.get("api_key") or os.environ.get("DEEPSEEK_API_KEY") or ""
        ).strip()
        self.timeout = int(c.get("timeout") or 15)
        self.nam = QNetworkAccessManager(self)
        self._reply = None

    def available(self) -> bool:
        return bool(self.key) and bool(self.model)

    def parse(self, text: str) -> bool:
        if not self.available():
            self.sig_error.emit("未配置 DeepSeek 密钥（config.json → llm.api_key）")
            return False
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": str(text)},
            ],
            "temperature": 0.1,
            "max_tokens": 200,
        }
        req = QNetworkRequest(QUrl(self.base + "/chat/completions"))
        req.setHeader(
            QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json"
        )
        req.setRawHeader(
            QByteArray(b"Authorization"),
            QByteArray(("Bearer " + self.key).encode("utf-8")),
        )
        try:
            req.setTransferTimeout(self.timeout * 1000)
        except Exception:
            pass
        self._reply = self.nam.post(
            req, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        )
        self._reply.finished.connect(lambda: self._on_finished(self._reply))
        return True

    def _on_finished(self, reply) -> None:
        try:
            code = reply.attribute(
                QNetworkRequest.Attribute.HttpStatusCodeAttribute
            )
            body = bytes(reply.readAll()).decode("utf-8", "replace")
            reply.deleteLater()
            self._reply = None
            if code in (401, 403):
                self.sig_error.emit(f"DeepSeek 密钥无效或无权限（HTTP {code}）")
                return
            if code and int(code) >= 400:
                self.sig_error.emit(f"DeepSeek 请求失败 HTTP {code}：{body[:120]}")
                return
            data = json.loads(body)
            content = (
                (data.get("choices") or [{}])[0]
                .get("message", {})
                .get("content", "")
            )
            intent = extract_json_object(content)
            if not isinstance(intent, dict) or not intent.get("action"):
                self.sig_error.emit(f"DeepSeek 返回无法解析：{content[:80]}")
                return
            self.sig_intent.emit(intent)
        except Exception as exc:
            self.sig_error.emit(f"DeepSeek 解析异常：{exc}")
