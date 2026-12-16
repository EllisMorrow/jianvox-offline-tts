# 朗文舟 ReadSkiff · 离线朗读

> **项目状态：已停止主动开发与维护 / Discontinued**  
> 朗文舟 ReadSkiff 是一款基于 Audio8 TTS 与 audio.cpp 的 Windows 本地离线朗读工具。本项目已停止主动开发与维护，现有源码及最终版本将继续保留，供个人使用、技术参考及后续研究。项目不再承诺功能更新、问题修复或长期兼容性支持。

> 让文字乘声音远行。  
> 轻量、本地离线、支持划词朗读与 MP3 导出的 Windows 朗读软件（由原「聆笺 JianVox」升级而来）。

## 最终版本特性（v1.0.0）

- **离线语音架构**：基于 `Audio8 TTS Realistic Air 0.6B (BF16 GGUF)`（约 1.76 GiB）与纯 C++ 引擎 `audio.cpp`（`v0.9.8-mr3-acemusic`），原生 44.1 kHz 单声道输出，采用稳定采样配置（`temperature=0.7, top_p=0.90, top_k=50`）。
- **免安装独立客户端**：下载完整 Windows x64 便携包 ZIP 解压即用，无需安装 Python、CUDA Toolkit 或运行外部下载脚本；软件内置「设置 → 模型管理」一键下载、断点续传、SHA-256 校验、CUDA / CPU 独立后端准备、卸载显存与删除模型。
- **全局划词朗读与托盘**：默认 `F4` 划词朗读（剪贴板主通道 + Windows UI Automation 备用通道）、`F6` 停止、`F7` 暂停/继续，支持系统托盘后台运行。
- **首声低延迟与去爆音**：内置流式 RIFF/WAV 头状态机剥离（消除前导爆音）、首段自适应短句分段与 WASAPI 声卡异步并行唤醒。
- **本地音色自动发现**：公开客户端默认仅含 Audio8 原生声音；用户可在本机 `models/voices/` 中自行放置合法授权的 `<id>.wav` + `<id>.txt`（及可选 `voices.json`），软件重启自动识别，支持一键试听。
- **隐私与安全**：正文仅在内存中处理，不上传云端、不保存朗读历史；本地推理服务仅绑定 `127.0.0.1` 随机端口并禁用 WebUI/CORS，配合 Windows Job Object 退出强制清理；运行组件采用临时目录解压与核心 EXE/DLL SHA-256 校验。

## 快速开始

1. 从 Releases 下载完整便携包 `ReadSkiff-v1.0.0-windows-x64.zip`（请勿仅复制单个 EXE）。
2. 解压至任意普通文件夹，双击 `ReadSkiff.exe` 启动。
3. 打开 **设置 → 模型管理 · Audio8 本地语音**：
   - 有 NVIDIA 显卡：保持 `NVIDIA CUDA（推荐）`，点击 **一键准备模型**。
   - 无 NVIDIA 显卡：先切换为 `CPU`，再点击 **一键准备模型**（仅下载约 39 MB CPU 引擎 + 1.76 GiB BF16 模型）。
4. 准备完成后即可断网完全离线使用。

## 已知局限

- 中文朗读自然度仍存在一定不足，受限于当前 0.6B 模型上限。
- 连续长文朗读过程中仍可能出现一定程度的声线变化。
- `audio.cpp` 当前版本 HTTP 接口在整段解码完成后才返回响应，首声响应时间受限于单段生成耗时。
- 公开客户端不含额外第三方预设音色，优质预设音色数量有限。
- CPU 后端生成速度明显较慢（本机实测 RTF ≈ 3.70）。
- 尚未在完全无开发环境的全新 Windows 裸机、AMD/Intel GPU 上完成实测。

## 源码运行与构建

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python main.py
```

构建便携客户端：`.\scripts\build_exe.ps1`。

## 许可证与第三方声明

- 源码遵循 [LICENSE](LICENSE)，第三方组件、模型及参考音频隔离说明详见 [THIRD_PARTY.md](THIRD_PARTY.md)。
