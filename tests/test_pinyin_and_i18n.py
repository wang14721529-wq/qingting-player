# -*- coding: utf-8 -*-
"""Tests for built-in pinyin initials search and zh/en localization."""

from __future__ import annotations

from qingting import i18n, pinyin


def test_pinyin_initials_and_match():
    assert pinyin.initials("月光") == "yg"
    assert pinyin.initials("久石让") == "jsr"
    assert pinyin.initials("Canon in D 钢琴") == "canonindgq"

    assert pinyin.match("yg", "月光奏鸣曲.flac")
    assert pinyin.match("JSR", "久石让 - Summer.mp3")
    assert pinyin.match("summer", "久石让 - Summer.mp3")
    assert pinyin.match("", "anything.wav")
    assert not pinyin.match("zzz", "月光奏鸣曲.flac")


def test_i18n_switching():
    try:
        i18n.set_lang("zh")
        assert not i18n.is_en()
        assert i18n.lang() == "zh"
        assert "轻听 4.1.0" in i18n.tr("app_title", ver="4.1.0")

        i18n.set_lang("en-US")
        assert i18n.is_en()
        assert i18n.lang() == "en"
        assert "Qingting 4.1.0" in i18n.tr("app_title", ver="4.1.0")
        assert i18n.tr("play") == "Play/Pause"
        assert i18n.tr("nonexistent_key") == "nonexistent_key"
    finally:
        i18n.set_lang("zh")
