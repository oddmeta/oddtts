# OddTTS API 接口文档

OddTTS 提供高质量的文本转语音（Text-to-Speech）服务，完全兼容 `OpenAI Audio API` 标准。支持多种 TTS 引擎，包括 `EdgeTTS`、`Kokoro`、`Kokorov1.1`(支持中英混合)、`ZipVoice`(支持中英混合)、`LuxTTS`(零样本音色克隆，48kHz，源码自动克隆)、`IndexTTS`(零样本音色克隆，22.05kHz)、`ChatTTS`、`Bert-VITS2`、`OddGPT-SoVITS v2`、`MOSS-TTS-Nano`、`Audio8`、`Qwen TTS`(阿里云通义千问实时语音合成)、`Doubao TTS`(火山引擎豆包语音合成)、`Tencent TTS`(腾讯云语音合成) 等。

<font color=red><b>OddTTS支持私有协议接口，也支持标准的 OpenAI Audio API 接口。没有特殊需求，推荐使用 OpenAI Audio API 接口。</b></font>

<font color=red><b>v2.0 新增：音色克隆支持 — 上传参考音频即可克隆任意音色，通过 API 或 Web 界面使用。</b></font>

<font color=red><b>v3.0 破坏性变更：原 `rate`（百分比）参数已移除，统一为 `speed`（倍率，0.25 ~ 4.0，1.0 为原速），原生接口与 OpenAI 兼容接口完全一致；引擎不支持语速时以 `speed_range = null` 声明，前端自动禁用滑块。</b></font>

## 1. 系统管理 API

### 1.1 健康检查

检查 API 服务是否正常运行。

- 端点: GET `/oddtts/health`
- Content-Type: `application/json`

#### 1.1.1 响应示例

```json
{
  "status": "healthy",
  "message": "API服务运行正常"
}
```

## 2. OpenAI 兼容 API

### 2.1 获取语音列表

获取当前 TTS 引擎支持的所有语音列表，返回 OpenAI 兼容格式。

- 端点: GET `/v1/audio/voices`
- Content-Type: `application/json`

#### 2.1.1 响应示例

```json
{
  "voices": [
    "xiaoyan",
    "xiaoxiao",
    "xiaoyi"
  ],
  "uploaded_voices": [
    {
      "name": "xiaoming",
      "speaker_description": "小明",
      "ref_text": "这是参考音频的文本内容",
      "created_at": "2026-11-29T12:00:00"
    }
  ],
  "supported_locales": ["zh-CN", "en-US"]
}
```

- `voices`: 预设音色标识列表（字符串数组，去重且保持顺序）
- `uploaded_voices`: 用户上传的克隆音色对象列表（仅当当前引擎支持克隆时返回；不支持则为空数组）
- `supported_locales`: 当前引擎支持的语言区域列表（BCP-47 标签）

> **注意**: 旧接口 `GET /v1/audio/voice/list` 已标识为过期（返回 `X-Deprecated: true` 响应头），请迁移至 `/v1/audio/voices`。

### 2.2 获取语音详情

获取指定语音的详细信息。

- 端点: GET `/v1/audio/voice/list/<voice_name>`
- Content-Type: `application/json`

#### 2.2.1 请求参数

|参数名|类型|必填|说明|
|--|--|--|--|
|voice_name | String	| 是 | 语音的 short_name |

#### 2.2.2 响应示例

```json
{
  "name": "xiaoyan",
  "short_name": "xiaoyan",
  "description": "小燕 - 女性声音",
  "locale": "zh-CN"
}
```

#### 2.2.3 错误响应

```json
{
  "error": "Voice 'unknown_voice' not found"
}
```

### 2.3 获取模型列表

获取可用的 TTS 模型列表。

- 端点: GET `/v1/models`
- Content-Type: `application/json`

#### 2.3.1 响应示例

```json
{
  "object": "list",
  "data": [
    {
      "id": "oddtts-ODDTTS_EDGETTS",
      "object": "model",
      "created": 1700000000,
      "owned_by": "oddtts",
      "permission": [],
      "root": "ODDTTS_EDGETTS",
      "parent": null
    }
  ],
  "model": "ODDTTS_EDGETTS"
}
```

### 2.4 创建语音合成 (Create Speech)

OpenAI 兼容的语音合成接口。

- 端点: POST `/v1/audio/speech`
- Content-Type: `application/json`

#### 2.4.1 请求参数

|参数名|类型|必填|默认值|说明|
|--|--|--|--|--|
|input | String	| 是 | -	| 要合成的文本内容|
|voice | String	| 是 | -	| 音色 ID，从语音列表获取（支持克隆音色）|
|speed | Float	| 否 | 1.0	| 语速，范围 0.25 - 4.0|
|response_format | String	| 否 | mp3	| 输出音频格式，支持 mp3, wav 等|
|locale | String	| 否 | zh-CN	| 语言区域|
|model | String	| 否 | -	| 请求级模型路由，如 `oddtts-kokoro-v1-1`|
|prompt_audio_path | String	| 否 | -	| 克隆音色参考音频路径（部分引擎支持）|
|prompt_text | String	| 否 | -	| 克隆音色参考文本（部分引擎支持）|

> 注：`speed` 为倍率（1.0 为原速）。超出 0.25 ~ 4.0 返回 400，各引擎再按自身范围（多数 0.5 ~ 2.0）截断；Audio8 / MOSS-TTS-Nano / IndexTTS 的语速由 ffmpeg 后处理实现，本接口在 `speed ≠ 1.0` 时自动走 bytes 路径变速后返回。

