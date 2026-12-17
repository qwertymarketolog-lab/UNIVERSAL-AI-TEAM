# UAT AI Command Center — Product & Dashboard Specification

Status: **APPROVED CONCEPT / NOT YET IMPLEMENTED**
Owner approval: The owner approved this product direction and documentation record on 2026-12-17.
Canonical governance repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
Target implementation repository: `UNIVERSAL-AI-TEAM-INTEGRATION` (local repository reported by owner; remote GitHub mapping still to be confirmed).
Document purpose: authoritative product scope for the UAT Dashboard frontend and its integration with the existing UAT components.

## 1. Product vision

Build **UAT AI Command Center**: one understandable, modular control panel for the Universal AI Team infrastructure. It is not merely a model list or a decorative monitoring page. It must provide a clear operational view and safe controls over agents, tasks, model infrastructure, routing, performance, budgets, configuration and security.

Approved direction:
- Visual style: **C — Futuristic AI Command Center**.
- Application structure: **Modular**, presented as one coherent application.
- Primary priority: **Full infrastructure control**.
- Usability: simplified, clear, low-clutter interface. Keep advanced details behind drill-downs; do not remove approved capabilities.
- Themes: Dark and Light, switchable immediately using a visible button in the top bar. Apply consistently to every module and persist the user's choice across restarts.
- Languages: Russian and English in the first release; architecture must support additional languages. Russian is the default initially. Provide a visible language selector. Translate all UI labels, navigation, buttons, help, statuses, validation and error messages. Do not translate provider IDs, model IDs, API paths, code identifiers or raw logs.

## 2. Information architecture — 16 modules / 5 zones

### I. Control Center
1. **Overview** — concise system summary: service health, agent status, active/queued tasks, provider health, model availability, budget/quota summary and recent critical events.
2. **System Health** — process/API health, response latency, last successful check, freshness and error state for each component.
3. **Live Activity** — recent events, task transitions, configuration changes and alerts; live updates only when backed by a real event source.

### II. AI Operations
4. **AI Team** — roles, agent specializations, assigned model/provider, level, status and evidence-backed performance. Preserve all existing roles and mappings unless the owner explicitly approves a change.
5. **Task Center** — Sleepytoken/UAT task queue and lifecycle: QUEUED, RUNNING, COMPLETED, FAILED, BLOCKED, CANCELLED. Show task details, attempts, timestamps and failure reasons. Retry, pause or cancel only when the existing execution API genuinely supports the operation and its safety policy permits it.
6. **Dispatcher** — visibility into the existing UAT Dispatcher: selected team/route, role assignments, chosen models, policy decisions, stage outcomes and block reasons. Do not create a second Dispatcher or bypass the existing Dispatcher/provider policy.
7. **Execution History** — searchable execution records, sessions, stage results, duration, errors and links to available evidence.

### III. Model Infrastructure
8. **Model Hub** — canonical model catalog with model ID, provider, availability, pricing (input/output), quota, verification, capabilities, context window, last checked and source. Support safe add/edit/delete where the existing management API permits; protect system-critical records.
9. **Providers** — separate views for OpenCode, AnyModel and Beget, including connection/catalog status, endpoint metadata, last successful sync, latency/errors and credential status without exposing secrets.
10. **Routing** — explainable view of routing rules, eligible candidates, policy decisions and route outcomes. No hidden or invented fallback.
11. **Team Levels** — preserve the two distinct profiles: **FREE-5 (L1–L5)** and **BEGET-6 (L1–L6)**. Keep the Auditor fixed to `opencode/nemotron-3.5-lightning-free`. Existing role/model mappings must not be silently rewritten.

### IV. Performance & Finance
12. **Model Ranking** — Top 10 leaderboard based only on measured, timestamped benchmark/execution evidence. Show sample count and methodology. Do not rank models with insufficient evidence as if proven.
13. **Benchmarks** — controlled comparisons for coding, debugging, architecture analysis, testing and multi-step tasks. Paid tests require separate explicit owner authorization.
14. **Budget & Quotas** — actual costs, currency, limits, usage and remaining quota with source and freshness. Unknown values must remain UNKNOWN, never be represented as zero or unlimited.

### V. Administration
15. **Logs & Audit** — operational errors, security events, model/route/config changes and actor/time details. Never log credentials or tokens.
16. **Settings & Security** — authentication, roles/permissions, policy settings, backup/restore and configuration rollback. Separate read-only access from mutation privileges.

## 3. Main screen requirements

The Overview must answer, at a glance:
- Is the UAT infrastructure working?
- Which agents are available, unavailable or unknown?
- Which tasks are running or waiting?
- Which providers, routes and models are actually available?
- What are the verified resource usage and costs?
- What requires owner attention?

Use compact status cards, clear labels, restrained charts and a recent-events panel. Selecting a card opens the relevant module. Avoid a wall of tables, excessive neon decoration or controls that do nothing.

## 4. UX and visual system

- Futuristic but restrained command-center aesthetic: dark graphite/navy surfaces, readable typography, restrained blue/violet accents and clear status colors.
- Light theme must be a complete first-class theme, not an inverted or partially styled afterthought.
- Persistent top bar: product identity, current environment, theme switch, language selector and user/session controls.
- Persistent, collapsible side navigation grouped into the five zones above.
- Responsive layout for desktop and tablet; essential monitoring and task status should remain usable on narrow screens.
- Use progressive disclosure: summary first, details on demand.
- Consistent cards, tables, filters, forms, dialogs, empty states, loading states and error states.
- Every visible action must work, be permission-checked and report its actual result. No decorative/inert buttons.
- Clearly distinguish VERIFIED, UNVERIFIED, UNKNOWN, STALE and ERROR states. Do not imply that planned or untested integrations are live.

