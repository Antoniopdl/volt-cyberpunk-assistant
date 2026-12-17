@echo off
cd /d "%~dp0"
echo Iniciando servidor local Xiaozhi (Gemini + Vosk ES + EdgeTTS)...
.venv\Scripts\python.exe app.py
pause
