#!/usr/bin/env python3
"""PPA summary of every OpenLane variant: area, timing, signoff and power.

Reads openlane/runs/<run>/final/metrics.json, the final netlist (logic cell area
from the liberty file, excluding fill/tap/decap) and build/power/<label>_<workload>/power.rpt.
Writes results/ppa/summary.md and results/ppa/summary.json.
"""
import glob, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(ROOT, "openlane", "runs")
# run tag = label + suffix; SA_RUN_SUFFIX selects a set of runs ("_e" = final signoff runs after the post-route antenna ECO,
# "" = the first implementation runs)
SUFFIX = os.environ.get("SA_RUN_SUFFIX", "_e")
VARIANTS = [  # label, run dir, description
    ("sparse_base",  "sparse_base" + SUFFIX,  "2:4 sparse, no zero-skip, no clock gating"),
    ("sparse_cg",    "sparse_cg" + SUFFIX,    "2:4 sparse, clock gating only"),
    ("sparse_zscg",  "sparse_zscg" + SUFFIX,  "2:4 sparse, zero-skip clock gating (full)"),
    ("dense_base",   "dense_base" + SUFFIX,   "dense, no zero-skip, no clock gating"),
    ("dense_zscg",   "dense_zscg" + SUFFIX,   "dense, zero-skip clock gating (full)"),
    ("dense_zswg",   "dense_zswg" + SUFFIX,   "dense, zero-skip clock gating + zero-weight operand isolation"),
    ("chip",         "chip" + SUFFIX,         "whole chip: SPI + buffers + array (zero-skip clock gating) + postproc"),
]
WORKLOADS = [("rand", "random 2:4"), ("real", "real MLP layer 1")]
NON_LOGIC = re.compile(r"sky130_fd_sc_hd__(fill|tapvpwrvgnd|decap|fakediode)")


def find_lib():
    pats = [os.path.expanduser("~/.volare/**/sky130_fd_sc_hd__tt_025C_1v80.lib")]
    if os.environ.get("PDK_ROOT"):
        pats.insert(0, os.path.join(os.environ["PDK_ROOT"], "**/sky130_fd_sc_hd__tt_025C_1v80.lib"))
    for p in pats:
        hits = glob.glob(p, recursive=True)
        if hits:
            return hits[0]
    return None


def lib_areas(path):
    areas, cell = {}, None
    with open(path) as f:
        for line in f:
            m = re.match(r'\s*cell\s*\(\s*"?([\w$]+)"?\s*\)', line)
            if m:
                cell = m.group(1)
                continue
            m = re.match(r"\s*area\s*:\s*([\d.]+)", line)
            if m and cell and cell not in areas:
                areas[cell] = float(m.group(1))
    return areas


def netlist_stats(run, areas):
    nl = glob.glob(os.path.join(run, "final", "nl", "*.nl.v"))
    if not nl or not areas:
        return None
    logic = seq = icg = 0.0
    n_icg = n_seq = 0
    with open(nl[0]) as f:
        for line in f:
            m = re.match(r"\s*(sky130_fd_sc_hd__\w+)\s+\S+\s*\(", line)
            if not m:
                continue
            c = m.group(1)
            if NON_LOGIC.match(c):
                continue
            a = areas.get(c, 0.0)
            logic += a
            if "dlclkp" in c:
                icg += a; n_icg += 1
            elif re.search(r"__(e?df|sdf|dlx|dlrt)", c):
                seq += a; n_seq += 1
    return {"logic_area": logic, "seq_area": seq, "icg_area": icg, "n_icg": n_icg, "n_seq": n_seq}


def power(label, wl):
    p = os.path.join(ROOT, "build", "power", f"{label}_{wl}", "power.rpt")
    if not os.path.exists(p):
        return None
    out, ir, em = {}, [], []
    for line in open(p):
        f = line.split()
        if f and f[0] in ("Sequential", "Combinational", "Clock", "Total") and len(f) >= 5:
            out[f[0].lower()] = {"internal": float(f[1]), "switching": float(f[2]),
                                 "leakage": float(f[3]), "total": float(f[4])}
        elif line.startswith("Worstcase IR drop"):
            ir.append(float(f[-2]))
        elif line.startswith("Maximum current"):
            em.append(float(f[-2]))
    if ir:
        out["ir_drop_worst_v"] = max(ir)
    if em:
        out["em_max_current_a"] = max(em)
    return out or None


