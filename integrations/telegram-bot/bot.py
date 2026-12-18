#!/usr/bin/env python3
"""Telegram control bot foundation for UNIVERSAL-AI-TEAM.

Runtime inspection goes exclusively through the Host Adapter runtime
endpoints. Task intake is queued through UATTaskService; execution remains
disabled and no shell command is accepted or executed.
"""
from __future__ import annotations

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

from principal_provider import TelegramPrincipalProvider
from host_adapter_policy import build_policy_from_env
from uat_task_service import UATTaskService

ENV_FILE = Path(os.environ.get(
    "RUSTURISTO_TELEGRAM_ENV",
    "/root/.config/rusturisto/telegram.env",
))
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
DEFAULT_REGISTRY_PATH = str(
    Path(__file__).resolve().parents[2] / "registry" / "projects"
)

# UAT Task Service — central orchestration for task intake.
TASK_STORE = TaskStore(setting("TASK_DB_PATH", "/root/.local/state/universal-ai-team/tasks.sqlite3"))
PRINCIPAL_PROVIDER = (
    TelegramPrincipalProvider(ALLOWED_USER_IDS, ALLOWED_CHAT_IDS)
    if ALLOWED_USER_IDS and ALLOWED_CHAT_IDS
    else None
)
HOST_ADAPTER_POLICY = build_policy_from_env({
    "UAT_REGISTRY_PATH": setting("UAT_REGISTRY_PATH", DEFAULT_REGISTRY_PATH),
    "UAT_ALLOWED_PATHS": setting("UAT_ALLOWED_PATHS", ""),
    "UAT_EXECUTION_ENABLED": setting("UAT_EXECUTION_ENABLED", "false"),
    "UAT_STRICT_CONTAINMENT": setting("UAT_STRICT_CONTAINMENT", "true"),
})
# Per-chat selected project ID. No default project is chosen automatically.
ACTIVE_PROJECTS: dict[int, str] = {}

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


def build_task_service(message: dict[str, Any]) -> UATTaskService:
    """Build a UATTaskService bound to the authenticated Telegram message."""
    return UATTaskService(
        store=TASK_STORE,
        executor=None,  # No approved execution backend is configured.
        principal_provider=lambda: PRINCIPAL_PROVIDER.from_message(message),
        project_policy=HOST_ADAPTER_POLICY,
    )


def runtime_health() -> Any:
    return adapter_request("/runtime-health", {})


def runtime_projects() -> Any:
    return adapter_request("/runtime-projects", {})


def runtime_models() -> Any:
    return adapter_request("/runtime-models", {})


def runtime_agents() -> Any:
    return adapter_request("/runtime-agents", {})


def runtime_sessions() -> Any:
    return adapter_request("/runtime-sessions", {})


def send(chat_id: int, text: str) -> None:
    tg("sendMessage", {"chat_id": chat_id, "text": text[:4000]})


def model_summary(data: Any) -> str:
    if not isinstance(data, dict):
        return "Неизвестный формат ответа runtime."
    lines = ["Модели runtime:"]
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
    lines = ["Агенты runtime:"]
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
        return f"Агент {agent_name} не найден в текущей конфигурации runtime."
    return agent_summary(matches)


def panel_error_detail(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}: сервер отклонил запрос."
    if isinstance(exc, urllib.error.URLError):
        return "Сетевая ошибка при обращении к runtime."
    if isinstance(exc, TimeoutError):
        return "Истекло время ожидания ответа runtime."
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
        "/health или /status — состояние runtime через Host Adapter\n"
        "/models — модели runtime\n"
        "/agents — агенты runtime\n"
        "/sessions — последние сессии runtime\n"
        "/projects — проекты из реестра\n"
        "/project [id] — показать или выбрать проект для задач\n"
        "/new_session [метка] — создать тестовую сессию в выбранном проекте\n"
        "/stage_explore <id> — read-only задание explore\n"
        "/stage_qa <id> — независимая QA-проверка\n"
        "/report <id> — результат тестовой задачи\n"
        "/evidence <id> — SHA-256 доказательств\n"
        "/abort <id> — запрос остановки тестовой сессии\n"
        "/team — состав команды (12 ИИ)\n"
        "/team3, /team6, /team9, /team12 — состав команды\n"
        "/role <код> — описание роли, например /role coder\n"
        "/panel — открыть inline-панель\n"
        "/task [текст] — поставить задачу в очередь для локального worker\n"
        "/tasks — история задач\n"
        "/worker — heartbeat и состояние локального worker\n"
        "/task_result <id> — сохранённый результат задачи"
    )


def _send_long(chat_id: int, text: str) -> None:
    text = text or "Runtime вернул пустой текстовый ответ."
    for offset in range(0, len(text), 3500):
        send(chat_id, text[offset:offset + 3500])


