"""v1.13.23 (A2): the two SVG cards a wireframe's number cards and filter chips become (cardStyle `delta-benchmark`
and `filter-chips`), drawn at the wireframe's own places, sizes and colours.

Report-level measures over the model's own measures, by the rules in .claude/rules/svg.md: colours as %23 hex from the
tokens, a % as %25, every number through FORMAT(). Used through cardstyles.expand_layout; written by wirelayout.py.
"""
import re

FAMILY = "Segoe UI"
NUM = re.compile(r"\d[\d,]*(?:\.(\d+))?")


def how(sample, model_format="", like=""):
    """How to write a number the way the wireframe shows it: {"before", "format", "after", "scale"}. A share the model
    keeps as a fraction (its own format has a %) is scaled for "pts"; a % the model doesn't have is added as a letter."""
    t = re.sub(r"[▲▼△▽↑↓⬆⬇↗↘▴▾]\s*", "", sample or "").strip()
    m = NUM.search(t)
    if not m:
        return {"before": "", "format": "#,0", "after": "", "scale": 1}
    before, after = re.sub(r"[-+−–±]\s*$", "", t[:m.start()]), t[m.end():]
    dec = len(m.group(1) or "")
    f = ("#,0" if "," in m.group(0) or not dec else "0") + ("." + "0" * dec if dec else "")
    share = "%" in (model_format or like or "%")
    scale = 1
    if re.match(r"\s*%", after):
        scale = 100 if share else 1
    elif re.match(r"\s*(pts?|pp|bps)\b", after):
        scale = (10000 if "bps" in after else 100) if share else 1
    elif re.match(r"\s*(K|M|bn|B)\b", after):
        scale = {"K": 1e-3, "M": 1e-6, "B": 1e-9, "b": 1e-9}[after.strip()[0]]
    return {"before": before, "format": f, "after": after, "scale": scale}


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&#39;").replace('"', '""').replace("%", "%25")


def _hex(tokens, name, dflt="#1D2733"):
    v = (tokens.get("colors") or {}).get(name) if name else None
    v = v or (name if str(name or "").startswith("#") else dflt)
    return "%23" + v.lstrip("#")


def _num(var, h):
    s = h.get("scale", 1)
    x = var if s == 1 else f"{var} * {s:g}" if s > 1 else f"{var} / {round(1 / s)}"
    return f'"{_esc(h["before"])}" & FORMAT ( {x}, "{h["format"]}" ) & "{_esc(h["after"])}"'


def _text(p, colour, body, anchor="start", dx=0.0, y=None):
    """One line of text: its baseline from the wireframe's text box (a line box is 1.33 em, its baseline 1.08 em down)."""
    y = p["y"] + p["h"] / 2 + p["size"] * 0.415 if y is None else y
    size = max(p["size"], 12)
    return (f"\"<text x='{round(p['x'] + dx, 1):g}' y='{round(y, 1):g}' font-size='{size:g}' font-weight='{p.get('weight', 400)}' "
            f"text-anchor='{anchor}' fill='\" & {colour} & \"'>\" & {body} & \"</text>\"")


def _frame(tokens, spec, w, h):
    if not spec.get("fill") and not spec.get("outline"):
        return '""'
    fill = _hex(tokens, spec["fill"]) if spec.get("fill") else "none"
    line = f" stroke='{_hex(tokens, spec['outline'])}'" if spec.get("outline") else ""
    return f"\"<rect x='0.5' y='0.5' width='{w - 1}' height='{h - 1}' rx='{spec.get('radius') or 0:g}' fill='{fill}'{line}/>\""


def _svg(w, h, family, parts):
    return (f'    "data:image/svg+xml;utf8,<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'{w}\' height=\'{h}\' viewBox=\'0 0 {w} {h}\' '
            f'font-family=\'{_esc(family)}\'>" & ' + "\n        & ".join(p for p in parts if p != '""') + ' & "</svg>"')


