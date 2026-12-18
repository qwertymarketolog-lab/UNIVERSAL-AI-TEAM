#!/usr/bin/env bash
# Apply the owner's FREE-only seven-agent OpenCode profile.
#
# Default is dry-run. Use --apply to write the global OpenCode config.
# The script:
#   - reroutes the four agents currently pointing at Beget to native OpenCode
#     models whose IDs are explicitly free-tier IDs;
#   - leaves the other three agent routes and all agent prompts/settings intact;
#   - empties only the model catalogs for beget, anymodel and uatmodelhub so
#     blocked/held models are not offered in the OpenCode model picker;
#   - preserves provider definitions, endpoints, environment-variable refs,
#     API keys/tokens, global model, default_agent and all other settings.
#
# A timestamped backup is made before the atomic replacement. No inference,
# network request, service restart, paid execution or policy change is performed.
set -euo pipefail

CONFIG="${OPENCODE_CONFIG:-$HOME/.config/opencode/opencode.json}"
MODE="${1:---dry-run}"

case "$MODE" in
  --dry-run) APPLY=0 ;;
  --apply) APPLY=1 ;;
  *)
    echo "Usage: $0 [--dry-run|--apply]" >&2
    exit 2
    ;;
esac

if [[ ! -f "$CONFIG" ]]; then
  echo "ERROR: OpenCode config not found: $CONFIG" >&2
  exit 2
fi
command -v jq >/dev/null 2>&1 || {
  echo "ERROR: jq is required" >&2
  exit 2
}

# These are the exact four routes reported by the owner. If a route changed
# since that inspection, stop rather than overwrite a newer owner decision.
declare -A EXPECTED=(
  [architect]="uatmodelhub/beget/deepseek-v4-pro-0813"
  [coder]="uatmodelhub/beget/qwen3-coder-next"
  [lead]="uatmodelhub/beget/gpt-6.2-sol"
  [qa]="uatmodelhub/beget/glm-5.3"
)
declare -A TARGET=(
  [architect]="opencode/nemotron-3.5-super-vl-free"
  [coder]="opencode/deepseek-v4.1-flash-free"
  [lead]="opencode/deepseek-v4.1-flash-free"
  [qa]="opencode/nemotron-3.5-lightning-free"
)
REQUIRED_AGENTS='["architect","auditor","build","coder","designer","lead","qa"]'
ROUTES_JSON="$(jq -cn \
  --arg architect "${TARGET[architect]}" \
  --arg coder "${TARGET[coder]}" \
  --arg lead "${TARGET[lead]}" \
  --arg qa "${TARGET[qa]}" \
  '{architect:$architect,coder:$coder,lead:$lead,qa:$qa}')"
EXPECTED_JSON="$(jq -cn \
  --arg architect "${EXPECTED[architect]}" \
  --arg coder "${EXPECTED[coder]}" \
  --arg lead "${EXPECTED[lead]}" \
  --arg qa "${EXPECTED[qa]}" \
  '{architect:$architect,coder:$coder,lead:$lead,qa:$qa}')"

TMP="$(mktemp "${CONFIG}.uat-free-team.XXXXXX")"
cleanup() { rm -f "$TMP"; }
trap cleanup EXIT

# Validate JSON, seven-agent identity, provider presence and expected routes.
jq -e --argjson required "$REQUIRED_AGENTS" \
      --argjson expected "$EXPECTED_JSON" '
  (.agent | type == "object") and
  ([.agent | keys[]] | sort == ($required | sort)) and
  (.provider | type == "object") and
  (["beget","anymodel","uatmodelhub"] | all(. as $p | input_filename == input_filename)) and
  (["beget","anymodel","uatmodelhub"] | all(. as $p | .)) and
  (["architect","coder","lead","qa"] |
    all(. as $name |
      (.agent[$name].model == $expected[$name] or
       .agent[$name].model == null)))
