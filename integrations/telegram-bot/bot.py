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

from task_store import TaskStore
from router import build_route, format_route, load_policy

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
TASK_PROJECT_DIR = Path(setting("OPENCODE_TASK_PROJECT_DIR", "/root/UNIVERSAL-AI-TEAM-staging")).expanduser()
TASK_AGENT = setting("TELEGRAM_TASK_AGENT", "plan").strip() or "plan"

# Logical role catalogue; roles are not proof of configured executable agents.
TEAM_ROLES = {
    "lead": ("SOL 6.2 — Lead", "Руководит командой, разбивает задачу и собирает результат.", "3"),
    "coder": ("Coder", "Разрабатывает код, исправляет ошибки и готовит изменения.", "3"),
    "auditor": ("Auditor / QA", "Независимо проверяет код, тесты, безопасность и доказательства.", "3"),
    "researcher": ("Researcher", "Изучает документацию, рынок, конкурентов и технические решения.", "6"),
    "designer": ("Designer", "Создаёт интерфейсы, макеты, логотипы, баннеры и графику.", "6"),
    "manager": ("Project Manager", "Ведёт задачи, приоритеты, этапы, сроки и отчётность.", "6"),
    "architect": ("Architect", "Проектирует архитектуру, API, базы данных и компоненты.", "9"),
    "devops": ("DevOps", "Отвечает за CI/CD, окружения, мониторинг и безопасные релизы.", "9"),
    "security": ("Security", "Проводит аудит безопасности и проверяет границы доступа.", "9"),
    "marketing": ("Marketing", "Готовит стратегию продвижения и рекламные кампании.", "12"),
    "analyst": ("Analyst", "Анализирует метрики, продажи, расходы и эффективность.", "12"),
    "content": ("Content Manager", "Готовит публикации, SEO-материалы и контент-планы.", "12"),
}
TEAM_TIER_ROLE_IDS = {
    "3": ["lead", "coder", "auditor"],
    "6": ["lead", "coder", "auditor", "researcher", "designer", "manager"],
    "9": ["lead", "coder", "auditor", "researcher", "designer", "manager", "architect", "devops", "security"],
    "12": ["lead", "coder", "auditor", "researcher", "designer", "manager", "architect", "devops", "security", "marketing", "analyst", "content"],
}
TASK_STORE = TaskStore(setting("TASK_DB_PATH", "/root/.local/state/universal-ai-team/tasks.sqlite3"))
TG = f"https://api.telegram.org/bot{TOKEN}/"


