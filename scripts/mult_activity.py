#!/usr/bin/env python3
"""Multiplier switching activity of the four laid-out array variants (RTL simulation).

Runs tb/tb_power.v on the RTL of sparse/dense x {baseline, zero-skip + clock gating} with the
real-workload vectors used for the power numbers (results/accuracy/real_vectors: first layer of the
trained digits MLP, 64 test images, VCD only while the 64 vectors stream). It then counts bit
transitions on every multiplier's activation operand (sparse: s0/s1, dense: g_mul[b].s) and product
(sparse: m0/m1, dense: g_mul[b].m), i.e. the multiplier's input and output nets in the RTL.
Weights are constant while the vectors stream, so the activation operand is the only changing input.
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
}
SRC = {
    "sparse": ["rtl/cg_cells.v", "rtl/sparse_pe.v", "rtl/sparse_array.v", "rtl/sparse_sa_top.v"],
    "dense": ["rtl/cg_cells.v", "rtl_dense/dense_pe.v", "rtl_dense/dense_array.v", "rtl_dense/dense_sa_top.v"],
}


def vcd_toggles(path):
    """Bit transitions per variable (after the initial dump), keyed by full hierarchical name."""
    ids, scope, prev, tog = {}, [], {}, {}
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
                    width, code, name = int(t[2]), t[3], t[4]
                    ids.setdefault(code, []).append(".".join(scope + [name]))
                elif t[0] == "$enddefinitions":
                    in_defs = False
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
            if code not in ids:
                continue
            old = prev.get(code)
            if old is not None and started:
                w = max(len(old), len(val))
                a, b = old.rjust(w, "0"), val.rjust(w, "0")
                tog[code] = tog.get(code, 0) + sum(1 for x, y in zip(a, b) if x != y)
            prev[code] = val
    out = {}
    for code, names in ids.items():
        for n in names:
            out[n] = tog.get(code, 0)
    return out


def main():
    res = {}
    for name, (kind, zs, cg) in VARIANTS.items():
        d = os.path.join(BUILD, name)
        os.makedirs(d, exist_ok=True)
        shutil.copy(os.path.join(VEC, "weights_dense.hex" if kind == "dense" else "weights.hex"),
                    os.path.join(d, "weights.hex"))
        for f in ("x.hex", "y.hex"):
            shutil.copy(os.path.join(VEC, f), d)
        defs = [f"-DSA_ZERO_SKIP={zs}", f"-DSA_CLOCK_GATE={cg}"] + (["-DDENSE"] if kind == "dense" else [])
        subprocess.check_call(["iverilog", "-g2012", "-s", "tb_power", "-o", os.path.join(d, "sim.vvp")] + defs +
                              [os.path.join(ROOT, f) for f in SRC[kind]] + [os.path.join(ROOT, "tb", "tb_power.v")])
        log = subprocess.run(["vvp", "-n", "sim.vvp", "+vcd=act.vcd"], cwd=d, capture_output=True, text=True).stdout
        assert "PASS" in log, f"{name}: outputs do not match\n{log}"
        tg = vcd_toggles(os.path.join(d, "act.vcd"))
        if kind == "sparse":
            ins = {k: v for k, v in tg.items() if re.search(r"\.s[01]$", k)}
            outs = {k: v for k, v in tg.items() if re.search(r"\.m[01]$", k)}
        else:
            ins = {k: v for k, v in tg.items() if re.search(r"g_mul\[\d\]\.s$", k)}
            outs = {k: v for k, v in tg.items() if re.search(r"g_mul\[\d\]\.m$", k)}
        pe00_in = sum(v for k, v in ins.items() if re.search(r"(g_row\[0\]\.g_col\[0\]|pe_0_0|r0.*c0)", k))
        res[name] = {
            "multipliers": len(ins),
            "multiplier_input_bit_transitions": sum(ins.values()),
            "multiplier_output_bit_transitions": sum(outs.values()),
            "pe00_input_bit_transitions": pe00_in,
        }
        print(name, res[name])
    out = os.path.join(ROOT, "results", "power", "mult_activity.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"note": __doc__.strip().splitlines()[0] + " (bit transitions over the 64-vector window, "
                       "real digits-MLP layer-1 workload)", "variants": res}, open(out, "w"), indent=2)
    print("->", out)


if __name__ == "__main__":
    main()
