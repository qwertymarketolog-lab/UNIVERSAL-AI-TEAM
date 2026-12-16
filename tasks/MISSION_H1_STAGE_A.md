# Mission H1 — Stage A: карта execution flow и план единого Task Execution Pipeline

**Статус:** `READ_ONLY_ANALYSIS_COMPLETE / IMPLEMENTATION_HOLD`  
**Репозиторий, указанный агентом:** `/root/UNIVERSAL-AI-TEAM`  
**Ветка:** `feat/telegram-team-controls`  
**HEAD на момент анализа:** `64895ace055e28e7de4f535ac2fbbf57945ccae9`  
**Дата контекста:** 2026-12-16  
**Тип работы:** read-only source analysis. Файлы не изменялись, staging/commit/push/checkout не выполнялись, тесты не запускались.

## 0. Статус, границы и доказательная база

Агент сообщил следующие границы анализа:

- Репозиторий: `/root/UNIVERSAL-AI-TEAM`.
- Ветка: `feat/telegram-team-controls`.
- HEAD: `64895ace055e28e7de4f535ac2fbbf57945ccae9`.
- Tracked-изменений, по отчёту агента, не было.
- Агент перечислил как существовавшие untracked-файлы/каталоги:
  - `.github/workflows/hybrid-audit-github.yml`
  - `.github/workflows/hybrid-system-integration.yml`
  - `.github/workflows/six-level-model-routing.yml`
  - `integrations/audit-orchestrator/`
  - `integrations/opencode/MODEL_SELECTION.md`
  - `integrations/opencode/dispatcher.py`
  - `integrations/opencode/model_selection.py`
  - `integrations/opencode/telegram_interface.py`
  - `tasks/DISPATCHER_SAFETY_REPAIR.md`
  - `tests/audit-orchestrator/`
  - `tests/integration/`
  - `tests/opencode/`
  - `__pycache__/` каталоги.
- В `/root/RUSTURISTO-C1` команды не выполнялись; FE-0 не затрагивался.
- Файлы не изменялись; staging/commit/push/checkout не выполнялись.
- Тесты не запускались: Stage A был только чтением.
- Агент сообщил, что tracked diff отсутствовал.

**Важная оговорка о состоянии рабочей копии:** перечисленное выше — снимок, заявленный агентом на момент Stage A, а не актуальная проверка Kali на момент чтения этого документа. В операторском контексте также ранее фиксировались staged и untracked изменения и проверенная резервная копия `/root/UAT-RECOVERY-20261216`. Эти различающиеся сведения нельзя автоматически сводить в одно состояние. Перед реализацией требуется новая read-only проверка текущего `git status --short`, HEAD, ветки и diff. Ничего не сбрасывать, не очищать и не перезаписывать.

### Маркировка доказательств

- **VERIFIED** — подтверждено чтением исходников в заявленном snapshot.
- **INFERRED / PROPOSED** — архитектурный вывод или предлагаемое решение.
- **UNVERIFIED / UNKNOWN** — требует runtime-проверки или дополнительного независимого доказательства.

Source-level findings ниже не доказывают live deployment state или поведение реального OpenCode runtime.

## 1. Карта существующих execution routes

### 1.1. Компоненты

| Компонент | Фактическая роль сейчас | Ключевые файлы |
|---|---|---|
| Telegram bot | Приём задач и частичное управление OpenCode/адаптером | `integrations/telegram-bot/bot.py` |
| UAT task store | Локальный SQLite-журнал задач Telegram | `integrations/telegram-bot/task_store.py` |
| Host Adapter | Loopback HTTP-адаптер staging-сессий OpenCode | `integrations/host-adapter/adapter.py` |
| Project registry/security | Проверка проекта, ветки, origin, путей и read-only операций | `project_registry.py`, `project_security.py` |
| Telegram Dispatch Bridge | Preview/confirmation и прямой вызов Dispatcher | `integrations/opencode/telegram_interface.py` |
| OpenCode Dispatcher | Прямой вызов OpenCode API, планирование и dispatch | `integrations/opencode/dispatcher.py` |
| OpenCode runtime | Локальный API на loopback | Внешний сервис |

### 1.2. Обнаруженные маршруты

