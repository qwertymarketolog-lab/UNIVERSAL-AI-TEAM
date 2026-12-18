#!/usr/bin/env bash
# UAT MODEL HUB — activate reconciled 46-model catalog (8 -> 46).
# OWNER-RUN only. Restarts the local Model Hub service (127.0.0.1:8787).
# Non-destructive: the catalog store is backed up before restart; bootstrap is
# insert-if-absent, so existing records are never deleted.
set -euo pipefail

REPO="${REPO:-$HOME/UNIVERSAL-AI-TEAM-INTEGRATION}"
STATE="${UAT_STATE_DIR:-/root/.local/state/universal-ai-team}"
PIDFILE="$STATE/model-hub.pid"
STORE="${UAT_MODEL_HUB_STORE:-$STATE/model-hub-catalog.json}"
LOGDIR="$STATE/logs"
STAMP="$(date +%Y%m%d-%H%M%S)"

cd "$REPO"

# 1) Find the LIVE hub process and reuse its CURRENT token (never print it).
#    The pidfile can be stale (an earlier reload wrote a different PID), so
#    prefer a live environ; otherwise locate the actual server process by arg.
HUB_PID=""
if [ -f "$PIDFILE" ] && [ -r "/proc/$(cat "$PIDFILE")/environ" ] 2>/dev/null; then
  HUB_PID="$(cat "$PIDFILE")"
fi
if [ -z "$HUB_PID" ]; then
  HUB_PID="$(pgrep -f 'python3 -m integrations.model_hub.server' | head -n1 || true)"
fi
TOKEN=""
if [ -n "$HUB_PID" ] && [ -r "/proc/$HUB_PID/environ" ]; then
  TOKEN="$(tr '\0' '\n' < "/proc/$HUB_PID/environ" \
            | sed -n 's/^UAT_MODEL_HUB_TOKEN=//p' | head -n1 || true)"
fi
if [ -z "${TOKEN:-}" ]; then
  echo "ERROR: could not reuse the existing UAT_MODEL_HUB_TOKEN (hub not running or environ unreadable)." >&2
  echo "Set it explicitly: UAT_MODEL_HUB_TOKEN=<value> $0" >&2
  exit 2
fi

# 2) Back up the live catalog store (never delete).
mkdir -p "$LOGDIR"
if [ -f "$STORE" ]; then
  cp -p "$STORE" "$STORE.bak-$STAMP"
  echo "backup: $STORE.bak-$STAMP"
fi

# 3) Restart the hub on current code (same token, same store).
#    Only signal the SAME python3 model_hub server we are replacing (never a
#    foreign PID); tolerate an already-exited/absent PID.
for pid in $HUB_PID; do
  case "$pid" in
    ''|*[!0-9]*) continue ;;
  esac
  kill "$pid" 2>/dev/null || true
done
sleep 1
export UAT_MODEL_HUB_TOKEN="$TOKEN"
export UAT_MODEL_HUB_STORE="$STORE"
nohup python3 -m integrations.model_hub.server --host 127.0.0.1 --port 8787 \
  >> "$LOGDIR/model-hub.log" 2>&1 &
echo "$!" > "$PIDFILE"
echo "started hub pid $(cat "$PIDFILE")"

# 4) Verify /v1/models returns 46 (with auth).
for i in $(seq 1 20); do
  COUNT="$(curl -s -H "Authorization: Bearer $TOKEN" \
            http://127.0.0.1:8787/v1/models | jq '.data | length' 2>/dev/null || true)"
  if [ "$COUNT" = "46" ]; then
    echo "OK: /v1/models returns 46 models."
    exit 0
  fi
  sleep 1
done
echo "WARN: catalog not confirmed as 46 (last count: ${COUNT:-?}); check $LOGDIR/model-hub.log" >&2
exit 1
