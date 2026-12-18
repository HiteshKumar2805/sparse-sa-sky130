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
# tb_power dumps activity over 72 cycles (64 back-to-back beats + pipeline drain, 1.8 us), and
# OpenSTA averages the power over that window; energy per MAC = P x window / (64 beats x 64 MACs)
POWER_WIN_CYCLES, POWER_BEATS = 72, 64
WIN = POWER_WIN_CYCLES / POWER_BEATS

plt.rcParams.update({"font.family": "serif", "font.serif": ["STIXGeneral"], "mathtext.fontset": "stix", "font.size": 8, "axes.linewidth": 0.6,
                     "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False})
C_SP, C_DN = "#1f5fa8", "#b0413e"          # sparse / dense
C_CLK, C_SEQ, C_COMB = "#4c72b0", "#dd8452", "#55a868"

rows = json.load(open(os.path.join(ROOT, "results", "ppa", "summary.json")))
by = {r["label"]: r for r in rows}
macros = {}


def m(name, val):
    macros[name] = val


SFX = os.environ.get("SA_RUN_SUFFIX", "_e")


def ocv(lbl):
    """(setup WS at ss/max-RC, worst hold WS over nine corners), both with the 5% OCV derate."""
    run = os.path.join(ROOT, "openlane", "runs", lbl + SFX)
    f1, f2 = os.path.join(run, "si_sta.json"), os.path.join(run, "si_hold_all.json")
    if not (os.path.exists(f1) and os.path.exists(f2)):
        return None
    a, b = json.load(open(f1)), json.load(open(f2))
    return a["max_cc1_derate5"], min(v for k, v in b.items() if k.endswith("_cc1"))


def pw(lbl, wl, part="total"):
    p = by.get(lbl, {}).get("power", {}).get(wl)
    return 1e3 * p[part]["total"] if p and part in p else None


def pct(a, b):
    return 100.0 * (a / b - 1.0)


# ---------------------------------------------------------------- numbers
names = {"sparse_base": "SpBase", "sparse_cg": "SpCg", "sparse_zscg": "SpZs",
         "dense_base": "DnBase", "dense_zscg": "DnZs", "dense_zswg": "DnWg", "chip": "Chip"}
for lbl, tag in names.items():
    r = by.get(lbl)
    if not r:
        continue
    m(f"Area{tag}", f"{r.get('logic_area', 0):,.0f}")
    m(f"Flops{tag}", f"{r.get('n_seq', 0):,}")
    m(f"Icg{tag}", f"{r.get('n_icg', 0)}")
    _o = ocv(lbl)
    if _o:
        m(f"Setup{tag}", f"{_o[0]:+.2f}")
        m(f"Hold{tag}", f"{_o[1]:+.3f}")
        m(f"Fmax{tag}", f"{1e3 / (CLK_NS - _o[0]):.0f}")
    for wl, w in (("rand", "Rand"), ("real", "Real")):
        v = pw(lbl, wl)
        if v is not None:
            m(f"Pw{tag}{w}", f"{v:.2f}")
            m(f"Epm{tag}{w}", f"{WIN * v * 1e-3 / (MACS_PER_CYCLE * F_HZ) * 1e12:.2f}")   # pJ / MAC
            m(f"Tops{tag}{w}", f"{2 * MACS_PER_CYCLE * F_HZ / (WIN * v * 1e-3) / 1e12:.2f}")  # TOPS/W
    p = r.get("power", {}).get("real") or {}
    if "ir_drop_worst_v" in p:
        m(f"Ir{tag}", f"{1e3 * p['ir_drop_worst_v']:.2f}")
    if "em_max_current_a" in p:
        m(f"Em{tag}", f"{1e6 * p['em_max_current_a']:.1f}")

for s, d, tag in (("sparse_base", "dense_base", "Base"), ("sparse_zscg", "dense_zscg", "Zs"), ("sparse_zscg", "dense_zswg", "Wg")):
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

# chip energy: one window per NPU run of a full output group (scripts/chip_power_exact.sh)
cx = {}
for _d in ("digits", "mnist"):
    _f = os.path.join(ROOT, "results", "inference", f"chip_power_exact_{_d}.json")
    if os.path.exists(_f):
        cx[_d] = json.load(open(_f))
if "digits" in cx and "mnist" in cx:
    m("ChipWin", str(cx["mnist"]["window_cycles"]))
    _runs = cx["digits"]["windows"] + cx["mnist"]["windows"]
    _erun = (cx["digits"]["energy_per_run_j"] * cx["digits"]["windows"]
             + cx["mnist"]["energy_per_run_j"] * cx["mnist"]["windows"]) / _runs
    m("ChipERunNj", f"{1e9 * _erun:.1f}")
    m("ChipEImgNj", f"{1e9 * cx['digits']['energy_per_image_j']:.0f}")
    m("MnEImgUj", f"{1e6 * cx['mnist']['energy_per_image_j']:.2f}")
    if os.path.exists(inf_f):
        m("InfTopsAch", f"{2 * inf['macs_per_image_dense'] / cx['digits']['energy_per_image_j'] / 1e12:.3f}")
    if os.path.exists(infm):
        m("MnTopsAch", f"{2 * im['macs_per_image_dense'] / cx['mnist']['energy_per_image_j'] / 1e12:.3f}")
        m("MnHostWordsImg", f"{im['host_words'] / im['images']:,.0f}")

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
    if "zswg" in hc["sparse_vs_dense_energy"]:
        m("HcRedWg", f"{-100 * hc['sparse_vs_dense_energy']['zswg']:.1f}")
        m("HcEDnWg", f"{1e6 * hv['dense_zswg']['energy_per_image_j']:.3f}")
    ha = hc["accuracy"]
    m("HcAccDn", f"{100 * ha['dense_int8_acc_10k']:.2f}")
    m("HcAccSp", f"{100 * ha['sparse_int8_acc_10k']:.2f}")
    m("HcAccDnK", f"{100 * ha['dense_int8_acc_1k']:.1f}")
    m("HcAccSpK", f"{100 * ha['sparse_int8_acc_1k']:.1f}")
    m("HcAccDiff", f"{100 * (ha['dense_int8_acc_10k'] - ha['sparse_int8_acc_10k']):.2f}")
    if os.path.exists(infm):
        m("HcTopsAch", f"{2 * im['macs_per_image_dense'] / hv['sparse_zscg']['energy_per_image_j'] / 1e12:.2f}")
    cj = json.load(open(os.path.join(ROOT, "results", "mnist", "hw_compare", "compare.json")))
    m("HcTileZero", f"{100 * cj['tile_input_zero_frac']:.1f}")
    m("HcTestZero", f"{100 * cj['test_input_zero_frac']:.1f}")

ver_f = os.path.join(ROOT, "results", "signoff", "verification.json")
if os.path.exists(ver_f):
    ver = json.load(open(ver_f))
    names = {"sparse_zscg": "sparse array", "dense_zscg": "dense array", "dense_zswg": "dense +WG array", "chip": "full chip"}
    sdf = ver.get("sdf", {})
    if sdf and all(v["result"] == "PASS" for v in sdf.values()):
        nm = [names[k] for k in sdf]
        lst = nm[0] if len(nm) == 1 else ", ".join(nm[:-1]) + " and " + nm[-1]
        if set(sdf) == {"sparse_zscg", "dense_zscg", "dense_zswg", "chip"}:
            lst = "three zero-skip arrays and the full chip"
        m("SdfStatement", f"this holds for the {lst} (cell delays of the "
          f"ss, 100\\,$^\\circ$C, 1.60\\,V corner only, without interconnect delays; hold is "
          f"checked by STA alone).")
    eq = ver.get("eqy", {}).get("sparse_zscg")
    sec = ver.get("sec", {}).get("sparse_zscg")
    if eq:
        nf = sum(v for k, v in eq["counts"].items() if k.startswith("FAIL"))
        nt = sum(v for k, v in eq["counts"].items() if k.startswith("TIMEOUT"))
        s = (f"run for the sparse ZS+CG array only (not the dense array or the chip). (a)~Partitioned "
             f"check: {eq['proved']:,} of {eq['partitions']:,} partitions "
             f"({100 * eq['proved'] / eq['partitions']:.1f}\\%) are proven by combinational and inductive "
             f"checks; {nf} fail because synthesis removed sign-extension registers that name-matched cut "
             f"points cannot model, and {nt} (one accumulator adder) time out, so whole-design "
             f"equivalence is not proven")
        if sec and sec.get("bmc_frames"):
            s += (f". (b)~Bounded check: a sequential miter of RTL and netlist ({sec['latches']:,} state "
                  f"elements), from an all-zero state with all {sec['inputs']} inputs (reset included) "
                  f"unconstrained and every output compared each cycle, has no counterexample in the first "
                  f"{sec['bmc_frames']} cycles, where its {round(sec['seconds'] / 60)}-minute limit stopped it. "
                  f"A complete tile needs about 40 cycles (16 weight loads, 16 input beats, 7 pipeline), so "
                  f"this covers only reset and partial weight loading; complete computations are covered "
                  f"only by the bit-exact gate-level simulations.")
        else:
            s += "; these are covered by the bit-exact gate-level simulations."
        m("SecStatement", s)
    if eq:
        m("EqyProved", f"{100 * eq['proved'] / eq['partitions']:.1f}")
    if sec and sec.get("bmc_frames"):
        m("SecFrames", str(sec["bmc_frames"]))

_sf = os.path.join(ROOT, "openlane", "runs", "chip" + SFX, "si_sta.json")
if os.path.exists(_sf):
    _s = json.load(open(_sf))
    m("SiChipSetup", f"{_s['max_cc2_derate5']:+.2f}")
    m("SiChipFmax", f"{1e3 / (CLK_NS - min(0.0, _s['max_cc2_derate5'])):.1f}")

_die = {}
for _l in ("sparse_zscg", "dense_zscg"):
    _f = os.path.join(ROOT, "openlane", "runs", _l + SFX, "final", "metrics.json")
    if os.path.exists(_f):
        _die[_l] = json.load(open(_f))["design__die__area"] / 1e6
if len(_die) == 2:
    m("DieSp", f"{_die['sparse_zscg']:.2f}")
    m("DieDn", f"{_die['dense_zscg']:.2f}")
    m("DieRed", f"{100 * (1 - _die['sparse_zscg'] / _die['dense_zscg']):.0f}")

# equal-training-budget control (model/equal_budget.py)
EQB = {}
for _t, _d in (("Dg", "accuracy"), ("Mn", "mnist")):
    _f = os.path.join(ROOT, "results", _d, "equal_budget.json")
    if os.path.exists(_f):
        _e = json.load(open(_f))
        def _ms(k, runs=_e["runs"]):
            v = [100 * r[k] for r in runs]
            mu = sum(v) / len(v)
            return mu, (sum((x - mu) ** 2 for x in v) / len(v)) ** 0.5
        _keys = [k for k in ("int8_dense", "int8_dense_equal", "int8_sparse24_oneshot", "int8_sparse24_ft")
                 if k in _e["runs"][0]]
        EQB[_t] = {k: _ms(k) for k in _keys}
        EQB[_t]["seeds"] = len(_e["runs"])
        EQB[_t]["ep"] = f"{_e['epochs']}+{_e['ft_epochs']}"
        _d = [100 * (r["int8_dense_equal"] - r["int8_sparse24_ft"]) for r in _e["runs"]]
        _dm = sum(_d) / len(_d)
        _ds = (sum((x - _dm) ** 2 for x in _d) / (len(_d) - 1)) ** 0.5
        m(f"Eq{_t}Pair", f"{_dm:.3f}")
        m(f"Eq{_t}PairSd", f"{_ds:.3f}")
        m(f"Eq{_t}T", f"{_dm / (_ds / len(_d) ** 0.5):.1f}")
        m(f"Eq{_t}Seeds", str(len(_e["runs"])))
        m(f"Eq{_t}Ep", f"{_e['epochs']}+{_e['ft_epochs']}")
        for k, n in (("int8_dense_equal", "Dense"), ("int8_sparse24_ft", "Sp")):
            m(f"Eq{_t}{n}", f"{EQB[_t][k][0]:.2f}")
        m(f"Eq{_t}Gap", f"{EQB[_t]['int8_dense_equal'][0] - EQB[_t]['int8_sparse24_ft'][0]:.2f}")

# synthesis-level scaling sweep (scripts/scaling_sweep.sh)
SCAL = []
for _n in (4, 8, 16):
    _a = {}
    for _v in ("sparse", "dense"):
        _f = os.path.join(ROOT, "results", "scaling", f"{_v}_{_n}x{_n}.stat")
        if os.path.exists(_f):
            for _ln in open(_f):
                if "Chip area" in _ln:
                    _a[_v] = float(_ln.split()[-1])
    if len(_a) == 2:
        SCAL.append((_n, _a["sparse"], _a["dense"], 100 * (1 - _a["sparse"] / _a["dense"])))
        m("ScalRed" + {4: "Four", 8: "Eight", 16: "Sixteen"}[_n], f"{SCAL[-1][3]:.1f}")
        if _n == 4:
            m("ScalSpFour", f"{_a['sparse']:,.0f}")

# glitch-aware power (scripts/power_sdf.sh, collected by scripts/collect_psdf.py)
_pf = os.path.join(ROOT, "results", "power_sdf", "summary.json")
if os.path.exists(_pf):
    _ps = json.load(open(_pf))["runs"]
    if "sparse_base_real" in _ps and "dense_base_real" in _ps:
        _sp, _dn = _ps["sparse_base_real"], _ps["dense_base_real"]
        m("PsdfSpBaseReal", f"{1e3 * _sp['sdf_w']['total']:.1f}")
        m("PsdfDnBaseReal", f"{1e3 * _dn['sdf_w']['total']:.1f}")
        m("PsdfIncSpBase", f"{100 * (_sp['sdf_w']['total'] / _sp['zero_delay_w']['total'] - 1):.0f}")
        m("PsdfIncDnBase", f"{100 * (_dn['sdf_w']['total'] / _dn['zero_delay_w']['total'] - 1):.0f}")
        m("PsdfRedBase", f"{100 * (1 - _sp['sdf_w']['total'] / _dn['sdf_w']['total']):.1f}")
        m("GainPwSdf", f"{_dn['sdf_w']['total'] / _sp['sdf_w']['total']:.2f}")
    for _l, _t in (("sparse_base", "SpBase"), ("sparse_cg", "SpCg"), ("sparse_zscg", "SpZs"),
                   ("dense_base", "DnBase"), ("dense_zscg", "DnZs"), ("dense_zswg", "DnWg")):
        if _l + "_real" in _ps:
            _r = _ps[_l + "_real"]
            m(f"Psdf{_t}", f"{1e3 * _r['sdf_w']['total']:.1f}")
            m(f"PsdfInc{_t}", f"{100 * (_r['sdf_w']['total'] / _r['zero_delay_w']['total'] - 1):.0f}")
    for _s, _d, _t in (("sparse_zscg", "dense_zscg", "Zs"), ("sparse_zscg", "dense_zswg", "Wg")):
        if _s + "_real" in _ps and _d + "_real" in _ps:
            m(f"PsdfRed{_t}", f"{100 * (1 - _ps[_s + '_real']['sdf_w']['total'] / _ps[_d + '_real']['sdf_w']['total']):.1f}")
if "AreaRedBase" in macros:
    m("GainArea", f"{1 / (1 - float(macros['AreaRedBase']) / 100):.2f}")
if "PwRedBaseReal" in macros:
    m("GainPw", f"{1 / (1 - float(macros['PwRedBaseReal']) / 100):.2f}")

# hold under the crosstalk estimate at all nine corners (scripts/si_hold_all.sh)
_ha = {}
for _l in ("sparse_base", "sparse_cg", "sparse_zscg", "dense_base", "dense_zscg", "chip"):
    _f = os.path.join(ROOT, "openlane", "runs", _l + SFX, "si_hold_all.json")
    if os.path.exists(_f):
        _ha[_l] = min(json.load(open(_f)).values())     # worst of coupling factor 1 and 0
if len(_ha) == 6:
    m("SiHoldAllArr", f"{min(v for k, v in _ha.items() if k != 'chip'):+.3f}")
    m("SiHoldAllChip", f"{_ha['chip']:+.3f}")

# OpenLane's vectorless IR drop (for the chip, which has no activity-based analysis)
for _l, _t in (("chip", "Chip"), ("sparse_zscg", "SpZs")):
    _f = os.path.join(ROOT, "openlane", "runs", _l + SFX, "final", "metrics.json")
    if os.path.exists(_f):
        m(f"Ir{_t}Vl", f"{1e3 * json.load(open(_f))['design_powergrid__drop__worst']:.2f}")

with open(os.path.join(P, "numbers.tex"), "w") as f:
    f.write("% generated by scripts/paper_assets.py -- do not edit\n")
    for k in sorted(macros):
        f.write(f"\\newcommand{{\\{k}}}{{{macros[k]}}}\n")

# ---------------------------------------------------------------- tables
def fmt(v, spec):
    return format(v, spec) if v is not None else "--"

order = [("sparse_base", "2:4 sparse, baseline"), ("sparse_cg", "2:4 sparse, CG only"),
         ("sparse_zscg", "2:4 sparse, ZS+CG"), ("dense_base", "Dense, baseline"),
         ("dense_zscg", "Dense, ZS+CG"), ("dense_zswg", "Dense, ZS+CG+WG")]
order = [(l, n) for l, n in order if l in by]
L = [r"\begin{tabular}{lrrrrrr}", r"\hline",
     r"Variant & Logic area & Flops & ICGs & Setup WS & Hold WS & $f_{\max}$ \\",
     r" & ($\mu$m$^2$) & & & (ns) & (ns) & (MHz) \\", r"\hline"]
for lbl, name in order:
    r = by.get(lbl)
    if r:
        _o = ocv(lbl)
        assert _o, f"missing si_sta.json / si_hold_all.json for {lbl}"
        L.append(f"{name} & {r.get('logic_area', 0):,.0f} & {r.get('n_seq', 0):,} & {r.get('n_icg', 0)} & "
                 f"{_o[0]:+.2f} & {_o[1]:+.3f} & {1e3 / (CLK_NS - _o[0]):.0f} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "ppa.tex"), "w").write("\n".join(L) + "\n")

L = [r"\begin{tabular}{lrrrrr}", r"\hline",
     r"Variant & \multicolumn{2}{c}{Power (mW)} & \multicolumn{2}{c}{Energy (pJ/MAC)} & TOPS/W \\",
     r" & random & MLP & random & MLP & MLP \\", r"\hline"]
for lbl, name in order:
    pr, pm = pw(lbl, "rand"), pw(lbl, "real")
    e = lambda v: WIN * v * 1e-3 / (MACS_PER_CYCLE * F_HZ) * 1e12 if v else None
    t = 2 * MACS_PER_CYCLE * F_HZ / (WIN * pm * 1e-3) / 1e12 if pm else None
    L.append(f"{name} & {fmt(pr, '.2f')} & {fmt(pm, '.2f')} & {fmt(e(pr), '.2f')} & {fmt(e(pm), '.2f')} & {fmt(t, '.2f')} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "power.tex"), "w").write("\n".join(L) + "\n")

# combined area / timing / power table (short paper)
SHORT = {"sparse_base": "2:4, base", "sparse_cg": "2:4, CG", "sparse_zscg": "2:4, ZS+CG",
         "dense_base": "Dense, base", "dense_zscg": "Dense, ZS+CG", "dense_zswg": "Dense, +WG"}
L = [r"\begin{tabular}{lrrrrrrr}", r"\hline",
     r"Variant & Area & ICGs & Setup & Hold & \multicolumn{2}{c}{Power (mW)} & pJ/ \\",
     r" & (k$\mu$m$^2$) & & (ns) & (ns) & random & MLP & MAC \\", r"\hline"]
for lbl, name in order:
    r = by.get(lbl)
    if r:
        _o = ocv(lbl)
        pr, pm = pw(lbl, "rand"), pw(lbl, "real")
        em = WIN * pm * 1e-3 / (MACS_PER_CYCLE * F_HZ) * 1e12 if pm else None
        L.append(f"{SHORT[lbl]} & {r.get('logic_area', 0) / 1e3:.1f} & {r.get('n_icg', 0)} & {_o[0]:+.2f} & {_o[1]:+.3f} & "
                 f"{fmt(pr, '.2f')} & {fmt(pm, '.2f')} & {fmt(em, '.2f')} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "results.tex"), "w").write("\n".join(L) + "\n")

L = [r"\begin{tabular}{lrrrrrrrr}", r"\hline",
     r" & & & & \multicolumn{3}{c}{Warnings} & \multicolumn{2}{c}{IR drop (mV)} \\",
     r"Design & DRC & LVS & Ant. & Slew & Cap. & Fan. & Act. & Vl. \\", r"\hline"]
for lbl, name in order + [("chip", "Full chip")]:
    r = by.get(lbl)
    if r:
        p = r.get("power", {}).get("real") or {}
        ir = f"{1e3 * p['ir_drop_worst_v']:.2f}" if "ir_drop_worst_v" in p else "--"
        _mf = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "final", "metrics.json")
        vl = f"{1e3 * json.load(open(_mf))['design_powergrid__drop__worst']:.1f}" if os.path.exists(_mf) else "--"
        L.append(f"{name} & {r['drc']} & {r['lvs']} & {r['antenna']} & {r['slew']} & {r['cap']} & {r.get('fanout', '--')} & {ir} & {vl} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "signoff.tex"), "w").write("\n".join(L) + "\n")

# derate / crosstalk bound (scripts/si_sta.sh -> <run>/si_sta.json)
L = [r"\begin{tabular}{lrrrrrr}", r"\hline",
     r" & \multicolumn{4}{c}{Setup slack (ns)} & \multicolumn{2}{c}{Hold slack (ns)} \\",
     r"Design & nom. & OCV & SI & SI+OCV & OCV & SI+OCV \\", r"\hline"]
for lbl, name in order + [("chip", "Full chip")]:
    fn = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "si_sta.json")
    if not os.path.exists(fn):
        continue
    s = json.load(open(fn))
    # hold: worst over all 9 corners (si_hold_all.json); SI+OCV = worst of coupling factor 1 and 0
    fh = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "si_hold_all.json")
    h = json.load(open(fh)) if os.path.exists(fh) else None
    h_ocv = min(v for k, v in h.items() if k.endswith("_cc1")) if h else s["min_cc1_derate5"]
    h_si = min(h.values()) if h else min(s["min_cc0_derate5"], s["min_cc1_derate5"])
    L.append(f"{name} & {s['max_cc1_derate0']:+.2f} & {s['max_cc1_derate5']:+.2f} & {s['max_cc2_derate0']:+.2f} & "
             f"{s['max_cc2_derate5']:+.2f} & {h_ocv:+.3f} & {h_si:+.3f} \\\\")
L += [r"\hline", r"\end{tabular}"]
open(os.path.join(TAB, "si.tex"), "w").write("\n".join(L) + "\n")

# implementation summary of the integrated arrays and the chip (final run metrics)
IMPL = [("sparse_zscg", "2:4 sparse array"), ("dense_zscg", "Dense array"), ("chip", "Full chip (NPU)")]
cols = []
for lbl, name in IMPL:
    mf = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "final", "metrics.json")
    if os.path.exists(mf) and lbl in by:
        cols.append((name, json.load(open(mf)), by[lbl]))
if cols:
    def row(title, f):
        return title + " & " + " & ".join(f(mm, r) for _, mm, r in cols) + r" \\"
    def die(mm, r):
        b = [float(v) for v in mm["design__die__bbox"].split()]
        return f"{(b[2] - b[0]) / 1e3:.3f}$\\times${(b[3] - b[1]) / 1e3:.3f}"
    L = [r"\begin{tabular}{l" + "r" * len(cols) + "}", r"\hline",
         " & " + " & ".join(n for n, _, _ in cols) + r" \\", r"\hline",
         row("Die (mm)", die),
         row("Die area (mm$^2$)", lambda mm, r: f"{mm['design__die__area'] / 1e6:.2f}"),
         row("Logic area (mm$^2$)", lambda mm, r: f"{r['logic_area'] / 1e6:.3f}"),
         row("Core utilization", lambda mm, r: f"{100 * mm['design__instance__utilization']:.0f}\\%"),
         row("Flip-flops / ICGs", lambda mm, r: f"{r['n_seq']:,} / {r['n_icg']}"),
         row("Clock buffers", lambda mm, r: f"{mm['design__instance__count__class:clock_buffer']:,}"),
         row("Wire length (m)", lambda mm, r: f"{mm['route__wirelength'] / 1e6:.2f}"),
         row("Vias", lambda mm, r: f"{mm['route__vias']:,}"),
         row("Setup / hold WS (ns)", lambda mm, r: "{:+.2f} / {:+.2f}".format(*ocv(r["label"]))),
         r"\hline", r"\end{tabular}"]
    open(os.path.join(TAB, "impl.tex"), "w").write("\n".join(L) + "\n")

if "Dg" in EQB and "Mn" in EQB:
    g = lambda t, k: f"{EQB[t][k][0]:.2f} $\\pm$ {EQB[t][k][1]:.2f}"
    L = [r"\begin{tabular}{lcc}", r"\hline",
         r"INT8 model & Digits (64-32-10) & MNIST (784-128-10) \\",
         f" & {EQB['Dg']['seeds']} seeds, E+F = {EQB['Dg']['ep']} & "
         f"{EQB['Mn']['seeds']} seeds, E+F = {EQB['Mn']['ep']} \\\\", r"\hline"]
    for k, name in (("int8_dense", "Dense, E epochs"), ("int8_dense_equal", "Dense, E+F epochs"),
                    ("int8_sparse24_oneshot", "2:4, one-shot pruning"),
                    ("int8_sparse24_ft", "2:4, E+F (fine-tuned)")):
        L.append(f"{name} & {g('Dg', k)} & {g('Mn', k)} \\\\")
    L += [r"\hline", r"\end{tabular}"]
    open(os.path.join(TAB, "accuracy.tex"), "w").write("\n".join(L) + "\n")

if SCAL:
    L = [r"\begin{tabular}{lccc}", r"\hline",
         r"Array & 2:4 sparse ($\mu$m$^2$) & Dense ($\mu$m$^2$) & Reduction \\", r"\hline"]
    for n, sp, dn, red in SCAL:
        L.append(f"{n}$\\times${n} & {sp:,.0f} & {dn:,.0f} & {red:.1f}\\% \\\\")
    L += [r"\hline", r"\end{tabular}"]
    open(os.path.join(TAB, "scaling.tex"), "w").write("\n".join(L) + "\n")

# ---------------------------------------------------------------- figures
def box(ax, x, y, w, h, text, fc="#eef3fa", ec="#333", fs=7, lw=0.7):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.06",
                                fc=fc, ec=ec, lw=lw))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs)


