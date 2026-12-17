import io
import os
import sys
from datetime import datetime, timedelta
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plugins_func.functions import assistant_db
from plugins_func.functions.show_web_image import convert_bytes_to_240_png


def test_alarms_timers_lifecycle(tmp_path):
    db = str(tmp_path / "test_assistant.db")
    past = datetime.now() - timedelta(seconds=5)
    future = datetime.now() + timedelta(minutes=5)

    tid1 = assistant_db.add_alarm_timer("timer", "Café listo", past, db_path=db)
    tid2 = assistant_db.add_alarm_timer("reminder", "Llamar", future, db_path=db)
    assert tid1 != tid2

    pending = assistant_db.list_pending_alarms_timers(db_path=db)
    assert len(pending) == 2

    due = assistant_db.pop_due_alarms_timers(db_path=db)
    assert len(due) == 1
    assert due[0]["label"] == "Café listo"

    cancelled = assistant_db.cancel_alarm_timer(item_id=tid2, db_path=db)
    assert cancelled == 1
    assert assistant_db.list_pending_alarms_timers(db_path=db) == []


def test_tasks_lifecycle(tmp_path):
    db = str(tmp_path / "test_assistant.db")
    t1 = assistant_db.add_task("Revisar inventario", priority="alta", db_path=db)
    t2 = assistant_db.add_task("Enviar cotización", priority="media", db_path=db)

    tasks = assistant_db.list_tasks(db_path=db)
    assert len(tasks) == 2

    assert assistant_db.update_task(task_id=t1, action="complete", db_path=db) == 1
    pending = assistant_db.list_tasks(include_completed=False, db_path=db)
    assert len(pending) == 1
    assert pending[0]["id"] == t2

    assert assistant_db.update_task(title_match="cotización", action="delete", db_path=db) == 1
    assert assistant_db.list_tasks(include_completed=False, db_path=db) == []


def test_convert_bytes_to_240_png(tmp_path):
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), color=(0, 240, 255)).save(buf, format="JPEG")
    out_file = str(tmp_path / "out.png")

    convert_bytes_to_240_png(buf.getvalue(), out_file)
    assert os.path.isfile(out_file)
    with Image.open(out_file) as res:
        assert res.format == "PNG"
        assert res.size == (240, 240)
