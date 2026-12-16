#!/usr/bin/env python3
"""Figures, tables and number macros for the paper (paper/), generated from the results.

usage: python3 scripts/paper_assets.py

Reads results/ppa/summary.json (scripts/summarize.py), results/accuracy/summary.md and,
when present, the signoff summaries (sec/summary.json, build/sdf/*/result.json).
Writes paper/numbers.tex (\\newcommand macros used in the text), paper/tables/*.tex and
paper/figs/*.pdf. Rerun after new results; the paper text never hard-codes a result.
"""
import glob, json, os, re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, "paper")
FIG = os.path.join(P, "figs")
TAB = os.path.join(P, "tables")
os.makedirs(FIG, exist_ok=True)
os.makedirs(TAB, exist_ok=True)

CLK_NS = 25.0
R, N = 4, 4
K = 4 * R
MACS_PER_CYCLE = K * N                     # dense-equivalent MACs per cycle
F_HZ = 1e9 / CLK_NS

plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.linewidth": 0.6,
                     "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False})
C_SP, C_DN = "#1f5fa8", "#b0413e"          # sparse / dense
C_CLK, C_SEQ, C_COMB = "#4c72b0", "#dd8452", "#55a868"

rows = json.load(open(os.path.join(ROOT, "results", "ppa", "summary.json")))
by = {r["label"]: r for r in rows}
macros = {}


def m(name, val):
    macros[name] = val


def pw(lbl, wl, part="total"):
    p = by.get(lbl, {}).get("power", {}).get(wl)
    return 1e3 * p[part]["total"] if p and part in p else None


def pct(a, b):
    return 100.0 * (a / b - 1.0)


# ---------------------------------------------------------------- numbers
names = {"sparse_base": "SpBase", "sparse_cg": "SpCg", "sparse_zscg": "SpZs",
         "dense_base": "DnBase", "dense_zscg": "DnZs", "chip": "Chip"}
for lbl, tag in names.items():
    r = by.get(lbl)
    if not r:
        continue
    m(f"Area{tag}", f"{r.get('logic_area', 0):,.0f}")
    m(f"Flops{tag}", f"{r.get('n_seq', 0):,}")
    m(f"Icg{tag}", f"{r.get('n_icg', 0)}")
    m(f"Setup{tag}", f"{r['setup_ws']:+.2f}")
    m(f"Hold{tag}", f"{r['hold_ws']:+.3f}")
    m(f"Fmax{tag}", f"{1e3 / (CLK_NS - r['setup_ws']):.0f}")
    for wl, w in (("rand", "Rand"), ("real", "Real")):
        v = pw(lbl, wl)
        if v is not None:
            m(f"Pw{tag}{w}", f"{v:.2f}")
            m(f"Epm{tag}{w}", f"{v * 1e-3 / (MACS_PER_CYCLE * F_HZ) * 1e12:.2f}")   # pJ / MAC
            m(f"Tops{tag}{w}", f"{2 * MACS_PER_CYCLE * F_HZ / (v * 1e-3) / 1e12:.2f}")  # TOPS/W
    p = r.get("power", {}).get("real") or {}
    if "ir_drop_worst_v" in p:
        m(f"Ir{tag}", f"{1e3 * p['ir_drop_worst_v']:.2f}")
    if "em_max_current_a" in p:
        m(f"Em{tag}", f"{1e6 * p['em_max_current_a']:.1f}")

for s, d, tag in (("sparse_base", "dense_base", "Base"), ("sparse_zscg", "dense_zscg", "Zs")):
    if s in by and d in by:
        m(f"AreaRed{tag}", f"{-pct(by[s]['logic_area'], by[d]['logic_area']):.1f}")
        for wl, w in (("rand", "Rand"), ("real", "Real")):
            a, b = pw(s, wl), pw(d, wl)
            if a and b:
                m(f"PwRed{tag}{w}", f"{-pct(a, b):.1f}")
