#!/usr/bin/env python3
"""Split a VCD written with $dumpvars ... $dumpoff / $dumpon ... $dumpoff sections into one
self-contained VCD per section (timestamps rebased to 0, the section's initial values as
$dumpvars, and a final timestamp at the section end), for per-window power with OpenSTA.
usage: vcd_split.py <in.vcd> <out prefix>   -> <prefix>0.vcd, <prefix>1.vcd, ..."""
import sys

src, pre = sys.argv[1], sys.argv[2]
f = open(src)
header = []
for line in f:
    header.append(line)
    if line.startswith("$enddefinitions"):
        break
header = "".join(header)
k, out, t0, t, state = 0, None, 0, 0, None     # state: None (off) / "init" / "on"
for line in f:
    s = line.strip()
    if s.startswith("#"):
        t = int(s[1:])
        if out:
            out.write(f"#{t - t0}\n")
        continue
    if s.startswith("$dumpvars") or s.startswith("$dumpon"):
        out = open(f"{pre}{k}.vcd", "w")
        out.write(header + "#0\n$dumpvars\n")
        t0, state = t, "init"
        continue
    if s.startswith("$dumpoff"):
        if out:
            out.write(f"#{t - t0}\n")
            out.close(); out = None; k += 1
        state = "skipoff"
        continue
    if s == "$end":
        if state == "init" and out:
            out.write("$end\n")
        state = "on" if state == "init" else None if state == "skipoff" else state
        continue
    if state == "skipoff":
        continue
    if out:
        out.write(line)
if out:
    out.write(f"#{t - t0}\n"); out.close(); k += 1
print(k)
