# 2:4 sparse weight-stationary INT8 systolic array, with a dense baseline

R x N PEs. Each PE row covers one group of 4 K-elements, so K = 4*R.
The sparse PE keeps the 2 surviving weights of its group plus 2-bit positions and
uses 2 multipliers. The dense baseline PE keeps all 4 weights and uses 4 multipliers.
Both have the same dataflow, interface, latency (R+N-1 cycles) and the same optional
zero-skip clock gating (`ZERO_SKIP`, `CLOCK_GATE`), so any area/timing/power difference at the
same feature level comes from the 2:4 structure. Results: [Results](#results).

## Specification

| Item | Value |
|---|---|
| Array size | 4×4 PEs (`R = 4`, `N = 4`), K = 16 |
| Data type | INT8 signed weights and activations |
| Accumulator | 32-bit signed (`ACC_W = 32`) |
| Sparsity | 2:4 structured (2 multipliers per PE; dense baseline: 4) |
| Dataflow | Weight-stationary |
| Secondary feature | Zero-skip clock gating (`ZERO_SKIP`, `CLOCK_GATE`) |
| Technology / clock | Sky130 hd, 25 ns (40 MHz) |

## Build order

1. RTL simulation: `make sim-all` (all 8 array variants), `make sim-npu`, `make sim-chip`
2. Test vectors: `python3 model/gen_vectors.py --R 4 --N 4 --M 64 --seed 1 --out build/power/vec_rand`
3. Layout, one run per variant: `scripts/ol_run.sh <label>_p openlane/<config>.json`
4. Post-route antenna ECO + OpenLane signoff: `scripts/antenna_eco.sh <label>_p openlane/<config>.json <label>_e`
   (the `_e` runs are the final layouts; STA, DRC, LVS, antenna, IR drop are OpenLane's own steps)
5. Gate-level verification: `scripts/sdf_sim.py <run> sparse|dense|chip`, `scripts/eqy.sh <config> <run>`,
   `scripts/sec_check.py <config> <run>`, then `python3 scripts/collect_verification.py`
6. Power, IR drop, EM: `scripts/power_all.sh` (OpenLane nix-shell), then `python3 scripts/summarize.py`
7. AI inference on the NPU: `make infer` (digits), `python3 model/infer_chip.py --dataset mnist`;
   MNIST dense vs 2:4 on both arrays: `python3 model/mnist_hw_compare.py`, then `scripts/power.sh`;
   gate-level chip energy (OpenLane nix-shell): `WIN=48 scripts/chip_power_exact.sh openlane/runs/chip_e <slice dir> <out.json>`
   (slices from `model/infer_chip.py --emit-slice`; MNIST sampled with `scripts/sample_slice.py`)
9. Extra signoff: `scripts/si_sta.sh` (OCV + crosstalk estimate), `scripts/si_hold_all.sh` (hold at all
   9 corners, coupling factor 1 and 0), `scripts/power_sdf.sh <run> <label>` (glitch-aware power), then
   `python3 scripts/collect_psdf.py`
8. Paper: `make paper` (figures, tables and numbers from `results/`, then `paper/main.pdf`)
   The layout figure needs the routed layouts rendered first (KLayout, in the OpenLane nix-shell):
   `for r in sparse_zscg_e dense_zscg_e chip_e; do klayout -zz -r scripts/render_layout.py -rd gds=$(ls openlane/runs/$r/final/gds/*.gds) -rd out=build/layout/$r.png -rd px=1000 -rd "bbox=$(python3 -c "import json;print(json.load(open('openlane/runs/$r/final/metrics.json'))['design__die__bbox'])")"; done`

## Results

Sky130 hd, 4x4 array (K=16, N=4), INT8 operands, 32-bit accumulators, 25 ns clock (40 MHz), full
OpenLane 2 flow to GDS for every variant plus the post-route antenna ECO. All final layouts
(`*_e` runs): DRC 0 (Magic, KLayout), LVS 0, antenna 0, setup and hold met at all 9 STA corners.
Power is OpenSTA `report_power` with SPEF parasitics and switching activity from a gate-level
simulation of each final netlist (typical corner); the gate-level run must reproduce the
expected outputs bit-exactly before power is reported.
Full table: `results/ppa/summary.md` (regenerate with `python3 scripts/summarize.py`).
Each compared pair uses one OpenLane configuration: the zero-skip pair and the chip use the final
config (5.0% OCV derate, slack margins, no post-GRT repair; slack below includes the derate), the
baseline pair and CG-only run use the earlier config (derate written as integer 5, which evaluates to no
derate; post-GRT repair; 0.05 ns margins). Slack in this table for those runs is OpenLane's own (no derate);
the paper reports every run re-analyzed with the 5% derate (`<run>/si_sta.json`).

| Variant | Logic area (um2) | Setup WS (ns) | Hold WS (ns) | Power, random (mW) | Power, real MLP (mW) |
|---|---|---|---|---|---|
| sparse, baseline | 228,101 | +6.49 | +0.101 | 12.60 | 11.10 |
| sparse, clock gating only | 220,414 | +6.12 | +0.123 | 12.20 (-3.2%) | 10.80 (-2.7%) |
| **sparse, zero-skip clock gating** | **192,860** | +3.76 | +0.204 | **9.38 (-25.6%)** | **8.51 (-23.3%)** |
| dense, baseline | 372,411 | +4.21 | +0.081 | 16.40 | 13.90 |
| dense, zero-skip clock gating | 295,995 | +2.69 | +0.207 | 10.80 (-34.1%) | 9.51 (-31.6%) |
| whole chip (SPI + buffers + array + postproc) | 646,409 | +1.12 | +0.155 | 22.0 (inference) | |

2:4 sparse vs dense at the same feature level:

| | Logic area | Power, random | Power, real |
|---|---|---|---|
| baseline (no gating) | -38.8% | -23.2% | -20.1% |
| zero-skip clock gating | -34.8% | -13.1% | -10.5% |

Worst static IR drop from real-workload activity (PDNSim, tt, 1.8 V) is below 1 mV on every array; OpenLane's vectorless estimate (default activity) is 1.8-25.3 mV (worst: dense baseline, 1.4%) and 0.30 mV on the chip. Remaining max-slew warnings (3-40 per array,
170 on the chip; at most 0.30 ns over the limit on the arrays and 0.65 ns on the chip, slow corner
except one chip net at tt) are included in the slack; the `clk` input net, which a pad would drive,
is up to 0.65 ns over.

Glitch-aware power (`scripts/power_sdf.sh`: SDF-annotated typical-corner simulation, inertial cell
delays, no interconnect delays; `results/power_sdf/summary.json`), real workload, base pair:
sparse 11.1 -> 15.4 mW, dense 13.9 -> 20.2 mW; the 2:4 saving grows from 20.1% to 23.8%.

Accuracy cost of 2:4 (INT8, mean over seeds; the paper's comparison is the equal epoch budget, where
dense also gets the fine-tuning epochs): digits 97.49% vs 97.67% dense (10 seeds), MNIST 97.90% vs
98.05% dense (5 seeds); paired gaps and t-tests in `results/*/equal_budget.md`. Dense trained for the
base epochs only: 97.64% (digits), 97.76% (MNIST).

The MNIST accuracies below differ by scope only: 97.90% is the 5-seed mean on the 10,000 test images,
97.99% the seed-0 model on all 10,000, and 98.10% the same seed-0 model on the first 1,000 images run on
the NPU (software gives the same 98.10% on those images). Digits: 97.33% is the seed-0 model on its
450-image test split.

End-to-end inference on the NPU (RTL, bit-exact with the integer reference):

| | digits 64-32-10 | MNIST 784-128-10 |
|---|---|---|
| test images | 450 | 1,000 |
| accuracy on the NPU | 97.33% | 98.10% |
| cycles per image | 104 | 4,300 |
| images/s at 40 MHz (compute only) | 384,172 | 9,302 |
| images/s over SPI (transfer only) | 233 | 6.6 |
| effective GOPS | 1.82 | 1.89 |

MNIST, each model on its own array (seed 0, same test images; `model/mnist_hw_compare.py`, then
`scripts/power.sh` on the final layouts with `results/mnist/hw_compare/{sparse,dense}`; outputs
bit-exact at gate level; array-only energy = power x 4,300 cycles x 25 ns,
`results/mnist/hw_compare/power.json`):

| Array / model | Accuracy (10k) | Power (mW) | Energy per image (uJ) |
|---|---|---|---|
| dense, baseline / dense INT8 (equal budget) | 98.14% | 13.00 | 1.397 |
| sparse, baseline / 2:4 INT8 | 97.99% | 8.50 | 0.914 (-34.6%) |
| dense, zero-skip CG / dense INT8 (equal budget) | 98.14% | 7.29 | 0.784 |
| sparse, zero-skip CG / 2:4 INT8 | 97.99% | 5.17 | 0.556 (-29.1%) |

The NPU runs above simulate the NPU-core RTL through its internal bus; one batch per dataset also
runs through the SPI pins of the routed chip netlist. Chip energy (`scripts/chip_power_exact.sh`,
one simulation dumping a 48-cycle window per NPU run, `results/inference/chip_power_exact_*.json`):
digits 66.2 nJ per image (23.4 mW average over the runs; all 128 values read back match); MNIST
uses the first 8 of 49 layer-1 passes (`scripts/sample_slice.py`), scaled to 49.
The older 64-cycle estimate (`results/inference/chip_power.json`, 83 nJ) is an upper bound.

Verification of the final netlists (`results/signoff/verification.json`): SDF-annotated
simulation at the slow corner passes for the sparse array, dense array and chip; partitioned
equivalence proves 98.8% of the sparse array's partitions (the rest are register bits synthesis
removed as sign extension, plus one adder that times out); a whole-design sequential miter is
checked by bounded model checking.