def arrow(ax, x0, y0, x1, y1, lw=0.8, color="#333"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=7,
                                 lw=lw, color=color, shrinkA=0, shrinkB=0))


# Fig: array architecture
fig, ax = plt.subplots(figsize=(3.4, 3.25))
ax.set_xlim(-1.6, 9.4); ax.set_ylim(-2.85, 8.25); ax.axis("off")
C_W = "#777777"
X0, DX, Y0, DY, W, H = 2.0, 1.8, 5.45, 1.5, 1.2, 0.85
# weight-load bus (top) with one drop per column
ax.plot([X0 - 0.3, X0 + 3 * DX + W + 0.1], [7.35, 7.35], color=C_W, lw=0.9)
ax.text(X0 - 0.4, 7.35, "weights", fontsize=6, color=C_W, ha="right", va="center")
ax.text(X0 + 1.5 * DX + W / 2, 7.75, "loaded once per tile, one PE per cycle", fontsize=6,
        color=C_W, ha="center", va="center")
# input skew + zero flags, fed by the activation vector
box(ax, 0.0, 0.95, 1.45, 5.5, "Input\nskew\n+\nzero\nflags", fc="#f4f4f4", fs=6.5)
arrow(ax, -1.25, 3.7, 0.0, 3.7, color=C_SP)
ax.text(-0.65, 3.95, "$x$", fontsize=7, color=C_SP, ha="center", va="bottom")
ax.text(-0.65, 3.45, "16$\\times$\nINT8", fontsize=5.5, color=C_SP, ha="center", va="top")
for r in range(R):
    y = Y0 - r * DY
    arrow(ax, 1.45, y + 0.5, X0, y + 0.5, color=C_SP)
    for j in range(N):
        x = X0 + j * DX
        box(ax, x, y, W, H, f"PE$_{{{r},{j}}}$", fc="#dbe8f7")
        if j < N - 1:
            arrow(ax, x + W, y + 0.5, x + DX, y + 0.5, color=C_SP)
        if r < R - 1:
            arrow(ax, x + 0.4, y, x + 0.4, y - (DY - H), color=C_DN)
        if r == 0:
            ax.add_patch(FancyArrowPatch((x + 0.85, 7.35), (x + 0.85, y + H), arrowstyle="-|>",
                                         mutation_scale=6, lw=0.7, color=C_W, ls=(0, (2, 1.5)),
                                         shrinkA=0, shrinkB=0))
