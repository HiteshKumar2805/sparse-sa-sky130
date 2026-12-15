#!/usr/bin/env python3
"""MNIST experiment: 784-128-10 MLP, 2:4 pruned + fine-tuned, INT8 with integer requantization.

Same pipeline as model/accuracy_experiment.py (whose training, pruning and quantization code
is reused), on MNIST (data/mnist/*.gz, the four standard IDX files):
  dense float -> 2:4 one-shot -> 2:4 fine-tuned -> INT8 (what the chip computes)
and a bit-exactness check of the cycle-accurate array model on part of the test set.

usage: python3 model/mnist_experiment.py [--seeds 3] [--out results/mnist]
Writes summary.md, runs.json and quantized_model_seed<k>.npz (used by model/infer_chip.py).
"""
import argparse, gzip, json, os, sys, time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accuracy_experiment as ae                                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HID = 128


def idx(path):
    with gzip.open(path, "rb") as f:
        data = f.read()
    ndim = data[3]
    dims = [int.from_bytes(data[4 + 4 * i:8 + 4 * i], "big") for i in range(ndim)]
    return np.frombuffer(data, dtype=np.uint8, offset=4 + 4 * ndim).reshape(dims)


def load_mnist(d=os.path.join(ROOT, "data", "mnist")):
    Xtr = idx(os.path.join(d, "train-images-idx3-ubyte.gz")).reshape(-1, 784) / 255.0
    ytr = idx(os.path.join(d, "train-labels-idx1-ubyte.gz")).astype(np.int64)
    Xte = idx(os.path.join(d, "t10k-images-idx3-ubyte.gz")).reshape(-1, 784) / 255.0
    yte = idx(os.path.join(d, "t10k-labels-idx1-ubyte.gz")).astype(np.int64)
    assert Xtr.shape == (60000, 784) and Xte.shape == (10000, 784)
    return Xtr, ytr, Xte, yte


def run_seed(seed, a, out):
    rng = np.random.default_rng(seed)
    Xtr, ytr, Xte, yte = load_mnist()
    Xq_te = ae.quant_input(Xte)
    t0 = time.time()
    dense = ae.MLP(rng, k_in=784, hid=HID)
    ae.train(dense, Xtr, ytr, a.epochs, 1e-3, rng, batch=64)
    res = {"seed": seed, "float_dense": ae.float_acc(dense, Xte, yte),
           "int8_dense": ae.int_acc(ae.make_quant(dense, Xtr[:10000]), Xq_te, yte)}
    oneshot = ae.prune_model(dense)
    res["float_24_oneshot"] = ae.float_acc(oneshot, Xte, yte)
    res["int8_24_oneshot"] = ae.int_acc(ae.make_quant(oneshot, Xtr[:10000]), Xq_te, yte)
    tuned = ae.prune_model(dense)
    ae.train(tuned, Xtr, ytr, a.ft_epochs, 3e-4, rng, batch=64)
    assert ae.check_2_4(tuned.W1) and ae.check_2_4(tuned.W2)
    res["float_24_finetuned"] = ae.float_acc(tuned, Xte, yte)
    q = ae.make_quant(tuned, Xtr[:10000])
    assert ae.check_2_4(q["W1q"]) and ae.check_2_4(q["W2q"])
    res["int8_24_finetuned"] = ae.int_acc(q, Xq_te, yte)
    res["weights_nonzero_frac"] = float(((q["W1q"] != 0).sum() + (q["W2q"] != 0).sum())
                                        / (q["W1q"].size + q["W2q"].size))
    res["input_zero_frac"] = float((Xq_te == 0).mean())
    h = ae.forward_int(q, Xq_te)[1]
    res["hidden_zero_frac"] = float((h == 0).mean())
    # cycle-accurate array model on part of the test set (slow in Python)
    n = a.hw_images
    st1, st2 = {"active": 0, "slots": 0}, {"active": 0, "slots": 0}
    hw = ae.forward_int(q, Xq_te[:n], mm1=lambda A, B: ae.array_matmul(A, B, st1),
                        mm2=lambda A, B: ae.array_matmul(A, B, st2))
    ref = ae.forward_int(q, Xq_te[:n])
    res["hw_bit_exact"] = bool(all(np.array_equal(x, y) for x, y in zip(hw, ref)))
    res["hw_images"] = n
    res["seconds"] = round(time.time() - t0, 1)
    np.savez(os.path.join(out, f"quantized_model_seed{seed}.npz"),
             W1q=q["W1q"], W2q=q["W2q"], b1q=q["b1q"], b2q=q["b2q"], M1=q["M1"], sh1=q["sh1"])
    print(json.dumps(res), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--ft-epochs", type=int, default=10)
    ap.add_argument("--hw-images", type=int, default=100)
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "mnist"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    runs = [run_seed(s, a, a.out) for s in range(a.seeds)]
    json.dump(runs, open(os.path.join(a.out, "runs.json"), "w"), indent=2)

    def ms(k):
        v = np.array([r[k] for r in runs]) * 100
        return f"{v.mean():.2f}% +- {v.std():.2f}"
    L = [f"| Model | Test accuracy, mean +- std over {a.seeds} seeds |", "|---|---|",
         f"| Float, dense | {ms('float_dense')} |",
         f"| Float, 2:4 one-shot (no fine-tune) | {ms('float_24_oneshot')} |",
         f"| Float, 2:4 fine-tuned | {ms('float_24_finetuned')} |",
         f"| INT8, dense | {ms('int8_dense')} |",
         f"| INT8, 2:4 one-shot (no fine-tune) | {ms('int8_24_oneshot')} |",
         f"| INT8, 2:4 fine-tuned (what the chip computes) | {ms('int8_24_finetuned')} |", "",
         f"Network 784-{HID}-10, MNIST 60k train / 10k test.",
         f"Array model bit-exact with plain integer matmul (first {a.hw_images} test images, every seed): "
         f"{all(r['hw_bit_exact'] for r in runs)}",
         f"- input zeros (pixels): {ms('input_zero_frac')}",
         f"- hidden activation zeros (after ReLU): {ms('hidden_zero_frac')}",
         f"- non-zero weights after INT8 quantization: {ms('weights_nonzero_frac')}"]
    open(os.path.join(a.out, "summary.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
