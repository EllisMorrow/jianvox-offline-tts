# 朗文舟 ReadSkiff · 离线朗读

> 让文字乘声音远行。  
> 轻量、自然、完全离线的 Windows 语音朗读软件（由原「聆笺 JianVox」升级而来，v1.0.0 全面切换至 Audio8 TTS + audio.cpp 架构）。

## 主要功能

- **多音色离线中文朗读**：基于 `Audio8 TTS Realistic Air 0.6B (Q8_0)` 与纯 C++ 引擎 `audio.cpp`，原生 44.1 kHz 输出，内置 3 种精选中文预设音色（基于 `Edge0-AI/Audio8_TTS` 公开示例参考音频配置，详见 [THIRD_PARTY.md](THIRD_PARTY.md)），支持一键试听且切换音色无需重载模型。
- **开箱即用，内置一键准备**：下载独立 Windows 客户端 ZIP 解压即用，无需安装 Python、CUDA Toolkit 或运行外部下载脚本；在「设置 → 模型管理」中一键下载并 SHA-256 校验模型与推理组件（支持断点续传、暂停/继续、卸载显存与删除模型）。
- **全局划词朗读与托盘运行**：默认 `F4` 划词朗读（剪贴板主通道 + UIA 备用通道）、`F6` 停止、`F7` 暂停/继续，支持自定义快捷键与优先接管。
- **朗读增强与 MP3 导出**：支持 0.75×–1.50× 保持音调变速、0%–150% 音量调节（含柔和限幅）、Markdown 符号屏蔽、单文件/分章 MP3 导出及耗时预估（内置 libsndfile MP3 编码，无需额外安装 FFmpeg）。
- **严格离线与隐私保护**：正文仅在内存中处理，不上传云端、不保存朗读历史、不记录含正文日志；本地推理服务仅绑定 `127.0.0.1` 随机端口并禁用 WebUI。

## 快速开始（Windows 客户端）

1. 前往本仓库 **Releases** 页面下载 `ReadSkiff-v1.0.0-windows-x64.zip`（约 36 MB）。
2. 解压至任意普通文件夹（建议非 C 盘受保护目录）。
3. 双击 `ReadSkiff.exe` 启动软件。
4. 打开左侧 **设置 → 模型管理 · Audio8 本地语音**，点击 **一键准备模型**，等待自动下载与校验完成。
5. 选中任意文字按下 `F4`，即可开始离线朗读。

## 内置音色

所有预设音色共用同一个 Audio8 0.6B 模型，基于 `Edge0-AI/Audio8_TTS` 公开示例参考音频配置，相关资源来源及许可说明见 [THIRD_PARTY.md](THIRD_PARTY.md)：

| 显示名称 | 内部标识 | 特点 |
| --- | --- | --- |
| 默认声音 · Audio8 原生 | `default` | 模型默认原生声音 |
| 温和女声 · 轻松自然 | `zh_casual_gentle` | 日常对话感强，自然轻松 |
| 沉稳男声 · 旁白叙述 | `zh_narrator_calm` | 叙事平稳，适合长篇朗读 |

## 硬件与运行要求

- **操作系统**：Windows 10 / 11 (x64)。
- **推荐配置（GPU 加速）**：支持 CUDA 13.3 的 NVIDIA 显卡与较新版本驱动（本机实测：RTX 3060 12GB / 驱动 610.88，冷加载约 2.0 秒，生成速度约 2.5×–2.9× 实时，总磁盘占用约 2.52 GB）。
- **备用方案（CPU 后端）**：无 NVIDIA 显卡或驱动版本较旧时，可在「设置 → 模型管理」中切换为 `CPU` 后端独立运行（本机实测 RTF ≈ 3.0，速度较慢但完全可用）。
- **未验证环境**：暂未在 AMD / Intel GPU 或全新裸机系统上完成实测。

## 源码运行与构建（开发者）

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python main.py
```

构建独立 Windows 客户端：

```powershell
.\scripts\build_exe.ps1
```

## 安全与许可证

- 源码遵循 [LICENSE](LICENSE)，第三方组件与模型授权详见 [THIRD_PARTY.md](THIRD_PARTY.md)。
- 本地推理服务仅监听 `127.0.0.1` 且无外部网络暴露；内置下载器仅允许官方 HTTPS 白名单源并强制校验 SHA-256 及防 ZIP 路径穿越/符号链接/解压炸弹。
- 本项目为个人自用升级维护版本，不承诺长期商业支持或高频更新。
