"""v1.13.23 (A1 fallback): an HTML wireframe read as text, when no browser can draw it.

A small reading of HTML and CSS: the page's own <style> blocks, linked style files beside it and style attributes;
blocks, rows (flex), grids and tables laid out by simple rules; text measured by a rough letter width. Places are
about right, not exact. Nothing a script draws is there (charts, dropdowns filled by a script): the spec says how many
such places it found. It makes the same element list as the browser's reading (wirejs.py), so wireread.py decides what
each element is with the same rules.
"""
import html as H
import html.parser, math, pathlib, re

from .wiretree import rgba

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP = {"script", "style", "template", "noscript", "head", "title", "meta", "link"}
INLINE = {"span", "a", "b", "i", "em", "strong", "small", "label", "code", "sub", "sup", "u", "s", "abbr", "time", "mark", "br"}
INHERIT = ("color", "font-size", "font-family", "font-weight", "line-height", "text-align", "cursor", "visibility", "text-transform")
HSIZE = {"h1": 2.0, "h2": 1.5, "h3": 1.17, "h4": 1.0, "h5": 0.83, "h6": 0.67}


class El:
    def __init__(self, tag, attrs, up):
        self.tag, self.a, self.up, self.kids, self.css = tag, dict(attrs), up, [], {}
        self.cls = (self.a.get("class") or "").split()
        self.x = self.y = self.w = self.h = 0.0

    def texts(self):
        return [k for k in self.kids if isinstance(k, str) and k.strip()]

    def els(self):
        return [k for k in self.kids if isinstance(k, El)]

    def walk(self):
        yield self
        for k in self.els():
            yield from k.walk()


class Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El("html", [], None)
        self.cur, self.styles, self.scripts, self.links, self.title, self._in = self.root, [], [], [], "", None

    def handle_starttag(self, tag, attrs):
        attrs = [(k, v if v is not None else "") for k, v in attrs]
        if tag in ("style", "script", "title"):
            self._in = tag
            return
        if tag == "link" and "stylesheet" in (dict(attrs).get("rel") or ""):
            self.links.append(dict(attrs).get("href") or "")
        if tag == "html":
            self.root.a.update(dict(attrs))
            return
        if tag in ("head", "meta", "link", "base"):
            return
        if tag in ("li", "tr", "td", "th", "option", "p") and self.cur.tag == tag:      # an end tag left out
            self.cur = self.cur.up
        if tag == "tr" and self.cur.tag in ("td", "th"):
            self.cur = self.cur.up.up
        e = El(tag, attrs, self.cur)
        self.cur.kids.append(e)
        if tag not in VOID:
            self.cur = e

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and tag not in ("style", "script", "title", "html", "head") and self.cur.tag == tag:
            self.cur = self.cur.up

    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None
            return
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.up
        if n is not None and n.up is not None:
            self.cur = n.up

    def handle_data(self, data):
        if self._in == "style":
            self.styles.append(data)
        elif self._in == "script":
            self.scripts.append(data)
        elif self._in == "title":
            self.title += data
        elif data.strip() and self.cur is not self.root:
            self.cur.kids.append(re.sub(r"\s+", " ", data))


# ---------------------------------------------------------------- CSS
def rules_of(text):
    """[(specificity, order, selector parts, declarations)]; @media blocks for small screens, hover and the like out."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, i, order = [], 0, 0
    while i < len(text):
        j = text.find("{", i)
        if j < 0:
            break
        sel = text[i:j].strip()
        depth, k = 1, j + 1
        while k < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[k], 0)
            k += 1
        body = text[j + 1:k - 1]
        i = k
        if sel.startswith("@"):
            m = re.search(r"min-width:\s*([\d.]+)px", sel)
            if sel.startswith("@media") and m and float(m.group(1)) <= 1920 and "max-width" not in sel:
                out += [(s, order + n, p, d) for s, n, p, d in rules_of(body)]
                order += 10000
            continue
        dec = declarations(body)
        for one in sel.split(","):
            p = selector(one.strip())
            if p:
                out.append((p[0], order, p[1], dec))
        order += 1
    return out


def declarations(body):
    out = {}
    for d in re.split(r";(?![^(]*\))", body):
        k, _, v = d.partition(":")
        if v.strip():
            k = k.strip()
            out[k if k.startswith("--") else k.lower()] = re.sub(r"\s*!important\s*$", "", v.strip())
    return out


def selector(text):
    """(specificity, [(combinator, tag, id, classes, attrs, pseudo)]) or None for what this reading can't follow."""
    if not text or re.search(r"::|:(hover|focus|active|visited|disabled|checked|before|after|target|not|has|is|where)", text):
        return None
    parts, spec, comb = [], 0, " "
    for tok in re.findall(r"[>+~]|[^\s>+~]+", text):
        if tok in ">+~":
            comb = tok
            continue
        tag = re.match(r"[a-zA-Z][\w-]*|\*", tok)
        ids, cls = re.findall(r"#([\w-]+)", tok), re.findall(r"\.([\w-]+)", tok)
        ats = re.findall(r"\[([\w-]+)(?:[~|^$*]?=[\"']?([^\"'\]]*)[\"']?)?\]", tok)
        ps = re.findall(r":([\w-]+)(?:\(([^)]*)\))?", tok)
        parts.append((comb, tag.group(0).lower() if tag else None, ids, cls, ats, ps))
        spec += 100 * len(ids) + 10 * (len(cls) + len(ats) + len(ps)) + (1 if tag and tag.group(0) != "*" else 0)
        comb = " "
    return (spec, parts) if parts else None


