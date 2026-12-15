#!/usr/bin/env python3
"""Formal equivalence: RTL (with the config's VERILOG_DEFINES) vs the final post-route netlist.

usage: scripts/eqy_check.py <openlane config.json> <run dir> [--jobs N] [--timeout S]

Checks the netlist that went to GDS (after placement, CTS, resizing, hold fixing and diode
insertion) against the RTL, unlike OpenLane's Yosys.EQY step (RTL vs post-synthesis netlist,
read without VERILOG_DEFINES).

1. eqy reads both designs (same formal sky130 cell models on both sides, so the hand-placed
   clock gates are identical cells), lowers word-level arithmetic to gates (yosys techmap),
   matches state by name (registers keep their RTL names through the flow) and cuts the
   design into partitions between matched signals (`eqy --setup`).
2. Each partition is proved here:
   - combinational partitions: ABC `cec` (SAT sweeping). eqy's own SAT strategy does not
     finish on the multiplier/accumulator cones; cec proves them in seconds.
   - partitions that contain state: SBY with ABC PDR (unbounded proof), with a timeout.
Exit status 0 only if every partition is proved equivalent.
Needs eqy, sby, yosys and yosys-abc on PATH (scripts/eqy.sh sets that up from the nix store).
"""
import argparse, glob, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pdk_models():
    root = os.environ.get("PDK_ROOT") or os.path.expanduser("~/.volare")
    hits = glob.glob(os.path.join(root, "**/sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v"),
                     recursive=True)
    if not hits:
        sys.exit("sky130_fd_sc_hd.v not found under " + root)
    d = os.path.dirname(hits[0])
    return [os.path.join(d, "primitives.v"), hits[0]]


