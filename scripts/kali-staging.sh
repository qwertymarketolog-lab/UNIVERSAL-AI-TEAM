#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
MODE="${1:---check}"
fail(){ echo "FAIL: $*" >&2; exit 1; }
command -v python3 >/dev/null || fail "python3 required"
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required"'
command -v opencode >/dev/null || fail "OpenCode 1.19.6 required"
VERSION="$(opencode --version 2>&1 | head -n1)"
[[ "$VERSION" == *"1.19.6"* ]] || fail "Expected OpenCode 1.19.6, got $VERSION"
python3 -m py_compile "$ROOT"/integrations/host-adapter/*.py || fail "Python syntax error"
echo "PASS: environment and syntax ($VERSION)"
case "$MODE" in
 --check) echo "No services started; no production files touched." ;;
 --test) cd "$ROOT"; python3 -m unittest discover -s tests/host-adapter -p 'test_*.py' -v ;;
 --runtime-sessions) cd "$ROOT"; python3 scripts/kali-opencode-session-smoke.py ;;
 *) fail "Usage: $0 [--check|--test|--runtime-sessions]" ;;
esac
