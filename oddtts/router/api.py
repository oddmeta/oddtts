import asyncio
import io
import json
import os
import re
import time
import tempfile
import threading
import uuid
import shutil
import wave
from pathlib import Path
from flask import Blueprint, render_template, request, session, redirect, send_from_directory, send_file
from flask_cors import CORS
from flask import jsonify, Response
from werkzeug.utils import secure_filename

import oddtts.oddtts_config as config
from oddtts.models.base_tts_driver import OddTTSDriver
from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams
from oddtts.oddtts_log import logger
from oddtts.voice_clone import get_voice_clone_manager
from oddtts.task_manager import task_manager

single_tts_driver = OddTTSDriver(config.oddtts_cfg['tts_type'])

bp_api = Blueprint('api', __name__, url_prefix='')

# =============================================================================
# WebSocket 合成合并文件管理
# =============================================================================

ws_merge_files: dict[str, str] = {}
ws_merge_lock = threading.Lock()

# =============================================================================
# 自定义模型与下载任务管理
# =============================================================================

CUSTOM_MODELS_FILE = Path.home() / ".config" / "oddtts" / "custom_models.json"

def _load_custom_models() -> list[dict]:
    """加载用户自定义模型列表。"""
    if not CUSTOM_MODELS_FILE.exists():
        return []
    try:
        data = json.loads(CUSTOM_MODELS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception as e:
        logger.warning(f"[自定义模型] 加载失败: {e}")
    return []

def _save_custom_models(models: list[dict]) -> None:
    """保存用户自定义模型列表。"""
    CUSTOM_MODELS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_MODELS_FILE.write_text(
        json.dumps(models, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

# 下载任务状态跟踪 {task_id: {"status": "pending|downloading|completed|failed", "message": "", "progress": 0, "model_name": "", "updated_at": timestamp}}
download_tasks: dict[str, dict] = {}

def _new_download_task(model_name: str) -> str:
    task_id = str(uuid.uuid4())
    download_tasks[task_id] = {
        "task_id": task_id,
        "model_name": model_name,
        "status": "pending",
        "message": "等待开始...",
        "progress": 0,
        "updated_at": time.time(),
    }
    return task_id

def _update_download_task(task_id: str, status: str, message: str = "", progress: int = 0):
    if task_id in download_tasks:
        download_tasks[task_id].update({
            "status": status,
            "message": message,
            "progress": progress,
            "updated_at": time.time(),
        })

voices = []
voice_map = {}
voice_options = []

def _resolve_tts_type(model_name: str | None = None) -> ODDTTS_TYPE:
    """根据 model 参数解析 TTS 类型，无参数则返回当前默认类型。"""
    if model_name:
        return single_tts_driver.resolve_model_name(model_name)
    return config.oddtts_cfg["tts_type"]

def load_voices():
    global voices, voice_map, voice_options
    logger.info("[系统] 开始加载语音列表")
    
    import asyncio
    type = config.oddtts_cfg["tts_type"]
    voices = asyncio.run(get_voices(type))
    voice_map = {v["name"]: v for v in voices if v.get("name")}
    voice_options = [v["name"] for v in voices if v.get("name")]
    
    logger.info(f"[系统] 语音列表加载完成 - 数量: {len(voices)}, 类型: {type}")

async def get_voices(type: ODDTTS_TYPE):
    if single_tts_driver is None:
        return []
    return await single_tts_driver.get_voices(type=type)

def _safe_int(val, default=0):
    """将值安全转换为 int，失败时返回默认值。"""
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        try:
            return int(val)
        except (ValueError, TypeError):
            return default
    return default


def _safe_float(val, default=0.0):
    """将值安全转换为 float，失败时返回默认值。"""
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val)
        except (ValueError, TypeError):
            return default
    return default


def _normalize_text(text: str) -> str:
    """将文本中的换行符替换为空格并合并连续空格，避免 TTS 引擎按换行截断。"""
    if not text:
        return text
    text = text.replace('\r\n', ' ').replace('\n', ' ')
    while '  ' in text:
        text = text.replace('  ', ' ')
    return text.strip()


def split_text_into_chunks(text: str, max_len: int = 100) -> list[str]:
    """将长文本按句子/语义切分成小段，每段不超过 max_len 字符，适合逐段 TTS 合成。"""
    if not text or len(text) <= max_len:
        return [text]

    # 1. 按句子结束标点切分，保留标点
    parts = re.split(r'([。！？.!?；;]+)', text)
    sentences = []
    i = 0
    while i < len(parts):
        s = parts[i]
        if i + 1 < len(parts) and re.match(r'[。！？.!?；;]+', parts[i + 1]):
            s += parts[i + 1]
            i += 2
        else:
            i += 1
        s = s.strip()
        if s:
            sentences.append(s)

    # 2. 合并短句，使每段长度接近 max_len 但不超过
    chunks = []
    for s in sentences:
        if not chunks or len(chunks[-1]) + len(s) > max_len:
            chunks.append(s)
        else:
            chunks[-1] += s

    # 3. 处理超长单句（没有标点或单句超过 max_len）
    final = []
    for c in chunks:
        while len(c) > max_len:
            split_pos = -1
            # 在 max_len 附近找最佳切分点：逗号、分号、空格
            for punct in '，,；; ':
                pos = c.rfind(punct, max_len // 2, max_len)
                if pos > split_pos:
                    split_pos = pos + 1
            if split_pos <= 0:
                split_pos = max_len
            final.append(c[:split_pos].strip())
            c = c[split_pos:].strip()
        if c:
            final.append(c)

    return final if final else [text]


# 非流式引擎（如 LuxTTS）的长文本分段合成：每段合成完立即输出，降低首包延迟
SPEECH_STREAM_SEGMENT_LEN = 40


def split_wav_chunks(audio_bytes: bytes) -> tuple[bytes, bytes]:
    """将 WAV 字节拆成 (流式文件头, PCM 数据)。

    分段拼接时总长度未知，把 RIFF/data 的 size 字段置为 0xFFFFFFFF，
    让解码器一直读到 EOF（与 WebSocket 分段拼接的做法一致）。
    非 WAV 数据（如 mp3）返回 (b"", 原数据)，调用方直接拼接即可。
    """
    if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
        return b"", audio_bytes

    pos = 12
    while pos + 8 <= len(audio_bytes):
        chunk_id = audio_bytes[pos:pos + 4]
        chunk_size = int.from_bytes(audio_bytes[pos + 4:pos + 8], "little")
        if chunk_id == b"data":
            header = bytearray(audio_bytes[:pos + 8])
            header[4:8] = b"\xff\xff\xff\xff"
            header[pos + 4:pos + 8] = b"\xff\xff\xff\xff"
            end = pos + 8 + chunk_size if chunk_size else len(audio_bytes)
            return bytes(header), audio_bytes[pos + 8:min(end, len(audio_bytes))]
        pos += 8 + chunk_size + (chunk_size & 1)
    return b"", audio_bytes


def audio_bytes_duration(audio_bytes: bytes) -> float:
    """尽量解析一段音频字节的时长，失败返回 0。"""
    try:
        import soundfile as sf
        return float(sf.info(io.BytesIO(audio_bytes)).duration)
    except Exception:
        return 0.0


def strip_id3v2(audio_bytes: bytes) -> bytes:
    """去掉 MP3 的 ID3v2 头（分段拼接时只有首段应保留）。"""
    if len(audio_bytes) < 10 or audio_bytes[:3] != b"ID3":
        return audio_bytes
    size = (
        ((audio_bytes[6] & 0x7F) << 21)
        | ((audio_bytes[7] & 0x7F) << 14)
        | ((audio_bytes[8] & 0x7F) << 7)
        | (audio_bytes[9] & 0x7F)
    )
    end = 10 + size
    return audio_bytes[end:] if len(audio_bytes) > end else b""


async def generate_tts_file(type: ODDTTS_TYPE, text: str, voice: str, speed: float, volume: int, pitch: int, locale: str = "zh-CN", response_format: str = "wav", prompt_audio_path: str | None = None, prompt_text: str | None = None):
    text = _normalize_text(text)
    logger.debug(f"[辅助] generate_tts_file调用 - 类型: {type}, 文本长度: {len(text)}, 语音: {voice}, 格式: {response_format}, text: {text}")
    tts_params = TTSParams(voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text)
    if single_tts_driver is None:
        return ""
    return await single_tts_driver.generate_tts_file(tts_type=type, text=text, tts_params=tts_params)

async def generate_tts_bytes(type: ODDTTS_TYPE, text: str, voice: str, speed: float, volume: int, pitch: int, locale: str = "zh-CN", response_format: str = "wav", prompt_audio_path: str | None = None, prompt_text: str | None = None):
    text = _normalize_text(text)
    logger.debug(f"[辅助] generate_tts_bytes调用 - 类型: {type}, 文本长度: {len(text)}, 语音: {voice}, 格式: {response_format}, text: {text}")
    tts_params = TTSParams(voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text)
    if single_tts_driver is None:
        return ""
    return await single_tts_driver.generate_tts_bytes(tts_type=type, text=text, tts_params=tts_params)

async def generate_tts_stream(type: ODDTTS_TYPE, text: str, voice: str, speed: float, volume: int, pitch: int, locale: str = "zh-CN", response_format: str = "wav", prompt_audio_path: str | None = None, prompt_text: str | None = None):
    text = _normalize_text(text)
    logger.debug(f"[辅助] generate_tts_stream调用 - 类型: {type}, 文本长度: {len(text)}, 语音: {voice}, 格式: {response_format}, text: {text}")
    if single_tts_driver is None:
        return
    tts_params = TTSParams(voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text)
    async for chunk in single_tts_driver.generate_tts_stream(tts_type=type, text=text, tts_params=tts_params):
        yield chunk



# robots.txt — 禁止搜索引擎抓取
@bp_api.route('/robots.txt')
def robots_txt():
    return Response("User-agent: *\nDisallow: /", mimetype='text/plain')

# 健康检查
@bp_api.route('/oddtts/health')
def health_check():
    start_time = time.time()
    logger.info("[请求] 健康检查接口")

    # 引擎可上报自身降级状态（如 LuxTTS 的时长修正补丁失效会重新丢音）
    warnings = []
    try:
        strategies = list(getattr(single_tts_driver, "strategies", {}).values())
    except Exception:
        strategies = []
    for strategy in strategies:
        try:
            warnings.extend(strategy.health_warnings())
        except Exception:
            pass

    result = jsonify({
        "status": "degraded" if warnings else "healthy",
        "message": "；".join(warnings) if warnings else "API服务运行正常",
        "warnings": warnings,
    })
    
    elapsed_time = time.time() - start_time
    logger.info(f"[响应] 健康检查完成 - 耗时: {elapsed_time:.3f}秒")
    
    return result

# 1. 获取语音列表API（OpenAI 兼容格式）
@bp_api.route('/v1/audio/voices', methods=['GET'])
def api_get_voices():
    start_time = time.time()
    logger.info("[请求] OpenAI兼容语音列表接口 (/v1/audio/voices)")

    model_name = request.args.get("model", "").strip()
    type = _resolve_tts_type(model_name) if model_name else config.oddtts_cfg["tts_type"]
    voices_list = asyncio.run(get_voices(type))

    # 获取可用音色列表（去重并保持顺序）— OpenAI 兼容格式返回字符串数组
    # 包含内置音色和克隆音色（如 IndexTTS 等纯克隆引擎无内置音色）
    seen = set()
    presets = []
    for v in voices_list:
        name = v.get("short_name") or v.get("name")
        if name and name not in seen:
            seen.add(name)
            presets.append(name)

    # 获取克隆音色作为 uploaded_voices（仅当引擎支持克隆时）
    uploaded_voices = []
    if type.supports_voice_clone:
        try:
            manager = get_voice_clone_manager()
            # 从 voices_list 推断当前引擎名，用于筛选该引擎的克隆音色
            engine_name = None
            for v in voices_list:
                if v.get("is_cloned") and v.get("engine"):
                    engine_name = v.get("engine")
                    break
            for v in manager.list_voices(engine_name):
                uploaded_voices.append({
                    "name": v.get("short_name") or v.get("name"),
                    "speaker_description": v.get("display_name", ""),
                    "ref_text": v.get("prompt_text") or "",
                    "created_at": v.get("created_at", ""),
                })
        except Exception as e:
            logger.warning(f"[响应] 获取克隆音色列表失败: {e}")

    elapsed_time = time.time() - start_time
    logger.info(f"[响应] OpenAI兼容语音列表完成 - 可用音色: {len(presets)}, 克隆详情: {len(uploaded_voices)}, 支持克隆: {type.supports_voice_clone}, 耗时: {elapsed_time:.3f}秒")

    return jsonify({
        "voices": presets,
        "uploaded_voices": uploaded_voices,
        "supported_locales": type.supported_locales,
    })

# 1.x 获取语音列表API（旧接口，已过期，请使用 /v1/audio/voices）
@bp_api.route('/v1/audio/voice/list', methods=['GET'])
def api_get_voices_deprecated():
    start_time = time.time()
    logger.warning("[已过期] /v1/audio/voice/list 接口已被调用，请迁移到 /v1/audio/voices")

    try:
        model_name = request.args.get("model", "").strip()
        type = _resolve_tts_type(model_name)
        voices_list = asyncio.run(get_voices(type))

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 获取语音列表完成(过期接口) - 语音数量: {len(voices_list)}, 耗时: {elapsed_time:.3f}秒")

        response = jsonify(voices_list)
        response.headers["X-Deprecated"] = "true"
        response.headers["Sunset"] = "Sun, 31 Dec 2026 23:59:59 GMT"
        return response
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 获取语音列表失败(过期接口): {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": str(e)}), 500

# 2. 获取特定语音详情API
@bp_api.route('/v1/audio/voice/list/<voice_name>', methods=['GET'])
def api_get_voice_details(voice_name):
    start_time = time.time()
    logger.info(f"[请求] 获取语音详情接口 - 语音名称: {voice_name}")
    
    global voices
    if not voices:
        load_voices()
    
    for item in voices:
        if item.get("short_name") == voice_name:
            elapsed_time = time.time() - start_time
            logger.info(f"[响应] 获取语音详情成功 - 耗时: {elapsed_time:.3f}秒")
            return jsonify(item)
    
    elapsed_time = time.time() - start_time
    logger.warning(f"[响应] 语音未找到 - 语音名称: {voice_name}, 耗时: {elapsed_time:.3f}秒")
    return jsonify({"error": f"Voice '{voice_name}' not found"}), 404

# 3. TTS生成API - 返回文件路径
@bp_api.route('/api/oddtts/file', methods=['POST'])
def api_tts_file():
    start_time = time.time()
    logger.info("[请求] TTS文件生成接口")
    
    global voices
    data = request.json
    text = data.get("text")
    voice = data.get("voice")
    speed = _safe_float(data.get("speed"), 1.0)
    if speed < 0.25 or speed > 4.0:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] speed参数错误 - 值: {speed}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "speed参数必须在0.25-4.0之间"}), 400
    volume = _safe_int(data.get("volume"), 0)
    pitch = _safe_int(data.get("pitch"), 0)
    locale = data.get("locale", "zh-CN")
    response_format = data.get("response_format", "wav")
    
    logger.info(f"[参数] 文本长度: {len(text) if text else 0}, 语音: {voice}, 语速: {speed}, 音量: {volume}, 音调: {pitch}, 格式: {response_format}, text: {text}")
    
    prompt_audio_path = data.get("prompt_audio_path")
    prompt_text = data.get("prompt_text")
    
    model_name = data.get("model", "").strip()
    type = _resolve_tts_type(model_name)
    generation_start = time.time()
    try:
        audio_path = asyncio.run(generate_tts_file(type=type, text=text, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text))
        generation_time = time.time() - generation_start

        # 计算音频时长和 RTF
        audio_duration = 0.0
        rtf = 0.0
        if audio_path and os.path.exists(audio_path):
            try:
                import soundfile as sf
                info = sf.info(audio_path)
                audio_duration = info.duration
                if audio_duration > 0:
                    rtf = generation_time / audio_duration
            except Exception:
                pass

        elapsed_time = time.time() - start_time
        logger.info(
            f"[响应] TTS文件生成成功 - 文件路径: {audio_path}, 格式: {response_format}, "
            f"总耗时: {elapsed_time:.3f}秒, 合成耗时: {generation_time:.3f}秒, "
            f"音频时长: {audio_duration:.2f}秒, RTF: {rtf:.3f}"
        )

        return jsonify({
            "status": "success",
            "file_path": audio_path,
            "format": response_format,
            "generation_time": round(generation_time, 3),
            "audio_duration": round(audio_duration, 2),
            "rtf": round(rtf, 3),
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] TTS文件生成失败 - 错误信息: {str(e)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": str(e)}), 500

# 4. TTS生成API - 返回Base64编码
@bp_api.route('/api/oddtts/base64', methods=['POST'])
def api_tts_base64():
    start_time = time.time()
    logger.info("[请求] TTS Base64接口")
    
    import base64
    data = request.json
    model_name = data.get("model", "").strip()
    type = _resolve_tts_type(model_name)
    text = data.get("text")
    voice = data.get("voice")
    speed = _safe_float(data.get("speed"), 1.0)
    if speed < 0.25 or speed > 4.0:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] speed参数错误 - 值: {speed}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "speed参数必须在0.25-4.0之间"}), 400
    volume = _safe_int(data.get("volume"), 0)
    pitch = _safe_int(data.get("pitch"), 0)
    locale = data.get("locale", "zh-CN")
    response_format = data.get("response_format", "wav")
    
    logger.info(f"[参数] 文本长度: {len(text) if text else 0}, 语音: {voice}, 语速: {speed}, 音量: {volume}, 音调: {pitch}, 格式: {response_format}, text: {text}")
    
    prompt_audio_path = data.get("prompt_audio_path")
    prompt_text = data.get("prompt_text")
    
    try:
        audio_bytes = asyncio.run(generate_tts_bytes(type=type, text=text, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text))
        if not audio_bytes:
            base64_str = ""
        else:
            base64_str = base64.b64encode(audio_bytes).decode('utf-8')
        
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] TTS Base64生成成功 - 数据大小: {len(audio_bytes)} bytes, 格式: {response_format}, 耗时: {elapsed_time:.3f}秒")
        
        return jsonify({"status": "success", "base64": base64_str, "format": response_format})
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] TTS Base64生成失败 - 错误信息: {str(e)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": str(e)}), 500

# 5. TTS生成API - 流式响应
@bp_api.route('/api/oddtts/stream', methods=['POST'])
def api_tts_stream():
    start_time = time.time()
    logger.info("[请求] TTS流式接口")
    
    try:
        data = request.json
    except Exception:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 请求格式错误 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "请求必须是JSON格式"}), 400
    
    model_name = data.get("model", "").strip()
    type = _resolve_tts_type(model_name)
    text = data.get("text")
    voice = data.get("voice")
    speed = _safe_float(data.get("speed"), 1.0)
    if speed < 0.25 or speed > 4.0:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] speed参数错误 - 值: {speed}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "speed参数必须在0.25-4.0之间"}), 400
    volume = _safe_int(data.get("volume"), 0)
    pitch = _safe_int(data.get("pitch"), 0)
    locale = data.get("locale", "zh-CN")
    response_format = data.get("response_format", "wav")
    prompt_audio_path = data.get("prompt_audio_path")
    prompt_text = data.get("prompt_text")
    
    logger.info(f"[参数] 文本长度: {len(text) if text else 0}, 语音: {voice}, 语速: {speed}, 音量: {volume}, 音调: {pitch}, 格式: {response_format}, text: {text}")
    
    if not text:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 缺少必需参数: text - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "缺少必需参数: text"}), 400
    if not voice:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 缺少必需参数: voice - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "缺少必需参数: voice"}), 400
    
    generation_start_time = time.time()
    
    async def async_generate():
        try:
            async for chunk in generate_tts_stream(type=type, text=text, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text):
                yield chunk
        
            generation_time = time.time() - generation_start_time
            logger.info(f"[完成] TTS流式生成完成 - 格式: {response_format}, 生成耗时: {generation_time:.3f}秒")
        except Exception as e:
            generation_time = time.time() - generation_start_time
            logger.error(f"[错误] TTS流式生成失败 - 错误信息: {str(e)}, 生成耗时: {generation_time:.3f}秒")
            yield str(e).encode('utf-8')
    
    def generate():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            async_gen = async_generate()
            while True:
                try:
                    chunk = loop.run_until_complete(async_gen.__anext__())
                    yield chunk
                except StopAsyncIteration:
                    break
                except Exception as e:
                    yield str(e).encode('utf-8')
                    break
        finally:
            loop.close()
    
    try:
        mimetype = "audio/mpeg" if response_format == "mp3" else "audio/wav"
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] TTS流式接口响应成功 - MIME类型: {mimetype}, 总耗时: {elapsed_time:.3f}秒")
        return Response(generate(), mimetype=mimetype)
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] TTS流式接口响应失败 - 错误信息: {str(e)}, 总耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": str(e)}), 500

