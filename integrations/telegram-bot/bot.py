#!/usr/bin/env python3
"""Telegram control bot foundation for UNIVERSAL-AI-TEAM.

This preserves the existing read-only OpenCode commands. Task execution is
intentionally disabled; no shell command is accepted or executed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ENV_FILE = Path(os.environ.get(
    "RUSTURISTO_TELEGRAM_ENV",
    "/root/.config/rusturisto/telegram.env",
))
OPENCODE_ENV_FILE = Path(os.environ.get(
    "OPENCODE_ENV_FILE",
    "/root/.config/opencode/server.env",
))
OPENCODE = os.environ.get("OPENCODE_URL", "http://127.0.0.1:4096").rstrip("/")
POLL_TIMEOUT = 25


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE pairs without printing values."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, read_env_file(ENV_FILE).get(name, default))


ADAPTER_URL = setting("ADAPTER_URL", "http://127.0.0.1:8765").rstrip("/")
ADAPTER_ENV_FILE = Path(os.environ.get("ADAPTER_ENV_FILE", "/root/.config/rusturisto/adapter.env"))
ADAPTER_SECRET = read_env_file(ADAPTER_ENV_FILE).get("ADAPTER_SECRET", os.environ.get("ADAPTER_SECRET", ""))


def parse_ids(value: str) -> set[int]:
    result: set[int] = set()
    for item in value.split(","):
        item = item.strip()
        if item:
            try:
                result.add(int(item))
            except ValueError:
                raise RuntimeError(f"Invalid numeric ID in {name_for_error(value)}")
    return result


def name_for_error(_value: str) -> str:
    return "Telegram allowlist"


TOKEN = setting("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_IDS = parse_ids(setting("ALLOWED_USER_IDS"))
ALLOWED_CHAT_IDS = parse_ids(setting("ALLOWED_CHAT_IDS"))
ENABLE_TASK_COMMAND = setting("ENABLE_TASK_COMMAND", "false").lower() == "true"
TG = f"https://api.telegram.org/bot{TOKEN}/"


def request_json(url: str, data: bytes | None = None, headers: dict[str, str] | None = None,
                 timeout: int = 40) -> Any:
    req = urllib.request.Request(
        url, data=data, headers={"Connection": "close", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def tg(method: str, params: dict[str, Any] | None = None, timeout: int = 40) -> Any:
    if not TOKEN:
        raise RuntimeError("Telegram token is not configured")
    body = urllib.parse.urlencode(params or {}).encode()
    result = request_json(TG + method, body, timeout=timeout)
    if not result.get("ok"):
        raise RuntimeError("Telegram API error")
    return result["result"]


def oc(path: str) -> Any:
    auth = read_env_file(OPENCODE_ENV_FILE)
    username = auth.get("OPENCODE_SERVER_USERNAME")
    password = auth.get("OPENCODE_SERVER_PASSWORD")
    if not username or not password:
        raise RuntimeError("OpenCode authentication is not configured")
    credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
    return request_json(
        OPENCODE + path,
        headers={"Authorization": "Basic " + credentials},
        timeout=20,
    )



def adapter_request(route: str, payload: dict[str, Any] | None = None) -> Any:
    if not ADAPTER_SECRET or len(ADAPTER_SECRET) < 32:
        raise RuntimeError("Host Adapter secret is not configured")
    body = json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    nonce = secrets.token_urlsafe(18)
    message = timestamp.encode() + b"." + nonce.encode() + b"." + body
    signature = hmac.new(ADAPTER_SECRET.encode(), message, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Adapter-Timestamp": timestamp,
        "X-Adapter-Nonce": nonce,
        "X-Adapter-Signature": signature,
    }
    return request_json(ADAPTER_URL + route, body, headers=headers, timeout=180)


def adapter_health() -> Any:
    return request_json(ADAPTER_URL + "/health", timeout=10)

def send(chat_id: int, text: str) -> None:
    tg("sendMessage", {"chat_id": chat_id, "text": text[:4000]})


def model_summary(data: Any) -> str:
    if not isinstance(data, dict):
        return "Неизвестный формат ответа OpenCode."
    lines = ["Модели OpenCode:"]
    for provider in data.get("all", []):
        if not isinstance(provider, dict):
            continue
        pid = str(provider.get("id", ""))
        pname = str(provider.get("name", pid))
        models = provider.get("models", {})
        if not isinstance(models, dict):
            continue
        active = [
            str(mid) for mid, model in models.items()
            if isinstance(model, dict) and model.get("status") == "active"
        ]
        if active:
            lines.append(f"\n{pname} ({pid})")
            lines.extend("• " + mid for mid in active[:20])
    return "\n".join(lines)[:3500] if len(lines) > 1 else (
        "Список моделей не распознан. Требуется отдельная проверка API."
    )


def agent_summary(data: Any) -> str:
    if not isinstance(data, list):
        return "Формат списка агентов изменился."
    lines = ["Агенты OpenCode:"]
    for agent in data[:30]:
        if not isinstance(agent, dict):
            continue
        name = agent.get("name", "без имени")
        mode = agent.get("mode", "")
        description = str(agent.get("description", ""))[:250]
        model = agent.get("model", {})
        model_text = ""
        if isinstance(model, dict):
            provider = model.get("providerID", "")
            model_id = model.get("modelID", "")
            if provider or model_id:
                model_text = f"\n  Модель: {provider}/{model_id}"
        lines.append(f"\n• {name} ({mode})\n  {description}{model_text}")
    return "\n".join(lines)[:3500]


def session_summary(data: Any) -> str:
    if not isinstance(data, list):
        return "Формат списка сессий изменился."
    lines = [f"Последние сессии (всего: {len(data)}):"]
    for item in data[:10]:
        if isinstance(item, dict):
            title = str(item.get("title") or "Без названия")[:100]
            sid = str(item.get("id") or "")
            lines.append(f"• {title}\n  ID: {sid[:32]}")
    if len(data) > 10:
        lines.append("\nПоказаны только первые 10.")
    return "\n".join(lines)[:3500]


def is_authorized(message: dict[str, Any]) -> bool:
    sender = message.get("from", {})
    chat = message.get("chat", {})
    return (
        chat.get("type") == "private"
        and isinstance(sender.get("id"), int)
        and sender["id"] in ALLOWED_USER_IDS
        and isinstance(chat.get("id"), int)
        and chat["id"] in ALLOWED_CHAT_IDS
    )


def help_text() -> str:
    return (
        "UNIVERSAL-AI-TEAM — Telegram control foundation\n\n"
        "/whoami — проверка доступа\n"
        "/health или /status — состояние OpenCode\n"
        "/models — модели\n"
        "/agents — агенты\n"
        "/sessions — последние сессии\n"
        "/new_session [метка] — создать тестовую сессию RUSTURISTO-C1\n"
        "/stage_explore <id> — read-only задание explore\n"
        "/stage_qa <id> — независимая QA-проверка\n"
        "/report <id> — результат тестовой задачи\n"
        "/evidence <id> — SHA-256 доказательств\n"
        "/abort <id> — запрос остановки тестовой сессии\n"
        "/task — отключена на этапе настройки"
    )


def handle(message: dict[str, Any]) -> None:
    if not is_authorized(message):
        return
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if not text:
        return
    command = text.split()[0].split("@")[0].lower()

    try:
        if command in ("/start", "/help"):
            send(chat_id, help_text())
        elif command == "/whoami":
            sender_id = message["from"]["id"]
            send(chat_id, f"Доступ разрешён. user_id: {sender_id}\nchat_id: {chat_id}\nРоль: admin")
        elif command in ("/health", "/status"):
            health = oc("/global/health")
            projects = oc("/project")
            sessions = oc("/session")
            try:
                adapter = adapter_health()
                adapter_state = "доступен" if adapter.get("adapter") == "ok" and adapter.get("opencode") == "ok" else "не готов"
            except Exception:
                adapter_state = "недоступен"
            send(
                chat_id,
                "OpenCode доступен.\n"
                f"Версия: {health.get('version', 'неизвестна')}\n"
                f"Проекты: {len(projects) if isinstance(projects, list) else 'получены'}\n"
                f"Сессии: {len(sessions) if isinstance(sessions, list) else 'получены'}\n"
                f"Host Adapter: {adapter_state}",
            )
        elif command == "/models":
            send(chat_id, model_summary(oc("/provider")))
        elif command == "/agents":
            send(chat_id, agent_summary(oc("/agent")))
        elif command == "/sessions":
            send(chat_id, session_summary(oc("/session")))
        elif command in ("/new_session", "/new-session"):
            label = text.partition(" ")[2].strip()[:60] or "telegram-staging"
            result = adapter_request("/sessions", {"project": "RUSTURISTO-C1", "label": label})
            send(chat_id, "Тестовая сессия создана.\n"
                 f"Проект: RUSTURISTO-C1\nID: {result.get('id', result.get('session_id', 'не получен'))}")
        elif command in ("/stage_explore", "/stage-explore"):
            parts = text.split()
            if len(parts) != 2:
                send(chat_id, "Формат: /stage_explore <session_id>")
            else:
                result = adapter_request("/stage-explore", {"session_id": parts[1]})
                send(chat_id, f"Задание explore отправлено.\nСессия: {result.get('session_id')}\nСтатус: {result.get('status')}")
        elif command in ("/stage_qa", "/stage-qa"):
            parts = text.split()
            if len(parts) != 2:
                send(chat_id, "Формат: /stage_qa <session_id>")
            else:
                result = adapter_request("/stage-qa", {"session_id": parts[1]})
                send(chat_id, f"Независимая QA-сессия создана.\nОсновная: {result.get('session_id')}\nQA: {result.get('qa_session_id')}\nСтатус: {result.get('status')}")
        elif command == "/report":
            parts = text.split()
            if len(parts) != 2:
                send(chat_id, "Формат: /report <session_id>")
            else:
                result = adapter_request("/report", {"session_id": parts[1]})
                metadata = {k: v for k, v in result.items() if k not in ("explore_result", "qa_result")}
                send(chat_id, "Отчёт тестовой задачи:\n" + json.dumps(metadata, ensure_ascii=False)[:1800])
                if result.get("explore_result"):
                    send(chat_id, "Результат explore:\n" + str(result["explore_result"])[:3000])
                if result.get("qa_result"):
                    send(chat_id, "Результат независимого QA:\n" + str(result["qa_result"])[:3000])
        elif command == "/evidence":
            parts = text.split()
            if len(parts) != 2:
                send(chat_id, "Формат: /evidence <session_id>")
            else:
                result = adapter_request("/evidence", {"session_id": parts[1]})
                send(chat_id, "Доказательства и SHA-256:\n" + json.dumps(result, ensure_ascii=False, indent=2)[:3500])
        elif command == "/abort":
            parts = text.split()
            if len(parts) != 2:
                send(chat_id, "Формат: /abort <session_id>")
            else:
                result = adapter_request("/abort", {"session_id": parts[1]})
                send(chat_id, json.dumps(result, ensure_ascii=False)[:1500])
        elif command == "/task":
            send(chat_id, "Команда /task выключена. Для разрешённого read-only испытания используй /new_session и /stage_explore.")
        else:
            send(chat_id, "Неизвестная команда. Напиши /help")
    except Exception as exc:
        print("Command error:", type(exc).__name__, flush=True)
        try:
            send(chat_id, "Ошибка запроса. Проверь доступность сервера и сети.")
        except Exception:
            pass


def main() -> None:
    if not TOKEN:
        raise RuntimeError("Telegram token is not configured")
    if not ALLOWED_USER_IDS or not ALLOWED_CHAT_IDS:
        raise RuntimeError("Telegram allowlists are empty; refusing to start")
    if ENABLE_TASK_COMMAND:
        print("WARNING: ENABLE_TASK_COMMAND=true is ignored; task execution is not implemented.", flush=True)
    print("UNIVERSAL-AI-TEAM Telegram bot starting; private allowlist enabled.", flush=True)
    info = tg("getWebhookInfo")
    if info.get("url"):
        raise RuntimeError("Webhook still configured; refusing to start polling")
    offset = None
    while True:
        try:
            params: dict[str, Any] = {"timeout": POLL_TIMEOUT}
            if offset is not None:
                params["offset"] = offset
            updates = tg("getUpdates", params, timeout=40)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message") or update.get("edited_message")
                if message:
                    handle(message)
        except KeyboardInterrupt:
            print("Stopping.", flush=True)
            break
        except Exception as exc:
            print("Polling error:", type(exc).__name__, flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
