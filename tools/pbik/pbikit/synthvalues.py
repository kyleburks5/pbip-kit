"""v1.13.5: made-up values that make the real measures work (docs/design/synth-to-live.md).

The structure comes from the model; only values are invented. This module reads what the model's own DAX expects:
the literal values its measure filters and calculated columns compare with ("Y", "Drug", "Female"), the numbers they
compare with (> 500), the years they name (2024, DATE ( 2023, 1, 1 ), a fixed CALENDAR). Nothing that looks like
personal data is ever copied. v1.13.18: the label list picked by a column's name is gone (no route used it since
v1.13.17); a column's name never decides its values.
"""
import datetime as dt, re

from . import names as N, tmdl

REF = r"('(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[([^\]]+)\]"
STR = r'"((?:[^"]|"")*)"'
NUM = r"(-?\d+(?:\.\d+)?)"


def _clean(expr):
    """The DAX without comments, string literals kept."""
    out, k, n = [], 0, len(expr or "")
    while k < n:
        if expr.startswith("//", k) or expr.startswith("--", k):
            j = expr.find("\n", k)
            k = n if j < 0 else j
        elif expr.startswith("/*", k):
            j = expr.find("*/", k + 2)
            k = n if j < 0 else j + 2
        elif expr[k] == '"':
            j = k + 1
            while j < n and not (expr[j] == '"' and not expr.startswith('""', j)):
                j += 2 if expr.startswith('""', j) else 1
            out.append(expr[k:j + 1])
            k = j + 1
        else:
            out.append(expr[k])
            k += 1
    return "".join(out)


def _value(x):
    x = x.strip()
    m = re.fullmatch(STR, x)
    if m:
        return m.group(1).replace('""', '"')
    if re.fullmatch(NUM, x):
        return int(x) if re.fullmatch(r"-?\d+", x) else float(x)
    if re.fullmatch(r"(TRUE|FALSE)\s*(\(\s*\))?", x, re.I):
        return x.upper().startswith("TRUE")
    return None


def _resolve(c, scope, table, col, home=None):
    """(table, column) in the contract for a reference, or None (an unqualified [x]: in a calculated column its own
    table's column first (v1.13.6), else the one table in scope that has it)."""
    if not table and home in c["tables"]:
        cn = N.find(c["tables"][home]["columns"], col)
        if cn:
            return home, cn
    if table:
        t = N.find(c["tables"], tmdl.unquote(table))
        cn = N.find(c["tables"][t]["columns"], col) if t else None
        return (t, cn) if cn else None
    hits = [(t, N.find(c["tables"][t]["columns"], col)) for t in scope if t in c["tables"]]
    hits = [h for h in hits if h[1]]
    return hits[0] if len(hits) == 1 else None