#### 2.4.2 请求示例 (cURL)

```cmd
curl http://localhost:9001/v1/audio/speech -H "Content-Type: application/json" -d "{ \"input\": \"欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。\", \"voice\": \"zm_009\", \"response_format\": \"mp3\", \"speed\": 1.0 }" --output speech.mp3
```

Python 调用示例

```python
from pathlib import Path
import openai

client = openai.OpenAI(
    base_url="http://localhost:9001/v1",
    api_key="dummy"  # 本地部署无需真实 Key
)

speech_file_path = Path(__file__).parent / "speech.mp3"

response = client.audio.speech.create(
    model="oddtts-ODDTTS_EDGETTS",
    voice="xiaoyan",
    input="欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。"
)

response.stream_to_file(speech_file_path)
print(f"Audio saved to {speech_file_path}")
```

#### 2.4.3 响应

成功: 直接返回音频二进制流（Binary Stream）。
失败: 返回 JSON 格式的错误信息。

### 2.5 WebSocket 实时语音合成

通过 WebSocket 连接进行实时语音合成，支持长文本自动分段，降低首包延迟。

- 端点: WebSocket `/v1/audio/speech/ws`
- 协议: 先发送 JSON 文本帧，服务端返回文本帧 + 二进制音频帧

#### 2.5.1 请求参数（首帧 JSON）

参数同 `POST /v1/audio/speech`，额外支持：

| 参数名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| input | String | 是 | - | 要合成的文本内容 |
| voice | String | 是 | - | 音色 ID |
| speed | Float | 否 | 1.0 | 语速，范围 0.25 - 4.0 |
| response_format | String | 否 | wav | 输出音频格式（wav 或 mp3） |
| model | String | 否 | - | 请求级模型路由 |

> 注：WebSocket 走流式合成路径，Audio8 / MOSS-TTS-Nano / IndexTTS 在此接口下忽略 `speed`（按原速输出），需要变速请改用 `/v1/audio/speech`、`/api/oddtts/file` 或 `/api/oddtts/base64`。

#### 2.5.2 通信协议

客户端发送 JSON 文本帧后，服务端按顺序返回：

1. **Header 帧**（文本）:
```json
{"type": "header", "format": "wav", "mode": "single|chunked", "total_chunks": 3}
```

2. **Chunk 元数据帧**（文本，仅分段模式）:
```json
{"type": "chunk", "index": 0, "text": "第一段文本"}
```

3. **音频二进制帧**（二进制）: 音频数据分片（每片最大 32KB）

4. **结束帧**（文本）:
```json
{"type": "end", "generation_time": 1.234, "total_bytes": 12345, "download_url": "/api/download_ws/<token>", "download_format": "wav"}
```

- `download_url`: 若合成成功且为多段合并，提供完整音频下载链接

5. **错误帧**（文本）:
```json
{"type": "error", "message": "错误描述"}
```

#### 2.5.3 请求示例 (JavaScript)

```javascript
const ws = new WebSocket('ws://localhost:9001/v1/audio/speech/ws');
ws.onopen = () => {
  ws.send(JSON.stringify({
    input: "欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。",
    voice: "zm_011",
    speed: 1.0,
    response_format: "wav"
  }));
};
ws.onmessage = (event) => {
  if (typeof event.data === 'string') {
    const msg = JSON.parse(event.data);
    console.log(msg.type, msg);
    if (msg.type === 'end') {
      ws.close();
    }
  } else {
    // 二进制音频数据
    console.log('Received audio chunk:', event.data.byteLength);
  }
};
```

## 3. 原生 TTS API

### 3.1 TTS 生成 - 返回文件路径

将文本转换为音频文件，返回文件路径。

- 端点: POST `/api/oddtts/file`
- Content-Type: `application/json`

#### 3.1.1 请求参数

|参数名|类型|必填|默认值|说明|
|--|--|--|--|--|
|text | String	| 是 | -	| 要合成的文本内容|
|voice | String	| 是 | -	| 音色 ID，从语音列表获取|
|speed | Float	| 否 | 1.0	| 语速倍率，取值范围 0.25 ~ 4.0，1.0 为原速|
|volume | Integer	| 否 | 0	| 音量调整，负数减小，正数增大|
|pitch | Integer	| 否 | 0	| 音调调整，负数降低，正数升高|
|locale | String	| 否 | zh-CN	| 语言区域|
|response_format | String	| 否 | wav	| 输出音频格式，支持 wav, mp3 等|

#### 3.1.2 请求示例 (cURL)

文件合成：

```bash
curl http://localhost:9001/api/oddtts/file \
  -H "Content-Type: application/json" \
  -d '{
    "text": "欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。",
    "voice": "xiaoyan",
    "speed": 1.0,
    "volume": 0,
    "pitch": 0,
    "locale": "zh-CN",
    "response_format": "wav"
  }'
```

流式合成：

```bash
curl.exe -X POST https://tts.oddmeta.net/api/oddtts/stream ^
  -H "Content-Type: application/json" ^
  -d "{\"text\": \"欢迎关注我的公众号: 奥德元。一起学习AI，一起追赶时代！\", \"voice\": \"zm_011\", \"speed\": 1.0, \"volume\": 0, \"pitch\": 0}" ^
  -o test.wav
```

