"""v1.13.5: a small local DAX evaluator, to check the made-up model before anyone is asked to approve it.

It runs a model's measures on the made-up rows (in Python, nothing leaves the machine and no Desktop is needed) and
says which return a value, which are blank and which fail. It covers the DAX that report measures mostly use:
aggregations and iterators, CALCULATE with column, table and time-intelligence filters (relationships both ways,
USERELATIONSHIP, ALL / REMOVEFILTERS / KEEPFILTERS), RELATED, VAR / RETURN, logic, text and date functions, and the
DAX tables a model builds (GENERATESERIES, CALENDAR, DATATABLE, table constructors, SELECTCOLUMNS, ADDCOLUMNS,
SUMMARIZE, SUMMARIZECOLUMNS (v1.13.9), DISTINCT / VALUES). A measure using anything else is "not checked here", never guessed.

It is a check, not Power BI: it reads every measure at the grand total (and, when that is blank by design, with one
value picked on the column a measure selects on), and it treats ALLSELECTED as ALL.
"""
import datetime as dt, math, re, time

from . import tmdl


class Unsupported(Exception):
    """A DAX function or form this evaluator doesn't cover."""


class DaxError(Exception):
    """The DAX fails (a missing column, a wrong argument): the real model would show an error too."""


class DuplicateColumns(DaxError):
    """v1.13.15: a DAX table formula gives two columns the same name (Desktop refuses it, refusal R-01)."""


class SourceMismatch(DaxError):
    """v1.13.15: a DAX table column's written source name isn't the one Desktop gives it (refusal R-09): a column
    the formula takes as is from a table is Table[Column], one it makes by name is [Name] (case ignored)."""


def source_names(model, tv):
    """The source name Desktop gives each column of a DAX table's result: Table[Column] for a column taken as is
    (its lineage; the table name unquoted), [Name] for a column the formula makes (v1.13.11 and v1.13.15 Desktop
    rounds: [Member] and 'Fact Table'[Member] were both refused for a column taken from Fact Table)."""
    out = []
    for t_, c_ in tv.cols:
        if t_:
            tab = model.tables.get(t_)
            out.append(f"{tab.name if tab else t_}[{(tab.names.get(c_, c_) if tab else c_)}]")
        else:
            out.append(f"[{c_}]")
    return out


class MissingColumn(DaxError):
    """v1.13.15: a DAX table doesn't give a column the script declares for it (refusal R-08)."""


# ---------------------------------------------------------------- tokens and parsing
TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|--[^\n]*|/\*.*?\*/)
  | (?P<str>"(?:[^"]|"")*")
  | (?P<num>\d+\.\d*|\.\d+|\d+)
  | (?P<qref>'(?:[^']|'')+'\s*\[[^\]]+\])
  | (?P<qtab>'(?:[^']|'')+')
  | (?P<iref>[A-Za-z_][\w.]*\s*\[[^\]]+\])
  | (?P<bref>\[[^\]]+\])
  | (?P<id>[A-Za-z_][\w.]*)
  | (?P<op>&&|\|\||<=|>=|<>|==|[-+*/^&=<>(){},])
""", re.S | re.X)


def tokens(text):
    out, k = [], 0
    while k < len(text):
        m = TOKEN.match(text, k)
        if not m:
            raise DaxError(f"can't read the DAX near {text[k:k + 20]!r}")
        k = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        out.append((kind, m.group(kind)))
    return out + [("end", "")]


def _ref(text):
    m = re.fullmatch(r"\s*('(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[([^\]]+)\]\s*", text)
    return (tmdl.unquote(m.group(1)) if m.group(1) else None), m.group(2)


class Parser:
    BIN = {"||": 1, "&&": 2, "=": 4, "==": 4, "<>": 4, "<": 4, ">": 4, "<=": 4, ">=": 4, "IN": 4, "&": 5,
           "+": 6, "-": 6, "*": 7, "/": 7, "^": 9}

    def __init__(self, text):
        self.t, self.k = tokens(text), 0

    def peek(self, n=0):
        return self.t[self.k + n]

    def take(self, value=None):
        tok = self.t[self.k]
        if value is not None and tok[1].upper() != value:
            raise DaxError(f"expected {value!r} in the DAX, found {tok[1]!r}")
        self.k += 1
        return tok

    def parse(self):
        node = self.expr(0)
        if self.peek()[0] != "end":
            raise DaxError(f"unexpected {self.peek()[1]!r} in the DAX")
        return node

    def expr(self, prec):
        left = self.unary()
        while True:
            kind, val = self.peek()
            op = val.upper() if kind in ("op", "id") else None
            if op == "NOT" and self.peek(1)[1].upper() == "IN":
                if self.BIN["IN"] <= prec:
                    break
                self.take()
                self.take()
                left = ("not", ("in", left, self.unary()))
                continue
            if op not in self.BIN or (kind == "id" and op != "IN"):
                break
            p = self.BIN[op]
            if p <= prec and not (op == "^" and p == prec):
                break
            self.take()
            right = self.expr(p if op != "^" else p - 1)
            left = ("in", left, right) if op == "IN" else ("bin", op, left, right)
        return left

    def unary(self):
        kind, val = self.peek()
        if kind == "op" and val in "+-" and val:
            self.take()
            node = self.expr(8)
            return ("neg", node) if val == "-" else node
        if kind == "id" and val.upper() == "NOT" and self.peek(1)[1] != "(":
            self.take()
            return ("not", self.expr(3))
        return self.primary()

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return ("num", float(val) if "." in val else int(val))
        if kind == "str":
            return ("str", val[1:-1].replace('""', '"'))
        if kind in ("qref", "iref"):
            return ("col",) + _ref(val)
        if kind == "bref":
            return ("col", None, val[1:-1])
        if kind == "qtab":
            return ("table", tmdl.unquote(val))
        if kind == "op" and val == "(":
            node = self.expr(0)
            if self.peek()[1] == ",":                   # a row (a, b) inside a table constructor
                items = [node]
                while self.peek()[1] == ",":
                    self.take()
                    items.append(self.expr(0))
                self.take(")")
                return ("row", items)
            self.take(")")
            return node
        if kind == "op" and val == "{":
            rows = []
            if self.peek()[1] != "}":
                while True:
                    item = self.expr(0)
                    rows.append(item[1] if item[0] == "row" else [item])
                    if self.peek()[1] != ",":
                        break
                    self.take()
            self.take("}")
            return ("ctor", rows)
        if kind == "id":
            up = val.upper()
            if up == "VAR":
                return self.var_block(val)
            if self.peek()[1] == "(":
                self.take()
                args = []
                if self.peek()[1] != ")":
                    while True:
                        args.append(self.expr(0) if self.peek()[1] not in (",", ")") else ("skip",))
                        if self.peek()[1] != ",":
                            break
                        self.take()
                self.take(")")
                return ("call", up, args)
            if up in ("TRUE", "FALSE"):
                return ("bool", up == "TRUE")
            return ("name", val)                        # a variable or a table
        raise DaxError(f"unexpected {val!r} in the DAX")

    def var_block(self, _):
        defs = []
        while True:
            name = self.take()[1]
            self.take("=")
            defs.append((name, self.expr(0)))
            if self.peek()[1].upper() == "VAR":
                self.take()
                continue
            self.take("RETURN")
            break
        return ("var", defs, self.expr(0))


_parsed = {}


def parse(text):
    if text not in _parsed:
        _parsed[text] = Parser(text or "BLANK ()").parse()
    return _parsed[text]


# ---------------------------------------------------------------- the model
def key(x):
    return (x or "").casefold()


class Tab:
    def __init__(self, name, cols, n, calc=None, dax=None, source_cols=None):
        self.name, self.data, self.n = name, {key(c): v for c, v in cols.items()}, n
        self.names = {key(c): c for c in list(cols) + list(calc or {})}
        self.calc = {key(c): e for c, e in (calc or {}).items()}
        self.dax, self.source_cols, self.busy = dax, source_cols or {}, set()
        for c in (source_cols or {}):
            self.names.setdefault(key(c), c)

    def has(self, col):
        return key(col) in self.data or key(col) in self.calc or key(col) in self.names


class Model:
    def __init__(self, c, g, values):
        """`values` {table: {column: [..]}} (made-up rows); calculated columns and DAX tables are worked out here."""
        self.tables, self.measures, self.rels, self.calc_groups = {}, {}, [], {}
        sl = g.get("slice") or {t: {"columns": list(e["columns"]), "measures": list(e["measures"])}
                                for t, e in c["tables"].items()}
        for t, e in sl.items():
            tb = c["tables"].get(t) or {}
            calc = {x: tb["columns"][x]["expression"] for x in e.get("columns", [])
                    if (tb.get("columns", {}).get(x) or {}).get("expression")}
            if t in values and values[t]:
                cols = values[t]
                n = len(next(iter(cols.values())))
                self.tables[key(t)] = Tab(t, cols, n, calc)
            elif tb.get("source") == "calculated" and tb.get("expression") and \
                    any(not v.get("expression") for v in tb.get("columns", {}).values()):
                src = {x: v.get("sourceColumn") for x, v in tb["columns"].items() if not v.get("expression")}
                self.tables[key(t)] = Tab(t, {}, None, calc, tb["expression"], src)
            else:
                self.tables[key(t)] = Tab(t, {}, 0 if tb.get("columns") else 1, calc)
            for m, me in (tb.get("measures") or {}).items():
                self.measures[key(m)] = (m, me.get("expression") or "BLANK ()")
            cg = tb.get("calculationGroup")
            if cg:                                       # v1.13.7: items applied to measures when one is picked
                cols = tb.get("columns") or {}
                name_col = next((x for x, v in cols.items() if (v.get("sourceColumn") or "").strip("[]").lower()
                                 == "name"), next((x for x, v in cols.items() if v.get("type") == "string"), None))
                if name_col:
                    self.calc_groups[key(t)] = (key(name_col), {i["name"]: i["expression"] for i in cg["items"]},
                                                cg.get("precedence", 0))
        for m, me in (g.get("plannedMeasures") or {}).items():
            self.measures.setdefault(key(m), (m, me.get("expression") or "BLANK ()"))
        for r in c.get("relationships", []):
            (ft, fc), (tt, tc) = _field(r["from"]), _field(r["to"])
            if key(ft) in self.tables and key(tt) in self.tables:
                self.rels.append({"from": (key(ft), key(fc)), "to": (key(tt), key(tc)), "both": r.get("crossFilter") ==
                                  "both", "active": r.get("active") is not False, "id": len(self.rels)})
        self.index = {}

    def tab(self, name):
        t = self.tables.get(key(name))
        if t is None:
            raise DaxError(f"no table {name}")
        if t.n is None:                                  # a DAX table: worked out the first time it is read
            if "dax" in t.busy:
                raise Unsupported(f"{name} depends on itself")
            t.busy.add("dax")
            tv = Engine(self).table(parse(t.dax), Ctx())
            t.busy.discard("dax")
            seen = [key(n_) for _, n_ in tv.cols]
            if len(set(seen)) < len(seen):
                raise DuplicateColumns(f"{name}: two columns of the same name")
            exact = {key(n_): i for i, n_ in enumerate(source_names(self, tv))}
            bare = {}
            for i, (_, n_) in enumerate(tv.cols):
                bare.setdefault(key(n_), i)
            for c, src in t.source_cols.items():
                if src is None:                          # no source name written: matched by the column's own name
                    i = bare.get(key(c))
                    if i is None:
                        raise MissingColumn(f"{name}[{c}]: its DAX gives no column {c}")
                    t.data[key(c)] = [r[i] for r in tv.rows]
                    continue
                s = src.strip()
                i = exact.get(key(s))                    # v1.13.15: Desktop's rule, exactly (case ignored)
                if i is None:
                    want = s[1:-1] if s.startswith("[") and s.endswith("]") else _field(s)[1] if "[" in s else s
                    if key(want) in bare:
                        raise SourceMismatch(f"{name}[{c}]: written {s}, the formula gives that column as "
                                             f"{source_names(self, tv)[bare[key(want)]]}")
                    raise MissingColumn(f"{name}[{c}]: its DAX gives no column {s}")
                t.data[key(c)] = [r[i] for r in tv.rows]
            t.n = len(tv.rows)
        return t

    def col(self, table, col):
        t = self.tab(table)
        k = key(col)
        if k in t.data:
            return t.data[k]
        if k in t.calc:                                  # a calculated column: worked out row by row, once
            if k in t.busy:
                raise Unsupported(f"{t.name}[{col}] depends on itself")
            t.busy.add(k)
            eng, node = Engine(self), parse(t.calc[k])
            out = []
            for i in range(t.n):
                out.append(eng.eval(node, Ctx(rows={key(t.name): i})))
            t.busy.discard(k)
            t.data[k] = out
            return out
        raise DaxError(f"no column {t.name}[{col}]")

    def lookup(self, rel):
        """{key value: row} on the one side of a relationship."""
        if rel["id"] not in self.index:
            tt, tc = rel["to"]
            vals = self.col(tt, tc)
            self.index[rel["id"]] = {jk(v): i for i, v in enumerate(vals)}
        return self.index[rel["id"]]


def jk(v):
    """v1.13.11: a relationship key as Desktop matches it: a whole number and its text join (2 and "2", Desktop test
    2026-12-07, a text column related to a whole-number column), so both sides are compared in one form."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else repr(float(v))
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+(\.0+)?\s*", v):
        return str(int(float(v)))
    return v


