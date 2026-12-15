"""Card style library (v1.12.3): named card patterns /plan offers by name, each built by the card method rule.

    pbik cards list                         the styles, the method each takes, and when to use it

Layout (design/reference/layout-schema.md "Card styles"):
    {"id": "P1-V04", "type": "cardVisual", ..., "cardStyle": {"style": "highest-lowest-columns", "measure": "[Sales]",
     "compare": "[Sales PY]", "period": "'Calendar'[Month Start]", "title": "Revenue", "subtitle": "USD | Jan-Dec"}}

The card method rule (docs/patterns/card-styles.md):
  1. a simple trend, bars or a comparison in a card, the target Desktop supports card charts and preview visuals are
     allowed (pbikit/preview.py) -> the native card chart (`trend`), with the PY comparison header as reference labels;
  2. what native can't draw (per-column highlight colours or labels, a second series, markers, axes, a chart beside
     the value: no Desktop-made file has shown those settings yet), or an older target -> an SVG card (an image card,
     as the UDF cards: one report measure draws header and chart);
  3. a complex chart inside a card -> Deneb; 4. animation or app-style interaction, only when asked -> a kit visual.
A native style carries its SVG twin as `fallback`, so a machine without preview visuals still gets the card.

The SVG is written by hand (svg.md order: DaxLib.SVG has no labelled or highlighted column card, and the park-kpi
cards draw a fixed 240 x 180 layout with no subtitle or per-column labels). Colours are `%23` hex from tokens.json;
every `%` in text is `%25`; numbers are FORMAT()ed, so the numbers audit can compare them.
"""
import re

from . import wirecards as WC

STYLES = {
    # name: (label, method, chart, use when)
    "column-trend": ("Column trend", "native", "column", "a value with its months as columns"),
    "line-trend": ("Line trend", "native", "line", "a value with its months as a line"),
    "ranked-bars": ("Bar chart on a category axis, ranked", "native", "bar", "a value split by a category"),
    "shape-map": ("Shape map card", "native", "map", "a value by US state"),
    "py-paired-columns": ("Current vs previous year paired columns", "svg", None,
                          "this year against last year, month by month"),
    "variance-columns": ("Variance columns", "svg", None, "the change against last year (or last month) per month"),
    "highest-lowest-columns": ("Highest and lowest columns", "svg", None,
                               "the best and the worst month should stand out"),
    "labelled-columns": ("All columns labelled, last highlighted", "svg", None,
                         "every month's number matters, the latest most"),
    "line-py-markers": ("Line this year vs previous year with markers", "svg", None,
                        "two years as lines, each month marked"),
    "line-average-legend": ("Line with a 3-month average and legend", "svg", None,
                            "the trend under the monthly noise"),
    "area-last-value": ("Shaded area with the last value", "svg", None, "the latest month is the news"),
    "line-high-low": ("Line with highest and lowest points", "svg", None, "the peak and the trough matter"),
    "line-axes-markers": ("Line with axes and markers", "svg", None, "people need to read values off the chart"),
    "chart-beside-value": ("Chart beside the value", "svg", None,
                           "a short, wide card: the number and its change stacked beside the chart"),
    "custom": ("A project's own SVG card (its DAX in `expression`)", "svg", None,
               "no style above fits and the plan drew the card: the project writes the SVG measure itself (svg.md rules "
               "still apply: %23 colours, %25 for a %, FORMAT()ed numbers)"),
}
HEADER = ("py-header", "PY comparison header: title, subtitle (unit and period), big value, then the previous year's "
          "value, an up / down arrow, the change and the % change in the good or bad colour (lower is better swaps "
          "them). Native cards: reference labels; SVG cards draw it.")
# v1.13.11: minimum SVG text sizes for a card on a 1920 x 1080 page (px in the SVG, drawn 1:1 at the card's size).
# Nothing under TEXT_MIN_PX; `pbik validate` warns on any card text smaller (svg_text_sizes below).
TEXT_PX = {"title": 16, "subtitle": 13, "value": 34, "pairValue": 28, "compare": 13, "label": 12}
TEXT_MIN_PX = 12
LABELLED = ("highest-lowest-columns", "labelled-columns", "area-last-value", "line-high-low")
NATIVE_TWIN = {"column-trend": "column-trend", "line-trend": "line-trend",
               "ranked-bars": "ranked-bars", "shape-map": "ranked-bars"}


