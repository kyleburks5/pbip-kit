"""v1.13.9: the selections check. After the made-up rows are made, every slicer in layout.json must list values, and
picking a value must change at least one measure that uses it, the way a person clicks through the page:

- the slicer's list: the values of its field the report, page and visual filters let through (a "show items when the
  value is 1" measure filter is worked out per item, as Desktop does);
- two different picks: the page's measures (cards, tables, charts) are worked out with each pick; at least one must
  give a different number.

Runs locally on the made-up rows (daxeval), never against Desktop. Plain lines for the slicers that don't work.
"""
import re

from . import daxeval as DE, names as N, synth as S

SLICERS = ("slicer", "advancedSlicerVisual", "listSlicer")
OPS = {"=": lambda a, b: a == b, "==": lambda a, b: a == b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, "is": lambda a, b: a == b}


def _field(text):
    m = re.fullmatch(r"\s*('(?:[^']|'')+'|[^\[\]]+)?\s*\[([^\]]+)\]\s*", str(text or ""))
    if not m:
        return None, None
    t = m.group(1)
    if t and t.startswith("'"):
        t = t[1:-1].replace("''", "'")
    return (t.strip() if t else None), m.group(2)


def _page(v):
    return v.get("page") or (v.get("id") or "P1-").split("-")[0]


def _bound(v):
    out = []
    for b in (v.get("bindings") or {}).values():
        for it in (b if isinstance(b, list) else [b]):
            out.append(it if isinstance(it, str) else (it or {}).get("field"))
    return [x for x in out if x]


def _measures(m, refs):
    got = []
    for r in refs:
        t, n = _field(r)
        if n and not t and DE.key(n) in m.measures and n not in got:
            got.append(n)
    return got


def _ctx(m, specs):
    """A filter context from layout filter specs (categorical: field + values / invert). Measure filters are left
    to the caller (they apply per slicer item)."""
    ctx = DE.Ctx()
    for f in specs:
        t, col = _field(f.get("field"))
        if not t or not col or f.get("op"):
            continue
        tk = DE.key(N.find(m.tables, t) or t)
        if tk not in m.tables:
            continue
        vals = f.get("values") if isinstance(f.get("values"), list) else [f.get("value")] if "value" in f else []
        if not vals:                                     # a filter whose values a person still has to give
            continue
        allv = set(m.col(m.tables[tk].name, col))
        ctx.filters[(tk, DE.key(col))] = (allv - set(vals)) if f.get("invert") else {x for x in vals if x in allv}
    return ctx


def _value(eng, m, name, ctx):
    hit = m.measures.get(DE.key(name))
    if not hit:
        return None
    try:
        c2 = ctx.copy()
        c2.memo = {}
        return eng.measure(hit[1], c2)
    except (DE.Unsupported, DE.DaxError, ZeroDivisionError, TypeError, ValueError, KeyError, IndexError):
        return "__error__"


