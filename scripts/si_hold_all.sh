#!/usr/bin/env bash
# Hold under the crosstalk bound at every corner (3 libraries x 3 RC extractions), with the 5%
# OCV derate: coupling factor 0 (every aggressor switches the same way) and, for reference, 1.
# usage (inside the OpenLane nix-shell): scripts/si_hold_all.sh <run dir> ...  -> <run>/si_hold_all.json
set -euo pipefail
LD=$(dirname "$(find "$HOME/.volare" -path '*sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib' | head -1)")
for RUN in "$@"; do
  NL=$(ls "$RUN"/final/nl/*.nl.v | head -1); TOP=$(basename "$NL" .nl.v)
  SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1)
  res="{"
  for lib in ss_100C_1v60 tt_025C_1v80 ff_n40C_1v95; do
    for rc in min nom max; do
      for cc in 1 0; do
        SPEF=$(ls "$RUN"/final/spef/$rc/*.spef | head -1)
        out=$(LIB=$LD/sky130_fd_sc_hd__$lib.lib NL=$NL TOP=$TOP SDC=$SDC SPEF=$SPEF CC=$cc MODE=min DERATE=5 \
              sta -no_splash -exit "$(dirname "$0")/si_sta.tcl" 2>&1 | grep SI_STA)
        ws=$(sed -E 's/.*ws=([^ ]+).*/\1/' <<< "$out")
        echo "$(basename "$RUN") $lib rc=$rc cc=$cc hold ws=$ws"
        res="$res\"${lib}_${rc}_cc${cc}\": $ws, "
      done
    done
  done
  echo "${res%, }}" > "$RUN/si_hold_all.json"
done
