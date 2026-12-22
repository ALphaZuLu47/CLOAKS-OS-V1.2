"""The small API that extension backends may import (``from cloak.sdk import ...``).

Extensions get a key-value store injected as the global ``kv``. This module holds its
implementation and anything else extensions are allowed to use.
"""
from __future__ import annotations

import json
from typing import Any

MIGRATIONS = [
    """
    CREATE TABLE ext_kv (
        ext_id TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (ext_id, key)
    )
    """
]
MAX_VALUE_BYTES = 64_000
MAX_KEYS = 500


class KV:
    """Per-extension JSON key-value store. Each extension sees only its own keys."""

    def __init__(self, storage, ext_id: str):
        self._db, self._ext = storage, ext_id

    def get(self, key: str, default: Any = None) -> Any:
        row = self._db.one("SELECT value FROM ext_kv WHERE ext_id=? AND key=?", (self._ext, str(key)))
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value: Any) -> None:
        data = json.dumps(value)
        if len(data.encode()) > MAX_VALUE_BYTES:
            raise ValueError("value too large for the extension store")
        n = self._db.one("SELECT COUNT(*) AS n FROM ext_kv WHERE ext_id=?", (self._ext,))["n"]
        exists = self._db.one("SELECT 1 FROM ext_kv WHERE ext_id=? AND key=?", (self._ext, str(key)))
        if n >= MAX_KEYS and not exists:
            raise ValueError("the extension store is full")
        self._db.execute(
            "INSERT INTO ext_kv (ext_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT(ext_id, key) DO UPDATE SET value=excluded.value", (self._ext, str(key), data))

    def delete(self, key: str) -> None:
        self._db.execute("DELETE FROM ext_kv WHERE ext_id=? AND key=?", (self._ext, str(key)))

    def keys(self) -> list[str]:
        return [r["key"] for r in self._db.query("SELECT key FROM ext_kv WHERE ext_id=? ORDER BY key", (self._ext,))]
