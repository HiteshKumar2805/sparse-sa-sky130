#!/usr/bin/env bash
# Final signoff layouts: for every variant, the OpenLane flow (run tag <label>_p) followed by
# the post-route antenna ECO and the signoff steps after routing (run tag <label>_e).
# usage: scripts/final_runs.sh <label>:<config> ...    (runs the given variants one after another)
#   e.g. scripts/final_runs.sh sparse_zscg:openlane/config.json dense_zscg:openlane/config_dense.json
cd "$(dirname "$0")/.."
for v in "$@"; do
  label=${v%%:*}; cfg=${v#*:}
  echo "== $label ($cfg) $(date +%T)"
  scripts/ol_run.sh "${label}_p" "$cfg" > "build/ol_${label}_p.log" 2>&1 \
    || { echo "   flow failed, see build/ol_${label}_p.log"; continue; }
  scripts/antenna_eco.sh "${label}_p" "$cfg" "${label}_e" > "build/ol_${label}_e.log" 2>&1 \
    || echo "   ECO/signoff failed, see build/ol_${label}_e.log"
  echo "   done $(date +%T)"
done
