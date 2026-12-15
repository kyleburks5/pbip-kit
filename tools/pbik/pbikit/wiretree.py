"""v1.13.23: what the wireframe reader (wireread.py) knows about one drawn element: colours, the element tree, and what a
chart or a table is, decided from what is drawn and never from a class name alone."""
import math, re

NUMBER = re.compile(r"^[\s(]*[-+−–]?\s*[$€£¥]?\s*\d[\d.,\s]*\s*(%|[KMBTkmbt]|bn|mn|pts?|pp|bps|x|h|hrs?|d|days?|min|/\s*\d+)?\s*\)?$")
ARROWS = "▲▼△▽↑↓⬆⬇↗↘▴▾"
DELTA = re.compile(r"^[\s(]*(?:[" + ARROWS + r"]\s*[-+−–]?|[-+−–±])\s*[$€£¥]?\d[\d.,]*\s*(%|pts?|pp|bps|[KMBkmb])?")
EXPAND = re.compile(r"^\s*[▸▾►▼▶▹▿⊞⊟➕➖]\s*|^\s*\[?[+−-]\]?\s+(?=\D)")
NAMED = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
         "gray": (128, 128, 128), "grey": (128, 128, 128), "orange": (255, 165, 0), "silver": (192, 192, 192),
         "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211), "darkgray": (169, 169, 169),
         "navy": (0, 0, 128), "teal": (0, 128, 128), "purple": (128, 0, 128), "yellow": (255, 255, 0),
         "whitesmoke": (245, 245, 245), "gainsboro": (220, 220, 220), "tomato": (255, 99, 71)}


# ---------------------------------------------------------------- colours
def rgba(text):
    """A CSS colour -> (r, g, b, a), or None."""
    t = str(text or "").strip().lower()
    if not t or t in ("transparent", "none", "currentcolor", "initial", "inherit"):
        return None
    if t.startswith("#"):
        h = t[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if re.fullmatch(r"[0-9a-f]{6}([0-9a-f]{2})?", h):
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) / 255 if len(h) == 8 else 1.0)
        return None
    m = re.match(r"rgba?\(([^)]*)\)", t)
    try:
        if m:
            p = [x for x in re.split(r"[\s,/]+", m.group(1).strip()) if x]
            v = [float(x.rstrip("%")) * (2.55 if x.endswith("%") else 1) for x in p[:3]]
            a = (float(p[3].rstrip("%")) / (100 if p[3].endswith("%") else 1)) if len(p) > 3 else 1.0
            return (v[0], v[1], v[2], a)
        m = re.match(r"color\(srgb\s+([^)]*)\)", t)
        if m:
            p = [float(x) for x in re.split(r"[\s/]+", m.group(1).strip()) if x]
            return (p[0] * 255, p[1] * 255, p[2] * 255, p[3] if len(p) > 3 else 1.0)
        m = re.match(r"hsla?\(([^)]*)\)", t)
        if m:
            import colorsys
            p = [x for x in re.split(r"[\s,/]+", m.group(1).strip()) if x]
            r, g, b = colorsys.hls_to_rgb(float(p[0].replace("deg", "")) / 360, float(p[2].rstrip("%")) / 100,
                                          float(p[1].rstrip("%")) / 100)
            return (r * 255, g * 255, b * 255, float(p[3].rstrip("%")) if len(p) > 3 else 1.0)
    except (ValueError, IndexError):
        return None
    return (*NAMED[t], 1.0) if t in NAMED else None


def over(top, under):
    """A colour (with see-through) laid over a solid one."""
    if not top:
        return under
    a = max(0.0, min(1.0, top[3]))
    return tuple(top[k] * a + under[k] * (1 - a) for k in range(3)) + (1.0,)


def hexof(c):
    return None if c is None else "#%02X%02X%02X" % tuple(max(0, min(255, int(round(x)))) for x in c[:3])


