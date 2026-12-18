# UAT Dashboard — read-only loopback

Локальная панель наблюдения для UAT-контура UNIVERSAL-AI-TEAM. Реализована на
стандартной библиотеке Python 3 (без внешних зависимостей, CDN и внешних
ресурсов). Панель только читает локальные данные и не выполняет проекты,
модели, OpenCode, Telegram или иные внешние вызовы.

## Гарантии

- Только `GET` и `HEAD`. Для `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`,
  `TRACE`, `CONNECT` возвращается `405` с `Allow: GET, HEAD`.
- Только loopback: разрешены `127.0.0.1`, `localhost`, `::1`. Любой другой
  host (например, `0.0.0.0` или LAN-IP) отклоняется исключением при создании
  сервера.
- Нет mutation/control endpoints. В JSON явно отражено `read_only: true`,
  `loopback_only: true`, `execution_enabled: false`.
- Production execution disabled. Runtime verification и стоимость имеют статус
  `UNKNOWN`: панель не выдумывает доступность runtime, цены или расходы.
- Реестр проектов читается без перехода по symlink-записям; `README.md` и
  прочие не-JSON файлы игнорируются; битый JSON не роняет сервер.
- SQLite TaskStore открывается строго в режиме `file:...?mode=ro` (URI) и
  только если файл существует. База, каталоги и таблицы не создаются, записи
  не выполняются. `prompt`/`response` не читаются и не отображаются.
- Секреты в тексте ошибок редактируются, summary обрезается.
- Все динамические значения в HTML экранируются через `html.escape`.
- Security headers: CSP без внешних источников, `nosniff`, `no-referrer`,
  `no-store`.

## Запуск

Только loopback, без установки пакетов:

```bash
cd /root/UNIVERSAL-AI-TEAM-INTEGRATION
python3 integrations/dashboard/server.py --host 127.0.0.1 --port 8787
```

Порт `0` поддерживается (ОС выберет свободный порт; удобно для тестов).
Импорт модуля не запускает сервер: запуск выполняется только через `main()`
или `python3 .../server.py`.

CLI-параметры:

```text
--host           127.0.0.1 | localhost | ::1
--port           0..65535 (default 8787)
--registry-path  каталог реестра проектов
--task-db-path   путь к SQLite TaskStore
--routing-path   путь к config/model-routing.json
```

## Переменные окружения

| Переменная | Назначение | Default |
| --- | --- | --- |
| `UAT_DASHBOARD_HOST` | loopback host | `127.0.0.1` |
| `UAT_DASHBOARD_PORT` | порт | `8787` |
| `UAT_REGISTRY_PATH` | каталог `*.json` реестра | `<repo>/registry/projects` |
| `TASK_DB_PATH` | SQLite TaskStore (read-only) | `/root/.local/state/universal-ai-team/tasks.sqlite3` |
| `UAT_MODEL_ROUTING_PATH` | JSON политики маршрутизации | `<repo>/config/model-routing.json` |

Параметры конструктора `DashboardApplication` / `create_server` имеют приоритет
над env. Если файл БД, каталог реестра или routing-конфиг отсутствует, endpoint
возвращает безопасный статус и пустые/частичные данные, а не падает.

## Endpoints

| Метод | Путь | Ответ |
| --- | --- | --- |
| `GET`/`HEAD` | `/` | Русская HTML-панель (executive view) |
| `GET`/`HEAD` | `/health` | JSON liveness/readiness |
| `GET`/`HEAD` | `/api/status` | JSON сводка: read-only, loopback, execution disabled, counts, cost `UNKNOWN`, runtime `UNKNOWN` |
| `GET`/`HEAD` | `/api/projects` | JSON проекты из реестра + безопасные ошибки |
| `GET`/`HEAD` | `/api/tasks?limit=N` | JSON последние задачи, `limit` ограничен `1..100` (default 20) |
| `GET`/`HEAD` | `/api/routing` | JSON сводка политики: уровни/роли, role_candidates, team_profiles, paid-флаги, бюджет; runtime `UNKNOWN` |

Неизвестный путь — `404`. Ошибки JSON безопасные, без stacktrace и секретов.

Примеры полей проекта: `project_id`, `display_name`, `status`,
`verification.status`, `execution_enabled` (всегда `false` для schema v1),
`allowed_operations`, `allowed_paths_count`, `verified_worktree_paths`.
Примеры полей задачи: `task_id`, `status`, `project_dir`, `session_id`,
`created_at`, `updated_at`, `has_error`, `error_summary`.

## Ограничения

- Нет live runtime verification: доступность OpenCode, моделей, Telegram и
  провайдеров не проверяется.
- Нет управления и мутаций: нельзя запускать задачи, менять статусы, писать в
  БД или реестр.
- Production execution disabled: панель не является control plane.
- Стоимость не измеряется: отображается только `UNKNOWN`/пояснение.
- Внешние сети, CDN, шрифты и изображения не используются.

## Ручной smoke-check без внешней сети

В одном терминале:

```bash
cd /root/UNIVERSAL-AI-TEAM-INTEGRATION
python3 integrations/dashboard/server.py --host 127.0.0.1 --port 8787
```

В другом терминале (только loopback, без proxy):

```bash
curl --noproxy '*' -sS http://127.0.0.1:8787/health
curl --noproxy '*' -sS http://127.0.0.1:8787/api/status
curl --noproxy '*' -sS http://127.0.0.1:8787/api/tasks?limit=5
curl --noproxy '*' -sS -X POST http://127.0.0.1:8787/api/status -i
```

Ожидаемо: `/health` и `/api/status` возвращают JSON с `read_only: true` и
`execution_enabled: false`; `POST` возвращает `405` и `Allow: GET, HEAD`.

## Тесты

```bash
cd /root/UNIVERSAL-AI-TEAM-INTEGRATION
python3 -m pytest -q tests/dashboard
```

Тесты offline/deterministic: поднимают сервер на `127.0.0.1:0`, используют
временные реестр/БД/конфиг, отключают proxy и закрывают сервер в `tearDown`.