#### 3.1.3 响应示例

```json
{
  "status": "success",
  "file_path": "/tmp/abc123def456.wav",
  "format": "wav"
}
```

### 3.2 TTS 生成 - 返回 Base64

将文本转换为音频，返回 Base64 编码的音频数据。

- 端点: POST `/api/oddtts/base64`
- Content-Type: `application/json`

#### 3.2.1 请求参数

参数同 3.1.1

#### 3.2.2 响应示例

```json
{
  "status": "success",
  "base64": "UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=",
  "format": "wav"
}
```

### 3.3 TTS 生成 - 流式响应

将文本转换为音频，以流式方式返回音频数据。

- 端点: POST `/api/oddtts/stream`
- Content-Type: `application/json`

#### 3.3.1 请求参数

参数同 3.1.1

> 注：Audio8 / MOSS-TTS-Nano / IndexTTS 的语速由文件级 ffmpeg 后处理实现，流式接口不做变速，传入非 1.0 的 `speed` 会被忽略并输出 warning 日志。需要变速时请改用 3.1 文件接口、3.2 Base64 接口或 `/v1/audio/speech`。

#### 3.3.2 请求示例 (cURL)

```bash
curl http://localhost:9001/api/oddtts/stream \
  -H "Content-Type: application/json" \
  -d '{
    "text": "欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。",
    "voice": "zm_009",
    "response_format": "mp3"
  }' \
  --output speech.mp3
```

#### 3.3.3 响应

成功: 直接返回音频二进制流（Binary Stream）。
失败: 返回 JSON 格式的错误信息。

## 4. 音频文件操作 API

### 4.1 播放音频文件

在浏览器中播放指定的音频文件。

- 端点: GET `/play`

#### 4.1.1 请求参数

|参数名|类型|必填|说明|
|--|--|--|--|
|path | String	| 是 | 音频文件的绝对路径（需 URL 编码）|

#### 4.1.2 请求示例

```bash
curl "http://localhost:9001/play?path=%2Ftmp%2Fabc123def456.wav"
```

### 4.2 下载音频文件

下载指定的音频文件。

- 端点: GET `/download`

#### 4.2.1 请求参数

参数同 4.1.1

#### 4.2.2 请求示例

```bash
curl "http://localhost:9001/download?path=%2Ftmp%2Fabc123def456.wav" -o audio.mp3
```

## 5. 音色克隆 API

### 5.1 上传参考音频并注册音色

上传一段参考音频（建议 3-10 秒），注册为自定义音色。

- 端点: POST `/api/voice/clone`
- Content-Type: `multipart/form-data`

#### 5.1.1 请求参数

|参数名|类型|必填|默认值|说明|
|--|--|--|--|--|
|audio | File	| 是 | -	| 参考音频文件（wav/mp3/flac/m4a/ogg）|
|voice_id | String	| 是 | -	| 音色标识（字母、数字、下划线、连字符，1-64字符）|
|display_name | String	| 否 | voice_id的值	| 展示名称（如"小明"）|
|engine | String	| 否 | 自动推导	| 目标引擎：moss_nano / audio8_0_1b / audio8_0_6b / zipvoice / luxtts / indextts|
|locale | String	| 否 | zh-CN	| 语言区域|
|gender | String	| 否 | Unknown	| 性别（Male/Female/Unknown）|
|prompt_text | String	| 否 | -	| 参考音频对应的文本（用于提升克隆效果）|

#### 5.1.2 请求示例 (cURL)

```bash
curl -X POST http://localhost:9001/api/voice/clone \
  -F "audio=@reference.wav" \
  -F "voice_id=xiaoming" \
  -F "display_name=小明" \
  -F "engine=moss_nano" \
  -F "prompt_text=这是参考音频的文本内容"
```

#### 5.1.3 响应示例

```json
{
  "success": true,
  "voice": {
    "voice_id": "xiaoming",
    "display_name": "小明",
    "engine": "moss_nano",
    "locale": "zh-CN",
    "gender": "Unknown",
    "created_at": "2026-11-29T12:00:00"
  }
}
```

### 5.2 列出自定义音色

获取所有已注册的自定义克隆音色。

- 端点: GET `/api/voice/clone/list`
- Content-Type: `application/json`

#### 5.2.1 请求参数

|参数名|类型|必填|说明|
|--|--|--|--|
|engine | String	| 否 | 按引擎筛选（如 moss_nano、audio8_0_1b）|

#### 5.2.2 响应示例

```json
{
  "success": true,
  "voices": [
    {
      "name": "xiaoming",
      "display_name": "小明",
      "engine": "moss_nano",
      "locale": "zh-CN"
    }
  ]
}
```

### 5.3 删除克隆音色

删除指定的克隆音色及其参考音频文件。

- 端点: DELETE `/api/voice/clone/<engine>/<voice_id>`
- Content-Type: `application/json`

#### 5.3.1 请求示例 (cURL)

```bash
curl -X DELETE http://localhost:9001/api/voice/clone/moss_nano/xiaoming
```

#### 5.3.2 响应示例

```json
{
  "success": true,
  "message": "Voice 'xiaoming' deleted"
}
```

### 5.4 试听参考音频

播放/下载指定克隆音色的参考音频。

- 端点: GET `/api/voice/clone/audio/<engine>/<voice_id>`
- 返回: 音频二进制流（WAV 格式）

