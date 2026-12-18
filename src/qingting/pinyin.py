# -*- coding: utf-8 -*-
"""Pinyin initials matching (built-in 20,892-character table, zero runtime dependencies)."""

from __future__ import annotations

from .pinyin_table import table


def initials(text: str) -> str:
    """Extract pinyin initials for CJK characters while keeping ASCII alphanumerics."""
    tbl = table()
    out = []
    for ch in str(text or ""):
        if "\u4e00" <= ch <= "\u9fff":
            out.append(tbl.get(ch, ""))
        elif ch.isalnum() and ord(ch) < 128:
            out.append(ch.lower())
    return "".join(out)


def match(query: str, name: str) -> bool:
    """Match a search query by direct substring or pinyin initials."""
    q = str(query or "").lower().replace(" ", "")
    if not q:
        return True
    n = str(name or "").lower().replace(" ", "")
    if q in n:
        return True
    return q in initials(name)