| ID | Маршрут | Где вызывается | Фактический путь исполнения | Обход Host Adapter | Approval / permissions |
|---|---|---|---|---|---|
| R1 | `/task`, обычный текст, панель «Новая задача» | `bot.py:328-405, 532-557, 795-805` | `_submit_task()` → `oc()/oc_post()` → OpenCode POST `/session` и `/session/{id}/message` | Да, критический обход | Нет подтверждения; только prompt «PLAN ONLY»; нет registry-проверки; tools не ограничены |
| R2 | `/new_session`, `/stage_explore`, `/stage_qa`, `/report`, `/evidence`, `/abort` | `bot.py:487-531` | `adapter_request()` → Host Adapter staging endpoints → OpenCode | Адаптер используется, но нет единого UAT ingress/task pipeline | Нет task_id/approval; permission helpers на реальном пути не применяются |
| R3 | `TelegramDispatchBridge.preview/confirm_and_dispatch` | `telegram_interface.py:337-466` | Напрямую `dispatcher.dispatch_plan()` → OpenCode | Да | Есть in-memory ConfirmationGate, но нет Host Adapter, registry, task store и durable replay protection |
| R4 | Публичный Python API Dispatcher: `plan`, `dispatch_plan`, `dispatch` | `dispatcher.py:1177-1755` | `OpenCodeClient` → OpenCode напрямую | Да | `validate_plan()` проверяет READ_ONLY и бесплатные модели, но allowed_directories передаёт вызывающий; нет registry/project_id/approval |
| R5 | Host Adapter staging endpoints | `adapter.py:341-374` | `create_session`, `stage_explore`, `stage_qa`, `abort` → OpenCode | Адаптер является входом, но это не unified task pipeline | `resolve_project()` и `assert_session_project()` есть; path-permission enforcement на реальном пути отсутствует |
| R6 | Read-only диагностика Telegram | `bot.py:453-486, 631-697` | `oc()` напрямую к OpenCode | Да, прямой доступ к OpenCode | Только Telegram allowlist |
| R7 | Session smoke script / CI runtime job | `scripts/kali-opencode-session-smoke.py:13-30`, `.github/workflows/host-adapter-verification.yml:83-148` | Прямой POST `/session` в OpenCode | Да, тестовый/диагностический обход | Только тестовая изоляция |
| R8 | GitHub audit adapter | `integrations/audit-orchestrator/github_client.py` | Запись audit JSON в GitHub | Не OpenCode execution route; отдельный внешний write-путь | Собственные ограничения путей/ветки |

### 1.3. R1 — критический Telegram обход

По прочитанному исходнику `_submit_task()` в `integrations/telegram-bot/bot.py`:

1. Создаёт запись в TaskStore.
2. Читает `/agent` и `/provider` напрямую из OpenCode через `oc()`.
3. Строит маршрут через `router.build_route()`.
4. Создаёт OpenCode-сессию напрямую через `oc_post("/session?...")`.
5. Отправляет сообщение напрямую через `oc_post("/session/{id}/message")`.
6. При пустом ответе читает историю сессии напрямую через `oc("/session/{id}/message?limit=20")`.
7. Сохраняет ответ в TaskStore.

На этом пути, согласно source inspection:

- нет вызова Host Adapter;
- нет HMAC-аутентификации адаптера;
- нет `resolve_project()` и проверки project registry;
- нет проверки ветки, origin и worktree;
- нет проверки путей и операций;
- нет ExecutionRequest, Approval, Evidence;
- ограничения передаются только текстом prompt;
- в `oc_post()` не передаётся ограниченный набор tools.

Это не соответствует H1.

### 1.4. R2/R5 — Host Adapter сейчас не unified ingress

Host Adapter в `integrations/host-adapter/adapter.py` реализует:

- `POST /sessions`
- `POST /stage-explore`
- `POST /stage-qa`
- `POST /report`
- `POST /evidence`
- `POST /abort`
- `GET /health`

По отчёту Stage A он проверяет:

- loopback (`127.0.0.1` / `::1`);
- HMAC-SHA256 с timestamp/nonce;
- размер тела;
- проект через `resolve_project()`;
- соответствие сохранённой директории сессии проекту через `assert_session_project()`.

Но:

- у адаптера нет endpoint для единого Task/Approval/ExecutionRequest;
- `authorize_path()` из `project_security.py` не вызывается в `adapter.py`;
- `opencode_permission_rules()` в `stage_qa()` вычисляется в локальную переменную `rules`, которая далее не используется;
- согласно отчёту, `opencode_permission_rules` не импортирован в `adapter.py`, что статически приведёт к `NameError` при достижении соответствующей строки; runtime не запускался;
- `send_agent_message()` передаёт только булеву tools map (read/glob/grep/list=True, мутации/сеть/делегирование False), но не path-level правила;
- prompt запрещает `.env`, секреты и команды, но prompt не является enforcement;
- `abort()` подавляет ошибки OpenCode и возвращает `abort_requested`, даже если фактическая остановка не подтверждена;
- report/evidence относятся к staging-сессиям, а не к канонической цепочке Run → Job → raw artifact → verdict.

### 1.5. R3 — TelegramDispatchBridge как альтернативный ingress

По исходнику `integrations/opencode/telegram_interface.py`:

