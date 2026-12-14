"""v1.13.9: the load check, the size cap and the open-size estimate for the made-up model.

A made-up model that passed the local measure check could still be refused by Desktop: month names in a whole-number
column, a lookup key repeated, keys of two types that never match, a DAX table of 45 million rows. Before anything is
written (and before the approval window opens) the made-up rows are checked the way Desktop loads them:

- every value against its column's type (a whole-number column holds whole numbers, a date column dates, ...);
- every relationship: the one side's keys unique and not blank, every key of the many side found on the one side,
  both sides of one type;
- every sort-by column (sort_problems, v1.13.21): it is there, isn't the column itself, and the two don't sort or
  make each other (a label repeated with different sort values is fine: Desktop accepts it);
- every table, the DAX-built ones estimated from their DAX without building them, under the row cap (default
  500,000 rows, generate.json `maxTableRows`), the table named when one isn't.

Then the expected open size: the rows Desktop builds when it opens the model, and a warning when that is likely slow.
Nothing here ever queries Desktop (it may still be opening the model) and nothing traces queries.
"""
import datetime as dt, math

from . import names as N

MAX_TABLE_ROWS = 500_000          # a made-up table (or a DAX table built from them) above this is refused, by name
SLOW_TOTAL_ROWS = 1_000_000       # the whole model above this: "may open slowly"
SLOW_DAX_ROWS = 200_000           # a DAX table Desktop computes at open above this: "may open slowly"
KEYS_ACROSS = {"int64", "string"}  # v1.13.11: Desktop joins a whole number and its text (test, 2026-12-07)
# v1.13.13: a whole number and a decimal number join by value (Desktop 2.160 test, 2026-12-08: 3 matches 3.0). A fixed
# decimal matches only a fixed decimal: joined to a whole or a decimal number, no key was found (same test).
NUMBER_TYPES = {"int64", "double"}
TYPE_WORDS = {"int64": "whole-number", "double": "decimal-number", "decimal": "fixed-decimal", "string": "text",
              "dateTime": "date", "boolean": "true/false"}



def cross_type(c, r):
    """v1.13.11: the error line for a relationship whose two columns have types made-up keys can't match on (a text
    date key under a date column), or None. A whole number and its text match by value, as in Desktop; so do a whole
    number and a decimal number (v1.13.13, whole numbers in both). A fixed decimal matches only a fixed decimal."""
    (ft, fc), (tt, tc) = _side(c, r["from"]), _side(c, r["to"])
    ftyp = ((c["tables"].get(ft) or {}).get("columns", {}).get(fc) or {}).get("type")
    ttyp = ((c["tables"].get(tt) or {}).get("columns", {}).get(tc) or {}).get("type")
    if ftyp and ttyp and ftyp != ttyp and not ({ftyp, ttyp} <= KEYS_ACROSS) and not ({ftyp, ttyp} <= NUMBER_TYPES):
        why = (": Desktop finds no key across a fixed decimal and another number type (each row would match nothing)"
               if "decimal" in (ftyp, ttyp) and {ftyp, ttyp} <= {"int64", "double", "decimal"} else "")
        return (f"{ft}[{fc}] ({TYPE_WORDS.get(ftyp, ftyp)}) and {tt}[{tc}] ({TYPE_WORDS.get(ttyp, ttyp)}) "
                "are joined across types the kit can't match made-up keys for" + why)
    return None

def cap(g):
    try:
        return max(1, int((g or {}).get("maxTableRows") or MAX_TABLE_ROWS))
    except (TypeError, ValueError):
        return MAX_TABLE_ROWS


def fits(v, typ):
    """True when v loads into a column of type typ (None is a blank and always loads)."""
    if v is None:
        return True
    if typ == "int64":
        return isinstance(v, int) and not isinstance(v, bool)
    if typ in ("double", "decimal"):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v))
    if typ == "dateTime":
        return isinstance(v, (dt.date, dt.datetime))
    if typ == "boolean":
        return isinstance(v, bool)
    if typ == "string":
        return isinstance(v, str)
    return True


def _show(v):
    s = v.isoformat() if hasattr(v, "isoformat") else str(v)
    return s if len(s) <= 20 else s[:17] + "..."


def _side(c, field):
    from .synth import split_field
    return split_field(field)


def _col_values(vals, t, col):
    tv = vals.get(t) or {}
    hit = N.find(tv, col)
    return tv.get(hit) if hit else None


