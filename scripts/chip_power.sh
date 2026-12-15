#!/usr/bin/env bash
# Energy per inference of the whole chip, from its routed gate-level netlist.
# usage: scripts/chip_power.sh <chip run dir> <slice dir>
#   <slice dir> from: python3 model/infer_chip.py --emit-slice <slice dir>
# 1. runs the slice program (one batch of 16 images: 4 layer-1 passes, 2 layer-2 passes)
#    through the SPI pins of the gate-level chip and checks every value read back
# 2. for each of the 6 NPU runs, dumps the activity of a 64-clock window from the start
#    command and reports its power with OpenSTA (typical corner, extracted parasitics)
# 3. energy per batch = 8 x (4 layer-1 windows) + 3 x (2 layer-2 windows), per image = / 16
# Run inside the OpenLane nix-shell, from the project root. Writes results/inference/chip_power.json.
set -euo pipefail
RUN=$1; SL=$(realpath "$2")
OUT=build/chip_power; mkdir -p "$OUT"
NL=$(realpath "$(ls "$RUN"/final/nl/*.nl.v | head -1)")
SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1)
ODB=$(ls "$RUN"/final/odb/*.odb | head -1)
SPEF=$(find "$RUN"/final/spef -type f -name '*.nom.spef' | head -1)
LIB=$(find "${PDK_ROOT:-$HOME/.volare}" "$HOME/.volare" -path "*sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib" 2>/dev/null | head -1)
PDKV=$(find "${PDK_ROOT:-$HOME/.volare}" "$HOME/.volare" -path '*sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v' 2>/dev/null | head -1)
PRIM=$(dirname "$PDKV")/primitives.v
iverilog -g2012 -DFUNCTIONAL -DUNIT_DELAY='#0' -s tb_chip_prog -o "$OUT/gl.vvp" \
  "$PRIM" "$PDKV" "$NL" tb/tb_chip_prog.v

run_one() {   # $1 = window index (-1 = full functional run)
  d=$OUT/w$1; mkdir -p "$d"; cp "$SL/prog.txt" "$d/"
  (cd "$d" && vvp -n ../gl.vvp +window=$1 > sim.log)
}
J=${CHIP_POWER_JOBS:-3}   # concurrent simulations / power runs
throttle() { while [ "$(jobs -rp | wc -l)" -ge "$J" ]; do wait -n; done; }
for k in -1 0 1 2 3 4 5; do throttle; run_one $k & done
wait
grep -v '^C' "$OUT/w-1/out.txt" | diff -q - "$SL/expected.txt" \
  && echo "gate-level chip: all $(wc -l < "$SL/expected.txt") values read back over SPI match" \
  || { echo "gate-level chip: MISMATCH"; exit 1; }
for k in 0 1 2 3 4 5; do
  throttle
  d=$OUT/w$k
  awk 'BEGIN{o=-1} /^#[0-9]+$/{t=substr($0,2)+0; if(o<0)o=t; print "#" (t-o); next} {print}' \
    "$d/window.vcd" > "$d/window0.vcd"
  ODB=$ODB LIB=$LIB SDC=$SDC SPEF=$SPEF VCD=$d/window0.vcd SCOPE=tb_chip_prog/dut \
    openroad -no_splash -exit scripts/power.tcl > "$d/power.rpt" 2>&1 &
done
wait
python3 - "$OUT" "$SL" <<'EOF'
import json, os, sys
out, sl = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.join(sl, "slice.json")))
T_WIN = 64 * 25e-9
cyc = [int(l.split()[1]) for l in open(os.path.join(out, "w-1", "out.txt")) if l.startswith("C")]
P = []
for k in range(6):
    tot = None
    for line in open(os.path.join(out, f"w{k}", "power.rpt")):
        f = line.split()
        if f and f[0] == "Total" and len(f) >= 5:
            tot = float(f[4])
    P.append(tot)
e_l1 = sum(P[0:4]) * T_WIN          # one output group of layer 1: 4 passes
e_l2 = sum(P[4:6]) * T_WIN          # one output group of layer 2: 2 passes
e_batch = meta["runs_per_batch"]["layer1"] * e_l1 + meta["runs_per_batch"]["layer2"] * e_l2
res = {"window_power_w": P, "window_s": T_WIN, "run_cycles": cyc,
       "avg_compute_power_w": sum(P) / len(P),
       "energy_per_batch_j": e_batch, "energy_per_image_j": e_batch / meta["batch"],
       "note": "64-clock windows from each start command (runs take %s cycles); window energy is an "
               "upper bound on run energy" % sorted(set(cyc))}
os.makedirs("results/inference", exist_ok=True)
json.dump(res, open("results/inference/chip_power.json", "w"), indent=2)
print("window power (mW):", ", ".join("%.2f" % (1e3 * p) for p in P))
print("energy per image: %.1f nJ   average compute power: %.2f mW" %
      (1e9 * res["energy_per_image_j"], 1e3 * res["avg_compute_power_w"]))
EOF
