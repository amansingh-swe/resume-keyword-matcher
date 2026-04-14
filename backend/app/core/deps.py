from __future__ import annotations

from functools import lru_cache

from app.core.config import Settings, load_settings


@lru_cache
def get_settings() -> Settings:
    return load_settings()