# 播放音频文件
@bp_api.route('/play')
def play_audio():
    start_time = time.time()
    logger.info("[请求] 播放音频接口")
    
    import urllib.parse
    file_path = request.args.get('path', '')
    
    logger.info(f"[参数] 文件路径: {file_path}")
    
    if file_path:
        file_path = urllib.parse.unquote(file_path)
        if os.path.exists(file_path):
            elapsed_time = time.time() - start_time
            logger.info(f"[响应] 播放音频成功 - 文件: {file_path}, 耗时: {elapsed_time:.3f}秒")
            # 让 Flask 自动根据文件扩展名检测 MIME 类型
            return send_file(file_path)
    
    elapsed_time = time.time() - start_time
    logger.warning(f"[响应] 文件未找到 - 路径: {file_path}, 耗时: {elapsed_time:.3f}秒")
    return "File not found", 404

# 下载音频文件
@bp_api.route('/download')
def download_audio():
    start_time = time.time()
    logger.info("[请求] 下载音频接口")
    
    import urllib.parse
    from pathlib import Path
    
    file_path = request.args.get('path', '')
    
    logger.info(f"[参数] 文件路径: {file_path}")
    
    if file_path:
        file_path = urllib.parse.unquote(file_path)
        if os.path.exists(file_path):
            elapsed_time = time.time() - start_time
            # 根据文件扩展名动态设置 MIME 类型和下载名称
            file_ext = Path(file_path).suffix.lower()
            mime_types = {
                '.wav': 'audio/wav',
                '.mp3': 'audio/mpeg',
                '.ogg': 'audio/ogg',
                '.flac': 'audio/flac',
                '.aac': 'audio/aac',
            }
            mimetype = mime_types.get(file_ext, 'audio/mpeg')
            download_name = f'oddtts_audio{file_ext}'
            
            logger.info(f"[响应] 下载音频成功 - 文件: {file_path}, 类型: {mimetype}, 耗时: {elapsed_time:.3f}秒")
            return send_file(file_path, as_attachment=True, download_name=download_name, mimetype=mimetype)
    
    elapsed_time = time.time() - start_time
    logger.warning(f"[响应] 文件未找到 - 路径: {file_path}, 耗时: {elapsed_time:.3f}秒")
    return "File not found", 404