# partial sums leave the bottom row into the de-skew, results leave the array
box(ax, X0, -0.45, 3 * DX + W, 0.7, "Output de-skew", fc="#f4f4f4", fs=6.5)
for j in range(N):
    x = X0 + j * DX
    arrow(ax, x + 0.4, Y0 - 3 * DY, x + 0.4, 0.25, color=C_DN)
    arrow(ax, x + 0.4, -0.45, x + 0.4, -1.05, color=C_DN)
ax.text(X0 + 3 * DX + W + 0.15, -0.85, "$y$: 4$\\times$32-bit", fontsize=6, color=C_DN,
        ha="left", va="center")
# legend
ly = -1.85
for k, (c, t, dashed) in enumerate([(C_SP, "INT8 activations + zero flags (east)", False),
                                    (C_DN, "32-bit partial sums (south)", False),
                                    (C_W, "weight load", True)]):
    yy = ly - k * 0.42
    ax.add_patch(FancyArrowPatch((-1.2, yy), (-0.3, yy), arrowstyle="-|>", mutation_scale=6, lw=0.7,
                                 color=c, ls=(0, (2, 1.5)) if dashed else "-", shrinkA=0, shrinkB=0))
    ax.text(-0.15, yy, t, fontsize=6, ha="left", va="center")
