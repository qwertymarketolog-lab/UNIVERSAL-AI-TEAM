# UAT Safety and Trust Policy
**Document ID:** UAT-DOC-005  
**Status:** PROPOSED BASELINE — owner confirmation pending  
**Last updated:** 2026-12-18

## 1. Authority boundaries
The human owner controls goals, sensitive permissions, paid usage, external publication, destructive operations, global user configuration, and service restarts where these can disrupt active work.

An agent may perform only actions within the explicitly delegated scope. A general request to implement documentation does not authorize unrelated runtime or infrastructure changes.

## 2. Secrets
- Never print, paste into reports, commit, or place secrets in documentation.
- Do not read secret values unless the task explicitly requires a narrowly scoped secure operation and the tool supports safe handling.
- Prefer environment references and secret managers over literal values.
- Do not rotate credentials as a troubleshooting shortcut.
- Report presence/absence and safe metadata, not secret contents.

## 3. Cost and provider safety
- Unknown price or quota is not free.
- No automatic paid fallback.
- Paid inference requires explicit owner authorization for the relevant provider, model, budget, and task scope.
- Do not use real inference as a connectivity probe without authorization.
- Record pricing source, unit, timestamp, and confidence.
- Keep catalog, availability, health, and inference verification separate.

## 4. Network and external access
- Do not bypass Cloudflare, WAF, rate limits, authentication, or provider restrictions.
- Do not spoof browser signatures, rotate IPs, or use proxies to evade access controls.
- Respect provider terms and documented API behavior.
- Research should prefer official documentation, repositories, and licence texts.

## 5. Destructive and disruptive operations
Require explicit authorization before:
- deleting or overwriting user data;
- changing global OpenCode or Sleepytoken configuration;
- restarting active services;
- changing credentials or permissions;
- provisioning paid resources or GPU infrastructure;
- publishing or synchronizing content externally.

Use backups and rollback plans for approved changes.

## 6. Git governance
Unless separately authorized:
- no `git reset`, `git clean`, `git checkout`, `git stash`;
- no commit, push, or merge;
- do not discard or rewrite existing staged/unstaged/untracked changes;
- inspect branch, status, and diff before modifications.

## 7. Fail-closed behavior
If identity, authorization, price, quota, provider availability, model capability, or runtime state is unknown, deny or hold the operation. Do not infer permission from a model name or from the existence of a configuration entry.

## 8. Incident handling
If an agent detects secret exposure, unexpected paid activity, unauthorized changes, data loss, or a security boundary violation:
1. stop the affected operation;
2. preserve evidence without exposing secrets;
3. avoid speculative remediation;
4. notify the owner with impact and containment options;
5. record the incident and corrective action.

## 9. Trust standard
Trust is earned through reproducible evidence, transparent limitations, controlled authority, and reliable recovery—not through confident wording.
