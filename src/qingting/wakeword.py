# -*- coding: utf-8 -*-
"""Wake-word gating (zero-dependency ASR keyword gate + optional openWakeWord adapter)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

DEFAULT_WORDS: List[str] = ["小匠", "你好轻听"]


class WakeGate:
    """Keyword-based wake-word filter for transcribed speech."""

    def __init__(self, cfg: Optional[Dict[str, Any]] = None) -> None:
        c = cfg or {}
        self.enabled: bool = bool(c.get("enabled", False))
        self.words: List[str] = [
            str(w) for w in (c.get("words") or DEFAULT_WORDS) if str(w).strip()
        ]

    def hit(self, text: str) -> bool:
        """Return True if gating is disabled or ``text`` contains a wake word."""
        if not self.enabled:
            return True
        t = str(text or "")
        return any(w in t for w in self.words)

    def strip(self, text: str) -> str:
        """Strip wake words and surrounding punctuation, leaving the command body."""
        t = str(text or "")
        for w in self.words:
            t = t.replace(w, "")
        return t.strip(" ，。！？,.!?、")


class OpenWakeWordAdapter:
    """Optional acoustic wake-word adapter backed by ``openwakeword``.

    Expects 16 kHz mono 16-bit signed PCM frames (~80 ms / 1280 samples).
    """

    def __init__(self, model_name: str = "hey_jarvis") -> None:
        self.model_name = model_name
        self._model = None
        self._np = None

    def available(self) -> bool:
        try:
            import numpy  # noqa: F401
            import openwakeword  # noqa: F401

            return True
        except Exception:
            return False

    def load(self) -> bool:
        import numpy as np
        from openwakeword.model import Model

        self._np = np
        self._model = Model(wakeword_models=[self.model_name])
        return self._model is not None

    def feed(self, pcm_bytes: bytes) -> bool:
        """Feed one PCM16 audio chunk; returns True when wake-word confidence > 0.5."""
        if self._model is None or self._np is None:
            return False
        try:
            audio = self._np.frombuffer(pcm_bytes, dtype=self._np.int16)
            preds = self._model.predict(audio)
            return max(preds.values() or [0]) > 0.5
        except Exception:
            return False
