#!/usr/bin/env python3
"""End-to-end AI inference on the NPU: the 2:4 sparse INT8 digits MLP (64-32-10) runs on
npu_top (RTL, or any netlist with the same ports) for the whole test set.

usage: python3 model/infer_chip.py [--dataset digits|mnist] [--images N] [--jobs J] [--out DIR]
       digits: 64-32-10 MLP, results/accuracy (needs scikit-learn for the dataset)
       mnist:  784-128-10 MLP, results/mnist (model/mnist_experiment.py, data/mnist)
       --jobs splits the images into J simulations that run in parallel

Closed loop, nothing precomputed:
  layer 1  the host program (weights, bias, requant config, inputs) for every batch of 16
           images is run on the NPU; the hidden activations are read back from its Y buffer
  layer 2  is built from the NPU's own layer-1 outputs and run the same way; the logits
           are read back and the host takes the argmax
Each layer with K inputs runs as K/16 accumulate passes per group of 4 outputs (CFG.acc).
The results are compared bit-exactly with the integer reference, and the NPU's own cycle
counter (CYCLES register) gives the compute time. Host traffic is counted for the SPI cost.
Writes results/inference/summary.json and summary.md.
"""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "model"))
import gen_vectors as gv                                            # noqa: E402

DEPTH = 16          # NPU buffer depth = images per batch (chip_top DEPTH)
CLK_MHZ = 40.0
SPI_CLK_PER_WORD = 56 * 12      # one 32-bit SPI frame: 56 SCK, SCK = clk/12
RTL = ["rtl/cg_cells.v", "rtl/sparse_pe.v", "rtl/sparse_array.v", "rtl/sparse_sa_top.v",
       "rtl/postproc.v", "rtl/npu_top.v", "tb/tb_npu_prog.v"]


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


class Prog:
    def __init__(self):
        self.lines = []
        self.reads = []          # (batch, beat, col) for every read, in order

    def w(self, addr, data):
        self.lines.append(f"0 {addr:04x} {data & 0xFFFFFFFF:08x}")

    def run(self):
        self.lines.append("1 0000 00000000")

    def r(self, addr, tag):
        self.lines.append(f"2 {addr:04x} 00000000")
        self.reads.append(tag)


