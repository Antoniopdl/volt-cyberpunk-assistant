"""Droid-to-Droid messaging and Telegram notifications."""
import httpx
from typing import TYPE_CHECKING
from plugins_func.register import register_function, ToolType, ActionResponse, Action

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

send_droid_message_desc = {
    "type": "function",
    "function": {
        "name": "send_droid_message",
        "description": "Envía un mensaje hablado a otro robot Xiaozhi conectado en red o Tailscale.",
        "parameters": {
            "type": "object",
            "properties": {
                "peer_url": {"type": "string", "description": "URL base del otro servidor, ej. http://192.168.0.204:8003"},
                "message": {"type": "string", "description": "Mensaje a enviar"},
            },
            "required": ["message"],
        },
    },
}


@register_function("send_droid_message", send_droid_message_desc, ToolType.SYSTEM_CTL)
async def send_droid_message(conn: "ConnectionHandler", message: str, peer_url: str = ""):
    target = peer_url or conn.config.get("integrations", {}).get("peer_droid_url", "")
    if not target:
        return ActionResponse(Action.REQLLM, "No hay URL del otro droide configurada en el Dashboard.", None)
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(f"{target.rstrip('/')}/api/droid/receive", json={"message": message, "emotion": "happy"})
            if r.status_code == 200:
                return ActionResponse(Action.REQLLM, f"Mensaje enviado al otro droide: {message}", None)
            return ActionResponse(Action.REQLLM, f"El otro droide respondió código {r.status_code}.", None)
    except Exception as exc:
        return ActionResponse(Action.REQLLM, f"No pude contactar al otro droide: {exc}", None)


send_telegram_message_desc = {
    "type": "function",
    "function": {
        "name": "send_telegram_message",
        "description": "Envía un mensaje de Telegram usando el bot configurado.",
        "parameters": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "Texto a enviar por Telegram"}},
            "required": ["message"],
        },
    },
}


@register_function("send_telegram_message", send_telegram_message_desc, ToolType.SYSTEM_CTL)
async def send_telegram_message(conn: "ConnectionHandler", message: str):
    integ = conn.config.get("integrations", {})
    token = integ.get("telegram_bot_token", "")
    chat_id = integ.get("telegram_chat_id", "")
    if not token or not chat_id:
        return ActionResponse(Action.REQLLM, "Falta configurar el token o chat ID de Telegram en el Dashboard.", None)
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": message},
            )
            if r.status_code == 200:
                return ActionResponse(Action.REQLLM, "Mensaje enviado por Telegram.", None)
            return ActionResponse(Action.REQLLM, "Error al enviar mensaje por Telegram.", None)
    except Exception as exc:
        return ActionResponse(Action.REQLLM, f"Error de red con Telegram: {exc}", None)
