"""v1.13.23 (Part C): what the made-up rows must hold so that no visual is empty.

- the years (C1): generate.json's own settings first (`dateRange` with `dateRangeSet`, or `years`), else every year the
  report shows (headings, year buttons, slicer and filter values, a chart's months in the wireframe) and the DAX names;
  with neither, the kit's one default, synthvalues.default_range: the last five years;
- the values (C2): every value a filter or a slicer keeps, beside the ones the formulas compare with; one that can't be
  added (a typed-in, calculated or date table's column) is listed;
- the shares (C3): `skewed` and `weights`: keys and categories uneven, as real ones are, with a floor per value;
- declared ranges (C4): a visual's `expect` in layout.json: {"Table[Column]": {"min": 0, "max": 50}, {"values": [0, 1]}
  or {"unique": true}};
- the labels (C5): never a "Value 3" beside a real label;
- the bindings (C6): tables whose rows are all the same, measures a slicer can't change, slicers with no path.

Decided from values, types, formulas and settings, never from a table's or a column's name.
"""
import datetime as dt, re

from . import daxeval as DE, names as N, synthselect as SS, synthvalues as SV, tmdl

YEAR = re.compile(r"(?:19|20)\d\d")
SPAN = re.compile(r"((?:19|20)\d\d)\s*(?:-|–|—|to)\s*((?:19|20)\d\d)")
WORD_KEYS = ("displayName", "title", "subtitle", "text", "items", "heading")
PAIRS = {"y": "N", "n": "Y", "yes": "No", "no": "Yes", "t": "F", "f": "T", "true": "False", "false": "True", "active": "Inactive",
         "inactive": "Active", "open": "Closed", "closed": "Open", "pass": "Fail", "fail": "Pass", "on": "Off", "off": "On"}
OTHER = "Other"


# ---------------------------------------------------------------- years
def _years(v, out):
    if isinstance(v, bool):
        return
    if isinstance(v, int) and 1950 <= v <= 2099:
        out.add(v)
    elif isinstance(v, str):
        t = v.strip()
        if YEAR.fullmatch(t):
            out.add(int(t))
        for a, b in SPAN.findall(t):
            if 0 <= int(b) - int(a) <= 30:
                out.update(range(int(a), int(b) + 1))


def shown_years(layout):
    """Every year the report's headings, buttons, filters and slicer picks name."""
    out = set()

    def walk(x, key=None):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif key in WORD_KEYS or key in ("values", "value"):
            if key in WORD_KEYS and not isinstance(x, str):
                return
            _years(x, out)
    for v in (layout or {}).get("visuals") or []:
        walk({k: v.get(k) for k in ("bindings", "items", "text", "container", "selection", "filters")})
    for p in ((layout or {}).get("pages") or {}).values():
        walk({"filters": (p or {}).get("filters"), "title": (p or {}).get("displayName")})
    walk({"filters": ((layout or {}).get("report") or {}).get("filters")})
    return out


