#!/usr/bin/env python3
"""Collect the MNIST array-only power runs into results/mnist/hw_compare/power.json.
Expects build/power/<variant>_mnist/{power.rpt,gl.log} from
  scripts/power.sh <run> <variant>_mnist results/mnist/hw_compare/<sparse|dense> <sparse|dense>
and results/mnist/hw_compare/compare.json, results/inference_mnist/summary.json."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HC = os.path.join(ROOT, "results", "mnist", "hw_compare")
cyc = json.load(open(os.path.join(ROOT, "results", "inference_mnist", "summary.json")))["compute_cycles_per_image"]
cmp_ = json.load(open(os.path.join(HC, "compare.json")))
V = {}
for v in ("sparse_base", "sparse_zscg", "dense_base", "dense_zscg", "dense_zswg"):
    d = os.path.join(ROOT, "build", "power", f"{v}_mnist")
    p = next(float(l.split()[4]) for l in open(os.path.join(d, "power.rpt"))
             if l.split()[:1] == ["Total"] and len(l.split()) >= 5)
    ok = "RESULT: PASS" in open(os.path.join(d, "gl.log")).read()
    V[v] = {"power_w": p, "energy_per_image_j": p * cyc * 25e-9, "gate_level_check": "PASS" if ok else "FAIL"}
res = {"cycles_per_image": cyc, "clock_ns": 25, "dense_model": cmp_.get("dense_model"),
       "note": "array-only gate-level power (typical corner, SPEF, zero-delay) on one representative "
               "MNIST layer-1 tile; energy per image = power x cycles per image x 25 ns",
       "variants": V,
       "sparse_vs_dense_energy": {
           "baseline": V["sparse_base"]["energy_per_image_j"] / V["dense_base"]["energy_per_image_j"] - 1,
           "zscg": V["sparse_zscg"]["energy_per_image_j"] / V["dense_zscg"]["energy_per_image_j"] - 1,
           "zswg": V["sparse_zscg"]["energy_per_image_j"] / V["dense_zswg"]["energy_per_image_j"] - 1},
       "accuracy": {k: cmp_[k] for k in ("dense_int8_acc_10k", "sparse_int8_acc_10k",
                                         "dense_int8_acc_1k", "sparse_int8_acc_1k")}}
json.dump(res, open(os.path.join(HC, "power.json"), "w"), indent=2)
print(json.dumps(res["sparse_vs_dense_energy"]), {k: v["power_w"] for k, v in V.items()})
