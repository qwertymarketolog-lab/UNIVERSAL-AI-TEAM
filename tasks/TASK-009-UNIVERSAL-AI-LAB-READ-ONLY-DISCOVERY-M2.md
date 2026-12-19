# TASK-009 — UNIVERSAL AI LAB Read-only Discovery (M2)

- **Status:** IMPLEMENTED — focused fixture/unit verification passed; live Kali inventory not yet run.
- **Date:** 2026-12-19
- **Repository:** `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
- **Branch:** `feat/m2-read-only-discovery-20261219`
- **Base:** M1 commit `7fb7b7c441d95aa496c3f060eba741126f8a206b`
- **Scope:** `integrations/discovery/`, `tests/discovery/`, this task record and M2 roadmap status.
- **Permission:** Central repository implementation only. The adapter itself is read-only. No host changes, package installation, process launch/stop, config writes, authentication, credential access, remote endpoint requests or model inference.

## Objective

Add an explicitly registered local discovery adapter that inventories AI CLI applications, known local model-runtime listeners and configured provider endpoints without mutating the host.

## Implemented behavior

- Detects an allowlist of AI executables using PATH lookup only; it never executes them.
- Probes fixed loopback-only model-runtime endpoints with bounded HTTP GET requests and no credentials.
- Reads a small allowlist of JSON config paths and extracts only provider labels and sanitized HTTP(S) base URLs.
- Removes URL userinfo, query strings and fragments before storing endpoints.
- Does not contact remote configured endpoints.
- Preserves UNKNOWN for inconclusive health/runtime/install facts.
- Lifecycle and connection methods that would authenticate or mutate are explicitly unsupported.
- Adapter is not auto-loaded; callers must register it through the M1 explicit AdapterLoader.

## Acceptance and evidence

- [x] Installed CLI discovery uses PATH lookup and does not invoke binaries.
- [x] Loopback probing is restricted to fixed localhost addresses and bounded GET requests.
- [x] Remote configured endpoints are recorded without network access.
- [x] Secrets and URL query/fragment/userinfo are not copied to registry records.
- [x] Invalid, unreadable and oversized config files are skipped safely.
- [x] Start, stop and connect return unsupported.
- [x] Focused/full isolated tests: `python -m unittest discover -s tests -v` — 18 tests passed (11 M1 + 7 M2).
- [x] Syntax check: `python -m compileall -q integrations tests` — exit 0.
- [x] Whitespace scan over Python/Markdown files — PASS.

## Deliberate limitations

- Live discovery has not been run on the owner's Kali host; no claim is made that any particular application or endpoint is currently installed or reachable.
- Initial executable and port allowlists are intentionally conservative and incomplete.
- OpenCode and Continue JSON config are supported; YAML, JSONC, environment-variable expansion and arbitrary application config formats are not parsed.
- Runtime GET status is not model availability or inference verification.
- No model names, versions, provider credentials or usage quotas are collected.
- This adapter is in-process and is not a security sandbox or service supervisor.

## Next step

Run the adapter locally on the owner's Kali host after code review/integration, inspect the redacted inventory, and only then define M3 adapters for individual applications and runtimes.