def simple(e, part):
    _, tag, ids, cls, ats, ps = part
    if tag and tag != "*" and e.tag != tag:
        return False
    if any(e.a.get("id") != i for i in ids) or any(c not in e.cls for c in cls):
        return False
    if any(k not in e.a or (v and v not in (e.a.get(k) or "")) for k, v in ats):
        return False
    for p, arg in ps:
        sib = e.up.els() if e.up else [e]
        n = next((i for i, s in enumerate(sib, 1) if s is e), 1)
        if p == "root":
            if e.tag != "html":
                return False
        elif p == "first-child":
            if n != 1:
                return False
        elif p == "last-child":
            if n != len(sib):
                return False
        elif p == "nth-child":
            m = re.fullmatch(r"\s*(?:(-?\d*)n)?\s*([+-]?\s*\d+)?\s*|(odd)|(even)", arg or "")
            if not m:
                return False
            a, b = (2, 1) if m.group(3) else (2, 0) if m.group(4) else (
                int({"": 1, "-": -1}.get(m.group(1), m.group(1))) if m.group(1) is not None else 0, int((m.group(2) or "0").replace(" ", "")))
            if not (n == b if a == 0 else (n - b) % a == 0 and (n - b) // a >= 0):
                return False
        else:
            return False
    return True


def matches(e, parts):
    if not simple(e, parts[-1]):
        return False
    if len(parts) == 1:
        return True
    comb = parts[-1][0]
    if comb == ">":
        return e.up is not None and matches(e.up, parts[:-1])
    if comb in "+~":
        sib = e.up.els() if e.up else []
        before = []
        for s in sib:
            if s is e:
                break
            before.append(s)
        return any(matches(s, parts[:-1]) for s in (before[-1:] if comb == "+" else before))
    up = e.up
    while up is not None:
        if matches(up, parts[:-1]):
            return True
        up = up.up
    return False


def expand(d):
    """Shorthands written out: margin, padding, border, background, flex, gap, font."""
    out = {}
    for k, v in d.items():
        if k in ("margin", "padding", "border-width", "border-color", "border-style"):
            p = re.findall(r"(?:[\w-]+\([^)]*\)|\S+)", v)
            p = (p * 4)[:4] if len(p) == 1 else [p[0], p[1], p[0], p[1]] if len(p) == 2 else [p[0], p[1], p[2], p[1]] if len(p) == 3 else p[:4]
            for s, x in zip(("top", "right", "bottom", "left"), p):
                out[f"{k}-{s}" if k in ("margin", "padding") else f"border-{s}-{k[7:]}"] = x
        elif k == "border" or re.fullmatch(r"border-(top|right|bottom|left)", k):
            w = re.search(r"(?<![\w(,.])([\d.]+)px", v)
            st = re.search(r"\b(solid|dashed|dotted|double|none)\b", v)
            c = re.sub(r"(?<![\w(,.#])[\d.]+px|\b(solid|dashed|dotted|double|none)\b", "", v).strip()
            for s in (("top", "right", "bottom", "left") if k == "border" else (k[7:],)):
                out[f"border-{s}-width"] = f"{w.group(1)}px" if w else ("0px" if st and st.group(1) == "none" or v.strip() == "0" else "1px")
                out[f"border-{s}-style"] = st.group(1) if st else ("none" if v.strip() in ("0", "none") else "solid")
                if c:
                    out[f"border-{s}-color"] = c
        elif k == "background":
            if "gradient" in v:
                out["background-image"] = v
            else:
                c = next((x for x in re.findall(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|hsla?\([^)]*\)|var\([^)]*\)|\b[a-z]+\b", v) if rgba(x) or "var(" in x), None)
                out["background-color"] = c or "transparent"
        elif k == "flex":
            p = v.split()
            out["flex-grow"] = {"none": "0", "auto": "1"}.get(p[0], p[0])
            if len(p) == 3:
                out["flex-basis"] = p[2]
        elif k == "font":
            m = re.search(r"([\d.]+)(px|rem|em|pt)(?:/([\d.]+(?:px)?))?\s+(.+)$", v)
            if m:
                out["font-size"], out["font-family"] = m.group(1) + m.group(2), m.group(4)
                w = re.search(r"\b(bold|[1-9]00)\b", v[:m.start()])
                out["font-weight"] = w.group(1) if w else "400"
        elif k == "inset":
            for s in ("top", "right", "bottom", "left"):
                out[s] = v.split()[0]
        else:
            out[k] = v
    return out


def cascade(root, rules):
    rules = sorted(rules, key=lambda r: (r[0], r[1]))

    def go(e, up, vars_):
        got = {}
        for _, _, parts, dec in rules:
            if matches(e, parts):
                got.update(dec)
        got.update(declarations(e.a.get("style") or ""))
        vars_ = {**vars_, **{k: v for k, v in got.items() if k.startswith("--")}}

        def sub(v, depth=0):
            m = re.search(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*(?:\([^)]*\))?[^()]*))?\)", v)
            return v if not m or depth > 8 else sub(v[:m.start()] + (vars_.get(m.group(1)) or m.group(2) or "") + v[m.end():], depth + 1)
        css = {k: up[k] for k in INHERIT if k in up}
        if e.tag in HSIZE:
            css["font-size"], css["font-weight"] = f"{HSIZE[e.tag]}em", "700"
        if e.tag in ("b", "strong", "th"):
            css["font-weight"] = "700"
        if e.tag in ("button", "input", "select"):
            css.update({"font-size": "13.3px", "font-weight": "400", "color": "#000"})
        own = expand({k: sub(v) for k, v in got.items() if not k.startswith("--")})
        css.update(expand({k: sub(v) for k, v in own.items()}))
        css["font-size"] = f"{length(css.get('font-size', '16px'), px(up.get('font-size', '16px'), 16), px(up.get('font-size', '16px'), 16)):.2f}px"
        e.css = css
        for k in e.els():
            go(k, css, vars_)
    go(root, {}, {})