for lbl, base, tag in (("sparse_zscg", "sparse_base", "Sp"), ("dense_zscg", "dense_base", "Dn"),
                       ("sparse_cg", "sparse_base", "SpCgOnly")):
    for wl, w in (("rand", "Rand"), ("real", "Real")):
        a, b = pw(lbl, wl), pw(base, wl)
        if a and b:
            m(f"ZsSave{tag}{w}", f"{-pct(a, b):.1f}")
m("GopsEff", f"{2 * MACS_PER_CYCLE * F_HZ / 1e9:.2f}")
m("ClkNs", f"{CLK_NS:.0f}")
m("ClkMHz", f"{1e3 / CLK_NS:.0f}")

# accuracy
acc = {}
for line in open(os.path.join(ROOT, "results", "accuracy", "summary.md")):
    mm = re.match(r"\|\s*(.+?)\s*\|\s*([\d.]+)% \+- ([\d.]+)", line)
    if mm:
        acc[mm.group(1)] = (mm.group(2), mm.group(3))
    mm = re.match(r"- (.+?): ([\d.]+)% \+- ([\d.]+)", line)
    if mm:
        acc[mm.group(1)] = (mm.group(2), mm.group(3))
def a(key, name):
    for k, v in acc.items():
        if k.startswith(key):
            m(name, v[0]); m(name + "Std", v[1]); return
a("Float, dense", "AccFloatDense"); a("Float, 2:4 one-shot", "AccFloatOneShot")
a("Float, 2:4 fine-tuned", "AccFloatFt"); a("INT8, dense", "AccIntDense")
a("INT8, 2:4 one-shot", "AccIntOneShot"); a("INT8, 2:4 fine-tuned", "AccIntFt")
a("INT8, 2:4 through the array", "AccArray")
a("layer-1 input zeros", "ZeroInput"); a("hidden activation zeros", "ZeroHidden")
a("overall non-zero MAC slots", "NzMac")

# signoff extras
sec = sorted(glob.glob(os.path.join(ROOT, "openlane", "runs", "*", "sec", "summary.json")))
sec_rows = [json.load(open(f)) for f in sec]
sdf = sorted(glob.glob(os.path.join(ROOT, "build", "sdf", "*", "result.json")))
sdf_rows = [json.load(open(f)) for f in sdf]

# end-to-end inference on the NPU (model/infer_chip.py, scripts/chip_power.sh)
inf_f = os.path.join(ROOT, "results", "inference", "summary.json")
if os.path.exists(inf_f):
    inf = json.load(open(inf_f))
    m("InfImages", f"{inf['images']}")
    m("InfBatches", f"{inf['batches']}")
    m("InfRuns", f"{inf['npu_runs']:,}")
    m("InfAcc", f"{100 * inf['accuracy_chip']:.2f}")
    m("InfAccRef", f"{100 * inf['accuracy_reference']:.2f}")
    m("InfCorrect", f"{round(inf['accuracy_chip'] * inf['images'])}")
    m("InfExact", "bit-exact" if inf["bit_exact"] else "not bit-exact")
    m("InfCycles", f"{inf['compute_cycles']:,}")
    m("InfCycImg", f"{inf['compute_cycles_per_image']:.1f}")
    m("InfRunCyc", f"{inf['cycles_per_run_min']}")
    m("InfIps", f"{inf['compute_throughput_img_per_s']:,.0f}")
    m("InfGops", f"{inf['effective_gops']:.2f}")
    m("InfUtil", f"{100 * inf['array_utilization']:.1f}")
    m("InfLatUs", f"{inf['compute_latency_per_batch_us']:.1f}")
    m("InfWords", f"{inf['host_words']:,}")
    m("InfSpiIps", f"{inf['spi_throughput_img_per_s']:.0f}")
    m("InfMacs", f"{inf['macs_per_image_dense']:,}")
    m("InfRunsBatch", f"{inf['npu_runs'] / inf['batches']:.0f}")
