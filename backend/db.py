"""
Работа с SQLite-хранилищем новостей и их переписанных версий.

Схема:
- news: сырые новости, полученные из RSS (факты не меняются никогда).
- rewrites: кэш переписанных версий новости под конкретное настроение,
  чтобы не дёргать AI повторно на каждый клик.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "news.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            original_text TEXT NOT NULL,
            source_name TEXT NOT NULL,
            source_url TEXT NOT NULL UNIQUE,
            published_at TEXT,
            fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS rewrites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            news_id INTEGER NOT NULL REFERENCES news(id) ON DELETE CASCADE,
            mood TEXT NOT NULL,
            rewritten_text TEXT NOT NULL,
            facts_ok INTEGER NOT NULL DEFAULT 1,
            missing_facts TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(news_id, mood)
        );
        """
    )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"База инициализирована: {DB_PATH}")
