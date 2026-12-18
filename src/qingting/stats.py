# -*- coding: utf-8 -*-
"""Append-only play statistics stored as JSON Lines (``stats.jsonl``)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import get_config_dir


def stats_path(config_dir: Optional[str | os.PathLike[str]] = None) -> Path:
    """Return the path to ``stats.jsonl`` inside the config directory."""
    return get_config_dir(config_dir, create=True) / "stats.jsonl"


def record(
    file_path: str,
    dur_ms: int = 0,
    pos_ms: int = 0,
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> bool:
    """Append a play event (should be called when playback actually starts)."""
    try:
        name = os.path.splitext(os.path.basename(file_path))[0]
        entry = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "name": name,
            "path": file_path,
            "dur_ms": int(dur_ms or 0),
            "pos_ms": int(pos_ms or 0),
        }
        p = stats_path(config_dir)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def load_all(
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> List[Dict[str, Any]]:
    """Read all valid records from ``stats.jsonl``."""
    rows: List[Dict[str, Any]] = []
    try:
        with open(stats_path(config_dir), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except FileNotFoundError:
        pass
    return rows


def summary(
    limit: int = 10,
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> List[Tuple[str, int, float]]:
    """Return ``[(track_name, play_count, total_seconds)]`` sorted descending by count."""
    agg: Dict[str, Tuple[int, float]] = {}
    for r in load_all(config_dir=config_dir):
        name = str(r.get("name") or "?")
        cnt, secs = agg.get(name, (0, 0.0))
        agg[name] = (cnt + 1, secs + (r.get("dur_ms") or 0) / 1000.0)
    items = sorted(agg.items(), key=lambda kv: (-kv[1][0], kv[0]))
    return [(k, v[0], v[1]) for k, v in items[:limit]]


def totals(
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> Tuple[int, float]:
    """Return ``(total_plays, total_seconds)``."""
    rows = load_all(config_dir=config_dir)
    return len(rows), sum((r.get("dur_ms") or 0) for r in rows) / 1000.0


def recent(
    limit: int = 20,
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> List[Dict[str, Any]]:
    """Return the most recent play records in reverse chronological order."""
    rows = load_all(config_dir=config_dir)
    return rows[-limit:][::-1]


def format_stats_summary(
    limit: int = 10,
    *,
    config_dir: Optional[str | os.PathLike[str]] = None,
) -> str:
    """Format a human-readable top-N play statistics summary."""
    rows = summary(limit=limit, config_dir=config_dir)
    total, secs = totals(config_dir=config_dir)
    if not rows:
        return "还没有播放记录"
    lines = [
        f"总播放 {total} 次，累计 {int(secs) // 60} 分 {int(secs) % 60} 秒",
        "",
    ]
    for i, (name, cnt, dur_s) in enumerate(rows, 1):
        lines.append(f"{i:2d}. {name[:38]:<38s} {cnt} 次 / {int(dur_s // 60)} 分")
    return "\n".join(lines)
