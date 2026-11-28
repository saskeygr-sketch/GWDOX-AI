"""Local configuration with private permissions; endpoints are user-provided."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gwdox"
CONFIG_PATH = APP_DIR / "config.json"
DB_PATH = APP_DIR / "memory.sqlite3"


def defaults() -> dict[str, Any]:
    return {
        "project_root": str(Path.cwd()), "memory_enabled": True,
        "history_limit": 30, "api_rotation": True,
        "apis": [
            {"name": "API 1", "url": "", "model": "", "key": "", "timeout": 30,
             "priority": 1, "payload_template": {}, "response_path": "",
             "cooldown_until": 0, "status": "non configurée"},
            {"name": "API 2", "url": "", "model": "", "key": "", "timeout": 30,
             "priority": 2, "payload_template": {}, "response_path": "",
             "cooldown_until": 0, "status": "non configurée"},
        ],
    }


def load_config() -> dict[str, Any]:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        save_config(defaults())
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        base = defaults()
        base.update(data)
        if not isinstance(base.get("apis"), list) or len(base["apis"]) != 2:
            raise ValueError("La configuration doit contenir exactement deux profils API.")
        return base
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"Configuration locale illisible: {exc}") from exc


def save_config(config: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        temp.chmod(0o600)
    except OSError:
        pass
    temp.replace(CONFIG_PATH)
    try:
        CONFIG_PATH.chmod(0o600)
    except OSError:
        pass

# gwdox ai