def check(c, g, values, layout):
    """[{visual, field, listed, changes, why}] for every slicer in the layout (why: None when it works)."""
    if not layout:
        return []
    m = DE.Model(c, g, values)
    eng = DE.Engine(m)
    report = ((layout.get("report") or {}).get("filters")) or []
    pages = layout.get("pages") or {}
    visuals = layout.get("visuals") or []
    out = []
    for v in visuals:
        if v.get("type") not in SLICERS:
            continue
        refs = _bound(v)
        t, col = _field(refs[0]) if refs else (None, None)
        res = {"visual": v.get("id"), "field": refs[0] if refs else None, "listed": 0, "changes": None, "why": None}
        out.append(res)
        tk = DE.key(N.find(m.tables, t or "") or t or "")
        if not t or tk not in m.tables or not m.tables[tk].has(col):
            res["why"] = "its field isn't in the made-up model"
            continue
        page = _page(v)
        specs = list(report) + list((pages.get(page) or {}).get("filters") or [])
        own = list(v.get("filters") or [])
        ctx = _ctx(m, specs + [f for f in own if not f.get("op")])
        listed = eng.values(m.tables[tk].name, col, ctx).rows
        items = [r[0] for r in listed if r[0] is not None and r[0] != ""]
        for f in own:                                   # "show items when the value is 1": per item, as Desktop does
            ft, fm = _field(f.get("field"))
            if not f.get("op") or ft or DE.key(fm) not in m.measures:
                continue
            op = OPS.get(str(f["op"]).lower())
            if not op:
                continue
            keep = []
            for it in items:
                c2 = ctx.copy()
                c2.filters[(tk, DE.key(col))] = {it}
                got = _value(eng, m, fm, c2)
                try:
                    if got not in (None, "__error__") and op(got, f.get("value")):
                        keep.append(it)
                except TypeError:
                    pass
            items = keep
        res["listed"] = len(items)
        if not items:
            res["why"] = ("it lists no values" + (" (its own filter leaves none)" if own else
                                                  " under the report and page filters"))
            continue
        page_names = []
        for w in visuals:                                # the page's measures (never the slicer itself)
            if w is v or _page(w) != page or w.get("type") in SLICERS:
                continue
            page_names += [x for x in _measures(m, _bound(w)) if x not in page_names]
        # v1.13.14: only the measures the slicer's field reaches (strip text and numbers from tables it doesn't
        # filter are left out)
        names = [n for n in page_names if depends(m, eng, n, tk, col)]
        res["compared"], res["leftOut"] = names, len(page_names) - len(names)
        if not page_names:
            res["changes"] = None
            continue
        picks = items[:2] if len(items) >= 2 else items
        if len(picks) < 2:
            res["changes"] = None
            res["why"] = None
            res["note"] = "it lists one value only"
            continue
        seen = []
        for p_ in picks:
            c2 = ctx.copy()
            c2.filters[(tk, DE.key(col))] = {p_}
            seen.append({n: _value(eng, m, n, c2) for n in names})
        names = [n for n in names if all(x[n] != "__error__" for x in seen)]   # only what the check can work out
        res["leftOut"] += len(res["compared"]) - len(names)
        res["compared"] = names
        if not names:                                    # v1.13.14: said as not checked, never as a fault
            res["changes"] = None
            res["unchecked"] = (f"none of the {res['leftOut']} measure{'s' if res['leftOut'] != 1 else ''} on its "
                                "page depends on its field in a way the check can work out")
            continue
        seen = [tuple(x[n] for n in names) for x in seen]
        res["changes"] = seen[0] != seen[1]
        if not res["changes"]:
            res["why"] = (f"picking {_show(picks[0])} or {_show(picks[1])} gives the same numbers on its page "
                          f"({', '.join(names[:3])})")
    return out


def depends(m, eng, name, tk, col):
    """v1.13.14: True when the measure (or a measure it calls) reads the slicer's column, or a table a filter on that
    column reaches over the model's relationships."""
    from . import tmdl
    hit = m.measures.get(DE.key(name))
    if not hit:
        return False
    ctx = DE.Ctx()
    ctx.filters[(tk, DE.key(col))] = set()
    for text in DE._measure_texts(m, hit[1]):
        for t, x in tmdl.references(text)[0]:
            if not t:
                continue
            rk = DE.key(N.find(m.tables, t) or t)
            if rk == tk or (rk in m.tables and eng.filtered(rk, ctx, frozenset())):
                return True
        for t in m.tables.values():                      # a table named on its own (COUNTROWS ( 'Date Table' ))
            if re.search(r"(?<![\w\['])" + re.escape(t.name) + r"(?![\w\]])|'" + re.escape(t.name.replace("'", "''"))
                         + r"'(?!\s*\[)", tmdl.strip_dax(text)[0]):
                rk = DE.key(t.name)
                if rk == tk or eng.filtered(rk, ctx, frozenset()):
                    return True
    return False


