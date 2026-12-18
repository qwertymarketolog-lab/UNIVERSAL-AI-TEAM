#!/usr/bin/env bash
# Restore OpenCode-hosted free models to OpenCode's native provider.
#
# OpenCode-hosted free-tier models must be called by OpenCode itself; routing
# them through the UAT Model Hub turns the Hub into a third-party API client
# and is not a supported execution path.
#
# This script changes only model references that point to
# uatmodelhub/opencode/*, preserving Beget/AnyModel routes and all other
# configuration. It never enables paid execution or changes provider keys.
set -euo pipefail

CONFIG="${OPENCODE_CONFIG:-$HOME/.config/opencode/opencode.json}"
if [[ ! -f "$CONFIG" ]]; then
  echo "ERROR: OpenCode config not found: $CONFIG" >&2
  exit 2
fi
command -v jq >/dev/null 2>&1 || {
  echo "ERROR: jq is required" >&2
  exit 2
}

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$CONFIG.backup-native-opencode-$STAMP"
TMP="$(mktemp "${CONFIG}.tmp.XXXXXX")"
cleanup() { rm -f "$TMP"; }
trap cleanup EXIT

# Count only model-valued fields, not arbitrary strings or provider catalog IDs.
COUNT="$(jq '[.. | objects | to_entries[] |
  select((.key == "model" or .key == "small_model") and
         (.value | type == "string") and
         (.value | startswith("uatmodelhub/opencode/")))] | length' "$CONFIG")"
if [[ "$COUNT" -eq 0 ]]; then
  echo "NO CHANGE: no uatmodelhub/opencode model references found."
  exit 0
fi

jq '
  walk(
    if type == "object" then
      with_entries(
        if (.key == "model" or .key == "small_model") and
           (.value | type == "string") and
           (.value | startswith("uatmodelhub/opencode/"))
        then .value |= sub("^uatmodelhub/"; "")
        else .
        end
      )
    else .
    end
  )
' "$CONFIG" > "$TMP"

# Validate JSON and confirm all targeted references were converted.
jq -e . "$TMP" >/dev/null
REMAINING="$(jq '[.. | objects | to_entries[] |
  select((.key == "model" or .key == "small_model") and
         (.value | type == "string") and
         (.value | startswith("uatmodelhub/opencode/")))] | length' "$TMP")"
if [[ "$REMAINING" -ne 0 ]]; then
  echo "ERROR: validation failed; original config left untouched." >&2
  exit 1
fi

cp -p "$CONFIG" "$BACKUP"
chmod --reference="$CONFIG" "$TMP"
mv "$TMP" "$CONFIG"
trap - EXIT

echo "UPDATED: $COUNT OpenCode-native model reference(s)"
echo "BACKUP: $BACKUP"
echo "PAID ROUTES: unchanged"
echo "API KEYS / TOKENS: unchanged"
echo
echo "Fully restart OpenCode, then select an opencode/* model."
echo "If OpenCode asks to connect, use /connect and sign in to the OpenCode provider."
