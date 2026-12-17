"""Plugins for alarms, timers, and reminders with proactive TTS alerts."""
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Optional

from config.logger import setup_logging
from core import assistant_runtime
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions import assistant_db

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

_ACTIVE_CONNS = {}
_SCHEDULER_STARTED = False
_SCHEDULER_LOCK = threading.Lock()


def _register_active_conn(conn: Optional["ConnectionHandler"]) -> None:
    if conn is not None:
        assistant_runtime.register_connection(conn)
    _ensure_scheduler()


def _speak_proactive(conn: "ConnectionHandler", text: str) -> None:
    try:
        if getattr(conn, "stop_event", None) and conn.stop_event.is_set():
            return
        if not getattr(conn, "tts", None):
            return
        from core.providers.tts.dto.dto import ContentType, TTSMessageDTO, SentenceType

        sid = str(uuid.uuid4().hex)
        conn.sentence_id = sid
        conn.tts.tts_text_queue.put(
            TTSMessageDTO(sentence_id=sid, sentence_type=SentenceType.FIRST, content_type=ContentType.TEXT, content_detail=text)
        )
        conn.tts.tts_text_queue.put(
            TTSMessageDTO(sentence_id=sid, sentence_type=SentenceType.LAST, content_type=ContentType.TEXT, content_detail="")
        )
    except Exception as exc:
        logger.bind(tag=TAG).error(f"Error enviando alerta proactiva: {exc}")


def _scheduler_loop() -> None:
    while True:
        try:
            due_items = assistant_db.pop_due_alarms_timers()
            for item in due_items:
                kind_es = {"alarm": "Alarma", "timer": "Temporizador", "reminder": "Recordatorio"}.get(item["kind"], "Aviso")
                msg = f"¡Atención! {kind_es}: {item['label']}."
                logger.bind(tag=TAG).info(f"Disparando {msg}")
                for dev_id, conn in assistant_runtime.get_active_connections().items():
                    _speak_proactive(conn, msg)
        except Exception as exc:
            logger.bind(tag=TAG).error(f"Scheduler error: {exc}")
        time.sleep(1.0)


def _ensure_scheduler() -> None:
    global _SCHEDULER_STARTED
    with _SCHEDULER_LOCK:
        if not _SCHEDULER_STARTED:
            t = threading.Thread(target=_scheduler_loop, daemon=True, name="AssistantAlarmScheduler")
            t.start()
            _SCHEDULER_STARTED = True


set_alarm_or_timer_desc = {
    "type": "function",
    "function": {
        "name": "set_alarm_or_timer",
        "description": (
            "Crea un temporizador (cuenta regresiva), una alarma o un recordatorio. "
            "Usa 'delay_seconds' para temporizadores relativos (ej. 5 minutos = 300 segundos) "
            "o 'target_datetime' en formato 'YYYY-MM-DD HH:MM' o 'HH:MM' para alarmas/recordatorios."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["timer", "alarm", "reminder"],
                    "description": "Tipo: timer (temporizador), alarm (alarma) o reminder (recordatorio)",
                },
                "label": {
                    "type": "string",
                    "description": "Texto o motivo del temporizador, alarma o recordatorio",
                },
                "delay_seconds": {
                    "type": "integer",
                    "description": "Segundos desde ahora (ideal para temporizadores, ej. 300 para 5 minutos)",
                },
                "target_datetime": {
                    "type": "string",
                    "description": "Hora o fecha objetivo en formato 'HH:MM' o 'YYYY-MM-DD HH:MM'",
                },
            },
            "required": ["kind", "label"],
        },
    },
}


@register_function("set_alarm_or_timer", set_alarm_or_timer_desc, ToolType.SYSTEM_CTL)
def set_alarm_or_timer(conn: "ConnectionHandler", kind: str, label: str, delay_seconds: int = None, target_datetime: str = None):
    _register_active_conn(conn)
    now = datetime.now()
    trigger_at = None

    if delay_seconds is not None and delay_seconds > 0:
        trigger_at = now + timedelta(seconds=int(delay_seconds))
    elif target_datetime:
        target_datetime = target_datetime.strip()
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                trigger_at = datetime.strptime(target_datetime, fmt)
                break
            except ValueError:
                pass
        if trigger_at is None:
            try:
                t_only = datetime.strptime(target_datetime, "%H:%M").time()
                trigger_at = datetime.combine(now.date(), t_only)
                if trigger_at <= now:
                    trigger_at += timedelta(days=1)
            except ValueError:
                return ActionResponse(Action.REQLLM, "Formato de fecha/hora inválido. Usa HH:MM o YYYY-MM-DD HH:MM.", None)
    else:
        return ActionResponse(Action.REQLLM, "Debes indicar delay_seconds o target_datetime.", None)

    item_id = assistant_db.add_alarm_timer(kind, label, trigger_at)
    hora_str = trigger_at.strftime("%H:%M:%S del %d/%m/%Y")
    return ActionResponse(
        Action.REQLLM,
        f"Listo, {kind} #{item_id} programado ('{label}') para las {hora_str}. Confirma al usuario brevemente.",
        None,
    )


list_alarms_timers_desc = {
    "type": "function",
    "function": {
        "name": "list_alarms_timers",
        "description": "Lista los temporizadores, alarmas y recordatorios pendientes.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("list_alarms_timers", list_alarms_timers_desc, ToolType.SYSTEM_CTL)
def list_alarms_timers(conn: "ConnectionHandler"):
    _register_active_conn(conn)
    items = assistant_db.list_pending_alarms_timers()
    if not items:
        return ActionResponse(Action.REQLLM, "No hay alarmas, temporizadores ni recordatorios pendientes.", None)
    lines = [f"#{i['id']} [{i['kind']}] {i['label']} -> {i['trigger_at']}" for i in items]
    return ActionResponse(Action.REQLLM, "Pendientes:\n" + "\n".join(lines), None)


cancel_alarm_timer_desc = {
    "type": "function",
    "function": {
        "name": "cancel_alarm_timer",
        "description": "Cancela un temporizador, alarma o recordatorio por su ID, nombre, o 'all' para cancelar todos.",
        "parameters": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "ID numérico a cancelar"},
                "label_query": {"type": "string", "description": "Texto del recordatorio/alarma o 'all' para cancelar todo"},
            },
            "required": [],
        },
    },
}


@register_function("cancel_alarm_timer", cancel_alarm_timer_desc, ToolType.SYSTEM_CTL)
def cancel_alarm_timer(conn: "ConnectionHandler", item_id: int = None, label_query: str = None):
    _register_active_conn(conn)
    deleted = assistant_db.cancel_alarm_timer(item_id=item_id, label_query=label_query)
    if deleted > 0:
        return ActionResponse(Action.REQLLM, f"Se cancelaron {deleted} elemento(s).", None)
    return ActionResponse(Action.REQLLM, "No se encontró ningún temporizador o alarma pendiente con ese criterio.", None)
