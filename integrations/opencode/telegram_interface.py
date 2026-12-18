"""Интерфейс будущей интеграции OpenCode Dispatcher с Telegram.

Существующий bot.py НЕ изменяется. Модуль не выполняет сетевых запросов в
Telegram и не отправляет сообщений: вызывающий код обязан сам проверить
private-chat/user allowlist до вызова. Подтверждение одноразовое, с TTL и
привязкой к sha256 канонического плана; raw-план в gate не хранится.
"""
from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

DISPATCHER_PATH = Path(__file__).resolve().with_name("dispatcher.py")
_DISPATCHER_MODULE: Any | None = None

CALLBACK_PREFIX = "uatdisp:"
ACTION_CONFIRM = "confirm"
ACTION_CANCEL = "cancel"


class TelegramInterfaceError(Exception):
    """Ошибка Telegram-интерфейса диспетчера."""


class ConfirmationError(TelegramInterfaceError):
    """Ошибка подтверждения плана (токен, TTL, план, replay)."""


def _load_dispatcher() -> Any:
    """Загрузить dispatcher.py, переиспользуя уже импортированный модуль."""
    global _DISPATCHER_MODULE
    existing = sys.modules.get("dispatcher")
    if existing is not None:
        try:
            existing_file = Path(getattr(existing, "__file__", "")).resolve()
        except (OSError, ValueError, TypeError):
            existing_file = None
        if existing_file == DISPATCHER_PATH.resolve():
            _DISPATCHER_MODULE = existing
            return existing
    if _DISPATCHER_MODULE is not None:
        return _DISPATCHER_MODULE
    module_name = "dispatcher" if existing is None else "_uat_opencode_dispatcher"
    spec = importlib.util.spec_from_file_location(module_name, DISPATCHER_PATH)
    if spec is None or spec.loader is None:
        raise TelegramInterfaceError("Не удалось загрузить dispatcher.py.")
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(module_name)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        if previous is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous
        raise TelegramInterfaceError(
            f"Не удалось загрузить dispatcher.py: {type(exc).__name__}"
        ) from None
    _DISPATCHER_MODULE = module
    return module


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """Вернуть sha256 канонического JSON-представления плана."""
    if not isinstance(plan, dict):
        raise TelegramInterfaceError("План должен быть словарём.")
    try:
        canonical = json.dumps(
            plan,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError):
        raise TelegramInterfaceError("План не сериализуется в канонический JSON.") from None
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ConfirmationGate:
    """Одноразовые подтверждения с TTL и привязкой к хэшу плана."""

    def __init__(
        self,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.time,
        token_factory: Callable[[], str] | None = None,
    ) -> None:
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, (int, float))
            or ttl_seconds <= 0
        ):
            raise TelegramInterfaceError("ttl_seconds должен быть положительным числом.")
        if not callable(clock):
            raise TelegramInterfaceError("clock должен быть вызываемым.")
        if token_factory is not None and not callable(token_factory):
            raise TelegramInterfaceError("token_factory должен быть вызываемым.")
        self._ttl = float(ttl_seconds)
        self._clock = clock
        self._token_factory = token_factory or (lambda: secrets.token_urlsafe(24))
        self._entries: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def _purge_expired_locked(self, now: float) -> None:
        """Удалить истёкшие записи; вызывается под self._lock."""
        expired = [
            token
            for token, entry in self._entries.items()
            if entry["expires_at"] <= now
        ]
        for token in expired:
            self._entries.pop(token, None)

    def issue(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Выдать одноразовый токен, привязанный к хэшу плана."""
        plan_hash = canonical_plan_hash(plan)
        now = self._clock()
        with self._lock:
            self._purge_expired_locked(now)
            token: str | None = None
            for _ in range(10):
                candidate = self._token_factory()
                if not isinstance(candidate, str) or not candidate.strip():
                    raise TelegramInterfaceError(
                        "token_factory вернул пустой или некорректный токен."
                    )
                if candidate not in self._entries:
                    token = candidate
                    break
            if token is None:
                raise TelegramInterfaceError(
                    "Не удалось сгенерировать уникальный токен подтверждения."
                )
            expires_at = now + self._ttl
            self._entries[token] = {
                "plan_hash": plan_hash,
                "expires_at": expires_at,
                "issued_at": now,
                "used": False,
            }
        return {
            "token": token,
            "plan_hash": plan_hash,
            "expires_at": expires_at,
            "ttl_seconds": self._ttl,
        }

    def confirm(self, token: str, plan: dict[str, Any]) -> None:
        """Одноразово подтвердить план; при ошибке не раскрывать токен."""
        if not isinstance(token, str) or not token.strip():
            raise ConfirmationError("Токен подтверждения пуст или некорректен.")
        plan_hash = canonical_plan_hash(plan)
        with self._lock:
            entry = self._entries.get(token)
            if entry is None:
                raise ConfirmationError("Подтверждение не найдено или уже использовано.")
            if entry.get("used"):
                raise ConfirmationError("Подтверждение уже использовано (replay).")
            now = self._clock()
            if now >= entry["expires_at"]:
                self._entries.pop(token, None)
                raise ConfirmationError("Срок подтверждения истёк.")
            if not hmac.compare_digest(entry["plan_hash"], plan_hash):
                raise ConfirmationError("Подтверждение не соответствует плану.")
            entry["used"] = True

    def cancel(self, token: str) -> bool:
        """Отменить ожидающее подтверждение; запись остаётся used=True."""
        if not isinstance(token, str) or not token.strip():
            return False
        with self._lock:
            entry = self._entries.get(token)
            if entry is None or entry.get("used"):
                return False
            entry["used"] = True
            return True

    @staticmethod
    def parse_callback_data(data: Any) -> tuple[str | None, str | None]:
        """Разобрать callback_data формата uatdisp:<action>:<token>."""
        return _parse_callback_data(data)


def _parse_callback_data(data: Any) -> tuple[str | None, str | None]:
    if not isinstance(data, str) or not data.startswith(CALLBACK_PREFIX):
        return None, None
    rest = data[len(CALLBACK_PREFIX):]
    action, sep, token = rest.partition(":")
    if action not in (ACTION_CONFIRM, ACTION_CANCEL) or not sep or not token:
        return None, None
    return action, token


def parse_callback_data(data: Any) -> tuple[str | None, str | None]:
    """Модульная обёртка над разбором callback_data."""
    return _parse_callback_data(data)


def _limit_text(text: str, max_chars: int) -> str:
    """Ограничить текст max_chars с маркером обрезки (max_chars >= 1)."""
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise TelegramInterfaceError("max_chars должен быть положительным целым числом.")
    if not isinstance(text, str):
        text = str(text)
    if len(text) <= max_chars:
        return text
    keep = max(0, max_chars - 20)
    marker = "\n...[ОБРЕЗАНО]"
    limited = text[:keep] + marker
    if len(limited) > max_chars:
        limited = limited[:max_chars]
    return limited


def _join_values(values: Any, separator: str) -> str:
    """Склеить элементы списка/кортежа/множества в строку."""
    if isinstance(values, (list, tuple, set)):
        return separator.join(str(item) for item in values)
    return "" if values is None else str(values)


def format_preview_ru(
    plan: dict[str, Any],
    token_info: dict[str, Any] | None = None,
    max_chars: int = 3900,
) -> str:
    """Сформировать русский предпросмотр плана без токена подтверждения."""
    if not isinstance(plan, dict):
        raise TelegramInterfaceError("План должен быть словарём.")
    lines = [
        "🧭 Предпросмотр OpenCode Dispatcher",
        f"Task ID: {plan.get('task_id')}",
        f"Уровень: L{plan.get('level')} — {plan.get('level_name')}",
        f"Статус плана: {plan.get('status')}",
        f"Каталог проекта: {plan.get('directory')}",
        "Режим: READ_ONLY (изменения файлов и shell запрещены)",
        "Роли и бесплатные модели:",
    ]
    roles = plan.get("roles", [])
    if isinstance(roles, list):
        for item in roles:
            if not isinstance(item, dict):
                continue
            label = item.get("label", item.get("role", ""))
            role = item.get("role", "")
            agent = item.get("agent", "")
            model = item.get("model") or "нет модели"
            status = item.get("status", "")
            lines.append(f"• {label} ({role}) → {agent} / {model} [{status}]")
    if plan.get("skipped"):
        lines.append(
            "Пропущенные роли (не будут запущены): "
            + _join_values(plan.get("skipped"), ", ")
        )
    if plan.get("hold_reasons"):
        lines.append(
            "Причины HOLD: " + _join_values(plan.get("hold_reasons"), "; ")
        )
    if token_info:
        info = token_info if isinstance(token_info, dict) else {}
        try:
            expires_at = float(info.get("expires_at", 0.0))
        except (TypeError, ValueError):
            expires_at = 0.0
        try:
            ttl_seconds = float(info.get("ttl_seconds", 0.0))
        except (TypeError, ValueError):
            ttl_seconds = 0.0
        lines.append(
            f"Подтверждение одноразовое; действует до {expires_at:.0f} "
            f"(TTL {ttl_seconds:.0f} c). Сессии ещё не созданы."
        )
    else:
        lines.append("Сессии ещё не созданы.")
    return _limit_text("\n".join(lines), max_chars)


def format_result_ru(result: dict[str, Any], max_chars: int = 3900) -> str:
    """Сформировать русское представление результата dispatch_plan."""
    if not isinstance(result, dict):
        raise TelegramInterfaceError("Результат должен быть словарём.")
    lines = [
        "📋 Результат OpenCode Dispatcher",
        f"Task ID: {result.get('task_id')}",
        f"Статус: {result.get('status')}",
        f"Уровень: L{result.get('level')} — {result.get('level_name')}",
        "Родительская Lead-сессия: "
        + str(result.get("parent_session_id") or "не создана"),
        "Сессии специалистов:",
    ]
    sessions = result.get("sessions", [])
    if isinstance(sessions, list) and sessions:
        for item in sessions:
            if not isinstance(item, dict):
                continue
            label = item.get("label", item.get("role", ""))
            role = item.get("role", "")
            model = item.get("model") or "нет модели"
            session_id = item.get("session_id", "")
            status = item.get("status", "")
            suffix = " | ответ обрезан" if item.get("truncated") else ""
            lines.append(
                f"• {label} ({role}): {model} | session={session_id} | {status}{suffix}"
            )
    else:
        lines.append("• нет")
    lead_final = result.get("lead_final")
    if lead_final:
        lines.append("Итог Lead (фрагмент):")
        lines.append(str(lead_final)[:800])
    if result.get("error"):
        lines.append("Ошибка: " + str(result.get("error")))
    if result.get("skipped"):
        lines.append(
            "Пропущенные роли: " + _join_values(result.get("skipped"), ", ")
        )
    limitations = result.get("limitations")
    if limitations:
        lines.append("Ограничения:")
        if isinstance(limitations, (list, tuple)):
            for item in limitations:
                lines.append(str(item))
        else:
            lines.append(str(limitations))
    return _limit_text("\n".join(lines), max_chars)


class TelegramDispatchBridge:
    """Мост предпросмотра/подтверждения/dispatch без отправки в Telegram."""

    def __init__(
        self,
        dispatcher: Any,
        gate: ConfirmationGate | None = None,
        max_text_chars: int = 3900,
    ) -> None:
        if (
            dispatcher is None
            or not callable(getattr(dispatcher, "plan", None))
            or not callable(getattr(dispatcher, "dispatch_plan", None))
        ):
            raise TelegramInterfaceError(
                "dispatcher должен предоставлять plan и dispatch_plan."
            )
        if (
            isinstance(max_text_chars, bool)
            or not isinstance(max_text_chars, int)
            or max_text_chars <= 0
        ):
            raise TelegramInterfaceError(
                "max_text_chars должен быть положительным целым числом."
            )
        self._dispatcher = dispatcher
        self._gate = gate if gate is not None else ConfirmationGate()
        self._max_text_chars = max_text_chars

    def _payload(
        self,
        plan: dict[str, Any],
        token_info: dict[str, Any],
    ) -> dict[str, Any]:
        token = token_info["token"]
        return {
            "text": format_preview_ru(plan, token_info, self._max_text_chars),
            "plan": plan,
            "token": token,
            "plan_hash": token_info["plan_hash"],
            "expires_at": token_info["expires_at"],
            "ttl_seconds": token_info["ttl_seconds"],
            "callback_confirm": f"{CALLBACK_PREFIX}{ACTION_CONFIRM}:{token}",
            "callback_cancel": f"{CALLBACK_PREFIX}{ACTION_CANCEL}:{token}",
            "sessions_created": False,
        }

    def preview(
        self,
        task_id: str,
        prompt: str,
        directory: Any,
        allowed_directories: Any,
        requested_level: int | None = None,
        provider_data: Any = None,
        agents_data: Any = None,
    ) -> dict[str, Any]:
        """Построить план без создания сессий и выдать токен подтверждения."""
        dispatcher_mod = _load_dispatcher()
        if provider_data is not None and agents_data is not None:
            policy = getattr(self._dispatcher, "_policy", None)
            plan = dispatcher_mod.build_plan(
                task_id,
                prompt,
                directory,
                allowed_directories,
                provider_data,
                agents_data,
                policy,
                requested_level,
            )
        else:
            plan = self._dispatcher.plan(
                task_id, prompt, directory, allowed_directories, requested_level
            )
        token_info = self._gate.issue(plan)
        return self._payload(plan, token_info)

    def preview_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Выдать токен для уже готового плана без вызова dispatcher.plan."""
        if not isinstance(plan, dict):
            raise TelegramInterfaceError("План должен быть словарём.")
        dispatcher_mod = _load_dispatcher()
        policy = getattr(self._dispatcher, "_policy", None)
        if not isinstance(policy, dict):
            try:
                policy = dispatcher_mod._load_router().load_policy(
                    dispatcher_mod.POLICY_PATH
                )
            except Exception:
                raise TelegramInterfaceError(
                    "Не удалось загрузить политику маршрутизации."
                ) from None
        dispatcher_mod.validate_plan(
            plan,
            policy,
            anymodel_catalog_provider=getattr(
                self._dispatcher, "_load_anymodel_catalog", None
            ),
        )
        token_info = self._gate.issue(plan)
        return self._payload(plan, token_info)

    def confirm_and_dispatch(
        self,
        token: str,
        plan: dict[str, Any],
        allowed_directories: Any = None,
    ) -> dict[str, Any]:
        """Подтвердить план и выполнить dispatch_plan; при ошибке gate не звать."""
        if allowed_directories is None or isinstance(
            allowed_directories, (str, bytes)
        ):
            raise TelegramInterfaceError(
                "Список разрешённых директорий обязателен для подтверждения и запуска."
            )
        dispatcher_mod = _load_dispatcher()
        policy = getattr(self._dispatcher, "_policy", None)
        if not isinstance(policy, dict):
            try:
                policy = dispatcher_mod._load_router().load_policy(
                    dispatcher_mod.POLICY_PATH
                )
            except Exception:
                raise TelegramInterfaceError(
                    "Не удалось загрузить политику маршрутизации."
                ) from None
        dispatcher_mod.validate_plan(
            plan,
            policy,
            anymodel_catalog_provider=getattr(
                self._dispatcher, "_load_anymodel_catalog", None
            ),
        )
        self._gate.confirm(token, plan)
        return self._dispatcher.dispatch_plan(
            plan, allowed_directories=allowed_directories
        )

    def cancel(self, token: str) -> bool:
        """Отменить ожидающее подтверждение токена."""
        return self._gate.cancel(token)
