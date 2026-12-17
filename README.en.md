<div align="center">
  <img src="docs/illustrations/jianvox-hero.png" alt="Select text on screen and JianVox turns it into natural local speech for reading and study." width="100%" />

  <h1>JianVox · 聆笺</h1>
  <p><strong>Turn written words into natural speech.</strong></p>
  <p>A local, offline AI text-to-speech reader and MP3 exporter for Windows.<br />Select text, press F4, and listen — privately and offline.</p>

  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases/tag/v1.0.4"><img alt="Download Windows Client v1.0.4" src="https://img.shields.io/badge/Download_Windows_Client-v1.0.4-357A70?style=for-the-badge" /></a>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/releases"><img alt="All Releases" src="https://img.shields.io/badge/All_Releases-GitHub-68758A?style=for-the-badge" /></a>
  </p>
  <p>
    <a href="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml"><img alt="Source checks" src="https://github.com/EllisMorrow/jianvox-offline-tts/actions/workflows/checks.yml/badge.svg?branch=main" /></a>
    <img alt="Windows 10/11 x64" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-4E6B8A" />
    <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-777777" /></a>
    <img alt="Local AI" src="https://img.shields.io/badge/AI-Local%20%26%20Offline-357A70" />
  </p>
  <p>
    <a href="README.md">简体中文</a> ·
    English ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#features">Features</a> ·
    <a href="#interface--themes">Interface &amp; Themes</a> ·
    <a href="#requirements">Requirements</a>
  </p>
  <sub>v1.0.4 is the current pre-release; v0.9.1 remains the latest stable release. Internet is required for initial setup; speech synthesis runs completely offline afterward.</sub>
</div>

## Why JianVox?

Some text is better read; some is better heard.

When going through long articles, study notes, or documents, you shouldn't have to paste them into a web page or send your reading material to the cloud. Highlight any text, press a hotkey, and listen to natural speech generated locally on your own GPU.

| Long-Form Reading | Study & Review | Listen Anywhere |
| :---: | :---: | :---: |
| Ease eye strain during long sessions | Reinforce comprehension by listening | Export single-file or chaptered MP3s |

## Quick Start

**① Download → ② Unzip & Open → ③ One-Click Setup → ④ Select Text & Press F4**