# ---------------------------------------------------------------- estimates of DAX tables
def estimate(c, g, t, vals):
    """Rows a DAX table would have, worked out from its DAX without building it (an upper bound for CROSSJOIN and
    GENERATE), or None when it can't be told."""
    from . import daxeval as DE
    expr = (c["tables"].get(t) or {}).get("expression")
    if not expr:
        return None
    try:
        node = DE.parse(expr)
    except Exception:                                  # noqa: BLE001  not parsed: not estimated, never guessed
        return None
    return _est(c, g, node, vals, {}, t)


def _rows_of(c, g, name, vals, home):
    t = N.find(c["tables"], name) or N.find(vals, name)
    if not t:
        return None
    tv = vals.get(t) or {}
    if tv:
        return max((len(v) for v in tv.values()), default=0)
    if t != home and (c["tables"].get(t) or {}).get("source") == "calculated":
        return estimate(c, g, t, vals)
    return None


def _distinct(vals, table, col):
    v = _col_values(vals, N.find(vals, table or "") or table, col) if table else None
    return len(set(v)) if v is not None else None


def _num(node):
    if node[0] == "num":
        return node[1]
    if node[0] == "neg" and node[1][0] == "num":
        return -node[1][1]
    return None


def _date_lit(node):
    if node[0] == "call" and node[1] == "DATE" and len(node[2]) == 3 and all(_num(a) is not None for a in node[2]):
        try:
            return dt.date(*(int(_num(a)) for a in node[2]))
        except ValueError:
            return None
    return None


def _est(c, g, node, vals, env, home):
    kind = node[0]
    if kind == "table" or (kind == "name" and node[1] not in env):
        return _rows_of(c, g, node[1], vals, home)
    if kind == "name":
        return env[node[1]]
    if kind == "ctor":
        return len(node[1])
    if kind == "row":
        return 1
    if kind == "col":
        return _distinct(vals, node[1], node[2])
    if kind == "var":
        env2 = dict(env)
        for name, e in node[1]:
            env2[name] = _est(c, g, e, vals, env2, home)
        return _est(c, g, node[2], vals, env2, home)
    if kind != "call":
        return None
    fn, args = node[1], node[2]
    sub = lambda a: _est(c, g, a, vals, env, home)          # noqa: E731
    if fn in ("FILTER", "CALCULATETABLE", "KEEPFILTERS", "RELATEDTABLE", "ADDCOLUMNS", "SELECTCOLUMNS",
              "INTERSECT", "EXCEPT", "TREATAS", "ALLNOBLANKROW", "DISTINCT", "VALUES", "ALL", "REMOVEFILTERS",
              "ALLSELECTED", "ADDMISSINGITEMS", "SUBSTITUTEWITHINDEX"):
        return sub(args[0]) if args else None
    if fn in ("NATURALINNERJOIN", "NATURALLEFTOUTERJOIN") and len(args) == 2:
        return _natural(c, g, fn, args, vals, sub)
    if fn == "TOPN":
        n, rest = _num(args[0]) if args else None, sub(args[1]) if len(args) > 1 else None
        return min(int(n), rest) if n is not None and rest is not None else (int(n) if n is not None else rest)
    if fn in ("GENERATE", "GENERATEALL") and len(args) >= 2:
        outer = sub(args[0])
        per = _per_key(c, g, args[1], vals, env, home)   # v1.13.14: a per-row filtered join: the matches per key
        inner = per if per is not None else sub(args[1])
        if outer is None or inner is None:
            return None
        return math.ceil(outer * (max(1, inner) if fn == "GENERATEALL" else inner))
    if fn == "CROSSJOIN":                                # a real cross join: every row times every row
        parts = [sub(a) for a in args]
        return math.prod(parts) if parts and all(p is not None for p in parts) else None
    if fn == "UNION":
        parts = [sub(a) for a in args]
        return sum(parts) if all(p is not None for p in parts) else None
    if fn in ("SUMMARIZE", "GROUPBY", "SUMMARIZECOLUMNS"):
        base = (sub(args[0]) if args else None) if fn != "SUMMARIZECOLUMNS" else None
        cols = [a for a in (args[1:] if fn != "SUMMARIZECOLUMNS" else args) if a[0] == "col"]
        groups = [_distinct(vals, a[1], a[2]) for a in cols]
        bound = math.prod(groups) if groups and all(x is not None for x in groups) else None
        homes = {N.find(c["tables"], a[1]) or a[1] for a in cols}
        # v1.13.14: grouping by one table's columns gives at most that table's rows (each row is one combination)
        own = _rows_of(c, g, next(iter(homes)), vals, home) if len(homes) == 1 else None
        known = [x for x in (base, bound, own) if x is not None]
        return min(known) if known else None
    if fn == "GENERATESERIES":
        a, b = (_num(args[0]), _num(args[1])) if len(args) > 1 else (None, None)
        step = _num(args[2]) if len(args) > 2 else 1
        if a is None or b is None or not step:
            return None
        return max(0, int(math.floor((b - a) / step + 1e-9)) + 1)
    if fn == "CALENDAR":
        a, b = (_date_lit(args[0]), _date_lit(args[1])) if len(args) > 1 else (None, None)
        if a and b:
            return max(0, (b - a).days + 1)
        rng = (g or {}).get("dateRange")
        if rng:
            a, b = (dt.date.fromisoformat(x) for x in rng)
            return (dt.date(b.year, 12, 31) - dt.date(a.year, 1, 1)).days + 1
        return None
    if fn == "CALENDARAUTO":
        rng = (g or {}).get("dateRange")
        if rng:
            a, b = (dt.date.fromisoformat(x) for x in rng)
            return (dt.date(b.year, 12, 31) - dt.date(a.year, 1, 1)).days + 1
        return None
    if fn == "DATATABLE":
        body = args[-1] if args else None
        return len(body[1]) if body and body[0] == "ctor" else None
    if fn == "ROW":
        return 1
    return None


