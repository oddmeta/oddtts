"""Cloud TTS engine config manager.

Manages per-engine cloud credentials in ~/.config/oddtts/cloud_configs.json.
Each engine has its own config dict: {base_url, api_key, model, ...}.

Environment variable overrides:
  - ODDTTS_<ENGINE>_<KEY>  (canonical)
  - Legacy names like API_KEY_ALIYUN_QWEN3TTS, DOUBAO_API_KEY, etc.
"""

import json
import os
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "oddtts"
CLOUD_CONFIG_FILE = CONFIG_DIR / "cloud_configs.json"

# 环境变量 -> (engine_name, config_key) 映射
# 优先级：文件配置 < 环境变量（环境变量覆盖文件）
ENV_VAR_MAP: dict[str, tuple[str, str]] = {
    # Qwen TTS
    "ODDTTS_QWEN_TTS_API_KEY": ("qwen_tts", "api_key"),
    "API_KEY_ALIYUN_QWEN3TTS": ("qwen_tts", "api_key"),
    "ODDTTS_QWEN_TTS_BASE_URL": ("qwen_tts", "base_url"),
    "ODDTTS_QWEN_TTS_MODEL": ("qwen_tts", "model"),
    "ODDTTS_QWEN_TTS_VOICE": ("qwen_tts", "voice"),
    # Doubao
    "ODDTTS_DOUBAO_API_KEY": ("doubao", "api_key"),
    "DOUBAO_API_KEY": ("doubao", "api_key"),
    "ODDTTS_DOUBAO_MODEL": ("doubao", "model"),
    "ODDTTS_DOUBAO_VOICE": ("doubao", "voice"),
    # Tencent (云端配置字段映射: base_url->appid, api_key->secret_id, model->secret_key)
    "ODDTTS_TENCENT_APPID": ("tencent", "base_url"),
    "TENCENT_APPID": ("tencent", "base_url"),
    "ODDTTS_TENCENT_SECRET_ID": ("tencent", "api_key"),
    "TENCENT_SECRET_ID": ("tencent", "api_key"),
    "ODDTTS_TENCENT_SECRET_KEY": ("tencent", "model"),
    "TENCENT_SECRET_KEY": ("tencent", "model"),
}


def _apply_env_overrides(engine_name: str, cfg: dict) -> dict:
    """用环境变量覆盖指定引擎的配置项。

    遍历 ENV_VAR_MAP，对于属于当前引擎且对应环境变量有值的条目，
    写入（或覆盖）cfg 中对应的 key。
    """
    for env_name, (target_engine, config_key) in ENV_VAR_MAP.items():
        if target_engine != engine_name:
            continue
        env_val = os.environ.get(env_name)
        if env_val is not None and env_val != "":
            cfg[config_key] = env_val
    return cfg


def get_cloud_config(engine_name: str) -> dict:
    """Load config for a specific cloud engine.

    读取顺序：
      1. ~/.config/oddtts/cloud_configs.json 中的持久化配置
      2. 环境变量覆盖（ODDTTS_* 或遗留命名）

    Returns an empty dict if the engine is not configured.
    """
    cfg: dict = {}
    if CLOUD_CONFIG_FILE.exists():
        try:
            data = json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
            cfg = data.get(engine_name, {})
        except Exception:
            cfg = {}

    # 环境变量优先级高于文件配置
    cfg = _apply_env_overrides(engine_name, cfg.copy())
    return cfg


def save_cloud_config(engine_name: str, cfg: dict) -> None:
    """Save or update config for a specific cloud engine."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {}
    if CLOUD_CONFIG_FILE.exists():
        try:
            data = json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[engine_name] = cfg
    CLOUD_CONFIG_FILE.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def list_cloud_configs() -> dict[str, dict]:
    """Return all cloud engine configs (with env overrides applied)."""
    if not CLOUD_CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}

    # 对所有引擎应用环境变量覆盖
    result = {}
    for engine_name, cfg in data.items():
        result[engine_name] = _apply_env_overrides(engine_name, cfg.copy())
    return result


def delete_cloud_config(engine_name: str) -> bool:
    """Delete config for a specific cloud engine."""
    if not CLOUD_CONFIG_FILE.exists():
        return False
    try:
        data = json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
        if engine_name in data:
            del data[engine_name]
            CLOUD_CONFIG_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            return True
    except Exception:
        pass
    return False