fig.savefig(os.path.join(FIG, "arch.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: PE microarchitecture, sparse vs dense (same layout: activations top, adder bottom)
fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.45))
for ax, sparse in zip(axs, (True, False)):
    ax.set_xlim(-0.5, 10.6); ax.set_ylim(-1.4, 7.6); ax.axis("off")
    ax.set_title("(a) 2:4 sparse PE: 2 multipliers" if sparse else "(b) Dense PE (baseline): 4 multipliers",
                 fontsize=10.5)
    box(ax, 1.9, 6.2, 7.2, 0.95, "Activations: 4×INT8 ($a_0..a_3$)", fc="#dbe8f7", fs=9)
    if sparse:
        wtxt = "Weights\n$w_{0,1}$\n(INT8)\n$idx_{0,1}$\n(2-bit)"
        xs = [2.4, 5.7]
        for i, x in enumerate(xs):
            box(ax, x, 4.25, 2.1, 1.2, f"mux $idx_{i}$", fc="#fff3c4", fs=9)
            arrow(ax, x + 1.05, 6.2, x + 1.05, 5.4)
            box(ax, x, 2.6, 2.1, 0.9, f"× $w_{i}$", fc="#e3f1e0", fs=9.5)
            arrow(ax, x + 1.05, 4.3, x + 1.05, 3.5)
        w = 2.1
    else:
        wtxt = "Weights\n\n$w_{0..3}$\n(INT8)"
        xs = [2.0, 3.75, 5.5, 7.25]
        for i, x in enumerate(xs):
            box(ax, x, 2.6, 1.35, 0.9, f"× $w_{i}$", fc="#e3f1e0", fs=9.5)
            arrow(ax, x + 0.675, 6.2, x + 0.675, 3.5)
        w = 1.35
    box(ax, -0.4, 1.95, 1.9, 4.1, wtxt, fc="#f7e3d9", fs=8)
    arrow(ax, 1.5, 3.05, xs[0], 3.05)
    if sparse:
        arrow(ax, 1.5, 4.8, xs[0], 4.8)
    for x in xs:
        arrow(ax, x + w / 2, 2.6, x + w / 2, 1.75)
    box(ax, 1.9, 0.85, 7.2, 0.9, "Adder tree + $psum_{in}$ (32-bit)", fc="#fbe0e0", fs=9)
    box(ax, 3.7, -1.25, 3.2, 0.9, "psum register", fc="#fbe0e0", fs=9)
    arrow(ax, 5.3, 0.85, 5.3, -0.4)
    arrow(ax, 10.3, 1.3, 9.1, 1.3)
    ax.text(10.35, 1.65, "$psum_{in}$\n(north)", fontsize=8.5, ha="right")
    arrow(ax, 6.9, -0.8, 7.7, -0.8)
    ax.text(7.8, -0.8, "$psum_{out}$\n(south)", fontsize=8.5, va="center")
