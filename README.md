# 聆笺 JianVox · 离线语音朗读助手

> 让文字，自然地成为声音。  
> Windows 本地离线划词朗读与 MP3 导出助手（基于 `Qwen3-TTS-12Hz-1.7B-CustomVoice` + `faster-qwen3-tts==0.5.4`，保留原版 24 kHz 流畅中文朗读体验）。

## 快速开始（Windows 独立客户端 · 推荐）

1. 前往 [Releases](https://github.com/EllisMorrow/jianvox-offline-tts/releases) 下载便携客户端 `JianVox-v1.0.0-windows-x64.zip`（约 **33.7 MB**，仅含轻量客户端程序，不含模型与 PyTorch）。
2. 解压至任意普通文件夹，双击 **`JianVox.exe`** 启动（无需预装 Python、Git、CUDA Toolkit 或 FFmpeg）。
3. 打开左侧 **模型与资源** 页面：
   - 可保持默认统一数据目录 `%LOCALAPPDATA%\JianVox`，或点击 **更改目录** 选择其他磁盘。
   - 选择 **3 套官方源** 或 **3 套国内镜像** 方案。
   - 点击 **一键准备全部资源**，软件自动在后台下载并 SHA-256 校验全部资源（首次约 **8.05 GB**），随后自动安装私有 Python 3.12.10、离线安装 PyTorch CUDA 依赖并验证 GPU。
4. 准备完成后，选中任意窗口文字按下 **`F4`** 即可完全离线朗读。

## 主要功能

- **原版高质量离线朗读**：保留 `Qwen3-TTS-12Hz-1.7B-CustomVoice`、9 种内置音色、自然语言语气描述、24 kHz 流式播放与生成异常保护。
- **EXE 与 Python 双入口**：提供免安装 `JianVox.exe`，同时保留 `python main.py` 源码入口，两者共用统一用户数据目录（`%LOCALAPPDATA%\JianVox`）与同一份模型/推理环境；更新或移动客户端目录无需重复下载模型。
- **内置模型与资源中心**：支持 6 套下载源（官方：ModelScope / Hugging Face / 自动；国内：阿里云 / 华为云 / 高校镜像）、断点续传、SHA-256 校验、旧版资源自动识别复用、清理下载缓存与 GPU 检测。
- **14 套经典阅读主题（28 种明暗表现）**：按色相环排序（朱砂红、赤陶橙、暖纸棕、琥珀金、橄榄绿、森林绿、翡翠青、青瓷色、海洋蓝、靛青蓝、鸢尾紫、玫瑰紫、石墨灰、经典黑白），设置页提供真实圆形 `Aa` 明暗双圆实时预览、`跟随系统明暗模式`，侧栏顶部提供太阳/月亮快捷切换按钮，切换不打断朗读或导出。
- **桌面效率与隐私**：`F4` 划词朗读（剪贴板主通道 + UIA 备用通道）、`F6` 停止、`F7` 暂停/继续、0.75×–1.50× 保持音调变速、0%–150% 音量调节、Markdown 符号屏蔽、单文件/分章 MP3 导出及时间预估、系统托盘运行；正文仅在内存中处理，不上传云端、不保存朗读历史。

## 硬件与存储要求

- **操作系统**：Windows 10 / 11 (x64)。
- **显卡**：兼容 CUDA 12.8 且支持 BF16 的 NVIDIA GPU（本机已实测配置：**RTX 3060 12GB / 32GB 内存**；推荐 8 GB 及以上显存，但未作为已验证最低门槛）。暂不支持 CPU、AMD 或 Intel GPU 推理。
- **存储空间**：便携客户端压缩包约 33.7 MB；首次资源下载约 **8.05 GB**，完整解压安装后建议预留 **18–25 GB** 可用空间（安装完成后可在「模型与资源」清理下载缓存）。

## Python 源码启动（开发者）

```powershell
# 仅需轻量 GUI 依赖即可打开软件与内置资源管理界面
python -m pip install customtkinter darkdetect pillow numpy sounddevice soundfile audiotsm
python main.py
```

构建独立便携 `JianVox.exe`：

```powershell
.\scripts\build_exe.ps1
```

## 验证范围与已知限制

- 全部 288 项自动化回归测试（含 457 个子测试，1 项手动 opt-in UIA 冒烟测试跳过）均已通过；本机已通过真实 `JianVox.exe` 与 Python 入口的 GPU 24 kHz 中文朗读验证。
- **已知限制**：尚未在完全无开发环境的全新裸机 Windows 电脑上执行从零 8.05 GB 联网下载与端到端安装实测，故 `v1.0.0` 以 **Pre-release（预发布）** 形式提供，原版 `v0.9.1` 继续保留为稳定版本。

## 许可证与第三方声明

源码遵循 [LICENSE](LICENSE)，第三方组件与模型许可详见 [THIRD_PARTY.md](THIRD_PARTY.md)。
