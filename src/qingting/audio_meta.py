# -*- coding: utf-8 -*-
"""Pure-stdlib audio metadata probing (duration) and library folder scanning.

Supports zero-dependency duration probing for WAV, FLAC (STREAMINFO), and
MP3 (ID3v2 header skip + MPEG frame header + Xing/Info VBR frame count or CBR
bitrate estimation).
"""

from __future__ import annotations

import os
import wave
from typing import Iterable, List, Set, Tuple

AUDIO_EXTS: Set[str] = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".wma"}

# MPEG1 Layer III bitrate table (kbps)
_MP3_BR = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
# Sample rates keyed by MPEG version bits (3=MPEG1, 2=MPEG2, 0=MPEG2.5)
_MP3_SR = {
    3: [44100, 48000, 32000],
    2: [22050, 24000, 16000],
    0: [11025, 12000, 8000],
}


def flac_duration_ms(path: str | os.PathLike[str]) -> int:
    """Read duration in milliseconds from a FLAC STREAMINFO metadata block."""
    with open(path, "rb") as f:
        head = f.read(64)
    if not head.startswith(b"fLaC"):
        return 0
    # STREAMINFO starts at offset 8: min/max blocksize (4) + min/max framesize (6) -> 8 bytes at [18:26]
    block = head[18:26]
    if len(block) < 8:
        return 0
    val = int.from_bytes(block, "big")
    sample_rate = (val >> 44) & 0xFFFFF
    total_samples = val & ((1 << 36) - 1)
    return int(total_samples * 1000 / sample_rate) if sample_rate else 0


def mp3_duration_ms(path: str | os.PathLike[str]) -> int:
    """Estimate duration in milliseconds for an MP3 file (Xing/Info VBR or CBR)."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(4096)
    off = 0
    if head[:3] == b"ID3" and len(head) >= 10:
        b = head[6:10]
        off = 10 + ((b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3])
        if off >= len(head):
            # ID3v2 tag larger than 4 KiB: seek directly to audio frames
            with open(path, "rb") as f:
                f.seek(off)
                head = f.read(4096)
            off = 0
            audio_offset = 10 + ((b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3])
        else:
            audio_offset = off
    else:
        audio_offset = 0

    i = off
    while i + 4 <= len(head):
        if head[i] == 0xFF and (head[i + 1] & 0xE0) == 0xE0:
            break
        i += 1
    else:
        return 0

    ver = (head[i + 1] >> 3) & 0x03
    layer = (head[i + 1] >> 1) & 0x03
    bri = (head[i + 2] >> 4) & 0x0F
    sri = (head[i + 2] >> 2) & 0x03
    if bri == 0 or sri == 3 or ver == 1:
        return 0
    sr = _MP3_SR.get(ver, [44100])[min(sri, 2)]
    spf = 1152 if (ver == 3 or layer != 1) else 576

    # Check Xing / Info VBR header for exact frame count
    tag = head[i + 4 : i + 4 + 40]
    p = tag.find(b"Xing")
    if p < 0:
        p = tag.find(b"Info")
    if p >= 0 and len(tag) >= p + 12:
        flags = int.from_bytes(tag[p + 4 : p + 8], "big")
        if flags & 0x1:
            frames = int.from_bytes(tag[p + 8 : p + 12], "big")
            if frames:
                return int(frames * spf * 1000 / sr)

    br = _MP3_BR[bri] * 1000
    if br:
        payload_bytes = max(0, size - (audio_offset + (i - off)))
        return int(payload_bytes * 8 * 1000 / br)
    return 0


def wav_duration_ms(path: str | os.PathLike[str]) -> int:
    """Read exact duration in milliseconds from a WAV file."""
    with wave.open(str(path), "rb") as w:
        fr = float(w.getframerate() or 1)
        return int(w.getnframes() * 1000 / fr)


def wav_duration_sec(path: str | os.PathLike[str]) -> float:
    """Read duration in seconds from a WAV file; returns 0.0 on error."""
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return 0.0


def probe_duration_ms(path: str | os.PathLike[str]) -> int:
    """Probe audio duration in milliseconds; returns 0 if unsupported or unreadable."""
    ext = os.path.splitext(str(path))[1].lower()
    try:
        if ext == ".wav":
            return wav_duration_ms(path)
        if ext == ".flac":
            return flac_duration_ms(path)
        if ext == ".mp3":
            return mp3_duration_ms(path)
    except Exception:
        pass
    return 0


def format_ms(ms: int | float | None) -> str:
    """Format milliseconds as ``MM:SS``."""
    total = max(0, int(ms or 0))
    return f"{total // 60000:02d}:{(total // 1000) % 60:02d}"


def scan_folders(
    folders: Iterable[str | os.PathLike[str]],
    hidden: Optional[Iterable[str]] = None,
    exts: Optional[Set[str]] = None,
) -> List[Tuple[str, int, str]]:
    """Walk folders and return sorted ``[(file_path, duration_ms, root_folder), ...]``."""
    allowed_exts = exts if exts is not None else AUDIO_EXTS
    hidden_set = set(hidden or [])
    discovered: List[Tuple[str, str]] = []
    seen: Set[str] = set()

    for root_dir in folders or []:
        root_str = str(root_dir or "")
        if not root_str or not os.path.isdir(root_str):
            continue
        for cur_root, _dirs, names in os.walk(root_str):
            for name in names:
                if os.path.splitext(name)[1].lower() in allowed_exts:
                    full = os.path.join(cur_root, name)
                    if full in hidden_set or full in seen:
                        continue
                    seen.add(full)
                    discovered.append((full, root_str))

    discovered.sort(
        key=lambda t: (os.path.dirname(t[0]).lower(), os.path.basename(t[0]).lower())
    )
    return [(p, probe_duration_ms(p), r) for p, r in discovered]