def px(v, dflt=0.0):
    m = re.match(r"\s*(-?[\d.]+)px", str(v or ""))
    return float(m.group(1)) if m else dflt


def length(v, whole=0.0, font=16.0, dflt=None):
    """A CSS length -> px: px, rem, em, %, vh, vw, pt, plain sums in calc(); dflt for auto or anything else."""
    v = str(v or "").strip()
    m = re.fullmatch(r"(-?[\d.]+)(px|rem|em|%|vh|vw|pt|ch)?", v)
    if m:
        n = float(m.group(1))
        return {"px": n, None: n, "rem": n * 16, "em": n * font, "%": n / 100 * whole, "vh": n * 10.8, "vw": n * 19.2, "pt": n * 4 / 3,
                "ch": n * font * 0.5}[m.group(2)]
    m = re.fullmatch(r"calc\((.*)\)", v)
    if m:
        tot = 0.0
        for sg, t in re.findall(r"(^|[+-])\s*([\d.]+(?:px|rem|em|%|vh|vw))", m.group(1)):
            tot += (-1 if sg == "-" else 1) * length(t, whole, font, 0)
        return tot
    m = re.fullmatch(r"(?:min|clamp)\((.*)\)", v)
    if m:
        return min([x for x in (length(p.strip(), whole, font) for p in m.group(1).split(",")) if x is not None], default=dflt)
    return dflt


# ---------------------------------------------------------------- layout, roughly
def fs(e):
    return px(e.css.get("font-size"), 16)


def lh(e):
    v = e.css.get("line-height", "")
    if re.fullmatch(r"[\d.]+", v):
        return float(v) * fs(e)
    return length(v, fs(e), fs(e)) or fs(e) * 1.35


def text_w(e, text):
    wide = 0.56 if str(e.css.get("font-weight", "400")) in ("600", "700", "800", "900", "bold") else 0.52
    return sum(0.3 if c in " .,:;il|'!" else 1.0 if c in "MWmw@%" else wide / 0.52 * 0.54 for c in text) * fs(e)


def edges(e, kind, whole):
    return [length(e.css.get(f"{kind}-{s}"), whole, fs(e), 0) or 0 for s in ("top", "right", "bottom", "left")]


def borders(e):
    return [px(e.css.get(f"border-{s}-width")) if e.css.get(f"border-{s}-style", "none") not in ("none", "hidden") else 0.0
            for s in ("top", "right", "bottom", "left")]


def display(e):
    d = e.css.get("display")
    if "hidden" in e.a and not d:
        return "none"
    return d or ("inline" if e.tag in INLINE else {"table": "table", "tr": "table-row", "td": "table-cell", "th": "table-cell",
                                                   "button": "inline-block", "select": "inline-block", "input": "inline-block",
                                                   "img": "inline-block", "svg": "inline-block", "canvas": "inline-block",
                                                   "option": "none"}.get(e.tag, "block"))


def natural(e, room):
    """The width an element takes when nothing stretches it."""
    w = length(e.css.get("width"), room, fs(e))
    p, b = edges(e, "padding", room), borders(e)
    inner = p[1] + p[3] + b[1] + b[3]
    if w is not None:
        return min(w + (0 if e.css.get("box-sizing") == "border-box" else inner), room * 2)
    if e.tag in ("svg", "canvas", "img"):
        return length(e.a.get("width"), room, fs(e)) or 300.0
    if e.tag in ("select", "input"):
        return 170.0
    kids = [k for k in e.els() if display(k) != "none" and k.css.get("position") not in ("absolute", "fixed")]
    t = sum(text_w(e, s.strip()) for s in e.texts())
    ws = [natural(k, room) + sum(edges(k, "margin", room)[i] for i in (1, 3)) for k in kids]
    gap = length((e.css.get("column-gap") or e.css.get("gap") or "0").split()[-1], room, fs(e), 0) or 0
    row = (display(e) in ("flex", "inline-flex") and not e.css.get("flex-direction", "row").startswith("col")) or \
        (kids and all(display(k).startswith("inline") for k in kids))
    got = (sum(ws) + t + gap * max(len(ws) - 1, 0)) if row else max([t] + ws)
    low = length(e.css.get("min-width"), room, fs(e), 0) or 0
    return min(max(got + inner, low), room)


