# ADR-0010 — Telegram-first owner control interface

- Status: accepted
- Date: 2026-12-14
- Owner / approver: Repository owner (explicit decision in conversation)
- Scope: UNIVERSAL-AI-TEAM owner-facing control interface

## Context

The owner intends to operate the AI team primarily from a phone. Requiring a terminal emulator and installing Python/Git/packages in Termux would add friction and is unnecessary for the planned architecture. Existing AI execution and host resources are on Kali Linux, with OpenCode as the intended agent runtime and a Telegram bot source already identified for inspection.

## Decision

1. The Telegram app on the owner's phone is the primary owner-facing interface for the AI team.
2. The Telegram bot, local host adapter and OpenCode runtime are hosted on Kali Linux.
3. The central UNIVERSAL-AI-TEAM repository supplies governance, project registry, agent instructions, task context and operational records.
4. Telegram supports task intake, assignment, status, reports and explicit approvals, subject to implemented and tested capabilities.
5. Delivery starts with read-only verification and read-only commands. Mutating execution is a later phase and requires exact action-bound approval, expiry, replay protection, allowlisted operations and independent QA.
6. Termux and additional phone-side package installation are not required for this workflow. Reconsider only for a separately justified mobile-local capability.
7. The Kali host must be powered on, connected and running the relevant services for live control. Telegram does not make an offline host execute tasks.

## Alternatives considered

- Termux as a local control client: rejected as the default because it creates a second execution environment and package-maintenance burden without being necessary for Telegram control.
- Direct remote shell from Telegram: rejected because it creates excessive privilege and security risk.
- Telegram as a thin client over a narrow local adapter: accepted because it centralizes interaction while keeping execution and policy enforcement on the host.

## Consequences and risks

- The owner can interact from the Telegram app without routine terminal use.
- Host uptime, connectivity, bot lifecycle and local API health become operational dependencies.
- Telegram authorization, secret handling, rate limits, audit logs and approval binding are mandatory.
- A bot command is not evidence that an operation succeeded; results require host-side evidence.
- Read-only capability must be verified before enabling writes.

## Evidence and links

- Existing architecture: operations/CONTROL_PLANE.md
- Telegram security and rollout: operations/TELEGRAM.md
- Integration status: registry/INTEGRATIONS.md
- Delivery plan: tasks/ROADMAP.md
- Existing bot source was previously identified at /root/AI-TEAM/rusturisto-telegram-control/bot.py; current host state remains to be re-verified.

## Approval boundary

This decision authorizes documenting Telegram as the primary interface and prioritizing read-only verification. It does not authorize installing packages, editing Kali files, changing credentials, starting/stopping services, exposing network APIs, enabling arbitrary shell or executing project changes.
