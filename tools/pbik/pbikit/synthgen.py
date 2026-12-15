"""Generate and verify a synthetic model from the approved contract and generate.json (docs/design/synth-to-live.md).

Every table is a calculated table (inline DATATABLE). The rows come from the one-run pipeline (synthpipe.build, since
v1.13.17), deterministic from the seed. Dimension keys are unique, fact keys draw from them, a date key covers whole
years of generate.json `dateRange`. Row counts: a fact (a table only on the many side) gets 3,000 rows in total by
default (synthpipe.FACT_ROWS), a lookup 24, a map 2 per key of its lookup, a typed-in table its own rows; generate.json
`rowsPerYear` (rows for each year of the date range) or a table's hint `rows` sets a fact's size instead. Every count
stays within the 10,000-row ceiling (synthpipe.CEILING); a fact too small for a slicer's values to show 3 times each
grows to 3 x its lookup's rows (the slicer floor). Hints (`rows`, `rowsPerYear`, `trend`, `seasonality`, `monthEnd`,
`values`) shape the rest. A column's data type, format or formula decides its values, never its name.
"""
import datetime as dt, hashlib, json, pathlib, random, re, uuid

from . import dataclass_ as DC, names as N, tmdl
from . import synthfit as SF, synthvalues as SV, synthload as SL, synthprops as P
from .synth import ContractError, HardErrors, content_hash, load_contract, read_json, specs, split_field