- `TelegramDispatchBridge` принимает dispatcher с методами `plan` и `dispatch_plan`;
- `confirm_and_dispatch()` после проверки `ConfirmationGate` вызывает `dispatcher.dispatch_plan(plan, allowed_directories=...)` напрямую (указанный диапазон строк 434–462);
- Host Adapter и project registry не участвуют;
- `allowed_directories` передаёт вызывающий;
- подтверждение хранится только в памяти процесса;
- нет связи с TaskStore, Task, Approval, Evidence;
- в `bot.py` этот bridge, по отчёту, сейчас не подключён, то есть это потенциальный, но готовый обходной ingress.

### 1.6. R4 — Dispatcher как публичный execution API

По исходнику `integrations/opencode/dispatcher.py`:

- `OpenCodeClient` напрямую общается с OpenCode API;
- `dispatch_plan()` создаёт родительскую и дочерние сессии и вызывает `_run_session()`;
- `dispatch()` выполняет plan + dispatch_plan без отдельного approval шага;
- `validate_plan()` проверяет `permission == "READ_ONLY"`, роли и бесплатные модели, но не проверяет project authorization;
- `resolve_project_directory()` проверяет лишь, что переданный directory находится внутри переданного `allowed_directories`; registry/project ID/origin/branch/worktree не проверяются;
- в `dispatch_plan()` фактически вызывается `_run_session()`, а не `_run_session_with_failover()`;
- invocation-time повторной проверки модели/агента непосредственно перед каждым `send_message()` нет.

### 1.7. R6/R7 — прямые обращения к OpenCode

- `bot.py` напрямую вызывает `/global/health`, `/project`, `/session`, `/provider`, `/agent` для команд и панели.
- `scripts/kali-opencode-session-smoke.py` создаёт сессии в OpenCode напрямую.
- CI-job `opencode-runtime` в `.github/workflows/host-adapter-verification.yml` также обращается к OpenCode напрямую в рамках тестовой изоляции.

Для H1 важно разделять task execution routes и read-only diagnostics. Для строгого критерия «Telegram больше не запускает OpenCode напрямую» диагностика тоже должна перейти на adapter read-only endpoints либо быть временно отключена.

## 2. Предварительные security findings

| ID | Severity | Finding | Статус |
|---|---|---|---|
| H1-F1 | CRITICAL | Telegram `_submit_task` запускает OpenCode напрямую, без Host Adapter, registry, approval и permission enforcement. `bot.py:328-405` | VERIFIED (source) |
| H1-F2 | HIGH | TelegramDispatchBridge и OpenCodeDispatcher являются альтернативными публичными ingress-путями к OpenCode. `telegram_interface.py:337-466`, `dispatcher.py:1618-1755` | VERIFIED (source) |
| H1-F3 | HIGH | Project permissions не применяются на реальном execution path адаптера: `authorize_path()` не вызывается, `opencode_permission_rules()` не передаётся в OpenCode; в `stage_qa` вызов не импортированной функции | VERIFIED (source); runtime не запускался |
| H1-F4 | HIGH | Нет единого контракта Task / Approval / ExecutionRequest / Evidence; TaskStore используется только Telegram-ботом, approval bridge хранит состояние в памяти | VERIFIED (source) |
| H1-F5 | HIGH | Failover не подключён к основному dispatch path; invocation-time recheck модели/агента отсутствует; есть пересечение с `tasks/DISPATCHER_SAFETY_REPAIR.md` | VERIFIED (source) |
| H1-F6 | MEDIUM | Telegram хардкодит `RUSTURISTO-C1`, тогда как registry использует `rusturisto` и проект имеет статус registered_unverified, пустой allowed_paths и execution_enabled: false | VERIFIED (source) |
| H1-F7 | MEDIUM | Прямые read-only вызовы Telegram к OpenCode и smoke/CI-скрипты остаются обходными каналами | VERIFIED (source) |
| H1-F8 | MEDIUM | Неизвестно, принимает ли OpenCode 1.19.6 path-permission map на уровне запроса/сессии | UNVERIFIED / NEEDS RUNTIME CHECK |
| H1-F9 | MEDIUM | Approval в TelegramDispatchBridge не сохраняется на диск, не привязан к TaskStore, не имеет idempotency/recovery | VERIFIED (source) |
| H1-F10 | MEDIUM | `abort()` в адаптере проглатывает ошибки и может сообщать abort_requested без подтверждения остановки | VERIFIED (source) |

## 3. Целевая архитектура единого Task Execution Pipeline

### 3.1. Логическая схема

