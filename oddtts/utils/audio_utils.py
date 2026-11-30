"""通用音频处理工具函数。

提供 PCM/WAV 转换、音量调整、格式转换等不依赖特定 TTS 引擎的纯音频操作。
"""

import io
import os
import tempfile
import uuid
import wave
from typing import Any, Union

import numpy as np
import soundfile as sf
from pydub import AudioSegment


def pcm_to_wav(
    pcm_data: bytes,
    sample_rate: int,
    channels: int = 1,
    sample_width: int = 2,
) -> bytes:
    """将原始 PCM 数据包装为带 WAV 头的字节流。

    Args:
        pcm_data: 原始 PCM 音频数据。
        sample_rate: 采样率（Hz）。
        channels: 声道数，默认 1（单声道）。
        sample_width: 采样位宽（字节），默认 2（16bit）。

    Returns:
        带 WAV 头的完整音频字节流。
    """
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sample_width)
        w.setframerate(sample_rate)
        w.writeframes(pcm_data)
    return buf.getvalue()


def apply_volume(pcm_data: bytes, volume: int, dtype: str = "int16") -> bytes:
    """对 PCM 数据应用音量缩放。

    Args:
        pcm_data: 原始 PCM 音频数据。
        volume: 音量调整百分比。0 表示不变，50 表示增大 50%，
            -50 表示减小 50%。
        dtype: PCM 数据类型，默认 "int16"。

    Returns:
        调整音量后的 PCM 数据。
    """
    if volume == 0 or not pcm_data:
        return pcm_data

    np_dtype = np.dtype(dtype)
    samples = np.frombuffer(pcm_data, dtype=np_dtype)

    info = np.iinfo(np_dtype)
    gain = 1.0 + volume / 100.0
    scaled = samples.astype(np.float32) * gain
    scaled = np.clip(scaled, info.min, info.max).astype(np_dtype)
    return scaled.tobytes()


def rate_to_speed(rate: int, min_speed: float = 0.25, max_speed: float = 4.0) -> float:
    """将 OddTTS 的 rate（百分比）映射为 speed 倍率。

    Args:
        rate: 语速百分比。0 表示正常，50 表示 1.5 倍速，
            -50 表示 0.5 倍速。
        min_speed: 最小倍率限制。
        max_speed: 最大倍率限制。

    Returns:
        语速倍率。
    """
    speed = 1.0 + rate / 100.0
    return max(min_speed, min(max_speed, speed))


def new_uuid() -> str:
    """生成无连字符的 UUID 字符串。"""
    return str(uuid.uuid4()).replace("-", "")


def convert_audio_format(
    input_data: Any,
    input_type: str = "numpy",
    output_format: str = "wav",
    output_type: str = "file",
    sample_rate: int = 24000,
    output_path: str = "",
    bitrate: str = "128k",
) -> Union[str, bytes]:
    """通用的音频格式转换函数。

    Args:
        input_data: 输入数据，可以是 numpy 数组、文件路径或字节流。
        input_type: 输入类型（"numpy", "file", "bytes"）。
        output_format: 输出格式（"wav", "mp3", "ogg", "flac" 等）。
        output_type: 输出类型（"file" 返回文件路径, "bytes" 返回字节流）。
        sample_rate: 采样率（仅当 input_type="numpy" 时需要）。
        output_path: 输出文件路径（仅当 output_type="file" 时使用，为空则自动生成）。
        bitrate: 比特率（仅对有损格式有效，如 "128k", "192k", "320k"）。

    Returns:
        根据 output_type 返回文件路径或字节流。
    """
    try:
        if output_type == "file" and output_path == "":
            temp_dir = tempfile.gettempdir()
            output_path = os.path.join(temp_dir, f"{new_uuid()}.{output_format}")

        audio = None

        if input_type == "numpy":
            if sample_rate is None:
                raise ValueError("当 input_type='numpy' 时，必须提供 sample_rate 参数")
            wav_buffer = io.BytesIO()
            sf.write(wav_buffer, input_data, sample_rate, format="WAV")
            wav_buffer.seek(0)
            audio = AudioSegment.from_wav(wav_buffer)
        elif input_type == "file":
            if not os.path.exists(input_data):
                raise FileNotFoundError(f"输入文件不存在: {input_data}")
            audio = AudioSegment.from_file(input_data)
        elif input_type == "bytes":
            wav_buffer = io.BytesIO(input_data)
            audio = AudioSegment.from_wav(wav_buffer)
        else:
            raise ValueError(f"不支持的输入类型: {input_type}")

        if output_type == "file":
            audio.export(output_path, format=output_format, bitrate=bitrate)
            return output_path
        elif output_type == "bytes":
            output_buffer = io.BytesIO()
            audio.export(output_buffer, format=output_format, bitrate=bitrate)
            return output_buffer.getvalue()
        else:
            raise ValueError(f"不支持的输出类型: {output_type}")
    except Exception as e:
        raise RuntimeError(f"音频格式转换失败: {e}") from e