#### 5.4.1 请求示例 (cURL)

```bash
curl "http://localhost:9001/api/voice/clone/audio/moss_nano/xiaoming" --output reference.wav
```

### 5.5 更新克隆音色元数据

更新指定克隆音色的展示名称、语言区域、性别或参考文本。

- 端点: PUT `/api/voice/clone/<engine>/<voice_id>`
- Content-Type: `application/json`

#### 5.5.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| display_name | String | 否 | 新的展示名称 |
| locale | String | 否 | 新的语言区域 |
| gender | String | 否 | 新的性别（Male/Female/Unknown） |
| prompt_text | String | 否 | 新的参考文本 |

#### 5.5.2 请求示例 (cURL)

```bash
curl -X PUT http://localhost:9001/api/voice/clone/moss_nano/xiaoming \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "小明同学",
    "locale": "zh-CN",
    "gender": "Male",
    "prompt_text": "你好，我是小明。"
  }'
```

#### 5.5.3 响应示例

```json
{
  "success": true,
  "voice": {
    "voice_id": "xiaoming",
    "display_name": "小明同学",
    "engine": "moss_nano",
    "locale": "zh-CN",
    "gender": "Male"
  }
}
```

### 5.6 克隆音色使用说明

- 克隆音色注册后，可在 `/v1/audio/voices` 的 `uploaded_voices` 中查看，也可通过旧接口 `/v1/audio/voice/list` 获取完整对象列表
- 在 TTS 合成 API 中，直接将 `voice` 参数设置为克隆音色的 `voice_id` 即可使用
- OpenAI 兼容 API 同样支持：`POST /v1/audio/speech` 的 `voice` 字段传入克隆音色名称

**使用示例**：

```bash
# 使用克隆音色进行合成（OpenAI 兼容 API）
curl -X POST http://localhost:9001/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{
    "input": "欢迎关注我的公众号：奥德元。一起学习AI，一起追赶时代。",
    "voice": "xiaoming",
    "response_format": "mp3"
  }' \
  --output cloned_speech.mp3
```

### 5.7 支持克隆的引擎

| 引擎 | engine 参数值 | 说明 |
|------|--------------|------|
| MOSS-TTS-Nano 0.1B | `moss_nano` | OpenMOSS 轻量级多语言 TTS，纯 CPU，近 20 种语言 |
| Audio8 0.1B ONNX INT8 | `audio8_0_1b` | Audio8 0.1B，纯 CPU，11 种语言，44.1kHz |
| Audio8 0.6B ONNX INT4 | `audio8_0_6b` | Audio8 0.6B，纯 CPU，11 种语言，44.1kHz |
| LuxTTS | `luxtts` | 基于 ZipVoice 的轻量级零样本音色克隆，纯 CPU/GPU，中英混合，48kHz |
| IndexTTS | `indextts` | B站开源零样本音色克隆 ONNX，纯 CPU，支持中英日西阿，22.05kHz |

## 6. 配置管理 API

### 6.1 获取 TTS 类型列表

获取所有支持的 TTS 引擎类型及当前配置。

- 端点: GET `/api/config/tts-types`
- Content-Type: `application/json`

#### 6.1.1 响应示例

```json
{
  "types": [
    {
      "value": 1,
      "name": "ODDTTS_GPTSOVITS",
      "description": "OddGPT-SoVITS - 基于GPT-SoVITS的语音合成引擎（需8G以上GPU）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": [0.5, 2.0],
      "download_status": "not_required"
    },
    {
      "value": 2,
      "name": "ODDTTS_EDGETTS",
      "description": "EdgeTTS - 微软Edge浏览器的在线TTS服务(无需GPU)",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": [0.5, 2.0],
      "download_status": "not_required"
    },
    {
      "value": 3,
      "name": "ODDTTS_CHATTTS",
      "description": "ChatTTS - 专为对话场景设计的TTS引擎（需4G以上GPU）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": null,
      "download_status": "not_downloaded"
    },
    {
      "value": 4,
      "name": "ODDTTS_BERTVITS2",
      "description": "Bert-VITS2 - 基于BERT和VITS的语音合成（需4G以上GPU）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": [0.5, 2.0],
      "download_status": "not_downloaded"
    },
    {
      "value": 5,
      "name": "ODDTTS_BERTVITS2_V2",
      "description": "Bert-VITS2 V2 - Bert-VITS2的升级版本（需4G以上GPU）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": null,
      "download_status": "not_downloaded"
    },
    {
      "value": 6,
      "name": "ODDTTS_KOKORO",
      "description": "Kokoro - 轻量级多语言TTS引擎（纯CPU，中文）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    },
    {
      "value": 7,
      "name": "ODDTTS_KOKORO_V1_1",
      "description": "Kokoro V1.1 - Kokoro引擎的1.1版本（纯CPU，中英混合）",
      "enable": true,
      "supports_voice_clone": false,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    },
    {
      "value": 8,
      "name": "ODDTTS_AUDIO8_0_1B_ONNX_INT8",
      "description": "Audio8 0.1B ONNX INT8 - Audio8 0.1B语音合成（纯CPU，11种语言，44.1kHz）",
      "enable": true,
      "supports_voice_clone": true,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    },
    {
      "value": 9,
      "name": "ODDTTS_AUDIO8_0_6B_ONNX_INT4",
      "description": "Audio8 0.6B ONNX INT4 - Audio8 0.6B语音合成（纯CPU，11种语言，44.1kHz）",
      "enable": true,
      "supports_voice_clone": true,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    },
    {
      "value": 10,
      "name": "ODDTTS_MOSS_NANO",
      "description": "MOSS-TTS-Nano 0.1B ONNX - OpenMOSS轻量级多语言TTS（纯CPU，近20种语言，48kHz）",
      "enable": true,
      "supports_voice_clone": true,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    },
    {
      "value": 11,
      "name": "ODDTTS_ZIPVOICE",
      "description": "ZipVoice-ONNX-INT8-ZH-EN - ZipVoice轻量级多语言TTS（纯CPU，支持中英混合）",
      "enable": true,
      "supports_voice_clone": true,
      "speed_range": [0.5, 2.0],
      "download_status": "downloaded"
    }
  ],
  "current": {
    "value": 7,
    "name": "ODDTTS_KOKORO_V1_1",
    "description": "Kokoro V1.1 - Kokoro引擎的1.1版本（纯CPU，中英混合）",
    "enable": true,
    "speed_range": [0.5, 2.0],
    "download_status": "downloaded"
  }
}
```

