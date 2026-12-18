---
description: Переключить провайдера на UAT-ANYMODEL — независимый провайдер AnyModel (fail-closed, только нулевая цена).
---

Ты переключаешь провайдера текущей команды UNIVERSAL-AI-TEAM на **UAT-ANYMODEL**
(независимый провайдер AnyModel API).

Это выбор ПРОВАЙДЕРА, а не смена модели Lead и не приравнивание к OpenCode
Free. UAT-ANYMODEL — отдельный и независимый от UAT-OPENCODE провайдер.

Обязательный контракт (fail-closed, всё через единый admission gate
`provider_policy`):

- Модели получаются только через существующий `AnyModelCatalogClient`
  (`provider_policy.py`) с доверенного endpoint `https://anymodel.org/v1`.
- API-ключ читается ИСКЛЮЧИТЕЛЬНО из env (`ANYMODEL_API_KEY`), никогда не
  выводится и не копируется.
- Допускаются ТОЛЬКО модели, у которых одновременно:
  * свежий каталог (не старше `max_catalog_age_seconds`);
  * активный статус модели;
  * подтверждённый inference/runtime (`inference_verified_models`);
  * входная цена == 0 И выходная цена == 0.
- Устаревший каталог, неизвестная цена, ненулевая цена, неактивная модель,
  отсутствие inference-проверки = DENY (fallback на OpenCode Free-модель НЕ
  является автоматическим платным переключением; платные модели запрещены).
- Аудитор остаётся на бесплатном `opencode/nemotron-3.5-lightning-free`.
- Router-алиасы AnyModel (`auto`/`router`/`any`/`*`) запрещены — только явные
  catalog model ID.

Совместимость: выбор провайдера НЕ изменяет существующие role-to-model mapping
в `config/model-routing.json`. FREE-5 и BEGET-6 сохранены.

Источники:

- `integrations/opencode/provider_switch.py` — выбор трёх провайдеров.
- `integrations/opencode/provider_policy.py` — единый admission gate.
- `config/model-routing.json` — `provider_policy.anymodel` и `role_candidates`.
- `integrations/opencode/openCodeProvider.example.jsonc` — пример регистрации
  провайдера `anymodel` в OpenCode (key через env, без секрета).

После переключения подтверди одной строкой активный провайдер (UAT-ANYMODEL),
что допускаются только модели с нулевой ценой и свежим каталогом, и что
автоматический платный fallback отключён. Не выполняй платных inference-запросов.
Работай в READ_ONLY до отдельного указания владельца.