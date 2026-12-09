import tempfile
import edge_tts
import time

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.oddtts_params import new_uuid, TTSParams
from oddtts.utils.audio_utils import clamp_speed, speed_to_rate_percent
from oddtts.oddtts_log import setup_logger

logger = setup_logger(__name__)

class EdgeTTSAPI(BaseTTS):

    def __init__(self) -> None:
        pass

    async def preload(self) -> None:
        '''EdgeTTS 为在线服务，无需预加载模型'''
        pass
    
    async def get_voices(self) -> list[dict[str, str]]:
        voice_list = []
        voices = await edge_tts.list_voices()
        for v in voices:
            # 只提取确保存在的字段，避免KeyError
            voice_info = {
                "name": v.get("Name"),
                "gender": v.get("Gender"),
                "locale": v.get("Locale"),
                "short_name": v.get("ShortName")
            }
            
            # 可选字段，存在才添加
            if "LocalName" in v:
                voice_info["local_name"] = v["LocalName"]
                
            voice_list.append(voice_info)

        return voice_list
    
    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:

        logger.info(f"生成语音文件，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")

        # 确保参数格式正确，包含正负符号
        rate_str = f"{speed_to_rate_percent(clamp_speed(tts_params.speed, 0.5, 2.0)):+d}%"
        volume_str = f"{tts_params.volume:+d}%"
        pitch_str = f"{tts_params.pitch:+d}Hz"
        
        start_time = time.time()

        communicate = edge_tts.Communicate(
            text, 
            tts_params.voice, 
            rate=rate_str, 
            volume=volume_str, 
            pitch=pitch_str
        )
        
        # 创建临时文件
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
            output_file = f.name
        
        # 生成音频
        await communicate.save(output_file)

        logger.info(f"生成语音文件耗时：{time.time() - start_time:.4f}秒")

        return output_file

    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        logger.info(f"生成语音文件，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")
        rate_str = f"{speed_to_rate_percent(clamp_speed(tts_params.speed, 0.5, 2.0)):+d}%"
        volume_str = f"{tts_params.volume:+d}%"
        pitch_str = f"{tts_params.pitch:+d}Hz"
        
        start_time = time.time()

        communicate = edge_tts.Communicate(
            text, 
            tts_params.voice, 
            rate=rate_str, 
            volume=volume_str, 
            pitch=pitch_str
        )
        
        # 将音频数据保存到字节流
        audio_data = b""
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data += chunk.get("data", b"")
        
        logger.info(f"生成语音文件耗时：{time.time() - start_time:.4f}秒")

        return audio_data
    
    async def generate_tts_stream(self, text: str, tts_params: TTSParams):
        logger.info(f"生成语音文件，参数：locale={tts_params.locale}, voice={tts_params.voice}, speed={tts_params.speed}, volume={tts_params.volume}, pitch={tts_params.pitch}")
        
        rate_str = f"{speed_to_rate_percent(clamp_speed(tts_params.speed, 0.5, 2.0)):+d}%"
        volume_str = f"{tts_params.volume:+d}%"
        pitch_str = f"{tts_params.pitch:+d}Hz"
        
        start_time = time.time()
        
        communicate = edge_tts.Communicate(
            text, 
            tts_params.voice, 
            rate=rate_str, 
            volume=volume_str, 
            pitch=pitch_str
        )
        
        # 直接yield音频数据块，而不是收集后返回
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                yield chunk.get("data", b"")
        
        logger.info(f"生成语音文件耗时：{time.time() - start_time:.4f}秒")
