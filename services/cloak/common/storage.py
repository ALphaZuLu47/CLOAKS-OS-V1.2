"""SQLite storage with per-module schema migrations.

Every module owns its own tables and declares its migrations as a list of SQL
strings. Applied migrations are recorded in ``schema_migrations`` so they run
once. Storage is accessed only through this class so a move to PostgreSQL later
is contained here.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class Storage:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " module TEXT NOT NULL, version INTEGER NOT NULL,"
            " PRIMARY KEY (module, version))"
        )

    def migrate(self, module: str, migrations: list[str]) -> None:
        with self.transaction() as cur:
            done = {
                r[0]
                for r in cur.execute(
                    "SELECT version FROM schema_migrations WHERE module=?", (module,)
                )
            }
            for version, sql in enumerate(migrations, start=1):
                if version in done:
                    continue
                # executescript() would commit mid-transaction, so run statements one by one.
                for statement in [s.strip() for s in sql.split(";") if s.strip()]:
                    cur.execute(statement)
                cur.execute(
                    "INSERT INTO schema_migrations (module, version) VALUES (?, ?)",
                    (module, version),
                )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("BEGIN")
            try:
                yield cur
            except BaseException:
                cur.execute("ROLLBACK")
                raise
            else:
                cur.execute("COMMIT")
            finally:
                cur.close()

    def query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple | dict = ()) -> int:
        """Run a write statement; returns lastrowid (inserts) or rowcount."""
        with self.transaction() as cur:
            cur.execute(sql, params)
            return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount

    def close(self) -> None:
        with self._lock:
            self._conn.close()