Observations
- 2:4 halves the multipliers per PE: 35-39% less logic area and 20-23% less power than dense, at the same clock.
- Zero-skip clock gating is what saves power (-21 to -23% sparse, -30 to -33% dense). Clock gating
  alone (valid/weight gating) is almost neutral here: it removes sequential power but the ICGs and
  the split clock tree add about as much clock power back, because the workload keeps `valid` high.
- Zero-skip helps dense more because dense has more multiplier switching to remove: each of its
  4 multipliers per PE is fed straight from an activation lane, so every held zero byte silences a
  multiplier. With it, the sparse/dense power gap narrows to 10-13% while the area gap stays at 35%.
- Logic area excludes fill/tap/decap cells; ICGs make the design smaller because they replace
  per-bit recirculating muxes.

```
model/gen_vectors.py   golden model, cycle-accurate dataflow model, hex vectors
model/infer_chip.py    closed-loop MLP inference on the NPU (digits / MNIST)
rtl/                   2:4 sparse design (sparse_pe, sparse_array, sparse_sa_top), npu_top, chip_top
rtl_dense/             dense baseline (dense_pe, dense_array, dense_sa_top)
rtl/cg_cells.v         clock-gating helpers: ICG (sky130 dlclkp with SKY130_ICG) and gated register
tb/                    self-checking testbenches (bit-exact, latency, MAC-activity check)
scripts/               OpenLane wrappers, antenna ECO, power, verification, summaries, paper assets
paper/                 research paper (make paper)
openlane/config.json            sparse, zero-skip clock gating      (run tag sparse_zscg)
openlane/config_cg.json         sparse, clock gating only           (sparse_cg)
openlane/config_zs0.json        sparse, baseline                    (sparse_base)
openlane/config_dense.json      dense, zero-skip clock gating       (dense_zscg)
openlane/config_dense_base.json dense, baseline                     (dense_base)
openlane/config_chip.json       whole chip                          (chip)
```

