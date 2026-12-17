"""Fetch live weather from Open-Meteo, render a 240x240 Cyberpunk weather card PNG, and show on ESP32-S3."""
import json
import os
import uuid
from typing import TYPE_CHECKING, Dict, Any

import httpx
from PIL import Image, ImageDraw, ImageFont

from config.logger import setup_logging
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from plugins_func.functions.show_web_image import IMAGES_DIR, _get_local_ip
from plugins_func.register import register_function, ToolType, ActionResponse, Action

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

WMO_DESCRIPTIONS = {
    0: ("Despejado", "sun"),
    1: ("Mayormente despejado", "sun"),
    2: ("Parcialmente nublado", "partly"),
    3: ("Nublado", "cloud"),
    45: ("Niebla", "cloud"),
    48: ("Niebla helada", "cloud"),
    51: ("Llovizna ligera", "rain"),
    53: ("Llovizna", "rain"),
    55: ("Llovizna intensa", "rain"),
    61: ("Lluvia ligera", "rain"),
    63: ("Lluvia moderada", "rain"),
    65: ("Lluvia fuerte", "rain"),
    80: ("Chubascos", "rain"),
    95: ("Tormenta", "storm"),
    96: ("Tormenta fuerte", "storm"),
}


async def fetch_weather(city: str = "Ciudad de Mexico") -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        geo = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "es", "format": "json"},
        )
        geo_data = geo.json()
        results = geo_data.get("results") or []
        if not results:
            lat, lon, resolved_city = 19.4326, -99.1332, city
        else:
            r = results[0]
            lat, lon = r["latitude"], r["longitude"]
            resolved_city = r.get("name", city)

        w_resp = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
        )
        cur = w_resp.json().get("current", {})
        code = int(cur.get("weather_code", 0))
        desc, icon = WMO_DESCRIPTIONS.get(code, ("Variable", "partly"))
        return {
            "city": resolved_city,
            "temp": cur.get("temperature_2m", "--"),
            "humidity": cur.get("relative_humidity_2m", "--"),
            "wind": cur.get("wind_speed_10m", "--"),
            "code": code,
            "desc": desc,
            "icon": icon,
        }


def render_weather_card_png(weather: Dict[str, Any], out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img = Image.new("RGB", (240, 240), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    cyan = (0, 240, 255)
    amber = (255, 176, 0)
    blue = (40, 150, 255)
    white = (230, 250, 255)

    # HUD frame
    draw.rectangle([6, 6, 233, 233], outline=(0, 90, 120), width=2)
    for x, y, dx, dy in [(6, 6, 18, 18), (233, 6, -18, 18), (6, 233, 18, -18), (233, 233, -18, -18)]:
        draw.line([(x, y), (x + dx, y)], fill=cyan, width=3)
        draw.line([(x, y), (x, y + dy)], fill=cyan, width=3)

    icon = weather.get("icon", "sun")
    cx, cy = 120, 82
    if icon in ("sun", "partly"):
        draw.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=amber, outline=(255, 230, 120), width=2)
        for dx, dy in [(-38, 0), (38, 0), (0, -38), (0, 38), (-27, -27), (27, -27), (-27, 27), (27, 27)]:
            draw.line([(cx + int(dx * 0.75), cy + int(dy * 0.75)), (cx + dx, cy + dy)], fill=amber, width=3)
    if icon in ("partly", "cloud", "rain", "storm"):
        ox = 14 if icon == "partly" else 0
        oy = 14 if icon == "partly" else 0
        draw.ellipse([cx - 34 + ox, cy - 14 + oy, cx + 2 + ox, cy + 20 + oy], fill=(160, 200, 220))
        draw.ellipse([cx - 14 + ox, cy - 26 + oy, cx + 24 + ox, cy + 16 + oy], fill=(195, 225, 240))
        draw.rectangle([cx - 22 + ox, cy + 2 + oy, cx + 24 + ox, cy + 20 + oy], fill=(175, 210, 230))
    if icon in ("rain", "storm"):
        for rx in (cx - 20, cx, cx + 20):
            draw.line([(rx, cy + 26), (rx - 6, cy + 42)], fill=cyan, width=3)
    if icon == "storm":
        draw.polygon([(cx + 2, cy + 22), (cx - 8, cy + 40), (cx + 2, cy + 40), (cx - 4, cy + 56), (cx + 12, cy + 34), (cx + 2, cy + 34)], fill=amber)

    try:
        font_lg = ImageFont.truetype("arialbd.ttf", 34)
        font_md = ImageFont.truetype("arialbd.ttf", 18)
        font_sm = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font_lg = ImageFont.load_default()
        font_md = font_lg
        font_sm = font_lg

    draw.text((20, 18), weather["city"][:18].upper(), fill=cyan, font=font_md)
    draw.text((20, 138), f"{weather['temp']}°C", fill=white, font=font_lg)
    draw.text((20, 180), weather["desc"], fill=amber, font=font_md)
    draw.text((20, 205), f"HUM {weather['humidity']}%  |  VIENTO {weather['wind']} km/h", fill=blue, font=font_sm)

    img.save(out_path, format="PNG", optimize=True)
    return out_path


show_weather_card_desc = {
    "type": "function",
    "function": {
        "name": "show_weather_card",
        "description": "Consulta el clima actual en tiempo real y muestra una tarjeta visual animada/ilustrada en la pantalla 240x240 del robot.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "Nombre de la ciudad (ej. Guadalajara, Monterrey, Ciudad de Mexico)"},
            },
            "required": [],
        },
    },
}


@register_function("show_weather_card", show_weather_card_desc, ToolType.SYSTEM_CTL)
async def show_weather_card(conn: "ConnectionHandler", city: str = "Ciudad de Mexico"):
    weather = await fetch_weather(city)
    fname = f"weather_{uuid.uuid4().hex[:8]}.png"
    out_path = os.path.join(IMAGES_DIR, fname)
    render_weather_card_png(weather, out_path)

    if getattr(conn, "mcp_client", None):
        http_port = int(conn.config.get("server", {}).get("http_port", 8003))
        local_url = f"http://{_get_local_ip()}:{http_port}/xiaozhi/images/{fname}"
        try:
            await call_mcp_tool(conn, conn.mcp_client, "self.screen.preview_image", json.dumps({"url": local_url}))
        except Exception as exc:
            logger.bind(tag=TAG).warning(f"No se pudo mostrar tarjeta de clima en pantalla: {exc}")

    return ActionResponse(
        Action.REQLLM,
        f"Clima en {weather['city']}: {weather['temp']}°C, {weather['desc']}, humedad {weather['humidity']}%, viento {weather['wind']} km/h. Resúmelo brevemente.",
        None,
    )
