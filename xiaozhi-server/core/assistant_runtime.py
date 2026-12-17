"""Shared runtime registry for connected ESP32 devices, virtual simulator state, and idle animations."""
import asyncio
import json
import threading
import time
from typing import Dict, Optional, Any

_LOCK = threading.Lock()
_CONNS: Dict[str, Any] = {}
_LAST_ACTIVITY: Dict[str, float] = {}
_PENDING_CONTROLS: Dict[str, Any] = {}
_IDLE_THREAD_STARTED = False

VIRTUAL_SCREEN: Dict[str, Any] = {
    "emotion": "neutral",
    "preview_url": None,
    "preview_ts": 0.0,
    "brightness": 85,
    "volume": 65,
    "theme": "dark",
    "ui_event": None,
    "ui_event_ts": 0.0,
}

IDLE_EMOTIONS = [
    ("winking", "😉"),
    ("funny", "😜"),
    ("silly", "🤪"),
    ("relaxed", "😌"),
    ("sleepy", "😴"),
    ("neutral", "🤖"),
]


def _device_id(conn: Any) -> str:
    headers = getattr(conn, "headers", None)
    if isinstance(headers, dict) and headers.get("device-id"):
        return str(headers["device-id"])
    return str(id(conn))


def set_virtual_emotion(emotion: str) -> None:
    with _LOCK:
        VIRTUAL_SCREEN["emotion"] = emotion or "neutral"


def set_virtual_preview(url: Optional[str]) -> None:
    with _LOCK:
        VIRTUAL_SCREEN["preview_url"] = url
        VIRTUAL_SCREEN["preview_ts"] = time.time()


def set_virtual_setting(key: str, value: Any, label: str = "") -> None:
    with _LOCK:
        VIRTUAL_SCREEN[key] = value
        VIRTUAL_SCREEN["ui_event"] = {
            "kind": key,
            "value": value,
            "label": label or f"{key.upper()}: {value}",
        }
        VIRTUAL_SCREEN["ui_event_ts"] = time.time()


def trigger_virtual_event(kind: str, value: Any, label: str) -> None:
    with _LOCK:
        VIRTUAL_SCREEN["ui_event"] = {"kind": kind, "value": value, "label": label}
        VIRTUAL_SCREEN["ui_event_ts"] = time.time()


def get_virtual_screen() -> Dict[str, Any]:
    with _LOCK:
        return dict(VIRTUAL_SCREEN)


def set_pending_control(key: str, tool_name: str, args: Dict[str, Any]) -> None:
    with _LOCK:
        _PENDING_CONTROLS[key] = (tool_name, dict(args))


def get_pending_controls() -> Dict[str, Any]:
    with _LOCK:
        return dict(_PENDING_CONTROLS)


def register_connection(conn: Any) -> None:
    if conn is None:
        return
    dev_id = _device_id(conn)
    with _LOCK:
        _CONNS[dev_id] = conn
        _LAST_ACTIVITY[dev_id] = time.time()
    _ensure_idle_loop()


def touch_activity(conn: Any) -> None:
    if conn is None:
        return
    dev_id = _device_id(conn)
    with _LOCK:
        _CONNS[dev_id] = conn
        _LAST_ACTIVITY[dev_id] = time.time()


def unregister_connection(conn: Any) -> None:
    if conn is None:
        return
    dev_id = _device_id(conn)
    with _LOCK:
        _CONNS.pop(dev_id, None)
        _LAST_ACTIVITY.pop(dev_id, None)


def get_active_connections() -> Dict[str, Any]:
    with _LOCK:
        alive = {}
        dead = []
        for dev_id, conn in _CONNS.items():
            if getattr(conn, "stop_event", None) and conn.stop_event.is_set():
                dead.append(dev_id)
            else:
                alive[dev_id] = conn
        for d in dead:
            _CONNS.pop(d, None)
            _LAST_ACTIVITY.pop(d, None)
        return alive


def get_primary_connection() -> Optional[Any]:
    conns = get_active_connections()
    return next(iter(conns.values()), None)


async def send_emotion(conn: Any, emotion: str, emoji: str = "") -> None:
    set_virtual_emotion(emotion)
    if conn is None:
        return
    ws = getattr(conn, "websocket", None)
    if ws is None:
        return
    payload = json.dumps(
        {
            "type": "llm",
            "text": emoji,
            "emotion": emotion,
            "session_id": getattr(conn, "session_id", ""),
        }
    )
    await ws.send(payload)


def _idle_animator_loop() -> None:
    idx = 0
    while True:
        time.sleep(5.0)
        now = time.time()
        conns = get_active_connections()
        for dev_id, conn in conns.items():
            if getattr(conn, "client_is_speaking", False):
                continue
            last_t = _LAST_ACTIVITY.get(dev_id, now)
            if now - last_t < 15.0:
                continue
            loop = getattr(conn, "loop", None)
            if loop is None or loop.is_closed():
                continue
            emo, emoji = IDLE_EMOTIONS[idx % len(IDLE_EMOTIONS)]
            idx += 1
            try:
                asyncio.run_coroutine_threadsafe(send_emotion(conn, emo, emoji), loop)
                _LAST_ACTIVITY[dev_id] = now
            except Exception:
                pass


def _ensure_idle_loop() -> None:
    global _IDLE_THREAD_STARTED
    with _LOCK:
        if not _IDLE_THREAD_STARTED:
            t = threading.Thread(target=_idle_animator_loop, daemon=True, name="IdleFaceAnimator")
            t.start()
            _IDLE_THREAD_STARTED = True
