"""Regression tests for GWDOX AI V2 API slots and local memory."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from gwdox_ai.api import APIClient, APIError
from gwdox_ai.config import defaults, migrate_config
from gwdox_ai.store import Store

class FakeStore:
    def messages(self, limit): return [{"role": "user", "content": "same conversation"}]
    def relevant_memories(self, query): return ["project: persistent context"]

def slot(name, priority=1, primary=False):
    return {"name": name, "url": "https://example.invalid/chat", "model": "demo", "key": "secret", "timeout": 5,
            "priority": priority, "payload_template": {"messages": "{{messages}}", "model": "{{model}}"},
            "optional_parameters": {}, "response_path": "answer", "enabled": True, "primary": primary,
            "cooldown_until": 0, "status": "CONFIGURED"}

class V2Tests(unittest.TestCase):
    def test_legacy_migration_preserves_slots_and_expands_to_four(self):
        old = defaults(); old["apis"] = [slot("old one", primary=True), slot("old two", 2)]
        migrated = migrate_config(old)
        self.assertEqual(len(migrated["apis"]), 4)
        self.assertEqual(migrated["apis"][0]["key"], "secret")
        self.assertTrue(migrated["apis"][0]["enabled"])
        self.assertEqual(migrated["apis"][3]["status"], "EMPTY")

    @patch("gwdox_ai.api.save_config")
    @patch("gwdox_ai.api.httpx.post")
    def test_single_api_works_and_empty_slots_are_ignored(self, post, _save):
        cfg = defaults(); cfg["apis"][0] = slot("only", primary=True)
        response = type("R", (), {"status_code": 200, "text": '{"answer":"ok"}', "json": lambda self: {"answer": "ok"}, "raise_for_status": lambda self: None})()
        post.return_value = response
        self.assertEqual(APIClient(cfg, FakeStore()).ask("hello"), "ok")
        self.assertEqual(post.call_count, 1)

    @patch("gwdox_ai.api.save_config")
    @patch("gwdox_ai.api.httpx.post")
    def test_quota_fails_over_with_same_context_payload(self, post, _save):
        cfg = defaults(); cfg["apis"][:2] = [slot("primary", primary=True), slot("backup", 2)]
        quota = type("R", (), {"status_code": 429, "text": "quota exhausted"})()
        response = type("R", (), {"status_code": 200, "text": '{"answer":"backup"}', "json": lambda self: {"answer": "backup"}, "raise_for_status": lambda self: None})()
        post.side_effect = [quota, response]
        self.assertEqual(APIClient(cfg, FakeStore()).ask("hello"), "backup")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0].kwargs["json"], post.call_args_list[1].kwargs["json"])
        self.assertEqual(cfg["apis"][0]["status"], "QUOTA EXHAUSTED")

    def test_disabled_and_empty_slots_do_not_route(self):
        cfg = defaults(); cfg["apis"][0] = slot("disabled"); cfg["apis"][0]["enabled"] = False
        with self.assertRaises(APIError): APIClient(cfg, FakeStore()).ask("test")

    def test_sqlite_memory_persists_after_store_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "memory.sqlite3"
            Store(path).add_memory("project", "Termux project")
            self.assertEqual(Store(path).memories()[0][2], "Termux project")

if __name__ == "__main__": unittest.main()
# gwdox ai
