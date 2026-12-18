---
description: Проверить подключение провайдера UAT Model Hub в OpenCode (read-only, без inference).
---

Ты проверяешь подключение провайдера **uatmodelhub** (UAT Model Hub) в OpenCode.

Шаги проверки (READ_ONLY, без платного inference):

1. Проверь, что в конфигурации OpenCode присутствует провайдер `uatmodelhub`
   с `baseURL = http://127.0.0.1:8787/v1` и apiKey только через
   `{env:UAT_MODEL_HUB_TOKEN}`. Не выводи сам токен.
2. Проверь доступность endpoint `http://127.0.0.1:8787/v1/models`.
3. Сверь список моделей, возвращаемый Hub, с каталогом
   `integrations/model_hub/` (только бесплатные подтверждённые модели
   допускаются; unknown/paid/устаревшие — DENY).
4. Не выполняй платных запросов и не меняй конфигурацию.

Источники:

- `integrations/model_hub/README.md` — команды запуска и проверки.
- `integrations/model_hub/server.py` — локальный gateway.
- `integrations/model_hub/gateway.py` — OpenAI-compatible endpoints.
- `integrations/model_hub/router.py` — маршрутизация (L1–L6, FREE-5/BEGET-6).

Если провайдер не виден или endpoint недоступен — сообщи фактический статус
(HOLD) и точную команду для ручной проверки владельцем. Не заявляй о работающем
подключении без подтверждения.