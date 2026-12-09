<div align="center">

<h1>OddTTS</h1>
<p><strong>多引擎 TTS 语音合成 API 服务</strong> — 兼容 OpenAI TTS API</p>

<p>
  <a href="https://github.com/oddmeta/oddtts" target="_blank">⭐ GitHub</a> ·
  <a href="https://www.oddmeta.net" target="_blank">🏠 官方网站</a> ·
  <a href="https://tts.oddmeta.net" target="_blank">🌐 在线演示</a> ·
  <a href="https://oddmeta.net/docs/oddtts" target="_blank">📖 文档中心</a>
</p>

<p>
  <a href="https://pypi.org/project/oddtts/"><img src="https://img.shields.io/pypi/v/oddtts?style=flat-square&color=blue" alt="PyPI Version"></a>
  <a href="https://pypi.org/project/oddtts/"><img src="https://img.shields.io/pypi/pyversions/oddtts?style=flat-square&color=green" alt="Python Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square" alt="License: MIT"></a>
  <a href="https://github.com/oddmeta/oddtts"><img src="https://img.shields.io/github/stars/oddmeta/oddtts?style=flat-square&color=orange" alt="GitHub Stars"></a>
</p>

<p>
  <a href="README.md">English</a> | <a href="README.chs.md">中文</a>
</p>

</div>

---

> **v3.0 破坏性变更** — 旧 `rate` 参数已彻底移除，所有接口与引擎统一使用 OpenAI 风格的 `speed` 参数（`0.25 ~ 4.0`，`1.0` 为原速，越界返回 HTTP 400）。
>
> **v2.3 亮点：音色克隆 + WebSocket + 任务队列** — 上传 3-10 秒参考音频即可克隆任意音色。支持 WebSocket 实时合成和长文本任务队列，适合有声书级别生成。

OddTTS 是一个功能强大的多引擎语音合成服务，提供统一的 API 接口和友好的 Web 界面。一套接口支持多种主流 TTS 引擎，包括 **EdgeTTS**、**Kokoro-82M-v1.1-zh**、**ZipVoice**、**LuxTTS**、**IndexTTS**、**ChatTTS**、**Bert-VITS2**、**GPT-SoVITS v2**、**MOSS-TTS-Nano**、**Audio8** 等，同时提供 **OpenAI 兼容的 TTS API**。

## v2.3 更新亮点

- **模型市场** — 通过 `/settings` 设置页统一管理模型下载、卸载与切换。支持 HuggingFace / ModelScope 双源自动拉取，未下载模型会有橙色标记提醒。
- **WebSocket 实时合成** — 新增 `/v1/audio/speech/ws` 端点，低延迟流式推送，长文本自动分段，适合实时对话和边播边读场景。
- **长文本任务队列** — 异步 TTS 任务队列配合 SSE 进度推送，提交后后台分段合成，完成后统一下载，适合有声书级别生成。
- **OpenAI 兼容 API 升级** — 支持请求级 `model` 参数动态路由切换引擎，`volume` / `pitch` 参数真正生效，零迁移成本接入。

📄 [阅读完整 v2.3 更新日志](docs/20261129/20261129-OddTTS-v2.3-更新速递.md)

## 特性

- **多引擎支持** — 集成 EdgeTTS、Kokoro、ZipVoice、LuxTTS、IndexTTS、ChatTTS、Bert-VITS2、GPT-SoVITS、MOSS-TTS-Nano、Audio8、Qwen TTS、Doubao TTS、Tencent TTS 等多种 TTS 引擎
- **统一语速控制** — 所有接口与引擎统一使用 `speed` 参数（`0.25 ~ 4.0`），按引擎自动截断，并通过 `speed_range` 声明能力。Audio8、MOSS-TTS-Nano、IndexTTS 底层无语速参数，通过 `/v1/audio/speech`、`/api/oddtts/file`、`/api/oddtts/base64` 输出时由 ffmpeg 变速不变调补偿
- **音色克隆** — 上传参考音频即可克隆任意音色，通过 API 和 Web 界面直接使用（v2.0+）。支持 LuxTTS、IndexTTS、MOSS-TTS-Nano、Audio8 0.1B、Audio8 0.6B
- **OpenAI 兼容 API** — 可直接替换 OpenAI `/v1/audio/speech` 接口，支持请求级模型路由和克隆音色
- **WebSocket 实时合成** — 通过 `/v1/audio/speech/ws` 低延迟流式合成，长文本自动分段
- **长文本任务队列** — 异步 TTS 任务队列，支持 SSE 进度推送，适合有声书级别生成
- **模型管理** — 通过 REST API 下载、卸载和监控模型状态
- **多种输出方式** — 文件路径返回、Base64 编码返回、流式响应、WebSocket 二进制帧
- **Web 界面** — 可视化操作界面，含音色克隆管理面板
- **高度可配置** — 支持 GPU 加速、并发线程调整、模型预加载、自定义模型目录
- **跨平台** — 支持 Windows、Linux、macOS
- **纯 CPU 运行** — 多个引擎无需 GPU 即可运行

