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

## 3. 内置预设音色参考音频
- `assets/voices/zh_casual_gentle.wav`（源自 `Edge0-AI/Audio8_TTS` `docs/realistic-0.6b/audio/sample-19-reference.wav`）
- `assets/voices/zh_narrator_calm.wav`（源自 `Edge0-AI/Audio8_TTS` `docs/realistic-0.6b/audio/sample-18-reference.wav`）
- 仓库整体采用 Apache License 2.0，但上述音频为公开示例参考片段，**不代表获得 Audio8 官方背书或说话人本人的商业/独立肖像声音授权**；仅用于本软件个人离线朗读体验，请勿将其用于商业配音、冒充他人或其他未经授权用途。

## 4. Python 应用依赖（随 Windows 便携客户端打包）
- **CustomTkinter** — MIT License
- **Pillow** — MIT-CMU License
- **NumPy** — BSD-3-Clause License
- **sounddevice** (PortAudio) — MIT License
- **soundfile** (libsndfile，内置 MP3/LAME 编码支持，无需额外安装 FFmpeg) — BSD-3-Clause / LGPL
- **audiotsm** — MIT License
- **darkdetect** — BSD-3-Clause License
- **PyInstaller**（仅用于构建） — GPL-2.0 with Bootloader Exception
