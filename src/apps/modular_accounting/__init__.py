"""Top-level package for the modular accounting core."""

from . import adapters, application, domain
from .client import ModularAccountingClient

__all__ = ["ModularAccountingClient", "adapters", "application", "domain"]
