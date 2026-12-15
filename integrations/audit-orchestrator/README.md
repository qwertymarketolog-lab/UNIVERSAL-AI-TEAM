# Hybrid Audit Orchestrator — GitHub Adapter

Phase status: IMPLEMENTED / MOCK-TESTS ADDED / CI NOT YET CONFIRMED.

## Components
- `schema_validation.py`: strict standard-library validators for independent audit reports and implementation task records.
- `github_client.py`: narrow GitHub Contents API client with injectable transport.
- `tests/audit-orchestrator/test_github_client.py`: mocked contract tests.

## Safety boundaries
- Writes are restricted to `audit/reports/*.json` and `audit/tasks/*.json`.
- Writes to `main` are rejected.
- Audit reports are immutable after creation.
- Task updates require an expected blob SHA (optimistic concurrency).
- All records are schema-validated before transport is called.
- No workflow dispatch, source-code writes, config writes, PR creation, merge or deployment API is exposed.
- Network transport is injectable; tests use mocks and make no network calls.
- Token is passed explicitly by the caller; never log it or include it in reports.

## Important limitations
- This is not yet connected to the live orchestrator or OpenCode.
- No GitHub API call has been made by this module.
- The caller must securely supply the token and must not load it from a repository file.
- Schema validation currently covers the report/task records supported by this adapter, not every JSON file in the repository.
- A transport success is not proof that the GitHub record was reviewed or approved.

## Tests
```bash
python -m unittest discover -s tests/audit-orchestrator -v
```
