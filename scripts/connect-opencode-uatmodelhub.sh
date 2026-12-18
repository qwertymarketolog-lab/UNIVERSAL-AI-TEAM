#!/usr/bin/env bash
# OPENCODE — add the UAT Model Hub as an additive provider (non-destructive).
# OWNER-RUN only. Backs up the global config first; does NOT restart OpenCode
# and does NOT change default model / existing agents / existing providers.
#
# Root-cause fix: OpenCode's @ai-sdk/openai-compatible providers do NOT
# auto-discover models from the hub's GET /v1/models. The model picker only
# shows models declared in the provider's `models` block (see the canonical
# template integrations/model_hub/opencode-gateway.example.jsonc). This script
# therefore generates the `models` block from the canonical
# registry/catalog-seed.json (single source of truth), excluding OpenCode-native
# entries that must execute through OpenCode's built-in provider.
set -euo pipefail

CONFIG="${OPENCODE_CONFIG:-$HOME/.config/opencode/opencode.json}"
REPO="${REPO:-$HOME/UNIVERSAL-AI-TEAM-INTEGRATION}"
SEED="$REPO/registry/catalog-seed.json"
STAMP="$(date +%Y%m%d-%H%M%S)"

if [ ! -f "$CONFIG" ]; then
  echo "ERROR: config not found: $CONFIG" >&2
  exit 2
fi
if [ ! -f "$SEED" ]; then
  echo "ERROR: seed catalog not found: $SEED" >&2
  exit 2
fi

# 1) Backup (never overwrite existing work).
cp -p "$CONFIG" "$CONFIG.backup-uatmodelhub-$STAMP"
echo "backup: $CONFIG.backup-uatmodelhub-$STAMP"

# 2) Build the Hub-backed models block (Beget + AnyModel; OpenCode excluded).
MODELS_JSON="$(jq -c '[.models[] | select(.provider != "opencode") | {key: (.provider + "/" + .model_id),
  value: {name: ("UAT Hub · " + .provider + "/" + .model_id)}}] | from_entries' "$SEED")"
if [ -z "$MODELS_JSON" ]; then
  echo "ERROR: could not build models block from seed" >&2
  exit 2
fi
MODEL_COUNT="$(jq 'length' <<<"$MODELS_JSON")"
echo "seed models to declare: $MODEL_COUNT"

# 3) Additive upsert via jq (idempotent; preserves other providers/agents).
#    apiKey stays a {env:UAT_MODEL_HUB_TOKEN} reference — no token literal.
jq --argjson models "$MODELS_JSON" '
  .provider.uatmodelhub = {
    npm: "@ai-sdk/openai-compatible",
    name: "UAT Model Hub",
    options: { baseURL: "http://127.0.0.1:8787/v1", apiKey: "{env:UAT_MODEL_HUB_TOKEN}" },
    models: $models
  }
' "$CONFIG" > "$CONFIG.tmp"
mv "$CONFIG.tmp" "$CONFIG"
echo "provider uatmodelhub added/updated with $MODEL_COUNT declared models."

echo
echo "NOTE: OpenCode-hosted free models are intentionally NOT added to UAT Model Hub."
echo "Use scripts/restore-opencode-native-free-routing.sh for agents currently routed through the Hub."
echo
echo "NEXT (manual, by owner):"
echo "  1) ensure the SAME UAT_MODEL_HUB_TOKEN is available to the OpenCode process"
echo "  2) fully restart OpenCode"
echo "  3) verify: opencode shows only Hub-backed Beget/AnyModel declarations"
echo "ROLLBACK: cp '$CONFIG.backup-uatmodelhub-$STAMP' '$CONFIG' && restart OpenCode"
