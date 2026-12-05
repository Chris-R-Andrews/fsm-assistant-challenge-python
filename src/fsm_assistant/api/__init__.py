"""HTTP layer (FastAPI). The core package never imports from here."""

from .app import create_app

__all__ = ["create_app"]
