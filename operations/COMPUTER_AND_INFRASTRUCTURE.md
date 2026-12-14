# Computer and Infrastructure Management

## Confirmed host snapshot

Read-only inventory collected 2026-12-14 from the user's terminal.

- OS environment: Kali Linux (reported by shell prompt).
- Local account used in paths and prompt: `root`.
- OpenCode version: 1.19.6 (reported in `/root/AI-TEAM/LLM-INVENTORY.md`).
- OpenCode configuration path: `/root/.config/opencode/opencode.json` (path reported; configuration contents not copied).
- Local AI tooling directory: `/root/AI-TEAM`.
- Central repository checkout: `/root/UNIVERSAL-AI-TEAM`.

## Confirmed project and worktree locations

See [Project Registry](../registry/PROJECTS.md) for the verified local paths and Git relationships.

Important: JAMP uses linked Git worktrees under the common repository rooted at `/root/JAMP-dashboard-run`. Never treat the worktrees as isolated repositories when changing branches or refs.

## Telegram control plane

- Bot source path: `/root/AI-TEAM/rusturisto-telegram-control/bot.py`.
- Model inventory path: `/root/AI-TEAM/LLM-INVENTORY.md`.
- Bot was not launched or functionally tested as part of this inventory.
- Token loading, Telegram API calls, OpenCode calls and command handlers require a separate source review before operational changes.
- Never copy `.env` files, tokens, chat credentials or private configuration values into this repository.

## Not yet inventoried

The following remain unknown and must not be assumed: hostname, Kali release/kernel, hardware details, storage layout, network interfaces, Docker/container inventory, active services, listening ports, backup/restore status, SSH configuration and actual runtime status of Telegram/OpenCode services.

## Inventory fields

- machine ID / hostname (avoid publishing public IPs unless needed);
- OS and version, architecture, hardware summary;
- roles: development, test, staging, production;
- project checkouts and their verified Git remotes;
- services, ports, containers and dependencies;
- backup locations, last successful backup and restore test;
- access method and responsible owner (never credentials);
- last checked timestamp and evidence source.

## Safe operating sequence

1. Read-only discovery.
2. Classify environment and business impact.
3. Identify affected services and dependencies.
4. Propose exact change and rollback.
5. Obtain approval.
6. Back up or snapshot when appropriate.
7. Apply the smallest change.
8. Verify health and report evidence.

Do not store passwords, SSH private keys, tokens, recovery codes or full secret-bearing configuration files in this repository.
