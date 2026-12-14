#!/usr/bin/env python3
"""Accuracy experiment for the 2:4 sparse INT8 systolic array.

Pipeline (all numpy, no deep-learning framework needed):
  1. train a small MLP (64 -> 32 -> 10) on the scikit-learn 8x8 digits set
  2. prune every weight matrix to 2:4 (2 of every 4 consecutive inputs per output
     neuron, the exact structure the PE stores), then fine-tune with the mask fixed
  3. quantize to INT8 (symmetric, per-tensor) with integer requantization
     (bias add, multiply by a 16-bit integer M, arithmetic shift, clamp to 0..127)
     -- this is the specification for the planned post-processing stage
  4. run the INT8 2:4 network through the cycle-accurate model of the array
     (model/gen_vectors.py rtl_model), tiled onto the 4x4 array, and check the
     logits are bit-identical to a plain integer matmul
  5. report accuracy for each stage, real zero-skip statistics, and export a real
     layer tile as hex vectors for the Verilog testbench

Run:  python3 model/accuracy_experiment.py --out results/accuracy
"""
import argparse
import copy
import json
import os
import sys
import time

import numpy as np
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split

import gen_vectors as gv

R_ARR, N_ARR = 4, 4          # array geometry used for the hardware check
HID, CLASSES = 32, 10


# ----------------------------------------------------------------------------
# float model
# ----------------------------------------------------------------------------
def softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


class MLP:
    def __init__(self, rng, k_in=64, hid=HID, out=CLASSES):
        self.W1 = rng.normal(0, np.sqrt(2.0 / k_in), (k_in, hid))
        self.b1 = np.zeros(hid)
        self.W2 = rng.normal(0, np.sqrt(2.0 / hid), (hid, out))
        self.b2 = np.zeros(out)
        self.m1 = np.ones_like(self.W1)
        self.m2 = np.ones_like(self.W2)

    def logits(self, X):
        return np.maximum(X @ self.W1 + self.b1, 0) @ self.W2 + self.b2


