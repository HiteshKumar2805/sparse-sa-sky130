#!/usr/bin/env python3
"""Restyle the pandoc Word file (scripts/paper_docx.py + pandoc) into the IEEE conference layout:
A4 with IEEE margins, title and 2x2 author block in one column, body in two columns, Times New
Roman 10 pt, small-caps section headings, 9 pt bold abstract/keywords, 8 pt captions, tables and
references, and the full-width Table I and Fig. 2 in one-column sections.
usage: scripts/paper_docx_ieee.py <in.docx> <out.docx>   (needs python-docx)"""
import copy, sys
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor, Emu

AUTHORS = [("C. Ramesh Kumar", "drcramesh@panimalar.ac.in"),
           ("Hitesh Kumar S", "hiteshkumars2805@gmail.com"),
           ("Gokulakrishnan D", "d.gokulakrishnan14@gmail.com"),
           ("Kameshwaran S", "kameshselvam06@gmail.com")]
DEPT = "Dept. of Electronics and Communication Engg."
COLLEGE = "Panimalar Engineering College"
CITY = "Chennai, India"
FONT = "Times New Roman"
COL_W = Mm((210 - 2 * 14.32 - 4.22) / 2)          # one IEEE column
TEXT_W = Mm(210 - 2 * 14.32)

doc = Document(sys.argv[1])
body = doc.element.body


def set_font(style_or_run, size=None, bold=None, italic=None, caps=None):
    f = style_or_run.font
    f.name = FONT
    rpr = style_or_run.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        rf.attrib.pop(qn(a), None)
    if size: f.size = Pt(size)
    if bold is not None: f.bold = bold
    if italic is not None: f.italic = italic
    if caps is not None: f.small_caps = caps
    f.color.rgb = RGBColor(0, 0, 0)


def para_fmt(style, align=None, before=0, after=0, indent=None, hanging=None, line=1.0):
    pf = style.paragraph_format
    if align is not None: pf.alignment = align
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), line
    pf.first_line_indent = indent
    if hanging is not None:
        pf.left_indent, pf.first_line_indent = hanging, -hanging


S = doc.styles
for name in S:
    try:
        if name.type == 1 or name.type == 2:      # paragraph / character styles
            set_font(name)
    except Exception:
        pass
for n in ("Normal", "Body Text", "First Paragraph", "Compact"):
    if n in [s.name for s in S]:
        set_font(S[n], 10)
        para_fmt(S[n], WD_ALIGN_PARAGRAPH.JUSTIFY, indent=Pt(10) if n != "Compact" else None)
para_fmt(S["First Paragraph"], WD_ALIGN_PARAGRAPH.JUSTIFY, indent=Pt(10))
para_fmt(S["Compact"], None, indent=Pt(0))
set_font(S["Heading 1"], 10, bold=False, italic=False, caps=True)
para_fmt(S["Heading 1"], WD_ALIGN_PARAGRAPH.CENTER, before=8, after=4)
set_font(S["Heading 2"], 10, bold=False, italic=True, caps=False)
para_fmt(S["Heading 2"], WD_ALIGN_PARAGRAPH.LEFT, before=6, after=3)
for n in ("Heading 1", "Heading 2"):
    S[n].paragraph_format.keep_with_next = True
set_font(S["Image Caption"], 8, italic=False)
para_fmt(S["Image Caption"], WD_ALIGN_PARAGRAPH.JUSTIFY, before=3, after=6)
set_font(S["Table Caption"], 8, italic=False, caps=True)
para_fmt(S["Table Caption"], WD_ALIGN_PARAGRAPH.CENTER, before=6, after=3)
para_fmt(S["Captioned Figure"], WD_ALIGN_PARAGRAPH.CENTER, before=6)

# ---- title and author block (replaces pandoc's Title/Author/Abstract Title paragraphs) ----
first = None
for p in list(doc.paragraphs):
    st = p.style.name
    if st == "Title":
        title_text = p.text
        first = p
    elif st in ("Author", "Abstract Title"):
        p._element.getparent().remove(p._element)
t = first
t.text = ""
r = t.add_run(title_text); set_font(r, 24)
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
t.paragraph_format.space_after = Pt(12)

tbl = doc.add_table(rows=2, cols=2)
tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
for i, (name, mail) in enumerate(AUTHORS):
    cell = tbl.cell(i // 2, i % 2)
    cell.width = Mm(85)
    lines = [(name, 11, False), (DEPT, 10, True), (COLLEGE, 10, True), (CITY, 10, False), (mail, 10, False)]
    cell.paragraphs[0].text = ""
    for k, (txt, sz, it) in enumerate(lines):
        p = cell.paragraphs[0] if k == 0 else cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0); p.paragraph_format.first_line_indent = None
        rr = p.add_run(txt); set_font(rr, sz, italic=it)
    if i < 2:
        cell.paragraphs[-1].paragraph_format.space_after = Pt(12)