## 支持的引擎

| 引擎 | 模型大小 | 原版显存需求 | 纯 CPU | 速度 | 支持语言 | 音色克隆 |
|------|---------|-------------|--------|------|---------|----------|
| EdgeTTS | 0 MB | 0 GB | 支持 | 取决于网络 | 多语言 | 不支持 |
| Kokoro v1.1 | ~376 MB | 0 GB | 支持 | 高 | 中英混合 | 不支持 |
| ZipVoice INT8 | ~186 MB | 0 GB | 支持 | 中等 | 中英混合 | 不支持 |
| LuxTTS | ~500 MB | <1 GB | 支持 | **极高** | 中英混合 | **支持** |
| IndexTTS ONNX | ~500 MB | 0 GB | 支持 | 中等 | 中英日西阿 | **支持** |
| MOSS-TTS-Nano | ~200 MB | 0 GB | 支持 | 高 | 近 20 种语言 | **支持** |
| Audio8 0.1B INT8 | ~150 MB | 0 GB | 支持 | 高 | 11 种语言 | **支持** |
| Audio8 0.6B INT4 | ~400 MB | 0 GB | 支持 | 中等 | 11 种语言 | **支持** |
| ChatTTS | ~2.4 GB | 2.5 GB+ | 支持 | 较快 | 中文、英文 | 不支持 |
| Bert-VITS2 | ~2 GB | 5 GB+ | 支持 | 中等 | 多语言 | 不支持 |
| GPT-SoVITS v2 | ~2.5 GB | 8 GB+ | 不建议 | 较慢 | 中日英 | 不支持 |
| Qwen TTS | 0 MB | 0 GB | 支持 | 网络 | 中文 | 不支持 |
| Doubao TTS | 0 MB | 0 GB | 支持 | 网络 | 中日英西 | 不支持 |
| Tencent TTS | 0 MB | 0 GB | 支持 | 网络 | 中英 | 不支持 |

> **注意：** 首次运行时会自动下载模型文件。国内用户建议设置 `HF_ENDPOINT=https://hf-mirror.com` 加速下载。
>
> **语速说明：** 所有引擎均接受 `speed` 参数，实际可用范围由引擎自身决定（多数为 `0.5 ~ 2.0`，Doubao 为 `0.8 ~ 2.0`），并通过 `/api/config/tts-types` 的 `speed_range` 字段下发。Audio8、MOSS-TTS-Nano、IndexTTS 底层无语速参数，由 ffmpeg 后处理变速，**`/v1/audio/speech`、`/api/oddtts/file` 与 `/api/oddtts/base64` 生效**（WebSocket、`/api/oddtts/stream` 与任务队列仍按 `1.0` 原速输出）。ChatTTS 与 Bert-VITS2 V2 忽略 `speed`。该后处理依赖 `PATH` 中的 `ffmpeg`，缺失时会记录 error 日志并按原速返回。背景、各引擎映射与已知限制详见 [docs/oddtts-speed-parameter.md](docs/oddtts-speed-parameter.md)。
>
> **LuxTTS 说明：** LuxTTS 源码在首次使用时会**自动克隆**（`git clone` + `pip install` 依赖）。如果系统已安装 `git`，无需手动操作。模型市场下载 LuxTTS 时会同时预缓存 `openai/whisper-tiny`（语音克隆时用于参考音频转录）。否则请参考 [test_luxtts.py](tests/test_luxtts.py) 手动安装。

