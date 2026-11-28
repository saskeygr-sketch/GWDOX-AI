"""Persistent local memory and chat history for GWDOX AI."""
from __future__ import annotations
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY, category TEXT NOT NULL, value TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
            db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")

    def connect(self):
        return sqlite3.connect(self.path)

    def add_memory(self, category, value):
        with self.connect() as db:
            db.execute("INSERT INTO memories(category,value) VALUES(?,?)", (category, value))

    def memories(self):
        with self.connect() as db:
            return db.execute("SELECT id,category,value,created_at FROM memories ORDER BY id DESC").fetchall()

    def search_memories(self, query):
        q = f"%{query}%"
        with self.connect() as db:
            return db.execute("SELECT id,category,value,created_at FROM memories WHERE value LIKE ? OR category LIKE ? ORDER BY id DESC", (q, q)).fetchall()

    def update_memory(self, ident, category, value):
        with self.connect() as db:
            return db.execute("UPDATE memories SET category=?,value=? WHERE id=?", (category, value, ident)).rowcount > 0

    def delete_memory(self, ident):
        with self.connect() as db:
            db.execute("DELETE FROM memories WHERE id=?", (ident,))

    def clear_memories(self):
        with self.connect() as db:
            db.execute("DELETE FROM memories")

    def export_memories(self):
        return [{"category": c, "value": v} for _, c, v, _ in reversed(self.memories())]

    def import_memories(self, records):
        count = 0
        for record in records:
            if isinstance(record, dict) and isinstance(record.get("value"), str):
                self.add_memory(str(record.get("category", "note")), record["value"])
                count += 1
        return count

    def add_message(self, role, content, limit=30):
        with self.connect() as db:
            db.execute("INSERT INTO messages(role,content) VALUES(?,?)", (role, content))
            db.execute("DELETE FROM messages WHERE id NOT IN (SELECT id FROM messages ORDER BY id DESC LIMIT ?)", (max(4, int(limit) * 2),))

    def messages(self, limit=30):
        with self.connect() as db:
            rows = db.execute("SELECT role,content FROM messages ORDER BY id DESC LIMIT ?", (max(4, int(limit) * 2),)).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]

    def clear_messages(self):
        with self.connect() as db:
            db.execute("DELETE FROM messages")

    def relevant_memories(self, query, limit=8):
        words = [w.lower() for w in query.split() if len(w) > 3][:6]
        if not words:
            return []
        rows = self.memories()[:300]
        return [f"{c}: {v}" for _, c, v, _ in rows if any(w in v.lower() or w in c.lower() for w in words)][:limit]

# gwdox ai