def far(a, b):
    """How different two colours look (0 to about 765): a weighted distance."""
    a, b = rgba(a) if isinstance(a, str) else a, rgba(b) if isinstance(b, str) else b
    if not a or not b:
        return 0 if a == b else 765
    rm = (a[0] + b[0]) / 2
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return math.sqrt((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db)


# ---------------------------------------------------------------- the tree
class Node:
    """One element as drawn: its box, its look (wirejs `look`), its own words and the colour behind it."""

    def __init__(self, d):
        self.i, self.tag, self.cls, self.id = d["i"], d["t"], (d.get("c") or ""), d.get("id") or ""
        self.a, self.s = d.get("a") or {}, d["s"]
        self.x, self.y, self.w, self.h = d["r"]
        self.text, self.tr = d.get("x") or "", d.get("xr")
        self.opt, self.val, self.pb, self.pa, self.cv = d.get("opt"), d.get("val"), d.get("pb"), d.get("pa"), d.get("cv")
        self.kids, self.up, self.drawn, self.back = [], None, True, (255, 255, 255, 1.0)

    @property
    def box(self):
        return (self.x, self.y, self.w, self.h)

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()

    def below(self):
        for k in self.kids:
            yield from k.walk()

    def ups(self):
        n = self.up
        while n:
            yield n
            n = n.up

    def words(self):
        return " ".join(n.text for n in self.walk() if n.text and n.drawn).strip()

    def role(self):
        return (self.a.get("role") or "").lower()

    def fill(self):
        """Its own background as drawn over what is behind it, or None when it has none."""
        c = rgba(self.s.get("bg"))
        if c and c[3] > 0.02:
            return over(c, self.back)
        bi = self.s.get("bi") or ""
        g = re.search(r"(rgba?\([^)]*\)|#[0-9a-fA-F]{3,8})", bi) if "gradient" in bi else None
        return over(rgba(g.group(1)), self.back) if g and rgba(g.group(1)) else None

    def ink(self):
        return hexof(over(rgba(self.s.get("co")) or (0, 0, 0, 1), self.fill() or self.back))

    def edge(self):
        """The border most sides have: (width, colour, sides) or None."""
        got = {}
        for w, c, st in zip(self.s["bw"], self.s["bc"], self.s.get("bs") or ["solid"] * 4):
            col = rgba(c)
            if w >= 0.5 and st not in ("none", "hidden") and col and col[3] > 0.02:
                k = (round(w, 1), hexof(over(col, self.back)))
                got[k] = got.get(k, 0) + 1
        if not got:
            return None
        (w, c), n = max(got.items(), key=lambda kv: (kv[1], -kv[0][0]))
        return (w, c, n)


def tree(nodes, back=(255, 255, 255, 1.0)):
    """The page script's element list -> (the first Node, {id: Node}), with what is drawn and the colour behind each."""
    by, root = {}, None
    for d in nodes:
        n = Node(d)
        by[n.i] = n
        p = by.get(d.get("p"))
        if p is None:
            root = root or n
            n.back = back
        else:
            n.up = p
            p.kids.append(n)
            n.back = p.fill() or p.back
        s = n.s
        n.drawn = (s["d"] != "none" and s["v"] not in ("hidden", "collapse") and s["o"] > 0.02 and (p.drawn if p is not None else True))
    return root, by


def union(boxes):
    bs = [b for b in boxes if b]
    if not bs:
        return None
    x, y = min(b[0] for b in bs), min(b[1] for b in bs)
    return (x, y, max(b[0] + b[2] for b in bs) - x, max(b[1] + b[3] for b in bs) - y)


def spread(vals):
    """Standard deviation over the mean (0 = all equal)."""
    m = sum(vals) / len(vals) if vals else 0
    return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) / m if m else 0.0


def aligned(vals, tol=2.0):
    """The share of values sitting on the most common one."""
    return max(sum(1 for v in vals if abs(v - c) <= tol) for c in set(vals)) / len(vals) if vals else 0.0


def distinct(vals, tol=2.0):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def font_of(n):
    fam = (n.s.get("ff") or "").split(",")[0].strip().strip("\"'")
    try:
        wt = int(float(n.s.get("fw") or 400))
    except ValueError:
        wt = 700 if n.s.get("fw") == "bold" else 400
    return {"family": fam or "Segoe UI", "size": round(n.s.get("fs") or 16, 1), "weight": wt, "color": n.ink()}


def style_of(n):
    st, f, e = {}, n.fill(), n.edge()
    if f and far(f, n.back) > 2:
        st["fill"] = hexof(f)
    if e and e[2] >= 3:
        st["border"] = {"width": e[0], "color": e[1]}
    r = max(n.s.get("ra") or [0])
    if n.s.get("rp"):
        r = r / 100 * min(n.w, n.h)
    if r:
        st["radius"] = round(min(r, min(n.w, n.h) / 2), 1)
    if n.s.get("sh"):
        st["shadow"] = True
    if any(n.s.get("pa") or []):
        st["padding"] = [round(x) for x in n.s["pa"]]
    if "gradient" in (n.s.get("bi") or ""):
        st["gradient"] = True
    return st


