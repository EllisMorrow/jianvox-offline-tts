# Changelog

## v1.0.0 (2026-12-16) — 朗文舟 ReadSkiff（最终版本 · 已停止主动维护）

- **项目状态**：本项目已完成最终成果固化并停止主动开发与维护（Discontinued），源码与最终版本保留供个人使用与技术参考。
- **品牌升级**：由「聆笺 JianVox」全面升级为「朗文舟 ReadSkiff」。
- **推理架构切换**：完全移除旧版 Qwen3-TTS 1.7B 与 PyTorch/CUDA Python 依赖，正式采用 `Audio8 TTS Realistic Air 0.6B (BF16 GGUF)` + `audio.cpp` (`v0.9.8-mr3-acemusic`)，原生 44.1 kHz 单声道输出，默认采样参数 `temperature=0.7, top_p=0.90, top_k=50`。
- **独立客户端与内置准备**：提供免安装 Windows x64 便携客户端 ZIP，在「设置 → 模型管理」中内置 CUDA / CPU 独立后端一键下载、断点续传、SHA-256 校验、临时目录原子解压、卸载显存与删除模型。
- **音色与试听**：新增朗读界面「试听」按钮，支持模型默认原生音色及本地参考音色自动加载。
- **安全与稳定性**：修复冻结模式托盘图标路径、配置路径逃逸拦截、ZIP 解压防符号链接/防路径穿越/防解压炸弹、Windows Job Object 进程回收及本地回环服务身份校验。

## v0.9.1 及更早版本（历史版本 · 聆笺 JianVox）

- 历史版本基于 Qwen3-TTS 1.7B 后端，相关源码与 Release 保留在 Git 历史中，不再作为当前主线维护架构。