## 快速开始

**环境要求：** Python >= 3.12

### 安装

```bash
pip install oddtts
```

### 启动服务

```bash
# 默认仅本地访问，端口 9001
oddtts

# 允许外部访问，自定义端口
oddtts --host 0.0.0.0 --port 8080
```

然后浏览器访问 `http://localhost:9001`。

## API 文档

### OpenAI 兼容接口

| 方法 | 接口 | 说明 |
|------|------|------|
| POST | `/v1/audio/speech` | OpenAI 兼容 TTS（返回 MP3） |
| GET | `/v1/audio/voices` | 获取所有可用音色（OpenAI 兼容格式） |
| GET | `/v1/audio/voice/list/{voice_name}` | 获取指定音色详情 |
| WS | `/v1/audio/speech/ws` | WebSocket 实时语音合成 |

### OddTTS 原生接口

| 方法 | 接口 | 说明 |
|------|------|------|
| POST | `/api/oddtts/file` | 生成语音并返回文件路径 |
| POST | `/api/oddtts/base64` | 生成语音并返回 Base64 |
| POST | `/api/oddtts/stream` | 生成语音并流式返回 |
| GET | `/oddtts/health` | 健康检查 |

### 音色克隆接口

| 方法 | 接口 | 说明 |
|------|------|------|
| POST | `/api/voice/clone` | 上传参考音频并注册音色 |
| GET | `/api/voice/clone/list` | 列出自定义音色 |
| PUT | `/api/voice/clone/<engine>/<voice_id>` | 更新克隆音色元数据 |
| DELETE | `/api/voice/clone/<engine>/<voice_id>` | 删除克隆音色 |
| GET | `/api/voice/clone/audio/<engine>/<voice_id>` | 试听参考音频 |

### 模型管理接口

| 方法 | 接口 | 说明 |
|------|------|------|
| GET | `/api/models/all` | 获取所有模型及下载状态 |
| GET | `/api/models/loaded` | 获取已加载模型列表 |
| POST | `/api/models/download` | 下载模型（异步） |
| GET | `/api/models/download/stream` | SSE 下载进度推送 |
| POST | `/api/models/unload` | 从内存卸载模型 |
| POST | `/api/models/delete` | 删除已下载模型文件 |

### 任务队列接口

| 方法 | 接口 | 说明 |
|------|------|------|
| POST | `/api/tts/task` | 创建长文本 TTS 任务 |
| GET | `/api/tts/task/<task_id>` | 查询任务状态 |
| GET | `/api/tts/task/<task_id>/events` | SSE 任务进度事件 |
| GET | `/api/tts/task/<task_id>/download` | 下载合并后的音频 |

### 配置管理接口

| 方法 | 接口 | 说明 |
|------|------|------|
| GET | `/api/config/tts-types` | 获取所有 TTS 引擎类型 |
| GET | `/api/config/current` | 获取当前完整配置 |
| POST | `/api/config/save` | 保存配置变更 |

### 示例：使用 OpenAI 库

```python
from openai import OpenAI

client = OpenAI(api_key="dummy", base_url="http://localhost:9001/v1")

response = client.audio.speech.create(
    model="oddtts-1",
    input="你好，这是测试。",
    voice="zm_011",
    response_format="mp3"
)
response.write_to_file("output.mp3")
```

### 示例：使用 cURL

```bash
curl -X POST http://localhost:9001/api/oddtts/file \
  -H "Content-Type: application/json" \
  -d '{"text": "你好世界", "voice": "zm_011", "speed": 1.0, "volume": 0, "pitch": 0}'
```

### 示例：音色克隆

```bash
# 上传参考音频并注册克隆音色
curl -X POST http://localhost:9001/api/voice/clone \
  -F "audio=@reference.wav" \
  -F "voice_id=xiaoming" \
  -F "display_name=小明" \
  -F "engine=moss_nano" \
  -F "prompt_text=参考音频对应的文本内容"

# 通过 OpenAI 兼容接口使用克隆音色
curl -X POST http://localhost:9001/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"input": "你好，这是克隆音色测试", "voice": "xiaoming"}' \
  --output cloned.mp3
```

## Web 界面

