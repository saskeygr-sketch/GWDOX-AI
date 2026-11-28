"""Four-slot API routing. Request and response shapes are entirely user-configured."""
from __future__ import annotations

import time
from typing import Any

import httpx

from .config import save_config
from .store import Store


class APIError(RuntimeError):
    """Safe user-facing API failure (never includes request headers or credentials)."""


class ConfigurationError(APIError):
    """A configuration/request error that must not silently fail over."""


def expand_template(value: Any, model: str, messages: list[dict[str, str]], user: str) -> Any:
    if isinstance(value, dict):
        return {k: expand_template(v, model, messages, user) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_template(v, model, messages, user) for v in value]
    if value == "{{messages}}":
        return messages
    if value == "{{model}}":
        return model
    if value == "{{user}}":
        return user
    if isinstance(value, str):
        return value.replace("{{model}}", model).replace("{{user}}", user)
    return value


def read_path(data: Any, path: str) -> Any:
    current = data
    for part in filter(None, path.split(".")):
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def is_quota_response(status: int, body: str) -> bool:
    terms = ("quota", "rate limit", "rate_limit", "tokens exhausted", "credits exhausted",
             "usage limit", "capacity exceeded", "insufficient credits")
    return status == 429 or any(term in body.lower() for term in terms)


class APIClient:
    def __init__(self, config: dict[str, Any], store: Store):
        self.config, self.store = config, store

    @staticmethod
    def configured(slot: dict[str, Any]) -> bool:
        return bool(slot.get("url") and slot.get("payload_template"))

    def ordered_slots(self) -> list[tuple[int, dict[str, Any]]]:
        slots = [(i, s) for i, s in enumerate(self.config.get("apis", []))
                 if s.get("enabled", True) and self.configured(s)]
        return sorted(slots, key=lambda pair: (not bool(pair[1].get("primary")), int(pair[1].get("priority", 99))))

    def _send(self, slot: dict[str, Any], history: list[dict[str, str]], user: str) -> str:
        template = slot.get("payload_template")
        if not isinstance(template, dict) or not template:
            raise ConfigurationError(f"{slot.get('name', 'API')}: corps JSON de requête manquant.")
        payload = expand_template(template, slot.get("model", ""), history, user)
        extras = slot.get("optional_parameters", {})
        if extras:
            if not isinstance(extras, dict):
                raise ConfigurationError(f"{slot.get('name', 'API')}: paramètres optionnels invalides.")
            payload.update(extras) if isinstance(payload, dict) else None
            if not isinstance(payload, dict):
                raise ConfigurationError(f"{slot.get('name', 'API')}: le modèle JSON doit être un objet.")
        headers = {"Content-Type": "application/json"}
        if slot.get("key"):
            headers["Authorization"] = f"Bearer {slot['key']}"
        try:
            response = httpx.post(slot["url"], json=payload, headers=headers,
                                  timeout=max(1, float(slot.get("timeout", 30))))
        except httpx.TimeoutException as exc:
            slot["status"] = "ERROR: timeout"
            save_config(self.config)
            raise APIError(f"{slot.get('name', 'API')}: délai dépassé") from exc
        except httpx.ConnectError as exc:
            slot["status"] = "ERROR: connection"
            save_config(self.config)
            raise APIError(f"{slot.get('name', 'API')}: connexion indisponible") from exc
        except httpx.HTTPError as exc:
            slot["status"] = "ERROR: network"
            save_config(self.config)
            raise APIError(f"{slot.get('name', 'API')}: erreur réseau ({type(exc).__name__})") from exc

        body = response.text[:3000]
        if is_quota_response(response.status_code, body):
            slot["status"] = "QUOTA EXHAUSTED"
            slot["cooldown_until"] = time.time() + 900
            save_config(self.config)
            raise APIError(f"{slot.get('name', 'API')}: quota ou limite épuisé")
        if response.status_code in (400, 401, 403, 404):
            slot["status"] = f"ERROR: HTTP {response.status_code}"
            save_config(self.config)
            raise ConfigurationError(f"{slot.get('name', 'API')}: requête ou configuration à vérifier (HTTP {response.status_code}); aucune bascule silencieuse.")
        if response.status_code == 408 or response.status_code >= 500:
            slot["status"] = f"ERROR: HTTP {response.status_code}"
            save_config(self.config)
            raise APIError(f"{slot.get('name', 'API')}: service indisponible (HTTP {response.status_code})")
        try:
            response.raise_for_status()
            answer = read_path(response.json(), slot.get("response_path", ""))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            slot["status"] = "ERROR: invalid response"
            save_config(self.config)
            raise ConfigurationError(f"{slot.get('name', 'API')}: réponse invalide ou chemin JSON incorrect ({type(exc).__name__}).") from exc
        if not isinstance(answer, str) or not answer.strip():
            slot["status"] = "ERROR: invalid response"
            save_config(self.config)
            raise ConfigurationError(f"{slot.get('name', 'API')}: le chemin JSON doit désigner un texte.")
        slot["status"], slot["cooldown_until"] = "ACTIVE", 0
        self.config["active_api"] = slot.get("name", "API")
        save_config(self.config)
        return answer

    def test_slot(self, index: int) -> str:
        if not 0 <= index < len(self.config["apis"]):
            raise ConfigurationError("Emplacement invalide.")
        slot = self.config["apis"][index]
        if not slot.get("enabled", True) or not self.configured(slot):
            raise ConfigurationError(f"{slot.get('name', 'API')}: slot vide ou désactivé.")
        return self._send(slot, [], "Réponds uniquement : test OK")

    def test_all(self) -> list[tuple[str, bool, str]]:
        outcomes = []
        for index, slot in enumerate(self.config.get("apis", [])):
            if not slot.get("enabled", True) or not self.configured(slot):
                continue
            try:
                self.test_slot(index)
                outcomes.append((slot["name"], True, "connexion OK"))
            except APIError as exc:
                outcomes.append((slot["name"], False, str(exc)))
        return outcomes

    def ask(self, user: str, instruction: str = "") -> str:
        history = self.store.messages(int(self.config.get("history_limit", 30)))
        context = [instruction] if instruction else []
        if self.config.get("memory_enabled", True):
            recalled = self.store.relevant_memories(user)
            if recalled:
                context.append("Mémoire utilisateur pertinente:\n" + "\n".join(recalled))
        if context:
            history.insert(0, {"role": "system", "content": "\n\n".join(context)})
        slots = self.ordered_slots()
        if not slots:
            raise APIError("Aucune API configurée et activée. Ouvrez CHANGE API pour configurer un slot.")
        errors = []
        for _, slot in slots:
            if float(slot.get("cooldown_until", 0)) > time.time():
                slot["status"] = "QUOTA EXHAUSTED"
                errors.append(f"{slot['name']}: temporairement en pause après quota")
                continue
            try:
                return self._send(slot, history, user)
            except ConfigurationError:
                raise
            except APIError as exc:
                errors.append(str(exc))
        raise APIError("Toutes les API disponibles ont échoué. Historique conservé. " + " ; ".join(errors))

# gwdox ai
