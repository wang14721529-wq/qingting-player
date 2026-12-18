# -*- coding: utf-8 -*-
"""Tests for command parsing, text cleanup, wake-word gate, SRT export, and stats."""

from __future__ import annotations

import datetime

from qingting import stats
from qingting.commands import (
    apply_punctuation,
    clean_fillers,
    extract_json_object,
    format_srt,
    is_music_command,
    parse_cn_num,
    parse_ipc_command,
    parse_voice_rule,
)
from qingting.wakeword import WakeGate


def test_parse_cn_num():
    assert parse_cn_num("15") == 15
    assert parse_cn_num("十") == 10
    assert parse_cn_num("十五") == 15
    assert parse_cn_num("二十") == 20
    assert parse_cn_num("二十五") == 25
    assert parse_cn_num("两") == 2
    assert parse_cn_num("") is None
    assert parse_cn_num("未知") is None


def test_punctuation_fillers_and_whitelist():
    assert apply_punctuation("你好逗号世界句号换行下一行") == "你好，世界。\n下一行"
    assert clean_fillers("呃，放一首月光") == "放一首月光"
    assert clean_fillers("嗯，下一首") == "下一首"
    assert is_music_command("放一首久石让")
    assert is_music_command("音量小一点")
    assert not is_music_command("今天天气不错")


def test_extract_json_object():
    assert extract_json_object('{"action":"next"}') == {"action": "next"}
    assert extract_json_object('```json\n{"action":"play","keyword":"钢琴"}\n```') == {
        "action": "play",
        "keyword": "钢琴",
    }
    assert extract_json_object('Sure: {"action":"mute"} done.') == {"action": "mute"}
    assert extract_json_object("no json here") is None


def test_parse_ipc_command():
    assert parse_ipc_command("play:月光") == ("play", "月光")
    assert parse_ipc_command("VOL: 45") == ("vol", "45")
    assert parse_ipc_command("cmd: 下一首") == ("cmd", "下一首")
    assert parse_ipc_command("SHOW") == ("show", "")
    assert parse_ipc_command("  state ") == ("state", "")
    assert parse_ipc_command("") == ("", "")


def test_parse_voice_rule():
    assert parse_voice_rule("播放月光这首歌") == {"action": "play", "keyword": "月光"}
    assert parse_voice_rule("随便放点音乐") == {"action": "play", "keyword": ""}
    assert parse_voice_rule("换一首他的歌") == {"action": "play_similar"}
    assert parse_voice_rule("下一首") == {"action": "next"}
    assert parse_voice_rule("上一曲") == {"action": "prev"}
    assert parse_voice_rule("暂停播放") == {"action": "pause"}
    assert parse_voice_rule("继续") == {"action": "resume"}
    assert parse_voice_rule("声音大一点") == {"action": "volume_delta", "delta": 5}
    assert parse_voice_rule("小声点") == {"action": "volume_delta", "delta": -5}
    assert parse_voice_rule("音量 35") == {"action": "volume_set", "value": 35}
    assert parse_voice_rule("定时关闭 20") == {
        "action": "schedule",
        "minutes": 20,
        "kind": "pause",
    }
    assert parse_voice_rule("十分钟后小声点") == {
        "action": "schedule",
        "minutes": 10,
        "kind": "duck",
    }
    assert parse_voice_rule("睡前") == {"action": "macro", "name": "睡前"}
    assert parse_voice_rule("今天吃什么好呢") is None


def test_wake_gate():
    gate_off = WakeGate({"enabled": False})
    assert gate_off.hit("下一首") is True

    gate_on = WakeGate({"enabled": True, "words": ["你好轻听", "小匠"]})
    assert gate_on.hit("随便聊聊") is False
    assert gate_on.hit("你好轻听，下一首") is True
    assert gate_on.strip("你好轻听，下一首！") == "下一首"


def test_format_srt():
    t0 = datetime.datetime(2026, 1, 1, 12, 0, 0)
    t1 = t0 + datetime.timedelta(seconds=3.25)
    srt = format_srt([(t0, 2.0, "第一句"), (t1, 1.5, "第二句")])
    assert "00:00:00,000 --> 00:00:02,000" in srt
    assert "00:00:03,250 --> 00:00:04,750" in srt
    assert "第一句" in srt and "第二句" in srt
    assert format_srt([]) == ""


def test_stats_record_summary_totals(tmp_path):
    assert stats.totals(config_dir=tmp_path) == (0, 0.0)
    assert stats.record("/music/Alpha.wav", dur_ms=120000, config_dir=tmp_path)
    assert stats.record("/music/Beta.wav", dur_ms=60000, config_dir=tmp_path)
    assert stats.record("/music/Alpha.wav", dur_ms=120000, config_dir=tmp_path)

    total_plays, total_secs = stats.totals(config_dir=tmp_path)
    assert total_plays == 3
    assert abs(total_secs - 300.0) < 1e-6

    top = stats.summary(limit=5, config_dir=tmp_path)
    assert top[0][0] == "Alpha" and top[0][1] == 2
    assert top[1][0] == "Beta" and top[1][1] == 1

    rec = stats.recent(limit=2, config_dir=tmp_path)
    assert [r["name"] for r in rec] == ["Alpha", "Beta"]
    assert "Alpha" in stats.format_stats_summary(config_dir=tmp_path)
