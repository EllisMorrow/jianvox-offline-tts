<div align="center">
  <img src="docs/illustrations/jianvox-hero.png" alt="聆笺 JianVox：选中屏幕上的文字，在本地转化为自然流畅的离线语音" width="100%" />

  <h1>聆笺 · JianVox</h1>
  <p><strong>让文字，自然地成为声音。</strong></p>
  <p>选中文字，按下 <kbd>F4</kbd>，让电脑读给你听。<br />一款在 Windows 本地运行的 AI 朗读工具，支持离线语音合成、划词朗读与 MP3 导出。</p>

  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest"><img alt="下载 Windows 客户端" src="https://img.shields.io/github/v/release/EllisMorrow/jianvox-offline-tts?label=%E4%B8%8B%E8%BD%BD_Windows_%E5%AE%A2%E6%88%B7%E7%AB%AF&color=357A70&style=for-the-badge" /></a>
    <a href="CHANGELOG.md"><img alt="查看更新记录" src="https://img.shields.io/badge/%E6%9F%A5%E7%9C%8B%E6%9B%B4%E6%96%B0%E8%AE%B0%E5%BD%95-CHANGELOG-68758A?style=for-the-badge" /></a>
  </p>
  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest">直接前往最新正式版下载页面</a> ·
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml"><img alt="Source checks" src="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml/badge.svg?branch=main" /></a>
  </p>
  <p>
    Windows 10/11 x64 · 需 NVIDIA GPU · 9 种音色 · 10 种语言
  </p>
  <p>
    简体中文 · <a href="README.en.md">English</a> &nbsp;|&nbsp;
    <a href="#-先听听它的声音">试听声音</a> ·
    <a href="#模型选择与运行要求">模型选择</a> ·
    <a href="#快速开始">快速开始</a> ·
    <a href="#常见问题">常见问题</a>
  </p>
  <sub>首次准备资源需要联网，完成后可完全离线朗读。</sub>
</div>

---

## 🎧 先听听它的声音

以下音频均由聆笺在本地使用真实推理环境生成。同一组试听采用**完全相同的原文、音色与默认语速**，方便直接比较两款模型的实际表现。

| 试听内容 | 音色 | 1.7B · 高品质 | 0.6B · 轻量 |
| :--- | :--- | :---: | :---: |
| 中文自然朗读 | Serena | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/zh_article_1_7b.mp3) | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/zh_article_0_6b.mp3) |
| 英文自然朗读 | Ryan | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/en_article_1_7b.mp3) | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/en_article_0_6b.mp3) |
| 中英文及数字混合 | Vivian | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/mixed_num_1_7b.mp3) | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/mixed_num_0_6b.mp3) |
| 中文多音字 | Serena | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/polyphone_1_7b.mp3) | [▶ 试听 MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/polyphone_0_6b.mp3) |

<sub>说明：上述公开试听文件使用与客户端一致的 24 kHz MP3 编码（<code>compression_level=0.1</code>）；为避免组间音量差异影响主观对比，已对各样本施加恒定增益进行响度对齐并保留原有动态，未做其他音质修饰。</sub>

<details>
<summary>查看 4 组试听原文</summary>

- **中文自然朗读（Serena）**：今天上午的阳光格外柔和，微风拂过窗台，适合泡一杯清茶，静下心来读几页好书。
- **英文自然朗读（Ryan）**：Offline speech synthesis lets you listen to articles privately without sending any text to the cloud.
- **中英文及数字混合（Vivian）**：2026年10月25日，AI模型从1.7B精简到0.6B，价格下降35.5%，响应速度提升明显。
- **中文多音字（Serena）**：银行门口的行人渐渐多了起来。他背着行李，重新走进音乐大厅，准备参加今天下午的演出。

</details>

---

## 模型选择与运行要求

两款模型均支持 **9 种预设音色、10 种语言、24 kHz 流式朗读及 MP3 导出**，**共享同一套私有离线运行环境**。可以同时安装，运行时仅加载当前选用的模型。

| 核心区别 | 1.7B · 高品质（默认推荐） | 0.6B · 轻量（可选） |
| :--- | :--- | :--- |
| **推荐用途** | 日常朗读、长文章、语气控制、MP3 导出 | 显存相对紧张、多任务轻量化使用 |
| **自定义语气描述** | 支持 | 不支持（切回 1.7B 自动恢复原设置） |
| **模型文件大小** | 4.21 GiB | 2.33 GiB |
| **首次下载（含共享环境）** | 7.49 GiB | 5.61 GiB |
| **实测显存增量** | 约 4.65 GiB | 约 2.75 GiB（显存增量降低约 41%–42%） |
| **推理进程物理常驻内存** | 约 2.07 GiB | 约 2.11 GiB（与 1.7B 接近） |
| **建议显卡显存** | 8 GB 及以上 | 6 GB 及以上 |
| **建议系统内存** | 16 GB 及以上 | 16 GB 及以上 |

