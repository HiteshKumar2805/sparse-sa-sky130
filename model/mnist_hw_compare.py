#!/usr/bin/env python3
"""MNIST dense-vs-2:4 hardware comparison inputs (seed 0 of model/mnist_experiment.py).

usage: python3 model/mnist_hw_compare.py [--out results/mnist/hw_compare]

- dense model: retrained exactly as mnist_experiment.py seed 0 (same RNG sequence), INT8 quantized;
  its INT8 accuracy must equal the recorded seed-0 value in results/mnist/runs.json
- 2:4 model: results/mnist/quantized_model_seed0.npz (what the NPU ran)
- accuracy of both on the same test images (first 1,000 = the NPU run, and all 10,000)
- one representative layer-1 tile (16 inputs x 4 neurons, 64 test images; the 16-input slice
  whose zero fraction is closest to the whole test set's) for both arrays, same images:
    <out>/sparse/{weights.hex, x.hex, y.hex}   2:4 model on the sparse array
    <out>/dense/{weights_dense.hex, x.hex, y.hex}  dense model on the dense array
  scripts/power.sh simulates each final netlist on them (outputs checked bit-exactly)
Writes <out>/compare.json.
"""
import argparse, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import accuracy_experiment as ae          # noqa: E402
import gen_vectors as gv                  # noqa: E402
import mnist_experiment as me             # noqa: E402

ROOT = os.path.dirname(HERE)
M = 64


def acc(q, X, y):
    return float((ae.forward_int(q, X)[-1].argmax(1) == y).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "mnist", "hw_compare"))
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--dense-npz", default=None,
                    help="use this quantized dense model (e.g. results/mnist/quantized_dense_equal_seed0.npz "
                         "from model/equal_budget.py) instead of retraining the 10-epoch seed-0 model")
    a = ap.parse_args()

    Xtr, ytr, Xte, yte = me.load_mnist()
    Xq = ae.quant_input(Xte)
    # dense model, exactly as mnist_experiment.run_seed(0): the dense training is the first RNG use
    if a.dense_npz:
        qd = dict(np.load(a.dense_npz))
        qd = {k: (int(v) if v.ndim == 0 else v) for k, v in qd.items()}
    else:
        rng = np.random.default_rng(0)
        dense = ae.MLP(rng, k_in=784, hid=me.HID)
        ae.train(dense, Xtr, ytr, a.epochs, 1e-3, rng, batch=64)
        qd = ae.make_quant(dense, Xtr[:10000])
    qs = dict(np.load(os.path.join(ROOT, "results", "mnist", "quantized_model_seed0.npz")))
    qs = {k: (int(v) if v.ndim == 0 else v) for k, v in qs.items()}

    runs = json.load(open(os.path.join(ROOT, "results", "mnist", "runs.json")))
    rec = runs[0] if isinstance(runs, list) else runs["runs"][0]
    res = {
        "dense_int8_acc_10k": acc(qd, Xq, yte), "sparse_int8_acc_10k": acc(qs, Xq, yte),
        "dense_int8_acc_1k": acc(qd, Xq[:1000], yte[:1000]),
        "sparse_int8_acc_1k": acc(qs, Xq[:1000], yte[:1000]),
        "recorded_seed0_int8_dense": rec["int8_dense"],
        "recorded_seed0_int8_24_finetuned": rec["int8_24_finetuned"],
    }
    res["dense_model"] = a.dense_npz or f"seed 0, {a.epochs} epochs (retrained)"
    if not a.dense_npz:
        assert abs(res["dense_int8_acc_10k"] - rec["int8_dense"]) < 1e-9, "dense model not reproduced"
    assert abs(res["sparse_int8_acc_10k"] - rec["int8_24_finetuned"]) < 1e-9

    # representative tile: 16-input slice whose zero fraction over the first M images is
    # closest to the whole test set's input zero fraction
    x_all = Xq[:M]
    zf_all = float((Xq == 0).mean())
    kts = [k for k in range(0, 784, 16) if (x_all[:, k:k + 16] != 0).any()]
    kt = min(kts, key=lambda k: abs(float((x_all[:, k:k + 16] == 0).mean()) - zf_all))
    nt = 0
    x = x_all[:, kt:kt + 16]
    res.update({"tile_k": kt, "tile_n": nt, "tile_images": M,
                "tile_input_zero_frac": float((x == 0).mean()), "test_input_zero_frac": zf_all})

    # sparse array, 2:4 model
    ws = qs["W1q"][kt:kt + 16, nt:nt + 4]
    vals, idx = gv.compress(ws)
    sched = gv.build_schedule(M, 16, 2)
    outs, active, _, _ = gv.rtl_model(vals, idx, x, 4, 4, sched)
    ys = x.astype(np.int64) @ ws.astype(np.int64)
    assert np.array_equal(np.array(outs, dtype=np.int64), ys)
    d = os.path.join(a.out, "sparse"); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "weights.hex"), "w") as f:
        for r in range(4):
            for j in range(4):
                f.write("%05x\n" % gv.pack_weight(vals[r, j], idx[r, j]))
    write_xy(d, x, ys)

    # dense array, dense model
    wd = qd["W1q"][kt:kt + 16, nt:nt + 4]
    yd = x.astype(np.int64) @ wd.astype(np.int64)
    d = os.path.join(a.out, "dense"); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "weights_dense.hex"), "w") as f:
        for r in range(4):
            for j in range(4):
                word = 0
                for i in range(4):
                    word |= (int(wd[4 * r + i, j]) & 0xFF) << (8 * i)
                f.write("%08x\n" % word)
    write_xy(d, x, yd)
    nz = lambda p: (x[:, :, None] != 0) & (p[None, :, :] != 0)
    res.update({"sparse_tile_weight_nonzero_frac": float((ws != 0).mean()),
                "dense_tile_weight_nonzero_frac": float((wd != 0).mean()),
                "sparse_tile_nonzero_products_per_slot": float(nz(ws).sum() / (M * 16 * 4 / 2)),
                "dense_tile_nonzero_products_per_slot": float(nz(wd).sum() / (M * 16 * 4))})
    json.dump(res, open(os.path.join(a.out, "compare.json"), "w"), indent=2)
    print(json.dumps(res, indent=2))


def write_xy(d, x, y):
    with open(os.path.join(d, "x.hex"), "w") as f:
        for m in range(M):
            f.write(gv.pack_x_row(x[m], 4) + "\n")
    with open(os.path.join(d, "y.hex"), "w") as f:
        for m in range(M):
            f.write(gv.pack_y_row(y[m]) + "\n")


if __name__ == "__main__":
    main()