# MNIST (model/mnist_experiment.py) and its run on the NPU
macc = {}
mf = os.path.join(ROOT, "results", "mnist", "summary.md")
if os.path.exists(mf):
    for line in open(mf):
        mm = re.match(r"\|\s*(.+?)\s*\|\s*([\d.]+)% \+- ([\d.]+)", line)
        if mm:
            macc[mm.group(1)] = (mm.group(2), mm.group(3))
        mm = re.match(r"- (.+?): ([\d.]+)% \+- ([\d.]+)", line)
        if mm:
            macc[mm.group(1)] = (mm.group(2), mm.group(3))
    for key, name in (("INT8, dense", "MnIntDense"), ("INT8, 2:4 one-shot", "MnIntOneShot"),
                      ("INT8, 2:4 fine-tuned", "MnIntFt"), ("Float, dense", "MnFloatDense"),
                      ("input zeros", "MnZeroInput"), ("hidden activation zeros", "MnZeroHidden")):
        for k, v in macc.items():
            if k.startswith(key):
                m(name, v[0]); m(name + "Std", v[1]); break
infm = os.path.join(ROOT, "results", "inference_mnist", "summary.json")
if os.path.exists(infm):
    im = json.load(open(infm))
    m("MnImages", f"{im['images']:,}")
    m("MnAcc", f"{100 * im['accuracy_chip']:.2f}")
    m("MnAccRef", f"{100 * im['accuracy_reference']:.2f}")
    m("MnCorrect", f"{round(im['accuracy_chip'] * im['images'])}")
    m("MnExact", "bit-exact" if im["bit_exact"] else "not bit-exact")
    m("MnRuns", f"{im['npu_runs']:,}")
    m("MnCycImg", f"{im['compute_cycles_per_image']:,.0f}")
    m("MnIps", f"{im['compute_throughput_img_per_s']:,.0f}")
    m("MnGops", f"{im['effective_gops']:.2f}")
    m("MnUtil", f"{100 * im['array_utilization']:.1f}")
    m("MnLatUs", f"{im['compute_latency_per_batch_us']:,.0f}")
    m("MnMacs", f"{im['macs_per_image_dense']:,}")
    m("MnSpiIps", f"{im['spi_throughput_img_per_s']:.1f}")
    m("MnRunsImg", f"{im['npu_runs'] / im['batches']:,.0f}")

cp_f = os.path.join(ROOT, "results", "inference", "chip_power.json")
if os.path.exists(cp_f):
    cp = json.load(open(cp_f))
    m("ChipPw", f"{1e3 * cp['avg_compute_power_w']:.2f}")
    m("ChipEImgNj", f"{1e9 * cp['energy_per_image_j']:.0f}")
    m("ChipImgPerJ", f"{1 / cp['energy_per_image_j'] / 1e6:.2f}")
    e_run = cp["avg_compute_power_w"] * cp["window_s"]
    m("ChipERunNj", f"{1e9 * e_run:.1f}")
    if os.path.exists(infm):
        m("MnEImgUj", f"{1e6 * e_run * im['npu_runs'] / im['images']:.2f}")

hc_f = os.path.join(ROOT, "results", "mnist", "hw_compare", "power.json")
if os.path.exists(hc_f):
    hc = json.load(open(hc_f))
    hv = hc["variants"]
    for l, tag in (("sparse_base", "SpBase"), ("sparse_zscg", "SpZs"),
                   ("dense_base", "DnBase"), ("dense_zscg", "DnZs")):
        m(f"HcPw{tag}", f"{1e3 * hv[l]['power_w']:.2f}")
        m(f"HcE{tag}", f"{1e6 * hv[l]['energy_per_image_j']:.3f}")
    m("HcRedBase", f"{-100 * hc['sparse_vs_dense_energy']['baseline']:.1f}")
    m("HcRedZs", f"{-100 * hc['sparse_vs_dense_energy']['zscg']:.1f}")
    ha = hc["accuracy"]
    m("HcAccDn", f"{100 * ha['dense_int8_acc_10k']:.2f}")
    m("HcAccSp", f"{100 * ha['sparse_int8_acc_10k']:.2f}")
    m("HcAccDnK", f"{100 * ha['dense_int8_acc_1k']:.1f}")
    m("HcAccSpK", f"{100 * ha['sparse_int8_acc_1k']:.1f}")
    cj = json.load(open(os.path.join(ROOT, "results", "mnist", "hw_compare", "compare.json")))
    m("HcTileZero", f"{100 * cj['tile_input_zero_frac']:.1f}")
    m("HcTestZero", f"{100 * cj['test_input_zero_frac']:.1f}")

