"""Hermes Session Manager — Real-time session monitor for Hermes Agent."""

__version__ = "1.0.0"
__all__ = ["LogTailer", "app"]

from .server import LogTailer, app
