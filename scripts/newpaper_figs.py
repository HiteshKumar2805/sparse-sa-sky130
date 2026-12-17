#!/usr/bin/env python3
"""Extra figures for paper/newpaper.tex (the single-design paper).

figs/chip.pdf   block diagram of chip_top (rtl/chip_top.v, rtl/spi_slave.v, rtl/npu_top.v,
                rtl/postproc.v): SPI slave -> host bus -> NPU core (registers, weight/bias
                registers, X/Y buffers, controller, 2:4 array, post-processing).
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG = os.path.join(ROOT, "paper", "figs")
plt.rcParams.update({"font.family": "serif", "font.serif": ["STIXGeneral"], "mathtext.fontset": "stix",
                     "font.size": 8, "pdf.fonttype": 42})


def box(ax, x, y, w, h, text, fc="#eef3fa", ec="#333", fs=7.5, lw=0.7, ls="-", weight="normal"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=ec, lw=lw, ls=ls))
    if text:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, weight=weight)


def arrow(ax, x0, y0, x1, y1, color="#333", lw=0.9, both=False):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="<|-|>" if both else "-|>",
                                 mutation_scale=7, lw=lw, color=color, shrinkA=0, shrinkB=0))


fig, ax = plt.subplots(figsize=(7.0, 2.75))
ax.set_xlim(0, 30); ax.set_ylim(0, 11); ax.axis("off")
MONO = dict(fontsize=7, va="center", family="monospace")

# pins and reset
for i, p in enumerate(["sck", "cs_n", "mosi", "miso"]):
    y = 8.4 - i * 0.8
    ax.text(0.0, y, p, **MONO)
    if p == "miso":
        arrow(ax, 2.5, y, 1.25, y)
    else:
        arrow(ax, 1.25, y, 2.5, y)
ax.text(0.0, 3.5, "clk, rst_n", **MONO)
box(ax, 0.0, 1.0, 4.3, 1.8, "Reset\nsynchronizer", fc="#f2f2f2", fs=7.5)
arrow(ax, 1.3, 3.1, 1.3, 2.8)

# SPI slave and host bus
box(ax, 2.5, 5.0, 3.9, 4.4, "SPI slave\n(mode 0)\n56-SCK\nframes:\ncmd, addr,\ndata", fc="#fff3c4", fs=7.2)
arrow(ax, 6.4, 7.2, 8.0, 7.2, both=True)
ax.text(7.2, 6.85, "host\nbus\n16 b A\n32 b D", fontsize=6.0, ha="center", va="top")

# NPU core frame
box(ax, 8.0, 0.2, 21.9, 10.6, "", fc="#fbfbfb", ec="#666", ls="--", lw=0.8)
ax.text(29.6, 0.6, "NPU core", fontsize=8, ha="right", weight="bold")

box(ax, 8.5, 7.4, 5.3, 2.9, "Registers\nCTRL, STATUS, M,\nMULT, CFG, CYCLES", fc="#dbe8f7", fs=7.3)
box(ax, 8.5, 4.0, 5.3, 2.9, "Weight registers\n16 × 20 b\nBias registers\n4 × 32 b", fc="#f7e3d9", fs=7.3)
box(ax, 8.5, 0.7, 5.3, 2.8, "Controller FSM\nIDLE, LOADW,\nSTREAM, DRAIN,\nDONE", fc="#e8e8f4", fs=7.3)
arrow(ax, 8.0, 8.85, 8.5, 8.85); arrow(ax, 8.0, 5.45, 8.5, 5.45)

box(ax, 14.6, 7.4, 4.8, 2.9, "X buffer\n16 beats × 128 b", fc="#dbe8f7", fs=7.3)
box(ax, 14.6, 2.3, 7.4, 4.1, "2:4 sparse systolic array\n4×4 PEs, INT8 × INT8,\n32 b accumulation,\nzero-skip clock gating",
    fc="#e3f1e0", fs=7.5)
arrow(ax, 17.0, 7.4, 17.0, 6.4)
ax.text(17.2, 6.9, "16 × INT8 + zero flags", fontsize=6.0, va="center", ha="left")
arrow(ax, 13.8, 4.6, 14.6, 4.6)
ax.text(14.2, 5.0, "load", fontsize=6.0, ha="center")
arrow(ax, 13.8, 1.5, 18.3, 1.5); arrow(ax, 18.3, 1.5, 18.3, 2.3)
ax.text(16.0, 1.1, "control, valid", fontsize=6.3, ha="center")

box(ax, 22.9, 2.3, 2.5, 4.1, "+ Y\n(accum.\nmode)", fc="#f2f2f2", fs=7)
arrow(ax, 22.0, 4.35, 22.9, 4.35)
box(ax, 26.0, 2.3, 3.6, 4.1, "Post-proc.\n(4 stages)\nbias, × mult,\nround, shift,\nsat. / ReLU",
    fc="#fbe0e0", fs=6.8)
arrow(ax, 25.4, 4.35, 26.0, 4.35)
box(ax, 20.4, 7.4, 9.2, 2.9, "Y buffer\n16 beats × 4 lanes × 32 b", fc="#dbe8f7", fs=7.3)
arrow(ax, 27.8, 6.4, 27.8, 7.4)
arrow(ax, 24.15, 7.4, 24.15, 6.4)
ax.text(24.35, 6.9, "prior sums", fontsize=6.0, ha="left", va="center")

fig.savefig(os.path.join(FIG, "chip.pdf"), bbox_inches="tight")
plt.close(fig)
print("-> paper/figs/chip.pdf")
