# -*- coding: utf-8 -*-
"""Tests for pure playlist view, stepping, M3U/JSON import-export, and macros."""

from __future__ import annotations

import json
import random

import pytest

from qingting.playlist import (
    allowed_indices,
    build_track_view,
    export_json,
    export_m3u,
    format_macros_text,
    import_playlist,
    next_index,
    parse_macros_text,
    unique_playlist_name,
)


def test_build_track_view_favorites_and_custom_order():
    rows = [
        ("/music/c.wav", 1000, "/music"),
        ("/music/a.wav", 2000, "/music"),
        ("/music/b.wav", 3000, "/music"),
    ]
    # Favorites pinned first, then alphabetical
    view = build_track_view(rows, favorites=["/music/c.wav"])
    assert [r[0] for r in view] == ["/music/c.wav", "/music/a.wav", "/music/b.wav"]

    # Custom order overrides default sort, new tracks appended
    custom = build_track_view(rows, custom_order=["/music/b.wav", "/music/c.wav"])
    assert [r[0] for r in custom] == ["/music/b.wav", "/music/c.wav", "/music/a.wav"]

    # Active playlist filters rows
    filtered = build_track_view(
        rows, active_list="chill", playlists={"chill": ["/music/b.wav"]}
    )
    assert [r[0] for r in filtered] == ["/music/b.wav"]


def test_next_index_modes_and_unchecked():
    files = ["a.wav", "b.wav", "c.wav", "d.wav"]
    unchecked = ["b.wav"]
    assert allowed_indices(files, unchecked) == [0, 2, 3]

    # Forward skips unchecked index 1
    assert next_index(files, 0, +1, mode=1, unchecked=unchecked) == 2
    # Wraps around in loop mode
    assert next_index(files, 3, +1, mode=1, unchecked=unchecked) == 0
    assert next_index(files, 0, -1, mode=1, unchecked=unchecked) == 3

    # Shuffle stays within allowed indices
    rng = random.Random(42)
    picks = {next_index(files, 0, +1, mode=3, unchecked=unchecked, rng=rng) for _ in range(20)}
    assert picks.issubset({0, 2, 3})

    # All unchecked -> -1
    assert next_index(files, 0, +1, mode=1, unchecked=files) == -1


def test_export_and_import_m3u_and_json(tmp_path):
    tracks = [str(tmp_path / "song1.mp3"), str(tmp_path / "song2.flac")]
    m3u_file = tmp_path / "favorites.m3u"
    assert export_m3u(tracks, m3u_file) == 2

    name, loaded = import_playlist(m3u_file)
    assert name == "favorites"
    assert loaded == tracks

    # Relative path inside m3u8 + duplicate deduplication
    m3u8 = tmp_path / "rel.m3u8"
    m3u8.write_text("#EXTM3U\nsong1.mp3\nsong1.mp3\nsub/song3.wav\n", encoding="utf-8")
    name_r, loaded_r = import_playlist(m3u8)
    assert name_r == "rel"
    assert len(loaded_r) == 2
    assert loaded_r[0] == str(tmp_path / "song1.mp3")

    # JSON export/import
    json_file = tmp_path / "night.json"
    assert export_json(tracks, json_file, playlist_name="Night Mix") == 2
    jname, jloaded = import_playlist(json_file)
    assert jname == "Night Mix"
    assert jloaded == tracks

    # Plain JSON list format
    list_json = tmp_path / "plain.json"
    list_json.write_text(json.dumps(tracks), encoding="utf-8")
    _, ploaded = import_playlist(list_json)
    assert ploaded == tracks

    # Unsupported extension
    bad = tmp_path / "bad.pls"
    bad.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        import_playlist(bad)


def test_unique_playlist_name_and_macros():
    assert unique_playlist_name("Focus", ["Chill"]) == "Focus"
    assert unique_playlist_name("Focus", ["Focus", "Focus_2"]) == "Focus_3"

    raw = "睡前 = 音量 30；定时关闭 30；随机播放\n工作 = 音量 50; 播放模式\ninvalid_line\n"
    parsed = parse_macros_text(raw)
    assert parsed == {
        "睡前": ["音量 30", "定时关闭 30", "随机播放"],
        "工作": ["音量 50", "播放模式"],
    }
    formatted = format_macros_text(parsed)
    assert parse_macros_text(formatted) == parsed
