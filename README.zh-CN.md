# Qingting (轻听)

[![CI](https://github.com/wang14721529-wq/qingting-player/actions/workflows/ci.yml/badge.svg)](https://github.com/wang14721529-wq/qingting-player/actions)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | **简体中文**

**Qingting (轻听)** 是一款基于 **PyQt6** 的轻量级本地桌面音乐播放器。专注本地多文件夹播放、低内存占用、零图片资源的纯矢量图标、单实例 IPC / 命令行控制，以及安静无打扰的托盘体验（**永不弹出托盘气泡/通知弹窗**）。

## 为什么做它

- **本地优先、轻巧省内存**：扫描本地音频文件夹（`.wav` / `.mp3` / `.flac` / `.m4a` / `.aac` / `.ogg` / `.wma`），用纯 Python 标准库解析 WAV、FLAC（`STREAMINFO`）和 MP3（CBR / Xing·Info VBR / ID3v2 跳过）时长，无需重型多媒体依赖。
- **零打扰托盘**：关闭窗口自动驻留系统托盘，仅更新托盘提示文字与右键菜单，**绝不调用** `QSystemTrayIcon.showMessage` 弹气泡。
- **贴合日常听歌**：逐曲断点续播、淡入淡出、A-B 段落循环与书签、定时关闭淡出、迷你控制条、收藏置顶，以及内置 20,892 字的零依赖拼音首字母搜索（输 `yg` 找「月光」）。
- **可脚本控制**：单实例 `QLocalServer`/`QLocalSocket` 本地 IPC，支持从命令行或外部脚本查询状态与控制播放。

## 功能概览

| 模块 | 已验证功能 |
| --- | --- |
| 播放控制 | 顺序 / 列表循环 / 单曲循环 / 随机播放、淡入淡出、逐曲断点续播、A-B 循环与书签、定时关闭（15–120 分钟淡出）、迷你模式、拖放文件或文件夹播放 |
| 曲库与歌单 | 多文件夹扫描、收藏置顶、单曲勾选/取消勾选过滤、拖拽排序与打乱顺序、多歌单管理、M3U / M3U8 / JSON 导入导出、追加式播放统计（`stats.jsonl`） |
| 搜索与界面 | 内置 20,892 字拼音首字母搜索（零第三方依赖）、纯 `QPainter` 矢量图标（带 LRU 缓存）、跟随系统/浅色/深色主题、贴边吸附、窗口置顶、中英双语切换 |
| Windows 桌面增强 | 无边框毛玻璃（Acrylic）、Win11 圆角、全局热键与多媒体键（`WM_HOTKEY`）、任务栏缩略图控制按钮与进度（`ITaskbarList3`）、可选开机自启动（Linux/macOS 自动优雅降级） |
| IPC 与命令行 | 单实例防多开 + 本地指令：`state`、`toggle`、`next`、`prev`、`pause`、`resume`、`play:<关键词>`、`vol:<0-100>`、`volup`、`voldown`、`mute`、`fav`、`favplay`、`shuffle`、`cmd:<指令>`、`show`、`quit` |
| 可选录音室 | 独立小窗（`Ctrl+Alt+R`），支持 VAD 分段录音、WAV 包络波形、中文语音指令与宏命令、唤醒词门控、可选本地 ASR/TTS HTTP 接入、可选 DeepSeek 兼容意图兜底、可选 WASAPI 环回回声消除、经 `ffmpeg` 导出 MP3 及导出 TXT/SRT |

## 运行环境

- **Python**：3.9+
- **核心依赖**：`PyQt6>=6.4`
- **可选依赖**（仅在使用录音室进阶功能时按需安装）：
  - 录音与 VAD：`pip install "qingting-player[voice]"`（`pyaudio`、`webrtcvad`）
  - 麦克风回声消除：`pip install "qingting-player[aec]"`（`numpy`、`soundcard`）
  - 离线声学唤醒：`pip install "qingting-player[wakeword]"`（`openwakeword`、`numpy`）
  - 录音导出 MP3：从 [FFmpeg 官网](https://ffmpeg.org/download.html) 安装并加入 `PATH`（或通过 `QINGTING_FFMPEG` / `config.json` 指定）
  - 可选本地 ASR / TTS 服务或 DeepSeek API 密钥需自行配置，本仓库不包含任何模型权重或二进制程序

## 安装

```bash
pip install .
# 开发与测试安装
pip install -e ".[dev]"
```

## 用法

```bash
# 启动播放器
qingting
# 或以模块方式运行
python -m qingting

# 指定音乐文件夹与独立配置目录启动
qingting --folder /path/to/music --config-dir /path/to/config

# 静默启动到托盘（无弹窗）
qingting --silent

# 查看曲库数量、配置路径、自启动状态与内存占用
qingting --probe

# 查看功能清单
qingting --features

# 通过单实例 IPC 控制正在运行的轻听
qingting --cli state
qingting --cli toggle
qingting --cli next
qingting --cli "play:月光"
qingting --cli "vol:45"

# 无头模式截图自检
QT_QPA_PLATFORM=offscreen qingting --screenshot demo.png --folder /path/to/music

# 可选崩溃重启看门狗
qingting-watchdog --max 5
```

## 配置说明

配置与播放统计统一保存在单一目录中：

| 系统 | 默认路径 |
| --- | --- |
| Windows | `%APPDATA%\Qingting\config.json` |
| Linux / macOS | `$XDG_CONFIG_HOME/qingting/config.json`（回退 `~/.config/qingting/config.json`） |

支持的环境变量与命令行参数：

| 环境变量 / 参数 | 作用 |
| --- | --- |
| `QINGTING_CONFIG_DIR` / `--config-dir` | 指定配置与 `stats.jsonl` 目录 |
| `QINGTING_MUSIC_DIR` / `--folder` | 指定默认或追加音乐文件夹 |
| `QINGTING_IPC_NAME` / `--ipc-name` | 自定义本地 IPC 套接字名（便于隔离多套配置） |
| `QINGTING_FFMPEG` / `config.json -> ffmpeg_path` | 指定 `ffmpeg` 可执行文件路径（录音导出 MP3 用） |
| `DEEPSEEK_API_KEY` / `config.json -> llm.api_key` | 可选 DeepSeek 兼容接口密钥 |

## 已知限制

1. **Windows 专属特性**：毛玻璃、Win11 圆角、全局热键、任务栏缩略图按钮与注册表开机自启动仅在 Windows 生效；Linux/macOS 自动安全降级，不影响主界面播放、歌单、搜索与 IPC。
2. **双语覆盖范围**：中英双语目前覆盖主窗口外壳、搜索提示与托盘主菜单，深层右键菜单与语音规则以中文为主。
3. **列表时长探测**：纯标准库解析支持 `.wav` / `.flac` / `.mp3`；其余 Qt 支持格式（`.m4a` / `.aac` / `.ogg` / `.wma`）在列表里显示 `--:--`，播放后由 `QMediaPlayer` 报告实际时长。
4. **录音室外部依赖**：麦克风录音、ASR/TTS HTTP 服务、`ffmpeg` 与 `openwakeword` 均为可选外部组件，不随包附带。

## 开发与测试

```bash
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest -q
```

测试覆盖：配置路径解析与旧字段迁移、WAV/FLAC/MP3 时长解析、歌单排序/步进/M3U 与 JSON 导入导出、拼音首字母搜索、双语文案、中文语音规则、唤醒词门控、SRT 格式化、播放统计、本地 `QLocalServer`/`QLocalSocket` 通信、无头 `offscreen` PyQt6 界面冒烟测试，以及静态 AST 与运行时双重断言确保绝不触发托盘弹窗。

## 路线图（Roadmap）

对应追踪于 [GitHub Issues](https://github.com/wang14721529-wq/qingting-player/issues)：

- [#1](https://github.com/wang14721529-wq/qingting-player/issues/1) — 支持 Linux MPRIS2 / D-Bus 媒体键集成（继续坚守无托盘弹窗原则）
- [#2](https://github.com/wang14721529-wq/qingting-player/issues/2) — 将英文双语化覆盖扩展至深层右键菜单与语音指令规则模板

## 许可证

MIT