# OpenAI兼容API
@bp_api.route('/v1/models', methods=['GET'])
def openai_list_models():
    start_time = time.time()
    logger.info("[请求] OpenAI模型列表接口")

    models = []
    for tts_type in ODDTTS_TYPE:
        if tts_type == ODDTTS_TYPE.UNKNOWN:
            continue
        if not _is_model_enabled(tts_type.name, tts_type.enable):
            continue
        model_id = f'oddtts-{tts_type.name.lower().replace("oddtts_", "").replace("_", "-")}'
        models.append({
            "id": model_id,
            "object": "model",
            "created": 1700000000,
            "owned_by": "oddtts",
            "permission": [],
            "root": tts_type.name,
            "parent": None
        })

    elapsed_time = time.time() - start_time
    logger.info(f"[响应] OpenAI模型列表完成 - 模型数量: {len(models)}, 耗时: {elapsed_time:.3f}秒")

    default_type = config.oddtts_cfg["tts_type"]
    return jsonify({
        "object": "list",
        "data": models,
        "model": default_type.value if hasattr(default_type, 'value') else str(default_type)
    })

@bp_api.route('/v1/audio/speech', methods=['POST'])
def openai_create_speech():
    start_time = time.time()
    logger.info("[请求] OpenAI speech接口")
    
    try:
        data = request.json
    except Exception:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 请求格式错误 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "请求必须是JSON格式"}), 400
    
    text = data.get("input")
    if not text:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 缺少必需参数: input - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "缺少必需参数: input"}), 400
    
    voice = data.get("voice")
    if not voice:
        if voice_options:
            voice = voice_options[0]
            logger.info(f"[参数] 未指定 voice，使用默认: {voice}")
        else:
            elapsed_time = time.time() - start_time
            logger.warning(f"[响应] 无可用音色 - 耗时: {elapsed_time:.3f}秒")
            return jsonify({"error": "无可用音色"}), 400
    
    speed = data.get("speed", 1.0)
    try:
        speed = float(speed)
    except (ValueError, TypeError):
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] speed参数格式错误 - 值: {speed}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "speed参数必须是数值"}), 400
    
    response_format = data.get("response_format", "mp3")
    
    if speed < 0.25 or speed > 4.0:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] speed参数错误 - 值: {speed}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": "speed参数必须在0.25-4.0之间"}), 400
    
    locale = data.get("locale", "zh-CN")

    # 支持请求级 model 参数路由
    model_name = data.get("model")
    if model_name:
        try:
            type = single_tts_driver.resolve_model_name(model_name)
        except ValueError as e:
            elapsed_time = time.time() - start_time
            logger.warning(f"[响应] model参数错误 - 值: {model_name}, 错误: {e}, 耗时: {elapsed_time:.3f}秒")
            return jsonify({"error": str(e)}), 400
    else:
        type = config.oddtts_cfg["tts_type"]

    volume = _safe_int(data.get("volume"), 0)
    pitch = _safe_int(data.get("pitch"), 0)
    prompt_audio_path = data.get("prompt_audio_path")
    prompt_text = data.get("prompt_text")
    stream_raw = data.get("stream", False)
    if isinstance(stream_raw, str):
        stream_enabled = stream_raw.strip().lower() in ("true", "1", "yes", "on")
    else:
        # 部分 SDK 会把 stream 发成 1 / 1.0，按 bool 语义处理
        stream_enabled = bool(stream_raw)

    # Audio8 / MOSS-Nano / IndexTTS 无语速参数，靠 bytes 路径的 ffmpeg 后处理补偿语速；
    # 本接口本身是缓冲后整段返回，故 speed 非 1.0 时改走 bytes 路径
    use_bytes_path = type.speed_postprocess and abs(speed - 1.0) >= 0.01

    # 整段合成的引擎（LuxTTS / Kokoro / Audio8 …）首包延迟恒等于整段生成耗时，
    # 需要按句切分才能压低首包；native_stream 引擎本身逐块产出，再分段反而要把
    # 每段缓冲完才发，会把首包从 ~0.2s 拖到 1~2s，因此不分段
    segments = [text]
    if stream_enabled and not use_bytes_path and not type.native_stream:
        segments = split_text_into_chunks(text, max_len=SPEECH_STREAM_SEGMENT_LEN)

    logger.info(f"[参数] 文本长度: {len(text)}, 分段数: {len(segments)}, 流式: {stream_enabled}, 语音: {voice}, 语速: {speed}, 音量: {volume}, 音调: {pitch}, 格式: {response_format}, model: {model_name or type.name}, text: {text}")
    
    generation_start_time = time.time()

    async def async_generate():
        audio_buffer = io.BytesIO()
        audio_duration = 0.0
        try:
            if use_bytes_path:
                logger.info(f"[模式] {type.name} 无语速参数，走 bytes 路径做后处理变速: speed={speed:.2f}")
                chunk = await generate_tts_bytes(type=type, text=text, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text)
                audio_buffer.write(chunk)
                audio_duration = audio_bytes_duration(chunk)
                yield chunk
            elif len(segments) > 1:
                logger.info(f"[模式] {type.name} 非流式引擎，分段合成: {len(segments)} 段（每段≤{SPEECH_STREAM_SEGMENT_LEN} 字）")
                header_sent = False
                for seg_idx, segment in enumerate(segments):
                    seg_bytes = b""
                    async for chunk in generate_tts_stream(type=type, text=segment, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text):
                        seg_bytes += chunk
                    if not seg_bytes:
                        logger.warning(
                            f"[分段] {seg_idx + 1}/{len(segments)} 无音频输出，已跳过 - 文本: {segment[:20]}"
                        )
                        continue
                    header, body = split_wav_chunks(seg_bytes)
                    if not header and seg_bytes[:4] == b"RIFF":
                        # 解析 data 块失败时 split_wav_chunks 会回退成整份文件，
                        # 直接拼进流里会把内嵌 WAV 头当成 PCM 播放，宁可丢弃该段
                        logger.warning(
                            f"[分段] {seg_idx + 1}/{len(segments)} 解析 WAV data 块失败，已跳过"
                        )
                        continue
                    if header_sent:
                        # 容器头只在首个真正输出的分段发一次：用 header_sent 而不是
                        # seg_idx == 0，否则首段为空被跳过时会丢掉整个流的头
                        header = b""
                        body = strip_id3v2(body)
                    else:
                        header_sent = True
                    audio_buffer.write(header + body)
                    audio_duration += audio_bytes_duration(seg_bytes)
                    yield header + body
                    logger.info(
                        f"[分段] {seg_idx + 1}/{len(segments)} 完成 - 文本长度: {len(segment)}, "
                        f"字节: {len(header) + len(body)}, 已耗时: {time.time() - generation_start_time:.3f}秒"
                    )
            else:
                async for chunk in generate_tts_stream(type=type, text=text, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text):
                    audio_buffer.write(chunk)
                    yield chunk
                audio_duration = audio_bytes_duration(audio_buffer.getvalue())
            
            generation_time = time.time() - generation_start_time

            # 计算音频时长和 RTF；mp3 等 soundfile 解析不了的格式不硬写成 0，
            # 否则日志会误导成“RTF 极低”
            duration_text = f"{audio_duration:.2f}" if audio_duration > 0 else "-"
            rtf_text = f"{generation_time / audio_duration:.3f}" if audio_duration > 0 else "-"

            logger.info(
                f"[完成] OpenAI speech生成完成 - 格式: {response_format}, 生成耗时: {generation_time:.3f}秒, "
                f"音频时长: {duration_text}秒, RTF: {rtf_text}"
            )
        except Exception as e:
            generation_time = time.time() - generation_start_time
            logger.error(f"[错误] OpenAI speech生成失败 - 错误信息: {str(e)}, 生成耗时: {generation_time:.3f}秒")
            yield str(e).encode('utf-8')
    
    def generate():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            async_gen = async_generate()
            while True:
                try:
                    chunk = loop.run_until_complete(async_gen.__anext__())
                    yield chunk
                except StopAsyncIteration:
                    break
                except Exception as e:
                    yield str(e).encode('utf-8')
                    break
        finally:
            loop.close()
    
    try:
        mimetype = "audio/mpeg" if response_format == "mp3" else "audio/wav"
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] OpenAI speech接口响应成功 - MIME类型: {mimetype}, 总耗时: {elapsed_time:.3f}秒")
        return Response(generate(), mimetype=mimetype, headers={"Content-Disposition": f"attachment; filename=speech.{response_format}"})
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] OpenAI speech接口响应失败 - 错误信息: {str(e)}, 总耗时: {elapsed_time:.3f}秒")
        return jsonify({"error": str(e)}), 500

