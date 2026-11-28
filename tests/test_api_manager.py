"""Focused tests for four-slot migration, optional slots, and API failover."""
import unittest
from unittest.mock import patch

from gwdox_ai.api import APIClient, APIError
from gwdox_ai.config import defaults, migrate_config


class FakeStore:
    def messages(self, limit):
        return [{"role": "user", "content": "previous context"}]

    def relevant_memories(self, query):
        return ["project: persistent local note"]


def configured_slot(name, priority=1, primary=False):
    return {"name": name, "url": "https://example.invalid/chat", "model": "demo",
            "key": "secret-not-for-output", "timeout": 1, "priority": priority,
            "payload_template": {"messages": "{{messages}}", "model": "{{model}}"},
            "response_path": "answer", "optional_parameters": {}, "enabled": True,
            "primary": primary, "cooldown_until": 0, "status": "CONFIGURED"}


class FourSlotTests(unittest.TestCase):
    def test_migrates_two_legacy_slots_preserving_credentials_and_metadata(self):
        old = defaults()
        old["apis"] = [configured_slot("old primary", primary=True), configured_slot("old secondary", 2)]
        old["apis"][0].pop("enabled")
        migrated = migrate_config(old)
        self.assertEqual(len(migrated["apis"]), 4)
        self.assertEqual(migrated["apis"][0]["key"], "secret-not-for-output")
        self.assertTrue(migrated["apis"][0]["enabled"])
        self.assertEqual(migrated["apis"][2]["status"], "EMPTY")

    @patch("gwdox_ai.api.save_config")
    @patch("gwdox_ai.api.httpx.post")
    def test_only_one_configured_slot_works_and_empties_are_skipped(self, post, _save):
        cfg = defaults()
        cfg["apis"][0] = configured_slot("one", primary=True)
        post.return_value.status_code = 200
        post.return_value.text = '{"answer":"ok"}'
        post.return_value.json.return_value = {"answer": "ok"}
        client = APIClient(cfg, FakeStore())
        self.assertEqual(client.ask("hello"), "ok")
        self.assertEqual(post.call_count, 1)

    @patch("gwdox_ai.api.save_config")
    @patch("gwdox_ai.api.httpx.post")
    def test_quota_falls_over_and_preserves_same_context(self, post, _save):
        cfg = defaults()
        cfg["apis"][:2] = [configured_slot("primary", primary=True), configured_slot("backup", 2)]
        quota = type("Response", (), {"status_code": 429, "text": "quota exhausted"})()
        ok = type("Response", (), {"status_code": 200, "text": '{"answer":"backup"}',
                                    "json": lambda self: {"answer": "backup"},
                                    "raise_for_status": lambda self: None})()
        post.side_effect = [quota, ok]
        client = APIClient(cfg, FakeStore())
        self.assertEqual(client.ask("hello"), "backup")
        self.assertEqual(post.call_count, 2)
        first_payload = post.call_args_list[0].kwargs["json"]
        second_payload = post.call_args_list[1].kwargs["json"]
        self.assertEqual(first_payload, second_payload)
        self.assertEqual(cfg["apis"][0]["status"], "QUOTA EXHAUSTED")

    def test_disabled_slots_are_not_selected(self):
        cfg = defaults()
        cfg["apis"][0] = configured_slot("disabled", primary=True)
        cfg["apis"][0]["enabled"] = False
        self.assertEqual(APIClient(cfg, FakeStore())._ordered(), [])


if __name__ == "__main__":
    unittest.main()
# gwdox ai