```text
Owner / Telegram
      |
      v
+-----------------------------------------------------------+
| Telegram presentation layer (bot.py)                      |
| - allowlist / private chat only                           |
| - commands / panel / preview / approve / cancel / status  |
| - НЕ вызывает OpenCode напрямую                           |
| - НЕ вызывает Dispatcher напрямую                         |
+---------------------------+-------------------------------+
                            |
                            v
+-----------------------------------------------------------+
| UAT Core — owner of task management                       |
| TaskStore + task service                                  |
| - Task lifecycle: PROPOSED -> APPROVED -> EXECUTING       |
| -> VERIFYING -> DONE / BLOCKED / CANCELLED / HOLD         |
| - Approval persistence, expiry, one-time use, request hash|
| - хранит ExecutionRequest refs и Evidence refs            |
+---------------------------+-------------------------------+
                            |
                            | HMAC-authenticated loopback HTTP
                            v
+-----------------------------------------------------------+
| Host Adapter — single execution ingress                   |
| - POST /v1/execution/plan                                 |
| - POST /v1/execution/execute                              |
| - authenticated + nonce protected                         |
| - validates Task/Approval/ExecutionRequest                |
| - resolve_project(), branch/origin/worktree checks        |
| - authorize_path(), permission map, approval enforcement  |
| - calls internal Dispatcher only                          |
| - produces Evidence envelope + audit event                |
+---------------------------+-------------------------------+
                            |
                            v
+-----------------------------------------------------------+
| Dispatcher — internal mechanism only                      |
| - no HTTP server, no public task ingress                  |
| - accepts only adapter-authorized execution context       |
| - routing, free-model policy, role execution              |
| - failover / timeout / cancellation / cleanup             |
+---------------------------+-------------------------------+
                            |
                            v
| OpenCode runtime (127.0.0.1 only)                          |
+-----------------------------------------------------------+
                            |
                            v
                 Raw result / session artifacts
                            |
                            v
           Host Adapter -> Evidence + ExecutionResult
                            |
                            v
       UAT Core persists status/result/evidence refs
                            |
                            v
                  Telegram report to owner
```

### 3.2. Инварианты

1. UAT Core владеет задачей. Host Adapter и Dispatcher не создают собственный task store и не принимают задачу без task_id, созданного UAT Core.
2. Host Adapter — единственный сетевой ingress исполнения. Только адаптер имеет право вызывать Dispatcher/OpenCode execution path.
3. Dispatcher — внутренний компонент. Он не предоставляет HTTP endpoint и не принимает произвольный plan от Telegram.
4. Telegram не общается с OpenCode. Ни task submission, ни read-only diagnostics не должны ходить в OpenCode напрямую; диагностика должна иметь read-only endpoint адаптера или быть отключена.
5. Никакого execution без проверки проекта. project_id резолвится через registry; проверяются статус, verification, worktree, origin, branch, allowed_paths, allowed_operations, execution_enabled.
6. Никакого caller-supplied directory. Абсолютный путь проекта берётся только из registry-записи.
7. Approval для изменений обязателен. Операция вне read-only требует Approval, привязанный к каноническому hash точного ExecutionRequest; изменение задачи, проекта, путей, операций или плана инвалидирует approval.
8. Fail-closed. Неизвестный проект, неактивная модель, отсутствующий approval, ошибка registry, permission map, недоступный агент или runtime → HOLD/BLOCKED, без отправки задачи в OpenCode.
9. Evidence возвращается в UAT Core. Результат без raw artifact/evidence не считается успешным.
10. Prompt не является границей безопасности. Ограничения должны обеспечиваться адаптером/Dispatcher/OpenCode permissions и runtime isolation.

### 3.3. Последовательность выполнения

1. Telegram получает `/task`, обычный текст или panel action и вызывает UAT Core Task Service.
2. UAT Core создаёт Task в TaskStore в состоянии PROPOSED/PLAN_REQUESTED.
3. UAT Core отправляет в Host Adapter ExecutionRequest(mode=PLAN).
4. Host Adapter проверяет HMAC, контракт, project_id, project permissions; вызывает внутренний `Dispatcher.plan()`; возвращает план и request_hash/plan_hash без OpenCode-сессий.
5. UAT Core сохраняет план, показывает owner preview и создаёт approval record.
6. Owner подтверждает точный preview; UAT Core проверяет expiry, one-time token, hash и фиксирует Approval.
7. UAT Core отправляет ExecutionRequest(mode=EXECUTE) с Approval.
8. Host Adapter повторно проверяет проект, approval, permission rules, budget/limits и только затем вызывает Dispatcher.
9. Dispatcher выполняет роли/модели и возвращает результат, session IDs и ошибки.
10. Host Adapter формирует Evidence и ExecutionResult, пишет audit event.
11. UAT Core сохраняет статус, result и evidence refs, возвращает отчёт в Telegram.
12. При ошибке/таймауте/отмене UAT Core сохраняет BLOCKED/CANCELLED и evidence о попытке; успех без evidence запрещён.

