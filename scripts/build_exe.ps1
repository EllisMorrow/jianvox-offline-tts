# Build lightweight portable JianVox.exe (x64) without bundling PyTorch or models.
# Requires a lightweight GUI venv (.build_venv) with customtkinter, darkdetect, pillow, numpy, sounddevice, soundfile, audiotsm, pyinstaller.
Set-Location (Split-Path -Parent $PSScriptRoot)
$py = if (Test-Path ".build_venv\Scripts\pyinstaller.exe") { ".build_venv\Scripts\pyinstaller.exe" } else { "pyinstaller" }
& $py --noconfirm --clean --windowed --onedir `
    --name JianVox `
    --icon "assets\app.ico" `
    --paths "app" `
    --hidden-import source_speedtest `
    --add-data "assets;assets" `
    --add-data "app\worker_entry.py;app" `
    --add-data "scripts\download_manifest.json;scripts" `
    --add-data "scripts\model_manifest_0_6b.json;scripts" `
    --add-data "scripts\download_tts.py;scripts" `
    --add-data "scripts\requirements-offline.txt;scripts" `
    --collect-all customtkinter `
    --collect-all sounddevice `
    --collect-all soundfile `
    --collect-all audiotsm `
    --exclude-module torch `
    --exclude-module torchaudio `
    --exclude-module transformers `
    --exclude-module faster_qwen3_tts `
    --exclude-module gradio `
    main.py
