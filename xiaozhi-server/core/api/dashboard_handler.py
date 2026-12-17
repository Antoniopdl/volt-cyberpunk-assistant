"""Cyberpunk Command Center Web Dashboard: 3D Globe, Music (Spotify/YT/Apple/Lo-Fi), Vision, Personalities & Droid-to-Droid."""
import asyncio
import io
import json
import os
import re
import time
import traceback
import uuid
from datetime import datetime, timedelta
from aiohttp import web
import edge_tts
import httpx
import openai
import psutil
from PIL import ImageGrab
from ruamel.yaml import YAML

from core import assistant_runtime
from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
from plugins_func.functions import assistant_db
from plugins_func.functions.daily_info import fetch_exchange_rates
from plugins_func.functions.globe_locator import locate_country_or_place
from plugins_func.functions.pc_control import open_music_service, open_pc_app, press_media_key
from plugins_func.functions.show_weather_card import fetch_weather, render_weather_card_png
from plugins_func.functions.show_web_image import IMAGES_DIR, _get_local_ip, fast_fetch_image
from plugins_func.functions.vision_screen import analyze_image_bytes
from plugins_func.functions.watch_cards import push_watch_card_to_esp32

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(BASE_DIR, "data", ".config.yaml")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
ERROR_LOG_PATH = os.path.join(LOGS_DIR, "volt_errors.log")
CHAT_LOG_PATH = os.path.join(LOGS_DIR, "volt_chat.log")

_LLM_CLIENTS = {}

def _log_error(context: str, exc: Exception):
    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(ERROR_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] [{context}] {exc}\n{traceback.format_exc()}\n")
    except Exception:
        pass

def _log_chat(source: str, user_text: str, model_name: str, reply_text: str):
    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(CHAT_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] [{source} | {model_name}] USER: {user_text}\n[{ts}] [{source} | {model_name}] VOLT: {reply_text}\n")
    except Exception:
        pass

PERSONALITIES = {
    "droide": "Eres Volt, un droide táctico cyberpunk de escritorio. Responde en español, en máximo 2 frases directas, con actitud ágil y amigable. Nunca uses markdown, asteriscos ni emojis.",
    "jarvis": "Eres Jarvis, un asistente ejecutivo de productividad ultra eficiente. Responde en español, con precisión y en máximo 2 frases. Nunca uses markdown, asteriscos ni emojis.",
    "english_tutor": "You are a friendly English tutor. Always reply in clear natural English (1-2 sentences) and gently correct any grammar mistake if the user wrote in English. Never use markdown or asterisks.",
    "sarcastic": "Eres un droide ingenioso y ligeramente sarcástico estilo K-2SO. Responde en español con humor sutil en máximo 2 frases. Nunca uses markdown, asteriscos ni emojis.",
}