## 4. Канонические контракты (предложение)

Контракты предлагается вынести в чистый модуль без I/O, общий для UAT Core, Host Adapter, Dispatcher и тестов.

### 4.1. Task

Поля:

- `task_id` — строка формата `[A-Za-z0-9][A-Za-z0-9_.-]{0,79}`;
- `source` — например telegram;
- `actor` — user_id, chat_id (без секретов);
- `project_id` — только из registry;
- `objective` — ограниченный по длине текст;
- `permission` — READ_ONLY или MUTATION;
- `requested_operations` — список операций;
- `requested_paths` — относительные пути/patterns в рамках проекта;
- `status` — PROPOSED / PLAN_REQUESTED / AWAITING_APPROVAL / APPROVED / EXECUTING / VERIFYING / DONE / BLOCKED / CANCELLED / HOLD;
- `created_at`, `updated_at`;
- `approval_id` — nullable;
- `execution_request_id` — nullable;
- `evidence_ids` — список ссылок на evidence.

Инварианты:

- project_id не может быть пустым;
- абсолютный путь не может подменять project_id;
- MUTATION без будущего approval не переводится в APPROVED/EXECUTING;
- unknown fields и неизвестные статусы отклоняются.

### 4.2. Approval

Поля:

- `approval_id`;
- `task_id`;
- `request_hash` — SHA-256 канонического ExecutionRequest;
- `plan_hash` — SHA-256 канонического плана, если применимо;
- `approved_by` — Telegram user ID/идентификатор владельца;
- `approved_at`;
- `expires_at`;
- `one_time: true`;
- `nonce`;
- `scope`: project_id, branch, permission, operations, target_paths;
- `status` — ISSUED / APPROVED / CONSUMED / CANCELLED / EXPIRED.

Инварианты:

- Approval привязан к task_id и request_hash;
- изменение objective, project_id, branch, operations, paths, permission или плана меняет hash и инвалидирует approval;
- expired, used, cancelled, unknown или mismatched approval → отказ;
- approval ID/one-time nonce защищает от replay;
- для MUTATION отсутствие approval → отказ до любого OpenCode-вызова.

### 4.3. ExecutionRequest

Поля:

- `request_id`;
- `idempotency_key`;
- `task_id`;
- `project_id`;
- `mode` — PLAN или EXECUTE;
- `objective`;
- `requested_level`;
- `permission` — READ_ONLY / MUTATION;
- `operations` — список разрешённых операций;
- `target_paths` — относительные пути;
- `plan` — для EXECUTE, если план был согласован;
- `request_hash`;
- `approval` — объект Approval, обязательный для mutation;
- `deadline_seconds`;
- `client_correlation_id`.

Инварианты:

- абсолютный project directory не принимается как источник истины;
- Host Adapter резолвит каталог из registry по project_id;
- operations должны быть подмножеством project.allowed_operations;
- permission=MUTATION требует approval, иначе fail-closed;
- request_hash считается по каноническому JSON (`sort_keys=True`, фиксированные разделители, UTF-8);
- повтор с тем же idempotency_key не должен создавать вторую execution-сессию;
- запрос с истёкшим deadline отклоняется.

### 4.4. Evidence

Поля:

- `evidence_id`;
- `task_id`;
- `request_id`;
- `run_id / job_id`;
- `project_id`;
- `branch`;
- `commit_sha` — если известен;
- `permission`;
- `request_hash / plan_hash`;
- `session_ids` — только ID, без секретов;
- `models` — фактические model IDs;
- `started_at`, `finished_at`;
- `status` — COMPLETED / BLOCKED / TIMEOUT / CANCELLED / HOLD;
- `result_sha256`;
- `raw_artifact_refs` — ссылки на неизменяемые raw-артефакты;
- `error` — безопасное описание без секретов;
- `audit_request_ids`.

Инварианты:

- raw evidence отделено от derived verdict;
- модель/агент/session IDs и ошибки не содержат Basic Auth, токенов и заголовков;
- ExecutionResult без Evidence не может стать DONE;
- audit содержит metadata, но не payload/секреты.

## 5. Enforcement project permissions

### 5.1. Текущая проблема

По отчёту Stage A:

- `project_registry.resolve_project()` — fail-closed база: проверяет schema version, статус, verification, ровно один verified worktree, origin, branch, непустые allowed_paths и read-only операции, а также `execution_enabled == False` (указанные диапазоны `project_registry.py:34-65, 168-199`).
- `project_security.authorize_path()` проверяет операцию, относительный путь, traversal, symlink escape и allowlist (указанные диапазоны 20–31).
- `project_security.opencode_permission_rules()` генерирует default-deny map (`*: deny`, read allowlist, `.env deny`, `external_directory: deny`) (указанные диапазоны 33–46).
- Но реальный `adapter.py` не вызывает `authorize_path()` и не передаёт permission rules в OpenCode; `send_agent_message()` передаёт только булеву tools map.
- В `stage_qa()` permission rules вычисляются, но не используются.

