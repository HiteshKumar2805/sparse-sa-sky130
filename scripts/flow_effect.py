#!/usr/bin/env python3
"""Flow-configuration effect on the dense ZS+CG array.

The dense ZS+CG RTL was laid out with both flow configurations: the final one (dense_zscg_e) and the
earlier one used for the baseline pair (dense_zscg_e_noderate). Power of the earlier-config layout:
  scripts/power.sh openlane/runs/dense_zscg_e_noderate dense_zscg_earlycfg_real results/accuracy/real_vectors dense
This separates the architectural zero-skip clock-gating saving (same configuration as dense_base_e)
from the flow change. Output: results/power/flow_effect.json
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import summarize as S

ROOT = S.ROOT
areas = S.lib_areas(S.find_lib())
runs = {"dense_base (earlier config)": ("dense_base_e", "dense_base"),
        "dense_zscg (earlier config)": ("dense_zscg_e_noderate", "dense_zscg_earlycfg"),
        "dense_zscg (final config)": ("dense_zscg_e", "dense_zscg")}
out = {}
for name, (run, lbl) in runs.items():
    st = S.netlist_stats(os.path.join(ROOT, "openlane", "runs", run), areas)
    p = S.power(lbl, "real")
    out[name] = {"run": run, "logic_area_um2": round(st["logic_area"]), "n_icg": st["n_icg"],
                 "power_real_mW": round(1e3 * p["total"]["total"], 3),
                 "clock_mW": round(1e3 * p["clock"]["total"], 3),
                 "sequential_mW": round(1e3 * p["sequential"]["total"], 3),
                 "combinational_mW": round(1e3 * p["combinational"]["total"], 3)}
b, e, f = (out[k]["power_real_mW"] for k in runs)
out["zscg_saving_same_config_pct"] = round(100 * (1 - e / b), 1)
out["zscg_saving_cross_config_pct"] = round(100 * (1 - f / b), 1)
out["flow_change_on_zscg_power_pct"] = round(100 * (f / e - 1), 1)
ab, ae, af = (out[k]["logic_area_um2"] for k in runs)
out["flow_change_on_zscg_area_pct"] = round(100 * (af / ae - 1), 1)
json.dump(out, open(os.path.join(ROOT, "results", "power", "flow_effect.json"), "w"), indent=2)
print(json.dumps(out, indent=2))
