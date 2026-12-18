#!/usr/bin/env python3
"""Collect the gate-level verification results of the final runs into
results/signoff/verification.json (read by scripts/paper_assets.py).
usage: scripts/collect_verification.py [run suffix, default _e]
Sources: build/sdf_<run>.log (scripts/sdf_sim.py), build/eqy_<run>.log (scripts/eqy.sh),
openlane/runs/<run>/sec/summary.json (scripts/sec_check.py)."""
import ast, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = sys.argv[1] if len(sys.argv) > 1 else "_e"
B = os.path.join(ROOT, "build")
res = {"suffix": S, "sdf": {}, "eqy": {}, "sec": {}}
for lbl in ("sparse_zscg", "dense_zscg", "dense_zswg", "chip"):
    f = os.path.join(B, f"sdf_{lbl}{S}.log")
    if os.path.exists(f):
        t = open(f).read()
        m = re.search(r"SDF SIM (PASS|FAIL): \S+ @ (\S+)", t)
        if m:
            res["sdf"][lbl] = {"result": m.group(1), "corner": m.group(2)}
    f = os.path.join(B, f"eqy_{lbl}{S}.log")
    if os.path.exists(f):
        m = re.search(r"^(\{.*\})", open(f).read(), re.M)
        if m:
            c = ast.literal_eval(m.group(1))
            tot = sum(c.values())
            ok = sum(v for k, v in c.items() if k.startswith("PASS"))
            res["eqy"][lbl] = {"partitions": tot, "proved": ok, "counts": c}
    f = os.path.join(ROOT, "openlane", "runs", lbl + S, "sec", "summary.json")
    if os.path.exists(f):
        d = json.load(open(f))
        d.pop("run", None)
        res["sec"][lbl] = d
out = os.path.join(ROOT, "results", "signoff")
os.makedirs(out, exist_ok=True)
json.dump(res, open(os.path.join(out, "verification.json"), "w"), indent=2)
print(json.dumps(res, indent=2))
