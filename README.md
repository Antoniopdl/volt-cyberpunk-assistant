# VOLT // Cyberpunk AI Assistant (App de Windows + Widget + ESP32-S3)

Asistente de escritorio estilo droide Cyberpunk con **App nativa de Windows / Modo Widget flotante**, voz local adorable (**Piper TTS**), reconocimiento de voz offline en español (**Vosk**), **Groq / Gemini**, memoria persistente en SQLite y carátulas **240×240 estilo Apple Watch**.

## Características principales
- **App de Windows + Modo Widget (`XIAOZHI_APP.vbs`):** ventana dedicada con barra de carga, 4 pestañas organizadas y modo widget flotante (`◱ Widget`).
- **3 Sets de ojos + Color LED personalizable:**
  - 🤖 **Volt Clásico** (GIFs animados)
  - 💠 **Kyanite LED** (matriz de puntos LED cyberpunk + tema coherente)
  - 🟡 **Visor Cute** (ojos grandes LED estilo visor industrial)
  - Sincronización directa con el firmware del ESP32-S3 (`firmware/xiaozhi-cyberpunk-240x240-v2.bin`).
- **Carátulas Apple Watch 240×240:** Reloj, Anillos de Actividad PC (CPU/RAM/Batería), Clima animado, Pomodoro, Timers, Divisas, Calculadora, Tareas y Globo 3D.
- **Micrófono manos libres:** detección automática de fin de oración (VAD) en la app, sin botones adicionales.
- **Memoria persistente:** recuerda tu nombre, gustos y contexto entre sesiones en SQLite.

## Cómo instalar y abrir en otra PC (Windows 10/11)
1. Clona o descarga este repositorio.
2. Ejecuta **`1_INSTALAR_Y_CONFIGURAR.bat`** (usa `uv` + `requirements-portable.txt`, sin descargas pesadas).
3. Abre **`XIAOZHI_APP.vbs`** (o **`XIAOZHI_APP.bat`**) para iniciar el servidor y la App/Widget.
4. *(Opcional)* Para generar una carpeta 100% portable sin requerir Python en otras PCs, ejecuta **`CREAR_VERSION_PORTABLE.bat`**.

## Firmware ESP32-S3
El binario compilado más reciente está en `firmware/xiaozhi-cyberpunk-240x240-v2.bin` (flashear en `0x0`).