def filter_literals(c, exprs, scope):
    """{(table, column): {"values": [...], "nums": [(op, number)]}} that DAX expressions compare columns with:
    `T[C] = "x"`, `"x" = T[C]`, `T[C] <> "x"`, `T[C] IN { "a", "b" }`, `T[C] > 500`, `SWITCH ( T[C], "a", ... )`,
    `CONTAINSSTRING ( T[C], "x" )`. Also returns the personal-looking values left out, as (where, value kind)."""
    from . import personal as P
    out, refused = {}, []

    def add(where, ref, val, op="="):
        home = re.match(r"column (.+)\[[^\]]+\]$", where or "")
        hit = _resolve(c, scope, ref[0], ref[1], home.group(1) if home else None)
        if not hit or val is None:
            return
        kind = P.looks_personal(val) if isinstance(val, str) else None
        if kind:
            refused.append((where, kind))
            return
        e = out.setdefault(hit, {"values": [], "nums": []})
        if isinstance(val, str):
            if val not in e["values"]:
                e["values"].append(val)
        elif isinstance(val, bool):
            if val not in e["values"]:
                e["values"].append(val)
        else:
            if op in ("=", "==", "<>") and val not in e["values"]:
                e["values"].append(val)
            e["nums"].append((op, val))

    for where, expr in exprs:
        code = _clean(expr or "")
        for m in re.finditer(r"\bVAR\s+([A-Za-z_]\w*)\s*=\s*" + REF + r"\s*(?=\n|\r|$|\bVAR\b|\bRETURN\b)", code,
                             re.I):          # VAR amt = T[C] ... amt > 500: the column the variable copies
            alias = (m.group(2), m.group(3))
            for k in re.finditer(r"(?<![\w\[])" + re.escape(m.group(1)) + r"\s*(==|=|<>|>=|<=|>|<)\s*(" + STR + "|"
                                 + NUM + ")", code):
                add(where, alias, _value(k.group(2)), k.group(1))
        for m in re.finditer(REF + r"\s*(==|=|<>|>=|<=|>|<)\s*(" + STR + "|" + NUM + r"|TRUE\s*\(\s*\)|FALSE\s*\(\s*\))",
                             code, re.I):
            add(where, (m.group(1), m.group(2)), _value(m.group(4)), m.group(3))
        for m in re.finditer("(" + STR + "|" + NUM + r")\s*(==|=|<>|>=|<=|>|<)\s*" + REF, code):
            flip = {">": "<", "<": ">", ">=": "<=", "<=": ">="}.get(m.group(4), m.group(4))
            add(where, (m.group(5), m.group(6)), _value(m.group(1)), flip)
        for m in re.finditer(REF + r"\s+IN\s*\{([^{}]*)\}", code, re.I):
            for part in re.findall(STR + "|" + NUM, m.group(3)):
                add(where, (m.group(1), m.group(2)), _value(f'"{part[0]}"' if part[0] or not part[1] else part[1]))
        for m in re.finditer(r"\bSWITCH\s*\(\s*(?:(?:SELECTEDVALUE|MAX|MIN|VALUES)\s*\(\s*)?" + REF + r"(?:\s*\))?\s*,",
                             code, re.I):        # v1.13.9: SWITCH ( SELECTEDVALUE ( T[C] ), "a", ... ) too
            from .synthgen import _split_top
            depth, j = 1, m.end()
            while j < len(code) and depth:
                if code[j] == '"':
                    j = code.find('"', j + 1) if code.find('"', j + 1) >= 0 else len(code)
                elif code[j] in "({[":
                    depth += 1
                elif code[j] in ")}]":
                    depth -= 1
                j += 1
            args = _split_top(code[m.end():j - 1])
            for a in args[0:len(args) - (len(args) % 2):2]:
                add(where, (m.group(1), m.group(2)), _value(a))
        for m in re.finditer(r"\bCONTAINSSTRING(?:EXACT)?\s*\(\s*" + REF + r"\s*,\s*" + STR, code, re.I):
            add(where, (m.group(1), m.group(2)), m.group(3).replace('""', '"'))
    return out, refused


def literal_years(exprs, today=None):
    """Whole years a DAX expression names: DATE ( 2023, 1, 1 ), [Year] = 2024, GENERATESERIES ( 2019, 2024 )."""
    this = (today or dt.date.today()).year
    out = set()
    for _, expr in exprs:
        code = tmdl.strip_dax(expr or "")[0]
        for m in re.finditer(r"\bDATE\s*\(\s*(\d{4})\s*,", code, re.I):
            out.add(int(m.group(1)))
        for m in re.finditer(r"year[^\[\]]*\]\s*(?:=|==|>=|<=|>|<|IN\s*\{)\s*(\d{4})", code, re.I):
            out.add(int(m.group(1)))
        for m in re.finditer(r"\bGENERATESERIES\s*\(\s*(\d{4})\s*,\s*(\d{4})", code, re.I):
            out.update(range(int(m.group(1)), int(m.group(2)) + 1))
    return {y for y in out if 1990 <= y <= this + 1}


def fixed_calendar(expr):
    """(start, end) of a CALENDAR between two literal dates, else None."""
    code = tmdl.strip_dax(expr or "")[0]
    m = re.search(r"\bCALENDAR\s*\(\s*DATE\s*\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)\s*,\s*"
                  r"DATE\s*\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})\s*\)\s*\)", code, re.I)
    if not m:
        return None
    a = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    b = dt.date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
    return (a, b) if a <= b else None


def default_range(today=None):
    """The kit's ONE default range (v1.13.23; both made-up routes): the last five years, to the end of last month: real years, the latest one still running."""
    today = today or dt.date.today()
    end = dt.date(today.year, today.month, 1) - dt.timedelta(days=1)
    return [dt.date(end.year - 4, 1, 1).isoformat(), end.isoformat()]