# =============================================================================
# WebSocket 实时语音合成
# =============================================================================

def websocket_speech(ws):
    """WebSocket 实时语音合成接口。

    客户端先发送 JSON 文本帧（参数同 /v1/audio/speech），
    服务端依次返回：
      - 文本帧: {"type": "header", "format": "wav", "mode": "single|chunked", "total_chunks": n}
      - （分段模式下每段前）文本帧: {"type": "chunk", "index": 0, "text": "..."}
      - 二进制帧: 音频数据 chunk
      - 文本帧: {"type": "end", "generation_time": 1.234, "total_bytes": 12345}
      - 若出错: {"type": "error", "message": "..."}
    """
    start_time = time.time()
    logger.info("[请求] WebSocket speech接口")

    try:
        # 接收客户端参数
        raw = ws.receive()
        if not raw:
            ws.send(json.dumps({"type": "error", "message": "未收到参数"}))
            return

        try:
            data = json.loads(raw) if isinstance(raw, str) else json.loads(raw.decode('utf-8'))
        except Exception:
            ws.send(json.dumps({"type": "error", "message": "参数必须是JSON格式"}))
            return

        text = data.get("input")
        if not text:
            ws.send(json.dumps({"type": "error", "message": "缺少必需参数: input"}))
            return

        voice = data.get("voice")
        if not voice:
            if voice_options:
                voice = voice_options[0]
            else:
                ws.send(json.dumps({"type": "error", "message": "无可用音色"}))
                return

        speed = _safe_float(data.get("speed"), 1.0)
        if speed < 0.25 or speed > 4.0:
            ws.send(json.dumps({"type": "error", "message": "speed参数必须在0.25-4.0之间"}))
            return

        locale = data.get("locale", "zh-CN")

        # model 参数路由
        model_name = data.get("model")
        if model_name:
            try:
                type = single_tts_driver.resolve_model_name(model_name)
            except ValueError as e:
                ws.send(json.dumps({"type": "error", "message": str(e)}))
                return
        else:
            type = config.oddtts_cfg["tts_type"]

        volume = _safe_int(data.get("volume"), 0)
        pitch = _safe_int(data.get("pitch"), 0)
        response_format = data.get("response_format", "wav")
        prompt_audio_path = data.get("prompt_audio_path")
        prompt_text = data.get("prompt_text")

        # 文本分段：长文本自动切分成小段逐段合成，降低首包延迟
        text = _normalize_text(text)
        segments = split_text_into_chunks(text, max_len=100)
        is_chunked = len(segments) > 1

        logger.info(f"[参数] 文本长度: {len(text)}, 分段数: {len(segments)}, 语音: {voice}, 语速: {speed}, 音量: {volume}, 音调: {pitch}, 格式: {response_format}, model: {model_name or type.name}, text: {text}")

        # 发送 header
        ws.send(json.dumps({"type": "header", "format": response_format, "mode": "chunked" if is_chunked else "single", "total_chunks": len(segments)}))

        # 运行异步生成
        generation_start_time = time.time()
        total_bytes = 0
        WS_CHUNK_SIZE = 32 * 1024  # 32KB 分片，避免单帧过大

        merge_wav = None
        merge_path = None
        merge_token = None

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            for seg_idx, segment in enumerate(segments):
                if is_chunked:
                    # 分段模式：每段开始前发送 chunk 元数据
                    ws.send(json.dumps({"type": "chunk", "index": seg_idx, "text": segment}))

                # 合成当前段
                seg_bytes = b""
                async_gen = generate_tts_stream(type=type, text=segment, voice=voice, speed=speed, volume=volume, pitch=pitch, locale=locale, response_format=response_format, prompt_audio_path=prompt_audio_path, prompt_text=prompt_text)
                while True:
                    try:
                        chunk = loop.run_until_complete(async_gen.__anext__())
                        seg_bytes += chunk
                        # 分片发送二进制音频数据，降低单帧大小
                        for i in range(0, len(chunk), WS_CHUNK_SIZE):
                            ws.send(chunk[i:i+WS_CHUNK_SIZE])
                        total_bytes += len(chunk)
                    except StopAsyncIteration:
                        break
                    except Exception as e:
                        ws.send(json.dumps({"type": "error", "message": str(e)}))
                        return

                # 将当前段追加到合并文件（供后续完整下载）
                if seg_bytes:
                    if response_format == "wav":
                        try:
                            with wave.open(io.BytesIO(seg_bytes), "rb") as w:
                                if merge_wav is None:
                                    merge_token = uuid.uuid4().hex
                                    merge_path = os.path.join(tempfile.gettempdir(), f"oddtts_ws_{merge_token}.wav")
                                    merge_wav = wave.open(merge_path, "wb")
                                    merge_wav.setnchannels(w.getnchannels())
                                    merge_wav.setsampwidth(w.getsampwidth())
                                    merge_wav.setframerate(w.getframerate())
                                merge_wav.writeframes(w.readframes(w.getnframes()))
                        except Exception as e:
                            logger.warning(f"[WebSocket] 合并音频段失败: {e}")
                    elif response_format == "mp3":
                        if merge_path is None:
                            merge_token = uuid.uuid4().hex
                            merge_path = os.path.join(tempfile.gettempdir(), f"oddtts_ws_{merge_token}.mp3")
                        with open(merge_path, "ab") as f:
                            f.write(seg_bytes)
        finally:
            loop.close()
            if merge_wav:
                merge_wav.close()

        generation_time = time.time() - generation_start_time

        # 发送结束标记
        end_msg = {"type": "end", "generation_time": round(generation_time, 3), "total_bytes": total_bytes}
        if merge_token and merge_path and os.path.isfile(merge_path):
            with ws_merge_lock:
                ws_merge_files[merge_token] = merge_path
            end_msg["download_url"] = f"/api/download_ws/{merge_token}"
            end_msg["download_format"] = response_format

        ws.send(json.dumps(end_msg))

        # 服务端主动关闭连接，避免与客户端同时关闭导致竞争条件
        try:
            ws.close()
        except Exception:
            pass

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] WebSocket speech完成 - 生成耗时: {generation_time:.3f}秒, 总字节: {total_bytes}, 总耗时: {elapsed_time:.3f}秒")

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] WebSocket speech失败: {e}, 耗时: {elapsed_time:.3f}秒")
        try:
            # 仅在连接仍存活时发送错误帧，避免二次抛异常
            if getattr(ws, 'connected', False):
                ws.send(json.dumps({"type": "error", "message": str(e)}))
        except Exception:
            pass

# 已加载模型列表 API
@bp_api.route('/api/models/loaded', methods=['GET'])
def api_list_loaded_models():
    start_time = time.time()
    logger.info("[请求] 获取已加载模型列表")

    try:
        models = single_tts_driver.list_loaded_models()
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 已加载模型列表 - 数量: {len(models)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            "success": True,
            "count": len(models),
            "models": models
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 获取已加载模型列表失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500

# 卸载模型 API
@bp_api.route('/api/models/unload', methods=['POST'])
def api_unload_model():
    start_time = time.time()
    logger.info("[请求] 卸载模型接口")

    try:
        data = request.json or {}
        model_name = data.get("model")
        if not model_name:
            return jsonify({"success": False, "error": "缺少 model 参数"}), 400

        single_tts_driver.unload_model(model_name)

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 模型卸载成功 - model: {model_name}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            "success": True,
            "message": f"模型 {model_name} 已卸载"
        })
    except ValueError as e:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 卸载模型参数错误 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 卸载模型失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500

# =============================================================================
# 模型下载状态检测辅助函数
# =============================================================================

MODEL_MARKERS = {
    ODDTTS_TYPE.ODDTTS_KOKORO: "config.json",
    ODDTTS_TYPE.ODDTTS_KOKORO_V1_1: "config.json",
    ODDTTS_TYPE.ODDTTS_AUDIO8_0_1B_ONNX_INT8: "slow_ar_int8.onnx",
    ODDTTS_TYPE.ODDTTS_AUDIO8_0_6B_ONNX_INT4: "slow_ar_int4.onnx",
    ODDTTS_TYPE.ODDTTS_ZIPVOICE: "encoder.int8.onnx",
}

# 不需要本地模型的引擎
NO_LOCAL_MODEL = {
    ODDTTS_TYPE.ODDTTS_EDGETTS,
    ODDTTS_TYPE.ODDTTS_GPTSOVITS,
    ODDTTS_TYPE.ODDTTS_QWEN_TTS,
    ODDTTS_TYPE.ODDTTS_DOUBAO,
    ODDTTS_TYPE.ODDTTS_TENCENT,
}


def _get_model_download_status(tts_type: ODDTTS_TYPE) -> dict:
    """检查指定 TTS 类型的模型下载状态。"""
    from oddtts.utils.model_utils import resolve_model_dir

    if tts_type == ODDTTS_TYPE.UNKNOWN:
        return {"status": "unknown", "path": "", "required": False}

    if tts_type in NO_LOCAL_MODEL:
        return {"status": "not_required", "path": "", "required": False}

    model_dir = resolve_model_dir(tts_type.model_key)

    # 优先使用各引擎自身的 is_model_complete() 检查
    try:
        strategy = single_tts_driver.get_strategy(tts_type)
        if strategy.is_model_complete():
            return {"status": "downloaded", "path": model_dir, "required": True}
        return {"status": "not_downloaded", "path": model_dir, "required": True}
    except Exception as e:
        logger.debug(f"[模型状态] {tts_type.name} 完整性检查失败，回退到 marker 检查: {e}")

    # Fallback: 原有的 marker 检查逻辑
    marker = MODEL_MARKERS.get(tts_type)
    if marker:
        marker_path = os.path.join(model_dir, marker)
        if os.path.isfile(marker_path):
            return {"status": "downloaded", "path": model_dir, "required": True}
        return {"status": "not_downloaded", "path": model_dir, "required": True}

    # 无标记文件时检查目录是否非空
    if os.path.isdir(model_dir) and any(os.scandir(model_dir)):
        return {"status": "downloaded", "path": model_dir, "required": True}
    return {"status": "not_downloaded", "path": model_dir, "required": True}


# =============================================================================
# 模型管理 API
# =============================================================================