### 5.2. Целевой enforcement перед каждым OpenCode POST

Перед любым `POST /session` или `POST /session/{id}/message` Host Adapter обязан:

1. Проверить Task, ExecutionRequest и Approval по контрактам.
2. Вызвать `resolve_project(request.project_id)`.
3. Отклонить проект, если статус не active_verified, verification не verified, нет ровно одного verified worktree, origin не совпадает, branch не разрешена, allowed_paths пуст или allowed_operations недопустимы.
4. Проверить `request.operations ⊆ project.allowed_operations`.
5. Для каждого target path вызвать `authorize_path(project, path, operation)`.
6. Построить `opencode_permission_rules(project)` и передать их в Dispatcher вместе с registry-resolved project root.
7. Передать только разрешённые tools: read-only read/glob/grep/list=True; bash/edit/write/patch/task/webfetch/websearch/todowrite/question=False. Будущие mutation — только после отдельной policy-активации и approval.
8. Для MUTATION проверить approval.task_id, request_hash, scope, expiry, one-time use, cancellation и replay/idempotency.
9. Только после всех проверок вызывать Dispatcher.

### 5.3. Ограничение текущей registry schema

Текущая registry schema v1, согласно Stage A, разрешает только read-only операции и требует `execution_enabled: false`. Следовательно:

- H1 не должен молча включать mutation;
- pipeline может классифицировать MUTATION и требовать Approval, но фактическая mutation-операция остаётся запрещённой до отдельного решения по registry policy;
- approval-for-mutation tests допустимы на синтетическом Project/policy fixture;
- если OpenCode 1.19.6 не поддерживает path-level permission map в реальном запросе, Stage B должен использовать подтверждённый runtime-механизм или остановиться в HOLD. Prompt не заменяет enforcement.

## 6. Предлагаемые файлы Stage B (предложение, не разрешение на редактирование)

### 6.1. Производственный код

| Файл | Тип | Назначение |
|---|---|---|
| `integrations/shared/execution_contracts.py` | Новый | Контракты Task, Approval, ExecutionRequest, Evidence; canonical JSON/hash; строгая валидация; без I/O |
| `integrations/host-adapter/execution_pipeline.py` | Новый | Внутренний pipeline адаптера: валидация request, project authorization, approval, permission rules, Dispatcher, Evidence |
| `integrations/host-adapter/adapter.py` | Изменить | HMAC-защищённые `POST /v1/execution/plan` и `POST /v1/execution/execute`; pipeline; ограничение старых staging endpoints |
| `integrations/host-adapter/project_security.py` | Изменить | Проверки operations/target paths; permission rules на реальном execution path; fail-closed |
| `integrations/opencode/dispatcher.py` | Изменить | Внутренний execution с авторизованным контекстом; permission rules/tools; failover и invocation-time checks |
| `integrations/opencode/telegram_interface.py` | Изменить | Убрать прямой dispatch_plan/Dispatcher dependency; adapter-backed preview/approval или отключение |
| `integrations/telegram-bot/bot.py` | Изменить | Перевести task paths на UAT Task Service → Host Adapter; убрать прямые OpenCode calls из task/diagnostics либо отключить |
| `integrations/telegram-bot/uat_task_service.py` | Новый | UAT ingress: Task, PLAN, approval, EXECUTE, result/evidence persistence |
| `integrations/telegram-bot/task_store.py` | Минимально изменить | Аддитивно добавить approval/execution/evidence refs и idempotency; не переписывать существующий API/table |

### 6.2. Тесты

| Файл | Тип | Покрытие |
|---|---|---|
| `tests/host-adapter/test_execution_pipeline.py` | Новый | Contracts, project auth, approval, permissions, evidence, fail-closed |
| `tests/host-adapter/test_adapter_api.py` | Изменить | HMAC plan/execute routes, bypass prevention, failures/timeouts, no OpenCode calls on denial |
| `tests/host-adapter/test_project_registry.py` | Изменить | Permissions/operations/path boundaries |
| `tests/opencode/test_dispatcher.py` | Изменить | Internal context, permission rules, invocation-time checks, failover, cleanup |
| `tests/opencode/test_telegram_interface.py` | Изменить | No direct dispatch_plan; adapter-backed preview/approval |
| `tests/telegram-bot/test_uat_task_service.py` | Новый | UAT lifecycle, approval binding, persistence, recovery/idempotency |
| `tests/telegram-bot/test_bot_no_direct_opencode.py` | Новый | Static/AST proof no direct OpenCode calls or Dispatcher imports in bot.py |
| `tests/integration/test_unified_execution_pipeline.py` | Новый | Mock end-to-end Telegram → UAT → Adapter → Dispatcher → mock OpenCode → Evidence → UAT |
| `tests/opencode/mock_opencode.py` | При необходимости изменить | Capture permissions/tools/model; failure/failover scenarios |

