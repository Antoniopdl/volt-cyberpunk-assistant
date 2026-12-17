"""PC control and Music launcher (Spotify, YouTube Music, Apple Music, media keys, apps)."""
import ctypes
import subprocess
import urllib.parse
import webbrowser
from plugins_func.register import register_function, ToolType, ActionResponse, Action

VK_MAP = {
    "volume_mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "next": 0xB0,
    "prev": 0xB1,
    "stop": 0xB2,
    "play_pause": 0xB3,
}


def press_media_key(action: str) -> bool:
    vk = VK_MAP.get(action)
    if not vk:
        return False
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return True


def open_music_service(service: str, query: str = "") -> str:
    q = urllib.parse.quote(query.strip()) if query else ""
    svc = (service or "spotify").lower()
    if "youtube" in svc:
        url = f"https://music.youtube.com/search?q={q}" if q else "https://music.youtube.com/"
    elif "apple" in svc:
        url = f"https://music.apple.com/search?term={q}" if q else "https://music.apple.com/"
    else:
        url = f"https://open.spotify.com/search/{q}" if q else "https://open.spotify.com/"
    webbrowser.open(url)
    return url


def open_pc_app(app_name: str) -> str:
    name = (app_name or "").lower().strip()
    apps = {
        "spotify": "https://open.spotify.com/",
        "youtube music": "https://music.youtube.com/",
        "apple music": "https://music.apple.com/",
        "calculadora": "calc.exe",
        "calc": "calc.exe",
        "bloc de notas": "notepad.exe",
        "notepad": "notepad.exe",
        "vs code": "code",
        "vscode": "code",
        "navegador": "https://www.google.com",
        "chrome": "chrome.exe",
    }
    target = apps.get(name)
    if target and target.startswith("http"):
        webbrowser.open(target)
        return f"Abriendo {name} en el navegador."
    if target:
        subprocess.Popen(target, shell=True)
        return f"Abriendo {name}."
    return f"No tengo registrada la aplicación '{app_name}'."


pc_media_control_desc = {
    "type": "function",
    "function": {
        "name": "pc_media_control",
        "description": "Controla la reproducción multimedia de Windows (pausa, reproducir, siguiente, anterior, silenciar).",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["play_pause", "next", "prev", "stop", "volume_mute", "volume_up", "volume_down"],
                }
            },
            "required": ["action"],
        },
    },
}


@register_function("pc_media_control", pc_media_control_desc, ToolType.WAIT)
def pc_media_control(action: str):
    ok = press_media_key(action)
    return ActionResponse(Action.REQLLM, f"Control multimedia '{action}' ejecutado." if ok else "Acción no soportada.", None)


play_on_music_service_desc = {
    "type": "function",
    "function": {
        "name": "play_on_music_service",
        "description": "Busca o reproduce música en Spotify, YouTube Music o Apple Music en la PC.",
        "parameters": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "enum": ["spotify", "youtube_music", "apple_music"]},
                "query": {"type": "string", "description": "Canción, artista o género (ej. Daft Punk, Lo-Fi)"},
            },
            "required": ["service"],
        },
    },
}


@register_function("play_on_music_service", play_on_music_service_desc, ToolType.WAIT)
def play_on_music_service(service: str = "spotify", query: str = ""):
    open_music_service(service, query)
    return ActionResponse(Action.REQLLM, f"Abriendo {query or 'música'} en {service}.", None)


pc_open_app_desc = {
    "type": "function",
    "function": {
        "name": "pc_open_app",
        "description": "Abre una aplicación en la PC (Spotify, YouTube Music, Apple Music, VS Code, Calculadora, Chrome, Bloc de notas).",
        "parameters": {
            "type": "object",
            "properties": {"app_name": {"type": "string"}},
            "required": ["app_name"],
        },
    },
}


@register_function("pc_open_app", pc_open_app_desc, ToolType.WAIT)
def pc_open_app(app_name: str):
    return ActionResponse(Action.REQLLM, open_pc_app(app_name), None)