def place(e, x, y, w):
    """Lay e out at x, y with outer width w; returns its height."""
    e.x, e.y, e.w = x, y, max(w, 0)
    p, b = edges(e, "padding", w), borders(e)
    ix, iy, iw = x + p[3] + b[3], y + p[0] + b[0], max(w - p[1] - p[3] - b[1] - b[3], 0)
    d = display(e)
    kids = [k for k in e.els() if display(k) != "none"]
    flow = [k for k in kids if k.css.get("position") not in ("absolute", "fixed")]
    gaps = (e.css.get("gap") or e.css.get("grid-gap") or "0").split()
    rgap = length(e.css.get("row-gap") or gaps[0], iw, fs(e), 0) or 0
    cgap = length(e.css.get("column-gap") or gaps[-1], iw, fs(e), 0) or 0
    fixed = length(e.css.get("height"), 0, fs(e)) if not str(e.css.get("height", "")).endswith("%") else None
    if e.tag in ("svg", "canvas", "img") and fixed is None:
        fixed = length(e.a.get("height"), 0, fs(e)) or 150.0
    if e.tag in ("select", "input") and fixed is None:
        fixed = fs(e) * 1.35 + p[0] + p[2] + 4
    if e.tag == "svg":
        h = 0.0
    elif d in ("flex", "inline-flex"):
        h = flex(e, flow, ix, iy, iw, cgap, rgap, fixed)
    elif d in ("grid", "inline-grid"):
        h = grid(e, flow, ix, iy, iw, cgap, rgap)
    elif d == "table":
        h = table(e, ix, iy, iw)
    else:
        h = block(e, flow, ix, iy, iw)
    extra = p[0] + p[2] + b[0] + b[2]
    total = h + extra if fixed is None else fixed + (0 if e.css.get("box-sizing") == "border-box" or e.tag in ("svg", "canvas", "img", "select", "input") else extra)
    e.h = max(total, length(e.css.get("min-height"), 1080, fs(e), 0) or 0)
    for k in kids:
        if k not in flow:
            L, R = length(k.css.get("left"), w, fs(k)), length(k.css.get("right"), w, fs(k))
            T, B = length(k.css.get("top"), e.h, fs(k)), length(k.css.get("bottom"), e.h, fs(k))
            kw = w - L - R if L is not None and R is not None and length(k.css.get("width"), w, fs(k)) is None else natural(k, w)
            kh = place(k, x + (L if L is not None else max(w - kw - (R or 0), 0) if R is not None else 0), y + (T or 0), kw)
            if T is not None and B is not None and length(k.css.get("height"), e.h, fs(k)) is None:
                k.h = max(e.h - T - B, 0)
            elif T is None and B is not None:
                move(k, 0, e.h - kh - B)
            if str(k.css.get("height", "")).endswith("%"):
                k.h = length(k.css["height"], e.h)
    for k in flow:
        if str(k.css.get("height", "")).endswith("%") and fixed is not None:
            k.h = length(k.css["height"], fixed - extra)
    return e.h


def move(e, dx, dy):
    for n in e.walk():
        n.x, n.y = n.x + dx, n.y + dy
        if getattr(n, "tr", None):
            n.tr[0], n.tr[1] = n.tr[0] + dx, n.tr[1] + dy


def words(e, x, y, w):
    t = " ".join(s.strip() for s in e.texts())
    if not t:
        return 0.0
    tw = text_w(e, t)
    n = max(1, math.ceil(tw / max(w, fs(e) * 2) - 0.05))
    al = e.css.get("text-align")
    left = x + (w - min(tw, w)) * (1 if al in ("right", "end") else 0.5 if al == "center" else 0)
    e.tr = [left, y, min(tw, w), n * lh(e)]
    return n * lh(e)


