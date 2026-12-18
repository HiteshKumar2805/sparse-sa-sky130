#!/usr/bin/env python3
"""Multiplier switching activity of the four laid-out array variants (RTL simulation).

Runs tb/tb_power.v on the RTL of sparse/dense x {baseline, zero-skip + clock gating} with the
real-workload vectors used for the power numbers (results/accuracy/real_vectors: first layer of the
trained digits MLP, 64 test images, VCD only while the 64 vectors stream). It then counts bit
transitions on every multiplier's activation operand (sparse: s0/s1, dense: g_mul[b].s) and product
(sparse: m0/m1, dense: g_mul[b].m), i.e. the multiplier's input and output nets in the RTL.
Weights are constant while the vectors stream, so the activation operand is the only changing input.
Zero-delay RTL: counts are functional transitions on the operand and product nets, not glitches or
transitions inside the multiplier gates (the gate-level power analysis covers those). Changes
involving x/z are excluded. Besides bit transitions, operand value changes into and out of zero are
counted: with zero-skip they should vanish except at PE(0,0), whose operand comes from the input port.
Output: results/power/mult_activity.json
"""
import json
import os
import re
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VEC = os.path.join(ROOT, "results", "accuracy", "real_vectors")
BUILD = os.path.join(ROOT, "build", "mult_activity")
VARIANTS = {
    "sparse_base": ("sparse", 0, 0), "sparse_zscg": ("sparse", 1, 1),
    "dense_base": ("dense", 0, 0), "dense_zscg": ("dense", 1, 1),
    "dense_zswg": ("dense", 1, 1, 1),   # + operand isolation of zero-weight multipliers
}
SRC = {
    "sparse": ["rtl/cg_cells.v", "rtl/sparse_pe.v", "rtl/sparse_array.v", "rtl/sparse_sa_top.v"],
    "dense": ["rtl/cg_cells.v", "rtl_dense/dense_pe.v", "rtl_dense/dense_array.v", "rtl_dense/dense_sa_top.v"],
}


def vcd_activity(path, want):
    """Per-variable activity after the initial dump, for variables whose full name matches `want`.

    Returns {name: {"bits": bit transitions, "words": value changes, "to_zero": changes to 0,
    "from_zero": changes from 0, "xz": changes involving x/z (not counted in bits/words)}} and the
    number of rising edges of the dut clock inside the dumped window.
    """
    ids, scope, prev, act = {}, [], {}, {}
    clk_code, clk_rises = None, 0
    in_defs, started = True, False
    with open(path) as f:
        for line in f:
            t = line.split()
            if not t:
                continue
            if in_defs:
                if t[0] == "$scope":
                    scope.append(t[2])
                elif t[0] == "$upscope":
                    scope.pop()
                elif t[0] == "$var":
                    code, name = t[3], ".".join(scope + [t[4]])
                    if clk_code is None and len(scope) == 2 and t[4] == "clk":
                        clk_code = code
                    if want(name):
                        ids.setdefault(code, []).append(name)
                elif t[0] == "$enddefinitions":
                    in_defs = False
                    ids_or_clk = set(ids) | {clk_code}
                continue
            if t[0].startswith("#"):
                if int(t[0][1:]) > 0:
                    started = True
                continue
            if t[0] in ("$dumpvars", "$end", "$dumpon", "$dumpoff", "$dumpall"):
                continue
            if t[0][0] in "bB":
                val, code = t[0][1:], t[1]
            elif t[0][0] in "01xzXZ":
                val, code = t[0][0], t[0][1:]
            else:
                continue
            if code not in ids_or_clk:
                continue
            old = prev.get(code)
            prev[code] = val
            if old is None or not started or old == val:
                continue
            if code == clk_code:
                clk_rises += (old == "0" and val == "1")
                continue
            a = act.setdefault(code, {"bits": 0, "words": 0, "to_zero": 0, "from_zero": 0, "xz": 0})
            if any(c in "xzXZ" for c in old + val):
                a["xz"] += 1
                continue
            w = max(len(old), len(val))
            o, n = old.rjust(w, "0"), val.rjust(w, "0")
            a["bits"] += sum(1 for x, y in zip(o, n) if x != y)
            a["words"] += 1
            a["to_zero"] += int(n, 2) == 0
            a["from_zero"] += int(o, 2) == 0
    zero = {"bits": 0, "words": 0, "to_zero": 0, "from_zero": 0, "xz": 0}
    return {n: act.get(c, zero) for c, names in ids.items() for n in names}, clk_rises