## Zero-skip clock gating

- `ZERO_SKIP=1`: the top level computes a zero flag for every activation byte; flags travel with the
  data through the skew registers and the PE row. A zero byte is not written into the pipeline
  register (that byte lane gets no clock edge), so the register keeps its last non-zero value and
  the multiplier fed from it does not toggle. The product of a flagged operand is masked to zero
  after the multiplier. Zero weights need no handling (their product is already zero).
- `CLOCK_GATE=1`: every register with an enable sits behind an integrated clock gate instead of a
  recirculating mux - weights (clocked only while loading), activation lanes, zero flags, partial
  sums, input skew and output de-skew (clocked only on valid beats).
- With `SKY130_ICG` defined the gates are `sky130_fd_sc_hd__dlclkp_{1,2,4}` (sized by load);
  otherwise a behavioural latch+AND model is used for RTL simulation.
- All four `ZERO_SKIP` x `CLOCK_GATE` combinations are bit-identical at the ports; `make sim-all`
  checks all of them for both designs. Defaults are `ZERO_SKIP=1 CLOCK_GATE=1`; the OpenLane configs
  select variants with `VERILOG_DEFINES` (`SA_ZERO_SKIP=0`, `SA_CLOCK_GATE=0`).

## Run

Simulation and yosys work on the host (iverilog, yosys, python3 + numpy); OpenLane runs in its nix-shell.