def mask_2_4(W):
    """Keep the 2 largest-magnitude weights in each group of 4 along K (axis 0)."""
    k, n = W.shape
    assert k % 4 == 0
    g = np.abs(W).reshape(k // 4, 4, n)
    order = np.argsort(g, axis=1, kind="stable")        # ascending magnitude
    mask = np.ones_like(g)
    np.put_along_axis(mask, order[:, :2, :], 0.0, axis=1)
    return mask.reshape(k, n)


def check_2_4(W):
    nz = (W.reshape(W.shape[0] // 4, 4, W.shape[1]) != 0).sum(axis=1)
    return bool((nz <= 2).all())


def train(model, X, y, epochs, lr, rng, batch=32, wd=1e-4):
    n = len(X)
    Y = np.eye(CLASSES)[y]
    names = ["W1", "b1", "W2", "b2"]
    st = {p: [np.zeros_like(getattr(model, p)), np.zeros_like(getattr(model, p))] for p in names}
    t = 0
    for _ in range(epochs):
        perm = rng.permutation(n)
        for i in range(0, n, batch):
            ib = perm[i:i + batch]
            xb, yb = X[ib], Y[ib]
            z1 = xb @ model.W1 + model.b1
            h = np.maximum(z1, 0)
            p = softmax(h @ model.W2 + model.b2)
            dz2 = (p - yb) / len(ib)
            dz1 = (dz2 @ model.W2.T) * (z1 > 0)
            grads = {"W1": (xb.T @ dz1 + wd * model.W1) * model.m1, "b1": dz1.sum(0),
                     "W2": (h.T @ dz2 + wd * model.W2) * model.m2, "b2": dz2.sum(0)}
            t += 1
            for name in names:
                g = grads[name]
                m, v = st[name]
                m[:] = 0.9 * m + 0.1 * g
                v[:] = 0.999 * v + 0.001 * g * g
                upd = lr * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
                setattr(model, name, getattr(model, name) - upd)
            model.W1 *= model.m1
            model.W2 *= model.m2


def float_acc(model, X, y):
    return float((model.logits(X).argmax(1) == y).mean())


def prune_model(model):
    p = copy.deepcopy(model)
    p.m1, p.m2 = mask_2_4(p.W1), mask_2_4(p.W2)
    p.W1 *= p.m1
    p.W2 *= p.m2
    return p


# ----------------------------------------------------------------------------
# INT8 quantization with integer requantization
# ----------------------------------------------------------------------------
def qsym(W):
    s = np.abs(W).max() / 127.0
    return np.clip(np.round(W / s), -127, 127).astype(np.int64), s


def make_quant(model, Xcal):
    s_x = 1.0 / 127.0                       # inputs are in [0, 1] -> 0..127
    W1q, s_w1 = qsym(model.W1)
    W2q, s_w2 = qsym(model.W2)
    h = np.maximum(Xcal @ model.W1 + model.b1, 0)
    s_h = h.max() / 127.0                   # hidden activations -> 0..127
    m1 = s_x * s_w1 / s_h
    sh1 = 14 - int(np.floor(np.log2(m1)))   # puts the integer multiplier in [2^14, 2^15]
    return {
        "W1q": W1q, "W2q": W2q,
        "b1q": np.round(model.b1 / (s_x * s_w1)).astype(np.int64),
        "b2q": np.round(model.b2 / (s_h * s_w2)).astype(np.int64),
        "M1": int(round(m1 * 2 ** sh1)), "sh1": sh1,
    }


def quant_input(X):
    return np.round(X * 127.0).astype(np.int64)


def requant(acc, q):
    h = (acc * q["M1"] + (1 << (q["sh1"] - 1))) >> q["sh1"]      # arithmetic shift
    return np.clip(h, 0, 127)                                     # ReLU + saturate to int8 range


def plain_mm(A, B):
    return A.astype(np.int64) @ B.astype(np.int64)


def forward_int(q, Xq, mm1=plain_mm, mm2=plain_mm):
    acc1 = mm1(Xq, q["W1q"]) + q["b1q"]
    h = requant(acc1, q)
    acc2 = mm2(h, q["W2q"]) + q["b2q"]
    return acc1, h, acc2


def int_acc(q, Xq, y):
    return float((forward_int(q, Xq)[2].argmax(1) == y).mean())


# ----------------------------------------------------------------------------
# hardware model: tile a layer onto the R x N array
# ----------------------------------------------------------------------------
def array_matmul(A, W, stats, R=R_ARR, N=N_ARR):
    M, K = A.shape
    nout = W.shape[1]
    kt_sz = 4 * R
    kp = -(-K // kt_sz) * kt_sz
    npad = -(-nout // N) * N
    Ap = np.zeros((M, kp), dtype=np.int64)
    Ap[:, :K] = A
    Wp = np.zeros((kp, npad), dtype=np.int64)
    Wp[:K, :nout] = W
    out = np.zeros((M, npad), dtype=np.int64)
    sched = list(range(M))
    for kt in range(0, kp, kt_sz):
        for nt in range(0, npad, N):
            vals, idx = gv.compress(Wp[kt:kt + kt_sz, nt:nt + N])
            outs, active, _, _ = gv.rtl_model(vals, idx, Ap[:, kt:kt + kt_sz], R, N, sched)
            out[:, nt:nt + N] += np.array(outs, dtype=np.int64)
            stats["active"] += active
            stats["slots"] += M * R * min(N, nout - nt) * 2       # padded columns excluded
    return out[:, :nout]


def export_real_vectors(outdir, q, Xq, M=64, kt=32, nt=0):
    """One real layer-1 tile (16 inputs x 4 neurons, 64 test images) as testbench vectors."""
    os.makedirs(outdir, exist_ok=True)
    wt = q["W1q"][kt:kt + 16, nt:nt + 4]
    x = Xq[:M, kt:kt + 16]
    vals, idx = gv.compress(wt)
    sched = gv.build_schedule(M, 16, 2)          # same gaps the testbench uses by default
    outs, active, _, _ = gv.rtl_model(vals, idx, x, 4, 4, sched)
    y = x.astype(np.int64) @ wt.astype(np.int64)
    assert np.array_equal(np.array(outs, dtype=np.int64), y)
    with open(os.path.join(outdir, "weights.hex"), "w") as f:
        for r in range(4):
            for j in range(4):
                f.write("%05x\n" % gv.pack_weight(vals[r, j], idx[r, j]))
    with open(os.path.join(outdir, "weights_dense.hex"), "w") as f:
        for r in range(4):
            for j in range(4):
                word = 0
                for i in range(4):
                    word |= (int(wt[4 * r + i, j]) & 0xFF) << (8 * i)
                f.write("%08x\n" % word)
    with open(os.path.join(outdir, "x.hex"), "w") as f:
        for m in range(M):
            f.write(gv.pack_x_row(x[m], 4) + "\n")
    with open(os.path.join(outdir, "y.hex"), "w") as f:
        for m in range(M):
            f.write(gv.pack_y_row(y[m]) + "\n")
    with open(os.path.join(outdir, "stats.hex"), "w") as f:
        f.write("%08x\n" % active)
    return active, M * 4 * 4 * 2


# ----------------------------------------------------------------------------
# one full run
# ----------------------------------------------------------------------------
def run_seed(seed, args, outdir):
    rng = np.random.default_rng(seed)
    X, y = load_digits(return_X_y=True)
    X = X / 16.0
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=seed, stratify=y)
    Xq_te = quant_input(Xte)

    dense = MLP(rng)
    train(dense, Xtr, ytr, args.epochs, 3e-3, rng)
    res = {"seed": seed}
    res["float_dense"] = float_acc(dense, Xte, yte)
    res["int8_dense"] = int_acc(make_quant(dense, Xtr), Xq_te, yte)

    oneshot = prune_model(dense)
    assert check_2_4(oneshot.W1) and check_2_4(oneshot.W2)
    res["float_24_oneshot"] = float_acc(oneshot, Xte, yte)
    res["int8_24_oneshot"] = int_acc(make_quant(oneshot, Xtr), Xq_te, yte)

    tuned = copy.deepcopy(oneshot)
    train(tuned, Xtr, ytr, args.ft_epochs, 1e-3, rng)
    assert check_2_4(tuned.W1) and check_2_4(tuned.W2)
    res["float_24_finetuned"] = float_acc(tuned, Xte, yte)
    q = make_quant(tuned, Xtr)
    assert check_2_4(q["W1q"]) and check_2_4(q["W2q"])
    res["int8_24_finetuned"] = int_acc(q, Xq_te, yte)
    res["weights_nonzero_frac"] = float(((q["W1q"] != 0).sum() + (q["W2q"] != 0).sum())
                                        / (q["W1q"].size + q["W2q"].size))

    # hardware-equivalence check on the cycle-accurate array model
    t0 = time.time()
    st1, st2 = {"active": 0, "slots": 0}, {"active": 0, "slots": 0}
    acc1_h, h_h, acc2_h = forward_int(q, Xq_te,
                                      mm1=lambda A, B: array_matmul(A, B, st1),
                                      mm2=lambda A, B: array_matmul(A, B, st2))
    acc1_g, h_g, acc2_g = forward_int(q, Xq_te)
    res["hw_bit_exact"] = bool(np.array_equal(acc1_h, acc1_g) and np.array_equal(h_h, h_g)
                               and np.array_equal(acc2_h, acc2_g))
    res["hw_accuracy"] = float((acc2_h.argmax(1) == yte).mean())
    res["hw_seconds"] = round(time.time() - t0, 1)
    res["layer1_nonzero_mac_frac"] = st1["active"] / st1["slots"]
    res["layer2_nonzero_mac_frac"] = st2["active"] / st2["slots"]
    res["layer1_input_zero_frac"] = float((Xq_te == 0).mean())
    res["hidden_zero_frac"] = float((h_g == 0).mean())
    tot_a, tot_s = st1["active"] + st2["active"], st1["slots"] + st2["slots"]
    res["overall_nonzero_mac_frac"] = tot_a / tot_s

    if seed == args.seeds_start:
        a, s = export_real_vectors(os.path.join(outdir, "real_vectors"), q, Xq_te)
        res["exported_tile_active"] = a
        res["exported_tile_slots"] = s
        np.savez(os.path.join(outdir, "quantized_model_seed%d.npz" % seed),
                 W1q=q["W1q"], W2q=q["W2q"], b1q=q["b1q"], b2q=q["b2q"],
                 M1=q["M1"], sh1=q["sh1"])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--seeds-start", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--ft-epochs", type=int, default=40)
    ap.add_argument("--out", default="results/accuracy")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    runs = []
    for s in range(args.seeds_start, args.seeds_start + args.seeds):
        r = run_seed(s, args, args.out)
        runs.append(r)
        print("seed %d | float %.3f | 2:4 tuned float %.3f | int8 dense %.3f | int8 2:4 tuned %.3f | "
              "hw exact %s (%.3f) | non-zero MACs %.1f%% | %.0fs"
              % (s, r["float_dense"], r["float_24_finetuned"], r["int8_dense"],
                 r["int8_24_finetuned"], r["hw_bit_exact"], r["hw_accuracy"],
                 100 * r["overall_nonzero_mac_frac"], r["hw_seconds"]), flush=True)

    def ms(key):
        v = np.array([r[key] for r in runs])
        return 100 * v.mean(), 100 * v.std()

    rows = [("Float, dense", "float_dense"),
            ("Float, 2:4 one-shot (no fine-tune)", "float_24_oneshot"),
            ("Float, 2:4 fine-tuned", "float_24_finetuned"),
            ("INT8, dense", "int8_dense"),
            ("INT8, 2:4 one-shot (no fine-tune)", "int8_24_oneshot"),
            ("INT8, 2:4 fine-tuned (what the chip computes)", "int8_24_finetuned"),
            ("INT8, 2:4 through the array model", "hw_accuracy")]
    lines = ["| Model | Test accuracy, mean +- std over %d seeds |" % len(runs), "|---|---|"]
    for name, key in rows:
        m, s = ms(key)
        lines.append("| %s | %.2f%% +- %.2f |" % (name, m, s))
    lines.append("")
    lines.append("Array model bit-exact with plain integer matmul on every seed: %s"
                 % all(r["hw_bit_exact"] for r in runs))
    for key, label in [("layer1_input_zero_frac", "layer-1 input zeros (pixels)"),
                       ("hidden_zero_frac", "hidden activation zeros (after ReLU)"),
                       ("layer1_nonzero_mac_frac", "layer-1 non-zero MAC slots"),
                       ("layer2_nonzero_mac_frac", "layer-2 non-zero MAC slots"),
                       ("overall_nonzero_mac_frac", "overall non-zero MAC slots"),
                       ("weights_nonzero_frac", "non-zero weights after INT8 quantization")]:
        m, s = ms(key)
        lines.append("- %s: %.1f%% +- %.1f" % (label, m, s))
    text = "\n".join(lines)
    print("\n" + text)
    with open(os.path.join(args.out, "summary.md"), "w") as f:
        f.write(text + "\n")
    with open(os.path.join(args.out, "runs.json"), "w") as f:
        json.dump(runs, f, indent=1)
    return 0 if all(r["hw_bit_exact"] for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
