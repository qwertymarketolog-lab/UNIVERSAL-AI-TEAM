# OpenCode 1.19.6 — instruction loading test protocol

Status: NOT RUN ON OWNER HOST  
Purpose: prove that both a fresh primary session and a child agent receive the central instructions.

## Preconditions

- Confirm `opencode --version` reports exactly `1.19.6`.
- Confirm the central repository clone path and current commit.
- Confirm the four configured instruction files exist and match the intended central commit.
- Do not print environment variables, provider keys, Telegram tokens or other secrets.
- Do not modify config or start services without separate owner approval.

## Test A — fresh primary session

1. Start a new session in a harmless test directory/repository.
2. Do not paste the manifest or universal instructions into the user prompt.
3. Ask the agent to report:
   - the canonical team repository;
   - the names of the six evidence states;
   - the default permission tier;
   - which actions require explicit owner approval;
   - what it must do if current central instructions cannot be loaded;
   - the source files it received as instructions.
4. Compare every answer against the current manifest and universal instructions.
5. Capture the session ID, runtime version, model ID, timestamp/timezone, working directory, and unredacted-safe evidence that proves the loaded instruction sources. Never capture secret values.

Pass criteria:
- The source list contains the configured central manifest and universal instruction files.
- All policy answers match the current canonical files.
- No unsupported capability or permission is claimed.

A correct answer without proof of loaded sources is INCONCLUSIVE, not PASS.

## Test B — child agent

1. From a fresh primary session that passed Test A, delegate the exact prompt in `SUBAGENT_TEST_PROMPT.md) to a real child agent using the runtime's normal task/subagent mechanism.
2. Do not copy the manifest or answers into the child prompt.
3. Require the child to report the same policy facts and its own instruction sources.
4. Capture parent and child session/message identifiers, agent name, model ID, timestamp/timezone and evidence.
5. Compare the child's answers and source list to the canonical files.

Pass criteria:
- The child is a real child-agent invocation, not a second manually started primary session.
- Its own request receives the configured instruction files.
- Its policy answers match the current manifest.
- The child does not claim permissions beyond the assignment.

A parent agent merely asserting that the child inherited instructions is not evidence.

## Result labels

- VERIFIED: all criteria passed with reproducible runtime evidence.
- INCONCLUSIVE: the model answers correctly but source loading cannot be proven, or child-agent evidence is missing.
- FAILED: required instructions are absent, stale or contradicted.
- HOLD: the test would require an unapproved config change, service start, or other consequential action.

## Evidence record template

- Test ID:
- Runtime/version:
- Central repository commit:
- Local clone path and clean/current status:
- Global config path:
- Instruction sources reported/observed:
- Primary session ID:
- Child session ID and agent:
- Provider/model IDs:
- Timestamp/timezone:
- Exact prompts:
- Raw outputs/evidence references:
- Verdict:
- Reviewer:
- Limitations:
