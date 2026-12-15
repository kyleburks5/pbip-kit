"""v1.13.15: one ordered build for the made-up model ("works in one run").

The made-up model copies the real model's structure exactly from its script and fills it with small made-up rows.
Instead of one rule per formula style, every model goes through the same five steps:

  (a) read    the script into an object graph (the contract: tables, typed columns, formats, relationships, measures);
  (b) classify every table by how the script defines it, never by its name:
              typed-in      rows typed into the model (Enter data): copied as written, its size fixed by the script;
              query-loaded  loaded by a query: made up here;
              calculated    a DAX table: built by the engine from the tables it reads;
              measure-only  no columns: nothing to make;
              calculation group: one row per item, as written;
              (Power BI's automatic date/time tables are never copied: counted, and a hidden stand-in is made.)
  (c) order   the tables by what they depend on (relationships: the one side first; formulas: what a DAX table reads
              first). A one side that is a DAX table built from its own many side comes after it (its keys come from
              that table). Tables that still depend on each other in a circle stop the build, named;
  (d) make    dimensions first (small, unique keys of the key column's own type), then facts, every foreign key drawn
              from the one side's real keys, between the floor (every slicer value a few times) and the ceiling;
  (e) build   each DAX table in the engine and read its real size; over the ceiling and not fixed by the script, the
              tables it reads are shrunk and it is built again (at most SHRINK_ROUNDS times); if it still doesn't fit,
              the build stops and names it. The rule-based estimate (synthload.estimate) is only a fast first guess
              and a safety check: an estimate under what the engine built is recorded as an estimate bug.

The hard rules are the constants below (changed only by a release). Nothing is decided by a table or column name:
only by type, format string, relationships and how a table is defined. Nothing is guessed: what can't be worked out
from the script or measured in the engine stops the build with a stop report (synthstop.py).
"""
import datetime as dt
import hashlib
import pathlib
import random
import re
import time

from . import names as N, synthfit as SF

# ---------------------------------------------------------------- the hard rules (a release changes them)
CEILING = 10_000            # rule 1: no made-up table above this many rows (except those the script fixes, rule 2)
FLOOR_REPEATS = 3           # rule 1: every value of every slicer field appears at least this often in each fact
FACT_ROWS = 3_000           # a fact table's rows to start from ("a few thousand")
DIM_ROWS = 24               # a dimension's rows to start from (small)
VALUE_DOMAIN = 6            # distinct values of a plain text or whole-number attribute
SLICER_MAX_VALUES = 60      # without a layout, a one-side column with at most this many values counts as a slicer field
SHRINK_ROUNDS = 4           # rule (e): bounded retries when a DAX table is over the ceiling
DATE_YEARS = 5              # the made-up date range: whole years, ending with last year
LOCAL_BUILD_LIMIT = 2_000_000   # an estimate above this is shrunk before the engine builds anything (a safety check)

TYPED, QUERY, CALC, MEASURES, GROUP = "typed-in", "query-loaded", "calculated", "measure-only", "calculation group"
KINDS = (TYPED, QUERY, CALC, MEASURES, GROUP)
NUMBER = {"int64", "double", "decimal"}
KNOWN_TYPES = {"int64", "double", "decimal", "string", "boolean", "dateTime"}


class Stop(Exception):
    """The build can't go on without guessing. `kind` and `rule` are plain words with no names; `where` names the
    object for the person on this machine only (never written to a stop report); `shape` is a made-up description of
    the shape that stopped (generic names), for a home test; `counts` are numbers."""

    def __init__(self, kind, rule, where="", shape=None, counts=None, stage="build"):
        super().__init__(f"{kind}: {rule}" + (f" ({where})" if where else ""))
        self.kind, self.rule, self.where, self.shape, self.counts, self.stage = kind, rule, where, shape or {}, \
            counts or {}, stage


def _split(field):
    from .synth import split_field
    return split_field(field)


def rng(seed, *parts):
    h = hashlib.sha1("/".join([str(seed)] + [str(p) for p in parts]).encode("utf-8")).hexdigest()
    return random.Random(int(h[:16], 16))


# ---------------------------------------------------------------- (a) + (b) read and classify
def tables_read(c, expr):
    """Contract tables a DAX expression reads (by reference, never by meaning)."""
    from .synthgen import dax_tables
    return dax_tables(c, expr)


def reads_any_table(c, t):
    tb = c["tables"][t]
    expr = tb.get("expression") or ""
    return bool(tables_read(c, expr) - {t}) or bool(re.search(r"\bCALENDARAUTO\s*\(", expr, re.I))


def classify(c, collect=None):
    """{table: kind} from how the script defines each table. Raises Stop for a source the kit can't make; with
    `collect` (collect-all) records it and takes the table as a query table that is left empty (v1.13.21)."""
    out = {}
    for t, tb in c["tables"].items():
        src = tb.get("source")
        if tb.get("calculationGroup"):
            out[t] = GROUP
        elif src == "measures" or not tb.get("columns"):
            out[t] = MEASURES
        elif src == "enter-data":
            out[t] = TYPED if typed_kept(c, t) else QUERY   # v1.13.17: "synthesize" makes rows by type
        elif src == "calculated" and tb.get("expression"):
            out[t] = CALC
        elif src == "m":
            out[t] = QUERY
        else:
            s_ = Stop("unsupported table source", "a table loaded in a way the kit doesn't make (only queries, "
                      "typed-in rows, DAX tables and calculation groups are made)", t,
                      {"tables": [{"kind": f"source {src or 'none'}"}]})
            if collect is None:
                raise s_
            collect.append(s_)
            out[t] = QUERY
            tb["notMade"] = s_.kind
    return out


STAND_IN_TYPE = "string"


def stand_in_types(c):
    """v1.13.19 (collect-all only): every column whose type isn't known gets a labelled stand-in type (text), so every
    later stage still runs; [(table, column)] given one. Never used for a model a person approves."""
    out = []
    for t, tb in c["tables"].items():
        for x, col in tb["columns"].items():
            if col.get("type") not in KNOWN_TYPES:
                col["type"], col["standInType"] = STAND_IN_TYPE, "no type stated or worked out"
                out.append((t, x))
    return out


def typed_kept(c, t):
    """v1.13.17: a typed-in table keeps its rows unless the person chose made-up rows for it ("synthesize" or "drop" on
    its flag); no resolution (the one run sets "copy as written" itself) keeps them, as before."""
    res = [f.get("resolution") for f in c.get("flags") or [] if f.get("kind") == "enter-data"
           and f.get("table") == t and f.get("resolution")]
    return not res or res[-1] not in ("synthesize", "drop")


def fixed_by_script(c, kinds, t):
    """Rule 2: a table whose size the script itself fixes (typed-in rows; a DAX table that reads no other table, such
    as a calendar between fixed dates, a list or a series). Never shrunk."""
    if kinds[t] == TYPED or kinds[t] == GROUP:
        return True
    return kinds[t] == CALC and not reads_any_table(c, t)