ver_f = os.path.join(ROOT, "results", "signoff", "verification.json")
if os.path.exists(ver_f):
    ver = json.load(open(ver_f))
    names = {"sparse_zscg": "sparse array", "dense_zscg": "dense array", "chip": "full chip"}
    sdf = ver.get("sdf", {})
    if sdf and all(v["result"] == "PASS" for v in sdf.values()):
        nm = [names[k] for k in sdf]
        lst = nm[0] if len(nm) == 1 else ", ".join(nm[:-1]) + " and " + nm[-1]
        m("SdfStatement", f"this holds for the {lst} (cell delays of the "
          f"ss, 100\\,$^\\circ$C, 1.60\\,V corner; wire delays are covered by STA).")
    eq = ver.get("eqy", {}).get("sparse_zscg")
    sec = ver.get("sec", {}).get("sparse_zscg")
    if eq:
        nf = sum(v for k, v in eq["counts"].items() if k.startswith("FAIL"))
        nt = sum(v for k, v in eq["counts"].items() if k.startswith("TIMEOUT"))
        s = (f"for the sparse array, {eq['proved']:,} of {eq['partitions']:,} partitions "
             f"({100 * eq['proved'] / eq['partitions']:.1f}\\%) are proven equivalent by "
             f"partitioned combinational and inductive checking. Of the rest, {nf} are upper "
             f"accumulator and output-bus bits whose registers synthesis removed as pure sign "
             f"extension, which "
             f"name-matched cut points cannot model, and {nt} (one accumulator adder) exceed "
             f"the time limit")
        if sec and sec.get("bmc_frames"):
            s += (f"; a whole-design sequential miter ({sec['latches']:,} latches) has no "
                  f"counterexample within {sec['bmc_frames']} clock cycles from reset (bounded "
                  f"model checking), and the gate-level simulations match the RTL bit-exactly.")
        else:
            s += "; these are covered by the bit-exact gate-level simulations."
        m("SecStatement", s)
    if eq:
        m("EqyProved", f"{100 * eq['proved'] / eq['partitions']:.1f}")
    if sec and sec.get("bmc_frames"):
        m("SecFrames", str(sec["bmc_frames"]))

SFX = os.environ.get("SA_RUN_SUFFIX", "_e")
_sf = os.path.join(ROOT, "openlane", "runs", "chip" + SFX, "si_sta.json")
if os.path.exists(_sf):
    _s = json.load(open(_sf))
    m("SiChipSetup", f"{_s['max_cc2_derate5']:+.2f}")
    m("SiChipFmax", f"{1e3 / (CLK_NS - min(0.0, _s['max_cc2_derate5'])):.1f}")

with open(os.path.join(P, "numbers.tex"), "w") as f:
    f.write("% generated by scripts/paper_assets.py -- do not edit\n")
    for k in sorted(macros):
        f.write(f"\\newcommand{{\\{k}}}{{{macros[k]}}}\n")

# ---------------------------------------------------------------- tables
def fmt(v, spec):
    return format(v, spec) if v is not None else "--"

order = [("sparse_base", "2:4 sparse, baseline"), ("sparse_cg", "2:4 sparse, CG only"),
         ("sparse_zscg", "2:4 sparse, ZS+CG"), ("dense_base", "Dense, baseline"),
         ("dense_zscg", "Dense, ZS+CG")]
L = [r"\begin{tabular}{lrrrrrr}", r"\hline",
     r"Variant & Logic area & Flops & ICGs & Setup WS & Hold WS & $f_{\max}$ \\",
     r" & ($\mu$m$^2$) & & & (ns) & (ns) & (MHz) \\", r"\hline"]
