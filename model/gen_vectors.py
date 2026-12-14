#!/usr/bin/env python3
"""Golden model, cycle-accurate dataflow model and test-vector generator for the
2:4 structured-sparse, weight-stationary INT8 systolic array.

Array geometry
  R rows x N columns of PEs.  One PE row handles one group of 4 consecutive
  K-elements (K = 4*R).  Column j produces output column j (Y = X @ W).
  Each PE stores the two surviving weights of its 2:4 group plus their 2-bit
  positions, and multiplies the two matching activations.

Outputs written to --out:
  weights.hex  R*N lines, 20-bit word {idx1[1:0], idx0[1:0], val1[7:0], val0[7:0]}
  weights_dense.hex  R*N lines, 32-bit word {w3,w2,w1,w0}: the same pruned weights stored
               densely, zeros included, for the dense baseline (same y.hex expected)
  x.hex        M lines, R*32 bits (group r in bits [32r +: 32], element 0 in low byte)
  y.hex        M lines, N*32 bits (column j in bits [32j +: 32], int32)
  stats.hex    1 line, expected number of non-zero products (zero-skip statistic)
"""
import argparse
import os
import sys

import numpy as np


def wrap32(v):
    return ((int(v) + 2**31) % 2**32) - 2**31


def prune_2_4(w):
    """Keep the 2 largest-magnitude weights in every group of 4 rows, per column."""
    k, n = w.shape
    assert k % 4 == 0
    out = np.zeros_like(w)
    for g in range(k // 4):
        for j in range(n):
            grp = w[4 * g:4 * g + 4, j].astype(int)
            keep = sorted(np.argsort(-np.abs(grp), kind="stable")[:2])
            for i in keep:
                out[4 * g + i, j] = grp[i]
    return out


def compress(wp):
    """Return vals (R,N,2) int8 and idx (R,N,2) with idx0 < idx1 for every group."""
    k, n = wp.shape
    r_cnt = k // 4
    vals = np.zeros((r_cnt, n, 2), dtype=np.int64)
    idx = np.zeros((r_cnt, n, 2), dtype=np.int64)
    for r in range(r_cnt):
        for j in range(n):
            grp = wp[4 * r:4 * r + 4, j]
            pos = [i for i in range(4) if grp[i] != 0]
            for i in range(4):          # pad so exactly two distinct positions are stored
                if len(pos) >= 2:
                    break
                if i not in pos:
                    pos.append(i)
            pos = sorted(pos[:2])
            for s, i in enumerate(pos):
                vals[r, j, s] = grp[i]
                idx[r, j, s] = i
    return vals, idx


def pack_weight(v, ix):
    return ((int(ix[1]) & 3) << 18) | ((int(ix[0]) & 3) << 16) | \
           ((int(v[1]) & 0xFF) << 8) | (int(v[0]) & 0xFF)


def pack_x_row(x_row, r_cnt):
    groups = []
    for r in range(r_cnt):
        word = 0
        for i in range(4):
            word |= (int(x_row[4 * r + i]) & 0xFF) << (8 * i)
        groups.append("%08x" % word)
    return "".join(reversed(groups))


def pack_y_row(y_row):
    return "".join("%08x" % (int(v) & 0xFFFFFFFF) for v in reversed(list(y_row)))


def build_schedule(m_cnt, gap_every, gap_len):
    """Per-cycle injection schedule: vector index, or None for an idle cycle."""
    sched = []
    for m in range(m_cnt):
        if m > 0 and gap_every > 0 and m % gap_every == 0:
            sched += [None] * gap_len
        sched.append(m)
    return sched


def rtl_model(vals, idx, x, r_cnt, n_cnt, sched):
    """Cycle-accurate model of the RTL: input skew, PE grid, output de-skew."""
    zero4 = np.zeros(4, dtype=np.int64)
    a_out = np.zeros((r_cnt, n_cnt, 4), dtype=np.int64)
    v_out = np.zeros((r_cnt, n_cnt), dtype=bool)
    ps_out = np.zeros((r_cnt, n_cnt), dtype=np.int64)
    skew = [[(False, zero4)] * r for r in range(r_cnt)]
    vdel = [False] * max(n_cnt - 1, 0)
    ddel = [[0] * (n_cnt - 1 - j) for j in range(n_cnt)]
    outs, active = [], 0
    first_in = first_out = None
    n_valid = sum(1 for s in sched if s is not None)
    t = 0
    while len(outs) < n_valid and t < len(sched) + r_cnt + n_cnt + 10:
        m = sched[t] if t < len(sched) else None
        if m is not None and first_in is None:
            first_in = t
        cur, row_v, row_a = [], [], []
        for r in range(r_cnt):
            cv = m is not None
            ca = x[m, 4 * r:4 * r + 4].astype(np.int64) if cv else zero4
            cur.append((cv, ca))
            if r == 0:
                row_v.append(cv)
                row_a.append(ca)
            else:
                v, a = skew[r][-1]
                row_v.append(v)
                row_a.append(a)

        n_a, n_v, n_ps = a_out.copy(), v_out.copy(), ps_out.copy()
        for r in range(r_cnt):
            for j in range(n_cnt):
                v_in = row_v[r] if j == 0 else v_out[r, j - 1]
                a_in = row_a[r] if j == 0 else a_out[r, j - 1]
                p_in = 0 if r == 0 else int(ps_out[r - 1, j])
                n_v[r, j] = v_in
                if v_in:
                    n_a[r, j] = a_in
                    acc = p_in
                    for s in range(2):
                        xa = int(a_in[idx[r, j, s]])
                        w = int(vals[r, j, s])
                        if xa != 0 and w != 0:
                            active += 1
                        acc += xa * w
                    n_ps[r, j] = wrap32(acc)

        bot_v = [bool(v_out[r_cnt - 1, j]) for j in range(n_cnt)]
        bot_d = [int(ps_out[r_cnt - 1, j]) for j in range(n_cnt)]
        y_v = vdel[-1] if n_cnt > 1 else bot_v[0]
        y_d = [ddel[j][-1] if (n_cnt - 1 - j) > 0 else bot_d[j] for j in range(n_cnt)]
        if y_v:
            if first_out is None:
                first_out = t
            outs.append(y_d)

        if n_cnt > 1:
            vdel = [bot_v[0]] + vdel[:-1]
        for j in range(n_cnt):
            if n_cnt - 1 - j > 0:
                ddel[j] = [bot_d[j]] + ddel[j][:-1]
        for r in range(1, r_cnt):
            skew[r] = [cur[r]] + skew[r][:-1]
        a_out, v_out, ps_out = n_a, n_v, n_ps
        t += 1
    return outs, active, first_in, first_out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--R", type=int, default=4, help="PE rows (K = 4*R)")
    ap.add_argument("--N", type=int, default=4, help="PE columns")
    ap.add_argument("--M", type=int, default=64, help="number of input vectors")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--act-zero", type=float, default=0.5,
                    help="fraction of activations forced to zero (post-ReLU like)")
    ap.add_argument("--gap-every", type=int, default=16)
    ap.add_argument("--gap-len", type=int, default=2)
    ap.add_argument("--out", default="build")
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    r_cnt, n_cnt, m_cnt = args.R, args.N, args.M
    k = 4 * r_cnt

    w_dense = rng.integers(-128, 128, size=(k, n_cnt))
    w_sparse = prune_2_4(w_dense)
    vals, idx = compress(w_sparse)

    x = rng.integers(-128, 128, size=(m_cnt, k))
    x[rng.random(x.shape) < args.act_zero] = 0
    if m_cnt >= 1:
        x[0, :] = -128          # extreme-value corner cases
    if m_cnt >= 2:
        x[1, :] = 127

    y = x.astype(np.int64) @ w_sparse.astype(np.int64)
    assert np.abs(y).max() < 2**31, "accumulator would overflow int32"

    # expected non-zero product count (what the zero-skip logic can save)
    exp_active = 0
    for m in range(m_cnt):
        for r in range(r_cnt):
            for j in range(n_cnt):
                for s in range(2):
                    if x[m, 4 * r + idx[r, j, s]] != 0 and vals[r, j, s] != 0:
                        exp_active += 1
    slots = m_cnt * r_cnt * n_cnt * 2

    # dataflow model check
    sched = build_schedule(m_cnt, args.gap_every, args.gap_len)
    outs, active, first_in, first_out = rtl_model(vals, idx, x, r_cnt, n_cnt, sched)
    ok = True
    if len(outs) != m_cnt or not np.array_equal(np.array(outs, dtype=np.int64), y):
        print("MODEL FAIL: outputs differ from golden", file=sys.stderr)
        ok = False
    if first_out - first_in != r_cnt + n_cnt - 1:
        print("MODEL FAIL: latency %d, expected %d" % (first_out - first_in, r_cnt + n_cnt - 1),
              file=sys.stderr)
        ok = False
    if active != exp_active:
        print("MODEL FAIL: active count %d != %d" % (active, exp_active), file=sys.stderr)
        ok = False

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "weights.hex"), "w") as f:
        for r in range(r_cnt):
            for j in range(n_cnt):
                f.write("%05x\n" % pack_weight(vals[r, j], idx[r, j]))
    # same pruned weights stored densely (zeros included) for the dense baseline
    with open(os.path.join(args.out, "weights_dense.hex"), "w") as f:
        for r in range(r_cnt):
            for j in range(n_cnt):
                word = 0
                for i in range(4):
                    word |= (int(w_sparse[4 * r + i, j]) & 0xFF) << (8 * i)
                f.write("%08x\n" % word)
    with open(os.path.join(args.out, "x.hex"), "w") as f:
        for m in range(m_cnt):
            f.write(pack_x_row(x[m], r_cnt) + "\n")
    with open(os.path.join(args.out, "y.hex"), "w") as f:
        for m in range(m_cnt):
            f.write(pack_y_row(y[m]) + "\n")
    with open(os.path.join(args.out, "stats.hex"), "w") as f:
        f.write("%08x\n" % exp_active)

    print("R=%d N=%d K=%d M=%d | latency=%d cycles | non-zero products %d of %d slots (%.1f%% skippable)"
          % (r_cnt, n_cnt, k, m_cnt, first_out - first_in, exp_active, slots,
             100.0 * (slots - exp_active) / slots))
    print("dataflow model: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