class CardStyleError(Exception):
    pass


def lines_list():
    out = [f"{HEADER[0]}: {HEADER[1]}", ""]
    for k, (label, method, chart, when) in STYLES.items():
        how = f"native card chart ({chart}), SVG twin as fallback" if method == "native" else "SVG card"
        out.append(f"{k:24} {label}: {how}. Use when {when}.")
    return out


# ---------------------------------------------------------------- DAX helpers
def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', '""')
            .replace("%", "%25"))


def hexc(tokens, name, default="#000000"):
    v = (tokens.get("colors") or {}).get(name) or default
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        raise CardStyleError(f"token colour {name!r} is {v!r}, not #RRGGBB")
    return "%23" + v[1:]


def fmtk(x):
    """DAX: a number as 940K / 1.2M / 85, as the reference cards show it."""
    x = f"( {x} )"
    return (f'IF ( ABS ( {x} ) >= 1000000, FORMAT ( {x} / 1000000, "#,0.0" ) & "M", '
            f'IF ( ABS ( {x} ) >= 1000, FORMAT ( {x} / 1000, "#,0" ) & "K", FORMAT ( {x}, "#,0" ) ) )')


def fmtk_signed(x):
    return f'IF ( {x} >= 0, "+", "-" ) & {fmtk(f"ABS ( {x} )")}'


