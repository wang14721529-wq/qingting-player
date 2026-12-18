# -*- coding: utf-8 -*-
"""Pure playlist logic: view sorting, filtering, stepping, M3U/JSON import & export."""

from __future__ import annotations

import json
import os
import random
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# (icon_name, display_label_zh)
MODES: List[Tuple[str, str]] = [
    ("order", "顺序播放"),
    ("loop", "列表循环"),
    ("loop1", "单曲循环"),
    ("shuffle", "随机播放"),
]

TrackRow = Tuple[str, int, str]  # (path, duration_ms, root_folder)


def build_track_view(
    rows_all: Sequence[TrackRow],
    *,
    active_list: str = "",
    playlists: Optional[Dict[str, List[str]]] = None,
    custom_order: Optional[Sequence[str]] = None,
    favorites: Optional[Iterable[str]] = None,
) -> List[TrackRow]:
    """Filter by active playlist and sort by custom order or favorites-first."""
    rows = list(rows_all)
    pls = playlists or {}
    if active_list and active_list in pls:
        allow = set(pls[active_list])
        rows = [r for r in rows if r[0] in allow]

    order = list(custom_order or [])
    favs = set(favorites or [])
    if order:
        idx = {p: i for i, p in enumerate(order)}
        rows.sort(key=lambda r: (idx.get(r[0], 10**9), r[0]))
    else:
        rows.sort(
            key=lambda r: (
                r[0] not in favs,
                os.path.dirname(r[0]).lower(),
                os.path.basename(r[0]).lower(),
            )
        )
    return rows


def allowed_indices(
    files: Sequence[str],
    unchecked: Optional[Iterable[str]] = None,
) -> List[int]:
    """Return indices of tracks that are currently checked (eligible for playback)."""
    skip = set(unchecked or [])
    return [i for i, f in enumerate(files) if f not in skip]


def next_index(
    files: Sequence[str],
    current: int,
    delta: int,
    *,
    mode: int = 1,
    unchecked: Optional[Iterable[str]] = None,
    rng: Optional[random.Random] = None,
) -> int:
    """Compute the next track index given playback mode and direction (+1 / -1).

    Returns ``-1`` when no eligible track exists.
    """
    if not files:
        return -1
    allowed = allowed_indices(files, unchecked)
    if not allowed:
        return -1
    if mode == 3:  # shuffle
        chooser = rng.choice if rng is not None else random.choice
        return chooser(allowed)

    pos = allowed.index(current) if current in allowed else -1
    if pos == -1:
        return allowed[0] if delta > 0 else allowed[-1]

    nxt = pos + delta
    if nxt >= len(allowed):
        nxt = 0 if mode in (0, 1) else -1
    if nxt < 0:
        nxt = len(allowed) - 1 if mode in (0, 1) else -1
    return allowed[nxt] if 0 <= nxt < len(allowed) else -1


def unique_playlist_name(base: str, existing: Iterable[str]) -> str:
    """Deduplicate a playlist name against existing names."""
    existing_set = set(existing)
    clean = (base or "").strip() or "导入歌单"
    name = clean
    idx = 2
    while name in existing_set:
        name = f"{clean}_{idx}"
        idx += 1
    return name


def export_m3u(paths: Sequence[str], out_path: str | os.PathLike[str]) -> int:
    """Export track paths to standard UTF-8 M3U format (VLC / foobar compatible)."""
    lines = ["#EXTM3U"]
    for p in paths:
        name = os.path.splitext(os.path.basename(p))[0]
        lines.append(f"#EXTINF:-1,{name}")
        lines.append(p)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(paths)


def export_json(
    paths: Sequence[str],
    out_path: str | os.PathLike[str],
    *,
    playlist_name: Optional[str] = None,
) -> int:
    """Export track paths to Qingting JSON playlist format."""
    items = [
        {"name": os.path.splitext(os.path.basename(p))[0], "path": p}
        for p in paths
    ]
    payload: Dict[str, object] = {"version": 1, "app": "Qingting", "items": items}
    if playlist_name:
        payload["name"] = playlist_name
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return len(items)


def import_playlist(file_path: str | os.PathLike[str]) -> Tuple[str, List[str]]:
    """Import an ``.m3u``, ``.m3u8``, or ``.json`` playlist.

    Returns ``(playlist_name, deduplicated_paths)``.
    """
    fpath = str(file_path)
    name = os.path.splitext(os.path.basename(fpath))[0]
    ext = os.path.splitext(fpath)[1].lower()
    paths: List[str] = []

    if ext in (".m3u", ".m3u8"):
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if not os.path.isabs(line):
                    line = os.path.normpath(os.path.join(os.path.dirname(fpath), line))
                paths.append(line)
    elif ext == ".json":
        with open(fpath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for it in data.get("items") or []:
                if isinstance(it, dict):
                    p = it.get("path") or it.get("file") or ""
                    if p:
                        paths.append(str(p))
            if data.get("name"):
                name = str(data["name"])
        elif isinstance(data, list):
            for it in data:
                if isinstance(it, str) and it:
                    paths.append(it)
                elif isinstance(it, dict) and (it.get("path") or it.get("file")):
                    paths.append(str(it.get("path") or it.get("file")))
    else:
        raise ValueError(f"Unsupported playlist format: {ext} (expected .m3u/.m3u8/.json)")

    seen = set()
    out: List[str] = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return name, out


def parse_macros_text(text: str) -> Dict[str, List[str]]:
    """Parse multi-line ``macro_name = cmd1 ; cmd2`` text into a macro dict."""
    macros: Dict[str, List[str]] = {}
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        name, _, body = line.partition("=")
        cmds = [c.strip() for c in re.split(r"[;；]", body) if c.strip()]
        if name.strip() and cmds:
            macros[name.strip()] = cmds
    return macros


def format_macros_text(macros: Dict[str, Sequence[str]]) -> str:
    """Format a macro dictionary back into editable multi-line text."""
    return "\n".join(f"{k} = {'；'.join(v)}" for k, v in (macros or {}).items())
