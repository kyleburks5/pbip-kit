"""v1.13.22: measures a wireframe asks for that the model doesn't have (blind builds: only the model script exists).

For each measure the layout names (from the wireframe) that is neither a model measure nor one of the report's own:
1. a model measure of that name (case aside) is used as it is;
2. else the closest model measure, when one is close (NEAR), is asked about in the approval window ("use the model's
   [X]" first, or "write a new one"), never written over;
3. else the kit writes one, saved in the report only (reportExtensions.json), never in the model: the plan's own
   formula (layout `kitMeasures: {name: {expression, formatString?}}`, checked against the model), or one the name
   says plainly ("Total X", "Average X", "Count of X", ...: one column of that name, of the right type). Each is
   marked: display folder FOLDER and a description saying so. The approval window lists every one in plain words,
   with its formula and the model columns it reads;
4. else it is listed: no model measure and no formula the kit can be sure of (the plan must give one).

The answers to the window's questions are kept in design/specs/kit-measures.json.
"""
import json
import re

from . import names as N

FOLDER = "Kit-written"
NEAR = 0.8
ANSWERS = "kit-measures.json"
FIELD = "measure:[{}]"
NUMERIC = ("int64", "decimal", "double")
PATTERNS = (                                     # (words, function, column kinds); X is the column, table or both
    (r"(?:total|sum(?: of)?)\s+(.+)|(.+?)\s+(?:total|sum)", "SUM", NUMERIC),
    (r"(?:average|avg|mean)(?: of)?\s+(.+)|(.+?)\s+(?:average|avg|mean)", "AVERAGE", NUMERIC),
    (r"(?:min|minimum|lowest)(?: of)?\s+(.+)|(.+?)\s+(?:min|minimum)", "MIN", NUMERIC + ("dateTime",)),
    (r"(?:max|maximum|highest|latest)(?: of)?\s+(.+)|(.+?)\s+(?:max|maximum)", "MAX", NUMERIC + ("dateTime",)),
    (r"(?:count|number|#)(?: of)?\s+(.+)|(.+?)\s+count", "COUNT", None),
)


def _q(t):
    return "'" + t.replace("'", "''") + "'"


def measures_of(c):
    return {m: t for t, tb in c["tables"].items() for m in (tb.get("measures") or {})}


def wanted(c, layout):
    """[name] of the measures the layout names that aren't the model's columns (in order, once each)."""
    from . import synth as S
    out = []
    for t, n in S.layout_refs(layout or {}):
        tt = N.find(c["tables"], t) if t else None
        if t and tt and N.find(c["tables"][tt]["columns"], n):
            continue                                 # a column
        if t and not tt and not t.strip():
            t = None
        if not t and any(N.find(tb["columns"], n) for tb in c["tables"].values()) and \
                not N.find(measures_of(c), n):
            continue                                 # a bare [Column] (a row's own column)
        if not any(N.same(n, x) for x in out):
            out.append(n)
    return out


def answers(root):
    from . import synth as S
    if not root:
        return {}
    return (S.read_json(S.specs(root) / ANSWERS) or {}).get("answers") or {}


def record(root, picks):
    """The window's answers ({"measure:[W]": "model" | "write"}) kept for the build."""
    from . import synth as S
    f = S.specs(root) / ANSWERS
    d = S.read_json(f) or {}
    a = d.setdefault("answers", {})
    for k, v in picks.items():
        m = re.fullmatch(r"measure:\[(.+)\]", k)
        if m and v in ("model", "write"):
            a[N.key(m.group(1))] = v
    S.write_json(f, d)


def _cols(c, name, kinds):
    hits = [(t, x) for t, tb in c["tables"].items() for x, col in tb["columns"].items()
            if N.same(x, name) and (kinds is None or col.get("type") in kinds)]
    return hits[0] if len(hits) == 1 else None


def derive(c, name):
    """(expression, formatString) when the name says plainly what it is, on exactly one column (or table) of the
    model; else None."""
    words = re.sub(r"\s+", " ", str(name)).strip()
    for pat, fn, kinds in PATTERNS:
        m = re.fullmatch(pat, words, re.I)
        if not m:
            continue
        x = (m.group(1) or m.group(2) or "").strip()
        if fn == "COUNT":
            t = N.find(c["tables"], x)
            if t:
                return f"COUNTROWS ( {_q(t)} )", "#,0"
            hit = _cols(c, x, None)
            return (f"DISTINCTCOUNT ( {_q(hit[0])}[{hit[1]}] )", "#,0") if hit else None
        hit = _cols(c, x, kinds)
        if not hit:
            return None
        typ = c["tables"][hit[0]]["columns"][hit[1]].get("type")
        fmt = "#,0" if fn in ("SUM", "MIN", "MAX") and typ == "int64" else \
            "yyyy-mm-dd" if typ == "dateTime" else "#,0.00"
        return f"{fn} ( {_q(hit[0])}[{hit[1]}] )", fmt
    return None


