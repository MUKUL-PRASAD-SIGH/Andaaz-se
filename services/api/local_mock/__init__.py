"""Local mock API and fake AWS adapters for P3 contracts and QA."""

from .app import app, create_app
from .fake_adapters import FakeAuditLogger, FakeObjectStorage, FakeSessionRepository

__all__ = [
    "FakeAuditLogger",
    "FakeObjectStorage",
    "FakeSessionRepository",
    "app",
    "create_app",
]
