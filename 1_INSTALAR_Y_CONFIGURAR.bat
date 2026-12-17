@echo off
chcp 65001 >nul
cd /d "%~dp0xiaozhi-server"

echo ==================================================
echo   INSTALADOR ASISTENTE XIAOZHI CYBERPUNK (GEMINI)
echo ==================================================
echo.

set PY_CMD=
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    set PY_CMD=py -3.12
    goto :found_python
)

for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo %PYVER% | findstr /b "3.10. 3.11. 3.12." >nul 2>&1
if not errorlevel 1 (
    set PY_CMD=python
    goto :found_python
)

echo [AVISO] Se necesita Python 3.12 para torch==2.2.2.
echo         Intentando instalar Python 3.12 automaticamente con winget...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Instala Python 3.12 manualmente desde:
    echo         https://www.python.org/downloads/release/python-31210/
    pause
    exit /b 1
)
set PY_CMD=py -3.12

:found_python
echo Usando Python: %PY_CMD%
echo.

echo [1/3] Detectando tu IP local...
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notmatch '^169\.254' } | Select-Object -First 1 -ExpandProperty IPAddress)"`) do set MYIP=%%i
if "%MYIP%"=="" set MYIP=192.168.1.100
echo       Tu IP detectada es: %MYIP%
echo.

echo [2/3] Creando entorno virtual e instalando dependencias...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv
) else (
    echo       Entorno virtual existente detectado. Se conservara para acelerar.
)

set "UV_EXE="
where uv >nul 2>&1
if not errorlevel 1 (
    set "UV_EXE=uv"
) else (
    if not exist ".venv\Scripts\uv.exe" (
        echo       Instalando uv para acelerar la instalacion de paquetes...
        .venv\Scripts\python.exe -m pip install --quiet uv >nul 2>&1
    )
    if exist ".venv\Scripts\uv.exe" set "UV_EXE=.venv\Scripts\uv.exe"
)

if defined UV_EXE (
    %UV_EXE% pip install --python .venv\Scripts\python.exe -r requirements-portable.txt
) else (
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\pip.exe install -r requirements-portable.txt
)
if errorlevel 1 (
    echo [ERROR] Fallo la instalacion de paquetes.
    pause
    exit /b 1
)

echo.
echo [3/3] Configurando data\.config.yaml...
set /p GROQ_KEY="Pega tu API Key de Groq (o presiona Enter para configurarla en la App): "
powershell -NoProfile -Command "$cfg = Get-Content 'data\.config.yaml' -Raw; $cfg = $cfg -replace 'ws://[^:]+:8000/xiaozhi/v1/', 'ws://%MYIP%:8000/xiaozhi/v1/'; if ('%GROQ_KEY%' -ne '') { $cfg = $cfg -replace 'PON_AQUI_TU_API_KEY_DE_GROQ', '%GROQ_KEY%' }; Set-Content 'data\.config.yaml' $cfg -Encoding UTF8"

echo.
echo ==================================================
echo   LISTO!
echo   Tu IP local es: %MYIP%
echo   (Si tu ESP32-S3 no tiene compilada esta IP,
echo    usa http://%MYIP%:8003/xiaozhi/ota/)
echo.
echo   Ahora abre: XIAOZHI_APP.vbs  (App de Windows + Widget)
echo   O ejecuta:  2_INICIAR_SERVIDOR.bat (solo servidor)
echo ==================================================
pause
