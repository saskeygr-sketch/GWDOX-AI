"""GWDOX AI V2 configuration, legacy migration and private local persistence."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gwdox"
CONFIG_PATH = APP_DIR / "config.json"
DB_PATH = APP_DIR / "memory.sqlite3"
SLOT_COUNT = 4


def _slot(number: int) -> dict[str, Any]:
    return {
        "name": f"API SLOT {number}", "provider_label": "", "url": "", "key": "",
        "model": "", "timeout": 30, "priority": number, "payload_template": {},
        "optional_parameters": {}, "response_path": "", "enabled": False,
        "primary": number == 1, "cooldown_until": 0, "status": "EMPTY",
    }


def defaults() -> dict[str, Any]:
    return {"project_root": str(Path.cwd()), "memory_enabled": True,
            "history_limit": 30, "api_rotation": True, "theme": "blue-night",
            "animations": True, "apis": [_slot(n) for n in range(1, SLOT_COUNT + 1)]}


def migrate_config(old: dict[str, Any]) -> dict[str, Any]:
    """Expand legacy 2-slot configuration without touching SQLite or losing API values."""
    result = defaults()
    result.update({k: v for k, v in old.items() if k != "apis"})
    source = old.get("apis", [])
    if not isinstance(source, list):
        source = []
    migrated = []
    for i in range(SLOT_COUNT):
        slot = _slot(i + 1)
        if i < len(source) and isinstance(source[i], dict):
            previous = source[i]
            slot.update(previous)
            slot["name"] = f"API SLOT {i + 1}"
            slot["provider_label"] = previous.get("provider_label", previous.get("provider", ""))
            slot["optional_parameters"] = previous.get("optional_parameters", {})
            configured = bool(slot.get("url") and slot.get("payload_template"))
            slot["enabled"] = bool(previous.get("enabled", configured))
            slot["primary"] = bool(previous.get("primary", i == 0))
            if not slot.get("status") or slot.get("status") == "non configurée":
                slot["status"] = "CONFIGURED" if configured else "EMPTY"
        migrated.append(slot)
    primary_indices = [i for i, item in enumerate(migrated) if item.get("primary")]
    chosen = primary_indices[0] if primary_indices else 0
    for i, item in enumerate(migrated):
        item["primary"] = i == chosen
        item.setdefault("priority", i + 1)
    result["apis"] = migrated
    return result


def save_config(config: dict[str, Any]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    temporary.replace(CONFIG_PATH)
    try:
        CONFIG_PATH.chmod(0o600)
    except OSError:
        pass


def load_config() -> dict[str, Any]:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        config = defaults()
        save_config(config)
        return config
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("La configuration doit être un objet JSON.")
        config = migrate_config(raw)
        if config != raw:
            save_config(config)
        return config
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"Configuration locale illisible: {exc}") from exc

# gwdox ai
