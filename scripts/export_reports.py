#!/usr/bin/env python3
"""Copy the key implementation evidence of every final run into results/reports/ (small, text).

Per run (openlane/runs/<label>_e):
  metrics.json             OpenLane final metrics
  si_sta.json, si_hold_all.json   OCV / crosstalk-estimate re-checks (scripts/si_sta.sh, si_hold_all.sh)
  setup_worst_path.rpt     worst setup path, ss 100C 1.60V, max RC (post-route STA, 5% derate)
  hold_worst_path.rpt      worst hold path, ff -40C 1.95V, min RC
  sta_warnings.txt         every max-slew / max-cap / max-fanout warning, per corner
  drc_magic.rpt, drc_klayout.json, lvs_summary.txt
Also power reports (build/power/*/power.rpt), gate-level SDF simulation results and the formal logs.
"""
import glob
import json
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "reports")
RUNS = ["sparse_base", "sparse_cg", "sparse_zscg", "dense_base", "dense_zscg", "chip"]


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
        lvs = sorted(glob.glob(os.path.join(run, "*-netgen-lvs/reports/lvs.netgen.rpt")))
        if lvs:
            lines = open(lvs[-1]).read().splitlines()
            open(os.path.join(d, "lvs_summary.txt"), "w").write("\n".join(lines[-40:]) + "\n")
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
