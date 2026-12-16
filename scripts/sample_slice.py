#!/usr/bin/env python3
"""Make a sampled chip slice: the first N layer-1 accumulate passes of a slice (its read-backs
dropped, since the group is incomplete) followed by the complete layer-2 part (read-backs kept and
checked). slice.json records the full pass counts so the energy can be scaled.
usage: sample_slice.py <slice dir> <out dir> <N>"""
import json, os, sys
src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
meta = json.load(open(os.path.join(src, "slice.json")))
lines = open(os.path.join(src, "prog.txt")).read().split("\n")
lines = [l for l in lines if l.strip()]
op = lambda l: int(l.split()[0], 16)
k1 = sum(1 for r in meta["runs"] if r[0] == "layer1")
k2 = len(meta["runs"]) - k1
runs = [i for i, l in enumerate(lines) if op(l) == 1]
last_l1 = runs[k1 - 1]
l2_start = next(i for i in range(last_l1 + 1, len(lines)) if op(lines[i]) == 0)
n_l1_reads = sum(1 for l in lines[last_l1 + 1:l2_start] if op(l) == 2)
prog = lines[:runs[n - 1] + 1] + lines[l2_start:]
exp = open(os.path.join(src, "expected.txt")).read().split()
exp_l2 = exp[n_l1_reads:]                      # layer-1 read-backs are all before layer 2
assert sum(1 for l in prog if op(l) == 2) == len(exp_l2)
os.makedirs(dst, exist_ok=True)
open(os.path.join(dst, "prog.txt"), "w").write("\n".join(prog) + "\n")
open(os.path.join(dst, "expected.txt"), "w").write("\n".join(exp_l2) + "\n")
meta2 = dict(meta, runs=[["layer1", t] for t in range(n)] + [["layer2", t] for t in range(k2)],
             passes_total={"layer1": k1, "layer2": k2}, sampled=f"first {n} of {k1} layer-1 passes")
json.dump(meta2, open(os.path.join(dst, "slice.json"), "w"))
print(f"{len(prog)} commands ({len(lines)} in the full slice), {n}+{k2} runs, {len(exp_l2)} checked reads")
