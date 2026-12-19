#!/usr/bin/env python3
"""paper/main.pdf -> paper/main.docx with the PDF's exact layout.

Every body line of the PDF becomes one Word line at the same position: same page, column and
baseline, each word at its PDF x (the gaps are set with character spacing on the spaces), same
fonts, sizes, bold/italic, small caps and super/subscripts. The title and author block is text in a
one-column first section. Figures and tables are cropped from the PDF at 300 dpi and anchored at
their PDF positions. Columns are filled to their exact height, so Word cannot reflow text between
columns or pages. The text stays editable, but an edit that lengthens a line will wrap it and move
what follows; edit main.tex and rerun `make docx` instead.
usage: scripts/paper_docx_exact.py <main.pdf> <out.docx> <workdir>
(needs pymupdf, python-docx, pillow and the Liberation fonts, which are metric-compatible with
Times New Roman and Courier New)"""
import heapq, os, sys, statistics
import pymupdf
from PIL import ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls
from docx.shared import Pt, Emu

PDF, OUT, WORK = sys.argv[1:4]
os.makedirs(WORK, exist_ok=True)
src = pymupdf.open(PDF)
PW, PH = src[0].rect.width, src[0].rect.height

# Word page geometry (pt). Columns are 2 pt wider than IEEE's so a line can never wrap; each line
# is placed by its own indent, so the visible layout is the PDF's.
TOP, BOT = 40.0, 728.0                      # text area top / bottom
ML = 34.0
GAP = 2.0
COLW = (PW - 2 * ML - GAP) / 2
COLX = [ML, ML + COLW + GAP]
GUTTER = PW / 2
EM = 12700                                   # EMU per pt

FONTDIR = "/usr/share/fonts"
_ff = {}
def tt(mono, bold, ital, size):
    fam = "mono" if mono else "serif"
    style = {(0, 0): "Regular", (1, 0): "Bold", (0, 1): "Italic", (1, 1): "BoldItalic"}[(bold, ital)]
    name = f"Liberation{'Mono' if mono else 'Serif'}-{style}.ttf"
    key = (name, size)
    if key not in _ff:
        _ff[key] = ImageFont.truetype(os.path.join(FONTDIR, f"liberation-{fam}-fonts", name), 1000)
    return _ff[key]

_cw = {}
def width(text, st):
    """advance width without kerning (Word and LibreOffice do not kern unless asked)"""
    f = tt(st[0], st[1], st[2], 0); tot = 0.0
    for ch in text:
        k = (id(f), ch)
        if k not in _cw:
            _cw[k] = f.getlength(ch)
        tot += _cw[k]
    return tot * st[3] / 1000.0

def style_of(font, size, flags):
    f = font.lower()
    mono = "mon" in f or "courier" in f or "cmtt" in f
    bold = "medi" in f or "bold" in f or "cmbx" in f or "cmb" == f[:3]
    ital = "ital" in f or "cmmi" in f or "-it" in f or "oblique" in f or "cmti" in f
    return (int(mono), int(bold), int(ital), round(size * 2) / 2)

LIG = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}