def date_range(c, g, layout=None, today=None, exprs=None):
    """([first, last], why): whole years."""
    g = g or {}
    this = (today or dt.date.today()).year
    if g.get("dateRange") and g.get("dateRangeSet"):
        a, b = (int(str(x)[:4]) for x in g["dateRange"])
        return _whole(a, b), "the project's own settings"
    if g.get("years"):
        y = g["years"]
        if isinstance(y, list):
            return _whole(min(y), max(y)), "the project's own settings"
        return _whole(this - int(y) + 1, this), "the project's own settings"
    shown = {y for y in shown_years(layout) if y <= this + 1}
    named = SV.literal_years(exprs if exprs is not None else _exprs(c), today)
    months = ((layout or {}).get("wireframe") or {}).get("months") or 0
    if len(shown) > 1:
        lo, hi, why = min(shown), max(shown), "the years the report shows"
    elif g.get("dateRange"):
        lo, hi = (int(str(x)[:4]) for x in g["dateRange"])
        why = "the project's plan"
    else:
        lo, hi = (int(x[:4]) for x in SV.default_range(today))
        why = "the kit's default, the last five years"
    if shown | named:
        lo2, hi2 = min(shown | named | {lo}), max(shown | named | {hi})
        if (lo2, hi2) != (lo, hi):
            lo, hi, why = lo2, hi2, why + ", with the years the formulas and filters name"
    if months > (hi - lo + 1) * 12:
        lo, why = hi - -(-months // 12) + 1, why + f", and the {months} months a chart shows"
    from .synthpipe import CEILING
    lo = max(lo, hi - CEILING // 366 + 1)
    return _whole(lo, hi), why


def _whole(a, b):
    return [f"{a}-01-01", f"{b}-12-31"]


def _exprs(c):
    out = []
    for t, tb in c["tables"].items():
        out += [(f"measure {m}", e.get("expression")) for m, e in (tb.get("measures") or {}).items()]
        out += [(f"column {t}[{x}]", e["expression"]) for x, e in (tb.get("columns") or {}).items() if e.get("expression")]
        if tb.get("source") == "calculated":
            out.append((f"table {t}", tb.get("expression")))
    return [(w, e) for w, e in out if e]


# ---------------------------------------------------------------- values the report needs
def field_of(c, text):
    t, x = SS._field(text)
    tt = N.find(c["tables"], t) if t else None
    xx = N.find(c["tables"][tt]["columns"], x) if tt else None
    return (tt, xx) if xx else None


def needed(c, g, layout, report_exprs=()):
    """{(table, column): [values]} the report keeps or picks, its own measures' literals and the plan's values."""
    from . import synthgen as G
    out = {k: list(v) for k, v in G.plan_values(c, g or {}).items()}
    lay = layout or {}
    specs = list((lay.get("report") or {}).get("filters") or [])
    for p in (lay.get("pages") or {}).values():
        specs += list((p or {}).get("filters") or [])
    for v in lay.get("visuals") or []:
        specs += list(v.get("filters") or []) + ([v["selection"]] if isinstance(v.get("selection"), dict) else [])
    for f in specs:
        if not isinstance(f, dict) or f.get("op") or f.get("invert"):
            continue
        k = field_of(c, f.get("field"))
        vals = f["values"] if isinstance(f.get("values"), list) else [f["value"]] if "value" in f else []
        if k:
            out.setdefault(k, []).extend(x for x in vals if x is not None and x != "" and x not in out[k])
    if report_exprs:
        for k, e in SV.filter_literals(c, report_exprs, list(c["tables"]))[0].items():
            out.setdefault(k, []).extend(x for x in e["values"] if x not in out[k])
    return {k: v for k, v in out.items() if v}


def missing(need, vals, c):
    """Plain lines: the values the report keeps that the made-up rows don't hold, and why."""
    out = []
    for (t, x), vs in need.items():
        have = (vals.get(t) or {}).get(x)
        if have is None:
            if (c["tables"].get(t, {}).get("columns", {}).get(x) or {}).get("expression"):
                continue                                 # a calculated column: Desktop works it out
            have = []
        keys = {str(h)[:10] if isinstance(h, (dt.date, dt.datetime)) else DE.jk(h) for h in have}
        gone = [v for v in vs if DE.jk(v) not in keys and str(v)[:10] not in keys and
                not (isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) in {float(h) for h in have if isinstance(h, (int, float))})]
        if gone:
            kind = c["tables"].get(t, {}).get("source")
            why = "its rows are typed into the model" if kind in ("enterData", "typed") else \
                  "its rows come from the model's own formula" if kind == "calculated" else \
                  "the column can't hold that value (another type, or filled from a date or a key)"
            out.append(f"{t}[{x}]: the report keeps {len(gone)} value(s) the made-up rows can't hold: {why}")
    return out


# ---------------------------------------------------------------- shares
def weights(n, r, steep=0.75):
    """n uneven shares that add up to 1: a few large, many small, as real keys and categories are."""
    w = [1 / (k + 1) ** steep for k in range(n)]
    r.shuffle(w)
    s = sum(w)
    return [x / s for x in w]


def skewed(pool, n, r, floor=3):
    """n draws from pool: each value at least `floor` times when there is room, the rest by uneven shares."""
    k = len(pool)
    if k < 2 or n < k * floor:
        out = (pool * (n // max(k, 1) + 1))[:n]
    else:
        out = pool * floor
        out += r.choices(pool, weights=weights(k, r), k=n - len(out))
    r.shuffle(out)
    return out


def companions(lits):
    """The other values of a text column a formula or a filter names values of: real words, never "Value 3"."""
    low = {str(v).strip().lower() for v in lits}
    if len(lits) == 1 and (o := PAIRS.get(next(iter(low)))):
        v = str(lits[0])
        return [o.upper() if v.isupper() and len(v) > 1 else o.lower() if v.islower() else o]
    return [OTHER if OTHER.lower() not in low else "All others"]


def labelled(lits, n, r, whole=False):
    """A text or code column whose values the formulas or filters name: the named ones take most rows, unevenly (the
    first named the largest share), the rest go to one plain other value; every value is there."""
    rest = [] if whole else companions(lits)             # `whole`: the project's settings give the full list
    return spread(list(lits), rest, n, r, 0.45 if len(lits) == 1 and rest else 0.8)   # one named value: never nearly all


def spread(lits, rest, n, r, most=0.8):
    w = [1 / (k + 1) ** 0.6 for k in range(len(lits))]
    s = sum(w)
    share = [most * x / s for x in w] + [(1 - most) / max(len(rest), 1)] * len(rest)
    pool = list(lits) + list(rest)
    first = pool[:n]
    return first + r.choices(pool, weights=share, k=n - len(first))


# ---------------------------------------------------------------- declared ranges
def expected(c, layout):
    """({(table, column): spec}, [lines about the ones that can't be used]) from each visual's `expect`."""
    out, said = {}, []
    for v in (layout or {}).get("visuals") or []:
        for f, e in (v.get("expect") or {}).items():
            k, vid = field_of(c, f), v.get("id")
            e = {"min": e[0], "max": e[1]} if isinstance(e, list) and len(e) == 2 else e
            if not k:
                said.append(f"{vid}: expect {f}: not a column of the model (a range can be set on a column, not on a measure)")
            elif not isinstance(e, dict) or not (e.get("values") or e.get("unique") or ("min" in e and "max" in e)):
                said.append(f"{vid}: expect {f}: give min and max, values, or unique: true")
            elif k in out and out[k] != e:
                said.append(f"{vid}: expect {f}: another visual expects something else of it; the first one is used")
            elif c["tables"][k[0]]["columns"][k[1]].get("expression"):
                said.append(f"{vid}: expect {f}: the model works this column out itself")
            else:
                out[k] = e
    return out, said


def in_range(e, typ, n, r, dates=()):
    """n values of a column's type inside a declared range, or None when the type can't follow it."""
    from . import synthpipe as SP
    if e.get("unique"):
        return SP.key_values(typ, n, list(dates))
    if e.get("values"):
        vs = [x for x in (SP.fits(v, typ) for v in e["values"]) if x is not None]
        return spread(vs, [], n, r, 1.0) if vs else None
    try:
        lo, hi = float(e["min"]), float(e["max"])
    except (TypeError, ValueError):
        return None
    if typ == "int64":
        lo, hi = int(-(-lo // 1)), int(hi // 1)
        return [lo, hi][:n] + [r.randint(lo, hi) for _ in range(max(n - 2, 0))] if lo <= hi else None
    if typ in ("double", "decimal"):
        return [lo, hi][:n] + [round(r.uniform(lo, hi), 2) for _ in range(max(n - 2, 0))]
    return None


# ---------------------------------------------------------------- bindings
MAX_ROWS = 12


def binding_warnings(c, g, vals, layout, most_seconds=20):
    """C6: plain lines about bindings that look wrong on the made-up rows. Never stops anything."""
    import time
    if not layout:
        return []
    end = time.monotonic() + most_seconds
    m = DE.Model(c, g, vals)
    eng = DE.Engine(m)
    visuals = [v for v in layout.get("visuals") or [] if isinstance(v, dict)]
    out, slicers = [], []
    for v in visuals:
        if v.get("type") not in SS.SLICERS:
            continue
        refs = SS._bound(v)
        t, x = SS._field(refs[0]) if refs else (None, None)
        tk = DE.key(N.find(m.tables, t or "") or t or "")
        if t and tk in m.tables and m.tables[tk].has(x):
            slicers.append((v, refs[0], tk, x))
    off = set()
    for page in (layout.get("pages") or {}).values():
        for it in (page or {}).get("interactions") or []:
            if it.get("type") == "NoFilter":
                ts = it.get("targets", it.get("target"))
                off |= {(it.get("source"), x) for x in (ts if isinstance(ts, list) else [ts])}
    for v in visuals:
        names = SS._measures(m, SS._bound(v))
        if v.get("type") in SS.SLICERS or not names:
            continue
        mine = [s for s in slicers if SS._page(s[0]) == SS._page(v) and (s[0].get("id"), v.get("id")) not in off and (s[0].get("id"), "*") not in off]
        dead = {}
        for s, f, tk, x in mine:
            stuck = [n for n in names if not SS.depends(m, eng, n, tk, x)]
            if len(stuck) == len(names):
                dead[f] = s.get("id")
        for f, sid in dead.items():
            out.append({"kind": "slicer with no path", "visual": v.get("id"), "slicer": sid,
                        "line": f"{v.get('id')}: the slicer {f} ({sid}) can't change it: no relationship leads from that field to "
                                f"{', '.join(names[:3])}. Is the field from the right table?"})
        if mine and len(dead) == len(mine):
            out.append({"kind": "measure no slicer changes", "visual": v.get("id"),
                        "line": f"{v.get('id')}: none of the page's slicers changes {', '.join(names[:3])}"})
        if v.get("type") in ("tableEx", "pivotTable") and time.monotonic() < end:
            line = same_rows(c, m, eng, v, names)
            if line:
                out.append({"kind": "every row the same", "visual": v.get("id"), "line": line})
    return out


def same_rows(c, m, eng, v, names):
    cols = []
    for ref in SS._bound(v):
        t, x = SS._field(ref)
        tk = DE.key(N.find(m.tables, t or "") or "") if t else None
        if tk in m.tables and m.tables[tk].has(x):
            cols.append((tk, x, ref))
    if not cols:
        return None
    tk, x, ref = cols[0]
    items = [r[0] for r in eng.values(m.tables[tk].name, x, DE.Ctx()).rows if r[0] not in (None, "")][:MAX_ROWS]
    if len(items) < 2:
        return None
    rows = []
    for it in items:
        ctx = DE.Ctx()
        ctx.filters[(tk, DE.key(x))] = {it}
        rows.append(tuple(SS._value(eng, m, n, ctx) for n in names))
    if any("__error__" in r for r in rows):
        ok = [k for k in range(len(names)) if all(r[k] != "__error__" for r in rows)]
        rows = [tuple(r[k] for k in ok) for r in rows]
        if not ok:
            return None
    if len(set(rows)) > 1 or not rows[0]:
        return None
    if all(a is None for a in rows[0]):
        return f"{v.get('id')}: every row of {ref} is blank"
    return f"{v.get('id')}: every row of {ref} shows the same numbers: {', '.join(names[:3])} may not be related to it"
