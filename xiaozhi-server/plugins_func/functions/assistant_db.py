"""SQLite persistence layer for assistant alarms, timers, reminders, and tasks."""
import os
import sqlite3
import threading
from datetime import datetime
from typing import List, Dict, Optional

_DB_LOCK = threading.Lock()
_DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
    "assistant.db",
)


def _get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or _DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alarms_timers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    label TEXT NOT NULL,
                    trigger_at TEXT NOT NULL,
                    fired INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'media',
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()


def add_alarm_timer(kind: str, label: str, trigger_at: datetime, db_path: Optional[str] = None) -> int:
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    trig_iso = trigger_at.isoformat(timespec="seconds")
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO alarms_timers (kind, label, trigger_at, fired, created_at) VALUES (?, ?, ?, 0, ?)",
                (kind, label, trig_iso, now_iso),
            )
            conn.commit()
            return int(cur.lastrowid)


def list_pending_alarms_timers(db_path: Optional[str] = None) -> List[Dict]:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            rows = conn.execute(
                "SELECT id, kind, label, trigger_at FROM alarms_timers WHERE fired = 0 ORDER BY trigger_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]


def pop_due_alarms_timers(now: Optional[datetime] = None, db_path: Optional[str] = None) -> List[Dict]:
    init_db(db_path)
    now_iso = (now or datetime.now()).isoformat(timespec="seconds")
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            rows = conn.execute(
                "SELECT id, kind, label, trigger_at FROM alarms_timers WHERE fired = 0 AND trigger_at <= ?",
                (now_iso,),
            ).fetchall()
            due = [dict(r) for r in rows]
            if due:
                ids = [(d["id"],) for d in due]
                conn.executemany("UPDATE alarms_timers SET fired = 1 WHERE id = ?", ids)
                conn.commit()
            return due


def cancel_alarm_timer(item_id: Optional[int] = None, label_query: Optional[str] = None, db_path: Optional[str] = None) -> int:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            if item_id is not None:
                cur = conn.execute("DELETE FROM alarms_timers WHERE id = ? AND fired = 0", (item_id,))
            elif label_query == "all":
                cur = conn.execute("DELETE FROM alarms_timers WHERE fired = 0")
            elif label_query:
                cur = conn.execute(
                    "DELETE FROM alarms_timers WHERE fired = 0 AND LOWER(label) LIKE ?",
                    (f"%{label_query.lower()}%",),
                )
            else:
                return 0
            conn.commit()
            return cur.rowcount


def add_task(title: str, priority: str = "media", db_path: Optional[str] = None) -> int:
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO tasks (title, priority, completed, created_at) VALUES (?, ?, 0, ?)",
                (title.strip(), priority.lower(), now_iso),
            )
            conn.commit()
            return int(cur.lastrowid)


def list_tasks(include_completed: bool = False, db_path: Optional[str] = None) -> List[Dict]:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            if include_completed:
                rows = conn.execute("SELECT id, title, priority, completed, created_at FROM tasks ORDER BY completed ASC, id DESC").fetchall()
            else:
                rows = conn.execute("SELECT id, title, priority, completed, created_at FROM tasks WHERE completed = 0 ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]


def update_task(task_id: Optional[int] = None, title_match: Optional[str] = None, action: str = "complete", db_path: Optional[str] = None) -> int:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            if action == "delete":
                if task_id is not None:
                    cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
                elif title_match:
                    cur = conn.execute("DELETE FROM tasks WHERE LOWER(title) LIKE ?", (f"%{title_match.lower()}%",))
                else:
                    return 0
            else:
                if task_id is not None:
                    cur = conn.execute("UPDATE tasks SET completed = 1 WHERE id = ?", (task_id,))
                elif title_match:
                    cur = conn.execute("UPDATE tasks SET completed = 1 WHERE LOWER(title) LIKE ?", (f"%{title_match.lower()}%",))
                else:
                    return 0
            conn.commit()
            return cur.rowcount


def add_note(title: str, content: str, db_path: Optional[str] = None) -> int:
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
                (title.strip() or "Nota", content.strip(), now_iso),
            )
            conn.commit()
            return int(cur.lastrowid)


def list_notes(db_path: Optional[str] = None) -> List[Dict]:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM notes ORDER BY id DESC LIMIT 30"
            ).fetchall()
            return [dict(r) for r in rows]


def delete_note(note_id: int, db_path: Optional[str] = None) -> int:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            conn.commit()
            return cur.rowcount


def set_memory(key: str, value: str, db_path: Optional[str] = None) -> None:
    init_db(db_path)
    now_iso = datetime.now().isoformat(timespec="seconds")
    k = str(key).strip().lower()[:60]
    v = str(value).strip()[:300]
    if not k or not v:
        return
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            conn.execute(
                "INSERT INTO memories (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (k, v, now_iso),
            )
            conn.commit()


def list_memories(db_path: Optional[str] = None) -> List[Dict]:
    init_db(db_path)
    with _DB_LOCK:
        with _get_conn(db_path) as conn:
            rows = conn.execute(
                "SELECT key, value, updated_at FROM memories ORDER BY updated_at DESC LIMIT 30"
            ).fetchall()
            return [dict(r) for r in rows]