def _clean_speech_text(text: str) -> str:
    if not text:
        return ""
    s = re.sub(r"<think>[\s\S]*?</think>", " ", str(text))
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.replace("°C", " grados").replace("°", " grados ")
    s = re.sub(r"[*_`#~>|\\/<>@^=+]+", " ", s)
    s = re.sub(r"[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ.,;:!?¿¡()%\-\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _get_llm_client(api_key: str, base_url: str) -> openai.OpenAI:
    key = (api_key, base_url)
    if key not in _LLM_CLIENTS:
        _LLM_CLIENTS[key] = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=15.0)
    return _LLM_CLIENTS[key]


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>VOLT // COMMAND CENTER</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700;800&family=Orbitron:wght@500;700;800&family=Space+Grotesk:wght@400;600;700&display=swap" rel="stylesheet">
<script src="https://unpkg.com/globe.gl"></script>
<style>
  :root {
    --bg: #03070d; --card: rgba(10, 20, 32, 0.86); --border: rgba(0, 240, 255, 0.22);
    --cyan: #00f0ff; --amber: #ffb000; --red: #ff2040; --green: #00ff96;
    --led-color: #38f6ff; --led-rgb: 56, 246, 255;
    --text: #e2f8ff; --muted: #6e92aa;
    --ui-font: 'Space Grotesk', 'Segoe UI', system-ui, sans-serif;
  }
  * { box-sizing: border-box; font-family: var(--ui-font); }
  body { margin: 0; background: radial-gradient(circle at 15% 10%, #071b2b 0%, #03070d 55%); color: var(--text); padding: 16px 20px; min-height: 100vh; }

  .topbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 16px; background: var(--card); backdrop-filter: blur(12px); border: 1px solid var(--border); border-radius: 14px; margin-bottom: 16px; box-shadow: 0 8px 30px rgba(0,0,0,0.45); }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand h1 { margin: 0; font-size: 1.25rem; color: var(--cyan); letter-spacing: 2px; text-shadow: 0 0 12px #00f0ff66; }
  .telemetry-pills { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .pill { padding: 5px 11px; border-radius: 999px; font-size: 0.78rem; font-weight: 700; border: 1px solid var(--border); background: #050d16; color: var(--text); display: flex; align-items: center; gap: 6px; }
  .online { color: var(--green); border-color: #00ff9666; background: #00ff9614; }
  .offline { color: var(--amber); border-color: #ffb00066; background: #ffb00014; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; box-shadow: 0 0 8px currentColor; }

  @keyframes cardIn { from { opacity: 0; transform: translateY(14px) scale(0.98); } to { opacity: 1; transform: translateY(0) scale(1); } }
  @keyframes itemIn { from { opacity: 0; transform: translateX(-10px); } to { opacity: 1; transform: translateX(0); } }
  @keyframes weatherIn { from { opacity: 0; transform: scale(0.88) translateY(8px); } to { opacity: 1; transform: scale(1) translateY(0); } }
  @keyframes weatherOut { from { opacity: 1; transform: scale(1); } to { opacity: 0; transform: scale(0.9) translateY(-8px); } }

  .grid { display: grid; grid-template-columns: 320px 1fr; gap: 16px; align-items: start; }
  @media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
  .tabs-bar { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; background: var(--card); padding: 8px; border-radius: 12px; border: 1px solid var(--border); }
  .tab-btn { background: transparent; color: var(--muted); border: 1px solid transparent; padding: 8px 14px; border-radius: 9px; font-weight: 700; font-size: 0.84rem; }
  .tab-btn:hover { color: var(--text); background: #0b1b2b; }
  .tab-btn.active { background: #00f0ff1f; color: var(--cyan); border-color: var(--cyan); box-shadow: 0 0 12px #00f0ff22; }
  .tab-panel { display: none; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 16px; }
  .tab-panel.active { display: grid; }

  body.widget-mode { padding: 8px; overflow: hidden; }
  body.widget-mode .topbar, body.widget-mode .workspace-col, body.widget-mode .chips, body.widget-mode .sim-reply, body.widget-mode .widget-hide { display: none !important; }
  body.widget-mode .grid { grid-template-columns: 1fr; }
  body.widget-mode .watch-card-wrap { padding: 10px; }
  .widget-expand-btn { display: none; position: absolute; top: 8px; right: 8px; z-index: 20; padding: 4px 8px; font-size: 0.75rem; }
  body.widget-mode .widget-expand-btn { display: inline-block; }

  .watch-card { position: absolute; inset: 0; background: radial-gradient(circle at 50% 25%, #0b2236, #02060c); z-index: 8; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 14px; text-align: center; opacity: 0; pointer-events: none; transform: scale(0.92); transition: opacity 0.25s ease, transform 0.28s cubic-bezier(0.22,1,0.36,1); }
  .watch-card.active { opacity: 1; pointer-events: auto; transform: scale(1); }
  .watch-close { position: absolute; top: 6px; right: 6px; background: #00000066; border: 1px solid #00f0ff44; color: var(--muted); border-radius: 999px; width: 22px; height: 22px; padding: 0; font-size: 0.7rem; line-height: 20px; }
  .watch-title { font-size: 0.68rem; color: var(--amber); font-weight: 800; letter-spacing: 1.4px; text-transform: uppercase; margin-bottom: 6px; }
  .watch-big { font-size: 2.15rem; font-weight: 800; color: #fff; line-height: 1.05; text-shadow: 0 0 12px #00f0ff55; }
  .watch-sub { font-size: 0.76rem; color: var(--cyan); margin-top: 4px; }
  .watch-list { width: 100%; display: flex; flex-direction: column; gap: 4px; margin-top: 6px; font-size: 0.74rem; text-align: left; }
  .watch-row { display: flex; justify-content: space-between; background: #071522; border: 1px solid #00f0ff26; padding: 4px 8px; border-radius: 6px; }

  /* Módulo visual Kyanite LED Dot-Matrix (coherente en tarjetas, botones y Watch 240x240) */
  body.theme-kyanite {
    background-color: #01050a;
    background-image: radial-gradient(rgba(var(--led-rgb), 0.09) 1px, transparent 1px);
    background-size: 8px 8px;
  }
  body.theme-kyanite .card, body.theme-kyanite .tabs-bar, body.theme-kyanite .topbar {
    background-color: rgba(3, 12, 22, 0.92);
    background-image: radial-gradient(rgba(var(--led-rgb), 0.11) 1px, transparent 1px);
    background-size: 6px 6px;
    border-color: rgba(var(--led-rgb), 0.45);
    box-shadow: inset 0 0 18px rgba(var(--led-rgb), 0.08), 0 0 22px rgba(var(--led-rgb), 0.12);
  }
  body.theme-kyanite .card h2, body.theme-kyanite .watch-title {
    font-family: 'JetBrains Mono', monospace;
    color: var(--led-color);
    text-shadow: 0 0 8px var(--led-color);
  }
  body.theme-kyanite .watch-card {
    background-color: #020912;
    background-image: radial-gradient(rgba(var(--led-rgb), 0.16) 1.15px, transparent 1.15px);
    background-size: 6px 6px;
  }
  body.theme-kyanite .watch-big, body.theme-kyanite .sim-caption, body.theme-kyanite .stat-num, body.theme-kyanite .pomo-time {
    font-family: 'JetBrains Mono', monospace;
    color: var(--led-color);
    text-shadow: 0 0 12px var(--led-color), 0 0 2px #ffffff;
    letter-spacing: 1.5px;
  }
  body.theme-kyanite .watch-row, body.theme-kyanite .stat-box, body.theme-kyanite .item {
    background-color: rgba(4, 18, 30, 0.9);
    background-image: radial-gradient(rgba(var(--led-rgb), 0.12) 1px, transparent 1px);
    background-size: 5px 5px;
    border: 1px dashed rgba(var(--led-rgb), 0.45);
  }
  body.theme-kyanite .watch-ring-fg {
    stroke-dasharray: 4 3 !important;
    stroke: var(--led-color) !important;
  }
  body.theme-kyanite .sim-screen, body.theme-kyanite .bezel.visor-kyanite {
    border-color: var(--led-color);
  }
  body.theme-kyanite .sim-hud-top {
    background-color: rgba(2, 12, 22, 0.94);
    background-image: radial-gradient(rgba(var(--led-rgb), 0.15) 1px, transparent 1px);
    background-size: 5px 5px;
    border-style: dashed;
    border-color: var(--led-color);
  }
  .card { background: var(--card); backdrop-filter: blur(10px); border: 1px solid var(--border); border-radius: 14px; padding: 16px; box-shadow: 0 8px 24px rgba(0,0,0,0.35); animation: cardIn 0.45s cubic-bezier(0.22,1,0.36,1) both; transition: transform 0.24s cubic-bezier(0.22,1,0.36,1), border-color 0.24s, box-shadow 0.24s; position: relative; overflow: hidden; }
  .card::before { content: ""; position: absolute; top: 0; left: -120%; width: 60%; height: 2px; background: linear-gradient(90deg, transparent, var(--cyan), transparent); transition: left 0.55s ease; }
  .card:hover::before { left: 140%; }
  .card:hover { transform: translateY(-3px); border-color: rgba(0, 240, 255, 0.55); box-shadow: 0 12px 30px rgba(0, 240, 255, 0.14); }
  .card h2 { margin: 0 0 10px; font-size: 0.9rem; color: var(--amber); letter-spacing: 1.2px; text-transform: uppercase; display: flex; justify-content: space-between; align-items: center; }

  label { display: flex; justify-content: space-between; font-size: 0.82rem; margin: 8px 0 4px; color: var(--muted); }
  input[type=range] { width: 100%; accent-color: var(--cyan); cursor: pointer; }
  input[type=text], input[type=password], input[type=number], select { width: 100%; padding: 8px 10px; background: #040a11; border: 1px solid var(--border); color: var(--text); border-radius: 8px; outline: none; font-size: 0.86rem; }
  input:focus, select:focus { border-color: var(--cyan); }
  button { background: #00f0ff18; color: var(--cyan); border: 1px solid var(--cyan); border-radius: 8px; padding: 7px 11px; cursor: pointer; font-weight: 600; transition: 0.15s; font-size: 0.82rem; }
  button:hover { background: var(--cyan); color: #000; }
  .btn-sm { padding: 4px 8px; font-size: 0.75rem; }
  .btn-chip { padding: 4px 9px; font-size: 0.73rem; border-color: #00f0ff44; background: #061320; border-radius: 999px; }
  .btn-danger { border-color: var(--red); color: var(--red); background: #ff204018; }
  .btn-danger:hover { background: var(--red); color: #fff; }
  .row { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
  .chips { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
  .list { max-height: 150px; overflow-y: auto; margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
  .item { display: flex; justify-content: space-between; align-items: center; padding: 7px 10px; background: #050d15; border: 1px solid #00f0ff22; border-radius: 8px; font-size: 0.82rem; animation: itemIn 0.26s ease both; transition: opacity 0.22s, transform 0.22s; }
  .item.removing { opacity: 0; transform: translateX(14px); }
  .note { font-size: 0.76rem; color: var(--muted); margin-top: 6px; }

  .bezel { width: 264px; margin: 0 auto 10px; padding: 11px; background: linear-gradient(145deg, #101d2b, #050a10); border: 1px solid #00f0ff55; border-radius: 24px; box-shadow: inset 0 0 18px #000, 0 0 28px #00f0ff1a; transition: background 0.3s, border-color 0.3s; }
  .bezel.visor-yellow { background: linear-gradient(145deg, #f3dc4a, #c7ad1c); border-color: #fff28a; box-shadow: inset 0 0 12px #00000044, 0 0 28px #f3dc4a33; }
  .bezel.visor-yellow .bezel-led { width: 76px; height: 6px; background: #fffbe0; box-shadow: 0 0 14px #fff9b0, 0 0 24px #ffe66d; }
  .bezel.visor-kyanite { background: linear-gradient(145deg, #1a2a38, #081018); border-radius: 36px; border-color: #00f0ff88; }
  .eye-canvas { width: 100%; height: 100%; display: none; position: absolute; inset: 0; z-index: 2; }
  .eye-canvas.active { display: block; }
  .char-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 6px; }
  .char-btn { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 8px 6px; font-size: 0.76rem; }
  .char-btn.active { background: #00f0ff26; border-color: var(--cyan); color: #fff; box-shadow: 0 0 12px #00f0ff33; }
  .bezel-led { width: 42px; height: 4px; border-radius: 99px; background: var(--cyan); margin: 0 auto 8px; opacity: 0.75; transition: 0.25s; box-shadow: 0 0 8px var(--cyan); }
  .bezel-led.thinking { background: var(--amber); box-shadow: 0 0 10px var(--amber); }
  .bezel-led.speaking { background: var(--green); box-shadow: 0 0 12px var(--green); }
  .sim-screen { width: 240px; height: 240px; margin: 0 auto; background: #000; border: 2px solid var(--cyan); border-radius: 16px; position: relative; overflow: hidden; transition: filter 0.2s ease, background 0.2s ease; }
  .sim-face { width: 100%; height: 100%; object-fit: cover; transition: transform 0.38s cubic-bezier(0.22,1,0.36,1); transform-origin: center center; }
  .sim-screen.hud-active .sim-face { transform: translateY(44px) scale(0.76) perspective(260px) rotateX(14deg); }

  .sim-hud-top { position: absolute; top: 10px; left: 10px; right: 10px; background: #071624eb; border: 1px solid var(--cyan); border-radius: 10px; padding: 8px 10px; box-shadow: 0 0 14px #00f0ff33; opacity: 0; transform: translateY(-18px) scale(0.95); pointer-events: none; transition: opacity 0.28s ease, transform 0.32s cubic-bezier(0.22,1,0.36,1); z-index: 5; }
  .sim-screen.hud-active .sim-hud-top { opacity: 1; transform: translateY(0) scale(1); }
  .hud-title { font-size: 0.7rem; color: var(--amber); font-weight: 800; letter-spacing: 1px; text-transform: uppercase; }
  .hud-val { font-size: 0.9rem; color: #fff; font-weight: 700; margin-top: 2px; }
  .hud-bar-bg { height: 6px; background: #002635; border-radius: 99px; overflow: hidden; margin-top: 6px; }
  .hud-bar-fill { height: 100%; background: linear-gradient(90deg, var(--cyan), var(--green)); width: 0%; transition: width 0.25s ease; }

  .sim-caption { position: absolute; bottom: 8px; left: 8px; right: 8px; font-size: 1.02rem; font-weight: 800; letter-spacing: 0.6px; text-transform: uppercase; text-align: center; color: #fff; text-shadow: 0 0 8px #00f0ff, 0 2px 6px #000, 0 0 3px #000; padding: 3px 6px; pointer-events: none; z-index: 6; }

  .wave { display: flex; justify-content: center; align-items: flex-end; gap: 3px; height: 16px; margin-top: 7px; opacity: 0.25; transition: opacity 0.2s; }
  .wave.active { opacity: 1; }
  .wave span { width: 4px; height: 4px; background: var(--cyan); border-radius: 2px; }
  .wave.active span { animation: waveBar 0.55s ease-in-out infinite alternate; }
  .wave.active span:nth-child(2) { animation-delay: 0.1s; }
  .wave.active span:nth-child(3) { animation-delay: 0.2s; }
  .wave.active span:nth-child(4) { animation-delay: 0.3s; }
  .wave.active span:nth-child(5) { animation-delay: 0.15s; }
  .wave.active span:nth-child(6) { animation-delay: 0.25s; }
  @keyframes waveBar { from { height: 4px; } to { height: 15px; background: var(--green); } }

  .sim-reply { margin-top: 10px; padding: 10px; background: #040a11; border: 1px solid #00f0ff33; border-radius: 8px; font-size: 0.85rem; min-height: 44px; color: #fff; line-height: 1.4; }
  .cursor { display: inline-block; width: 7px; height: 1em; background: var(--cyan); vertical-align: middle; margin-left: 2px; animation: blink 0.7s infinite; }
  @keyframes blink { 0%,49% { opacity: 1; } 50%,100% { opacity: 0; } }

  .weather-box { display: flex; align-items: center; gap: 14px; transition: 0.3s; }
  .weather-box.enter { animation: weatherIn 0.4s cubic-bezier(0.22,1,0.36,1) both; }
  .weather-box.exit { animation: weatherOut 0.22s ease both; }
  .weather-temp { font-size: 1.9rem; font-weight: 700; color: #fff; }
  .emo-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 8px; }
  .stat-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .stat-box { background: #040a11; border: 1px solid #00f0ff22; border-radius: 10px; padding: 9px; text-align: center; }
  .stat-num { font-size: 1.1rem; font-weight: 800; color: var(--cyan); }
  .stat-lbl { font-size: 0.7rem; color: var(--muted); text-transform: uppercase; margin-top: 2px; }
  .pomo-wrap { display: flex; align-items: center; gap: 14px; }
  .pomo-time { font-size: 1.55rem; font-weight: 800; color: #fff; }

  /* 3D Globe Container */
  #globeContainer { width: 100%; height: 245px; border-radius: 12px; overflow: hidden; border: 1px solid var(--border); background: #02050a; position: relative; }
  .globe-info { display: flex; align-items: center; gap: 10px; margin-top: 8px; padding: 8px 10px; background: #040a11; border: 1px solid #00f0ff33; border-radius: 10px; min-height: 46px; }
  .globe-info img { width: 42px; height: 28px; object-fit: cover; border-radius: 4px; border: 1px solid #ffffff33; }
</style>
</head>
<body>

<div class="topbar">
  <div class="brand">
    <h1>VOLT // COMMAND CENTER</h1>
    <div id="statusBadge" class="pill offline"><span class="dot"></span><span>Modo Simulador</span></div>
  </div>
  <div class="telemetry-pills">
    <div class="pill" id="clockPill">--:--:--</div>
    <div class="pill" id="modelPill">openai/gpt-oss-20b</div>
    <div class="pill" id="latencyPill">Latencia: -- ms</div>
    <button id="widgetBtn" onclick="toggleWidgetMode()" title="Modo Widget flotante">◱ Widget</button>
  </div>
</div>

<div class="grid">
  <!-- Columna Izquierda Fija: Pantalla Apple Watch 240x240 + Chat + Mic -->
  <div class="card watch-card-wrap">
    <button class="widget-expand-btn" onclick="toggleWidgetMode()" title="Expandir">◰</button>
    <h2 class="widget-hide">Volt // Watch 240×240</h2>
    <div class="bezel">
      <div id="bezelLed" class="bezel-led"></div>
      <div id="simScreen" class="sim-screen">
        <div id="simHudTop" class="sim-hud-top">
          <div id="hudTitle" class="hud-title">SISTEMA</div>
          <div id="hudVal" class="hud-val">--</div>
          <div id="hudBarBg" class="hud-bar-bg"><div id="hudBarFill" class="hud-bar-fill"></div></div>
        </div>
        <div id="watchCard" class="watch-card">
          <button class="watch-close" onclick="hideWatchCard()">✕</button>
          <div id="watchCardBody" style="width:100%;display:flex;flex-direction:column;align-items:center;"></div>
        </div>
        <img id="simImg" class="sim-face" src="/xiaozhi/faces/neutral.gif" alt="Droid Face">
        <canvas id="eyeCanvas" class="eye-canvas" width="240" height="240"></canvas>
        <div id="simCaption" class="sim-caption">LISTO</div>
      </div>
      <div id="waveBars" class="wave"><span></span><span></span><span></span><span></span><span></span><span></span></div>
    </div>
    <div class="row">
      <input id="simInput" type="text" placeholder="Escribe o habla a Volt..." onkeydown="if(event.key==='Enter') sendSimChat()">
      <button onclick="sendSimChat()">Enviar</button>
      <button id="micBtn" onclick="toggleMic()" title="Micrófono manos libres">🎤</button>
      <button class="widget-hide" onclick="analyzeScreenNow()" title="Analizar pantalla">📷</button>
    </div>
    <div class="chips">
      <button class="btn-chip" onclick="quickAsk('¿Qué hora es?')">⌚ Reloj</button>
      <button class="btn-chip" onclick="quickAsk('¿Cómo está mi PC?')">📊 PC</button>
      <button class="btn-chip" onclick="quickAsk('Dame mi briefing del día')">☀️ Briefing</button>
      <button class="btn-chip" onclick="quickAsk('¿Dónde está Japón?')">🌍 Globo</button>
    </div>
    <div id="simReply" class="sim-reply">Listo para conversar, controlar tu PC y mostrar widgets en pantalla.</div>
    <audio id="simAudio" style="display:none"></audio>
  </div>

  <!-- Columna Derecha: Espacio de Trabajo Organizado por Pestañas -->
  <div class="workspace-col">
    <div class="tabs-bar">
      <button class="tab-btn active" onclick="switchTab('tab-watch', this)">⌚ Watch &amp; Robot</button>
      <button class="tab-btn" onclick="switchTab('tab-prod', this)">⚡ Productividad</button>
      <button class="tab-btn" onclick="switchTab('tab-world', this)">🌍 Mundo &amp; Medios</button>
      <button class="tab-btn" onclick="switchTab('tab-cfg', this)">⚙️ Ajustes &amp; Voz</button>
      <button class="tab-btn" onclick="switchTab('tab-logs', this)">📜 Logs</button>
    </div>

    <!-- TAB 1: WATCH & ROBOT -->
    <div id="tab-watch" class="tab-panel active">
      <div class="card">
        <h2>Personaje / Set de Ojos</h2>
        <div class="char-grid">
          <button class="char-btn active" id="char-classic" onclick="setEyeCharacter('classic', this)"><span>🤖</span><b>Volt Clásico</b></button>
          <button class="char-btn" id="char-kyanite" onclick="setEyeCharacter('kyanite', this)"><span>💠</span><b>Kyanite LED</b></button>
          <button class="char-btn" id="char-visor" onclick="setEyeCharacter('visor', this)"><span>🟡</span><b>Visor Cute</b></button>
        </div>
        <div class="row" style="margin-top:10px;">
          <span class="note" style="margin:0;">Color LED:</span>
          <input id="ledColorPicker" type="color" value="#38f6ff" oninput="setLedColor(this.value)" style="width:36px;height:28px;padding:0;border:none;background:transparent;cursor:pointer;">
          <button class="btn-chip" onclick="setLedColor('#38f6ff')" style="border-color:#38f6ff;color:#38f6ff;">Cian</button>
          <button class="btn-chip" onclick="setLedColor('#00ff96')" style="border-color:#00ff96;color:#00ff96;">Verde</button>
          <button class="btn-chip" onclick="setLedColor('#ffb000')" style="border-color:#ffb000;color:#ffb000;">Ámbar</button>
          <button class="btn-chip" onclick="setLedColor('#ff2e93')" style="border-color:#ff2e93;color:#ff2e93;">Rosa</button>
          <button class="btn-chip" onclick="setLedColor('#b026ff')" style="border-color:#b026ff;color:#b026ff;">Morado</button>
        </div>
        <h2 style="margin-top:16px;">Carátulas Apple Watch 240×240</h2>
        <p class="note" style="margin-top:0;">Prueba las interfaces gráficas directo en la pantalla de Volt:</p>
        <div class="chips">
          <button onclick="showWatchClock()">⌚ Reloj</button>
          <button onclick="showWatchPcRings()">💍 Anillos PC</button>
          <button onclick="quickAsk('Muéstrame el clima en pantalla')">🌤️ Clima</button>
          <button onclick="quickAsk('¿A cuánto está el dólar hoy?')">💵 Divisas</button>
          <button onclick="quickAsk('Muéstrame mis tareas')">✅ Tareas</button>
          <button onclick="quickAsk('Pon un timer de 5 minutos')">⏱️ Timer</button>
          <button onclick="hideWatchCard()">🤖 Ver Rostro</button>
        </div>
        <h2 style="margin-top:16px;">Expresiones de Volt</h2>
        <div class="emo-grid">
          <button class="btn-sm" onclick="setEmotion('happy')">😊 Feliz</button>
          <button class="btn-sm" onclick="setEmotion('cool')">😎 Cool</button>
          <button class="btn-sm" onclick="setEmotion('winking')">😉 Guiño</button>
          <button class="btn-sm" onclick="setEmotion('thinking')">🤔 Pensando</button>
          <button class="btn-sm" onclick="setEmotion('surprised')">😮 Sorpresa</button>
          <button class="btn-sm" onclick="setEmotion('loving')">🥰 Tierno</button>
          <button class="btn-sm" onclick="setEmotion('relaxed')">😌 Relax</button>
          <button class="btn-sm" onclick="setEmotion('sleepy')">😴 Sueño</button>
        </div>
      </div>

      <div class="card">
        <h2>Ajustes del Robot</h2>
        <label>Brillo Pantalla <span id="brightVal">85%</span></label>
        <input id="brightRange" type="range" min="15" max="100" value="85" oninput="brightVal.textContent=this.value+'%'; applyVirtualBrightness(this.value);" onchange="setSystem('brightness', this.value)">
        <label>Volumen Altavoz <span id="volVal">65%</span></label>
        <input id="volRange" type="range" min="0" max="100" value="65" oninput="volVal.textContent=this.value+'%'; applyVirtualVolume(this.value);" onchange="setSystem('volume', this.value)">
        <label>Tipografía</label>
        <select id="fontSelect" onchange="applyFont(this.value)">
          <option value="'Space Grotesk', 'Segoe UI', sans-serif">Space Grotesk (Moderna)</option>
          <option value="'Orbitron', sans-serif">Orbitron (Cyberpunk / Sci-Fi)</option>
          <option value="'JetBrains Mono', monospace">JetBrains Mono (Terminal)</option>
          <option value="'Segoe UI', system-ui, sans-serif">System Sans (Clásica)</option>
        </select>
      </div>
    </div>

    <!-- TAB 2: PRODUCTIVIDAD -->
    <div id="tab-prod" class="tab-panel">
      <div class="card">
        <h2>Modo Enfoque (Pomodoro)</h2>
        <div class="pomo-wrap">
          <svg width="64" height="64" viewBox="0 0 68 68">
            <circle cx="34" cy="34" r="28" fill="none" stroke="#0b2436" stroke-width="6"/>
            <circle id="pomoRing" cx="34" cy="34" r="28" fill="none" stroke="#00f0ff" stroke-width="6" stroke-dasharray="176" stroke-dashoffset="0" transform="rotate(-90 34 34)" stroke-linecap="round"/>
          </svg>
          <div>
            <div id="pomoTime" class="pomo-time">25:00</div>
            <div class="row" style="margin-top:4px;">
              <button class="btn-sm" onclick="startPomodoro(25,'Enfoque')">25m</button>
              <button class="btn-sm" onclick="startPomodoro(5,'Descanso')">5m</button>
              <button class="btn-sm btn-danger" onclick="resetPomodoro()">Reset</button>
            </div>
          </div>
        </div>
        <h2 style="margin-top:16px;">Alarmas &amp; Timers</h2>
        <div class="row" style="margin-top:0;">
          <input id="timerLabel" type="text" placeholder="Motivo (ej. Café)">
          <input id="timerMins" type="number" value="5" min="1" style="max-width:74px;">
          <button onclick="addTimer()">+ Timer</button>
        </div>
        <div id="alarmsList" class="list"></div>
      </div>

      <div class="card">
        <h2>Tareas &amp; Notas Rápidas</h2>
        <div class="row" style="margin-top:0;">
          <input id="taskTitle" type="text" placeholder="Nueva tarea...">
          <button onclick="addTask()">+ Agregar</button>
        </div>
        <div id="tasksList" class="list"></div>
        <h2 style="margin-top:14px;">Notas Rápidas</h2>
        <div class="row" style="margin-top:0;">
          <input id="noteTitle" type="text" placeholder="Título..." style="max-width:110px;">
          <input id="noteContent" type="text" placeholder="Contenido...">
          <button onclick="addNote()">+</button>
        </div>
        <div id="notesList" class="list"></div>
      </div>
    </div>

    <!-- TAB 3: MUNDO & MEDIOS -->
    <div id="tab-world" class="tab-panel">
      <div class="card">
        <h2>Globo 3D // Localizador Global</h2>
        <div class="row" style="margin-top:0;margin-bottom:8px;">
          <input id="globeInput" type="text" placeholder="País o ciudad (ej. Japón, Francia, México)" onkeydown="if(event.key==='Enter') searchGlobe()">
          <button onclick="searchGlobe()">Ubicar</button>
        </div>
        <div id="globeContainer"></div>
        <div id="globeInfo" class="globe-info">
          <span style="font-size:1.3rem;">🌍</span>
          <span class="note" style="margin:0;">Pregunta "¿Dónde está X?" o busca arriba para hacer zoom 3D y ver su bandera.</span>
        </div>
      </div>

      <div class="card">
        <h2>Clima en Tiempo Real</h2>
        <div class="row" style="margin-top:0;">
          <input id="cityInput" type="text" value="Ciudad de Mexico" placeholder="Ciudad...">
          <button onclick="loadWeather()">Buscar</button>
        </div>
        <div id="weatherBox" class="weather-box" style="margin-top:12px;">
          <div id="weatherSvg"></div>
          <div>
            <div id="weatherCity" style="color:var(--cyan);font-weight:700;">--</div>
            <div id="weatherTemp" class="weather-temp">--°C</div>
            <div id="weatherDesc" style="color:var(--amber);">--</div>
            <div id="weatherExtra" style="font-size:0.78rem;color:var(--muted);">--</div>
          </div>
        </div>
        <h2 style="margin-top:16px;">Música &amp; Control PC</h2>
        <div class="row" style="margin-top:0;">
          <input id="musicQuery" type="text" placeholder="Canción, artista o género...">
          <select id="musicSvc" style="max-width:130px;">
            <option value="spotify">Spotify</option>
            <option value="youtube_music">YouTube Music</option>
            <option value="apple_music">Apple Music</option>
          </select>
          <button onclick="launchMusic()">▶</button>
        </div>
        <div class="chips">
          <button class="btn-chip" onclick="mediaCtrl('prev')">⏮ Ant</button>
          <button class="btn-chip" onclick="mediaCtrl('play_pause')">⏯ Play/Pausa</button>
          <button class="btn-chip" onclick="mediaCtrl('next')">⏭ Sig</button>
          <button class="btn-chip" onclick="toggleLofi()" id="lofiBtn">📻 Lo-Fi</button>
        </div>
        <audio id="lofiAudio" style="display:none"></audio>
        <h2 style="margin-top:16px;">Telemetría &amp; Mercados</h2>
        <div class="stat-grid">
          <div class="stat-box"><div id="cpuStat" class="stat-num">--%</div><div class="stat-lbl">CPU PC</div></div>
          <div class="stat-box"><div id="ramStat" class="stat-num">--%</div><div class="stat-lbl">RAM PC</div></div>
          <div class="stat-box"><div id="batStat" class="stat-num">--</div><div class="stat-lbl">Batería</div></div>
        </div>
        <div class="stat-grid" style="margin-top:8px;">
          <div class="stat-box"><div id="usdStat" class="stat-num" style="color:var(--green)">--</div><div class="stat-lbl">USD / MXN</div></div>
          <div class="stat-box"><div id="eurStat" class="stat-num" style="color:var(--green)">--</div><div class="stat-lbl">EUR / MXN</div></div>
          <div class="stat-box"><div id="btcStat" class="stat-num" style="color:var(--amber)">--</div><div class="stat-lbl">BTC / USD</div></div>
        </div>
      </div>
    </div>

    <!-- TAB 4: AJUSTES & VOZ -->
    <div id="tab-cfg" class="tab-panel">
      <div class="card">
        <h2>Personalidad &amp; Red Droide</h2>
        <select id="personaSelect" onchange="changePersonality(this.value)">
          <option value="droide">🤖 Droide Volt Cyberpunk</option>
          <option value="jarvis">🧠 Jarvis Ejecutivo</option>
          <option value="english_tutor">🇬🇧 Tutor de Inglés</option>
          <option value="sarcastic">😏 Modo Humor / Sarcástico</option>
          <option value="custom">✨ Personalizada (tu descripción)</option>
        </select>
        <textarea id="customPrompt" rows="4" style="width:100%;margin-top:8px;background:#08121e;color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px;font-family:inherit;font-size:0.85rem;resize:vertical;" placeholder="Describe cómo quieres que sea Volt y cómo debe responder..."></textarea>
        <div class="row" style="margin-top:6px;">
          <button onclick="saveCustomPersonality()">Guardar Personalidad</button>
          <span id="personaMsg" class="note" style="margin:0;"></span>
        </div>
        <h2 style="margin-top:16px;">Red Droide &amp; Telegram</h2>
        <div class="row" style="margin-top:0;">
          <input id="peerMsg" type="text" placeholder="Mensaje al droide amigo...">
          <button onclick="sendPeerDroid()">Enviar 📡</button>
        </div>
        <label>URL Droide Amiga (Red/Tailscale)</label>
        <input id="cfgPeerUrl" type="text" placeholder="http://192.168.0.204:8003">
        <label>Telegram Bot Token &amp; Chat ID</label>
        <div class="row" style="margin-top:0;">
          <input id="cfgTgToken" type="password" placeholder="Bot Token">
          <input id="cfgTgChat" type="text" placeholder="Chat ID">
        </div>
      </div>

      <div class="card">
        <h2>Modelo IA &amp; Voz del Droide</h2>
        <label>Proveedor LLM</label>
        <select id="cfgProvider" onchange="onProviderChange()">
          <option value="groq">Groq (Ultrarrápido)</option>
          <option value="gemini">Google Gemini</option>
          <option value="openai">OpenAI</option>
          <option value="ollama">Ollama (Local)</option>
        </select>
        <label>Modelo</label>
        <input id="cfgModel" type="text" list="modelSuggestions" value="openai/gpt-oss-20b">
        <datalist id="modelSuggestions">
          <option value="qwen2.5:7b">
          <option value="qwen2.5:3b">
          <option value="llama3.1:8b">
          <option value="llama3.2:3b">
          <option value="openai/gpt-oss-20b">
          <option value="openai/gpt-oss-120b">
          <option value="qwen/qwen3.8-27b">
          <option value="llama-3.3-70b-versatile">
          <option value="gemini-2.5-flash">
          <option value="gpt-4o-mini">
        </datalist>
        <label>API Key (vacío = mantener actual)</label>
        <input id="cfgApiKey" type="password" placeholder="gsk_... / AIza...">
        <label>Motor de Voz</label>
        <select id="cfgTtsMode" onchange="onTtsModeChange()">
          <option value="piper_local">🤖 Volt Voz Adorable (Local sin internet)</option>
          <option value="edge">🗣️ Voz Humana (EdgeTTS)</option>
        </select>
        <div id="robotVoiceBox">
          <label>Tono Adorable (Pitch) <span id="pitchVal">1.08x</span></label>
          <input id="cfgRobotPitch" type="range" min="0.85" max="1.45" step="0.02" value="1.08" oninput="pitchVal.textContent=Number(this.value).toFixed(2)+'x'">
          <label>Resonancia Robot <span id="freqVal">180 Hz</span></label>
          <input id="cfgRobotFreq" type="range" min="30" max="220" value="180" oninput="freqVal.textContent=this.value+' Hz'">
          <label>Nivel Metálico <span id="mixVal">14%</span></label>
          <input id="cfgRobotMix" type="range" min="0" max="80" value="14" oninput="mixVal.textContent=this.value+'%'">
        </div>
        <label>Voz EdgeTTS &amp; Velocidad <span id="rateVal">+25%</span></label>
        <div class="row" style="margin-top:0;">
          <select id="cfgVoice">
            <option value="es-MX-DaliaNeural">MX - Dalia</option>
            <option value="es-MX-JorgeNeural">MX - Jorge</option>
            <option value="es-ES-ElviraNeural">ES - Elvira</option>
            <option value="es-ES-AlvaroNeural">ES - Álvaro</option>
          </select>
          <input id="cfgRate" type="range" min="-20" max="60" value="25" oninput="rateVal.textContent=(this.value>=0?'+':'')+this.value+'%'">
          <button type="button" onclick="testDroidVoice()" title="Probar voz">🔊</button>
        </div>
        <div class="row" style="margin-top:12px;">
          <button onclick="saveConfig()">Guardar Configuración</button>
          <span id="cfgMsg" class="note" style="margin:0;"></span>
        </div>
      </div>
    </div>

    <!-- TAB 5: LOGS Y DIAGNÓSTICO EN VIVO -->
    <div id="tab-logs" class="tab-panel">
      <div class="card" style="grid-column: 1 / -1;">
        <h2>Logs &amp; Diagnóstico en Vivo</h2>
        <div id="diagSummary" class="note" style="margin-top:0;color:var(--cyan);font-family:'JetBrains Mono',monospace;">Cargando estado...</div>
        <div class="row">
          <select id="logFilter" onchange="loadLogs()" style="max-width:190px;">
            <option value="all">Todos los logs</option>
            <option value="chat">Chat / Respuestas IA</option>
            <option value="errors">Solo Errores</option>
            <option value="server">Servidor (ASR / ESP32 / TTS)</option>
          </select>
          <button onclick="loadLogs()">🔄 Actualizar</button>
          <button onclick="copyLogs()">📋 Copiar Logs</button>
          <span id="copyLogsMsg" class="note" style="margin:0;"></span>
        </div>
        <pre id="logsOutput" style="margin-top:10px;background:#02060c;border:1px solid var(--border);border-radius:10px;padding:12px;height:380px;overflow:auto;font-family:'JetBrains Mono',monospace;font-size:0.76rem;line-height:1.45;color:#bce8ff;white-space:pre-wrap;word-break:break-word;"></pre>
      </div>
    </div>
  </div>
</div>

<script>
let lastPreviewTs = 0, lastUiEventTs = 0, hudHideTimer = null, typeTimer = null, reelTimer = null;
let pomoInterval = null, pomoRemaining = 1500, pomoTotal = 1500, lofiPlaying = false;
let lastInteraction = Date.now();
const idlePool = ['winking','funny','relaxed','sleepy','neutral'];
let idleIdx = 0;

// Init 3D Earth Globe (Google Earth Cyberpunk style)
let world = null;
try {
  world = Globe()(document.getElementById('globeContainer'))
    .width(document.getElementById('globeContainer').clientWidth || 320)
    .height(245)
    .globeImageUrl('https://unpkg.com/three-globe/example/img/earth-night.jpg')
    .backgroundColor('#02050a')
    .atmosphereColor('#00f0ff')
    .atmosphereAltitude(0.18)
    .pointColor(() => '#00f0ff')
    .pointAltitude(0.12)
    .pointRadius(0.8);
  world.controls().autoRotate = true;
  world.controls().autoRotateSpeed = 0.7;
} catch (e) {}

function focusGlobe(info) {
  if (!info || !world) return;
  world.controls().autoRotate = false;
  world.pointsData([{ lat: info.lat, lng: info.lng, size: 1.0 }]);
  world.pointOfView({ lat: info.lat, lng: info.lng, altitude: 1.15 }, 1700);
  const flagHtml = info.flag_url ? `<img src="${info.flag_url}" alt="bandera">` : `<span style="font-size:1.5rem">${info.flag_emoji || '📍'}</span>`;
  globeInfo.innerHTML = `${flagHtml}<div><b style="color:var(--cyan)">${info.flag_emoji || ''} ${info.name}</b><br><small style="color:var(--muted)">${info.capital ? 'Capital: ' + info.capital + ' · ' : ''}${info.lat.toFixed(2)}, ${info.lng.toFixed(2)}</small></div>`;
}

let currentEmotion = 'neutral';
let eyeChar = localStorage.getItem('volt_eye_char') || 'classic';
let ledColor = localStorage.getItem('volt_led_color') || '#38f6ff';

function setLedColor(hex) {
  if (!/^#[0-9a-fA-F]{6}$/.test(hex)) return;
  ledColor = hex;
  localStorage.setItem('volt_led_color', hex);
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  document.documentElement.style.setProperty('--led-color', hex);
  document.documentElement.style.setProperty('--led-rgb', `${r}, ${g}, ${b}`);
  const picker = document.getElementById('ledColorPicker');
  if (picker && picker.value.toLowerCase() !== hex.toLowerCase()) picker.value = hex;
  fetch('/api/dashboard/control', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({kind: 'led_color', value: hex}) }).catch(() => {});
}
setLedColor(ledColor);

function setEyeCharacter(ch, btn) {
  eyeChar = ch || 'classic';
  localStorage.setItem('volt_eye_char', eyeChar);
  document.querySelectorAll('.char-btn').forEach(b => b.classList.remove('active'));
  const el = btn || document.getElementById('char-' + eyeChar);
  if (el) el.classList.add('active');
  document.body.classList.remove('theme-kyanite', 'theme-visor');
  if (eyeChar === 'kyanite') document.body.classList.add('theme-kyanite');
  if (eyeChar === 'visor') document.body.classList.add('theme-visor');
  const bezelEl = document.querySelector('.bezel');
  if (bezelEl) {
    bezelEl.classList.remove('visor-yellow', 'visor-kyanite');
    if (eyeChar === 'visor') bezelEl.classList.add('visor-yellow');
    if (eyeChar === 'kyanite') bezelEl.classList.add('visor-kyanite');
  }
  if (eyeChar === 'classic') {
    eyeCanvas.classList.remove('active');
    simImg.style.display = 'block';
  } else {
    simImg.style.display = 'none';
    eyeCanvas.classList.add('active');
  }
  setEmotionFace(currentEmotion);
  fetch('/api/dashboard/control', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({kind: 'eye_style', value: eyeChar}) }).catch(() => {});
}

function setEmotionFace(emo) {
  currentEmotion = emo || 'neutral';
  if (eyeChar === 'classic' && !simImg.src.includes('/xiaozhi/images/')) {
    simImg.src = `/xiaozhi/faces/${currentEmotion}.gif`;
  }
}
async function setEmotion(emo) {
  lastInteraction = Date.now();
  hideWatchCard();
  setEmotionFace(emo);
  try { await fetch('/api/dashboard/emotion', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({emotion: emo}) }); } catch (e) {}
}

// Renderizador LED Dot-Matrix 60fps para Kyanite LED y Visor Cute
(function initEyeRenderer() {
  const ctx = eyeCanvas.getContext('2d');
  const cols = 30, rows = 20, cell = 7.2, ox = 12, oy = 46;
  let lastBlink = Date.now();

  function drawLedGrid(maskFn, colorHex, glowHex) {
    ctx.clearRect(0, 0, 240, 240);
    const bgGrad = ctx.createRadialGradient(120, 110, 15, 120, 120, 130);
    bgGrad.addColorStop(0, eyeChar === 'kyanite' ? '#072233' : '#061a2b');
    bgGrad.addColorStop(1, '#010306');
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, 240, 240);

    const t = Date.now() * 0.004;
    const blinkElapsed = (Date.now() - lastBlink);
    let blinkScale = 1.0;
    if (blinkElapsed > 3800 && blinkElapsed < 3960) {
      blinkScale = Math.abs(Math.cos(((blinkElapsed - 3800) / 160) * Math.PI));
    } else if (blinkElapsed >= 3960) {
      lastBlink = Date.now();
    }

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const cx = ox + c * cell + cell * 0.5;
        const cy = oy + r * cell + cell * 0.5;
        const ny = (r - rows / 2) / (rows / 2 * Math.max(0.15, blinkScale));
        const on = maskFn(c, r, ny, t);
        ctx.beginPath();
        ctx.arc(cx, cy, on ? 2.45 : 1.35, 0, Math.PI * 2);
        if (on) {
          ctx.fillStyle = colorHex;
          ctx.shadowColor = glowHex;
          ctx.shadowBlur = 8;
        } else {
          ctx.fillStyle = `rgba(${document.documentElement.style.getPropertyValue('--led-rgb') || '56, 246, 255'}, 0.12)`;
          ctx.shadowBlur = 0;
        }
        ctx.fill();
      }
    }
    ctx.shadowBlur = 0;
  }

  function kyaniteMask(c, r, ny, t) {
    const isLeft = c < 14, isRight = c >= 16;
    if (!isLeft && !isRight) return false;
    const lx = isLeft ? (c - 6.5) / 6.0 : (c - 22.5) / 6.0;
    const emo = currentEmotion;
    const bob = Math.sin(t) * 0.08;
    const y = ny - bob;
    if (emo === 'sleepy' || emo === 'relaxed') {
      return Math.abs(y - 0.15) < 0.18 && Math.abs(lx) < 0.78;
    }
    if (emo === 'happy' || emo === 'loving') {
      // Ojos > < estilo Kyanite
      const d = isLeft ? (lx * 0.65) : (-lx * 0.65);
      return Math.abs(Math.abs(y) - (0.35 - d * 0.5)) < 0.22 && Math.abs(lx) < 0.85;
    }
    if (emo === 'winking' && isRight) {
      return Math.abs(y - 0.1) < 0.18 && Math.abs(lx) < 0.8;
    }
    if (emo === 'thinking' || emo === 'confused') {
      const shift = isLeft ? 0.15 : -0.15;
      return Math.abs(y + shift * lx) < 0.26 && Math.abs(lx) < 0.8;
    }
    if (emo === 'surprised') {
      const r2 = lx * lx + y * y;
      return r2 < 0.72 && r2 > 0.18;
    }
    if (emo === 'sad') {
      const slope = isLeft ? -0.35 : 0.35;
      return Math.abs(y - (0.1 + slope * lx)) < 0.22 && Math.abs(lx) < 0.8;
    }
    // neutral / cool: ojos afilados cyberpunk
    const brow = isLeft ? (lx * 0.22) : (-lx * 0.22);
    return y > (-0.55 + brow) && y < (0.48 - brow * 0.5) && Math.abs(lx) < 0.82;
  }

  function visorMask(c, r, ny, t) {
    const isLeft = c < 14, isRight = c >= 16;
    if (!isLeft && !isRight) return false;
    const lx = isLeft ? (c - 7.0) / 6.2 : (c - 22.0) / 6.2;
    const emo = currentEmotion;
    const bounce = Math.sin(t * 1.1) * 0.06;
    const y = ny - bounce;
    if (emo === 'sleepy') {
      return Math.abs(y - 0.25) < 0.16 && Math.abs(lx) < 0.82;
    }
    if (emo === 'winking' && isRight) {
      return Math.abs(y - (0.2 - lx * lx * 0.45)) < 0.2 && Math.abs(lx) < 0.85;
    }
    if (emo === 'happy' || emo === 'loving') {
      // Grandes arcos felices ∩ ∩
      const arc = y + 0.25 + lx * lx * 0.55;
      return arc > -0.45 && arc < 0.45 && y < 0.45 && Math.abs(lx) < 0.9;
    }
    if (emo === 'surprised') {
      return (lx * lx + y * y) < 0.82;
    }
    if (emo === 'thinking') {
      const off = isLeft ? -0.15 : 0.2;
      return (lx * lx + (y - off) * (y - off)) < 0.65;
    }
    // neutral / cool / relaxed: arcos suaves adorables estilo Visor
    const topOk = (lx * lx * 0.75 + (y + 0.12) * (y + 0.12)) < 0.95;
    const bottomCut = (lx * lx * 0.9 + (y - 0.82) * (y - 0.82)) > 0.42;
    return topOk && bottomCut && y < 0.62;
  }

  function loop() {
    if (eyeChar === 'kyanite') {
      drawLedGrid(kyaniteMask, ledColor, ledColor);
    } else if (eyeChar === 'visor') {
      drawLedGrid(visorMask, ledColor, ledColor);
    }
    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);
  setEyeCharacter(eyeChar);
})();

setInterval(() => {
  clockPill.textContent = new Date().toLocaleTimeString('es-MX', {hour12:false});
  const idleMs = Date.now() - lastInteraction;
  if (!simAudio.paused || micRecording) return;
  if (simImg.src.includes('/xiaozhi/images/')) return;
  if (idleMs > 45000 && currentEmotion !== 'sleepy') {
    setEmotionFace('sleepy');
  } else if (idleMs > 22000 && idleMs <= 45000 && currentEmotion !== 'winking' && currentEmotion !== 'neutral') {
    setEmotionFace('winking');
  } else if (idleMs > 10000 && idleMs <= 22000 && currentEmotion !== 'neutral') {
    setEmotionFace('neutral');
  }
}, 1000);

function applyFont(fontCss) { document.documentElement.style.setProperty('--ui-font', fontCss); localStorage.setItem('xiaozhi_font', fontCss); }
const savedFont = localStorage.getItem('xiaozhi_font');
if (savedFont) { applyFont(savedFont); fontSelect.value = savedFont; }

function applyVirtualBrightness(val) { simScreen.style.filter = `brightness(${Math.max(0.2, Math.min(1.1, val / 100))})`; showUpperHud('BRILLO PANTALLA', `${val}%`, Number(val)); }
function applyVirtualVolume(val) { simAudio.volume = Math.max(0, Math.min(1, val / 100)); lofiAudio.volume = simAudio.volume * 0.45; showUpperHud('VOLUMEN ALTAVOZ', `${val}%`, Number(val)); }

function showUpperHud(title, valText, percent = null) {
  hudTitle.textContent = title; hudVal.textContent = valText;
  if (percent !== null && !Number.isNaN(percent)) { hudBarBg.style.display = 'block'; hudBarFill.style.width = Math.max(0, Math.min(100, percent)) + '%'; }
  else hudBarBg.style.display = 'none';
  simScreen.classList.add('hud-active');
  if (hudHideTimer) clearTimeout(hudHideTimer);
  hudHideTimer = setTimeout(() => { simScreen.classList.remove('hud-active'); }, 3500);
}

function typewriteReply(text) {
  if (typeTimer) clearInterval(typeTimer);
  simReply.innerHTML = '';
  let i = 0;
  const cursor = document.createElement('span'); cursor.className = 'cursor';
  simReply.appendChild(cursor);
  typeTimer = setInterval(() => {
    if (i < text.length) cursor.insertAdjacentText('beforebegin', text[i++]);
    else { clearInterval(typeTimer); typeTimer = null; setTimeout(() => cursor.remove(), 1000); }
  }, 14);
}

function playReelSubtitles(fullText, durationSec) {
  if (reelTimer) { clearInterval(reelTimer); reelTimer = null; }
  const words = (fullText || '').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return;
  const chunks = [];
  for (let i = 0; i < words.length; i += 3) chunks.push(words.slice(i, i + 3).join(' '));
  let idx = 0; simCaption.textContent = chunks[0];
  const stepMs = Math.max(420, Math.floor(((durationSec || Math.max(1.5, words.length * 0.28)) * 1000) / chunks.length));
  reelTimer = setInterval(() => {
    idx++; if (idx >= chunks.length) { clearInterval(reelTimer); reelTimer = null; return; }
    simCaption.textContent = chunks[idx];
  }, stepMs);
}

function speakAndSubtitle(reply) {
  if (!reply) return;
  bezelLed.className = 'bezel-led speaking'; waveBars.classList.add('active');
  playReelSubtitles(reply, Math.max(1.5, reply.split(/\s+/).length * 0.28));
  simAudio.src = '/api/dashboard/simulate/tts?text=' + encodeURIComponent(reply) + '&t=' + Date.now();
  simAudio.onended = () => {
    waveBars.classList.remove('active');
    bezelLed.className = 'bezel-led';
    lastInteraction = Date.now();
    if (micRecording) simCaption.textContent = 'ESCUCHANDO...';
    setTimeout(() => {
      if (simAudio.paused && (Date.now() - lastInteraction) >= 1800) {
        setEmotionFace('relaxed');
      }
    }, 2000);
  };
  simAudio.play().catch(() => { waveBars.classList.remove('active'); bezelLed.className = 'bezel-led'; });
}

function switchTab(tabId, btn) {
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  const panel = document.getElementById(tabId);
  if (panel) panel.classList.add('active');
  if (btn) btn.classList.add('active');
  if (tabId === 'tab-world' && world) {
    setTimeout(() => { try { world.width(document.getElementById('globeContainer').clientWidth || 320); } catch (e) {} }, 60);
  }
  if (tabId === 'tab-logs') {
    loadLogs();
  }
}

async function loadLogs() {
  try {
    const f = (document.getElementById('logFilter') || {}).value || 'all';
    const d = await (await fetch('/api/dashboard/logs?filter=' + encodeURIComponent(f) + '&t=' + Date.now())).json();
    diagSummary.textContent = `PID ${d.pid} | LLM: ${d.llm} (${d.model}) | TTS: ${d.tts} (${d.language}) | ASR: ${d.asr}`;
    logsOutput.textContent = d.logs || 'Sin logs todavía.';
    logsOutput.scrollTop = logsOutput.scrollHeight;
  } catch (e) {
    logsOutput.textContent = 'Error cargando logs: ' + e.message;
  }
}

async function copyLogs() {
  try {
    await navigator.clipboard.writeText(logsOutput.textContent || '');
    copyLogsMsg.textContent = '¡Copiado!';
    setTimeout(() => { copyLogsMsg.textContent = ''; }, 2000);
  } catch (e) {
    copyLogsMsg.textContent = 'Selecciona el texto y Ctrl+C';
  }
}

setInterval(() => {
  const p = document.getElementById('tab-logs');
  if (p && p.classList.contains('active')) loadLogs();
}, 2500);

let isWidgetMode = false;
function toggleWidgetMode() {
  isWidgetMode = !isWidgetMode;
  document.body.classList.toggle('widget-mode', isWidgetMode);
  if (window.pywebview && window.pywebview.api && window.pywebview.api.set_widget_mode) {
    window.pywebview.api.set_widget_mode(isWidgetMode);
  } else {
    try { window.resizeTo(isWidgetMode ? 350 : 1260, isWidgetMode ? 535 : 820); } catch (e) {}
  }
}

let watchCardTimer = null;
function hideWatchCard() {
  watchCard.classList.remove('active');
  if (watchCardTimer) { clearTimeout(watchCardTimer); watchCardTimer = null; }
}

function showWatchCard(wc, autoHideMs = 10000) {
  if (!wc || !wc.kind) return;
  let html = '';
  if (wc.kind === 'clock') {
    const now = new Date();
    const hm = now.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit', hour12: false });
    const sec = String(now.getSeconds()).padStart(2, '0');
    const dt = now.toLocaleDateString('es-MX', { weekday: 'short', day: 'numeric', month: 'short' });
    const pct = (now.getSeconds() / 60) * 176;
    html = `<div class="watch-title">RELOJ VOLT</div>
      <svg width="118" height="118" viewBox="0 0 68 68">
        <circle cx="34" cy="34" r="28" fill="none" stroke="#0b2436" stroke-width="4.5"/>
        <circle class="watch-ring-fg" cx="34" cy="34" r="28" fill="none" stroke="#00f0ff" stroke-width="4.5" stroke-dasharray="176" stroke-dashoffset="${(176 - pct).toFixed(1)}" transform="rotate(-90 34 34)" stroke-linecap="round"/>
        <text x="34" y="36" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">${hm}</text>
        <text x="34" y="48" text-anchor="middle" fill="#00ff96" font-size="8" font-weight="700">:${sec}</text>
      </svg>
      <div class="watch-sub">${dt.toUpperCase()}</div>`;
  } else if (wc.kind === 'pc_stats') {
    const cpu = Number(wc.cpu || 0), ram = Number(wc.ram || 0), bat = Number(wc.bat ?? 100);
    const cOff = (176 - (cpu / 100) * 176).toFixed(1);
    const rOff = (126 - (ram / 100) * 126).toFixed(1);
    const bOff = (75 - (bat / 100) * 75).toFixed(1);
    html = `<div class="watch-title">ACTIVIDAD PC</div>
      <svg width="108" height="108" viewBox="0 0 68 68">
        <circle cx="34" cy="34" r="28" fill="none" stroke="#0b2436" stroke-width="5"/>
        <circle class="watch-ring-fg" cx="34" cy="34" r="28" fill="none" stroke="#00f0ff" stroke-width="5" stroke-dasharray="176" stroke-dashoffset="${cOff}" transform="rotate(-90 34 34)" stroke-linecap="round"/>
        <circle cx="34" cy="34" r="20" fill="none" stroke="#1b1a09" stroke-width="5"/>
        <circle class="watch-ring-fg" cx="34" cy="34" r="20" fill="none" stroke="#ffb000" stroke-width="5" stroke-dasharray="126" stroke-dashoffset="${rOff}" transform="rotate(-90 34 34)" stroke-linecap="round"/>
        <circle cx="34" cy="34" r="12" fill="none" stroke="#082418" stroke-width="5"/>
        <circle class="watch-ring-fg" cx="34" cy="34" r="12" fill="none" stroke="#00ff96" stroke-width="5" stroke-dasharray="75" stroke-dashoffset="${bOff}" transform="rotate(-90 34 34)" stroke-linecap="round"/>
      </svg>
      <div class="watch-sub">CPU ${cpu}% · RAM ${ram}% · BAT ${wc.bat_label || bat + '%'}</div>`;
  } else if (wc.kind === 'weather') {
    html = `<div class="watch-title">${wc.city || 'CLIMA'}</div>
      <img src="/xiaozhi/weather_icons/${wc.icon || 'sun'}.gif" width="64" height="64" style="border-radius:12px;margin:2px 0;">
      <div class="watch-big">${wc.temp}°C</div>
      <div class="watch-sub">${wc.desc || ''} · Hum ${wc.humidity || '--'}%</div>`;
  } else if (wc.kind === 'music') {
    html = `<div class="watch-title">REPRODUCIENDO</div>
      <div style="font-size:2rem;margin:6px 0;">🎵</div>
      <div class="watch-sub" style="color:#fff;font-weight:700;font-size:0.9rem;">${wc.track || 'Música'}</div>
      <div class="watch-sub">${wc.service || ''}</div>`;
  } else if (wc.kind === 'timer') {
    html = `<div class="watch-title">${wc.label || 'TEMPORIZADOR'}</div>
      <div class="watch-big">${wc.minutes || 5}:00</div>
      <div class="watch-sub" style="color:var(--green);">CUENTA REGRESIVA ACTIVA</div>`;
  } else if (wc.kind === 'rates') {
    html = `<div class="watch-title">MERCADOS EN VIVO</div>
      <div class="watch-list">
        <div class="watch-row"><span>🇺🇸 USD/MXN</span><b style="color:var(--green)">$${wc.usd}</b></div>
        <div class="watch-row"><span>🇪🇺 EUR/MXN</span><b style="color:var(--green)">$${wc.eur}</b></div>
        <div class="watch-row"><span>₿ BTC/USD</span><b style="color:var(--amber)">$${wc.btc}</b></div>
      </div>`;
  } else if (wc.kind === 'calc') {
    html = `<div class="watch-title">CALCULADORA</div>
      <div class="watch-sub">${wc.expr || ''}</div>
      <div class="watch-big" style="margin-top:6px;">${wc.result}</div>`;
  } else if (wc.kind === 'tasks') {
    const rows = (wc.items || []).slice(0, 4).map(t => `<div class="watch-row"><span>⬜ ${t}</span></div>`).join('') || '<div class="watch-sub">Sin pendientes 🎉</div>';
    html = `<div class="watch-title">MIS TAREAS</div><div class="watch-list">${rows}</div>`;
  } else if (wc.kind === 'globe') {
    html = `<div class="watch-title">UBICACIÓN 3D</div>
      <div style="font-size:2.1rem;">${wc.flag || '🌍'}</div>
      <div class="watch-sub" style="color:#fff;font-weight:700;font-size:0.95rem;">${wc.name || ''}</div>
      <div class="watch-sub">${wc.coords || ''}</div>`;
  }
  watchCardBody.innerHTML = html;
  watchCard.classList.add('active');
  if (watchCardTimer) clearTimeout(watchCardTimer);
  if (autoHideMs > 0) watchCardTimer = setTimeout(hideWatchCard, autoHideMs);
  fetch('/api/dashboard/watch', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(wc) }).catch(() => {});
}

function showWatchClock() { showWatchCard({ kind: 'clock' }, 9000); }
function showWatchPcRings() {
  const cpu = parseInt(cpuStat.textContent) || 25;
  const ram = parseInt(ramStat.textContent) || 55;
  showWatchCard({ kind: 'pc_stats', cpu, ram, bat: 100, bat_label: batStat.textContent || 'AC' }, 9000);
}

function quickAsk(q) { simInput.value = q; sendSimChat(); }

async function sendSimChat() {
  const txt = simInput.value.trim();
  if (!txt) return;
  lastInteraction = Date.now();
  simInput.value = '';
  bezelLed.className = 'bezel-led thinking';
  typewriteReply('Procesando...');
  simImg.src = '/xiaozhi/faces/thinking.gif';
  simCaption.textContent = 'PENSANDO...';

  const r = await fetch('/api/dashboard/simulate/chat', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({text: txt, personality: personaSelect.value}) });
  const d = await r.json();

  if (d.latency_ms) latencyPill.textContent = `Latencia: ${d.latency_ms} ms`;
  typewriteReply(d.reply || d.error || 'Sin respuesta');
  if (d.globe_info) focusGlobe(d.globe_info);
  if (d.ui_event) {
    const pct = (d.ui_event.kind === 'volume' || d.ui_event.kind === 'brightness') ? Number(d.ui_event.value) : null;
    showUpperHud(d.ui_event.kind.toUpperCase(), d.ui_event.label, pct);
  }
  if (d.watch_card) {
    showWatchCard(d.watch_card, 10000);
  } else {
    hideWatchCard();
  }
  if (d.preview_url) {
    simImg.src = d.preview_url + '?t=' + Date.now();
  } else {
    setEmotionFace(d.emotion || 'happy');
  }
  speakAndSubtitle(d.reply);
  refreshState();
}

async function searchGlobe() {
  const q = globeInput.value.trim();
  if (!q) return;
  const info = await (await fetch('/api/dashboard/globe?place=' + encodeURIComponent(q))).json();
  focusGlobe(info);
  showUpperHud('UBICACIÓN 3D', `${info.flag_emoji || ''} ${info.name}`);
}

async function analyzeScreenNow() {
  const q = simInput.value.trim() || '¿Qué ves en mi pantalla?';
  simInput.value = '';
  bezelLed.className = 'bezel-led thinking';
  typewriteReply('Analizando pantalla con Gemini Vision...');
  const d = await (await fetch('/api/dashboard/vision', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({question: q}) })).json();
  typewriteReply(d.reply || 'Listo.');
  simImg.src = '/xiaozhi/faces/happy.gif';
  speakAndSubtitle(d.reply);
}

async function launchMusic() {
  const q = musicQuery.value.trim();
  const svc = musicSvc.value;
  await fetch('/api/dashboard/music', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({service: svc, query: q}) });
  showUpperHud('MÚSICA', `${svc.replace('_',' ').toUpperCase()}: ${q || 'Inicio'}`);
}
async function mediaCtrl(action) {
  await fetch('/api/dashboard/media', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({action}) });
  showUpperHud('MEDIA PC', action.toUpperCase());
}
function toggleLofi() {
  if (!lofiPlaying) {
    lofiAudio.src = 'https://streams.ilovemusic.de/iloveradio17.mp3';
    lofiAudio.volume = (volRange.value / 100) * 0.45;
    lofiAudio.play().catch(()=>{});
    lofiPlaying = true; lofiBtn.textContent = '⏹ Detener Lo-Fi';
    showUpperHud('RADIO LO-FI', 'REPRODUCIENDO');
  } else {
    lofiAudio.pause(); lofiPlaying = false; lofiBtn.textContent = '📻 Radio Lo-Fi Focus';
  }
}

async function changePersonality(p) {
  await fetch('/api/dashboard/personality', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({personality: p}) });
  showUpperHud('PERSONALIDAD', p.toUpperCase());
}
async function saveCustomPersonality() {
  const txt = customPrompt.value.trim();
  if (!txt) return;
  personaSelect.value = 'custom';
  const r = await (await fetch('/api/dashboard/personality', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({personality: 'custom', custom_prompt: txt}) })).json();
  personaMsg.textContent = r.ok ? 'Personalidad guardada.' : 'Error al guardar.';
  showUpperHud('PERSONALIDAD', 'PERSONALIZADA');
}
async function sendPeerDroid() {
  const msg = peerMsg.value.trim();
  if (!msg) return;
  peerMsg.value = '';
  const d = await (await fetch('/api/droid/send', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({message: msg}) })).json();
  showUpperHud('DROIDE A DROIDE', d.ok ? 'ENVIADO' : 'SIN CONEXIÓN');
}

let micRecording = false, micStream = null, micCtx = null, micProc = null, micChunks = [];
let vadSpeaking = false, vadSilenceAt = 0, vadBusy = false;

function encodeWav16k(floatChunks, inRate) {
  let len = 0; for (const c of floatChunks) len += c.length;
  const merged = new Float32Array(len);
  let off = 0; for (const c of floatChunks) { merged.set(c, off); off += c.length; }
  const ratio = inRate / 16000;
  const outLen = Math.max(1, Math.floor(merged.length / ratio));
  const buf = new ArrayBuffer(44 + outLen * 2);
  const v = new DataView(buf);
  const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  ws(0, 'RIFF'); v.setUint32(4, 36 + outLen * 2, true); ws(8, 'WAVE'); ws(12, 'fmt ');
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  ws(36, 'data'); v.setUint32(40, outLen * 2, true);
  for (let i = 0; i < outLen; i++) {
    const s = Math.max(-1, Math.min(1, merged[Math.floor(i * ratio)] || 0));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
  }
  return new Blob([buf], { type: 'audio/wav' });
}

async function flushUtterance(chunks, sampleRate) {
  if (vadBusy || !chunks.length) return;
  vadBusy = true;
  simCaption.textContent = 'TRANSCRIBIENDO...';
  try {
    const wav = encodeWav16k(chunks, sampleRate);
    const res = await fetch('/api/dashboard/stt', { method: 'POST', body: wav });
    const data = await res.json();
    if (data.text && data.text.trim()) {
      simInput.value = data.text.trim();
      await sendSimChat();
    } else if (micRecording) {
      simCaption.textContent = 'ESCUCHANDO...';
    }
  } catch (e) {
    if (micRecording) simCaption.textContent = 'ESCUCHANDO...';
  } finally {
    vadBusy = false;
  }
}

async function toggleMic() {
  const btn = document.getElementById('micBtn');
  if (!micRecording) {
    try {
      micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      micCtx = new (window.AudioContext || window.webkitAudioContext)();
      const src = micCtx.createMediaStreamSource(micStream);
      micProc = micCtx.createScriptProcessor(4096, 1, 1);
      micChunks = []; vadSpeaking = false; vadSilenceAt = 0;
      micProc.onaudioprocess = (e) => {
        if (!micRecording || vadBusy || !simAudio.paused) return;
        const buf = e.inputBuffer.getChannelData(0);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        const now = Date.now();
        if (rms > 0.018) {
          if (!vadSpeaking) {
            vadSpeaking = true;
            simCaption.textContent = 'OYENDO VOZ...';
            setEmotionFace('happy');
          }
          vadSilenceAt = now;
          micChunks.push(new Float32Array(buf));
        } else if (vadSpeaking) {
          micChunks.push(new Float32Array(buf));
          if (now - vadSilenceAt > 850) {
            vadSpeaking = false;
            const utt = micChunks;
            micChunks = [];
            if (utt.length >= 2) {
              flushUtterance(utt, micCtx.sampleRate);
            } else if (micRecording) {
              simCaption.textContent = 'ESCUCHANDO...';
            }
          }
        }
      };
      src.connect(micProc); micProc.connect(micCtx.destination);
      micRecording = true;
      btn.textContent = '⏹'; btn.style.background = '#ff3b5c'; btn.style.color = '#fff';
      simCaption.textContent = 'ESCUCHANDO...';
    } catch (err) {
      alert('No se pudo acceder al micrófono: ' + err.message);
    }
    return;
  }
  micRecording = false; vadSpeaking = false;
  btn.textContent = '🎤'; btn.style.background = ''; btn.style.color = '';
  const sampleRate = micCtx ? micCtx.sampleRate : 48000;
  if (micProc) micProc.disconnect();
  if (micCtx) await micCtx.close();
  if (micStream) micStream.getTracks().forEach(t => t.stop());
  if (micChunks.length >= 2) {
    const utt = micChunks; micChunks = [];
    await flushUtterance(utt, sampleRate);
  } else {
    micChunks = [];
    simCaption.textContent = 'LISTO';
  }
}

async function refreshState() {
  const d = await (await fetch('/api/dashboard/state')).json();
  const badge = document.getElementById('statusBadge');
  badge.className = d.connected ? 'pill online' : 'pill offline';
  badge.innerHTML = `<span class="dot"></span><span>${d.connected ? 'ESP32 en línea' : 'Modo Simulador'}</span>`;
  if (d.virtual_screen) {
    const vs = d.virtual_screen;
    if (vs.brightness !== undefined && document.activeElement !== brightRange) { brightRange.value = vs.brightness; brightVal.textContent = vs.brightness + '%'; }
    if (vs.volume !== undefined && document.activeElement !== volRange) { volRange.value = vs.volume; volVal.textContent = vs.volume + '%'; simAudio.volume = vs.volume / 100; }
    if (vs.ui_event && vs.ui_event_ts > lastUiEventTs) {
      lastUiEventTs = vs.ui_event_ts;
      if (vs.ui_event.kind === 'globe' && typeof vs.ui_event.value === 'object') focusGlobe(vs.ui_event.value);
      const pct = (vs.ui_event.kind === 'volume' || vs.ui_event.kind === 'brightness') ? Number(vs.ui_event.value) : null;
      showUpperHud(vs.ui_event.kind.toUpperCase(), vs.ui_event.label, pct);
    }
  }
  alarmsList.innerHTML = d.alarms.length ? d.alarms.map(a =>
    `<div class="item"><span>[${a.kind}] <b>${a.label}</b><br><small style="color:var(--muted)">${a.trigger_at}</small></span><button class="btn-sm btn-danger" onclick="delAlarm(${a.id}, this)">✕</button></div>`
  ).join('') : '<div class="note">Sin alarmas ni timers.</div>';
  tasksList.innerHTML = d.tasks.length ? d.tasks.map(t =>
    `<div class="item"><span>${t.completed ? '✅' : '⬜'} ${t.title}</span><span><button class="btn-sm" onclick="taskAction(${t.id},'complete', this)">✓</button> <button class="btn-sm btn-danger" onclick="taskAction(${t.id},'delete', this)">✕</button></span></div>`
  ).join('') : '<div class="note">Sin tareas pendientes.</div>';
  notesList.innerHTML = d.notes.length ? d.notes.map(n =>
    `<div class="item"><span><b>${n.title}:</b> ${n.content}</span><button class="btn-sm btn-danger" onclick="delNote(${n.id}, this)">✕</button></div>`
  ).join('') : '<div class="note">Sin notas guardadas.</div>';
}

async function refreshTelemetryAndRates() {
  try { const t = await (await fetch('/api/dashboard/telemetry')).json(); cpuStat.textContent = t.cpu + '%'; ramStat.textContent = t.ram_percent + '%'; batStat.textContent = t.battery !== null ? t.battery + '%' : 'AC'; } catch {}
  try { const m = await (await fetch('/api/dashboard/rates')).json(); usdStat.textContent = '$' + m.usd_mxn; eurStat.textContent = '$' + m.eur_mxn; btcStat.textContent = '$' + m.btc_usd; } catch {}
}

function updatePomoUI() {
  pomoTime.textContent = `${String(Math.floor(pomoRemaining/60)).padStart(2,'0')}:${String(pomoRemaining%60).padStart(2,'0')}`;
  pomoRing.style.strokeDashoffset = 176 * (1 - pomoRemaining / Math.max(1, pomoTotal));
}
function startPomodoro(mins, label) {
  if (pomoInterval) clearInterval(pomoInterval);
  pomoTotal = mins * 60; pomoRemaining = pomoTotal; updatePomoUI();
  showUpperHud('POMODORO', `${mins}m · ${label}`);
  fetch('/api/dashboard/alarm', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({label: `Pomodoro ${label}`, minutes: mins}) }).then(refreshState);
  pomoInterval = setInterval(() => { if (pomoRemaining > 0) { pomoRemaining--; updatePomoUI(); } else { clearInterval(pomoInterval); pomoInterval = null; } }, 1000);
}
function resetPomodoro() { if (pomoInterval) clearInterval(pomoInterval); pomoInterval = null; pomoTotal = 1500; pomoRemaining = 1500; updatePomoUI(); }

async function setSystem(kind, val) { await fetch('/api/dashboard/control', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({kind, value: val}) }); }
async function addTimer() {
  const label = timerLabel.value || 'Temporizador', minutes = parseInt(timerMins.value || '5', 10);
  await fetch('/api/dashboard/alarm', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({label, minutes}) });
  showUpperHud('TEMPORIZADOR', `${minutes}m · ${label}`); timerLabel.value = ''; refreshState();
}
async function delAlarm(id, btn) { btn?.closest('.item')?.classList.add('removing'); await fetch('/api/dashboard/alarm/' + id, { method: 'DELETE' }); setTimeout(refreshState, 220); }
async function addTask() {
  if (!taskTitle.value.trim()) return;
  const title = taskTitle.value.trim();
  await fetch('/api/dashboard/task', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({title}) });
  showUpperHud('NUEVA TAREA', title); taskTitle.value = ''; refreshState();
}
async function taskAction(id, action, btn) { btn?.closest('.item')?.classList.add('removing'); await fetch('/api/dashboard/task/' + id, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({action}) }); setTimeout(refreshState, 220); }
async function addNote() {
  if (!noteContent.value.trim()) return;
  await fetch('/api/dashboard/note', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({title: noteTitle.value || 'Nota', content: noteContent.value}) });
  showUpperHud('NOTA GUARDADA', noteTitle.value || 'Nota'); noteTitle.value = ''; noteContent.value = ''; refreshState();
}
async function delNote(id, btn) { btn?.closest('.item')?.classList.add('removing'); await fetch('/api/dashboard/note/' + id, { method: 'DELETE' }); setTimeout(refreshState, 220); }

async function loadWeather() {
  const city = cityInput.value || 'Ciudad de Mexico';
  weatherBox.classList.remove('enter'); weatherBox.classList.add('exit');
  const w = await (await fetch('/api/dashboard/weather?city=' + encodeURIComponent(city))).json();
  setTimeout(() => {
    weatherBox.classList.remove('exit');
    weatherCity.textContent = w.city; weatherTemp.textContent = w.temp + '°C';
    weatherDesc.textContent = w.desc; weatherExtra.textContent = `Humedad ${w.humidity}% · Viento ${w.wind} km/h`;
    weatherSvg.innerHTML = `<img src="/xiaozhi/weather_icons/${w.icon || 'sun'}.gif" width="84" height="84" style="border-radius:12px;" alt="${w.desc}">`;
    void weatherBox.offsetWidth; weatherBox.classList.add('enter');
  }, 180);
}
function onProviderChange() {
  const p = cfgProvider.value;
  if (p === 'gemini') cfgModel.value = 'gemini-3.1-flash-lite';
  if (p === 'openai') cfgModel.value = 'gpt-4o-mini';
  if (p === 'groq') cfgModel.value = 'openai/gpt-oss-20b';
  if (p === 'ollama') cfgModel.value = 'qwen2.5:7b';
}
function onTtsModeChange() {
  robotVoiceBox.style.display = cfgTtsMode.value === 'piper_local' ? 'block' : 'none';
}
function testDroidVoice() {
  const qs = new URLSearchParams({
    text: 'Sistemas de Volt en línea. Todo listo.',
    tts_mode: cfgTtsMode.value,
    robot_pitch: cfgRobotPitch.value,
    robot_freq: cfgRobotFreq.value,
    robot_mix: (Number(cfgRobotMix.value) / 100).toFixed(2),
    rate: cfgRate.value,
    voice: cfgVoice.value,
    t: Date.now()
  });
  simAudio.src = '/api/dashboard/simulate/tts?' + qs.toString();
  simAudio.play().catch(() => {});
}
async function loadConfig() {
  const c = await (await fetch('/api/dashboard/config')).json();
  if (c.provider) cfgProvider.value = c.provider;
  cfgModel.value = c.model_name || 'openai/gpt-oss-20b'; modelPill.textContent = cfgModel.value;
  if (c.tts_mode) cfgTtsMode.value = c.tts_mode;
  cfgRobotPitch.value = c.robot_pitch ?? 1.22; pitchVal.textContent = Number(cfgRobotPitch.value).toFixed(2) + 'x';
  cfgRobotFreq.value = c.robot_freq ?? 160; freqVal.textContent = cfgRobotFreq.value + ' Hz';
  cfgRobotMix.value = c.robot_mix ?? 22; mixVal.textContent = cfgRobotMix.value + '%';
  onTtsModeChange();
  if (c.custom_prompt) customPrompt.value = c.custom_prompt;
  if (c.personality) personaSelect.value = c.personality;
  cfgVoice.value = c.voice || 'es-MX-DaliaNeural'; cfgRate.value = c.rate ?? 25;
  rateVal.textContent = (cfgRate.value >= 0 ? '+' : '') + cfgRate.value + '%';
  cfgPeerUrl.value = c.peer_droid_url || ''; cfgTgChat.value = c.telegram_chat_id || '';
}
async function saveConfig() {
  const d = await (await fetch('/api/dashboard/config', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      provider: cfgProvider.value, model_name: cfgModel.value, api_key: cfgApiKey.value,
      tts_mode: cfgTtsMode.value, robot_pitch: Number(cfgRobotPitch.value), robot_freq: Number(cfgRobotFreq.value), robot_mix: Number(cfgRobotMix.value) / 100,
      voice: cfgVoice.value, rate: cfgRate.value,
      peer_droid_url: cfgPeerUrl.value, telegram_bot_token: cfgTgToken.value, telegram_chat_id: cfgTgChat.value
    })
  })).json();
  if (d.ok) { modelPill.textContent = cfgModel.value; }
  cfgMsg.textContent = d.ok ? 'Guardado y aplicado.' : 'Error al guardar.';
  cfgApiKey.value = ''; cfgTgToken.value = '';
}

refreshState(); loadWeather(); loadConfig(); refreshTelemetryAndRates();
setInterval(refreshState, 4000);
setInterval(refreshTelemetryAndRates, 5000);
</script>
</body>
</html>
"""


class DashboardHandler:
    def __init__(self, config: dict):
        self.config = config
        self.active_personality = "droide"
        self.chat_history = []

    async def handle_index(self, request):
        return web.Response(
            text=DASHBOARD_HTML,
            content_type="text/html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )

    async def handle_state(self, request):
        conns = assistant_runtime.get_active_connections()
        conn = next(iter(conns.values()), None)
        dev_id = (getattr(conn, "headers", None) or {}).get("device-id") if conn else None
        now = time.time()
        if conn is not None:
            self._last_device_id = dev_id or getattr(self, "_last_device_id", None) or "esp32"
            self._last_device_ts = now
        recent = (now - getattr(self, "_last_device_ts", 0)) < 600
        is_connected = (conn is not None) or recent
        return web.json_response(
            {
                "connected": is_connected,
                "device_id": dev_id or (getattr(self, "_last_device_id", None) if recent else None),
                "virtual_screen": assistant_runtime.get_virtual_screen(),
                "alarms": assistant_db.list_pending_alarms_timers(),
                "tasks": assistant_db.list_tasks(include_completed=False),
                "notes": assistant_db.list_notes(),
            }
        )

    async def handle_telemetry(self, request):
        bat = None
        try:
            b = psutil.sensors_battery()
            if b:
                bat = int(b.percent)
        except Exception:
            pass
        return web.json_response({"cpu": int(psutil.cpu_percent(interval=None)), "ram_percent": int(psutil.virtual_memory().percent), "battery": bat})

    async def handle_rates(self, request):
        return web.json_response(await fetch_exchange_rates())

    async def handle_globe(self, request):
        return web.json_response(await locate_country_or_place(request.query.get("place", "México")))

    async def handle_music(self, request):
        data = await request.json()
        url = open_music_service(data.get("service", "spotify"), data.get("query", ""))
        return web.json_response({"ok": True, "url": url})

    async def handle_media(self, request):
        data = await request.json()
        return web.json_response({"ok": press_media_key(data.get("action", "play_pause"))})

    async def handle_personality(self, request):
        data = await request.json()
        p = data.get("personality", "droide")
        custom_txt = str(data.get("custom_prompt", "")).strip()
        if custom_txt:
            self.active_personality = "custom"
            self.config["prompt"] = custom_txt
            yaml = YAML()
            yaml.preserve_quotes = True
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = yaml.load(f) or {}
            cfg["prompt"] = custom_txt
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                yaml.dump(cfg, f)
        elif p in PERSONALITIES or p == "custom":
            self.active_personality = p
        return web.json_response({"ok": True, "personality": self.active_personality})

    async def handle_vision(self, request):
        data = await request.json()
        question = data.get("question", "¿Qué ves en mi pantalla?")
        llm_name = self.config.get("selected_module", {}).get("LLM", "GeminiLLM")
        llm_cfg = self.config.get("LLM", {}).get(llm_name, {})
        shot = ImageGrab.grab()
        shot.thumbnail((1280, 720))
        buf = io.BytesIO()
        shot.convert("RGB").save(buf, format="JPEG", quality=75)
        reply = await asyncio.to_thread(
            analyze_image_bytes,
            buf.getvalue(),
            question,
            llm_cfg.get("api_key", ""),
            llm_cfg.get("base_url"),
            llm_cfg.get("model_name", "gemini-3.1-flash-lite"),
        )
        return web.json_response({"reply": reply})

    async def handle_droid_send(self, request):
        data = await request.json()
        msg = data.get("message", "")
        target = self.config.get("integrations", {}).get("peer_droid_url", "")
        if not target or not msg:
            return web.json_response({"ok": False})
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.post(f"{target.rstrip('/')}/api/droid/receive", json={"message": msg, "emotion": "happy"})
                return web.json_response({"ok": r.status_code == 200})
        except Exception:
            return web.json_response({"ok": False})

    async def handle_droid_receive(self, request):
        data = await request.json()
        msg = str(data.get("message", ""))
        emo = str(data.get("emotion", "happy"))
        assistant_runtime.set_virtual_emotion(emo)
        assistant_runtime.trigger_virtual_event("droide", msg, msg)
        conn = assistant_runtime.get_primary_connection()
        if conn and getattr(conn, "tts", None):
            from core.providers.tts.dto.dto import ContentType, TTSMessageDTO, SentenceType
            sid = str(uuid.uuid4().hex)
            conn.sentence_id = sid
            conn.tts.tts_text_queue.put(TTSMessageDTO(sentence_id=sid, sentence_type=SentenceType.FIRST, content_type=ContentType.TEXT, content_detail=msg))
            conn.tts.tts_text_queue.put(TTSMessageDTO(sentence_id=sid, sentence_type=SentenceType.LAST, content_type=ContentType.TEXT, content_detail=""))
        return web.json_response({"ok": True})

    async def _call_esp32_tool(self, conn, tool_name: str, args: dict):
        if not conn or not getattr(conn, "mcp_client", None):
            return False, "ESP32 sin cliente MCP"
        try:
            running_loop = asyncio.get_running_loop()
            coro = call_mcp_tool(conn, conn.mcp_client, tool_name, json.dumps(args))
            if getattr(conn, "loop", None) is None or conn.loop is running_loop:
                await coro
            else:
                await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, conn.loop))
            _log_chat("ESP32_MCP", tool_name, "hardware", json.dumps(args))
            return True, None
        except Exception as exc:
            _log_error(f"esp32_mcp {tool_name}", exc)
            return False, str(exc)

    async def handle_watch_card(self, request):
        wc = await request.json()
        conn = assistant_runtime.get_primary_connection()
        port = int(self.config.get("server", {}).get("http_port", 8003))
        if conn:
            await push_watch_card_to_esp32(conn, port, wc)
        return web.json_response({"ok": True, "esp32_connected": conn is not None})

    async def handle_control(self, request):
        data = await request.json()
        kind, val = data.get("kind"), data.get("value")
        if kind not in ("volume", "brightness", "theme", "eye_style", "led_color"):
            return web.json_response({"ok": False}, status=400)
        if kind in ("volume", "brightness"):
            label = f"{val}%"
            assistant_runtime.set_virtual_setting(kind, int(val), label)
        elif kind == "theme":
            label = "CLARO" if str(val) == "light" else "CYBERPUNK"
            assistant_runtime.set_virtual_setting(kind, str(val), label)
        tool_map = {
            "volume": ("self.audio_speaker.set_volume", {"volume": int(val) if kind == "volume" else 0}),
            "brightness": ("self.screen.set_brightness", {"brightness": int(val) if kind == "brightness" else 0}),
            "theme": ("self.screen.set_theme", {"theme": str(val)}),
            "eye_style": ("self.screen.set_eye_style", {"style": str(val)}),
            "led_color": ("self.screen.set_led_color", {"color": str(val)}),
        }
        tname, args = tool_map[kind]
        assistant_runtime.set_pending_control(kind, tname, args)
        conn = assistant_runtime.get_primary_connection()
        esp32_sent, esp32_err = False, None
        if conn and getattr(conn, "mcp_client", None):
            esp32_sent, esp32_err = await self._call_esp32_tool(conn, tname, args)
        return web.json_response({"ok": True, "esp32_connected": conn is not None, "esp32_sent": esp32_sent, "esp32_error": esp32_err, "queued": not esp32_sent})

    async def handle_emotion(self, request):
        data = await request.json()
        emo = data.get("emotion", "neutral")
        assistant_runtime.set_virtual_emotion(emo)
        conn = assistant_runtime.get_primary_connection()
        if conn:
            running_loop = asyncio.get_running_loop()
            coro = assistant_runtime.send_emotion(conn, emo, data.get("emoji", ""))
            if getattr(conn, "loop", None) is None or conn.loop is running_loop:
                await coro
            else:
                await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, conn.loop))
        return web.json_response({"ok": True})

    async def handle_add_alarm(self, request):
        data = await request.json()
        mins = max(1, int(data.get("minutes", 5)))
        label = str(data.get("label", "Temporizador"))
        assistant_db.add_alarm_timer("timer", label, datetime.now() + timedelta(minutes=mins))
        assistant_runtime.trigger_virtual_event("timer", mins, f"{mins}m · {label}")
        return web.json_response({"ok": True})

    async def handle_del_alarm(self, request):
        assistant_db.cancel_alarm_timer(item_id=int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def handle_add_task(self, request):
        data = await request.json()
        title = str(data.get("title", "")).strip()
        if title:
            assistant_db.add_task(title)
            assistant_runtime.trigger_virtual_event("tarea", title, title)
        return web.json_response({"ok": True})

    async def handle_task_action(self, request):
        data = await request.json()
        assistant_db.update_task(task_id=int(request.match_info["id"]), action=data.get("action", "complete"))
        return web.json_response({"ok": True})

    async def handle_add_note(self, request):
        data = await request.json()
        content = str(data.get("content", "")).strip()
        title = str(data.get("title", "Nota")).strip()
        if content:
            assistant_db.add_note(title, content)
            assistant_runtime.trigger_virtual_event("nota", title, title)
        return web.json_response({"ok": True})

    async def handle_del_note(self, request):
        assistant_db.delete_note(int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def handle_weather(self, request):
        return web.json_response(await fetch_weather(request.query.get("city", "Ciudad de Mexico")))

    async def handle_weather_show(self, request):
        data = await request.json()
        w = await fetch_weather(data.get("city", "Ciudad de Mexico"))
        fname = f"weather_{uuid.uuid4().hex[:8]}.png"
        render_weather_card_png(w, os.path.join(IMAGES_DIR, fname))
        port = int(self.config.get("server", {}).get("http_port", 8003))
        preview_rel = f"/xiaozhi/images/{fname}"
        assistant_runtime.set_virtual_preview(preview_rel)
        conn = assistant_runtime.get_primary_connection()
        if conn and getattr(conn, "mcp_client", None):
            url = f"http://{_get_local_ip()}:{port}{preview_rel}"
            await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(call_mcp_tool(conn, conn.mcp_client, "self.screen.preview_image", json.dumps({"url": url})), conn.loop))
        return web.json_response({"ok": True, "preview_url": preview_rel})

    async def handle_get_config(self, request):
        llm_name = self.config.get("selected_module", {}).get("LLM", "GeminiLLM")
        llm_cfg = self.config.get("LLM", {}).get(llm_name, {})
        base_url = llm_cfg.get("base_url", "")
        if "groq.com" in base_url:
            provider = "groq"
        elif "api.openai.com" in base_url:
            provider = "openai"
        elif "11434" in base_url:
            provider = "ollama"
        else:
            provider = "gemini"
        tts_name = self.config.get("selected_module", {}).get("TTS", "PiperTTS")
        tts_cfg = self.config.get("TTS", {}).get(tts_name, {})
        piper_cfg = self.config.get("TTS", {}).get("PiperTTS", {})
        edge_cfg = self.config.get("TTS", {}).get("EdgeTTS", {})
        tts_mode = "piper_local" if tts_cfg.get("type") == "piper_local" else "edge"
        integ = self.config.get("integrations", {})
        return web.json_response(
            {
                "provider": provider,
                "model_name": llm_cfg.get("model_name", "openai/gpt-oss-20b"),
                "tts_mode": tts_mode,
                "robot_pitch": float(piper_cfg.get("robot_pitch", 1.22)),
                "robot_freq": int(float(piper_cfg.get("robot_freq", 160.0))),
                "robot_mix": int(round(float(piper_cfg.get("robot_mix", 0.22)) * 100)),
                "personality": self.active_personality,
                "custom_prompt": self.config.get("prompt", ""),
                "voice": edge_cfg.get("voice", "es-MX-DaliaNeural"),
                "rate": int(edge_cfg.get("rate", 25) or 0),
                "peer_droid_url": integ.get("peer_droid_url", ""),
                "telegram_chat_id": integ.get("telegram_chat_id", ""),
            }
        )

    async def handle_save_config(self, request):
        data = await request.json()
        yaml = YAML()
        yaml.preserve_quotes = True
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.load(f) or {}

        provider = data.get("provider", "gemini")
        base_urls = {
            "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "openai": "https://api.openai.com/v1",
            "groq": "https://api.groq.com/openai/v1",
            "ollama": "http://localhost:11434/v1",
        }
        llm_name = cfg.get("selected_module", {}).get("LLM", "GeminiLLM")
        llm_block = cfg.setdefault("LLM", {}).setdefault(llm_name, {})
        llm_block["type"] = "openai"
        llm_block["base_url"] = base_urls.get(provider, base_urls["gemini"])
        if data.get("model_name"):
            llm_block["model_name"] = data["model_name"]
        if data.get("api_key"):
            llm_block["api_key"] = data["api_key"]
        if data.get("voice"):
            cfg.setdefault("TTS", {}).setdefault("EdgeTTS", {})["voice"] = data["voice"]
        if data.get("rate") is not None:
            rate_val = int(data["rate"])
            cfg.setdefault("TTS", {}).setdefault("EdgeTTS", {})["rate"] = str(rate_val)
            # Mapear velocidad (-20..60) a length_scale (1.1..0.72) para Piper
            length_scale = round(max(0.65, min(1.25, 1.0 - (rate_val * 0.0045))), 2)
            cfg.setdefault("TTS", {}).setdefault("PiperTTS", {})["length_scale"] = length_scale
        if data.get("tts_mode") in ("piper_local", "edge"):
            cfg.setdefault("selected_module", {})["TTS"] = (
                "PiperTTS" if data["tts_mode"] == "piper_local" else "EdgeTTS"
            )
        if data.get("robot_pitch") is not None:
            cfg.setdefault("TTS", {}).setdefault("PiperTTS", {})["robot_pitch"] = float(data["robot_pitch"])
        if data.get("robot_freq") is not None:
            cfg.setdefault("TTS", {}).setdefault("PiperTTS", {})["robot_freq"] = float(data["robot_freq"])
        if data.get("robot_mix") is not None:
            cfg.setdefault("TTS", {}).setdefault("PiperTTS", {})["robot_mix"] = float(data["robot_mix"])

        integ = cfg.setdefault("integrations", {})
        if data.get("peer_droid_url") is not None:
            integ["peer_droid_url"] = data["peer_droid_url"]
        if data.get("telegram_bot_token"):
            integ["telegram_bot_token"] = data["telegram_bot_token"]
        if data.get("telegram_chat_id") is not None:
            integ["telegram_chat_id"] = data["telegram_chat_id"]

        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            yaml.dump(cfg, f)

        # Aplicar en memoria al instante sin reiniciar
        self.config["selected_module"] = dict(cfg.get("selected_module", {}))
        self.config["LLM"] = dict(cfg.get("LLM", {}))
        self.config["TTS"] = dict(cfg.get("TTS", {}))
        self.config["integrations"] = dict(cfg.get("integrations", {}))
        self._piper_tts = None
        return web.json_response({"ok": True})

    async def handle_simulate_tts(self, request):
        text = _clean_speech_text(request.query.get("text", ""))
        if not text:
            return web.Response(status=400)
        try:
            tts_name = self.config.get("selected_module", {}).get("TTS", "PiperTTS")
            tts_cfg = dict(self.config.get("TTS", {}).get(tts_name, {}))
            req_mode = request.query.get("tts_mode")
            use_piper = (req_mode == "piper_local") if req_mode else (tts_cfg.get("type") == "piper_local")
            if use_piper and self.active_personality != "english_tutor":
                piper_cfg = dict(self.config.get("TTS", {}).get("PiperTTS", {}))
                if request.query.get("robot_pitch"):
                    piper_cfg["robot_pitch"] = float(request.query["robot_pitch"])
                if request.query.get("robot_freq"):
                    piper_cfg["robot_freq"] = float(request.query["robot_freq"])
                if request.query.get("robot_mix"):
                    piper_cfg["robot_mix"] = float(request.query["robot_mix"])
                if request.query.get("rate"):
                    r = int(request.query["rate"])
                    piper_cfg["length_scale"] = round(max(0.65, min(1.25, 1.0 - (r * 0.0045))), 2)
                if not hasattr(self, "_piper_tts") or self._piper_tts is None:
                    from core.providers.tts.piper_local import TTSProvider as PiperProvider
                    self._piper_tts = PiperProvider(piper_cfg, True)
                else:
                    self._piper_tts.robot_pitch = float(piper_cfg.get("robot_pitch", 1.22))
                    self._piper_tts.robot_freq = float(piper_cfg.get("robot_freq", 160.0))
                    self._piper_tts.robot_mix = float(piper_cfg.get("robot_mix", 0.22))
                    self._piper_tts.length_scale = float(piper_cfg.get("length_scale", 0.92))
                    from piper_tts.config import SynthesisConfig
                    self._piper_tts.syn_config = SynthesisConfig(length_scale=self._piper_tts.length_scale)
                audio_bytes = await self._piper_tts.text_to_speak(text, None)
                return web.Response(body=audio_bytes, content_type="audio/wav")

            edge_cfg = self.config.get("TTS", {}).get("EdgeTTS", {})
            voice = request.query.get("voice") or edge_cfg.get("voice", "es-MX-DaliaNeural")
            if self.active_personality == "english_tutor":
                voice = "en-US-AriaNeural"
            rate_val = int(request.query.get("rate") or edge_cfg.get("rate", 25) or 0)
            rate_str = f"{rate_val:+}%"
            audio_bytes = b""
            async for chunk in edge_tts.Communicate(text, voice, rate=rate_str).stream():
                if chunk["type"] == "audio":
                    audio_bytes += chunk["data"]
            return web.Response(body=audio_bytes, content_type="audio/mpeg")
        except Exception as exc:
            _log_error("simulate_tts", exc)
            return web.Response(status=500, text=str(exc))

    async def handle_logs(self, request):
        flt = request.query.get("filter", "all")
        sel = self.config.get("selected_module", {})
        llm_name = sel.get("LLM", "GroqLLM")
        tts_name = sel.get("TTS", "PiperTTS")
        asr_name = sel.get("ASR", "VoskASR")
        llm_cfg = self.config.get("LLM", {}).get(llm_name, {})
        tts_cfg = self.config.get("TTS", {}).get(tts_name, {})

        def _tail(path, n=80):
            if not os.path.exists(path):
                return ""
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.read().splitlines()
                return "\n".join(lines[-n:])
            except Exception as e:
                return f"Error leyendo {path}: {e}"

        parts = []
        if flt in ("all", "chat"):
            c = _tail(CHAT_LOG_PATH, 60)
            parts.append("=== CHAT / IA ===\n" + (c or "(sin registros aún)"))
        if flt in ("all", "errors"):
            e = _tail(ERROR_LOG_PATH, 60)
            se = _tail(os.path.join(LOGS_DIR, "server_err.log"), 40)
            parts.append("=== ERRORES VOLT ===\n" + (e or "(sin errores)"))
            if se:
                parts.append("=== STDERR SERVIDOR ===\n" + se)
        if flt in ("all", "server"):
            sl = _tail(os.path.join(BASE_DIR, "tmp", "server.log"), 70)
            so = _tail(os.path.join(LOGS_DIR, "server_out.log"), 50)
            parts.append("=== SERVER.LOG (ASR / ESP32 / TTS) ===\n" + (sl or so or "(sin registros aún)"))

        return web.json_response(
            {
                "pid": os.getpid(),
                "llm": llm_name,
                "model": llm_cfg.get("model_name", ""),
                "tts": tts_name,
                "language": tts_cfg.get("language", "N/A"),
                "asr": asr_name,
                "logs": "\n\n".join(parts),
            }
        )

    async def handle_stt(self, request):
        try:
            wav_bytes = await request.read()
            if len(wav_bytes) <= 44:
                return web.json_response({"text": ""})
            import json as _json, vosk as _vosk
            if not hasattr(self, "_vosk_model") or self._vosk_model is None:
                asr_name = self.config.get("selected_module", {}).get("ASR", "VoskASR")
                model_path = self.config.get("ASR", {}).get(asr_name, {}).get("model_path", "models/vosk-model-small-es-0.42")
                self._vosk_model = _vosk.Model(model_path)
            rec = _vosk.KaldiRecognizer(self._vosk_model, 16000)
            pcm = wav_bytes[44:]
            text = ""
            for i in range(0, len(pcm), 4000):
                if rec.AcceptWaveform(pcm[i:i + 4000]):
                    text += _json.loads(rec.Result()).get("text", "") + " "
            text += _json.loads(rec.FinalResult()).get("text", "")
            return web.json_response({"text": text.strip()})
        except Exception as exc:
            _log_error("stt", exc)
            return web.json_response({"text": "", "error": str(exc)}, status=500)

    async def handle_simulate_chat(self, request):
        t0 = time.perf_counter()
        data = await request.json()
        text = str(data.get("text", "")).strip()
        if not text:
            return web.json_response({"error": "Texto vacío"}, status=400)

        p_key = data.get("personality") or self.active_personality
        if p_key in PERSONALITIES:
            self.active_personality = p_key

        llm_name = self.config.get("selected_module", {}).get("LLM", "GeminiLLM")
        llm_cfg = self.config.get("LLM", {}).get(llm_name, {})
        api_key = llm_cfg.get("api_key", "")
        base_url = llm_cfg.get("base_url")
        model_name = llm_cfg.get("model_name", "gemini-3.1-flash-lite")

        tools = [
            {"type": "function", "function": {"name": "locate_on_globe", "description": "Ubica un país o ciudad en el globo 3D con zoom, pin y bandera", "parameters": {"type": "object", "properties": {"place": {"type": "string"}}, "required": ["place"]}}},
            {"type": "function", "function": {"name": "play_music", "description": "Abre o reproduce música en Spotify, YouTube Music o Apple Music", "parameters": {"type": "object", "properties": {"service": {"type": "string", "enum": ["spotify", "youtube_music", "apple_music"]}, "query": {"type": "string"}}, "required": ["service"]}}},
            {"type": "function", "function": {"name": "pc_media", "description": "Control multimedia de Windows (play_pause, next, prev, volume_mute)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]}}},
            {"type": "function", "function": {"name": "open_app", "description": "Abre una app en la PC (spotify, youtube music, apple music, vs code, calculadora, chrome)", "parameters": {"type": "object", "properties": {"app_name": {"type": "string"}}, "required": ["app_name"]}}},
            {"type": "function", "function": {"name": "set_volume", "description": "Cambia el volumen (0-100)", "parameters": {"type": "object", "properties": {"volume": {"type": "integer"}}, "required": ["volume"]}}},
            {"type": "function", "function": {"name": "set_brightness", "description": "Cambia el brillo (15-100)", "parameters": {"type": "object", "properties": {"brightness": {"type": "integer"}}, "required": ["brightness"]}}},
            {"type": "function", "function": {"name": "add_task", "description": "Agrega una tarea", "parameters": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}}},
            {"type": "function", "function": {"name": "add_note", "description": "Guarda una nota rápida", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "content": {"type": "string"}}, "required": ["content"]}}},
            {"type": "function", "function": {"name": "set_timer", "description": "Crea un temporizador en minutos", "parameters": {"type": "object", "properties": {"label": {"type": "string"}, "minutes": {"type": "integer"}}, "required": ["label", "minutes"]}}},
            {"type": "function", "function": {"name": "get_exchange_rates", "description": "Consulta dólar USD/MXN, euro y bitcoin", "parameters": {"type": "object", "properties": {}, "required": []}}},
            {"type": "function", "function": {"name": "get_daily_briefing", "description": "Da un briefing del día con clima, tareas y alarmas", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": []}}},
            {"type": "function", "function": {"name": "show_weather", "description": "Muestra tarjeta visual del clima en pantalla", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": []}}},
            {"type": "function", "function": {"name": "show_image", "description": "Busca una imagen en internet y la muestra en la pantalla del robot", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
            {"type": "function", "function": {"name": "open_image_search_browser", "description": "Abre el navegador de la PC buscando imágenes de un tema", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
            {"type": "function", "function": {"name": "show_clock", "description": "Muestra la hora y fecha actual estilo Apple Watch en pantalla", "parameters": {"type": "object", "properties": {}, "required": []}}},
            {"type": "function", "function": {"name": "get_pc_stats", "description": "Muestra uso de CPU, RAM y batería de la PC con anillos de actividad", "parameters": {"type": "object", "properties": {}, "required": []}}},
            {"type": "function", "function": {"name": "start_pomodoro", "description": "Inicia una sesión Pomodoro de enfoque o descanso", "parameters": {"type": "object", "properties": {"minutes": {"type": "integer"}, "label": {"type": "string"}}, "required": []}}},
            {"type": "function", "function": {"name": "calculate", "description": "Calcula operaciones matemáticas básicas", "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}},
            {"type": "function", "function": {"name": "list_tasks", "description": "Muestra la lista de tareas pendientes en pantalla", "parameters": {"type": "object", "properties": {}, "required": []}}},
            {"type": "function", "function": {"name": "remember_fact", "description": "Guarda un dato importante del usuario en memoria permanente (nombre, gustos, ciudad, etc.)", "parameters": {"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}}},
        ]

        preview_url = None
        ui_event = None
        globe_info = None
        watch_card = None
        reply = ""
        emotion = "happy"
        try:
            m_name = re.search(r"\b(?:me llamo|mi nombre es)\s+([A-ZÁÉÍÓÚÜÑa-záéíóúüñ]{2,25})", text, re.IGNORECASE)
            if m_name:
                assistant_db.set_memory("nombre", m_name.group(1).strip().capitalize())

            client = _get_llm_client(api_key, base_url)
            if self.active_personality == "custom" and self.config.get("prompt"):
                sys_prompt = str(self.config.get("prompt")) + " RESPONDE SIEMPRE EN ESPAÑOL. Nunca uses markdown, asteriscos ni emojis."
            else:
                sys_prompt = PERSONALITIES.get(self.active_personality, PERSONALITIES["droide"])
                if self.active_personality != "english_tutor":
                    sys_prompt += " RESPONDE SIEMPRE EN ESPAÑOL. PROHIBIDO usar chino u otros idiomas."

            mems = assistant_db.list_memories()
            if mems:
                mem_str = "; ".join(f"{m['key']}: {m['value']}" for m in mems)
                sys_prompt += f" Memoria permanente del usuario -> {mem_str}."

            messages = [{"role": "system", "content": sys_prompt}]
            messages.extend(self.chat_history[-10:])
            messages.append({"role": "user", "content": text})
            fallback_models = [model_name]
            if "groq.com" in (base_url or ""):
                for fm in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "allam-2-7b"):
                    if fm not in fallback_models:
                        fallback_models.append(fm)
            resp = None
            last_exc = None
            for fm in fallback_models:
                try:
                    ek = {"extra_body": {"reasoning_effort": "low"}} if ("gpt-oss" in fm.lower() or "qwen" in fm.lower()) else {}
                    resp = await asyncio.to_thread(
                        lambda m=fm, ex=ek: client.chat.completions.create(model=m, messages=messages, tools=tools, max_tokens=200, **ex)
                    )
                    model_name = fm
                    break
                except Exception as e429:
                    last_exc = e429
                    if "429" in str(e429) or "rate_limit" in str(e429).lower():
                        continue
                    raise
            if resp is None and last_exc:
                raise last_exc
            msg = resp.choices[0].message
            if msg.tool_calls:
                tc = msg.tool_calls[0]
                args = json.loads(tc.function.arguments or "{}")
                fn = tc.function.name
                if fn == "locate_on_globe":
                    globe_info = await locate_country_or_place(args.get("place", text))
                    ui_event = {"kind": "globo 3d", "value": globe_info, "label": f"{globe_info['flag_emoji']} {globe_info['name']}"}
                    watch_card = {"kind": "globe", "flag": globe_info.get("flag_emoji", "🌍"), "name": globe_info["name"], "coords": f"{globe_info['lat']:.2f}, {globe_info['lng']:.2f}"}
                    cap = f" Su capital es {globe_info['capital']}." if globe_info.get("capital") else ""
                    reply = f"Aquí está {globe_info['name']} en el globo 3D.{cap}"
                elif fn == "play_music":
                    svc = args.get("service", "spotify")
                    q = args.get("query", "")
                    open_music_service(svc, q)
                    ui_event = {"kind": "música", "value": q, "label": f"{svc}: {q or 'Inicio'}"}
                    watch_card = {"kind": "music", "track": q or "Música", "service": svc.replace("_", " ").title()}
                    reply = f"Abriendo {q or 'música'} en {svc.replace('_', ' ')}."
                elif fn == "pc_media":
                    act = args.get("action", "play_pause")
                    press_media_key(act)
                    ui_event = {"kind": "media", "value": act, "label": act.upper()}
                    reply = "Control multimedia ejecutado."
                elif fn == "open_app":
                    app = args.get("app_name", "")
                    reply = open_pc_app(app)
                    ui_event = {"kind": "app pc", "value": app, "label": app.upper()}
                elif fn == "set_volume":
                    v = max(0, min(100, int(args.get("volume", 65))))
                    assistant_runtime.set_virtual_setting("volume", v, f"{v}%")
                    ui_event = {"kind": "volume", "value": v, "label": f"{v}%"}
                    reply = f"Volumen ajustado al {v} por ciento."
                elif fn == "set_brightness":
                    b = max(15, min(100, int(args.get("brightness", 85))))
                    assistant_runtime.set_virtual_setting("brightness", b, f"{b}%")
                    ui_event = {"kind": "brightness", "value": b, "label": f"{b}%"}
                    reply = f"Brillo de pantalla al {b} por ciento."
                elif fn == "add_task":
                    title = args.get("title", text)
                    assistant_db.add_task(title)
                    assistant_runtime.trigger_virtual_event("tarea", title, title)
                    ui_event = {"kind": "tarea", "value": title, "label": title}
                    reply = f"Tarea agregada: {title}."
                elif fn == "add_note":
                    title, content = args.get("title", "Nota"), args.get("content", text)
                    assistant_db.add_note(title, content)
                    assistant_runtime.trigger_virtual_event("nota", title, title)
                    ui_event = {"kind": "nota", "value": title, "label": title}
                    reply = f"Nota '{title}' guardada."
                elif fn == "set_timer":
                    mins = max(1, int(args.get("minutes", 1)))
                    label = args.get("label", "Timer")
                    assistant_db.add_alarm_timer("timer", label, datetime.now() + timedelta(minutes=mins))
                    assistant_runtime.trigger_virtual_event("timer", mins, f"{mins}m · {label}")
                    ui_event = {"kind": "timer", "value": mins, "label": f"{mins}m · {label}"}
                    watch_card = {"kind": "timer", "minutes": mins, "label": label}
                    reply = f"Temporizador de {mins} minutos para {label}."
                elif fn == "get_exchange_rates":
                    r = await fetch_exchange_rates()
                    watch_card = {"kind": "rates", "usd": r["usd_mxn"], "eur": r["eur_mxn"], "btc": r["btc_usd"]}
                    reply = f"El dólar está en {r['usd_mxn']} pesos, el euro en {r['eur_mxn']} pesos y Bitcoin en {r['btc_usd']} dólares."
                elif fn == "get_daily_briefing":
                    w = await fetch_weather(args.get("city", "Ciudad de Mexico"))
                    tasks = assistant_db.list_tasks(include_completed=False)
                    alarms = assistant_db.list_pending_alarms_timers()
                    watch_card = {"kind": "weather", "city": w["city"], "temp": w["temp"], "desc": w["desc"], "icon": w.get("icon", "sun"), "humidity": w.get("humidity", "--")}
                    reply = f"En {w['city']} estamos a {w['temp']}°C con {w['desc'].lower()}. Tienes {len(tasks)} tareas pendientes y {len(alarms)} alarmas activas."
                elif fn == "show_weather":
                    w = await fetch_weather(args.get("city", "Ciudad de Mexico"))
                    fname = f"weather_{uuid.uuid4().hex[:8]}.png"
                    render_weather_card_png(w, os.path.join(IMAGES_DIR, fname))
                    preview_url = f"/xiaozhi/images/{fname}"
                    watch_card = {"kind": "weather", "city": w["city"], "temp": w["temp"], "desc": w["desc"], "icon": w.get("icon", "sun"), "humidity": w.get("humidity", "--")}
                    reply = f"En {w['city']} estamos a {w['temp']}°C, {w['desc']}."
                elif fn == "show_image":
                    q = args.get("query", text)
                    fname = await fast_fetch_image(q)
                    preview_url = f"/xiaozhi/images/{fname}" if fname else None
                    reply = f"Mostrando imagen de {q} en pantalla." if preview_url else f"No encontré imagen rápida para {q}."
                elif fn == "open_image_search_browser":
                    q = args.get("query", text)
                    import urllib.parse, webbrowser
                    await asyncio.to_thread(webbrowser.open, "https://www.google.com/search?tbm=isch&q=" + urllib.parse.quote(q))
                    reply = f"Abrí la búsqueda de imágenes de {q} en tu navegador."
                elif fn == "show_clock":
                    now = datetime.now()
                    watch_card = {"kind": "clock"}
                    reply = f"Son las {now.strftime('%H:%M')}."
                elif fn == "get_pc_stats":
                    cpu = int(round(psutil.cpu_percent(interval=0.1)))
                    ram = int(round(psutil.virtual_memory().percent))
                    bat = psutil.sensors_battery()
                    bat_pct = int(bat.percent) if bat else 100
                    bat_lbl = f"{bat_pct}%" if bat else "AC"
                    watch_card = {"kind": "pc_stats", "cpu": cpu, "ram": ram, "bat": bat_pct, "bat_label": bat_lbl}
                    reply = f"Tu PC está al {cpu} por ciento de CPU y {ram} por ciento de memoria RAM."
                elif fn == "start_pomodoro":
                    mins = max(1, int(args.get("minutes", 25)))
                    label = args.get("label", "Enfoque")
                    watch_card = {"kind": "timer", "minutes": mins, "label": label}
                    reply = f"Pomodoro de {mins} minutos iniciado para {label}."
                elif fn == "calculate":
                    expr = str(args.get("expression", "")).strip()
                    safe_expr = re.sub(r"[^0-9+\-*/().\s]", "", expr)
                    res_val = eval(safe_expr, {"__builtins__": {}}, {}) if safe_expr else "Error"
                    if isinstance(res_val, float):
                        res_val = round(res_val, 4)
                    watch_card = {"kind": "calc", "expr": safe_expr, "result": str(res_val)}
                    reply = f"El resultado es {res_val}."
                elif fn == "list_tasks":
                    tasks = assistant_db.list_tasks(include_completed=False)
                    items = [t["title"] for t in tasks]
                    watch_card = {"kind": "tasks", "items": items}
                    reply = f"Tienes {len(items)} tareas pendientes." if items else "No tienes tareas pendientes."
                elif fn == "remember_fact":
                    k = args.get("key", "dato")
                    v = args.get("value", "")
                    assistant_db.set_memory(k, v)
                    reply = f"Anotado en mi memoria: {k} es {v}."
            else:
                reply = msg.content or "Listo."
                low_r = reply.lower()
                if any(w in low_r for w in ("gracias", "de nada", "encanta", "genial", "claro")):
                    emotion = "loving"
                elif "?" in reply or "interesante" in low_r:
                    emotion = "confident"
                else:
                    emotion = "happy"
            if msg.tool_calls:
                fn_used = msg.tool_calls[0].function.name
                if fn_used in ("play_music", "pc_media", "open_app", "locate_on_globe"):
                    emotion = "cool"
                elif fn_used in ("get_exchange_rates", "show_weather", "get_daily_briefing", "get_pc_stats"):
                    emotion = "surprised"
                elif fn_used in ("add_task", "add_note", "set_timer", "start_pomodoro", "show_clock", "calculate", "list_tasks"):
                    emotion = "winking"
            reply = _clean_speech_text(reply) or "Listo."
            _log_chat("DASHBOARD", text, model_name, reply)
            self.chat_history.append({"role": "user", "content": text})
            self.chat_history.append({"role": "assistant", "content": reply})
            if len(self.chat_history) > 12:
                self.chat_history = self.chat_history[-12:]
        except Exception as exc:
            _log_error(f"simulate_chat model={model_name} base_url={base_url}", exc)
            reply = f"Error al consultar el modelo ({model_name}): {exc}"
            emotion = "sad"

        latency_ms = int((time.perf_counter() - t0) * 1000)
        assistant_runtime.set_virtual_emotion(emotion)
        return web.json_response({"reply": reply, "emotion": emotion, "preview_url": preview_url, "ui_event": ui_event, "globe_info": globe_info, "watch_card": watch_card, "latency_ms": latency_ms})
