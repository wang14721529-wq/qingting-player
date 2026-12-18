# -*- coding: utf-8 -*-
"""Pure-Python voice/text command parsing, IPC parsing, text cleanup, and SRT export."""

from __future__ import annotations

import datetime
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

_CN_DIGIT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

_PUNC_MAP = [
    ("逗号", "，"),
    ("句号", "。"),
    ("问号", "？"),
    ("感叹号", "！"),
    ("冒号", "："),
    ("顿号", "、"),
    ("换行", "\n"),
    ("空格", " "),
]

_FILLER_RE = re.compile(
    r"(?:^|(?<=[，。！？,.!?；;：:\s]))(?:呃+|嗯+|啊+|哦+|那个|这个|就是|然后|反正)[，,]?"
)

_MUSIC_CMD_RE = re.compile(
    r"(放|播放|来首|来一|我想听|暂停|继续|下一首|下一曲|上一首|上一曲|"
    r"音量|声音[大小]|静音|收藏|歌单|随机|模式|定时|睡前|朗读|搜索|统计|"
    r"提醒|打开轻听|退出|换一首|切歌)"
)

_PLAY_VERBS = [
    "播放音乐",
    "放点音乐",
    "播放歌曲",
    "来首歌",
    "点首歌",
    "我想听",
    "随便放",
    "播放",
    "来一首",
    "来首",
    "放一首",
    "换一首",
    "放歌",
    "点歌",
    "放点",
    "放",
    "点",
    "换",
]

_PLAY_SUFFIXES = ("的音乐", "歌曲", "音乐", "这首歌", "歌", "一首")


def parse_cn_num(text: str | int | None) -> Optional[int]:
    """Parse Arabic digits or simple Chinese numerals (e.g. '十', '十五', '二十', '两')."""
    s = str(text or "").strip()
    if s.isdigit():
        return int(s)
    if not s:
        return None
    if "十" in s:
        left, _, right = s.partition("十")
        if left and left not in _CN_DIGIT:
            return None
        if right and right not in _CN_DIGIT:
            return None
        tens = _CN_DIGIT.get(left, 1) if left else 1
        ones = _CN_DIGIT.get(right, 0) if right else 0
        return tens * 10 + ones
    if len(s) == 1:
        return _CN_DIGIT.get(s)
    total = 0
    for ch in s:
        if ch not in _CN_DIGIT:
            return None
        total = total * 10 + _CN_DIGIT[ch]
    return total


def apply_punctuation(text: str) -> str:
    """Convert spoken Chinese punctuation words into punctuation marks."""
    t = str(text or "")
    for spoken, mark in _PUNC_MAP:
        t = t.replace(spoken, mark)
    return t


def clean_fillers(text: str) -> str:
    """Remove leading or post-punctuation Chinese verbal fillers."""
    return _FILLER_RE.sub("", str(text or ""))


def is_music_command(text: str) -> bool:
    """Return True if ``text`` matches the music-command whitelist."""
    return bool(_MUSIC_CMD_RE.search(str(text or "")))


def extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    """Extract a JSON object from LLM text (tolerates markdown fences and prose)."""
    t = str(text or "").strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        obj = json.loads(t)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def parse_ipc_command(raw: str) -> Tuple[str, str]:
    """Normalize a raw IPC command into ``(verb, argument)``.

    Examples:
        ``"play:Moonlight"`` -> ``("play", "Moonlight")``
        ``"vol:50"`` -> ``("vol", "50")``
        ``"  STATE  "`` -> ``("state", "")``
    """
    text = str(raw or "").strip()
    low = text.lower()
    if not low:
        return "", ""
    for prefix in ("cmd:", "play:", "vol:"):
        if low.startswith(prefix):
            return prefix[:-1], text[len(prefix) :].strip()
    if "show" in low:
        return "show", ""
    return low, ""