def kpi(spec, tokens, w, h):
    """A number card: its label, the number, the change pill and the benchmark line, where the wireframe has them."""
    P = spec["parts"]
    fam = (tokens.get("font") or {}).get("family", FAMILY)
    V = [f"VAR _v = {spec['measure']}"]
    q = lambda name: f'"{_hex(tokens, name)}"'                                     # noqa: E731
    out = [_frame(tokens, spec, w, h)]
    if P.get("label"):
        out.append(_text(P["label"], q(P["label"]["color"]), f'"{_esc(spec.get("title") or P["label"]["text"])}"'))
    val = P["value"]
    out.append(_text(val, q(val["color"]), 'IF ( ISBLANK ( _v ), "–", ' + _num("_v", val["how"]) + " )"))
    d = P.get("delta")
    if d and spec.get("change"):
        good, bad = d.get("good") or "good", d.get("bad") or "bad"
        gf, bf = d.get("goodFill") or d.get("badFill"), d.get("badFill") or d.get("goodFill")
        V += [f"VAR _d = {spec['change']}", f"VAR _good = _d {'<=' if spec.get('lowerIsBetter') else '>='} 0",
              f"VAR _dc = IF ( _good, {q(good)}, {q(bad)} )"]
        arrow = "▲▼" if re.search(r"[▲▼△▽↑↓⬆⬇↗↘▴▾]", d["text"]) else None
        sign = f'IF ( _d >= 0, "{arrow[0]} ", "{arrow[1]} " ) & ' if arrow else 'IF ( _d >= 0, "+", "-" ) & '
        if gf:
            V.append(f"VAR _df = IF ( _good, {q(gf)}, {q(bf)} )")
            out.append(f"IF ( ISBLANK ( _d ), \"\", \"<rect x='{d['x']:g}' y='{d['y']:g}' width='{d['w']:g}' height='{d['h']:g}' "
                       f"rx='{min(d.get('radius') or 0, d['h'] / 2):g}' fill='\" & _df & \"'/>\" )")
        out.append("IF ( ISBLANK ( _d ), \"\", " + _text({**d, "x": d["x"] + (d["w"] / 2 if gf else 0)}, "_dc",
                                                         sign + _num("ABS ( _d )", d["how"]), "middle" if gf else "start",
                                                         y=d["y"] + d["h"] / 2 + d["size"] * 0.36) + " )")
    b = P.get("benchmark")
    if b and spec.get("benchmark"):
        V.append(f"VAR _b = {spec['benchmark']}")
        out.append("IF ( ISBLANK ( _b ), \"\", " + _text(b, q(b["color"]), _num("_b", b["how"])) + " )")
    return "\n".join(V) + "\nRETURN\n" + _svg(w, h, fam, out)


def chips(spec, tokens, w, h):
    """A strip of filter chips: each shows its filter's name and what is picked ("All" when nothing is)."""
    fam = (tokens.get("font") or {}).get("family", FAMILY)
    size, V, out = spec["size"], [], []
    if spec.get("lead"):
        out.append(_text({"x": 0, "y": 0, "w": 0, "h": h, "size": spec["leadSize"], "weight": spec.get("leadWeight", 400)},
                         f'"{_hex(tokens, spec["leadColor"])}"', f'"{_esc(spec["lead"])}"'))
    fill, ink = _hex(tokens, spec.get("fill"), "#E7ECF2"), _hex(tokens, spec.get("color"))
    line = f" stroke='{_hex(tokens, spec['outline'])}'" if spec.get("outline") else ""
    for k, c in enumerate(spec["items"]):
        col = c["field"]
        if not re.match(r"'|[A-Za-z_]\w*\[", col):
            t, rest = col.split("[", 1)
            col = f"'{t}'[{rest}"
        pre = f'"{_esc(c["label"])}: " & ' if c.get("label") else ""
        picked = f'LEFT ( CONCATENATEX ( VALUES ( {col} ), {col}, ", " ), 28 )'
        V.append(f"VAR _t{k} = {pre}IF ( ISFILTERED ( {col} ), {picked}, \"All\" )")
        V.append(f"VAR _w{k} = {c['w']:g} + ( LEN ( _t{k} ) - {len(c['text'])} ) * {size * 0.52:g}")
        V.append(f"VAR _x{k} = {c['x']:g}" if k == 0 else f"VAR _x{k} = _x{k - 1} + _w{k - 1} + {spec.get('gap', 10):g}")
        safe = f'SUBSTITUTE ( SUBSTITUTE ( SUBSTITUTE ( _t{k}, "&", "&amp;" ), "<", "&lt;" ), "%", "%25" )'
        out.append(f"\"<rect x='\" & _x{k} & \"' y='0.5' width='\" & _w{k} & \"' height='{h - 1}' rx='{min(spec.get('radius') or 0, h / 2):g}' fill='{fill}'{line}/>"
                   f"<text x='\" & _x{k} + _w{k} / 2 & \"' y='{h / 2 + size * 0.36:.1f}' font-size='{max(size, 12):g}' font-weight='{spec.get('weight', 400)}' "
                   f"text-anchor='middle' fill='{ink}'>\" & {safe} & \"</text>\"")
    return "\n".join(V) + "\nRETURN\n" + _svg(w, h, fam, out)


STYLES = {"delta-benchmark": kpi, "filter-chips": chips}
