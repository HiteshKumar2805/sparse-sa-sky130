#!/usr/bin/env bash
# Power for every OpenLane variant on both workloads, then the PPA summary table.
# Run inside the OpenLane nix-shell, from the project root. Missing runs are skipped.
# usage: scripts/power_all.sh [label ...]   (no labels = all variants)
set -e
R=openlane/runs
# label : run dir : kind
S=${SA_RUN_SUFFIX-_e}   # run tag suffix, as in scripts/summarize.py
VARIANTS="
sparse_base:$R/sparse_base$S:sparse
sparse_cg:$R/sparse_cg$S:sparse
sparse_zscg:$R/sparse_zscg$S:sparse
dense_base:$R/dense_base$S:dense
dense_zscg:$R/dense_zscg$S:dense
dense_zswg:$R/dense_zswg$S:dense
"
# random 2:4 workload, regenerated on the host with: python3 model/gen_vectors.py --R 4 --N 4 --M 64 --seed 1 --out build/power/vec_rand
RAND=build/power/vec_rand
[ -f $RAND/x.hex ] || { echo "missing $RAND (see comment above)"; exit 1; }
for v in $VARIANTS; do
  IFS=: read -r label run kind <<< "$v"
  # optional args: only these labels (e.g. scripts/power_all.sh sparse_zscg dense_base)
  if [ $# -gt 0 ] && [[ " $* " != *" $label "* ]]; then continue; fi
  if [ ! -d "$run/final/nl" ]; then echo "skip $label (no run at $run)"; continue; fi
  for w in rand:$RAND real:results/accuracy/real_vectors; do
    n=${w%%:*}; d=${w#*:}
    scripts/power.sh "$run" "${label}_$n" "$d" "$kind"
  done
done
python3 scripts/summarize.py
