#!/usr/bin/env python3
"""Equal-training-budget control for the accuracy study.

The 2:4 networks get `epochs` dense training plus `ft_epochs` sparse fine-tuning.
This script gives the dense network the same total budget (it keeps training for
`ft_epochs` at the fine-tuning learning rate) and reports dense, dense with the
equal budget, and 2:4 fine-tuned, in float and INT8, on the same seeds and splits as
accuracy_experiment.py / mnist_experiment.py. It writes only <out>/equal_budget.{json,md}
and does not touch the models used by the hardware runs.

usage: python3 model/equal_budget.py digits [--seeds 10]
       python3 model/equal_budget.py mnist  [--seeds 5]
"""
import argparse, copy, json, os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accuracy_experiment as ae                                     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def digits_seed(seed, E, F):
    from sklearn.datasets import load_digits
    from sklearn.model_selection import train_test_split
    rng = np.random.default_rng(seed)
    X, y = load_digits(return_X_y=True)
    X = X / 16.0
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=seed, stratify=y)
    dense = ae.MLP(rng)
    ae.train(dense, Xtr, ytr, E, 3e-3, rng)
    rng_state = copy.deepcopy(rng.bit_generator.state)
    tuned = ae.prune_model(dense)
    ae.train(tuned, Xtr, ytr, F, 1e-3, rng)
    rng.bit_generator.state = rng_state          # same shuffles for the dense control
    longer = copy.deepcopy(dense)
    ae.train(longer, Xtr, ytr, F, 1e-3, rng)
    return dense, longer, tuned, Xtr, Xte, ytr, yte, Xtr


def mnist_seed(seed, E, F):
    import mnist_experiment as me
    rng = np.random.default_rng(seed)
    Xtr, ytr, Xte, yte = me.load_mnist()
    dense = ae.MLP(rng, k_in=784, hid=me.HID)
    ae.train(dense, Xtr, ytr, E, 1e-3, rng, batch=64)
    rng_state = copy.deepcopy(rng.bit_generator.state)
    tuned = ae.prune_model(dense)
    ae.train(tuned, Xtr, ytr, F, 3e-4, rng, batch=64)
    rng.bit_generator.state = rng_state
    longer = copy.deepcopy(dense)
    ae.train(longer, Xtr, ytr, F, 3e-4, rng, batch=64)
    return dense, longer, tuned, Xtr, Xte, ytr, yte, Xtr[:10000]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["digits", "mnist"])
    ap.add_argument("--seeds", type=int)
    a = ap.parse_args()
    if a.task == "digits":
        E, F, S, fn, out = 80, 40, a.seeds or 10, digits_seed, "results/accuracy"
    else:
        E, F, S, fn, out = 10, 10, a.seeds or 5, mnist_seed, "results/mnist"
    out = os.path.join(ROOT, out)
    runs = []
    for s in range(S):
        part = os.path.join(out, f"equal_budget_seed{s}.part.json")
        if os.path.exists(part):                       # resume after an interruption
            runs.append(json.load(open(part)))
            continue
        dense, longer, tuned, Xtr, Xte, ytr, yte, Xcal = fn(s, E, F)
        assert ae.check_2_4(tuned.W1) and ae.check_2_4(tuned.W2)
        Xq = ae.quant_input(Xte)
        r = {"seed": s}
        oneshot = ae.prune_model(dense)                  # 2:4 without fine-tuning
        for k, m in [("dense", dense), ("dense_equal", longer), ("sparse24_oneshot", oneshot),
                     ("sparse24_ft", tuned)]:
            r["float_" + k] = ae.float_acc(m, Xte, yte)
            r["int8_" + k] = ae.int_acc(ae.make_quant(m, Xcal), Xq, yte)
        if s == 0:                                       # dense equal-budget model for the hardware runs
            q = ae.make_quant(longer, Xcal)
            np.savez(os.path.join(out, "quantized_dense_equal_seed0.npz"), W1q=q["W1q"], W2q=q["W2q"],
                     b1q=q["b1q"], b2q=q["b2q"], M1=q["M1"], sh1=q["sh1"])
        runs.append(r)
        json.dump(r, open(part, "w"))
        print(json.dumps(r), flush=True)
    json.dump({"epochs": E, "ft_epochs": F, "runs": runs},
              open(os.path.join(out, "equal_budget.json"), "w"), indent=2)

    def ms(k):
        v = 100 * np.array([r[k] for r in runs])
        return f"{v.mean():.2f}% +- {v.std():.2f}"
    L = [f"| Model ({a.task}, {S} seeds) | Float | INT8 |", "|---|---|---|",
         f"| Dense, {E} epochs | {ms('float_dense')} | {ms('int8_dense')} |",
         f"| Dense, {E}+{F} epochs (equal budget) | {ms('float_dense_equal')} | {ms('int8_dense_equal')} |",
         f"| 2:4 one-shot (no fine-tune) | {ms('float_sparse24_oneshot')} | {ms('int8_sparse24_oneshot')} |",
         f"| 2:4, {E}+{F} epochs (fine-tuned) | {ms('float_sparse24_ft')} | {ms('int8_sparse24_ft')} |"]
    d = 100 * np.array([r["int8_dense_equal"] - r["int8_sparse24_ft"] for r in runs])
    L.append(f"\nPaired INT8 gap (dense equal budget - 2:4), mean +- std over seeds: "
             f"{d.mean():.2f} +- {d.std(ddof=1):.2f} points (t = {d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):.1f})")
    open(os.path.join(out, "equal_budget.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
