#!/usr/bin/env python3
"""Test vectors for rtl/postproc.v.

Three groups of beats (N = 4 lanes per beat):
  A  layer-1 accumulators of the real quantized network (requantize + ReLU)
  B  layer-2 accumulators of the real network (raw mode)
  C  random and boundary cases: every combination of raw / relu, random mult and shift,
     results aimed at the saturation edges, with the configuration changing every beat

Two independent Python references are compared before any file is written:
  spec_lane  - the arithmetic definition (big integers)
  rtl_lane   - a model of the RTL's exact stage-by-stage arithmetic (split multiplier,
               49-bit datapath, bit-level saturation tests, 32-bit wrap)
Groups A and B are additionally cross-checked against accuracy_experiment.py.

Files written to --out (all hex, lane j in bits [32j +: 32]):
  in.hex    one beat per line, 128 bits   accumulators from the array
  bias.hex  one beat per line, 128 bits
  cfg.hex   one beat per line, 24 bits    {relu[23], raw[22], shift[21:16], mult[15:0]}
  exp.hex   one beat per line, 128 bits   expected lane words
  gap.hex   one beat per line, 1 digit    idle cycles (with garbage inputs) before the beat
"""
import argparse
import os
import sys

import numpy as np

try:
    import accuracy_experiment as ae
except ImportError:
    ae = None

N = 4
PW, PL_W = 49, 41
SH_MAX = 40


def wrap32(v):
    return ((int(v) + 2 ** 31) % 2 ** 32) - 2 ** 31


def spec_lane(acc, bias, mult, shift, relu, raw):
    s = acc + bias
    assert -2 ** 31 <= s < 2 ** 31, "acc + bias must fit in int32"
    if raw:
        return s & 0xFFFFFFFF
    rnd = (1 << (shift - 1)) if shift > 0 else 0
    v = (s * mult + rnd) >> shift            # Python >> on ints is an arithmetic shift
    v = max(0 if relu else -128, min(127, v))
    return v & 0xFFFFFFFF


def fits(v, bits):
    return -(1 << (bits - 1)) <= v < (1 << (bits - 1))


def rtl_lane(acc, bias, mult, shift, relu, raw):
    """Mirror of rtl/postproc.v, one lane."""
    a1 = wrap32(acc + bias)                                   # S1
    m = 1 if raw else mult
    sh = 0 if raw else shift
    pl = a1 * (m & 0xFF)                                      # S2
    ph = a1 * (m >> 8)
    assert fits(pl, PL_W) and fits(ph, PL_W)
    rnd = 0 if sh == 0 else (1 << (sh - 1))                   # S3
    ps = pl + (ph << 8) + rnd
    assert fits(ps, PW) and fits(ph << 8, PW)
    shifted = ps >> sh                                        # S4
    neg = shifted < 0
    hi = shifted >> 7                                         # bits [PW-2:7] as a signed number
    pos_ovf = (not neg) and hi != 0
    neg_ovf = neg and hi != -1
    q_relu = 0 if neg else (0x7F if pos_ovf else shifted & 0xFF)
    q_sgn = 0x7F if pos_ovf else (0x80 if neg_ovf else shifted & 0xFF)
    q8 = q_relu if relu else q_sgn
    if raw:
        return shifted & 0xFFFFFFFF
    return (q8 - 256 if q8 & 0x80 else q8) & 0xFFFFFFFF


def pack_lanes(vals):
    return "".join("%08x" % (int(v) & 0xFFFFFFFF) for v in reversed(vals))


def cfg_word(mult, shift, raw, relu):
    return (relu << 23) | (raw << 22) | (shift << 16) | mult


