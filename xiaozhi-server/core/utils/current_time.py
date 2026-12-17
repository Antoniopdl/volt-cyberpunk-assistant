"""Utilidades de fecha y hora en español."""
from datetime import datetime

WEEKDAY_MAP = {
    "Monday": "Lunes",
    "Tuesday": "Martes",
    "Wednesday": "Miércoles",
    "Thursday": "Jueves",
    "Friday": "Viernes",
    "Saturday": "Sábado",
    "Sunday": "Domingo",
}


def get_current_time() -> str:
    return datetime.now().strftime("%H:%M")


def get_current_date() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def get_current_weekday() -> str:
    now = datetime.now()
    return WEEKDAY_MAP.get(now.strftime("%A"), now.strftime("%A"))


def get_current_lunar_date() -> str:
    return get_current_date()


def get_current_time_info() -> tuple:
    current_time = get_current_time()
    today_date = get_current_date()
    today_weekday = get_current_weekday()
    lunar_date = get_current_lunar_date()
    return current_time, today_date, today_weekday, lunar_date
