@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ========================================================
echo   VOLT // Actualizar Firmware ESP32-S3 (SIN BORRAR WIFI)
echo ========================================================
echo.
set "BIN=firmware\xiaozhi.bin"
if not exist "%BIN%" (
    echo [ERROR] No se encontro %BIN%
    pause
    exit /b 1
)
set "PY=xiaozhi-server\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python\python.exe"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=COM3"

echo Flasheando %BIN% en %PORT% (offset 0x20000, conserva NVS/WiFi)...
"%PY%" -m esptool --chip esp32s3 --port %PORT% --baud 460800 write-flash 0x20000 "%BIN%"
if errorlevel 1 (
    echo.
    echo [ERROR] No se pudo flashear. Verifica que el ESP32 este conectado en %PORT%.
    echo Puedes pasar otro puerto asi: ACTUALIZAR_FIRMWARE_SIN_BORRAR_WIFI.bat COM4
) else (
    echo.
    echo [OK] Firmware actualizado y tu WiFi sigue intacto!
)
pause
