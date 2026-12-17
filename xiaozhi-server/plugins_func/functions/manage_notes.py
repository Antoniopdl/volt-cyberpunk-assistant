"""Plugins for persistent quick notes management."""
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions import assistant_db

add_note_desc = {
    "type": "function",
    "function": {
        "name": "add_note",
        "description": "Guarda una nota rápida o apunte del usuario.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Título corto de la nota"},
                "content": {"type": "string", "description": "Contenido de la nota"},
            },
            "required": ["content"],
        },
    },
}


@register_function("add_note", add_note_desc, ToolType.WAIT)
def add_note(content: str, title: str = "Nota rápida"):
    nid = assistant_db.add_note(title, content)
    return ActionResponse(Action.REQLLM, f"Nota #{nid} guardada: '{title}'.", None)


list_notes_desc = {
    "type": "function",
    "function": {
        "name": "list_notes",
        "description": "Lista las notas rápidas guardadas del usuario.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("list_notes", list_notes_desc, ToolType.WAIT)
def list_notes():
    notes = assistant_db.list_notes()
    if not notes:
        return ActionResponse(Action.REQLLM, "No tienes notas guardadas.", None)
    lines = [f"#{n['id']} {n['title']}: {n['content']}" for n in notes[:8]]
    return ActionResponse(Action.REQLLM, "Notas:\n" + "\n".join(lines), None)


delete_note_desc = {
    "type": "function",
    "function": {
        "name": "delete_note",
        "description": "Elimina una nota rápida por su ID.",
        "parameters": {
            "type": "object",
            "properties": {"note_id": {"type": "integer", "description": "ID numérico de la nota"}},
            "required": ["note_id"],
        },
    },
}


@register_function("delete_note", delete_note_desc, ToolType.WAIT)
def delete_note(note_id: int):
    cnt = assistant_db.delete_note(note_id)
    if cnt > 0:
        return ActionResponse(Action.REQLLM, f"Nota #{note_id} eliminada.", None)
    return ActionResponse(Action.REQLLM, f"No encontré la nota #{note_id}.", None)
