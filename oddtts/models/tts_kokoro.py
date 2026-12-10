import time
import os
import asyncio
import json

from kokoro import KPipeline, KModel
import numpy as np
import torch

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.model_utils import ensure_model, resolve_model_dir
from oddtts.oddtts_params import new_uuid, TTSParams, convert_audio_format, convert_ndarray_to_format
from oddtts.utils.audio_utils import clamp_speed
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

Kokoro_voices = {
    'Kokoro Voice (zh-CN, Xiaobei)': {'name': 'zf_xiaobei', 'gender': 'Female', 'locale': 'zh-CN', 'short_name': 'zf_xiaobei'}, 
    'Kokoro Voice (zh-CN, Xiaoni)': {'name': 'zf_xiaoni', 'gender': 'Female', 'locale': 'zh-CN', 'short_name': 'zf_xiaoni'},
    'Kokoro Voice (zh-CN, Xiaoxiao)': {'name': 'zf_xiaoxiao', 'gender': 'Female', 'locale': 'zh-CN', 'short_name': 'zf_xiaoxiao'},
    'Kokoro Voice (zh-CN, Xiaoyi)': {'name': 'zf_xiaoyi', 'gender': 'Female', 'locale': 'zh-CN', 'short_name': 'zf_xiaoyi'},
    'Kokoro Voice (zh-CN, Yunjian)': {'name': 'zm_yunjian', 'gender': 'Male', 'locale': 'zh-CN', 'short_name': 'zm_yunjian'},
    'Kokoro Voice (zh-CN, Yunxi)': {'name': 'zm_yunxi', 'gender': 'Male', 'locale': 'zh-CN', 'short_name': 'zm_yunxi'}, 
    'Kokoro Voice (zh-CN, Yunyang)': {'name': 'zm_yunyang', 'gender': 'Male', 'locale': 'zh-CN', 'short_name': 'zm_yunyang'},
    'Kokoro Voice (zh-CN, Yunxia)': {'name': 'zm_yunxia', 'gender': 'Male', 'locale': 'zh-CN', 'short_name': 'zm_yunxia'},
}

