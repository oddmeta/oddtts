from abc import ABC, abstractmethod
from typing import Any

from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

MODEL_NAME_MAP: dict[str, ODDTTS_TYPE] = {
    "oddtts-edgetts": ODDTTS_TYPE.ODDTTS_EDGETTS,
    "oddtts-chattts": ODDTTS_TYPE.ODDTTS_CHATTTS,
    "oddtts-bertvits2": ODDTTS_TYPE.ODDTTS_BERTVITS2,
    "oddtts-bertvits2-v2": ODDTTS_TYPE.ODDTTS_BERTVITS2_V2,
    "oddtts-gptsovits": ODDTTS_TYPE.ODDTTS_GPTSOVITS,
    "oddtts-kokoro": ODDTTS_TYPE.ODDTTS_KOKORO,
    "oddtts-kokoro-v1-1": ODDTTS_TYPE.ODDTTS_KOKORO_V1_1,
    "oddtts-audio8-0-1b-onnx-int8": ODDTTS_TYPE.ODDTTS_AUDIO8_0_1B_ONNX_INT8,
    "oddtts-audio8-0-6b-onnx-int4": ODDTTS_TYPE.ODDTTS_AUDIO8_0_6B_ONNX_INT4,
    "oddtts-moss-nano": ODDTTS_TYPE.ODDTTS_MOSS_NANO,
    "oddtts-zipvoice": ODDTTS_TYPE.ODDTTS_ZIPVOICE,
    "oddtts-qwen-tts": ODDTTS_TYPE.ODDTTS_QWEN_TTS,
    "oddtts-doubao": ODDTTS_TYPE.ODDTTS_DOUBAO,
    "oddtts-tencent": ODDTTS_TYPE.ODDTTS_TENCENT,
    "oddtts-indextts": ODDTTS_TYPE.ODDTTS_INDEXTTS,
    "oddtts-luxtts": ODDTTS_TYPE.ODDTTS_LUXTTS,
}


def resolve_model_name(model_name: str) -> ODDTTS_TYPE:
    """将 model name 解析为 ODDTTS_TYPE。

    支持 oddtts-<kebab-name> 格式，以及 ODDTTS_TYPE 枚举名本身（大小写不敏感）。
    """
    if not model_name or not isinstance(model_name, str):
        raise ValueError("model name 不能为空")

    key = model_name.strip().lower()
    tts_type = MODEL_NAME_MAP.get(key)
    if tts_type is not None:
        return tts_type

    # 尝试匹配枚举名（如 "ODDTTS_KOKORO_V1_1" 或 "kokoro_v1_1"）
    upper_key = key.upper()
    for t in ODDTTS_TYPE:
        if t.name.upper() == upper_key:
            return t
        # 也支持不带 ODDTTS_ 前缀的枚举名，如 "KOKORO_V1_1"
        if t.name.upper().replace("ODDTTS_", "") == upper_key.replace("ODDTTS_", ""):
            return t

    valid_names = ", ".join(MODEL_NAME_MAP.keys())
    raise ValueError(f"未知的 model: {model_name}。有效的 model 名称: {valid_names}")

class BaseTTS(ABC):
    """TTS 引擎统一抽象基类"""

    @abstractmethod
    async def get_voices(self) -> list[dict[str, str]]:
        """返回可用的音色列表"""

    @abstractmethod
    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:
        """生成语音文件，返回文件路径"""

    @abstractmethod
    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        """生成语音字节流"""

    @abstractmethod
    async def generate_tts_stream(self, text: str, tts_params: TTSParams):
        """生成语音流（异步生成器）"""
        ...

    async def preload(self) -> None:
        """预加载模型（可选，云端引擎默认空实现）"""
        pass

    def is_model_complete(self) -> bool:
        """检查模型是否完整下载。云端引擎默认返回 True"""
        return False

    def get_model_dir(self) -> str:
        """返回模型目录。云端引擎默认返回空串"""
        return ""

    def download_model(self) -> None:
        """触发模型下载。默认调用 preload()，子类可覆盖"""
        import asyncio
        try:
            asyncio.run(self.preload())
        except Exception as e:
            logger.warning(f"模型下载失败: {e}")

    def unload(self) -> None:
        """卸载模型并释放资源"""
        for attr in ('model', 'pipeline', 'pipeline_en', 'tts', 'runtime', 'session', 'sess', 'inferer', 'lux_tts'):
            if hasattr(self, attr):
                try:
                    setattr(self, attr, None)
                except Exception:
                    pass