**Scope caveat:** Stage B must not silently expand beyond the approved file list. If another file, registry schema or service configuration is required, stop and request separate permission.

## 7. Тестовая матрица T01–T18

| ID | Сценарий | Уровень | Ожидаемый результат |
|---|---|---|---|
| T01 | Valid/invalid Task, Approval, ExecutionRequest, Evidence | unit | Valid accepted; unknown fields/statuses/paths rejected; canonical hash stable |
| T02 | MUTATION without approval | unit/integration | Denied before any OpenCode call; BLOCKED/HOLD |
| T03 | Expired/used/replayed approval, wrong hash, changed objective/path/project | unit/integration | Denied; approval not consumed twice; OpenCode not called |
| T04 | Unknown/unverified project, empty allowlist, invalid branch/origin, execution_enabled=false | unit/integration | Registry/pipeline fail-closed; no POST /session or /message |
| T05 | Traversal, absolute path, symlink escape, outside allowlist, forbidden operation | unit/integration | AccessDenied; no OpenCode call |
| T06 | Permission rules reach real execution path | unit/mock | Dispatcher receives registry-resolved root, rules and restricted tools; no caller directory |
| T07 | Telegram /task, ordinary text, panel new task | integration/static | All route through UAT Core → Host Adapter; no oc()/oc_post()/dispatch_plan in bot.py |
| T08 | /new_session, /stage_*, /report, /evidence, /abort | integration/static | Not alternative task ingress; disabled or migrated; no RUSTURISTO-C1 hardcode |
| T09 | TelegramDispatchBridge | static/unit | No direct dispatch_plan; adapter-backed preview/approval |
| T10 | Dispatcher not public ingress | static/unit | No HTTP server; call without authorized context rejected; adapter alone initiates execute |
| T11 | PLAN vs EXECUTE | integration/mock | PLAN: 0 POST /session; EXECUTE: session only after approval checks |
| T12 | Evidence returned to UAT Core | integration/mock | Task/request/session/model/status/hash linked; result without evidence cannot become DONE |
| T13 | Failover/errors | unit/mock | 429/quota → eligible same-role free backup; 400/401/403/500/network/timeout/unknown → no retry; no paid fallback |
| T14 | Deadline, cleanup, cancellation | unit/mock | Timeout → BLOCKED/TIMEOUT; sessions aborted; successful session not aborted; cancellation reflected |
| T15 | Recovery/idempotency | integration/unit | Same idempotency_key creates no duplicate session; restart cannot mark success without evidence |
| T16 | Telegram authorization | unit/static | Unauthorized user/chat creates no Task and calls no adapter; task result scoped to chat |
| T17 | Audit/secret hygiene | unit | Audit has metadata only, no payload/tokens/Authorization/Basic Auth/secret values |
| T18 | Backward compatibility | unit | Existing read-only commands and TaskStore tests remain valid; old staging endpoints safely disabled or isolated |

### What tests can prove

- No direct OpenCode calls from bot.py and telegram_interface.py.
- Unified Telegram → UAT Core → Host Adapter → Dispatcher path on mock level.
- Fail-closed on registry, project auth, approval and permission map failures.
- Permission rules/tools are passed to mock OpenCode and no OpenCode calls occur on denial.
- Canonical Task/Approval/ExecutionRequest/Evidence and hash binding.
- Failover/cleanup/cancel/recovery logic on mock server.

### What tests cannot prove

- That real OpenCode 1.19.6 applies opencode_permission_rules and blocks reads outside allowlist.
- That a real model cannot ignore prompt restrictions.
- That live Telegram uses the new route.
- That network access to OpenCode is blocked except through the Adapter.
- That real OpenCode API accepts permission map in the chosen request field.

These remain UNVERIFIED until runtime evidence is obtained.

## 8. Риски и меры снижения

