"""Cross-cutting configuration and dependency wiring."""

from app.core.config import Settings, load_settings

__all__ = ["Settings", "load_settings"]
