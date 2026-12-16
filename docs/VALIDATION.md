# 验证与测试说明（ReadSkiff v1.0.0）

## 1. 自动化测试

在项目根目录运行与 GitHub Actions 一致的测试套：

```powershell
pytest tests/test_security_and_voices.py tests/test_audio_gain.py tests/test_audio_output.py tests/test_export_plan.py tests/test_export_estimate.py tests/test_symbol_filter.py tests/test_update_check.py tests/test_startup.py tests/test_theme.py tests/test_ui_palettes.py -q
```

覆盖范围：安全路径与 ZIP 解压边界（路径穿越、符号链接、解压炸弹）、CPU 清单零 CUDA 依赖、音量限幅、WASAPI 设备恢复、MP3 分章规划与时间预估、符号屏蔽、更新检查、开机自启与主题对比度。

## 2. 本机真实运行验证（RTX 3060 12GB / 32GB RAM / Windows x64）

- **CUDA 后端**：冷加载约 2.01 秒，中文合成 RTF 0.348–0.360（约 2.8× 实时），44.1 kHz 单声道 MP3 导出与退出零残留进程验证通过。
- **CPU 后端**：`audiocpp_server --backend cpu` 独立中文合成验证通过（冷加载 2.21 秒，RTF 3.02，不依赖 NVIDIA 显卡）。
- **独立便携包**：将 `ReadSkiff-v1.0.0-windows-x64.zip` 解压至独立临时目录验证启动通过。
- **尚未验证环境**：尚未在完全无开发环境的全新裸机 Windows 电脑或 AMD/Intel GPU 上实测。
