# UAT Model Hub — подключение к OpenCode

## Важное разделение маршрутов

**Модели OpenCode (opencode/*) должны вызываться непосредственно встроенным провайдером OpenCode.** Не назначайте их как uatmodelhub/opencode/*: бесплатные модели OpenCode требуют выполнения через сам OpenCode, а не через сторонний прокси-клиент. Model Hub не является прокси для OpenCode-hosted free tier.

Если агенты уже используют uatmodelhub/opencode/*, владелец может выполнить из корня репозитория:

```bash
bash scripts/restore-opencode-native-free-routing.sh
```

Скрипт создаёт резервную копию глобального конфига и меняет только значения полей model/small_model, начинающиеся с uatmodelhub/opencode/, на opencode/. Ключи, токены, Beget-маршруты и остальные настройки не меняются. После этого полностью перезапустите OpenCode. При необходимости выполните /connect и подключите родной провайдер OpenCode.

## Роль Model Hub

Model Hub предоставляет локальный OpenAI-compatible gateway для тех upstream-провайдеров, для которых настроены отдельные адаптеры и подтверждены условия допуска. Само присутствие модели в каталоге или в GET /v1/models не означает, что она исполнима.

Текущая безопасная политика:
- OpenCode free: использовать нативный провайдер OpenCode, не проксировать через Hub.
- Beget: inference остаётся запрещённым, пока отдельно не будет получено разрешение владельца; allow_paid_execution=False сохраняется.
- AnyModel: HOLD при Cloudflare 1010; не обходить блокировку.
- UNKNOWN price, availability или quota: DENY.

## Проверка Model Hub (только каталог, без inference)

```bash
curl -s -H "Authorization: Bearer $UAT_MODEL_HUB_TOKEN" \
  http://127.0.0.1:8787/v1/models
```

Успешный ответ подтверждает только доступность каталога и авторизацию, но не работоспособность генерации.


## FREE-only seven-agent OpenCode profile

To switch the seven configured agents away from blocked Beget/AnyModel/Hub model
catalog entries and onto native OpenCode free-tier routes, run:

```bash
bash scripts/apply-opencode-free-team-profile.sh
```

The default is a **dry run**. Review the proposed seven routes and catalog counts.
Apply only after review:

```bash
bash scripts/apply-opencode-free-team-profile.sh --apply
```

The migration:
- changes only the four reported Beget agent routes: architect, coder, lead and qa;
- keeps auditor, build and designer routes unchanged;
- keeps all seven agent definitions, prompts and other settings;
- empties the declared model lists for Beget, AnyModel and UAT Model Hub so
  blocked/held catalog entries are no longer offered in the model picker;
- preserves those provider definitions, endpoints and environment-variable
  references, including the UAT Model Hub connection for later reactivation;
- does not change the global model, default agent, paid-execution policy,
  automatic paid fallback, credentials or tokens.

A timestamped backup is created before applying. Roll back with the exact
backup path printed by the script:

```bash
cp -p ~/.config/opencode/opencode.json.backup-free-team-TIMESTAMP \
  ~/.config/opencode/opencode.json
```

After applying, fully restart OpenCode manually. This migration does not make
inference calls. The free-tier model IDs are selected from the owner's reported
OpenCode catalog; only `opencode/deepseek-v4.1-flash-free` has a confirmed
successful inference smoke test in the current project evidence. The other
assigned free routes still require owner-side runtime verification. The
migration also does not guarantee that all ten native models appear in every
UI view: OpenCode's runtime/account model availability and picker filtering
remain separate from the provider catalogs edited here.
