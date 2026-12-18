<div align="center">
  <img src="docs/illustrations/jianvox-hero.png" alt="Select text on screen and JianVox turns it into natural local speech for reading and study." width="100%" />

  <h1>JianVox · 聆笺</h1>
  <p><strong>Turn written words into natural speech.</strong></p>
  <p>Select text, press <kbd>F4</kbd>, and let your PC read it aloud.<br />A local Windows AI text-to-speech reader for offline listening, selection reading, and MP3 export.</p>

  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest"><img alt="Download Windows Client" src="https://img.shields.io/github/v/release/EllisMorrow/jianvox-offline-tts?label=Download_Windows_Client&color=357A70&style=for-the-badge" /></a>
    <a href="CHANGELOG.md"><img alt="Changelog" src="https://img.shields.io/badge/Changelog-View_History-68758A?style=for-the-badge" /></a>
  </p>
  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest">Direct link to Latest Release</a> ·
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml"><img alt="Source checks" src="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml/badge.svg?branch=main" /></a>
  </p>
  <p>
    Windows 10/11 x64 · NVIDIA GPU Required · 9 Voices · 10 Languages
  </p>
  <p>
    <a href="README.md">简体中文</a> · English &nbsp;|&nbsp;
    <a href="#-listen-to-real-samples">Audio Samples</a> ·
    <a href="#model-choice--system-requirements">Models &amp; Requirements</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#faq">FAQ</a>
  </p>
  <sub>Internet is required for initial resource setup; speech synthesis runs completely offline afterward.</sub>
</div>

---

## 🎧 Listen to Real Samples

All clips below were generated locally by JianVox. Each row uses the **exact same text, voice, and default speed** for a fair side-by-side comparison.