def page_items(pg):
    """text lines (with chars) of the page, and vector/image boxes"""
    lines = []
    d = pg.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
                                     | pymupdf.TEXT_PRESERVE_LIGATURES)
    for b in d["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            ch = []
            for s in l["spans"]:
                st = style_of(s["font"], s["size"], s["flags"])
                stix = "stix" in s["font"].lower()
                for c in s["chars"]:
                    if c["c"].isspace():
                        continue
                    x0, y0, x1, y1 = c["bbox"]
                    ch.append(dict(c=LIG.get(c["c"], c["c"]), x0=x0, x1=x1, oy=c["origin"][1], st=st,
                                   size=s["size"], stix=stix, color=s["color"], y0=y0, y1=y1))
            if ch:
                lines.append(ch)
    boxes = [pymupdf.Rect(dr["rect"]) for dr in pg.get_drawings()]
    boxes += [pymupdf.Rect(b["bbox"]) for b in d["blocks"] if b["type"] == 1]
    return lines, boxes

ACC = {"\u00a8": "\u0308", "\u00b4": "\u0301", "`": "\u0300", "^": "\u0302", "\u02c6": "\u0302",
       "\u02dc": "\u0303", "~": "\u0303", "\u02c7": "\u030c", "\u00b8": "\u0327"}

def compose_accents(ch):
    """a separate accent glyph drawn over a letter (TeX's \\"o) -> one composed character"""
    import unicodedata
    i = 0
    while i < len(ch):
        c = ch[i]
        if c["c"] in ACC:
            mid = (c["x0"] + c["x1"]) / 2
            base = [j for j in (i - 1, i + 1) if 0 <= j < len(ch) and ch[j]["x0"] - 0.5 <= mid <= ch[j]["x1"] + 0.5
                    and ch[j]["c"].isalpha()]
            if base:
                b = ch[base[0]]
                b["c"] = unicodedata.normalize("NFC", b["c"] + ACC[c["c"]])
                del ch[i]
                continue
        i += 1

def side(x0, x1):
    if x1 <= GUTTER + 4: return 0
    if x0 >= GUTTER - 4: return 1
    return 2                                  # crosses the gutter

def rows_of(lines, merge_sides=False):
    """group lines into rows: same column, overlapping core heights"""
    rows = []
    for ch in lines:
        x0 = min(c["x0"] for c in ch); x1 = max(c["x1"] for c in ch)
        big = max(c["size"] for c in ch)
        core = [c for c in ch if c["size"] >= big - 0.3]
        base = statistics.median(c["oy"] for c in core)
        r = dict(side=side(x0, x1), frags=[list(ch)], base=base, size=big,
                 y0=min(c["y0"] for c in ch), y1=max(c["y1"] for c in ch))
        for q in rows:
            if (merge_sides or q["side"] == r["side"]) and abs(q["base"] - r["base"]) < 0.5 * max(q["size"], r["size"]):
                if r["size"] > q["size"] + 0.3:
                    q["base"], q["size"] = r["base"], r["size"]
                q["frags"] += r["frags"]; q["y0"] = min(q["y0"], r["y0"]); q["y1"] = max(q["y1"], r["y1"])
                if merge_sides and q["side"] != r["side"]:
                    q["side"] = 2
                break
        else:
            rows.append(r)
    for r in rows:
        # keep each PDF line's own character order (kerned letters can overlap); interleave the
        # fragments of a row (sub/superscripts) by position
        r["ch"] = list(heapq.merge(*sorted(r["frags"], key=lambda f: f[0]["x0"]), key=lambda c: c["x0"]))
        compose_accents(r["ch"])
        r["x0"] = r["ch"][0]["x0"]; r["x1"] = max(c["x1"] for c in r["ch"])
    return sorted(rows, key=lambda r: (r["base"], r["x0"]))

# ---------------------------------------------------------------- docx helpers
doc = Document()
body = doc.element.body
for p in list(body):
    if p.tag == qn("w:p"):
        body.remove(p)
st = doc.styles["Normal"]
st.font.name = "Times New Roman"; st.font.size = Pt(10)
rpr = st.element.get_or_add_rPr()
rf = rpr.find(qn("w:rFonts"))
for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
    rf.set(qn(a), "Times New Roman")
pf = st.paragraph_format
pf.space_before = pf.space_after = Pt(0); pf.widow_control = False
settings = doc.settings.element
for tag in ("w:autoHyphenation",):
    e = settings.find(qn(tag))
    if e is not None: settings.remove(e)

END = body.find(qn("w:sectPr"))
def add(el):
    END.addprevious(el)

def tw(pt):
    return str(int(round(pt * 20)))

def new_para(height, indent=0.0):
    p = OxmlElement("w:p"); ppr = OxmlElement("w:pPr")
    wc = OxmlElement("w:widowControl"); wc.set(qn("w:val"), "0"); ppr.append(wc)
    sp = OxmlElement("w:spacing"); sp.set(qn("w:before"), "0"); sp.set(qn("w:after"), "0")
    sp.set(qn("w:line"), tw(height)); sp.set(qn("w:lineRule"), "exact"); ppr.append(sp)
    ind = OxmlElement("w:ind"); ind.set(qn("w:left"), tw(max(indent, 0))); ind.set(qn("w:right"), "0")
    ind.set(qn("w:firstLine"), "0"); ppr.append(ind)
    jc = OxmlElement("w:jc"); jc.set(qn("w:val"), "left"); ppr.append(jc)
    mark = OxmlElement("w:rPr"); sz = OxmlElement("w:sz"); sz.set(qn("w:val"), "2"); mark.append(sz)
    ppr.append(mark)
    p.append(ppr)
    return p

def add_run(p, text, s, size, pos=0.0, spacing=0.0, color=0, scale=100):
    r = OxmlElement("w:r"); rp = OxmlElement("w:rPr")
    f = OxmlElement("w:rFonts"); name = "Courier New" if s[0] else "Times New Roman"
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        f.set(qn(a), name)
    rp.append(f)
    if s[1]: rp.append(OxmlElement("w:b"))
    if s[2]: rp.append(OxmlElement("w:i"))
    if color:
        c = OxmlElement("w:color"); c.set(qn("w:val"), f"{color:06X}"); rp.append(c)
    if scale != 100:
        e = OxmlElement("w:w"); e.set(qn("w:val"), str(scale)); rp.append(e)
    if abs(spacing) >= 0.025:
        e = OxmlElement("w:spacing"); e.set(qn("w:val"), tw(spacing)); rp.append(e)
    e = OxmlElement("w:sz"); e.set(qn("w:val"), str(int(round(size * 2)))); rp.append(e)
    e = OxmlElement("w:szCs"); e.set(qn("w:val"), str(int(round(size * 2)))); rp.append(e)
    if abs(pos) >= 0.25:
        e = OxmlElement("w:position"); e.set(qn("w:val"), str(int(round(pos * 2)))); rp.append(e)
    r.append(rp)
    t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve"); r.append(t)
    p.append(r)

# Word places the baseline of an exact-height line this far above the line box bottom
DESC = 0.216

def fill_row(p, row, colx):
    """runs of one row: words at their PDF x, sub/superscripts by baseline offset"""
    chars = row["ch"]
    words, cur = [], [chars[0]]
    for a, b in zip(chars, chars[1:]):
        if b["x0"] - a["x1"] > 0.12 * min(a["size"], b["size"]):
            words.append(cur); cur = [b]
        else:
            cur.append(b)
    words.append(cur)
    x = words[0][0]["x0"]                   # predicted Word pen position (the indent puts us here)
    for wi, w in enumerate(words):
        if wi:
            target = w[0]["x0"]
            prev = words[wi - 1][-1]
            # a 1 pt space plus positive letter spacing: LibreOffice ignores negative spacing on a
            # lone space, and positive spacing works the same in Word and LibreOffice
            sp_st = prev["st"][:3] + (1.0,); sp_size = 1.0
            nat = width(" ", sp_st)
            spacing = max(0.0, round((target - x - nat) * 20) / 20)
            add_run(p, " ", sp_st, sp_size, spacing=spacing)
            x += nat + spacing
        # group the word's chars into runs of equal style/size/offset
        runs, cur = [], [w[0]]
        for a, b in zip(w, w[1:]):
            if (a["st"], round(a["oy"] - row["base"], 1), a["color"]) == (b["st"], round(b["oy"] - row["base"], 1), b["color"]):
                cur.append(b)
            else:
                runs.append(cur); cur = [b]
        runs.append(cur)
        for rr in runs:
            text = "".join(c["c"] for c in rr)
            s = rr[0]["st"]
            wd = width(text, s); pdfw = rr[-1]["x1"] - rr[0]["x0"]
            scale = 100
            if wd > pdfw + 0.3:               # wider than in the PDF: narrow the glyphs slightly
                scale = max(90, int(100 * pdfw / wd))
            add_run(p, text, s, s[3], pos=row["base"] - rr[0]["oy"], color=rr[0]["color"], scale=scale)
            x += wd * scale / 100

def spacer(h):
    return new_para(h)

def anchor_image(p, png, rect, pid):
    """floating picture at the page position of `rect` (PDF pt), in front of text, no wrapping"""
    r = OxmlElement("w:r"); p.append(r)
    cx, cy = int(rect.width * EM), int(rect.height * EM)
    rid, _ = doc.part.get_or_add_image(png)
    xml = (f'<wp:anchor {nsdecls("wp", "a", "pic", "r")} distT="0" distB="0" distL="0" distR="0" '
           f'simplePos="0" relativeHeight="{251658240 + pid}" behindDoc="0" locked="1" layoutInCell="1" allowOverlap="1">'
           f'<wp:simplePos x="0" y="0"/>'
           f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(rect.x0 * EM)}</wp:posOffset></wp:positionH>'
           f'<wp:positionV relativeFrom="page"><wp:posOffset>{int(rect.y0 * EM)}</wp:posOffset></wp:positionV>'
           f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
           f'<wp:docPr id="{pid}" name="Float {pid}"/><wp:cNvGraphicFramePr/>'
           f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
           f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{pid}" name="float{pid}.png"/><pic:cNvPicPr/></pic:nvPicPr>'
           f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
           f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
           f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
           f'</wp:anchor>')
    d = OxmlElement("w:drawing"); d.append(parse_xml(xml)); r.append(d)