def model_exprs(c, g):
    """[(where, DAX)] of the made-up model's measures (and planned ones), calculated columns and DAX tables."""
    out, sl = [], g.get("slice", {})
    for t, e in sl.items():
        tb = c["tables"].get(t) or {}
        for m in e.get("measures", []):
            src = tb.get("measures", {}).get(m) or (g.get("plannedMeasures") or {}).get(m) or                 (g.get("reportMeasures") or {}).get(m) or {}        # v1.13.9: report-level measures too
            if src.get("expression"):
                out.append((f"measure {m}", src["expression"]))
        for x in e.get("columns", []):
            if (tb.get("columns", {}).get(x) or {}).get("expression"):
                out.append((f"column {t}[{x}]", tb["columns"][x]["expression"]))
        if tb.get("source") == "calculated" and tb.get("expression"):
            out.append((f"table {t}", tb["expression"]))
    return out


def fit_dates(c, g, today=None):
    """generate.json `dateRange` fitted to the model, once: a fixed CALENDAR's own dates, else the last five years
    widened to the years the model's DAX names (at most ten years). Never changes a range a person set
    (`dateRangeSet`). Returns a plain line or None."""
    if g.get("dateRangeSet"):
        return None
    exprs = model_exprs(c, g)
    for t in g.get("slice", {}):
        tb = c["tables"].get(t) or {}
        if tb.get("source") == "calculated":
            cal = fixed_calendar(tb.get("expression"))
            if cal:
                want = [cal[0].isoformat(), cal[1].isoformat()]
                if g.get("dateRange") != want:
                    g["dateRange"] = want
                    return f"dates run {want[0]} to {want[1]}, as the model's own calendar {t} does"
                return None
    cur = g.get("dateRange") or default_range(today)
    a, b = (dt.date.fromisoformat(x) for x in cur)
    years = literal_years(exprs, today)
    shown = [y for y in g.get("shownYears") or [] if y <= (today or dt.date.today()).year + 1]   # v1.13.23: the years
    if len(shown) > 1:                                                          # the report's own headings name
        a, b = dt.date(min(shown), 1, 1), dt.date(max(shown), 12, 31)
    elif shown:
        years = years | set(shown)
    if years:
        lo, hi = min(years), max(years)
        lo = max(lo, b.year - 9)
        if lo < a.year:
            a = dt.date(lo, 1, 1)
        if hi < a.year:
            a, b = dt.date(max(lo, hi - 4), 1, 1), dt.date(hi, 12, 31)
    want = [a.isoformat(), b.isoformat()]
    if want != g.get("dateRange"):
        g["dateRange"] = want
        return f"dates run {want[0]} to {want[1]}" + (f", covering the years the model names ({min(years)}"
                                                       f"-{max(years)})" if years else "")
    return None


EXTREME_SPANS = 10      # v1.13.7: a limit further than 10 spans of the column's made-up values is "far outside"


def extreme(th, vals):
    """v1.13.7: True when a limit lies far outside the column's sensible (made-up) range, such as -999,999,999 or
    > 1,000,000 on a column of claim amounts: meeting it would shift the whole column, so it is left unmet."""
    xs = [v for v in vals or [] if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not xs or not isinstance(th, (int, float)) or isinstance(th, bool):
        return False
    lo, hi = min(xs), max(xs)
    span = max(hi - lo, abs(hi), abs(lo), 1)
    return th > hi + EXTREME_SPANS * span or th < lo - EXTREME_SPANS * span


def straddle(vals, nums, r, typ):
    """Number values on both sides of every threshold a filter compares them with (> 500: some above, some not).
    A limit far outside the column's range (`extreme`) is left alone (v1.13.7): the column keeps realistic values and
    the measure using it is listed as possibly blank, with the reason."""
    if not vals or not nums:
        return vals
    out = list(vals)
    base = list(vals)
    for op, th in nums:
        if th is None or isinstance(th, bool) or extreme(th, base):
            continue
        above = [i for i, v in enumerate(out) if v is not None and v > th]
        below = [i for i, v in enumerate(out) if v is not None and v <= th]
        need_above, need_below = not above, not below
        if op in ("=", "==") and th not in out:
            out[r.randrange(len(out))] = th
        if need_above or need_below:
            for i in r.sample(range(len(out)), max(1, len(out) * 2 // 5)):
                k = abs(th) or 1
                v = th + k * r.uniform(0.05, 1.0) if need_above else th - k * r.uniform(0.05, 0.8)
                out[i] = int(round(v)) if typ == "int64" else round(v, 2)
    return out
