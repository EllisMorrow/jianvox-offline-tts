# 项目结构（ReadSkiff v1.0.0）

```text
readskiff/
├── main.py                      # Python 源码与 PyInstaller 打包统一入口
├── requirements.txt             # 轻量应用依赖（无 PyTorch / CUDA）
├── app/
│   ├── version.py               # 品牌标识、版本号与 44.1 kHz 采样率常量
│   ├── settings.py              # 路径解析（源码/冻结模式）、配置校验与旧配置迁移
│   ├── model_worker.py          # audio.cpp 本地回环进程监督（Windows Job Object）与 PCM 流式客户端
│   ├── model_manager.py         # 内置 CUDA/CPU 引擎与 Audio8 模型下载、SHA-256 校验与安全原子解压
│   ├── reader_core.py           # 文本分段、流式播放缓冲、任务取消与 MP3 导出编排
│   ├── reader_app.py            # 主应用状态机与事件循环
│   ├── reader_ui.py             # CustomTkinter 界面构建（含模型管理与试听）
│   ├── audio_output.py          # Windows WASAPI 44.1 kHz 输出与设备热插拔恢复
│   ├── mp3_export.py            # 基于 libsndfile 的流式 MP3 编码（无需外部 FFmpeg）
│   ├── win_native.py            # 全局快捷键、系统托盘、单实例互斥锁与剪贴板取字
│   ├── startup.py               # Windows 当前用户开机自启管理（兼容 EXE 与源码）
│   └── ...                      # 主题配色、符号屏蔽、语速变速、隐私清理等模块
├── assets/                      # 应用图标与界面资源
├── scripts/build_exe.ps1        # PyInstaller 便携客户端构建脚本
├── tests/                       # 自动化单元与安全回归测试
└── .github/workflows/checks.yml # GitHub Actions Windows CI
```

运行期本地目录（不纳入 Git）：`models/audio8/`、`runtime/audio_cpp/`、`runtime/audio_cpp_cpu/`、`dist/`、`.venv/`。
