# 聆笺 JianVox 快速入门

> 当前预发布版本：`v1.0.2`；最新稳定版：`v0.9.1`。版本列表见 [GitHub Releases](https://github.com/EllisMorrow/jianvox-offline-tts/releases)。

## 1. Windows 独立客户端（推荐）

1. 前往 [Releases](https://github.com/EllisMorrow/jianvox-offline-tts/releases/tag/v1.0.2) 下载便携客户端 `JianVox-v1.0.2-windows-x64.zip`（约 **33.7 MiB**，仅含轻量客户端，不含模型与 PyTorch）。
2. 解压至任意普通文件夹，双击 **`JianVox.exe`** 启动（无需预装 Python、Git、CUDA Toolkit 或 FFmpeg）。
3. 打开左侧 **模型与资源** 页面，可保持默认 `%LOCALAPPDATA%\JianVox` 或在首次准备前点击 **更改目录** 选择其他磁盘。
4. 选择 **3 套官方源** 或 **3 套国内镜像** 方案，点击 **一键准备全部资源**，软件将在后台自动下载并 SHA-256 校验全部资源（约 **8.05 GB**），随后自动安装私有 Python 3.12.10、离线安装 PyTorch CUDA 依赖并验证 GPU。
5. 准备完成后即可断网完全离线使用：`F4` 划词朗读、`F6` 停止、`F7` 暂停/继续。

## 2. Python 源码启动

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm packaging
python main.py
```
