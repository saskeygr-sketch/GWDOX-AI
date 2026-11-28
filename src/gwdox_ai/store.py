"""SQLite-backed conversation history and explicit user memory."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY, category TEXT NOT NULL, value TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
            db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def add_memory(self, category: str, value: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO memories(category,value) VALUES(?,?)", (category, value))

    def memories(self) -> list[tuple[int, str, str, str]]:
        with self.connect() as db:
            return db.execute("SELECT id,category,value,created_at FROM memories ORDER BY id DESC").fetchall()

    def search_memories(self, query: str) -> list[tuple[int, str, str, str]]:
        needle = f"%{query}%"
        with self.connect() as db:
            return db.execute("SELECT id,category,value,created_at FROM memories WHERE value LIKE ? OR category LIKE ? ORDER BY id DESC", (needle, needle)).fetchall()

    def update_memory(self, ident: int, category: str, value: str) -> bool:
        with self.connect() as db:
            cur = db.execute("UPDATE memories SET category=?,value=? WHERE id=?", (category, value, ident))
            return cur.rowcount > 0

    def delete_memory(self, ident: int) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM memories WHERE id=?", (ident,))

    def clear_memories(self) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM memories")

    def add_message(self, role: str, content: str, limit: int) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO messages(role,content) VALUES(?,?)", (role, content))
            db.execute("DELETE FROM messages WHERE id NOT IN (SELECT id FROM messages ORDER BY id DESC LIMIT ?)", (max(4, limit * 2),))

    def messages(self, limit: int) -> list[dict[str, str]]:
        with self.connect() as db:
            rows = db.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT ?", (max(4, limit * 2),)).fetchall()
        return [{"role": role, "content": content} for role, content in reversed(rows)]

    def clear_messages(self) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM messages")

    def relevant_memories(self, query: str, limit: int = 8) -> list[str]:
        words = [word for word in query.lower().split() if len(word) > 3][:6]
        if not words:
            return []
        rows = self.memories()[:300]
        return [f"{category}: {value}" for _, category, value, _ in rows
                if any(word in value.lower() or word in category.lower() for word in words)][:limit]

# gwdox ai