def _submit_task(message: dict[str, Any], prompt: str) -> None:
    chat_id = message["chat"]["id"]
    prompt = prompt.strip()
    if not prompt:
        send(chat_id, "Опиши задачу следующим сообщением после /task.")
        return
    if len(prompt) > 6000:
        send(chat_id, "Слишком длинная задача. Максимум 6000 символов.")
        return
    project_id = ACTIVE_PROJECTS.get(chat_id)
    if not project_id:
        send(chat_id, "Сначала выбери проект: /project <project_id> (список: /projects).")
        return
    project_dir = HOST_ADAPTER_POLICY.find_project_dir(project_id)
    if not project_dir:
        send(
            chat_id,
            f"Проект {project_id} недоступен: нет локального worktree "
            "или запись отсутствует в реестре.",
        )
        return
    try:
        service = build_task_service(message)
        task_id = service.create_task(project_dir, prompt)
    except Exception as exc:
        send(chat_id, "🔴 Не удалось сохранить задачу. Причина: " + panel_error_detail(exc))
        return
    route_text = None
    try:
        route = build_route(prompt, runtime_models(), load_policy())
        route_text = format_route(route)
    except Exception:
        route_text = None
    if route_text:
        send(chat_id, route_text)
    else:
        send(chat_id, "Предпросмотр маршрута недоступен: runtime не вернул данные о моделях.")
    send(
        chat_id,
        f"🟡 Задача {task_id} сохранена в очередь (QUEUED). Worker обработает её, если включён и запущен.\n"
        "Исполнение не запускалось Telegram-процессом: он только сохраняет задачу. Отдельный локальный worker обработает её, только если его профиль и доступ к worktree отдельно настроены и worker запущен.",
    )


def team_summary(tier: str) -> str:
    tier = tier if tier in TEAM_TIER_ROLE_IDS else "12"
    lines = [f"🤖 Команда из {tier} ИИ", "", "Роли и ответственность:"]
    for index, role_id in enumerate(TEAM_TIER_ROLE_IDS[tier], 1):
        name, purpose, _minimum = TEAM_ROLES[role_id]
        lines.append(f"{index}. {name} — {purpose}")
    lines.extend(["", "Важно: это каталог целевых ролей. Он не подтверждает, что все агенты runtime или маршруты моделей уже настроены.", "Задачи выполняются локальным worker только если он отдельно включён и запущен."])
    return "\n".join(lines)[:3500]


