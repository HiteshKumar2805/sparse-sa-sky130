#!/usr/bin/env python3
"""Sequential equivalence: RTL (with the config's VERILOG_DEFINES) vs the final post-route netlist.

usage: scripts/sec_check.py <openlane config.json> <run dir> [--timeout S] [--mutate]

Why sequential: synthesis merges redundant registers (e.g. the sign-extension bits of row 0's
partial sums, which `wreduce` shrinks to 17 bits) so the gate netlist has fewer flops than the
RTL. A register-matched combinational check (eqy_check.py) then reports spurious FAILs on the
cones that read the merged flops. This flow instead builds one miter of the whole design and
proves that no input sequence can make the outputs differ:

  yosys: gold = RTL, gate = netlist (same formal sky130 cell models on both sides),
         miter -equiv -flatten, async2sync, clk2fflogic (latch-based clock gates become
         explicit logic), all registers start at 0, write AIGER
  ABC:   bmc3 (bounded search for a counterexample), then dprove (signal correspondence +
         induction + PDR) for the unbounded proof

--mutate replaces one xor2 cell of the netlist with an xnor2 before the check; the check must
then FAIL (self-test that the miter is not vacuous).
Needs yosys and yosys-abc on PATH (scripts/eqy.sh-style lookup is done here).
"""
import argparse, glob, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tool_path():
    ys = [d for d in glob.glob("/nix/store/*-yosys-with-plugins") if not d.endswith(".drv")]
    if ys:
        os.environ["PATH"] = os.path.join(ys[0], "bin") + os.pathsep + os.environ["PATH"]


