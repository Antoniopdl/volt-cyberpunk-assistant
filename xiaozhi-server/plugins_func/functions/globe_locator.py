"""Country & city locator + 3D Cyberpunk Earth Globe 240x240 PNG renderer for ESP32-S3 hardware."""
import io
import json
import math
import os
import uuid
from typing import Dict, Any, TYPE_CHECKING

import httpx
from PIL import Image, ImageDraw, ImageFont

from core import assistant_runtime
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from plugins_func.functions.show_web_image import IMAGES_DIR, _get_local_ip
from plugins_func.register import register_function, ToolType, ActionResponse, Action

if TYPE_CHECKING:
    from core.connection import ConnectionHandler


async def locate_country_or_place(query: str) -> Dict[str, Any]:
    q = query.strip()
    lat, lng = 19.4326, -99.1332
    name = q
    capital = ""
    flag_url = ""
    flag_emoji = "📍"
    population = ""

    async with httpx.AsyncClient(timeout=4.0) as client:
        for endpoint in (
            f"https://restcountries.com/v3.1/translation/{q}",
            f"https://restcountries.com/v3.1/name/{q}",
        ):
            try:
                r = await client.get(endpoint)
                if r.status_code == 200 and isinstance(r.json(), list) and r.json():
                    c = r.json()[0]
                    latlng = c.get("latlng") or [lat, lng]
                    lat, lng = float(latlng[0]), float(latlng[1])
                    name = (c.get("translations", {}).get("spa", {}).get("common") or c.get("name", {}).get("common") or q)
                    capital = (c.get("capital") or [""])[0]
                    flag_url = c.get("flags", {}).get("png", "")
                    flag_emoji = c.get("flag", "📍")
                    pop = c.get("population")
                    if pop:
                        population = f"{int(pop):,}"
                    break
            except Exception:
                continue

        if not flag_url:
            try:
                g = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": q, "count": 1, "language": "es", "format": "json"},
                )
                res = g.json().get("results") or []
                if res:
                    lat = float(res[0]["latitude"])
                    lng = float(res[0]["longitude"])
                    name = res[0].get("name", q)
                    cc = res[0].get("country_code", "").lower()
                    if cc:
                        flag_url = f"https://flagcdn.com/w160/{cc}.png"
            except Exception:
                pass

    return {
        "name": name,
        "lat": lat,
        "lng": lng,
        "capital": capital,
        "flag_url": flag_url,
        "flag_emoji": flag_emoji,
        "population": population,
    }


def _project_ortho(lat_deg: float, lon_deg: float, c_lat: float, c_lon: float, cx: int, cy: int, r: int):
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)
    phi0 = math.radians(c_lat)
    lam0 = math.radians(c_lon)
    cos_c = math.sin(phi0) * math.sin(phi) + math.cos(phi0) * math.cos(phi) * math.cos(lam - lam0)
    if cos_c < 0:
        return None
    x = cx + r * math.cos(phi) * math.sin(lam - lam0)
    y = cy - r * (math.cos(phi0) * math.sin(phi) - math.sin(phi0) * math.cos(phi) * math.cos(lam - lam0))
    return (int(x), int(y))


