#!/usr/bin/env bash
# usage: scripts/power.sh <openlane run dir> <label> <vector dir> [sparse|dense]
# Gate-level simulates the run's netlist with the vectors in <vector dir>
# (weights.hex x.hex y.hex), then reports power from the resulting VCD.
# Run inside the OpenLane nix-shell, from the project root.
set -euo pipefail
RUN=$1; LABEL=$2; VEC=$3; KIND=${4:-sparse}
OUT=build/power/$LABEL; mkdir -p "$OUT"
NL=$(ls "$RUN"/final/nl/*.nl.v | head -1)
SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1)
LIB=$(dirname "$(find "${PDK_ROOT:-$HOME/.volare}" "$HOME/.volare" -path "*sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib" 2>/dev/null | head -1)")/sky130_fd_sc_hd__tt_025C_1v80.lib
SPEF=$(find "$RUN"/final/spef -type f -name '*.nom.spef' | head -1 || true)
PDKV=$(find "${PDK_ROOT:-$HOME/.volare}" "$HOME/.volare" -path '*sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v' 2>/dev/null | head -1)
PRIM=$(dirname "$PDKV")/primitives.v
echo "netlist $NL"; echo "cells   $PDKV"; echo "spef    ${SPEF:-none}"
cp "$VEC"/x.hex "$VEC"/y.hex "$OUT"/
if [ "$KIND" = dense ]; then cp "$VEC"/weights_dense.hex "$OUT"/weights.hex; DEF=-DDENSE
else cp "$VEC"/weights.hex "$OUT"/weights.hex; DEF=; fi
iverilog -g2012 $DEF -DFUNCTIONAL -DUNIT_DELAY='#0' -s tb_power -o "$OUT/gl.vvp" \
  "$PRIM" "$PDKV" "$NL" tb/tb_power.v
(cd "$OUT" && vvp gl.vvp +vcd=power.vcd) | tee "$OUT/gl.log"
grep -q "RESULT: PASS" "$OUT/gl.log"
# dump starts after reset/weight load; rebase timestamps to 0 so STA's
# activity window matches the dumped window (else power is underestimated)
awk 'BEGIN{o=-1} /^#[0-9]+$/{t=substr($0,2)+0; if(o<0)o=t; print "#" (t-o); next} {print}' \
  "$OUT/power.vcd" > "$OUT/power0.vcd"
ODB=$(ls "$RUN"/final/odb/*.odb | head -1) LIB=$LIB SDC=$SDC SPEF=${SPEF:-} VCD=$OUT/power0.vcd IRDIR=$OUT \
  openroad -no_splash -exit scripts/power.tcl | tee "$OUT/power.rpt"