for lbl, name in order:
    r = by.get(lbl)
    if r:
        L.append(f"{name} & {r.get('logic_area', 0):,.0f} & {r.get('n_seq', 0):,} & {r.get('n_icg', 0)} & "
                 f"{r['setup_ws']:+.2f} & {r['hold_ws']:+.3f} & {1e3 / (CLK_NS - r['setup_ws']):.0f} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "ppa.tex"), "w").write("\n".join(L) + "\n")

L = [r"\begin{tabular}{lrrrrr}", r"\hline",
     r"Variant & \multicolumn{2}{c}{Power (mW)} & \multicolumn{2}{c}{Energy (pJ/MAC)} & TOPS/W \\",
     r" & random & MLP & random & MLP & MLP \\", r"\hline"]
for lbl, name in order:
    pr, pm = pw(lbl, "rand"), pw(lbl, "real")
    e = lambda v: v * 1e-3 / (MACS_PER_CYCLE * F_HZ) * 1e12 if v else None
    t = 2 * MACS_PER_CYCLE * F_HZ / (pm * 1e-3) / 1e12 if pm else None
    L.append(f"{name} & {fmt(pr, '.2f')} & {fmt(pm, '.2f')} & {fmt(e(pr), '.2f')} & {fmt(e(pm), '.2f')} & {fmt(t, '.2f')} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "power.tex"), "w").write("\n".join(L) + "\n")

L = [r"\begin{tabular}{lrrrrrrr}", r"\hline",
     r"Design & DRC & LVS & Antenna & Slew & Cap & Fanout & IR drop (mV) \\", r"\hline"]
for lbl, name in order + [("chip", "Full chip")]:
    r = by.get(lbl)
    if r:
        p = r.get("power", {}).get("real") or {}
        ir = f"{1e3 * p['ir_drop_worst_v']:.2f}" if "ir_drop_worst_v" in p else "--"
        L.append(f"{name} & {r['drc']} & {r['lvs']} & {r['antenna']} & {r['slew']} & {r['cap']} & {r.get('fanout', '--')} & {ir} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "signoff.tex"), "w").write("\n".join(L) + "\n")

# derate / crosstalk bound (scripts/si_sta.sh -> <run>/si_sta.json)
L = [r"\begin{tabular}{lrrrrrr}", r"\hline",
     r"Design & \multicolumn{4}{c}{Setup WS, ss/100\,$^\circ$C, max RC (ns)} & \multicolumn{2}{c}{Hold WS, ff/$-40\,^\circ$C (ns)} \\",
     r" & nominal & 5\% OCV & SI & SI+OCV & 5\% OCV & SI+OCV \\", r"\hline"]
for lbl, name in order + [("chip", "Full chip")]:
    fn = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "si_sta.json")
    if not os.path.exists(fn):
        continue
    s = json.load(open(fn))
    L.append(f"{name} & {s['max_cc1_derate0']:+.2f} & {s['max_cc1_derate5']:+.2f} & {s['max_cc2_derate0']:+.2f} & "
             f"{s['max_cc2_derate5']:+.2f} & {s['min_cc1_derate5']:+.3f} & {s['min_cc0_derate5']:+.3f} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "si.tex"), "w").write("\n".join(L) + "\n")

L = [r"\begin{tabular}{lcc}", r"\hline",
     r"INT8 model & Digits (64-32-10) & MNIST (784-128-10) \\",
     r" & 10 seeds & 3 seeds \\", r"\hline"]
for key, name in (("INT8, dense", "Dense"), ("INT8, 2:4 one-shot", "2:4, one-shot pruning"),
                  ("INT8, 2:4 fine-tuned", "2:4, fine-tuned (chip)")):
    vd = next((v for k, v in acc.items() if k.startswith(key)), None)
    vm = next((v for k, v in macc.items() if k.startswith(key)), None)
    f = lambda v: f"{v[0]} $\\pm$ {v[1]}" if v else "--"
    L.append(f"{name} & {f(vd)} & {f(vm)} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "accuracy.tex"), "w").write("\n".join(L) + "\n")

# ---------------------------------------------------------------- figures
def box(ax, x, y, w, h, text, fc="#eef3fa", ec="#333", fs=7, lw=0.7):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.06",
                                fc=fc, ec=ec, lw=lw))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs)


def arrow(ax, x0, y0, x1, y1, lw=0.7, color="#333"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=6,
                                 lw=lw, color=color, shrinkA=0, shrinkB=0))