def reads(c, expr, also=()):
    """(columns "Table[Column]", model measures) a formula reads."""
    from . import synthreport as RP
    cols, ms = [], []
    mm = measures_of(c)
    for m in RP.REFS.finditer(RP.STRINGS.sub(" ", expr or "")):
        qt, qn, ut, un, bare = m.groups()
        if bare is not None:
            hit = N.find(mm, bare)
            if hit and hit not in ms:
                ms.append(hit)
            continue
        t, n = (qt.replace("''", "'"), qn) if qt is not None else (ut, un)
        tt = N.find(c["tables"], t)
        if tt and n:
            col = N.find(c["tables"][tt]["columns"], n)
            if col and f"{tt}[{col}]" not in cols:
                cols.append(f"{tt}[{col}]")
            elif N.find(c["tables"][tt].get("measures") or {}, n) and n not in ms:
                ms.append(N.find(c["tables"][tt]["measures"], n))
    return cols, ms


def entry(c, name, expr, fmt=None):
    """The report-level measure the kit writes, marked as kit-written."""
    from . import daxtype as DT
    cols, ms = reads(c, expr)
    homes = [x.split("[", 1)[0] for x in cols] + [measures_of(c)[m] for m in ms]
    table = homes[0] if homes else next((t for t, tb in c["tables"].items() if tb.get("measures")), next(iter(c["tables"])))
    uses = ", ".join(cols + [f"[{m}]" for m in ms]) or "no model column"
    e = {"expression": expr, "table": table, "dataType": "Text" if DT.is_text_expression(expr) else "Double",
         "displayFolder": FOLDER,
         "description": (f"Kit-written: the model has no measure called {name}, so the kit wrote this one ({expr}); "
                         f"it reads {uses}. Saved in this report only, never in the model."),
         "columns": cols, "measures": ms}
    if fmt:
        e["formatString"] = fmt
    return e


def resolve(c, layout, answered=None, report_ms=()):
    """{"model": {wanted: model measure}, "ask": [{wanted, closest, score}], "write": {name: entry},
    "cannot": [names]} for the measures the layout names (see the module notes)."""
    from . import bind as BD, synthreport as RP
    answered = answered or {}
    mm = measures_of(c)
    given = (layout or {}).get("kitMeasures") or {}
    out = {"model": {}, "ask": [], "write": {}, "cannot": []}
    for n in wanted(c, layout):
        hit = N.find(mm, n)
        if hit:
            out["model"][n] = hit
            continue
        if any(N.same(n, r) for r in report_ms):
            continue
        g = N.find(given, n)
        ans = answered.get(N.key(n))
        if g is None:
            score, close = BD.best(n, list(mm), floor=NEAR)
            if close and ans != "write":
                if ans == "model":
                    out["model"][n] = close
                else:
                    out["ask"].append({"wanted": n, "closest": close, "score": round(score, 2)})
                continue
            d = derive(c, n)
            if d:
                out["write"][n] = entry(c, n, *d)
            else:
                out["cannot"].append(n)
            continue
        expr = (given[g] or {}).get("expression") or ""
        if not expr or RP.missing(c, expr, also=list(report_ms) + list(given)):
            out["cannot"].append(n)
            continue
        out["write"][n] = entry(c, n, expr, (given[g] or {}).get("formatString"))
    return out


def renames(res):
    """{wanted: model measure} where the names differ (the layout's binding is pointed at the model's)."""
    return {k: v for k, v in res["model"].items() if k != v}


def rebind(layout, names):
    """A copy of the layout with each [wanted] (and Table[wanted]) binding pointed at the model's measure."""
    if not names:
        return layout
    text = json.dumps(layout, ensure_ascii=False)
    for w, m in names.items():
        text = re.sub(r"\[" + re.escape(w) + r"\]", "[" + m.replace("\\", "\\\\") + "]", text, flags=re.I)
    return json.loads(text)


# ---------------------------------------------------------------- the approval window
def _state(root):
    from . import synth as S, synthreport as RP
    c = S.read_json(S.specs(root) / "contract.json")
    lay = S.read_json(S.specs(root) / "layout.json")
    if not c or not isinstance(lay, dict):
        return None
    return resolve(c, lay, answers(root), report_ms=RP.gather(root, lay))


def window_rows(root):
    """One row per near match: use the model's measure (first, the default) or write a new one."""
    r = _state(root)
    return [{"field": FIELD.format(a["wanted"]), "decided": False,
             "label": f"The wireframe asks for [{a['wanted']}]; the model has [{a['closest']}]",
             "options": [("model", f"use the model's [{a['closest']}]"), ("write", "write a new one in the report")],
             "default": "model"} for a in (r or {}).get("ask") or []]


def window_lines(root):
    """Every kit-written measure in plain words, with its formula and the model columns it reads."""
    r = _state(root)
    if not r or not (r["write"] or r["cannot"]):
        return []
    out = []
    if r["write"]:
        out.append(f"Kit-written measures ({len(r['write'])}; saved in the report only, never in the model; display "
                   f"folder {FOLDER}):")
        for k, e in r["write"].items():
            uses = ", ".join(e["columns"] + [f"[{m}]" for m in e["measures"]]) or "no model column"
            out.append(f"  {k} = {e['expression']} (uses {uses})")
    if r["cannot"]:
        out.append(f"Not in the model, and no formula the kit can be sure of ({len(r['cannot'])}): "
                   + ", ".join(f"[{k}]" for k in r["cannot"]) + ". The plan must give each one's formula.")
    return out


def as_extension(name, e):
    """The reportExtensions.json entry (without the kit's own notes)."""
    x = {k: v for k, v in e.items() if k not in ("columns", "measures")}
    x["name"] = name
    return x

