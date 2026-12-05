"""Qwen TTS (阿里云通义千问实时语音合成) adapter for OddTTS.

Based on dashscope SDK (dashscope >= 1.25.11).
Requires cloud config: base_url (ws_url), api_key, model, voice.
Audio output: PCM 24000Hz 16bit mono.
"""

import asyncio
import base64
import os
import time
from typing import AsyncIterator

import numpy as np

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.cloud_config import get_cloud_config
from oddtts.utils.audio_utils import pcm_to_wav, apply_volume, rate_to_speed
from oddtts.oddtts_params import TTSParams
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

ENGINE_NAME = "qwen_tts"

# Qwen TTS default settings
DEFAULT_WS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
DEFAULT_MODEL = "qwen3-tts-flash-realtime"
DEFAULT_VOICE = "Cherry"
SRC_SR = 24000  # Qwen TTS only supports 24kHz output

# Built-in voices (system presets)
# Source: https://help.aliyun.com/zh/model-studio/qwen-tts-voice-list
# Model: qwen3-tts-flash-realtime
QWEN_TTS_VOICES = [
    {"name": "Aiden",        "gender": "Male",   "locale": "zh-CN", "short_name": "Aiden"},
    {"name": "Alek",         "gender": "Male",   "locale": "zh-CN", "short_name": "Alek"},
    {"name": "Andre",        "gender": "Male",   "locale": "zh-CN", "short_name": "Andre"},
    {"name": "Arthur",       "gender": "Male",   "locale": "zh-CN", "short_name": "Arthur"},
    {"name": "Bellona",      "gender": "Female", "locale": "zh-CN", "short_name": "Bellona"},
    {"name": "Bella",        "gender": "Female", "locale": "zh-CN", "short_name": "Bella"},
    {"name": "Bodega",       "gender": "Male",   "locale": "zh-CN", "short_name": "Bodega"},
    {"name": "Bunny",        "gender": "Female", "locale": "zh-CN", "short_name": "Bunny"},
    {"name": "Chelsie",      "gender": "Female", "locale": "zh-CN", "short_name": "Chelsie"},
    {"name": "Cherry",       "gender": "Female", "locale": "zh-CN", "short_name": "Cherry"},
    {"name": "Dolce",        "gender": "Male",   "locale": "zh-CN", "short_name": "Dolce"},
    {"name": "Dylan",        "gender": "Male",   "locale": "zh-CN", "short_name": "Dylan"},
    {"name": "Eldric Sage",  "gender": "Male",   "locale": "zh-CN", "short_name": "Eldric Sage"},
    {"name": "Elias",        "gender": "Female", "locale": "zh-CN", "short_name": "Elias"},
    {"name": "Emilien",      "gender": "Male",   "locale": "zh-CN", "short_name": "Emilien"},
    {"name": "Eric",         "gender": "Male",   "locale": "zh-CN", "short_name": "Eric"},
    {"name": "Ethan",        "gender": "Male",   "locale": "zh-CN", "short_name": "Ethan"},
    {"name": "Jennifer",     "gender": "Female", "locale": "zh-CN", "short_name": "Jennifer"},
    {"name": "Jada",         "gender": "Female", "locale": "zh-CN", "short_name": "Jada"},
    {"name": "Kai",          "gender": "Male",   "locale": "zh-CN", "short_name": "Kai"},
    {"name": "Katerina",     "gender": "Female", "locale": "zh-CN", "short_name": "Katerina"},
    {"name": "Kiki",         "gender": "Female", "locale": "zh-CN", "short_name": "Kiki"},
    {"name": "Lenn",         "gender": "Male",   "locale": "zh-CN", "short_name": "Lenn"},
    {"name": "Li",           "gender": "Male",   "locale": "zh-CN", "short_name": "Li"},
    {"name": "Maia",         "gender": "Female", "locale": "zh-CN", "short_name": "Maia"},
    {"name": "Marcus",       "gender": "Male",   "locale": "zh-CN", "short_name": "Marcus"},
    {"name": "Mia",          "gender": "Female", "locale": "zh-CN", "short_name": "Mia"},
    {"name": "Mochi",        "gender": "Male",   "locale": "zh-CN", "short_name": "Mochi"},
    {"name": "Momo",         "gender": "Female", "locale": "zh-CN", "short_name": "Momo"},
    {"name": "Moon",         "gender": "Male",   "locale": "zh-CN", "short_name": "Moon"},
    {"name": "Neil",         "gender": "Male",   "locale": "zh-CN", "short_name": "Neil"},
    {"name": "Nini",         "gender": "Female", "locale": "zh-CN", "short_name": "Nini"},
    {"name": "Nofish",       "gender": "Male",   "locale": "zh-CN", "short_name": "Nofish"},
    {"name": "Ono Anna",     "gender": "Female", "locale": "zh-CN", "short_name": "Ono Anna"},
    {"name": "Peter",        "gender": "Male",   "locale": "zh-CN", "short_name": "Peter"},
    {"name": "Pip",          "gender": "Male",   "locale": "zh-CN", "short_name": "Pip"},
    {"name": "Radio Gol",    "gender": "Male",   "locale": "zh-CN", "short_name": "Radio Gol"},
    {"name": "Rocky",        "gender": "Male",   "locale": "zh-CN", "short_name": "Rocky"},
    {"name": "Roy",          "gender": "Male",   "locale": "zh-CN", "short_name": "Roy"},
    {"name": "Ryan",         "gender": "Male",   "locale": "zh-CN", "short_name": "Ryan"},
    {"name": "Serena",       "gender": "Female", "locale": "zh-CN", "short_name": "Serena"},
    {"name": "Seren",        "gender": "Female", "locale": "zh-CN", "short_name": "Seren"},
    {"name": "Sunny",        "gender": "Female", "locale": "zh-CN", "short_name": "Sunny"},
    {"name": "Sohee",        "gender": "Female", "locale": "zh-CN", "short_name": "Sohee"},
    {"name": "Sonrisa",      "gender": "Female", "locale": "zh-CN", "short_name": "Sonrisa"},
    {"name": "Stella",       "gender": "Female", "locale": "zh-CN", "short_name": "Stella"},
    {"name": "Vincent",      "gender": "Male",   "locale": "zh-CN", "short_name": "Vincent"},
    {"name": "Vivian",       "gender": "Female", "locale": "zh-CN", "short_name": "Vivian"},
]