`speed_range` 为该引擎支持的语速区间 `[下限, 上限]`（倍率，1.0 为原速），`null` 表示引擎不支持语速调节。前端据此启用/禁用语速滑块并限定可拖动范围。

### 6.2 保存配置

更新 TTS 引擎配置并自动生效。

- 端点: POST `/api/config/save`
- Content-Type: `application/json`

#### 6.2.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| tts_type | Integer | 否 | TTS 类型的 value，参考 6.1 |
| model_base_dir | String | 否 | 模型根目录路径（绝对路径或相对 data_root 的路径） |
| voices_base_dir | String | 否 | 克隆音色根目录路径 |
| preload_model | Boolean | 否 | 启动时是否预加载模型 |
| enable_gpu | Boolean | 否 | 是否启用 GPU |
| disable_stream | Boolean | 否 | 是否禁用流式模式 |
| concurrent_thread | Integer | 否 | 并发线程数（0 会重置为 4） |
| task_max_workers | Integer | 否 | 任务队列最大并发数（0 会重置为 1） |

至少传入一个参数。

#### 6.2.2 请求示例

```bash
# 切换 TTS 引擎
curl http://localhost:9001/api/config/save \
  -H "Content-Type: application/json" \
  -d '{
    "tts_type": 7
  }'

# 修改模型目录
curl http://localhost:9001/api/config/save \
  -H "Content-Type: application/json" \
  -d '{
    "model_base_dir": "D:/oddtts/models"
  }'
```

### 6.3 获取当前完整配置

获取当前系统的完整配置信息，包括 TTS 引擎、模型目录、并发线程数等。

- 端点: GET `/api/config/current`
- Content-Type: `application/json`

#### 6.3.1 响应示例

```json
{
  "success": true,
  "config": {
    "tts_type": {
      "value": 7,
      "name": "ODDTTS_KOKORO_V1_1",
      "description": "Kokoro V1.1 - Kokoro引擎的1.1版本（纯CPU，中英混合）"
    },
    "model_base_dir": "models",
    "model_base_dir_display": "C:\\Users\\xxx\\AppData\\Local\\oddtts\\models",
    "voices_base_dir": "",
    "voices_base_dir_display": "C:\\Users\\xxx\\AppData\\Local\\oddtts\\voices",
    "preload_model": true,
    "enable_gpu": false,
    "disable_stream": false,
    "concurrent_thread": 8,
    "task_max_workers": 2,
    "gptsovits_api_url": "http://127.0.0.1:9880"
  }
}
```

### 6.4 保存模型启用状态

批量启用或禁用指定模型，控制其在模型市场和语音列表中的可见性。

- 端点: POST `/api/config/enabled-models`
- Content-Type: `application/json`

#### 6.4.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| `ODDTTS_xxx` | Boolean | 否 | 模型名称作为键，值为 `true`（启用）或 `false`（禁用） |

至少传入一个有效参数。

#### 6.4.2 请求示例

```bash
curl http://localhost:9001/api/config/enabled-models \
  -H "Content-Type: application/json" \
  -d '{
    "ODDTTS_EDGETTS": true,
    "ODDTTS_KOKORO_V1_1": false
  }'
```

#### 6.4.3 响应示例

```json
{
  "success": true,
  "message": "模型启用状态已保存: ODDTTS_EDGETTS: 启用; ODDTTS_KOKORO_V1_1: 禁用",
  "enabled_models": {
    "ODDTTS_EDGETTS": true,
    "ODDTTS_KOKORO_V1_1": false
  }
}
```

## 7. 云端引擎配置 API

适用于 Qwen TTS、Doubao TTS、Tencent TTS 等云端 TTS 引擎的密钥与参数管理。

### 7.1 列出所有云端引擎配置

- 端点: GET `/api/cloud-config`
- Content-Type: `application/json`

#### 7.1.1 响应示例

```json
{
  "success": true,
  "configs": {
    "qwen_tts": {
      "base_url": "https://dashscope.aliyuncs.com/api/v1",
      "model": "qwen-tts",
      "voice": "zh-CN-XiaoxiaoNeural",
      "api_key_configured": true
    },
    "doubao": {
      "base_url": "",
      "model": "",
      "voice": "",
      "api_key_configured": false
    }
  }
}
```

