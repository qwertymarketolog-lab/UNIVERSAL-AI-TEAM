# UAT — Computer Interaction Layer & Control Center — Approved Decision

- Status: APPROVED (decision recorded only; implementation deferred)
- Date: 2026-12-16
- Repository: `/root/UNIVERSAL-AI-TEAM`

> Architecture implementation is deferred until GPT Arena Recovery is completed.
> This file records the owner-approved direction only; no runtime, code, service or
> integration changes are authorized by it.

## Approved decisions

1. UAT Core сохраняется как центральное ядро.
2. OpenCode остаётся действующим coding executor.
3. OpenHands исследуется как альтернативный coding executor.
4. OpenSky (icodehq) исследуется как Computer Use Runtime.
5. Freefall рассматривается как дополнительный эксперимент.
6. OpenAI Skydive используется как эталон real-time computer interaction.
7. UAT Control Center создаётся как собственный единый интерфейс управления командой.

## Target architecture

`UAT Control Center → UAT Core → Execution Boundary → сменные исполнители`

UAT Core контролирует:

- Lead / Coder / Reviewer / QA;
- назначение моделей;
- разрешения;
- approvals;
- бюджет и квоты;
- checkpoints;
- pause / resume / cancel;
- Evidence и аудит.

Исполнители не имеют права самостоятельно обходить UAT Core.

## Deferred work

- Архитектурная реализация откладывается до завершения GPT Arena Recovery.
- Документ `docs/architecture/UAT_COMPUTER_INTERACTION_LAYER.md` (и ADR при необходимости)
  создаётся только после завершения GPT Arena Recovery.
- Не заменять UAT Core; не внедрять новые runtime; не изменять OpenCode, Dispatcher,
  Host Adapter и Telegram; не подключать платные API; не запускать Computer Use на
  реальном рабочем столе.

## Process and acceptance (when resumed)

- Lead → один Coder → независимый Reviewer → исправления → повторный Reviewer.
- Результат `UAT_COMPUTER_INTERACTION_ARCHITECTURE_RECORDED` — только после проверки
  документов независимым Reviewer.
