"""Local configuration with private permissions; supports migration to four API slots."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gwdox"
CONFIG_PATH = APP_DIR / "config.json"
DB_PATH = APP_DIR / "memory.sqlite3"
SLOT_COUNT = 4


def _slot(index: int) -> dict[str, Any]:
    return {
        "name": f"API SLOT {index}", "provider_label": "", "url": "", "model": "",
        "key": "", "timeout": 30, "priority": index, "payload_template": {},
        "optional_parameters": {}, "response_path": "", "enabled": False,
        "primary": index == 1, "cooldown_until": 0, "status": "EMPTY",
    }


def defaults() -> dict[str, Any]:
    return {
        "project_root": str(Path.cwd()), "memory_enabled": True,
        "history_limit": 30, "api_rotation": True,
        "apis": [_slot(index) for index in range(1, SLOT_COUNT + 1)],
    }


def migrate_config(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize legacy two-slot configs in place while preserving existing fields/secrets."""
    result = defaults()
    result.update({key: value for key, value in data.items() if key != "apis"})
    old_slots = data.get("apis", [])
    if not isinstance(old_slots, list):
        old_slots = []
    migrated = []
    for index in range(SLOT_COUNT):
        slot = _slot(index + 1)
        if index < len(old_slots) and isinstance(old_slots[index], dict):
            previous = old_slots[index]
            slot.update(previous)
            # Keep configured legacy API slots usable, but leave truly empty slots off.
            configured = bool(previous.get("url") and previous.get("payload_template"))
            slot.setdefault("enabled", configured)
            slot["enabled"] = bool(previous.get("enabled", configured))
            slot["primary"] = bool(previous.get("primary", index == 0))
            slot["provider_label"] = previous.get("provider_label", previous.get("provider", ""))
            slot["optional_parameters"] = previous.get("optional_parameters", {})
            slot["name"] = f"API SLOT {index + 1}"
            if not previous.get("status") or previous.get("status") == "non configurée":
                slot["status"] = "CONFIGURED" if configured else "EMPTY"
        slot.setdefault("priority", index + 1)
        slot.setdefault("enabled", False)
        slot.setdefault("primary", index == 0)
        migrated.append(slot)
    # Exactly one primary slot when possible.
    primaries = [i for i, slot in enumerate(migrated) if slot.get("primary")]
    if not primaries:
        migrated[0]["primary"] = True
    elif len(primaries) > 1:
        for i, slot in enumerate(migrated):
            slot["primary"] = i == primaries[0]
    result["apis"] = migrated
    return result


def load_config() -> dict[str, Any]:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        config = defaults()
        save_config(config)
        return config
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("La configuration doit être un objet JSON.")
        migrated = migrate_config(data)
        if migrated != data:
            save_config(migrated)
        return migrated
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
