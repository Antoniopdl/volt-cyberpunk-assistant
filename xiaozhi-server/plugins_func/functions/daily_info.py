"""Daily briefing & live exchange rates (USD/MXN, EUR/MXN, BTC) with lightweight caching."""
import time
from datetime import datetime
from typing import Dict, Any

import httpx

from plugins_func.functions import assistant_db
from plugins_func.functions.show_weather_card import fetch_weather
from plugins_func.register import register_function, ToolType, ActionResponse, Action

_RATES_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}


async def fetch_exchange_rates() -> Dict[str, Any]:
    now = time.time()
    if _RATES_CACHE["data"] and now - _RATES_CACHE["ts"] < 300:
        return _RATES_CACHE["data"]

    usd_mxn = None
    eur_mxn = None
    btc_usd = None
    async with httpx.AsyncClient(timeout=3.5) as client:
        try:
            r1 = await client.get("https://open.er-api.com/v6/latest/USD")
            if r1.status_code == 200:
                rates = r1.json().get("rates", {})
                usd_mxn = round(float(rates.get("MXN", 0)), 2) or None
                eur = float(rates.get("EUR", 0))
                if usd_mxn and eur:
                    eur_mxn = round(usd_mxn / eur, 2)
        except Exception:
            pass
        try:
            r2 = await client.get("https://api.coinbase.com/v2/prices/BTC-USD/spot")
            if r2.status_code == 200:
                btc_usd = round(float(r2.json()["data"]["amount"]), 0)
        except Exception:
            pass

    res = {
        "usd_mxn": usd_mxn or "--",
        "eur_mxn": eur_mxn or "--",
        "btc_usd": int(btc_usd) if btc_usd else "--",
        "updated_at": datetime.now().strftime("%H:%M"),
    }
    _RATES_CACHE["ts"] = now
    _RATES_CACHE["data"] = res
    return res


get_exchange_rates_desc = {
    "type": "function",
    "function": {
        "name": "get_exchange_rates",
        "description": "Consulta el tipo de cambio actual (Dólar USD a MXN, Euro a MXN y Bitcoin BTC).",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("get_exchange_rates", get_exchange_rates_desc, ToolType.WAIT)
async def get_exchange_rates():
    r = await fetch_exchange_rates()
    return ActionResponse(
        Action.REQLLM,
        f"Tipo de cambio: Dólar a {r['usd_mxn']} pesos, Euro a {r['eur_mxn']} pesos, Bitcoin en {r['btc_usd']} dólares. Resúmelo en una frase.",
        None,
    )


get_daily_briefing_desc = {
    "type": "function",
    "function": {
        "name": "get_daily_briefing",
        "description": "Da un resumen ejecutivo del día con hora, clima, tareas pendientes y próximas alarmas.",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "Ciudad para el clima"}},
            "required": [],
        },
    },
}


@register_function("get_daily_briefing", get_daily_briefing_desc, ToolType.WAIT)
async def get_daily_briefing(city: str = "Ciudad de Mexico"):
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    w = await fetch_weather(city)
    tasks = assistant_db.list_tasks(include_completed=False)
    alarms = assistant_db.list_pending_alarms_timers()
    return ActionResponse(
        Action.REQLLM,
        (
            f"Briefing ({now_str}): Clima en {w['city']} {w['temp']}°C ({w['desc']}). "
            f"Tareas pendientes: {len(tasks)} ({', '.join(t['title'] for t in tasks[:3]) or 'ninguna'}). "
            f"Alarmas/timers activos: {len(alarms)}. Haz un resumen breve y motivador en español."
        ),
        None,
    )
