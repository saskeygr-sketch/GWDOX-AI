"""Configurable HTTP transport and intelligent rotation across four optional slots."""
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

    @staticmethod
    def _configured(api: dict[str, Any]) -> bool:
        return bool(api.get("url") and api.get("payload_template"))

    def _ordered(self) -> list[dict[str, Any]]:
        slots = [slot for slot in self.config.get("apis", [])
                 if slot.get("enabled", True) and self._configured(slot)]
        slots.sort(key=lambda slot: (not bool(slot.get("primary")), int(slot.get("priority", 99))))
        return slots

    @staticmethod
    def _payload(api: dict[str, Any], history: list[dict[str, str]], user: str) -> Any:
        payload = _expand(api.get("payload_template", {}), api.get("model", ""), history, user)
        optional = api.get("optional_parameters", {})
        if optional:
            if not isinstance(optional, dict) or not isinstance(payload, dict):
                raise ConfigurationError(f"{api.get('name', 'API')}: les paramètres optionnels doivent être des objets JSON.")
            payload = {**payload, **optional}
        return payload

    def _request(self, api: dict[str, Any], history: list[dict[str, str]], user: str) -> str:
        payload = self._payload(api, history, user)
        headers = {"Content-Type": "application/json"}
        if api.get("key"):
            headers["Authorization"] = f"Bearer {api['key']}"
        try:
            response = httpx.post(api["url"], json=payload, headers=headers,
                                  timeout=float(api.get("timeout", 30)))
        except httpx.TimeoutException:
            api["status"] = "UNAVAILABLE: timeout"
            save_config(self.config)
            raise APIError(f"{api.get('name', 'API')}: délai dépassé")
        except httpx.ConnectError:
            api["status"] = "UNAVAILABLE: connection"
            save_config(self.config)
            raise APIError(f"{api.get('name', 'API')}: connexion indisponible")
        except httpx.HTTPError as exc:
            api["status"] = "UNAVAILABLE: network"
            save_config(self.config)
            raise APIError(f"{api.get('name', 'API')}: erreur réseau ({type(exc).__name__})") from exc

        body = response.text[:3000]
        if _quota(response.status_code, body):
            api["status"] = "QUOTA EXHAUSTED"
            api["cooldown_until"] = time.time() + 900
            save_config(self.config)
            raise APIError(f"{api.get('name', 'API')}: quota ou limite atteint")
        if response.status_code in (400, 401, 403, 404):
            api["status"] = f"CONFIG ERROR HTTP {response.status_code}"
            save_config(self.config)
            raise ConfigurationError(f"{api.get('name', 'API')}: URL, authentification ou requête à vérifier (HTTP {response.status_code}).")
        if response.status_code >= 500 or response.status_code == 408:
            api["status"] = f"UNAVAILABLE HTTP {response.status_code}"
            save_config(self.config)
            raise APIError(f"{api.get('name', 'API')}: service indisponible")
        try:
            response.raise_for_status()
            answer = _at_path(response.json(), api.get("response_path", ""))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            api["status"] = "INVALID RESPONSE"
            save_config(self.config)
            raise ConfigurationError(f"{api.get('name', 'API')}: réponse invalide ou chemin JSON incorrect ({type(exc).__name__}).") from exc
        if not isinstance(answer, str) or not answer.strip():
            api["status"] = "INVALID RESPONSE"
            save_config(self.config)
            raise ConfigurationError(f"{api.get('name', 'API')}: le chemin JSON configuré ne renvoie pas de texte.")
        api["status"], api["cooldown_until"] = "ACTIVE", 0
        save_config(self.config)
        return answer

    def test_slot(self, index: int) -> str:
        """Probe exactly one configured slot without adding to chat history."""
        if index < 0 or index >= len(self.config.get("apis", [])):
            raise ConfigurationError("Emplacement API invalide.")
        api = self.config["apis"][index]
        if not api.get("enabled", True) or not self._configured(api):
            raise ConfigurationError(f"{api.get('name', 'API SLOT')}: emplacement vide ou désactivé.")
        return self._request(api, [], "Réponds uniquement : test OK")

    def test_all(self) -> list[tuple[str, bool, str]]:
        results = []
        for index, api in enumerate(self.config.get("apis", [])):
            if not api.get("enabled", True) or not self._configured(api):
                continue
            try:
                self.test_slot(index)
                results.append((api.get("name", f"API SLOT {index + 1}"), True, "connexion OK"))
            except APIError as exc:
                # API errors contain safe summaries only; response bodies and credentials are never included.
                results.append((api.get("name", f"API SLOT {index + 1}"), False, str(exc)))
        return results

    def ask(self, user: str, mode_instruction: str = "") -> str:
        history = self.store.messages(int(self.config.get("history_limit", 30)))
        memories = self.store.relevant_memories(user) if self.config.get("memory_enabled", True) else []
        prefix = [mode_instruction] if mode_instruction else []
        if memories:
            prefix.append("Informations mémorisées explicitement par l'utilisateur:\n" + "\n".join(memories))
        if prefix:
            history.insert(0, {"role": "system", "content": "\n\n".join(prefix)})
        errors = []
        slots = self._ordered()
        for api in slots:
            if float(api.get("cooldown_until", 0)) > time.time():
                api["status"] = "QUOTA EXHAUSTED"
                errors.append(f"{api.get('name', 'API')}: quota en pause")
                continue
            try:
                return self._request(api, history, user)
            except ConfigurationError:
                # Configuration/request errors need user attention; never hide by rotating silently.
                raise
            except APIError as exc:
                errors.append(str(exc))
                continue
        if not slots:
            raise APIError("Aucune API configurée et activée. Configurez un slot dans CHANGE API.")
        raise APIError("Toutes les API activées sont indisponibles. " + " ; ".join(errors))

# gwdox ai
