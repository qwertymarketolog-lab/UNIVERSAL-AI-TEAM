Kali staging

Separate non-production launcher. It does not install systemd services, change /opt/universal-ai-team, read production credentials, or start Telegram.

Requirements: Kali Linux, Python 3.10+, OpenCode 1.19.6.

From repository root run: bash scripts/kali-staging.sh --check ; bash scripts/kali-staging.sh --test

Optional session smoke: start a disposable OpenCode server with isolated HOME on loopback, then run OPENCODE_URL=http://127.0.0.1:4096 bash scripts/kali-staging.sh --runtime-sessions

This checks session-list scoping across two temporary roots only. It does NOT prove the agent read tool cannot read external files. Actual tool-level read denial remains a release blocker.

Do not copy production secrets or project worktrees into staging. Registry projects remain unverified with empty allowlists. Do not connect Telegram or enable persistent services.
