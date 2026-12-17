@echo off
chcp 65001 >nul
cd /d "%~dp0xiaozhi-server"
set PATH=%CD%;%PATH%

ffmpeg -version >nul 2>&1
if errorlevel 1 (
    echo [AVISO] Falta ffmpeg. Instalando automaticamente con winget...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    for /f "usebackq delims=" %%p in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%CD%;%%p"
)

if not exist ".venv\Scripts\python.exe" (
    echo Primero ejecuta 1_INSTALAR_Y_CONFIGURAR.bat
    pause
    exit /b 1
)
echo Iniciando servidor Xiaozhi Cyberpunk (Gemini + Vosk ES + EdgeTTS)...
.venv\Scripts\python.exe app.py
pause
