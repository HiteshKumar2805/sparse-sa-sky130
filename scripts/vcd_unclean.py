#!/usr/bin/env python3
"""Map the net names of a VCD dumped from sdf_sim.py's cleaned netlist (escaped identifiers
renamed, e.g. \\a.b[3] -> a_b_3_) back to the original escaped names, so OpenSTA can match the
activity to the original netlist/ODB.  usage: vcd_unclean.py <orig netlist> <in.vcd> <out.vcd>"""
import re, sys
from sdf_sim import clean   # same renaming rule

nl, vin, vout = sys.argv[1:4]
orig = set(re.findall(r"\\(\S+)(?=\s)", open(nl).read()))
m = {}
for o in orig:
    c = clean(o)
    if c in m and m[c] != o:
        sys.exit(f"name collision: {c} <- {m[c]} / {o}")
    m[c] = o
n = 0
with open(vin) as fi, open(vout, "w") as fo:
    for line in fi:
        if line.startswith("$var"):
            p = line.split()
            # $var <type> <width> <id> <name> [range] $end
            if p[4] in m:
                p[4] = "\\" + m[p[4]]
                n += 1
                line = " ".join(p) + "\n"
        fo.write(line)
print(f"renamed {n} VCD variables back to escaped names", file=sys.stderr)