# ---------------------------------------------------------------- (c) order
def relations(c):
    """[(many table, many column, one table, one column, relationship)] as the script writes them (from = many)."""
    out = []
    for r in c["relationships"]:
        (ft, fc), (tt, tc) = _split(r["from"]), _split(r["to"])
        if ft in c["tables"] and tt in c["tables"]:
            out.append((ft, fc, tt, tc, r))
    return out


def _reach(c, start, deps):
    seen, todo = set(), [start]
    while todo:
        x = todo.pop()
        for y in deps.get(x, ()):
            if y not in seen:
                seen.add(y)
                todo.append(y)
    return seen


def formula_deps(c, kinds):
    """{table: tables its DAX table definition or calculated columns read}."""
    out = {}
    for t, tb in c["tables"].items():
        d = set()
        if kinds.get(t) == CALC:
            d |= tables_read(c, tb.get("expression") or "")
        for col in tb.get("columns", {}).values():
            if col.get("expression"):
                d |= tables_read(c, col["expression"])
        d.discard(t)
        out[t] = d
    return out


def order(c, kinds):
    """Tables in build order. A one side comes before its many side, unless the one side is a DAX table built from
    the many side (its keys come from it); what a DAX table reads comes before it. A circle stops the build."""
    fdeps = formula_deps(c, kinds)
    tdeps = {t: (set(fdeps[t]) if kinds[t] == CALC else set()) for t in c["tables"]}
    for ft, fc, tt, tc, r in relations(c):
        if ft == tt:
            continue
        if kinds[tt] == CALC and ft in _reach(c, tt, tdeps):
            continue                                      # the one side's keys come from the many side itself
        tdeps[ft].add(tt)
    for (t, x), (tt, tc) in drawn_from(c, kinds).items():    # v1.13.21: a fact summarised by a DAX table, whose key
        if tt != t and t not in _reach(c, tt, tdeps):        # joins a lookup of the other type: the lookup first
            tdeps[t].add(tt)
    done, out, busy = set(), [], []
    pos = {t: k for k, t in enumerate(c["tables"])}     # ties: the script's own order, never a name
    for t in sorted(c["tables"], key=lambda x: (len(tdeps[x]), pos[x])):
        _visit(t, tdeps, done, out, busy, c)
    return out, tdeps


# ---------------------------------------------------------------- a whole number joined to text (v1.13.21)
DIGITS = re.compile(r"0|[1-9]\d*")           # a code equal to a whole number: no letters, no ".0", no leading zeros


def _typ(c, t, x):
    return ((c["tables"].get(t) or {}).get("columns", {}).get(x) or {}).get("type")


def _cross_joins(c):
    """The relationships between a whole-number column and a text one."""
    return [(ft, fc, tt, tc) for ft, fc, tt, tc, _ in relations(c)
            if {_typ(c, ft, fc), _typ(c, tt, tc)} == {"int64", "string"}]


def _copied(c):
    """{(DAX table, column): {(table, column) it copies}} (synthreads: by the formula, never by a name)."""
    from . import synthreads as RD
    r, out = RD.Reader(c), {}
    for t, tb in c["tables"].items():
        if tb.get("source") == "calculated" and tb.get("expression") and not tb.get("calculationGroup"):
            for x, src in r.lineage(t).items():
                out[(t, x)] = set(src)
    return out


def number_texts(c):
    """{(table, text column)} whose values must be whole numbers written as text: every text column that meets a
    whole-number one, through relationships and the columns DAX tables copy. Empty when no join crosses the types."""
    cross = _cross_joins(c)
    if not cross:
        return set()
    near = {}
    edges = [((ft, fc), (tt, tc)) for ft, fc, tt, tc, _ in relations(c)]
    edges += [(a, b) for a, bs in _copied(c).items() for b in bs]
    for a, b in edges:
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    seen, todo = set(), [p for ft, fc, tt, tc in cross for p in ((ft, fc), (tt, tc))]
    while todo:
        p = todo.pop()
        if p not in seen:
            seen.add(p)
            todo += list(near.get(p, ()))
    return {(t, x) for t, x in seen if _typ(c, t, x) == "string"}


def drawn_from(c, kinds):
    """{(query table, column): (lookup table, key column)}: a plain column that a DAX table copies into a key joined to
    a lookup of the other type: its values are drawn from that lookup's keys, so every key of the summarised fact
    matches (the kit can't change the DAX table's own rows)."""
    out, copied = {}, None
    for ft, fc, tt, tc in _cross_joins(c):
        if kinds.get(ft) != CALC or tt == ft:
            continue
        copied = _copied(c) if copied is None else copied
        seen, todo = set(), [(ft, fc)]
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            if kinds.get(p[0]) == CALC:
                todo += list(copied.get(p, ()))
            elif kinds.get(p[0]) == QUERY and p[0] != tt and \
                    not (c["tables"][p[0]]["columns"].get(p[1]) or {}).get("expression"):
                out.setdefault(p, (tt, tc))
    return out


def not_made(c, plan):
    """Tables collect-all left empty because they couldn't be made, and the DAX tables that read one of them: what is
    wrong with those rows is already listed, once (v1.13.21)."""
    bad = set(plan.stand_ins)
    if not bad:
        return bad
    deps = formula_deps(c, plan.kinds)
    return bad | {t for t in c["tables"] if plan.kinds.get(t) == CALC and bad & _reach(c, t, deps)}


def _visit(t, deps, done, out, busy, c):
    if t in done:
        return
    if t in busy:
        loop = busy[busy.index(t):]
        raise Stop("tables in a circle", "tables depend on each other in a circle (relationships and formulas), so "
                   "none can be made first", " -> ".join(loop + [t]),
                   {"tables": [{"kind": "in a circle"} for _ in loop]}, {"tables in the circle": len(loop)})
    busy.append(t)
    pos = {x: k for k, x in enumerate(c["tables"])}
    for d in sorted(deps.get(t, ()), key=lambda x: pos.get(x, 0)):
        if d in c["tables"]:
            _visit(d, deps, done, out, busy, c)
    busy.pop()
    done.add(t)
    out.append(t)


# ---------------------------------------------------------------- (d) make
def fmt_of(col):
    fs = col.get("formatString")
    if fs:
        return str(fs)
    for p in col.get("props") or []:
        if p.get("key") == "formatString":
            return p["lines"][0].split(":", 1)[1].strip()
    return ""


SHOWS_TIME = re.compile(r"(?i)general date|long time|short time|(^|[^a-z])h{1,2}([^a-z]|$)|:nn|:ss|am/pm")
PERCENT = re.compile(r"%")
CURRENCY = re.compile(r"[$€£¥]|\\\$|\[\$")


def value_kind(typ, fmt):
    """Rule 8 (plausible values): from the type and format string only."""
    if typ in ("double", "decimal"):
        if PERCENT.search(fmt or ""):
            return "share"
        if CURRENCY.search(fmt or "") or typ == "decimal":
            return "money"
        return "amount"
    if typ == "int64":
        return "count"
    return typ


