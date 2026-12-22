"""Household users, roles, PINs, access tokens and permission scopes.

* PINs are hashed with scrypt and a per-user salt; never stored or logged in clear.
* Access tokens are 256-bit random strings. Only their SHA-256 hash is stored, so a
  copied database does not give working tokens.
* Every API route declares the scope it needs; a token carries the scopes of its
  user's role, optionally narrowed (app and assistant tokens).
* Repeated wrong PINs lock the account for a growing period.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field

from .storage import Storage

ROLES: dict[str, set[str]] = {
    "owner": {
        "pim:read", "pim:write", "weather:read", "notify:read", "notify:write",
        "system:read", "system:basic", "system:admin", "users:admin",
        "assistant:use", "assistant:configure", "apps:launch",
        "home:read", "home:control", "home:locks", "home:admin",
    },
    "adult": {
        "pim:read", "pim:write", "weather:read", "notify:read", "notify:write",
        "system:read", "system:basic", "assistant:use", "apps:launch",
        "home:read", "home:control", "home:locks",
    },
    "child": {
        "pim:read", "pim:write", "weather:read", "notify:read",
        "system:read", "assistant:use", "apps:launch",
        "home:read", "home:control",
    },
    "guest": {"pim:read", "weather:read", "system:read", "home:read"},
}

TOKEN_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 days for the on-device shell session
MAX_PIN_FAILURES = 5

MIGRATIONS = [
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        role TEXT NOT NULL,
        pin_salt BLOB NOT NULL,
        pin_hash BLOB NOT NULL,
        failed_attempts INTEGER NOT NULL DEFAULT 0,
        locked_until REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE tokens (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        label TEXT NOT NULL,
        scopes TEXT NOT NULL,
        expires_at REAL NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """
]


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


@dataclass
class Principal:
    user_id: int
    name: str
    role: str
    scopes: set[str] = field(default_factory=set)
    label: str = "shell"

    def can(self, scope: str) -> bool:
        return scope in self.scopes


def _hash_pin(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validate_pin(pin: str) -> None:
    if not (pin.isdigit() and 4 <= len(pin) <= 8):
        raise AuthError("PIN must be 4 to 8 digits", 400)


class Identity:
    def __init__(self, storage: Storage):
        self.storage = storage
        storage.migrate("identity", MIGRATIONS)

    # ---- users -----------------------------------------------------------
    def has_users(self) -> bool:
        return self.storage.one("SELECT 1 FROM users LIMIT 1") is not None

    def create_user(self, name: str, role: str, pin: str) -> int:
        name = name.strip()
        if not name or len(name) > 40:
            raise AuthError("Name must be 1 to 40 characters", 400)
        if role not in ROLES:
            raise AuthError(f"Unknown role {role!r}", 400)
        validate_pin(pin)
        if self.storage.one("SELECT 1 FROM users WHERE name=?", (name,)):
            raise AuthError("A user with that name already exists", 409)
        salt = secrets.token_bytes(16)
        return self.storage.execute(
            "INSERT INTO users (name, role, pin_salt, pin_hash) VALUES (?, ?, ?, ?)",
            (name, role, salt, _hash_pin(pin, salt)),
        )

    def list_users(self) -> list[dict]:
        return self.storage.query("SELECT id, name, role, created_at FROM users ORDER BY id")

    def delete_user(self, user_id: int) -> None:
        user = self.storage.one("SELECT role FROM users WHERE id=?", (user_id,))
        if not user:
            raise AuthError("No such user", 404)
        if user["role"] == "owner":
            owners = self.storage.one("SELECT COUNT(*) AS n FROM users WHERE role='owner'")["n"]
            if owners <= 1:
                raise AuthError("The last owner cannot be removed", 409)
        self.storage.execute("DELETE FROM users WHERE id=?", (user_id,))

    # ---- login and tokens ------------------------------------------------
    def verify_pin(self, user_id: int, pin: str) -> None:
        row = self.storage.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not row:
            raise AuthError("Wrong user or PIN")
        now = time.time()
        if row["locked_until"] > now:
            wait = int(row["locked_until"] - now) + 1
            raise AuthError(f"Too many attempts. Try again in {wait} seconds.", 429)
        if hmac.compare_digest(_hash_pin(pin, row["pin_salt"]), row["pin_hash"]):
            self.storage.execute(
                "UPDATE users SET failed_attempts=0, locked_until=0 WHERE id=?", (user_id,)
            )
            return
        failures = row["failed_attempts"] + 1
        locked_until = 0.0
        if failures >= MAX_PIN_FAILURES:
            locked_until = now + 30 * 2 ** (failures - MAX_PIN_FAILURES)
        self.storage.execute(
            "UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?",
            (failures, locked_until, user_id),
        )
        raise AuthError("Wrong user or PIN")

    def issue_token(
        self, user_id: int, label: str = "shell", scopes: set[str] | None = None,
        ttl: int = TOKEN_TTL_SECONDS,
    ) -> str:
        user = self.storage.one("SELECT role FROM users WHERE id=?", (user_id,))
        if not user:
            raise AuthError("No such user", 404)
        allowed = ROLES[user["role"]]
        granted = allowed if scopes is None else (scopes & allowed)
        token = secrets.token_urlsafe(32)
        self.storage.execute(
            "INSERT INTO tokens (token_hash, user_id, label, scopes, expires_at) VALUES (?, ?, ?, ?, ?)",
            (_hash_token(token), user_id, label, " ".join(sorted(granted)), time.time() + ttl),
        )
        return token

    def resolve(self, token: str) -> Principal:
        row = self.storage.one(
            "SELECT t.*, u.name, u.role FROM tokens t JOIN users u ON u.id=t.user_id "
            "WHERE t.token_hash=?",
            (_hash_token(token),),
        )
        if not row or row["expires_at"] < time.time():
            raise AuthError("Not signed in")
        # A role change narrows existing tokens immediately.
        scopes = set(row["scopes"].split()) & ROLES[row["role"]]
        return Principal(row["user_id"], row["name"], row["role"], scopes, row["label"])

    def revoke(self, token: str) -> None:
        self.storage.execute("DELETE FROM tokens WHERE token_hash=?", (_hash_token(token),))
