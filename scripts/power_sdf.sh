#!/usr/bin/env bash
# Power with glitches: timing-annotated gate-level simulation (cell delays of the typical
# corner, scripts/sdf_sim.py --vcd, host Icarus) followed by the same OpenSTA power report
# as scripts/power.sh (which uses zero-delay activity and so has no glitch power).
# usage (outside nix-shell): scripts/power_sdf.sh <run dir> <label> <vector dir> <sparse|dense>
set -euo pipefail
cd "$(dirname "$0")/.."
RUN=$1; LABEL=$2; VEC=$3; KIND=$4
[ -s build/power_sdf/$LABEL/power0.vcd ] || python3 scripts/sdf_sim.py "$RUN" "$KIND" --corner nom_tt_025C_1v80 --vec "$VEC" --vcd --tag "_$LABEL"
D=build/sdf/$(basename "$RUN")_nom_tt_025C_1v80_$LABEL
OUT=build/power_sdf/$LABEL; mkdir -p "$OUT"
if [ ! -s "$OUT/power0.vcd" ]; then
NL=$(ls "$RUN"/final/nl/*.nl.v | head -1)
python3 scripts/vcd_unclean.py "$NL" "$D/power.vcd" "$OUT/power_orig.vcd"
awk 'BEGIN{o=-1} /^#[0-9]+$/{t=substr($0,2)+0; if(o<0)o=t; print "#" (t-o); next} {print}' \
  "$OUT/power_orig.vcd" > "$OUT/power0.vcd"
rm -f "$D/power.vcd" "$OUT/power_orig.vcd"
fi
LIB=$(find "$HOME/.volare" -path '*sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib' | head -1)
SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1)
SPEF=$(find "$RUN"/final/spef -type f -name '*.nom.spef' | head -1)
ODB=$(ls "$RUN"/final/odb/*.odb | head -1)
ROOT=$PWD
(cd ~/openlane2 && nix-shell --run "cd $ROOT && ODB=$ODB LIB=$LIB SDC=$SDC SPEF=$SPEF VCD=$OUT/power0.vcd \
  openroad -no_splash -exit scripts/power.tcl" ) > "$OUT/power.rpt" 2>&1
grep -E '^Total|^Sequential|^Combinational|^Clock' "$OUT/power.rpt"