t._element.addnext(tbl._tbl)


def sect_break(after_el, cols, space=Mm(4.22)):
    """insert an empty paragraph after `after_el` that ends a continuous section with `cols` columns"""
    p = OxmlElement("w:p"); ppr = OxmlElement("w:pPr"); sp = OxmlElement("w:sectPr")
    tp = OxmlElement("w:type"); tp.set(qn("w:val"), "continuous"); sp.append(tp)
    pg = copy.deepcopy(doc.sections[-1]._sectPr.find(qn("w:pgSz"))); sp.append(pg)
    mar = copy.deepcopy(doc.sections[-1]._sectPr.find(qn("w:pgMar"))); sp.append(mar)
    c = OxmlElement("w:cols"); c.set(qn("w:num"), str(cols)); c.set(qn("w:space"), str(int(space.twips)))
    sp.append(c)
    ppr.append(sp); p.append(ppr)
    rpr = OxmlElement("w:rPr"); sz = OxmlElement("w:sz"); sz.set(qn("w:val"), "2"); rpr.append(sz)
    after_el.addnext(p)
    return p


# page setup: A4, IEEE margins; body in two columns
sec = doc.sections[-1]
sec.page_width, sec.page_height = Mm(210), Mm(297)
sec.top_margin, sec.bottom_margin = Mm(19), Mm(43)
sec.left_margin = sec.right_margin = Mm(14.32)
sec.header_distance = sec.footer_distance = Mm(12.7)
cols = sec._sectPr.find(qn("w:cols"))
if cols is None:
    cols = OxmlElement("w:cols"); sec._sectPr.append(cols)
cols.set(qn("w:num"), "2"); cols.set(qn("w:space"), str(int(Mm(4.22).twips)))
sect_break(tbl._tbl, 1)                               # title + authors: one column

# ---- abstract and keywords ----
for p in doc.paragraphs:
    if p.style.name == "Abstract" or p.text.startswith("Keywords"):
        kw = p.text.startswith("Keywords")
        if kw:                                   # drop pandoc's "Keywords—" run, re-added below
            for r in list(p.runs):
                if "Keywords" in r.text:
                    r.text = r.text.replace("Keywords\u2014", "").replace("Keywords", "").lstrip("\u2014 ")
        for r in p.runs: set_font(r, 9, bold=True)
        for m in p._element.iter(qn("m:r")):     # math runs: same size, bold
            rp = m.find(qn("w:rPr"))
            if rp is None: rp = OxmlElement("w:rPr"); m.insert(0, rp)
            for tag, val in (("w:b", None), ("w:sz", "18")):
                e = OxmlElement(tag)
                if val: e.set(qn("w:val"), val)
                rp.append(e)
        lead = OxmlElement("w:r"); rp = OxmlElement("w:rPr")
        for tag, val in (("w:b", None), ("w:i", None), ("w:sz", "18")):
            e = OxmlElement(tag)
            if val: e.set(qn("w:val"), val)
            rp.append(e)
        rf = OxmlElement("w:rFonts")
        for x in ("w:ascii", "w:hAnsi", "w:cs"): rf.set(qn(x), FONT)
        rp.insert(0, rf); lead.append(rp)
        tx = OxmlElement("w:t"); tx.text = ("Keywords" if kw else "Abstract") + "\u2014"; lead.append(tx)
        ppr = p._element.find(qn("w:pPr"))
        (ppr.addnext if ppr is not None else (lambda e: p._element.insert(0, e)))(lead)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent = Pt(10); p.paragraph_format.space_after = Pt(6)

# ---- references: 8 pt, hanging indent ----
in_refs = False
for p in doc.paragraphs:
    if p.style.name.startswith("Heading") and p.text.strip() == "References":
        in_refs = True; continue
    if in_refs and p.text.strip():
        p.paragraph_format.left_indent = Mm(5); p.paragraph_format.first_line_indent = -Mm(5)
        p.paragraph_format.space_after = Pt(0); p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for r in p.runs: set_font(r, 8)

