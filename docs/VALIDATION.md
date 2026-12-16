# 验证与测试说明（聆笺 JianVox v1.0.1）

- **全量自动化测试**：`pytest tests/ -q`（290 passed, 1 skipped, 457 subtests passed）+ `smoke_ui.py` + `smoke_ui.py --hidden` + `download_tts.py --check`。
- **本机真实运行（RTX 3060 12GB / 32GB 内存 / Windows x64）**：
  - 统一用户数据目录 `%LOCALAPPDATA%\JianVox` 离线重建私有 Python 3.12 + PyTorch CUDA 12.8 环境并通过真实 24 kHz 中文 GPU 合成验证（冷加载 ~22s，RTF ~0.63）。
  - 6 套下载源大文件（3.83 GB 模型主权重、682 MB tokenizer、3.27 GB Torch cu128）均已通过真实 HTTP `206 Partial Content` Range GET 验证。
- **尚未验证限制**：尚未在完全无开发环境的全新裸机 Windows 电脑上执行从零 8.05 GB 联网下载与端到端安装实测，故 `v1.0.1` 以 Pre-release 形式发布。
