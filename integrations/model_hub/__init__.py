"""UAT Model Hub — собственный каталог, API Gateway и маршрутизатор моделей.

The Hub is its own subsystem; it does not depend on AnyModel. It reuses the
UAT admission and team-profile contracts without creating a second Dispatcher
or bypassing the provider_policy admission gate.
"""
from __future__ import annotations

from .catalog import ModelCatalog, ModelEntry
from .gateway import OpenAICompatibleGateway
from .providers import ProviderAdapter, ProviderRegistry
from .router import HubRouter, RouteResult
from .registry import HubRegistry, RegistryRecord

__all__ = [
    "ModelCatalog",
    "ModelEntry",
    "OpenAICompatibleGateway",
    "ProviderAdapter",
    "ProviderRegistry",
    "HubRouter",
    "RouteResult",
    "HubRegistry",
    "RegistryRecord",
]