# Machine-readable Project Registry

This directory contains one JSON record per project. The schema is in
`registry/schemas/project.schema.json`.

## Safety contract

- A record is metadata, not an execution grant.
- `execution_enabled` remains `false` until a later, separately approved
  Host Adapter phase implements and verifies enforcement.
- The current allowed operation vocabulary is read-only:
  `read`, `list`, `glob`, `grep`.
- No shell, write, commit, deploy, service-control or arbitrary command
  capability is represented here.
- `allowed_paths` patterns are relative to the registered project root.
  The Adapter must canonicalize paths, reject traversal and symlink escapes,
  and enforce the project root independently. This JSON does not enforce it.
- Missing local worktree data is intentionally represented as an empty array;
  do not guess a path.
- Agent/model fields are explicit but unassigned until runtime IDs and model
  availability are freshly verified.

## Current records

- `rusturisto.json`
- `bonusfera.json`

Both records are `registered_unverified`. They must not be used to enable
runtime access until repository, branch, local path and access boundaries
have been checked against current primary evidence.
