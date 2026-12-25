# Qingting (轻听)

[![CI](https://github.com/wang14721529-wq/qingting-player/actions/workflows/ci.yml/badge.svg)](https://github.com/wang14721529-wq/qingting-player/actions)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**English** | [简体中文](README.zh-CN.md)

**Qingting (轻听)** is a lightweight local desktop music player built with **PyQt6**. It focuses on fast local-folder playback, low memory overhead, zero image assets (pure `QPainter` vector icons), single-instance IPC/CLI control, and a distraction-free tray experience (**no tray balloon/toast popups — ever**).

## Why

- **Local-first & lightweight**: Plays your own audio folders (`.wav`, `.mp3`, `.flac`, `.m4a`, `.aac`, `.ogg`, `.wma`) with pure-stdlib duration probing for WAV, FLAC (`STREAMINFO`), and MP3 (CBR + Xing/Info VBR + ID3v2 skip).
- **Quiet by design**: Lives cleanly in the system tray when closed, updates the tray tooltip and context menu, and **never** shows tray balloon popups (`QSystemTrayIcon.showMessage` is intentionally unused).
- **Built for daily desk listening**: Per-track resume positions, fade in/out, A-B segment loop & bookmarks, sleep timer with fade-out, mini bar mode, favorites pinned to top, and zero-dependency Chinese pinyin initials search (`yg` -> `月光`).
- **Scriptable**: Single-instance `QLocalServer`/`QLocalSocket` IPC lets you query state or control playback from the terminal or external scripts.

## Features

| Area | Capabilities |
| --- | --- |
| Playback | Order / Repeat All / Repeat One / Shuffle, fade in/out, per-track resume positions, A-B loop & bookmarks, sleep timer (15–120 min with fade), mini mode, drag-and-drop files or folders |
| Library & Playlists | Multi-folder scanning, favorites pinned to top, per-track check/uncheck filtering, custom drag-drop & shuffle ordering, named playlists, M3U / M3U8 / JSON import & export, append-only play statistics (`stats.jsonl`) |
| Search & UI | Built-in 20,892-character pinyin initials search (zero dependencies), pure `QPainter` vector icons with LRU cache, auto/light/dark themes, edge snapping, always-on-top, zh/EN UI toggle |
| Windows Desktop | Frameless acrylic blur-behind, Win11 rounded corners, global hotkeys & media keys (`WM_HOTKEY`), taskbar thumbnail toolbar & progress (`ITaskbarList3`), optional login autostart (gracefully no-ops on Linux/macOS) |
| IPC & CLI | Single-instance guard + local socket commands (`state`, `toggle`, `next`, `prev`, `pause`, `resume`, `play:<kw>`, `vol:<0-100>`, `volup`, `voldown`, `mute`, `fav`, `favplay`, `shuffle`, `cmd:<text>`, `show`, `quit`) |
| Optional Voice Studio | Floating recorder panel (`Ctrl+Alt+R`) with VAD segmentation, min/max WAV waveform, Chinese voice commands & macros, wake-word gate, optional local ASR/TTS HTTP integration, optional OpenAI-compatible (DeepSeek) intent fallback, optional WASAPI NLMS echo cancellation, WAV-to-MP3 export via `ffmpeg`, and SRT/TXT export |

## Requirements

- **Python**: 3.9+
- **Core runtime**: `PyQt6>=6.4`
- **Optional extras** (only needed if you use Voice Studio features):
  - Recording + VAD: `pip install "qingting-player[voice]"` (`pyaudio`, `webrtcvad`)
  - Echo cancellation (Windows WASAPI loopback): `pip install "qingting-player[aec]"` (`numpy`, `soundcard`)
  - Offline acoustic wake word: `pip install "qingting-player[wakeword]"` (`openwakeword`, `numpy`)
  - MP3 export from Voice Studio: [FFmpeg](https://ffmpeg.org/download.html) on `PATH` (or configured via `QINGTING_FFMPEG` / `config.json`)
  - Optional local ASR / TTS HTTP services or an OpenAI-compatible API key configured in `config.json` (no models or binaries are bundled)

## Install

```bash
pip install .
# editable install with test dependencies
pip install -e ".[dev]"
```

## Usage

```bash
# Launch the desktop player
qingting
# or without installing console scripts
python -m qingting

# Launch scanning a specific music folder and custom config directory
qingting --folder /path/to/music --config-dir /path/to/config

# Start minimized in the system tray (no popup balloons)
qingting --silent

# Inspect library counts, config path, autostart status, and working-set memory
qingting --probe

# Print feature summary
qingting --features

# Control a running instance over single-instance IPC
qingting --cli state
qingting --cli toggle
qingting --cli next
qingting --cli "play:Moonlight"
qingting --cli "vol:45"

# Headless screenshot smoke test
QT_QPA_PLATFORM=offscreen qingting --screenshot demo.png --folder /path/to/music

# Optional crash-restart watchdog
qingting-watchdog --max 5
```

## Configuration

Configuration and play statistics live in a single directory:

| OS | Default Location |
| --- | --- |
| Windows | `%APPDATA%\Qingting\config.json` |
| Linux / macOS | `$XDG_CONFIG_HOME/qingting/config.json` (fallback: `~/.config/qingting/config.json`) |

Environment variables & CLI overrides:

| Variable / Flag | Purpose |
| --- | --- |
| `QINGTING_CONFIG_DIR` / `--config-dir` | Override configuration & `stats.jsonl` directory |
| `QINGTING_MUSIC_DIR` / `--folder` | Default or additional music library folder |
| `QINGTING_IPC_NAME` / `--ipc-name` | Override local IPC socket name (useful for isolated instances) |
| `QINGTING_FFMPEG` / `config.json -> ffmpeg_path` | Path to `ffmpeg` executable for Voice Studio MP3 export |
| `DEEPSEEK_API_KEY` / `config.json -> llm.api_key` | Optional API key for cloud voice-intent fallback |

## Limitations

1. **Windows-specific polish**: Acrylic blur, DWM rounded corners, global hotkeys, taskbar thumbnail buttons, and login autostart are Windows-only; on Linux/macOS they degrade cleanly to no-ops while core playback, playlists, search, and IPC work normally.
2. **Bilingual coverage**: The zh/EN toggle covers the main shell, search placeholder, and tray actions; deeper context menus and Chinese voice rules remain primarily in Chinese.
3. **Duration probing**: Pure-stdlib duration probing covers `.wav`, `.flac`, and `.mp3`; other Qt-supported formats (`.m4a`, `.aac`, `.ogg`, `.wma`) display `--:--` until played by `QMediaPlayer`.
4. **Voice Studio dependencies**: Recording, ASR/TTS HTTP endpoints, `ffmpeg`, and `openwakeword` are external optional components not bundled in this repository.

## Development

```bash
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest -q
```

Tests cover pure logic (config/XDG/APPDATA resolution, WAV/FLAC/MP3 duration probing, playlist sorting/stepping/M3U/JSON import-export, pinyin search, i18n, voice command rules, wake-word gating, SRT formatting, play stats), live `QLocalServer`/`QLocalSocket` IPC roundtrip, offscreen PyQt6 GUI smoke checks, and both static AST + runtime assertions that `QSystemTrayIcon.showMessage` is never invoked.

## Roadmap

Tracked in [GitHub Issues](https://github.com/wang14721529-wq/qingting-player/issues):

- [#1](https://github.com/wang14721529-wq/qingting-player/issues/1) — Linux MPRIS2 / D-Bus media key integration (preserving the zero-tray-balloon invariant)
- [#2](https://github.com/wang14721529-wq/qingting-player/issues/2) — Expand English localization coverage to secondary context menus and voice command rules

## License

MIT
