<div align="center">
  <img src="docs/illustrations/jianvox-hero.png" alt="选中屏幕上的文字，聆笺将它化作自然的声音，陪伴阅读与学习。" width="100%" />

  <h1>聆笺 · JianVox</h1>
  <p><strong>让文字，自然地成为声音。</strong></p>
  <p>一款在 Windows 本地运行的离线划词朗读与 MP3 导出助手。<br />选中文字，即刻聆听 · 自然语音 · 完全离线</p>

  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/tag/v1.1.0"><img alt="下载 Windows 客户端 v1.1.0" src="https://img.shields.io/badge/下载_Windows_客户端-v1.1.0-357A70?style=for-the-badge" /></a>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases"><img alt="全部版本 Releases" src="https://img.shields.io/badge/全部版本-Releases-68758A?style=for-the-badge" /></a>
  </p>
  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml"><img alt="Source checks" src="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml/badge.svg?branch=main" /></a>
    <img alt="Windows 10/11 x64" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-4E6B8A" />
    <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-777777" /></a>
    <img alt="Local AI" src="https://img.shields.io/badge/AI-Local%20%26%20Offline-357A70" />
  </p>
  <p>
    简体中文 ·
    <a href="README.en.md">English</a> ·
    <a href="#快速开始">快速开始</a> ·
    <a href="#主要功能">主要功能</a> ·
    <a href="#界面与主题">界面与主题</a> ·
    <a href="#运行要求">运行要求</a>
  </p>
  <sub>v1.1.0 为当前预发布版本；v0.9.1 仍为最新稳定版。首次准备需要联网，完成后朗读可完全离线。</sub>
</div>

## 为什么是聆笺？

有些文字适合看，有些文字更适合听。

阅读长文、学习资料、笔记或文章时，不必复制到网页，也不必把内容交给云端。只需选中文字，按下一个快捷键，就可以听到由本地 AI 生成的自然语音。

| 读书与长文 | 学习与复习 | 让文字随身听 |
| :---: | :---: | :---: |
| 减轻持续盯屏的阅读负担 | 用听觉辅助理解和回顾 | 将文章导出为单篇或分章 MP3 |

## 快速开始

**① 下载客户端 → ② 解压并打开 → ③ 一键准备 → ④ 选中文字，按 F4**