class KokoroAPI(BaseTTS):

    def __init__(self) -> None:
        self.model = None
        self.local_repo_id = "hexgrad/Kokoro-82M"
        self.local_model_name = "kokoro-v1_0.pth"
        self._init_local_model_dir()
        self.pipeline = None

    def _init_local_model_dir(self):
        import os
        from oddtts.oddtts_params import ODDTTS_TYPE
        from oddtts.utils.model_utils import resolve_model_dir

        # 1. 优先使用配置中的路径（model_base_dir / model_key）
        config_dir = resolve_model_dir(ODDTTS_TYPE.ODDTTS_KOKORO.model_key)
        config_path = os.path.join(config_dir, "config.json")
        model_path = os.path.join(config_dir, self.local_model_name)
        if os.path.exists(config_path) and os.path.exists(model_path):
            self.local_model_dir = config_dir
            logger.info(f"[响应] 找到模型目录（配置）: {self.local_model_dir}")
            return

        # 2. 回退：探测多个可能路径（兼容旧目录结构）
        possible_dirs = [
            os.path.join(os.getcwd(), "ckpts"),
            os.path.join(os.path.dirname(__file__), "ckpts"),
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "ckpts"),
        ]
        for dir_path in possible_dirs:
            config_path = os.path.join(dir_path, "config.json")
            model_path = os.path.join(dir_path, self.local_model_name)
            if os.path.exists(config_path) and os.path.exists(model_path):
                self.local_model_dir = dir_path
                logger.info(f"[响应] 找到模型目录（探测）: {self.local_model_dir}")
                return

        self.local_model_dir = config_dir
        logger.info(f"[响应] 未找到本地模型目录，使用默认路径: {self.local_model_dir}")

    def is_model_complete(self) -> bool:
        """检查 Kokoro 模型是否完整下载。"""
        if not hasattr(self, 'local_model_dir'):
            return False
        return (
            os.path.isfile(os.path.join(self.local_model_dir, "config.json"))
            and os.path.isfile(os.path.join(self.local_model_dir, self.local_model_name))
        )

    def get_model_dir(self) -> str:
        """返回模型目录。"""
        return getattr(self, 'local_model_dir', '')

    async def preload(self, device: str = 'cpu') -> None:
        '''预加载模型：触发模型检测/下载并加载到内存'''
        logger.info("[预加载] 开始预加载 Kokoro 模型...")
        await self._load_model(repo_id=self.local_repo_id, local_dir=self.local_model_dir, device=device)
        logger.info("[预加载] Kokoro 模型预加载完成")

    async def get_voices(self) -> list[dict[str, str]]:
        return list(Kokoro_voices.values())

    async def _check_voice(self, voice: str) -> bool:
        return voice in [voice['name'] for voice in Kokoro_voices.values()]

    def _params_adjustments(self, tts_params: TTSParams):
        """
        调整参数，确保它们的格式正确，包含正负符号
        """
        speed_ = clamp_speed(tts_params.speed, 0.5, 2.0)
        volume_ = tts_params.volume / 100
        pitch_ = tts_params.pitch

        if tts_params.locale == 'zh-CN':
            lang_ = 'z'
        elif tts_params.locale == 'en-US':
            lang_ = 'e'
        else:
            lang_ = 'z'

        return speed_, volume_, pitch_, lang_

    async def _load_model(self, repo_id: str, local_dir: str, device: str = 'cpu') -> None:
        '''
        加载模型，优先使用本地目录，若本地不存在则尝试从 HuggingFace/ModelScope 下载
        '''
        # 自动检测 GPU：默认参数为 'cpu'，若 CUDA 可用则自动切换到 'cuda'
        if device == 'cpu' and torch.cuda.is_available():
            device = 'cuda'
            logger.info("[Kokoro] 检测到 CUDA，自动使用 GPU 加速")

        if self.model is None:
            start_time = time.time()

            import os

            # 确保模型已下载到 local_dir
            ensure_model(
                model_dir=local_dir,
                repo_ids=repo_id,
                marker_file="config.json",
                tag="[Kokoro]",
            )

            local_config_path = os.path.join(local_dir, "config.json")
            local_model_path = os.path.join(local_dir, self.local_model_name)

            if not (os.path.exists(local_config_path) and os.path.exists(local_model_path)):
                raise RuntimeError(f"[Kokoro] 模型文件不完整: 缺少 config.json 或 {self.local_model_name}")

            with open(local_config_path, 'r', encoding='utf-8') as r:
                config = json.load(r)

            logger.info(f"[响应] 开始加载模型...")
            self.model = KModel(repo_id=repo_id, config=config, model=local_model_path).to(device).eval()
            self.local_model_dir = os.path.dirname(local_model_path)
            logger.info(f"[响应] 模型加载完成 - 耗时: {time.time() - start_time:.3f}秒")
        else:
            logger.info(f"[响应] 模型已加载，无需重新加载")
            self.model.to(device).eval()

    def _preload_local_voices(self) -> None:
        '''预加载本地 voice 文件到 pipeline.voices 字典，避免 hf_hub_download 重复联网校验'''
        if self.pipeline is None:
            return

        voices_dir = os.path.join(self.local_model_dir, "voices")
        if not os.path.isdir(voices_dir):
            logger.debug(f"本地 voice 目录不存在: {voices_dir}")
            return

        loaded_count = 0
        for voice_file in os.listdir(voices_dir):
            if not voice_file.endswith(".pt"):
                continue
            voice_name = voice_file[:-3]
            try:
                pack = torch.load(os.path.join(voices_dir, voice_file), weights_only=True)
                self.pipeline.voices[voice_name] = pack
                loaded_count += 1
            except Exception as e:
                logger.warning(f"加载 voice 文件失败 {voice_file}: {e}")

        if loaded_count > 0:
            logger.info(f"[响应] 预加载 {loaded_count} 个本地 voice 文件完成")

    async def _load_pipeline(self, tts_params: TTSParams) -> None:
        """
        加载管道
        """
        if self.pipeline is None:
            start_time = time.time()
            logger.info(f"[响应] 加载管道: 开始创建中文管道...")
            self.pipeline = KPipeline(lang_code='z', repo_id=self.local_repo_id, model=self.model)
            logger.info(f"[响应] 管道加载完成 - 耗时: {time.time() - start_time:.3f}秒")

            # 预加载本地 voice 文件到 pipeline.voices 字典，避免重复下载
            self._preload_local_voices()

    async def _generate_audio(self, text: str, tts_params: TTSParams) -> np.ndarray:
        """
        生成语音
        """
        logger.info(f"生成语音，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")
        speed_, volume_, pitch_, lang_ = self._params_adjustments(tts_params)

        start_time = time.time()

        # 生成语音
        if text == "":
            text = "关注我的公众号：奥德元，一起学习 AI，一起追赶时代。"

        # load model
        await self._load_model(repo_id=self.local_repo_id, local_dir=self.local_model_dir)

        # load pipeline
        await self._load_pipeline(tts_params)

        # 校验 voice 是否有效，无效则使用默认的第一个 voice
        voice = tts_params.voice
        if not await self._check_voice(voice):
            default_voice = list(Kokoro_voices.values())[0]['name']
            logger.warning(f"请求的 voice '{voice}' 不存在，使用默认 voice '{default_voice}'")
            voice = default_voice

        # 将换行符替换为空格，避免 pipeline 按换行截断文本
        text = text.replace('\r\n', ' ').replace('\n', ' ')

        start_time_generate = time.time()
        if self.pipeline is None:
            raise Exception("Kokoro pipeline未加载")
        generator = self.pipeline(text, voice=voice, speed=speed_, split_pattern=r'\n+')

        # 获取生成结果 (这是一个 KPipeline.Result 对象)
        result = next(generator)

        logger.info(f"文本长度：{len(text)}，生成语音耗时：{time.time() - start_time_generate}秒，总耗时：{time.time() - start_time}秒")

        # 1. 访问 result.output.audio 获取 tensor
        # 根据日志: result.output 是 KModel.Output 对象，里面有个 audio 属性是 tensor
        if result.output is None:
            raise Exception("Kokoro pipeline生成语音失败")
        audio_tensor = result.output.audio

        # 2. 将 PyTorch Tensor 转换为 NumPy 数组
        # .detach() 移除梯度追踪，.cpu() 确保在CPU内存中，.numpy() 转为 numpy
        audio_numpy = audio_tensor.detach().cpu().numpy()

        return audio_numpy

    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:
        logger.info(f"生成语音文件，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}， 输出格式={tts_params.response_format}")

        audio_numpy = await self._generate_audio(text, tts_params)

        # 3. 处理维度
        # soundfile 需要 (样本数, 通道数) 的二维数组。
        # Kokoro 输出的通常是 (样本数,) 的一维数组，我们需要变成 (样本数, 1)
        if audio_numpy.ndim == 1:
            audio_numpy = audio_numpy.reshape(-1, 1)

        # 4. 获取采样率
        # Kokoro 的标准采样率通常是 24000，也可以检查是否有属性直接提供
        sample_rate = 24000 

        # 5. 根据输出格式生成文件
        output_format = tts_params.response_format if hasattr(tts_params, 'response_format') else 'wav'
        result = convert_ndarray_to_format(audio_numpy, sample_rate, output_format)
        
        if isinstance(result, str):
            return result
        else:
            raise TypeError(f"期望返回 str 类型，但得到 {type(result).__name__}")

    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        logger.info(f"生成语音字节流，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")

        audio_numpy = await self._generate_audio(text, tts_params)
        
        output_format = tts_params.response_format if hasattr(tts_params, 'response_format') else 'wav'
                
        result = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=24000
        )
        
        if isinstance(result, bytes):
            return result
        else:
            raise TypeError(f"期望返回 bytes 类型，但得到 {type(result).__name__}")
    
    async def generate_tts_stream(self, text: str, tts_params: TTSParams):

        logger.info(f"生成语音流，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")

        audio_numpy = await self._generate_audio(text, tts_params)
        
        output_format = tts_params.response_format if hasattr(tts_params, 'response_format') else 'wav'
                
        audio_data = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=24000
        )
        
        yield audio_data


def test_kokoro():
    api = KokoroAPI()

    text = "关注我的公众号：奥德元，一起学习 A I，一起追赶时代!"

    tts_params = TTSParams(
        voice="zf_xiaobei",
        speed=1.0,
        volume=0,
        pitch=0,
        locale="zh-CN",
        response_format="wav"
    )

    file_name = asyncio.run(api.generate_tts_file(text, tts_params))

    print(file_name)

if __name__ == "__main__":
    test_kokoro()