def plain_values(r, typ, fmt, n, domain, dates, label, whole=False):
    """n values of a column that is neither a key nor a foreign key, of its type and format."""
    vk = value_kind(typ, fmt)
    if typ == "string":
        if domain:                                        # v1.13.23: real labels are never mixed with "Value 3"
            return SF.labelled(list(domain), n, r, whole)
        return SF.skewed([f"{label} {k}" for k in range(1, VALUE_DOMAIN + 1)], n, r, 1)
    if typ == "boolean":
        yes = 0.3 if list(domain) == [False] else 0.7     # v1.13.23: uneven, as a real flag is
        return [k == 0 if k < 2 else r.random() < yes for k in range(n)]
    if typ == "dateTime":
        days = [dates[r.randrange(len(dates))] for _ in range(n)]
        if SHOWS_TIME.search(fmt or ""):              # v1.13.17: a format that shows the time gets times of day
            return [d + dt.timedelta(minutes=r.randrange(24 * 60)) for d in days]
        return days
    if vk == "count":
        pool = [v for v in domain if isinstance(v, int) and not isinstance(v, bool)]
        if pool and len(pool) >= VALUE_DOMAIN:
            return [pool[k % len(pool)] if k < len(pool) else r.choice(pool) for k in range(n)]
        if pool and set(pool) <= {0, 1}:                  # v1.13.23: only compared with 0 and 1: a flag
            return SF.spread(pool, [x for x in (0, 1) if x not in pool], n, r)
        if pool:                                          # v1.13.17: the formula's values beside others
            return mixed(r, pool, [k for k in range(1, VALUE_DOMAIN * 3 + 1) if k not in pool], n)
        return [r.randint(1, VALUE_DOMAIN * 3) for _ in range(n)]
    if vk == "share":
        return [round(r.uniform(0.02, 0.98), 4) for _ in range(n)]
    if vk == "money":
        return [round(r.uniform(10, 1000), 2) for _ in range(n)]
    return [round(r.uniform(1, 1000), 2) for _ in range(n)]


def mixed(r, lits, fill, n):
    """v1.13.17: a column the formulas compare with a few values (Claim Type = "Drug"): those values in a realistic
    share (a quarter each, at most half together), the rest of the rows other values of the same type, so a
    "not Drug" measure has rows and a slicer on it has several entries. Never chosen from the column's name."""
    share = min(0.5, 0.25 * len(lits))
    first = list(lits) + list(fill)
    return [first[k] if k < len(first) else (r.choice(lits) if r.random() < share else r.choice(fill))
            for k in range(n)]


def key_values(typ, n, dates, domain=(), digits=False):
    """n unique keys of the key column's own type; literal values the formulas compare with come first. `digits`
    (v1.13.21): a text key joined to a whole number: "1", "2", ... (number_texts)."""
    lead = list(dict.fromkeys(v for v in domain if v is not None))[:n]
    out, k = list(lead), 1
    seen = set(map(_jk, lead))
    step = max(1, len(dates) // max(1, n)) if dates else 1   # v1.13.19: date keys spread over the whole range
    while len(out) < n:
        if typ == "dateTime":
            i = (k - 1) * step if (k - 1) * step < len(dates) else k - 1
            if i >= len(dates):
                raise Stop("key domain too small", "a date key needs more distinct days than the date range has",
                           counts={"keys needed": n, "days": len(dates)})
            v = dates[i]
        elif typ == "string":
            v = str(k) if digits else f"K{k:05d}"
        elif typ == "int64":
            v = k
        elif typ in ("double", "decimal"):
            v = float(k)
        elif typ == "boolean":
            if k > 2:
                raise Stop("key domain too small", "a true/false key has only two values", counts={"keys needed": n})
            v = k == 1
        else:
            raise Stop("unknown type", "a key column whose type the script doesn't state", counts={})
        k += 1
        if _jk(v) not in seen:
            seen.add(_jk(v))
            out.append(v)
    return out


def _jk(v):
    from .daxeval import jk
    return jk(v)


def convert_key(v, typ):
    """A one-side key in the many side's own type (the type pairs synthload.cross_type allows)."""
    if v is None:
        return None
    if typ == "string":
        if isinstance(v, (dt.date, dt.datetime)):
            return v.strftime("%Y-%m-%d")
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)
    if typ == "int64":
        if isinstance(v, str):                            # v1.13.21: the codes Desktop matches (its test: "02", "3.0"
            m = re.fullmatch(r"\s*(-?\d+)(?:\.0+)?\s*", v)   # and " 4" match 2, 3 and 4; a code with a letter never)
            return int(m.group(1)) if m else None
        if isinstance(v, float):
            return int(v) if v.is_integer() else None
        return v
    if typ in ("double", "decimal"):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    return v


def year_columns(c, kinds, ones, many, picked, dates):
    """v1.13.23 (C2): {date table: [whole-number columns]} whose picked or compared values are all years of the date
    range: they hold the year of their row's date, so the pick finds rows. Decided by the values, never the name."""
    years = {d.year for d in dates}
    out = {}
    for (t, x), vs in picked.items():
        if kinds.get(t) != QUERY or t not in c["tables"] or x in ones.get(t, ()) or x in many.get(t, {}):
            continue
        col = c["tables"][t]["columns"].get(x) or {}
        vs = [fits(v, "int64") for v in vs]
        if col.get("type") == "int64" and not col.get("expression") and vs and set(vs) <= years:
            try:
                if date_key(c, t, ones.get(t, [])):
                    out.setdefault(t, []).append(x)
            except Stop:
                continue
    return out


def date_list(g):
    a, b = g["dateRange"]
    a, b = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    return [dt.datetime(a.year, a.month, a.day) + dt.timedelta(days=k) for k in range((b - a).days + 1)]


def default_range(c, today=None, layout=None):
    """v1.13.23: whole years, by the one rule both made-up routes use (synthfit.date_range): the years the report shows,
    else the kit's one default (synthvalues.default_range), widened to the years the formulas name."""
    return SF.date_range(c, None, layout, today)[0]


def date_key(c, t, one_cols):
    """A table the script marks as a date table (dataCategory Time): its date key is the column marked isKey, else
    the date column a relationship joins to, else its only date column. None when the script doesn't say."""
    tb = c["tables"][t]
    if str(tb.get("dataCategory") or "").lower() != "time":
        return None
    cols = tb["columns"]
    marked = [x for x, v in cols.items() if v.get("isKey") and v.get("type") == "dateTime"]
    if marked:
        return marked[0]
    joined = [x for x in one_cols if cols.get(x, {}).get("type") == "dateTime"]
    if joined:
        return joined[0]
    dates = [x for x, v in cols.items() if v.get("type") == "dateTime" and not v.get("expression")]
    if len(dates) == 1:
        return dates[0]
    raise Stop("date table without a date key", "a table marked as a date table has no single date column marked "
               "as its key", t, {"tables": [{"kind": "date table", "date columns": len(dates)}]})


class Plan:
    """What the build decided and measured, per table (no values)."""

    def __init__(self):
        self.kinds, self.order, self.rows, self.fixed, self.estimates, self.engine_rows = {}, [], {}, {}, {}, {}
        self.shrunk, self.timings, self.notes, self.estimate_bugs, self.stand_ins = {}, {}, [], [], {}
        self.engine, self.skipped, self.floor, self.slicers = None, {}, [], []


