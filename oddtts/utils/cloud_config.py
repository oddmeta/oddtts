"""Cloud TTS engine config manager.

Manages per-engine cloud credentials in ~/.config/oddtts/cloud_configs.json.
Each engine has its own config dict: {base_url, api_key, model, ...}.
"""

import json
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "oddtts"
CLOUD_CONFIG_FILE = CONFIG_DIR / "cloud_configs.json"


def get_cloud_config(engine_name: str) -> dict:
    """Load config for a specific cloud engine.

    Returns an empty dict if the engine is not configured.
    """
    if not CLOUD_CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
        return data.get(engine_name, {})
    except Exception:
        return {}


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
    """Return all cloud engine configs."""
    if not CLOUD_CONFIG_FILE.exists():
        return {}
    try:
        return json.loads(CLOUD_CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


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
