"""IndexTTS ONNX engine — zero-shot voice cloning via ONNX Runtime.

Requires: indextts-onnx (pip install indextts-onnx)
Models are automatically downloaded from HuggingFace on first use.
- Zero-shot voice cloning only (no built-in fixed voices)
- Supports Chinese, English, Japanese, Spanish, Arabic
- Sample rate: 22050 Hz
"""

import os
import asyncio
import tempfile
import time

import numpy as np

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.model_utils import resolve_model_dir, download_model, _ensure_package
from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams, convert_audio_format, convert_ndarray_to_format
from oddtts.utils.audio_utils import change_audio_speed
from oddtts.oddtts_log import setup_logger
from oddtts.voice_clone import get_voice_clone_manager

logger = setup_logger(__name__)

ENGINE_NAME = "indextts"
SAMPLE_RATE = 22050


def _get_indextts_model_dir() -> str:
    """动态获取模型目录（支持运行时修改 model_base_dir）。"""
    return resolve_model_dir(ODDTTS_TYPE.ODDTTS_INDEXTTS.model_key)


class IndexTTSAPI(BaseTTS):
    """IndexTTS ONNX engine API — zero-shot voice cloning."""

    def __init__(self) -> None:
        self.inferer = None
        self.model_dir = _get_indextts_model_dir()

    def _init_inferer(self) -> None:
        """初始化 IndexTTSInfer（lazy import，先下载模型再加载）。"""
        if self.inferer is not None:
            return

        # 自动安装缺失的 pip 依赖（模型市场下载场景）
        _ensure_package("indextts-onnx", "indextts_onnx")

        # --- GPU 加速：检测 CUDA 并临时注入 provider ---
        import onnxruntime as ort

        _original_ort_session = None
        _gpu_patch_applied = False
        available_providers = ort.get_available_providers()
        if "CUDAExecutionProvider" in available_providers:
            _original_ort_session = ort.InferenceSession

            def _gpu_inference_session(path, sess_options=None, providers=None, **kwargs):
                if providers is None or providers == ["CPUExecutionProvider"]:
                    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
                return _original_ort_session(path, sess_options, providers, **kwargs)

            ort.InferenceSession = _gpu_inference_session
            _gpu_patch_applied = True
            logger.info("[IndexTTS] 检测到 CUDA，将使用 GPU 加速加载 ONNX 模型")
        else:
            logger.warning(
                "[IndexTTS] 未检测到 CUDAExecutionProvider，当前使用 CPU 推理。"
                "如需 GPU 加速，请执行: pip uninstall -y onnxruntime; pip install onnxruntime-gpu"
            )

        try:
            from indextts_onnx import IndexTTSInfer
        except ImportError as e:
            raise RuntimeError(
                "[IndexTTS] 缺少 indextts-onnx 依赖。请执行: pip install indextts-onnx"
            ) from e

        os.makedirs(self.model_dir, exist_ok=True)

        # IndexTTSInfer 不会自动下载模型，需先确保模型文件存在。
        # 模型文件名带 _int8 后缀（如 wav2vec2bert_int8.onnx），
        # 同时需要 bpe.model 和 seamless_mel_filters.npy。
        required_files = [
            "wav2vec2bert_int8.onnx",
            "semantic_codec_int8.onnx",
            "campplus_int8.onnx",
            "gpt2_init_int8.onnx",
            "gpt2_step_int8.onnx",
            "gpt2_forward_int8.onnx",
            "s2mel_ref_int8.onnx",
            "s2mel_gen_int8.onnx",
            "dit_step.onnx",
            "bigvgan.onnx",
            "bpe.model",
            "seamless_mel_filters.npy",
        ]
        missing = [
            f for f in required_files
            if not os.path.isfile(os.path.join(self.model_dir, f))
        ]

        if missing:
            logger.info(
                f"[IndexTTS] 模型文件缺失 {len(missing)} 个，开始下载: {self.model_dir}"
            )
            try:
                # 使用 OddTTS 统一的下载接口，从 ModelScope 下载完整仓库
                download_model(
                    repo_id="oddmeta/indextts-onnx",
                    local_dir=self.model_dir,
                    source="modelscope",
                )
            except Exception as e:
                logger.error(f"[IndexTTS] 模型下载失败: {e}")
                raise RuntimeError(
                    f"[IndexTTS] 模型下载失败。\n"
                    f"模型目录: {self.model_dir}\n"
                    f"缺失文件: {missing}\n"
                    f"请确认网络可访问 ModelScope，或手动下载模型文件放到上述目录。"
                ) from e

        # 再次检查
        still_missing = [
            f for f in required_files
            if not os.path.isfile(os.path.join(self.model_dir, f))
        ]
        if still_missing:
            raise RuntimeError(
                f"[IndexTTS] 模型文件仍缺失: {still_missing}，"
                f"请将完整模型文件放入: {self.model_dir}"
            )

        try:
            self.inferer = IndexTTSInfer(self.model_dir)
        finally:
            if _gpu_patch_applied and _original_ort_session is not None:
                ort.InferenceSession = _original_ort_session
        logger.info(f"[IndexTTS] IndexTTSInfer 初始化完成，模型目录: {self.model_dir}")

    def is_model_complete(self) -> bool:
        """检查 IndexTTS 模型是否完整下载。"""
        if not os.path.isdir(self.model_dir):
            return False
        required_files = [
            "wav2vec2bert_int8.onnx",
            "semantic_codec_int8.onnx",
            "campplus_int8.onnx",
            "gpt2_init_int8.onnx",
            "gpt2_step_int8.onnx",
            "gpt2_forward_int8.onnx",
            "s2mel_ref_int8.onnx",
            "s2mel_gen_int8.onnx",
            "dit_step.onnx",
            "bigvgan.onnx",
            "bpe.model",
            "seamless_mel_filters.npy",
        ]
        return all(os.path.isfile(os.path.join(self.model_dir, f)) for f in required_files)

    def get_model_dir(self) -> str:
        """返回模型目录。"""
        return self.model_dir

    async def preload(self) -> None:
        """预加载模型（触发自动下载并初始化 ONNX Session）。"""
        logger.info("[预加载] 开始预加载 IndexTTS 模型...")
        # 模型初始化可能涉及下载和 ONNX Session 创建，在线程池中执行避免阻塞事件循环
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._init_inferer)
        logger.info("[预加载] IndexTTS 模型预加载完成")

    async def get_voices(self) -> list[dict[str, str]]:
        """返回可用的克隆音色列表（IndexTTS 无内置固定音色）。"""
        cloned = get_voice_clone_manager().list_voices(ENGINE_NAME)
        return cloned

    def _resolve_ref_audio(self, tts_params: TTSParams) -> str:
        """解析参考音频路径。

        优先级:
            1. TTSParams.prompt_audio_path（即时上传 / API 指定）
            2. VoiceCloneManager 中已保存的克隆音色
        """
        # 1. 即时上传模式
        prompt_path = getattr(tts_params, "prompt_audio_path", None)
        if prompt_path and os.path.exists(prompt_path):
            return prompt_path

        # 2. 克隆库查找
        requested = tts_params.voice
        manager = get_voice_clone_manager()
        prompt_path = manager.get_audio_path(ENGINE_NAME, requested)
        if prompt_path and os.path.exists(prompt_path):
            logger.info(f"[IndexTTS] 使用克隆音色: {requested}, 参考音频: {prompt_path}")
            return prompt_path

        # 3. 未找到参考音频
        raise RuntimeError(
            "[IndexTTS] 未找到参考音频。IndexTTS 是零样本克隆引擎，必须提供参考音频才能合成。\n"
            "请通过以下方式之一提供:\n"
            "  1. 在音色克隆页面上传并保存参考音频\n"
            "  2. 通过 API 传入 prompt_audio_path 参数\n"
            "  3. 选择已保存的克隆音色作为 voice"
        )

    def _synthesize(self, text: str, tts_params: TTSParams) -> np.ndarray:
        """内部合成方法，返回 numpy 音频数组。"""
        self._init_inferer()

        ref_audio = self._resolve_ref_audio(tts_params)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            out_path = tmp.name

        try:
            logger.info(
                f"[IndexTTS] 开始合成: text={text[:50]}..., ref={ref_audio}"
            )
            start_time = time.time()

            # IndexTTSInfer.infer(ref_audio, text, output_path, n_steps=...)
            # n_steps 从默认 10 降到 5，S2Mel flow matching 耗时减半，质量损失通常很小
            self.inferer.infer(ref_audio, text, out_path, n_steps=5)

            elapsed = time.time() - start_time
            logger.info(f"[IndexTTS] 合成完成，耗时: {elapsed:.2f}s")

            # 读取生成的 WAV 音频
            import soundfile as sf
            audio, sr = sf.read(out_path, dtype=np.float32)
            if audio.ndim == 1:
                audio = audio.reshape(-1, 1)

            # 验证采样率一致性
            if sr != SAMPLE_RATE:
                logger.warning(f"[IndexTTS] 采样率不一致: 期望 {SAMPLE_RATE}, 实际 {sr}")

            return audio
        finally:
            if os.path.exists(out_path):
                os.remove(out_path)

    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:
        logger.info(
            f"[IndexTTS] 生成语音文件: voice={tts_params.voice}, format={tts_params.response_format}"
        )
        audio_numpy = self._synthesize(text, tts_params)
        # file/base64 路径：引擎不支持语速参数，用 ffmpeg 后处理变速
        audio_numpy = change_audio_speed(audio_numpy, SAMPLE_RATE, tts_params.speed)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        result = convert_ndarray_to_format(audio_numpy, SAMPLE_RATE, output_format)
        if isinstance(result, str):
            return result
        raise TypeError(f"期望返回 str 类型，但得到 {type(result).__name__}")

    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        logger.info(
            f"[IndexTTS] 生成语音字节流: voice={tts_params.voice}, format={tts_params.response_format}"
        )
        audio_numpy = self._synthesize(text, tts_params)
        # file/base64 路径：引擎不支持语速参数，用 ffmpeg 后处理变速
        audio_numpy = change_audio_speed(audio_numpy, SAMPLE_RATE, tts_params.speed)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        result = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=SAMPLE_RATE,
        )
        if isinstance(result, bytes):
            return result
        raise TypeError(f"期望返回 bytes 类型，但得到 {type(result).__name__}")

    async def generate_tts_stream(self, text: str, tts_params: TTSParams):
        logger.info(
            f"[IndexTTS] 生成语音流: voice={tts_params.voice}, format={tts_params.response_format}"
        )
        if abs(tts_params.speed - 1.0) > 0.01:
            logger.warning(f"[IndexTTS] 流式接口不支持语速调节，speed={tts_params.speed:.2f} 已忽略")
        audio_numpy = self._synthesize(text, tts_params)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        audio_data = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=SAMPLE_RATE,
        )
        yield audio_data