def literal_domains(c):
    """{(table, column): [literal values the formulas compare it with]} (synthvalues.filter_literals)."""
    from . import synthvalues as SV
    sl = {t: {"columns": list(e["columns"]), "measures": list(e["measures"])} for t, e in c["tables"].items()}
    lits, _ = SV.filter_literals(c, SV.model_exprs(c, {"slice": sl}), list(sl))
    return {k: list(v.get("values") or []) for k, v in lits.items()}


def typed_rows(c, source, t):
    """{column: [values]} of a typed-in table, copied as written from the script, each in its column's type. A
    value that doesn't fit its column's type stops the build (never converted by guess)."""
    from . import synth as S, synthload as SL
    kept = c["tables"][t].get("rows")
    if (not source or not pathlib.Path(str(source)).exists()) and isinstance(kept, dict) and kept.get("rows"):
        cols = c["tables"][t]["columns"]                # v1.13.17: the rows the contract keeps (no script at hand)
        return {x: [r[kept["columns"].index(x)] if x in kept["columns"] else None for r in kept["rows"]]
                for x in cols if not cols[x].get("expression")}
    model = _script_model(source) if source else None
    tm = model.tables.get(t) if model else None
    part = tm.partitions[0] if tm is not None and tm.partitions else None
    rows = S.decode_enter_data(part[1] if part else "")
    if rows is None:
        raise Stop("typed-in rows unreadable", "the rows typed into a table couldn't be read from the script", t)
    header = re.search(r"type table \[([^\]]*)\]", part[1] or "")
    names = [x.split("=")[0].strip().strip('#"').strip('"') for x in header.group(1).split(",")] if header else []
    cols = c["tables"][t]["columns"]
    out = {}
    for x, col in cols.items():
        if col.get("expression"):
            continue
        src = (next((p["lines"][0].split(":", 1)[1].strip() for p in col.get("props") or []
                     if p["key"] == "sourceColumn"), None) or col.get("sourceColumn") or x).strip("[]")
        if src not in names:
            raise Stop("typed-in column not found", "a typed-in table's column has no column of that name in its "
                       "typed rows", f"{t}[{x}]")
        i = names.index(src)
        typ = col.get("type")
        vals = []
        for row in rows:
            raw = row[i] if i < len(row) else None
            v = _typed_value(raw, typ)
            if raw not in (None, "") and (v is None or not SL.fits(v, typ)):
                raise Stop("typed-in value of another type", "a value typed into a table doesn't fit its column's "
                           "type", f"{t}[{x}]", {"tables": [{"kind": TYPED, "column type": typ}]})
            vals.append(v)
        out[x] = vals
    return out


def _typed_value(raw, typ):
    if raw is None or raw == "":
        return None
    try:
        if typ == "int64":
            return int(str(raw).strip())
        if typ in ("double", "decimal"):
            return float(str(raw).strip())
        if typ == "boolean":
            s = str(raw).strip().lower()
            return True if s in ("true", "1") else False if s in ("false", "0") else None
        if typ == "dateTime":
            return dt.datetime.fromisoformat(str(raw).strip()[:19])
        return str(raw)
    except ValueError:
        return None


_SCRIPT_CACHE = {}


def _script_model(source):
    from . import synth as S
    if source not in _SCRIPT_CACHE:
        _SCRIPT_CACHE.clear()
        _SCRIPT_CACHE[source] = S.read_model(source)[0]
    return _SCRIPT_CACHE[source]


def one_sides(c):
    """{table: [its columns other tables join to]}."""
    out = {}
    for ft, fc, tt, tc, r in relations(c):
        out.setdefault(tt, [])
        if tc not in out[tt]:
            out[tt].append(tc)
    return out


def many_sides(c):
    out = {}
    for ft, fc, tt, tc, r in relations(c):
        out.setdefault(ft, {}).setdefault(fc, []).append((tt, tc))
    return out


def slicer_fields(c, layout=None):
    """[(table, column)] the floor applies to: the layout's slicers (layout.json visuals), else None (build() then
    takes every one-side column with few values, measured)."""
    if not layout:
        return None
    from . import synthselect as SS
    from .synth import split_field
    out = []
    visuals = layout.get("visuals") or [v for p in (layout.get("pages") or []) if isinstance(p, dict)
                                        for v in p.get("visuals") or []]
    for v in visuals:
        if (v.get("type") or "") not in SS.SLICERS:
            continue
        for refs in (v.get("bindings") or v.get("fields") or {}).values():
            for ref in refs if isinstance(refs, list) else [refs]:
                ref = ref.get("field") if isinstance(ref, dict) else ref
                if isinstance(ref, str) and "[" in ref and not ref.startswith("["):
                    t, x = split_field(ref)
                    t = t[1:-1].replace("''", "'") if t.startswith("'") and t.endswith("'") else t
                    t = N.find(c["tables"], t) or t
                    if t in c["tables"]:
                        out.append((t, N.find(c["tables"][t]["columns"], x) or x))
    return list(dict.fromkeys(out))


def spread_keys(c, joined, pool, n, r):
    """v1.13.23 (C3): a foreign key's rows by uneven shares (every key kept above the floor); a date table's keys stay
    even, so every day and month has rows."""
    for tt, _ in joined:
        try:
            if date_key(c, tt, one_sides(c).get(tt, [])):
                return cyclic(pool, n, r)
        except Stop:
            return cyclic(pool, n, r)
    if pool and isinstance(pool[0], (dt.date, dt.datetime)):
        return cyclic(pool, n, r)
    return SF.skewed(pool, n, r, FLOOR_REPEATS)


