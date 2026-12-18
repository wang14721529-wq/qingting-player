# -*- coding: utf-8 -*-
"""Tests for pure-stdlib audio duration probing and library scanning."""

from __future__ import annotations

import wave
from pathlib import Path

from qingting.audio_meta import (
    format_ms,
    probe_duration_ms,
    scan_folders,
    wav_duration_sec,
)


def _write_wav(path: Path, seconds: float, rate: int = 16000) -> None:
    frames = int(rate * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * frames)


def _write_synthetic_flac(path: Path, sample_rate: int, total_samples: int) -> None:
    # Minimal FLAC header: "fLaC" (4) + block header (4) + min/max block (4) + min/max frame (6)
    # + 8-byte STREAMINFO packed field: sample_rate (20 bits) | channels-1 (3) | bps-1 (5) | total_samples (36)
    packed = (sample_rate << 44) | (1 << 41) | (15 << 36) | (total_samples & ((1 << 36) - 1))
    header = b"fLaC" + b"\x80\x00\x00\x22" + (b"\x00" * 10) + packed.to_bytes(8, "big") + (b"\x00" * 16)
    path.write_bytes(header)


def _write_synthetic_mp3_xing(path: Path, frames: int) -> None:
    # MPEG1 Layer III (ver=3, layer=1 -> 0xFB), bitrate idx=9 (128 kbps), sr idx=0 (44100 Hz) -> 0x90
    frame_hdr = bytes([0xFF, 0xFB, 0x90, 0x00])
    # Padding + Xing tag with frames flag (0x1) + 4-byte frame count
    xing = b"\x00" * 16 + b"Xing" + (1).to_bytes(4, "big") + frames.to_bytes(4, "big")
    path.write_bytes(frame_hdr + xing + b"\x00" * 128)


def _write_synthetic_mp3_cbr(path: Path, payload_bytes: int, with_id3: bool = False) -> None:
    frame_hdr = bytes([0xFF, 0xFB, 0x90, 0x00])  # 128 kbps, 44100 Hz
    id3 = b""
    if with_id3:
        # 20-byte ID3v2 body (syncsafe size=20)
        id3 = b"ID3\x03\x00\x00\x00\x00\x00\x14" + (b"\x00" * 20)
    body = frame_hdr + (b"\x00" * (payload_bytes - len(frame_hdr)))
    path.write_bytes(id3 + body)


def test_probe_wav_duration(tmp_path):
    p = tmp_path / "tone.wav"
    _write_wav(p, seconds=2.5, rate=16000)
    assert probe_duration_ms(p) == 2500
    assert abs(wav_duration_sec(p) - 2.5) < 1e-6


def test_probe_flac_duration(tmp_path):
    p = tmp_path / "track.flac"
    _write_synthetic_flac(p, sample_rate=44100, total_samples=44100 * 12)
    assert probe_duration_ms(p) == 12000


def test_probe_mp3_xing_vbr_duration(tmp_path):
    p = tmp_path / "vbr.mp3"
    # 100 frames * 1152 samples/frame / 44100 Hz = 2612 ms
    _write_synthetic_mp3_xing(p, frames=100)
    assert probe_duration_ms(p) == int(100 * 1152 * 1000 / 44100)


def test_probe_mp3_cbr_duration_with_id3(tmp_path):
    p = tmp_path / "cbr.mp3"
    # 16000 bytes at 128 kbps = 1000 ms
    _write_synthetic_mp3_cbr(p, payload_bytes=16000, with_id3=True)
    assert probe_duration_ms(p) == 1000


def test_probe_invalid_or_unknown_returns_zero(tmp_path):
    bad = tmp_path / "corrupt.mp3"
    bad.write_bytes(b"not-an-mp3")
    assert probe_duration_ms(bad) == 0

    txt = tmp_path / "readme.txt"
    txt.write_text("hello", encoding="utf-8")
    assert probe_duration_ms(txt) == 0


def test_format_ms():
    assert format_ms(0) == "00:00"
    assert format_ms(65000) == "01:05"
    assert format_ms(None) == "00:00"
    assert format_ms(-500) == "00:00"


def test_scan_folders_respects_exts_hidden_and_sorting(tmp_path):
    sub = tmp_path / "album"
    sub.mkdir()
    a = tmp_path / "b_song.wav"
    b = tmp_path / "a_song.wav"
    c = sub / "nested.flac"
    ignored = tmp_path / "notes.txt"
    _write_wav(a, 1.0)
    _write_wav(b, 2.0)
    _write_synthetic_flac(c, 48000, 48000 * 3)
    ignored.write_text("ignore", encoding="utf-8")

    rows = scan_folders([tmp_path], hidden=[str(a)])
    paths = [r[0] for r in rows]
    durs = {r[0]: r[1] for r in rows}
    assert str(a) not in paths
    assert str(b) in paths
    assert str(c) in paths
    assert str(ignored) not in paths
    assert durs[str(b)] == 2000
    assert durs[str(c)] == 3000