def block(e, kids, x, y, w):
    top, cy = y, y
    t = words(e, x, cy, w) if e.texts() and not (kids and all(display(k).startswith("inline") for k in kids)) else 0
    cy += t
    run, prev = [], 0.0

    def flush():
        nonlocal cy, run
        if run or (e.texts() and not t and not getattr(e, "tr", None)):
            cx, rowh = x, 0.0
            own = " ".join(s.strip() for s in e.texts()) if not t else ""
            if own:
                tw = text_w(e, own)
                e.tr = [cx, cy, tw, lh(e)]
                cx, rowh = cx + tw + 4, lh(e)
            for k in run:
                kw = min(natural(k, w), w)
                if cx + kw > x + w + 1 and cx > x:
                    cx, cy, rowh = x, cy + rowh, 0.0
                rowh = max(rowh, place(k, cx, cy, kw))
                cx += kw + 4
            al = e.css.get("text-align")
            if al in ("right", "end", "center"):
                off = (x + w - cx + 4) * (1 if al != "center" else 0.5)
                for k in run:
                    move(k, off, 0)
            cy, run = cy + rowh, []
    for k in kids:
        m = edges(k, "margin", w)
        if display(k).startswith("inline"):
            run.append(k)
            continue
        flush()
        kw = length(k.css.get("width"), w, fs(k))
        pb = edges(k, "padding", w), borders(k)
        kw = w - m[1] - m[3] if kw is None else kw + (0 if k.css.get("box-sizing") == "border-box" else pb[0][1] + pb[0][3] + pb[1][1] + pb[1][3])
        top_w = length(k.css.get("max-width"), w, fs(k))
        kw = min(kw, top_w) if top_w else kw
        kx = x + m[3]
        if k.css.get("margin-left") == "auto":
            kx = x + (w - kw) * (0.5 if k.css.get("margin-right") == "auto" else 1)
        cy += max(m[0], prev) if prev else m[0]
        cy += place(k, kx, cy, kw)
        prev = m[2]
    if run or (e.texts() and not getattr(e, "tr", None)):
        cy += prev
        prev = 0.0
        flush()
    return cy + prev - top


def flex(e, kids, x, y, w, cgap, rgap, fixed):
    kids = sorted(kids, key=lambda k: int(float(k.css.get("order") or 0)))
    if e.css.get("flex-direction", "row").startswith("col"):
        cy = y + words(e, x, y, w)
        for k in kids:
            m = edges(k, "margin", w)
            kw = natural(k, w) if e.css.get("align-items") in ("center", "flex-start", "start", "flex-end") else w - m[1] - m[3]
            cy += m[0] + place(k, x + m[3], cy + m[0], kw) + m[2] + rgap
        return max(cy - y - (rgap if kids else 0), 0)
    own = " ".join(s.strip() for s in e.texts())
    if own:
        words(e, x, y, w)
    ms = [edges(k, "margin", w) for k in kids]
    ws = [length(k.css.get("flex-basis"), w, fs(k)) if length(k.css.get("flex-basis"), w, fs(k)) not in (None, 0) else
          (0.0 if k.css.get("flex-grow", "0") not in ("0", "") and not k.css.get("width") else natural(k, w)) for k in kids]
    ws = [max(a, length(k.css.get("min-width"), w, fs(k), 0) or 0) for a, k in zip(ws, kids)]
    rows, cur, used = [], [], 0.0
    for i in range(len(kids)):
        need = ws[i] + ms[i][1] + ms[i][3]
        if cur and e.css.get("flex-wrap") == "wrap" and used + cgap + need > w + 1:
            rows.append(cur)
            cur, used = [], 0.0
        used += need + (cgap if cur else 0)
        cur.append(i)
    rows += [cur] if cur else []
    cy = y
    for r in rows:
        grow = [float(kids[i].css.get("flex-grow") or 0) for i in r]
        free = w - sum(ws[i] + ms[i][1] + ms[i][3] for i in r) - cgap * (len(r) - 1)
        if free > 0 and sum(grow):
            for i, g in zip(r, grow):
                ws[i] += free * g / sum(grow)
            free = 0
        elif free < 0:
            soft = [i for i in r if kids[i].css.get("flex-shrink", "1") != "0" and kids[i].css.get("flex") != "none"]
            tot = sum(ws[i] for i in soft) or 1
            for i in soft:
                ws[i] = max(ws[i] + free * ws[i] / tot, 10)
            free = 0
        j = e.css.get("justify-content", "")
        step = cgap + (free / max(len(r) - 1, 1) if j == "space-between" and len(r) > 1 else 0)
        cx = x + (free if j in ("flex-end", "end", "right") else free / 2 if j == "center" else 0)
        if j == "space-between" and len(r) > 1:
            cx = x
        hs = []
        for i in r:
            hs.append(place(kids[i], cx + ms[i][3], cy + ms[i][0], ws[i]) + ms[i][0] + ms[i][2])
            cx += ws[i] + ms[i][1] + ms[i][3] + step
        inner = fixed - sum(edges(e, "padding", w)[k] for k in (0, 2)) - borders(e)[0] - borders(e)[2] if fixed is not None and e.css.get("box-sizing") == "border-box" else fixed
        rh = max(hs + [inner if inner and len(rows) == 1 else 0])
        al = e.css.get("align-items", "stretch")
        for i, h in zip(r, hs):
            k = kids[i]
            if str(k.css.get("height", "")).endswith("%"):
                k.h = length(k.css["height"], rh)
                h = k.h
            if al in ("flex-end", "end", "baseline"):
                move(k, 0, rh - h)
            elif al == "center":
                move(k, 0, (rh - h) / 2)
            elif al in ("stretch", "normal") and length(k.css.get("height"), 0, fs(k)) is None:
                k.h = max(k.h, rh - ms[i][0] - ms[i][2])
        cy += rh + rgap
    return max(cy - y - (rgap if rows else 0), getattr(e, "tr", [0, 0, 0, 0])[3] if own else 0)