### 7.2 获取指定云端引擎配置

- 端点: GET `/api/cloud-config/<engine_name>`
- Content-Type: `application/json`

#### 7.2.1 响应示例

```json
{
  "success": true,
  "engine": "qwen_tts",
  "base_url": "https://dashscope.aliyuncs.com/api/v1",
  "model": "qwen-tts",
  "voice": "zh-CN-XiaoxiaoNeural",
  "api_key_configured": true
}
```

### 7.3 保存云端引擎配置

- 端点: POST `/api/cloud-config/<engine_name>`
- Content-Type: `application/json`

#### 7.3.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| base_url | String | 否 | 云端 API 基础地址 |
| api_key | String | 否 | 云端 API 密钥（留空则保持旧值） |
| model | String | 否 | 模型名称 |
| voice | String | 否 | 默认音色 |

#### 7.3.2 请求示例

```bash
curl -X POST http://localhost:9001/api/cloud-config/qwen_tts \
  -H "Content-Type: application/json" \
  -d '{
    "base_url": "https://dashscope.aliyuncs.com/api/v1",
    "api_key": "sk-xxxxxxxx",
    "model": "qwen-tts",
    "voice": "zh-CN-XiaoxiaoNeural"
  }'
```

#### 7.3.3 响应示例

```json
{
  "success": true,
  "message": "qwen_tts 配置已保存",
  "base_url": "https://dashscope.aliyuncs.com/api/v1",
  "model": "qwen-tts",
  "voice": "zh-CN-XiaoxiaoNeural",
  "api_key_configured": true
}
```

## 8. 模型管理 API

### 8.1 获取所有模型列表及下载状态

获取所有内置模型和自定义模型的列表，包含下载状态信息。

- 端点: GET `/api/models/all`
- Content-Type: `application/json`

#### 8.1.1 响应示例

```json
{
  "success": true,
  "count": 12,
  "models": [
    {
      "id": "ODDTTS_KOKORO_V1_1",
      "name": "ODDTTS_KOKORO_V1_1",
      "value": 7,
      "description": "Kokoro V1.1 - Kokoro引擎的1.1版本（纯CPU，中英混合）",
      "enable": true,
      "model_key": "kokoro_v11",
      "download_status": "downloaded",
      "model_path": "C:\\Users\\xxx\\AppData\\Local\\oddtts\\models\\kokoro_v11",
      "required": true,
      "model_name": "oddtts-kokoro-v1-1",
      "supported_locales": ["zh-CN", "en-US"],
      "supports_voice_clone": false,
      "is_custom": false
    }
  ]
}
```

- `download_status`: `downloaded` | `not_downloaded` | `not_required` | `unknown`

### 8.2 获取已加载模型列表

获取当前已加载到内存中的模型列表。

- 端点: GET `/api/models/loaded`
- Content-Type: `application/json`

#### 8.2.1 响应示例

```json
{
  "success": true,
  "count": 1,
  "models": ["ODDTTS_KOKORO_V1_1"]
}
```

### 8.3 下载模型

触发指定模型的下载任务，支持内置模型和自定义模型。下载为异步后台任务，通过 SSE 接口获取进度。

- 端点: POST `/api/models/download`
- Content-Type: `application/json`

#### 8.3.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | String | 是 | 模型 ID 或 model_name，如 `oddtts-kokoro-v1-1` |

#### 8.3.2 请求示例

```bash
curl -X POST http://localhost:9001/api/models/download \
  -H "Content-Type: application/json" \
  -d '{
    "model": "oddtts-kokoro-v1-1"
  }'
```

#### 8.3.3 响应示例

```json
{
  "success": true,
  "message": "下载任务已启动",
  "model": "oddtts-kokoro-v1-1",
  "task_id": "a1b2c3d4...",
  "target_path": "C:\\Users\\xxx\\AppData\\Local\\oddtts\\models\\kokoro_v11"
}
```

### 8.4 SSE 下载进度推送

通过 Server-Sent Events 实时获取模型下载进度。

- 端点: GET `/api/models/download/stream?task_id=<task_id>`
- Content-Type: `text/event-stream`

#### 8.4.1 事件格式

```
data: {"status": "downloading", "message": "正在下载 Kokoro V1.1...", "progress": 30, "model_name": "oddtts-kokoro-v1-1"}

data: {"status": "completed", "message": "模型 ODDTTS_KOKORO_V1_1 下载完成", "progress": 100, "model_name": "oddtts-kokoro-v1-1"}

data: {"status": "closed", "message": "连接关闭"}
```

### 8.5 卸载模型

从内存中卸载指定模型，释放显存/内存资源。

- 端点: POST `/api/models/unload`
- Content-Type: `application/json`

#### 8.5.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| model | String | 是 | 模型名称，如 `ODDTTS_KOKORO_V1_1` |

#### 8.5.2 请求示例

```bash
curl -X POST http://localhost:9001/api/models/unload \
  -H "Content-Type: application/json" \
  -d '{
    "model": "ODDTTS_KOKORO_V1_1"
  }'
```

#### 8.5.3 响应示例

```json
{
  "success": true,
  "message": "模型 ODDTTS_KOKORO_V1_1 已卸载"
}
```

### 8.6 删除模型文件

删除已下载的模型文件（从磁盘移除）。

- 端点: POST `/api/models/delete`
- Content-Type: `application/json`