```bash
make sim-all                                              # sparse + dense, all 4 ZS x CG variants
R=8 N=8 M=128 make sim ZS=1 CG=1                          # bigger array
make synth-generic ; make synth-dense-generic             # generic gate counts
make synth-ecp5 ; make synth-dense-ecp5                   # FPGA resource counts

openlane --run-tag sparse_zscg openlane/config.json       # one variant to GDS (see list above)
```

Change the array size for OpenLane by editing the `R` / `N` defaults in the top-level file.
A run killed part-way (reboot, suspend) can be resumed from the step that died:
`openlane --run-tag <tag> --from <Step.Id> --with-initial-state openlane/runs/<tag>/<last good step>/state_out.json <config>`.
`scripts/ol_run.sh <tag> <config> [<Step.Id> <last good step dir>]` does both (fresh or resumed run) and wraps
OpenLane in `systemd-inhibit --what=sleep:idle` so a laptop does not suspend mid-run.

## Interfaces

- Sparse weights: pulse `w_we` per PE, `w_word = {idx1, idx0, val1, val0}` (20 bits).
- Dense weights: same, `w_word = {w3, w2, w1, w0}` (32 bits).
- Inputs: `x_valid` + `x_data` (R groups of 4 int8, group r in `[32r +: 32]`).
- Outputs: `y_valid` + `y_data` (N int32, column j in `[32j +: 32]`).

## Accuracy experiment

`model/accuracy_experiment.py` trains a 64-32-10 MLP on the scikit-learn 8x8 digits set,
prunes it to 2:4 (groups of 4 along K, per output neuron), fine-tunes with the mask fixed,
quantizes to INT8 with integer requantization (bias add, 16-bit multiplier, arithmetic shift,
clamp to 0..127 - implemented in `rtl/postproc.v`), then runs the
quantized network through the cycle-accurate array model tiled onto the 4x4 array and checks
the logits are identical to a plain integer matmul.

```bash
nix-shell -p python3Packages.numpy python3Packages.scikit-learn --run "make accuracy"
```

Outputs in `results/accuracy/`: `summary.md`, `runs.json` (per seed), the quantized model of
the first seed, and `real_vectors/` - one real layer-1 tile (16 inputs x 4 neurons, 64 test
images) in the testbench's hex format. To run the Verilog on real network data:

```bash
make sim ZS=1 CG=1                              # builds build/sim.vvp
cp results/accuracy/real_vectors/*.hex build/
(cd build && vvp sim.vvp)                       # sparse design on real data
make sim-dense ZS=1 CG=1
cp results/accuracy/real_vectors/*.hex build/
(cd build && vvp sim_dense.vvp)                 # dense baseline on the same data
```

Equal-training-budget control (dense networks also get the fine-tuning epochs; writes
`results/{accuracy,mnist}/equal_budget.{json,md}` only):

```bash
nix-shell -p python3Packages.numpy python3Packages.scikit-learn --run \
  "python3 model/equal_budget.py digits && python3 model/equal_budget.py mnist"
```

Result: digits dense 97.67% vs 2:4 97.49%, MNIST (5 seeds) dense 98.05% vs 2:4 97.90% (INT8).

Synthesis-level scaling sweep (sparse vs dense, ZS+CG, 4x4/8x8/16x16, sky130 tt;
results in `results/scaling/*.stat`; 16x16 dense takes about 10 min):

```bash
cd ~/openlane2 && nix-shell --run "~/Documents/sparse_sa/scripts/scaling_sweep.sh"
```

Logic-area reduction: 39.6% (4x4), 37.7% (8x8), 37.0% (16x16).