def _format_tasks(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "Сохранённых задач пока нет."
    lines = ["Последние задачи:"]
    for item in rows:
        created = str(item.get("created_at") or "")[:19]
        lines.append(f"• {item['task_id']} — {item['status']} — {created}")
    return "\n".join(lines)


def _format_projects(chat_id: int) -> str:
    try:
        projects = HOST_ADAPTER_POLICY.list_projects()
    except Exception as exc:
        return "Не удалось прочитать реестр проектов: " + panel_error_detail(exc)
    if not projects:
        return "В реестре нет проектов."
    current = ACTIVE_PROJECTS.get(chat_id)
    lines = ["Проекты в реестре:"]
    for item in projects:
        marker = " ← выбран" if item["project_id"] == current else ""
        worktree = "worktree: есть" if item.get("worktree_available") else "worktree: нет"
        lines.append(
            f"• {item['project_id']} — {item.get('display_name')} — "
            f"{item.get('status')}/{item.get('verification_status')} — {worktree}{marker}"
        )
    lines.append("\nВыбор: /project <project_id>")
    return "\n".join(lines)[:3500]


def _select_project(chat_id: int, project_id: str) -> None:
    if not project_id:
        send(chat_id, "Формат: /project <project_id>")
        return
    try:
        known = {item["project_id"]: item for item in HOST_ADAPTER_POLICY.list_projects()}
    except Exception as exc:
        send(chat_id, "Не удалось прочитать реестр проектов: " + panel_error_detail(exc))
        return
    meta = known.get(project_id)
    project_dir = HOST_ADAPTER_POLICY.find_project_dir(project_id) if meta else None
    if meta is None or project_dir is None or not meta.get("worktree_available"):
        send(
            chat_id,
            f"Проект {project_id} не найден или не имеет доступного локального "
            "worktree. Используй /projects.",
        )
        return
    ACTIVE_PROJECTS[chat_id] = project_id
    send(chat_id, f"✅ Выбран проект: {project_id} ({meta.get('display_name')}).")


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
            try:
                health = runtime_health()
                projects = runtime_projects()
                sessions = runtime_sessions()
            except Exception as exc:
                send(
                    chat_id,
                    "Host Adapter / runtime недоступен. Причина: "
                    + panel_error_detail(exc),
                )
            else:
                runtime_ok = isinstance(health, dict) and bool(health)
                version = (
                    health.get("version", "неизвестна")
                    if isinstance(health, dict)
                    else "неизвестна"
                )
                send(
                    chat_id,
                    "Host Adapter / runtime: "
                    + ("доступен через подписанные runtime-маршруты" if runtime_ok else "не готов")
                    + "\n"
                    f"Версия: {version}\n"
                    f"Проекты: {len(projects) if isinstance(projects, list) else 'получены'}\n"
                    f"Сессии: {len(sessions) if isinstance(sessions, list) else 'получены'}",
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
            send(chat_id, model_summary(runtime_models()))
        elif command == "/agents":
            send(chat_id, agent_summary(runtime_agents()))
        elif command == "/sessions":
            send(chat_id, session_summary(runtime_sessions()))
        elif command == "/projects":
            send(chat_id, _format_projects(chat_id))
        elif command == "/project":
            parts = text.split(maxsplit=1)
            if len(parts) == 1:
                current = ACTIVE_PROJECTS.get(chat_id)
                send(
                    chat_id,
                    f"Текущий проект: {current}"
                    if current
                    else "Проект не выбран. Используй /project <project_id> (список: /projects).",
                )
            else:
                _select_project(chat_id, parts[1].strip())
        elif command in ("/new_session", "/new-session"):
            project_id = ACTIVE_PROJECTS.get(chat_id)
            if not project_id:
                send(chat_id, "Сначала выбери проект: /project <project_id> (список: /projects).")
            else:
                label = text.partition(" ")[2].strip()[:60] or "telegram"
                result = adapter_request("/sessions", {"project": project_id, "label": label})
                send(chat_id, "Тестовая сессия создана.\n"
                     f"Проект: {project_id}\nID: {result.get('id', result.get('session_id', 'не получен'))}")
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
                _submit_task(message, prompt)
            else:
                PANEL_INPUT.add(chat_id)
                send(chat_id, "Опиши задачу следующим сообщением. Задача сохранится в очереди; локальный worker обработает её, если включён и запущен.")
        elif command == "/worker":
            workers = TASK_STORE.list_worker_heartbeats()
            if not workers:
                send(chat_id, "Worker heartbeat пока не зарегистрирован. Проверь, запущен ли локальный worker.")
            else:
                lines = [
                    f"{item['worker_id']}: {item['status']} | "
                    f"task={item.get('current_task_id') or '-'} | "
                    f"heartbeat={item['last_heartbeat']}"
                    for item in workers
                ]
                send(chat_id, "Состояние локальных workers:\n" + "\n".join(lines)[:3000])
        elif command == "/tasks":
            service = build_task_service(message)
            send(chat_id, _format_tasks(service.list_tasks(chat_id, 10)))
        elif command == "/task_result":
            parts = text.split(maxsplit=1)
            if len(parts) != 2:
                send(chat_id, "Формат: /task_result <task_id>")
            else:
                service = build_task_service(message)
                item = service.get_task(parts[1], chat_id)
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
                _submit_task(message, text)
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
            health = runtime_health()
            sessions = runtime_sessions()
            version = health.get("version", "неизвестна") if isinstance(health, dict) else "неизвестна"
            rows = []
            title = ("📊 Статус системы\n\n"
                     "Runtime: 🟢 доступен\n"
                     f"Версия: {version}\n"
                     f"Сессии: {len(sessions) if isinstance(sessions, list) else 'н/д'}\n"
                     "Telegram: 🟢 панель активна\n"
                     "Режим исполнения: 🔒 read-only")
        elif screen == "tm":
            agents = runtime_agents()
            providers = runtime_models()
            title = ("👥 Команда ИИ\n\nВыберите размер команды:"
                     "\n3 ИИ — ядро разработки и проверки"
                     "\n6 ИИ — исследования, дизайн и управление"
                     "\n9 ИИ — архитектура, DevOps и безопасность"
                     "\n12 ИИ — маркетинг, аналитика и контент"
                     f"\n\nФактические агенты runtime: {len(agents) if isinstance(agents, list) else 'н/д'}"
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
            sessions = runtime_sessions()
            title = "🧵 Активные сессии\n\n" + session_summary(sessions)
        elif screen == "nw":
            PANEL_INPUT.add(chat_id)
            title = ("🆕 Новая задача\n\n"
                     "Отправьте следующим сообщением описание задачи.\n"
                     "Пока доступен только приём черновика: Host Adapter не предоставляет "
                     "разрешённый запуск изменяющего Coder.")
        elif screen == "ds":
            agents = runtime_agents()
            title = ("🎨 Дизайнер — конфигурация runtime\n\n"
                     + agent_detail_summary(agents, "designer")
                     + "\n\nИсточник: runtime /runtime-agents. Это профиль агента, "
                     "не отчёт о выполненных дизайн-задачах.")
        elif screen == "rp":
            sessions = runtime_sessions()
            title = ("📄 Отчёты и результаты\n\n"
                     "Доступная фактическая активность runtime:\n"
                     + session_summary(sessions)
                     + "\n\nОтдельный источник формальных отчётов и артефактов "
                     "в текущей интеграции не подключён.")
        elif screen == "qa":
            agents = runtime_agents()
            sessions = runtime_sessions()
            title = ("🧪 Проверка QA — конфигурация и активность\n\n"
                     + agent_detail_summary(agents, "qa")
                     + "\n\nПоследние сессии runtime (не помечены как QA-прогоны):\n"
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
    _submit_task(message, PANEL_DRAFTS.pop(chat_id))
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
