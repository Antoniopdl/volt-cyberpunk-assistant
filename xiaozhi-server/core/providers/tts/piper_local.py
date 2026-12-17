import io
import os
import re
import wave
import uuid
import asyncio
import numpy as np
from datetime import datetime
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig
from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase

TAG = __name__
logger = setup_logging()


class TTSProvider(TTSProviderBase):
    """Local CPU TTS provider using Piper ONNX with optional cyberpunk droid DSP."""

    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.audio_file_type = "wav"
        self.model_path = config.get(
            "model_path", "models/piper/es_MX-claude-high.onnx"
        )
        self.config_path = config.get("config_path", f"{self.model_path}.json")
        self.length_scale = float(config.get("length_scale", 0.94))
        self.robot_effect = bool(config.get("robot_effect", True))
        self.robot_freq = float(config.get("robot_freq", 180.0))
        self.robot_mix = float(config.get("robot_mix", 0.14))
        self.robot_pitch = float(config.get("robot_pitch", 1.08))
        self.syn_config = SynthesisConfig(length_scale=self.length_scale)

        if not os.path.exists(self.model_path):
            raise FileNotFoundError(
                f"No se encontró el modelo Piper: {self.model_path}"
            )
        logger.bind(tag=TAG).info(f"Cargando modelo Piper TTS: {self.model_path}")
        self.voice = PiperVoice.load(self.model_path, config_path=self.config_path)
        logger.bind(tag=TAG).info(
            f"Piper TTS listo (robot_effect={self.robot_effect})"
        )

    def generate_filename(self, extension=".wav"):
        return os.path.join(
            self.output_file,
            f"tts-{datetime.now().date()}@{uuid.uuid4().hex}{extension}",
        )

    def _apply_robot_dsp(self, wav_bytes: bytes) -> bytes:
        """Apply a fast metallic droid effect (ring modulation + micro-resonator)."""
        if not self.robot_effect:
            return wav_bytes

        with wave.open(io.BytesIO(wav_bytes), "rb") as r:
            params = r.getparams()
            raw = r.readframes(r.getnframes())

        if params.sampwidth != 2 or not raw:
            return wav_bytes

        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        sr = float(params.framerate)

        # 0. Pitch shift para voz más aguda y adorable (sin cambiar la frecuencia de muestreo del WAV)
        if abs(self.robot_pitch - 1.0) > 0.02 and len(samples) > 16:
            new_len = max(8, int(len(samples) / self.robot_pitch))
            x_old = np.linspace(0.0, 1.0, len(samples), dtype=np.float32)
            x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float32)
            samples = np.interp(x_new, x_old, samples).astype(np.float32)

        # 1. Resonador cristalino limpio (sin zumbido áspero) + modulación suave opcional
        delay1 = max(1, int(sr * 0.0042))
        delay2 = max(1, int(sr * 0.0078))
        blended = samples.copy()
        if len(samples) > delay2 and self.robot_mix > 0.01:
            wet_res = samples.copy()
            wet_res[delay1:] += 0.30 * samples[:-delay1]
            wet_res[delay2:] += 0.18 * samples[:-delay2]
            if self.robot_mix > 0.30:
                t = np.arange(len(samples), dtype=np.float32) / sr
                carrier = np.sin(2.0 * np.pi * self.robot_freq * t)
                ring_amt = min(0.35, (self.robot_mix - 0.30) * 0.7)
                wet_res = (1.0 - ring_amt) * wet_res + ring_amt * (samples * carrier)
            blended = (1.0 - self.robot_mix) * samples + self.robot_mix * wet_res

        # Normalización suave para evitar clipping y mantener volumen claro
        peak = float(np.max(np.abs(blended)))
        if peak > 0.92:
            blended = blended * (0.92 / peak)

        pcm_out = np.clip(blended * 32767.0, -32768.0, 32767.0).astype(np.int16)
        out_buf = io.BytesIO()
        with wave.open(out_buf, "wb") as w:
            w.setparams(params)
            w.writeframes(pcm_out.tobytes())
        return out_buf.getvalue()

    @staticmethod
    def _clean_text(text: str) -> str:
        if not text:
            return ""
        s = re.sub(r"<think>[\s\S]*?</think>", " ", str(text))
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = s.replace("°C", " grados").replace("°", " grados ")
        s = re.sub(r"[*_`#~>|\\/<>@^=+]+", " ", s)
        s = re.sub(r"[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ.,;:!?¿¡()%\-\s]", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    def _synthesize_to_bytes(self, text: str) -> bytes:
        clean = self._clean_text(text) or "Listo."
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav_file:
            self.voice.synthesize_wav(clean, wav_file, syn_config=self.syn_config)
        return self._apply_robot_dsp(buf.getvalue())

    def _synthesize_to_file(self, text: str, output_file: str):
        os.makedirs(os.path.dirname(output_file), exist_ok=True)
        wav_bytes = self._synthesize_to_bytes(text)
        with open(output_file, "wb") as f:
            f.write(wav_bytes)

    async def text_to_speak(self, text, output_file):
        try:
            if output_file:
                await asyncio.to_thread(self._synthesize_to_file, text, output_file)
            else:
                return await asyncio.to_thread(self._synthesize_to_bytes, text)
        except Exception as e:
            raise Exception(f"Piper TTS error: {e}")
