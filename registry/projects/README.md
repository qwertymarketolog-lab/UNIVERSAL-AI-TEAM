# Machine-readable Project Registry

One JSON record per project, validated against `registry/schemas/project.schema.json`.

## Safety contract

- Records are metadata, not execution grants.
- `execution_enabled` is fixed to `false` in schema version 1.
- Allowed operations are read-only: `read`, `list`, `glob`, `grep`.
- `allowed_paths: []` means deny all paths until explicitly reviewed and populated.
- The future Adapter must canonicalize paths and reject traversal and symlink escapes. Registry data alone does not enforce filesystem isolation.
- Unknown local paths and project metadata remain empty/null; do not guess.
- Agent roles are declared, but runtime IDs and model assignments remain unset until freshly verified.

## Records

- `rusturisto.json`
- `bonusfera.json`

Both are `registered_unverified`. Neither record enables runtime access.
