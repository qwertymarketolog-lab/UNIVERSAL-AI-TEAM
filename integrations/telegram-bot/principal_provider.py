"""Telegram Principal Provider — central identity source for UATTaskService.

This module is intentionally pure standard library. It extracts Telegram
identity (user_id, chat_id) from message objects and enforces allowlists
without leaking secrets or credentials.

Production wiring must use read-only Telegram allowlists configured by the
owner; no external dependencies or network calls are performed here.
"""
from __future__ import annotations

from typing import Any

from integrations.shared.execution_contracts import Principal, AuthorizationError


# Telegram allowlist values are read-only and never stored here.
# They are injected at construction time to avoid global mutable state.
class TelegramPrincipalProvider:
    """Provides trusted Principal based on Telegram message metadata.

    Always fails closed when allowlists are missing or message metadata
    does not match allowlisted user_id and chat_id.
    """

    def __init__(self, allowed_user_ids: set[int], allowed_chat_ids: set[int]) -> None:
        if not isinstance(allowed_user_ids, set):
            raise ValueError("allowed_user_ids must be a set")
        if not isinstance(allowed_chat_ids, set):
            raise ValueError("allowed_chat_ids must be a set")
        if not allowed_user_ids:
            raise ValueError("allowed_user_ids must not be empty")
        if not allowed_chat_ids:
            raise ValueError("allowed_chat_ids must not be empty")
        self._allowed_user_ids = allowed_user_ids
        self._allowed_chat_ids = allowed_chat_ids

    def from_message(self, message: dict[str, Any]) -> Principal:
        """Extract and validate Principal from Telegram message."""
        if not isinstance(message, dict):
            raise AuthorizationError("message must be a dict")
        sender = message.get("from", {})
        chat = message.get("chat", {})
        if not isinstance(sender, dict) or not isinstance(chat, dict):
            raise AuthorizationError("message from/chat must be dicts")
        user_id = sender.get("id")
        chat_id = chat.get("id")
        if not isinstance(user_id, int) or not isinstance(chat_id, int):
            raise AuthorizationError("message from.id and chat.id must be integers")
        if user_id not in self._allowed_user_ids:
            raise AuthorizationError("user_id is not allowlisted")
        if chat_id not in self._allowed_chat_ids:
            raise AuthorizationError("chat_id is not allowlisted")
        return Principal(user_id=user_id, chat_id=chat_id, roles=frozenset({"owner"}))

    def from_callback_query(self, query: dict[str, Any]) -> Principal:
        """Extract and validate Principal from Telegram callback query."""
        if not isinstance(query, dict):
            raise AuthorizationError("query must be a dict")
        sender = query.get("from", {})
        chat = query.get("message", {}).get("chat", {})
        if not isinstance(sender, dict) or not isinstance(chat, dict):
            raise AuthorizationError("query from/message.chat must be dicts")
        user_id = sender.get("id")
        chat_id = chat.get("id")
        if not isinstance(user_id, int) or not isinstance(chat_id, int):
            raise AuthorizationError("query from.id and message.chat.id must be integers")
        if user_id not in self._allowed_user_ids:
            raise AuthorizationError("user_id is not allowlisted")
        if chat_id not in self._allowed_chat_ids:
            raise AuthorizationError("chat_id is not allowlisted")
        return Principal(user_id=user_id, chat_id=chat_id, roles=frozenset({"owner"}))


def build_provider_from_env(env_values: dict[str, str]) -> TelegramPrincipalProvider:
    """Build TelegramPrincipalProvider from parsed .env-style values."""
    allowed_user_ids_str = env_values.get("ALLOWED_USER_IDS", "")
    allowed_chat_ids_str = env_values.get("ALLOWED_CHAT_IDS", "")
    user_ids: set[int] = set()
    chat_ids: set[int] = set()
    for item in allowed_user_ids_str.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            user_ids.add(int(item))
        except ValueError:
            raise ValueError(f"Invalid numeric ID in ALLOWED_USER_IDS: {item}")
    for item in allowed_chat_ids_str.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            chat_ids.add(int(item))
        except ValueError:
            raise ValueError(f"Invalid numeric ID in ALLOWED_CHAT_IDS: {item}")
    if not user_ids:
        raise ValueError("ALLOWED_USER_IDS is empty")
    if not chat_ids:
        raise ValueError("ALLOWED_CHAT_IDS is empty")
    return TelegramPrincipalProvider(user_ids, chat_ids)