## Post-processing stage (`rtl/postproc.v`)
Bias add, integer requantization (16-bit multiplier + shift, rounded), ReLU or INT8 saturate, or raw
bypass for the last layer. 4 pipeline stages, N lanes, config may change every beat.
`make sim-pp` generates vectors from the real quantized network (layer 1 and 2 accumulators) plus
600 random/boundary beats, and checks every output bit-exactly plus the 4-cycle latency.
`make synth-pp-generic` for gate counts; `openlane openlane/config_pp.json` for the ASIC flow.

Sky130, 25 ns, 4 lanes (`RUN_2026-12-13_18-25-22`, run directory no longer kept): 176,514 um2 std-cell area, 35,028 cells,
worst setup +8.52 ns, worst hold +0.125 ns, DRC and LVS pass, 5 residual antenna nets.

## Whole chip (`rtl/chip_top.v`)
SPI slave -> host bus -> `npu_top` (buffers, controller, array, postproc). `make sim-npu` (bus) and `make sim-chip` (SPI pins). Frame: 56 SCK clocks = cmd[8] addr[16] data[32]; SCK <= clk/12. ASIC: `scripts/ol_run.sh chip_p openlane/config_chip.json`, then the antenna ECO (buffers default to 16 beats).
The reset synchronizer releases on the falling clock edge (last stage), which gives the reset tree
half a clock period of removal margin; with a rising-edge release the async-reset pins failed hold.

Sky130, 25 ns, zero-skip clock gating (run tag `chip_e`): 646,409 um2 logic area, 7,181 flops,
128 ICGs, worst setup +1.12 ns, worst hold +0.155 ns (5% OCV derate applied), DRC 0 (route, Magic, KLayout), LVS 0,
antenna 0. The final netlist passes the SPI-pin testbench at gate level, with SDF cell delays at
the slow corner, and runs an MLP slice over SPI bit-exactly (`scripts/chip_power.sh`).

## Implementation evidence (`results/reports/`)
`python3 scripts/export_reports.py` copies the key reports of every final run (the full run
directories are not in git): OpenLane metrics, worst setup/hold paths, every slew/cap/fanout
warning per corner, Magic/KLayout DRC and Netgen LVS results, OCV/crosstalk re-checks, gate-level
power reports (zero-delay and SDF), SDF simulation results, and the EQY / bounded-check logs.
Per run it also writes `flow_config.json` (source config file, resolved flow settings, and the derate
the STA log shows was applied) and `irdrop_vectorless.rpt` (OpenLane's vectorless IR drop; the
activity-based IR drop is at the end of each `power/*_real.rpt`).

Two flow configurations were used; `results/reports/configurations.md` lists them per run:

| Configuration | Runs (config file) | Derate in flow | Post-GRT repair | Setup / hold margin (ns) |
|---|---|---|---|---|
| earlier | sparse_base_e (`config_zs0.json`), sparse_cg_e (`config_cg.json`), dense_base_e (`config_dense_base.json`) | none (integer 5 evaluates to 0) | yes | 0.05, 0.025 / 0.1, 0.05 (defaults) |
| final | sparse_zscg_e (`config.json`), dense_zscg_e (`config_dense.json`), chip_e (`config_chip.json`) | 5% (written 5.0) | no | 1.5, 1.5 / 0.2, 0.15 |

Rebuild a run in the OpenLane 2.3.10 nix-shell: `openlane --run-tag <label>_p openlane/<config file>`,
then `scripts/antenna_eco.sh <label>_p openlane/<config file> <label>_e` and the re-checks (Build order above). Sparse and dense are compared only within one
configuration; all timing in the paper is re-analyzed with the 5% derate (`scripts/si_sta.sh`).
Per-seed accuracy: `results/{accuracy,mnist}/equal_budget.json`.

## Known limits

- Row 0 / column 0 PEs take activations straight from the input port, so their multipliers are not
  shielded by a held register (every other PE is).
- Zero-skip covers zero activations; a zero weight still lets the multiplier toggle with its activation.
- Power is from a single typical corner; compare variants, not absolute mW.
- Max-slew warnings remain at the slow corner (see Results); no DFT/scan or pad ring.
- Max-fanout warnings (limit 10): mostly clock-tree buffers driving up to 20 flops; signal nets
  have at most 26 loads. Their delay is in the reported slack.