def _field(text):
    m = re.fullmatch(r"(.+)\[(.+)\]", text)
    return (m.group(1), m.group(2)) if m else (None, text)


# ---------------------------------------------------------------- contexts and tables
class Ctx:
    def __init__(self, filters=None, rows=None, vals=None, vars_=None, use=None, cross=None):
        self.filters = filters or {}       # (table, column) -> set of values; (table, None) -> set of row indices
        self.rows = rows or {}             # row context on model tables: table -> row index
        self.vals = vals or {}             # row context on a virtual table: (table or None, column) -> value
        self.vars = vars_ or {}
        self.use = use or set()            # relationship ids USERELATIONSHIP turned on
        self.cross = cross or {}           # relationship id -> "none" / "both" (CROSSFILTER)
        self.memo = {}

    def copy(self, **kw):
        c = Ctx(dict(self.filters), dict(self.rows), dict(self.vals), dict(self.vars), set(self.use), dict(self.cross))
        for k, v in kw.items():
            setattr(c, k, v)
        return c


def _join_lineage(tv, i):
    """The source column a natural join matches on: the column's lineage, or the plain column a SELECTCOLUMNS
    copied (None for a column the formula makes)."""
    c_ = tv.cols[i]
    if c_[0] is not None:
        return c_
    j = getattr(tv, "join", None)
    return j[i] if j and i < len(j) else None


class TV:
    """A table value: columns (lineage (table, column) or (None, name)) and rows; `base`: rows of a model table."""

    def __init__(self, cols, rows, base=None, idx=None, timeintel=False):
        self.cols, self.rows, self.base, self.idx, self.timeintel = cols, rows, base, idx, timeintel


BLANK = None
NUMS = (int, float)


def num(v):
    if v is None:
        return 0
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, NUMS):
        return v
    if isinstance(v, (dt.date, dt.datetime)):
        return v.toordinal()
    try:
        return float(v)
    except (TypeError, ValueError):
        raise DaxError(f"can't use {v!r} as a number")


def same(a, b):
    if a is None and b is None:
        return True
    if a is None or b is None:
        x = b if a is None else a
        return x in (0, "", False)
    if isinstance(a, str) and isinstance(b, str):
        return a.casefold() == b.casefold()
    if isinstance(a, str) != isinstance(b, str):
        return str(a) == str(b)
    return a == b


def less(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return str(a if a is not None else "").casefold() < str(b if b is not None else "").casefold()
    if isinstance(a, (dt.date, dt.datetime)) or isinstance(b, (dt.date, dt.datetime)):
        return num(a) < num(b)
    return num(a) < num(b)


def truth(v):
    if v is None:
        return False
    if isinstance(v, str):
        if v.casefold() in ("true", "false"):
            return v.casefold() == "true"
        raise DaxError(f"can't use the text {v!r} as true / false")
    return bool(v)


AGG = {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "COUNTBLANK", "DISTINCTCOUNT", "DISTINCTCOUNTNOBLANK",
       "MEDIAN", "PRODUCT"}
ITER = {"SUMX", "AVERAGEX", "MINX", "MAXX", "COUNTX", "COUNTAX", "PRODUCTX", "CONCATENATEX", "MEDIANX"}
TIME = {"SAMEPERIODLASTYEAR", "DATEADD", "DATESYTD", "DATESQTD", "DATESMTD", "PREVIOUSYEAR", "PREVIOUSQUARTER",
        "PREVIOUSMONTH", "PREVIOUSDAY", "NEXTYEAR", "NEXTMONTH", "PARALLELPERIOD", "DATESINPERIOD", "DATESBETWEEN"}


def _shift(d, n, unit):
    if d is None:
        return None
    if unit == "DAY":
        return d + dt.timedelta(days=n)
    months = n * {"MONTH": 1, "QUARTER": 3, "YEAR": 12}[unit]
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).day
    return d.replace(year=y, month=m, day=min(d.day, last))


