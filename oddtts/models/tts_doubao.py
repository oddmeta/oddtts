"""Doubao TTS (火山引擎豆包语音合成) adapter for OddTTS.

Based on HTTP Chunked unidirectional streaming API.
Requires cloud config: api_key, model (resource_id), voice (speaker).
Audio output: PCM 24000Hz 16bit mono.
"""

import asyncio
import base64
import json
import time
import uuid
from typing import AsyncIterator

import requests

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.cloud_config import get_cloud_config
from oddtts.utils.audio_utils import pcm_to_wav, apply_volume, rate_to_speed
from oddtts.oddtts_params import TTSParams
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

ENGINE_NAME = "doubao"

# Doubao TTS default settings
DEFAULT_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
DEFAULT_RESOURCE_ID = "seed-tts-2.0"
DEFAULT_VOICE = "zh_female_vv_uranus_bigtts"
SRC_SR = 24000  # Doubao TTS default output sample rate
END_CODE = 20000000

# Built-in voices (common presets)
DOUBAO_VOICES = [
    {"name": "zh_female_vv_uranus_bigtts",      "gender": "Female", "locale": "zh-CN", "short_name": "zh_female_vv_uranus_bigtts"},
    {"name": "zh_male_sichuan_bigtts",          "gender": "Male",   "locale": "zh-CN", "short_name": "zh_male_sichuan_bigtts"},
    {"name": "zh_female_shuangkuaishengyou",   "gender": "Female", "locale": "zh-CN", "short_name": "zh_female_shuangkuaishengyou"},
    {"name": "zh_female_qingxinwenrou",        "gender": "Female", "locale": "zh-CN", "short_name": "zh_female_qingxinwenrou"},
    {"name": "zh_male_wenzhongqingsong",       "gender": "Male",   "locale": "zh-CN", "short_name": "zh_male_wenzhongqingsong"},
    {"name": "en_female_emily",                "gender": "Female", "locale": "en-US", "short_name": "en_female_emily"},
    {"name": "en_male_adam",                   "gender": "Male",   "locale": "en-US", "short_name": "en_male_adam"},
    {"name": "ja_female_yoko",                 "gender": "Female", "locale": "ja-JP", "short_name": "ja_female_yoko"},
    {"name": "es_female_maria",                "gender": "Female", "locale": "es-ES", "short_name": "es_female_maria"},
]


class DoubaoTTSAPI(BaseTTS):
    """OddTTS adapter for Volcano Engine Doubao TTS."""

    def __init__(self) -> None:
        cfg = get_cloud_config(ENGINE_NAME)
        self.api_key = cfg.get("api_key", "")
        self.resource_id = cfg.get("model", DEFAULT_RESOURCE_ID)
        self.default_voice = cfg.get("voice", DEFAULT_VOICE)
        self.url = DEFAULT_URL
        self._session = requests.Session()

    async def preload(self) -> None:
        """Cloud engine: no local model to preload."""
        if not self.api_key:
            logger.warning("DoubaoTTS: api_key not configured. Please set it in Settings > Cloud Config.")
        else:
            logger.info("DoubaoTTS: api_key configured, ready to synthesize.")

    async def get_voices(self) -> list[dict[str, str]]:
        return list(DOUBAO_VOICES)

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
        """Stream TTS audio via Doubao HTTP Chunked API."""
        if not self.api_key:
            raise RuntimeError("DoubaoTTS: api_key not configured")

        voice = tts_params.voice if tts_params.voice else self.default_voice
        resource_id = self.resource_id
        response_format = tts_params.response_format
        speech_rate = rate_to_speed(tts_params.rate, 0.8, 2.0)

        def _synthesize() -> bytes:
            headers = {
                "X-Api-Key": self.api_key,
                "X-Api-Resource-Id": resource_id,
                "X-Api-Request-Id": str(uuid.uuid4()),
                "Content-Type": "application/json",
                "Connection": "keep-alive",
            }

            payload = {
                "req_params": {
                    "text": text,
                    "speaker": voice,
                    "audio_params": {
                        "format": "pcm",
                        "sample_rate": SRC_SR,
                        "speed": speech_rate,
                    },
                }
            }

            start = time.perf_counter()
            logger.info(f"DoubaoTTS POST speaker={voice} text={text[:60]}...")

            pcm_buffer = b""
            with self._session.post(
                self.url, headers=headers, json=payload, stream=True, timeout=120
            ) as res:
                res.raise_for_status()
                first = True
                for line in res.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        logger.error("DoubaoTTS cannot parse response line: %s", line)
                        continue

                    code = data.get("code", 0)
                    if code == 0:
                        b64 = data.get("data")
                        if b64:
                            if first:
                                logger.info(f"DoubaoTTS time to first chunk: {time.perf_counter() - start:.3f}s")
                                first = False
                            pcm_buffer += base64.b64decode(b64)
                    elif code == END_CODE:
                        break
                    else:
                        err_msg = f"DoubaoTTS error response: {data}"
                        logger.error(err_msg)
                        raise RuntimeError(err_msg)

            logger.info(f"DoubaoTTS synthesis complete, pcm size: {len(pcm_buffer)} bytes, speech_rate={speech_rate}, volume={tts_params.volume}")
            return pcm_buffer

        pcm_buffer = await asyncio.to_thread(_synthesize)

        # Save raw PCM before post-processing for debugging
        if pcm_buffer:
            import tempfile
            import os
            raw_pcm_path = os.path.join(tempfile.gettempdir(), f"doubao_tts_raw_{int(time.time()*1000)}.pcm")
            with open(raw_pcm_path, "wb") as f:
                f.write(pcm_buffer)
            logger.info(f"DoubaoTTS raw PCM saved to: {raw_pcm_path}")

        # Apply volume adjustment on raw PCM before format conversion
        if pcm_buffer:
            pcm_buffer = apply_volume(pcm_buffer, tts_params.volume)
            async for audio_chunk in self._pcm_to_format_chunks(pcm_buffer, response_format):
                yield audio_chunk

    async def _pcm_to_format_chunks(self, pcm_data: bytes, response_format: str) -> AsyncIterator[bytes]:
        """Convert raw PCM 24kHz 16bit mono bytes to the requested audio format."""
        if response_format in ("pcm", "raw"):
            yield pcm_data
            return

        if response_format == "wav":
            wav_bytes = pcm_to_wav(pcm_data, SRC_SR)
            yield wav_bytes
        else:
            logger.debug(f"DoubaoTTS streaming in {response_format}: falling back to wav chunk")
            wav_bytes = pcm_to_wav(pcm_data, SRC_SR)
            yield wav_bytes

    def unload(self) -> None:
        """Release resources."""
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass
            self._session = None
        logger.info("DoubaoTTS unloaded")
