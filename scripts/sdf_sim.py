#!/usr/bin/env python3
"""SDF-annotated (timing) gate-level simulation of a final OpenLane netlist with Icarus.

usage: scripts/sdf_sim.py <run dir> <sparse|dense|chip> [--corner max_ss_100C_1v60] [--vec DIR]

Cell delays (IOPATH) of the chosen corner are back-annotated onto the sky130 cell models
(compiled with specify blocks, not -DFUNCTIONAL) and the self-checking testbench runs at the
real 25 ns clock: tb_power for the arrays, tb_chip_top (SPI pins) for the chip.

Icarus limitations handled here:
- INTERCONNECT (wire) delays crash Icarus' SDF annotator, so they are dropped; the largest
  wire delay in these designs is ~0.4 ns against >4 ns setup slack, and the full RC timing
  is signed off by OpenSTA. This run checks the gates' dynamic behaviour with real cell delays.
- Icarus' SDF reader ignores escaped '.' and '[]' in instance names (clock gates and the clock
  buffers named after them), so escaped identifiers are renamed consistently in a copy of the
  netlist and in the SDF.
- TIMINGCHECKs are not supported by Icarus (setup/hold are covered by STA).
"""
import argparse, glob, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def clean(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("kind", choices=["sparse", "dense", "chip"])
    ap.add_argument("--corner", default="max_ss_100C_1v60")
    ap.add_argument("--vec", default=os.path.join(ROOT, "results", "accuracy", "real_vectors"))
    ap.add_argument("--vcd", action="store_true",
                    help="dump power.vcd (with real cell delays, so glitches are included)")
    ap.add_argument("--tag", default="", help="suffix for the output directory")
    a = ap.parse_args()

    run = os.path.abspath(a.run)
    nl = glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))[0]
    sdf = glob.glob(os.path.join(run, "final", "sdf", a.corner, "*.sdf"))[0]
    out = os.path.join(ROOT, "build", "sdf", f"{os.path.basename(run)}_{a.corner}{a.tag}")
    os.makedirs(out, exist_ok=True)

    # netlist: rename escaped identifiers  (\a.b[3]  ->  a_b_3_)
    txt = open(nl).read()
    txt = re.sub(r"\\(\S+)(?=\s)", lambda m: clean(m.group(1)), txt)
    nl2 = os.path.join(out, "netlist.v")
    open(nl2, "w").write(txt)

    # SDF: drop INTERCONNECT (and the then-empty top-level CELL), rename instances the same way,
    # fill the header's empty typical values (VOLTAGE 1.6::1.6) that Icarus rejects
    n_inst = n_ic = 0
    lines = []
    with open(sdf) as fi:
        for line in fi:
            if "(INTERCONNECT " in line:
                n_ic += 1
                continue
            line = re.sub(r"(-?[\d.]+)::(-?[\d.]+)", r"\1:\1:\2", line)
            m = re.match(r"(\s*\(INSTANCE )(.+)\)\s*$", line)
            if m:
                name = re.sub(r"\\(.)", r"\1", m.group(2))
                line = f"{m.group(1)}{clean(name)})\n"
                n_inst += 1
            lines.append(line)
    txt = "".join(lines)
    txt = re.sub(r"\s*\(CELL\s*\(CELLTYPE \"[^\"]*\"\)\s*\(INSTANCE\)\s*\(DELAY\s*\(ABSOLUTE\s*\)\s*\)\s*\)",
                 "", txt, count=1)
    open(os.path.join(out, "cells.sdf"), "w").write(txt)
    print(f"SDF {os.path.relpath(sdf, ROOT)}: {n_inst} instances, {n_ic} interconnect entries dropped")

    pdkv = glob.glob(os.path.join(os.environ.get("PDK_ROOT") or os.path.expanduser("~/.volare"),
                                  "**/sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v"),
                     recursive=True)[0]
    prim = os.path.join(os.path.dirname(pdkv), "primitives.v")
    cells_sdf = os.path.join(out, "cells.sdf")

    if a.kind == "chip":
        tb, top, extra = os.path.join(ROOT, "tb", "tb_chip_top.v"), "tb_chip_top", \
            ["-DGL", "-Ptb_chip_top.M=16", "-Ptb_chip_top.HALF=12.5"]
        run_args = []
    else:
        tb, top = os.path.join(ROOT, "tb", "tb_power.v"), "tb_power"
        extra = ["-DDENSE"] if a.kind == "dense" else []
        run_args = ["+vcd=power.vcd"] if a.vcd else ["+novcd"]
    for f in ("x.hex", "y.hex"):
        subprocess.check_call(["cp", os.path.join(a.vec, f), out])
    wsrc = "weights_dense.hex" if a.kind == "dense" else "weights.hex"
    subprocess.check_call(["cp", os.path.join(a.vec, wsrc), os.path.join(out, "weights.hex")])

    vvp = os.path.join(out, "sim.vvp")
    subprocess.check_call(["iverilog", "-g2012", "-gspecify", f'-DSDF_FILE="{cells_sdf}"', "-s", top,
                           "-o", vvp] + extra + [prim, pdkv, nl2, tb],
                          stderr=subprocess.DEVNULL)
    log = os.path.join(out, "sim.log")
    with open(log, "w") as lf:
        subprocess.run(["vvp", "-n", vvp] + run_args, cwd=out, stdout=lf, stderr=subprocess.STDOUT)
    lines = open(log).read().splitlines()
    errs = [l for l in lines if l.startswith("SDF ERROR")]
    res = [l for l in lines if "RESULT" in l or l.startswith("outputs") or l.startswith("run cycles")
           or l.startswith("SDF check")]
    print("\n".join(res))
    print(f"SDF annotation errors: {len(errs)}" + (f" (first: {errs[0]})" if errs else ""))
    m = [re.search(r"([\d.]+) ns after", l) for l in res if l.startswith("SDF check")]
    delayed = bool(m and m[0] and float(m[0].group(1)) > 0.05)
    ok = any("RESULT: PASS" in l for l in res) and not errs and delayed
    print(f"SDF SIM {'PASS' if ok else 'FAIL'}: {os.path.basename(run)} @ {a.corner}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
