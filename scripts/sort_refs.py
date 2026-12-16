#!/usr/bin/env python3
"""Reorder \\bibitem entries in paper/main.tex by first citation (from main.aux)."""
import re, sys
tex_p, aux_p = "paper/main.tex", "paper/main.aux"
tex = open(tex_p).read()
order = []
for m in re.finditer(r"\\citation\{([^}]*)\}", open(aux_p).read()):
    for k in m.group(1).split(","):
        k = k.strip()
        if k not in order:
            order.append(k)
b = tex.index("\\begin{thebibliography}")
b = tex.index("\n", b) + 1
e = tex.index("\\end{thebibliography}")
body = tex[b:e]
parts = re.split(r"(?=\\bibitem\{)", body)
head, items = parts[0], parts[1:]
key = lambda s: re.match(r"\\bibitem\{([^}]*)\}", s).group(1)
byk = {key(s): s.rstrip() + "\n" for s in items}
unc = [k for k in byk if k not in order]
miss = [k for k in order if k not in byk]
if unc or miss:
    sys.exit(f"uncited: {unc} missing: {miss}")
new = head + "\n".join(byk[k] for k in order) + "\n"
open(tex_p, "w").write(tex[:b] + new + tex[e:])
print(f"sorted {len(order)} references")
