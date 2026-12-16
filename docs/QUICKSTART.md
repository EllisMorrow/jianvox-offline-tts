# 聆笺 JianVox v1.0.1 快速入门

## 1. Windows 独立客户端（推荐）

1. 从 Releases 下载 `JianVox-v1.0.1-windows-x64.zip`（约 33.7 MB，仅含轻量客户端，不含模型与 PyTorch）。
2. 解压至任意普通文件夹，双击 **`JianVox.exe`** 启动。
3. 打开左侧 **模型与资源** 页面，可保持默认 `%LOCALAPPDATA%\JianVox` 或在首次准备前点击 **更改目录** 选择其他磁盘。
4. 选择 **3 套官方源** 或 **3 套国内镜像** 方案，点击 **一键准备全部资源**，软件将在后台自动下载并校验（约 8.05 GB），随后自动安装私有 Python 3.12.10、离线安装 PyTorch CUDA 依赖并验证 GPU。
5. 准备完成后即可断网完全离线使用：`F4` 划词朗读、`F6` 停止、`F7` 暂停/继续。

## 2. Python 源码启动

```powershell
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm
python main.py
```