#### 8.6.1 请求参数

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| id / model | String | 是 | 模型 ID |
| is_custom | Boolean | 否 | 是否为自定义模型 |

### 8.7 自定义模型管理

#### 8.7.1 列出自定义模型

- 端点: GET `/api/models/custom`

```json
{
  "success": true,
  "models": [
    {
      "id": "uuid-xxx",
      "name": "我的模型",
      "model_key": "my_model",
      "description": "自定义模型",
      "marker_file": "config.json",
      "repo_id": "user/repo",
      "supported_locales": ["zh-CN"],
      "created_at": "2026-11-29T12:00:00"
    }
  ]
}
```

#### 8.7.2 添加自定义模型

- 端点: POST `/api/models/custom`

| 参数名 | 类型 | 必填 | 说明 |
|--------|------|------|------|
| name | String | 是 | 模型名称 |
| model_key | String | 是 | 模型目录名（不含路径分隔符） |
| description | String | 否 | 模型描述 |
| marker_file | String | 否 | 用于检测下载完成的标记文件 |
| repo_id | String | 否 | 下载源仓库 ID |
| supported_locales | Array | 否 | 支持的语种列表 |

#### 8.7.3 删除自定义模型条目

- 端点: DELETE `/api/models/custom/<model_id>`

## 9. 长文本 TTS 任务队列 API

适用于超长文本（如整本书、长文章）的异步 TTS 合成，支持 SSE 进度推送和分段下载。

### 9.1 创建 TTS 任务

- 端点: POST `/api/tts/task`
- Content-Type: `application/json`

#### 9.1.1 请求参数

参数同 `POST /v1/audio/speech`，支持 `input` / `voice` / `speed` / `response_format` / `model` / `prompt_audio_path` / `prompt_text` 等。

#### 9.1.2 请求示例

```bash
curl -X POST http://localhost:9001/api/tts/task \
  -H "Content-Type: application/json" \
  -d '{
    "input": "很长很长的文本内容...",
    "voice": "zm_011",
    "speed": 1.0,
    "response_format": "wav"
  }'
```

#### 9.1.3 响应示例

```json
{
  "success": true,
  "task_id": "task-uuid-xxx",
  "status": "pending"
}
```

### 9.2 查询任务状态

- 端点: GET `/api/tts/task/<task_id>`

#### 9.2.1 响应示例

```json
{
  "success": true,
  "task_id": "task-uuid-xxx",
  "status": "running",
  "current_segment": 3,
  "total_segments": 10,
  "response_format": "wav",
  "error": null,
  "merged_file": null
}
```

- `status`: `pending` | `running` | `completed` | `failed`

### 9.3 SSE 任务进度推送

- 端点: GET `/api/tts/task/<task_id>/events`
- Content-Type: `text/event-stream`

实时推送任务进度事件，格式为 SSE `data:` 行，每行一个 JSON 对象。

### 9.4 获取任务音频段

- 端点: GET `/api/tts/task/<task_id>/chunk/<chunk_idx>`

下载指定段的音频文件（分段合成时使用）。

### 9.5 下载合并后的完整音频

- 端点: GET `/api/tts/task/<task_id>/download`

任务完成后，下载合并后的完整音频文件。

## 10. 文件系统与辅助 API

### 10.1 列出目录

用于前端目录选择器，列出指定路径下的子目录。

- 端点: GET `/api/fs/list?path=<path>`
- Content-Type: `application/json`

#### 10.1.1 响应示例

```json
{
  "success": true,
  "current_path": "C:\\Users\\xxx",
  "parent_path": "C:\\Users",
  "directories": [
    {"name": "Documents", "path": "C:\\Users\\xxx\\Documents"},
    {"name": "Downloads", "path": "C:\\Users\\xxx\\Downloads"}
  ]
}
```

- 空 `path` 时，Windows 返回盘符列表，Linux/macOS 返回 `/` 下的目录。

### 10.2 下载 WebSocket 合并音频

WebSocket 合成完成后，若服务端合并了多段音频，可通过此接口下载完整文件。

- 端点: GET `/api/download_ws/<token>`
- 返回: 音频二进制流（带 `Content-Disposition: attachment`）

## 11. 注意事项

- API Key:

  - 本地部署时，api_key 字段可填写任意字符串（如 "dummy" 或 "sk-xxx"），服务端通常不进行严格鉴权，但建议在生产环境中配置密钥。

- 音频格式:

  - 支持 wav, mp3, ogg, flac 等多种输出格式。
  - 默认格式：OpenAI API 为 mp3，原生 API 为 wav。

- 文本长度限制:

  - 单次请求的 text 文本长度建议控制在合理范围内（如 4096 字符以内），过长文本建议分段合成。