def make_table(c, g, t, kinds, vals, n, lits, dates, seed, digits=(), drawn=None, empty=()):
    """{column: [values]} for one query-loaded table of n rows, name-free. v1.13.21: `digits` the text columns whose
    values are whole numbers as text (number_texts), `drawn` the columns drawn from a lookup's keys (drawn_from),
    `empty` the tables that couldn't be made (their keys say nothing)."""
    tb = c["tables"][t]
    cols = {x: v for x, v in tb["columns"].items() if not v.get("expression")}
    ones = one_sides(c).get(t, [])
    many = many_sides(c).get(t, {})
    dkey = date_key(c, t, ones)
    out = {}
    if dkey:
        days = dates
        out[dkey] = list(days)
        n = len(days)
    for x, col in cols.items():
        typ = col.get("type")
        if typ not in KNOWN_TYPES:
            raise Stop("unknown type", "a column whose data type the script doesn't state (or the kit can't work "
                       "out from its formula)", f"{t}[{x}]", {"columns": [{"type": str(typ)}]})
        if x in out:
            continue
        r = rng(seed, t, x)
        if x in many:                                     # a foreign key: the one side's real keys, never made up
            pool = None
            for tt, tc in many[x]:
                if tt not in vals or tt in empty:
                    continue                              # a one side built later from this table (order())
                ks = [convert_key(k, typ) for k in vals[tt].get(tc, [])]
                ks = [k for k in dict.fromkeys(ks) if k is not None]
                pool = ks if pool is None else [k for k in pool if _jk(k) in {_jk(y) for y in ks}]
            if pool is None:
                pool = key_values(typ, min(DIM_ROWS, n), dates, lits.get((t, x), ()), (t, x) in digits)
            if not pool:
                raise Stop("no common key", "a column joined to a table that holds no key it can match (a whole number "
                           "never matches a code with letters), or to tables with no key in common", f"{t}[{x}]",
                           {"tables": [{"kind": QUERY, "key type": typ, "one side": kinds.get(tt), "its key type":
                                        _typ(c, tt, tc)} for tt, tc in many[x]]})
            out[x] = spread_keys(c, many[x], pool, n, r)
            if typ == "dateTime" and shaped_dates(g, t, x):   # v1.13.17: the plan's shape, on the one side's dates
                from . import synthgen as G
                have = {(k.year, k.month, k.day): k for k in pool if isinstance(k, (dt.date, dt.datetime))}
                want = G.fact_dates(rng(seed, t, x, "shape"), g, (g.get("hints") or {}).get(t) or {}, n, x)
                out[x] = [have.get((d.year, d.month, d.day), o) for d, o in zip(want, out[x])]
        elif x in ones:                                   # a key other tables join to: unique, of its own type
            out[x] = key_values(typ, n, dates, lits.get((t, x), ()), (t, x) in digits)
        elif (drawn or {}).get((t, x)) and drawn[(t, x)][0] in vals and drawn[(t, x)][0] not in empty:
            tt, tc = drawn[(t, x)]                        # v1.13.21: a DAX table copies it into a key of the other
            pool = [k for k in dict.fromkeys(convert_key(k, typ) for k in vals[tt].get(tc, [])) if k is not None]
            if not pool:                                  # type: only that lookup's keys can match
                raise Stop("no common key", "a column a DAX table copies into a key holds no value its lookup table can "
                           "match (a whole number never matches a code with letters)", f"{t}[{x}]",
                           {"tables": [{"kind": QUERY, "key type": typ, "one side": kinds.get(tt),
                                        "its key type": _typ(c, tt, tc)}]})
            out[x] = spread_keys(c, [(tt, tc)], pool, n, r)
        elif (t, x) in digits:
            pool = list(dict.fromkeys([str(v) for v in lits.get((t, x), ())] + [str(k) for k in range(1, VALUE_DOMAIN + 1)]))
            out[x] = [pool[k] if k < len(pool) else r.choice(pool) for k in range(n)]
        elif typ == "dateTime" and shaped_dates(g, t, x):     # v1.13.17: the plan's trend / month-end setting
            from . import synthgen as G
            out[x] = [dt.datetime(d.year, d.month, d.day) for d in
                      G.fact_dates(r, g, (g.get("hints") or {}).get(t) or {}, n, x)]
        else:
            e = (g.get("expect") or {}).get((t, x))       # v1.13.23 (C4): the range a visual declares
            out[x] = SF.in_range(e, typ, n, r, dates) if e else None
            if out[x] is None:
                out[x] = plain_values(r, typ, fmt_of(col), n, lits.get((t, x), ()), dates, "Value",
                                      x in (((g.get("hints") or {}).get(t) or {}).get("values") or {}))
    for x in (g.get("yearColumns") or {}).get(t, ()):    # v1.13.23: a number beside the date the report picks years in
        if dkey and x in out:
            out[x] = [d.year for d in out[dkey]]
    for x, col in cols.items():                         # sort-by columns: one sort value per value, as a real label
        # has (the kit's own made-up rows only: Desktop also accepts a repeated label, so typed-in rows stay as written)
        sb = N.find(cols, col.get("sortBy") or "")
        if sb and sb in out and x in out and sb not in ones and sb not in many:
            order_ = list(dict.fromkeys(sorted(set(out[x]), key=lambda v: (v is None, str(v)))))
            rank = {_jk(v): k + 1 for k, v in enumerate(order_)}
            styp = cols[sb].get("type")
            out[sb] = [convert_key(rank[_jk(v)], styp) if styp != "dateTime" else dates[rank[_jk(v)] - 1]
                       for v in out[x]]
        elif sb and sb in out and x in out:
            by = {}
            for a, b in zip(out[sb], out[x]):
                by.setdefault(_jk(a), b)
            if len(set(map(_jk, by.values()))) < len(by):   # two sort values share a label: one label each
                fresh = key_values(col.get("type"), len(by), dates, lits.get((t, x), ()), (t, x) in digits)
                by = {a: fresh[i] for i, a in enumerate(by)}
            out[x] = [by[_jk(a)] for a in out[sb]]       # a label follows its sort key
    _fill_date_parts(c, t, cols, out)                   # v1.13.19: any table with a date column, as picked
    return out


def fits(v, typ):
    """v1.13.17: a plan value in the column's own type, or None when it doesn't fit (a word in a number column)."""
    if v is None or typ == "string":
        return None if v is None else str(v)
    if typ == "int64":
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return int(f) if f.is_integer() else None
    if typ in ("double", "decimal"):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    if typ == "boolean":
        return v if isinstance(v, bool) else None
    if typ == "dateTime":
        if isinstance(v, (dt.date, dt.datetime)):
            return v
        try:
            d = dt.date.fromisoformat(str(v)[:10])
        except ValueError:
            return None
        return dt.datetime(d.year, d.month, d.day)
    return v


def shaped_dates(g, t, x):
    """v1.13.17: the plan asks this table's dates to follow a trend, a season or month ends (generate.json hints)."""
    h = (g.get("hints") or {}).get(t) or {}
    me = h.get("monthEnd")
    return bool(h.get("trend") or h.get("seasonality") or me is True or
                (isinstance(me, list) and N.ci_in(x, me)))


def many_facts(c, kinds):
    """Query-loaded tables on the many side of a relationship and on no one side: the facts."""
    ones, many = one_sides(c), many_sides(c)
    return [t for t in c["tables"] if kinds.get(t) == QUERY and many.get(t) and not ones.get(t)]


def _fill_date_parts(c, t, cols, out):
    """The date table's columns the script ties to the date or the person picked (v1.13.18: column by column), from
    each row's date; then every label sorted by one of them follows it again (one sort value per label)."""
    from . import synthdates as SD
    filled = []
    for x, (part, d, fmt) in SD.fills(c, t).items():
        if x in out and d in out:
            typ = (cols.get(x) or {}).get("type")
            out[x] = [SD.value_of(v, part, typ, fmt) for v in out[d]]
            filled.append(x)
    for sb, (x, part, d, fmt) in SD.label_sorts(c, t).items():   # v1.13.20: a number column sorting a label made
        if sb in out and d in out and sb not in filled:          # from a date, left as is: one plain value per label
            keys = [SD.value_of(v, part, "string", fmt) for v in out[d]]
            distinct = list(dict.fromkeys(keys))
            order_ = list(range(1, len(distinct) + 1))
            random.Random(f"label sort|{t}|{sb}").shuffle(order_)
            styp = (cols.get(sb) or {}).get("type")
            by = {k: convert_key(order_[i], styp) for i, k in enumerate(distinct)}
            out[sb] = [by[k] for k in keys]
            if x in out and x not in filled:
                out[x] = keys
    for x, col in cols.items():
        sb = N.find(cols, col.get("sortBy") or "")
        if sb in filled and x in out and x not in filled:
            keys = sorted({_jk(v) for v in out[sb]})
            pool = list(dict.fromkeys(out[x]))
            if len(pool) < len(keys):
                pool += [f"Value {k}" for k in range(len(pool) + 1, len(keys) + 1)]
            label = {k: pool[i] for i, k in enumerate(keys)}
            out[x] = [label[_jk(v)] for v in out[sb]]