def _natural(c, g, fn, args, vals, sub):
    """v1.13.14: a natural join of two tables by their shared columns: at most the other table's rows when the shared
    columns are unique in one table (for a left join, in the right one), else at most the product. None when either
    side isn't a table whose made-up columns are known."""
    a, b = sub(args[0]), sub(args[1])
    if a is None or b is None:
        return None
    names = []
    for node in args:
        t = (N.find(vals, node[1]) if node[0] in ("table", "name") else None)
        names.append(t)
    if not all(names):
        return a * b
    va, vb = vals[names[0]], vals[names[1]]
    shared = [(x, N.find(vb, x)) for x in va if N.find(vb, x)]
    if not shared:
        return a * b
    uniq = lambda tv, cols: len(set(zip(*(tv[x] for x in cols)))) == len(next(iter(tv.values()), []))  # noqa: E731
    left_unique = uniq(va, [x for x, _ in shared])
    right_unique = uniq(vb, [y for _, y in shared])
    if fn == "NATURALINNERJOIN":
        return b if left_unique else a if right_unique else a * b
    return a if right_unique else a + b if left_unique else a * b


def _per_key(c, g, node, vals, env, home):
    """v1.13.14: the rows a per-row filtered join gives for one outer row: FILTER ( T, T[k] = <the outer row's key> )
    (or CALCULATETABLE with that filter) matches the average rows per key of T[k], rows(T) / distinct(T[k]), never the
    whole of T. None when the filter isn't an equality on one of T's columns against another table's column. A
    SELECTCOLUMNS, ADDCOLUMNS or DISTINCT around it keeps (at most) its rows."""
    while node[0] == "call" and node[1] in ("SELECTCOLUMNS", "ADDCOLUMNS", "DISTINCT", "KEEPFILTERS") and node[2]:
        node = node[2][0]
    if node[0] != "call" or node[1] not in ("FILTER", "CALCULATETABLE") or len(node[2]) < 2:
        return None
    tnode = node[2][0]
    if tnode[0] not in ("table", "name") or tnode[1] in env:
        return None
    t = N.find(c["tables"], tnode[1]) or N.find(vals, tnode[1])
    if not t:
        return None
    conds = []
    for cond in node[2][1:]:
        conds += _and_parts(cond)
    best = None
    for cond in conds:
        if cond[0] != "bin" or cond[1] not in ("=", "=="):
            continue
        for mine, other in ((cond[2], cond[3]), (cond[3], cond[2])):
            if other[0] == "call" and other[1] == "EARLIER" and other[2]:
                other = other[2][0]
            if mine[0] == "col" and N.same(mine[1] or "", t) and other[0] == "col" and other[1]                     and not N.same(other[1], t):
                keys = _col_values(vals, t, mine[2])
                if keys:
                    per = len(keys) / max(1, len(set(keys)))
                    best = per if best is None else min(best, per)
    return best


def _and_parts(cond):
    if cond[0] == "bin" and cond[1] == "&&":
        return _and_parts(cond[2]) + _and_parts(cond[3])
    if cond[0] == "call" and cond[1] == "AND" and len(cond[2]) == 2:
        return _and_parts(cond[2][0]) + _and_parts(cond[2][1])
    return [cond]


