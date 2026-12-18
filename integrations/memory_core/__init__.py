"""UAT shared memory foundation; identity metadata lives beside the canonical task DB."""
from .store import MemoryStore, MemoryStoreError, IdentityConflict

__all__ = ["MemoryStore", "MemoryStoreError", "IdentityConflict"]
