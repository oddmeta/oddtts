<div align="center">

<h1>OddTTS</h1>
<p><strong>Multi-Engine TTS Speech Synthesis API Server</strong> — Compatible with OpenAI TTS API</p>

<p>
  <a href="https://github.com/oddmeta/oddtts" target="_blank">⭐ GitHub</a> ·
  <a href="https://www.oddmeta.net" target="_blank">🏠 Official Site</a> ·
  <a href="https://tts.oddmeta.net" target="_blank">🌐 Live Demo</a> ·
  <a href="https://oddmeta.net/docs/oddtts" target="_blank">📖 Documentation</a>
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

> **v3.0 Breaking Change** — the legacy `rate` parameter has been removed. Every endpoint and engine now uses the OpenAI-style `speed` parameter (`0.25 ~ 4.0`, `1.0` = normal speed, out-of-range values are rejected with HTTP 400).
>
> **v2.3 Highlight: Real-Time Dialogue + Audiobook Synthesis** — WebSocket streaming for instant response. Long-text task queue for book-grade batch generation. Model marketplace, voice cloning, and OpenAI-compatible API upgrades included.

OddTTS is a powerful multi-engine text-to-speech synthesis service that provides a unified API interface and a user-friendly Web UI. With a single set of APIs, it supports multiple mainstream TTS engines, including **EdgeTTS**, **Kokoro-82M-v1.1-zh**, **ZipVoice**, **LuxTTS**, **IndexTTS**, **ChatTTS**, **Bert-VITS2**, **GPT-SoVITS v2**, **MOSS-TTS-Nano**, **Audio8**, and more. It also provides an **OpenAI-compatible TTS API**.

## Table of Contents

