#!/usr/bin/env python3
"""Copy the key implementation evidence of every final run into results/reports/ (small, text).

Per run (openlane/runs/<label>_e):
  metrics.json             OpenLane final metrics
  si_sta.json, si_hold_all.json   OCV / crosstalk-estimate re-checks (scripts/si_sta.sh, si_hold_all.sh)
  setup_worst_path.rpt     worst setup path, ss 100C 1.60V, max RC (post-route STA, 5% derate)
  hold_worst_path.rpt      worst hold path, ff -40C 1.95V, min RC
  sta_warnings.txt         every max-slew / max-cap / max-fanout warning, per corner
  drc_magic.rpt, drc_klayout.json, lvs_summary.txt
  flow_config.json         source config file, the flow settings that differ between the two
                           configurations (as resolved by OpenLane) and the derate actually applied
                           (from the STA log: "5%" = integer, evaluates to none; "5.0%" = 5% derate)
  irdrop_vectorless.rpt    OpenLane's vectorless static IR-drop report (VPWR and VGND)
Plus configurations.md: one table of both flow configurations and the command for every run.
Also power reports (build/power/*/power.rpt), gate-level SDF simulation results and the formal logs.
"""
import glob
import json
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "reports")
RUNS = ["sparse_base", "sparse_cg", "sparse_zscg", "dense_base", "dense_zscg", "dense_zswg", "chip"]
CONFIG = {"sparse_base": "config_zs0.json", "sparse_cg": "config_cg.json", "sparse_zscg": "config.json",
          "dense_base": "config_dense_base.json", "dense_zscg": "config_dense.json", "dense_zswg": "config_dense_wg.json", "chip": "config_chip.json"}
FLOW_KEYS = ["VERILOG_DEFINES", "TIME_DERATING_CONSTRAINT", "RUN_POST_GRT_DESIGN_REPAIR",
             "PL_RESIZER_SETUP_SLACK_MARGIN", "GRT_RESIZER_SETUP_SLACK_MARGIN",
             "PL_RESIZER_HOLD_SLACK_MARGIN", "GRT_RESIZER_HOLD_SLACK_MARGIN", "RSZ_CORNERS",
             "CLOCK_PERIOD", "FP_CORE_UTIL", "STD_CELL_LIBRARY", "PDK"]


def flow_config(lbl, run):
    res = json.load(open(os.path.join(run, "resolved.json")))
    applied = sorted({m.group(1) for f in glob.glob(os.path.join(run, "*", "*.log"))
                      for m in re.finditer(r"Setting timing derate to: (\S+)%", open(f, errors="ignore").read())})
    written = json.load(open(os.path.join(ROOT, "openlane", CONFIG[lbl]))).get("TIME_DERATING_CONSTRAINT")
    return {"config_file": "openlane/" + CONFIG[lbl], "run_tag": lbl + "_e",
            "configuration": "final" if res.get("RUN_POST_GRT_DESIGN_REPAIR") is False else "earlier",
            "derate_written_in_config": written if written is not None else "default (integer 5)",
            "derate_in_sta_log_percent": applied,
            "derate_effective_in_flow": "5%" if any("." in a for a in applied) else "none",
            "resolved": {k: res.get(k) for k in FLOW_KEYS}}


def first_path(rpt):
    """Text of the first timing path (Startpoint ... slack) in an OpenSTA report."""
    txt = open(rpt).read()
    m = re.search(r"Startpoint:.*?slack \((?:MET|VIOLATED)\)", txt, re.S)
    return m.group(0) + "\n" if m else ""


def warnings(sta_dir):
    out = []
    for corner in sorted(os.listdir(sta_dir)):
        f = os.path.join(sta_dir, corner, "checks.rpt")
        if not os.path.isfile(f):
            continue
        kind = None
        for line in open(f):
            low = line.lower()
            for k in ("max slew", "max capacitance", "max fanout"):
                if k in low:
                    kind = k
            if "VIOLATED" in line and kind:
                out.append(f"{corner}\t{kind}\t{' '.join(line.split())}")
    return out


