# AI Runtime and Bot Integrations

## Purpose

Every AI runtime or bot must connect to the same governance and task model. Do not maintain a separate, conflicting set of rules inside each bot.

## Integration checklist

For every new runtime record:
- Integration ID and display name.
- Runtime/vendor and version.
- Model/provider IDs and verification date.
- Role(s) and owner.
- Tools/capabilities actually available.
- Permission tier and enforceable restrictions.
- How it fetches the central manifest and project context.
- How it receives tasks and reports results.
- How approvals are checked before mutations.
- Logging, secret handling, timeout and cancellation behavior.
- Health check and last verified timestamp.
- Known limitations and failure behavior.

Use template: integrations/INTEGRATION_PROFILE_TEMPLATE.md.

## Required integration behavior

1. Load the universal agent instructions before accepting work.
2. Fetch the current central manifest or a verified, timestamped cache.
3. Resolve project context by project ID, not by guessing a folder.
4. Receive a structured task envelope.
5. Advertise actual tools and capabilities; never assume.
6. Enforce permission boundaries outside the model prompt.
7. Ask the approval service to validate any action requiring approval.
8. Return structured result and evidence references.
9. Update task status through the canonical task backend.
10. Never store the only copy of project knowledge in bot-local memory.

## Runtime-specific notes

### OpenCode
OpenCode is one execution runtime. Its agent configuration, global instructions, repository AGENTS.md discovery and tool permissions must be tested against the installed version. Do not assume that a file in this repository is automatically loaded merely because it exists. TASK-001 tracks proof of instruction loading.

### Telegram bot
Telegram is a client/interface. It should call shared task and approval services. It must not independently implement a second task database or unrestricted shell execution. Read-only commands are the first deployment milestone.

### Other AI bots
A bot that cannot fetch GitHub or call the task service may receive a generated context bundle. The bundle must include source commit, generation timestamp, expiry and manifest version. Such a bot is read-only unless an approved adapter provides stronger controls.

## Integration status
Only integrations listed in registry/INTEGRATIONS.md with current evidence may be described as active or verified. A planned profile is not a deployed integration.