- [What's New in v2.3](#whats-new-in-v23)
- [Features](#features)
- [Supported Engines](#supported-engines)
- [Quick Start](#quick-start)
- [API Documentation](#api-documentation)
- [Web Interface](#web-interface)
- [Project Structure](#project-structure)
- [Configuration](#configuration)
- [FAQ](#faq)
- [License](#license)

## What's New in v2.3

- **Model Marketplace** — Download, unload, and manage TTS engines via the `/settings` page. Models are fetched from HuggingFace or ModelScope automatically; undownloaded models are marked with an orange badge.
- **WebSocket Real-Time Synthesis** — New `/v1/audio/speech/ws` endpoint for low-latency streaming with automatic long-text chunking and heartbeat keep-alive.
- **Long-Text Task Queue** — Async TTS task queue with SSE progress streaming. Submit a book-length text and download the merged audio when ready.
- **OpenAI-Compatible API Upgrades** — Request-level `model` routing to switch engines on the fly, plus working `volume` and `pitch` parameters.

📄 [Read the full v2.3 changelog (Chinese)](docs/20261129/20261129-OddTTS-v2.3-更新速递.md)

## Features

- **Multi-Engine Support** — Integrates EdgeTTS, Kokoro, ZipVoice, LuxTTS, IndexTTS, ChatTTS, Bert-VITS2, GPT-SoVITS, MOSS-TTS-Nano, Audio8, Qwen TTS, Doubao TTS, Tencent TTS, and more.
- **Unified Speed Control** — A single `speed` parameter (`0.25 ~ 4.0`) works across every API and engine, with per-engine clamping and capability discovery via `speed_range`. Engines without native speed support (Audio8, MOSS-TTS-Nano, IndexTTS) get ffmpeg-based pitch-preserving time-stretching via `/v1/audio/speech`, `/api/oddtts/file`, and `/api/oddtts/base64`.
- **Voice Cloning** — Upload a reference audio to clone any voice, usable via API and Web UI (v2.0+). Supports LuxTTS, IndexTTS, MOSS-TTS-Nano, Audio8 0.1B, and Audio8 0.6B.
- **OpenAI-Compatible API** — Drop-in replacement for OpenAI's `/v1/audio/speech` endpoint, with request-level model routing and cloned voice support.
- **WebSocket Real-Time Synthesis** — Low-latency streaming via `/v1/audio/speech/ws` with automatic long-text chunking.
- **Long-Text Task Queue** — Async TTS task queue with SSE progress streaming for audiobook-grade generation.
- **Model Management** — Download, unload, and monitor model status via REST API.
- **Multiple Output Modes** — File path, Base64 encoding, streaming response, and WebSocket binary frames.
- **Web UI** — Visual operation interface with a voice cloning management panel.
- **Highly Configurable** — GPU acceleration, concurrent thread adjustment, model preloading, custom model directories.
- **Cross-Platform** — Windows, Linux, macOS.
- **Pure CPU Ready** — Several engines run entirely on CPU with no GPU required.

## Supported Engines

| Engine | Model Size | VRAM (Original) | Pure CPU | Speed | Languages | Voice Clone |
|--------|-----------|-----------------|----------|-------|-----------|-------------|
| EdgeTTS | 0 MB | 0 GB | Yes | Network | Multi | No |
| Kokoro v1.1 | ~376 MB | 0 GB | Yes | High | Chinese, English | No |
| ZipVoice INT8 | ~186 MB | 0 GB | Yes | Medium | Chinese + English | No |
| LuxTTS | ~500 MB | <1 GB | Yes | **Very High** | Chinese + English | **Yes** |
| IndexTTS ONNX | ~500 MB | 0 GB | Yes | Medium | Chinese, English, Japanese, Spanish, Arabic | **Yes** |
| MOSS-TTS-Nano | ~200 MB | 0 GB | Yes | High | ~20 languages | **Yes** |
| Audio8 0.1B INT8 | ~150 MB | 0 GB | Yes | High | 11 languages | **Yes** |
| Audio8 0.6B INT4 | ~400 MB | 0 GB | Yes | Medium | 11 languages | **Yes** |
| ChatTTS | ~2.4 GB | 2.5 GB+ | Yes | Fast | Chinese, English | No |
| Bert-VITS2 | ~2 GB | 5 GB+ | Yes | Medium | Multi | No |
| GPT-SoVITS v2 | ~2.5 GB | 8 GB+ | No | Slow | Chinese, English, Japanese | No |
| Qwen TTS | 0 MB | 0 GB | Yes | Network | Chinese | No |
| Doubao TTS | 0 MB | 0 GB | Yes | Network | Chinese, English, Japanese, Spanish | No |
| Tencent TTS | 0 MB | 0 GB | Yes | Network | Chinese, English | No |

> **Note:** Model files are downloaded automatically on the first run. For users in China, set `HF_ENDPOINT=https://hf-mirror.com` to accelerate downloads.
>
> **Speed Note:** Every engine accepts `speed`; the effective range comes from the engine itself (`0.5 ~ 2.0` for most, `0.8 ~ 2.0` for Doubao) and is exposed as `speed_range` by `/api/config/tts-types`. Audio8, MOSS-TTS-Nano, and IndexTTS have no native speed parameter and fall back to ffmpeg post-processing, which applies to `/v1/audio/speech`, `/api/oddtts/file`, and `/api/oddtts/base64` (WebSocket, `/api/oddtts/stream`, and the task queue run at `1.0x`). ChatTTS and Bert-VITS2 V2 ignore `speed`. This post-processing requires `ffmpeg` on `PATH`; if it is unavailable, the audio is returned at `1.0x` and an error is logged. Background, per-engine mapping and known limitations: [docs/oddtts-speed-parameter.md](docs/oddtts-speed-parameter.md).
>
> **LuxTTS Note:** LuxTTS source code is **auto-cloned** on first use (`git clone` + `pip install` dependencies). No manual setup is required if `git` is available. The model marketplace download will also pre-cache `openai/whisper-tiny` (used for reference audio transcription in voice cloning). Otherwise, see [test_luxtts.py](tests/test_luxtts.py) for manual instructions.

## Quick Start

**Requirements:** Python >= 3.12

### Installation

```bash
pip install oddtts
```

### Start the Server

```bash
# Default: localhost only, port 9001
oddtts

# Allow external access with custom port
oddtts --host 0.0.0.0 --port 8080
```

Then open `http://localhost:9001` in your browser.

## API Documentation

### OpenAI-Compatible Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/v1/audio/speech` | OpenAI-compatible TTS (returns MP3) |
| GET | `/v1/audio/voices` | List all available voices (OpenAI-compatible) |
| GET | `/v1/audio/voice/list/{voice_name}` | Get voice details |
| WS | `/v1/audio/speech/ws` | WebSocket real-time synthesis |

### OddTTS Native Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/oddtts/file` | Generate TTS and return file path |
| POST | `/api/oddtts/base64` | Generate TTS and return Base64 |
| POST | `/api/oddtts/stream` | Generate TTS with streaming response |
| GET | `/oddtts/health` | Health check |

### Voice Cloning Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/voice/clone` | Upload reference audio and register voice |
| GET | `/api/voice/clone/list` | List cloned voices |
| PUT | `/api/voice/clone/<engine>/<voice_id>` | Update cloned voice metadata |
| DELETE | `/api/voice/clone/<engine>/<voice_id>` | Delete a cloned voice |
| GET | `/api/voice/clone/audio/<engine>/<voice_id>` | Preview reference audio |

### Model Management Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/models/all` | List all models and download status |
| GET | `/api/models/loaded` | List currently loaded models |
| POST | `/api/models/download` | Download a model (async) |
| GET | `/api/models/download/stream` | SSE progress for model download |
| POST | `/api/models/unload` | Unload a model from memory |
| POST | `/api/models/delete` | Delete downloaded model files |

### Task Queue Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/tts/task` | Create a long-text TTS task |
| GET | `/api/tts/task/<task_id>` | Query task status |
| GET | `/api/tts/task/<task_id>/events` | SSE task progress events |
| GET | `/api/tts/task/<task_id>/download` | Download merged audio |

### Configuration Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/config/tts-types` | List all TTS engine types |
| GET | `/api/config/current` | Get current full configuration |
| POST | `/api/config/save` | Save configuration changes |

### Example: OpenAI Library

```python
from openai import OpenAI

client = OpenAI(api_key="dummy", base_url="http://localhost:9001/v1")

response = client.audio.speech.create(
    model="oddtts-1",
    input="Hello, this is a test.",
    voice="zm_011",
    response_format="mp3"
)
response.write_to_file("output.mp3")
```

### Example: cURL

```bash
curl -X POST http://localhost:9001/api/oddtts/file \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello world", "voice": "zm_011", "speed": 1.0, "volume": 0, "pitch": 0}'
```

### Example: Voice Cloning

```bash
# Upload reference audio
curl -X POST http://localhost:9001/api/voice/clone \
  -F "audio=@reference.wav" \
  -F "voice_id=xiaoming" \
  -F "display_name=Xiaoming" \
  -F "engine=moss_nano" \
  -F "prompt_text=Reference audio text content"

# Use cloned voice via OpenAI-compatible API
curl -X POST http://localhost:9001/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"input": "Hello from cloned voice", "voice": "xiaoming"}' \
  --output cloned.mp3
```

## Web Interface

After starting the server, visit `http://localhost:9001/` to access the Web UI:

- Text input area
- Voice selection (including cloned voices marked with )
- Speed / Volume / Pitch adjustment
- Audio generation, playback, and download
- **Voice Cloning Panel** — Upload, manage, preview, and delete cloned voices

## Project Structure

```
oddtts/
├── oddtts/
│   ├── app.py                 # Entry point
│   ├── oddtts_config.py       # Server configuration
│   ├── oddtts_params.py       # TTS enums & audio utils
│   ├── task_manager.py        # Long-text TTS task queue
│   ├── models/
│   │   ├── base_tts_driver.py # Strategy dispatcher
│   │   ├── tts_edge.py        # EdgeTTS engine
│   │   ├── tts_kokoro_v11.py  # Kokoro v1.1 engine
│   │   ├── tts_zipvoice.py    # ZipVoice engine
│   │   ├── tts_luxtts.py      # LuxTTS engine
│   │   ├── tts_indextts.py    # IndexTTS engine
│   │   ├── tts_moss_nano.py   # MOSS-TTS-Nano engine
│   │   ├── tts_audio8_*.py    # Audio8 engines
│   │   └── ...                # Other engines
│   ├── router/
│   │   └── api.py             # REST API endpoints
│   ├── static/                # Web UI assets
│   └── templates/             # HTML templates
├── models/                    # Downloaded model files
├── voices/                    # Cloned voice storage
├── tests/                     # Test scripts
└── docs/                      # Documentation
```

## Configuration

Key configuration options in `oddtts_config.py` (or `~/.config/oddtts/config.json` after first run):

| Option | Default | Description |
|--------|---------|-------------|
| `tts_type` | `ODDTTS_KOKORO_V1_1` | Default TTS engine |
| `preload_model` | `True` | Preload model on startup |
| `enable_gpu` | `False` | Enable GPU acceleration |
| `disable_stream` | `False` | Disable streaming mode |
| `concurrent_thread` | `8` | Concurrent synthesis threads |
| `model_base_dir` | `"models"` | Model storage directory |
| `voices_base_dir` | `"voices"` | Cloned voice storage directory |
| `gptsovits_api_url` | `"http://127.0.0.1:9880"` | GPT-SoVITS inference API URL |

## FAQ

**Q: Service startup failure?**
- Check if the port is occupied.
- Confirm all dependencies are installed.
- Check `logs/oddtts.log` for detailed errors.

**Q: Speech synthesis failure?**
- Verify TTS engine configuration.
- Confirm the selected voice exists for the current engine.
- For online engines (e.g., EdgeTTS), check network connectivity.

**Q: How to switch TTS engines?**
- Modify `tts_type` in `~/.config/oddtts/config.json` or use the Web UI.
- Restart the service for changes to take effect.

**Q: Can I run without a GPU?**
- Yes! EdgeTTS, Kokoro, ZipVoice, LuxTTS, IndexTTS, MOSS-TTS-Nano, Audio8, Qwen TTS, Doubao TTS, and Tencent TTS all run purely on CPU.

## Disclaimer

> OddTTS users are strictly prohibited from using it for unauthorized voice cloning, voice impersonation, fraud, scams, or any other illegal or unethical activities. All users shall ensure full compliance with applicable local laws, regulations, and ethical standards. The developers assume no liability for any misuse of OddTTS and advocate for responsible AI development and use, encouraging the community to uphold safety and ethical principles in AI research and applications.

## Contact Us

| Channel | Handle |
|---------|--------|
| WeChat Official Account | 奥德元 |
| WeChat | oddmeta |
| Github | [oddmeta](https://github.com/oddmeta) |
| Weibo | [oddmeta](https://weibo.com/oddmeta) |
| Twitter / X | [oddmet](https://x.com/oddmet) |

## License

MIT License — see [LICENSE](LICENSE) for details. Free for commercial and personal use.

Questions and suggestions welcome! Contact: <hi@oddmeta.com>