def convert_ndarray_to_format(
    audio_numpy: np.ndarray,
    sample_rate: int,
    output_format: str,
    output_file_path: str = "",
    bitrate: str = "128k",
) -> str:
    """将音频 numpy 数组转换为指定格式（便捷函数）。

    Args:
        audio_numpy: 音频数据（numpy 数组）。
        sample_rate: 采样率。
        output_format: 输出格式（'wav' 或 'mp3'）。
        output_file_path: 输出文件路径，如果为空则自动生成。
        bitrate: 比特率（默认 128k）。

    Returns:
        输出文件路径。
    """
    try:
        if output_file_path == "":
            temp_dir = tempfile.gettempdir()
            output_file_path = os.path.join(temp_dir, f"{new_uuid()}.{output_format}")

        if sample_rate is None:
            raise ValueError("当 input_type='numpy' 时，必须提供 sample_rate 参数")

        wav_buffer = io.BytesIO()
        sf.write(wav_buffer, audio_numpy, sample_rate, format="WAV")
        wav_buffer.seek(0)
        audio = AudioSegment.from_wav(wav_buffer)

        audio.export(output_file_path, format=output_format, bitrate=bitrate)
        return output_file_path
    except Exception as e:
        raise RuntimeError(f"音频格式转换失败: {e}") from e


# ============================================
# 音频格式转换使用示例
# ============================================

if __name__ == "__main__":

    print("音频格式转换函数使用示例")
    print("=" * 50)

    # 示例1: numpy数组转MP3文件
    print("\n1. numpy数组转MP3文件:")
    audio_data = np.random.uniform(-1, 1, 24000).astype(np.float32)
    mp3_file = convert_audio_format(
        input_data=audio_data,
        input_type="numpy",
        output_format="mp3",
        output_type="file",
        sample_rate=24000,
    )
    print(f"   生成文件: {mp3_file}")

    # 示例2: numpy数组转WAV文件
    print("\n2. numpy数组转WAV文件:")
    wav_file = convert_audio_format(
        input_data=audio_data,
        input_type="numpy",
        output_format="wav",
        output_type="file",
        sample_rate=24000,
    )
    print(f"   生成文件: {wav_file}")

    # 示例3: WAV文件转MP3文件
    print("\n3. WAV文件转MP3文件:")
    mp3_file2 = convert_audio_format(
        input_data=wav_file,
        input_type="file",
        output_format="mp3",
        output_type="file",
    )
    print(f"   生成文件: {mp3_file2}")

    # 示例4: numpy数组转MP3字节流
    print("\n4. numpy数组转MP3字节流:")
    mp3_bytes = convert_audio_format(
        input_data=audio_data,
        input_type="numpy",
        output_format="mp3",
        output_type="bytes",
        sample_rate=24000,
    )
    print(f"   生成字节流大小: {len(mp3_bytes)} bytes")

    # 示例5: WAV文件转MP3字节流
    print("\n5. WAV文件转MP3字节流:")
    mp3_bytes2 = convert_audio_format(
        input_data=wav_file,
        input_type="file",
        output_format="mp3",
        output_type="bytes",
    )
    print(f"   生成字节流大小: {len(mp3_bytes2)} bytes")

    # 示例6: 使用便捷函数
    print("\n6. 使用便捷函数 (向后兼容):")
    mp3_file3 = convert_ndarray_to_format(audio_data, 24000, "mp3")
    print(f"   生成文件: {mp3_file3}")

    # 示例7: 生成UUID
    print("\n7. 生成UUID:")
    uid = new_uuid()
    print(f"   UUID: {uid} (长度: {len(uid)})")

    # 示例8: PCM包装WAV头
    print("\n8. PCM包装WAV头:")
    pcm_data = (np.random.uniform(-1, 1, 24000) * 32767).astype(np.int16).tobytes()
    wav_bytes = pcm_to_wav(pcm_data, sample_rate=24000)
    print(f"   PCM大小: {len(pcm_data)} bytes, WAV大小: {len(wav_bytes)} bytes")

    # 示例9: 音量调整
    print("\n9. 音量调整:")
    pcm_low = apply_volume(pcm_data, volume=-50)
    pcm_high = apply_volume(pcm_data, volume=50)
    print(f"   原始大小: {len(pcm_data)} bytes, 减小50%: {len(pcm_low)} bytes, 增大50%: {len(pcm_high)} bytes")

    # 示例10: 语速映射
    print("\n10. 语速映射 (rate -> speed):")
    for r in [-50, 0, 50, 100]:
        print(f"    rate={r:>3} -> speed={rate_to_speed(r):.2f}")

    print("\n" + "=" * 50)
    print("所有示例执行完成!")
    print("\n支持的格式: wav, mp3, ogg, flac 等")
    print("支持的比特率: 128k, 192k, 320k 等")
    print("\n注意: 需要安装 FFmpeg 才能使用 pydub 进行格式转换")

