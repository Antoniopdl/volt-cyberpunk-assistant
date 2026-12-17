"""Plugins for persistent to-do tasks management."""
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions import assistant_db

add_task_desc = {
    "type": "function",
    "function": {
        "name": "add_task",
        "description": "Agrega una nueva tarea o pendiente a la lista del usuario.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Descripción de la tarea"},
                "priority": {
                    "type": "string",
                    "enum": ["alta", "media", "baja"],
                    "description": "Prioridad de la tarea",
                },
            },
            "required": ["title"],
        },
    },
}


@register_function("add_task", add_task_desc, ToolType.WAIT)
def add_task(title: str, priority: str = "media"):
    tid = assistant_db.add_task(title, priority)
    return ActionResponse(Action.REQLLM, f"Tarea #{tid} agregada: '{title}' (prioridad {priority}).", None)


list_tasks_desc = {
    "type": "function",
    "function": {
        "name": "list_tasks",
        "description": "Lista las tareas pendientes del usuario.",
        "parameters": {
            "type": "object",
            "properties": {
                "include_completed": {"type": "boolean", "description": "Si incluir tareas ya completadas"},
            },
            "required": [],
        },
    },
}


@register_function("list_tasks", list_tasks_desc, ToolType.WAIT)
def list_tasks(include_completed: bool = False):
    tasks = assistant_db.list_tasks(include_completed=include_completed)
    if not tasks:
        return ActionResponse(Action.REQLLM, "No tienes tareas pendientes.", None)
    lines = [
        f"#{t['id']} [{'✓' if t['completed'] else ' '}] ({t['priority']}) {t['title']}"
        for t in tasks
    ]
    return ActionResponse(Action.REQLLM, "Lista de tareas:\n" + "\n".join(lines), None)


update_task_desc = {
    "type": "function",
    "function": {
        "name": "update_task",
        "description": "Marca como completada o elimina una tarea por su ID o nombre.",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "ID de la tarea"},
                "title_match": {"type": "string", "description": "Texto parcial del título de la tarea"},
                "action": {
                    "type": "string",
                    "enum": ["complete", "delete"],
                    "description": "complete para marcar terminada, delete para borrar",
                },
            },
            "required": ["action"],
        },
    },
}


@register_function("update_task", update_task_desc, ToolType.WAIT)
def update_task(action: str = "complete", task_id: int = None, title_match: str = None):
    count = assistant_db.update_task(task_id=task_id, title_match=title_match, action=action)
    if count > 0:
        verbo = "eliminaron" if action == "delete" else "completaron"
        return ActionResponse(Action.REQLLM, f"Se {verbo} {count} tarea(s).", None)
    return ActionResponse(Action.REQLLM, "No se encontró ninguna tarea coincidente.", None)
