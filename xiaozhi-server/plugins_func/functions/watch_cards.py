"""Render Apple Watch-style 240x240 PNG cards and push them to the ESP32-S3 via MCP preview_image."""
import asyncio
import json
import math
import os
import uuid
from datetime import datetime
from typing import Any, Dict

import psutil
from PIL import Image, ImageDraw, ImageFont

from config.logger import setup_logging
from core import assistant_runtime
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from plugins_func.functions import assistant_db
from plugins_func.functions.daily_info import fetch_exchange_rates
from plugins_func.functions.show_weather_card import fetch_weather, render_weather_card_png
from plugins_func.functions.show_web_image import IMAGES_DIR, _get_local_ip
from plugins_func.register import Action, ActionResponse, ToolType, register_function

TAG = __name__
logger = setup_logging()


def _load_font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\seguisb.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\consolab.ttf" if bold else r"C:\Windows\Fonts\consola.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_watch_card_png(wc: Dict[str, Any], out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    kind = wc.get("kind", "clock")
    if kind == "weather":
        return render_weather_card_png(
            {
                "city": wc.get("city", "Ciudad"),
                "temp": wc.get("temp", "--"),
                "desc": wc.get("desc", ""),
                "humidity": wc.get("humidity", "--"),
                "wind": wc.get("wind", "--"),
                "icon": wc.get("icon", "sun"),
            },
            out_path,
        )

    img = Image.new("RGB", (240, 240), (3, 8, 16))
    d = ImageDraw.Draw(img)
    f_title = _load_font(15, bold=True)
    f_big = _load_font(44, bold=True)
    f_med = _load_font(20, bold=True)
    f_sm = _load_font(14, bold=False)

    cyan = (0, 240, 255)
    amber = (255, 176, 0)
    green = (0, 255, 150)
    white = (235, 250, 255)
    muted = (125, 165, 190)

    # Outer Watch frame
    d.rounded_rectangle([6, 6, 234, 234], radius=28, outline=cyan, width=2, fill=(5, 13, 24))

    if kind == "clock":
        now = datetime.now()
        d.text((120, 26), "RELOJ VOLT", fill=amber, font=f_title, anchor="mm")
        d.arc([42, 46, 198, 202], start=0, end=360, fill=(14, 42, 62), width=7)
        end_deg = int((now.second / 60.0) * 360) - 90
        d.arc([42, 46, 198, 202], start=-90, end=end_deg, fill=cyan, width=7)
        d.text((120, 115), now.strftime("%H:%M"), fill=white, font=f_big, anchor="mm")
        d.text((120, 152), now.strftime(":%S"), fill=green, font=f_med, anchor="mm")
        d.text((120, 214), now.strftime("%d / %m / %Y"), fill=cyan, font=f_sm, anchor="mm")

    elif kind == "pc_stats":
        cpu = max(0, min(100, int(wc.get("cpu", 25))))
        ram = max(0, min(100, int(wc.get("ram", 50))))
        bat = max(0, min(100, int(wc.get("bat", 100))))
        d.text((120, 24), "ACTIVIDAD PC", fill=amber, font=f_title, anchor="mm")
        # 3 Apple Watch Activity Rings
        rings = [
            (46, 40, 194, 188, cpu, cyan, (12, 42, 58)),
            (62, 56, 178, 172, ram, amber, (48, 34, 10)),
            (78, 72, 162, 156, bat, green, (10, 44, 28)),
        ]
        for x1, y1, x2, y2, pct, col, bg_col in rings:
            d.arc([x1, y1, x2, y2], start=0, end=360, fill=bg_col, width=10)
            if pct > 0:
                d.arc([x1, y1, x2, y2], start=-90, end=-90 + int(3.6 * pct), fill=col, width=10)
        d.text((120, 208), f"CPU {cpu}%  RAM {ram}%  BAT {wc.get('bat_label', 'AC')}", fill=white, font=f_sm, anchor="mm")

    elif kind == "rates":
        d.text((120, 26), "MERCADOS", fill=amber, font=f_title, anchor="mm")
        rows = [
            ("USD / MXN", f"${wc.get('usd', '--')}", green),
            ("EUR / MXN", f"${wc.get('eur', '--')}", green),
            ("BTC / USD", f"${wc.get('btc', '--')}", amber),
        ]
        y = 66
        for lbl, val, col in rows:
            d.rounded_rectangle([22, y - 16, 218, y + 22], radius=10, fill=(10, 24, 38), outline=(0, 180, 210))
            d.text((34, y + 3), lbl, fill=muted, font=f_sm, anchor="lm")
            d.text((206, y + 3), val, fill=col, font=f_med, anchor="rm")
            y += 52

    elif kind == "timer":
        mins = wc.get("minutes", 5)
        lbl = str(wc.get("label", "TIMER"))[:16].upper()
        d.text((120, 30), lbl, fill=amber, font=f_title, anchor="mm")
        d.arc([44, 48, 196, 200], start=0, end=360, fill=green, width=8)
        d.text((120, 120), f"{mins}:00", fill=white, font=f_big, anchor="mm")
        d.text((120, 214), "TEMPORIZADOR ACTIVO", fill=green, font=f_sm, anchor="mm")

    elif kind == "calc":
        d.text((120, 32), "CALCULADORA", fill=amber, font=f_title, anchor="mm")
        d.text((120, 82), str(wc.get("expr", ""))[:22], fill=cyan, font=f_sm, anchor="mm")
        d.text((120, 136), str(wc.get("result", ""))[:12], fill=white, font=f_big, anchor="mm")

    elif kind == "tasks":
        d.text((120, 26), "MIS TAREAS", fill=amber, font=f_title, anchor="mm")
        items = (wc.get("items") or [])[:4]
        if not items:
            d.text((120, 120), "Sin pendientes", fill=green, font=f_med, anchor="mm")
        else:
            y = 62
            for t in items:
                d.rounded_rectangle([20, y - 14, 220, y + 18], radius=8, fill=(10, 24, 38), outline=(0, 150, 190))
                d.text((30, y + 2), f"[ ] {str(t)[:22]}", fill=white, font=f_sm, anchor="lm")
                y += 40

    elif kind == "music":
        d.text((120, 30), "REPRODUCIENDO", fill=amber, font=f_title, anchor="mm")
        d.text((120, 108), str(wc.get("track", "Música"))[:18], fill=white, font=f_med, anchor="mm")
        d.text((120, 148), str(wc.get("service", ""))[:20], fill=cyan, font=f_sm, anchor="mm")
        for idx, h in enumerate([22, 38, 28, 44, 30, 20]):
            x = 64 + idx * 20
            d.rounded_rectangle([x, 196 - h, x + 10, 196], radius=4, fill=green)

    else:
        d.text((120, 30), str(wc.get("name", "VOLT"))[:18], fill=amber, font=f_title, anchor="mm")
        d.text((120, 122), str(wc.get("coords", ""))[:22], fill=cyan, font=f_med, anchor="mm")

    img.save(out_path, format="PNG", optimize=True)
    return out_path


async def push_watch_card_to_esp32(conn: Any, port: int, wc: Dict[str, Any]) -> str:
    fname = f"watch_{uuid.uuid4().hex[:8]}.png"
    out_path = os.path.join(IMAGES_DIR, fname)
    await asyncio.to_thread(render_watch_card_png, wc, out_path)
    preview_rel = f"/xiaozhi/images/{fname}"
    assistant_runtime.set_virtual_preview(preview_rel)
    if conn is not None and getattr(conn, "mcp_client", None):
        url = f"http://{_get_local_ip()}:{port}{preview_rel}"
        try:
            await call_mcp_tool(conn, conn.mcp_client, "self.screen.preview_image", json.dumps({"url": url}))
        except Exception as e:
            logger.bind(tag=TAG).warning(f"No se pudo enviar watch_card al ESP32: {e}")
    return preview_rel


show_clock_card_desc = {
    "type": "function",
    "function": {
        "name": "show_clock_card",
        "description": "Muestra el reloj estilo Apple Watch en la pantalla del robot y dice la hora actual.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("show_clock_card", show_clock_card_desc, ToolType.SYSTEM_CTL)
async def show_clock_card(conn: "ConnectionHandler"):
    now = datetime.now()
    port = int(conn.config.get("server", {}).get("http_port", 8003))
    await push_watch_card_to_esp32(conn, port, {"kind": "clock"})
    return ActionResponse(Action.REQLLM, f"Son las {now.strftime('%H:%M')} del {now.strftime('%d/%m/%Y')}.", None)


show_pc_stats_card_desc = {
    "type": "function",
    "function": {
        "name": "show_pc_stats_card",
        "description": "Muestra los anillos de actividad de la PC (CPU, RAM, batería) en la pantalla del robot.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


@register_function("show_pc_stats_card", show_pc_stats_card_desc, ToolType.SYSTEM_CTL)
async def show_pc_stats_card(conn: "ConnectionHandler"):
    cpu = int(round(psutil.cpu_percent(interval=0.1)))
    ram = int(round(psutil.virtual_memory().percent))
    bat = psutil.sensors_battery()
    bat_pct = int(bat.percent) if bat else 100
    bat_lbl = f"{bat_pct}%" if bat else "AC"
    port = int(conn.config.get("server", {}).get("http_port", 8003))
    await push_watch_card_to_esp32(
        conn, port, {"kind": "pc_stats", "cpu": cpu, "ram": ram, "bat": bat_pct, "bat_label": bat_lbl}
    )
    return ActionResponse(Action.REQLLM, f"CPU al {cpu}%, RAM al {ram}%, batería {bat_lbl}.", None)