def cyclic(pool, n, r):
    """n draws from pool, every key at least n // len(pool) times (the floor), in a seeded order."""
    reps = (pool * (n // len(pool) + 1))[:n]
    r.shuffle(reps)
    return reps


# ---------------------------------------------------------------- engines
class LocalEngine:
    """The kit's own DAX evaluator (daxeval): builds a DAX table from the made-up rows so far."""
    name = "local evaluator"

    def build(self, c, g, vals, t):
        from . import daxeval as DE
        m = DE.Model(c, dict(g, slice=g["slice"]), {k: v for k, v in vals.items() if k != t})
        try:
            tab = m.tab(t)
        except DE.Unsupported as e:
            raise Stop("formula form not built", "a DAX table uses a form the engine here can't build yet",
                       t, {"tables": [{"kind": CALC, "form": str(e).split(" ")[0]}]}) from e
        except DE.DuplicateColumns as e:
            raise Stop("duplicate column names", "a DAX table's formula gives two columns the same name (Desktop "
                       "refuses it)", t, {"tables": [{"kind": CALC, "error": "duplicate column names"}]}) from e
        except DE.SourceMismatch as e:
            raise Stop("DAX table column source", "a DAX table column's written source name isn't the one Desktop "
                       "gives it (Table[Column] for a column taken as is, [Name] for one the formula makes)", t,
                       {"tables": [{"kind": CALC, "error": "source name"}]}) from e
        except DE.MissingColumn as e:
            raise Stop("DAX table columns", "a DAX table's formula doesn't give a column the script declares", t,
                       {"tables": [{"kind": CALC, "error": "declared column missing"}]}) from e
        except DE.DaxError as e:
            raise Stop("formula error", "a DAX table's formula didn't build", t,
                       {"tables": [{"kind": CALC, "error": "formula error"}]}) from e
        out = {}
        for x, col in c["tables"][t]["columns"].items():
            if col.get("expression"):
                continue
            k = DE.key(x)
            out[x] = tab.data.get(k, [])
        return out

    def columns(self, c, g, vals, t):
        """{calculated column: [values]} of a made table."""
        from . import daxeval as DE
        m = DE.Model(c, dict(g, slice=g["slice"]), vals)
        out = {}
        for x, col in c["tables"][t]["columns"].items():
            if col.get("expression"):
                try:
                    out[x] = m.col(t, x)
                except (DE.Unsupported, DE.DaxError):
                    out[x] = None
        return out


# ---------------------------------------------------------------- the build
def whole_slice(c):
    return {t: {"columns": list(e["columns"]), "measures": list(e["measures"])} for t, e in c["tables"].items()}


MAP_ROWS_PER_KEY = 2        # a map's rows per key of the lookup it joins (store to group)


def map_of(c, kinds, t, ones, many):
    """v1.13.17 (the v1.13.14 rule, in the one route): a query-loaded table only on the many side of joins, whose own
    columns (not join keys) are all text or true/false, with no date column, that no measure counts or sums: a map
    (store to group), not a fact. Decided by types and the formulas, never by a name. Returns the lookup its first
    join reaches, or None."""
    if kinds.get(t) != QUERY or not many.get(t) or ones.get(t):
        return None
    cols = c["tables"][t]["columns"]
    joined = set(many[t])
    if any(v.get("type") == "dateTime" for v in cols.values()):
        return None
    if any(v.get("type") not in ("string", "boolean") for x, v in cols.items() if x not in joined
           and not v.get("expression")):
        return None
    from . import tmdl
    q = t.replace("'", "''")
    pat = re.compile(r"(COUNTROWS|SUMX|AVERAGEX|COUNTX|MINX|MAXX|SUM|AVERAGE|COUNT|COUNTA|DISTINCTCOUNT|MIN|MAX)\s*"
                     r"\(\s*(?:'" + re.escape(q) + r"'|" + re.escape(t) + r")\b", re.I)
    for tb in c["tables"].values():
        for m in (tb.get("measures") or {}).values():
            if pat.search(tmdl.strip_dax(m.get("expression") or "")[0]):
                return None
    first = sorted(many[t])[0]
    return many[t][first][0][0]


def base_rows(c, kinds, t, ones, many):
    if kinds[t] != QUERY:
        return None
    if many.get(t) and t not in ones:
        if map_of(c, kinds, t, ones, many):
            return DIM_ROWS * MAP_ROWS_PER_KEY            # a map: sized from its lookup when it's made
        return FACT_ROWS                                  # a fact: only a many side
    return DIM_ROWS                                       # a dimension (also a snowflake one) or a standalone table


def build(c, source, layout=None, seed=1, date_range=None, engine=None, collect=None, today=None, override=None,
          extra=None, hints=None, rows_per_year=None, expect=None):
    """Run steps (a) to (e). Returns (vals, plan). `collect` (a list) turns stops into problems: each is recorded and
    its table is left empty (v1.13.21: never a placeholder row; plan.stand_ins names them), so later tables still
    build (collect-all, diagnostic only).
    `extra` (v1.13.17) {(table, column): [values]}: values the plan needs in the rows (the layout's filter values, a
    fix's values), added to the values the script's own formulas name. `hints` (v1.13.17) generate.json's settings
    per table, each for the table and column the plan names (never a name match): `rows` (that table's row count),
    `rowsPerYear`, `trend` and `seasonality` (more rows in later years, busier months), `monthEnd` (true, or the date
    columns that hold month ends); `rows_per_year` the plan's default. A row count stays within the ceiling."""
    t0 = time.time()
    plan = Plan()
    engine = engine or LocalEngine()
    plan.engine = engine.name
    kinds = classify(c, collect)
    plan.kinds = kinds

    def give_up(t, stop):                             # v1.13.21: collect-all: the problem listed, the table left empty
        collect.append(stop)
        plan.stand_ins[t] = c["tables"][t]["notMade"] = stop.kind
        return empty_table(c, t)
    for t, tb in c["tables"].items():                 # v1.13.19: collect-all, a source the kit can't make
        if tb.get("notMade"):
            plan.stand_ins[t] = tb["notMade"]
    g = {"slice": whole_slice(c), "seed": seed, "dateRange": date_range or default_range(c, today, layout),
         "plannedMeasures": {}, "hints": dict(hints or {})}
    g["expect"], expect_said = SF.expected(c, layout) if expect is None else expect
    extra = {**SF.needed(c, {}, layout), **(extra or {})} if layout else extra
    dates = date_list(g)
    lits = {}
    for k, vs in literal_domains(c).items():          # v1.13.17: only values that fit the column's type (a word a
        typ = ((c["tables"].get(k[0]) or {}).get("columns", {}).get(k[1]) or {}).get("type")   # measure compares
        ok = [y for y in (fits(v, typ) for v in vs) if y is not None]                         # a number with never
        if ok:                                                                                # goes in the rows)
            lits[k] = list(dict.fromkeys(ok))
    for k, vs in (extra or {}).items():               # v1.13.17: the plan's own values, by table and column
        if k[0] not in c["tables"] or k[1] not in c["tables"][k[0]]["columns"]:
            continue
        typ = c["tables"][k[0]]["columns"][k[1]].get("type")
        vs = [v for v in (fits(v, typ) for v in vs) if v is not None]   # never a word in a number column
        if not vs:
            continue
        fresh = k not in lits
        dom = lits.setdefault(k, [])
        dom += [v for v in vs if v not in dom]
        if fresh and typ == "int64" and not set(dom) <= {0, 1}:   # beside the column's usual values (v1.13.23: a
            dom += [i for i in range(1, VALUE_DOMAIN * 3 + 1) if i not in dom]   # text column gets one real word more)
    digits = number_texts(c)
    for k in digits & set(lits):                      # v1.13.21: a text code joined to a whole number: a word a formula
        lits[k] = [v for v in lits[k] if DIGITS.fullmatch(str(v))]   # compares it with can never match, so it stays out
        if not lits[k]:
            del lits[k]
    ones, many = one_sides(c), many_sides(c)
    g["yearColumns"] = year_columns(c, kinds, ones, many, {**literal_domains(c), **(extra or {})}, dates)
    typed = {}
    for t in c["tables"]:                            # typed-in rows first: a one side must hold every key they use
        if kinds[t] == TYPED:
            try:
                typed[t] = typed_rows(c, source, t)
            except Stop as s_:
                if collect is None:
                    raise
                typed[t] = give_up(t, s_)
    for ft, fc, tt, tc, r in relations(c):
        if ft in typed and kinds[tt] == QUERY and fc in typed[ft]:
            typ = c["tables"][tt]["columns"].get(tc, {}).get("type")
            need = [convert_key(v, typ) for v in typed[ft][fc] if v is not None]
            dom = lits.setdefault((tt, tc), [])
            dom += [v for v in dict.fromkeys(need) if v is not None and v not in dom]
    plan.order, deps = order(c, kinds)
    plan.digits, plan.drawn = digits, drawn_from(c, kinds)
    plan.typed = typed
    plan.timings["read and order"] = time.time() - t0
    for t in c["tables"]:
        plan.fixed[t] = fixed_by_script(c, kinds, t)
        if kinds[t] == CALC:
            c["tables"][t]["keepDax"] = True
    target = {t: base_rows(c, kinds, t, ones, many) for t in c["tables"]}
    years = max(1, len({d.year for d in dates}))
    for t, h in (hints or {}).items():                # v1.13.17: the plan's own row counts, for the tables it names
        if t in target and kinds.get(t) == QUERY and isinstance(h, dict):
            n = h.get("rows") or (h.get("rowsPerYear") and int(h["rowsPerYear"]) * years)
            if n:
                target[t] = max(1, min(CEILING, int(n)))
    if rows_per_year:
        for t in many_facts(c, kinds):
            if not (hints or {}).get(t, {}).get("rows"):
                target[t] = max(target[t] or 0, min(CEILING, int(rows_per_year) * years))
    target.update(override or {})
    for (t, x), dom in lits.items():                  # a one side holds at least every key its formulas or
        if kinds.get(t) == QUERY and x in ones.get(t, ()) and len(dom) > (target[t] or 0):   # typed-in rows use
            target[t] = len(dom)
    slicers = slicer_fields(c, layout)
    maps = {t: m for t in c["tables"] if (m := map_of(c, kinds, t, ones, many))}
    plan.maps = maps
    plan.said = expect_said + [f"{t}[{x}] holds the year of its row's date: the report or a formula picks years in it"
                               for t, xs in g["yearColumns"].items() for x in xs] + [f"{t}: a map (no numbers or dates of its own, no measure counts it): {MAP_ROWS_PER_KEY} made-up rows "
                 f"per {m} key, not a fact's rows" for t, m in maps.items()]
    for round_ in range(SHRINK_ROUNDS + 1):
        t1 = time.time()
        vals, over = {}, None
        for t in plan.order:
            lk = maps.get(t)
            if lk and lk in vals and not (hints or {}).get(t, {}).get("rows") and t not in (override or {}):
                target[t] = MAP_ROWS_PER_KEY * max((len(x) for x in vals[lk].values()), default=1)
            try:
                made = empty_table(c, t) if t in plan.stand_ins else \
                    _make_one(c, g, t, kinds, vals, target, lits, dates, seed, engine, plan, source)
            except Stop as s:
                if collect is None:
                    raise
                made = give_up(t, s)
            if made is not None:
                vals[t] = made
                plan.rows[t] = plan.skipped.pop(t, None) or max((len(v) for v in made.values()), default=0)
            if kinds[t] == CALC and t in plan.rows and t not in plan.stand_ins and \
                    plan.rows[t] > CEILING and not plan.fixed[t]:
                over = t
                break
        plan.timings[f"make (round {round_ + 1})"] = time.time() - t1
        s = None
        if over and round_ == SHRINK_ROUNDS:
            s = Stop("over the ceiling", f"a DAX table built from made-up tables has more than {CEILING:,} rows even "
                     f"after {SHRINK_ROUNDS} rounds of shrinking the tables it reads", over,
                     {"tables": [{"kind": CALC, "form": form_of(c["tables"][over].get("expression"))}]},
                     {"rows built": plan.rows[over], "ceiling": CEILING})
        elif over:
            try:
                shrink(c, kinds, over, plan.rows[over], deps, target, plan)
                continue
            except Stop as e:                         # nothing to shrink
                s = e
        if s is not None:
            if collect is None:
                raise s
            vals[over] = give_up(over, s)
            plan.rows[over] = 0
            for t in plan.order[plan.order.index(over) + 1:]:   # the rest are still made (v1.13.21)
                try:
                    made = empty_table(c, t) if t in plan.stand_ins else \
                        _make_one(c, g, t, kinds, vals, target, lits, dates, seed, engine, plan, source)
                except Stop as s2:
                    made = give_up(t, s2)
                if made is not None:
                    vals[t] = made
                    plan.rows[t] = max((len(v) for v in made.values()), default=0)
        if slicers is None:
            slicers = auto_slicers(c, vals, ones)
        short = floor_check(c, vals, slicers, kinds, plan)
        grow = {ft for ft, *_ in short if target[ft] < CEILING}
        if not short or not grow or round_ == SHRINK_ROUNDS:
            break
        for ft in grow:                               # rule 1: raise the fact (never above the ceiling) and retry
            need = max((FLOOR_REPEATS * max((len(x) for x in vals[tt].values()), default=0)
                        for f_, tt, *_ in short if f_ == ft and tt in vals), default=0)
            target[ft] = min(CEILING, max(target[ft] * 2, need))   # v1.13.17: keys are drawn evenly, so 3 x the
                                                                    # one side's rows always meets the floor
    if plan.floor:
        s_ = Stop("floor not met", f"a made-up fact can't hold every slicer value {FLOOR_REPEATS} times within "
                  f"{CEILING:,} rows", "; ".join(f"{a} -> {b}[{x}]" for a, b, x, _ in plan.floor[:3]),
                  {"tables": [{"kind": QUERY, "slicer values short": k} for *_, k in plan.floor]},
                  {"facts short": len({a for a, *_ in plan.floor})})
        if collect is None:
            raise s_
        collect.append(s_)
    plan.timings["total"] = time.time() - t0
    plan.target = target
    plan.slicers = slicers
    g["slice"] = whole_slice(c)
    plan.g = g
    return vals, plan


def _make_one(c, g, t, kinds, vals, target, lits, dates, seed, engine, plan, source):
    k = kinds[t]
    plan_typed = getattr(plan, "typed", {})
    if k == MEASURES:
        return None
    if k == GROUP:
        items = sorted(c["tables"][t]["calculationGroup"].get("items", []), key=lambda i: i.get("ordinal", 0))
        out = {}
        for x, col in c["tables"][t]["columns"].items():
            src = (col.get("sourceColumn") or "").strip("[]").lower()
            out[x] = [i.get("ordinal", n) for n, i in enumerate(items)] if col.get("type") == "int64" and \
                src != "name" else [i["name"] for i in items]
        return out
    if k == TYPED:
        return plan_typed.get(t) if plan_typed.get(t) is not None else typed_rows(c, source, t)
    if k == QUERY:
        return make_table(c, g, t, kinds, vals, target[t], lits, dates, seed, getattr(plan, "digits", ()),
                          getattr(plan, "drawn", None), not_made(c, plan))
    from . import synthload as SL                    # CALC: estimate first (a safety check), then the engine
    est = SL.estimate(c, g, t, vals)
    plan.estimates[t] = est
    if est is not None and est > LOCAL_BUILD_LIMIT and not plan.fixed[t]:
        plan.skipped[t] = est                        # far over: shrink before building anything (the estimate is
        return {x: [] for x in c["tables"][t]["columns"]          # an upper bound, so this never skips a fit)
                if not c["tables"][t]["columns"][x].get("expression")}
    built = engine.build(c, g, vals, t)
    n = max((len(v) for v in built.values()), default=0)
    plan.engine_rows[t] = n
    if est is not None and est < n:                  # Phase 3: an estimate under the engine's size is a bug
        plan.estimate_bugs.append({"form": form_of(c["tables"][t].get("expression")), "estimate": est, "built": n})
    return built


def empty_table(c, t):
    """A table that couldn't be made (collect-all only): its columns and no rows, never a placeholder row, so nothing
    in the copy looks made when it isn't (v1.13.21)."""
    return {x: [] for x, col in c["tables"][t]["columns"].items() if not col.get("expression")}


def shrink(c, kinds, t, rows, deps, target, plan):
    """Rule (e): shrink the made-up tables a DAX table's formula reads (directly or through other DAX tables; never
    the tables they only join to)."""
    deps = formula_deps(c, kinds)
    reads, todo = set(), [t]
    while todo:
        x = todo.pop()
        for y in deps.get(x, ()):
            if y not in reads:
                reads.add(y)
                todo.append(y)
    made = [x for x in reads if kinds[x] == QUERY]
    if not made:
        raise Stop("over the ceiling", "a DAX table is over the ceiling and reads no made-up table to shrink", t,
                   counts={"rows built": rows, "ceiling": CEILING})
    factor = max(0.05, min(0.8, (CEILING * 0.8 / max(rows, 1)) ** (1 / max(1, len(made)))))
    for x in made:
        new = max(2, int(target[x] * factor))
        plan.shrunk[x] = (target[x], new)
        target[x] = new


def auto_slicers(c, vals, ones):
    """Without a layout: every non-key column of a one side with few values (measured, not by name)."""
    out = []
    for t, keys in ones.items():
        for x in (vals.get(t) or {}):
            if x in keys:
                continue
            v = vals[t][x]
            if 1 < len(set(map(_jk, v))) <= SLICER_MAX_VALUES:
                out.append((t, x))
    return out


def floor_check(c, vals, slicers, kinds, plan):
    """Rule 1 floor: in each made-up fact, every value of every slicer field it reaches appears FLOOR_REPEATS times.
    Returns [(fact, one side, slicer column, values short)] (measured; build() raises the fact's rows and retries)."""
    problems, maps, gone = [], {}, not_made(c, plan)
    for ft, fc, tt, tc, r in relations(c):
        if r.get("active") is False or ft not in vals or tt not in vals or kinds.get(ft) != QUERY or \
                ft in (getattr(plan, "maps", None) or {}):        # a map isn't a fact: the floor is for facts
            continue
        if ft in gone or tt in gone:                      # v1.13.18: a table that wasn't made says nothing about the
            continue                                      # floor (its own stop is listed)
        fk = vals[ft].get(fc)
        if fk is None:
            continue
        for (st, sx) in slicers or []:
            if st != tt or sx not in vals[tt] or tc not in vals[tt]:
                continue
            if (tt, tc, sx) not in maps:
                maps[(tt, tc, sx)] = {_jk(k): _jk(v) for k, v in zip(vals[tt][tc], vals[tt][sx])}
            key_to_val = maps[(tt, tc, sx)]
            counts = {}
            for k in fk:
                v = key_to_val.get(_jk(k))
                counts[v] = counts.get(v, 0) + 1
            short = [v for v in set(key_to_val.values()) if counts.get(v, 0) < FLOOR_REPEATS]
            if short:
                problems.append((ft, tt, sx, len(short)))
    plan.floor = problems
    return problems


def form_of(expr):
    """The outermost DAX functions of a formula, as its shape (no names): e.g. GENERATE(SUMMARIZE, SELECTCOLUMNS)."""
    from . import daxeval as DE
    try:
        node = DE.parse(expr or "")
    except Exception:                                    # noqa: BLE001  unparsed: said as such
        return "unparsed"
    return _form(node, 2)


def _form(node, depth):
    kind = node[0]
    if kind == "call":
        inner = [_form(a, depth - 1) for a in node[2] if a[0] in ("call", "var")] if depth > 0 else []
        return node[1] + (f"({', '.join(inner)})" if inner else "")
    if kind == "var":
        return "VAR..RETURN " + _form(node[2], depth)
    if kind == "ctor":
        return "{table constructor}"
    return kind


def summary(plan):
    """Counts only (no names): tables by kind, fixed by the script, rows, shrinks, estimate bugs."""
    by_kind = {}
    for t, k in plan.kinds.items():
        by_kind[k] = by_kind.get(k, 0) + 1
    over = [t for t, n in plan.rows.items() if n > CEILING]
    return {"tables": len(plan.kinds), "byKind": by_kind, "fixedByScript": sum(1 for t in plan.fixed if plan.fixed[t]
                                                                                 and plan.kinds[t] != MEASURES),
            "rows": sum(plan.rows.values()), "largest": max(plan.rows.values(), default=0),
            "overCeiling": len(over), "shrunk": len(plan.shrunk), "estimateBugs": len(plan.estimate_bugs),
            "standIns": len(plan.stand_ins), "engine": plan.engine}