def tracks(text, w, gap):
    text = text or ""
    m = re.search(r"repeat\(\s*(auto-fit|auto-fill|\d+)\s*,\s*((?:[^()]|\([^)]*\))*)\)", text)
    while m:
        one = m.group(2).strip()
        n = int(m.group(1)) if m.group(1).isdigit() else max(1, int((w + gap) // ((length((re.search(r"[\d.]+(?:px|rem|em)", one) or [None, "240px"])[0], w) or 240) + gap)))
        text = text[:m.start()] + " ".join([one] * n) + text[m.end():]
        m = re.search(r"repeat\(\s*(auto-fit|auto-fill|\d+)\s*,\s*((?:[^()]|\([^)]*\))*)\)", text)
    toks = re.findall(r"minmax\([^)]*\)|[^\s]+", text)
    toks = [re.sub(r"minmax\([^,]*,\s*([^)]*)\)", r"\1", t) for t in toks]
    if not toks:
        return [w]
    fr = [float(t[:-2] or 1) if t.endswith("fr") else (1.0 if length(t, w) is None else 0.0) for t in toks]
    fix = [0.0 if f else (length(t, w) or 0) for t, f in zip(toks, fr)]
    free = max(w - sum(fix) - gap * (len(toks) - 1), 0)
    return [a if not f else free * f / sum(fr) for a, f in zip(fix, fr)]


def grid(e, kids, x, y, w, cgap, rgap):
    ws = tracks(e.css.get("grid-template-columns"), w, cgap)
    n = len(ws)
    cy, i, row = y, 0, []

    def close():
        nonlocal cy, row
        if row:
            rh = max(k.h for k in row)
            for k in row:
                if length(k.css.get("height"), 0, fs(k)) is None and e.css.get("align-items", "stretch") == "stretch":
                    k.h = rh
            cy, row = cy + rh + rgap, []
    for k in kids:
        m = re.search(r"span\s+(\d+)", k.css.get("grid-column") or k.css.get("grid-column-end") or "")
        full = re.search(r"1\s*/\s*-1", k.css.get("grid-column") or "")
        sp = n if full else min(int(m.group(1)), n) if m else 1
        if i + sp > n:
            close()
            i = 0
        place(k, x + sum(ws[:i]) + cgap * i, cy, sum(ws[i:i + sp]) + cgap * (sp - 1))
        row.append(k)
        i += sp
    close()
    return max(cy - y - (rgap if kids else 0), 0)


def table(e, x, y, w):
    rows = [r for r in e.walk() if r.tag == "tr" and display(r) != "none"]
    cy = y
    n = max([sum(int(c.a.get("colspan") or 1) if str(c.a.get("colspan") or 1).isdigit() else 1 for c in r.els()) for r in rows] or [1])
    want = [0.0] * n
    for r in rows:
        for j, c in enumerate(r.els()):
            if j < n and not c.a.get("colspan"):
                want[j] = max(want[j], natural(c, w))
    tot = sum(want) or 1
    ws = [a + max(w - tot, 0) * a / tot if tot < w else a * w / tot for a in want]
    for r in rows:
        r.x, r.y, r.w = x, cy, w
        j, rh = 0, length(r.css.get("height"), 0, fs(r), 0) or 0
        for c in r.els():
            sp = int(c.a["colspan"]) if str(c.a.get("colspan") or "").isdigit() else 1
            cw = sum(ws[j:j + sp])
            rh = max(rh, place(c, x + sum(ws[:j]), cy, cw), length(c.css.get("height"), 0, fs(c), 0) or 0)
            j += sp
        for c in r.els():
            inner = getattr(c, "tr", None)
            if inner:
                inner[1] = cy + (rh - inner[3]) / 2
            c.h = rh
        r.h = rh
        cy += rh
    for g in e.els():
        if g.tag in ("thead", "tbody", "tfoot"):
            rs = [r for r in g.walk() if r.tag == "tr"]
            if rs:
                g.x, g.y, g.w, g.h = x, rs[0].y, w, sum(r.h for r in rs)
    return cy - y


# ---------------------------------------------------------------- the same element list the browser gives
def look(e):
    c, w = e.css, e.w
    r = [length(c.get("border-radius", "0").split("/")[0].split()[0] if c.get("border-radius") else "0", 100, fs(e), 0) or 0] * 4
    col = c.get("color", "#000")
    return {"d": display(e), "v": c.get("visibility", "visible"), "o": float(c["opacity"]) if re.fullmatch(r"[\d.]+", c.get("opacity", "")) else 1.0,
            "p": c.get("position", "static"), "co": col, "bg": c.get("background-color", "transparent"), "bi": c.get("background-image", ""),
            "fs": fs(e), "fw": {"bold": "700", "normal": "400"}.get(c.get("font-weight", "400"), c.get("font-weight", "400")),
            "ff": c.get("font-family", "Segoe UI"), "lh": lh(e), "ta": c.get("text-align", "start"), "ra": r,
            "rp": "%" in c.get("border-radius", ""), "bw": borders(e),
            "bc": [c.get(f"border-{s}-color", col) for s in ("top", "right", "bottom", "left")],
            "bs": [c.get(f"border-{s}-style", "none") for s in ("top", "right", "bottom", "left")],
            "sh": "" if c.get("box-shadow", "none") == "none" else c["box-shadow"], "cu": c.get("cursor", "pointer" if e.tag == "button" else "auto"),
            "pa": edges(e, "padding", w), "fi": e.a.get("fill") or c.get("fill") or "#000", "st": e.a.get("stroke") or c.get("stroke") or "none",
            "sw": length(e.a.get("stroke-width"), 0, 16, 1) or 1, "gt": "", "ml": edges(e, "margin", w)[3]}


def svg_marks(e, out, ids, up):
    """The marks of a drawing written in the page: places from their own attributes, scaled to the drawing's box."""
    vb = [float(v) for v in re.findall(r"-?[\d.]+", e.a.get("viewbox") or "")]
    kx, ky = (e.w / vb[2], e.h / vb[3]) if len(vb) == 4 and vb[2] and vb[3] else (1.0, 1.0)
    ox, oy = (vb[0], vb[1]) if len(vb) == 4 else (0.0, 0.0)
    f = lambda m, k, d=0.0: length(m.a.get(k), 0, 16, d) or d                # noqa: E731
    for m in e.walk():
        if m is e or m.tag in ("g", "defs", "title", "desc"):
            continue
        if m.tag in ("rect", "image"):
            box = [f(m, "x"), f(m, "y"), f(m, "width"), f(m, "height")]
        elif m.tag in ("circle", "ellipse"):
            rx, ry = f(m, "r") or f(m, "rx"), f(m, "r") or f(m, "ry")
            box = [f(m, "cx") - rx, f(m, "cy") - ry, 2 * rx, 2 * ry]
        elif m.tag == "line":
            box = [min(f(m, "x1"), f(m, "x2")), min(f(m, "y1"), f(m, "y2")), abs(f(m, "x2") - f(m, "x1")), abs(f(m, "y2") - f(m, "y1"))]
        elif m.tag in ("polyline", "polygon", "path"):
            v = [float(q) for q in re.findall(r"-?\d*\.?\d+", m.a.get("points") or m.a.get("d") or "")]
            xs, ys = v[0::2], v[1::2]
            box = [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)] if xs and ys else [0, 0, 0, 0]
        elif m.tag == "text":
            box = [f(m, "x"), f(m, "y") - 12, 8.0 * len(" ".join(m.texts())), 14]
        else:
            continue
        ids[0] += 1
        n = {"i": ids[0], "p": up, "t": m.tag, "a": {k: v for k, v in m.a.items() if k in ("d", "points")}, "s": look(m),
             "r": [round(e.x + (box[0] - ox) * kx, 1), round(e.y + (box[1] - oy) * ky, 1), round(box[2] * kx, 1), round(box[3] * ky, 1)]}
        if m.tag == "text" and m.texts():
            n["x"] = " ".join(m.texts())
        out.append(n)


def dump(e, ids, out, up=-1):
    if e.tag in SKIP:
        return out
    ids[0] += 1
    me = ids[0]
    e.n = me
    n = {"i": me, "p": up, "t": e.tag, "r": [round(v, 1) for v in (e.x, e.y, e.w, e.h)], "s": look(e), "a": dict(e.a)}
    if e.cls:
        n["c"] = " ".join(e.cls)
    if e.a.get("id"):
        n["id"] = e.a["id"]
    t = " ".join(s.strip() for s in e.texts())
    if t:
        n["x"] = H.unescape(t)[:400]
        n["xr"] = [round(v, 1) for v in (getattr(e, "tr", None) or [e.x, e.y, e.w, e.h])]
    if e.tag == "select":
        opts = [k for k in e.walk() if k.tag == "option"]
        n["opt"] = [" ".join(k.texts()).strip() for k in opts]
        n["val"] = next((" ".join(k.texts()).strip() for k in opts if "selected" in k.a), n["opt"][0] if opts else "")
    if e.tag == "input":
        n["val"] = e.a.get("value", "")
    out.append(n)
    if e.tag == "svg":
        svg_marks(e, out, ids, me)
        return out
    for k in e.els():
        dump(k, ids, out, me)
    return out


def scripted(p, body):
    """What the page's scripts would have drawn: elements a script fills that are empty in the file, and canvases."""
    code = "\n".join(p.scripts)
    named = set(re.findall(r"getElementById\(\s*[\"']([\w-]+)", code)) | set(re.findall(r"querySelector(?:All)?\(\s*[\"']#([\w-]+)", code))
    empty = [e for e in body.walk() if e.a.get("id") in named and not e.els() and not e.texts()]
    return len(empty) + sum(1 for e in body.walk() if e.tag == "canvas")


def read(path, html, why, side_nav=True):
    """The HTML file -> its spec, without a browser."""
    from . import wireread as W
    p = Parser()
    p.feed(html)
    body = next((e for e in p.root.walk() if e.tag == "body"), None)
    if body is None:
        body = El("body", [], p.root)
        body.kids = [k for k in p.root.kids if k is not body]
        for k in body.els():
            k.up = body
        p.root.kids = [body]
    css = "\n".join(p.styles)
    for ln in p.links:
        f = (pathlib.Path(path).parent / ln.split("?")[0]) if ln and "://" not in ln and not ln.startswith("/") else None
        if f and f.suffix.lower() == ".css" and f.is_file():
            css = f.read_text(encoding="utf-8", errors="replace") + "\n" + css
    cascade(p.root, rules_of(css))
    if not any(k.startswith("margin") for k in body.css):
        body.css.update({f"margin-{s}": "8px" for s in ("top", "right", "bottom", "left")})
    WID = 1920
    m = edges(body, "margin", WID)

    def lay():
        for e in body.walk():
            e.tr = None
        place(body, m[3], m[0], WID - m[1] - m[3])
    lay()
    nodes = dump(body, [0], [])
    root, _ = W.tree(nodes)
    removed, by = [], {e.n: e for e in body.walk() if hasattr(e, "n")}
    if not side_nav:
        for n, side, holds in W.find_rails(root, WID, 1080):
            e = by[n.i]
            removed.append({"side": side, "holds": holds, "width": round(n.w), "items": [k.words() for k in n.walk() if k.tag == "a" and k.words()][:12]})
            if holds == "filters":
                e.css.update({"display": "flex", "flex-wrap": "wrap", "width": f"{WID}px", "height": "auto", "position": "static", "gap": "24px",
                              "background-color": "transparent"})
                e.up.css["display"] = "block"
                continue
            e.css["display"] = "none"
            if display(e.up) == "grid":
                ts = re.findall(r"repeat\((?:[^()]|\([^)]*\))*\)|minmax\([^)]*\)|[^\s]+", e.up.css.get("grid-template-columns") or "")
                e.up.css["grid-template-columns"] = " ".join(ts[1:] if side == "left" else ts[:-1])
            for k in body.walk():
                for kind in ("padding", "margin"):
                    if abs((length(k.css.get(f"{kind}-{side}"), WID, 16, 0) or 0) - n.w) <= n.w * 0.35 and n.w > 24:
                        k.css[f"{kind}-{side}"] = "32px" if kind == "padding" else "0px"
        if removed:
            lay()
            nodes = dump(body, [0], [])
            root, _ = W.tree(nodes)
    low = max([k.y + k.h for k in root.below() if k.drawn and (k.text or k.edge() or k.tag in ("svg", "canvas", "table"))] or [1080])
    states = []
    for e in body.walk():                            # panels hidden in the file: shown on their own and read too
        if display(e) == "none" and e.tag not in SKIP and e.tag != "option" and len(list(e.walk())) > 2 and \
                not any(display(u) == "none" for u in _ups(e)) and not (removed and e.n in by and any(r["width"] == round(by[e.n].w) for r in removed)):
            e.css["display"] = "block"
            kw = natural(e, 480)
            right = length(e.css.get("right"), WID, 16)
            x = length(e.css.get("left"), WID, 16)
            place(e, WID - kw - right if right is not None else (x or 0), length(e.css.get("top"), 1080, 16, 0) or 0, kw)
            st = dump(e, [100000 + 1000 * len(states)], [])
            e.css["display"] = "none"
            opener = next((b.n for b in body.walk() if b.tag in ("button", "a") and hasattr(b, "n") and (
                b.a.get("aria-controls") == e.a.get("id") or _opens(p, b, e))), None)
            states.append({"root": st[0]["i"], "how": "forced", "opener": opener, "closer": None, "nodes": st})
    raw = {"nodes": nodes, "states": states, "title": p.title.strip(), "hover": ":hover" in css, "media": "@media" in css}
    spec = W.from_raw(raw, WID, int(math.ceil(max(low + 32, 400))), removed)
    n = scripted(p, body)
    spec.update({"source": pathlib.Path(path).name, "mode": "static", "missing": n,
                 "precision": f"read as text, because {why}; places are approximate (lower precision), and there is no reference picture"})
    if n:
        spec["notes"].append(f"{n} part(s) of the wireframe are drawn by its script and couldn't be read this way: open the wireframe on "
                             "a computer with Edge or Chrome, or describe those parts.")
    return spec


def _ups(e):
    while e.up is not None:
        e = e.up
        yield e


def _opens(p, b, panel):
    """A button whose script names the panel: an onclick, or a click listener on the button's id."""
    pid, bid = panel.a.get("id"), b.a.get("id")
    if not pid:
        return False
    if pid in (b.a.get("onclick") or ""):
        return True
    code = "\n".join(p.scripts)
    return bool(bid and re.search(rf"[\"'#]{re.escape(bid)}[\"'][^;\n]*(?:addEventListener|onclick)[^\n]*[\"'#]{re.escape(pid)}[\"']", code)
                and re.search(r"add|toggle|block|remove\(.hidden", code))
