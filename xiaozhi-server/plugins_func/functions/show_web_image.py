"""Ultra-fast parallel web image search, 240x240 PNG conversion, and ESP32-S3 display via MCP."""
import asyncio
import io
import json
import os
import re
import socket
import uuid
from typing import TYPE_CHECKING, List, Optional

import httpx
from PIL import Image, ImageOps

from config.logger import setup_logging
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from plugins_func.register import register_function, ToolType, ActionResponse, Action

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

IMAGES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
    "images",
)


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def convert_bytes_to_240_png(raw_bytes: bytes, out_path: str) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    fitted = ImageOps.fit(img, (240, 240), method=Image.Resampling.LANCZOS)
    fitted.save(out_path, format="PNG", optimize=True)
    return out_path


async def _search_bing_images(client: httpx.AsyncClient, query: str) -> List[str]:
    try:
        resp = await client.get(
            "https://www.bing.com/images/search",
            params={"q": query, "form": "HDRSC2", "first": "1"},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        if resp.status_code != 200:
            return []
        # Prefer thumbnail URLs (tse*.mm.bing.net) first: tiny, instant, never 403!
        thumbs = re.findall(r'https://tse\d+\.mm\.bing\.net/th\?id=[^"&]+', resp.text)
        murls = re.findall(r'murl&quot;:&quot;(https?://[^&]+?)&quot;', resp.text)
        return (thumbs[:4] + murls[:4])[:6]
    except Exception:
        return []


async def _search_wikimedia_images(client: httpx.AsyncClient, query: str) -> List[str]:
    try:
        resp = await client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": "6",
                "gsrlimit": "4",
                "prop": "imageinfo",
                "iiprop": "url",
                "iiurlwidth": "320",
                "format": "json",
            },
            headers={"User-Agent": "XiaozhiAssistant/1.0"},
        )
        if resp.status_code != 200:
            return []
        pages = resp.json().get("query", {}).get("pages", {})
        urls = []
        for p in pages.values():
            info = (p.get("imageinfo") or [{}])[0]
            u = info.get("thumburl") or info.get("url")
            if u and not u.lower().endswith(".svg"):
                urls.append(u)
        return urls
    except Exception:
        return []


async def _download_first_valid(client: httpx.AsyncClient, urls: List[str]) -> Optional[str]:
    os.makedirs(IMAGES_DIR, exist_ok=True)

    async def _try_one(url: str) -> Optional[str]:
        try:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200 or len(resp.content) < 512:
                return None
            fname = f"{uuid.uuid4().hex[:12]}.png"
            out_path = os.path.join(IMAGES_DIR, fname)
            convert_bytes_to_240_png(resp.content, out_path)
            return fname
        except Exception:
            return None

    tasks = [asyncio.create_task(_try_one(u)) for u in urls[:5]]
    try:
        for coro in asyncio.as_completed(tasks):
            res = await coro
            if res:
                for t in tasks:
                    if not t.done():
                        t.cancel()
                return res
    except Exception:
        pass
    return None


async def fast_fetch_image(query: str) -> Optional[str]:
    async with httpx.AsyncClient(timeout=2.8, follow_redirects=True) as client:
        urls = await _search_bing_images(client, query)
        if not urls:
            urls = await _search_wikimedia_images(client, query)
        if not urls:
            return None
        return await _download_first_valid(client, urls)


show_web_image_desc = {
    "type": "function",
    "function": {
        "name": "show_web_image",
        "description": (
            "Busca una imagen en internet según la descripción del usuario y la muestra en la pantalla "
            "240x240 del robot ESP32-S3. Úsala cuando el usuario diga 'muéstrame una imagen/foto de...'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Término de búsqueda de la imagen, en español o inglés",
                },
            },
            "required": ["query"],
        },
    },
}


@register_function("show_web_image", show_web_image_desc, ToolType.SYSTEM_CTL)
async def show_web_image(conn: "ConnectionHandler", query: str):
    if not getattr(conn, "mcp_client", None):
        return ActionResponse(Action.REQLLM, "El dispositivo no tiene MCP conectado en este momento.", None)

    saved_name = await fast_fetch_image(query)
    if not saved_name:
        return ActionResponse(Action.REQLLM, f"No pude encontrar o descargar una imagen válida para '{query}'.", None)

    http_port = int(conn.config.get("server", {}).get("http_port", 8003))
    local_ip = _get_local_ip()
    local_url = f"http://{local_ip}:{http_port}/xiaozhi/images/{saved_name}"

    try:
        res = await call_mcp_tool(
            conn,
            conn.mcp_client,
            "self.screen.preview_image",
            json.dumps({"url": local_url}),
        )
        logger.bind(tag=TAG).info(f"preview_image ({local_url}) -> {res}")
        return ActionResponse(Action.REQLLM, f"Imagen de '{query}' mostrada en pantalla. Confirma brevemente.", None)
    except Exception as exc:
        logger.bind(tag=TAG).error(f"Error llamando self.screen.preview_image: {exc}")
        return ActionResponse(Action.REQLLM, f"No pude mostrar la imagen en la pantalla: {exc}", None)


open_image_search_browser_desc = {
    "type": "function",
    "function": {
        "name": "open_image_search_browser",
        "description": "Abre el navegador de la PC buscando imágenes sobre un tema.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Término de búsqueda de imágenes"},
            },
            "required": ["query"],
        },
    },
}


@register_function("open_image_search_browser", open_image_search_browser_desc, ToolType.SYSTEM_CTL)
async def open_image_search_browser(conn: "ConnectionHandler", query: str):
    import urllib.parse
    import webbrowser
    url = "https://www.google.com/search?tbm=isch&q=" + urllib.parse.quote(query)
    await asyncio.to_thread(webbrowser.open, url)
    return ActionResponse(Action.REQLLM, f"Abrí la búsqueda de imágenes de '{query}' en tu navegador.", None)