1. Download the [Windows x64 portable client (v1.0.4)](https://github.com/EllisMorrow/jianvox-offline-tts/releases/download/v1.0.4/JianVox-v1.0.4-windows-x64.zip) (~**33.7 MiB** / 35.3 MB — lightweight app only; does not bundle the model or PyTorch).
2. Extract the folder and launch `JianVox.exe`. No pre-installed Python, Git, CUDA Toolkit, or FFmpeg is required.
3. Open **模型与资源 (Models & Resources)** in the sidebar, choose your data directory and download source, and click **一键准备全部资源 (Prepare All Resources)**. Initial setup downloads ~**8.05 GB**, verifies SHA-256 hashes, and installs a private Python 3.12.10 runtime and offline dependencies.
4. Once ready, select text in any desktop app and press `F4`, or paste text directly into JianVox to listen or export MP3.

> [!NOTE]
> `v1.0.4` has been verified for local NVIDIA GPU synthesis and MP3 export. Full end-to-end 8.05 GB first-time setup on a clean Windows PC without Python has not yet been validated on bare metal; `v1.0.4` is therefore published as a **Pre-release** while `v0.9.1` remains the latest stable release. See [Validation](docs/VALIDATION.md) for details.

## Features

| Feature | What It Does |
| :--- | :--- |
| **Global Selection Reading** | Highlight text in any supported Windows app and press `F4` to listen. |
| **Natural Local Voices** | 9 built-in voices, natural-language style instructions, and 24 kHz streaming playback. |
| **Playback Control** | 0.75×–1.50× pitch-preserving speed, 0%–150% volume, pause/resume, and stop. |
| **MP3 Export** | Export single-file or chapter-split MP3 audio with duration and size estimates. |
| **Clipboard → MP3** | Copy text → one-click MP3 generation → `Ctrl+V` to paste the real MP3 file directly, with clipboard-change protection (saved under `<data_root>/exports/clipboard`, no text history). |
| **Markdown-Friendly** | Filters Markdown syntax symbols for cleaner listening of notes and docs. |
| **Offline & Private** | No cloud inference after setup; text stays in memory and no reading history is saved. |
| **Dual Entry & Tray** | Portable `JianVox.exe` and `python main.py` share one unified data directory and support system tray background mode. |
| **Built-In Resource Center** | 6 download profiles (3 official + 3 CN mirrors), resumable downloads, SHA-256 verification, and private runtime setup. |

### Three Hotkeys for Your Reading Flow

<div align="center">

| <kbd>F4</kbd> | <kbd>F6</kbd> | <kbd>F7</kbd> |
| :---: | :---: | :---: |
| **Read Selection** | **Stop** | **Pause / Resume** |

</div>

## Interface & Themes

**Designed to blend into your reading space rather than distract from it.**

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/reader.png" alt="JianVox Light Mode" width="100%" /><br /><sub>Light Mode · Crisp Reading</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/reader-dark.png" alt="JianVox Dark Mode" width="100%" /><br /><sub>Dark Mode · Quiet Listening</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/themes-overview.png" alt="14 Classic Themes with Aa Light/Dark Preview" width="100%" /><br /><sub>14 Classic Palettes · Circular Aa Light/Dark Preview</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/resources.png" alt="Built-In Model and Resource Center" width="100%" /><br /><sub>Built-In Resource Center · Setup & Verification</sub></td>
  </tr>
</table>

14 classic low-saturation reading palettes × independent light and dark modes (28 combinations total), with system-theme following and a one-click sidebar toggle that never interrupts playback or export.

## Requirements

| Item | Requirement & Notes |
| :--- | :--- |
| OS | Windows 10 / 11, x64 |
| GPU & Driver | NVIDIA GPU supporting BF16 with a driver compatible with PyTorch CUDA 12.8 (Ampere or newer recommended as reference) |
| VRAM (Recommended) | 8 GB+ recommended; minimum usable VRAM threshold has not been formally verified |
| System RAM (Recommended) | 16 GB+ recommended; minimum usable RAM threshold has not been formally verified |
| Download Size | Portable client ~33.7 MiB (35.3 MB); initial setup downloads 117 files totaling ~8.05 GB (8,046,828,160 bytes) |
| Disk Space | Setup checks for at least 18 GiB free space; 18–25 GiB recommended (download cache can be cleaned after installation) |
| Network & Audio | Internet required for initial setup and optional update checks; offline afterward. Standard audio output device required |

With the portable Windows client, you do **not** need to pre-install Python, PyTorch, the Qwen3-TTS model, Git, CUDA Toolkit, FFmpeg, or other Python dependencies — only Windows and a compatible NVIDIA driver.

CPU-only, AMD GPU, and Intel GPU inference are not currently supported. Default data root is `%LOCALAPPDATA%\JianVox` (configurable before initial setup; automated cross-disk migration of an existing environment is not yet fully verified on bare metal).

<details>
<summary><strong>Technical & Developer Information</strong></summary>

- **Model**: `Qwen3-TTS-12Hz-1.7B-CustomVoice`
- **Inference**: `faster-qwen3-tts==0.5.4`, PyTorch `2.7.1+cu128`, BF16
- **Audio**: 24 kHz streaming output
- **Private Runtime**: Python 3.12.10

Run from Python source (Windows, Python 3.12):

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```

Build the portable EXE (requires PyInstaller):

```powershell
.\scripts\build_exe.ps1
```

Documentation: [Quick Start](docs/QUICKSTART.md) · [Project Structure](docs/STRUCTURE.md) · [Validation](docs/VALIDATION.md) · [Changelog](CHANGELOG.md)

</details>

## License & Acknowledgments

Source code is licensed under the [MIT License](LICENSE). Built with [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) and `faster-qwen3-tts`; models and third-party components follow their respective licenses in [THIRD_PARTY.md](THIRD_PARTY.md).

<div align="center">
  <p>Another way to read.</p>
  <sub>JianVox · Local AI, natural speech.</sub>
</div>