fig.savefig(os.path.join(FIG, "pe.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: implementation flow (OpenLane 2 steps + verification and power around it)
fig, ax = plt.subplots(figsize=(7.0, 1.8))
ax.set_xlim(0, 21); ax.set_ylim(-0.3, 5.6); ax.axis("off")
top = ["RTL\n(Verilog)", "Synthesis\n(Yosys)", "Floorplan\n+ PDN", "Placement\n+ repair", "CTS\n+ timing repair",
       "Global\nrouting"]
bot = ["Detailed\nrouting", "Antenna ECO\n(this work)", "RC\nextraction", "Checks: STA,\nDRC, LVS, IR drop",
       "GDSII"]
bw, gap = 2.9, 0.62
for i, t in enumerate(top):
    x = 0.1 + i * (bw + 0.62)
    box(ax, x, 4.0, bw, 1.3, t, fc="#dbe8f7", fs=7.5)
    if i < len(top) - 1:
        arrow(ax, x + bw, 4.65, x + bw + 0.62, 4.65)
xr = 0.1 + (len(top) - 1) * (bw + 0.62)
bw2, gap2 = 3.4, 0.7
xs2 = [xr + bw - bw2 - i * (bw2 + gap2) for i in range(len(bot))]
arrow(ax, xr + bw / 2, 4.0, xs2[0] + bw2 / 2, 3.2)
for i, (x, t) in enumerate(zip(xs2, bot)):
    box(ax, x, 1.9, bw2, 1.3, t, fc="#fff3c4" if "ECO" in t else ("#e3f1e0" if i >= 3 else "#dbe8f7"), fs=7.5)
    if i < len(bot) - 1:
        arrow(ax, x, 2.55, x - gap2, 2.55)
ax.add_patch(FancyBboxPatch((0.1, -0.25), 20.75, 1.5, boxstyle="round,pad=0.02,rounding_size=0.1",
                            fc="#f6f6f6", ec="#888", lw=0.6, ls="--"))
ax.text(10.5, 0.5, "Verification and power: golden model + RTL testbenches; gate-level and SDF simulation;\n"
        "equivalence (EQY + BMC); OpenSTA power from gate-level activity; OCV derate and crosstalk estimate",
        ha="center", va="center", fontsize=7.5)
fig.savefig(os.path.join(FIG, "flow.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: routed layouts at the same scale (scripts/render_layout.py -> build/layout/<run>.png, 1 px = 1 um)
LAYIMG = [("sparse_zscg", "(a) 2:4 sparse, ZS+CG"), ("dense_zscg", "(b) Dense, ZS+CG"),
          ("chip", "(c) Full chip (NPU)")]
imgs = []
for lbl, title in LAYIMG:
    fn = os.path.join(ROOT, "build", "layout", lbl + SFX + ".png")
    mf = os.path.join(ROOT, "openlane", "runs", lbl + SFX, "final", "metrics.json")
    if os.path.exists(fn) and os.path.exists(mf):
        bb = [float(v) for v in json.load(open(mf))["design__die__bbox"].split()]
        imgs.append((plt.imread(fn), title, bb[2] - bb[0], bb[3] - bb[1]))
if len(imgs) == 3:
    wid = [w for _, _, w, _ in imgs]
    fig, axs = plt.subplots(1, 3, figsize=(6.2, 2.55), gridspec_kw={"width_ratios": wid})
    H = max(h for *_, h in imgs)
    for ax, (im, title, w, h) in zip(axs, imgs):
        ax.imshow(im, extent=(0, w, 0, h), interpolation="lanczos")
        ax.set_xlim(0, w); ax.set_ylim(0, H)
        ax.set_title(f"{title}\n{w / 1e3:.3f} × {h / 1e3:.3f} mm", fontsize=10.5)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
    axs[0].plot([20, 220], [H - 60, H - 60], color="k", lw=1.5)
    axs[0].text(120, H - 40, "200 $\\mu$m", ha="center", fontsize=9)
    from matplotlib.patches import Patch
    cols = [("met1", "#2e86de"), ("met2", "#e74c3c"), ("met3", "#27ae60"), ("met4", "#f39c12"), ("met5", "#8e44ad")]
    fig.legend(handles=[Patch(color=c, label=n) for n, c in cols], loc="lower center", ncol=5, frameon=False,
               fontsize=9.5, bbox_to_anchor=(0.5, -0.05))
    fig.subplots_adjust(wspace=0.04)
    fig.savefig(os.path.join(FIG, "layout.pdf"), bbox_inches="tight", dpi=300); plt.close(fig)

# Fig: area breakdown
labels = [("sparse_base", "Sparse\nbase"), ("sparse_zscg", "Sparse\nZS+CG"),
          ("dense_base", "Dense\nbase"), ("dense_zscg", "Dense\nZS+CG")]
labels = [(l, n) for l, n in labels if l in by]
if labels:
    fig, ax = plt.subplots(figsize=(3.4, 1.45))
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
    ax.legend(frameon=False, fontsize=6.5, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3)
    ax.set_ylim(0, 1.15 * max(by[l]["logic_area"] / 1e3 for l, _ in labels))
    fig.savefig(os.path.join(FIG, "area.pdf"), bbox_inches="tight"); plt.close(fig)

# Fig: power breakdown, both workloads
labels = [(l, n) for l, n in [("sparse_base", "Sp\nbase"), ("sparse_cg", "Sp\nCG"), ("sparse_zscg", "Sp\nZS+CG"),
                              ("dense_base", "Dn\nbase"), ("dense_zscg", "Dn\nZS+CG"),
                              ("dense_zswg", "Dn\n+WG")] if pw(l, "rand")]
if labels:
    fig, axs = plt.subplots(1, 2, figsize=(3.5, 1.7), sharey=True)
    for ax, (wl, title) in zip(axs, (("rand", "(a) Random 2:4"), ("real", "(b) MLP layer 1"))):
        xs = list(range(len(labels)))
        c = [pw(l, wl, "clock") or 0 for l, _ in labels]
        s = [pw(l, wl, "sequential") or 0 for l, _ in labels]
        k = [pw(l, wl, "combinational") or 0 for l, _ in labels]
        ax.bar(xs, c, 0.6, color=C_CLK, label="clock")
        ax.bar(xs, s, 0.6, bottom=c, color=C_SEQ, label="sequential")
        ax.bar(xs, k, 0.6, bottom=[a + b for a, b in zip(c, s)], color=C_COMB, label="combinational")
        for x, l in zip(xs, labels):
            t = pw(l[0], wl)
            ax.text(x, t + 0.25, f"{t:.1f}", ha="center", fontsize=6.5)
        ax.set_xticks(xs); ax.set_xticklabels([n for _, n in labels], fontsize=6); ax.set_title(title, fontsize=7.5)
        ax.tick_params(axis="y", labelsize=7)
    axs[0].set_ylabel("Power (mW)", fontsize=7.5)
    h, l_ = axs[0].get_legend_handles_labels()
    fig.legend(h, l_, loc="upper center", ncol=3, frameon=False, fontsize=7, bbox_to_anchor=(0.5, 1.1))
    axs[0].set_ylim(0, 1.15 * max(max(pw(l, "rand"), pw(l, "real") or 0) for l, _ in labels))
    fig.savefig(os.path.join(FIG, "power.pdf"), bbox_inches="tight"); plt.close(fig)

# ---------------------------------------------------------------- table style
# booktabs rules and centred columns (first column left) for every generated table
for fn in glob.glob(os.path.join(TAB, "*.tex")):
    t = open(fn).read()
    t = re.sub(r"\\begin\{tabular\}\{l([lrc]*)\}", lambda mo: "\\begin{tabular}{l" + "c" * len(mo.group(1)) + "}", t)
    t = re.sub(r"(&\s*)-(\d)", r"\1$-$\2", t)          # typographic minus for negative numbers
    lines = t.rstrip("\n").split("\n")
    idx = [i for i, l in enumerate(lines) if l.strip() == r"\hline"]
    if idx:
        lines[idx[0]] = r"\toprule"
        lines[idx[-1]] = r"\bottomrule"
        for i in idx[1:-1]:
            lines[i] = r"\midrule"
    open(fn, "w").write("\n".join(lines) + "\n")

print(f"{len(macros)} macros, tables and figures written to {P}")
