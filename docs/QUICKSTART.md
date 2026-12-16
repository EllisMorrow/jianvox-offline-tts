# 快速入门（ReadSkiff v1.0.0）

## 1. Windows 独立客户端（推荐）

1. 从 GitHub Releases 下载完整便携包 `ReadSkiff-v1.0.0-windows-x64.zip`（请勿仅复制单个 EXE）。
2. 解压至任意普通文件夹（建议非 C 盘受保护目录）。
3. 双击 `ReadSkiff.exe` 启动，界面可直接打开（不因模型缺失而崩溃）。
4. 打开 **设置 → 模型管理 · Audio8 本地语音**：
   - 有 NVIDIA 显卡：保持 `NVIDIA CUDA（推荐）`，点击 **一键准备模型**。
   - 无 NVIDIA 显卡：先切换为 `CPU`，再点击 **一键准备模型**（仅需下载约 39 MB CPU 引擎 + 1.33 GiB 模型，无需 CUDA；CPU 合成速度明显慢于 GPU）。
5. 准备完成后即可断网完全离线使用。

## 2. 常用快捷键

- `F4`：划词朗读（剪贴板主通道 + Windows UI Automation 备用通道）
- `F6`：停止朗读（或取消导出/预估）
- `F7`：暂停 / 继续

## 3. Python 源码启动（开发者）

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python main.py
```