TOP_TRIES = 12      # v1.13.17: members tried for the extra-row check, busiest first


def extra_row_check(c, g, values, layout):
    """v1.13.11: a lookup built from a fact column plus rows it adds itself ("Others"), related both ways: the measures
    a visual shows beside the lookup's column are worked out twice, once with the fact's top member picked and once
    with the added row picked, as a person clicks. At least one pick must give each measure a value; the lines say
    what both gave. [{visual, field, picks, why, note}]."""
    from . import synthgen as G
    if not layout:
        return []
    m = DE.Model(c, g, values)
    eng = DE.Engine(m)
    out = []
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
        tb = c["tables"].get(tt) or {}
        if tb.get("source") != "calculated" or ft not in G.dax_tables(c, tb.get("expression")):
            continue
        extras = G.extra_rows(c, tt)
        made = (values.get(ft) or {}).get(fc) or []
        if not extras or not made:
            continue
        counts = {}
        for x in made:
            counts[x] = counts.get(x, 0) + 1
        ranked = sorted(counts, key=lambda x: (-counts[x], str(x)))[:TOP_TRIES]   # v1.13.17: the busiest members,
        top = ranked[0]                                     # tried in turn (even made-up rows tie on counts)
        tk = DE.key(N.find(m.tables, tt) or tt)
        for v in layout.get("visuals") or []:
            refs = _bound(v)
            if not any(_field(x) == (tt, tc) or (_field(x)[0] and N.same(_field(x)[0], tt)) for x in refs):
                continue
            names = _measures(m, refs)
            if not names:
                continue
            def pick(p_):
                c2 = DE.Ctx()
                c2.filters[(tk, DE.key(tc))] = {p_}
                return {n: _value(eng, m, n, c2) for n in names}
            top_vals = None
            for cand in ranked:                               # a member the measures show, as a person clicks one
                top_vals = pick(cand)
                top = cand
                if any(x not in (None, "__error__") for x in top_vals.values()):
                    break
            picks = {top: top_vals, extras[0]: pick(extras[0])}
            dead = [n for n in names if all(picks[p_][n] in (None, "__error__") for p_ in picks)]
            res = {"visual": v.get("id"), "field": f"{tt}[{tc}]", "picks": picks, "why": None}
            if dead:
                res["why"] = (f"{', '.join(dead)} gives no value with {_show(top)} or {_show(extras[0])} picked")
            else:
                res["note"] = "; ".join(f"{_show(p_)} picked: " + ", ".join(
                    f"{n} {_num(x)}" for n, x in vals.items()) for p_, vals in picks.items())
            out.append(res)
    return out


def _num(x):
    if x in (None, "__error__"):
        return "blank" if x is None else "fails"
    return f"{x:,.2f}" if isinstance(x, float) else str(x)


def _show(v):
    return str(v)


def lines(res):
    """Plain lines: one summary, then each slicer that doesn't work."""
    if not res:
        return []
    picks = [r for r in res if "picks" in r]          # v1.13.11: the added-row check, said apart
    res = [r for r in res if "picks" not in r]
    extra = [f"picked twice, {r['field']} ({r['visual']}): " + (r.get("note") or r["why"]) for r in picks]
    if not res:
        return extra
    bad = [r for r in res if r.get("why")]
    open_ = [r for r in res if r.get("unchecked")]
    n = len(res)
    head = (f"Selections: {n} slicer{'s' if n != 1 else ''} checked" +
            (": each lists values and picking one changes a number on its page" if not bad else
             f": {len(bad)} don't work") +
            (f"; {len(open_)} couldn't be checked." if open_ else "."))
    out = [head]
    for r in bad:
        out.append(f"slicer {r['visual']} ({r['field']}): {r['why']}")
    for r in open_:
        out.append(f"slicer {r['visual']} ({r['field']}) couldn't be checked: {r['unchecked']}")
    return out + extra
