# Machine-readable Project Registry

One JSON record per project, validated against `registry/schemas/project.schema.json`.

## Safety contract

- Base registry metadata alone does not grant runtime access. Only the optional, separately validated worker_access block is a standing grant for the local worker.
- `access.execution_enabled` remains fixed to `false` in schema version 1.
- Host Adapter operations remain read-only: `read`, `list`, `glob`, `grep`.
- An optional `worker_access` block is a separate standing grant for the local OpenCode worker; it does not enable Host Adapter mutation.
- `allowed_paths: []` means deny all paths until explicitly reviewed and populated.
- The future Adapter must canonicalize paths and reject traversal and symlink escapes. Registry data alone does not enforce filesystem isolation.
- Worker access is denied unless the project is `active_verified`, verification is `verified`, the exact source worktree is marked `verified`, and `worker_access.enabled` is true.
- The worker grant pins exact FREE model IDs, an approved source branch and a pre-created task-worktree root. It requires whole-worktree scope and explicitly denies network, installs, system changes, Git publication/commits, paid fallback, secret access, unlisted shell commands and external directories.
- Missing or partial worker grants fail closed. Current project records have no worker grant and remain ineligible.
- Unknown local paths and project metadata remain empty/null; do not guess.
- Agent roles are declared, but runtime IDs and model assignments remain unset until freshly verified.

## Records

- `rusturisto.json`
- `bonusfera.json`

Both are `registered_unverified`. Neither record enables runtime access.
