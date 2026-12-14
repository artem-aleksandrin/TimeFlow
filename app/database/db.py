from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 1


class Database:
    """Небольшой SQLite-адаптер с миграцией и соединением на операцию."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                    description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','in_progress','completed','archived')),
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, archived_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS templates (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                    description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                    task_name_snapshot TEXT NOT NULL, started_at INTEGER NOT NULL, ended_at INTEGER,
                    status TEXT NOT NULL CHECK(status IN ('running','paused','completed')), created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS session_intervals (
                    id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    started_at INTEGER NOT NULL, ended_at INTEGER CHECK(ended_at IS NULL OR ended_at >= started_at)
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_task ON sessions(task_id);
                CREATE INDEX IF NOT EXISTS idx_intervals_session ON session_intervals(session_id);
                CREATE INDEX IF NOT EXISTS idx_intervals_started ON session_intervals(started_at);
                PRAGMA user_version = 1;
            """)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Версия базы данных {version} новее этой версии TimeFlow")
