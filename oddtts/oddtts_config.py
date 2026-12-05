import os
import sys

from oddtts.oddtts_params import ODDTTS_TYPE
from oddtts.utils.config_loader import load_config


def _get_version() -> str:
    try:
        from importlib.metadata import version
        return version("oddtts")
    except Exception:
        try:
            import tomllib
            pyproject = os.path.join(os.path.dirname(__file__), "..", "pyproject.toml")
            with open(pyproject, "rb") as f:
                return tomllib.load(f)["project"]["version"]
        except Exception:
            return "unknown"


APP_VERSION = _get_version()

## Flask server binding IP & port
HOST = "0.0.0.0"
PORT = 9001

## working mode - Debug mode: True/False， Release mode: False/True
Debug = False


def _get_default_user_dir(subdir: str) -> str:
    """返回跨平台的用户数据目录路径。

    Windows: %LOCALAPPDATA%/oddtts/<subdir>
    Linux/macOS: ~/.local/share/oddtts/<subdir>
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "oddtts", subdir)


## Default values — used to generate ~/.config/oddtts/config.json on first run
oddtts_cfg_defaults = {
    ## load model and allocate memory on startup
    "preload_model": True,
    ## enable gpu
    "enable_gpu": False,
    ## disable stream mode TTS
    "disable_stream": False,
    ## concurrent threads for TTS
    "concurrent_thread": 8,
    ## TaskManager max concurrent tasks
    "task_max_workers": 2,
    ## tts type
    "tts_type": ODDTTS_TYPE.ODDTTS_KOKORO_V1_1,

    ## 模型根目录（所有引擎模型存放于此目录下，按 engine.model_key 子目录组织）
    "model_base_dir": _get_default_user_dir("models"),
    ## 克隆音色根目录（参考音频和元数据存放于此目录下，按 engine/voice_id 子目录组织）
    "voices_base_dir": _get_default_user_dir("voices"),
    ## GPT-SoVITS 推理服务 API 地址（需用户本地启动服务，如: python api.py / api_v2.py）
    "gptsovits_api_url": "http://127.0.0.1:9880",
    ## HTTPS configuration
    "enable_https": False,
    "ssl_cert_path": "scripts/cert.pem",
    "ssl_key_path": "scripts/key.pem",
    ## 模型启用状态 { "ODDTTS_EDGETTS": true, "ODDTTS_KOKORO_V1_1": false, ... }
    "enabled_models": {},
}

## Load from ~/.config/oddtts/config.json, merge with defaults
oddtts_cfg = load_config(oddtts_cfg_defaults)

## Resolve concurrent_thread: 0 → 4
if oddtts_cfg.get("concurrent_thread", 0) <= 0:
    oddtts_cfg["concurrent_thread"] = 4

## db config
db_cfg = {
    "db_engine": "sqlite",
    "db_name": "oddtts.db",
    "db_user": "",
    "db_password": "",
    "db_host": "",
    "db_port": "",
}

## redis config
redis_cfg = {
    "redis_enabled": False,
    "redis_host": "127.0.0.1",
    "redis_port": 7379,
    "redis_password": "",
}

## log config
log_file = "oddtts.log"
log_path = "logs/"
log_level = 10 # 10-debug 20-info 30-warn 40-error 50-crit