> **不知道选哪个？** 显存充足时优先选择 **1.7B**；希望减少显存占用时选择 **0.6B**。已完整安装 1.7B 的用户，在复用公共文件后追加安装 0.6B 预计只需下载约 **1.69 GiB**。

### 运行环境要求

| 项目 | 要求与说明 |
| :--- | :--- |
| **操作系统** | Windows 10 / 11，x64 |
| **显卡与驱动** | 支持 BF16、兼容当前 PyTorch CUDA 12.8 推理环境的 NVIDIA GPU 及兼容驱动（以 Ampere 及更新架构作为参考） |
| **磁盘空间** | 按实际安装任务动态检查；首次完整准备建议预留 18–25 GiB（安装完成后可清理下载缓存） |
| **网络与音频** | 首次准备资源及主动检查更新需要联网，完成后可完全离线朗读；需可用扬声器或耳机 |
| **运行依赖** | 便携客户端自动准备私有 Python 3.12 环境与离线依赖，无需手动配置 Python、PyTorch、Git、CUDA Toolkit 或 FFmpeg |

<sub>说明：暂不支持纯 CPU、AMD GPU 及 Intel GPU 推理；6 GB 与 8 GB 为建议显存，最低硬件门槛尚未经过完整实测。详细测试环境与原始数据见 [验证说明](docs/VALIDATION.md)。</sub>

---

## 快速开始

1. **下载客户端**：前往 [最新正式版页面](https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest)，下载 Windows x64 便携包 `JianVox-vX.Y.Z-windows-x64.zip`（约 **33.8 MiB**；普通用户无需下载页面底部的 `Source code`）。
2. **解压并运行**：完整解压 ZIP 至普通文件夹，双击 `JianVox.exe` 启动。
3. **准备模型**：打开左侧 **模型与资源**，选择存储位置与下载来源（内置 3 套官方源 + 3 套国内镜像，支持点击 **测试速度** 进行受限真实下载测速并一键套用推荐方案），在 1.7B 或 0.6B 卡片点击 **一键准备并使用**，软件将自动安装共享运行环境并下载校验所选模型。
4. **开始朗读**：在支持的窗口中选中文字按 <kbd>F4</kbd> 朗读，或在聆笺主窗口粘贴文字朗读与导出 MP3。

> **老用户升级提示**：已有 `v0.9.1` 或 `v1.0.x` 完整且兼容的 1.7B 模型与运行环境通常可直接复用，无需重新下载或重装。详细步骤见 [快速入门](docs/QUICKSTART.md)。

---

## 核心功能与快捷键

- **划词朗读**：在支持文本选择的 Windows 窗口中选中文字，按下 <kbd>F4</kbd> 即可本地朗读。
- **双模型自由切换**：按需安装 1.7B（高品质）与 0.6B（轻量），在主界面或资源中心一键切换。
- **剪贴板朗读与剪贴板 → MP3**：直接朗读剪贴板文本，或一键生成 MP3 并自动将真实文件复制回剪贴板，支持直接 `Ctrl+V` 粘贴。
- **单篇与分章节 MP3 导出**：支持普通 MP3 与分章 MP3 导出，提供导出时间与文件体积估算、多段响度一致性优化与高质量 VBR 编码。
- **自然播放控制**：支持 0.75×–1.50× 保持音调语速调节、0%–150% 音量调节、Markdown/指定符号过滤，以及 1.7B 专属自定义语气描述。
- **系统托盘与离线运行**：支持后台托盘驻留与自定义全局快捷键；资源就绪后无需联网即可朗读。

默认全局快捷键（均可在软件「快捷键」页面自定义）：

<kbd>F4</kbd> 划词朗读 &nbsp;·&nbsp; <kbd>F6</kbd> 停止朗读 &nbsp;·&nbsp; <kbd>F7</kbd> 暂停 / 继续

---

## 软件界面与主题

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/reader-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/reader.png" />
  <img src="docs/screenshots/reader.png" alt="聆笺 JianVox v1.1.0 主朗读界面（支持顶部双模型快捷切换）" width="100%" />
</picture>

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/resources-dark.png" />
        <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/resources.png" />
        <img src="docs/screenshots/resources.png" alt="模型与资源管理中心：共享运行环境与双模型独立管理" width="100%" />
      </picture>
      <br /><sub>模型与资源中心 · 共享环境与双模型管理</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/themes-overview.png" alt="14 套经典低饱和度阅读主题与明暗模式预览" width="100%" />
      <br /><sub>14 套经典阅读配色 · 明暗双圆实时预览</sub>
    </td>
  </tr>
</table>

<details>
<summary>查看全部 14 套经典阅读配色（含独立浅色 / 深色模式）</summary>

朱砂红 · 赤陶橙 · 暖纸棕 · 琥珀金 · 橄榄绿 · 森林绿 · 翡翠青 · 青瓷色 · 海洋蓝 · 靛青蓝 · 鸢尾紫 · 玫瑰紫 · 石墨灰 · 经典黑白