def sect(cols, last=False, kind="continuous"):
    sp = OxmlElement("w:sectPr")
    t = OxmlElement("w:type"); t.set(qn("w:val"), kind); sp.append(t)
    sz = OxmlElement("w:pgSz"); sz.set(qn("w:w"), tw(PW)); sz.set(qn("w:h"), tw(PH)); sp.append(sz)
    m = OxmlElement("w:pgMar")
    for k, v in (("top", TOP), ("bottom", PH - BOT), ("left", ML), ("right", ML),
                 ("header", 20), ("footer", 20), ("gutter", 0)):
        m.set(qn(f"w:{k}"), tw(v))
    sp.append(m)
    c = OxmlElement("w:cols"); c.set(qn("w:num"), str(cols)); c.set(qn("w:space"), tw(GAP)); sp.append(c)
    return sp

# ---------------------------------------------------------------- read the PDF
pages = []
in_refs = False
for pn, pg in enumerate(src):
    lines, boxes = page_items(pg)
    rows = rows_of(lines)
    head, flow, other = [], {0: [], 1: []}, []
    abs_top = None
    if pn == 0:
        for r in rows:
            if "".join(c["c"] for c in r["ch"][:8]).startswith("Abstract"):
                abs_top = r["y0"]; break
    for r in sorted(rows, key=lambda r: (r["side"], r["base"])):
        text = "".join(c["c"] for c in r["ch"])
        if abs_top is not None and r["y1"] <= abs_top:
            head.append(r); continue
        stix = any(c["stix"] for c in r["ch"])
        is_body = r["side"] in (0, 1) and not stix and (r["size"] >= 8.4 or in_refs)
        if is_body and text.replace(" ", "").upper() == "REFERENCES":
            in_refs = True
        (flow[r["side"]] if is_body else other).append(r)
    # floats: non-body text plus drawings and images, clustered vertically
    items = [pymupdf.Rect(r["x0"], r["y0"], r["x1"], r["y1"]) for r in other]
    body_rects = [pymupdf.Rect(r["x0"], r["y0"], r["x1"], r["y1"]) for s in (0, 1) for r in flow[s]]
    for b in boxes:
        if b.is_empty or b.width > PW * 0.95 and b.height > PH * 0.9:
            continue
        if any(b.intersects(br) for br in body_rects) and b.height < 3:
            continue                          # underline/rule inside a text line
        items.append(b)
    items.sort(key=lambda b: b.y0)
    clusters = []
    for b in items:
        if clusters and b.y0 <= clusters[-1]["y1"] + 12:
            c = clusters[-1]; c["items"].append(b); c["y1"] = max(c["y1"], b.y1)
        else:
            clusters.append(dict(items=[b], y1=b.y1))
    floats = []
    for c in clusters:
        if any(side(b.x0, b.x1) == 2 for b in c["items"]):
            groups = [c["items"]]
        else:
            groups = [[b for b in c["items"] if side(b.x0, b.x1) == s] for s in (0, 1)]
        for g in groups:
            if not g:
                continue
            u = pymupdf.Rect(g[0])
            for b in g[1:]:
                u |= b
            u = pymupdf.Rect(u.x0 - 1.5, u.y0 - 1.5, u.x1 + 1.5, u.y1 + 1.5) & pg.rect
            floats.append(u)
    pages.append(dict(head=head, flow=flow, floats=floats))