## 5. Localization requirements

- First-release locales: `ru` and `en`; default locale: `ru`.
- Use centralized translation resources (for example JSON dictionaries) and stable translation keys; do not scatter literal UI strings through components.
- Provide a language selector in the top bar and persist the selected locale.
- Format dates, times and numbers according to locale; preserve canonical raw values for IDs, prices and logs.
- Missing translations must fall back predictably and be detectable in tests.
- Design the localization system so further languages can be added without modifying business logic.

## 6. Integration and architecture constraints

The frontend is a client of the existing UAT management/control APIs. It must not duplicate business logic or create parallel execution infrastructure.

Existing components remain authoritative:
- UAT Model Hub — single model catalog and model gateway.
- Existing UAT Dispatcher — single execution coordinator.
- Existing provider policy/admission checks — mandatory authorization gate.
- Existing Sleepytoken adapter — only approved integration path for Sleepytoken.
- Existing FREE-5 / BEGET-6 team profiles — source of truth for levels and mappings.
- Existing configuration store, journal and backup/rollback facilities — source of truth for configuration mutations.

Rules:
1. Frontend never calls model providers directly.
2. Do not create a second Model Hub, Router, Dispatcher or task queue.
3. All writes go through the existing Management API or a separately approved API extension.
4. Enforce authorization and validation server-side; hiding a button is not access control.
5. Never expose provider tokens/secrets to browser code, HTML, logs or API responses.
6. Keep local services loopback-only unless remote access is separately threat-modeled and approved.
7. Display data source, last-checked time and freshness for operational status.
8. Do not claim real-time updates unless a real polling/event mechanism exists.
9. Do not invent capabilities where backend APIs do not yet support them; mark them planned/disabled with a reason.

## 7. Safety, routing and cost invariants

- Unknown price is not free; unknown quota is not available; unknown health is not healthy.
- UNKNOWN/stale price, quota, availability or verification must fail closed for execution eligibility.
- No automatic paid fallback.
- Paid inference or paid benchmark execution requires explicit owner approval for the specific operation and spend.
- Keep OpenCode, AnyModel and Beget routes independent.
- Preserve FREE-5 and BEGET-6 as separate profiles.
- Auditor remains `opencode/nemotron-3.5-lightning-free`.
- System-critical records and safety policies must be protected from accidental deletion or mutation.
- Configuration changes require validation, backup, journal entry and a recoverable rollback path.

## 8. Delivery plan

### Stage 1 — Foundation
- Inspect the existing dashboard backend, routes, data contracts and current frontend.
- Build the unified application shell, navigation, responsive layout, design tokens, Dark/Light switch and RU/EN localization.
- Implement Overview using only verified existing API data.
- Preserve the existing backend and avoid unrelated refactors.

### Stage 2 — Operations
- AI Team, Task Center, Dispatcher visibility and Execution History.
- Enable only actions backed by existing APIs and policy checks.

### Stage 3 — Model Infrastructure
- Model Hub, Providers, Routing and Team Levels.
- Preserve existing mappings and the three independent routes.

### Stage 4 — Performance and Administration
- Ranking, Benchmarks, Budget & Quotas, Logs & Audit, Settings & Security.
- Integrate measured evidence and existing backup/rollback mechanisms.

Each stage requires independent tests, integration verification and a concise evidence report before proceeding. No stage is considered complete based on mock data or screenshots alone.

## 9. Acceptance criteria

- [ ] One coherent dashboard with all 16 modules grouped into the five approved zones.
- [ ] Simple, understandable interface; summary first and details on demand.
- [ ] Dark/Light toggle works across all modules and persists after reload/restart.
- [ ] Russian/English selector works across all modules and persists; Russian is the initial default.
- [ ] Localization architecture supports additional languages.
- [ ] Overview values are sourced from real APIs and show freshness/unknown states.
- [ ] AI Team and Team Levels preserve existing mappings and Auditor assignment.
- [ ] Model Hub and Providers show truthful availability, pricing, quota and verification.
- [ ] Routing view represents the three independent routes and existing policy decisions.
- [ ] Task Center and Dispatcher use existing execution components only.
- [ ] Ranking/Benchmarks are evidence-based; no fabricated scores.
- [ ] Budget displays only sourced costs and quotas.
- [ ] Mutations are server-authorized, validated, backed up and journaled.
- [ ] Secrets never reach the frontend or logs.
- [ ] No second Dispatcher, Router, Model Hub or task queue.
- [ ] No automatic paid fallback or unapproved paid execution.
- [ ] All visible controls have verified behavior; tests cover both themes, both locales, permissions, error/empty/unknown states and core integrations.

## 10. Scope and approval boundary

This document records the approved product concept and requirements. It does **not** authorize implementation, deployment, remote network exposure, global configuration changes, paid inference, or modifications to the local integration repository. Those require a separate scoped implementation task and verification plan.

The current technical dashboard is an initial backend/management surface, not evidence that all 16 modules or their integrations are implemented.
