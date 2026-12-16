#!/usr/bin/env bash
# Crosstalk bound (scripts/si_sta.tcl) for final runs, inside the OpenLane nix-shell.
# usage: scripts/si_sta.sh <run dir> ...   writes <run>/si_sta.json
# For each run: setup at ss/100C/1.60V with max-RC SPEF, hold at ff/-40C/1.95V with min-RC SPEF,
# each with coupling factor 1 (nominal) and the SI bound (2 for setup, 0 for hold), and each
# without derate (OpenLane's signoff STA: the final SDC carries no derate, so this must match
# OpenLane's reported slack) and with a 5% OCV derate (early 0.95 / late 1.05).
set -euo pipefail
LD=$(dirname "$(find "$HOME/.volare" -path '*sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib' | head -1)")
for RUN in "$@"; do
  NL=$(ls "$RUN"/final/nl/*.nl.v | head -1); TOP=$(basename "$NL" .nl.v)
  SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1)
  res="{"
  for cfg in max:ss_100C_1v60:max:1:0 max:ss_100C_1v60:max:1:5 max:ss_100C_1v60:max:2:0 max:ss_100C_1v60:max:2:5 \
             min:ff_n40C_1v95:min:1:0 min:ff_n40C_1v95:min:1:5 min:ff_n40C_1v95:min:0:0 min:ff_n40C_1v95:min:0:5; do
    IFS=: read -r mode lib rc cc der <<< "$cfg"
    SPEF=$(ls "$RUN"/final/spef/$rc/*.spef | head -1)
    out=$(LIB=$LD/sky130_fd_sc_hd__$lib.lib NL=$NL TOP=$TOP SDC=$SDC SPEF=$SPEF CC=$cc MODE=$mode DERATE=$der \
          sta -no_splash -exit "$(dirname "$0")/si_sta.tcl" 2>&1 | grep SI_STA)
    echo "$(basename "$RUN") $lib rc=$rc derate=$der $out"
    ws=$(sed -E 's/.*ws=([^ ]+).*/\1/' <<< "$out")
    res="$res\"${mode}_cc${cc}_derate${der}\": $ws, "
  done
  echo "${res%, }}" > "$RUN/si_sta.json"
done