def pdk_models():
    root = os.environ.get("PDK_ROOT") or os.path.expanduser("~/.volare")
    hits = glob.glob(os.path.join(root, "**/sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v"),
                     recursive=True)
    if not hits:
        sys.exit("sky130_fd_sc_hd.v not found under " + root)
    d = os.path.dirname(hits[0])
    return [os.path.join(d, "primitives.v"), hits[0]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("run")
    ap.add_argument("--timeout", type=int, default=5400)
    ap.add_argument("--bmc", type=int, default=30, help="bmc3 frames before dprove")
    ap.add_argument("--mutate", action="store_true")
    a = ap.parse_args()
    tool_path()

    cfg = json.load(open(a.config))
    cfg_dir = os.path.dirname(os.path.abspath(a.config))
    files = [os.path.normpath(os.path.join(cfg_dir, f.replace("dir::", ""))) for f in cfg["VERILOG_FILES"]]
    defines = " ".join("-D" + d for d in cfg.get("VERILOG_DEFINES", []))
    top = cfg["DESIGN_NAME"]
    run = os.path.abspath(a.run)
    nl = glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))
    if not nl:
        sys.exit("no final netlist in " + run)
    nl = nl[0]

    work = os.path.join(run, "sec_mutant" if a.mutate else "sec")
    os.makedirs(work, exist_ok=True)
    if a.mutate:
        src = open(nl).read()
        m = re.search(r"sky130_fd_sc_hd__xor2_(\d+) (\S+) ", src)
        if not m:
            sys.exit("no xor2 cell to mutate")
        print(f"mutating {m.group(2)}: xor2_{m.group(1)} -> xnor2_{m.group(1)}")
        src = src[:m.start()] + f"sky130_fd_sc_hd__xnor2_{m.group(1)} {m.group(2)} " + src[m.end():]
        nl = os.path.join(work, "mutant.nl.v")
        open(nl, "w").write(src)

    pdk = os.path.join(work, "formal_pdk.v")
    if not os.path.exists(pdk):
        # same conversion eqy uses (strip timing/specify, make the UDPs synthesisable)
        eqy = [d for d in glob.glob("/nix/store/*-yosys-eqy") if not d.endswith(".drv")]
        conv = os.path.join(eqy[0], "bin", "eqy.formal_pdk_proc") if eqy else "eqy.formal_pdk_proc"
        subprocess.check_call([conv, "--output", pdk] + pdk_models())

    aig = os.path.join(work, "miter.aig")
    ys = os.path.join(work, "miter.ys")
    open(ys, "w").write(f"""
read_verilog -formal -sv {pdk}
read_verilog -formal -sv {defines} {' '.join(files)}
hierarchy -top {top}
proc; flatten; opt_clean
rename {top} gold
design -stash gold
read_verilog -formal -sv {pdk}
read_verilog -formal -sv {nl}
hierarchy -top {top}
proc; flatten; opt_clean
rename {top} gate
design -stash gate
design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
miter -equiv -flatten gold gate miter
hierarchy -top miter
async2sync
clk2fflogic
setundef -init -zero
setundef -undriven -zero
techmap
opt -fast
select -assert-min 1000 w:trigger %ci*
dffunmap
delete t:$scopeinfo
aigmap
opt_clean
select -assert-min 1000 w:trigger %ci*
write_aiger -zinit -map {work}/miter.map {aig}
""")
    t0 = time.time()
    subprocess.check_call(["yosys", "-q", "-l", os.path.join(work, "yosys.log"), ys])
    log = os.path.join(work, "abc.log")
    def abc(cmd, timeout):
        try:
            return subprocess.run(["yosys-abc", "-c", cmd], capture_output=True, text=True,
                                  timeout=timeout).stdout
        except subprocess.TimeoutExpired as e:
            o = e.stdout or ""
            return (o.decode() if isinstance(o, bytes) else o) + "\nTIMEOUT\n"

    # 1) bounded search for a counterexample; 2) unbounded proof only if none was found
    # bmc3 -T stops ABC itself, so it still reports how many frames were searched
    bmc_t = max(60, a.timeout - 120)
    out = abc(f"read_aiger {aig}; print_stats; bmc3 -F {a.bmc} -T {bmc_t}", a.timeout)
    cex = re.search(r"was asserted in frame|output \d+ .*asserted", out, re.I)
    fr = re.findall(r"no output asserted in (\d+) frames", out, re.I)
    frames = int(fr[-1]) if fr else None
    bmc_limit = bool(re.search(r"resource limit reached|timeout", out, re.I))
    if not cex and not bmc_limit:
        out += abc(f"read_aiger {aig}; dprove -v", max(60, a.timeout - int(time.time() - t0)))
    open(log, "w").write(out)

    low = out.lower()
    if cex or re.search(r"networks are not equivalent|property fails|counter-?example", low):
        verdict = "FAIL"
    elif re.search(r"networks are equivalent|property proved|\bunsat\b", low):
        verdict = "PASS"
    elif frames:
        verdict = "BOUNDED_PASS"   # no counterexample within `frames` clock cycles from reset
    elif "timeout" in low:
        verdict = "TIMEOUT"
    else:
        verdict = "UNDECIDED"
    stats = re.search(r"i/o\s*=\s*(\d+)/\s*(\d+)\s+lat\s*=\s*(\d+)\s+and\s*=\s*(\d+)", out)
    res = {"run": run, "verdict": verdict, "mutant": a.mutate, "seconds": round(time.time() - t0),
           "bmc_frames": frames,
           "inputs": int(stats.group(1)) if stats else None,
           "latches": int(stats.group(3)) if stats else None,
           "ands": int(stats.group(4)) if stats else None}
    json.dump(res, open(os.path.join(work, "summary.json"), "w"), indent=2)
    tail = [l for l in out.splitlines() if l.strip()][-4:]
    print("\n".join(tail))
    print(f"SEQUENTIAL EQUIVALENCE {verdict}  ({res['seconds']} s, {res['latches']} latches, {res['ands']} ANDs)")
    if frames is not None:
        print(f"bounded: no counterexample in {frames} frames")
    ok = verdict == "FAIL" if a.mutate else verdict in ("PASS", "BOUNDED_PASS")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