def render_globe_card_png(info: Dict[str, Any], out_path: str, lon_offset: float = 0.0, flag_bytes: bytes = None) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img = Image.new("RGB", (240, 240), (2, 6, 12))
    draw = ImageDraw.Draw(img)

    cyan = (0, 240, 255)
    grid_col = (0, 85, 115)
    amber = (255, 176, 0)
    white = (225, 248, 255)

    cx, cy, r = 120, 108, 74
    c_lat = info["lat"]
    c_lon = info["lng"] + lon_offset

    # Atmosphere glow & dark globe body
    draw.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], outline=(0, 140, 180), width=2)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(5, 18, 30), outline=cyan, width=2)

    # Latitude lines
    for lat_line in range(-60, 61, 30):
        pts = []
        for lon_step in range(-180, 181, 10):
            p = _project_ortho(lat_line, lon_step, c_lat, c_lon, cx, cy, r)
            if p:
                pts.append(p)
            elif len(pts) > 1:
                draw.line(pts, fill=grid_col, width=1)
                pts = []
        if len(pts) > 1:
            draw.line(pts, fill=grid_col, width=1)

    # Longitude meridians
    for lon_line in range(-180, 180, 30):
        pts = []
        for lat_step in range(-85, 86, 8):
            p = _project_ortho(lat_step, lon_line, c_lat, c_lon, cx, cy, r)
            if p:
                pts.append(p)
            elif len(pts) > 1:
                draw.line(pts, fill=grid_col, width=1)
                pts = []
        if len(pts) > 1:
            draw.line(pts, fill=grid_col, width=1)

    # Target Pin on the 3D globe
    pin_pt = _project_ortho(info["lat"], info["lng"], c_lat, c_lon, cx, cy, r)
    if pin_pt:
        px, py = pin_pt
        draw.ellipse([px - 12, py - 12, px + 12, py + 12], outline=amber, width=2)
        draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=amber, outline=white, width=1)

    # Flag thumbnail in top-right corner
    if flag_bytes:
        try:
            fimg = Image.open(io.BytesIO(flag_bytes)).convert("RGB").resize((46, 30))
            img.paste(fimg, (182, 12))
            draw.rectangle([181, 11, 228, 42], outline=cyan, width=1)
        except Exception:
            pass

    try:
        font_md = ImageFont.truetype("arialbd.ttf", 18)
        font_sm = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        font_md = ImageFont.load_default()
        font_sm = font_md

    draw.text((12, 12), info["name"][:16].upper(), fill=cyan, font=font_md)
    cap_str = f"CAP: {info['capital']}" if info.get("capital") else "UBICACIÓN 3D"
    draw.text((12, 194), cap_str[:24], fill=amber, font=font_sm)
    draw.text((12, 212), f"LAT {info['lat']:.2f}  |  LON {info['lng']:.2f}", fill=white, font=font_sm)

    img.save(out_path, format="PNG", optimize=True)
    return out_path


locate_on_globe_desc = {
    "type": "function",
    "function": {
        "name": "locate_on_globe",
        "description": "Ubica cualquier país o ciudad en el globo terráqueo 3D, gira hasta su posición, pone un pin y muestra su bandera en pantalla.",
        "parameters": {
            "type": "object",
            "properties": {"place": {"type": "string", "description": "Nombre del país o ciudad (ej. Japón, Brasil, Francia, México)"}},
            "required": ["place"],
        },
    },
}


def render_globe_gif(info: Dict[str, Any], out_path: str, flag_bytes: bytes = None) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    frames = []
    offsets = [-90, -75, -60, -45, -32, -20, -10, -4, 0, 0, 0, 0, 0, 0, 0, 0]
    tmp_png = out_path + ".tmp.png"
    for idx, off in enumerate(offsets):
        render_globe_card_png(info, tmp_png, lon_offset=float(off), flag_bytes=flag_bytes)
        with Image.open(tmp_png) as im:
            frames.append(im.copy())
    if os.path.exists(tmp_png):
        os.remove(tmp_png)
    frames[0].save(out_path, save_all=True, append_images=frames[1:], duration=85, loop=0, optimize=True)
    return out_path


@register_function("locate_on_globe", locate_on_globe_desc, ToolType.SYSTEM_CTL)
async def locate_on_globe(conn: "ConnectionHandler", place: str):
    info = await locate_country_or_place(place)
    assistant_runtime.trigger_virtual_event("globe", info, f"{info['flag_emoji']} {info['name']}")

    flag_bytes = None
    if info.get("flag_url"):
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                fr = await client.get(info["flag_url"])
                if fr.status_code == 200:
                    flag_bytes = fr.content
        except Exception:
            pass

    if conn and getattr(conn, "mcp_client", None):
        port = int(conn.config.get("server", {}).get("http_port", 8003))
        local_ip = _get_local_ip()
        fname = f"globe_{uuid.uuid4().hex[:8]}.gif"
        render_globe_gif(info, os.path.join(IMAGES_DIR, fname), flag_bytes=flag_bytes)
        url = f"http://{local_ip}:{port}/xiaozhi/images/{fname}"
        try:
            await call_mcp_tool(conn, conn.mcp_client, "self.screen.preview_image", json.dumps({"url": url}))
        except Exception:
            pass

    cap_txt = f" Su capital es {info['capital']}." if info["capital"] else ""
    return ActionResponse(
        Action.REQLLM,
        f"Ubicado {info['name']} en el globo 3D (latitud {info['lat']:.2f}, longitud {info['lng']:.2f}).{cap_txt} Confírmalo brevemente.",
        None,
    )
