# 2:4 sparse weight-stationary INT8 systolic array, with a dense baseline

R x N PEs. Each PE row covers one group of 4 K-elements, so K = 4*R.
The sparse PE keeps the 2 surviving weights of its group plus 2-bit positions and
uses 2 multipliers. The dense baseline PE keeps all 4 weights and uses 4 multipliers.
Both have the same dataflow, interface, latency (R+N-1 cycles) and the same optional
zero-skip clock gating (`ZERO_SKIP`, `CLOCK_GATE`), so any area/timing/power difference at the
same feature level comes from the 2:4 structure. Results: [Results](#results).

## Results

Sky130 hd, 4x4 array (K=16, N=4), 25 ns clock, full OpenLane 2 flow to GDS for every variant,
DRC 0 and LVS 0 on all. Power is OpenSTA `report_power` with SPEF parasitics and switching
activity from a gate-level simulation of each final netlist (typical corner); the gate-level
run must reproduce the expected outputs bit-exactly before power is reported.
Full table: `results/ppa/summary.md` (regenerate with `python3 scripts/summarize.py`).

| Variant | Logic area (um2) | Setup WS (ns) | Power, random (mW) | Power, real MLP (mW) |
|---|---|---|---|---|
| sparse, baseline | 233,100 | +7.23 | 12.00 | 10.60 |
| sparse, clock gating only | 223,930 | +6.60 | 11.80 (-1.7%) | 10.50 (-0.9%) |
| **sparse, zero-skip clock gating** | **208,694** | +5.19 | **9.41 (-21.6%)** | **8.53 (-19.5%)** |
| dense, baseline | 390,677 | +6.22 | 15.80 | 13.50 |
| dense, zero-skip clock gating | 323,829 | +5.12 | 10.80 (-31.6%) | 9.55 (-29.3%) |

2:4 sparse vs dense at the same feature level:

| | Logic area | Power, random | Power, real |
|---|---|---|---|
| baseline (no gating) | -40.3% | -24.1% | -21.5% |
| zero-skip clock gating | -35.6% | -12.9% | -10.7% |

Accuracy cost of 2:4 (digits MLP, INT8, 10 seeds): 97.49% vs 97.64% dense (`results/accuracy/summary.md`).

Observations
- 2:4 halves the multipliers per PE: 40% less logic area and 21-24% less power than dense, at the same clock.
- Zero-skip clock gating is what saves power (-20% sparse, -30% dense). Clock gating alone
  (valid/weight gating) is almost neutral here: it removes sequential power but the ICGs and the
  split clock tree add about as much clock power back, because the workload keeps `valid` high.
- Zero-skip helps dense more because dense has more multiplier switching to remove: each of its
  4 multipliers per PE is fed straight from an activation lane, so every held zero byte silences a
  multiplier. With it, the sparse/dense power gap narrows to 11-13% while the area gap stays at 36%.
- The v1 zero-skip (operand forced to 0, no gating; `RUN_2026-12-13_21-07-16`) saved only 0.8-0.9%:
  forcing an operand to 0 still toggles the multiplier. Holding the operand is what matters.
- Logic area excludes fill/tap/decap cells; ICGs make the design smaller because they replace
  per-bit recirculating muxes.

```
model/gen_vectors.py   golden model, cycle-accurate dataflow model, hex vectors
rtl/                   2:4 sparse design (sparse_pe, sparse_array, sparse_sa_top)
rtl_dense/             dense baseline (dense_pe, dense_array, dense_sa_top)
rtl/cg_cells.v         clock-gating helpers: ICG (sky130 dlclkp with SKY130_ICG) and gated register
tb/                    self-checking testbenches (bit-exact, latency, MAC-activity check)
scripts/               gate-level power flow (power.sh, power_all.sh, power.tcl), PPA table (summarize.py)
openlane/config.json            sparse, zero-skip clock gating      (run tag sparse_zscg)
openlane/config_cg.json         sparse, clock gating only           (sparse_cg)
openlane/config_zs0.json        sparse, baseline                    (sparse_base)
openlane/config_dense.json      dense, zero-skip clock gating       (dense_zscg)
openlane/config_dense_base.json dense, baseline                     (dense_base)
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

## Post-processing stage (`rtl/postproc.v`)
Bias add, integer requantization (16-bit multiplier + shift, rounded), ReLU or INT8 saturate, or raw
bypass for the last layer. 4 pipeline stages, N lanes, config may change every beat.
`make sim-pp` generates vectors from the real quantized network (layer 1 and 2 accumulators) plus
600 random/boundary beats, and checks every output bit-exactly plus the 4-cycle latency.
`make synth-pp-generic` for gate counts; `openlane openlane/config_pp.json` for the ASIC flow.

Sky130, 25 ns, 4 lanes (`RUN_2026-12-13_18-25-22`, run directory no longer kept): 176,514 um2 std-cell area, 35,028 cells,
worst setup +8.52 ns, worst hold +0.125 ns, DRC and LVS pass, 5 residual antenna nets.

## Whole chip (`rtl/chip_top.v`)
SPI slave -> host bus -> `npu_top` (buffers, controller, array, postproc). `make sim-npu` (bus) and `make sim-chip` (SPI pins). Frame: 56 SCK clocks = cmd[8] addr[16] data[32]; SCK <= clk/12. ASIC: `scripts/ol_run.sh chip openlane/config_chip.json` (buffers default to 16 beats).

Sky130, 25 ns, zero-skip clock gating (run tag `chip`): 703,884 um2 std-cell area (675,605 um2 logic),
7,173 flops, 128 ICGs, worst setup +4.30 ns, worst hold +0.087 ns, DRC 0 (route, Magic, KLayout),
LVS 0, 15 residual antenna nets. The final netlist passes the SPI-pin testbench at gate level
(`make sim-chip-gl`: weights and X written over SPI, two runs, all outputs bit-exact).

## Known limits

- Row 0 / column 0 PEs take activations straight from the input port, so their multipliers are not
  shielded by a held register (every other PE is).
- Zero-skip covers zero activations; a zero weight still lets the multiplier toggle with its activation.
- Power is from a single typical corner with a 64-vector workload; compare variants, not absolute mW.
- Every run leaves 3-11 residual antenna nets and non-gating max slew/cap warnings.
- The whole chip has been through the full flow and a gate-level functional check, but power was
  only analysed for the array variants.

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