def _get_custom_model_download_status(cm: dict) -> dict:
    """检查自定义模型的下载状态。"""
    from oddtts.utils.model_utils import resolve_model_dir
    model_dir = resolve_model_dir(cm["model_key"])
    marker = cm.get("marker_file")
    if marker:
        marker_path = os.path.join(model_dir, marker)
        if os.path.isfile(marker_path):
            return {"status": "downloaded", "path": model_dir, "required": True}
        return {"status": "not_downloaded", "path": model_dir, "required": True}
    if os.path.isdir(model_dir) and any(os.scandir(model_dir)):
        return {"status": "downloaded", "path": model_dir, "required": True}
    return {"status": "not_downloaded", "path": model_dir, "required": True}


def _is_model_enabled(model_name: str, default: bool = True) -> bool:
    """从配置中读取模型的启用状态。未配置时返回默认值（True，保持向后兼容）。"""
    enabled_models = config.oddtts_cfg.get("enabled_models", {})
    return enabled_models.get(model_name, default)


# 获取所有模型列表及下载状态
@bp_api.route('/api/models/all', methods=['GET'])
def api_list_all_models():
    start_time = time.time()
    logger.info("[请求] 获取所有模型列表及下载状态")

    try:
        models = []
        # 内置模型
        for tts_type in ODDTTS_TYPE:
            if tts_type == ODDTTS_TYPE.UNKNOWN:
                continue

            download_info = _get_model_download_status(tts_type)
            model_key = tts_type.model_key

            models.append({
                "id": tts_type.name,
                "name": tts_type.name,
                "display_name": tts_type.display_name,
                "value": tts_type.value,
                "description": tts_type.description,
                "enable": _is_model_enabled(tts_type.name, tts_type.enable),
                "model_key": model_key,
                "download_status": download_info["status"],
                "model_path": download_info["path"],
                "required": download_info["required"],
                "detail": download_info.get("detail", ""),
                "model_name": f'oddtts-{tts_type.name.lower().replace("oddtts_", "").replace("_", "-")}',
                "supported_locales": tts_type.supported_locales,
                "supports_voice_clone": tts_type.supports_voice_clone,
                "speed_range": list(tts_type.speed_range) if tts_type.speed_range else None,
                "is_custom": False,
            })

        # 自定义模型
        for cm in _load_custom_models():
            download_info = _get_custom_model_download_status(cm)
            models.append({
                "id": cm.get("id", cm["model_key"]),
                "name": cm.get("name", cm["model_key"]),
                "value": None,
                "description": cm.get("description", "自定义模型"),
                "enable": True,
                "model_key": cm["model_key"],
                "download_status": download_info["status"],
                "model_path": download_info["path"],
                "required": download_info["required"],
                "detail": "",
                "model_name": cm["model_key"],
                "supported_locales": cm.get("supported_locales", []),
                "speed_range": None,
                "is_custom": True,
            })

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 所有模型列表 - 数量: {len(models)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            "success": True,
            "count": len(models),
            "models": models
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 获取所有模型列表失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


# 下载模型 API
@bp_api.route('/api/models/download', methods=['POST'])
def api_download_model():
    start_time = time.time()
    logger.info("[请求] 下载模型接口")

    try:
        data = request.json or {}
        model_name = data.get("model")
        if not model_name:
            return jsonify({"success": False, "error": "缺少 model 参数"}), 400

        # 判断是内置模型还是自定义模型
        tts_type = None
        custom_model = None
        try:
            tts_type = single_tts_driver.resolve_model_name(model_name)
        except ValueError:
            # 尝试匹配自定义模型
            for cm in _load_custom_models():
                if cm.get("name") == model_name or cm.get("model_key") == model_name or cm.get("id") == model_name:
                    custom_model = cm
                    break
            if custom_model is None:
                return jsonify({"success": False, "error": f"未知模型: {model_name}"}), 400

        if tts_type is not None:
            # 内置模型
            if tts_type in NO_LOCAL_MODEL:
                return jsonify({"success": True, "message": "该引擎无需下载模型"})

            status = _get_model_download_status(tts_type)
            if status["status"] == "downloaded":
                return jsonify({"success": True, "message": "模型已下载", "path": status["path"]})

            task_id = _new_download_task(model_name)

            def do_download():
                try:
                    _update_download_task(task_id, "downloading", f"开始下载 {tts_type.name}...", 10)
                    logger.info(f"[模型下载] 开始下载模型: {tts_type.name}")
                    strategy = single_tts_driver.get_strategy(tts_type)
                    _update_download_task(task_id, "downloading", f"正在下载 {tts_type.name}，请耐心等待...", 30)
                    asyncio.run(strategy.preload())
                    _update_download_task(task_id, "completed", f"模型 {tts_type.name} 下载完成", 100)
                    logger.info(f"[模型下载] 模型下载并加载成功: {tts_type.name}")
                except Exception as e:
                    _update_download_task(task_id, "failed", f"下载失败: {e}", 0)
                    logger.error(f"[模型下载] 模型下载失败: {tts_type.name}, 错误: {e}")

            thread = threading.Thread(target=do_download, daemon=True)
            thread.start()

            elapsed_time = time.time() - start_time
            logger.info(f"[响应] 下载任务已启动 - model: {model_name}, task_id: {task_id}, 耗时: {elapsed_time:.3f}秒")
            return jsonify({
                "success": True,
                "message": "下载任务已启动",
                "model": model_name,
                "task_id": task_id,
                "target_path": status.get("path", "")
            })
        else:
            # 自定义模型：使用通用下载接口
            status = _get_custom_model_download_status(custom_model)
            if status["status"] == "downloaded":
                return jsonify({"success": True, "message": "模型已下载", "path": status["path"]})

            repo_id = custom_model.get("repo_id")
            if not repo_id:
                return jsonify({"success": False, "error": "自定义模型未配置下载源(repo_id)"}), 400

            task_id = _new_download_task(model_name)
            model_dir = status["path"]

            def do_download_custom():
                try:
                    _update_download_task(task_id, "downloading", f"开始下载 {custom_model['name']}...", 10)
                    from oddtts.utils.model_utils import download_model
                    _update_download_task(task_id, "downloading", f"正在下载 {custom_model['name']}...", 30)
                    download_model(repo_id=repo_id, local_dir=model_dir)
                    _update_download_task(task_id, "completed", f"模型 {custom_model['name']} 下载完成", 100)
                    logger.info(f"[模型下载] 自定义模型下载成功: {custom_model['name']}")
                except Exception as e:
                    _update_download_task(task_id, "failed", f"下载失败: {e}", 0)
                    logger.error(f"[模型下载] 自定义模型下载失败: {custom_model['name']}, 错误: {e}")

            thread = threading.Thread(target=do_download_custom, daemon=True)
            thread.start()

            return jsonify({
                "success": True,
                "message": "下载任务已启动",
                "model": model_name,
                "task_id": task_id,
                "target_path": model_dir
            })

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 下载模型失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


# SSE 下载进度推送
@bp_api.route('/api/models/download/stream', methods=['GET'])
def api_download_stream():
    task_id = request.args.get('task_id', '')
    if not task_id or task_id not in download_tasks:
        return jsonify({"success": False, "error": "无效的任务ID"}), 400

    def generate():
        import time
        last_status = None
        last_msg = None
        # 最多轮询 30 分钟
        for _ in range(3600):
            task = download_tasks.get(task_id)
            if task is None:
                yield f"data: {json.dumps({'status': 'failed', 'message': '任务不存在'}, ensure_ascii=False)}\n\n"
                break
            current = {
                "status": task.get("status"),
                "message": task.get("message"),
                "progress": task.get("progress", 0),
                "model_name": task.get("model_name"),
            }
            if current["status"] != last_status or current["message"] != last_msg:
                yield f"data: {json.dumps(current, ensure_ascii=False)}\n\n"
                last_status = current["status"]
                last_msg = current["message"]
            if current["status"] in ("completed", "failed"):
                break
            time.sleep(1)
        # 结束流
        yield f"data: {json.dumps({'status': 'closed', 'message': '连接关闭'}, ensure_ascii=False)}\n\n"

    return Response(generate(), mimetype='text/event-stream')


# 删除模型 API（同时删除已下载文件）
@bp_api.route('/api/models/delete', methods=['POST'])
def api_delete_model():
    start_time = time.time()
    logger.info("[请求] 删除模型接口")

    try:
        data = request.json or {}
        model_id = data.get("id") or data.get("model")
        is_custom = data.get("is_custom", False)

        if not model_id:
            return jsonify({"success": False, "error": "缺少模型ID参数"}), 400

        from oddtts.utils.model_utils import resolve_model_dir

        if not is_custom:
            # 内置模型
            try:
                tts_type = single_tts_driver.resolve_model_name(model_id)
            except ValueError:
                # 尝试通过名称匹配
                tts_type = None
                for t in ODDTTS_TYPE:
                    if t.name == model_id:
                        tts_type = t
                        break
                if tts_type is None:
                    return jsonify({"success": False, "error": "未知模型"}), 400

            model_dir = resolve_model_dir(tts_type.model_key)

            # 如果模型已加载，先卸载
            model_name = f'oddtts-{tts_type.name.lower().replace("oddtts_", "").replace("_", "-")}'
            try:
                single_tts_driver.unload_model(model_name)
                logger.info(f"[模型删除] 已卸载模型: {tts_type.name}")
            except ValueError:
                pass  # 模型未加载

            # 删除模型目录
            if os.path.isdir(model_dir):
                try:
                    shutil.rmtree(model_dir)
                    logger.info(f"[模型删除] 已删除模型目录: {model_dir}")
                except Exception as e:
                    logger.error(f"[模型删除] 删除目录失败: {model_dir}, 错误: {e}")
                    return jsonify({"success": False, "error": f"删除模型文件失败: {e}"}), 500
            else:
                logger.info(f"[模型删除] 模型目录不存在，无需删除: {model_dir}")
        else:
            # 自定义模型
            custom_models = _load_custom_models()
            target = None
            for cm in custom_models:
                if cm.get("id") == model_id or cm.get("model_key") == model_id:
                    target = cm
                    break
            if target is None:
                return jsonify({"success": False, "error": "自定义模型不存在"}), 404

            model_dir = resolve_model_dir(target["model_key"])
            if os.path.isdir(model_dir):
                try:
                    shutil.rmtree(model_dir)
                    logger.info(f"[模型删除] 已删除自定义模型目录: {model_dir}")
                except Exception as e:
                    logger.error(f"[模型删除] 删除自定义模型目录失败: {model_dir}, 错误: {e}")
                    return jsonify({"success": False, "error": f"删除模型文件失败: {e}"}), 500

            # 从列表中移除
            custom_models = [cm for cm in custom_models if cm.get("id") != target.get("id")]
            _save_custom_models(custom_models)

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 模型删除完成 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": True, "message": "模型已删除"})

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 删除模型失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


# 自定义模型管理 API
@bp_api.route('/api/models/custom', methods=['GET'])
def api_list_custom_models():
    return jsonify({"success": True, "models": _load_custom_models()})


@bp_api.route('/api/models/custom', methods=['POST'])
def api_add_custom_model():
    try:
        data = request.json or {}
        name = data.get("name", "").strip()
        model_key = data.get("model_key", "").strip()
        description = data.get("description", "").strip()
        marker_file = data.get("marker_file", "").strip() or None
        repo_id = data.get("repo_id", "").strip() or None
        supported_locales = data.get("supported_locales", [])

        if not name:
            return jsonify({"success": False, "error": "模型名称不能为空"}), 400
        if not model_key:
            return jsonify({"success": False, "error": "模型目录名(model_key)不能为空"}), 400

        # 安全检查
        if '..' in model_key or '/' in model_key or '\\' in model_key:
            return jsonify({"success": False, "error": "model_key 不能包含路径分隔符"}), 400

        models = _load_custom_models()
        # 检查是否已存在
        for cm in models:
            if cm["model_key"] == model_key:
                return jsonify({"success": False, "error": "该模型目录已存在"}), 400

        new_model = {
            "id": str(uuid.uuid4()),
            "name": name,
            "model_key": model_key,
            "description": description or "自定义模型",
            "marker_file": marker_file,
            "repo_id": repo_id,
            "supported_locales": supported_locales if isinstance(supported_locales, list) else [],
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        models.append(new_model)
        _save_custom_models(models)

        return jsonify({"success": True, "model": new_model})
    except Exception as e:
        logger.error(f"[错误] 添加自定义模型失败: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/models/custom/<model_id>', methods=['DELETE'])
def api_delete_custom_model_entry(model_id):
    try:
        models = _load_custom_models()
        target = None
        for cm in models:
            if cm.get("id") == model_id:
                target = cm
                break
        if target is None:
            return jsonify({"success": False, "error": "自定义模型不存在"}), 404

        models = [cm for cm in models if cm.get("id") != model_id]
        _save_custom_models(models)
        return jsonify({"success": True, "message": "已删除自定义模型条目"})
    except Exception as e:
        logger.error(f"[错误] 删除自定义模型条目失败: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# =============================================================================
# 云端引擎配置 API
# =============================================================================

@bp_api.route('/api/cloud-config/<engine_name>', methods=['GET'])
def api_get_cloud_config(engine_name):
    """获取指定云端引擎的配置（不包含敏感字段明文）。"""
    start_time = time.time()
    logger.info(f"[请求] 获取云端配置 - engine={engine_name}")
    try:
        from oddtts.utils.cloud_config import get_cloud_config
        cfg = get_cloud_config(engine_name)
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 云端配置获取成功 - engine={engine_name}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            "success": True,
            "engine": engine_name,
            "base_url": cfg.get("base_url", ""),
            "model": cfg.get("model", ""),
            "voice": cfg.get("voice", ""),
            "api_key_configured": bool(cfg.get("api_key")),
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 获取云端配置失败 - engine={engine_name}, 错误: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/cloud-config/<engine_name>', methods=['POST'])
def api_save_cloud_config(engine_name):
    """保存指定云端引擎的配置。"""
    start_time = time.time()
    logger.info(f"[请求] 保存云端配置 - engine={engine_name}")
    try:
        data = request.json or {}
        from oddtts.utils.cloud_config import save_cloud_config

        # 先读取旧配置，支持增量更新
        from oddtts.utils.cloud_config import get_cloud_config
        old_cfg = get_cloud_config(engine_name)

        new_cfg = {
            "base_url": data.get("base_url", old_cfg.get("base_url", "")).strip(),
            "api_key": data.get("api_key", old_cfg.get("api_key", "")).strip(),
            "model": data.get("model", old_cfg.get("model", "")).strip(),
            "voice": data.get("voice", old_cfg.get("voice", "")).strip(),
        }
        save_cloud_config(engine_name, new_cfg)

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 云端配置保存成功 - engine={engine_name}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            "success": True,
            "message": f"{engine_name} 配置已保存",
            "base_url": new_cfg["base_url"],
            "model": new_cfg["model"],
            "voice": new_cfg["voice"],
            "api_key_configured": bool(new_cfg["api_key"]),
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 保存云端配置失败 - engine={engine_name}, 错误: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/cloud-config', methods=['GET'])
def api_list_cloud_configs():
    """列出所有云端引擎配置（不包含 api_key）。"""
    start_time = time.time()
    logger.info("[请求] 列出所有云端配置")
    try:
        from oddtts.utils.cloud_config import list_cloud_configs
        raw = list_cloud_configs()
        result = {}
        for engine, cfg in raw.items():
            result[engine] = {
                "base_url": cfg.get("base_url", ""),
                "model": cfg.get("model", ""),
                "voice": cfg.get("voice", ""),
                "api_key_configured": bool(cfg.get("api_key")),
            }
        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 云端配置列表 - 数量: {len(result)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": True, "configs": result})
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 列出云端配置失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


# 配置管理 API
@bp_api.route('/api/config/tts-types', methods=['GET'])
def api_get_tts_types():

    tts_types = []
    for t in ODDTTS_TYPE:
        download_info = _get_model_download_status(t)
        tts_types.append({
            'value': t.value,
            'name': t.name,
            'display_name': t.display_name,
            'description': t.description,
            'enable': _is_model_enabled(t.name, t.enable),
            'supports_voice_clone': t.supports_voice_clone,
            'speed_range': list(t.speed_range) if t.speed_range else None,
            'download_status': download_info['status']
        })

    current_type = config.oddtts_cfg.get('tts_type')
    current_info = None
    if current_type:
        download_info = _get_model_download_status(current_type)
        current_info = {
            'value': current_type.value,
            'name': current_type.name,
            'display_name': current_type.display_name,
            'description': current_type.description,
            'enable': _is_model_enabled(current_type.name, current_type.enable),
            'speed_range': list(current_type.speed_range) if current_type.speed_range else None,
            'download_status': download_info['status']
        }

    return jsonify({
        'types': tts_types,
        'current': current_info
    })


@bp_api.route('/api/config/enabled-models', methods=['POST'])
def api_save_enabled_models():
    """保存模型启用状态。请求体: { "ODDTTS_EDGETTS": true, "ODDTTS_KOKORO_V1_1": false, ... }"""
    try:
        data = request.json or {}
        if not isinstance(data, dict):
            return jsonify({'success': False, 'error': '请求体必须是 JSON 对象'}), 400

        # 只保留有效的布尔值，过滤掉非布尔值
        enabled_models = config.oddtts_cfg.get("enabled_models", {})
        updated = []
        for key, val in data.items():
            if not isinstance(key, str) or not key.startswith("ODDTTS_"):
                continue
            if isinstance(val, bool):
                enabled_models[key] = val
                updated.append(f"{key}: {'启用' if val else '禁用'}")
            else:
                return jsonify({'success': False, 'error': f'{key} 必须是布尔值'}), 400

        config.oddtts_cfg["enabled_models"] = enabled_models

        from oddtts.utils.config_loader import save_config
        save_config(config.oddtts_cfg)
        logger.info(f"[配置] 模型启用状态已更新: {', '.join(updated)}")

        return jsonify({
            'success': True,
            'message': '模型启用状态已保存: ' + '; '.join(updated) if updated else '无变化',
            'enabled_models': enabled_models
        })
    except Exception as e:
        logger.error(f"[错误] 保存模型启用状态失败: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# 获取当前完整配置
@bp_api.route('/api/config/current', methods=['GET'])
def api_get_current_config():
    start_time = time.time()
    logger.info("[请求] 获取当前配置")

    try:
        current_type = config.oddtts_cfg.get('tts_type')
        current_type_info = None
        if current_type:
            current_type_info = {
                'value': current_type.value,
                'name': current_type.name,
                'description': current_type.description,
            }

        import os
        from oddtts.oddtts_config import _get_default_user_dir
        from oddtts.utils.model_utils import get_data_root

        model_base_dir = config.oddtts_cfg.get('model_base_dir', '')
        if not model_base_dir:
            model_base_dir_display = _get_default_user_dir('models')
        elif os.path.isabs(model_base_dir):
            model_base_dir_display = model_base_dir
        else:
            model_base_dir_display = os.path.join(get_data_root(), model_base_dir)

        voices_base_dir = config.oddtts_cfg.get('voices_base_dir', '')
        if not voices_base_dir:
            voices_base_dir_display = _get_default_user_dir('voices')
        elif os.path.isabs(voices_base_dir):
            voices_base_dir_display = voices_base_dir
        else:
            voices_base_dir_display = os.path.join(get_data_root(), voices_base_dir)

        cfg = {
            'tts_type': current_type_info,
            'model_base_dir': model_base_dir,
            'model_base_dir_display': model_base_dir_display,
            'voices_base_dir': voices_base_dir,
            'voices_base_dir_display': voices_base_dir_display,
            'preload_model': config.oddtts_cfg.get('preload_model', True),
            'enable_gpu': config.oddtts_cfg.get('enable_gpu', False),
            'disable_stream': config.oddtts_cfg.get('disable_stream', False),
            'concurrent_thread': config.oddtts_cfg.get('concurrent_thread', 8),
            'task_max_workers': config.oddtts_cfg.get('task_max_workers', 2),
            'gptsovits_api_url': config.oddtts_cfg.get('gptsovits_api_url', ''),
        }

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 获取当前配置完成 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            'success': True,
            'config': cfg
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 获取当前配置失败: {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({'success': False, 'error': str(e)}), 500

@bp_api.route('/api/config/save', methods=['POST'])
def api_save_config():
    global single_tts_driver

    try:
        data = request.json or {}
        tts_type_value = data.get('tts_type')
        if isinstance(tts_type_value, str) and tts_type_value.isdigit():
            tts_type_value = int(tts_type_value)
        model_base_dir = data.get('model_base_dir')
        preload_model = data.get('preload_model')
        enable_gpu = data.get('enable_gpu')
        disable_stream = data.get('disable_stream')
        concurrent_thread = data.get('concurrent_thread')
        task_max_workers = data.get('task_max_workers')
        voices_base_dir = data.get('voices_base_dir')

        has_any_param = any(p is not None for p in [
            tts_type_value, model_base_dir, preload_model, enable_gpu,
            disable_stream, concurrent_thread, task_max_workers, voices_base_dir
        ])
        if not has_any_param:
            return jsonify({'success': False, 'error': '缺少配置参数'}), 400

        updated_items = []

        # ---------- 处理 model_base_dir 变更 ----------
        if model_base_dir is not None:
            model_base_dir = model_base_dir.strip()
            if not model_base_dir:
                return jsonify({'success': False, 'error': 'model_base_dir 不能为空'}), 400

            # 安全检查：禁止路径遍历
            if '..' in model_base_dir:
                return jsonify({'success': False, 'error': 'model_base_dir 不能包含路径遍历符号 ..'}), 400

            old_dir = config.oddtts_cfg.get('model_base_dir', 'models')
            if old_dir != model_base_dir:
                config.oddtts_cfg['model_base_dir'] = model_base_dir
                try:
                    from oddtts.utils.config_loader import save_config
                    save_config(config.oddtts_cfg)
                    logger.info(f"[配置] model_base_dir 已更新: {old_dir} -> {model_base_dir}")
                    updated_items.append(f"模型根目录: {model_base_dir}")
                except Exception as e:
                    logger.error(f"[配置] 保存 model_base_dir 失败: {e}")
                    return jsonify({'success': False, 'error': f'保存 model_base_dir 失败: {e}'}), 500


            else:
                updated_items.append(f"模型根目录: 无变化 ({model_base_dir})")

        # ---------- 处理 tts_type 变更 ----------
        if tts_type_value is not None:
            try:
                tts_type = ODDTTS_TYPE(tts_type_value)
            except ValueError:
                return jsonify({'success': False, 'error': '无效的 TTS 类型'}), 400

            current_type = config.oddtts_cfg.get('tts_type')
            if isinstance(current_type, str):
                try:
                    from oddtts.oddtts_params import ODDTTS_TYPE as ODDTTS_TYPE_Class
                    current_type = ODDTTS_TYPE_Class[current_type]
                except (KeyError, ImportError) as e:
                    logger.warning(f"[配置] 无法将字符串 '{current_type}' 转换为枚举: {e}")

            if current_type == tts_type:
                updated_items.append(f"TTS引擎: 无变化 ({tts_type.name})")
            else:
                config.oddtts_cfg['tts_type'] = tts_type
                try:
                    from oddtts.utils.config_loader import save_config
                    save_config(config.oddtts_cfg)
                    logger.info(f"[配置] TTS类型已更新: {tts_type.name}")
                    updated_items.append(f"TTS引擎: {tts_type.name}")
                except Exception as e:
                    return jsonify({'success': False, 'error': f'保存 tts_type 失败: {e}'}), 500

                # 重新初始化 TTS 驱动（一次性赋值，避免出现 None 窗口让在飞请求丢段）
                single_tts_driver = OddTTSDriver(tts_type)

                try:
                    import asyncio
                    asyncio.run(single_tts_driver.preload())
                except Exception as e:
                    logger.warning(f"[配置] 新引擎预加载失败（可稍后自动重试）: {e}")

                load_voices()

        # ---------- 处理其他通用配置项 ----------
        # preload_model
        if preload_model is not None:
            val = bool(preload_model)
            config.oddtts_cfg['preload_model'] = val
            updated_items.append(f"预加载模型: {'已启用' if val else '已禁用'}")

        # enable_gpu
        if enable_gpu is not None:
            val = bool(enable_gpu)
            config.oddtts_cfg['enable_gpu'] = val
            updated_items.append(f"GPU加速: {'已启用' if val else '已禁用'}")

        # disable_stream
        if disable_stream is not None:
            val = bool(disable_stream)
            config.oddtts_cfg['disable_stream'] = val
            updated_items.append(f"禁用流式: {'已启用' if val else '已禁用'}")

        # concurrent_thread
        if concurrent_thread is not None:
            try:
                val = int(concurrent_thread)
                if val <= 0:
                    val = 4
                config.oddtts_cfg['concurrent_thread'] = val
                updated_items.append(f"并发线程数: {val}")
            except (ValueError, TypeError):
                return jsonify({'success': False, 'error': 'concurrent_thread 必须是正整数'}), 400

        # task_max_workers
        if task_max_workers is not None:
            try:
                val = int(task_max_workers)
                if val <= 0:
                    val = 1
                config.oddtts_cfg['task_max_workers'] = val
                updated_items.append(f"任务最大并发数: {val}")
            except (ValueError, TypeError):
                return jsonify({'success': False, 'error': 'task_max_workers 必须是正整数'}), 400

        # voices_base_dir
        if voices_base_dir is not None:
            voices_base_dir = str(voices_base_dir).strip()
            if not voices_base_dir:
                return jsonify({'success': False, 'error': 'voices_base_dir 不能为空'}), 400
            if '..' in voices_base_dir:
                return jsonify({'success': False, 'error': 'voices_base_dir 不能包含路径遍历符号 ..'}), 400

            old_dir = config.oddtts_cfg.get('voices_base_dir', 'voices')
            if old_dir != voices_base_dir:
                config.oddtts_cfg['voices_base_dir'] = voices_base_dir
                try:
                    from oddtts.utils.config_loader import save_config
                    save_config(config.oddtts_cfg)
                    logger.info(f"[配置] voices_base_dir 已更新: {old_dir} -> {voices_base_dir}")
                    updated_items.append(f"克隆音色目录: {voices_base_dir}")
                except Exception as e:
                    logger.error(f"[配置] 保存 voices_base_dir 失败: {e}")
                    return jsonify({'success': False, 'error': f'保存 voices_base_dir 失败: {e}'}), 500
            else:
                updated_items.append(f"克隆音色目录: 无变化 ({voices_base_dir})")

        # 保存 config.json
        if any(p is not None for p in [preload_model, enable_gpu, disable_stream, concurrent_thread, task_max_workers]):
            try:
                from oddtts.utils.config_loader import save_config
                save_config(config.oddtts_cfg)
                logger.info(f"[配置] 通用配置项已保存")
            except Exception as e:
                return jsonify({'success': False, 'error': f'保存配置失败: {e}'}), 500

        return jsonify({
            'success': True,
            'message': '配置已保存: ' + '; '.join(updated_items)
        })

    except Exception as e:
        logger.error(f"[错误] 保存配置失败: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500


# =============================================================================
# 音色克隆管理 API
# =============================================================================

@bp_api.route('/api/voice/clone', methods=['POST'])
def api_clone_voice():
    """上传参考音频并注册克隆音色（multipart/form-data）。

    Form 字段:
        - audio: 音频文件（wav/mp3/flac/m4a/ogg 等）
        - voice_id: 音色标识（必填，只允许字母/数字/下划线/连字符）
        - display_name: 展示名称（可选，默认同 voice_id）
        - engine: 引擎名（可选，默认从当前 TTS 类型推导）
        - locale: 语种（可选，默认 zh-CN）
        - gender: 性别（可选，默认 Unknown）
    """
    start_time = time.time()
    logger.info("[请求] 克隆音色上传接口")

    try:
        if "audio" not in request.files:
            return jsonify({"success": False, "error": "缺少音频文件字段: audio"}), 400

        audio_file = request.files["audio"]
        if audio_file.filename == "":
            return jsonify({"success": False, "error": "音频文件名为空"}), 400

        voice_id = request.form.get("voice_id", "").strip()
        if not voice_id:
            return jsonify({"success": False, "error": "缺少 voice_id 参数"}), 400

        display_name = request.form.get("display_name", voice_id).strip()
        engine = request.form.get("engine", "").strip()
        locale = request.form.get("locale", "zh-CN").strip()
        gender = request.form.get("gender", "Unknown").strip()
        prompt_text = request.form.get("prompt_text", "").strip() or None

        # 未指定 engine 时，从当前 TTS 类型推导
        if not engine:
            current_type = config.oddtts_cfg.get("tts_type")
            if current_type == ODDTTS_TYPE.ODDTTS_MOSS_NANO:
                engine = "moss_nano"
            elif current_type == ODDTTS_TYPE.ODDTTS_ZIPVOICE:
                engine = "zipvoice"
            else:
                engine = current_type.name.lower().replace("oddtts_", "")

        # 保存上传文件到临时目录
        original_filename = secure_filename(audio_file.filename)
        tmp_dir = tempfile.mkdtemp(prefix="oddtts_clone_")
        tmp_path = os.path.join(tmp_dir, original_filename)
        audio_file.save(tmp_path)

        manager = get_voice_clone_manager()
        meta = manager.save_voice(
            engine=engine,
            voice_id=voice_id,
            display_name=display_name,
            audio_file_path=tmp_path,
            locale=locale,
            gender=gender,
            prompt_text=prompt_text,
        )

        # 清理临时文件
        try:
            import shutil
            shutil.rmtree(tmp_dir)
        except Exception:
            pass

        # 重新加载语音列表，让新音色立即生效
        load_voices()

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 克隆音色上传成功 - engine={engine}, voice_id={voice_id}, 耗时: {elapsed_time:.3f}秒")

        return jsonify({
            "success": True,
            "voice": {
                "voice_id": meta["voice_id"],
                "display_name": meta["display_name"],
                "engine": meta["engine"],
                "locale": meta["locale"],
                "gender": meta["gender"],
                "created_at": meta["created_at"],
            },
        })

    except ValueError as e:
        elapsed_time = time.time() - start_time
        logger.warning(f"[响应] 克隆音色参数错误 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 克隆音色上传失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/voice/clone/list', methods=['GET'])
def api_list_cloned_voices():
    """列出所有克隆音色，可按 engine 筛选。"""
    start_time = time.time()
    logger.info("[请求] 克隆音色列表接口")

    try:
        engine = request.args.get("engine", "").strip() or None
        manager = get_voice_clone_manager()
        voices_list = manager.list_voices(engine)

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 克隆音色列表 - 数量: {len(voices_list)}, 耗时: {elapsed_time:.3f}秒")

        return jsonify({
            "success": True,
            "count": len(voices_list),
            "voices": voices_list,
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 克隆音色列表失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/voice/clone/<engine>/<voice_id>', methods=['DELETE'])
def api_delete_cloned_voice(engine, voice_id):
    """删除指定克隆音色。"""
    start_time = time.time()
    logger.info(f"[请求] 删除克隆音色 - engine={engine}, voice_id={voice_id}")

    try:
        manager = get_voice_clone_manager()
        ok = manager.delete_voice(engine, voice_id)
        if not ok:
            return jsonify({"success": False, "error": "音色不存在或删除失败"}), 404

        # 重新加载语音列表
        load_voices()

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 克隆音色删除成功 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": True, "message": "音色已删除"})
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 克隆音色删除失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/voice/clone/<engine>/<voice_id>', methods=['PUT'])
def api_update_cloned_voice(engine, voice_id):
    """更新克隆音色元数据。"""
    start_time = time.time()
    logger.info(f"[请求] 更新克隆音色 - engine={engine}, voice_id={voice_id}")

    try:
        data = request.json or {}
        manager = get_voice_clone_manager()
        result = manager.update_voice(
            engine=engine,
            voice_id=voice_id,
            display_name=data.get("display_name"),
            locale=data.get("locale"),
            gender=data.get("gender"),
            prompt_text=data.get("prompt_text"),
        )
        if result is None:
            return jsonify({"success": False, "error": "音色不存在"}), 404

        load_voices()

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 克隆音色更新成功 - 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": True, "voice": result})
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 克隆音色更新失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


@bp_api.route('/api/voice/clone/audio/<engine>/<voice_id>', methods=['GET'])
def api_play_cloned_voice_audio(engine, voice_id):
    """试听克隆音色的参考音频。"""
    start_time = time.time()
    logger.info(f"[请求] 试听克隆音色参考音频 - engine={engine}, voice_id={voice_id}")

    try:
        manager = get_voice_clone_manager()
        audio_path = manager.get_audio_path(engine, voice_id)
        if not audio_path or not os.path.exists(audio_path):
            return jsonify({"success": False, "error": "参考音频不存在"}), 404

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 返回参考音频 - 路径: {audio_path}, 耗时: {elapsed_time:.3f}秒")
        # 让 Flask 自动检测 MIME 类型
        return send_file(audio_path)
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 试听克隆音色失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({"success": False, "error": str(e)}), 500


# =============================================================================
# 文件系统浏览 API
# =============================================================================

@bp_api.route('/api/fs/list', methods=['GET'])
def api_list_directories():
    """列出指定路径下的子目录，用于前端目录选择器。

    Query params:
        path: 要浏览的路径。空字符串表示根（Windows 返回盘符列表，Linux 返回 /）。
    """
    start_time = time.time()
    req_path = request.args.get('path', '')
    logger.info(f"[请求] 列出目录 - path: '{req_path}'")

    try:
        # 安全检查：禁止路径遍历
        if '..' in req_path:
            return jsonify({'success': False, 'error': '路径不能包含 ..'}), 400

        # 处理空路径（根级别）
        if not req_path:
            if os.name == 'nt':
                # Windows：返回存在的盘符列表
                import string
                drives = []
                for letter in string.ascii_uppercase:
                    drive = f'{letter}:\\'
                    if os.path.exists(drive):
                        drives.append({'name': drive, 'path': drive})
                return jsonify({
                    'success': True,
                    'current_path': '',
                    'parent_path': '',
                    'directories': drives
                })
            else:
                # Linux/macOS：返回 / 下的目录
                req_path = '/'

        # 规范化路径并确保是绝对路径
        abs_path = os.path.abspath(req_path)
        if not os.path.isdir(abs_path):
            return jsonify({'success': False, 'error': '路径不存在或不是目录'}), 404

        # 计算父目录
        parent = os.path.dirname(abs_path)
        # Windows 根目录如 C:\ 的 dirname 是 C:\，需要特殊处理
        if os.name == 'nt' and parent == abs_path:
            parent = ''
        elif os.name != 'nt' and abs_path == '/':
            parent = ''

        # 列出子目录
        directories = []
        try:
            entries = os.listdir(abs_path)
        except PermissionError:
            return jsonify({'success': False, 'error': '无权限访问该目录'}), 403

        for entry in sorted(entries, key=str.lower):
            full_path = os.path.join(abs_path, entry)
            try:
                if os.path.isdir(full_path):
                    directories.append({
                        'name': entry,
                        'path': full_path
                    })
            except (PermissionError, OSError):
                # 跳过无权限或无法访问的目录
                continue

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 目录列表 - current: {abs_path}, 子目录数: {len(directories)}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            'success': True,
            'current_path': abs_path,
            'parent_path': parent,
            'directories': directories
        })

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 列出目录失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({'success': False, 'error': str(e)}), 500


# =============================================================================
# WebSocket 合成合并音频下载
# =============================================================================

@bp_api.route('/api/download_ws/<token>')
def download_ws_merged_audio(token):
    """下载 WebSocket 分段合成时实时合并的完整音频文件。"""
    start_time = time.time()
    logger.info(f"[请求] 下载 WebSocket 合并音频 - token: {token}")

    with ws_merge_lock:
        file_path = ws_merge_files.get(token)

    if not file_path or not os.path.isfile(file_path):
        logger.warning(f"[响应] 合并音频不存在 - token: {token}")
        return jsonify({'success': False, 'error': '文件不存在或已过期'}), 404

    try:
        file_ext = Path(file_path).suffix.lower()
        mime_types = {
            '.wav': 'audio/wav',
            '.mp3': 'audio/mpeg',
        }
        mimetype = mime_types.get(file_ext, 'application/octet-stream')
        download_name = f"oddtts_websocket_merged{file_ext}"

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 下载 WebSocket 合并音频成功 - token: {token}, 路径: {file_path}, 耗时: {elapsed_time:.3f}秒")
        return send_file(file_path, as_attachment=True, download_name=download_name, mimetype=mimetype)
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 下载 WebSocket 合并音频失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({'success': False, 'error': str(e)}), 500


# =============================================================================
# 长文本 TTS 任务队列（任务模式 + SSE 进度推送）
# =============================================================================

@bp_api.route('/api/tts/task', methods=['POST'])
def api_create_tts_task():
    """创建一个新的 TTS 后台任务，返回 task_id。"""
    start_time = time.time()
    logger.info("[请求] 创建 TTS 任务")

    try:
        data = request.json or {}
        text = data.get('input') or data.get('text')
        if not text:
            return jsonify({'success': False, 'error': '缺少文本参数'}), 400

        voice = data.get('voice')
        if not voice:
            return jsonify({'success': False, 'error': '缺少语音参数'}), 400

        speed = _safe_float(data.get('speed'), 1.0)
        if speed < 0.25 or speed > 4.0:
            return jsonify({'success': False, 'error': 'speed 参数必须在 0.25-4.0 之间'}), 400

        locale = data.get('locale', 'zh-CN')
        volume = _safe_int(data.get('volume'), 0)
        pitch = _safe_int(data.get('pitch'), 0)
        response_format = data.get('response_format', 'wav')
        prompt_audio_path = data.get('prompt_audio_path')
        prompt_text = data.get('prompt_text')

        # model 参数路由
        model_name = data.get('model')
        tts_type = config.oddtts_cfg['tts_type']
        if model_name:
            try:
                tts_type = single_tts_driver.resolve_model_name(model_name)
            except ValueError as e:
                return jsonify({'success': False, 'error': str(e)}), 400

        task_id = task_manager.create_task(
            text=text,
            voice=voice,
            speed=speed,
            volume=volume,
            pitch=pitch,
            locale=locale,
            response_format=response_format,
            tts_type=tts_type,
            model_name=model_name,
            prompt_audio_path=prompt_audio_path,
            prompt_text=prompt_text,
        )

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 创建 TTS 任务成功 - task_id: {task_id}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({
            'success': True,
            'task_id': task_id,
            'status': 'pending',
        })
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 创建 TTS 任务失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({'success': False, 'error': str(e)}), 500


@bp_api.route('/api/tts/task/<task_id>', methods=['GET'])
def api_get_tts_task(task_id):
    """查询任务状态。"""
    start_time = time.time()
    task = task_manager.get_task(task_id)
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404

    elapsed_time = time.time() - start_time
    return jsonify({
        'success': True,
        'task_id': task.task_id,
        'status': task.status,
        'current_segment': task.current_segment,
        'total_segments': task.total_segments,
        'response_format': task.response_format,
        'error': task.error,
        'merged_file': task.merged_file,
    })


@bp_api.route('/api/tts/task/<task_id>/events', methods=['GET'])
def api_tts_task_events(task_id):
    """SSE 推送任务进度事件。"""
    start_time = time.time()
    logger.info(f"[请求] SSE 订阅任务进度 - task_id: {task_id}")

    def generate():
        last_index = 0
        while True:
            task = task_manager.get_task(task_id)
            if not task:
                yield f"data: {json.dumps({'type': 'error', 'message': '任务不存在'}, ensure_ascii=False)}\n\n"
                break

            if task.status == 'failed':
                yield f"data: {json.dumps({'type': 'error', 'message': task.error}, ensure_ascii=False)}\n\n"
                break

            events = task_manager.get_events(task_id, last_index)
            for event in events:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                last_index += 1

            if task.status == 'completed':
                break

            time.sleep(0.5)

    response = Response(generate(), mimetype='text/event-stream')
    response.headers['Cache-Control'] = 'no-cache'
    response.headers['X-Accel-Buffering'] = 'no'
    return response


@bp_api.route('/api/tts/task/<task_id>/chunk/<int:chunk_idx>', methods=['GET'])
def api_get_task_chunk(task_id, chunk_idx):
    """获取任务指定段的音频文件。"""
    start_time = time.time()
    task = task_manager.get_task(task_id)
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404

    if chunk_idx < 0 or chunk_idx >= len(task.chunk_files):
        return jsonify({'success': False, 'error': '段索引超出范围'}), 404

    seg_path = task.chunk_files[chunk_idx]
    if not os.path.isfile(seg_path):
        return jsonify({'success': False, 'error': '音频段文件不存在'}), 404

    elapsed_time = time.time() - start_time
    logger.info(f"[响应] 返回任务音频段 - task_id: {task_id}, chunk: {chunk_idx}, 耗时: {elapsed_time:.3f}秒")
    return send_file(seg_path)


@bp_api.route('/api/tts/task/<task_id>/download', methods=['GET'])
def api_download_task_merged(task_id):
    """下载任务合并后的完整音频文件。"""
    start_time = time.time()
    logger.info(f"[请求] 下载任务合并音频 - task_id: {task_id}")

    task = task_manager.get_task(task_id)
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404

    if task.status != 'completed':
        return jsonify({'success': False, 'error': '任务尚未完成'}), 400

    if not task.merged_file or not os.path.isfile(task.merged_file):
        return jsonify({'success': False, 'error': '合并文件不存在'}), 404

    try:
        file_ext = Path(task.merged_file).suffix.lower()
        mime_types = {
            '.wav': 'audio/wav',
            '.mp3': 'audio/mpeg',
        }
        mimetype = mime_types.get(file_ext, 'application/octet-stream')
        download_name = f"oddtts_task_{task_id}{file_ext}"

        elapsed_time = time.time() - start_time
        logger.info(f"[响应] 下载任务合并音频成功 - task_id: {task_id}, 耗时: {elapsed_time:.3f}秒")
        return send_file(task.merged_file, as_attachment=True, download_name=download_name, mimetype=mimetype)
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[错误] 下载任务合并音频失败 - {e}, 耗时: {elapsed_time:.3f}秒")
        return jsonify({'success': False, 'error': str(e)}), 500