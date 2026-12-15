# Local Host Adapter (staging)

Loopback-only OpenCode staging adapter for the Telegram control plane.

## Implemented API

- `GET /health` — local adapter and OpenCode health.
- `POST /sessions` — create a read-only staging session for allowlisted project `RUSTURISTO-C1`.
- `POST /stage-explore` — submit one read-only explore task.
- `POST /stage-qa` — create a separate QA session and independently review explore claims.
- `POST /report` — return stage metadata and agent result excerpts.\n- `POST /evidence` — return SHA-256 hashes of stored evidence records.\n- `POST /abort` — request abort for the explore and QA sessions.

All POST requests require timestamped HMAC-SHA256 authentication and a one-time nonce.
The server binds only to `127.0.0.1`. There is no shell, command, file-write,
or arbitrary project-path endpoint.

## Important limitations

- This is staging code; it is not installed or running on Kali by this commit.
- Project allowlist currently contains only `RUSTURISTO-C1`.
- OpenCode API behavior and actual tool-call enforcement must be verified on the
  target OpenCode version before considering the cycle accepted.
- QA uses a separate OpenCode session and independently reads the project; the
  explore output is treated as untrusted claims, not as ground truth.
- No task mutation is enabled. The Telegram `/task` command remains disabled.

## Runtime

Use a dedicated protected file at `/root/.config/rusturisto/adapter.env`
with mode `600`, containing `ADAPTER_SECRET`. OpenCode Basic Auth is read from
`/root/.config/opencode/server.env`. Store session metadata under
`/var/lib/universal-ai-team/sessions`.

The systemd unit is a template and requires installation-path review before use.


## PC inventory (staging, metadata-only)

- `POST /pc-audit` — fixed-scope inventory of `/root`; the request body must be empty.
- The collector reads filesystem metadata only (names, types and sizes); it never opens file contents.
- Symlinks are not followed. Sensitive names and directories such as `.ssh`, `.gnupg`,
  `.aws`, `.kube`, `.docker`, `.config`, `.env`, token/credential/password/key names
  are excluded.
- Traversal is bounded to 50,000 entries and six directory levels.
- The Telegram inline panel exposes this as **🧹 Уборка ПК**. It reports an inventory only;
  it does not delete, move, rename or modify anything.
- This does not inspect remote GitHub repository contents or prove agent delegation.
  Runtime installation and end-to-end verification on Kali remain required.
