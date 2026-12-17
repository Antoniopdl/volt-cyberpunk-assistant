Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms

# Detectar rutas (soporta tanto repo de desarrollo como carpeta portable)
$RootDir = $PSScriptRoot
$ServerDir = Join-Path $RootDir "xiaozhi-server"
$PortablePy = Join-Path $RootDir "python\python.exe"
$VenvPy = Join-Path $ServerDir ".venv\Scripts\python.exe"

if (Test-Path $PortablePy) {
    $PythonExe = $PortablePy
} elseif (Test-Path $VenvPy) {
    $PythonExe = $VenvPy
} else {
    [System.Windows.MessageBox]::Show(
        "No se encontró el entorno de Python.`nEjecuta primero 1_INSTALAR_Y_CONFIGURAR.bat.",
        "Xiaozhi Cyberpunk",
        "OK",
        "Error"
    ) | Out-Null
    exit 1
}

$ConfigPath = Join-Path $ServerDir "data\.config.yaml"

function Get-LocalIP {
    try {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 |
            Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notmatch '^169\.254' } |
            Select-Object -First 1 -ExpandProperty IPAddress)
        if ($ip) { return $ip }
    } catch {}
    return "192.168.1.100"
}

function Read-ConfigValues {
    $res = @{ IP = (Get-LocalIP); ApiKey = "" }
    if (Test-Path $ConfigPath) {
        $raw = Get-Content $ConfigPath -Raw -Encoding UTF8
        if ($raw -match 'ws://([^:]+):8000/xiaozhi/v1/') {
            $detected = $Matches[1]
            if ($detected -and $detected -ne 'TU_IP_LOCAL') {
                $res.IP = $detected
            }
        }
        if ($raw -match 'api_key:\s*"([^"]*)"') {
            $k = $Matches[1]
            if ($k -and $k -ne 'PON_AQUI_TU_API_KEY_DE_GEMINI' -and $k -ne 'PON_AQUI_TU_API_KEY_DE_GROQ') {
                $res.ApiKey = $k
            }
        }
    }
    return $res
}