def total(d, key):
    return sum(v[key] for v in d.values())


def main():
    res = {}
    for name, (kind, zs, cg, *wg) in VARIANTS.items():
        d = os.path.join(BUILD, name)
        os.makedirs(d, exist_ok=True)
        shutil.copy(os.path.join(VEC, "weights_dense.hex" if kind == "dense" else "weights.hex"),
                    os.path.join(d, "weights.hex"))
        for f in ("x.hex", "y.hex"):
            shutil.copy(os.path.join(VEC, f), d)
        defs = [f"-DSA_ZERO_SKIP={zs}", f"-DSA_CLOCK_GATE={cg}", f"-DSA_WEIGHT_GATE={wg[0] if wg else 0}"] + (["-DDENSE"] if kind == "dense" else [])
        subprocess.check_call(["iverilog", "-g2012", "-s", "tb_power", "-o", os.path.join(d, "sim.vvp")] + defs +
                              [os.path.join(ROOT, f) for f in SRC[kind]] + [os.path.join(ROOT, "tb", "tb_power.v")])
        log = subprocess.run(["vvp", "-n", "sim.vvp", "+vcd=act.vcd"], cwd=d, capture_output=True, text=True).stdout
        assert "PASS" in log, f"{name}: outputs do not match\n{log}"
        if kind == "sparse":
            is_in, is_out = re.compile(r"\.s[01]$"), re.compile(r"\.m[01]$")
        else:
            is_in, is_out = re.compile(r"g_mul\[\d\]\.s$"), re.compile(r"g_mul\[\d\]\.m$")
        act, cycles = vcd_activity(os.path.join(d, "act.vcd"), lambda n: bool(is_in.search(n) or is_out.search(n)))
        ins = {k: v for k, v in act.items() if is_in.search(k)}
        outs = {k: v for k, v in act.items() if is_out.search(k)}
        pe00 = re.compile(r"g_row\[0\]\.g_col\[0\]\.")
        assert sum(1 for k in ins if pe00.search(k)) == len(ins) // 16, "PE(0,0) scope not found"
        ins00 = {k: v for k, v in ins.items() if pe00.search(k)}
        nm = len(ins)
        res[name] = {
            "multipliers": nm,
            "window_cycles": cycles,
            "multiplier_input_bit_transitions": total(ins, "bits"),
            "multiplier_output_bit_transitions": total(outs, "bits"),
            "input_bit_transitions_per_multiplier_cycle": round(total(ins, "bits") / (nm * cycles), 3),
            "input_value_changes": total(ins, "words"),
            "input_changes_to_zero": total(ins, "to_zero"),
            "input_changes_from_zero": total(ins, "from_zero"),
            "input_changes_xz_excluded": total(ins, "xz"),
            "pe00_input_bit_transitions": total(ins00, "bits"),
            "pe00_input_changes_to_zero": total(ins00, "to_zero"),
        }
        print(name, res[name])
    out = os.path.join(ROOT, "results", "power", "mult_activity.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"note": __doc__.strip().splitlines()[0] + " (RTL, zero-delay, transitions inside the "
                       "VCD window: the 64-vector stream of the real digits-MLP layer-1 workload)", "variants": res}, open(out, "w"), indent=2)
    print("->", out)


if __name__ == "__main__":
    main()
