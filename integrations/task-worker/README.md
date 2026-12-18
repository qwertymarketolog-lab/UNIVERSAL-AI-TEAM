# UAT local task worker — implementation status

This is the first worker slice for TASK-013. It reuses the Telegram bot's existing tasks table; it does not create a second task queue.

## Implemented in this slice

- Opt-in local polling worker (worker.py); execution is disabled unless UAT_WORKER_EXECUTION_ENABLED=true is explicitly set.
- Atomic SQLite claims using BEGIN IMMEDIATE and one lease row per task.
- Lease expiry and reclaim after a worker crash.
- Lease renewal while OpenCode is running.
- Bounded attempts; exhausted tasks move to HOLD.
- Graceful SIGINT/SIGTERM stop and cancellation polling (CANCEL_REQUESTED).
- Workspace containment under explicit UAT_WORKER_ALLOWED_ROOTS.
- Refuses detached HEAD and main/master branches.
- OpenCode CLI is pinned to one explicit opencode/*-free model; no model fallback is implemented by this worker.
- Common credential patterns are redacted before output/error persistence.
- Unit tests cover exclusive claims, expired lease reclaim, retry exhaustion, workspace containment, FREE model validation and secret redaction.

## Not implemented / not verified

- GitHub Issues task synchronization and remote claim visibility.
- Host Adapter integration for write-scoped authorization; the separate local worker instead requires an explicit verified worker_access registry grant.
- End-to-end task cancellation from Telegram.
- Verified OpenCode non-interactive permission behavior on the owner's Kali.
- Service installation, process supervision and reboot recovery on the live host (a unit template is provided but not installed).
- A complete task evidence bundle linking run, model, Git commit and QA.
- End-to-end Telegram → SQLite → worker → OpenCode → Telegram execution.

The current worker is therefore an opt-in local execution prototype, not a production-ready autonomous service. Do not enable it until the workspace, OpenCode agent profile and local test suite have been reviewed.

## Environment

Start from the secret-free template `integrations/task-worker/worker.env.example`; replace every placeholder locally and keep the real file outside Git with mode 0600.

Required:
- TASK_DB_PATH — same SQLite database used by Telegram task intake.
- UAT_WORKER_ALLOWED_ROOTS — absolute source-repository and pre-created worktree-root directories separated by the platform path separator.
- UAT_WORKER_EXECUTION_ENABLED — keep false until the project registry grant, profile and host service are reviewed; set true only for an authorized project.

Optional:
- UAT_WORKER_WORKTREE_ROOT — pre-created per-task worktree directory; defaults to `~/.local/share/universal-ai-team/worktrees`.
- UAT_WORKER_REGISTRY_DIR — project registry directory; defaults to `<repo>/registry/projects`.
- UAT_WORKER_ID — stable worker identifier; defaults to a random process ID.
- UAT_WORKER_MODEL — defaults to opencode/deepseek-v4.1-flash-free. The worker rejects IDs not starting with opencode/ and ending in -free.
- UAT_WORKER_AGENT — defaults to uat-autonomous-lead.
- UAT_WORKER_TIMEOUT_SECONDS — default 1800, range 30–7200.
- UAT_WORKER_POLL_SECONDS — default 5, range 1–60.
- UAT_WORKER_LEASE_SECONDS — default 90, range 30–3600.
- UAT_WORKER_MAX_ATTEMPTS — default 2, range 1–5.

## Per-project standing authorization

The worker reads UAT_WORKER_REGISTRY_DIR and refuses execution unless exactly
one registry record matches the task's source worktree and all of these are true:

- project status is active_verified;
- verification.status is verified;
- the matching local.worktrees[] entry has state: verified;
- access.execution_enabled remains false (the Host Adapter stays read-only);
- worker_access.enabled is true;
- worker_access pins the exact task-worktree root, source branch and FREE model;
- allowed_paths is exactly ["**"] or ["*"] because this profile grants
  whole-worktree editing; narrower path enforcement is not implemented yet;
- all deny flags below are explicitly false.

Example of the optional worker_access block (do not copy it into a real
project record until the owner has verified that project's path and branch):

```json
{
  "worker_access": {
    "enabled": true,
    "worktree_root": "/srv/uat-task-worktrees",
    "allowed_branches": ["work/verified-project-branch"],
    "allowed_paths": ["**"],
    "allowed_models": ["opencode/deepseek-v4.1-flash-free"],
    "allow_network": false,
    "allow_install": false,
    "allow_system": false,
    "allow_git_publish": false,
    "allow_commit": false,
    "allow_paid_fallback": false,
    "allow_secret_access": false,
    "allow_shell_unlisted": false,
    "allow_external_directories": false
  }
}
```

The existing rusturisto and bonusfera registry records are unverified and
have no worker_access block. They are intentionally rejected by the worker.
Do not enable execution by weakening this check.

## OpenCode unattended profile

Use the safe installer to preview and then merge the dedicated profiles without overwriting existing agents:

```bash
python3 scripts/apply-opencode-autonomous-worker-profile.py
python3 scripts/apply-opencode-autonomous-worker-profile.py --apply
```

The first command is dry-run; the second creates a timestamped backup and atomically adds only the new agent IDs. Then review the profile source in integrations/opencode/autonomous-worker-agent.jsonc.example. The default agent ID is uat-autonomous-lead. It is a template, not an installed configuration. It grants project file editing and a deliberately small exact-command build/test allowlist, while denying other shell commands, external directories, secrets, installs, system operations and Git publication.

The profile is intentionally separate from the user's current agents. The worker must not be enabled until the owner confirms the exact project worktree roots and verifies the profile against the installed OpenCode version.

## Local checks

From the repository root:

```bash
python3 -m unittest discover -s tests/task-worker -v
python3 -m unittest discover -s tests/telegram-bot -v
```

Do not install packages to run these tests. The worker uses the Python standard library and the repository's existing TaskStore implementation.

## Safe smoke-test sequence

1. Keep UAT_WORKER_EXECUTION_ENABLED unset and run python3 integrations/task-worker/worker.py --once; it must report HOLD and exit without claiming work.
2. Run the unit tests above.
3. Pre-create the worktree root, include both source repositories and the worktree root in UAT_WORKER_ALLOWED_ROOTS, and review the exact paths.
4. Review the OpenCode agent profile and verify the installed CLI's run --format json behavior.
5. Only after those checks, enable the worker for a dedicated non-main worktree.
6. Confirm a task's SQLite status, worker heartbeat, lease, output redaction and cancellation behavior.
7. Review integrations/task-worker/universal-ai-team-worker.service.example, substitute host-specific paths/account values, and install it only after the owner separately approves the host change. The unit template is not installed by this repository change. Do not restart Telegram/OpenCode or enable GitHub writes.

No secrets or environment files belong in Git.