class QwenTTSAPI(BaseTTS):
    """OddTTS adapter for Alibaba Qwen TTS Realtime."""

    def __init__(self) -> None:
        cfg = get_cloud_config(ENGINE_NAME)
        self.ws_url = cfg.get("base_url", DEFAULT_WS_URL)
        self.api_key = cfg.get("api_key", "")
        self.model = cfg.get("model", DEFAULT_MODEL)
        self.default_voice = cfg.get("voice", DEFAULT_VOICE)
        self._tts_client = None

    def _ensure_dashscope(self):
        """Lazy import dashscope to avoid hard dependency at import time."""
        try:
            import dashscope
            from dashscope.audio.qwen_tts_realtime import (
                QwenTtsRealtime,
                QwenTtsRealtimeCallback,
                AudioFormat,
            )
            return dashscope, QwenTtsRealtime, QwenTtsRealtimeCallback, AudioFormat
        except ImportError as e:
            logger.error("QwenTTS requires dashscope SDK: pip install dashscope>=1.25.11")
            raise RuntimeError("dashscope not installed") from e

    async def preload(self) -> None:
        """Cloud engine: no local model to preload.

        We optionally verify the API key is configured.
        """
        if not self.api_key:
            logger.warning("QwenTTS: api_key not configured. Please set it in Settings > Cloud Config.")
        else:
            logger.info("QwenTTS: api_key configured, ready to synthesize.")

    async def get_voices(self) -> list[dict[str, str]]:
        return list(QWEN_TTS_VOICES)

    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:
        audio_bytes = await self.generate_tts_bytes(text, tts_params)
        suffix = f".{tts_params.response_format}"
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
            f.write(audio_bytes)
            return f.name

    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        chunks = []
        async for chunk in self.generate_tts_stream(text, tts_params):
            chunks.append(chunk)
        return b"".join(chunks)

    async def generate_tts_stream(self, text: str, tts_params: TTSParams) -> AsyncIterator[bytes]:
        """Stream TTS audio via Qwen TTS Realtime WebSocket.

        Uses asyncio.Queue to bridge the synchronous callback-based dashscope
        SDK into an async generator compatible with OddTTS.
        """
        if not self.api_key:
            raise RuntimeError("QwenTTS: api_key not configured")

        dashscope, QwenTtsRealtime, QwenTtsRealtimeCallback, AudioFormat = self._ensure_dashscope()
        dashscope.api_key = self.api_key

        voice = tts_params.voice if tts_params.voice else self.default_voice
        model = self.model
        ws_url = self.ws_url
        response_format = tts_params.response_format
        speech_rate = rate_to_speed(tts_params.rate, 0.5, 2.0)

        # Bridge: callback writes to queue, generator reads from queue
        queue: asyncio.Queue[bytes | None | Exception] = asyncio.Queue()
        done_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        class _Callback(QwenTtsRealtimeCallback):
            def on_open(self) -> None:
                logger.info("QwenTTS WebSocket connected")

            def on_close(self, close_status_code, close_msg) -> None:
                logger.info(f"QwenTTS WebSocket closed: code={close_status_code}, msg={close_msg}")
                done_event.set()

            def on_event(self, response: dict) -> None:
                try:
                    event_type = response.get("type", "")
                    if event_type == "session.created":
                        logger.info(f"QwenTTS session: {response.get('session', {}).get('id', '')}")
                    elif event_type == "response.audio.delta":
                        audio_b64 = response.get("delta", "")
                        if audio_b64:
                            pcm_data = base64.b64decode(audio_b64)
                            # Put raw PCM bytes into queue
                            loop.call_soon_threadsafe(queue.put_nowait, pcm_data)
                    elif event_type == "response.done":
                        logger.info("QwenTTS response done")
                        loop.call_soon_threadsafe(queue.put_nowait, None)
                        done_event.set()
                    elif event_type == "error":
                        err_msg = f"QwenTTS error: {response}"
                        logger.error(err_msg)
                        loop.call_soon_threadsafe(queue.put_nowait, RuntimeError(err_msg))
                        done_event.set()
                except Exception as e:
                    logger.exception(f"QwenTTS callback error: {e}")
                    loop.call_soon_threadsafe(queue.put_nowait, e)
                    done_event.set()

        callback = _Callback()
        client = QwenTtsRealtime(
            model=model,
            callback=callback,
            url=ws_url,
        )

        t_start = time.perf_counter()
        try:
            client.connect()
            client.update_session(
                voice=voice,
                response_format=AudioFormat.PCM_24000HZ_MONO_16BIT,
                sample_rate=24000,
                mode="commit",
                speech_rate=speech_rate,
            )
            client.append_text(text)
            client.commit()

            # Accumulate all PCM chunks and yield as a single formatted buffer
            # (matching the behavior of other OddTTS engines like Kokoro/MossNano)
            pcm_buffer = b""
            first = True
            while not done_event.is_set() or not queue.empty():
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=60.0)
                except asyncio.TimeoutError:
                    logger.error("QwenTTS synthesis timeout")
                    break

                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item

                if first:
                    logger.info(f"QwenTTS time to first chunk: {time.perf_counter() - t_start:.3f}s")
                    first = False

                pcm_buffer += item

            logger.info(f"QwenTTS synthesis complete, total time: {time.perf_counter() - t_start:.3f}s, pcm size: {len(pcm_buffer)} bytes, speech_rate={speech_rate}, volume={tts_params.volume}")

            # Save raw PCM before post-processing for debugging
            if pcm_buffer:
                import tempfile
                raw_pcm_path = os.path.join(tempfile.gettempdir(), f"qwen_tts_raw_{int(time.time()*1000)}.pcm")
                with open(raw_pcm_path, "wb") as f:
                    f.write(pcm_buffer)
                logger.info(f"QwenTTS raw PCM saved to: {raw_pcm_path}")

            # Apply volume adjustment on raw PCM before format conversion
            if pcm_buffer:
                pcm_buffer = apply_volume(pcm_buffer, tts_params.volume)
                async for audio_chunk in self._pcm_to_format_chunks(pcm_buffer, response_format):
                    yield audio_chunk
        finally:
            try:
                client.close()
            except Exception:
                pass

    async def _pcm_to_format_chunks(self, pcm_data: bytes, response_format: str) -> AsyncIterator[bytes]:
        """Convert raw PCM 24kHz 16bit mono bytes to the requested audio format.

        For streaming, individual PCM chunks from QwenTTS are raw audio samples
        without headers. To support proper streaming:
        - pcm/raw: yield as-is
        - wav: wrap in a minimal WAV header (only valid if this is the full buffer)
        - mp3/ogg/flac: fallback to wav (caller should use generate_tts_file/bytes
          for proper format conversion)
        """
        if response_format in ("pcm", "raw"):
            yield pcm_data
            return

        # For streaming compatibility, wrap PCM in WAV header.
        # Note: if called multiple times per synthesis, this produces multiple
        # WAV headers which is invalid. The caller (generate_tts_stream) should
        # ideally accumulate all PCM before calling this method once.
        if response_format == "wav":
            wav_bytes = pcm_to_wav(pcm_data, SRC_SR)
            yield wav_bytes
        else:
            logger.debug(f"QwenTTS streaming in {response_format}: falling back to wav chunk")
            wav_bytes = pcm_to_wav(pcm_data, SRC_SR)
            yield wav_bytes

    def unload(self) -> None:
        """Release resources."""
        if self._tts_client is not None:
            try:
                self._tts_client.close()
            except Exception:
                pass
            self._tts_client = None
        logger.info("QwenTTS unloaded")