# Fig: array architecture
fig, ax = plt.subplots(figsize=(3.4, 2.6))
ax.set_xlim(0, 10.5); ax.set_ylim(-0.2, 8); ax.axis("off")
box(ax, 0.0, 1.4, 1.7, 5.4, "Input\nskew\n+\nzero\nflags", fc="#f4f4f4", fs=6.5)
for r in range(R):
    for j in range(N):
        x, y = 2.3 + j * 1.7, 5.6 - r * 1.35
        box(ax, x, y, 1.25, 0.95, f"PE$_{{{r},{j}}}$", fc="#dbe8f7")
        if j < N - 1:
            arrow(ax, x + 1.25, y + 0.55, x + 1.7, y + 0.55, color=C_SP)
        if r < R - 1:
            arrow(ax, x + 0.62, y, x + 0.62, y - 0.4, color=C_DN)
    arrow(ax, 1.7, 5.6 - r * 1.35 + 0.55, 2.3, 5.6 - r * 1.35 + 0.55, color=C_SP)
box(ax, 2.3, 0.0, 6.35, 0.8, "Output de-skew", fc="#f4f4f4", fs=6.5)
for j in range(N):
    arrow(ax, 2.92 + j * 1.7, 1.55, 2.92 + j * 1.7, 0.8, color=C_DN)
ax.text(5.5, 7.6, "weights loaded once per tile (weight-stationary)", ha="center", fontsize=6.5)
ax.text(9.0, 5.0, "INT8\nactiv.\n+ flags\n(east)", fontsize=6, color=C_SP, ha="left", va="center")
ax.text(9.0, 2.6, "32-bit\npsum\n(south)", fontsize=6, color=C_DN, ha="left", va="center")
fig.savefig(os.path.join(FIG, "arch.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: PE microarchitecture, sparse vs dense
fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.4))
for ax, sparse in zip(axs, (True, False)):
    ax.set_xlim(0, 10); ax.set_ylim(-0.6, 7.2); ax.axis("off")
    ax.set_title("(a) 2:4 sparse PE" if sparse else "(b) Dense PE (baseline)", fontsize=8)
    box(ax, 0.0, 5.5, 3.0, 1.2, "activation reg.\n4×INT8, byte-gated", fc="#dbe8f7", fs=5.5)
    box(ax, 0.0, 3.6, 3.0, 1.2, ("weight reg.\n2×INT8 + 2×2-bit idx" if sparse else "weight reg.\n4×INT8"),
        fc="#f7e3d9", fs=5.5)
    if sparse:
        ys = [5.6, 4.0]
        box(ax, 3.3, 3.5, 1.4, 3.2, "two\n4:1\nmuxes", fc="#fff3c4", fs=6)
        arrow(ax, 3.0, 6.1, 3.3, 6.1)
        arrow(ax, 3.0, 4.2, 3.3, 4.2)
        
        for i, y in enumerate(ys):
            arrow(ax, 4.7, y, 5.3, y)
    else:
        ys = [6.2, 5.0, 3.8, 2.6]
        ax.plot([3.6, 3.6], [2.6, 6.1], color="#333", lw=0.7)
        ax.plot([3.0, 3.6], [6.1, 6.1], color="#333", lw=0.7)
        for y in ys:
            arrow(ax, 3.6, y, 5.3, y)
        ax.text(3.8, 6.4, "a$_0$..a$_3$", fontsize=5.5)
    for i, y in enumerate(ys):
        box(ax, 5.3, y - 0.45, 1.3, 0.9, f"× w$_{i}$", fc="#e3f1e0", fs=6)
        arrow(ax, 6.6, y, 7.3, 3.1 + 0.25 * (len(ys) / 2 - i))
    box(ax, 7.3, 2.4, 1.4, 1.6, "+\n32-bit", fc="#fbe0e0", fs=6)
    box(ax, 7.3, 0.4, 1.4, 1.2, "psum\nreg.", fc="#fbe0e0", fs=6)
    arrow(ax, 8.0, 2.4, 8.0, 1.6)
    arrow(ax, 8.0, 0.4, 8.0, -0.4)
    arrow(ax, 8.0, 7.0, 8.0, 4.0)
    ax.text(8.15, 6.6, "psum in", fontsize=6)
    ax.text(0.1, 0.9, f"{len(ys)} INT8 multipliers per PE\nzero flag masks the product\nICG on every enabled register",
            fontsize=6, va="center")