def prove(out, name, timeout):
    """Return (status, method, seconds) for one partition."""
    import time
    t0 = time.time()
    wd = os.path.join(out, "proofs", name)
    os.makedirs(wd, exist_ok=True)
    il = os.path.join(out, "partitions", name + ".il")
    seq = {}
    for side in ("gold", "gate"):
        ys = (f"read_ilang {il}; hierarchy -top {side}.{name}; flatten; async2sync; dffunmap; "
              f"techmap; opt -fast; setundef -zero; rename -top top; "
              f"tee -q -o {wd}/{side}.stat stat; write_blif -gates {wd}/{side}.blif")
        r = subprocess.run(["yosys", "-q", "-p", ys], capture_output=True, text=True)
        if r.returncode:
            return "ERROR", "yosys", time.time() - t0
        st = open(f"{wd}/{side}.stat").read()
        seq[side] = bool(re.search(r"\$_(DFF|SDFF|DFFE|SDFFE|DLATCH|ALDFF|FF)\w*_", st)) or \
            bool(re.search(r"\$(ff|dff|dlatch)\b", st))
    if not (seq["gold"] or seq["gate"]):
        try:
            r = subprocess.run(["yosys-abc", "-c", f"cec {wd}/gold.blif {wd}/gate.blif"],
                               capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return "TIMEOUT", "cec", time.time() - t0
        open(f"{wd}/cec.log", "w").write(r.stdout + r.stderr)
        if "Networks are equivalent" in r.stdout:
            return "PASS", "cec", time.time() - t0
        if "NOT EQUIVALENT" in r.stdout.upper() or "Value in Network1" in r.stdout:
            return "FAIL", "cec", time.time() - t0
        return "UNKNOWN", "cec", time.time() - t0
    # sequential partition: unbounded proof on eqy's miter with ABC PDR
    sby = os.path.join(wd, "p.sby")
    open(sby, "w").write(f"""[options]
mode prove
timeout {timeout}
expect pass,fail,unknown,timeout

[engines]
abc pdr

[script]
verilog_defaults -add -D CHECK_OUTPUTS
read_verilog -sv {out}/partitions/{name}.sv
read_ilang {il}
hierarchy -top miter; proc
async2sync
formalff -clk2ff -ff2anyinit gate.{name}
setundef -anyseq gate.{name}
flatten -wb; dffunmap; opt_expr -keepdc -undriven; opt_clean
techmap; opt -fast
""")
    subprocess.run(["sby", "-f", sby], cwd=wd, capture_output=True)
    st = os.path.join(wd, "p", "status")
    s = open(st).read().split()[0] if os.path.exists(st) else "ERROR"
    return s, "pdr", time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("run")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    cfg = json.load(open(a.config))
    cfg_dir = os.path.dirname(os.path.abspath(a.config))
    files = [os.path.normpath(os.path.join(cfg_dir, f.replace("dir::", ""))) for f in cfg["VERILOG_FILES"]]
    defines = " ".join("-D" + d for d in cfg.get("VERILOG_DEFINES", []))
    top = cfg["DESIGN_NAME"]
    run = os.path.abspath(a.run)
    nl = glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))
    if not nl:
        sys.exit("no final netlist in " + run)

    work = os.path.join(run, "eqy_final")
    os.makedirs(work, exist_ok=True)
    pdk = os.path.join(work, "formal_pdk.v")
    subprocess.check_call(["eqy.formal_pdk_proc", "--output", pdk] + pdk_models())

    eqy = os.path.join(work, top + ".eqy")
    open(eqy, "w").write(f"""
[options]
splitnets on

[gold]
read_verilog -formal -sv {pdk}
read_verilog -formal -sv {defines} {' '.join(files)}

[gate]
read_verilog -formal -sv {pdk}
read_verilog -formal -sv {nl[0]}

[script]
hierarchy -top {top}
proc
prep -top {top} -flatten
async2sync
# register-merge analysis, as in commercial LEC: synthesis narrows row 0's partial sums
# (psum_in = 0) and merges the now-identical sign-extension flops; the same equivalence-
# preserving passes on both sides make the merged registers line up by name. Repeated once
# per array row: merging row r's sign flops lets wreduce narrow row r+1's adder, and so on
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
wreduce
opt_expr
opt_dff
opt_merge -share_all
opt_clean
alumacc
techmap
opt -fast

[match *]
# combinational zero flags of row 0 (sz = byte == 0): a cut there would lose their relation
# to the data; the registered flags are still matched through the u_z.q names
gold-nomatch *.sz*
gate-nomatch *.sz*
gate-nomatch clknet_*
gate-nomatch net*
gate-nomatch _*_

[strategy dummy]
use dummy
""")
    out = os.path.join(work, "out")
    r = subprocess.run(["eqy", "-f", eqy, "-d", out, "--force", "--setup"],
                       stdout=open(os.path.join(work, "setup.log"), "w"), stderr=subprocess.STDOUT)
    if r.returncode:
        sys.exit(f"eqy setup failed, see {work}/setup.log")
    parts = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(out, "partitions", "*.il")))
    print(f"{top}: {len(parts)} partitions; proving with {a.jobs} jobs", flush=True)

    res = {}
    with ThreadPoolExecutor(a.jobs) as ex:
        for i, (p, r) in enumerate(zip(parts, ex.map(lambda p: prove(out, p, a.timeout), parts))):
            res[p] = r
            if r[0] != "PASS":
                print(f"  {r[0]:8s} {r[1]:4s} {p}", flush=True)
            if (i + 1) % 500 == 0:
                print(f"  ... {i + 1}/{len(parts)}", flush=True)

    counts = {}
    for s, m, _ in res.values():
        counts[(s, m)] = counts.get((s, m), 0) + 1
    slow = max(res.items(), key=lambda kv: kv[1][2])
    summary = {"top": top, "netlist": os.path.relpath(nl[0], ROOT), "partitions": len(parts),
               "results": {f"{s}/{m}": n for (s, m), n in sorted(counts.items())},
               "slowest": {"partition": slow[0], "seconds": round(slow[1][2], 1)}}
    json.dump(summary, open(os.path.join(work, "summary.json"), "w"), indent=2)
    ok = all(s == "PASS" for s, _, _ in res.values()) and parts
    print(json.dumps(summary["results"]), f"slowest {summary['slowest']['seconds']} s")
    print(f"EQUIVALENCE {'PASS' if ok else 'FAIL'}: {top} RTL vs {summary['netlist']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
