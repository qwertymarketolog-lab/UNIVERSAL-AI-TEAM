# OpenCode 1.19.6 integration

Status: DOCUMENTED / NOT YET VERIFIED ON OWNER HOST  
Target runtime: OpenCode 1.19.6  
Permission during this phase: READ_ONLY; this document does not authorize host changes.

## 1. Findings from the exact v1.19.6 source tag

The implementation was inspected at the upstream tag:

- `packages/opencode/src/session/instruction.ts`
- `packages/opencode/src/session/prompt.ts`
- `packages/opencode/src/agent/agent.ts`

Source links:
- https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/instruction.ts
- https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/session/prompt.ts
- https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/agent/agent.ts

Observed implementation behavior:

1. The global instruction candidates are `<config-dir>/AGENTS.md` and, unless Claude prompt compatibility is disabled, `~/.claude/CLAUDE.md`. The first existing candidate is used.
2. Project instruction discovery checks `AGENTS.md`, then `CLAUDE.md`, then deprecated `CONTEXT.md`. The first filename category with matches wins; matching files of that category found between the working directory and worktree are collected.
3. Configured `instructions` entries are added after discovered global/project instruction files. They do not replace them.
4. Relative entries are searched upward from the working directory to the worktree; `~/` and absolute paths are supported.
5. HTTP(S) instruction URLs are fetched during instruction assembly with a 5-second timeout. A failed fetch yields no new content for that URL.
6. `SessionPrompt.prompt` calls `instruction.system()` while assembling the system messages for the request. This is the shared prompt path used for the selected agent, including subagent requests. The implementation does not make a separate manifest guarantee: it only loads configured/discovered instruction sources.
7. The source also contains a nearby-instruction resolver for files read during exploration. This is supplementary and must not be confused with the initial startup instruction set.

This is version-matched source evidence, not a live runtime test on the owner's Kali machine.

## 2. Recommended integration model

Use two layers:

- A small local global bootstrap at `~/.config/opencode/AGENTS.md` that is always available and points agents to the central manifest and task-specific project context.
- The OpenCode `instructions` array to load the current universal agent instructions and manifest from the canonical GitHub repository.

The global bootstrap is the reliable minimum. Remote URLs are a convenience, not a fail-closed security boundary: OpenCode v1.19.6 skips an unavailable URL after its fetch timeout. For consequential work, agents must confirm that the required current central rules were actually loaded or stop with HOLD.

Do not place tokens or credentials in the config or URL. Use public raw content only for this documentation repository; the repository is currently private, so unauthenticated raw URLs are NOT a valid integration for this repo. Use a local clone path or an authenticated, controlled delivery mechanism after it is designed. Do not make the repository public to solve this.

## 3. Files in this directory

- `global-AGENTS.md.example`: proposed short global bootstrap. Review and adapt before installing.
- `opencode.jsonc.example`: illustrative configuration fragment; it deliberately uses local paths, not inaccessible private GitHub raw URLs.
- `TEST_PROTOCOL.md`: fresh-session and child-agent test procedure.
- `SUBAGENT_TEST_PROMPT.md`: exact test prompt for a child-agent handoff.

These are examples only. They are not installed on the host and do not change the current OpenCode configuration.

## 4. Safe deployment sequence (not yet authorized/executed)

1. Read the actual config directory and current config without printing secrets.
2. Confirm the current clone path and that its contents match the verified central commit.
3. Back up the global config and any existing global `AGENTS.md`.
4. Merge the example `instructions` entries into the existing config; never overwrite provider/model settings.
5. Install the short bootstrap as global `AGENTS.md`, preserving any existing rules.
6. Start a new OpenCode session only after explicit approval to change local files and launch the runtime.
7. Run the fresh-session test, then the child-agent test.
8. Record exact version, commit, test outputs and status in the integration profile.

## 5. Status and limitations

Current status: DOCUMENTED / CONFIGURATION NOT APPLIED / RUNTIME NOT TESTED.

The exact source confirms the instruction-loading path. It does not prove that the owner's current configuration includes the necessary files, that a local clone is current, or that a particular provider/model receives and follows the instructions. Those require runtime evidence.

Do not mark READY until both tests in `TEST_PROTOCOL.md` pass on the owner's host.
