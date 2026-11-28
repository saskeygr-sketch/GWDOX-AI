"""Configurable HTTP transport and conservative API rotation."""
from __future__ import annotations

import time
from typing import Any

import httpx

from .config import save_config
from .store import Store


class APIError(RuntimeError):
    pass


class ConfigurationError(APIError):
    pass


def _expand(value: Any, model: str, messages: list[dict[str, str]], user: str) -> Any:
    if isinstance(value, dict):
        return {key: _expand(item, model, messages, user) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item, model, messages, user) for item in value]
    if value == "{{messages}}":
        return messages
    if value == "{{model}}":
        return model
    if value == "{{user}}":
        return user
    if isinstance(value, str):
        return value.replace("{{model}}", model).replace("{{user}}", user)
    return value


def _at_path(data: Any, path: str) -> Any:
    current = data
    if not path:
        return current
    for part in path.split("."):
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def _quota(status: int, text: str) -> bool:
    indicators = ("quota", "rate limit", "rate_limit", "tokens exhausted", "credits exhausted",
                  "usage limit", "capacity exceeded", "insufficient credits")
    return status == 429 or any(term in text.lower() for term in indicators)


class APIClient:
    def __init__(self, config: dict[str, Any], store: Store):
        self.config, self.store = config, store

    def ask(self, user: str, mode_instruction: str = "") -> str:
        apis = sorted(self.config["apis"], key=lambda item: int(item.get("priority", 99)))
        errors: list[str] = []
        history = self.store.messages(int(self.config.get("history_limit", 30)))
        memories = self.store.relevant_memories(user) if self.config.get("memory_enabled", True) else []
        prefix = []
        if mode_instruction:
            prefix.append(mode_instruction)
        if memories:
            prefix.append("Informations mémorisées explicitement par l'utilisateur:\n" + "\n".join(memories))
        if prefix:
            history.insert(0, {"role": "system", "content": "\n\n".join(prefix)})

        for api in apis:
            if not api.get("url") or not api.get("payload_template"):
                errors.append(f"{api['name']}: configuration incomplète")
                continue
            if float(api.get("cooldown_until", 0)) > time.time():
                errors.append(f"{api['name']}: temporairement en pause après une limite")
                continue
            payload = _expand(api["payload_template"], api.get("model", ""), history, user)
            headers = {"Content-Type": "application/json"}
            if api.get("key"):
                headers["Authorization"] = f"Bearer {api['key']}"
            try:
                response = httpx.post(api["url"], json=payload, headers=headers,
                                      timeout=float(api.get("timeout", 30)))
            except httpx.TimeoutException:
                api["status"] = "délai dépassé"
                errors.append(f"{api['name']}: délai dépassé")
                save_config(self.config)
                continue
            except httpx.ConnectError:
                api["status"] = "connexion indisponible"
                errors.append(f"{api['name']}: connexion indisponible")
                save_config(self.config)
                continue
            except httpx.HTTPError as exc:
                api["status"] = "erreur réseau"
                errors.append(f"{api['name']}: erreur réseau ({type(exc).__name__})")
                save_config(self.config)
                continue

            body = response.text[:3000]
            if _quota(response.status_code, body):
                api["status"] = "limite atteinte"
                api["cooldown_until"] = time.time() + 900
                save_config(self.config)
                errors.append(f"{api['name']}: quota ou limite atteint")
                continue
            if response.status_code in (400, 401, 403, 404):
                api["status"] = f"configuration à vérifier (HTTP {response.status_code})"
                save_config(self.config)
                raise ConfigurationError(f"{api['name']}: configuration, authentification ou requête à vérifier (HTTP {response.status_code}). Aucune bascule silencieuse.")
            if response.status_code >= 500 or response.status_code == 408:
                api["status"] = f"serveur indisponible (HTTP {response.status_code})"
                save_config(self.config)
                errors.append(f"{api['name']}: service temporairement indisponible")
                continue
            try:
                response.raise_for_status()
                data = response.json()
                answer = _at_path(data, api.get("response_path", ""))
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                api["status"] = "réponse invalide"
                save_config(self.config)
                raise ConfigurationError(f"{api['name']}: réponse invalide ou chemin JSON incorrect ({type(exc).__name__}).") from exc
            if not isinstance(answer, str) or not answer.strip():
                api["status"] = "réponse texte introuvable"
                save_config(self.config)
                raise ConfigurationError(f"{api['name']}: le chemin JSON configuré ne renvoie pas de texte.")
            api["status"], api["cooldown_until"] = "connectée", 0
            save_config(self.config)
            return answer
        raise APIError("Aucune API disponible. " + " ; ".join(errors))

# gwdox ai