class Engine:
    def __init__(self, model):
        self.m = model

    # ------------------------------------------------------------ visible rows
    def rel_on(self, r, ctx):
        if r["id"] in ctx.use:
            return True
        if not r["active"]:
            return False
        if not ctx.use:                                  # v1.13.14: no USERELATIONSHIP: every active one is on (fast)
            return True
        pair = {r["from"][0], r["to"][0]}
        return not any(o["id"] in ctx.use and {o["from"][0], o["to"][0]} == pair for o in self.m.rels)

    def visible(self, table, ctx, skip=frozenset()):
        """Row indices of a model table the filter context lets through (its own filters, then the filters that
        reach it over relationships)."""
        t = self.m.tab(table)
        tk = key(t.name)
        memo = (tk, skip)
        if memo in ctx.memo:
            return ctx.memo[memo]
        idx = None
        for (ft, fc), allowed in ctx.filters.items():
            if ft != tk:
                continue
            if fc is None:
                idx = set(allowed) if idx is None else idx & allowed
            else:
                vals = self.m.col(t.name, fc)
                hit = {i for i, v in enumerate(vals) if v in allowed or (v is None and None in allowed)}
                idx = hit if idx is None else idx & hit
        for r in self.rels_of(tk):
            if r["id"] in skip or not self.rel_on(r, ctx):
                continue
            both = ctx.cross.get(r["id"], "both" if r["both"] else "one")
            if both == "none":
                continue
            if r["from"][0] == tk and self.filtered(r["to"][0], ctx, skip | {r["id"]}):
                keys = self.m.col(r["to"][0], r["to"][1])
                allowed = {jk(keys[i]) for i in self.visible(r["to"][0], ctx, skip | {r["id"]})}
                fk = self.m.col(t.name, r["from"][1])
                hit = {i for i, v in enumerate(fk) if jk(v) in allowed}
                idx = hit if idx is None else idx & hit
            elif r["to"][0] == tk and both == "both" and self.filtered(r["from"][0], ctx, skip | {r["id"]}):
                fk = self.m.col(r["from"][0], r["from"][1])
                allowed = {jk(fk[i]) for i in self.visible(r["from"][0], ctx, skip | {r["id"]})}
                keys = self.m.col(t.name, r["to"][1])
                hit = {i for i, v in enumerate(keys) if jk(v) in allowed}
                idx = hit if idx is None else idx & hit
        out = sorted(idx) if idx is not None else list(range(t.n))
        ctx.memo[memo] = out
        return out

    def rels_of(self, tk):
        """v1.13.15: the relationships that touch a table (a large model has hundreds; each walk reads only these)."""
        by = getattr(self.m, "_rels_by", None)
        if by is None:
            by = {}
            for r in self.m.rels:
                by.setdefault(r["from"][0], []).append(r)
                if r["to"][0] != r["from"][0]:
                    by.setdefault(r["to"][0], []).append(r)
            self.m._rels_by = by
        return by.get(tk, ())

    def filtered(self, tk, ctx, skip):
        """True when some filter reaches table tk (its own, or over relationships not yet walked)."""
        if not ctx.filters:                              # v1.13.15: no filter anywhere: nothing reaches it
            return False
        seen, todo = set(), [(tk, skip)]
        while todo:
            t, sk = todo.pop()
            if t in seen:
                continue
            seen.add(t)
            if any(ft == t for (ft, _) in ctx.filters):
                return True
            for r in self.rels_of(t):
                if r["id"] in sk or not self.rel_on(r, ctx):
                    continue
                both = ctx.cross.get(r["id"], "both" if r["both"] else "one")
                if both == "none":
                    continue
                if r["from"][0] == t:
                    todo.append((r["to"][0], sk | {r["id"]}))
                elif r["to"][0] == t and both == "both":
                    todo.append((r["from"][0], sk | {r["id"]}))
        return False

    # ------------------------------------------------------------ evaluation
    def eval(self, node, ctx):
        kind = node[0]
        if kind == "num" or kind == "str" or kind == "bool":
            return node[1]
        if kind == "col":
            return self.colval(node[1], node[2], ctx)
        if kind == "name":
            if node[1] in ctx.vars:
                v = ctx.vars[node[1]]
                if isinstance(v, TV):
                    raise DaxError(f"the variable {node[1]} is a table, used as a value")
                return v
            raise DaxError(f"{node[1]} is a table, used as a value")
        if kind == "table":
            raise DaxError(f"{node[1]} is a table, used as a value")
        if kind == "var":
            c2 = ctx.copy()
            for name, e in node[1]:
                c2.vars[name] = self.table(e, c2) if self.is_table(e, c2) else self.eval(e, c2)
            return self.eval(node[2], c2)
        if kind == "neg":
            v = self.eval(node[1], ctx)
            return None if v is None else -num(v)
        if kind == "not":
            return not truth(self.eval(node[1], ctx))
        if kind == "in":
            v = self.eval(node[1], ctx)
            tv = self.table(node[2], ctx)
            return any(same(v, r[0]) and (v is not None or r[0] is None) for r in tv.rows)
        if kind == "bin":
            return self.binop(node[1], node[2], node[3], ctx)
        if kind == "call":
            return self.call(node[1], node[2], ctx)
        if kind in ("ctor", "row"):
            tv = self.table(node, ctx)
            if len(tv.rows) == 1 and len(tv.cols) == 1:
                return tv.rows[0][0]
            raise DaxError("a table used as a value")
        raise Unsupported(kind)

    def binop(self, op, a, b, ctx):
        if op == "&&":
            return truth(self.eval(a, ctx)) and truth(self.eval(b, ctx))
        if op == "||":
            return truth(self.eval(a, ctx)) or truth(self.eval(b, ctx))
        x, y = self.eval(a, ctx), self.eval(b, ctx)
        if op in ("=", "=="):
            return same(x, y) if op == "=" else (x is None and y is None) or (x is not None and y is not None and same(x, y))
        if op == "<>":
            return not same(x, y)
        if op == "<":
            return less(x, y)
        if op == ">":
            return less(y, x)
        if op == "<=":
            return less(x, y) or same(x, y)
        if op == ">=":
            return less(y, x) or same(x, y)
        if op == "&":
            return f"{_text(x)}{_text(y)}"
        if op in "+-":
            if x is None and y is None:
                return None
            if isinstance(x, dt.date) and isinstance(y, NUMS):
                return x + dt.timedelta(days=y if op == "+" else -y)
            r = num(x) + num(y) if op == "+" else num(x) - num(y)
            return r
        if op == "*":
            if x is None or y is None:
                return None
            return num(x) * num(y)
        if op == "/":
            if x is None and y is None:
                return None
            if num(y) == 0:
                return math.inf if num(x) else None
            return num(x) / num(y)
        if op == "^":
            return None if x is None else num(x) ** num(y)
        raise Unsupported(op)

    def colval(self, table, col, ctx):
        if table is None:
            m = self.m.measures.get(key(col))
            if m and (None, key(col)) not in ctx.vals:
                return self.measure(m[1], ctx)
            if (None, key(col)) in ctx.vals:
                return ctx.vals[(None, key(col))]
            for (t_, c_), v in ctx.vals.items():
                if c_ == key(col):
                    return v
            for tk, i in ctx.rows.items():
                if self.m.tables[tk].has(col):
                    return self.m.col(tk, col)[i]
            raise DaxError(f"[{col}]: no measure or column of that name here")
        tk = key(table)
        if (tk, key(col)) in ctx.vals:
            return ctx.vals[(tk, key(col))]
        if tk in ctx.rows:
            return self.m.col(tk, col)[ctx.rows[tk]]
        if tk not in self.m.tables:
            raise DaxError(f"no table {table}")
        m = self.m.measures.get(key(col))
        if m and not self.m.tables[tk].has(col):
            return self.measure(m[1], ctx)
        raise DaxError(f"{table}[{col}] needs a row (use it inside an aggregation)")

    def measure(self, expr, ctx):
        c2 = self.transition(ctx)
        done = ctx.vars.get(" pbik applied", frozenset())
        c2.vars = {" pbik applied": done}
        picks = []                                       # v1.13.7: calculation items picked in the filter context
        for tk, (ck, items, prec) in self.m.calc_groups.items():
            got = c2.filters.get((tk, ck))
            if tk not in done and got and len(got) == 1 and next(iter(got)) in items:
                picks.append((prec, tk, items[next(iter(got))]))
        if picks:
            prec, tk, item = sorted(picks, key=lambda x: -x[0])[0]
            c2.vars = {" pbik applied": done | {tk}, " pbik selected": expr}
            return self.eval(parse(item), c2)
        return self.eval(parse(expr), c2)

    def transition(self, ctx):
        """Context transition: the row context becomes filters (a model table's row, a virtual row's values)."""
        if not ctx.rows and not ctx.vals:
            return ctx.copy(memo={})
        c2 = ctx.copy(rows={}, vals={})
        c2.memo = {}
        for tk, i in ctx.rows.items():
            c2.filters[(tk, None)] = {i}
        for (tk, ck), v in ctx.vals.items():
            if tk is not None:
                c2.filters[(tk, ck)] = {v}
        return c2

    # ------------------------------------------------------------ tables
    def is_table(self, node, ctx):
        if node[0] == "table":
            return True
        if node[0] == "name":
            return isinstance(ctx.vars.get(node[1]), TV) or (node[1] not in ctx.vars and key(node[1]) in self.m.tables)
        if node[0] in ("ctor",):
            return True
        if node[0] == "call":
            return node[1] in TABLE_FNS or node[1] in TIME
        return False

    def table(self, node, ctx):
        kind = node[0]
        if kind == "table" or (kind == "name" and node[1] not in ctx.vars):
            t = self.m.tab(node[1])
            idx = self.visible(t.name, ctx)
            return self.model_tv(t, idx)
        if kind == "name":
            v = ctx.vars[node[1]]
            if not isinstance(v, TV):
                return TV([(None, "Value")], [(v,)])
            return v
        if kind == "ctor":
            rows = [tuple(self.eval(e, ctx) for e in r) for r in node[1]]
            k = max((len(r) for r in rows), default=1)
            cols = [(None, "Value")] if k == 1 else [(None, f"Value{i + 1}") for i in range(k)]
            return TV(cols, rows)
        if kind == "row":
            return TV([(None, "Value")], [(self.eval(e, ctx),) for e in node[1]])
        if kind == "col":
            return self.values(node[1], node[2], ctx)
        if kind == "var":
            c2 = ctx.copy()
            for name, e in node[1]:
                c2.vars[name] = self.table(e, c2) if self.is_table(e, c2) else self.eval(e, c2)
            return self.table(node[2], c2)
        if kind == "call":
            return self.tcall(node[1], node[2], ctx)
        raise DaxError("a value used as a table")

    def model_tv(self, t, idx):
        names = [n_ for n_ in t.names.values()]
        cols = [(key(t.name), key(n_)) for n_ in names]
        data = [self.m.col(t.name, n_) for n_ in names] if idx else []
        rows = [tuple(d[i] for d in data) for i in idx] if idx else []
        return TV(cols, rows, base=key(t.name), idx=list(idx))

    def values(self, table, col, ctx, all_=False):
        if table is None:
            raise DaxError(f"[{col}] needs its table here")
        t = self.m.tab(table)
        vals = self.m.col(t.name, col)
        idx = range(t.n) if all_ else self.visible(t.name, ctx)
        seen = list(dict.fromkeys(vals[i] for i in idx))
        return TV([(key(t.name), key(col))], [(v,) for v in seen])

    def iterate(self, tv, ctx):
        """Row contexts over a table value."""
        for k, r in enumerate(tv.rows):
            c2 = ctx.copy()
            if tv.base is not None:
                c2.rows[tv.base] = tv.idx[k]
            else:
                for (t_, c_), v in zip(tv.cols, r):
                    c2.vals[(t_, c_ if t_ else key(c_))] = v
                    if t_ is not None:
                        c2.vals.setdefault((None, c_), v)
            yield c2

    def tcall(self, fn, args, ctx):
        if fn in ("FILTER",):
            tv = self.table(args[0], ctx)
            keep = [k for k, c2 in enumerate(self.iterate(tv, ctx)) if truth(self.eval(args[1], c2))]
            return TV(tv.cols, [tv.rows[k] for k in keep], tv.base, [tv.idx[k] for k in keep] if tv.base else None)
        if fn in ("ALL", "ALLNOBLANKROW", "REMOVEFILTERS", "ALLSELECTED", "ALLCROSSFILTERED"):
            if not args or args[0][0] == "skip":
                raise Unsupported(f"{fn} with no arguments")
            if args[0][0] in ("table", "name"):
                t = self.m.tab(args[0][1])
                return self.model_tv(t, list(range(t.n)))
            cols = [a for a in args if a[0] == "col"]
            if len(cols) == 1:
                return self.values(cols[0][1], cols[0][2], ctx, all_=True)
            t = self.m.tab(cols[0][1])
            data = [self.m.col(t.name, c_[2]) for c_ in cols]
            rows = list(dict.fromkeys(tuple(d[i] for d in data) for i in range(t.n)))
            return TV([(key(t.name), key(c_[2])) for c_ in cols], rows)
        if fn in ("VALUES", "DISTINCT"):
            if args[0][0] == "col":
                return self.values(args[0][1], args[0][2], ctx)
            tv = self.table(args[0], ctx)
            rows = list(dict.fromkeys(tv.rows))
            return TV(tv.cols, rows)
        if fn == "CALCULATETABLE":
            c2 = self.apply_filters(args[1:], ctx)
            return self.table(args[0], c2)
        if fn == "RELATEDTABLE":
            c2 = self.transition(ctx)
            return self.table(args[0], c2)
        if fn == "KEEPFILTERS":
            return self.table(args[0], ctx)
        if fn == "GENERATESERIES":
            a, b = self.eval(args[0], ctx), self.eval(args[1], ctx)
            step = self.eval(args[2], ctx) if len(args) > 2 else 1
            out, v = [], a
            while v is not None and num(v) <= num(b) + 1e-9 and len(out) < 100000:
                out.append((v,))
                v = v + step
            return TV([(None, "Value")], out)
        if fn == "CALENDAR":
            a, b = _date(self.eval(args[0], ctx)), _date(self.eval(args[1], ctx))
            if a is None or b is None:
                return TV([(None, "Date")], [])
            return TV([(None, "Date")], [(a + dt.timedelta(days=k),) for k in range((b - a).days + 1)])
        if fn == "CALENDARAUTO":
            ds = [v for t in self.m.tables.values() for c_ in list(t.data) for v in t.data[c_][:1]
                  if isinstance(v, dt.date)]
            ds = [v for t in self.m.tables.values() for c_ in t.data if t.data[c_] and isinstance(t.data[c_][0], dt.date)
                  for v in t.data[c_] if v is not None] or [dt.date.today()]
            a, b = dt.date(min(ds).year, 1, 1), dt.date(max(ds).year, 12, 31)
            return TV([(None, "Date")], [(a + dt.timedelta(days=k),) for k in range((b - a).days + 1)])
        if fn == "DATATABLE":
            names, types, k = [], [], 0
            while k < len(args) - 1:
                names.append(self.eval(args[k], ctx))
                k += 2
            body = args[-1]
            raw = body[1] if body[0] == "ctor" else []
            # v1.13.15: { { "x", 1 }, { "y", 2 } }: each row is itself a list of values
            raw = [[cell[0] for cell in r[0][1]] if len(r) == 1 and r[0][0] == "ctor" and
                   all(len(cell) == 1 for cell in r[0][1]) else r for r in raw]
            rows = [tuple(self.eval(e, ctx) for e in r) for r in raw]
            return TV([(None, n_) for n_ in names], rows)
        if fn == "ROW":
            names = [self.eval(args[k], ctx) for k in range(0, len(args), 2)]
            vals = [self.eval(args[k], ctx) for k in range(1, len(args), 2)]
            return TV([(None, n_) for n_ in names], [tuple(vals)])
        if fn in ("SELECTCOLUMNS", "ADDCOLUMNS"):
            tv = self.table(args[0], ctx)
            names = [self.eval(args[k], ctx) for k in range(1, len(args), 2)]
            exprs = [args[k] for k in range(2, len(args), 2)]
            rows = []
            for k, c2 in enumerate(self.iterate(tv, ctx)):
                extra = tuple(self.eval(e, c2) for e in exprs)
                rows.append(extra if fn == "SELECTCOLUMNS" else tv.rows[k] + extra)
            out = TV((tv.cols if fn == "ADDCOLUMNS" else []) + [(None, n_) for n_ in names], rows)
            # v1.13.15: a plain column copied under a new name keeps its table for a natural join (Desktop
            # refused joining two such columns of different tables); its source name stays [Name]
            out.join = ([None] * len(tv.cols) if fn == "ADDCOLUMNS" else []) + \
                [(key(e[1]), key(e[2])) if e[0] == "col" and e[1] else None for e in exprs]
            return out
        if fn == "SUMMARIZE":
            tv = self.table(args[0], ctx)
            groups = [a for a in args[1:] if a[0] == "col"]
            k0 = 1 + len(groups)
            names = [self.eval(args[k], ctx) for k in range(k0, len(args), 2)]
            exprs = [args[k] for k in range(k0 + 1, len(args), 2)]
            combos = {}
            for c2 in self.iterate(tv, ctx):
                combos.setdefault(tuple(self.colval(gc[1], gc[2], c2) for gc in groups), None)
            cols = [(key(gc[1]), key(gc[2])) for gc in groups] + [(None, n_) for n_ in names]
            rows = []
            for combo in combos:
                c3 = ctx.copy()
                for gc, v in zip(groups, combo):
                    c3.filters[(key(gc[1]), key(gc[2]))] = {v}
                c3.memo = {}
                rows.append(combo + tuple(self.eval(e, c3) for e in exprs))
            return TV(cols, rows)
        if fn == "SUMMARIZECOLUMNS":                    # v1.13.9: group-by columns, filter tables, name / expression
            k, groups, filt = 0, [], []
            while k < len(args) and args[k][0] == "col":
                if args[k][1] is None:
                    raise Unsupported("SUMMARIZECOLUMNS with a column named without its table")
                groups.append(args[k])
                k += 1
            while k < len(args) and args[k][0] != "str":
                filt.append(args[k])
                k += 1
            names = [self.eval(args[j], ctx) for j in range(k, len(args), 2)]
            exprs = [args[j] for j in range(k + 1, len(args), 2)]
            c1 = self.apply_filters(filt, ctx) if filt else ctx
            tabs = list(dict.fromkeys(key(gc[1]) for gc in groups))
            if len(tabs) == 1:                           # the combinations that exist in that table
                t = self.m.tab(tabs[0])
                data = [self.m.col(t.name, gc[2]) for gc in groups]
                combos = list(dict.fromkeys(tuple(d[i] for d in data) for i in self.visible(t.name, c1)))
            else:                                        # columns of several tables: every combination, then the
                combos = [()]                            # rows where an expression has a value (as Power BI does)
                for gc in groups:
                    combos = [r + (v[0],) for r in combos for v in self.values(gc[1], gc[2], c1).rows]
                if not exprs:
                    raise Unsupported("SUMMARIZECOLUMNS of columns from several tables with no expression")
            rows = []
            for combo in combos:
                c3 = c1.copy()
                for gc, v in zip(groups, combo):
                    c3.filters[(key(gc[1]), key(gc[2]))] = {v}
                c3.memo = {}
                got = tuple(self.eval(e, c3) for e in exprs)
                if exprs and all(_blank(v) for v in got):
                    continue
                rows.append(combo + got)
            return TV([(key(gc[1]), key(gc[2])) for gc in groups] + [(None, n_) for n_ in names], rows)
        if fn == "TOPN":
            n = int(num(self.eval(args[0], ctx)))
            tv = self.table(args[1], ctx)
            if len(args) > 2:
                scores = [self.eval(args[2], c2) for c2 in self.iterate(tv, ctx)]
                asc = len(args) > 3 and str(self.eval(args[3], ctx)).upper() in ("1", "ASC", "TRUE")
                order = sorted(range(len(tv.rows)), key=lambda i: _order_key(scores[i]), reverse=not asc)[:n]
            else:
                order = list(range(min(n, len(tv.rows))))
            return TV(tv.cols, [tv.rows[i] for i in order], tv.base, [tv.idx[i] for i in order] if tv.base else None)
        if fn in ("GENERATE", "GENERATEALL"):           # v1.13.11: the second table for each row of the first
            tv = self.table(args[0], ctx)
            rows, cols2 = [], None
            for k, c2 in enumerate(self.iterate(tv, ctx)):
                t2 = self.table(args[1], c2)
                cols2 = cols2 or t2.cols
                if t2.rows:
                    rows += [tv.rows[k] + r for r in t2.rows]
                elif fn == "GENERATEALL":
                    rows.append(tv.rows[k] + (None,) * len(t2.cols))
            if cols2 is None:                            # v1.13.15: an empty first table: the second's columns,
                blank = ctx.copy()                       # read once with a blank row (DAX gives an empty table)
                for (t_, c_) in tv.cols:
                    blank.vals[(t_, c_ if t_ else key(c_))] = None
                    blank.vals.setdefault((None, c_), None)
                try:
                    cols2 = self.table(args[1], blank).cols if not tv.rows else []
                except (DaxError, Unsupported):
                    cols2 = []
            return TV(tv.cols + cols2, rows)
        if fn == "CROSSJOIN":
            tvs = [self.table(a, ctx) for a in args]
            rows = [()]
            for tv in tvs:
                rows = [r + s for r in rows for s in tv.rows]
            return TV([c_ for tv in tvs for c_ in tv.cols], rows)
        if fn in ("UNION", "INTERSECT", "EXCEPT"):
            tvs = [self.table(a, ctx) for a in args]
            if len({len(tv.cols) for tv in tvs}) > 1:   # DAX: the tables must have the same number of columns
                raise DaxError(f"{fn}: the tables have different numbers of columns")
            rows = tvs[0].rows
            for tv in tvs[1:]:
                rows = rows + tv.rows if fn == "UNION" else [r for r in rows if (r in tv.rows) == (fn == "INTERSECT")]
            return TV(tvs[0].cols, rows)
        if fn == "TREATAS":
            tv = self.table(args[0], ctx)
            cols = [(key(a[1]), key(a[2])) for a in args[1:]]
            return TV(cols, tv.rows)
        if fn in ("NATURALINNERJOIN", "NATURALLEFTOUTERJOIN"):   # v1.13.15: joined by the columns both share
            a, b = self.table(args[0], ctx), self.table(args[1], ctx)
            na, nb = [key(c_[1]) for c_ in a.cols], [key(c_[1]) for c_ in b.cols]
            shared = [n_ for n_ in na if n_ in nb]
            for n_ in shared:                            # DAX joins only columns of the same source table
                la, lb = _join_lineage(a, na.index(n_)), _join_lineage(b, nb.index(n_))
                if la is not None and lb is not None and la != lb:
                    raise DaxError(f"{fn}: [{n_}] comes from different tables on each side, so DAX finds no "
                                   "join column there")
            if not shared:
                raise DaxError(f"{fn}: the two tables share no column")
            ia, ib = [na.index(n_) for n_ in shared], [nb.index(n_) for n_ in shared]
            rest = [i for i, n_ in enumerate(nb) if n_ not in shared]
            index = {}
            for r in b.rows:
                index.setdefault(tuple(jk(r[i]) for i in ib), []).append(r)
            rows = []
            for r in a.rows:
                hits = index.get(tuple(jk(r[i]) for i in ia), [])
                if hits:
                    rows += [r + tuple(h[i] for i in rest) for h in hits]
                elif fn == "NATURALLEFTOUTERJOIN":
                    rows.append(r + (None,) * len(rest))
            return TV(a.cols + [b.cols[i] for i in rest], rows)
        if fn in TIME:
            return self.timeintel(fn, args, ctx)
        if fn == "USERELATIONSHIP" or fn == "CROSSFILTER":
            raise DaxError(f"{fn} works only as a CALCULATE filter")
        raise Unsupported(fn)

    # ------------------------------------------------------------ CALCULATE filters
    def expanded(self, tk, ctx):
        """Tables a filter on tk's rows also filters (its one-side tables, over active relationships)."""
        out, todo = [], [tk]
        while todo:
            t = todo.pop()
            for r in self.m.rels:
                if r["from"][0] == t and self.rel_on(r, ctx) and r["to"][0] not in out:
                    out.append(r["to"][0])
                    todo.append(r["to"][0])
        return out

    def remove(self, c2, tk, col=None):
        for k in [k for k in c2.filters if k[0] == tk and (col is None or k[1] == col)]:
            del c2.filters[k]

    def apply_filters(self, args, ctx):
        """CALCULATE's filter arguments, evaluated in the outer context, applied after context transition."""
        mods, sets = [], []
        for a in args:
            if a[0] == "skip":
                continue
            if a[0] == "call" and a[1] in ("ALL", "REMOVEFILTERS", "ALLSELECTED", "ALLNOBLANKROW", "ALLEXCEPT",
                                           "USERELATIONSHIP", "CROSSFILTER", "ALLCROSSFILTERED"):
                mods.append(a)
            elif a[0] == "call" and a[1] == "KEEPFILTERS":
                sets.append(("keep", self.filter_arg(a[2][0], ctx)))
            else:
                sets.append(("set", self.filter_arg(a, ctx)))
        c2 = self.transition(ctx)
        for a in mods:
            fn, xs = a[1], a[2]
            if fn == "USERELATIONSHIP":
                ends = {(key(x[1]), key(x[2])) for x in xs if x[0] == "col"}
                for r in self.m.rels:
                    if {r["from"], r["to"]} == ends:
                        c2.use.add(r["id"])
                        break
                else:
                    raise DaxError("USERELATIONSHIP names no relationship of the model")
            elif fn == "CROSSFILTER":
                ends = {(key(x[1]), key(x[2])) for x in xs[:2] if x[0] == "col"}
                how = (xs[2][1] if xs[2][0] in ("name", "str") else "").upper() if len(xs) > 2 else ""
                for r in self.m.rels:
                    if {r["from"], r["to"]} == ends:
                        c2.cross[r["id"]] = "none" if how == "NONE" else "both" if how == "BOTH" else "one"
            elif fn == "ALLEXCEPT":
                t = key(xs[0][1])
                keep = {(key(x[1]), key(x[2])) for x in xs[1:] if x[0] == "col"}
                for k in [k for k in c2.filters if (k[0] == t or k[0] in self.expanded(t, c2)) and k not in keep]:
                    del c2.filters[k]
            elif not xs:
                c2.filters.clear()
            else:
                for x in xs:
                    if x[0] in ("table", "name"):
                        tk = key(x[1])
                        for t in [tk] + self.expanded(tk, c2):
                            self.remove(c2, t)
                    elif x[0] == "col":
                        self.remove(c2, key(x[1]), key(x[2]))
        for how, f in sets:
            for (tk, ck), allowed in f.items():
                if how == "set":
                    if ck is None:
                        self.remove(c2, tk)
                    else:
                        c2.filters.pop((tk, None), None) if False else None
                    c2.filters[(tk, ck)] = set(allowed)
                else:
                    have = c2.filters.get((tk, ck))
                    c2.filters[(tk, ck)] = set(allowed) if have is None else have & set(allowed)
        c2.memo = {}
        return c2

    def filter_arg(self, a, ctx):
        """{(table, column or None): allowed values or rows} from one CALCULATE filter argument."""
        if a[0] in ("bin", "in", "not") or (a[0] == "call" and a[1] in ("AND", "OR", "NOT", "CONTAINSSTRING")):
            cols = self.refcols(a, ctx)
            tables = {t for t, _ in cols}
            if len(tables) != 1:
                raise Unsupported("a filter that compares columns of more than one table in one condition (or no "
                                  "column at all)")
            tk = tables.pop()
            t = self.m.tab(tk)
            if len(cols) == 1:
                (_, ck), = cols
                tv = self.values(tk, ck, ctx, all_=True)
                ok = {r[0] for r, c2 in zip(tv.rows, self.iterate(tv, ctx)) if truth(self.eval(a, c2))}
                return {(tk, ck): ok}
            rows = {i for i in range(t.n) if truth(self.eval(a, ctx.copy(rows={**ctx.rows, tk: i})))}
            return {(tk, None): rows}
        tv = self.table(a, ctx)
        if tv.base is not None:                           # a table filter: its rows, and the one-side rows they reach
            out = {(tv.base, None): set(tv.idx)}
            for r in self.m.rels:
                if r["from"][0] == tv.base and self.rel_on(r, ctx):
                    fk = self.m.col(tv.base, r["from"][1])
                    out[r["to"]] = {fk[i] for i in tv.idx}
            return out
        out = {}
        for k, (tk, ck) in enumerate(tv.cols):
            if tk is None:
                continue
            out[(tk, ck)] = {r[k] for r in tv.rows}
        if tv.timeintel and out:
            out["__all__"] = None
        if "__all__" in out:
            del out["__all__"]
        return out

    def refcols(self, node, ctx):
        """{(table, column)} a filter expression reads (not inside a measure)."""
        out = set()

        def walk(n):
            if not isinstance(n, tuple):
                return
            if n[0] == "col":
                if n[1] is not None:
                    out.add((key(n[1]), key(n[2])))
                elif key(n[2]) not in self.m.measures:
                    for tk, t in self.m.tables.items():
                        if t.has(n[2]):
                            out.add((tk, key(n[2])))
                            break
                return
            for x in n[1:]:
                if isinstance(x, tuple):
                    walk(x)
                elif isinstance(x, list):
                    for y in x:
                        if isinstance(y, tuple):
                            walk(y)
                        elif isinstance(y, list):
                            for z in y:
                                walk(z)
        walk(node)
        return out

    def timeintel(self, fn, args, ctx):
        d = args[0]
        if d[0] != "col" or d[1] is None:
            raise Unsupported(f"{fn} on something other than a date column")
        tk, ck = key(d[1]), key(d[2])
        allv = [v for v in self.m.col(tk, ck) if v is not None]
        have = sorted({self.m.col(tk, ck)[i] for i in self.visible(tk, ctx)} - {None})
        if not have:
            return TV([(tk, ck)], [], timeintel=True)
        unit = lambda k: (str(args[k][1]).upper() if len(args) > k and args[k][0] in ("name", "str") else "DAY")  # noqa
        last = have[-1]
        if fn in ("SAMEPERIODLASTYEAR", "DATEADD"):
            n, u = (-1, "YEAR") if fn == "SAMEPERIODLASTYEAR" else (int(num(self.eval(args[1], ctx))), unit(2))
            out = {_shift(x, n, u) for x in have}
        elif fn in ("DATESYTD", "DATESQTD", "DATESMTD"):
            start = {"DATESYTD": dt.date(last.year, 1, 1), "DATESQTD": dt.date(last.year, (last.month - 1) // 3 * 3 + 1, 1),
                     "DATESMTD": dt.date(last.year, last.month, 1)}[fn]
            out = {x for x in allv if start <= x <= last}
        elif fn in ("PREVIOUSYEAR", "NEXTYEAR"):
            y = have[0].year - 1 if fn == "PREVIOUSYEAR" else last.year + 1
            out = {x for x in allv if x.year == y}
        elif fn in ("PREVIOUSMONTH", "NEXTMONTH", "PREVIOUSQUARTER"):
            step = {"PREVIOUSMONTH": -1, "NEXTMONTH": 1, "PREVIOUSQUARTER": -3}[fn]
            ref = _shift(have[0] if step < 0 else last, step, "MONTH")
            lo = dt.date(ref.year, ref.month if fn != "PREVIOUSQUARTER" else (ref.month - 1) // 3 * 3 + 1, 1)
            hi = _shift(lo, 1 if fn != "PREVIOUSQUARTER" else 3, "MONTH") - dt.timedelta(days=1)
            out = {x for x in allv if lo <= x <= hi}
        elif fn == "PREVIOUSDAY":
            out = {have[0] - dt.timedelta(days=1)}
        elif fn == "PARALLELPERIOD":
            n, u = int(num(self.eval(args[1], ctx))), unit(2)
            lo, hi = _shift(have[0], n, u), _shift(last, n, u)
            if u == "YEAR":
                lo, hi = dt.date(lo.year, 1, 1), dt.date(hi.year, 12, 31)
            elif u in ("MONTH", "QUARTER"):
                lo = dt.date(lo.year, lo.month, 1)
                hi = _shift(dt.date(hi.year, hi.month, 1), 1, "MONTH") - dt.timedelta(days=1)
            out = {x for x in allv if lo <= x <= hi}
        elif fn == "DATESINPERIOD":
            start, n, u = _date(self.eval(args[1], ctx)), int(num(self.eval(args[2], ctx))), unit(3)
            end = _shift(start, n, u)
            lo, hi = (end + dt.timedelta(days=1), start) if n < 0 else (start, end - dt.timedelta(days=1))
            out = {x for x in allv if lo <= x <= hi}
        elif fn == "DATESBETWEEN":
            lo, hi = _date(self.eval(args[1], ctx)), _date(self.eval(args[2], ctx))
            out = {x for x in allv if (lo is None or x >= lo) and (hi is None or x <= hi)}
        else:
            raise Unsupported(fn)
        exist = set(allv)
        return TV([(tk, ck)], [(x,) for x in sorted(out) if x in exist], timeintel=True)

    # ------------------------------------------------------------ scalar functions
    def call(self, fn, args, ctx):
        ev = lambda k, c=ctx: self.eval(args[k], c) if len(args) > k and args[k][0] != "skip" else None  # noqa
        if fn == "SELECTEDMEASURE":                      # v1.13.7: inside a calculation item
            if " pbik selected" not in ctx.vars:
                raise DaxError("SELECTEDMEASURE outside a calculation item")
            c2 = ctx.copy()
            c2.vars = {" pbik applied": ctx.vars.get(" pbik applied", frozenset())}
            return self.measure(ctx.vars[" pbik selected"], c2)
        if fn in ("CALCULATE",):
            return self.eval(args[0], self.apply_filters(args[1:], ctx))
        if fn in AGG:
            if fn in ("MIN", "MAX") and len(args) == 2:
                a, b = ev(0), ev(1)
                if a is None or b is None:
                    return b if a is None else a
                return (a if less(a, b) else b) if fn == "MIN" else (b if less(a, b) else a)
            a = args[0]
            if a[0] != "col":
                raise Unsupported(f"{fn} of something other than a column")
            tk = key(a[1]) if a[1] else self.home(a[2])
            if tk in ctx.rows and fn not in ("SUM",):
                pass
            vals = self.m.col(tk, a[2])
            xs = [vals[i] for i in self.visible(tk, ctx)]
            return aggregate(fn, xs)
        if fn in ITER:
            tv = self.table(args[0], ctx)
            if fn == "CONCATENATEX":
                parts = [_text(self.eval(args[1], c2)) for c2 in self.iterate(tv, ctx)]
                return (ev(2) or "").join(parts) if parts else None
            xs = [self.eval(args[1], c2) for c2 in self.iterate(tv, ctx)]
            return aggregate({"SUMX": "SUM", "AVERAGEX": "AVERAGE", "MINX": "MIN", "MAXX": "MAX", "COUNTX": "COUNT",
                              "COUNTAX": "COUNTA", "PRODUCTX": "PRODUCT", "MEDIANX": "MEDIAN"}[fn], xs)
        if fn == "COUNTROWS":
            if not args:
                raise Unsupported("COUNTROWS with no table")
            n = len(self.table(args[0], ctx).rows)
            return n or None
        if fn in ("RANKX",):
            tv = self.table(args[0], ctx)
            here = self.eval(args[1], ctx)
            scores = [self.eval(args[1], c2) for c2 in self.iterate(tv, ctx)]
            return 1 + sum(1 for s in scores if s is not None and here is not None and less(here, s))
        if fn == "DIVIDE":
            a, b = ev(0), ev(1)
            if b is None or num(b) == 0:
                return ev(2)
            return None if a is None else num(a) / num(b)
        if fn in ("IF", "IF.EAGER"):
            return ev(1) if truth(ev(0)) else ev(2)
        if fn == "SWITCH":
            v = ev(0)
            k = 1
            while k + 1 < len(args):
                if same(v, self.eval(args[k], ctx)) and (v is not None or self.eval(args[k], ctx) is None):
                    return self.eval(args[k + 1], ctx)
                k += 2
            return ev(k) if k < len(args) else None
        if fn in ("AND", "OR"):
            a, b = truth(ev(0)), truth(ev(1))
            return (a and b) if fn == "AND" else (a or b)
        if fn == "NOT":
            return not truth(ev(0))
        if fn in ("TRUE", "FALSE"):
            return fn == "TRUE"
        if fn == "BLANK":
            return None
        if fn == "ISBLANK":
            return ev(0) is None
        if fn == "COALESCE":
            for k in range(len(args)):
                v = ev(k)
                if v is not None:
                    return v
            return None
        if fn in ("IFERROR",):
            try:
                return ev(0)
            except DaxError:
                return ev(1)
        if fn == "ISERROR":
            try:
                ev(0)
                return False
            except DaxError:
                return True
        if fn in ("SELECTEDVALUE", "HASONEVALUE", "HASONEFILTER"):
            a = args[0]
            vals = self.values(a[1] or self.m.tables[self.home(a[2])].name, a[2], ctx).rows
            if fn == "SELECTEDVALUE":
                return vals[0][0] if len(vals) == 1 else ev(1)
            return len(vals) == 1
        if fn in ("ISFILTERED", "ISCROSSFILTERED"):
            a = args[0]
            if a[0] == "col":
                return (key(a[1]), key(a[2])) in ctx.filters
            return any(k[0] == key(a[1]) for k in ctx.filters)
        if fn == "ISINSCOPE":
            return False
        if fn == "RELATED":
            return self.related(args[0], ctx)
        if fn == "LOOKUPVALUE":
            res = args[0]
            t = self.m.tab(res[1])
            hits = range(t.n)
            for k in range(1, len(args) - 1, 2):
                col, want = args[k], self.eval(args[k + 1], ctx)
                vals = self.m.col(col[1], col[2])
                hits = [i for i in hits if same(vals[i], want)]
            out = {self.m.col(t.name, res[2])[i] for i in hits}
            return out.pop() if len(out) == 1 else (ev(len(args) - 1) if len(args) % 2 == 0 else None)
        if fn == "EARLIER":
            raise Unsupported("EARLIER")
        if fn in ("CONTAINSSTRING", "CONTAINSSTRINGEXACT"):
            a, b = _text(ev(0)), _text(ev(1))
            return b.casefold() in a.casefold() if fn == "CONTAINSSTRING" else b in a
        if fn in ("SEARCH", "FIND"):
            a, b = _text(ev(0)), _text(ev(1))
            pos = (b.casefold().find(a.casefold()) if fn == "SEARCH" else b.find(a))
            if pos < 0:
                if len(args) > 3:
                    return ev(3)
                raise DaxError(f"{fn}: text not found")
            return pos + 1
        if fn in ("LEFT", "RIGHT"):
            s, n = _text(ev(0)), int(num(ev(1))) if len(args) > 1 else 1
            return s[:n] if fn == "LEFT" else (s[-n:] if n else "")
        if fn == "MID":
            s = _text(ev(0))
            return s[int(num(ev(1))) - 1:int(num(ev(1))) - 1 + int(num(ev(2)))]
        if fn == "LEN":
            return len(_text(ev(0)))
        if fn in ("UPPER", "LOWER", "TRIM"):
            s = _text(ev(0))
            return s.upper() if fn == "UPPER" else s.lower() if fn == "LOWER" else " ".join(s.split())
        if fn in ("CONCATENATE",):
            return _text(ev(0)) + _text(ev(1))
        if fn == "SUBSTITUTE":
            return _text(ev(0)).replace(_text(ev(1)), _text(ev(2)))
        if fn == "REPT":
            return _text(ev(0)) * int(num(ev(1)))
        if fn == "UNICHAR":
            return chr(int(num(ev(0))))
        if fn == "FORMAT":
            return _format(ev(0), ev(1))
        if fn in ("VALUE",):
            v = ev(0)
            return num(v)
        if fn in ("ABS", "INT", "TRUNC", "SQRT", "EXP", "LN", "LOG10", "SIGN"):
            v = ev(0)
            if v is None:
                return None
            x = num(v)
            return {"ABS": abs, "INT": math.floor, "TRUNC": math.trunc, "SQRT": math.sqrt, "EXP": math.exp,
                    "LN": math.log, "LOG10": math.log10, "SIGN": lambda z: (z > 0) - (z < 0)}[fn](x)
        if fn in ("ROUND", "ROUNDUP", "ROUNDDOWN", "MROUND"):
            v, d = ev(0), int(num(ev(1))) if len(args) > 1 else 0
            if v is None:
                return None
            x = num(v) * 10 ** d
            x = {"ROUND": lambda z: math.floor(z + 0.5) if z >= 0 else -math.floor(-z + 0.5),
                 "ROUNDUP": lambda z: math.ceil(z) if z >= 0 else math.floor(z),
                 "ROUNDDOWN": math.trunc, "MROUND": round}[fn](x)
            return x / 10 ** d
        if fn in ("MOD", "POWER", "QUOTIENT"):
            a, b = num(ev(0)), num(ev(1))
            return a % b if fn == "MOD" else a ** b if fn == "POWER" else a // b
        if fn in ("YEAR", "MONTH", "DAY", "QUARTER", "WEEKDAY", "WEEKNUM", "HOUR", "MINUTE", "SECOND"):
            d = _date(ev(0))
            if d is None:
                return None
            if fn == "WEEKDAY":
                return (d.weekday() + 1) % 7 + 1
            if fn == "WEEKNUM":
                return int(d.strftime("%U")) + 1
            if fn == "QUARTER":
                return (d.month - 1) // 3 + 1
            if fn in ("HOUR", "MINUTE", "SECOND"):
                return getattr(d, fn.lower(), 0)
            return getattr(d, fn.lower())
        if fn == "DATE":
            y, m_, d = int(num(ev(0))), int(num(ev(1))), int(num(ev(2)))
            base = dt.date(y + (m_ - 1) // 12, (m_ - 1) % 12 + 1, 1)
            return base + dt.timedelta(days=d - 1)
        if fn in ("TODAY", "NOW", "UTCTODAY", "UTCNOW"):
            return dt.date.today()
        if fn in ("EOMONTH", "EDATE"):
            d, n = _date(ev(0)), int(num(ev(1)))
            if d is None:
                return None
            x = _shift(dt.date(d.year, d.month, 1) if fn == "EOMONTH" else d, n, "MONTH")
            return (_shift(x, 1, "MONTH") - dt.timedelta(days=1)) if fn == "EOMONTH" else x
        if fn == "DATEDIFF":
            a, b, u = _date(ev(0)), _date(ev(1)), (args[2][1].upper() if len(args) > 2 else "DAY")
            if a is None or b is None:
                return None
            if u == "DAY":
                return (b - a).days
            months = (b.year - a.year) * 12 + b.month - a.month
            return {"MONTH": months, "QUARTER": months // 3, "YEAR": b.year - a.year, "WEEK": (b - a).days // 7}.get(u, (b - a).days)
        if fn in ("STARTOFMONTH", "ENDOFMONTH", "STARTOFYEAR", "ENDOFYEAR", "FIRSTDATE", "LASTDATE"):
            tv = self.table(args[0], ctx)
            ds = sorted(r[0] for r in tv.rows if r[0] is not None)
            if not ds:
                return None
            d = ds[0] if fn in ("STARTOFMONTH", "STARTOFYEAR", "FIRSTDATE") else ds[-1]
            return {"STARTOFMONTH": dt.date(d.year, d.month, 1), "STARTOFYEAR": dt.date(d.year, 1, 1),
                    "ENDOFYEAR": dt.date(d.year, 12, 31),
                    "ENDOFMONTH": _shift(dt.date(d.year, d.month, 1), 1, "MONTH") - dt.timedelta(days=1)}.get(fn, d)
        if fn in ("TOTALYTD", "TOTALQTD", "TOTALMTD"):
            f = {"TOTALYTD": "DATESYTD", "TOTALQTD": "DATESQTD", "TOTALMTD": "DATESMTD"}[fn]
            return self.eval(args[0], self.apply_filters([("call", f, [args[1]])] + list(args[2:]), ctx))
        if fn in ("USERPRINCIPALNAME", "USERNAME", "USEROBJECTID", "CUSTOMDATA"):
            return "made-up.user@example.invalid"
        if fn == "NAMEOF":
            return f"{args[0][1]}[{args[0][2]}]" if args[0][0] == "col" else str(args[0][1])
        if fn in ("ISNUMBER", "ISTEXT", "ISLOGICAL"):
            v = ev(0)
            return isinstance(v, NUMS) and not isinstance(v, bool) if fn == "ISNUMBER" else \
                isinstance(v, str) if fn == "ISTEXT" else isinstance(v, bool)
        if fn in ("CONTAINS",):
            tv = self.table(args[0], ctx)
            return bool(tv.rows)
        if fn in TABLE_FNS or fn in TIME:
            tv = self.table(("call", fn, args), ctx)
            if len(tv.rows) == 1 and len(tv.cols) == 1:
                return tv.rows[0][0]
            if not tv.rows:
                return None
            raise DaxError(f"{fn} gives a table, used as a value")
        raise Unsupported(fn)

    def home(self, col):
        hits = [tk for tk, t in self.m.tables.items() if t.has(col)]
        if len(hits) != 1:
            raise DaxError(f"[{col}]: say which table")
        return hits[0]

    def related(self, a, ctx):
        if a[0] != "col" or not a[1]:
            raise DaxError("RELATED needs a Table[Column]")
        want = key(a[1])
        for tk, i in ctx.rows.items():
            path = self.path(tk, want, ctx)
            if path is None:
                continue
            for r in path:
                fk = self.m.col(r["from"][0], r["from"][1])[i]
                j = self.m.lookup(r).get(jk(fk))
                if j is None:
                    return None
                i = j
            return self.m.col(want, a[2])[i]
        raise DaxError(f"RELATED({a[1]}[{a[2]}]): no relationship from the row's table")

    def path(self, start, end, ctx):
        """Many-to-one relationships from start to end (active ones), or None."""
        todo, seen = [(start, [])], {start}
        while todo:
            t, p = todo.pop(0)
            if t == end:
                return p
            for r in self.m.rels:
                if r["from"][0] == t and self.rel_on(r, ctx) and r["to"][0] not in seen:
                    seen.add(r["to"][0])
                    todo.append((r["to"][0], p + [r]))
        return None


TABLE_FNS = {"FILTER", "ALL", "ALLNOBLANKROW", "REMOVEFILTERS", "ALLSELECTED", "ALLCROSSFILTERED", "VALUES",
             "DISTINCT", "CALCULATETABLE", "RELATEDTABLE", "KEEPFILTERS", "GENERATESERIES", "CALENDAR",
             "CALENDARAUTO", "DATATABLE", "ROW", "SELECTCOLUMNS", "ADDCOLUMNS", "SUMMARIZE", "TOPN", "CROSSJOIN",
             "UNION", "INTERSECT", "EXCEPT", "TREATAS", "SUMMARIZECOLUMNS", "GENERATE", "GENERATEALL",
             "NATURALINNERJOIN", "NATURALLEFTOUTERJOIN"}


def _order_key(v):
    """v1.13.15: TOPN and sorting order numbers, dates and text (blank first), never only numbers."""
    if v is None:
        return (0, 0)
    if isinstance(v, str):
        return (2, v.lower())
    if isinstance(v, (dt.date, dt.datetime)):
        extra = (v.hour * 3600 + v.minute * 60 + v.second) / 86400 if isinstance(v, dt.datetime) else 0
        return (1, v.toordinal() + extra)                # never timestamp(): dates before 1970 fail on Windows
    return (1, float(v))


def aggregate(fn, xs):
    vals = [x for x in xs if x is not None]
    if fn == "COUNTBLANK":
        return sum(1 for x in xs if x is None or x == "") or None
    if fn in ("COUNT", "COUNTA"):
        return len(vals) or None
    if fn in ("DISTINCTCOUNT", "DISTINCTCOUNTNOBLANK"):
        return len(set(vals)) + (1 if fn == "DISTINCTCOUNT" and len(vals) < len(xs) else 0) or None
    if not vals:
        return None
    if fn in ("MIN", "MAX"):
        best = vals[0]
        for v in vals[1:]:
            if (less(v, best) if fn == "MIN" else less(best, v)):
                best = v
        return best
    nums = [num(v) for v in vals]
    if fn == "SUM":
        return sum(nums)
    if fn == "AVERAGE":
        return sum(nums) / len(nums)
    if fn == "MEDIAN":
        s = sorted(nums)
        h = len(s) // 2
        return s[h] if len(s) % 2 else (s[h - 1] + s[h]) / 2
    if fn == "PRODUCT":
        out = 1
        for v in nums:
            out *= v
        return out
    raise Unsupported(fn)


def _text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _date(v):
    if v is None or isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        try:
            return dt.date.fromisoformat(v[:10])
        except ValueError:
            raise DaxError(f"can't read {v!r} as a date")
    if isinstance(v, NUMS):
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(v))
    raise DaxError(f"can't read {v!r} as a date")


def _format(v, fmt):
    if v is None:
        return ""
    if isinstance(v, dt.date):
        f = str(fmt or "")
        names = {"MMMM": "%B", "MMM": "%b", "yyyy": "%Y", "YYYY": "%Y", "mmmm": "%B", "mmm": "%b"}
        for k, x in names.items():
            f = f.replace(k, x)
        return v.strftime(f) if "%" in f else v.isoformat()
    if isinstance(v, NUMS) and fmt and "%" in str(fmt):
        return f"{num(v) * 100:.1f}%"
    return _text(v)


# ---------------------------------------------------------------- the API
def table_values(c, g, t, made):
    """{column: [values]} of a DAX table, worked out from its DAX over the made-up values so far."""
    from .synthgen import dax_tables
    expr = (c["tables"].get(t) or {}).get("expression") or ""
    waiting = [x for x in dax_tables(c, expr) if x != t and not made.get(x)
               and not (c["tables"].get(x) or {}).get("source") == "calculated"]
    if waiting:                                      # its source tables aren't made yet: later
        raise Unsupported(f"{t} reads {', '.join(waiting)}, not made yet")
    m = Model(c, dict(g, slice=g.get("slice") or {}), made)
    tab = m.tab(t)
    return {tab.names.get(k, k): v for k, v in tab.data.items()}


SELECTORS = re.compile(r"\b(SELECTEDVALUE|HASONEVALUE|HASONEFILTER|ISFILTERED|ISINSCOPE|VALUES|MAX|MIN)\s*\(\s*"
                       r"('(?:[^']|'')+'|[A-Za-z_][\w.]*)\s*\[([^\]]+)\]", re.I)


TIME_LIMIT = "the time limit was reached before it was checked"


def run(c, g, values, names, deadline=None):
    """[{measure, status, value, why, when}] for the measures named: status "value", "blank", "error" or "not checked".
    A measure blank at the grand total is tried again with one value picked on a column it selects on (a year, a
    header), the way a report shows it."""
    m = Model(c, g, values)
    eng = Engine(m)
    out = []
    for name in names:
        hit = m.measures.get(key(name))
        res = {"measure": name}
        if not hit:
            out.append(dict(res, status="error", why="the measure isn't in the made-up model"))
            continue
        if deadline is not None and time.monotonic() > deadline:      # v1.13.7: hard limit, the rest listed
            out.append(dict(res, status="not checked", why=TIME_LIMIT, seconds=0.0))
            continue
        t0 = time.perf_counter()
        try:
            v = eng.measure(hit[1], Ctx())
            capped = False
            if v is None or (isinstance(v, float) and math.isnan(v)):
                tried = _with_selection(m, eng, hit[1], deadline)
                if tried and tried[0] is CAP:
                    capped = tried[1]
                elif tried:
                    v, res["when"] = tried
            if (v is None or (isinstance(v, float) and math.isnan(v))) and capped:
                out.append(dict(res, status="blank", why=capped, limit=True))
            elif v is None or (isinstance(v, float) and math.isnan(v)):
                out.append(dict(res, status="blank", why=why_blank(c, g, values, hit[1])))
            else:
                out.append(dict(res, status="value", value=_text(v) if not isinstance(v, NUMS) else v))
        except Unsupported as e:
            out.append(dict(res, status="not checked", why=f"uses {e}, which this check doesn't cover"))
        except (DaxError, ZeroDivisionError, TypeError, ValueError, KeyError, IndexError, OverflowError,
                RecursionError) as e:
            out.append(dict(res, status="error", why=str(e) or type(e).__name__))
        out[-1]["seconds"] = round(time.perf_counter() - t0, 3)     # v1.13.6: per measure (slice check)
    return out


def _measure_texts(m, expr, seen=None):
    seen = seen if seen is not None else set()
    texts = [expr]
    for _, name in tmdl.references(expr)[0]:
        k = key(name)
        if k in m.measures and k not in seen:
            seen.add(k)
            texts += _measure_texts(m, m.measures[k][1], seen)
    return texts


def _blank(v):
    return v is None or (isinstance(v, float) and math.isnan(v))


def _selectors(m, expr):
    """[(table key, column key, [values])] a measure (or one it calls) selects on, in the order it names them."""
    out, seen = [], set()
    for text in _measure_texts(m, expr):
        for mm in SELECTORS.finditer(tmdl.strip_dax(text)[0]):
            tk, ck = key(tmdl.unquote(mm.group(2))), key(mm.group(3))
            if (tk, ck) in seen or tk not in m.tables:
                continue
            seen.add((tk, ck))
            try:
                vals = list(dict.fromkeys(m.col(tk, ck)))
            except (DaxError, Unsupported):
                continue
            vals = sorted((x for x in vals if x is not None), key=lambda x: (str(type(x)), x), reverse=True)
            out.append((tk, ck, vals))
    return out


COMBO_MAX_VALUES = 12           # v1.13.6: only toggles, slicers and headers (few values) are picked together
COMBO_MAX_TRIES = 3000          # v1.13.7: the cap on selection combinations per measure; reaching it is said
CAP = object()


def _with_selection(m, eng, expr, deadline=None):
    """(value, "when T[C] is v") with one value picked on a column the measure (or one it calls) selects on; then
    (v1.13.6) one value on each of 2 or 3 such columns together, columns with 12 values or fewer: a measure that needs
    two toggles picked at once."""
    import itertools
    sels = _selectors(m, expr)
    name = lambda tk, ck: f"{m.tables[tk].name}[{m.tables[tk].names.get(ck, ck)}]"     # noqa: E731
    for tk, ck, vals in sels:
        for v in vals[:60]:
            r = eng.measure(expr, Ctx(filters={(tk, ck): {v}}))
            if not _blank(r):
                return r, f"{name(tk, ck)} is {_text(v)}"
    few = [s for s in sels if 0 < len(s[2]) <= COMBO_MAX_VALUES]
    tries = 0
    total = sum(math.prod(len(s[2]) for s in group) for n in (2, 3) for group in itertools.combinations(few, n))
    for n in (2, 3):
        for group in itertools.combinations(few, n):
            for picks in itertools.product(*(s[2] for s in group)):
                tries += 1
                if tries > COMBO_MAX_TRIES or (deadline is not None and time.monotonic() > deadline):
                    why = (f"no value in the first {COMBO_MAX_TRIES:,} selection combinations (the cap); "
                           if tries > COMBO_MAX_TRIES else "the time limit was reached while trying selections; ")
                    return CAP, why + f"{total - tries + 1:,} combinations left untried"
                ctx = Ctx(filters={(s[0], s[1]): {v} for s, v in zip(group, picks)})
                r = eng.measure(expr, ctx)
                if not _blank(r):
                    return r, " and ".join(f"{name(s[0], s[1])} is {_text(v)}" for s, v in zip(group, picks))
    return None


UNKNOWN_CAUSE = "cause couldn't be determined"       # v1.13.7: honest, never a default guess


def why_blank(c, g, values, expr):
    """A plain reason a measure is blank on the made-up rows, only when one can be shown from the rows: a filter value
    missing from its column, or a table it reads with no rows. Otherwise (v1.13.7) UNKNOWN_CAUSE, never a guess."""
    from . import synthvalues as SV
    lits, _ = SV.filter_literals(c, [("m", expr)], list(g.get("slice") or c["tables"]))
    from . import synthgen as G
    for (t, col), e in lits.items():                 # v1.13.11: the row a lookup adds itself ("Others") on purpose
        tb = c["tables"].get(t) or {}
        extra = {str(x).casefold(): x for x in (G.extra_rows(c, t) if tb.get("source") == "calculated" else [])}
        hit = next((extra[str(v).casefold()] for v in e["values"] if str(v).casefold() in extra), None)
        if hit is not None:
            return (f"it picks {hit!r}, the row {t} adds itself, which no row of the table it is built from has: "
                    "blank in the real model too")
    for (t, col), e in lits.items():
        have = set((values.get(t) or {}).get(col) or [])
        miss = [v for v in e["values"] if v not in have]
        if have and miss and not all(SV.extreme(v, have) for v in miss):
            return f"{t}[{col}] has no row with {', '.join(map(str, miss[:3]))}"
        far = [th for _, th in e["nums"] if SV.extreme(th, list(have))]
        if far:                                      # v1.13.7: a limit left unmet on purpose
            return (f"it compares {t}[{col}] with {far[0]:,}, far outside the column's made-up values; left unmet so "
                    f"other measures on {t}[{col}] keep realistic values")
    code = tmdl.strip_dax(expr or "")[0]
    for t, cols in values.items():
        if not any(cols.values()) and re.search(r"(?<![\w\[])(?:'" + re.escape(t.replace("'", "''")) + r"'|"
                                                 + re.escape(t) + r")(?![\w])", code):
            return f"{t} has no rows in the made-up data"
    return left_column(c, code) or UNKNOWN_CAUSE


def left_column(c, code):
    """The column beside a date, left as is, that a formula reads (v1.13.18), or None: it holds plain values, so a
    measure comparing it with a year or a month finds no row."""
    from . import synthdates as SD

    def reads(t, x):
        return re.search(r"(?:'" + re.escape(t.replace("'", "''")) + r"'|(?<![\w'])" + re.escape(t) + r")\s*\["
                         + re.escape(x) + r"\]", code)
    for r in SD.open_rows(c):
        if r["choice"] == SD.LEAVE and reads(r["table"], r["column"]):
            return (f"it reads {r['field']}, left as is (plain made-up values, not from the date): pick what it "
                    "holds in the approval window")
    for t, xs in ((c.get("dateChoices") or {}).get("unreadIn") or {}).items():
        for x in xs:                                     # v1.13.21: not asked, as nothing shows or groups by it
            if reads(t, x):
                return (f"it reads {t}[{x}], left as is (plain made-up values, not from the date); the window doesn't "
                        "ask about it, as nothing shows, groups, sorts or joins by it")
    return None
