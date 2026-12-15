#!/usr/bin/env bash
# Post-route antenna ECO on the routed design, then OpenLane's signoff from there on.
# usage: scripts/antenna_eco.sh <run tag> <config> <new run tag>
#   <run tag>      an OpenLane run in openlane/runs that has finished detailed routing
#   <new run tag>  run directory for the repaired design (routing and all signoff)
# 1. scripts/antenna_eco.py: OpenLane's detailed-routing step, re-run with
#    scripts/antenna_eco.tcl: diodes at the pins that violate on the real routes, then
#    incremental detailed routing, repeated (from that step's saved config and state)
# 2. OpenLane resumes after detailed routing, so the repaired design is checked and signed
#    off (antenna, DRC, LVS, extraction, STA, GDS) by OpenLane itself
set -euo pipefail
cd "$(dirname "$0")/.."
P=$(pwd)
SRC=$P/openlane/runs/$1; CFG=$2; DST=$3
D=$(ls -d "$SRC"/*-openroad-detailedrouting | head -1)
E=$SRC/eco-antenna
cd ~/openlane2
systemd-inhibit --what=sleep:idle --why="antenna eco $1" nix-shell --run \
  "cd $P && python3 scripts/antenna_eco.py $D $E" > "$SRC/eco-antenna.log" 2>&1 \
  || { tail -30 "$SRC/eco-antenna.log"; exit 1; }
grep -h "ANTENNA_ECO" "$E"/*.log | sort -u || true
exec systemd-inhibit --what=sleep:idle --why="openlane $DST" nix-shell --run \
  "cd $P && openlane --run-tag $DST --from Odb.RemoveRoutingObstructions --with-initial-state $E/state_out.json $CFG"
