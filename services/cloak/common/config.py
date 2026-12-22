"""Runtime configuration, from environment variables with appliance defaults."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8470
    offline: bool = False  # tests and the VM can force offline mode

    @property
    def db_path(self) -> Path:
        return self.data_dir / "cloak.db"

    @property
    def vault_key_path(self) -> Path:
        return self.data_dir / "secrets" / "vault.key"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            data_dir=Path(os.environ.get("CLOAK_DATA_DIR", "/var/lib/cloak")),
            host=os.environ.get("CLOAK_HOST", "127.0.0.1"),
            port=int(os.environ.get("CLOAK_PORT", "8470")),
            offline=os.environ.get("CLOAK_OFFLINE", "") == "1",
        )
