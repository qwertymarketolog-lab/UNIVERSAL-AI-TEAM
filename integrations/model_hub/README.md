# UAT Model Hub — подключение к OpenCode

## 1. Запуск локального Gateway

```bash
cd ~/UNIVERSAL-AI-TEAM-INTEGRATION
export UAT_MODEL_HUB_TOKEN='<сгенерировать безопасный токен>'
python3 -m integrations.model_hub.server --host 127.0.0.1 --port 8787
```

Сервер слушает **только** `127.0.0.1:8787`. Без токена сервер отказывает (401).

## 2. Проверка Gateway

```bash
# список моделей
curl -s -H "Authorization: Bearer $UAT_MODEL_HUB_TOKEN" \
  http://127.0.0.1:8787/v1/models

# не-streaming chat
curl -s -H "Authorization: Bearer $UAT_MODEL_HUB_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"opencode/deepseek-v4.1-flash-free","messages":[{"role":"user","content":"hi"}]}' \
  http://127.0.0.1:8787/v1/chat/completions
```

> `curl` запрещён в этой среде; команды приведены для ручного запуска владельцем
> вне ограничений сессии.

## 3. Регистрация провайдера в OpenCode (вручную)

Применить `integrations/model_hub/opencode-gateway.example.jsonc` к
`~/.config/opencode/opencode.json` (НЕ автоматически): добавить блок

```jsonc
"provider": {
  "uatmodelhub": {
    "npm": "@ai-sdk/openai-compatible",
    "name": "UAT Model Hub",
    "options": {
      "baseURL": "http://127.0.0.1:8787/v1",
      "apiKey": "{env:UAT_MODEL_HUB_TOKEN}"
    }
  }
}
```

Затем перезапустить OpenCode.

## 4. Команда проверки в OpenCode

Выполнить `/uat-model-hub-check` — проверяет видимость провайдера и список
моделей через `/v1/models`.

## Статусы
- LOCAL READY: сервер запускается на 127.0.0.1 (тесты).
- OPENCODE READY: требует ручного применения конфигурации + restart (UNVERIFIED в сессии).
- DISPATCHER READY: gateway→HubRouter→provider_policy→Dispatcher контракт (тесты; live Dispatcher UNVERIFIED).
- SLEEPYTOKEN READY: bridge через SleepytokenAdapter (тесты; live CLI UNVERIFIED).
- LIVE INFERENCE READY: НЕ выполняется (запрет платных запросов).