DAX_TYPE = {"int64": "INTEGER", "double": "DOUBLE", "decimal": "CURRENCY", "string": "STRING", "boolean": "BOOLEAN",
            "dateTime": "DATETIME"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def q(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def tag(*parts):
    return str(uuid.UUID(hashlib.sha1("/".join(parts).encode("utf-8")).hexdigest()[:32]))


def rng(seed, *parts):
    return random.Random(int(hashlib.sha1("/".join(map(str, (seed,) + parts)).encode("utf-8")).hexdigest()[:12], 16))


def date_range(g):
    a, b = (dt.date.fromisoformat(x) for x in g.get("dateRange") or SV.default_range())
    return a, b


MIN_PERIODS = 12          # v1.12.2: a trend or a small chart in a card needs at least 12 months to be judged


def months_between(a, b):
    return (b.year - a.year) * 12 + b.month - a.month + 1


def ensure_periods(g):
    """When layout.json draws a trend over a date (generate.json `trendDates`, from `pbik synth slice`), the date
    range covers at least MIN_PERIODS months: an earlier start, never a later end. Returns a note or None."""
    if not g.get("trendDates"):
        return None
    a, b = date_range(g)
    if months_between(a, b) >= MIN_PERIODS:
        return None
    y, m = b.year, b.month - (MIN_PERIODS - 1)
    while m < 1:
        y, m = y - 1, m + 12
    g["dateRange"] = [dt.date(y, m, 1).isoformat(), b.isoformat()]
    return (f"the date range starts {g['dateRange'][0]}: a trend needs at least {MIN_PERIODS} months "
            f"({', '.join(g['trendDates'])})")


def month_end(d):
    nxt = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def month_weights(g, hint):
    """[(year, month, weight)] over the date range: trend = growth per year (0.1 = +10%), seasonality = 12 monthly
    weights (Jan..Dec, any scale)."""
    a, b = date_range(g)
    trend = float(hint.get("trend") or 0)
    season = hint.get("seasonality") or [1] * 12
    if len(season) != 12:
        raise ContractError("generate.json hints: seasonality needs 12 monthly weights (Jan..Dec)")
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append((y, m, (1 + trend) ** (y - a.year) * float(season[m - 1])))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def wants_month_end(hint, col):
    me = hint.get("monthEnd")
    return me is True or (isinstance(me, list) and N.ci_in(col, me))


def shaped(hint):
    return bool(hint.get("trend") or hint.get("seasonality"))


def fact_dates(r, g, hint, n, col=None):
    """n dates in the date range, shaped by the hints: more rows in later years (trend) and busier months
    (seasonality); month-end dates when asked."""
    a, b = date_range(g)
    if not shaped(hint) and not wants_month_end(hint, col):
        span = (b - a).days
        return [a + dt.timedelta(days=r.randrange(span + 1)) for _ in range(n)]
    months = month_weights(g, hint)
    picks = r.choices(months, weights=[w for _, _, w in months], k=n)
    out = []
    for y, m, _ in picks:
        first, last = dt.date(y, m, 1), month_end(dt.date(y, m, 1))
        lo, hi = max(first, a), min(last, b)
        out.append(hi if wants_month_end(hint, col) else lo + dt.timedelta(days=r.randrange((hi - lo).days + 1)))
    return out




WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def script_rows(c, t):
    """v1.13.9: the row count of a table typed into the model (Enter data), from the script, or None. A typed-in map
    or lookup keeps about its own size in the made-up model (180 rows stay 180, never 30,000)."""
    for f in c.get("flags") or []:
        if f.get("kind") == "enter-data" and N.same(f.get("table"), t) and f.get("rows"):
            return int(f["rows"])
    return None


def _ymd_date(v):
    try:
        v = int(v)
        return dt.date(v // 10000, v // 100 % 100, v % 100) if 19000101 <= v <= 29991231 else None
    except (TypeError, ValueError):
        return None


def relations(c, sl):
    keys_to, keys_from = {}, {}
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        if ft in sl and tt in sl:
            keys_to.setdefault(tt, set()).add(tc)
            keys_from[(ft, fc)] = (tt, tc)
    return keys_to, keys_from


DEFAULT_TREND = 0.08                              # v1.13.9: fact rows grow gently year on year, so years differ
LIT_TYPE = {"INTEGER": "int64", "STRING": "string", "DOUBLE": "double", "CURRENCY": "decimal", "DATETIME": "dateTime",
            "BOOLEAN": "boolean"}
DAYS_RE = re.compile(r"days|hours|duration|\btime\b", re.I)
THRESH_RE = re.compile(r"\b(sla|target|threshold|goal|limit|quota)\b", re.I)
FLAG_RE = re.compile(r"^(within|on[ -]time|in sla|met|is|has|was)\b", re.I)


def _split_top(text, sep=","):
    out, depth, cur, quote = [], 0, "", False
    for ch in text:
        if ch == '"':
            quote = not quote
        if not quote:
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                depth -= 1
            elif ch == sep and depth == 0:
                out.append(cur.strip())
                cur = ""
                continue
        cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def _literal(x):
    x = x.strip()
    if x.startswith('"') and x.endswith('"'):
        return x[1:-1].replace('""', '"')
    m = re.fullmatch(r"NAMEOF\s*\(\s*(.+?)\s*\)", x, re.I)
    if m:
        return m.group(1)
    if re.fullmatch(r"-?\d+", x):
        return int(x)
    if re.fullmatch(r"-?\d*\.\d+", x):
        return float(x)
    if re.fullmatch(r"TRUE\s*(\(\s*\))?", x, re.I):
        return True
    if re.fullmatch(r"FALSE\s*(\(\s*\))?", x, re.I):
        return False
    return None


def literal_rows(c, t):
    """The rows a calculated table writes in its own DAX (DATATABLE ( ... ) or a { ( ... ) } table constructor, as an
    option list or a field parameter has): (column types, {columns, rows}), else None. These are labels in the model's
    code, not data, so the made-up model keeps them as they are (v1.12): a picker shows Revenue / Profit, not
    Metric 1 / Metric 2, and a fact table's keys match its option table."""
    tb = c["tables"].get(t) or {}
    expr = re.sub(r"(//|--)[^\n]*", "", tb.get("expression") or "").strip()
    cols = [x for x, v in (tb.get("columns") or {}).items() if not v.get("expression")]
    m = re.fullmatch(r"DATATABLE\s*\((.*)\)", expr, re.S | re.I)
    if m:
        parts = _split_top(m.group(1))
        body = parts[-1] if parts and parts[-1].startswith("{") else None
        decl = parts[:-1] if body else parts
        if not body or len(decl) % 2:
            return None
        names = [_literal(decl[i]) for i in range(0, len(decl), 2)]
        if not all(isinstance(n, str) for n in names):
            return None
        types = {n: LIT_TYPE.get(decl[i + 1].strip().upper(), "string") for n, i in zip(names, range(0, len(decl), 2))}
        rows = [[_literal(v) for v in _split_top(r.strip()[1:-1])] for r in _split_top(body.strip()[1:-1])]
        if not rows or any(len(r) != len(names) for r in rows):
            return None
        return types, {"columns": names, "rows": rows}
    if expr.startswith("{") and expr.endswith("}"):
        rows = [[_literal(v) for v in _split_top(r.strip()[1:-1])] for r in _split_top(expr[1:-1])
                if r.strip().startswith("(")]
        if not rows or len({len(r) for r in rows}) != 1 or any(v is None for r in rows for v in r):
            return None
        k = len(rows[0])
        # a field parameter: (label, NAMEOF ( field ), order). v1.13.18: each column's place in the rows from the
        # source Desktop writes for it ([Value1], [Value2], [Value3]), never from its name
        place = {}
        for x in cols:
            m_ = re.fullmatch(r"\[?Value(\d+)\]?", str(tb["columns"][x].get("sourceColumn") or "").strip())
            if m_:
                place[x] = int(m_.group(1)) - 1
        if k == 3 and len(place) == 3 and sorted(place.values()) == [0, 1, 2]:
            byp = sorted(cols, key=lambda x: place[x])
            kind = lambda v: "int64" if isinstance(v, int) and not isinstance(v, bool) else "string"   # noqa: E731
            return ({x: kind(rows[0][place[x]]) for x in byp}, {"columns": byp, "rows": rows})
        if k == len(cols):
            types = {x: ("int64" if isinstance(rows[0][i], int) and not isinstance(rows[0][i], bool) else
                         "double" if isinstance(rows[0][i], float) else
                         "boolean" if isinstance(rows[0][i], bool) else "string") for i, x in enumerate(cols)}
            return types, {"columns": cols, "rows": rows}
    return None


def fmt_expr(expr, tabs):
    """v1.13.5: a DAX expression as TMDL lines under its object, every line at `tabs` tabs (relative indentation
    kept), so a multi-line formula never starts on the column's own line and its lines never fall out of the block."""
    lines = (expr or "").replace("\r", "").split("\n")
    first, rest = lines[0].strip(), [ln.expandtabs(4) for ln in lines[1:]]
    widths = [len(ln) - len(ln.lstrip(" ")) for ln in rest if ln.strip()]
    cut = min(widths) if widths else 0
    out = [first] if first else []
    out += [ln[cut:].rstrip() if ln.strip() else "" for ln in rest]
    while out and not out[-1]:
        out.pop()
    return ["\t" * tabs + ln if ln else "" for ln in out]


def dax_tables(c, expr):
    """Contract tables a DAX expression names (Table[Column], 'A b'[x], or the table on its own)."""
    code = tmdl.strip_dax(expr or "")[0]
    out = set()
    for t in c["tables"]:
        pat = r"'" + re.escape(t.replace("'", "''")) + r"'"
        if re.fullmatch(r"\w+", t):                     # v1.13.15: a one-word name, bare or in quotes ('Alpha')
            pat = pat + r"|(?<![\w'\[])" + re.escape(t) + r"\b(?!\s*\()"
        if re.search(pat, code, re.I):
            out.add(t)
    return out


def keeps_dax(c, g, t):
    """v1.13.5: a DAX-built (calculated) table keeps its own DAX in the made-up model (a year list, column headers, a
    field parameter, a calendar) unless a person kept its rows or a table its DAX reads isn't in the made-up model."""
    tb = c["tables"].get(t) or {}
    if tb.get("source") != "calculated" or not tb.get("expression") or tb.get("rows"):
        return False
    if not re.search(r"[A-Za-z_][\w.]*\s*\(|\{", tmdl.strip_dax(tb["expression"])[0]):
        return False                                   # not DAX we can keep (a bare template name)
    sl = g.get("slice", {})
    return all(x in sl or x == t for x in dax_tables(c, tb["expression"]))


def calculated_tables(c, g):
    """In memory, for the made-up model only (the approved contract is unchanged): which DAX tables keep their own
    DAX (keeps_dax), and the rows the simple ones give (a literal list, a series, a calendar) so a fact's keys match
    them. A DAX table that can't keep its DAX keeps the labels its DAX writes (literal_rows). Returns plain lines."""
    notes = []
    sl = g.get("slice", {})
    for t in sl:
        tb = c["tables"].get(t) or {}
        if tb.get("source") != "calculated" or tb.get("rows"):
            continue
        if keeps_dax(c, g, t):
            tb["keepDax"] = True
            continue
        lit = literal_rows(c, t)
        if lit:
            types, rows = lit
            for x, ty in types.items():                # v1.13.11: only where the script states no type
                if x in tb["columns"] and not tb["columns"][x].get("type"):
                    tb["columns"][x]["type"] = ty
            tb["rows"] = rows
            notes.append(f"{t}: its {len(rows['rows'])} label(s) kept as the model writes them")
    for r in c["relationships"]:                       # a date table whose DAX can't be kept: from the date range
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        tb = c["tables"].get(tt) or {}
        if tt not in sl or tb.get("source") != "calculated" or tb.get("rows") or tb.get("keepDax"):
            continue
        if (c["tables"].get(ft, {}).get("columns", {}).get(fc) or {}).get("type") != "dateTime":
            continue
        notes.append(f"{tt}: a date table, filled from the date range")   # v1.13.11: its types stay as written
    return notes                                        # v1.13.11: no type is ever changed to match the other side


def generate_values(c, g, root=None):
    """v1.13.17: the made-up rows {table: {column: [values]}} for the slice, from the one-run pipeline
    (synthpipe.build): the rows `pbik synth run` makes, from the script's own definitions and evidence, never from a
    column's name. Every route that makes rows (the build step, go-live prep, model packs, the approval's load check,
    the measure checks) comes here; the older name-based maker is retired. The plan's own additions are kept: its
    calculated columns (already in `c`), the values its filters and fixes need (`extra`), its seed and date range."""
    from . import synthpipe as SP
    ensure_periods(g)
    root = pathlib.Path(root or g.get("_root") or ".")
    src = script_path(c, root)
    sub = restrict(c, list(g.get("slice") or c["tables"]))
    errors, kinds = named_checks(sub)                # v1.13.18: every check runs and every problem is collected:
    stops = []                                       # the named checks, then the build (a stand-in for a table
    try:                                             # that stops, so the others still build)
        vals, plan = SP.build(sub, str(src) if src else None, seed=g.get("seed", 1), date_range=whole_years(g),
                              extra=plan_values(sub, g), hints=g.get("hints"), rows_per_year=g.get("rowsPerYear"),
                              override=auto_facts(sub, g), collect=stops,
                              expect=SF.expected(sub, {"visuals": [{"id": k, "expect": e} for k, e in
                                                                   (g.get("expect") or {}).items()]}))
    except SP.Stop as e:                             # a stop before any table is made (tables in a circle)
        stops.append(e)
        vals, plan = None, None
    for s in stops:
        if s.kind == "unknown type" and kinds.get("notype"):
            continue                                 # already named, column by column
        line = f"the made-up rows stopped: {s.kind} ({s.rule})" + (f" at {s.where}" if s.where else "")
        if line not in errors:
            errors.append(line)
            kinds[s.kind] = kinds.get(s.kind, 0) + 1
    if errors:
        raise HardErrors(errors, kinds)
    from . import synthinvariants as IV                # the same invariants as `synth run`, named, all together
    inv = IV.check(sub, vals, plan)
    if inv["violations"]:
        bad, kk = [], {}
        for v in inv["violations"]:
            bad.append(f"the made-up rows break a model rule: {v['kind']} ({v['rule']}) at {v['where']}")
            kk[v["kind"]] = kk.get(v["kind"], 0) + 1
        raise HardErrors(bad, kk)
    for t, tb in sub["tables"].items():                # what the pipeline decided (DAX tables kept as DAX, dates)
        for k in ("keepDax", "dateParts"):
            if k in tb and t in c["tables"]:
                c["tables"][t][k] = tb[k]
    g["_plan"] = SP.summary(plan)
    g["_said"] = list(dict.fromkeys((g.get("_said") or []) + (getattr(plan, "said", None) or [])))
    return {t: {x: [plain_day(v) for v in col] for x, col in v.items()}      # midnight datetimes as dates (the local
            for t, v in vals.items() if t in (g.get("slice") or vals)}        # checks compare them with CALENDAR's)


def whole_years(g):
    """v1.13.17: generate.json's date range widened to whole years (a date table runs whole years with every day)."""
    r = g.get("dateRange")
    if not r:
        return None
    a, b = (dt.date.fromisoformat(str(x)[:10]) for x in r)
    return [dt.date(a.year, 1, 1).isoformat(), dt.date(b.year, 12, 31).isoformat()]


def plain_day(v):
    if isinstance(v, dt.datetime) and (v.hour, v.minute, v.second, v.microsecond) == (0, 0, 0, 0):
        return v.date()
    return v


def auto_facts(c, g):
    """v1.13.17: tables joined only through Power BI's automatic date tables (generate.json `autoDates`, joins the
    contract doesn't hold) are facts: a fact's rows, not a lookup's."""
    from . import synthpipe as SP
    hints = g.get("hints") or {}
    out = {}
    for k in g.get("autoDates") or {}:
        t = split_field(k)[0]
        if t in c["tables"] and not (hints.get(t) or {}).get("rows"):
            out[t] = SP.FACT_ROWS
    return out


def named_checks(c):
    """The checks `synth run` makes before building, with the table and column named: a column whose type the script
    doesn't give, and keys joined across types Desktop can't match. v1.13.18: every one, one line each, with the
    counts by kind ({errors}, {kinds}); a column with no type never hides a join."""
    from . import synthload as SL, synthpipe as SP
    from .synth import unknown_type_words
    errors, kinds = [], {}
    for t, tb in c["tables"].items():
        for x, col in tb["columns"].items():
            if not col.get("expression") and col.get("type") not in SP.KNOWN_TYPES:
                errors.append(unknown_type_words([f"{t}[{x}]"]))
                kinds["notype"] = kinds.get("notype", 0) + 1
    for r in c.get("relationships") or []:
        m = SL.cross_type(c, r)
        if m:
            errors.append(m)
            kinds["across"] = kinds.get("across", 0) + 1
    return errors, kinds


def script_path(c, root="."):
    """The model script the contract was made from, or None when it isn't there (typed-in rows then come from the
    rows the contract keeps)."""
    s = c.get("source")
    if not s:
        return None
    p = pathlib.Path(s)
    for cand in ([p] if p.is_absolute() else [pathlib.Path(root) / p, pathlib.Path.cwd() / p]):
        if cand.exists():
            return cand
    return None


def restrict(c, tables):
    """A copy of contract c with only these tables and every table their formulas read (directly or not), and the
    relationships between them."""
    from . import synthpipe as SP
    want = {t for t in tables if t in c["tables"]}
    try:
        deps = SP.formula_deps(c, SP.classify(c))
    except SP.Stop:
        deps = {}
    todo = list(want)
    while todo:
        x = todo.pop()
        for y in deps.get(x, ()):
            if y not in want and y in c["tables"]:
                want.add(y)
                todo.append(y)
    sub = json.loads(json.dumps(c))
    sub["tables"] = {t: v for t, v in sub["tables"].items() if t in want}
    sub["relationships"] = [r for r in sub["relationships"]
                            if split_field(r["from"])[0] in want and split_field(r["to"])[0] in want]
    return sub


def plan_values(c, g):
    """{(table, column): [values]} the plan needs in the rows: the layout's filter values and the values a fix or
    a hint names (generate.json `filterValues`, `hints`)."""
    out = {}
    for f, vs in (g.get("filterValues") or {}).items():
        t, x = split_field(f)
        t = N.find(c["tables"], t) or t
        if t in c["tables"]:
            out.setdefault((t, N.find(c["tables"][t]["columns"], x) or x), []).extend(
                v for v in (vs if isinstance(vs, list) else [vs]) if v is not None)
    for t, h in (g.get("hints") or {}).items():
        for x, vs in ((h or {}).get("values") or {}).items():
            if t in c["tables"]:
                out.setdefault((t, x), []).extend(v for v in vs if v is not None)
    return out


TIME_FMT = re.compile(r"General Date|Long Time|Short Time|:", re.I)


MAP_ROWS_PER_KEY = 2


def own_types(c, keys_from, out):
    """v1.13.11: a key drawn from the other side of its relationship, written in its own column's type (the script's):
    text "2" for a whole number 2 and the other way round. A key that can't be both (a word on a whole-number side) is
    refused by name, never written. v1.13.13: across a whole number and a decimal number both sides are written in
    their own type with equal values (whole numbers, 3 and 3.0); a key with a fraction on a whole-number side is
    refused by name. (A fixed decimal joined to another number type is refused before this: synthload.cross_type.)"""
    for (ft, fc), (tt, tc) in keys_from.items():
        typ = (c["tables"].get(ft, {}).get("columns", {}).get(fc) or {}).get("type")
        other = (c["tables"].get(tt, {}).get("columns", {}).get(tc) or {}).get("type")
        if typ == other or ft not in out or fc not in out[ft]:
            continue
        if {typ, other} <= SL.NUMBER_TYPES:
            for t_, c_, ty_, o_ in ((ft, fc, typ, f"{tt}[{tc}]"), (tt, tc, other, f"{ft}[{fc}]")):
                if t_ in out and c_ in out[t_]:
                    out[t_][c_] = _as_number(out[t_][c_], ty_, f"{t_}[{c_}]", o_)
            continue
        if typ == "string":
            out[ft][fc] = [None if v is None else str(int(v)) if isinstance(v, (int, float)) and
                           float(v).is_integer() else str(v) for v in out[ft][fc]]
        elif typ == "int64":
            bad = next((v for v in out[ft][fc] if isinstance(v, str) and not re.fullmatch(r"-?\d+", v.strip())), None)
            if bad is not None:
                raise ContractError(f"{ft}[{fc}] is a whole number and joins {tt}[{tc}] (text), whose made-up keys "
                                    f"are words such as {bad!r}: they'd never match, so I stopped")
            out[ft][fc] = [int(v) if isinstance(v, str) else v for v in out[ft][fc]]


def _as_number(vs, typ, name, other):
    """v1.13.13: a join key's values in its own number type: int for a whole number, float for a decimal or fixed
    decimal, the value unchanged. A value with a fraction can't sit in a whole-number column: refused by name."""
    out = []
    for v in vs:
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
            out.append(v)
        elif typ == "int64":
            if not float(v).is_integer():
                raise ContractError(f"{name} is a whole number and joins {other}, whose made-up key {v!r} has a "
                                    f"fraction: they'd never match, so I stopped")
            out.append(int(v))
        else:
            out.append(float(v))
    return out


def extra_rows(c, t):
    """The typed-in text rows a DAX table adds in its own DAX ({ "Others" }, ROW ( "Member", "Others" ))."""
    code = re.sub(r"(//|--)[^\n]*", "", c["tables"][t].get("expression") or "")
    out = []
    for block in re.findall(r"\{[^{}]*\}", code) + re.findall(r"\bROW\s*\(([^()]*)\)", code, re.I):
        for m in re.finditer(r'"((?:[^"]|"")*)"', block):
            v = m.group(1).replace('""', '"')
            if v not in out:
                out.append(v)
    return out


def extra_rows_unique(c, g, out):
    """v1.13.11: for a lookup built from a fact column plus typed-in rows (UNION ( DISTINCT ( F[Member] ),
    { "Others" } )), a made-up member that equals a typed-in row (as DAX compares text: any case) is renamed, so the
    lookup's one side stays unique and the extra row never appears in the fact. Returns plain lines."""
    said = []
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        if tt not in out and c["tables"].get(tt, {}).get("keepDax") and ft in out and fc in out[ft] \
                and ft in dax_tables(c, c["tables"][tt].get("expression")):
            extras = {str(v).casefold(): v for v in extra_rows(c, tt)}
            vals = out[ft][fc]
            clash = sorted({v for v in vals if isinstance(v, str) and v.casefold() in extras})
            for v in clash:
                new, k = f"{v} (member)", 2
                while any(isinstance(x, str) and x.casefold() == new.casefold() for x in vals):
                    new, k = f"{v} (member {k})", k + 1
                out[ft][fc] = vals = [new if x == v else x for x in vals]
                said.append(f"{ft}[{fc}]: a made-up member was named {v!r}, like the row {tt} adds itself; renamed "
                            f"{new!r} so {tt} lists each member once")
    return said


def oversize(c, g, t, made):
    """v1.13.9: True (and recorded in g["_oversize"]) when a DAX table's estimated rows are over the cap, so it is
    never built in memory (45 million rows would stop the check) and the load check names it."""
    n = SL.estimate(c, g, t, made)
    if n is not None and n > SL.cap(g):
        g.setdefault("_oversize", {})[t] = n
        return True
    return False


def label_key(v):
    """Labels in their natural order: months, then a leading number (0-17 before 18-34 before 65+), then A to Z."""
    s = str(v)
    if s in MONTHS:
        return (0, MONTHS.index(s), "")
    m = re.match(r"\s*[<>≤≥]?\s*(\d+(?:\.\d+)?)", s)
    if m:
        return (1 if not s.lstrip().startswith("<") else 0.5, float(m.group(1)), s)
    return (2, 0, s.casefold())


def labels_by_id(ids, labels, col, order=None):
    """v1.13.5: a label column sorted by an ID column: one label per ID, in ID order (labels in their natural order,
    made unique), so Desktop's one-sort-value-per-label rule holds and keys and relationships stay as they are."""
    uniq = sorted({v for v in ids if v is not None}, key=lambda v: (str(type(v)), v))
    have = []
    present = set(x for x in labels if x is not None)
    for v in [x for x in (order or []) if x in present] + sorted(present, key=label_key):
        if v not in have:
            have.append(v)
    k = 1
    while len(have) < len(uniq):
        cand = f"{col} {k}"
        if cand not in have:
            have.append(cand)
        k += 1
    m = dict(zip(uniq, have))
    return [m.get(v) for v in ids]


def dax_value(v, typ):
    if v is None:
        return "BLANK ()"
    if typ == "dateTime":
        if isinstance(v, dt.datetime):                 # v1.13.11: a time of day, as DATATABLE reads it
            return f'"{v.isoformat(sep=" ")}"'
        return f'"{v.isoformat() if hasattr(v, "isoformat") else v}"'
    if typ == "boolean":
        return "TRUE" if v in (True, "true", "True", "1", 1) else "FALSE"
    if typ in ("int64", "double", "decimal"):
        return str(v)
    return '"' + str(v).replace('"', '""') + '"'


def tmdl_value(v):
    """A TMDL property value: one holding a double quote (an arrow format "▲ "0.0%) goes in double quotes with its
    quotes doubled, or Desktop refuses the model (InvalidValueFormat, test 3 of the batch studies, v1.12)."""
    v = str(v)
    return '"' + v.replace('"', '""') + '"' if '"' in v else v


def doc_lines(doc, level):
    """v1.13.12: an object's description (/// lines) as written."""
    return ["\t" * level + ("/// " + d if d else "///") for d in doc or []]


def measure_lines(m, src, planned):
    body = (src or {}).get("expression", "BLANK ()").strip().splitlines()
    L = doc_lines((src or {}).get("doc"), 1) if not planned else []
    L += [f"\tmeasure {q(m)} = " + (body[0] if len(body) == 1 else "")]
    if len(body) > 1:
        L += ["\t\t\t" + ln.strip() for ln in body]
    if not planned:                                     # v1.13.12: the real model's measure, every property as written
        return L + [f"\t\tlineageTag: {tag('measure', m)}"] + P.write("measure", (src or {}).get("props"), 2,
                                                                       skip={"lineageTag"}) + [""]
    fmt = (src or {}).get("formatString")              # the kit's own planned measure: readable by default
    if not fmt and not (src or {}).get("dataType") and not re.search(r"%|share|rate|ratio|vs\b|colou?r$", m, re.I):
        fmt = "#,0.00" if re.search(r"\bavg\b|average|mean", m, re.I) else "#,0"   # thousands separators (fix 8)
    if fmt:
        L.append(f"\t\tformatString: {tmdl_value(thousands(fmt))}")
    L.append(f"\t\tlineageTag: {tag('measure', m)}")
    L += ["", "\t\tannotation PBIK_Planned = 1"]
    return L + [""]


def column_lines(t, x, col, generated):
    """v1.13.12: a column as the real model writes it: its description, its DAX, the type (the contract's), the kit's
    own tag, then every property as written (synthprops.EXCEPTIONS aside). `generated`: its rows are made up here,
    so it reads them from its own generated column ([x]); otherwise (a DAX table kept as written, a calculation group)
    its sourceColumn is copied as written."""
    typ = col["type"]
    if typ not in DAX_TYPE:                              # v1.13.11: never a guessed type (the slice stops first)
        raise ContractError(f"{t}[{x}]: no data type to write ({typ!r}); the model script must state it")
    L = doc_lines(col.get("doc"), 1)
    body = fmt_expr(col.get("expression"), 3) if col.get("expression") else []
    if len(body) == 1:                                   # one line: on the column's line
        L.append(f"\tcolumn {q(x)} = {body[0].strip()}")
    elif body:                                           # v1.13.5: several lines: under it, never on its line
        L += [f"\tcolumn {q(x)} ="] + body
    else:
        L.append(f"\tcolumn {q(x)}")
    L += [f"\t\tdataType: {typ}", f"\t\tlineageTag: {tag(t, x)}"]
    plist = col.get("props") or []
    has_src = any(p["key"] == "sourceColumn" for p in plist)
    keep = set()
    if not col.get("expression"):
        if generated:
            L.append(f"\t\tsourceColumn: [{x}]")
        elif has_src:
            keep = {"sourceColumn"}
        else:                                            # synthprops.KIT_ADDS: a DAX table's output column
            L.append(f"\t\tsourceColumn: {col.get('sourceColumn') or '[' + x + ']'}")
    if col.get("planned"):                               # v1.13.17: the plan's own column, marked like its measures
        L += ["", "\t\tannotation PBIK_Planned = 1"]
    return L + P.write("column", plist, 2, skip={"dataType", "lineageTag"}, keep=keep) + [""]


def hierarchy_lines(t, tb, written_cols):
    """v1.13.12: every hierarchy of the table, every property as written. A level whose column isn't written stops
    (the slice keeps every level's column)."""
    L = []
    hp = tb.get("hierarchyProps") or {}
    for h, levels in (tb.get("hierarchies") or {}).items():
        missing = [cn for _, cn in levels if N.key(cn or "") not in written_cols]
        if missing:
            raise ContractError(f"{t}: hierarchy {h} needs column(s) {', '.join(missing)}, which the made-up model "
                                "doesn't have")
        own = hp.get(h) or {}
        L += doc_lines(own.get("doc"), 1) + [f"\thierarchy {q(h)}", f"\t\tlineageTag: {tag(t, 'h', h)}"]
        L += P.write("hierarchy", own.get("props"), 2, skip={"lineageTag"}) + [""]
        for lv, cn in levels:
            lp = (own.get("levels") or {}).get(lv)
            L += doc_lines((lp or {}).get("doc"), 2) + [f"\t\tlevel {q(lv)}", f"\t\t\tlineageTag: {tag(t, 'h', h, lv)}"]
            L += (P.write("level", lp["props"], 3, skip={"lineageTag"}) if lp else [f"\t\t\tcolumn: {q(cn)}"])
            L.append("")
    return L


def table_tmdl(c, g, t, vals):
    tb, sl = c["tables"][t], g["slice"][t]
    planned = g.get("plannedMeasures", {})
    L = doc_lines(tb.get("doc"), 0) + [f"table {q(t)}", f"\tlineageTag: {tag(t)}"]
    L += P.write("table", tb.get("props"), 1, skip={"lineageTag"}) + [""]   # v1.13.12: every property as written
    cg = tb.get("calculationGroup")
    dax = bool(tb.get("keepDax")) and not tb.get("notMade")   # v1.13.21: a table collect-all couldn't make: empty
    own_rows = bool(cg) or dax                           # rows from the table's own DAX, not made up here
    data_cols = [x for x in sl["columns"] if not tb["columns"][x].get("expression")]
    cols = list(tb["columns"]) if own_rows else sl["columns"]
    for x in cols:
        L += column_lines(t, x, tb["columns"][x], generated=not own_rows)
    L += hierarchy_lines(t, tb, {N.key(x) for x in cols})
    prepared = {N.key(x) for x in list(g.get("prepared", [])) + list(g.get("reportMeasures") or {})}
    # planned measures bind prepare moved to the report, and v1.13.9 report-level measures: never in the model
    for m in sl["measures"]:
        if N.key(m) in prepared and m not in tb["measures"]:
            continue
        L += measure_lines(m, tb["measures"].get(m, planned.get(m)), m not in tb["measures"])
    if cg:                                               # v1.13.7: a calculation group's own partition
        return "\n".join(L + [f"\tpartition {q(t)} = calculationGroup", "\t\tmode: import", ""])
    if not data_cols:                                   # a measures-only table: one hidden column, no rows (v1.13.11)
        L += ["\tcolumn _", "\t\tdataType: string", "\t\tisHidden", f"\t\tlineageTag: {tag(t, '_')}",
              "\t\tsummarizeBy: none", "\t\tsourceColumn: [_]", "",
              f"\tpartition {q(t)} = calculated", "\t\tmode: import",
              f"\t\tsource = {MEASURES_ONLY_SOURCE}", ""]
        return "\n".join(L)
    if dax:                                             # v1.13.5: the table's own DAX, as the model has it
        body = fmt_expr(tb["expression"], 4)
        L += [f"\tpartition {q(t)} = calculated", "\t\tmode: import"]
        L += ([f"\t\tsource = {body[0].strip()}"] if len(body) == 1 else ["\t\tsource ="] + body)
        return "\n".join(L + [""])
    types = [tb["columns"][x]["type"] for x in data_cols]
    n = len(vals[data_cols[0]]) if data_cols[0] in vals else 0
    none = n == 0                                       # v1.13.21: no rows: DATATABLE needs one, so it is filtered
    L += [f"\tpartition {q(t)} = calculated", "\t\tmode: import", "\t\tsource =",      # away (a valid empty table)
          "\t\t\t\tFILTER ( DATATABLE (" if none else "\t\t\t\tDATATABLE ("]
    L += [f'\t\t\t\t\t"{x}", {DAX_TYPE.get(ty, "STRING")},' for x, ty in zip(data_cols, types)]
    L.append("\t\t\t\t\t{")
    if none:
        L.append("\t\t\t\t\t\t{ " + ", ".join("BLANK()" for _ in data_cols) + " }")
    for k in range(n):
        row = ", ".join(dax_value(vals[x][k], ty) for x, ty in zip(data_cols, types))
        L.append(f"\t\t\t\t\t\t{{ {row} }}" + ("," if k < n - 1 else ""))
    return "\n".join(L + ["\t\t\t\t\t}", "\t\t\t\t), FALSE () )" if none else "\t\t\t\t)", ""])


MEASURES_ONLY_SOURCE = 'FILTER ( ROW ( "_", "" ), FALSE () )'      # v1.13.11: a string column and no rows


AUTO_COLS = [("Year", "int64", "YEAR ( [Date] )", None), ("MonthNo", "int64", "MONTH ( [Date] )", None),
             ("Month", "string", 'FORMAT ( [Date], "MMMM" )', "MonthNo"),
             ("QuarterNo", "int64", "INT ( ( [MonthNo] + 2 ) / 3 )", None),
             ("Quarter", "string", '"Qtr " & [QuarterNo]', "QuarterNo"), ("Day", "int64", "DAY ( [Date] )", None)]
from .synthmirror import AUTO_MARK  # noqa: E402  (v1.13.11)


def auto_date_tmdl(ref, spec):
    """v1.13.11: the one hidden date table that stands in for Power BI's automatic date/time table of a date column
    (Desktop doesn't rebuild those from a script): a calendar of the column's own years, Year / Quarter / Month / Day
    as Power BI names them, its Date Hierarchy, marked with the column it serves. Only made-up data feeds it."""
    t, (ft, fc) = spec["table"], split_field(ref)
    src = (f"CALENDAR ( DATE ( YEAR ( MIN ( {q(ft)}[{fc}] ) ), 1, 1 ), "
           f"DATE ( YEAR ( MAX ( {q(ft)}[{fc}] ) ), 12, 31 ) )")
    L = [f"table {q(t)}", "\tisHidden", f"\tlineageTag: {tag(t)}", "",
         "\tcolumn Date", "\t\tdataType: dateTime", "\t\tisHidden", f"\t\tlineageTag: {tag(t, 'Date')}",
         "\t\tsummarizeBy: none", "\t\tformatString: m/d/yyyy", "\t\tsourceColumn: [Date]", ""]
    for name, typ, expr, sort in AUTO_COLS:
        L += [f"\tcolumn {q(name)} = {expr}", f"\t\tdataType: {typ}", "\t\tisHidden",
              f"\t\tlineageTag: {tag(t, name)}", "\t\tsummarizeBy: none"]
        L += ([f"\t\tsortByColumn: {sort}"] if sort else []) + [""]
    L += ["\thierarchy 'Date Hierarchy'", f"\t\tlineageTag: {tag(t, 'h')}", ""]
    for lv in ("Year", "Quarter", "Month", "Day"):
        L += [f"\t\tlevel {lv}", f"\t\t\tlineageTag: {tag(t, 'h', lv)}", f"\t\t\tcolumn: {lv}", ""]
    L += [f"\tpartition {q(t)} = calculated", "\t\tmode: import", f"\t\tsource = {src}", "",
          f"\tannotation {AUTO_MARK} = {ref}", ""]
    return "\n".join(L)


def rel_props(r):
    """v1.13.5: a relationship's settings as the real model has them: both-way filtering, inactive, cardinality."""
    L = []
    if r.get("crossFilter") == "both":
        L.append("\tcrossFilteringBehavior: bothDirections")
    if r.get("active") is False:
        L.append("\tisActive: false")
    if r.get("fromCardinality"):
        L.append(f"\tfromCardinality: {r['fromCardinality']}")
    if r.get("toCardinality"):
        L.append(f"\ttoCardinality: {r['toCardinality']}")
    if r.get("joinOnDate"):                             # v1.13.11: a date-part-only join, as the model has it
        L.append(f"\tjoinOnDateBehavior: {r['joinOnDate']}")
    return L


def database_tmdl(c):
    """v1.13.12: the database's properties as the script writes them; the kit's tested level when it states none."""
    L = ["database"] + P.write("database", c.get("databaseProps"), 1)
    if not any(p["key"] == "compatibilityLevel" for p in c.get("databaseProps") or []):
        L.append(f"\tcompatibilityLevel: {P.KIT_ADDS[('database', 'compatibilityLevel')][0]}")   # synthprops.KIT_ADDS
    return "\n".join(L) + "\n"


def model_tmdl(c, calc_groups=False):
    """v1.13.12: the model's properties as the script writes them (annotations as model.tmdl writes them, after
    it), plus synthprops.KIT_ADDS where the script states none."""
    mp = c.get("modelProps") or []
    have = {p["key"] for p in mp}
    own = [p for p in mp if not p["key"].startswith("annotation ")]
    ann = [p for p in mp if p["key"].startswith("annotation ")]
    L = ["model Model"] + P.write("model", own, 1)
    for k in ("culture", "defaultPowerBIDataSourceVersion"):
        if k not in have:
            L.append(f"\t{k}: {P.KIT_ADDS[('model', k)][0]}")
    if calc_groups and "discourageImplicitMeasures" not in have:
        L.append("\tdiscourageImplicitMeasures")
    L.append("")
    for p in P.write("model", ann, 0):
        L += [p] + ([""] if p and not p.startswith(("\t", " ")) else [])
    return "\n".join(L).rstrip("\n") + "\n"


FN_CALL = r"(?<![\w.'\]])({})\s*\("


def called_functions(c, g):
    """v1.13.12: the names of the model's own DAX functions that the made-up model calls (from its measures,
    calculated columns, DAX tables, calculation items and DAX properties), and the functions those call."""
    defs = c.get("functionDefs") or {}
    if not defs:
        return []
    texts = []
    for t, e in (g.get("slice") or {}).items():
        tb = c["tables"].get(t) or {}
        texts.append(tb.get("expression") or "")
        texts += [json.dumps(p["lines"]) for p in tb.get("props") or []]
        for x in (list(tb.get("columns") or {}) if tb.get("keepDax") or tb.get("calculationGroup") else e["columns"]):
            col = tb["columns"].get(x) or {}
            texts += [col.get("expression") or ""] + [json.dumps(p["lines"]) for p in col.get("props") or []]
        for m in e["measures"]:
            ms = tb.get("measures", {}).get(m) or (g.get("plannedMeasures") or {}).get(m) or {}
            texts += [ms.get("expression") or ""] + [json.dumps(p["lines"]) for p in ms.get("props") or []]
    pat = re.compile(FN_CALL.format("|".join(re.escape(n) for n in sorted(defs, key=len, reverse=True))), re.I)
    found, todo = [], list(texts)
    while todo:
        for m in pat.finditer(todo.pop()):
            name = next(n for n in defs if n.casefold() == m.group(1).casefold())
            if name not in found:
                found.append(name)
                todo.append("\n".join(defs[name]["lines"]))
    return [n for n in defs if n in found]


def U_has_kit(f):
    """A functions.tmdl that holds the kit's own UDF blocks (pbik udf install), which udf.write_functions keeps."""
    from . import udf as U
    return any(v.get("kit") for v in U.model_functions(f.parent).values())


def left_out_lines(c, fdefs):
    """v1.13.12: what the made-up model leaves out on purpose (synthprops.EXCEPTIONS), said, never silent."""
    out = []
    words = {"role": "row-level security role", "perspective": "perspective", "cultureInfo": "culture (Q&A wording, "
             "translations)", "expression": "Power Query query or parameter", "dataSource": "data source",
             "queryGroup": "query folder"}
    for k, names in (c.get("leftOut") or {}).items():
        if names:
            out.append(f"left out on purpose: {len(names)} {words.get(k, k)}(s): "
                       f"{P.EXCEPTIONS.get(('model', k), '')}")
    unused = [n for n in c.get("functionDefs") or {} if n not in fdefs]
    if unused:
        out.append(f"left out on purpose: {len(unused)} DAX function(s) nothing in the made-up model calls")
    return out


def write_text(f, text):
    f = pathlib.Path(f)
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        f.write_text(text, encoding="utf-8")
        return True
    return False


def check_kept_rows(c, g):
    """Kept rows need the flag's resolution "keep rows: option labels", a person's KEEP at approval (the approval
    hash covers them) and a table that isn't entity data."""
    from .synth import KEEP_ROWS, is_entity
    for t, e in c["tables"].items():
        if not e.get("rows"):
            continue
        marked = any(f.get("resolution") == KEEP_ROWS and N.same(f.get("table"), t) for f in c["flags"])
        if not marked or is_entity(c, t):
            raise ContractError(f"{t}: kept rows without a 'keep rows: option labels' resolution, or entity data")


NUMBER_WORDS = {"no", "number", "num", "nr", "index", "idx", "sort", "order"}


def _is_month_number(col):
    k = N.key(col)
    return "month" in k and bool(set(re.split(r"\W+", k)) & NUMBER_WORDS)


def month_sorts(c, g):
    """Month names with no sort-by column (walkthrough fix 8, v1.13.11): said, never changed. The made-up model is a copy
    of the real one, so a month name the real model sorts A to Z sorts A to Z here too. Returns plain lines."""
    notes = []
    for t, sl in g["slice"].items():
        tcols = c["tables"].get(t, {}).get("columns", {})
        for x in list(sl.get("columns", [])):
            col = tcols.get(x) or {}
            if "month" not in N.key(x) or _is_month_number(x) or col.get("sortBy") or col.get("type") not in (None, "string"):
                continue
            # v1.13.11: the made-up model copies the real one, so no sort-by column is added; said only
            notes.append(f"{t}[{x}] sorts A to Z, as in the real model (it has no sort-by column there)")
    return notes


def thousands(fmt):
    """A whole-number or decimal format string with thousands separators ("0" -> "#,0", "0.00" -> "#,0.00");
    percentages, dates, currency with its own grouping and text stay as they are."""
    if not fmt or "%" in fmt or "," in fmt or re.search(r"[yMdhHsE\"@]", fmt):
        return fmt
    return re.sub(r"(^|;)([^;0#]*)([0#]+)", lambda m: m.group(1) + m.group(2) + "#,0", fmt)


def generate(root, name, out_folder=None, notes=None):
    """Write <name>.SemanticModel from the approved contract and generate.json. Returns the folder. `notes` collects
    plain lines about what the kit set (month order)."""
    c = load_contract(root)
    if int(c.get("version") or 1) < 2:                # v1.13.12: copy by default needs every property recorded
        raise ContractError("the contract was made by an older kit, which didn't record every property of the model "
                            "(number formats, descriptions, folders, ...): make the contract again (pbik synth "
                            "contract) and approve it, so nothing is left out")
    g = read_json(specs(root) / "generate.json")
    if not g or "slice" not in g:
        raise ContractError("no slice: run `pbik synth slice <layout.json>` first")
    if g.get("contractHash") != content_hash(c):
        raise ContractError("the slice was made from another contract: run `pbik synth slice` again")
    body0 = plan_body(g)                          # v1.13.9: as generate.json has it, before any in-memory change
    check_kept_rows(c, g)
    folder = pathlib.Path(out_folder) if out_folder else pathlib.Path(root) / f"{name}.SemanticModel"
    chash = content_hash(c)                       # before month_sorts sets sort-by columns in memory
    from .synth import with_planned_columns
    with_planned_columns(c, g)                    # the plan's calculated columns (top N + Other, bands)
    said = calculated_tables(c, g) + month_sorts(c, g)
    period_note = ensure_periods(g)
    if period_note:
        said.append(period_note)
    if notes is not None:
        notes.extend(said)
    vals = generate_values(c, g, root=root)          # v1.13.17: the one-run pipeline's rows
    if notes is not None:
        notes.extend(g.pop("_renamed", None) or [])
    load = load_check(c, g, vals)                 # v1.13.9: the way Desktop loads it, before anything is written
    if notes is not None:
        notes.extend(load["said"])
    if load["errors"]:
        raise ContractError(refusal(load["errors"], load.get("kinds")))
    write_model(c, g, vals, folder, chash, notes)
    if not out_folder:
        remember_plan(root, body0)                # v1.13.9: what it was made from, for the next rewrite's reason
    from . import udf as U                       # UDFs installed for the synthetic model (pbik udf install)
    wanted = [n for n, v in U.state(root).get("installed", {}).items() if v.get("model") == "synthetic"]
    if wanted:
        names = U.write_functions(folder, U.load(root), wanted, U.load_tokens(root), U.state(root).get("dateTable"))
        if notes is not None:
            notes.append(f"{len(names)} DAX function(s) added for the UDF cards (compatibility level {U.MIN_LEVEL})")
    return folder


def write_model(c, g, vals, folder, chash, notes=None):
    """v1.13.15: write the made-up model folder from rows already made (`vals`), the slice g["slice"] and the
    contract `c` (DAX tables marked keepDax keep their DAX). Used by generate() and by the one-run pipeline
    (synthpipe.py)."""
    folder = pathlib.Path(folder)
    d = folder / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    write_text(folder / "definition.pbism", json.dumps({"version": "4.2", "settings": {}}, indent=2) + "\n")
    write_text(d / "database.tmdl", database_tmdl(c))
    autos = g.get("autoDates") or {}
    tables = sorted(set(g["slice"]) | {a["table"] for a in autos.values()})
    cgs = any((c["tables"].get(t) or {}).get("calculationGroup") for t in g["slice"])
    write_text(d / "model.tmdl", model_tmdl(c, cgs) + "\n"
               f"annotation {DC.SYNTH_MARK} = {chash}\n\nannotation {PLAN_MARK} = {plan_stamp(g)}\n\n"
               + "".join(f"ref table {q(t)}\n" for t in tables))
    fdefs = called_functions(c, g)                    # v1.13.12: the model's own DAX functions the slice calls
    ff = d / "functions.tmdl"
    if fdefs:
        write_text(ff, "\n\n".join("\n".join(P.retag(P.node_of(c["functionDefs"][n]), "function").lines(0))
                                   for n in fdefs) + "\n")
    elif ff.exists() and not U_has_kit(ff):
        ff.unlink()
    if notes is not None:
        notes.extend(left_out_lines(c, fdefs))
    written = set()
    auto_by_table = {a["table"]: ref for ref, a in autos.items()}
    for t in tables:
        f = d / "tables" / f"{t}.tmdl"
        write_text(f, auto_date_tmdl(auto_by_table[t], autos[auto_by_table[t]]) if t in auto_by_table
                   else table_tmdl(c, g, t, vals.get(t, {})))
        written.add(f.name)
    for f in (d / "tables").glob("*.tmdl"):
        if f.name not in written:
            f.unlink()                                  # a table that left the slice (pbik's own synthetic folder)
    rels = []
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        if ft in g["slice"] and tt in g["slice"]:
            rels.append(f"relationship {tag('rel', r['from'], r['to'])}")
            if "props" in r:                          # v1.13.12: every property as written
                rels += P.write("relationship", r["props"], 1) + [""]
            else:
                rels += rel_props(r) + [f"\tfromColumn: {q(ft)}.{q(fc)}", f"\ttoColumn: {q(tt)}.{q(tc)}", ""]
    for ref, a in autos.items():                      # v1.13.11: each date column to its hidden date table
        ft, fc = split_field(ref)
        rels += [f"relationship {tag('rel', ref, a['table'])}", f"\tjoinOnDateBehavior: {a['joinOnDate']}",
                 f"\tfromColumn: {q(ft)}.{q(fc)}", f"\ttoColumn: {q(a['table'])}.Date", ""]
    write_text(d / "relationships.tmdl", "\n".join(rels))
    return folder


def load_check(c, g, vals):
    """v1.13.9: synthload.check plus what the generator capped, and the open-size line: {errors, notes, said,
    rows, estimated, slow}. `said` holds the plain lines for the person."""
    res = SL.check(c, g, vals, g.get("_oversize"))
    said = [f"{t} was cut to {SL.cap(g):,} rows (it would have had {n:,}; the cap is maxTableRows)"
            for t, n in (g.get("_capped") or {}).items()]
    said += list(dict.fromkeys(g.get("_said") or []))      # v1.13.14: what the kit decided (a map's rows), said
    said += res["notes"]
    line, slow = SL.open_size(res)
    said.append(line)
    return dict(res, said=said, slow=slow)


def refusal(errors, kinds=None):
    """v1.13.14: every hard error in one list, with the counts, so none is found only after another is fixed."""
    return ("the made-up model wasn't written, because Desktop would refuse it: " + SL.counts_line(errors, kinds)
            + ": " + "; ".join(f"{k}) {x}" for k, x in enumerate(errors, 1)) + ". Nothing changed on disk.")


PLAN_MARK = "PBIK_SynthPlan"
GEN_VERSION = 25                                 # raise when the made-up rows change (17: v1.13.9, 18: v1.13.11,
                                                  # 19: v1.13.12, every property copied; 20: v1.13.14, keys copied
                                                  # before date rules, map tables two rows per key; 21: v1.13.17,
                                                  # every route's rows from the one-run pipeline, never by name;
                                                  # 22: v1.13.18, date-table columns only by evidence or the pick;
                                                  # 23: v1.13.19, date keys spread over the dates, columns
                                                  # beside dates on any table filled only as picked; 24: v1.13.20,
                                                  # query evidence only when exact, a number sorting a date label
                                                  # one plain value per label, DAX's own result types; 25:
                                                  # v1.13.21, text codes joined to whole numbers are digits, a
                                                  # summarised fact's key drawn from its lookup)


PLAN_KEYS = ("slice", "plannedMeasures", "plannedColumns", "seed", "hints", "dateRange", "contractHash", "prepared",
             "rowsPerYear", "maxTableRows", "reportMeasures", "filterValues")      # v1.13.9: the row settings count too


def plan_body(g):
    return {k: g.get(k) for k in PLAN_KEYS} | {"generator": GEN_VERSION}   # a kit change to the made-up rows remakes it


def plan_stamp(g):
    """What the made-up model was made from (the slice, planned measures and columns, seed, hints, dates)."""
    return hashlib.sha1(json.dumps(plan_body(g), sort_keys=True, default=str).encode()).hexdigest()[:16]


PLAN_FILE = pathlib.Path(".pbik") / "synth-plan.json"
WHY_WORDS = {"slice": "the plan uses different fields", "plannedMeasures": "the planned measures changed",
             "plannedColumns": "the planned columns changed", "seed": "the made-up value seed changed",
             "hints": "the made-up value settings changed", "dateRange": "the date range changed",
             "contractHash": "the approved model description changed", "prepared": "measures moved to the report",
             "rowsPerYear": "the rows-per-year setting changed", "maxTableRows": "the row cap changed",
             "reportMeasures": "the report-level measures changed",
             "filterValues": "the values the report's filters keep changed",
             "generator": "the kit's way of making rows changed (a kit update)"}


def rewrite_reasons(root, g):
    """v1.13.9: why the made-up model is about to be written again, in plain words (from what it was last made
    from), or [] when it was never made."""
    f = pathlib.Path(root) / PLAN_FILE
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["it was made from another plan before (the details weren't kept)"] if \
            any(pathlib.Path(root).glob("*.SemanticModel/definition/model.tmdl")) else []
    new = json.loads(json.dumps(plan_body(g), default=str))
    return [WHY_WORDS.get(k, k) for k in PLAN_KEYS + ("generator",) if old.get(k) != new.get(k)]


def remember_plan(root, body):
    f = pathlib.Path(root) / PLAN_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(body, sort_keys=True, default=str), encoding="utf-8")


def announce_line(name, reasons):
    return (f"The made-up model {name}.SemanticModel is being written again now"
            + (", because " + "; ".join(reasons) if reasons else "") + ". Desktop must close it without saving "
            "and open it again afterwards.")


def after_write(root):
    """v1.13.9: the steps a person asked to run after every write of the made-up model (generate.json `afterWrite`:
    pbik commands, e.g. "validate --layout design/specs/layout.json"). Returns plain lines; a step never stops
    the build. With none set, one line offers it."""
    import shlex, subprocess, sys
    g = read_json(specs(root) / "generate.json", {}) or {}
    steps = [x for x in g.get("afterWrite") or [] if isinstance(x, str) and x.strip()]
    if not steps:
        return ["To run a step after every write of the made-up model (a check, a note), say which and I'll add it "
                "(pbik synth after-write --add)."]
    out = []
    pbik = pathlib.Path(__file__).resolve().parents[1] / "pbik.py"
    for x in steps:
        args = shlex.split(x)
        if args and args[0] == "pbik":
            args = args[1:]
        try:
            r = subprocess.run([sys.executable, str(pbik), *args], cwd=root, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600)
            out.append(f"after the write: pbik {' '.join(args)}: " + ("done" if r.returncode == 0 else
                                                                    f"exit {r.returncode}"))
        except (OSError, subprocess.SubprocessError) as e:
            out.append(f"after the write: pbik {' '.join(args)} didn't run ({e})")
    return out


def whole_plan(root, layout_path, notes=None):
    """v1.13.9: a build from a side layout (the smoke check's one page, a scratch page) never shrinks the made-up
    model to that page: its fields join the project's own layout.json, so every page keeps its tables. Returns the
    layout path to slice from (the project's own when it is that one, or there is no other)."""
    main = specs(root) / "layout.json"
    lp = pathlib.Path(layout_path)
    if not lp.is_absolute():
        lp = pathlib.Path(root) / lp
    try:
        if not main.exists() or lp.resolve() == main.resolve():
            return layout_path
        side, own = read_json(lp, {}) or {}, read_json(main, {}) or {}
    except OSError:
        return layout_path
    merged = dict(own)
    merged["visuals"] = list(own.get("visuals") or []) + list(side.get("visuals") or [])
    rm = dict(side.get("reportMeasures") or {})
    rm.update(own.get("reportMeasures") or {})
    if rm:
        merged["reportMeasures"] = rm
    from .slicerfit import kit_temp
    out = kit_temp() / f"whole-plan-{abs(hash(str(pathlib.Path(root).resolve()))) % 10**8}.json"
    out.write_text(json.dumps(merged), encoding="utf-8")
    if notes is not None:
        notes.append(f"the made-up model keeps every page's tables: the fields of {lp.name} were added to the "
                     "project's own layout.json, never in place of it")
    return out


def ensure(root, name, layout_path, notes=None, announce=None):
    """Before a build on the made-up model (v1.12): slice from the layout and write <name>.SemanticModel when it is
    missing or was made from another plan (new fields, planned measures or columns), then verify it. Returns "made",
    "updated", "current", or None when the project has no approved contract or the folder is the person's own model
    (never touched). Raises ContractError when the plan names a field the model doesn't have."""
    from . import synth as S
    root = pathlib.Path(root)
    try:
        S.load_contract(root)
    except ContractError as e:
        if (specs(root) / "contract.json").exists() and (root / f"{name}.SemanticModel").exists():
            if notes is not None:            # a contract changed since its approval: the model stays as it was, said
                notes.append(f"the made-up model was not remade: {e}")
            return "stale"
        return None
    folder = root / f"{name}.SemanticModel"
    if folder.exists() and not DC.is_synthetic(folder):
        return None
    layout_path = whole_plan(root, layout_path, notes)
    g, missing = S.slice_(root, layout_path)
    if missing:
        raise ContractError("the plan uses field(s) the model doesn't have: " + ", ".join(missing))
    f = folder / "definition" / "model.tmdl"
    g_now = read_json(specs(root) / "generate.json", {})
    stamp = plan_stamp(g_now)
    if f.exists() and f"{PLAN_MARK} = {stamp}" in f.read_text(encoding="utf-8"):
        return "current"
    was = folder.exists()
    if was:                                       # v1.13.9: said first, plainly, never a silent rewrite
        line = announce_line(name, rewrite_reasons(root, g_now))
        (announce or (notes.append if notes is not None else (lambda *_: None)))(line)
    try:                                          # the kept model per real model gets the plan too
        from . import packs as PK
        PK.remember(root, out=lambda *a: None)
    except Exception as e:                        # noqa: BLE001  never stops a build; it says why
        if notes is not None:
            notes.append(f"the model pack wasn't updated: {e}")
    generate(root, name, notes=notes)             # v1.13.17: the one-run pipeline's rows (synthpipe.build)
    errs, _ = verify(root, folder)
    if errs:
        raise ContractError("the made-up model doesn't match the contract: " + "; ".join(errs[:3]))
    if notes is not None:
        notes.extend(after_write(root))
    return "updated" if was else "made"


def norm_dax(x):
    return re.sub(r"\s+", " ", (x or "").strip())


def verify(root, model_folder):
    """(errors, notes): the synthetic model against the contract slice."""
    c = load_contract(root, need_approval=False)
    g = read_json(specs(root) / "generate.json", {})
    from .synth import with_planned_columns
    with_planned_columns(c, g)
    calculated_tables(c, g)                       # the same in-memory types generate used
    m = tmdl.load(model_folder)
    errs, notes = [], []
    if not DC.is_synthetic(model_folder):
        errs.append(f"{model_folder}: no {DC.SYNTH_MARK} annotation (not a pbik synthetic model)")
    dev = {(N.key(x.get("table")), N.key(x.get("column"))): x for x in g.get("deviations", [])}
    planned = g.get("plannedMeasures", {})
    sl = g.get("slice", {})
    for t, e in sl.items():
        mt = N.find(m.tables, t)
        if not mt:
            errs.append(f"table {t}: missing")
            continue
        for x in e["columns"]:
            col = N.find(m.tables[mt].columns, x)
            want = c["tables"][t]["columns"][x]["type"]
            got = m.tables[mt].columns[col].data_type if col else None
            if not col:
                errs.append(f"{t}[{x}]: missing")
            elif got != want:
                d = dev.get((N.key(t), N.key(x)))
                if d:
                    notes.append(f"{t}[{x}]: {got} instead of {want} (deviation: {d.get('why', '')})")
                else:
                    errs.append(f"{t}[{x}]: type {got}, contract {want}")
        for x in e["measures"]:
            if N.ci_in(x, list(g.get("prepared", [])) + list(g.get("reportMeasures") or {}))                     and x not in c["tables"][t]["measures"]:
                continue
            ms = N.find(m.tables[mt].measures, x)
            want = c["tables"][t]["measures"].get(x, planned.get(x, {})).get("expression")
            if not ms:
                errs.append(f"{t}[{x}]: measure missing")
            elif norm_dax(m.tables[mt].measures[ms].expression) != norm_dax(want):
                errs.append(f"{t}[{x}]: DAX differs from the contract")
    have = {tuple(N.key(v) for v in r.from_column + r.to_column): r for r in m.relationships
            if r.from_column and r.to_column}
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        got = have.get(tuple(N.key(v) for v in (ft, fc, tt, tc)))
        if ft in sl and tt in sl and not got:
            errs.append(f"relationship {r['from']} -> {r['to']}: missing")
        elif got:                                     # v1.13.5: direction and active state as the real model has them
            if got.both_ways != (r.get("crossFilter") == "both"):
                errs.append(f"relationship {r['from']} -> {r['to']}: filter direction differs from the model")
            if got.active != (r.get("active") is not False):
                errs.append(f"relationship {r['from']} -> {r['to']}: active state differs from the model")
    from . import synthmirror as MI                # v1.13.11: and against the real script itself (the mirror check)
    m_errs, m_notes = MI.check(root, model_folder, c, g)
    errs += [f"mirror: {x}" for x in m_errs]
    notes += [f"mirror: {x}" for x in m_notes]
    return errs, notes