</details>

---

## 常见问题

<details>
<summary><strong>没有 NVIDIA 显卡可以使用吗？</strong></summary>

目前暂不支持纯 CPU、AMD GPU 或 Intel GPU 推理，需要支持 BF16 且兼容 PyTorch CUDA 12.8 环境的 NVIDIA GPU。

</details>

<details>
<summary><strong>为什么客户端只有约 34 MiB，首次使用却需要下载数 GiB 资源？</strong></summary>

为了保持客户端更新轻量，便携包不包含模型权重与 PyTorch CUDA 运行库。首次使用时由内置资源中心按需下载共享运行环境与所选语音模型，后续更新客户端无需重复下载。

</details>

<details>
<summary><strong>两个模型需要分别安装运行环境吗？</strong></summary>

不需要。1.7B 与 0.6B 共享同一套私有 Python 3.12 推理环境，且已有 1.7B 时追加 0.6B 会自动复用哈希一致的公共文件（增量下载约 1.69 GiB）。

</details>

<details>
<summary><strong>可以完全断网使用吗？朗读的文字会上传到服务器吗？</strong></summary>

资源准备完成后即可完全断网朗读。语音推理全程在本地完成，不会向云端上传朗读正文；仅在您主动下载/修复资源或点击「检查更新」时访问网络。

</details>

<details>
<summary><strong>如何关闭模型并释放显存与内存？</strong></summary>

在「设置 → 恢复与诊断」中关闭「启用语音模型」即可立即卸载推理进程并释放显存与内存，下次启动会记住该状态；重新开启即可恢复。

</details>

<details>
<summary><strong>剪贴板生成的 MP3 保存在哪里？</strong></summary>

保存在统一数据目录的 `exports/clipboard/` 下（默认 `%LOCALAPPDATA%\JianVox\exports\clipboard\`），生成完成后会自动复制真实文件到剪贴板，程序退出后仍可粘贴。

</details>

<details>
<summary><strong>F4 快捷键冲突或下载失败怎么办？</strong></summary>

可在「快捷键」页面修改为其他组合键，或按需启用「快捷键优先接管」。下载中断支持断点续传，文件异常可在「模型与资源」的「更多 ⋯」中执行校验或修复。

</details>

---

## 隐私、数据与资源管理

- **本地推理与网络边界**：语音合成与 MP3 编码均在本地完成，不上传正文；仅在下载/修复资源与主动点击「检查更新」时联网。
- **正文与音频存储区分**：软件不保存朗读正文历史记录，但会保留您主动导出的 MP3 音频文件（包括 `exports/clipboard/` 下的剪贴板 MP3）以及本地偏好配置。
- **统一数据目录**：默认位于 `%LOCALAPPDATA%\JianVox`（EXE 与 Python 源码入口共用），包含 `runtime/`（共享环境）、`models/`（各模型独立目录）、`config/`（配置）、`downloads/`（下载缓存）与 `exports/`。
- **缓存清理与模型删除**：清理下载缓存仅移除已安装完成的 wheel 与安装包，不影响已安装模型与环境；删除模型仅移除对应受管模型目录，外部复用目录仅解除引用。建议在首次准备前选定存储磁盘，跨磁盘自动迁移尚未完成裸机实测。

---

<details>
<summary><strong>开发者与技术文档</strong></summary>

- **官方语音模型**：[`Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice)（默认）、[`Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice`](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice)（轻量可选）
- **推理引擎**：[`faster-qwen3-tts==0.5.4`](https://github.com/andimarafioti/faster-qwen3-tts)、PyTorch `2.7.1+cu128`、BF16、24 kHz 流式输出
- **私有运行环境**：Python 3.12.10（独立于系统 Python）

源码启动（Windows Python 3.12）：

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```

运行自动化测试：

```powershell
$env:PYTHONPATH = "app"
pytest -q
python tests/smoke_ui.py
python tests/smoke_ui.py --hidden
```

构建便携 EXE（需 PyInstaller）：

```powershell
.\scripts\build_exe.ps1
```

更多文档：[快速入门](docs/QUICKSTART.md) · [项目结构](docs/STRUCTURE.md) · [验证与发布说明](docs/VALIDATION.md) · [更新记录](CHANGELOG.md) · [第三方组件许可](THIRD_PARTY.md)

</details>

## 许可证与致谢

聆笺 JianVox 自身源码采用 [MIT License](LICENSE) 开源。语音模型（Qwen3-TTS）、推理引擎（`faster-qwen3-tts`）及其他第三方依赖分别遵循其各自许可证，详见 [THIRD_PARTY.md](THIRD_PARTY.md)。

<div align="center">
  <p>另一种阅读方式。</p>
  <sub>聆笺 JianVox · 本地 AI，自然之声。</sub>
</div>