def parse_voice_rule(text: str) -> Optional[Dict[str, Any]]:
    """Parse a Chinese voice/text command using deterministic local rules.

    Returns an intent dict (e.g. ``{"action": "play", "keyword": "..."}``) or
    ``None`` when no local rule matches (allowing an optional LLM fallback).
    """
    t = re.sub(r"[\s，。！？；：、,.!?;:~～…—\-_]+", "", str(text or "")).lower()
    if not t:
        return None

    # Multi-turn follow-up checked before generic "换" prefix
    if t in ("换一首他的歌", "换一首她的歌", "再放一首", "换一个", "换一首"):
        return {"action": "play_similar"}

    if t in ("下一首", "下一曲", "切歌", "换下一首", "切下一首"):
        return {"action": "next"}
    if t in ("上一首", "上一曲", "换上一首"):
        return {"action": "prev"}
    if t in ("暂停", "停止", "停止播放", "暂停播放"):
        return {"action": "pause"}
    if t in ("继续", "播放"):
        return {"action": "resume"}
    if t in (
        "声音大一点",
        "声音大点",
        "音量大一点",
        "音量大点",
        "大点声",
        "大声一点",
        "大声点",
        "音量加",
        "音量增加",
    ):
        return {"action": "volume_delta", "delta": 5}
    if t in (
        "声音小一点",
        "声音小点",
        "音量小一点",
        "音量小点",
        "小点声",
        "小声一点",
        "小声点",
        "音量减",
        "音量减小",
    ):
        return {"action": "volume_delta", "delta": -5}
    if t in ("静音", "取消静音", "消音"):
        return {"action": "mute"}
    if t in ("这首好听", "收藏这首歌", "收藏", "这首歌好听"):
        return {"action": "fav"}
    if t in ("放收藏的歌", "放收藏", "播放收藏", "放喜爱的歌"):
        return {"action": "favplay"}
    if t in ("放歌单", "播放全部", "随机播放", "顺序播放"):
        return {"action": "shuffle"}
    if t in ("现在几点", "几点了", "现在时间"):
        return {"action": "time_now"}
    if t in ("今天星期几", "今天几号"):
        return {"action": "date_now"}
    if t in ("播放模式", "切换模式"):
        return {"action": "cycle_mode"}

    # Absolute volume: 音量 30
    mv = re.match(r"^音量(\d{1,3})$", t)
    if mv:
        return {"action": "volume_set", "value": max(0, min(100, int(mv.group(1))))}

    # Sleep timer: 定时关闭 30
    ms_ = re.match(r"^定时关闭(\d+)$", t)
    if ms_:
        return {"action": "schedule", "minutes": int(ms_.group(1)), "kind": "pause"}

    # Relative schedule: 十分钟后暂停 / 半小时 -> X分钟后小声点
    mm = re.match(
        r"^(\d+|[一二三四五六七八九十两]+)(分钟|小时|秒)后"
        r"(暂停|停止|关闭|小声点|调小|音量小)$",
        t,
    )
    if mm:
        num = parse_cn_num(mm.group(1))
        if not num:
            return {"action": "schedule_invalid"}
        unit = mm.group(2)
        minutes = num * 60 if unit == "小时" else (num / 60.0 if unit == "秒" else num)
        kind = "duck" if mm.group(3) in ("小声点", "调小", "音量小") else "pause"
        return {"action": "schedule", "minutes": int(max(1, minutes)), "kind": kind}

    if t in ("睡前", "我要睡了", "睡觉模式"):
        return {"action": "macro", "name": "睡前"}
    if t in ("朗读这段", "朗读剪贴板", "读一下这段", "朗读"):
        return {"action": "tts_clipboard"}
    if t in ("播放统计", "统计", "我的最爱"):
        return {"action": "stats"}
    if t in ("导出歌单", "导出播放列表"):
        return {"action": "quick_export"}
    if t in ("导入歌单",):
        return {"action": "hint", "message": "请用托盘 → 工具 → 导入歌单（需要选文件）"}
    if t in ("快捷键", "快捷键设置"):
        return {"action": "hint", "message": "请用托盘 → 工具 → 快捷键设置"}
    if t in ("宏命令", "宏设置", "编辑宏"):
        return {"action": "hint", "message": "请用托盘 → 工具 → 宏命令编辑"}
    if t in ("切换语言", "english", "英文界面", "中文界面"):
        return {"action": "toggle_lang"}
    if t in ("保存书签", "保存ab书签", "保存a-b书签"):
        return {"action": "hint", "message": "请用列表右键 → 保存为 A-B 书签"}

    # Play-song prefix rules
    for verb in _PLAY_VERBS:
        if t.startswith(verb):
            kw = t[len(verb) :]
            for suf in _PLAY_SUFFIXES:
                if kw.endswith(suf):
                    kw = kw[: -len(suf)]
                    break
            kw = kw.strip()
            if kw in ("", "首", "点", "一个", "些"):
                kw = ""
            return {"action": "play", "keyword": kw}

    return None


def _srt_timestamp(seconds: float) -> str:
    secs = max(0.0, float(seconds))
    h = int(secs // 3600)
    m = int((secs % 3600) // 60)
    s = int(secs % 60)
    ms = int(round((secs - int(secs)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_srt(
    segments: Sequence[Tuple[datetime.datetime, float, str]],
) -> str:
    """Build SRT subtitle text from ``[(start_datetime, duration_sec, text), ...]``."""
    valid = [seg for seg in segments if seg[2]]
    if not valid:
        return ""
    base = valid[0][0]
    lines: List[str] = []
    for idx, (t0, dur, text) in enumerate(valid, 1):
        start = max(0.0, (t0 - base).total_seconds())
        end = start + max(0.5, float(dur))
        lines.extend([str(idx), f"{_srt_timestamp(start)} --> {_srt_timestamp(end)}", text, ""])
    return "\n".join(lines)
