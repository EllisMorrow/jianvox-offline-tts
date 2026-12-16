"""Unified entry point for ReadSkiff (Python source and packaged Windows EXE)."""
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    _app_dir = str(Path(__file__).resolve().parent / "app")
    if _app_dir not in sys.path:
        sys.path.insert(0, _app_dir)

import logging
from tkinter import messagebox
from reader_app import App
from version import APP_NAME


def main() -> None:
    try:
        App(
            preview="--preview" in sys.argv,
            start_hidden="--tray" in sys.argv,
            demo="--demo" in sys.argv,
        )
    except Exception:
        logging.exception("ReadSkiff desktop application failed")
        messagebox.showerror(
            APP_NAME,
            "程序未能启动。请检查运行环境与模型文件；程序未保存错误日志。",
        )


if __name__ == "__main__":
    main()
