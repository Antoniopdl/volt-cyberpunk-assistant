$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$OutDir = Join-Path $Root "Xiaozhi-Cyberpunk-Portable"
$PythonDir = Join-Path $OutDir "python"
$SitePackages = Join-Path $PythonDir "Lib\site-packages"
$ServerSrc = Join-Path $Root "xiaozhi-server"
$ServerDst = Join-Path $OutDir "xiaozhi-server"
$ReqFile = Join-Path $ServerSrc "requirements-portable.txt"

$PythonEmbedUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
$ZipPath = Join-Path $env:TEMP "python-3.12.10-embed-amd64.zip"

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "  GENERADOR DE VERSION PORTABLE - XIAOZHI" -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan
Write-Host ""

if (Test-Path $OutDir) {
    Write-Host "[1/5] Limpiando compilacion anterior..."
    Remove-Item -Recurse -Force $OutDir
} else {
    Write-Host "[1/5] Preparando carpeta de salida..."
}
New-Item -ItemType Directory -Force -Path $PythonDir | Out-Null
New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null

Write-Host "[2/5] Descargando Python 3.12.10 embebido..."
if (-not (Test-Path $ZipPath)) {
    Invoke-WebRequest -Uri $PythonEmbedUrl -OutFile $ZipPath
}
Expand-Archive -Path $ZipPath -DestinationPath $PythonDir -Force

# Habilitar site-packages y ruta al servidor en python312._pth
$PthFile = Join-Path $PythonDir "python312._pth"
@"
python312.zip
.
Lib\site-packages
..\xiaozhi-server
import site
"@ | Set-Content -Path $PthFile -Encoding ASCII

Write-Host "[3/5] Instalando dependencias ligeras (sin torch/funasr)..."
$UvCmd = Get-Command uv -ErrorAction SilentlyContinue
if (-not $UvCmd) {
    $VenvUv = Join-Path $ServerSrc ".venv\Scripts\uv.exe"
    if (Test-Path $VenvUv) {
        $UvCmd = $VenvUv
    }
} else {
    $UvCmd = $UvCmd.Source
}

if (-not $UvCmd) {
    $VenvPy = Join-Path $ServerSrc ".venv\Scripts\python.exe"
    if (Test-Path $VenvPy) {
        Write-Host "      Instalando uv temporalmente en .venv..."
        & $VenvPy -m pip install --quiet uv
        $VenvUv = Join-Path $ServerSrc ".venv\Scripts\uv.exe"
        if (Test-Path $VenvUv) { $UvCmd = $VenvUv }
    }
}

if ($UvCmd) {
    & $UvCmd pip install --target $SitePackages --python-version 3.12 -r $ReqFile
    if ($LASTEXITCODE -ne 0) { throw "Fallo uv pip install" }
} else {
    $SysPy = Get-Command python -ErrorAction SilentlyContinue
    if (-not $SysPy) { throw "No se encontro uv ni python para instalar paquetes." }
    & $SysPy.Source -m pip install --target $SitePackages -r $ReqFile
    if ($LASTEXITCODE -ne 0) { throw "Fallo pip install" }
}

Write-Host "[4/5] Copiando archivos del servidor y ffmpeg..."
New-Item -ItemType Directory -Force -Path $ServerDst | Out-Null

# Robocopy excluyendo .venv, caches, tests y el modelo pesado SenseVoiceSmall
$ExcludeDirs = @(".venv", "__pycache__", ".pytest_cache", "tmp", "tests", "performance_tester", "SenseVoiceSmall")
$RoboArgs = @(
    $ServerSrc, $ServerDst,
    "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NS",
    "/XD"
) + $ExcludeDirs
& robocopy @RoboArgs | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Error al copiar xiaozhi-server (robocopy exit $LASTEXITCODE)" }

# Copiar ffmpeg.exe
$FfmpegCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($FfmpegCmd) {
    Copy-Item -Path $FfmpegCmd.Source -Destination (Join-Path $ServerDst "ffmpeg.exe") -Force
} else {
    Write-Warning "No se encontro ffmpeg.exe en el sistema. Copialo manualmente a $ServerDst\ffmpeg.exe"
}

Write-Host "[5/5] Creando scripts de inicio y app gráfica para el usuario final..."

Copy-Item -Path (Join-Path $Root "volt_desktop.py") -Destination (Join-Path $OutDir "volt_desktop.py") -Force
Copy-Item -Path (Join-Path $Root "XiaozhiLauncher.ps1") -Destination (Join-Path $OutDir "XiaozhiLauncher.ps1") -Force
Copy-Item -Path (Join-Path $Root "XIAOZHI_APP.vbs") -Destination (Join-Path $OutDir "XIAOZHI_APP.vbs") -Force
Copy-Item -Path (Join-Path $Root "XIAOZHI_APP.bat") -Destination (Join-Path $OutDir "XIAOZHI_APP.bat") -Force

@"
@echo off
chcp 65001 >nul
cd /d "%~dp0xiaozhi-server"
set PATH=%CD%;%PATH%
echo ==================================================
echo   ASISTENTE XIAOZHI CYBERPUNK
echo   Dashboard Web: http://localhost:8003/dashboard
echo ==================================================
echo.
..\python\python.exe app.py
pause
"@ | Set-Content -Path (Join-Path $OutDir "INICIAR_SERVIDOR.bat") -Encoding UTF8

@"
@echo off
chcp 65001 >nul
cd /d "%~dp0xiaozhi-server"

echo ==================================================
echo   CONFIGURACION RAPIDA - XIAOZHI CYBERPUNK
echo ==================================================
echo.
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notmatch '^169\.254' } | Select-Object -First 1 -ExpandProperty IPAddress)"`) do set MYIP=%%i
if "%MYIP%"=="" set MYIP=192.168.1.100
echo Tu IP local detectada: %MYIP%
echo.
set /p GEMINI_KEY="Pega tu API Key de Gemini (o Enter para configurarla luego en el Dashboard): "
powershell -NoProfile -Command "$cfg = Get-Content 'data\.config.yaml' -Raw; $cfg = $cfg -replace 'ws://[^:]+:8000/xiaozhi/v1/', 'ws://%MYIP%:8000/xiaozhi/v1/'; if ('%GEMINI_KEY%' -ne '') { $cfg = $cfg -replace 'PON_AQUI_TU_API_KEY_DE_GEMINI', '%GEMINI_KEY%' }; Set-Content 'data\.config.yaml' $cfg -Encoding UTF8"

echo.
echo Listo! Ahora ejecuta INICIAR_SERVIDOR.bat
pause
"@ | Set-Content -Path (Join-Path $OutDir "CONFIGURAR_PRIMERA_VEZ.bat") -Encoding UTF8

$SizeMB = [math]::Round(((Get-ChildItem -Recurse -File $OutDir | Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host ""
Write-Host "==================================================" -ForegroundColor Green
Write-Host "  VERSION PORTABLE LISTA! ($SizeMB MB)" -ForegroundColor Green
Write-Host "  Carpeta: $OutDir" -ForegroundColor Green
Write-Host "  Ya puedes comprimirla en .zip y compartirla." -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