def main():
    cfgs = []
    for lbl in RUNS:
        run = os.path.join(ROOT, "openlane", "runs", lbl + "_e")
        if not os.path.isdir(run):
            continue
        d = os.path.join(OUT, lbl)
        os.makedirs(d, exist_ok=True)
        shutil.copy(os.path.join(run, "final", "metrics.json"), d)
        for f in ("si_sta.json", "si_hold_all.json"):
            if os.path.exists(os.path.join(run, f)):
                shutil.copy(os.path.join(run, f), d)
        sta = sorted(glob.glob(os.path.join(run, "*-openroad-stapostpnr")))[-1]
        open(os.path.join(d, "setup_worst_path.rpt"), "w").write(
            first_path(os.path.join(sta, "max_ss_100C_1v60", "max.rpt")))
        open(os.path.join(d, "hold_worst_path.rpt"), "w").write(
            first_path(os.path.join(sta, "min_ff_n40C_1v95", "min.rpt")))
        open(os.path.join(d, "sta_warnings.txt"), "w").write("\n".join(warnings(sta)) + "\n")
        for pat, name in (("*-magic-drc/reports/drc_violations.magic.rpt", "drc_magic.rpt"),
                          ("*-klayout-drc/reports/drc_violations.klayout.json", "drc_klayout.json")):
            hits = sorted(glob.glob(os.path.join(run, pat)))
            if hits:
                shutil.copy(hits[-1], os.path.join(d, name))
        fc = flow_config(lbl, run)
        json.dump(fc, open(os.path.join(d, "flow_config.json"), "w"), indent=2)
        cfgs.append(fc)
        ir = sorted(glob.glob(os.path.join(run, "*-openroad-irdropreport", "irdrop.rpt")))
        if ir:
            shutil.copy(ir[-1], os.path.join(d, "irdrop_vectorless.rpt"))
        lvs = sorted(glob.glob(os.path.join(run, "*-netgen-lvs/reports/lvs.netgen.rpt")))
        if lvs:
            lines = open(lvs[-1]).read().splitlines()
            open(os.path.join(d, "lvs_summary.txt"), "w").write("\n".join(lines[-40:]) + "\n")
    L = ["# Flow configurations (generated by scripts/export_reports.py)", "",
         "Both use OpenLane 2.3.10, sky130A / sky130_fd_sc_hd, 25 ns clock, 35% core utilization, repair",
         "corners tt/ss/ff. Reported timing in the paper is a separate OpenSTA re-analysis of every routed",
         "netlist with a 5% OCV derate (scripts/si_sta.sh -> si_sta.json), whatever the flow applied.", "",
         "| Run | Config file | Configuration | Derate in flow | Post-GRT repair | Setup / hold margin (ns) |",
         "|---|---|---|---|---|---|"]
    for c in cfgs:
        r = c["resolved"]
        L.append(f"| {c['run_tag']} | {c['config_file']} | {c['configuration']} | {c['derate_effective_in_flow']} "
                 f"(written {c['derate_written_in_config']}) | {r['RUN_POST_GRT_DESIGN_REPAIR']} | "
                 f"{r['PL_RESIZER_SETUP_SLACK_MARGIN']}/{r['GRT_RESIZER_SETUP_SLACK_MARGIN']} / "
                 f"{r['PL_RESIZER_HOLD_SLACK_MARGIN']}/{r['GRT_RESIZER_HOLD_SLACK_MARGIN']} |")
    L += ["", "Reproduce one run (inside the OpenLane 2.3.10 nix-shell, from the repository root):", "",
          "    openlane --run-tag <label>_p openlane/<config file>",
          "    scripts/antenna_eco.sh <label>_p openlane/<config file> <label>_e", "",
          "then the re-checks as in README.md (Build order)."]
    open(os.path.join(OUT, "configurations.md"), "w").write("\n".join(L) + "\n")
    # power reports from the gate-level activity runs
    for rpt in glob.glob(os.path.join(ROOT, "build", "power", "*", "power.rpt")):
        name = os.path.basename(os.path.dirname(rpt))
        d = os.path.join(OUT, "power")
        os.makedirs(d, exist_ok=True)
        shutil.copy(rpt, os.path.join(d, name + ".rpt"))
    for rpt in glob.glob(os.path.join(ROOT, "build", "power_sdf", "*", "power.rpt")):
        name = os.path.basename(os.path.dirname(rpt))
        d = os.path.join(OUT, "power_sdf")
        os.makedirs(d, exist_ok=True)
        shutil.copy(rpt, os.path.join(d, name + ".rpt"))
    # formal logs and gate-level SDF simulation results
    d = os.path.join(OUT, "formal")
    os.makedirs(d, exist_ok=True)
    for f in ("eqy_sparse_zscg_e.log", "sec_sparse_zscg_e.log"):
        p = os.path.join(ROOT, "build", f)
        if os.path.exists(p):
            shutil.copy(p, d)
    d = os.path.join(OUT, "sdf_sim")
    os.makedirs(d, exist_ok=True)
    for p in glob.glob(os.path.join(ROOT, "build", "sdf_*_e.log")):
        tail = [l for l in open(p, errors="replace").read().splitlines() if l.strip()][-15:]
        open(os.path.join(d, os.path.basename(p)), "w").write("\n".join(tail) + "\n")
    # no local paths in published files
    home = os.path.expanduser("~")
    for dp, _, fs in os.walk(OUT):
        for f in fs:
            p = os.path.join(dp, f)
            t = open(p, errors="replace").read()
            t2 = t.replace(ROOT, ".").replace(home, "~")
            if t2 != t:
                open(p, "w").write(t2)
    n = sum(len(fs) for _, _, fs in os.walk(OUT))
    print(f"{n} files in {OUT}")


if __name__ == "__main__":
    main()