def textual(n):
    return next((m for m in n.walk() if m.text), n)


# ---------------------------------------------------------------- charts
def marks_kind(bars):
    """Bars [(x, y, w, h, colour)] -> "column" or "bar", from how they stand: equal widths on one floor, or equal
    heights on one wall."""
    ws, hs = [b[2] for b in bars], [b[3] for b in bars]
    if spread(ws) < 0.12 <= spread(hs):
        return "column"
    if spread(hs) < 0.12 <= spread(ws):
        return "bar"
    floor, wall = aligned([b[1] + b[3] for b in bars]), aligned([b[0] for b in bars])
    if floor != wall:
        return "column" if floor > wall else "bar"
    return "column" if len(distinct([b[0] for b in bars])) >= len(distinct([b[1] for b in bars])) else "bar"


def bars_info(bars, kind):
    """Categories, series, and whether the bars are stacked or side by side."""
    axis = 0 if kind == "column" else 1
    cols = list(dict.fromkeys(b[4] for b in bars if b[4]))
    count = {c: sum(1 for b in bars if b[4] == c) for c in cols}
    spots = distinct([b[axis] + b[axis + 2] / 2 for b in bars], 1.5)
    main = [c for c in cols if count[c] >= max(2, len(bars) * 0.15)] or cols[:1]
    out = {"points": len(spots), "colors": main, "series": 1}
    if len(main) > 1 and len(bars) > len(spots) * 1.3:
        out.update({"series": len(main), "stacked": True})
    elif len(main) > 1 and all(count[c] >= 3 for c in main):
        line = sorted(bars, key=lambda b: b[axis])
        if sum(1 for a, b in zip(line, line[1:]) if a[4] != b[4]) > len(bars) * 0.6:
            out.update({"series": len(main), "points": len(bars) // len(main)})
        else:
            out["highlight"] = main[-1]
    else:
        few = [c for c in cols if c not in main]
        if few:
            out["highlight"] = few[-1]
    return out


def classify(bars, lines, areas, arcs, dots, names=""):
    """What a chart is, from its marks."""
    wide = [ln for ln in lines if ln["points"] >= 3]
    if len(bars) >= 3:
        k = marks_kind(bars)
        info = {"chart": k, **bars_info(bars, k)}
        if k == "column" and wide:
            info.update({"chart": "combo", "lineColors": [ln["color"] for ln in wide if ln["color"]]})
        return info
    if arcs and not wide:
        return {"chart": "donut" if arcs["hole"] else "pie", "points": arcs["n"], "colors": arcs["colors"], "series": 1}
    if areas:
        return {"chart": "area", "points": max(a["points"] for a in areas), "series": len(areas),
                "colors": [a["color"] for a in areas if a["color"]]}
    if wide:
        return {"chart": "line", "points": max(ln["points"] for ln in wide), "series": len(wide), "markers": len(dots) >= 3,
                "colors": [ln["color"] for ln in wide if ln["color"]]}
    if len(dots) >= 6:
        return {"chart": "scatter", "points": len(dots), "series": len({d for d in dots if d}) or 1,
                "colors": list(dict.fromkeys(d for d in dots if d))[:6]}
    if len(bars) == 2:
        k = marks_kind(bars)
        return {"chart": k, **bars_info(bars, k)}
    for k in ("donut", "pie", "scatter", "area", "column", "line", "bar", "map"):     # only now, the name
        if re.search(rf"\b{k}", names, re.I):
            return {"chart": k, "points": 0, "series": 1, "colors": [], "unsure": True}
    return None


def solid(text, back):
    c = rgba(text)
    return hexof(over(c, back)) if c and c[3] > 0.02 else None


def svg_chart(svg):
    """A drawing's marks -> what chart it is, or None (an icon, a logo)."""
    bars, lines, areas, dots, texts, arcs = [], [], [], [], [], {"n": 0, "hole": False, "colors": []}
    grid = shapes = 0
    area = max(svg.w * svg.h, 1)
    for n in svg.below():
        if not n.drawn:
            continue
        col, scol = solid(n.s.get("fi"), svg.back), solid(n.s.get("st"), svg.back)
        if n.tag in ("text", "tspan"):
            if n.text:
                texts.append(n)
        elif n.tag == "rect":
            if not col or n.w * n.h > area * 0.8 or n.w < 0.5 or n.h < 0.5:
                continue
            if (n.h <= 1.5 and n.w > svg.w * 0.5) or (n.w <= 1.5 and n.h > svg.h * 0.6):
                grid += 1
            else:
                bars.append((n.x, n.y, n.w, n.h, col))
        elif n.tag == "line":
            grid += 1
        elif n.tag in ("polyline", "polygon", "path"):
            cmds = re.findall(r"[A-Za-z]", n.a.get("d") or "")
            up = [c.upper() for c in cmds]
            pts = len(re.findall(r"[-\d.]+[ ,]+[-\d.]+", n.a.get("points") or "")) or sum(1 for c in up if c in "LHVCSQT") + 1
            closed = n.tag == "polygon" or (up and up[-1] == "Z")
            slice_ = "A" in up and col and len(up) <= 7 and n.w * n.h > area * 0.002 and sum(1 for c in up if c in "HVL") < 3
            if slice_:
                arcs["n"] += 1
                arcs["hole"] = arcs["hole"] or up.count("A") >= 2
                arcs["colors"].append(col)
            elif col and closed and len(up) <= 14 and n.w < svg.w * 0.5:
                bars.append((n.x, n.y, n.w, n.h, col))             # chart libraries draw bars as small closed paths
            elif col and n.w >= svg.w * 0.4 and pts >= 4 and (closed or not scol):
                areas.append({"points": pts - 2, "color": col})
            elif scol and not col:
                if pts <= 2:
                    grid += 1
                elif n.w >= svg.w * 0.2:
                    lines.append({"points": pts, "color": scol})
            elif col:
                shapes += 1
        elif n.tag in ("circle", "ellipse"):
            if scol and not col and n.s.get("sw", 0) >= 6:
                arcs.update({"n": arcs["n"] + 1, "hole": True})
                arcs["colors"].append(scol)
            elif n.w > svg.w * 0.4 and col:
                arcs["n"] += 1
                arcs["colors"].append(col)
            else:
                dots.append(col or scol)
    if shapes >= 15 and not bars and not lines:
        info = {"chart": "map", "points": shapes, "series": 1, "colors": []}
    else:
        info = classify(bars, lines, areas, arcs if arcs["n"] else None, dots,
                        " ".join([svg.cls, svg.a.get("aria-label") or "", svg.id]))
    if info is None:
        return None
    info.update({"grid": grid >= 2, "axisText": len(texts)})
    sizes = sorted(t.s.get("fs") or 0 for t in texts)
    if sizes:
        info["axisSize"] = round(sizes[len(sizes) // 2], 1)
        info["axisColor"] = solid(texts[0].s.get("fi"), svg.back)
    return info


def canvas_chart(n):
    """What was drawn on a canvas (noted by the page script) -> what chart it is."""
    cv = n.cv or {}
    area = max(n.w * n.h, 1)
    bars = []
    for x, y, w, h, c in cv.get("rects") or []:
        col = solid(c, n.back)
        if col and 0.5 < w and 0.5 < h and w * h < area * 0.8 and not (h <= 1.5 and w > n.w * 0.5):
            bars.append((x, y, w, h, col))
    last = {(round(b[0]), round(b[2]), b[4]): b for b in bars}     # drawn again while it moved in: the last set only
    if len(bars) > 3 and len(last) < len(bars):
        bars = list(last.values())
    lines = [{"points": p, "color": solid(c, n.back)} for c, p in (cv.get("strokes") or {}).items()]
    areas = [{"points": p, "color": solid(c, n.back)} for c, p in (cv.get("fills") or {}).items() if p > 4]
    na = cv.get("arcs", 0)
    arcs = {"n": na, "hole": True, "colors": []} if 2 <= na < 8 and not lines and not bars else None
    dots = [None] * na if lines or na >= 8 else []
    info = classify(bars, lines, areas, arcs, dots, " ".join([n.cls, n.a.get("aria-label") or "", n.id])) or \
        {"chart": "line", "points": 0, "series": 1, "colors": [], "unsure": True}
    info.update({"axisText": len(cv.get("texts") or []), "grid": False})
    return info


def css_bars(n):
    """A chart made of plain boxes: 4 or more children, each one filled bar (or holding one), on one floor or wall."""
    kids = [k for k in n.kids if k.drawn and k.w > 0 and k.h > 0]
    if len(kids) < 4 or n.w < 80 or n.h < 40:
        return None
    marks, labels = [], 0
    for k in kids:
        opts = [m for m in k.walk() if m.drawn and not m.text and not m.kids and m.fill() and far(m.fill(), m.back) > 12
                and m.w >= 1 and m.h >= 1]
        if opts:
            best = max(opts, key=lambda m: far(m.fill(), m.back))
            marks.append((best.x, best.y, best.w, best.h, hexof(best.fill())))
            labels += 1 if k.words() else 0
    if len(marks) < 4 or len(marks) < len(kids) * 0.8:
        return None
    ws, hs = [m[2] for m in marks], [m[3] for m in marks]
    col = spread(ws) < 0.15 and aligned([m[1] + m[3] for m in marks]) >= 0.8 and spread(hs) >= 0.02 and max(hs) >= 24
    bar = spread(hs) < 0.15 and aligned([m[0] for m in marks]) >= 0.8 and spread(ws) >= 0.02 and max(hs) <= 60
    if not col and not bar:
        return None
    kind = "column" if col else "bar"
    return {"chart": kind, **bars_info(marks, kind), "grid": False, "axisText": labels, "boxes": True}


# ---------------------------------------------------------------- tables
def table_rows(t):
    """[(row, [cells])] of a table, a role grid, or a block of look-alike rows."""
    if t.tag == "table":
        trs = [n for n in t.below() if n.tag == "tr" and next((u for u in n.ups() if u.tag == "table"), None) is t and n.drawn]
        return [(r, [c for c in r.kids if c.tag in ("td", "th")]) for r in trs if r.h > 0]
    if t.role() in ("grid", "table", "treegrid"):
        rs = [n for n in t.below() if n.role() == "row" and n.drawn]
        return [(r, [c for c in r.walk() if c.role() in ("cell", "gridcell", "columnheader", "rowheader")]) for r in rs]
    return [(r, [c for c in r.kids if c.drawn and c.w > 0]) for r in t.kids if r.drawn and r.h > 0]


def looks_table(n):
    """Blocks of rows with the same number of cells in the same places: at least 3 rows and 2 cells."""
    kids = [k for k in n.kids if k.drawn and k.h > 0]
    if len(kids) < 3 or n.w < 160:
        return False
    cells = [[c for c in k.kids if c.drawn and c.w > 0] for k in kids]
    lens = [len(c) for c in cells]
    m = max(set(lens), key=lens.count)
    rows = [(k, c) for k, c in zip(kids, cells) if len(c) == m]
    if m < 2 or len(rows) < 3 or len(set(lens)) > 2 or any(k.s["d"] not in ("flex", "grid", "table-row") for k, _ in rows):
        return False
    if any(k.h > 64 or k.w < n.w * 0.8 for k, _ in rows) or len(distinct([k.y for k, _ in rows])) < len(rows):
        return False
    if any(aligned([c[j].x for _, c in rows], 3) < 0.8 for j in range(m)):
        return False
    return sum(1 for _, c in rows for x in c if x.words()) >= len(rows) * m * 0.6


def cell_bar(c):
    """A bar drawn inside a cell: (its share of the cell, its colour), or None."""
    m = re.search(r"linear-gradient\((?:to right|90deg),\s*(rgba?\([^)]*\)|#\w+)[^,]*?\s([\d.]+)%", c.s.get("bi") or "")
    if m and rgba(m.group(1)):
        return float(m.group(2)) / 100, hexof(over(rgba(m.group(1)), c.back))
    best = None
    for n in c.below():
        f = n.fill()
        if n.drawn and not n.words() and f and far(f, n.back) > 12 and 3 <= n.h <= c.h and n.w < c.w + 1 and n.tag != "img":
            if n.w <= 14 and n.h <= 14 and max(n.s.get("ra") or [0]) >= 3:
                continue                             # a status dot
            if best is None or n.w > best[0]:
                best = (n.w, hexof(f))
    return (best[0] / max(c.w, 1), best[1]) if best else None


def span(c, k):
    return int(re.sub(r"\D", "", c.a.get(k) or "") or 1)


def read_table(t):
    """A table as drawn: its headings, columns, bars in cells, fonts and lines, and whether its rows are grouped."""
    rows = [(r, cs) for r, cs in table_rows(t) if cs]
    if not rows:
        return None
    head = []
    for r, cs in rows:
        if all(c.tag == "th" or c.role() == "columnheader" for c in cs) or (not head and t.tag != "table"):
            head.append((r, cs))
            if t.tag != "table":
                break
        else:
            break
    if not head and str(rows[0][1][0].s.get("fw")) not in ("400", "normal"):
        head = rows[:1]
    body = rows[len(head):]
    cols = head[-1][1] if head else (body[0][1] if body else [])
    ncol = max([sum(span(c, "colspan") for c in cs) for _, cs in rows] or [0])
    firsts = [cs[0] for _, cs in body]
    starts = [min((m.tr[0] for m in c.walk() if m.text and m.tr), default=None) for c in firsts]
    lefts = distinct([s for s, c in zip(starts, firsts) if s is not None and span(c, "rowspan") <= 1
                      and c.s.get("ta") not in ("right", "center", "end")], 5)
    why = []
    if any(span(c, "rowspan") > 1 for c in firsts):
        why.append("a first cell covers several rows")
    if any(span(c, "colspan") >= max(2, ncol - 1) for c in firsts) and len(firsts) > 2:
        why.append("a row runs across as a group heading")
    if 2 <= len(lefts) <= 4 and len(firsts) >= 4:
        why.append("the row labels are indented")
    if any(EXPAND.match(c.words()) for c in firsts):
        why.append("rows open and close")
    if t.role() == "treegrid":
        why.append("it is a tree")
    grouped = bool(why)
    if len(head) > 1 and any(span(c, "colspan") > 1 for c in head[0][1]):
        why.append("the column headings are in two levels")
    columns = []
    for j, c in enumerate(cols):
        cells = [cs[j] for _, cs in body if len(cs) == len(cols)]
        bars = [b for b in (cell_bar(x) for x in cells) if b]
        texts = [x.words() for x in cells if x.words()]
        ta = (cells[0] if cells else c).s.get("ta")
        col = {"heading": re.sub(r"\s+[▲▼↑↓⇅↕]$", "", c.words()), "w": round(c.w, 1),
               "align": "right" if ta in ("right", "end") else ("center" if ta == "center" else "left"),
               "number": bool(texts) and sum(1 for x in texts if NUMBER.match(x) or DELTA.match(x)) > len(texts) / 2}
        if texts:
            col["sample"] = texts[0]
        if len(bars) >= max(2, len(cells) * 0.5):
            hues = [b[1] for b in bars]
            col["bar"] = {"color": max(set(hues), key=hues.count)}
        pills = [m for x in cells for m in x.below() if m.text and m.fill() and far(m.fill(), m.back) > 8 and max(m.s.get("ra") or [0]) >= 6]
        if len(pills) >= max(2, len(cells) * 0.5):
            col["pill"] = {"colors": sorted({hexof(p.fill()) for p in pills})}
        if any(m.tag in ("svg", "canvas") and m.w > 24 for x in cells for m in x.below()):
            col["picture"] = True
        columns.append(col)
    out = {"kind": "matrix" if why else "table", "why": why, "columns": columns, "rows": len(body),
           "rowLevels": max(2, len(lefts)) if grouped else 1, "headRows": len(head),
           "rowHeight": round(sum(r.h for r, _ in body) / len(body), 1) if body else 0,
           "headHeight": round(sum(r.h for r, _ in head), 1) if head else 0}
    if head:
        h0 = head[-1][1][0]
        out["headFont"] = font_of(textual(head[-1][1][-1]))
        hf = head[-1][0].fill() or h0.fill()
        out["headFill"] = hexof(hf) if hf else None
        if h0.s["bw"][2] >= 0.5:
            out["headLine"] = hexof(over(rgba(h0.s["bc"][2]) or (200, 200, 200, 1), h0.back))
    sample = next((c for _, cs in body for c in cs if c.words()), None)
    if sample:
        out["font"] = font_of(textual(firsts[-1] if grouped else sample))
        if sample.s["bw"][2] >= 0.5:
            out["rowLine"] = hexof(over(rgba(sample.s["bc"][2]) or (230, 230, 230, 1), sample.back))
    if grouped and body:
        low = min((s for s in starts if s is not None), default=0)
        tops = [c for c, s in zip(firsts, starts) if s is not None and abs(s - low) < 3] or firsts[:1]
        out["groupFont"] = font_of(textual(tops[0]))
        gf = tops[0].fill() or tops[0].up.fill()
        out["groupFill"] = hexof(gf) if gf and far(gf, tops[0].up.back) > 3 else None
        out["groupLabels"] = list(dict.fromkeys(EXPAND.sub("", c.words()) for c in tops))[:12]
    alt = {hexof(r.fill() or r.back) for r, _ in body}
    if not grouped and len(alt) == 2:
        out["banded"] = sorted(alt)
    return out
