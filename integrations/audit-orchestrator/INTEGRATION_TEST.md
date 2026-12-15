# Hybrid system integration test

This is the single aggregate acceptance suite for the current GitHub-side control-plane components.

## What one run covers
1. Classification across all six complexity levels.
2. Team composition and role order from the canonical routing configuration.
3. Verified-free model selection and plan-only output.
4. Fail-closed behavior for levels 5/6 while any required role lacks a verified-free candidate.
5. Critical risk escalation.
6. Paid SOL 6.2 and unknown pricing denial.
7. Audit report schema validation followed by a mocked GitHub write.
8. Invalid report rejection before network transport.
9. Owner approval gate for implementation tasks.

## Safety
- Does not invoke OpenCode, Telegram, Claude, Sol, GPT or any provider.
- Does not use live GitHub API credentials or network calls.
- Does not change source files outside the test suite/workflow/docs.
- Does not authorize execution, paid inference, merge or deployment.

## Run locally
```bash
python -m unittest discover -s tests/integration -p 'test_hybrid_system.py' -v
```

## Known expected limitation
Levels 5 and 6 are expected to fail closed in the current inventory because the Project Manager role has only `opencode/big-pickle` as its OpenCode candidate and that model's verified-free status is not established. This is a safety block, not a test failure. Do not mark the six-level system fully operational until every role in every level has a runtime-active, price-verified eligible model or the role assignment is deliberately revised and reviewed.
