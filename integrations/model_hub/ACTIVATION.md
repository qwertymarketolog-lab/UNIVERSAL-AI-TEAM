# UAT Model Hub — OPERATIONAL ACTIVATION (Phase 3)

Точные команды для перевода Hub из LOCAL READY в фактически подключённое
состояние. Все команды выполняет **владелец** в терминале; этот файл не
запускает их и не изменяет пользовательские конфиги автоматически.

---

## 1. Запуск UAT Model Hub

```bash
cd ~/UNIVERSAL-AI-TEAM-INTEGRATION
export UAT_MODEL_HUB_TOKEN="$(openssl rand -hex 24)"   # сгенерировать безопасный токен
python3 -m integrations.model_hub.server --host 127.0.0.1 --port 8787
```

Сервер слушает **только** `127.0.0.1:8787`. Без `UAT_MODEL_HUB_TOKEN` — отказ (401).

## 2. Проверка OpenCode (версия обязательна 1.19.6)

```bash
opencode --version            # должно вывести именно 1.19.6
```

## 3. Получение каталога моделей через Hub (smoke test, БЕЗ платного inference)

```bash
curl -s -H "Authorization: Bearer $UAT_MODEL_HUB_TOKEN" \
  http://127.0.0.1:8787/v1/models | jq '.data[].id'
```

Ожидается: полный объявленный реестр из 46 моделей без дубликатов —
`opencode/*` (11), `beget/*` (32), `anymodel/*` (3). Все записи отображаются как
объявленные (UNKNOWN price/availability, UNVERIFIED); это не означает
доступность или разрешение на inference.

## 4. Маршрутизация моделей OpenCode

Модели opencode/* не направляются через UAT Model Hub. Бесплатные модели OpenCode требуют выполнения самим OpenCode; проксирование их через Hub превращает Hub во внешний API-клиент и не является поддерживаемым маршрутом.

Если текущие агенты используют uatmodelhub/opencode/*, выполните из корня репозитория:

```bash
bash scripts/restore-opencode-native-free-routing.sh
```

Скрипт сохраняет backup и меняет только ссылки на модели OpenCode в полях model и small_model. Остальные провайдеры, ключи и параметры не затрагиваются. После выполнения полностью перезапустите OpenCode. При необходимости подключите родной провайдер через /connect.

Model Hub может продолжать показывать декларативный каталог из 46 записей. Это не означает, что все эти модели могут исполняться через Hub:
- opencode/* — только нативный провайдер OpenCode;
- beget/* — заблокированы для inference при allow_paid_execution=False;
- anymodel/* — HOLD при недоступности каталога/Cloudflare 1010;
- неизвестные цена, доступность или квота — DENY.

## 5. Проверка Sleepytoken CLI (без `sleepytoken run`)

```bash
sleepytoken --version
sleepytoken --help
sleepytoken run --help
```

Custom agent (не запускать сейчас, только для справки):

```toml
# ~/.sleepytoken/config.toml — пример; НЕ изменять автоматически
[agents.uat]
command = ["python3", "-m", "integrations.opencode.sleepytoken_bridge", "--yes", "{prompt}"]
```

## 6. AnyModel catalog (только чтение, ключ не выводить)

Безопасный источник авторизации — **только** переменная окружения `ANYMODEL_API_KEY`
процесса Model Hub. Ключ НЕ записывается в исходники, JSON-конфиги, логи или Git.

### 6.1 Инструкция владельцу — задать ключ (выполнять ВНЕ этой сессии)

Ключ уже задан в OpenCode через `{env:ANYMODEL_API_KEY}`; для Model Hub задайте его
в окружении процесса, который запускает Hub (отдельная сессия владельца):

```bash
# Владелец выполняет вручную (значение ключа здесь НЕ указывается и НЕ выводится):
export ANYMODEL_API_KEY='<КЛЮЧ_ИЗ_БЕЗОПАСНОГО_ИСТОЧНИКА>'
# затем запустить Model Hub в этой же сессии, чтобы он унаследовал переменную:
export UAT_MODEL_HUB_TOKEN="$(openssl rand -hex 24)"
python3 -m integrations.model_hub.server --host 127.0.0.1 --port 8787
```

После запуска ключ передаётся в `AnyModelCatalogClient` через `os.environ` и
используется только для авторизации в `GET https://anymodel.org/v1/models`.
Ключ никогда не сериализуется: не попадает в `catalog.json` (persistence-store),
в JSON-ответы сервера, в логи и в `to_dict()`.

### 6.2 Проверка (только чтение, без платного inference)

```bash
python3 - <<'PY'
import os
from integrations.opencode.provider_policy import AnyModelCatalogClient
c = AnyModelCatalogClient(env=os.environ)
print("catalog_ok" if c.fetch_raw() else "none")
PY
```

Если API вернёт HTML login page или потребует иной auth — **HOLD**, не обходить.
Фиктивный ключ НЕ создавать: при отсутствии ключа синхронизация корректно
возвращает `unavailable` и не удаляет существующие записи.

---

## Статусы (факт, без mock)

- LOCAL READY — VERIFIED (273 теста, сервер на 127.0.0.1).
- DISPATCHER READY — VERIFIED на mock upstream (реальный `OpenCodeDispatcher`).
- ANYMODEL CATALOG READY — VERIFIED на mock catalog (синхронизация).
- OPENCODE READY — HOLD: не проверен live (`opencode`/`curl`/внешние файлы запрещены в сессии).
- SLEEPYTOKEN READY — HOLD: live CLI не проверен.
- LIVE INFERENCE READY — NOT TESTED — PAID/LIVE REQUESTS PROHIBITED.