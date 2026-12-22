"""The shared runtime handed to every module, and the auth dependencies for routes."""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .common.auth import AuthError, Identity, Principal
from .common.config import Config
from .common.events import EventBus
from .common.storage import Storage
from .common.vault import Vault


@dataclass
class Core:
    config: Config
    storage: Storage
    vault: Vault
    identity: Identity
    bus: EventBus
    http: httpx.AsyncClient
    modules: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(cls, config: Config, transport: httpx.AsyncBaseTransport | None = None) -> "Core":
        config.data_dir.mkdir(parents=True, exist_ok=True)
        storage = Storage(config.db_path)
        return cls(
            config=config,
            storage=storage,
            vault=Vault(storage, config.vault_key_path),
            identity=Identity(storage),
            bus=EventBus(),
            http=httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=5.0),
                transport=transport,
                headers={"User-Agent": "CLOAK-OS/0.1 (+https://github.com)"},
            ),
        )


_bearer = HTTPBearer(auto_error=False)


def get_core(request: Request) -> Core:
    return request.app.state.core


def principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    if creds is None:
        raise HTTPException(401, "Not signed in")
    try:
        return request.app.state.core.identity.resolve(creds.credentials)
    except AuthError as e:
        raise HTTPException(e.status, str(e)) from e


def require(scope: str) -> Callable[..., Principal]:
    """Route dependency: the caller must hold ``scope``."""

    def dep(p: Principal = Depends(principal)) -> Principal:
        if not p.can(scope):
            raise HTTPException(403, f"This needs the '{scope}' permission")
        return p

    return dep


def is_local_request(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
