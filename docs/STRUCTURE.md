# 项目结构（聆笺 JianVox v1.0.1）

```text
jianvox-offline-tts/
├── main.py                      # Python 源码与 PyInstaller 打包统一入口
├── app/
│   ├── version.py               # 品牌与版本（v1.0.1）
│   ├── settings.py              # 统一数据目录（%LOCALAPPDATA%\JianVox）、配置校验与旧版资源复用
│   ├── resource_manager.py      # 内置资源管理、6 套下载源 URL 解析、私有 Python 与离线 wheel 自动安装
│   ├── worker_entry.py          # 完全自包含的外部 Python 3.12 Qwen3-TTS 推理子进程
│   ├── model_worker.py          # 本地受控进程 IPC 监督与 Windows Job Object 退出保护
│   ├── ui_themes.py             # 14 套经典低饱和度配色 × 明暗双模式（28 种语义配色）
│   ├── reader_core.py           # 文本分段、24 kHz 流式播放、任务取消与 MP3 导出编排
│   ├── reader_app.py / reader_ui.py
│   └── ...
├── scripts/
│   ├── build_exe.ps1            # 轻量便携 JianVox.exe 构建脚本
│   ├── download_manifest.json   # 117 个原版固定文件与可信 SHA-256 清单
│   ├── download_tts.py          # HTTPS 断点续传与 SHA-256 校验下载器
│   └── requirements-offline.txt # 固定哈希离线依赖清单
├── tests/                       # 290+ 项全量自动化回归测试与 UI 冒烟测试
└── .github/workflows/checks.yml # Windows CI 自动化检查
```