# ---------------------------------------------------------------- sort-by columns
def sort_problems(c, tables=None):
    """v1.13.21: [{"kind", "where", "why"}] for the sort-by columns that can't work, from the script alone. Desktop
    tests of 2026-12-14 (2.160.1233.0, made-up tables): a label repeated with different sort values opens and
    refreshes, so the rows are never a reason to refuse. Desktop refuses (kind "sort") a sort column that isn't
    there, a column sorted by itself and columns that sort each other. It opens a model whose sort column is worked out
    from the label it sorts, but the table never fills (kind "sort-loop")."""
    from . import tmdl
    out = []
    for t in (c["tables"] if tables is None else tables):
        tb = c["tables"].get(t) or {}
        cols = tb.get("columns") or {}
        sorts, reads = {}, {}
        for x, col in cols.items():
            if col.get("sortBy"):
                sb = N.find(cols, col["sortBy"])
                if not sb:
                    out.append({"kind": "sort", "where": f"{t}[{x}]",
                                "why": f"it is sorted by {col['sortBy']}, a column the table doesn't have"})
                else:
                    sorts[x] = sb
            if col.get("expression"):
                reads[x] = set()
                for rt, rx in tmdl.references(col["expression"])[0]:
                    hit = N.find(cols, rx) if not rt or N.same(rt, t) else None
                    if hit and hit != x:
                        reads[x].add(hit)
        rings = set()
        for x, sb in sorts.items():
            if sb == x:
                out.append({"kind": "sort", "where": f"{t}[{x}]", "why": "it is sorted by itself"})
                continue
            ring, y = [x], sb                            # columns that sort each other, all the way round
            while y in sorts and y not in ring:
                ring.append(y)
                y = sorts[y]
            if y == x:
                if frozenset(ring) not in rings:
                    rings.add(frozenset(ring))
                    out.append({"kind": "sort", "where": f"{t}[{x}]",
                                "why": "it and the column it is sorted by sort each other, in a circle"})
                continue
            seen, todo = set(), [sb]                     # the sort column's own formula, as far as it goes
            while todo:
                y = todo.pop()
                if y not in seen:
                    seen.add(y)
                    todo += list(reads.get(y, ()))
            if x in seen:
                out.append({"kind": "sort-loop", "where": f"{t}[{x}]",
                            "why": f"its sort column {sb} is worked out from {x} itself, so Desktop can never work "
                                   "the table out: it opens, but the table never fills (make the sort column from "
                                   "something else)"})
    return out


