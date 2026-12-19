"""Core primitives for the UNIVERSAL AI LAB integration registry."""

from .adapter import AdapterLoader, IntegrationAdapter
from .models import IntegrationRecord, OperationResult
from .registry import IntegrationRegistry
from .store import RegistryStore

__all__ = [
    "AdapterLoader",
    "IntegrationAdapter",
    "IntegrationRecord",
    "IntegrationRegistry",
    "OperationResult",
    "RegistryStore",
]