服务启动后，浏览器访问 `http://localhost:9001/` 即可使用 Web 界面：

- 文本输入区域
- 语音选择（克隆音色带  标记）
- 语速 / 音量 / 音调调节
- 语音生成、播放和下载
- **音色克隆面板** — 上传参考音频、管理克隆音色、试听和删除

## 项目结构

```
oddtts/
├── oddtts/
│   ├── app.py                 # 入口文件
│   ├── oddtts_config.py       # 服务配置
│   ├── oddtts_params.py       # TTS 枚举与音频工具
│   ├── task_manager.py        # 长文本 TTS 任务队列
│   ├── models/
│   │   ├── base_tts_driver.py # 策略调度器
│   │   ├── tts_edge.py        # EdgeTTS 引擎
│   │   ├── tts_kokoro_v11.py  # Kokoro v1.1 引擎
│   │   ├── tts_zipvoice.py    # ZipVoice 引擎
│   │   ├── tts_luxtts.py      # LuxTTS 引擎
│   │   ├── tts_indextts.py    # IndexTTS 引擎
│   │   ├── tts_moss_nano.py   # MOSS-TTS-Nano 引擎
│   │   ├── tts_audio8_*.py    # Audio8 引擎
│   │   └── ...                # 其他引擎
│   ├── router/
│   │   └── api.py             # REST API 端点
│   ├── static/                # Web UI 资源
│   └── templates/             # HTML 模板
├── models/                    # 下载的模型文件
├── voices/                    # 克隆音色存储
├── tests/                     # 测试脚本
└── docs/                      # 文档资料
```

## 配置说明

`oddtts_config.py` 中的主要配置项（首次运行后会生成 `~/.config/oddtts/config.json`）：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `tts_type` | `ODDTTS_KOKORO_V1_1` | 默认 TTS 引擎 |
| `preload_model` | `True` | 启动时预加载模型 |
| `enable_gpu` | `False` | 启用 GPU 加速 |
| `disable_stream` | `False` | 禁用流式模式 |
| `concurrent_thread` | `8` | 并发合成线程数 |
| `model_base_dir` | `"models"` | 模型存放目录 |
| `voices_base_dir` | `"voices"` | 克隆音色存放目录 |
| `gptsovits_api_url` | `"http://127.0.0.1:9880"` | GPT-SoVITS 推理服务地址 |

## 常见问题

**Q: 服务启动失败？**
- 检查端口是否被占用
- 确认所有依赖包已正确安装
- 查看 `logs/oddtts.log` 获取详细错误信息

**Q: 语音合成失败？**
- 检查 TTS 引擎配置是否正确
- 确认选择的语音存在于当前 TTS 引擎中
- 对于需要联网的引擎，确认网络连接正常（如 EdgeTTS）

**Q: 如何切换 TTS 引擎？**
- 修改 `~/.config/oddtts/config.json` 中的 `tts_type` 配置项，或通过 Web 界面切换
- 重启服务使配置生效

**Q: 没有 GPU 可以使用吗？**
- 可以！EdgeTTS、Kokoro、ZipVoice、LuxTTS、IndexTTS、MOSS-TTS-Nano、Audio8、Qwen TTS、Doubao TTS、Tencent TTS 均支持纯 CPU 运行。

## 免责声明

> OddTTS 严禁用户将其用于未经授权的语音克隆、语音仿冒、欺诈、诈骗或任何其他非法或不道德的活动。所有用户均应确保全面遵守适用的地方法律、法规和道德标准。开发者对 OddTTS 的任何滥用不承担责任，并倡导负责任的 AI 开发和使用，鼓励社区在 AI 研究和应用中坚持安全与伦理原则。

## 📬 联系我们

| 渠道 | 账号 |
|------|------|
| 微信公众号 | 奥德元 |
| 微信 | oddmeta |
| Github | [oddmeta](https://github.com/oddmeta) |
| 微博 | [oddmeta](https://weibo.com/oddmeta) |
| Twitter / X | [oddmet](https://x.com/oddmet) |

## 许可证

MIT 许可证 — 详见 [LICENSE](LICENSE) 文件。商用、个人用，均可自由使用。

欢迎提交问题和改进建议！联系邮箱：<hi@oddmeta.com>
