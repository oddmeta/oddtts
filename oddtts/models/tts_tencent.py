"""Tencent TTS (腾讯云语音合成) adapter for OddTTS.

Based on HTTPS POST streaming API with HMAC-SHA1 signature.
Requires cloud config: base_url (appid), api_key (secret_id), model (secret_key), voice (voice_type).
Audio output: PCM 16000Hz 16bit mono.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid
from typing import AsyncIterator

import requests

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.cloud_config import get_cloud_config
from oddtts.utils.audio_utils import pcm_to_wav, apply_volume
from oddtts.oddtts_params import TTSParams
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

ENGINE_NAME = "tencent"

# Tencent TTS default settings
_PROTOCOL = "https://"
_HOST = "tts.cloud.tencent.com"
_PATH = "/stream"
_ACTION = "TextToStreamAudio"
DEFAULT_URL = _PROTOCOL + _HOST + _PATH
DEFAULT_VOICE = "101001"
SRC_SR = 16000  # Tencent TTS output sample rate

# Built-in voices (common VoiceType presets)
TENCENT_VOICES = [
    {"name": "101001", "gender": "Female", "locale": "zh-CN", "short_name": "101001"},
    {"name": "101002", "gender": "Male",   "locale": "zh-CN", "short_name": "101002"},
    {"name": "101003", "gender": "Female", "locale": "zh-CN", "short_name": "101003"},
    {"name": "101004", "gender": "Male",   "locale": "zh-CN", "short_name": "101004"},
    {"name": "101005", "gender": "Female", "locale": "zh-CN", "short_name": "101005"},
    {"name": "101006", "gender": "Male",   "locale": "zh-CN", "short_name": "101006"},
    {"name": "101007", "gender": "Female", "locale": "zh-CN", "short_name": "101007"},
    {"name": "101008", "gender": "Male",   "locale": "zh-CN", "short_name": "101008"},
    {"name": "101009", "gender": "Female", "locale": "zh-CN", "short_name": "101009"},
    {"name": "101010", "gender": "Male",   "locale": "zh-CN", "short_name": "101010"},
    {"name": "101016", "gender": "Female", "locale": "zh-CN", "short_name": "101016"},
    {"name": "101017", "gender": "Male",   "locale": "zh-CN", "short_name": "101017"},
    {"name": "101018", "gender": "Female", "locale": "en-US", "short_name": "101018"},
    {"name": "101019", "gender": "Male",   "locale": "en-US", "short_name": "101019"},
]


def _speed_to_tencent_speed(speed: float) -> int:
    """将 OddTTS 的 speed（倍率）映射为腾讯云的 Speed [-2, 2]。"""
    return max(-2, min(2, int(round((speed - 1.0) * 2))))


class TencentTTSAPI(BaseTTS):
    """OddTTS adapter for Tencent Cloud TTS."""

    def __init__(self) -> None:
        cfg = get_cloud_config(ENGINE_NAME)
        self.appid = cfg.get("base_url", "")
        self.secret_id = cfg.get("api_key", "")
        self.secret_key = cfg.get("model", "")
        self.default_voice = cfg.get("voice", DEFAULT_VOICE)
        self._session = requests.Session()

    async def preload(self) -> None:
        """Cloud engine: no local model to preload."""
        if not self.appid or not self.secret_id or not self.secret_key:
            logger.warning("TencentTTS: credentials not fully configured. Please set AppId, SecretId and SecretKey in Settings > Cloud Config.")
        else:
            logger.info("TencentTTS: credentials configured, ready to synthesize.")

    async def get_voices(self) -> list[dict[str, str]]:
        return list(TENCENT_VOICES)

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

    def _gen_signature(self, params: dict) -> str:
        sort_dict = sorted(params.keys())
        sign_str = "POST" + _HOST + _PATH + "?"
        for key in sort_dict:
            sign_str = sign_str + key + "=" + str(params[key]) + "&"
        sign_str = sign_str[:-1]
        hmacstr = hmac.new(
            self.secret_key.encode("utf-8"),
            sign_str.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        return base64.b64encode(hmacstr).decode("utf-8")

    def _gen_params(self, session_id: str, text: str, voice_type: str, speed: int) -> dict:
        params = {
            "Action": _ACTION,
            "AppId": int(self.appid) if self.appid else 0,
            "SecretId": self.secret_id,
            "ModelType": 1,
            "VoiceType": int(voice_type),
            "Codec": "pcm",
            "SampleRate": SRC_SR,
            "Speed": speed,
            "Volume": 0,
            "SessionId": session_id,
            "Text": text,
        }
        timestamp = int(time.time())
        params["Timestamp"] = timestamp
        params["Expired"] = timestamp + 24 * 60 * 60
        return params

    async def generate_tts_stream(self, text: str, tts_params: TTSParams) -> AsyncIterator[bytes]:
        """Stream TTS audio via Tencent Cloud HTTP streaming API."""
        if not self.appid or not self.secret_id or not self.secret_key:
            raise RuntimeError("TencentTTS: credentials not fully configured")

        voice = tts_params.voice if tts_params.voice else self.default_voice
        response_format = tts_params.response_format
        speed = _speed_to_tencent_speed(tts_params.speed)

        def _synthesize() -> bytes:
            session_id = str(uuid.uuid1())
            params = self._gen_params(session_id, text, voice, speed)
            signature = self._gen_signature(params)
            headers = {
                "Content-Type": "application/json",
                "Authorization": signature,
            }
            url = _PROTOCOL + _HOST + _PATH

            start = time.perf_counter()
            logger.info(f"TencentTTS POST voice={voice} text={text[:60]}...")

            pcm_buffer = b""
            with self._session.post(url, headers=headers, data=json.dumps(params), stream=True, timeout=120) as res:
                res.raise_for_status()
                first = True
                for chunk in res.iter_content(chunk_size=6400):
                    if not chunk:
                        continue
                    if first:
                        try:
                            rsp = json.loads(chunk)
                            err_msg = rsp.get("Response", {}).get("Error", {}).get("Message", "Unknown error")
                            logger.error("TencentTTS error: %s", err_msg)
                            raise RuntimeError(f"TencentTTS error: {err_msg}")
                        except (json.JSONDecodeError, KeyError):
                            # First chunk is binary audio data, not JSON error
                            pass
                        logger.info(f"TencentTTS time to first chunk: {time.perf_counter() - start:.3f}s")
                        first = False
                    pcm_buffer += chunk

            logger.info(f"TencentTTS synthesis complete, pcm size: {len(pcm_buffer)} bytes, speed={speed}, volume={tts_params.volume}")
            return pcm_buffer

        pcm_buffer = await asyncio.to_thread(_synthesize)

        # Save raw PCM before post-processing for debugging
        if pcm_buffer:
            import tempfile
            import os
            raw_pcm_path = os.path.join(tempfile.gettempdir(), f"tencent_tts_raw_{int(time.time()*1000)}.pcm")
            with open(raw_pcm_path, "wb") as f:
                f.write(pcm_buffer)
            logger.info(f"TencentTTS raw PCM saved to: {raw_pcm_path}")

        # Apply volume adjustment on raw PCM before format conversion
        if pcm_buffer:
            pcm_buffer = apply_volume(pcm_buffer, tts_params.volume)
            async for audio_chunk in self._pcm_to_format_chunks(pcm_buffer, response_format):
                yield audio_chunk

    async def _pcm_to_format_chunks(self, pcm_data: bytes, response_format: str) -> AsyncIterator[bytes]:
        """Convert raw PCM 16kHz 16bit mono bytes to the requested audio format."""
        if response_format in ("pcm", "raw"):
            yield pcm_data
            return

        if response_format == "wav":
            wav_bytes = pcm_to_wav(pcm_data, SRC_SR)
            yield wav_bytes
        else:
            logger.debug(f"TencentTTS streaming in {response_format}: falling back to wav chunk")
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
        logger.info("TencentTTS unloaded")