| Sample | Voice | 1.7B · High Quality | 0.6B · Lightweight |
| :--- | :--- | :---: | :---: |
| Chinese Natural Reading | Serena | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/zh_article_1_7b.mp3) | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/zh_article_0_6b.mp3) |
| English Natural Reading | Ryan | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/en_article_1_7b.mp3) | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/en_article_0_6b.mp3) |
| Mixed Chinese / English / Numbers | Vivian | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/mixed_num_1_7b.mp3) | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/mixed_num_0_6b.mp3) |
| Chinese Polyphones | Serena | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/polyphone_1_7b.mp3) | [▶ Play MP3](https://raw.githubusercontent.com/EllisMorrow/jianvox-offline-tts/main/docs/audio/polyphone_0_6b.mp3) |

<sub>Note: Encoded with the client's 24 kHz MP3 profile (<code>compression_level=0.1</code>). Constant-gain loudness alignment was applied across samples for fair listening comparison while preserving dynamics; no other audio post-processing was used.</sub>

<details>
<summary>View source texts for all 4 sample pairs</summary>

- **Chinese Natural Reading (Serena)**: 今天上午的阳光格外柔和，微风拂过窗台，适合泡一杯清茶，静下心来读几页好书。
- **English Natural Reading (Ryan)**: Offline speech synthesis lets you listen to articles privately without sending any text to the cloud.
- **Mixed Chinese / English / Numbers (Vivian)**: 2026年10月25日，AI模型从1.7B精简到0.6B，价格下降35.5%，响应速度提升明显。
- **Chinese Polyphones (Serena)**: 银行门口的行人渐渐多了起来。他背着行李，重新走进音乐大厅，准备参加今天下午的演出。

</details>

---

## Model Choice & System Requirements

Both models support **9 preset voices, 10 languages, 24 kHz streaming playback, and MP3 export**, and **share one private offline inference runtime**. You can install both side by side; only the active model is loaded in memory.

| Key Difference | 1.7B · High Quality (Default) | 0.6B · Lightweight (Optional) |
| :--- | :--- | :--- |
| **Best For** | Daily reading, long articles, style control, MP3 export | Tighter VRAM budgets & lightweight multitasking |
| **Custom Style Instructions** | Supported | Not supported (saved style restored on 1.7B) |
| **Model Size on Disk** | 4.21 GiB | 2.33 GiB |
| **Fresh Setup Download (w/ Runtime)** | 7.49 GiB | 5.61 GiB |
| **Measured VRAM Delta** | ~4.65 GiB | ~2.75 GiB (~41%–42% lower VRAM delta) |
| **Worker Resident RAM (WS)** | ~2.07 GiB | ~2.11 GiB (similar to 1.7B) |
| **Recommended VRAM** | 8 GB or higher | 6 GB or higher |
| **Recommended System RAM** | 16 GB or higher | 16 GB or higher |

> **Not sure which to pick?** Choose **1.7B** if you have enough VRAM; choose **0.6B** to reduce VRAM usage. If 1.7B is already installed, adding 0.6B reuses shared files and downloads only **~1.69 GiB**.

### Runtime Environment

| Item | Requirement & Notes |
| :--- | :--- |
| **OS** | Windows 10 / 11, x64 |
| **GPU & Driver** | NVIDIA GPU supporting BF16 with a driver compatible with PyTorch CUDA 12.8 (Ampere or newer recommended as reference) |
| **Disk Space** | Checked dynamically per install task; 18–25 GiB free space recommended for initial setup (download cache can be cleaned afterward) |
| **Network & Audio** | Internet required for initial setup and optional update checks; fully offline afterward. Standard audio output required |
| **Dependencies** | Managed automatically by the portable client (no manual Python, PyTorch, Git, CUDA Toolkit, or FFmpeg required) |

<sub>Note: CPU-only, AMD GPU, and Intel GPU inference are not currently supported. 6 GB and 8 GB are recommended VRAM figures; minimum hardware thresholds have not been formally verified. See [Validation](docs/VALIDATION.md) for test logs.</sub>

---

## Quick Start

1. **Download**: Go to the [Latest Release](https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest) and download `JianVox-vX.Y.Z-windows-x64.zip` (~**33.8 MiB**; regular users do not need GitHub's auto-generated `Source code` archives).
2. **Extract & Launch**: Unzip the folder and double-click `JianVox.exe`.
3. **Prepare a Model**: Open **模型与资源 (Models & Resources)**, choose your storage folder and download source (3 official + 3 CN mirrors, with optional **Speed Test** using bounded real downloads and one-click recommendation), and click **一键准备并使用 (One-Click Setup)** on either 1.7B or 0.6B.
4. **Start Listening**: Highlight text in a supported app and press <kbd>F4</kbd>, or paste text into JianVox to listen or export MP3.

> **Upgrading from v0.9.1 / v1.0.x**: Existing compatible 1.7B models and runtimes are automatically reused without re-downloading. See [Quick Start Guide](docs/QUICKSTART.md) for details.

---

## Key Features & Hotkeys

- **Global Selection Reading**: Highlight text in supported Windows apps and press <kbd>F4</kbd> to listen locally.
- **Dual-Model Switching**: Install 1.7B (high quality) and/or 0.6B (lightweight) and switch cleanly with one click.
- **Clipboard Reading & Clipboard → MP3**: Listen to clipboard text or generate an MP3 and copy the real file back to the clipboard for direct `Ctrl+V` pasting.
- **Single & Chaptered MP3 Export**: Export single-file or chapter-split MP3s with duration/size estimates, multi-segment loudness balancing, and high-quality VBR encoding.
- **Natural Playback Controls**: 0.75×–1.50× pitch-preserving speed, 0%–150% volume, Markdown/symbol filtering, and custom style instructions (1.7B only).
- **Tray & Offline Privacy**: Runs quietly in the system tray with customizable global hotkeys; completely offline after setup.

Default global hotkeys (customizable in the **快捷键 / Hotkeys** tab):

<kbd>F4</kbd> Read Selection &nbsp;·&nbsp; <kbd>F6</kbd> Stop &nbsp;·&nbsp; <kbd>F7</kbd> Pause / Resume

---

## Interface & Themes

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/reader-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/reader.png" />
  <img src="docs/screenshots/reader.png" alt="JianVox v1.1.0 main reading interface with quick dual-model switcher" width="100%" />
</picture>

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/resources-dark.png" />
        <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/resources.png" />
        <img src="docs/screenshots/resources.png" alt="Models and Resources center with shared runtime and independent model cards" width="100%" />
      </picture>
      <br /><sub>Models &amp; Resources · Shared Runtime &amp; Dual Models</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/themes-overview.png" alt="14 classic reading palettes with light and dark Aa preview" width="100%" />
      <br /><sub>14 Classic Palettes · Circular Aa Light/Dark Preview</sub>
    </td>
  </tr>
</table>

<details>
<summary>View all 14 classic reading palettes (independent Light &amp; Dark modes)</summary>

Cinnabar · Terracotta · Warm Paper · Amber · Olive · Forest · Jade · Celadon · Ocean · Indigo · Lavender · Rose · Graphite · Monochrome

</details>

---

## FAQ

<details>
<summary><strong>Can I run JianVox without an NVIDIA GPU?</strong></summary>

No. CPU-only, AMD GPU, and Intel GPU inference are not currently supported. A BF16-capable NVIDIA GPU compatible with PyTorch CUDA 12.8 is required.

</details>

<details>
<summary><strong>Why is the client ~34 MiB while initial setup downloads several GiB?</strong></summary>

To keep client updates lightweight, the portable ZIP excludes model weights and PyTorch CUDA libraries. They are downloaded once into your unified data directory and reused across future client updates.

</details>

<details>
<summary><strong>Do 1.7B and 0.6B require separate Python environments?</strong></summary>

No. Both models share one private Python 3.12 runtime. Adding 0.6B alongside an existing 1.7B model also reuses identical shared files (~1.69 GiB incremental download).

</details>

<details>
<summary><strong>Does it work completely offline? Is my text sent to any server?</strong></summary>

Once resources are prepared, synthesis runs 100% locally with no text uploaded. Network access is only used when downloading/repairing resources or when you explicitly click "Check for Updates".

</details>

<details>
<summary><strong>How do I unload the model to free VRAM and RAM?</strong></summary>

Toggle off "启用语音模型 (Enable Speech Model)" under Settings → Recovery & Diagnostics. The inference worker exits immediately and frees VRAM/RAM; your preference is remembered across restarts.

</details>

<details>
<summary><strong>Where are Clipboard → MP3 files saved?</strong></summary>

Under `<data_root>/exports/clipboard/` (default `%LOCALAPPDATA%\JianVox\exports\clipboard\`). The real MP3 file is copied to the clipboard and remains pasteable even after exiting JianVox.

</details>

---

## Privacy, Data & Resource Management

- **Local Inference & Network Scope**: All TTS synthesis and MP3 encoding happen locally. Network access occurs only during resource download/repair or user-triggered update checks.
- **No Text History vs. Saved Audio**: Reading text is kept in memory only and never saved to disk; exported MP3 files (including `exports/clipboard/`) and user preferences are saved locally.
- **Unified Data Directory**: Defaults to `%LOCALAPPDATA%\JianVox` (shared by both EXE and Python source entries), containing `runtime/`, `models/`, `config/`, `downloads/`, and `exports/`.
- **Cache Cleanup & Model Deletion**: Cleaning the download cache removes only wheel/installer archives without touching installed models or the runtime. Deleting a model removes only that managed model directory (external legacy directories are unlinked only). Cross-disk migration of an existing environment has not yet been fully validated on bare metal.

---

<details>
<summary><strong>Developer & Technical Documentation</strong></summary>

- **Official Models**: [`Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) (default), [`Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice`](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice) (lightweight optional)
- **Inference Stack**: [`faster-qwen3-tts==0.5.4`](https://github.com/andimarafioti/faster-qwen3-tts), PyTorch `2.7.1+cu128`, BF16, 24 kHz streaming
- **Private Runtime**: Python 3.12.10 (isolated from system Python)

Run from source (Windows, Python 3.12):

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```

Run automated tests:

```powershell
$env:PYTHONPATH = "app"
pytest -q
python tests/smoke_ui.py
python tests/smoke_ui.py --hidden
```

Build portable EXE (requires PyInstaller):

```powershell
.\scripts\build_exe.ps1
```

More docs: [Quick Start](docs/QUICKSTART.md) · [Project Structure](docs/STRUCTURE.md) · [Validation & Release Policy](docs/VALIDATION.md) · [Changelog](CHANGELOG.md) · [Third-Party Licenses](THIRD_PARTY.md)

</details>

## License & Acknowledgments

JianVox source code is licensed under the [MIT License](LICENSE). Qwen3-TTS models, `faster-qwen3-tts`, and third-party libraries follow their respective licenses listed in [THIRD_PARTY.md](THIRD_PARTY.md).

<div align="center">
  <p>Another way to read.</p>
  <sub>JianVox · Local AI, natural speech.</sub>
</div>