def real_beats(npz_path, samples_a, samples_b):
    from sklearn.datasets import load_digits
    from sklearn.model_selection import train_test_split
    d = np.load(npz_path)
    q = {k: d[k] for k in ("W1q", "W2q", "b1q", "b2q")}
    q["M1"], q["sh1"] = int(d["M1"]), int(d["sh1"])
    X, y = load_digits(return_X_y=True)
    _, Xte, _, _ = train_test_split(X / 16.0, y, test_size=0.25, random_state=0, stratify=y)
    Xq = ae.quant_input(Xte)
    acc1_nb = Xq @ q["W1q"]
    acc1, h, acc2 = ae.forward_int(q, Xq)
    beats = []
    for s in range(samples_a):                        # group A
        for t in range(q["W1q"].shape[1] // N):
            beats.append(dict(acc=acc1_nb[s, N * t:N * t + N].tolist(),
                              bias=q["b1q"][N * t:N * t + N].tolist(),
                              mult=q["M1"], shift=q["sh1"], relu=1, raw=0,
                              ref=h[s, N * t:N * t + N].tolist()))
    w2 = np.zeros((q["W2q"].shape[0], 12), dtype=np.int64)
    w2[:, :10] = q["W2q"]
    b2 = np.zeros(12, dtype=np.int64)
    b2[:10] = q["b2q"]
    acc2_nb = h @ w2
    for s in range(samples_b):                        # group B
        for t in range(3):
            beats.append(dict(acc=acc2_nb[s, N * t:N * t + N].tolist(),
                              bias=b2[N * t:N * t + N].tolist(),
                              mult=q["M1"], shift=q["sh1"], relu=0, raw=1,
                              ref=(acc2_nb[s, N * t:N * t + N] + b2[N * t:N * t + N]).tolist()))
    return beats


def random_beats(count, rng):
    beats = []
    for _ in range(count):
        raw = int(rng.random() < 0.15)
        relu = int(rng.random() < 0.7)
        mult = 0 if rng.random() < 0.04 else int(rng.integers(1, 65536))
        shift = int(rng.integers(0, SH_MAX + 1))
        bias = [int(v) for v in rng.integers(-2 ** 20, 2 ** 20, size=N)]
        acc = []
        for j in range(N):
            kind = rng.random()
            if kind < 0.4 and mult > 0 and not raw:      # aim near the saturation edges
                target = int(rng.integers(-200, 201))
                s = int(round(target * (1 << shift) / mult)) + int(rng.integers(-2, 3))
            elif kind < 0.7:
                s = int(rng.integers(-2 ** 12, 2 ** 12))
            elif kind < 0.9:
                s = int(rng.integers(-2 ** 30, 2 ** 30))
            else:
                s = int(rng.choice([-1, 1])) * (2 ** 31 - 2 ** 20 - 1)
            lim = 2 ** 31 - 2 ** 20 - 1
            s = max(-lim, min(lim, s))
            acc.append(s - bias[j])
        beats.append(dict(acc=acc, bias=bias, mult=mult, shift=shift, relu=relu, raw=raw))
    return beats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="build/pp")
    ap.add_argument("--npz", default="results/accuracy/quantized_model_seed0.npz")
    ap.add_argument("--random", type=int, default=600)
    ap.add_argument("--samples-a", type=int, default=40)
    ap.add_argument("--samples-b", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    beats = []
    if ae is not None and os.path.exists(args.npz):
        beats += real_beats(args.npz, args.samples_a, args.samples_b)
        print("groups A and B: %d beats from the real quantized network" % len(beats))
    else:
        print("note: %s or scikit-learn missing, groups A and B skipped" % args.npz)
    n_real = len(beats)
    beats += random_beats(args.random, rng)

    gaps = [int(g) for g in rng.choice([0, 1, 2], p=[0.6, 0.25, 0.15], size=len(beats))]
    rows = {"in": [], "bias": [], "cfg": [], "exp": [], "gap": []}
    for i, b in enumerate(beats):
        exp = [spec_lane(a, c, b["mult"], b["shift"], b["relu"], b["raw"])
               for a, c in zip(b["acc"], b["bias"])]
        mod = [rtl_lane(a, c, b["mult"], b["shift"], b["relu"], b["raw"])
               for a, c in zip(b["acc"], b["bias"])]
        if exp != mod:
            print("MODEL MISMATCH at beat %d: spec %s, rtl-model %s, beat %s" % (i, exp, mod, b),
                  file=sys.stderr)
            return 1
        if "ref" in b:                                   # cross-check against the numpy pipeline
            ref = [int(v) & 0xFFFFFFFF for v in b["ref"]]
            if ref != exp:
                print("MISMATCH against accuracy_experiment at beat %d: %s vs %s" % (i, ref, exp),
                      file=sys.stderr)
                return 1
        rows["in"].append(pack_lanes(b["acc"]))
        rows["bias"].append(pack_lanes(b["bias"]))
        rows["cfg"].append("%06x" % cfg_word(b["mult"], b["shift"], b["raw"], b["relu"]))
        rows["exp"].append(pack_lanes(exp))
        rows["gap"].append("%x" % gaps[i])

    os.makedirs(args.out, exist_ok=True)
    for name, lines in rows.items():
        with open(os.path.join(args.out, name + ".hex"), "w") as f:
            f.write("\n".join(lines) + "\n")

    sat_hi = sum(1 for b, e in zip(beats, rows["exp"]) if not b["raw"] and "0000007f" in e)
    sat_lo = sum(1 for b, e in zip(beats, rows["exp"]) if not b["raw"] and not b["relu"] and "ffffff80" in e)
    print("%d beats (%d real, %d random) | raw %d | saturated-high lanes seen in %d beats, "
          "saturated-low (signed mode) in %d" % (len(beats), n_real, len(beats) - n_real,
                                                 sum(b["raw"] for b in beats), sat_hi, sat_lo))
    print("spec, RTL-arithmetic model and numpy pipeline agree on every beat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