# ---------------------------------------------------------------- the SVG card
def measure(style, spec, tokens, w, h):
    """The DAX of an SVG card: header (title, subtitle, value, PY line) and the style's chart, in a w x h box."""
    if style not in STYLES:
        raise CardStyleError(f"card style {style!r}: use one of {', '.join(STYLES)}")
    if style == "custom":                     # v1.13.10: the project's own SVG measure, written as is
        expr = spec.get("expression")
        if not expr or "data:image/svg+xml" not in expr:
            raise CardStyleError("custom: cardStyle needs expression, DAX returning a data:image/svg+xml;utf8, URI")
        if re.search(r"#[0-9A-Fa-f]{6}", expr.replace("%23", "")):
            raise CardStyleError("custom: write colours as %23RRGGBB inside the SVG (svg.md), not #RRGGBB")
        return expr
    m, py = spec.get("measure"), spec.get("compare")
    if not m:
        raise CardStyleError(f"{style}: cardStyle needs a measure")
    period, cat = spec.get("period"), spec.get("category")
    if style in ("ranked-bars", "shape-map"):
        if not cat:
            raise CardStyleError(f"{style}: cardStyle needs a category (the bars' labels)")
    elif not period:
        raise CardStyleError(f"{style}: cardStyle needs a period (a month start date column)")
    if style in ("py-paired-columns", "variance-columns", "line-py-markers") and not py:
        raise CardStyleError(f"{style}: cardStyle needs compare (the previous year's measure)")
    if style == "line-average-legend" and not spec.get("average"):
        raise CardStyleError(f"{style}: cardStyle needs average (the 3-month average measure)")
    C = {k: hexc(tokens, k, d) for k, d in (("text", "#1D2733"), ("textMuted", "#5A6577"), ("card", "#FFFFFF"),
                                            ("border", "#DCE2EA"), ("primary", "#12343B"), ("brand", "#038D96"),
                                            ("good", "#026E75"), ("bad", "#A84545"), ("secondLight", "#B8C2D6"),
                                            ("brandTint", "#E7F3F5"))}
    font = esc((tokens.get("font") or {}).get("family", "Segoe UI"))
    lower = bool(spec.get("lowerIsBetter"))
    title, sub = esc(spec.get("title", "")), esc(spec.get("subtitle", ""))
    beside = style == "chart-beside-value"
    T = TEXT_PX
    V = [f"VAR _v = {m}"]
    if py:
        V += [f"VAR _p = {py}", "VAR _d = _v - _p", "VAR _pct = DIVIDE ( _d, _p )",
              f"VAR _good = {'_d <= 0' if lower else '_d >= 0'}",
              f'VAR _cc = IF ( _good, "{C["good"]}", "{C["bad"]}" )',
              'VAR _arrow = IF ( _d >= 0, "▲", "▼" )',
              f"VAR _dtxt = {fmtk_signed('_d')}",
              'VAR _ptxt = IF ( ISBLANK ( _pct ), "", FORMAT ( _pct * 100, "+0.0;-0.0" ) & "%25" )']
    # header
    hdr = [f"<rect x='0.5' y='0.5' width='{w - 1}' height='{h - 1}' rx='8' fill='{C['card']}' stroke='{C['border']}'/>",
           f"<text x='16' y='28' font-size='{T['title']}' font-weight='600' fill='{C['text']}'>{title}</text>",
           f"<text x='16' y='48' font-size='{T['subtitle']}' fill='{C['textMuted']}'>{sub}</text>",
           f"<line x1='16' x2='{w - 16}' y1='58' y2='58' stroke='{C['border']}'/>"]
    head = '"' + "".join(hdr) + '"'
    val = f"\"<text x='16' y='{100 if not beside else 104}' font-size='{T['value']}' font-weight='600' fill='{C['text']}'>\" & {fmtk('_v')} & \"</text>\""
    if py and not beside:
        cmp_ = (f"\"<text x='16' y='124' font-size='{T['compare']}' fill='{C['textMuted']}'>PY: \" & {fmtk('_p')} & "
                f"\" <tspan fill='\" & _cc & \"' font-weight='600'>\" & _arrow & \" \" & _dtxt & \" | \" & "
                f"_ptxt & \"</tspan></text>\"")
    elif py:
        cmp_ = (f"\"<text x='16' y='128' font-size='{T['compare']}' font-weight='600' fill='\" & _cc & \"'>\" & _arrow & \" \" & "
                f"_dtxt & \"</text><text x='16' y='146' font-size='{T['compare']}' fill='\" & _cc & \"'>\" & "
                f"_ptxt & \"</text><text x='16' y='164' font-size='{T['compare']}' "
                f"fill='{C['textMuted']}'>PY: \" & {fmtk('_p')} & \"</text>\"")
    else:
        cmp_ = '""'
    x0, x1 = (w * 0.45, w - 16) if beside else (58 if style == "line-axes-markers" else 16, w - 16)
    y0, y1 = (74, h - 22) if beside else (140, h - 24)
    if style in LABELLED and not beside:         # a row for the 12 px value labels above the tallest mark
        y0 += TEXT_PX["label"] + 4
    if style in ("ranked-bars", "shape-map"):    # one 12 px label per bar: as many bars as fit, never smaller text
        spec = dict(spec, top=max(1, min(int(spec.get("top", 8)), int((y1 - y0) // (TEXT_PX["label"] + 4)))))
    V += [f"VAR _x0 = {x0:g}", f"VAR _cw = {x1 - x0:g}", f"VAR _y1 = {y1:g}", f"VAR _ch = {y1 - y0:g}"]
    body = chart(style, spec, C, V)
    V.append(f'VAR _svg = "<svg xmlns=\'http://www.w3.org/2000/svg\' width=\'{w}\' height=\'{h}\' '
             f'viewBox=\'0 0 {w} {h}\' font-family=\'{font}\'>" & {head} & {val} & {cmp_} & {body} & "</svg>"')
    return "\n".join(V) + '\nRETURN\n    "data:image/svg+xml;utf8," & _svg'


def chart(style, spec, C, V):
    """Append the chart's VARs to V; return the DAX expression of its SVG text."""
    m, py, avg = spec.get("measure"), spec.get("compare"), spec.get("average")
    if style in ("ranked-bars", "shape-map"):
        cat = spec["category"]
        top = int(spec.get("top", 8))
        V += [f"VAR _r = TOPN ( {top}, ADDCOLUMNS ( VALUES ( {cat} ), \"@v\", {m} ), [@v], DESC )",
              "VAR _k = ADDCOLUMNS ( _r, \"@i\", RANKX ( _r, [@v], , DESC, DENSE ) - 1 )",
              "VAR _n = COUNTROWS ( _k )", "VAR _hi = MAXX ( _k, [@v] )",
              "VAR _bh = _ch / MAX ( _n, 1 )"]
        lab = f"{cat}"
        return ("CONCATENATEX ( _k, \"<text x='\" & _x0 & \"' y='\" & ROUND ( _y1 - _ch + ([@i] + 0.7) * _bh, 1 ) & "
                f"\"' font-size='{TEXT_PX['label']}' fill='{C['textMuted']}'>\" & SUBSTITUTE ( {lab}, \"&\", \"&amp;\" ) & \"</text>"
                f"<rect x='\" & ROUND ( _x0 + _cw * 0.38, 1 ) & \"' y='\" & ROUND ( _y1 - _ch + [@i] * _bh + _bh * 0.2, 1 ) & "
                f"\"' width='\" & ROUND ( DIVIDE ( [@v], _hi ) * _cw * 0.62, 1 ) & \"' height='\" & ROUND ( _bh * 0.6, 1 ) & "
                f"\"' rx='2' fill='{C['primary']}'/>\", \"\", [@i], ASC )")
    period = spec["period"]
    cols = f"\"@v\", {m}" + (f", \"@p\", {py}" if py else "") + (f", \"@a\", {avg}" if avg else "")
    V += [f"VAR _t = ADDCOLUMNS ( VALUES ( {period} ), {cols} )",
          f"VAR _k = ADDCOLUMNS ( _t, \"@i\", RANKX ( _t, {period}, , ASC, DENSE ) - 1 )",
          "VAR _n = COUNTROWS ( _k )",
          "VAR _last = MAXX ( _k, [@i] )",
          "VAR _hiV = MAXX ( _k, [@v] )", "VAR _loV = MINX ( _k, [@v] )"]
    hi = "_hiV"
    if py:
        V.append("VAR _hiP = MAXX ( _k, [@p] )")
        hi = "MAX ( _hiV, _hiP )"
    V.append(f"VAR _hi = {hi}")
    col_w = "_cw / MAX ( _n, 1 )"
    bx = f"ROUND ( _x0 + [@i] * {col_w} + {col_w} * 0.18, 1 )"
    bw = f"ROUND ( {col_w} * 0.64, 1 )"
    by = "ROUND ( _y1 - DIVIDE ( [@v], _hi ) * _ch, 1 )"
    bh = "ROUND ( DIVIDE ( [@v], _hi ) * _ch, 1 )"
    lx = f"ROUND ( _x0 + ([@i] + 0.5) * {col_w}, 1 )"
    rect = lambda fill, x=bx, wd=bw, y=by, ht=bh: (  # noqa: E731
        f"\"<rect x='\" & {x} & \"' y='\" & {y} & \"' width='\" & {wd} & \"' height='\" & {ht} & \"' rx='2' fill='\" & {fill} & \"'/>\"")
    label = lambda txt, fill, y=f"ROUND ( _y1 - DIVIDE ( [@v], _hi ) * _ch - 4, 1 )": (  # noqa: E731
        f"\"<text x='\" & {lx} & \"' y='\" & {y} & \"' font-size='{TEXT_PX['label']}' text-anchor='middle' fill='\" & {fill} & \"'>\" & {txt} & \"</text>\"")
    q = lambda c: f'"{C[c]}"'  # noqa: E731
    if style == "column-trend":
        return f"CONCATENATEX ( _k, {rect(q('primary'))}, \"\", [@i], ASC )"
    if style == "labelled-columns":
        qp, qs, qt, qm = q("primary"), q("secondLight"), q("text"), q("textMuted")
        fill = f"IF ( [@i] = _last, {qp}, {qs} )"
        lab = label(fmtk("[@v]"), f"IF ( [@i] = _last, {qt}, {qm} )")
        return f"CONCATENATEX ( _k, {rect(fill)} & {lab}, \"\", [@i], ASC )"
    if style == "highest-lowest-columns":
        qb, qbad, qs = q("brand"), q("bad"), q("secondLight")
        fill = f"SWITCH ( TRUE (), [@v] = _hiV, {qb}, [@v] = _loV, {qbad}, {qs} )"
        hl = label(fmtk("[@v]"), f"IF ( [@v] = _hiV, {qb}, {qbad} )")
        lab = f"IF ( [@v] = _hiV || [@v] = _loV, {hl}, \"\" )"
        return f"CONCATENATEX ( _k, {rect(fill)} & {lab}, \"\", [@i], ASC )"
    if style == "py-paired-columns":
        half = f"ROUND ( {col_w} * 0.34, 1 )"
        px = f"ROUND ( _x0 + [@i] * {col_w} + {col_w} * 0.14, 1 )"
        cx = f"ROUND ( _x0 + [@i] * {col_w} + {col_w} * 0.5, 1 )"
        prev = rect(q("secondLight"), x=px, wd=half, y="ROUND ( _y1 - DIVIDE ( [@p], _hi ) * _ch, 1 )",
                    ht="ROUND ( DIVIDE ( [@p], _hi ) * _ch, 1 )")
        cur = rect(q("primary"), x=cx, wd=half)
        L = TEXT_PX['label']
        legend = (f"\"<rect x='\" & ROUND ( _x0 + _cw - 150, 1 ) & \"' y='64' width='9' height='9' fill='{C['primary']}'/>"
                  f"<text x='\" & ROUND ( _x0 + _cw - 137, 1 ) & \"' y='73' font-size='{L}' fill='{C['textMuted']}'>This year</text>"
                  f"<rect x='\" & ROUND ( _x0 + _cw - 72, 1 ) & \"' y='64' width='9' height='9' fill='{C['secondLight']}'/>"
                  f"<text x='\" & ROUND ( _x0 + _cw - 59, 1 ) & \"' y='73' font-size='{L}' fill='{C['textMuted']}'>Last year</text>\"")
        return f"CONCATENATEX ( _k, {prev} & {cur}, \"\", [@i], ASC ) & {legend}"
    if style == "variance-columns":
        V += ["VAR _dm = MAXX ( _k, ABS ( [@v] - [@p] ) )", "VAR _mid = _y1 - _ch / 2"]
        dy = "DIVIDE ( [@v] - [@p], _dm ) * _ch / 2"
        good = f"{'[@v] - [@p] <= 0' if spec.get('lowerIsBetter') else '[@v] - [@p] >= 0'}"
        fill = f"IF ( {good}, {q('good')}, {q('bad')} )"
        r = rect(fill, y=f"ROUND ( IF ( {dy} >= 0, _mid - {dy}, _mid ), 1 )", ht=f"ROUND ( ABS ( {dy} ), 1 )")
        zero = f"\"<line x1='\" & _x0 & \"' x2='\" & ( _x0 + _cw ) & \"' y1='\" & _mid & \"' y2='\" & _mid & \"' stroke='{C['border']}'/>\""
        return f"{zero} & CONCATENATEX ( _k, {r}, \"\", [@i], ASC )"
    # lines
    px = "ROUND ( _x0 + DIVIDE ( [@i], MAX ( _n - 1, 1 ) ) * _cw, 1 )"
    V.append("VAR _lo = 0")
    py_ = lambda f: f"ROUND ( _y1 - DIVIDE ( {f} - _lo, _hi - _lo ) * _ch, 1 )"  # noqa: E731
    pts = lambda f: f"CONCATENATEX ( _k, {px} & \",\" & {py_(f)}, \" \", [@i], ASC )"  # noqa: E731
    line = lambda f, colour, extra="": (  # noqa: E731
        f"\"<polyline fill='none' stroke='{C[colour]}' stroke-width='2' {extra}points='\" & {pts(f)} & \"'/>\"")
    dot = lambda f, colour, r=3: (  # noqa: E731
        f"CONCATENATEX ( _k, \"<circle cx='\" & {px} & \"' cy='\" & {py_(f)} & \"' r='{r}' fill='{C[colour]}'/>\", \"\" )")
    if style == "line-py-markers":
        return f"{line('[@p]', 'secondLight')} & {dot('[@p]', 'secondLight')} & {line('[@v]', 'primary')} & {dot('[@v]', 'primary')}"
    if style == "line-average-legend":
        L = TEXT_PX['label']
        legend = (f"\"<line x1='\" & ROUND ( _x0 + _cw - 196, 1 ) & \"' x2='\" & ROUND ( _x0 + _cw - 180, 1 ) & \"' y1='69' y2='69' stroke='{C['primary']}' stroke-width='2'/>"
                  f"<text x='\" & ROUND ( _x0 + _cw - 176, 1 ) & \"' y='73' font-size='{L}' fill='{C['textMuted']}'>Monthly</text>"
                  f"<line x1='\" & ROUND ( _x0 + _cw - 104, 1 ) & \"' x2='\" & ROUND ( _x0 + _cw - 88, 1 ) & \"' y1='69' y2='69' stroke='{C['secondLight']}' stroke-width='2' stroke-dasharray='3 2'/>"
                  f"<text x='\" & ROUND ( _x0 + _cw - 84, 1 ) & \"' y='73' font-size='{L}' fill='{C['textMuted']}'>3-month avg</text>\"")
        dash = "stroke-dasharray='3 2' "
        return f"{line('[@v]', 'primary')} & {line('[@a]', 'secondLight', dash)} & {legend}"
    if style == "area-last-value":
        area = (f"\"<polygon fill='{C['brandTint']}' points='\" & _x0 & \",\" & _y1 & \" \" & {pts('[@v]')} & \" \" & "
                f"( _x0 + _cw ) & \",\" & _y1 & \"'/>\"")
        V += ["VAR _lv = MAXX ( FILTER ( _k, [@i] = _last ), [@v] )"]
        lx = "( _x0 + _cw )"
        ly = py_("_lv")
        mark = (f"\"<circle cx='\" & {lx} & \"' cy='\" & {ly} & \"' r='4' fill='{C['primary']}'/>"
                f"<text x='\" & ( {lx} - 6 ) & \"' y='\" & ( {ly} - 9 ) & \"' font-size='{TEXT_PX['label']}' font-weight='600' text-anchor='end' fill='{C['text']}'>\" & {fmtk('_lv')} & \"</text>\"")
        return f"{area} & {line('[@v]', 'primary')} & {mark}"
    if style == "line-high-low":
        mark = lambda which, colour, dy: (  # noqa: E731
            f"CONCATENATEX ( FILTER ( _k, [@v] = {which} ), \"<circle cx='\" & {px} & \"' cy='\" & {py_('[@v]')} & \"' r='4' fill='{C[colour]}'/>"
            f"<text x='\" & {px} & \"' y='\" & ( {py_('[@v]')} {dy} ) & \"' font-size='{TEXT_PX['label']}' font-weight='600' text-anchor='\" & IF ( [@i] = 0, \"start\", IF ( [@i] = _last, \"end\", \"middle\" ) ) & \"' fill='{C[colour]}'>\" & {fmtk('[@v]')} & \"</text>\", \"\" )")
        return f"{line('[@v]', 'primary')} & {mark('_hiV', 'brand', '- 9')} & {mark('_loV', 'bad', '+ 17')}"
    if style == "line-axes-markers":
        V[-1] = "VAR _lo = _loV * 0.9"
        ticks = " & ".join(
            f"\"<line x1='\" & _x0 & \"' x2='\" & ( _x0 + _cw ) & \"' y1='\" & {py_(f'_lo + (_hi - _lo) * {k}')} & \"' y2='\" & {py_(f'_lo + (_hi - _lo) * {k}')} & \"' stroke='{C['border']}'/>"
            f"<text x='\" & ( _x0 - 4 ) & \"' y='\" & ( {py_(f'_lo + (_hi - _lo) * {k}')} + 4 ) & \"' font-size='{TEXT_PX['label']}' text-anchor='end' fill='{C['textMuted']}'>\" & {fmtk(f'_lo + (_hi - _lo) * {k}')} & \"</text>\""
            for k in (0, 0.5, 1))
        xl = (f"CONCATENATEX ( FILTER ( _k, [@i] = 0 || [@i] = _last || [@i] = INT ( _last / 2 ) ), \"<text x='\" & {px} & "
              f"\"' y='\" & ( _y1 + 16 ) & \"' font-size='{TEXT_PX['label']}' text-anchor='middle' fill='{C['textMuted']}'>\" & FORMAT ( {spec['period']}, \"mmm\" ) & \"</text>\", \"\" )")
        return f"{ticks} & {line('[@v]', 'primary')} & {dot('[@v]', 'primary')} & {xl}"
    if style == "chart-beside-value":
        return f"{line('[@v]', 'primary')} & {dot('[@v]', 'primary', 2.5)}"
    if style == "line-trend":
        return line("[@v]", "primary")
    raise CardStyleError(f"{style}: no SVG drawing")


def svg_text_sizes(expr):
    """The font sizes (px) an SVG card measure writes: `font-size='13'` attributes and `font-size:13px` styles. Sizes
    computed in DAX are not seen."""
    return [float(x) for x in re.findall(r"font-size\s*[=:]\s*['\"]?(\d+(?:\.\d+)?)", expr or "")]


def small_text(expr, floor=TEXT_MIN_PX):
    """The sizes under the floor, smallest first (empty when the card's text is all readable)."""
    return sorted({s for s in svg_text_sizes(expr) if s < floor})


# ---------------------------------------------------------------- layout expansion
# A native card chart with a reference label (the PY line) under it drew no chart at 224 px and drew one at 464 px
# (showcase, Desktop 2.160.1151.0, 2026-11-28); without the label it drew at 224 px. Two grid rows, measured.
NATIVE_PY_MIN_H = 464
NATIVE_HEADER_NOTE = "PY comparison header as reference labels (detail text and colour are report measures)"


def header_measures(vid, spec, tokens):
    """{name: DAX} for the native card's PY line: the change text and its good / bad colour."""
    py = spec.get("compare")
    if not py:
        return {}
    m, lower = spec["measure"], bool(spec.get("lowerIsBetter"))
    good, bad = (tokens.get("colors") or {}).get("good", "#026E75"), (tokens.get("colors") or {}).get("bad", "#A84545")
    d = f"{m} - {py}"
    return {f"{vid} change": {"expression": (f"VAR _d = {d}\nVAR _pct = DIVIDE ( _d, {py} )\nRETURN\n    IF ( ISBLANK ( {py} ), BLANK (), "
                              f"IF ( _d >= 0, \"▲ \", \"▼ \" ) & {fmtk_signed('_d')} & \" | \" & FORMAT ( _pct, \"+0.0%;-0.0%\" ) )")},
            f"{vid} change colour": {"expression": f"IF ( {'' if lower else 'NOT '}( {d} < 0 ), \"{good}\", \"{bad}\" )"}}


def expand_layout(layout, tokens, image_props, notes=None):
    """Every visual with `cardStyle` -> plain layout keys (a native trend card with its SVG twin as fallback, or an SVG
    card), plus the report-level measures to write. Returns (visuals, measures, errors)."""
    out, measures, errors = [], {}, []
    for v in layout.get("visuals", []):
        cs = v.get("cardStyle")
        if not cs:
            out.append(v)
            continue
        style = cs.get("style")
        if style in WC.STYLES:                           # v1.13.23: a wireframe's own number card or chip strip
            try:
                out.append(svg_card(v, style, cs, tokens, int(v.get("w", 440)), int(v.get("h", 120)), image_props, measures))
            except CardStyleError as e:
                errors.append(f"{v.get('id')}: {e}")
                out.append(v)
            continue
        if style not in STYLES:
            errors.append(f"{v.get('id')}: cardStyle.style {style!r}: use one of {', '.join(STYLES)}")
            out.append(v)
            continue
        label, method, chart_, _ = STYLES[style]
        w, h = int(v.get("w", 440)), int(v.get("h", 260))
        try:
            svg = svg_card(v, NATIVE_TWIN.get(style, style), cs, tokens, w, h, image_props, measures)
        except CardStyleError as e:
            errors.append(f"{v.get('id')}: {e}")
            out.append(v)
            continue
        if method == "svg":
            svg["build"] = {"method": "svg", "step": 2, "nativeTried": f"new card with a {chart_ or 'line or column'} "
                            "trend chart (preview)", "reason": f"{label}: per-column colours, labels, markers or a "
                            "second series aren't settings any Desktop-made file has shown yet (never invented)",
                            **(v.get("build") or {})}
            out.append(svg)
            continue
        axis = cs.get("category") if style in ("ranked-bars", "shape-map") else cs.get("period")
        nat = {k: x for k, x in v.items() if k != "cardStyle"}
        # the card's own label carries the title: a container title / subtitle above the card left the trend chart
        # no room, and Desktop collapsed it to a line (showcase, Desktop 2.160.1151.0, 2026-11-28); the subtitle stays
        # in the alt text until a Desktop-made card shows a native subtitle line that leaves the chart its room
        nat.setdefault("bindings", {"Data": [{"field": cs["measure"], "displayName": cs.get("title") or cs["measure"]}]})
        nat["trend"] = {"chart": chart_, "axis": axis}
        cont = {k: x for k, x in (nat.get("container") or {}).items() if k not in ("title", "subtitle")}
        if cs.get("subtitle") and cont.get("altText") and cs["subtitle"] not in cont["altText"]:
            cont["altText"] = f"{cont['altText']} ({cs['subtitle']})"
        nat["container"] = cont
        hm = header_measures(v["id"], cs, tokens)
        if hm and h < NATIVE_PY_MIN_H:
            hm = {}
            if notes is not None:
                notes.append(f"{v['id']}: {style} is {h} px tall: the PY line is left out (it took the card chart's "
                             f"room below {NATIVE_PY_MIN_H} px); it is in the alt text, or use the SVG twin")
            cont["altText"] = cont.get("altText", "")
        if hm:
            measures.update(hm)
            names = list(hm)
            nat.setdefault("referenceLabels", {"labels": [{"title": "PY", "value": cs["compare"],
                                                           "detail": f"[{names[0]}]", "detailColor": f"[{names[1]}]"}]})
        nat["build"] = {"method": "native", "step": 1, "reason": f"{label}: the new card's trend chart (preview, "
                        "Desktop 2.160+)", **(v.get("build") or {})}
        nat["fallback"] = {k: x for k, x in svg.items() if k not in ("id", "name", "page", "x", "y", "w", "h", "z")}
        out.append(nat)
    return out, measures, errors


def svg_card(v, style, cs, tokens, w, h, image_props, measures):
    name = cs.get("name") or f"img {v['id']}"
    measures[name] = WC.STYLES[style](cs, tokens, w, h) if style in WC.STYLES else measure(style, cs, tokens, w, h)
    alt = (v.get("container") or {}).get("altText") or v.get("altText") or cs.get("altText")
    if not alt:
        raise CardStyleError("an SVG card is an image: give it alt text that says the number and the change in words "
                             "(container.altText, A-01)")
    out = {k: x for k, x in v.items() if k != "cardStyle"}
    out["template"] = "cardVisual.svg-kpi-card"
    out["bindings"] = {"Data": [f"[{name}]"]}
    props = dict(out.get("props") or {})
    props.setdefault("value.show@default", False)
    props.setdefault("label.show@default", False)
    for k, val in image_props.items():
        props.setdefault(k, val)
    props["image.imageUrl@default"] = {"expr": f"[{name}]"}
    out["props"] = props
    out.pop("sort", None)
    out["cardSvg"] = {"style": style, "measure": name}
    return out
