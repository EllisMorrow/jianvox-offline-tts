# 第三方组件与许可证声明（Third-Party Notices）

朗文舟 ReadSkiff 的源码采用原项目 [LICENSE](LICENSE) 许可证。软件运行及分发所涉及的第三方组件与资源如下：

## 1. 语音模型（用户按需在软件内下载，不随源码仓库分发）
- **Audio8-TTS-Realistic-0.6b-GGUF**
  - 来源：`https://huggingface.co/audio-cpp/Audio8-TTS-Realistic-0.6b-GGUF`（上游：`Edge0-AI/Audio8_TTS`）
  - 许可证：Apache License 2.0

## 2. 推理引擎（用户按需在软件内下载，不随源码仓库分发）
- **audio.cpp**（`v0.9.8-mr3-acemusic`）
  - 来源：`https://github.com/0xShug0/audio.cpp`
  - 许可证：Apache License 2.0（底层基于 ggml，MIT License）
  - Windows CUDA 运行库（`cublas64_13.dll`、`cudart64_13.dll`、`cufft64_12.dll` 等）随 `audio.cpp` 官方预编译包按需下载。

## 3. 参考音色说明
- 本软件公开源码与 Release 客户端发布包**不再随包分发任何第三方真人示例参考音频**，默认使用 Audio8 模型内置原生声音。
- 如用户本机在 `models/voices/` 中自行放置合法授权的参考音频（`<id>.wav` 与 `<id>.txt`），软件会自动识别并加载。
- 历史提交说明：早期提交 `e36a44f`、`e6f4226`、`afa187b` 曾包含来自 `Edge0-AI/Audio8_TTS` 的公开示例音频，现已从当前主线与发布包中移除（按不重写公共 Git 历史原则保留原提交记录）。

## 4. Python 应用依赖（随 Windows 便携客户端打包）
- **CustomTkinter** — MIT License
- **Pillow** — MIT-CMU License
- **NumPy** — BSD-3-Clause License
- **sounddevice** (PortAudio) — MIT License
- **soundfile** (libsndfile，内置 MP3/LAME 编码支持，无需额外安装 FFmpeg) — BSD-3-Clause / LGPL
- **audiotsm** — MIT License
- **darkdetect** — BSD-3-Clause License
- **PyInstaller**（仅用于构建） — GPL-2.0 with Bootloader Exception
