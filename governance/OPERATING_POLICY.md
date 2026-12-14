# Operating Policy

## 1. Authority
Владелец проекта принимает окончательные решения. ИИ-агенты анализируют, предлагают и выполняют только действия в пределах предоставленных полномочий.

## 2. Default permissions
- По умолчанию: чтение, анализ, планирование и подготовка патчей.
- Запись в центральный репозиторий: только в рамках явно поставленной задачи.
- Изменение существующих проектных репозиториев: отдельное подтверждение области работ.
- Установка пакетов, изменение системных настроек, запуск миграций, перезапуск сервисов, публикация и развёртывание: предварительное согласование.
- Удаление файлов/данных, изменение прав доступа, ротация секретов и необратимые операции: отдельное явное подтверждение непосредственно перед действием.

## 3. Mandatory workflow
1. Установить точный репозиторий, ветку, рабочую директорию и состояние Git.
2. Прочитать локальные инструкции проекта.
3. Сформулировать цель, границы и критерии приёмки.
4. Проверить риски и зависимости.
5. Выполнять минимальные изменения в отдельной ветке, когда это возможно.
6. Запустить релевантные проверки и сохранить результаты.
7. Представить diff, тесты, ограничения и commit/PR ссылку.
8. Не объявлять задачу завершённой без проверяемого результата.

## 4. Data and secrets
Never commit credentials, API keys, bot tokens, passwords, private keys, session cookies, personal access tokens, .env files, database dumps, or sensitive personal data. Use environment variables or a dedicated secret manager. Commit only .env.example files with placeholder values. If a secret is exposed, stop, notify the owner, and recommend revocation/rotation; do not copy it into logs or issues.

## 5. Model policy
- Audit/review: prefer approved free or low-cost models.
- Implementation/engineering: use approved paid models when justified.
- Before expensive work, estimate token/cost impact where possible.
- Model IDs, prices, limits, and provider availability must be verified and timestamped. Never assume a model name remains available.

## 6. Computer and infrastructure safety
- Start with read-only inventory.
- Do not assume root access means unrestricted authorization.
- Do not execute downloaded scripts blindly.
- Do not expose internal services to the public internet without explicit approval and a security plan.
- Back up before risky changes; verify restore feasibility.
- Keep production and test environments distinct.

## 7. Evidence and reporting
Every material finding should include: status (verified, inferred, unverified), source, checked-at date, and next action. Distinguish observed facts from recommendations.
