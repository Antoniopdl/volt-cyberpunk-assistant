"""Native Windows Desktop App & Floating Widget for VOLT."""
import os
import sys
import time
import socket
import shutil
import threading
import subprocess

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(ROOT_DIR, "xiaozhi-server")
LOGS_DIR = os.path.join(SERVER_DIR, "logs")
os.makedirs(LOGS_DIR, exist_ok=True)

PORTABLE_PY = os.path.join(ROOT_DIR, "python", "python.exe")
VENV_PY = os.path.join(SERVER_DIR, ".venv", "Scripts", "python.exe")
PYTHON_EXE = PORTABLE_PY if os.path.exists(PORTABLE_PY) else (VENV_PY if os.path.exists(VENV_PY) else sys.executable)

SPLASH_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><style>
body{margin:0;background:radial-gradient(circle at 50% 35%,#0a1e30,#03070d);color:#e2f8ff;font-family:'Segoe UI',sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;height:100vh;overflow:hidden;user-select:none}
.ring{width:92px;height:92px;border-radius:50%;border:3px solid #0b2436;border-top-color:#00f0ff;border-right-color:#00ff96;animation:spin 1s linear infinite;box-shadow:0 0 28px #00f0ff33;margin-bottom:22px}
@keyframes spin{to{transform:rotate(360deg)}}
h1{margin:0;font-size:22px;letter-spacing:4px;color:#00f0ff;text-shadow:0 0 14px #00f0ff66}
p{margin:8px 0 18px;font-size:13px;color:#7ca4bd}
.bar{width:280px;height:7px;background:#0a1826;border-radius:99px;overflow:hidden;border:1px solid #00f0ff33}
.fill{height:100%;width:15%;background:linear-gradient(90deg,#00f0ff,#00ff96);transition:width 0.35s ease}
</style></head><body>
<div class="ring"></div>
<h1>VOLT // DROID</h1>
<p id="status">Iniciando núcleo y modelos de voz...</p>
<div class="bar"><div class="fill" id="fill"></div></div>
<script>
window.setProgress = function(pct, msg){
  document.getElementById('fill').style.width = pct + '%';
  document.getElementById('status').textContent = msg;
};
</script>
</body></html>"""


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def _find_app_browser():
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge"),
        shutil.which("chrome"),
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return None


def _stop_proc(proc):
    if proc and proc.poll() is None:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            proc.terminate()


class VoltAppApi:
    def __init__(self, window_ref):
        self._win = window_ref
        self._normal_size = (1260, 820)

    def set_widget_mode(self, enabled: bool):
        w = self._win[0]
        if not w:
            return
        if enabled:
            w.on_top = True
            w.resize(325, 495)
        else:
            w.on_top = False
            w.resize(*self._normal_size)


def _run_edge_app_mode(server_proc):
    browser = _find_app_browser()
    profile_dir = os.path.join(os.environ.get("TEMP", SERVER_DIR), "volt_app_profile")
    os.makedirs(profile_dir, exist_ok=True)
    if not browser:
        import webbrowser
        for _ in range(90):
            if _port_open(8003):
                webbrowser.open("http://127.0.0.1:8003/dashboard")
                break
            time.sleep(0.5)
        if server_proc:
            server_proc.wait()
        return

    # Abrir ventana App inmediatamente con splash local mientras arranca el servidor
    splash_file = os.path.join(profile_dir, "splash.html")
    with open(splash_file, "w", encoding="utf-8") as f:
        f.write(
            SPLASH_HTML.replace(
                "</body>",
                "<script>setInterval(()=>{fetch('http://127.0.0.1:8003/dashboard',{mode:'no-cors',cache:'no-store'}).then(()=>{window.setProgress(100,'Sistemas en línea');location.href='http://127.0.0.1:8003/dashboard';}).catch(()=>{});},500);let p=20;setInterval(()=>{p=Math.min(92,p+4);window.setProgress(p,p<55?'Cargando modelos de voz...':'Levantando interfaz Volt...');},600);</script></body>",
            )
        )
    target = "http://127.0.0.1:8003/dashboard" if _port_open(8003) else f"file:///{splash_file.replace(os.sep, '/')}"
    app_proc = subprocess.Popen(
        [
            browser,
            f"--app={target}",
            "--window-size=1260,820",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--disable-features=TranslateUI",
        ]
    )
    app_proc.wait()
    _stop_proc(server_proc)


def _kill_port_8003():
    if not _port_open(8003):
        return
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-NetTCPConnection -LocalPort 8003 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(0.5)
    except Exception:
        pass


def _ensure_ollama():
    if _port_open(11434):
        return
    ollama_exe = shutil.which("ollama") or os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"
    )
    if ollama_exe and os.path.exists(ollama_exe):
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            subprocess.Popen([ollama_exe, "serve"], creationflags=flags)
        except Exception:
            pass


def main():
    server_proc = None
    out_f = None
    err_f = None

    _ensure_ollama()
    _kill_port_8003()
    if not _port_open(8003):
        env = os.environ.copy()
        env["PATH"] = SERVER_DIR + os.pathsep + env.get("PATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        out_f = open(os.path.join(LOGS_DIR, "server_out.log"), "w", encoding="utf-8")
        err_f = open(os.path.join(LOGS_DIR, "server_err.log"), "w", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        server_proc = subprocess.Popen(
            [PYTHON_EXE, "-u", "app.py"],
            cwd=SERVER_DIR,
            env=env,
            stdout=out_f,
            stderr=err_f,
            creationflags=flags,
        )

    try:
        import webview

        win_ref = [None]
        api = VoltAppApi(win_ref)
        window = webview.create_window(
            "VOLT // Command Center",
            html=SPLASH_HTML,
            width=1260,
            height=820,
            min_size=(310, 460),
            background_color="#03070d",
            js_api=api,
        )
        win_ref[0] = window

        def wait_and_load():
            pct = 20
            while True:
                if _port_open(8003):
                    try:
                        window.evaluate_js("window.setProgress(100, 'Sistemas en línea')")
                    except Exception:
                        pass
                    time.sleep(0.25)
                    window.load_url("http://127.0.0.1:8003/dashboard")
                    break
                if server_proc and server_proc.poll() is not None:
                    err_hint = "El servidor se cerró inesperadamente. Revisa xiaozhi-server/logs/server_err.log"
                    try:
                        with open(os.path.join(LOGS_DIR, "server_err.log"), "r", encoding="utf-8", errors="ignore") as ef:
                            lines = [ln.strip() for ln in ef.readlines() if ln.strip()]
                            if lines:
                                err_hint = f"Error: {lines[-1][:95]}"
                    except Exception:
                        pass
                    try:
                        import json
                        window.evaluate_js(f"window.setProgress(100, {json.dumps(err_hint)})")
                    except Exception:
                        pass
                    break
                pct = min(92, pct + 6)
                msg = "Cargando modelos de voz..." if pct < 60 else "Levantando interfaz Volt..."
                try:
                    window.evaluate_js(f"window.setProgress({pct}, '{msg}')")
                except Exception:
                    pass
                time.sleep(0.45)

        def on_closed():
            _stop_proc(server_proc)
            for f in (out_f, err_f):
                if f:
                    try:
                        f.close()
                    except Exception:
                        pass

        window.events.closed += on_closed
        threading.Thread(target=wait_and_load, daemon=True).start()
        webview.start(gui="edgechromium")
    except Exception:
        _run_edge_app_mode(server_proc)
        for f in (out_f, err_f):
            if f:
                try:
                    f.close()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