def layer_prog(A, W, bias, requant, mult=0, shift=0):
    """Host program for one layer: A [images, K] int8 inputs, W [K, nout] 2:4 weights."""
    nimg, K = A.shape
    nout = W.shape[1]
    kp, npad = -(-K // 16) * 16, -(-nout // 4) * 4
    Ap = np.zeros((nimg, kp), dtype=np.int64); Ap[:, :K] = A
    Wp = np.zeros((kp, npad), dtype=np.int64); Wp[:K, :nout] = W
    bp = np.zeros(npad, dtype=np.int64); bp[:nout] = bias
    passes = kp // 16
    p = Prog()
    for b0 in range(0, nimg, DEPTH):
        Ab = Ap[b0:b0 + DEPTH]
        m = len(Ab)
        p.w(0x0008, m)
        p.w(0x000C, mult)
        for nt in range(0, npad, 4):
            for t in range(passes):
                last = t == passes - 1
                vals, idx = gv.compress(Wp[16 * t:16 * t + 16, nt:nt + 4])
                for r in range(4):
                    for j in range(4):
                        p.w(0x0100 + 4 * (4 * r + j), gv.pack_weight(vals[r, j], idx[r, j]))
                for j in range(4):
                    p.w(0x0200 + 4 * j, int(bp[nt + j]) if last else 0)
                acc = 1 if t > 0 else 0
                raw = 0 if (last and requant) else 1
                relu = 1 if (last and requant) else 0
                p.w(0x0010, (acc << 8) | (relu << 7) | (raw << 6) | (shift & 0x3F))
                for i in range(m):
                    x = Ab[i, 16 * t:16 * t + 16]
                    for k in range(4):
                        word = 0
                        for e in range(4):
                            word |= (int(x[4 * k + e]) & 0xFF) << (8 * e)
                        p.w(0x1000 + 16 * i + 4 * k, word)
                p.run()
            for i in range(m):
                for j in range(4):
                    if nt + j < nout:
                        p.r(0x2000 + 16 * i + 4 * j, (b0 + i, nt + j))
    return p


def run_sim(prog, work, sim):
    os.makedirs(work, exist_ok=True)
    open(os.path.join(work, "prog.txt"), "w").write("\n".join(prog.lines) + "\n")
    t0 = time.time()
    out = subprocess.run(["vvp", "-n", sim], cwd=work, capture_output=True, text=True).stdout
    if "RESULT: DONE" not in out:
        sys.exit("simulation failed:\n" + out[-2000:])
    vals, cyc, bus = [], [], None
    for line in open(os.path.join(work, "out.txt")):
        f = line.split()
        if f[0] == "C":
            cyc.append(int(f[1]))
        elif f[0] == "B":
            bus = tuple(int(x) for x in f[1:])
        else:
            vals.append(int(f[0], 16))
    return vals, cyc, bus, time.time() - t0


def run_layer(A, W, bias, requant, mult, shift, sim, work, jobs):
    """Run one layer for all images, split into `jobs` parallel simulations (whole batches)."""
    n = len(A)
    nb = -(-n // DEPTH)
    per = -(-nb // jobs) * DEPTH
    shards = [(s0, min(n, s0 + per)) for s0 in range(0, n, per)]

    def one(k):
        s0, s1 = shards[k]
        p = layer_prog(A[s0:s1], W, bias, requant, mult, shift)
        vals, cyc, bus, t = run_sim(p, os.path.join(work, f"s{k}"), sim)
        return s0, p.reads, vals, cyc, bus, t
    out = np.zeros((n, W.shape[1]), dtype=np.int64)
    cycles, bus, secs = [], [0, 0, 0], 0.0
    with ThreadPoolExecutor(len(shards)) as ex:
        for s0, reads, vals, cyc, b, t in ex.map(one, range(len(shards))):
            for (i, j), v in zip(reads, vals):
                out[s0 + i, j] = s32(v)
            cycles += cyc
            bus = [x + y for x, y in zip(bus, b)]
            secs = max(secs, t)
    return out, cycles, tuple(bus), secs


def load_dataset(name, seed):
    if name == "mnist":
        sys.path.insert(0, os.path.join(ROOT, "model"))
        import mnist_experiment as me
        _, _, Xte, yte = me.load_mnist()
        qf = os.path.join(ROOT, "results", "mnist", f"quantized_model_seed{seed}.npz")
        return Xte, yte, qf, "784-128-10 MLP, MNIST test set"
    from sklearn.datasets import load_digits
    from sklearn.model_selection import train_test_split
    X, y = load_digits(return_X_y=True)
    X = X / 16.0
    _, Xte, _, yte = train_test_split(X, y, test_size=0.25, random_state=seed, stratify=y)
    qf = os.path.join(ROOT, "results", "accuracy", f"quantized_model_seed{seed}.npz")
    return Xte, yte, qf, "64-32-10 MLP, digits test set"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["digits", "mnist"], default="digits")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--images", type=int, default=0, help="0 = whole test set")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None, help="default results/inference (digits) or "
                                                    "results/inference_mnist")
    ap.add_argument("--emit-slice", metavar="DIR",
                    help="only write a short program for the gate-level chip power run: batch 0, "
                         "layer-1 outputs 0-3 (4 passes) and layer-2 outputs 0-3 (2 passes)")
    a = ap.parse_args()

    Xte, yte, qf, desc = load_dataset(a.dataset, a.seed)
    if a.out is None:
        a.out = os.path.join(ROOT, "results", "inference" if a.dataset == "digits" else "inference_mnist")
    q = dict(np.load(qf))
    q = {k: (int(v) if v.ndim == 0 else v.astype(np.int64)) for k, v in q.items()}
    Xq = np.round(Xte * 127.0).astype(np.int64)
    if a.images:
        Xq, yte = Xq[:a.images], yte[:a.images]
    n = len(Xq)

    # integer reference (what the network computes, independent of the hardware)
    acc1 = Xq @ q["W1q"] + q["b1q"]
    h_ref = np.clip((acc1 * q["M1"] + (1 << (q["sh1"] - 1))) >> q["sh1"], 0, 127)
    logit_ref = h_ref @ q["W2q"] + q["b2q"]

    if a.emit_slice:
        os.makedirs(a.emit_slice, exist_ok=True)
        p1 = layer_prog(Xq[:DEPTH], q["W1q"][:, :4], q["b1q"][:4], True, q["M1"], q["sh1"])
        p2 = layer_prog(h_ref[:DEPTH], q["W2q"][:, :4], q["b2q"][:4], False)
        open(os.path.join(a.emit_slice, "prog.txt"), "w").write("\n".join(p1.lines + p2.lines) + "\n")
        exp = [h_ref[i, j] for i, j in p1.reads] + [logit_ref[i, j] for i, j in p2.reads]
        open(os.path.join(a.emit_slice, "expected.txt"), "w").write(
            "\n".join("%08x" % (int(v) & 0xFFFFFFFF) for v in exp) + "\n")
        k1, k2 = q["W1q"].shape[0] // 16, q["W2q"].shape[0] // 16      # passes per output group
        g1, g2 = -(-q["W1q"].shape[1] // 4), -(-q["W2q"].shape[1] // 4)  # output groups per layer
        runs = [("layer1", t) for t in range(k1)] + [("layer2", t) for t in range(k2)]
        json.dump({"runs": runs, "runs_per_batch": {"layer1": g1, "layer2": g2}, "batch": DEPTH,
                   "dataset": a.dataset},
                  open(os.path.join(a.emit_slice, "slice.json"), "w"))
        print(f"slice program: {len(p1.lines) + len(p2.lines)} commands, {len(runs)} NPU runs "
              f"({k1} + {k2} passes; {g1} + {g2} output groups per batch) -> {a.emit_slice}")
        return 0

    build = os.path.join(ROOT, "build", "infer_" + a.dataset)
    os.makedirs(build, exist_ok=True)
    sim = os.path.join(build, "npu_prog.vvp")
    subprocess.check_call(["iverilog", "-g2012", "-s", "tb_npu_prog",
                           f"-Ptb_npu_prog.DEPTH={DEPTH}", "-o", sim] +
                          [os.path.join(ROOT, f) for f in RTL])

    # layer 1 on the NPU
    H, c1, bus1, t1 = run_layer(Xq, q["W1q"], q["b1q"], True, q["M1"], q["sh1"], sim,
                                os.path.join(build, "l1"), a.jobs)
    # layer 2 on the NPU, from the NPU's own layer-1 outputs
    L, c2, bus2, t2 = run_layer(H, q["W2q"], q["b2q"], False, 0, 0, sim,
                                os.path.join(build, "l2"), a.jobs)

    pred = L.argmax(1)
    acc_chip = float((pred == yte).mean())
    acc_ref = float((logit_ref.argmax(1) == yte).mean())
    exact = bool(np.array_equal(H, h_ref) and np.array_equal(L, logit_ref))

    # performance from the NPU's cycle counter
    cyc = sum(c1) + sum(c2)
    batches = -(-n // DEPTH)
    macs_img = q["W1q"].shape[0] * q["W1q"].shape[1] + q["W2q"].shape[0] * q["W2q"].shape[1]
    nz_w = int((q["W1q"] != 0).sum() + (q["W2q"] != 0).sum())
    words = bus1[0] + bus1[1] + bus2[0] + bus2[1] + 4 * (bus1[2] + bus2[2])  # + start/poll/cycles
    res = {
        "dataset": a.dataset, "network": desc, "images": n, "batches": batches, "batch_size": DEPTH, "clock_mhz": CLK_MHZ,
        "accuracy_chip": acc_chip, "accuracy_reference": acc_ref, "bit_exact": exact,
        "npu_runs": bus1[2] + bus2[2], "runs_layer1": bus1[2], "runs_layer2": bus2[2],
        "compute_cycles": cyc, "compute_cycles_layer1": sum(c1), "compute_cycles_layer2": sum(c2),
        "cycles_per_run_min": min(c1 + c2), "cycles_per_run_max": max(c1 + c2),
        "compute_cycles_per_image": cyc / n,
        "compute_latency_per_batch_us": cyc / batches / CLK_MHZ,
        "compute_throughput_img_per_s": n / (cyc / (CLK_MHZ * 1e6)),
        "macs_per_image_dense": macs_img, "nonzero_weights": nz_w,
        "effective_gops": 2 * macs_img * n / (cyc / (CLK_MHZ * 1e6)) / 1e9,
        "array_utilization": macs_img * n / (cyc * 64),
        "host_words": words,
        "spi_cycles": words * SPI_CLK_PER_WORD,
        "spi_throughput_img_per_s": n / (words * SPI_CLK_PER_WORD / (CLK_MHZ * 1e6)),
        "sim_seconds": round(t1 + t2, 1),
    }
    os.makedirs(a.out, exist_ok=True)
    json.dump(res, open(os.path.join(a.out, "summary.json"), "w"), indent=2)
    md = [f"# End-to-end inference on the NPU (2:4 sparse INT8 {desc})", "",
          f"- images: {n} in {batches} batches of {DEPTH}; NPU runs: {res['npu_runs']} "
          f"(layer 1: {bus1[2]}, layer 2: {bus2[2]})",
          f"- accuracy on the NPU: {100 * acc_chip:.2f}%  (integer reference: {100 * acc_ref:.2f}%)",
          f"- NPU outputs bit-exact with the reference (hidden layer and logits): {exact}",
          f"- compute: {cyc} cycles = {cyc / n:.1f} cycles/image -> "
          f"{res['compute_throughput_img_per_s']:,.0f} images/s at {CLK_MHZ:.0f} MHz, "
          f"{res['effective_gops']:.2f} GOPS effective, array utilization {100 * res['array_utilization']:.1f}%",
          f"- batch latency (16 images, both layers): {res['compute_latency_per_batch_us']:.1f} us",
          f"- host traffic: {words} words; over SPI ({SPI_CLK_PER_WORD} clk/word): "
          f"{res['spi_throughput_img_per_s']:,.1f} images/s (I/O bound)"]
    open(os.path.join(a.out, "summary.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0 if exact else 1


if __name__ == "__main__":
    sys.exit(main())
