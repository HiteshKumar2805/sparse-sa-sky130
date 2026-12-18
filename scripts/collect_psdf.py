#!/usr/bin/env python3
"""Collect glitch-aware power (scripts/power_sdf.sh) and the matching zero-delay power
(scripts/power.sh) into results/power_sdf/summary.json."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def rpt(p):
    if not os.path.exists(p):
        return None
    out = {}
    for l in open(p):
        f = l.split()
        if f and f[0] in ("Sequential", "Combinational", "Clock", "Total") and len(f) >= 5:
            out[f[0].lower()] = float(f[4])
    return out or None

res = {}
for v in ("sparse_base", "sparse_cg", "dense_base", "sparse_zscg", "dense_zscg", "dense_zswg"):
    for w in ("real", "rand"):
        s = rpt(os.path.join(ROOT, "build", "power_sdf", f"{v}_{w}", "power.rpt"))
        z = rpt(os.path.join(ROOT, "build", "power", f"{v}_{w}", "power.rpt"))
        if s and z:
            res[f"{v}_{w}"] = {"sdf_w": s, "zero_delay_w": z}
os.makedirs(os.path.join(ROOT, "results", "power_sdf"), exist_ok=True)
json.dump({"note": "OpenSTA power (typical corner, SPEF) from zero-delay activity vs activity of an "
                   "SDF-annotated simulation (typical-corner cell delays, inertial, no interconnect delays)",
           "runs": res}, open(os.path.join(ROOT, "results", "power_sdf", "summary.json"), "w"), indent=2)
for k, v in res.items():
    print(f"{k}: zero-delay {1e3 * v['zero_delay_w']['total']:.2f} mW, with glitches {1e3 * v['sdf_w']['total']:.2f} mW")