class OddTTSDriver:
    '''TTS驱动类'''
    def __init__(self, type: ODDTTS_TYPE):
        self.type = type
        self.strategies: dict[ODDTTS_TYPE, BaseTTS] = {}
        self.tts = self._get_or_create_strategy(type)

    def _get_or_create_strategy(self, tts_type: ODDTTS_TYPE) -> BaseTTS:
        if tts_type not in self.strategies:
            self.strategies[tts_type] = self.get_strategy(tts_type)
        return self.strategies[tts_type]

    async def get_voices(self, type: ODDTTS_TYPE) -> list[dict[str, str]]:
        strategy = self._get_or_create_strategy(type)
        return await strategy.get_voices()

    async def generate_tts_file(self, tts_type: ODDTTS_TYPE, text: str, tts_params: TTSParams) -> str:
        strategy = self._get_or_create_strategy(tts_type)
        result = await strategy.generate_tts_file(text=text, tts_params=tts_params)
        if isinstance(result, str):
            return result
        else:
            raise TypeError(f"期望返回 str 类型，但得到 {type(result).__name__}")

    async def generate_tts_bytes(self, tts_type: ODDTTS_TYPE, text: str, tts_params: TTSParams) -> bytes:
        strategy = self._get_or_create_strategy(tts_type)
        result = await strategy.generate_tts_bytes(text=text, tts_params=tts_params)
        if isinstance(result, bytes):
            return result
        else:
            raise TypeError(f"期望返回 bytes 类型，但得到 {type(result).__name__}")

    async def generate_tts_stream(self, tts_type: ODDTTS_TYPE, text: str, tts_params: TTSParams):
        strategy = self._get_or_create_strategy(tts_type)
        async for chunk in strategy.generate_tts_stream(text=text, tts_params=tts_params):
            yield chunk

    async def preload(self) -> None:
        '''预加载当前 TTS 引擎的模型'''
        strategy = self._get_or_create_strategy(self.type)
        await strategy.preload()

    def resolve_model_name(self, model_name: str) -> ODDTTS_TYPE:
        '''通过 model name 解析对应的 ODDTTS_TYPE'''
        return resolve_model_name(model_name)

    def list_loaded_models(self) -> list[dict]:
        '''返回当前已缓存的模型列表'''
        result = []
        for tts_type, strategy in self.strategies.items():
            info = {
                'model_name': f'oddtts-{tts_type.name.lower().replace("oddtts_", "").replace("_", "-")}',
                'tts_type': tts_type.name,
                'tts_value': tts_type.value,
                'description': tts_type.description,
            }
            # 判断模型权重是否已加载到内存
            if hasattr(strategy, 'model') and strategy.model is not None:
                info['model_status'] = 'loaded'
            elif hasattr(strategy, 'tts') and strategy.tts is not None:
                info['model_status'] = 'loaded'
            elif hasattr(strategy, 'runtime') and strategy.runtime is not None:
                info['model_status'] = 'loaded'
            elif hasattr(strategy, 'pipeline') and strategy.pipeline is not None:
                info['model_status'] = 'loaded'
            elif hasattr(strategy, 'inferer') and strategy.inferer is not None:
                info['model_status'] = 'loaded'
            elif hasattr(strategy, 'lux_tts') and strategy.lux_tts is not None:
                info['model_status'] = 'loaded'
            else:
                info['model_status'] = 'initialized'
            result.append(info)
        return result

    def unload_model(self, model_name: str) -> bool:
        '''卸载指定模型并释放内存'''
        tts_type = resolve_model_name(model_name)
        if tts_type not in self.strategies:
            raise ValueError(f"模型 {model_name} 未加载")

        strategy = self.strategies[tts_type]
        strategy.unload()
        del self.strategies[tts_type]

        # 如果卸载的是当前默认 tts，也清理 self.tts
        if self.tts is strategy:
            self.tts = None

        import gc
        gc.collect()

        return True

    def get_strategy(self, tts_type: ODDTTS_TYPE) -> BaseTTS:
        # 延迟导入避免循环依赖（各 API 类继承 BaseTTS，需等 BaseTTS 定义完成后才能导入）
        from .tts_edge import EdgeTTSAPI
        from .tts_bert_vits2 import BertVits2API
        from .tts_bert_vits2_v2 import BertVits2V2API
        from .tts_odd_gptsovits import OddGptSovitsAPI
        from .tts_chattts import ChatTTSAPI
        from .tts_kokoro import KokoroAPI
        from .tts_kokoro_v11 import KokoroAPIV11
        from .tts_audio8_0_1b_onnx_int8 import Audio8_0_1b_OnnxInt8_API
        from .tts_audio8_0_6b_onnx_int4 import Audio8_0_6b_OnnxInt4_API
        from .tts_moss_nano import MossNanoAPI
        from .tts_zipvoice import ZipVoiceAPI
        from .tts_qwen_tts import QwenTTSAPI
        from .tts_doubao import DoubaoTTSAPI
        from .tts_tencent import TencentTTSAPI
        from .tts_indextts import IndexTTSAPI
        from .tts_luxtts import LuxTTSAPI

        if tts_type == ODDTTS_TYPE.ODDTTS_EDGETTS:
            return EdgeTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_CHATTTS:
            return ChatTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_BERTVITS2:
            return BertVits2API()
        elif tts_type == ODDTTS_TYPE.ODDTTS_BERTVITS2_V2:
            return BertVits2V2API()
        elif tts_type == ODDTTS_TYPE.ODDTTS_GPTSOVITS:
            return OddGptSovitsAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_KOKORO:
            return KokoroAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_KOKORO_V1_1:
            return KokoroAPIV11()
        elif tts_type == ODDTTS_TYPE.ODDTTS_AUDIO8_0_1B_ONNX_INT8:
            return Audio8_0_1b_OnnxInt8_API()
        elif tts_type == ODDTTS_TYPE.ODDTTS_AUDIO8_0_6B_ONNX_INT4:
            return Audio8_0_6b_OnnxInt4_API()
        elif tts_type == ODDTTS_TYPE.ODDTTS_MOSS_NANO:
            return MossNanoAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_ZIPVOICE:
            return ZipVoiceAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_QWEN_TTS:
            return QwenTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_DOUBAO:
            return DoubaoTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_TENCENT:
            return TencentTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_INDEXTTS:
            return IndexTTSAPI()
        elif tts_type == ODDTTS_TYPE.ODDTTS_LUXTTS:
            return LuxTTSAPI()
        else:
            logger.error(f"Unknown type: {tts_type}, fallback to Edge TTS")
            return EdgeTTSAPI()
