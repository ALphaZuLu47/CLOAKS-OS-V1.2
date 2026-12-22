"""Appearance presets: themes, fonts, accents, card styles and wallpapers.

The single source is data/themes.json. The shell asks /api/v1/system/looks for it, the
settings validator checks choices against it, and the web demo embeds the same file.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HEX_RE = r"^#[0-9A-Fa-f]{6}$"


@lru_cache(maxsize=1)
def looks() -> dict:
    return json.loads((Path(__file__).parent / "data" / "themes.json").read_text())


def ids(kind: str) -> set[str]:
    return {x["id"] for x in looks()[kind]}