# ---- tables: 8 pt, centred, top/bottom rules; full-width Table I ----
def rules(tbl_el):
    tp = tbl_el.find(qn("w:tblPr"))
    w = tp.find(qn("w:tblW"))
    if w is None: w = OxmlElement("w:tblW"); tp.append(w)
    w.set(qn("w:type"), "pct"); w.set(qn("w:w"), "5000")          # full column (or page) width
    lay = tp.find(qn("w:tblLayout"))
    if lay is None: lay = OxmlElement("w:tblLayout"); tp.append(lay)
    lay.set(qn("w:type"), "autofit")
    for tcw in tbl_el.iter(qn("w:tcW")):
        tcw.set(qn("w:type"), "auto"); tcw.set(qn("w:w"), "0")
    mar = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        x = OxmlElement(f"w:{side}"); x.set(qn("w:w"), "45"); x.set(qn("w:type"), "dxa"); mar.append(x)
    old = tp.find(qn("w:tblCellMar"))
    if old is not None: tp.remove(old)
    tp.append(mar)
    b = tp.find(qn("w:tblBorders"))
    if b is not None: tp.remove(b)
    b = OxmlElement("w:tblBorders")
    for e in ("top", "bottom"):
        x = OxmlElement(f"w:{e}"); x.set(qn("w:val"), "single"); x.set(qn("w:sz"), "8"); x.set(qn("w:color"), "000000"); b.append(x)
    tp.append(b)
    jc = tp.find(qn("w:jc"))
    if jc is None: jc = OxmlElement("w:jc"); tp.append(jc)
    jc.set(qn("w:val"), "center")

def widths(tb, avail, pt):
    """column widths (twips) from contents: longest body cell, or longest header word"""
    n = len(tb.columns); nat = [0.0] * n
    for ri, row in enumerate(tb.rows):
        seen = set()
        for ci, c in enumerate(row.cells):
            if id(c._tc) in seen: continue
            seen.add(id(c._tc))
            t = c.text.strip()
            span = c._tc.grid_span if hasattr(c._tc, "grid_span") else 1
            if span > 1: continue
            ln = max((len(w) for w in t.split()), default=1) if ri < 2 and not t[:1].isdigit() else len(t)
            nat[ci] = max(nat[ci], ln)
    nat = [(k * 0.48 * pt + 5) * 20 for k in nat]          # twips: avg Times glyph ~0.48 em + padding
    sc = avail / sum(nat)
    return [int(w * sc) for w in nat]

def fix_widths(tb, avail, pt):
    ws = widths(tb, avail, pt)
    tp = tb._tbl.find(qn("w:tblPr"))
    tp.find(qn("w:tblW")).set(qn("w:type"), "dxa"); tp.find(qn("w:tblW")).set(qn("w:w"), str(sum(ws)))
    tp.find(qn("w:tblLayout")).set(qn("w:type"), "fixed")
    grid = tb._tbl.find(qn("w:tblGrid"))
    for gc, w in zip(grid.findall(qn("w:gridCol")), ws): gc.set(qn("w:w"), str(w))
    for row in tb._tbl.findall(qn("w:tr")):
        ci = 0
        for tc in row.findall(qn("w:tc")):
            span = tc.grid_span if hasattr(tc, "grid_span") else 1
            tcpr = tc.get_or_add_tcPr(); w = tcpr.find(qn("w:tcW"))
            if w is None: w = OxmlElement("w:tcW"); tcpr.insert(0, w)
            w.set(qn("w:type"), "dxa"); w.set(qn("w:w"), str(sum(ws[ci:ci + span]))); ci += span

for i, tb in enumerate(doc.tables):
    if tb._tbl is tbl._tbl:
        continue
    rules(tb._tbl)
    fix_widths(tb, int(TEXT_W.twips) if i == 1 else int(COL_W.twips), 7.5 if i == 1 else 8)
    for row in tb.rows:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.first_line_indent = None
                p.paragraph_format.space_after = Pt(0)
                for r in p.runs: set_font(r, 8 if i > 1 else 7.5)

# images: width by figure; full-width Fig. 2 and Table I get their own one-column section
caps = [p for p in doc.paragraphs if p.style.name == "Image Caption"]
figs = [p for p in doc.paragraphs if p.style.name == "Captioned Figure"]
for fp, cp in zip(figs, caps):
    wide = cp.text.startswith("Fig. 2.")
    for ext in fp._element.iter(qn("wp:extent")):
        cx, cy = int(ext.get("cx")), int(ext.get("cy"))
        w = int(TEXT_W * 0.6) if wide else int(COL_W)
        ext.set("cx", str(w)); ext.set("cy", str(int(cy * w / cx)))
        for e2 in fp._element.iter(qn("a:ext")):
            e2.set("cx", str(w)); e2.set("cy", str(int(cy * w / cx)))
    if wide:
        sect_break(fp._element.getprevious(), 2)
        sect_break(cp._element, 1)

tcap = [p for p in doc.paragraphs if p.style.name == "Table Caption" and p.text.startswith("TABLE I.")][0]
# Table I block: caption, table, footnote paragraph
t1 = tcap._element.getnext()
while t1.tag != qn("w:tbl"):
    t1 = t1.getnext()
foot = t1.getnext()
sect_break(tcap._element.getprevious(), 2)
sect_break(foot, 1)
for r in doc.paragraphs:
    if r._element is foot:
        for rr in r.runs: set_font(rr, 7.5)
        r.paragraph_format.first_line_indent = None

doc.save(sys.argv[2])
print("written", sys.argv[2])
