#!/usr/bin/env bash
# Synthesis-level scaling sweep: logic cell area of the 2:4 sparse and dense arrays
# (zero-skip + clock gating) for R x N = 4x4, 8x8, 16x16, mapped to sky130_fd_sc_hd (tt).
# Pre-placement numbers (no CTS, repair or fill); each size is run through the same script.
# usage (inside the openlane nix-shell for yosys): scripts/scaling_sweep.sh [sizes...]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LIB=$(ls ~/.volare/volare/sky130/versions/*/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib | head -1)
OUT=$ROOT/results/scaling
mkdir -p "$OUT"
SIZES=${*:-4 8 16}
for n in $SIZES; do
  for v in sparse dense; do
    log=$OUT/${v}_${n}x${n}.log
    [ -s "$log" ] && grep -q 'Chip area' "$log" && { echo "skip $v $n"; continue; }
    if [ $v = sparse ]; then
      files="$ROOT/rtl/cg_cells.v $ROOT/rtl/sparse_pe.v $ROOT/rtl/sparse_array.v $ROOT/rtl/sparse_sa_top.v"; top=sparse_sa_top
    else
      files="$ROOT/rtl/cg_cells.v $ROOT/rtl_dense/dense_pe.v $ROOT/rtl_dense/dense_array.v $ROOT/rtl_dense/dense_sa_top.v"; top=dense_sa_top
    fi
    echo "== $v ${n}x${n}"
    yosys -q -l "$log" -p "
      read_liberty -lib $LIB
      read_verilog -DSKY130_ICG $files
      chparam -set R $n -set N $n $top
      synth -top $top -flatten
      dfflibmap -liberty $LIB
      abc -liberty $LIB
      opt_clean
      tee -o $OUT/${v}_${n}x${n}.stat stat -liberty $LIB
    " >/dev/null
    grep 'Chip area' "$OUT/${v}_${n}x${n}.stat"
  done
done
