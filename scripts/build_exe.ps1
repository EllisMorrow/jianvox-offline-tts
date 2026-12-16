# Build ReadSkiff.exe portable Windows client (x64)
Set-Location (Split-Path -Parent $PSScriptRoot)
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --onedir `
    --name ReadSkiff `
    --icon "assets\app.ico" `
    --paths "app" `
    --add-data "assets;assets" `
    --collect-all customtkinter `
    --collect-all sounddevice `
    --collect-all soundfile `
    --collect-all audiotsm `
    main.py