def main():
    lib = find_lib()
    areas = lib_areas(lib) if lib else {}
    rows = []
    for label, rdir, desc in VARIANTS:
        run = os.path.join(R, rdir)
        mf = os.path.join(run, "final", "metrics.json")
        if not os.path.exists(mf):
            continue
        m = json.load(open(mf))
        row = {"label": label, "run": rdir, "desc": desc,
               "inst_area": m.get("design__instance__area__stdcell"),
               "die_area": m.get("design__die__area"), "core_util": m.get("design__instance__utilization"),
               "setup_ws": m.get("timing__setup__ws"), "hold_ws": m.get("timing__hold__ws"),
               "drc": (m.get("route__drc_errors") or 0) + (m.get("magic__drc_error__count") or 0)
                      + (m.get("klayout__drc_error__count") or 0),
               "lvs": m.get("design__lvs_error__count"),
               "antenna": m.get("route__antenna_violation__count"),
               "slew": m.get("design__max_slew_violation__count"),
               "cap": m.get("design__max_cap_violation__count"),
               "fanout": m.get("design__max_fanout_violation__count"),
               "power": {wl: power(label, wl) for wl, _ in WORKLOADS}}
        row.update(netlist_stats(run, areas) or {})
        rows.append(row)

    out_dir = os.path.join(ROOT, "results", "ppa")
    os.makedirs(out_dir, exist_ok=True)
    json.dump(rows, open(os.path.join(out_dir, "summary.json"), "w"), indent=2)

    by = {r["label"]: r for r in rows}
    L = ["# PPA summary (sky130 hd, 4x4 array, 25 ns clock, typical corner)", ""]
    L += ["Setup/hold: worst over all 9 STA corners (ss/tt/ff x min/nom/max RC). Slew/cap/fanout: max",
          "transition/capacitance/fanout (limit 10) violations, all corners.", "",
          "| Variant | Logic area (um2) | Flops | ICGs | Setup WS (ns) | Hold WS (ns) | DRC | LVS | Antenna | Slew | Cap | Fanout |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['label']} - {r['desc']} | {r.get('logic_area', 0):,.0f} | {r.get('n_seq', '-')} | "
                 f"{r.get('n_icg', '-')} | {r['setup_ws']:+.2f} | {r['hold_ws']:+.3f} | {r['drc']} | "
                 f"{r['lvs']} | {r['antenna']} | {r['slew']} | {r['cap']} | {r.get('fanout', '-')} |")
    for wl, wdesc in WORKLOADS:
        L += ["", f"## Power, {wdesc} workload (mW)", "",
              "| Variant | Total | Clock | Sequential | Combinational | vs own baseline | Worst IR drop (mV) | Max grid current (uA) |",
              "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            p = r["power"].get(wl)
            if not p:
                continue
            base = by.get("dense_base" if r["label"].startswith("dense") else "sparse_base")
            bp = base and base["power"].get(wl)
            rel = (f"{100 * (p['total']['total'] / bp['total']['total'] - 1):+.1f}%"
                   if bp and base is not r else "-")
            irs = f"{1e3 * p['ir_drop_worst_v']:.2f}" if "ir_drop_worst_v" in p else "-"
            ems = f"{1e6 * p['em_max_current_a']:.1f}" if "em_max_current_a" in p else "-"
            L.append(f"| {r['label']} | {1e3 * p['total']['total']:.2f} | {1e3 * p['clock']['total']:.2f} | "
                     f"{1e3 * p['sequential']['total']:.2f} | {1e3 * p['combinational']['total']:.2f} | {rel} | "
                     f"{irs} | {ems} |")

    # headline: sparse vs dense at equal feature level
    pairs = [("sparse_base", "dense_base", "no zero-skip / no gating"),
             ("sparse_zscg", "dense_zscg", "zero-skip clock gating"),
             ("sparse_zscg", "dense_zswg", "zero-skip clock gating, dense zero-weight operands isolated")]
    H = []
    for s, d, what in pairs:
        if s in by and d in by:
            rs, rd = by[s], by[d]
            line = f"| {what} | {100 * (rs['logic_area'] / rd['logic_area'] - 1):+.1f}% |"
            for wl, _ in WORKLOADS:
                ps, pd = rs["power"].get(wl), rd["power"].get(wl)
                line += (f" {100 * (ps['total']['total'] / pd['total']['total'] - 1):+.1f}% |"
                         if ps and pd else " - |")
            H.append(line)
    if H:
        L += ["", "## 2:4 sparse vs dense (same feature level)", "",
              "| Feature level | Logic area | Power, random | Power, real |", "|---|---|---|---|"] + H

    open(os.path.join(out_dir, "summary.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
