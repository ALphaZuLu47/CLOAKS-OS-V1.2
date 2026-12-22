"""Encrypted credential vault.

Secrets (AI provider keys, service tokens) are encrypted with Fernet
(AES-128-CBC + HMAC-SHA256) before they touch the database. The key lives in a
separate file readable only by the CLOAK service user (mode 0600).

Limitation, recorded in SECURITY.md: the key sits on the same disk as the data.
Milestone 2 moves it behind full-disk encryption of /data, and later a TPM or
secure element on production hardware.
"""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .storage import Storage

MIGRATIONS = [
    """
    CREATE TABLE vault_secrets (
        name TEXT PRIMARY KEY,
        ciphertext BLOB NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """
]


class VaultError(Exception):
    pass


class Vault:
    def __init__(self, storage: Storage, key_path: Path):
        self.storage = storage
        storage.migrate("vault", MIGRATIONS)
        self._fernet = Fernet(self._load_or_create_key(Path(key_path)))

    @staticmethod
    def _load_or_create_key(path: Path) -> bytes:
        if path.exists():
            mode = path.stat().st_mode & 0o777
            if mode & 0o077:
                raise VaultError(f"vault key {path} is readable by other users (mode {oct(mode)})")
            return path.read_bytes().strip()
        path.parent.mkdir(parents=True, exist_ok=True)
        key = Fernet.generate_key()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
        return key

    def put(self, name: str, value: str) -> None:
        token = self._fernet.encrypt(value.encode())
        self.storage.execute(
            "INSERT INTO vault_secrets (name, ciphertext) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET ciphertext=excluded.ciphertext, updated_at=datetime('now')",
            (name, token),
        )

    def get(self, name: str) -> str | None:
        row = self.storage.one("SELECT ciphertext FROM vault_secrets WHERE name=?", (name,))
        if not row:
            return None
        try:
            return self._fernet.decrypt(row["ciphertext"]).decode()
        except InvalidToken as e:
            raise VaultError(f"secret {name!r} could not be decrypted") from e

    def has(self, name: str) -> bool:
        return self.storage.one("SELECT 1 FROM vault_secrets WHERE name=?", (name,)) is not None

    def delete(self, name: str) -> None:
        self.storage.execute("DELETE FROM vault_secrets WHERE name=?", (name,))