- 并发与性能:

  - 响应速度取决于服务器 GPU/CPU 性能。
  - 高并发场景下建议启用队列机制或使用异步客户端。

  - TTS 引擎选择:

  - EdgeTTS: 无需 GPU，适合快速测试和轻量级应用。
  - OddGPT-SoVITS: 需 8G 以上 GPU，音质最佳。
  - ChatTTS: 需 4G 以上 GPU，专为对话场景优化。
  - Bert-VITS2: 需 4G 以上 GPU，支持多语言。
  - Kokoro: 纯 CPU 运行，适合资源受限环境。
  - Kokoro V1.1: Kokoro 的 1.1 版本，支持中英混合。
  - ZipVoice: 纯 CPU 运行，支持中英混合，基于 Flow Matching 架构，内置预设音色（不支持克隆）。
  - LuxTTS: 纯 CPU/GPU，基于 ZipVoice 的轻量级零样本音色克隆，48kHz，中英混合。
  - IndexTTS: 纯 CPU，B站开源零样本音色克隆 ONNX，支持中英日西阿，22.05kHz。
  - MOSS-TTS-Nano: 纯 CPU 运行，近 20 种语言，支持音色克隆。
  - Audio8 0.1B: 纯 CPU 运行，11 种语言，支持音色克隆。
  - Audio8 0.6B: 纯 CPU 运行，11 种语言，支持音色克隆。
  - Qwen TTS: 云端引擎，阿里云通义千问实时语音合成，中文，24kHz。
  - Doubao TTS: 云端引擎，火山引擎豆包语音合成，中日英西，24kHz。
  - Tencent TTS: 云端引擎，腾讯云语音合成，中英，16kHz。

  - 语速: 所有引擎统一使用 `speed` 参数（0.25 ~ 4.0），各引擎按自身声明范围截断；Audio8 / MOSS-TTS-Nano / IndexTTS 底层接口无语速参数，由 ffmpeg 后处理变速，`/api/oddtts/file`、`/api/oddtts/base64` 与 `/v1/audio/speech` 生效（stream / WebSocket / 任务队列保持原速）。设计背景与完整矩阵见 [语速参数（speed）设计与引擎支持说明](oddtts-speed-parameter.md)。

- 音色克隆:

  - 支持引擎：LuxTTS、IndexTTS、MOSS-TTS-Nano、Audio8 0.1B、Audio8 0.6B。
  - 操作方式：通过 `/api/voice/clone` 上传参考音频注册音色，或通过 Web 界面"音色克隆"标签页操作。
  - 使用方式：克隆音色注册后，直接在 TTS 合成 API 的 `voice` 参数中传入克隆音色的 `voice_id` 即可。
  - OpenAI 兼容 API 同样支持：`POST /v1/audio/speech` 的 `voice` 字段传入克隆音色名称。

- 与 OpenAI 的差异:

  - 模型 ID: 使用项目定义的模型 ID（如 `oddtts-ODDTTS_EDGETTS`）而非 OpenAI 的 `tts-1`。
  - 音色支持: 支持的 voice 列表取决于当前选择的 TTS 引擎。
  - 参数调整: 原生 API 与 OpenAI API 均使用 `speed` 参数（语速倍率，范围 0.25 ~ 4.0，1.0 为原速），并支持 `volume`、`pitch` 两个百分比参数（仅原生 API）。
  
    各引擎支持的语速范围（越界时按引擎上限/下限截断并输出 warning 日志）：
  
    |引擎|speed 支持范围|说明|
    |--|--|--|
    |EDGETTS / MELOTTS / BERTVITS2|0.5 ~ 2.0|转换为 rate 百分比后传入|
    |KOKORO / KOKORO_V1_1 / ZIPVOICE / GPTSOVITS / QWEN_TTS / LUXTTS|0.5 ~ 2.0|直接使用倍率|
    |DOUBAO|0.8 ~ 2.0|直接使用倍率|
    |TENCENT|0.5 ~ 2.0|映射为腾讯 Speed 参数（-2 ~ 2）|
    |AUDIO8 (0.1B/0.6B) / MOSS_NANO / INDEXTTS|0.5 ~ 2.0|引擎本身无语速参数，由 ffmpeg 后处理变速；**`/api/oddtts/file`、`/api/oddtts/base64` 与 `/v1/audio/speech`（`speed ≠ 1.0` 时自动走 bytes 路径）生效**，WebSocket、`/api/oddtts/stream` 与任务队列走流式路径，忽略并输出 warning|
    |CHATTTS / BERTVITS2_V2|不支持|忽略 speed 参数|

    超出 0.25 ~ 4.0 的请求直接返回 400（`speed参数必须在0.25-4.0之间`）；后处理变速依赖系统 `ffmpeg`（与 pydub 共用可执行文件），未安装时记录 error 日志并原速输出。
  - 请求级模型路由: OddTTS 支持在 `POST /v1/audio/speech` 中传入 `model` 参数（如 `oddtts-kokoro-v1-1`），临时切换到指定引擎进行合成。
  - 克隆音色: OddTTS 支持通过 `prompt_audio_path` 和 `prompt_text` 参数在 OpenAI 兼容 API 中使用克隆音色。

## 12. 错误码说明

遵循 HTTP 标准状态码及 OpenAI 错误格式：

```json
{
  "error": {
    "message": "Invalid value for 'voice': 'unknown_voice'. Supported voices: ['xiaoyan', 'xiaoxiao']",
    "type": "invalid_request_error",
    "param": "voice",
    "code": "invalid_value"
  }
}
```

| 错误状态码 | 含义 | 常见原因 |
| ---------|------|--------|
| 400 | Bad Request | 参数缺失、格式错误、不支持的音色 |
| 401 | Unauthorized | API Key 无效（若启用了鉴权）|
| 404 | Not Found | 语音不存在、文件不存在 |
| 429 | Too Many Requests | 超过速率限制 |
| 500 | Internal Server Error | 服务端推理失败、显存溢出 |
| 503 | Service Unavailable | 服务端异常 |