def request_json(url: str, data: bytes | None = None, headers: dict[str, str] | None = None,
                 timeout: int = 40) -> Any:
    req = urllib.request.Request(
        url, data=data, headers={"Connection": "close", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def tg(method: str, params: dict[str, Any] | None = None, timeout: int = 40) -> Any:
    if not TOKEN:
        raise RuntimeError("Telegram token is not configured")
    form = {
        key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
        for key, value in (params or {}).items()
    }
    body = urllib.parse.urlencode(form).encode()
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



def oc_post(path: str, payload: dict[str, Any]) -> Any:
    auth = read_env_file(OPENCODE_ENV_FILE)
    username = auth.get("OPENCODE_SERVER_USERNAME")
    password = auth.get("OPENCODE_SERVER_PASSWORD")
    if not username or not password:
        raise RuntimeError("OpenCode authentication is not configured")
    credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
    body = json.dumps(payload, ensure_ascii=False).encode()
    return request_json(
        OPENCODE + path, body,
        headers={"Authorization": "Basic " + credentials, "Content-Type": "application/json"},
        timeout=300,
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


def agent_detail_summary(data: Any, agent_name: str) -> str:
    if not isinstance(data, list):
        return "Формат списка агентов изменился."
    matches = [
        item for item in data
        if isinstance(item, dict)
        and str(item.get("name", "")).lower() == agent_name.lower()
    ]
    if not matches:
        return f"Агент {agent_name} не найден в текущей конфигурации OpenCode."
    return agent_summary(matches)


def panel_error_detail(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}: сервер отклонил запрос."
    if isinstance(exc, urllib.error.URLError):
        return "Сетевая ошибка при обращении к OpenCode."
    if isinstance(exc, TimeoutError):
        return "Истекло время ожидания ответа OpenCode."
    if isinstance(exc, RuntimeError):
        return str(exc)[:180]
    return f"Неожиданная ошибка ({type(exc).__name__})."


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
        "/team — состав команды (12 ИИ)\n"
        "/team3, /team6, /team9, /team12 — состав команды\n"
        "/role <код> — описание роли, например /role coder\n"
        "/panel — открыть inline-панель\n"
        "/task [текст] — отправить задачу Lead (режим планирования)\n"
        "/tasks — история задач\n"
        "/task_result <id> — повторно получить сохранённый ответ"
    )


def _extract_opencode_text(result: Any) -> str:
    if isinstance(result, dict):
        parts = result.get("parts")
        if isinstance(parts, list):
            chunks = [
                str(part.get("text", "")) for part in parts
                if isinstance(part, dict) and part.get("type") == "text" and part.get("text")
            ]
            if chunks:
                return "\n".join(chunks).strip()
        for key in ("text", "response", "content"):
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _send_long(chat_id: int, text: str) -> None:
    text = text or "OpenCode вернул пустой текстовый ответ."
    for offset in range(0, len(text), 3500):
        send(chat_id, text[offset:offset + 3500])


def _submit_task(chat_id: int, user_id: int, prompt: str) -> None:
    prompt = prompt.strip()
    if not prompt:
        send(chat_id, "Опиши задачу следующим сообщением после /task.")
        return
    if len(prompt) > 6000:
        send(chat_id, "Слишком длинная задача. Максимум 6000 символов.")
        return
    task_id = TASK_STORE.create(chat_id, user_id, str(TASK_PROJECT_DIR), prompt)
    send(chat_id, f"🟡 Задача {task_id} принята и сохранена. Запускаю Lead в режиме планирования.")
    try:
        project_dir = TASK_PROJECT_DIR.resolve(strict=True)
        if not project_dir.is_dir():
            raise RuntimeError("Разрешённая рабочая директория недоступна.")
        agents = oc("/agent")
        if not isinstance(agents, list) or not any(
            isinstance(agent, dict) and str(agent.get("name", "")).lower() == TASK_AGENT.lower()
            for agent in agents
        ):
            raise RuntimeError(f"Агент {TASK_AGENT} не найден в OpenCode.")
        provider_data = oc("/provider")
        route = build_route(prompt, provider_data, load_policy())
        route_text = format_route(route)
        send(chat_id, route_text)
        TASK_STORE.update(task_id, status="RUNNING")
        session = oc_post(
            "/session?" + urllib.parse.urlencode({"directory": str(project_dir)}),
            {"title": f"Telegram {task_id}"},
        )
        session_id = session.get("id") if isinstance(session, dict) else None
        if not isinstance(session_id, str) or not session_id:
            raise RuntimeError("OpenCode не вернул ID сессии.")
        TASK_STORE.update(task_id, status="RUNNING", session_id=session_id)
        instruction = (
            "Это задача из Telegram в режиме PLAN ONLY. Проведи анализ и подготовь план. "
            "Не изменяй, не создавай, не удаляй и не перемещай файлы; не запускай "
            "изменяющие команды, git write-операции или deployment. Если требуется действие, "
            "только опиши его и запроси отдельное подтверждение владельца.\n\n"
            "АВТОМАТИЧЕСКИЙ МАРШРУТ РОЛЕЙ И МОДЕЛЕЙ (сформирован локальным router.py):\n"
            + route_text + "\n\n"
            "Используй этот маршрут как ограниченную рекомендацию Lead. Не утверждай, что "
            "специалисты реально запущены или что выбранные модели уже вызваны. Если для роли "
            "нет активной модели, укажи HOLD. Не запускай платные модели и не выполняй "
            "изменения файлов/команд. Верни уточнённый состав команды, обоснование уровня, "
            "план handoff и критерии независимой проверки.\n\n"
            "ЗАДАЧА ПОЛЬЗОВАТЕЛЯ:\n" + prompt
        )
        # OpenCode 1.19.6 accepts the agent selector on the message payload.
        # Some builds return an empty synchronous body with an explicit agent;
        # in that case read the persisted session transcript as the fallback.
        session_path = "/session/" + urllib.parse.quote(session_id, safe="")
        result = oc_post(
            session_path + "/message",
            {"agent": TASK_AGENT, "parts": [{"type": "text", "text": instruction}]},
        )
        response = _extract_opencode_text(result)
        if not response:
            messages = oc(session_path + "/message?limit=20")
            if isinstance(messages, list):
                for item in reversed(messages):
                    if not isinstance(item, dict):
                        continue
                    info = item.get("info", {})
                    if isinstance(info, dict) and info.get("role") == "assistant":
                        response = _extract_opencode_text(item)
                        if response:
                            break
        if not response:
            raise RuntimeError("OpenCode завершил запрос, но текстовый ответ не найден в истории сессии.")
        full_response = route_text + "\n\nОТВЕТ LEAD (PLAN ONLY):\n" + response
        TASK_STORE.update(task_id, status="DONE", response=full_response)
        send(chat_id, f"🟢 Задача {task_id}: маршрутизация рассчитана, план Lead сохранён. Исполнение не запускалось.")
        _send_long(chat_id, full_response)
        send(chat_id, f"Полный ответ можно повторно получить: /task_result {task_id}")
    except Exception as exc:
        error = panel_error_detail(exc)
        TASK_STORE.update(task_id, status="BLOCKED", error=error)
        send(chat_id, f"🔴 Задача {task_id} заблокирована. Причина: {error}\nЗапись сохранена; смотри /tasks.")


def team_summary(tier: str) -> str:
    tier = tier if tier in TEAM_TIER_ROLE_IDS else "12"
    lines = [f"🤖 Команда из {tier} ИИ", "", "Роли и ответственность:"]
    for index, role_id in enumerate(TEAM_TIER_ROLE_IDS[tier], 1):
        name, purpose, _minimum = TEAM_ROLES[role_id]
        lines.append(f"{index}. {name} — {purpose}")
    lines.extend(["", "Важно: это каталог целевых ролей. Он не подтверждает, что все агенты OpenCode или маршруты моделей уже настроены.", "Текущий приём задач остаётся в режиме PLAN ONLY."])
    return "\n".join(lines)[:3500]


def _format_tasks(chat_id: int) -> str:
    rows = TASK_STORE.list_for_chat(chat_id, 10)
    if not rows:
        return "Сохранённых задач пока нет."
    lines = ["Последние задачи:"]
    for item in rows:
        lines.append(f"• {item['task_id']} — {item['status']} — {item['created_at'][:19]}")
    return "\n".join(lines)


def handle(message: dict[str, Any]) -> None:
    if not is_authorized(message):
        return
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if not text:
        return
    if _panel_handle_text(message):
        return
    command = text.split()[0].split("@")[0].lower()
    if command == "/panel":
        PANEL_INPUT.discard(chat_id)
        PANEL_STACKS[chat_id] = ["mn"]
        try:
            _panel_send(chat_id, message["from"]["id"], "mn")
        except Exception as exc:
            print("Panel open error:", type(exc).__name__, flush=True)
        return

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
        elif command in ("/team", "/team3", "/team6", "/team9", "/team12"):
            tier = command.removeprefix("/team") or "12"
            send(chat_id, team_summary(tier))
        elif command == "/role":
            parts = text.split(maxsplit=1)
            role_id = parts[1].strip().lower() if len(parts) == 2 else ""
            role = TEAM_ROLES.get(role_id)
            if role:
                send(chat_id, f"👤 {role[0]}\n\n{role[1]}\n\nВходит в команду от {role[2]} ИИ.\nСтатус: роль в каталоге; наличие отдельного агента и маршрута модели требует проверки.")
            else:
                send(chat_id, "Укажи код роли: " + ", ".join(TEAM_ROLES))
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
            prompt = text.partition(" ")[2].strip()
            if prompt:
                _submit_task(chat_id, message["from"]["id"], prompt)
            else:
                PANEL_INPUT.add(chat_id)
                send(chat_id, "Опиши задачу следующим сообщением. Lead выполнит только анализ и планирование без изменений файлов.")
        elif command == "/tasks":
            send(chat_id, _format_tasks(chat_id))
        elif command == "/task_result":
            parts = text.split(maxsplit=1)
            if len(parts) != 2:
                send(chat_id, "Формат: /task_result <task_id>")
            else:
                item = TASK_STORE.get(parts[1], chat_id)
                if not item:
                    send(chat_id, "Задача не найдена в истории этого чата.")
                elif item.get("response"):
                    _send_long(chat_id, item["response"])
                else:
                    send(chat_id, f"Статус: {item['status']}\nОшибка: {item.get('error') or 'ответ пока отсутствует'}")
        else:
            if text.startswith("/"):
                send(chat_id, "Неизвестная команда. Напиши /help")
            else:
                _submit_task(chat_id, message["from"]["id"], text)
    except Exception as exc:
        print("Command error:", type(exc).__name__, flush=True)
        try:
            send(chat_id, "Ошибка запроса. Проверь доступность сервера и сети.")
        except Exception:
            pass



# ---------------------------------------------------------------------------
# Inline control panel (read-only Phase 1–2; execution remains adapter-gated).
# ---------------------------------------------------------------------------
PANEL_TOKENS: dict[str, dict[str, Any]] = {}
PANEL_STACKS: dict[int, list[str]] = {}
PANEL_INPUT: set[int] = set()
PANEL_DRAFTS: dict[int, str] = {}
PANEL_RATE: dict[int, list[float]] = {}
PANEL_TOKEN_TTL = 300
PANEL_RATE_LIMIT = 20


def _panel_authorized(user_id: Any, chat: dict[str, Any]) -> bool:
    return (
        isinstance(user_id, int)
        and user_id in ALLOWED_USER_IDS
        and chat.get("type") == "private"
        and isinstance(chat.get("id"), int)
        and chat["id"] in ALLOWED_CHAT_IDS
    )


def _panel_token(user_id: int, chat_id: int, action: str) -> str:
    now = time.time()
    for key in [k for k, v in PANEL_TOKENS.items() if v["expires"] <= now]:
        PANEL_TOKENS.pop(key, None)
    token = secrets.token_urlsafe(7)
    PANEL_TOKENS[token] = {
        "user": user_id, "chat": chat_id, "action": action,
        "expires": now + PANEL_TOKEN_TTL, "used": False,
    }
    return token


def _panel_button(label: str, user_id: int, chat_id: int, action: str) -> dict[str, str]:
    token = _panel_token(user_id, chat_id, action)
    return {"text": label, "callback_data": "uat:" + token}


def _panel_nav(rows: list[list[dict[str, str]]], screen: str,
               user_id: int, chat_id: int) -> list[list[dict[str, str]]]:
    nav = []
    if screen != "mn":
        nav.append(_panel_button("⬅️ Назад", user_id, chat_id, "back"))
    nav.append(_panel_button("🔄 Обновить", user_id, chat_id, "refresh:" + screen))
    rows.append(nav)
    return rows


def _panel_render(screen: str, user_id: int, chat_id: int) -> tuple[str, list[list[dict[str, str]]]]:
    rows: list[list[dict[str, str]]] = []
    try:
        if screen == "mn":
            title = "🤖 UNIVERSAL-AI-TEAM\nПанель управления\n\nВыберите раздел:"
            rows = [
                [_panel_button("📊 Статус системы", user_id, chat_id, "open:st")],
                [_panel_button("👥 Команда и модели", user_id, chat_id, "open:tm")],
                [_panel_button("🧵 Активные сессии", user_id, chat_id, "open:ss")],
                [_panel_button("🆕 Новая задача", user_id, chat_id, "open:nw")],
                [_panel_button("🎨 Дизайнер", user_id, chat_id, "open:ds")],
                [_panel_button("📄 Отчёты и результаты", user_id, chat_id, "open:rp")],
                [_panel_button("🧪 Проверка QA", user_id, chat_id, "open:qa")],
            ]
        elif screen == "st":
            health = oc("/global/health")
            sessions = oc("/session")
            version = health.get("version", "неизвестна") if isinstance(health, dict) else "неизвестна"
            rows = []
            title = ("📊 Статус системы\n\n"
                     "OpenCode: 🟢 доступен\n"
                     f"Версия: {version}\n"
                     f"Сессии: {len(sessions) if isinstance(sessions, list) else 'н/д'}\n"
                     "Telegram: 🟢 панель активна\n"
                     "Режим исполнения: 🔒 read-only")
        elif screen == "tm":
            agents = oc("/agent")
            providers = oc("/provider")
            title = ("👥 Команда ИИ\n\nВыберите размер команды:"
                     "\n3 ИИ — ядро разработки и проверки"
                     "\n6 ИИ — исследования, дизайн и управление"
                     "\n9 ИИ — архитектура, DevOps и безопасность"
                     "\n12 ИИ — маркетинг, аналитика и контент"
                     f"\n\nФактические агенты OpenCode: {len(agents) if isinstance(agents, list) else 'н/д'}"
                     "\n\n" + model_summary(providers)[:900])
            rows = [
                [_panel_button("👥 Команда 3 ИИ", user_id, chat_id, "open:t3"),
                 _panel_button("👥 Команда 6 ИИ", user_id, chat_id, "open:t6")],
                [_panel_button("👥 Команда 9 ИИ", user_id, chat_id, "open:t9"),
                 _panel_button("👥 Команда 12 ИИ", user_id, chat_id, "open:t12")],
            ]
        elif screen in {"t3", "t6", "t9", "t12"}:
            tier = screen[1:]
            title = team_summary(tier)
            rows = [[_panel_button("ℹ️ " + TEAM_ROLES[rid][0], user_id, chat_id, "open:role_" + rid)]
                    for rid in TEAM_TIER_ROLE_IDS[tier]]
        elif screen.startswith("role_") and screen[5:] in TEAM_ROLES:
            role = TEAM_ROLES[screen[5:]]
            title = (f"👤 {role[0]}\n\n{role[1]}\n\n"
                     f"Входит в команду от {role[2]} ИИ.\n"
                     "Статус: описание роли; отдельный агент и маршрут модели требуют настройки.")
        elif screen == "ss":
            sessions = oc("/session")
            title = "🧵 Активные сессии\n\n" + session_summary(sessions)
        elif screen == "nw":
            PANEL_INPUT.add(chat_id)
            title = ("🆕 Новая задача\n\n"
                     "Отправьте следующим сообщением описание задачи.\n"
                     "Пока доступен только приём черновика: Host Adapter не предоставляет "
                     "разрешённый запуск изменяющего Coder.")
        elif screen == "ds":
            agents = oc("/agent")
            title = ("🎨 Дизайнер — конфигурация OpenCode\n\n"
                     + agent_detail_summary(agents, "designer")
                     + "\n\nИсточник: OpenCode /agent. Это профиль агента, "
                     "не отчёт о выполненных дизайн-задачах.")
        elif screen == "rp":
            sessions = oc("/session")
            title = ("📄 Отчёты и результаты\n\n"
                     "Доступная фактическая активность OpenCode:\n"
                     + session_summary(sessions)
                     + "\n\nОтдельный источник формальных отчётов и артефактов "
                     "в текущей интеграции не подключён.")
        elif screen == "qa":
            agents = oc("/agent")
            sessions = oc("/session")
            title = ("🧪 Проверка QA — конфигурация и активность\n\n"
                     + agent_detail_summary(agents, "qa")
                     + "\n\nПоследние сессии OpenCode (не помечены как QA-прогоны):\n"
                     + session_summary(sessions)
                     + "\n\nВердикты и история QA-прогонов отдельным API "
                     "пока не предоставляются; новые проверки не запускаются.")
        else:
            screen = "mn"
            title, rows = _panel_render(screen, user_id, chat_id)
    except Exception as exc:
        print("Panel render error:", type(exc).__name__, flush=True)
        title = "⚠️ Не удалось загрузить данные.\nПричина: " + panel_error_detail(exc)
    return title[:3900], _panel_nav(rows, screen, user_id, chat_id)


def _panel_send(chat_id: int, user_id: int, screen: str = "mn", message_id: int | None = None) -> None:
    text, keyboard = _panel_render(screen, user_id, chat_id)
    markup = json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False)
    if message_id is None:
        tg("sendMessage", {"chat_id": chat_id, "text": text, "reply_markup": markup})
    else:
        tg("editMessageText", {
            "chat_id": chat_id, "message_id": message_id,
            "text": text, "reply_markup": markup,
        })


def _panel_answer(query_id: str, text: str = "") -> None:
    try:
        params: dict[str, Any] = {"callback_query_id": query_id}
        if text:
            params["text"] = text[:180]
        tg("answerCallbackQuery", params, timeout=10)
    except Exception as exc:
        print("Callback acknowledgement error:", type(exc).__name__, flush=True)


def handle_callback(query: dict[str, Any]) -> None:
    # Acknowledge immediately so Telegram never leaves the button spinner active
    # while authorization, token validation, or screen rendering is running.
    query_id = query.get("id", "")
    if query_id:
        _panel_answer(query_id)
    print("Telegram callback received.", flush=True)

    message = query.get("message") or {}
    chat = message.get("chat") or {}
    sender = query.get("from") or {}
    user_id, chat_id = sender.get("id"), chat.get("id")
    if not _panel_authorized(user_id, chat):
        return
    now = time.time()
    recent = [t for t in PANEL_RATE.get(user_id, []) if now - t < 60]
    if len(recent) >= PANEL_RATE_LIMIT:
        PANEL_RATE[user_id] = recent
        return
    recent.append(now)
    PANEL_RATE[user_id] = recent

    data = str(query.get("data", ""))
    if not data.startswith("uat:"):
        return
    token = data[4:]
    entry = PANEL_TOKENS.get(token)
    if not entry or entry["expires"] <= now or entry["used"]:
        try:
            stack = PANEL_STACKS.get(chat_id, ["mn"])
            _panel_send(chat_id, user_id, stack[-1], message.get("message_id"))
        except Exception:
            pass
        return
    if entry["user"] != user_id or entry["chat"] != chat_id:
        return
    entry["used"] = True
    action = entry["action"]
    stack = PANEL_STACKS.setdefault(chat_id, ["mn"])

    try:
        if action.startswith("open:"):
            screen = action.split(":", 1)[1]
            if screen not in {"st", "tm", "ss", "nw", "ds", "rp", "qa", "t3", "t6", "t9", "t12", "role_lead", "role_coder", "role_auditor", "role_researcher", "role_designer", "role_manager", "role_architect", "role_devops", "role_security", "role_marketing", "role_analyst", "role_content"}:
                screen = "mn"
            if stack[-1] != screen:
                if len(stack) >= 10:
                    stack.pop(1)
                stack.append(screen)
        elif action == "back":
            if len(stack) > 1:
                stack.pop()
            screen = stack[-1]
            if screen != "nw":
                PANEL_INPUT.discard(chat_id)
        elif action.startswith("refresh:"):
            screen = action.split(":", 1)[1]
            if screen not in {"mn", "st", "tm", "ss", "nw", "ds", "rp", "qa", "t3", "t6", "t9", "t12", "role_lead", "role_coder", "role_auditor", "role_researcher", "role_designer", "role_manager", "role_architect", "role_devops", "role_security", "role_marketing", "role_analyst", "role_content"}:
                screen = stack[-1]
        else:
            screen = stack[-1]
        _panel_send(chat_id, user_id, screen, message.get("message_id"))
    except Exception as exc:
        print("Panel callback error:", type(exc).__name__, flush=True)


def _panel_handle_text(message: dict[str, Any]) -> bool:
    if not is_authorized(message):
        return False
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if chat_id not in PANEL_INPUT or not text or text.startswith("/"):
        return False
    PANEL_INPUT.discard(chat_id)
    PANEL_DRAFTS[chat_id] = text[:6000]
    _submit_task(chat_id, message["from"]["id"], PANEL_DRAFTS.pop(chat_id))
    return True


def main() -> None:
    if not TOKEN:
        raise RuntimeError("Telegram token is not configured")
    if not ALLOWED_USER_IDS or not ALLOWED_CHAT_IDS:
        raise RuntimeError("Telegram allowlists are empty; refusing to start")
    print("UNIVERSAL-AI-TEAM Telegram bot starting; private allowlist enabled.", flush=True)
    info = tg("getWebhookInfo")
    if info.get("url"):
        raise RuntimeError("Webhook still configured; refusing to start polling")
    offset = None
    while True:
        try:
            params: dict[str, Any] = {"timeout": POLL_TIMEOUT, "allowed_updates": ["message", "callback_query"]}
            if offset is not None:
                params["offset"] = offset
            updates = tg("getUpdates", params, timeout=40)
            for update in updates:
                offset = update["update_id"] + 1
                callback = update.get("callback_query")
                if callback:
                    handle_callback(callback)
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