fig.savefig(os.path.join(FIG, "pe.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: area breakdown
labels = [("sparse_base", "Sparse\nbase"), ("sparse_zscg", "Sparse\nZS+CG"),
          ("dense_base", "Dense\nbase"), ("dense_zscg", "Dense\nZS+CG")]
labels = [(l, n) for l, n in labels if l in by]
if labels:
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    xs = range(len(labels))
    seq = [by[l]["seq_area"] / 1e3 for l, _ in labels]
    icg = [by[l].get("icg_area", 0) / 1e3 for l, _ in labels]
    comb = [(by[l]["logic_area"] - by[l]["seq_area"] - by[l].get("icg_area", 0)) / 1e3 for l, _ in labels]
    ax.bar(xs, comb, 0.6, color=C_COMB, label="combinational")
    ax.bar(xs, seq, 0.6, bottom=comb, color=C_SEQ, label="flip-flops")
    ax.bar(xs, icg, 0.6, bottom=[a + b for a, b in zip(comb, seq)], color=C_CLK, label="clock gates")
    for x, l in zip(xs, labels):
        ax.text(x, by[l[0]]["logic_area"] / 1e3 + 6, f"{by[l[0]]['logic_area'] / 1e3:.0f}", ha="center", fontsize=7)
    ax.set_xticks(list(xs)); ax.set_xticklabels([n for _, n in labels])
    ax.set_ylabel("Logic cell area (10$^3$ $\\mu$m$^2$)")
    ax.legend(frameon=False, fontsize=6.5, loc="upper left")
    fig.savefig(os.path.join(FIG, "area.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: power breakdown, both workloads
labels = [(l, n) for l, n in [("sparse_base", "Sp\nbase"), ("sparse_cg", "Sp\nCG"), ("sparse_zscg", "Sp\nZS+CG"),
                              ("dense_base", "Dn\nbase"), ("dense_zscg", "Dn\nZS+CG")] if pw(l, "rand")]
if labels:
    fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.1), sharey=True)
    for ax, (wl, title) in zip(axs, (("rand", "(a) Random 2:4 workload"), ("real", "(b) MLP layer-1 workload"))):
        xs = list(range(len(labels)))
        c = [pw(l, wl, "clock") or 0 for l, _ in labels]
        s = [pw(l, wl, "sequential") or 0 for l, _ in labels]
        k = [pw(l, wl, "combinational") or 0 for l, _ in labels]
        ax.bar(xs, c, 0.6, color=C_CLK, label="clock")
        ax.bar(xs, s, 0.6, bottom=c, color=C_SEQ, label="sequential")
        ax.bar(xs, k, 0.6, bottom=[a + b for a, b in zip(c, s)], color=C_COMB, label="combinational")
        for x, l in zip(xs, labels):
            t = pw(l[0], wl)
            ax.text(x, t + 0.25, f"{t:.1f}", ha="center", fontsize=7)
        ax.set_xticks(xs); ax.set_xticklabels([n for _, n in labels]); ax.set_title(title, fontsize=8)
    axs[0].set_ylabel("Power (mW) at 40 MHz")
    axs[1].legend(frameon=False, fontsize=6.5, loc="upper right")
    axs[0].set_ylim(0, 1.15 * max(pw(l, "rand") for l, _ in labels))
    fig.savefig(os.path.join(FIG, "power.pdf"), bbox_inches="tight"); plt.close(fig)

print(f"{len(macros)} macros, tables and figures written to {P}")
