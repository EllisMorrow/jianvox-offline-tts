# 验证与发布说明（聆笺 JianVox v1.1.0）

## 一、v1.1.0 实测记录

- **全量自动化测试**：`pytest -q`（306 passed, 1 skipped, 457 subtests passed）+ `tests/smoke_ui.py` + `tests/smoke_ui.py --hidden` + 125%/150% DPI 缩放渲染检查 + GitHub Actions Windows CI 全绿通过。
- **本机真实 GPU 运行环境**（NVIDIA GeForce RTX 3060 12GB / Windows x64 / Python 3.12.10 + PyTorch 2.7.1+cu128 + `faster-qwen3-tts==0.5.4` + BF16）：
  - **1.7B CustomVoice**：冷启动 23.71 s，首音 0.45–0.56 s，RTF 0.59–0.64，显存增量约 +4.65 GiB，物理常驻内存（Working Set）约 2.07 GiB。
  - **0.6B CustomVoice**：冷启动 22.62 s，首音 0.47–0.53 s，RTF 0.53–0.55，显存增量约 +2.75 GiB（较 1.7B 显存增量降低约 41%–42%），物理常驻内存（Working Set）约 2.11 GiB；9 种预设音色全部通过 24 kHz 流式验证。
  - **稳定性与资源回收**：连续 30+ 次短文本、长短交替、中途取消、长文本 MP3 导出及 5 轮（10 次）双模型往返切换均未复现持续内存增长；关闭模型后推理进程数与线程数归零，RAM/VRAM 完全回收。
  - **历史升级与打包 EXE**：在隔离 `LOCALAPPDATA` 目录下验证打包版 `JianVox.exe` 正常模式启动，覆盖 `v1.0.4` 老用户直接升级（零重下）、仅 0.6B 自动本地回退及 `model_enabled=False` 保持关闭，退出后均零残留进程。
- **客观限制**：尚未在完全无开发环境的全新裸机 Windows 电脑上实测从零联网下载并安装全套环境的端到端流程。

## 二、后续版本发布原则

- **默认策略**：今后常规功能更新、性能优化、体验改进与 Bug 修复，在完成必要验证后**默认以正式稳定版（Latest Release）发布**。
- **Pre-release 例外**：仅当包含实验性功能、重大架构变更尚未充分验证、存在明确兼容性风险或项目维护者特别指定时，才采用 Pre-release 方式。