- OpenLane 2 applies no OCV derate when `TIME_DERATING_CONSTRAINT` is an integer (Tcl integer
  division in `base.sdc`); the configs use `5.0`. `scripts/si_sta.sh` re-checks every final run
  with the 5% derate and a crosstalk estimate (coupling caps x2 for setup; hold at all 9 corners
  with factors 1 and 0 via `scripts/si_hold_all.sh`; first-order, not a strict bound). All arrays
  pass; the full chip loses ~0.7 ns setup under the stacked bound (about 39 MHz instead of 40).
- `RUN_POST_GRT_DESIGN_REPAIR` is off for sparse_zscg, dense_zscg and the chip: it built a chain of ~45 wire
  buffers on the most critical net.
- Formal equivalence of the routed netlist is partitioned (98.8% proven) plus bounded sequential
  checking, not a complete unbounded proof.

## Tool and PDK versions
| Tool | Version |
|---|---|
| OpenLane 2 | 2.3.10 (nix-shell) |
| OpenROAD / OpenSTA | OpenROAD edf00dff, OpenSTA 2.6.0 (bundled with OpenLane) |
| Yosys (OpenLane flow) | 0.46 |
| Magic / Netgen / KLayout | 8.3.489 / 1.5.278 / 0.29.4 |
| SKY130 PDK (volare) | sky130A, 0fe599b2afb6708d281543108caf8310912f54af, `sky130_fd_sc_hd` |
| Host simulation / synthesis sweep | Icarus Verilog 13.0, Yosys 0.67 |
| Python (accuracy) | Python 3.14, NumPy 2.5.4, scikit-learn 1.9.1 (nix-shell) |

## Multiplier switching activity
`python3 scripts/mult_activity.py` simulates the RTL (`tb/tb_power.v`) of the sparse and dense arrays,
without and with zero-skip clock gating, on the real MLP vectors and counts bit transitions on every
multiplier input and output from the VCD (`results/power/mult_activity.json`). Zero-skip cuts
operand changes to zero from 391 to 25 (sparse) and 596 to 37 (dense), all remaining ones at PE(0,0),
which is fed straight from the input port; operand bit transitions fall 28% (sparse 6,014 -> 4,334;
dense 9,144 -> 6,630) and product bit transitions 34%, over the 72-cycle window (x/z changes excluded).
Zero-delay RTL: glitches inside the multipliers are not counted.

## Flow-configuration effect
The dense ZS+CG RTL was also laid out with the earlier configuration (`openlane/runs/dense_zscg_e_noderate`,
DRC/LVS/antenna clean). `python3 scripts/flow_effect.py` (after `scripts/power.sh openlane/runs/dense_zscg_e_noderate
dense_zscg_earlycfg_real results/accuracy/real_vectors dense`) compares it with dense_base_e and dense_zscg_e on
the real workload (`results/power/flow_effect.json`): 13.90 mW (dense base) -> 9.77 mW (dense ZS+CG, same
earlier configuration) -> 9.51 mW (dense ZS+CG, final configuration). Zero-skip clock gating itself saves
29.7%; the final configuration lowers power a further 2.7% and logic area 5.7% (313,970 -> 295,995 um2).
No earlier-configuration sparse ZS+CG layout exists.

## Power with real switching activity
`scripts/power.sh <run dir> <label> <vector dir> [sparse|dense]`: gate-level simulation of the final
netlist with the sky130 cell models (`tb/tb_power.v`, `-DDENSE` for the dense top), output check,
then OpenSTA `report_power` with the run's SPEF and the VCD. The VCD is dumped only while data
streams, so its timestamps are rebased to 0 (`power0.vcd`) - otherwise STA averages the toggles over
the unrecorded reset/weight-load time and under-reports power by ~25%.

`scripts/power_all.sh [label ...]` (inside the OpenLane nix-shell) runs every variant on both
workloads and then `scripts/summarize.py`. Workloads: random 2:4 vectors in `build/power/vec_rand`
(`python3 model/gen_vectors.py --R 4 --N 4 --M 64 --seed 1 --out build/power/vec_rand`, ~48% zero
products) and the real MLP tile in `results/accuracy/real_vectors` (~36% zero products).

## License
MIT, see `LICENSE`.