# ---------------------------------------------------------------- the load check
def check(c, g, vals, oversize=None):
    """{"errors": [plain lines], "notes": [plain lines], "rows": {table: rows}, "estimated": {table: rows or None}}
    for the made-up rows `vals` ({table: {column: [values]}}) of slice g["slice"], the way Desktop loads them.
    `oversize`: {table: estimated rows} of DAX tables left unbuilt because they are over the cap."""
    from .synth import split_field
    sl = g.get("slice") or {}
    limit = cap(g)
    errors, notes, rows, est = [], [], {}, {}
    kinds = {}

    def err(kind, text):                                 # v1.13.14: every hard error, with its kind for the counts
        if text not in errors:
            errors.append(text)
            kinds[kind] = kinds.get(kind, 0) + 1
    for t in sl:
        tb = c["tables"].get(t) or {}
        tv = vals.get(t) or {}
        if tb.get("calculationGroup"):
            continue
        if tb.get("keepDax"):                            # Desktop builds it from its DAX when the model opens
            n = (oversize or {}).get(t)
            if n is None:
                n = estimate(c, g, t, vals)
            if n is None and tv:
                n = max((len(v) for v in tv.values()), default=0)
            est[t] = n
            if n is None:
                notes.append(f"{t}: its size couldn't be worked out from its DAX (not checked against the cap)")
            elif n > limit:
                err("size", f"{t} would have about {n:,} rows, over the cap of {limit:,}: its DAX multiplies "
                              f"tables (make the tables it reads smaller, or raise maxTableRows on purpose)")
            continue
        lens = {len(v) for v in tv.values()}
        n = max(lens, default=0)
        rows[t] = n
        if len(lens) > 1:
            err("rows", f"{t}: its columns have different row counts ({', '.join(map(str, sorted(lens)))})")
        if n > limit:
            err("size", f"{t} has {n:,} rows, over the cap of {limit:,}")
        for x, v in tv.items():
            col = (tb.get("columns") or {}).get(x) or {}
            if col.get("expression"):
                continue
            typ = col.get("type") or "string"
            bad = next((y for y in v if not fits(y, typ)), "__none__")
            if bad != "__none__":
                err("type", f"{t}[{x}] is a {TYPE_WORDS.get(typ, typ)} column but would hold {_show(bad)!r} "
                              f"({_kind(bad)}): Desktop refuses that value")
    for p in sort_problems(c, sl):                       # v1.13.21: what Desktop refuses, and no more
        err(p["kind"], p["where"] + ": " + p["why"])
    for r in c.get("relationships") or []:
        (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
        if ft not in sl or tt not in sl:
            continue
        across = cross_type(c, r)
        if across:
            err("across", across)
            continue
        many_many = r.get("toCardinality") == "many"
        a, b = _col_values(vals, ft, fc), _col_values(vals, tt, tc)
        if b is None:
            if (c["tables"].get(tt) or {}).get("keepDax"):
                notes.append(f"{tt}[{tc}]: built from its DAX when the model opens; its keys couldn't be checked here")
            continue
        from .daxeval import jk                  # v1.13.11: keys compared as Desktop joins them (2 and "2")
        a = [jk(x) for x in a] if a is not None else None
        b = [jk(x) for x in b]
        if not many_many:
            dup = _first_dup(b)
            if dup is not None:
                err("repeated", f"{tt}[{tc}] is the one side of a relationship but {_show(dup)!r} appears more than "
                              f"once: Desktop refuses a lookup table with repeated keys")
            if any(x is None for x in b):
                err("blank", f"{tt}[{tc}] is the one side of a relationship but has a blank key")
        if a is not None:
            have = set(b)
            miss = [x for x in a if x is not None and x not in have]
            if miss:
                err("missing", f"{len(miss):,} of {len(a):,} keys in {ft}[{fc}] aren't in {tt}[{tc}] "
                              f"(e.g. {_show(miss[0])!r}): those rows would match nothing")
    return {"errors": errors, "kinds": kinds, "notes": list(dict.fromkeys(notes)), "rows": rows, "estimated": est}


KIND_WORDS = {"across": ("join across types", "joins across types"), "size": ("table over the size cap",
              "tables over the size cap"), "type": ("value of the wrong type", "values of the wrong type"),
              "sort": ("sort column Desktop refuses", "sort columns Desktop refuses"),
              "sort-loop": ("sort column made from its label", "sort columns made from their labels"),
              "repeated": ("repeated lookup key", "repeated lookup keys"), "blank": ("blank lookup key",
              "blank lookup keys"), "missing": ("key not found", "keys not found"),
              "rows": ("table with uneven columns", "tables with uneven columns"),
              "notype": ("column with no type", "columns with no type")}


def counts_line(errors, kinds=None):
    """v1.13.14: "3 problems (1 join across types, 1 table over the size cap, 1 value of the wrong type)"."""
    n = len(errors)
    parts = [f"{k} {KIND_WORDS.get(w, (w, w))[k != 1]}" for w, k in (kinds or {}).items()]
    return f"{n} problem{'s' if n != 1 else ''}" + (f" ({', '.join(parts)})" if parts else "")


def _kind(v):
    if isinstance(v, bool):
        return "true/false"
    if isinstance(v, int):
        return "a whole number"
    if isinstance(v, float):
        return "a decimal number"
    if isinstance(v, (dt.date, dt.datetime)):
        return "a date"
    if isinstance(v, str):
        return "text"
    return type(v).__name__


def _first_dup(xs):
    seen = set()
    for x in xs:
        if x in seen:
            return x
        seen.add(x)
    return None


# ---------------------------------------------------------------- the open size
def open_size(res):
    """(plain line, slow?) from a check result: the rows Desktop builds when it opens the made-up model."""
    rows = dict(res.get("rows") or {})
    known = {t: n for t, n in (res.get("estimated") or {}).items() if n is not None}
    unknown = [t for t, n in (res.get("estimated") or {}).items() if n is None]
    total = sum(rows.values()) + sum(known.values())
    big = max(list(rows.items()) + list(known.items()), key=lambda x: x[1], default=(None, 0))
    slow_dax = [t for t, n in known.items() if n > SLOW_DAX_ROWS]
    slow = total > SLOW_TOTAL_ROWS or bool(slow_dax)
    line = (f"Expected open size: about {total:,} rows in {len(rows) + len(known)} table(s)"
            + (f" (largest: {big[0]}, {big[1]:,} rows)" if big[0] else "")
            + (f"; {len(unknown)} DAX table(s) not estimated ({', '.join(unknown[:3])})" if unknown else ""))
    if slow:
        line += (". It may open slowly (a minute or more)" + (f": Desktop builds {', '.join(slow_dax)} from DAX when "
                                                               "it opens" if slow_dax else "")
                 + ". Let it finish; don't run checks against Desktop while it opens.")
    else:
        line += ": it should open in seconds."
    return line, slow
