from enum import Enum

from oddtts.utils.audio_utils import new_uuid, convert_audio_format, convert_ndarray_to_format

class TTSParams:
    '''合成语音参数类'''
    voice: str
    speed: float
    volume: int
    pitch: int
    locale: str
    response_format: str

    def __init__(self, voice: str, speed: float = 1.0, volume: int = 0, pitch: int = 0, locale: str = "zh-CN", response_format: str = "wav", prompt_audio_path: str | None = None, prompt_text: str | None = None) -> None:
        self.voice = voice
        self.speed = float(speed) if speed is not None else 1.0
        self.volume = volume
        self.pitch = pitch
        self.locale = locale
        self.response_format = response_format
        self.prompt_audio_path = prompt_audio_path
        self.prompt_text = prompt_text


def remove_html(text: str):
    # TODO 待改成正则
    new_text = text.replace('[', "")
    new_text = new_text.replace(']', "")
    return new_text


class ODDTTS_TYPE(Enum):
    # 未知
    UNKNOWN = 0
    # ODD_GptSovits
    ODDTTS_GPTSOVITS = 1
    # EdgeTTS
    ODDTTS_EDGETTS = 2
    # ChatTTS
    ODDTTS_CHATTTS = 3
    # Bert Vits2
    ODDTTS_BERTVITS2 = 4
    # Bert Vits2 v2
    ODDTTS_BERTVITS2_V2 = 5
    # Kokoro
    ODDTTS_KOKORO = 6
    # Kokoro v1.1
    ODDTTS_KOKORO_V1_1 = 7
    # Audio8 0.1B ONNX INT
    ODDTTS_AUDIO8_0_1B_ONNX_INT8 = 8
    # Audio8 0.6B ONNX INT4
    ODDTTS_AUDIO8_0_6B_ONNX_INT4 = 9
    # MOSS-TTS-Nano 0.1B ONNX
    ODDTTS_MOSS_NANO = 10
    # ZipVoice 官方 PyTorch 实现
    ODDTTS_ZIPVOICE = 11
    # Qwen TTS (阿里云通义千问实时语音合成)
    ODDTTS_QWEN_TTS = 12
    # Doubao TTS (火山引擎豆包语音合成)
    ODDTTS_DOUBAO = 13
    # Tencent TTS (腾讯云语音合成)
    ODDTTS_TENCENT = 14
    # IndexTTS ONNX (B站开源零样本音色克隆)
    ODDTTS_INDEXTTS = 15
    # LuxTTS (基于ZipVoice的轻量级零样本音色克隆)
    ODDTTS_LUXTTS = 16

    @property
    def model_key(self):
        """模型子目录名，用于 model_base_dir/<model_key> 存储模型文件。"""
        keys = {
            self.UNKNOWN: '',
            self.ODDTTS_GPTSOVITS: 'gptsovits',
            self.ODDTTS_EDGETTS: 'edgetts',
            self.ODDTTS_CHATTTS: 'chattts',
            self.ODDTTS_BERTVITS2: 'bertvits2',
            self.ODDTTS_BERTVITS2_V2: 'bertvits2_v2',
            self.ODDTTS_KOKORO: 'kokoro',
            self.ODDTTS_KOKORO_V1_1: 'kokoro_v11',
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: 'audio8_0_1b_onnx_int8',
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: 'audio8_0_6b_onnx_int4',
            self.ODDTTS_MOSS_NANO: 'moss_tts_nano_100m_onnx',
            self.ODDTTS_ZIPVOICE: 'zipvoice-onnx-int8-zh-en',
            self.ODDTTS_QWEN_TTS: 'qwen_tts',
            self.ODDTTS_DOUBAO: 'doubao',
            self.ODDTTS_TENCENT: 'tencent',
            self.ODDTTS_INDEXTTS: 'indextts-onnx',
            self.ODDTTS_LUXTTS: 'luxtts',
        }
        return keys[self]

    @property
    def display_name(self):
        """前端展示用的友好名称（简洁可读）。"""
        names = {
            self.UNKNOWN: '未知',
            self.ODDTTS_GPTSOVITS: 'OddGPT-SoVITS',
            self.ODDTTS_EDGETTS: 'EdgeTTS',
            self.ODDTTS_CHATTTS: 'ChatTTS',
            self.ODDTTS_BERTVITS2: 'Bert-VITS2',
            self.ODDTTS_BERTVITS2_V2: 'Bert-VITS2 V2',
            self.ODDTTS_KOKORO: 'Kokoro',
            self.ODDTTS_KOKORO_V1_1: 'Kokoro V1.1',
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: 'Audio8 0.1B ONNX INT8',
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: 'Audio8 0.6B ONNX INT4',
            self.ODDTTS_MOSS_NANO: 'MOSS-TTS-Nano 0.1B',
            self.ODDTTS_ZIPVOICE: 'ZipVoice ONNX INT8',
            self.ODDTTS_QWEN_TTS: 'Qwen TTS',
            self.ODDTTS_DOUBAO: 'Doubao TTS',
            self.ODDTTS_TENCENT: 'Tencent TTS',
            self.ODDTTS_INDEXTTS: 'IndexTTS ONNX',
            self.ODDTTS_LUXTTS: 'LuxTTS',
        }
        return names[self]

    @property
    def description(self):
        descriptions = {
            self.UNKNOWN: '未知类型',
            self.ODDTTS_GPTSOVITS: 'OddGPT-SoVITS - 基于GPT-SoVITS的语音合成引擎（需8G以上GPU）',
            self.ODDTTS_EDGETTS: 'EdgeTTS - 微软Edge浏览器的在线TTS服务(无需GPU)',
            self.ODDTTS_CHATTTS: 'ChatTTS - 专为对话场景设计的TTS引擎（需4G以上GPU）',
            self.ODDTTS_BERTVITS2: 'Bert-VITS2 - 基于BERT和VITS的语音合成（需4G以上GPU）',
            self.ODDTTS_BERTVITS2_V2: 'Bert-VITS2 V2 - Bert-VITS2的升级版本（需4G以上GPU）',
            self.ODDTTS_KOKORO: 'Kokoro - 轻量级多语言TTS引擎（纯CPU，中文）',
            self.ODDTTS_KOKORO_V1_1: 'Kokoro V1.1 - Kokoro引擎的1.1版本（纯CPU，中英混合）',
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: 'Audio8 0.1B ONNX INT8 - Audio8 0.1B ONNX INT8 语音合成（纯CPU，Cantonese,Chinese,Dutch,English,French,German,Italian,Japanese,Korean,Polish,Spanish，44.1kHz）',
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: 'Audio8 0.6B ONNX INT4 - Audio8 0.6B ONNX INT4 语音合成（纯CPU，Cantonese,Chinese,Dutch,English,French,German,Italian,Japanese,Korean,Polish,Spanish，44.1kHz）',
            self.ODDTTS_MOSS_NANO: 'MOSS-TTS-Nano 0.1B ONNX - OpenMOSS 轻量级多语言TTS（纯CPU，近20种语言，48kHz）',
            self.ODDTTS_ZIPVOICE: 'ZipVoice-ONNX-INT8-ZH-EN - ZipVoice 轻量级多语言TTS（纯CPU，支持中英混合）',
            self.ODDTTS_QWEN_TTS: 'Qwen TTS - 阿里云通义千问实时语音合成（云端，中文，24kHz）',
            self.ODDTTS_DOUBAO: 'Doubao TTS - 火山引擎豆包语音合成（云端，中文/英文/日文/西班牙文，24kHz）',
            self.ODDTTS_TENCENT: 'Tencent TTS - 腾讯云语音合成（云端，中文/英文，16kHz）',
            self.ODDTTS_INDEXTTS: 'IndexTTS ONNX - B站开源零样本音色克隆（纯CPU，支持中英日西阿，22.05kHz）',
            self.ODDTTS_LUXTTS: 'LuxTTS - 基于ZipVoice的轻量级零样本音色克隆（纯CPU/GPU，支持中英，48kHz）',
        }
        return descriptions[self]

    @property
    def enable(self):
        enabled = {
            self.UNKNOWN: False,
            self.ODDTTS_GPTSOVITS: True,
            self.ODDTTS_EDGETTS: True,
            self.ODDTTS_CHATTTS: True,
            self.ODDTTS_BERTVITS2: True,
            self.ODDTTS_BERTVITS2_V2: True,
            self.ODDTTS_KOKORO: True,
            self.ODDTTS_KOKORO_V1_1: True,
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: True,
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: True,
            self.ODDTTS_MOSS_NANO: True,
            self.ODDTTS_ZIPVOICE: True,
            self.ODDTTS_QWEN_TTS: True,
            self.ODDTTS_DOUBAO: True,
            self.ODDTTS_TENCENT: True,
            self.ODDTTS_INDEXTTS: True,
            self.ODDTTS_LUXTTS: True,
        }
        return enabled[self]

    @property
    def speed_range(self) -> tuple[float, float] | None:
        """该引擎支持的语速范围（倍率），None 表示不支持语速调节。

        注：Audio8 / MOSS-Nano / IndexTTS 的音频接口本身不支持语速，
        其范围由 generate_tts_file / generate_tts_bytes 末端的 ffmpeg 后处理变速支撑
        （流式接口不生效，见 speed_postprocess）。
        """
        ranges = {
            self.UNKNOWN: None,
            self.ODDTTS_GPTSOVITS: (0.5, 2.0),
            self.ODDTTS_EDGETTS: (0.5, 2.0),
            self.ODDTTS_CHATTTS: None,
            self.ODDTTS_BERTVITS2: (0.5, 2.0),
            self.ODDTTS_BERTVITS2_V2: None,
            self.ODDTTS_KOKORO: (0.5, 2.0),
            self.ODDTTS_KOKORO_V1_1: (0.5, 2.0),
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: (0.5, 2.0),
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: (0.5, 2.0),
            self.ODDTTS_MOSS_NANO: (0.5, 2.0),
            self.ODDTTS_ZIPVOICE: (0.5, 2.0),
            self.ODDTTS_QWEN_TTS: (0.5, 2.0),
            self.ODDTTS_DOUBAO: (0.8, 2.0),
            self.ODDTTS_TENCENT: (0.5, 2.0),
            self.ODDTTS_INDEXTTS: (0.5, 2.0),
            self.ODDTTS_LUXTTS: (0.5, 2.0),
        }
        return ranges[self]

    @property
    def speed_postprocess(self) -> bool:
        """语速是否依赖音频后处理（引擎本身没有语速参数）。

        为 True 的引擎在 generate_tts_file / generate_tts_bytes 末端用
        `change_audio_speed`（ffmpeg atempo）补偿语速；流式接口保持原速，
        需要变速的缓冲型接口（如 /v1/audio/speech）应改走 bytes 路径。
        """
        flags = {
            self.UNKNOWN: False,
            self.ODDTTS_GPTSOVITS: False,
            self.ODDTTS_EDGETTS: False,
            self.ODDTTS_CHATTTS: False,
            self.ODDTTS_BERTVITS2: False,
            self.ODDTTS_BERTVITS2_V2: False,
            self.ODDTTS_KOKORO: False,
            self.ODDTTS_KOKORO_V1_1: False,
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: True,
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: True,
            self.ODDTTS_MOSS_NANO: True,
            self.ODDTTS_ZIPVOICE: False,
            self.ODDTTS_QWEN_TTS: False,
            self.ODDTTS_DOUBAO: False,
            self.ODDTTS_TENCENT: False,
            self.ODDTTS_INDEXTTS: True,
            self.ODDTTS_LUXTTS: False,
        }
        return flags[self]

    @property
    def native_stream(self) -> bool:
        """generate_tts_stream 是否能逐块产出音频（真流式）。

        为 False 的引擎整段合成后才能返回第一块数据（首包延迟随字数线性上升），
        上层需要按句分段才能压低首包；为 True 的引擎本身就在增量输出，再切段
        反而要求每段缓冲完才发，会把首包从 ~0.2s 拖到 1~2s。
        """
        flags = {
            self.UNKNOWN: False,
            self.ODDTTS_GPTSOVITS: False,
            self.ODDTTS_EDGETTS: True,
            self.ODDTTS_CHATTTS: False,
            self.ODDTTS_BERTVITS2: False,
            self.ODDTTS_BERTVITS2_V2: False,
            self.ODDTTS_KOKORO: False,
            self.ODDTTS_KOKORO_V1_1: False,
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: False,
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: False,
            self.ODDTTS_MOSS_NANO: False,
            self.ODDTTS_ZIPVOICE: False,
            # Qwen / Doubao / Tencent 虽然走 HTTP chunked 拉流，但都在引擎内
            # 累积完整 pcm_buffer 后才 yield，对外仍是整段返回
            self.ODDTTS_QWEN_TTS: False,
            self.ODDTTS_DOUBAO: False,
            self.ODDTTS_TENCENT: False,
            self.ODDTTS_INDEXTTS: False,
            self.ODDTTS_LUXTTS: False,
        }
        return flags[self]

    @property
    def supports_voice_clone(self) -> bool:
        """该引擎是否支持通过参考音频进行音色克隆（零样本）。"""
        flags = {
            self.UNKNOWN: False,
            self.ODDTTS_GPTSOVITS: True,
            self.ODDTTS_EDGETTS: False,
            self.ODDTTS_CHATTTS: False,
            self.ODDTTS_BERTVITS2: False,
            self.ODDTTS_BERTVITS2_V2: False,
            self.ODDTTS_KOKORO: False,
            self.ODDTTS_KOKORO_V1_1: False,
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: True,
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: True,
            self.ODDTTS_MOSS_NANO: True,
            self.ODDTTS_ZIPVOICE: False,
            self.ODDTTS_QWEN_TTS: False,
            self.ODDTTS_DOUBAO: False,
            self.ODDTTS_TENCENT: False,
            self.ODDTTS_INDEXTTS: True,
            self.ODDTTS_LUXTTS: True,
        }
        return flags[self]

    @property
    def supported_locales(self) -> list[str]:
        """返回该引擎支持的语言列表（BCP-47 标签）。"""
        locales = {
            self.UNKNOWN: [],
            self.ODDTTS_GPTSOVITS: ['zh-CN'],
            self.ODDTTS_EDGETTS: [
                'zh-CN', 'zh-HK', 'zh-TW', 'en-US', 'en-GB', 'en-AU', 'en-CA',
                'ja-JP', 'ko-KR', 'fr-FR', 'de-DE', 'es-ES', 'it-IT', 'pt-BR',
                'ru-RU', 'ar-SA', 'hi-IN', 'th-TH', 'vi-VN', 'id-ID', 'tr-TR',
                'pl-PL', 'nl-NL', 'cs-CZ', 'el-GR', 'fi-FI', 'sv-SE', 'he-IL'
            ],
            self.ODDTTS_CHATTTS: ['zh-CN'],
            self.ODDTTS_BERTVITS2: ['zh-CN'],
            self.ODDTTS_BERTVITS2_V2: ['zh-CN'],
            self.ODDTTS_KOKORO: ['zh-CN'],
            self.ODDTTS_KOKORO_V1_1: ['zh-CN', 'en-US'],
            self.ODDTTS_AUDIO8_0_1B_ONNX_INT8: [
                'yue-CN', 'zh-CN', 'nl-NL', 'en-US', 'fr-FR',
                'de-DE', 'it-IT', 'ja-JP', 'ko-KR', 'pl-PL', 'es-ES'
            ],
            self.ODDTTS_AUDIO8_0_6B_ONNX_INT4: [
                'yue-CN', 'zh-CN', 'nl-NL', 'en-US', 'fr-FR',
                'de-DE', 'it-IT', 'ja-JP', 'ko-KR', 'pl-PL', 'es-ES'
            ],
            self.ODDTTS_MOSS_NANO: [
                'zh-CN', 'en-US', 'ja-JP', 'ko-KR', 'fr-FR', 'de-DE',
                'es-ES', 'ru-RU', 'pt-BR', 'it-IT', 'nl-NL', 'pl-PL',
                'tr-TR', 'ar-SA', 'el-GR', 'fi-FI', 'sv-SE', 'da-DK',
                'nb-NO', 'cs-CZ'
            ],
            self.ODDTTS_ZIPVOICE: ['zh-CN', 'en-US'],
            self.ODDTTS_QWEN_TTS: ['zh-CN'],
            self.ODDTTS_DOUBAO: ['zh-CN', 'en-US', 'ja-JP', 'es-ES'],
            self.ODDTTS_TENCENT: ['zh-CN', 'en-US'],
            self.ODDTTS_INDEXTTS: ['zh-CN', 'en-US', 'ja-JP', 'es-ES', 'ar-SA'],
            self.ODDTTS_LUXTTS: ['zh-CN', 'en-US'],
        }
        return locales[self]

    def __str__(self):
        return self.name.title()


class OddTtsModels():
    def __init__(self, tts_type: ODDTTS_TYPE):
        self.tts_type = tts_type
    
    def get_model_name(self):
        return self.tts_type.name.title()

    def get_model_description(self):
        return self.tts_type.description
    
    def get_model_enabled(self):
        return self.tts_type.enable