1. 下载 [Windows x64 便携客户端（v1.1.0）](https://github.com/EllisMorrow/jianvox-offline-tts/releases/download/v1.1.0/JianVox-v1.1.0-windows-x64.zip)。约 **33.7 MiB**，仅为轻量客户端程序，不包含语音模型和大型推理依赖。
2. 解压整个文件夹，双击 `JianVox.exe`，无需预装 Python、Git、CUDA Toolkit 或 FFmpeg。
3. 打开左侧 **模型与资源**，在首次准备前选择存储位置及下载源，在 **Qwen3-TTS 1.7B（默认推荐）** 或 **Qwen3-TTS 0.6B（轻量可选）** 中任选其一并点击 **一键准备并使用**，软件会自动准备共享的私有 Python 推理环境与所选模型。已有 `v1.0.x` 完整环境的老用户升级后可直接继续使用原有 1.7B 模型，无需重新下载或重装。
4. 声音准备就绪后，在任意支持文本选择的窗口中选中文字，按 `F4`；也可以在聆笺窗口内直接朗读或导出 MP3。

> [!NOTE]
> `v1.1.0` 已在本地 NVIDIA GPU 环境中验证双模型离线朗读、切换与导出；全新无 Python 的 Windows 电脑从零开始的完整下载与自动安装尚未实机验证，当前作为预发布版本（Pre-release）提供，`v0.9.1` 仍为最新稳定版。更多说明见 [快速入门](docs/QUICKSTART.md) 与 [验证说明](docs/VALIDATION.md)。

## 模型选择与运行要求

两个模型**共享同一套私有 Python 推理环境**，可同时安装、随时切换，运行时仅加载一个模型；已有 `v1.0.x` 完整环境的老用户升级后无需重新下载原有 1.7B 模型与环境。

| 对比项目 | Qwen3-TTS 1.7B 高品质版（默认推荐） | Qwen3-TTS 0.6B 轻量版（可选） |
| :--- | :--- | :--- |
| **模型定位** | 默认推荐 · 完整功能与高品质输出 | 轻量可选 · 降低模型体积与显存占用 |
| **预设音色 / 支持语言** | 9 种内置音色 · 10 种语言 | 9 种内置音色 · 10 种语言 |
| **自定义语气描述** | 支持 | 不支持（切回 1.7B 自动恢复原设置） |
| **音频采样率 / 离线导出** | 24 kHz 流式 · 支持普通/分章/剪贴板 MP3 | 24 kHz 流式 · 支持普通/分章/剪贴板 MP3 |
| **模型文件大小** | 约 4.21 GiB | 约 2.33 GiB（已有 1.7B 追加增量约 1.69 GiB） |
| **全新安装预计下载量** | 约 7.49 GiB（含共享运行环境） | 约 5.61 GiB（含共享运行环境） |
| **实测显存增量** | 约 +4.65 GiB | 约 +2.75 GiB（显存增量降低约 41%–42%） |
| **实测物理常驻内存** | 约 2.07 GiB | 约 2.11 GiB（与 1.7B 接近） |
| **建议显卡显存** | 8 GB 及以上 | 6 GB 及以上 |
| **建议系统内存** | 16 GB 及以上 | 16 GB 及以上 |
| **适用场景** | 日常高品质朗读、语气控制、长文章与 MP3 导出 | 显存相对紧张时的轻量化朗读与快速生成 |

> 以上显存与内存为**建议配置**，最低可用硬件门槛尚未经过完整实测；相比 1.7B，0.6B 实测显存增量降低约 41%–42%、推理速度有所提升，但物理常驻内存（Working Set）与 1.7B 接近。详细测试记录见 [验证说明](docs/VALIDATION.md)。

| 运行环境项目 | 要求与说明 |
| :--- | :--- |
| **操作系统** | Windows 10 / 11，x64 |
| **GPU 与驱动** | 支持 BF16、兼容 PyTorch CUDA 12.8 推理环境的 NVIDIA GPU 及驱动（参考 Ampere 及更新架构）；暂不支持纯 CPU、AMD/Intel GPU |
| **存储空间** | 按实际缺失资源动态校验；首次完整准备建议预留 18–25 GiB（安装后可清理下载缓存） |
| **网络与音频** | 首次准备资源与检查更新需联网，完成后可完全离线朗读；需可用音频输出设备 |

## 主要功能

| 功能 | 你可以用它做什么 |
| :--- | :--- |
| **随处划词朗读** | 在支持文字选择的桌面应用中选中内容，一键开始朗读。 |
| **自然 AI 语音** | 9 种内置音色、自然语言语气描述、24 kHz 流式语音播放。 |
| **自由控制声音** | 0.75×–1.50× 保持音调变速，0%–150% 音量调节，随时暂停与继续。 |
| **单篇与分章 MP3** | 将长文转换为可保存的音频文件，并在导出前估算耗时与体积。 |
| **剪贴板 → MP3** | 复制文字 → 一键生成 MP3 → `Ctrl+V` 粘贴真实音频文件，无需手动保存；生成期间若剪贴板变化不会误覆盖（音频保存在统一数据目录的 `exports/clipboard`，不保存正文历史）。 |
| **适合笔记阅读** | 可过滤 Markdown 等符号，减少不必要的朗读干扰。 |
| **本地处理与隐私** | 资源准备完成后无需联网进行语音推理；不上传朗读正文，不保存朗读历史。 |
| **轻量双入口** | EXE 便携客户端与 Python 源码入口共用数据及推理资源，支持系统托盘后台运行。 |
| **内置资源管理** | 六套下载来源方案、断点续传、SHA-256 校验及私有运行环境准备。 |

### 三个快捷键，控制阅读节奏

<div align="center">

| <kbd>F4</kbd> | <kbd>F6</kbd> | <kbd>F7</kbd> |
| :---: | :---: | :---: |
| **划词朗读** | **停止朗读** | **暂停 / 继续** |

</div>

## 界面与主题

**让工具融入你的阅读环境，而不是打扰阅读。**

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/reader.png" alt="聆笺浅色主界面" width="100%" /><br /><sub>浅色主界面 · 清爽阅读</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/reader-dark.png" alt="聆笺深色主界面" width="100%" /><br /><sub>深色主界面 · 安静聆听</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/themes-overview.png" alt="14 套经典阅读主题与 Aa 明暗双圆预览" width="100%" /><br /><sub>14 套经典配色 · Aa 明暗双圆实时预览</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/resources.png" alt="内置模型与资源管理中心" width="100%" /><br /><sub>内置模型与资源中心 · 一键准备与校验</sub></td>
  </tr>
</table>

14 套经典低饱和度配色，每套均支持独立浅色与深色模式，共 28 种明暗表现。支持跟随系统明暗、侧栏顶部一键快捷切换，切换主题不会打断正在进行的朗读或导出。

<details>
<summary>查看全部 14 套经典主题</summary>

朱砂红 · 赤陶橙 · 暖纸棕 · 琥珀金 · 橄榄绿 · 森林绿 · 翡翠青 · 青瓷色 · 海洋蓝 · 靛青蓝 · 鸢尾紫 · 玫瑰紫 · 石墨灰 · 经典黑白

</details>

## 模型与资源

首次准备需要联网；完成后即可断网离线朗读。内置资源页面提供 6 套官方与国内镜像方案、断点续传、SHA-256 校验、模型独立修复/删除及私有环境准备。

| 官方来源方案 | 国内镜像方案 |
| :--- | :--- |
| ModelScope 优先 | 阿里云方案 |
| Hugging Face 优先 | 华为云方案 |
| 官方自动选择 | 高校镜像方案 |

不同资源使用对应的模型、Python、PyPI 和 PyTorch 来源；镜像可用性受网络环境及服务状态影响。

程序与大型资源分离，EXE 和 Python 入口共享同一份用户数据。正常更新客户端时，通常无需重新下载仍兼容且完整的模型及运行环境。

默认数据目录：`%LOCALAPPDATA%\JianVox`。建议在首次准备前选定所需磁盘；已有完整环境的跨磁盘自动迁移尚未得到完整实机验证。

## 运行要求

| 项目 | 要求与说明 |
| :--- | :--- |
| 操作系统 | Windows 10 / 11，x64 |
| 显卡与驱动 | 支持 BF16、兼容当前 PyTorch CUDA 12.8 推理环境的 NVIDIA GPU 及兼容驱动（以 Ampere 或更新架构作为参考） |
| 显存（推荐） | 建议 8 GB 及以上；最低可用显存门槛尚未经过完整实测 |
| 系统内存（推荐） | 建议 16 GB 及以上；最低可用内存门槛尚未经过完整实测 |
| 下载体积 | 轻量客户端约 33.7 MiB；首次选择 1.7B 约需下载 7.49 GiB（含共享环境），首次选择 0.6B 约需下载 5.61 GiB；已有 1.7B 追加 0.6B 增量下载约 1.69 GiB |
| 存储空间 | 程序按实际缺失资源动态校验可用空间；首次完整准备建议预留 18–25 GiB，安装完成后可清理下载缓存以减少日常占用 |
| 网络与音频 | 首次准备资源与主动检查更新需联网，准备完成后可完全离线朗读；需可用的扬声器或耳机等音频输出设备 |

使用 Windows 便携客户端时，**无需预装** Python、PyTorch、Qwen3-TTS 模型、Git、CUDA Toolkit、FFmpeg 或其他 Python 推理依赖，仅需具备正常的 Windows 系统环境与兼容的 NVIDIA 显卡驱动。

目前暂不支持纯 CPU、AMD GPU 或 Intel GPU 推理。具体技术验证环境记录见 [验证说明](docs/VALIDATION.md)。

<details>
<summary><strong>技术实现与开发者信息</strong></summary>

- **语音模型**：`Qwen3-TTS-12Hz-1.7B-CustomVoice`（默认） / `Qwen3-TTS-12Hz-0.6B-CustomVoice`（轻量可选）
- **推理引擎**：`faster-qwen3-tts==0.5.4`、PyTorch `2.7.1+cu128`、BF16
- **音频输出**：24 kHz，流式生成
- **私有运行环境**：Python 3.12.10（独立于系统 Python）

Python 源码启动（在 Windows Python 3.12 环境中）：

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```

构建便携 EXE（需先准备构建依赖，包括 PyInstaller）：

```powershell
.\scripts\build_exe.ps1
```

运行自动化测试：

```powershell
pytest tests/ -q
```

详细文档：[快速入门](docs/QUICKSTART.md) · [项目结构](docs/STRUCTURE.md) · [验证说明](docs/VALIDATION.md) · [更新记录](CHANGELOG.md)

</details>

## 许可证与致谢

项目源码采用 [MIT License](LICENSE)。感谢 [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 及 `faster-qwen3-tts` 等开源项目；模型与第三方组件遵循各自的许可证，详见 [THIRD_PARTY.md](THIRD_PARTY.md)。

<div align="center">
  <p>让阅读多一种方式。</p>
  <sub>聆笺 JianVox · Local AI, natural speech.</sub>
</div>
