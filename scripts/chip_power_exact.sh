#!/usr/bin/env bash
# Chip energy per inference with one window per NPU run of a slice (one output group of each
# layer, every accumulate pass), all from a single gate-level simulation through the SPI pins.
# Window = WIN clocks from the start command (default 48: the 43-cycle run plus the SPI
# synchronizer latency), instead of the fixed 64-clock upper bound of scripts/chip_power.sh.
# usage (inside the OpenLane nix-shell, project root): scripts/chip_power_exact.sh <chip run> <slice dir> <out json>
set -euo pipefail
RUN=$1; SL=$(realpath "$2"); RES=$3; WIN=${WIN:-48}
OUT=build/chip_power_exact/$(basename "$SL"); mkdir -p "$OUT"
NL=$(realpath "$(ls "$RUN"/final/nl/*.nl.v | head -1)")
SDC=$(ls "$RUN"/final/sdc/*.sdc | head -1); ODB=$(ls "$RUN"/final/odb/*.odb | head -1)
SPEF=$(find "$RUN"/final/spef -type f -name '*.nom.spef' | head -1)
LIB=$(find "$HOME/.volare" -path "*sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib" | head -1)
PDKV=$(find "$HOME/.volare" -path '*sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v' | head -1)
PRIM=$(dirname "$PDKV")/primitives.v
if [ ! -s "$OUT/windows.vcd" ]; then
  iverilog -g2012 -DFUNCTIONAL -DUNIT_DELAY='#0' -s tb_chip_prog -o "$OUT/gl.vvp" "$PRIM" "$PDKV" "$NL" tb/tb_chip_prog.v
  cp "$SL/prog.txt" "$OUT/"
  (cd "$OUT" && vvp -n gl.vvp +allwin=$WIN > sim.log)
  grep -v '^C' "$OUT/out.txt" | diff -q - "$SL/expected.txt" \
    && echo "gate-level chip: all $(wc -l < "$SL/expected.txt") values read back over SPI match" \
    || { echo "gate-level chip: MISMATCH"; exit 1; }
fi
n=$(python3 scripts/vcd_split.py "$OUT/windows.vcd" "$OUT/w")
echo "$n windows"
for ((k=0; k<n; k++)); do
  [ -s "$OUT/w$k.rpt" ] && grep -q '^Total' "$OUT/w$k.rpt" && continue
  ODB=$ODB LIB=$LIB SDC=$SDC SPEF=$SPEF VCD=$OUT/w$k.vcd SCOPE=tb_chip_prog/dut \
    openroad -no_splash -exit scripts/power.tcl > "$OUT/w$k.rpt" 2>&1
  rm -f "$OUT/w$k.vcd"
done
python3 - "$OUT" "$SL" "$RES" "$WIN" "$n" <<'PY'
import json, os, sys
out, sl, res_f, win, n = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
meta = json.load(open(os.path.join(sl, "slice.json")))
cyc = [int(l.split()[1]) for l in open(os.path.join(out, "out.txt")) if l.startswith("C")]
P = []
for k in range(n):
    P.append(next(float(l.split()[4]) for l in open(os.path.join(out, f"w{k}.rpt"))
                  if l.split()[:1] == ["Total"] and len(l.split()) >= 5))
assert n == len(meta["runs"]), (n, len(meta["runs"]))
T = win * 25e-9
l1 = [p for p, r in zip(P, meta["runs"]) if r[0] == "layer1"]
l2 = [p for p, r in zip(P, meta["runs"]) if r[0] == "layer2"]
pt = meta.get("passes_total", {"layer1": len(l1), "layer2": len(l2)})   # sampled slices: scale up
e_l1 = sum(l1) / len(l1) * pt["layer1"] * T
e_l2 = sum(l2) / len(l2) * pt["layer2"] * T
e_batch = meta["runs_per_batch"]["layer1"] * e_l1 + meta["runs_per_batch"]["layer2"] * e_l2
res = {"dataset": meta.get("dataset"), "window_cycles": win, "run_cycles": sorted(set(cyc)),
       "windows": n, "sampled": meta.get("sampled"), "window_power_w": P, "avg_window_power_w": sum(P) / n,
       "energy_per_run_j": sum(P) / n * T, "energy_per_batch_j": e_batch,
       "energy_per_image_j": e_batch / meta["batch"],
       "note": f"one {win}-clock window per NPU run of one output group per layer, scaled by the "
               f"output groups per batch {meta['runs_per_batch']}"}
json.dump(res, open(res_f, "w"), indent=2)
print(f"avg window power {1e3 * res['avg_window_power_w']:.2f} mW, energy/run {1e9 * res['energy_per_run_j']:.1f} nJ, "
      f"energy/image {1e9 * res['energy_per_image_j']:.1f} nJ")
PY
