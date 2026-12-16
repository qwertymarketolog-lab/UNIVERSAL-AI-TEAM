# Workspace Manager Specification

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Purpose

Workspace Manager gives each execution a bounded, reproducible working area and protects unrelated user changes, concurrent work and the base repository.

## 2. Workspace record

Record workspace ID, task/run/job, repository, base commit, branch or worktree locator, creation time, owner, lease, allowed paths, isolation profile, runtime identity, status and cleanup policy.

## 3. Isolation modes

- **Sequential:** one writer at a time; Coder then independent read-only Reviewer.
- **Parallel:** separate worktrees/branches per worker with non-overlapping write boundaries.
- **Experiment:** disposable isolated workspace with no automatic promotion.
- **Review snapshot:** immutable candidate revision, read-only to Reviewer and QA unless a separate fixture/output area is explicitly granted.

## 4. Baseline capture

Before writes:
- inspect branch, HEAD, status, staged/unstaged/untracked files and linked worktrees;
- record repository identity and base commit;
- identify pre-existing dirty changes;
- verify exact allowed paths;
- record active leases and concurrent tasks.

If baseline is ambiguous or concurrent writes overlap, HOLD. Do not clean, reset, stash, checkout or overwrite user changes as a shortcut.

## 5. Write boundaries

Path allowlists are enforced by the Tool Gateway, not only by prompts. Symlinks, path traversal, case normalization and generated files must be handled safely. A worker cannot modify policy files, credentials, CI permissions or unrelated modules unless explicitly in scope and approved.

## 6. Integration

Parallel workers return immutable change artifacts and reports. An integration job reviews overlap, rebases/merges only under approved Git policy, resolves conflicts explicitly and reruns the full required verification on the integrated candidate. Do not assume individually passing branches imply an integrated pass.

## 7. Git operation policy

Read-only inspection is permitted under repository policy. Branch creation, commit, push, PR, merge and history rewrite are separate capabilities. The platform must require exact approval for the target repository, branch/ref, operation and expiry. No implicit commit or push on task completion.

## 8. Cleanup and retention

Never auto-delete a workspace containing unaccepted user changes or unresolved evidence. Cleanup requires status reconciliation and retention policy. Preserve artifacts and hashes before removing disposable execution resources.

## 9. Acceptance criteria

Demonstrate that concurrent tasks cannot write the same protected path, pre-existing dirty files survive, interrupted writes are reconciled, and reviewer snapshots remain immutable.