function Save-ConfigValues($ip, $apiKey) {
    if (-not (Test-Path $ConfigPath)) { return $false }
    $raw = Get-Content $ConfigPath -Raw -Encoding UTF8
    if ($ip) {
        $raw = $raw -replace 'ws://[^:]+:8000/xiaozhi/v1/', "ws://${ip}:8000/xiaozhi/v1/"
    }
    if ($apiKey) {
        $raw = $raw -replace 'api_key:\s*"[^"]*"', "api_key: `"$apiKey`""
    }
    Set-Content -Path $ConfigPath -Value $raw -Encoding UTF8
    return $true
}

[xml]$Xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="VOLT // CYBERPUNK"
        Width="520" Height="620"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        WindowStartupLocation="CenterScreen"
        ResizeMode="CanMinimize">
    <Window.Resources>
        <Style TargetType="Button" x:Key="NeonBtn">
            <Setter Property="Foreground" Value="#E6F7FF"/>
            <Setter Property="Background" Value="#141E30"/>
            <Setter Property="BorderBrush" Value="#00F0FF"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="FontFamily" Value="Segoe UI Semibold"/>
            <Setter Property="FontSize" Value="13"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Padding" Value="12,8"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="bd" Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="8" Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="bd" Property="Background" Value="#1D2D47"/>
                            </Trigger>
                            <Trigger Property="IsEnabled" Value="False">
                                <Setter TargetName="bd" Property="Opacity" Value="0.45"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style TargetType="TextBox" x:Key="CyberInput">
            <Setter Property="Background" Value="#0D1320"/>
            <Setter Property="Foreground" Value="#E6F7FF"/>
            <Setter Property="BorderBrush" Value="#2A3B5C"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Padding" Value="10,7"/>
            <Setter Property="FontFamily" Value="Consolas"/>
            <Setter Property="FontSize" Value="12.5"/>
            <Setter Property="CaretBrush" Value="#00F0FF"/>
        </Style>
    </Window.Resources>

    <Border x:Name="MainFrame" CornerRadius="14" Background="#0A0E17" BorderBrush="#00F0FF" BorderThickness="1.5">
        <Border.Effect>
            <DropShadowEffect Color="#00F0FF" BlurRadius="18" ShadowDepth="0" Opacity="0.28"/>
        </Border.Effect>

        <Grid Margin="18">
            <Grid.RowDefinitions>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="*"/>
            </Grid.RowDefinitions>

            <!-- Titlebar -->
            <Grid x:Name="TitleBar" Grid.Row="0" Background="Transparent" Margin="0,0,0,14">
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width="*"/>
                    <ColumnDefinition Width="Auto"/>
                </Grid.ColumnDefinitions>
                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                    <Ellipse x:Name="StatusDot" Width="11" Height="11" Fill="#FF4D6D" Margin="0,0,10,0"/>
                    <StackPanel>
                        <TextBlock Text="VOLT // CYBERPUNK" Foreground="#00F0FF" FontFamily="Segoe UI Black" FontSize="16"/>
                        <TextBlock x:Name="StatusLabel" Text="SERVIDOR DETENIDO" Foreground="#8CA0B8" FontFamily="Consolas" FontSize="11"/>
                    </StackPanel>
                </StackPanel>
                <StackPanel Grid.Column="1" Orientation="Horizontal" VerticalAlignment="Top">
                    <Button x:Name="BtnWidgetMode" Content="◱ Widget" Style="{StaticResource NeonBtn}"
                            FontSize="11" Padding="8,4" Margin="0,0,6,0" BorderBrush="#B026FF"/>
                    <Button x:Name="BtnMin" Content="—" Style="{StaticResource NeonBtn}"
                            FontSize="11" Padding="9,4" Margin="0,0,6,0" BorderBrush="#2A3B5C"/>
                    <Button x:Name="BtnClose" Content="✕" Style="{StaticResource NeonBtn}"
                            FontSize="11" Padding="9,4" BorderBrush="#FF4D6D" Foreground="#FF8FA3"/>
                </StackPanel>
            </Grid>

            <!-- Main Action Buttons + Startup Progress -->
            <StackPanel Grid.Row="1" Margin="0,0,0,12">
                <Grid Margin="0,0,0,10">
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="*"/>
                        <ColumnDefinition Width="10"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <Button x:Name="BtnToggleServer" Grid.Column="0" Content="▶ INICIAR SERVIDOR"
                            Style="{StaticResource NeonBtn}" Background="#0D2824" BorderBrush="#00FF9D" Foreground="#00FF9D"
                            FontSize="13.5" Padding="12,11"/>
                    <Button x:Name="BtnOpenDashboard" Grid.Column="2" Content="🌐 ABRIR DASHBOARD"
                            Style="{StaticResource NeonBtn}" Background="#141B33" BorderBrush="#00F0FF"
                            FontSize="13.5" Padding="12,11" IsEnabled="False"/>
                </Grid>
                <Grid>
                    <ProgressBar x:Name="StartupProgress" Height="7" Minimum="0" Maximum="100" Value="0"
                                 Background="#101726" Foreground="#00F0FF" BorderBrush="#1E2C45" BorderThickness="1"/>
                </Grid>
            </StackPanel>

            <!-- Quick Config Card (hidden in Widget mode) -->
            <Border x:Name="ConfigCard" Grid.Row="2" Background="#101726" BorderBrush="#1E2C45" BorderThickness="1" CornerRadius="10" Padding="14" Margin="0,0,0,12">
                <StackPanel>
                    <TextBlock Text="CONFIGURACIÓN RÁPIDA" Foreground="#B026FF" FontFamily="Segoe UI Bold" FontSize="11.5" Margin="0,0,0,10"/>

                    <TextBlock Text="IP Local (para ESP32-S3)" Foreground="#9FB3C8" FontSize="11.5" Margin="0,0,0,4"/>
                    <Grid Margin="0,0,0,10">
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width="*"/>
                            <ColumnDefinition Width="8"/>
                            <ColumnDefinition Width="Auto"/>
                        </Grid.ColumnDefinitions>
                        <TextBox x:Name="TxtIP" Grid.Column="0" Style="{StaticResource CyberInput}"/>
                        <Button x:Name="BtnDetectIP" Grid.Column="2" Content="↻ Detectar" Style="{StaticResource NeonBtn}" FontSize="11.5" Padding="10,6"/>
                    </Grid>

                    <TextBlock Text="API Key (Groq / Gemini)" Foreground="#9FB3C8" FontSize="11.5" Margin="0,0,0,4"/>
                    <Grid Margin="0,0,0,10">
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width="*"/>
                            <ColumnDefinition Width="8"/>
                            <ColumnDefinition Width="Auto"/>
                        </Grid.ColumnDefinitions>
                        <TextBox x:Name="TxtApiKey" Grid.Column="0" Style="{StaticResource CyberInput}"/>
                        <Button x:Name="BtnSaveConfig" Grid.Column="2" Content="💾 Guardar" Style="{StaticResource NeonBtn}" BorderBrush="#B026FF" FontSize="11.5" Padding="12,6"/>
                    </Grid>

                    <TextBlock x:Name="LblConfigHint" Text="Listo para iniciar." Foreground="#6E8299" FontSize="11"/>
                </StackPanel>
            </Border>

            <!-- Log Header (hidden in Widget mode) -->
            <Grid x:Name="LogHeader" Grid.Row="3" Margin="0,0,0,6">
                <TextBlock Text="CONSOLA DEL SERVIDOR" Foreground="#00F0FF" FontFamily="Segoe UI Bold" FontSize="11.5" VerticalAlignment="Center"/>
                <Button x:Name="BtnClearLog" Content="Limpiar" HorizontalAlignment="Right" Style="{StaticResource NeonBtn}"
                        FontSize="10.5" Padding="8,3" BorderBrush="#2A3B5C"/>
            </Grid>

            <!-- Log Box (hidden in Widget mode) -->
            <Border x:Name="LogCard" Grid.Row="4" Background="#070A11" BorderBrush="#1E2C45" BorderThickness="1" CornerRadius="8" Padding="8">
                <TextBox x:Name="TxtLogs" Background="Transparent" BorderThickness="0" Foreground="#A9C1D9"
                         FontFamily="Consolas" FontSize="11" IsReadOnly="True" TextWrapping="Wrap"
                         VerticalScrollBarVisibility="Auto" AcceptsReturn="True"/>
            </Border>
        </Grid>
    </Border>
</Window>
"@

$Reader = New-Object System.Xml.XmlNodeReader $Xaml
$Window = [Windows.Markup.XamlReader]::Load($Reader)

$TitleBar = $Window.FindName("TitleBar")
$StatusDot = $Window.FindName("StatusDot")
$StatusLabel = $Window.FindName("StatusLabel")
$BtnWidgetMode = $Window.FindName("BtnWidgetMode")
$BtnMin = $Window.FindName("BtnMin")
$BtnClose = $Window.FindName("BtnClose")
$BtnToggleServer = $Window.FindName("BtnToggleServer")
$BtnOpenDashboard = $Window.FindName("BtnOpenDashboard")
$StartupProgress = $Window.FindName("StartupProgress")
$ConfigCard = $Window.FindName("ConfigCard")
$LogHeader = $Window.FindName("LogHeader")
$LogCard = $Window.FindName("LogCard")
$TxtIP = $Window.FindName("TxtIP")
$BtnDetectIP = $Window.FindName("BtnDetectIP")
$TxtApiKey = $Window.FindName("TxtApiKey")
$BtnSaveConfig = $Window.FindName("BtnSaveConfig")
$LblConfigHint = $Window.FindName("LblConfigHint")
$BtnClearLog = $Window.FindName("BtnClearLog")
$TxtLogs = $Window.FindName("TxtLogs")

# Cargar config inicial
$cfg = Read-ConfigValues
$TxtIP.Text = $cfg.IP
$TxtApiKey.Text = $cfg.ApiKey

# Estado del proceso servidor
$script:ServerProc = $null
$script:IsWidget = $false
$script:ServerReady = $false
$script:StartupPct = 0
$script:TickCount = 0
$LogDir = Join-Path $ServerDir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$script:OutLogFile = Join-Path $LogDir "server_out.log"
$script:ErrLogFile = Join-Path $LogDir "server_err.log"
$script:OutPos = 0L
$script:ErrPos = 0L

function Append-Log($msg) {
    $TxtLogs.AppendText("$msg`r`n")
    if ($TxtLogs.Text.Length -gt 18000) {
        $TxtLogs.Text = $TxtLogs.Text.Substring($TxtLogs.Text.Length - 12000)
    }
    $TxtLogs.ScrollToEnd()
}

function Read-NewLogLines($path, [ref]$posRef) {
    $lines = @()
    if (-not (Test-Path $path)) { return $lines }
    try {
        $fs = [System.IO.File]::Open($path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            if ($fs.Length -gt $posRef.Value) {
                $fs.Seek($posRef.Value, [System.IO.SeekOrigin]::Begin) | Out-Null
                $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
                while (-not $sr.EndOfStream) {
                    $l = $sr.ReadLine()
                    if ($null -ne $l) { $lines += $l }
                }
                $posRef.Value = $fs.Position
            }
        } finally {
            $fs.Close()
        }
    } catch {}
    return $lines
}

function Test-PortReady($port) {
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $ar = $tcp.BeginConnect("127.0.0.1", $port, $null, $null)
        $ok = $ar.AsyncWaitHandle.WaitOne(40, $false)
        if ($ok -and $tcp.Connected) {
            $tcp.EndConnect($ar)
            $tcp.Close()
            return $true
        }
        $tcp.Close()
    } catch {}
    return $false
}

function Set-UIState($state, $pct = 0, $detail = "") {
    $StartupProgress.Value = $pct
    if ($state -eq "ready") {
        $StatusDot.Fill = [Windows.Media.BrushConverter]::new().ConvertFromString("#00FF9D")
        $StatusLabel.Text = "EN LÍNEA • :8000 / :8003 (100%)"
        $StartupProgress.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#00FF9D")
        $BtnToggleServer.Content = "■ DETENER SERVIDOR"
        $BtnToggleServer.BorderBrush = [Windows.Media.BrushConverter]::new().ConvertFromString("#FF4D6D")
        $BtnToggleServer.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#FF8FA3")
        $BtnToggleServer.Background = [Windows.Media.BrushConverter]::new().ConvertFromString("#2B111A")
        $BtnOpenDashboard.IsEnabled = $true
    } elseif ($state -eq "starting") {
        $StatusDot.Fill = [Windows.Media.BrushConverter]::new().ConvertFromString("#FFB703")
        $StatusLabel.Text = "INICIANDO ($pct%) • $detail"
        $StartupProgress.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#00F0FF")
        $BtnToggleServer.Content = "■ CANCELAR"
        $BtnToggleServer.BorderBrush = [Windows.Media.BrushConverter]::new().ConvertFromString("#FFB703")
        $BtnToggleServer.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#FFD166")
        $BtnToggleServer.Background = [Windows.Media.BrushConverter]::new().ConvertFromString("#261E0A")
        $BtnOpenDashboard.IsEnabled = $false
    } else {
        $StatusDot.Fill = [Windows.Media.BrushConverter]::new().ConvertFromString("#FF4D6D")
        $StatusLabel.Text = "SERVIDOR DETENIDO"
        $StartupProgress.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#00F0FF")
        $BtnToggleServer.Content = "▶ INICIAR SERVIDOR"
        $BtnToggleServer.BorderBrush = [Windows.Media.BrushConverter]::new().ConvertFromString("#00FF9D")
        $BtnToggleServer.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#00FF9D")
        $BtnToggleServer.Background = [Windows.Media.BrushConverter]::new().ConvertFromString("#0D2824")
        $BtnOpenDashboard.IsEnabled = $false
    }
}

function Start-XiaozhiServer {
    if ($script:ServerProc -and -not $script:ServerProc.HasExited) { return }

    # Si hay una instancia previa ocupando el puerto 8003, avisar y limpiarla
    if (Test-PortReady 8003) {
        Append-Log "[Launcher] Puerto 8003 ocupado por instancia previa. Reiniciando..."
        Get-NetTCPConnection -LocalPort 8003 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
            try { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue } catch {}
        }
        Start-Sleep -Milliseconds 300
    }

    $script:ServerReady = $false
    $script:StartupPct = 15
    $script:OutPos = 0L
    $script:ErrPos = 0L
    "" | Set-Content -Path $script:OutLogFile -Encoding UTF8
    "" | Set-Content -Path $script:ErrLogFile -Encoding UTF8
    Set-UIState "starting" 15 "Iniciando Python..."
    Append-Log "[Volt] Iniciando servidor..."

    $oldPath = $env:PATH
    $oldEnc = $env:PYTHONIOENCODING
    $env:PATH = "$ServerDir;$oldPath"
    $env:PYTHONIOENCODING = "utf-8"
    try {
        $script:ServerProc = Start-Process -FilePath $PythonExe -ArgumentList "-u app.py" -WorkingDirectory $ServerDir -WindowStyle Hidden -RedirectStandardOutput $script:OutLogFile -RedirectStandardError $script:ErrLogFile -PassThru
    } finally {
        $env:PATH = $oldPath
        $env:PYTHONIOENCODING = $oldEnc
    }
}

function Stop-XiaozhiServer {
    if ($script:ServerProc -and -not $script:ServerProc.HasExited) {
        Append-Log "[Launcher] Deteniendo servidor..."
        try {
            taskkill /PID $script:ServerProc.Id /T /F | Out-Null
        } catch {
            try { $script:ServerProc.Kill() } catch {}
        }
    }
    $script:ServerProc = $null
    $script:ServerReady = $false
    $script:StartupPct = 0
    Set-UIState "stopped" 0 ""
}

# Timer para vaciar logs, actualizar barra de progreso y vigilar el servidor
$Timer = New-Object System.Windows.Threading.DispatcherTimer
$Timer.Interval = [TimeSpan]::FromMilliseconds(200)
$Timer.Add_Tick({
    try {
        $script:TickCount++
        $newLines = @()
        $newLines += Read-NewLogLines $script:OutLogFile ([ref]$script:OutPos)
        $newLines += Read-NewLogLines $script:ErrLogFile ([ref]$script:ErrPos)

        if ($newLines.Count -gt 0) {
            $sb = New-Object System.Text.StringBuilder
            foreach ($line in $newLines) {
                if ($line.Trim() -ne "") {
                    [void]$sb.AppendLine($line)
                    if ($script:ServerProc -and -not $script:ServerReady) {
                        if ($line -match "VOSK|Silero|Piper|模型") {
                            if ($script:StartupPct -lt 45) { $script:StartupPct = 45 }
                        } elseif ($line -match "OTA|8003|8000|websocket") {
                            if ($script:StartupPct -lt 80) { $script:StartupPct = 80 }
                        }
                    }
                }
            }
            if ($sb.Length -gt 0) {
                $TxtLogs.AppendText($sb.ToString())
                if ($TxtLogs.Text.Length -gt 18000) {
                    $TxtLogs.Text = $TxtLogs.Text.Substring($TxtLogs.Text.Length - 12000)
                }
                $TxtLogs.ScrollToEnd()
            }
        }

        if ($script:ServerProc) {
            if ($script:ServerProc.HasExited) {
                Append-Log "[Launcher] El servidor se cerró (código $($script:ServerProc.ExitCode))."
                $script:ServerProc = $null
                $script:ServerReady = $false
                $script:StartupPct = 0
                Set-UIState "stopped" 0 ""
            } elseif (-not $script:ServerReady) {
                if (($script:TickCount % 3) -eq 0 -and (Test-PortReady 8003)) {
                    $script:ServerReady = $true
                    $script:StartupPct = 100
                    Set-UIState "ready" 100 ""
                    Append-Log "[Launcher] ¡Servidor listo! Dashboard en http://localhost:8003/dashboard"
                } else {
                    if ($script:StartupPct -lt 92) { $script:StartupPct = [Math]::Min(92, $script:StartupPct + 2) }
                    $phase = if ($script:StartupPct -lt 45) { "Cargando módulos..." } elseif ($script:StartupPct -lt 80) { "Cargando modelos de voz..." } else { "Levantando servidores..." }
                    Set-UIState "starting" $script:StartupPct $phase
                }
            }
        }
    } catch {}
})
$Timer.Start()

# Eventos UI
$TitleBar.Add_MouseLeftButtonDown({ $Window.DragMove() })
$BtnMin.Add_Click({ $Window.WindowState = "Minimized" })
$BtnClose.Add_Click({
    Stop-XiaozhiServer
    $Timer.Stop()
    $Window.Close()
})

$BtnWidgetMode.Add_Click({
    $script:IsWidget = -not $script:IsWidget
    if ($script:IsWidget) {
        $ConfigCard.Visibility = "Collapsed"
        $LogHeader.Visibility = "Collapsed"
        $LogCard.Visibility = "Collapsed"
        $Window.Height = 160
        $Window.Width = 420
        $Window.Topmost = $true
        $BtnWidgetMode.Content = "◰ Expandir"
    } else {
        $ConfigCard.Visibility = "Visible"
        $LogHeader.Visibility = "Visible"
        $LogCard.Visibility = "Visible"
        $Window.Height = 620
        $Window.Width = 520
        $Window.Topmost = $false
        $BtnWidgetMode.Content = "◱ Widget"
    }
})

$BtnToggleServer.Add_Click({
    if ($script:ServerProc -and -not $script:ServerProc.HasExited) {
        Stop-XiaozhiServer
    } else {
        Start-XiaozhiServer
    }
})

$BtnOpenDashboard.Add_Click({
    Start-Process "http://localhost:8003/dashboard"
})

$BtnDetectIP.Add_Click({
    $TxtIP.Text = Get-LocalIP
    $LblConfigHint.Text = "IP detectada: $($TxtIP.Text). Presiona Guardar para aplicar."
})

$BtnSaveConfig.Add_Click({
    if (Save-ConfigValues $TxtIP.Text.Trim() $TxtApiKey.Text.Trim()) {
        $LblConfigHint.Text = "Configuración guardada en data\.config.yaml"
        $LblConfigHint.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#00FF9D")
    } else {
        $LblConfigHint.Text = "No se encontró data\.config.yaml"
        $LblConfigHint.Foreground = [Windows.Media.BrushConverter]::new().ConvertFromString("#FF4D6D")
    }
})

$BtnClearLog.Add_Click({ $TxtLogs.Clear() })

$Window.Add_Closing({ Stop-XiaozhiServer })

[void]$Window.ShowDialog()