# ---------------------------------------------------------------- write the docx
pid = 1
top = TOP
head = pages[0]["head"]
if head:
    hl = []
    for r in head:
        hl.append(r["ch"])
    for r in rows_of(hl, merge_sides=True):
        bottom = r["base"] + DESC * r["size"]
        h = bottom - top
        if h > 1.35 * r["size"] + 1:
            add(spacer(h - 1.2 * r["size"])); top += h - 1.2 * r["size"]; h = bottom - top
        p = new_para(h, r["x0"] - ML); fill_row(p, r, ML); add(p); top = bottom
    gap = min(min(r["y0"] for r in pages[0]["flow"][s]) for s in (0, 1)) - 1 - top
    if gap > 1.5:
        add(spacer(gap - 0.5)); top += gap - 0.5
    p = new_para(0.5); ppr = p.find(qn("w:pPr")); ppr.append(sect(1, kind="nextPage"))
    add(p)                                    # LibreOffice gives this paragraph no height; Word 0.5 pt
col_top0 = top

nonempty = [(pi, s) for pi, pg in enumerate(pages) for s in (0, 1) if pg["flow"][s]]
for pi, pg in enumerate(pages):
    first_para = None
    for s in (0, 1):
        rows = sorted(pg["flow"][s], key=lambda r: r["base"])
        top = col_top0 if pi == 0 else TOP
        colx = COLX[s]
        for r in rows:
            bottom = r["base"] + DESC * r["size"]
            h = bottom - top
            if h > 1.35 * r["size"] + 1:      # gap (float, heading space): spacer, then a normal line
                sp = spacer(h - 1.2 * r["size"]); add(sp)
                first_para = first_para if first_para is not None else sp
                top += h - 1.2 * r["size"]; h = bottom - top
            p = new_para(h, r["x0"] - colx); fill_row(p, r, colx); add(p)
            first_para = first_para if first_para is not None else p
            top = bottom
        if (pi, s) != nonempty[-1]:
            rest = BOT - top - 0.3                # fill the column so the next one starts fresh
            if rest > 0.05:
                f = spacer(rest); add(f)
                first_para = first_para if first_para is not None else f
    for k, rect in enumerate(pg["floats"]):
        png = os.path.join(WORK, f"p{pi + 1}_f{k + 1}.png")
        src[pi].get_pixmap(clip=rect, dpi=300).save(png)
        anchor_image(first_para, png, rect, pid); pid += 1

body.replace(END, sect(2))
# Word: do not balance the columns of the last page; no auto-hyphenation; no kerning changes
compat = settings.find(qn("w:compat"))
if compat is None:
    compat = OxmlElement("w:compat"); settings.append(compat)
for tag in ("w:noColumnBalance",):
    if compat.find(qn(tag)) is None:
        compat.insert(0, OxmlElement(tag))
cp = doc.core_properties
cp.title = "RTL-to-GDS Comparison of Dense and 2:4 Structured-Sparse 4-by-4 INT8 Weight-Stationary Systolic Arrays"
cp.author = "C. Ramesh Kumar; Hitesh Kumar S; Gokulakrishnan D; Kameshwaran S"
cp.last_modified_by = "Hitesh Kumar S"
cp.subject = "2:4 structured-sparse systolic array, SKY130, OpenLane"
cp.keywords = "systolic array, 2:4 structured sparsity, DNN accelerator, clock gating, OpenLane, SKY130"
cp.comments = "Panimalar Engineering College, Chennai, India"
doc.save(OUT)
print("written", OUT, "pages", len(pages), "floats", pid - 1)