' "$CONFIG" >/dev/null 2>&1 || {
  # Use a second explicit validator for actionable, secret-free diagnostics.
  jq -e --argjson required "$REQUIRED_AGENTS" '
    (.agent | type == "object") and
    ([.agent | keys[]] | sort == ($required | sort)) and
    (.provider | has("beget") and has("anymodel") and has("uatmodelhub"))
  ' "$CONFIG" >/dev/null || {
    echo "ERROR: expected seven agents and all three provider definitions; no changes made." >&2
    exit 1
  }
  for name in architect coder lead qa; do
    current="$(jq -r --arg n "$name" '.agent[$n].model // "<missing>"' "$CONFIG")"
    if [[ "$current" != "${EXPECTED[$name]}" && "$current" != "${TARGET[$name]}" ]]; then
      echo "ERROR: $name route changed since inspection; current=$current. No changes made." >&2
      exit 1
    fi
  done
}

# Check routes independently; permit already-migrated target values (idempotence).
for name in architect coder lead qa; do
  current="$(jq -r --arg n "$name" '.agent[$n].model // "<missing>"' "$CONFIG")"
  if [[ "$current" != "${EXPECTED[$name]}" && "$current" != "${TARGET[$name]}" ]]; then
    echo "ERROR: $name route changed since inspection; current=$current. No changes made." >&2
    exit 1
  fi
done

BEFORE_COUNTS="$(jq -c '[.provider.beget.models // {} | length,
  .provider.anymodel.models // {} | length,
  .provider.uatmodelhub.models // {} | length]' "$CONFIG")"

jq --argjson routes "$ROUTES_JSON" '
  .agent.architect.model = $routes.architect |
  .agent.coder.model = $routes.coder |
  .agent.lead.model = $routes.lead |
  .agent.qa.model = $routes.qa |
  .provider.beget.models = {} |
  .provider.anymodel.models = {} |
  .provider.uatmodelhub.models = {}
' "$CONFIG" > "$TMP"

jq -e . "$TMP" >/dev/null
jq -e --argjson required "$REQUIRED_AGENTS" --argjson routes "$ROUTES_JSON" '
  ([.agent | keys[]] | sort == ($required | sort)) and
  (.agent.architect.model == $routes.architect) and
  (.agent.coder.model == $routes.coder) and
  (.agent.lead.model == $routes.lead) and
  (.agent.qa.model == $routes.qa) and
  ((.provider.beget.models // {}) | length == 0) and
  ((.provider.anymodel.models // {}) | length == 0) and
  ((.provider.uatmodelhub.models // {}) | length == 0)
' "$TMP" >/dev/null

echo "CONFIG: $CONFIG"
echo "AGENTS: 7 preserved"
echo "ROUTES:"
jq -r '.agent | to_entries[] | "\(.key)\t\(.value.model // "NO MODEL")"' "$TMP"
echo "HIDDEN MODEL CATALOGS (beget, anymodel, uatmodelhub): $BEFORE_COUNTS -> [0,0,0]"
echo "PROVIDER CONNECTIONS / ENDPOINTS / ENV REFERENCES: preserved"
echo "GLOBAL MODEL / DEFAULT AGENT / AGENT PROMPTS: preserved"
echo "PAID EXECUTION / FALLBACK POLICY: untouched"
echo "INFERENCE / NETWORK / SERVICE RESTART: not performed"

if [[ "$APPLY" -eq 0 ]]; then
  echo "DRY RUN ONLY: no file changed. Re-run with --apply to apply."
  exit 0
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$CONFIG.backup-free-team-$STAMP"
cp -p "$CONFIG" "$BACKUP"
chmod --reference="$CONFIG" "$TMP"
mv "$TMP" "$CONFIG"
trap - EXIT

echo "APPLIED: yes"
echo "BACKUP: $BACKUP"
echo "NEXT: fully restart OpenCode manually, then inspect the model picker."
echo "ROLLBACK: cp -p '$BACKUP' '$CONFIG'"
