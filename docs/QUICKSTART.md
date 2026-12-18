# 聆笺 JianVox 快速入门

> 最新正式版请前往 [GitHub Latest Release](https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest) 获取。历史版本列表见 [GitHub Releases](https://github.com/EllisMorrow/jianvox-offline-tts/releases)。

## 1. Windows 独立客户端（推荐）

1. 前往 [最新正式版页面](https://github.com/EllisMorrow/jianvox-offline-tts/releases/latest) 下载便携客户端 `JianVox-vX.Y.Z-windows-x64.zip`（约 **33.8 MiB**，仅含轻量客户端，不含模型与 PyTorch；普通用户无需下载 `Source code`）。
2. 完整解压至任意普通文件夹，双击 **`JianVox.exe`** 启动（无需预装 Python、Git、CUDA Toolkit 或 FFmpeg）。
3. 打开左侧 **模型与资源** 页面，可保持默认 `%LOCALAPPDATA%\JianVox` 或在首次准备前点击 **更改目录** 选择其他磁盘。
4. 选择 **3 套官方源** 或 **3 套国内镜像** 方案，在 **Qwen3-TTS 1.7B（默认推荐，首次约 7.49 GiB）** 或 **Qwen3-TTS 0.6B（轻量可选，首次约 5.61 GiB）** 中任选其一，点击 **一键准备并使用**。软件将自动下载并 SHA-256 校验资源，随后自动安装共享的私有 Python 3.12.10 运行环境与离线依赖。
5. 准备完成后即可断网完全离线使用：<kbd>F4</kbd> 划词朗读、<kbd>F6</kbd> 停止、<kbd>F7</kbd> 暂停/继续。安装两个模型后可在主界面顶部或资源中心一键切换。

> **老用户升级说明**：已有 `v0.9.1` 或 `v1.0.x` 完整且兼容的 1.7B 模型与运行环境通常可直接复用，无需重新下载或重装；追加安装 0.6B 时自动复用公共文件，预计增量下载约 **1.69 GiB**。

## 2. Python 源码启动

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```
