#!/usr/bin/env python3
"""Flatten paper/main.tex for pandoc -> Word: numbers.tex macros and tables inlined, \\ref/\\cite
resolved from main.aux and the bibliography order, IEEE section/caption numbering, PNG figures.
Writes build/docx/main_docx.tex; `make docx` then runs pandoc to paper/main.docx.
Needs a built main.pdf (for main.aux)."""
import re, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, 'paper'); S = os.path.join(ROOT, 'build', 'docx')
os.makedirs(os.path.join(S, 'figs'), exist_ok=True)
src = open(f'{P}/main.tex').read()
nums = open(f'{P}/numbers.tex').read()

def grab(s, i):
    """return (content, end) of the balanced {...} starting at s[i]=='{'"""
    assert s[i] == '{', s[i:i+30]
    d = 0
    for j in range(i, len(s)):
        if s[j] == '{' and s[j-1] != '\\': d += 1
        elif s[j] == '}' and s[j-1] != '\\':
            d -= 1
            if d == 0: return s[i+1:j], j+1
    raise ValueError

def unwrap(s, cmd, nargs_skip=0):
    """\\cmd{a1}..{content} -> content (skip nargs_skip leading args)"""
    out, k = '', 0
    while True:
        i = s.find(cmd + '{', k)
        if i < 0: return out + s[k:]
        out += s[k:i]; j = i + len(cmd)
        for _ in range(nargs_skip): _, j = grab(s, j)
        c, j = grab(s, j); out += c; k = j

# macros
M = {}
for name, val in re.findall(r'\\(?:newcommand|providecommand)\{\\(\w+)\}\{((?:[^{}]|\{[^{}]*\})*)\}', nums + src):
    M.setdefault(name, val)
M['RepoURL'] = r'\url{https://github.com/HiteshKumar2805/sparse-sa-sky130}'
body = src[src.index(r'\begin{abstract}'):src.index(r'\end{document}')]
body = re.sub(r'\\input\{(tables/[^}]+)\}', lambda m: open(f'{P}/{m.group(1)}').read(), body)
for _ in range(3):
    body = re.sub(r'\\(' + '|'.join(sorted(map(re.escape, M), key=len, reverse=True)) + r')(?![A-Za-z])(\{\})?',
                  lambda m: M[m.group(1)], body)
# labels, refs, cites
aux = open(f'{P}/main.aux').read()
L = {k: v.replace(r'\mbox  {', '').replace('}', '') for k, v in re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:\\mbox  \{)?[^}]*)', aux)}
body = re.sub(r'\\ref\{([^}]+)\}', lambda m: L[m.group(1)], body)
keys = re.findall(r'\\bibitem\{([^}]+)\}', body)
num = {k: i + 1 for i, k in enumerate(keys)}
body = re.sub(r'\\cite\{([^}]+)\}', lambda m: '[' + '], ['.join(str(num[k.strip()]) for k in m.group(1).split(',')) + ']', body)
# bibliography -> plain numbered paragraphs
b0 = body.index(r'\begin{thebibliography}'); b1 = body.index(r'\end{thebibliography}') + len(r'\end{thebibliography}')
items = re.split(r'\\bibitem\{[^}]+\}', body[b0:b1].replace(r'\end{thebibliography}', ''))[1:]
bib = '\n\\section*{References}\n' + '\n\n'.join(f'[{i+1}] ' + ' '.join(t.split()) for i, t in enumerate(items))
body = body[:b0] + bib + body[b1:]
# layout helpers
body = unwrap(body, r'\fittable')
body = unwrap(body, r'\resizebox', 2)
body = unwrap(body, r'\parbox', 1)
# caption prefixes from the float's own label
def pref(m):
    blk = m.group(0); lab = re.search(r'\\label\{([^}]+)\}', blk)
    if lab and lab.group(1) in L:
        k = lab.group(1); tag = ('Fig. ' if k.startswith('fig') else 'TABLE ') + L[k] + '. '
        blk = blk.replace(r'\caption{', r'\caption{' + tag, 1)
    return blk
body = re.sub(r'\\begin\{(figure|table)\*?\}.*?\\end\{\1\*?\}', pref, body, flags=re.S)
# IEEE-style section numbers
roman = ['I','II','III','IV','V','VI','VII','VIII','IX','X']
out, sec, sub = [], 0, 0
for line in body.split('\n'):
    m = re.match(r'\\section\{(.*)\}(.*)$', line); n = re.match(r'\\subsection\{(.*)\}(.*)$', line)
    if m: sec += 1; sub = 0; line = r'\section*{' + roman[sec-1] + '. ' + m.group(1) + '}' + m.group(2)
    elif n: sub += 1; line = r'\subsection*{' + chr(64+sub) + '. ' + n.group(1) + '}' + n.group(2)
    out.append(line)
body = '\n'.join(out)
body = re.sub(r'\\label\{[^}]+\}', '', body)
body = re.sub(r'%[^\n]*', lambda m: m.group(0) if m.start() and body[m.start()-1] == '\\' else '', body)
body = body.replace('figure*', 'figure').replace('table*', 'table').replace('.pdf}', '.png}')
body = re.sub(r'\\includegraphics\[[^\]]*\]', r'\\includegraphics[width=6in]', body)
body = re.sub(r'\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}', r'\\textbf{Keywords}---\1', body, flags=re.S)
body = re.sub(r'\\if(defined\\usingieee|defined\\blindreview)|\\fi\b', '', body)
body = re.sub(r'\$\^(\{?)([a-c])\}?\$', r'\\textsuperscript{\2}', body)
body = body.replace(r'$\mu$', 'µ')
body = re.sub(r'\$\^\{?([^${}]+)\}?\$', r'\\textsuperscript{\1}', body)       # m$^2$, $^c$
body = re.sub(r'\$_\{?([^${}]+)\}?\$', r'\\textsubscript{\1}', body)          # PE$_{0,0}$
body = body.replace(r'\allowbreak', '').replace(r'\footnotesize', '').replace(r'\setlength{\tabcolsep}{2.5pt}', '')
title = r'RTL-to-GDS Comparison of Dense and 2:4 Structured-Sparse 4-by-4 INT8 Weight-Stationary Systolic Arrays'
authors = ('C. Ramesh Kumar (drcramesh@panimalar.ac.in), Hitesh Kumar S (hiteshkumars2805@gmail.com), '
           'Gokulakrishnan D (d.gokulakrishnan14@gmail.com), Kameshwaran S (kameshselvam06@gmail.com) \\\\ '
           'Dept. of Electronics and Communication Engg., Panimalar Engineering College, Chennai, India')
doc = (r'\documentclass{article}\usepackage{graphicx}\usepackage{booktabs}\usepackage{amsmath}\usepackage{hyperref}'
       f'\n\\title{{{title}}}\n\\author{{{authors}}}\n\\date{{}}\n\\begin{{document}}\n\\maketitle\n{body}\n\\end{{document}}\n')
open(f'{S}/main_docx.tex', 'w').write(doc)
left = sorted(set(re.findall(r'\\([A-Z][A-Za-z]+)', body)))
print('unexpanded capitalised macros:', left)
