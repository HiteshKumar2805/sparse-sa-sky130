#!/usr/bin/env bash
# Run scripts/eqy_check.py with eqy/sby/yosys from the OpenLane nix store (no nix-shell needed).
# usage: scripts/eqy.sh <openlane config.json> <run dir> [--jobs N]
pick() { ls -d /nix/store/*-"$1" 2>/dev/null | grep -v '\.drv$' | head -1; }
EQY=$(pick yosys-eqy); SBY=$(pick yosys-sby); YS=$(pick yosys-with-plugins)
[ -n "$EQY" ] && [ -n "$SBY" ] && [ -n "$YS" ] || { echo "eqy/sby/yosys not found in /nix/store"; exit 1; }
export PATH="$YS/bin:$EQY/bin:$SBY/bin:$PATH"
exec python3 "$(dirname "$0")/eqy_check.py" "$@"