| Риск | Severity | Мера |
|---|---|---|
| Existing untracked dispatcher.py, telegram_interface.py and tests may be overwritten | CRITICAL | Freeze current state before Stage B; no reset/clean/checkout; edit only approved files |
| Overlap with `tasks/DISPATCHER_SAFETY_REPAIR.md` limiting dispatcher.py/test_dispatcher.py | HIGH | Agree ownership/order before changing shared files; do not mix diffs silently |
| OpenCode 1.19.6 may not support path-level permission injection | HIGH | Verify runtime API; do not enable execution until proven; HOLD if unsupported |
| No active_verified projects in registry | HIGH | No production execution; use mock fixtures; separate owner decision for activation |
| Direct OpenCode calls remain in diagnostics/scripts | MEDIUM | Move diagnostics to adapter read-only endpoints or disable; keep test scripts clearly isolated |
| Approval in memory; no durable replay protection | HIGH | Persist lifecycle in UAT Core/TaskStore; expiry, one-time nonce, idempotency and hash checks |
| Bot blocks synchronously during execution | MEDIUM | Do not rewrite UAT Core; preserve initial model or separately approve queue |
| Secrets leak through errors/logs | HIGH | Safe error serializers; tests for tokens/headers; never read .env |
| bot.py change could affect production Telegram service | MEDIUM | Repository source only; no deploy/restart/live service change without separate permission |
| stage_qa NameError due to missing import | MEDIUM | Fix only if endpoint is within approved scope; otherwise document and do not use |
| Incomplete recovery after process crash | MEDIUM | Persist status/evidence/idempotency; never mark RUNNING successful without evidence |

## 9. План независимого QA

### Этап C — Security Engineer (read-only)

1. Проверить Stage B diff: только согласованные файлы изменены; untracked state сохранён.
2. Статический поиск:
   - нет `oc()`, `oc_post()`, `OpenCodeClient`, `dispatch_plan` в bot.py;
   - нет прямого Dispatcher-вызова из telegram_interface.py;
   - Dispatcher не поднимает HTTP server и не является публичным ingress;
   - только adapter.py/execution_pipeline.py вызывают execution path.
3. Проверить реальный путь авторизации:
   - `resolve_project()` вызывается до OpenCode;
   - `authorize_path()`/permission rules применяются на execution path;
   - approval проверяется до dispatch;
   - caller-controlled absolute directory отсутствует.
4. Проверить fail-closed:
   - registry/approval/permission denial → нет сессий и сообщений;
   - ошибки не содержат секретов;
   - unknown fields/statuses отклоняются.
5. Проверить evidence/audit:
   - evidence связан с task/request/plan/session;
   - raw artifact отделён от verdict;
   - audit не содержит payload/секретов.

### Этап D — QA Engineer (только после отдельного разрешения на тесты)

Предложенные команды:

```bash
cd /root/UNIVERSAL-AI-TEAM
python -m unittest discover -s tests/host-adapter -p 'test_*.py' -v
python -m unittest discover -s tests/opencode -p 'test_*.py' -v
python -m unittest discover -s tests/telegram-bot -p 'test_*.py' -v
python -m unittest discover -s tests/integration -p 'test_*.py' -v
```

Дополнительно:

- зафиксировать `git status --short`, `git diff --check`, полный diff;
- сохранить raw output тестов;
- проверить, что тесты не делают live HTTP-вызовов к OpenCode/Telegram/GitHub;
- проверить отсутствие `__pycache__`/побочных файлов в staged или unintended paths;
- явно разделить unit/mock evidence и runtime evidence.

### Runtime-проверка — только после отдельного разрешения

1. Проверить OpenCode 1.19.6 API: принимает ли он permission rules на уровне message/session/agent.
2. Проверить фактический отказ read/glob/grep за пределами allowed_paths и для .env.
3. Проверить, что агент не может обойти адаптер через сеть.
4. Проверить live Telegram → UAT Core → Host Adapter → OpenCode на тестовом проекте без mutation.
5. Проверить failover, timeout, abort, restart/recovery и evidence на реальном mock/live runtime в согласованной среде.
6. Только после этого рассматривать mutation operations и обновление registry.

## 10. Рекомендация и gate следующего этапа

Stage A рекомендует остановиться и запросить утверждение результатов и отдельное разрешение на Stage B.

Перед реализацией согласовать:

1. Точный перечень файлов Stage B.
2. Решение по пересечению с `tasks/DISPATCHER_SAFETY_REPAIR.md` для dispatcher.py и test_dispatcher.py.
3. Политику старых Adapter endpoints и Telegram staging-команд: отключить или перевести на pipeline.
4. Подтвердить, что Stage B меняет только исходники в репозитории, не развёрнутый production Telegram service и не запускает сервисы.
5. Признать path-level enforcement незавершённым до runtime-проверки OpenCode.

**Итог Stage A:** архитектурная карта и план готовы; реализация не начиналась; файлы не изменялись; тесты не запускались.

**Текущий gate: `IMPLEMENTATION_HOLD`.** Следующий этап не запускается автоматически. Требуется отдельное разрешение владельца на точный scope.
