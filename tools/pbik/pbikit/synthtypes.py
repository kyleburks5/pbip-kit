"""v1.13.19: the type rule, read from the formula's own structure: "an untyped column takes the type of the column or
value it comes from".

The script's formula is parsed (daxeval.parse) and walked: a scalar has the type of the column it reads, the value it
writes, or what its function returns; a table expression has the columns (in order) and types of what it is built
from (SELECTCOLUMNS, ADDCOLUMNS, SUMMARIZE, SUMMARIZECOLUMNS, GENERATE / GENERATEALL, CROSSJOIN, UNION, FILTER, TOPN,
DATATABLE, ROW, a table constructor, VALUES / DISTINCT of a column, a named step). Nothing is read from a name.

    scalar_type(model, expr, home)        the type a DAX expression returns, or None
    table_types(model, expr)              {output column (case kept): type or None}, in order, or None

`model` is a tmdl.Model-like object: model.tables[name].columns[name].data_type. A type that can't be told is None
(the caller stops and names the column, as before).

v1.13.20: DAX's own result types (the DAX operator tables): a whole number with a fixed decimal gives a fixed decimal,
with a decimal number a decimal number; fixed decimal x decimal number stays fixed decimal, fixed decimal + decimal
number is a decimal number; division gives a decimal number unless a fixed decimal is divided by a whole number. MOD,
MAX, MIN and the like take the type their arguments share. A branch (IF, SWITCH, COALESCE, a UNION's parts, an
alternate result) that can't be typed makes the whole thing untyped: the column stops, named (BLANK () says nothing).
"""
import re

from . import tmdl

NUM = {"int64", "double", "decimal"}
TYPE_WORDS = {"INTEGER": "int64", "STRING": "string", "DOUBLE": "double", "CURRENCY": "decimal",
              "DATETIME": "dateTime", "BOOLEAN": "boolean"}
INT_FN = {"YEAR", "MONTH", "DAY", "QUARTER", "WEEKDAY", "WEEKNUM", "HOUR", "MINUTE", "SECOND", "INT",
          "COUNTROWS", "COUNT", "COUNTA", "COUNTBLANK", "COUNTX", "COUNTAX", "DISTINCTCOUNT", "DISTINCTCOUNTNOBLANK",
          "DATEDIFF", "LEN", "RANKX", "ROWNUMBER", "RANK", "FIND", "SEARCH", "ISOWEEKNUM", "UNICODE", "SIGN",
          "CODE", "EVEN", "ODD", "FACT", "QUOTIENT", "BITAND", "BITOR", "BITXOR", "BITLSHIFT", "BITRSHIFT"}
DATE_FN = {"DATE", "EOMONTH", "EDATE", "TODAY", "NOW", "DATEVALUE", "TIME", "TIMEVALUE", "UTCNOW", "UTCTODAY",
           "STARTOFMONTH", "ENDOFMONTH", "STARTOFQUARTER", "ENDOFQUARTER", "STARTOFYEAR", "ENDOFYEAR",
           "FIRSTDATE", "LASTDATE"}
TEXT_FN = {"FORMAT", "CONCATENATE", "CONCATENATEX", "LEFT", "RIGHT", "MID", "UPPER", "LOWER", "TRIM", "SUBSTITUTE",
           "REPLACE", "COMBINEVALUES", "UNICHAR", "REPT", "FIXED", "NAMEOF", "SELECTEDMEASURENAME", "USERNAME",
           "USERPRINCIPALNAME", "PATH", "PATHITEM", "PATHITEMREVERSE", "EXACT_TEXT", "TOCSV", "TOJSON", "BLANKTEXT"}
BOOL_FN = {"ISBLANK", "ISERROR", "ISNUMBER", "ISTEXT", "ISLOGICAL", "ISNONTEXT", "ISEVEN", "ISODD", "AND", "OR",
           "NOT", "CONTAINSSTRING", "CONTAINSSTRINGEXACT", "HASONEVALUE", "HASONEFILTER", "ISFILTERED", "ISCROSSFILTERED",
           "ISINSCOPE", "CONTAINS", "CONTAINSROW", "EXACT", "ISEMPTY", "PATHCONTAINS", "ISSELECTEDMEASURE",
           "ISONORAFTER", "ISSUBTOTAL"}
DOUBLE_FN = {"AVERAGE", "AVERAGEA", "AVERAGEX", "SQRT", "POWER", "LN", "LOG", "LOG10", "EXP", "MEDIAN",
             "MEDIANX", "PERCENTILE.INC", "PERCENTILE.EXC", "PERCENTILEX.INC", "PERCENTILEX.EXC", "STDEV.S", "STDEV.P",
             "STDEVX.S", "STDEVX.P", "VAR.S", "VAR.P", "VARX.S", "VARX.P", "VALUE", "PI", "RAND", "RANDBETWEEN_D",
             "GEOMEAN", "GEOMEANX", "YEARFRAC", "DEGREES", "RADIANS", "SIN", "COS", "TAN", "ATAN"}
SAME_FN = {"SUM", "MINA", "MAXA", "ABS", "ROUND", "ROUNDUP", "ROUNDDOWN", "MROUND", "CEILING", "FLOOR",
           "ISO.CEILING"}                     # the type of their first argument (a number column, a number)
SHARED_FN = {"MIN", "MAX", "MOD"}             # v1.13.20: the type their arguments share (DAX's widening)
ITER_SAME = {"SUMX", "MINX", "MAXX", "FIRSTNONBLANKVALUE", "LASTNONBLANKVALUE"}   # the type of their expression
BRANCH = {"IF", "IF.EAGER", "SWITCH", "COALESCE", "IFERROR"}
PASS_FIRST = {"CALCULATE", "RELATED", "KEEPFILTERS", "EARLIER", "EARLIEST", "FIRSTNONBLANK", "LASTNONBLANK"}
BLANK_T = "blank"                             # v1.13.20: BLANK (): no type of its own, never "can't be told"
SAME_TABLE = {"FILTER", "CALCULATETABLE", "TOPN", "DISTINCT", "VALUES", "ALL", "ALLNOBLANKROW", "ALLSELECTED",
              "ALLEXCEPT", "KEEPFILTERS", "SAMPLE", "RELATEDTABLE", "ORDERBY", "INDEX", "OFFSET", "WINDOW",
              "EXCEPT", "INTERSECT", "TREATAS_SAME"}


class _Env:
    """Named steps (VAR) and the row columns in scope: {name: type} for scalars, {name: schema} for tables."""

    def __init__(self, model, home=None, row=None, vars_=None):
        self.model, self.home, self.row, self.vars = model, home, dict(row or {}), dict(vars_ or {})

    def with_row(self, schema):
        r = dict(self.row)
        r.update({k.casefold(): v for k, v in (schema or {}).items()})
        return _Env(self.model, self.home, r, self.vars)

    def with_vars(self, extra):
        v = dict(self.vars)
        v.update(extra)
        return _Env(self.model, self.home, self.row, v)


def _col_type(model, table, name):
    t = model.tables.get(table) if table else None
    c = t.columns.get(name) if t else None
    return c.data_type if c else None


def widen(types):
    """One type for values that must share a column (UNION, branches): equal types, or numbers (whole and fixed
    decimal give fixed decimal, any double gives double). None when they can't share one, or (v1.13.20) when any
    of them can't be told; a BLANK () says nothing (all BLANK: BLANK_T)."""
    types = list(types)
    if any(t is None for t in types):
        return None
    ts = {t for t in types if t != BLANK_T}
    if not ts:
        return BLANK_T if types else None
    if len(ts) == 1:
        return ts.pop()
    if ts <= NUM:
        return "double" if "double" in ts else "decimal"
    return None


def _num_op(op, a, b):
    """DAX's operator tables for two number types (whole int64, fixed decimal, decimal number double)."""
    if op == "/":
        return "decimal" if (a, b) == ("decimal", "int64") else "double"
    if op == "*" and "decimal" in (a, b):
        return "decimal"
    if a == b:
        return a
    if "double" in (a, b):
        return "double"
    return "decimal"


def _arith(op, a, b):
    if op == "&":
        return "string"
    if op in ("=", "==", "<>", "<", ">", "<=", ">=", "&&", "||", "IN"):
        return "boolean"
    if a is None or b is None:
        return None
    if a == BLANK_T or b == BLANK_T:                 # BLANK () takes the other side's type
        o = b if a == BLANK_T else a
        return ("int64" if o in (BLANK_T, "boolean") else o) if op != "/" else "double"
    a, b = ("int64" if x == "boolean" else x for x in (a, b))
    if op == "/":
        return _num_op("/", a, b) if {a, b} <= NUM else None
    if op in ("+", "-") and "dateTime" in (a, b):
        return "dateTime" if {a, b} <= NUM | {"dateTime"} and not (a == b == "dateTime") else (
            "double" if a == b == "dateTime" and op == "-" else None)
    if op in ("+", "-", "*", "^"):
        if not {a, b} <= NUM:
            return None
        return "double" if op == "^" else _num_op(op, a, b)
    return None


def scalar(node, env):
    """The type a parsed DAX scalar returns, or None."""
    if not isinstance(node, tuple) or not node:
        return None
    k = node[0]
    if k == "num":
        return "int64" if isinstance(node[1], int) else "double"
    if k == "str":
        return "string"
    if k == "bool":
        return "boolean"
    if k == "col":
        t, x = node[1], node[2]
        if t:
            return _col_type(env.model, t, x)
        if x.casefold() in env.row:
            return env.row[x.casefold()]
        return _col_type(env.model, env.home, x)
    if k == "name":
        v = env.vars.get(node[1].casefold())
        return v if isinstance(v, str) else None
    if k == "neg":
        return scalar(node[1], env)
    if k == "not":
        return "boolean"
    if k == "in":
        return "boolean"
    if k == "bin":
        return _arith(node[1], scalar(node[2], env), scalar(node[3], env))
    if k == "var":
        return scalar(node[2], _bind(node[1], env))
    if k == "call":
        return _call_scalar(node[1], node[2], env)
    return None


def _bind(defs, env):
    out = env
    for name, ex in defs:
        sch = table(ex, out)
        out = out.with_vars({name.casefold(): sch if sch is not None else scalar(ex, out)})
    return out


def _call_scalar(fn, args, env):
    if fn in INT_FN:
        return "int64"
    if fn in DATE_FN:
        return "dateTime"
    if fn in TEXT_FN:
        return "string"
    if fn in BOOL_FN:
        return "boolean"
    if fn in DOUBLE_FN:
        return "double"
    if fn in ("BLANK",):
        return BLANK_T
    if fn in ("TRUE", "FALSE"):
        return "boolean"
    if fn in SAME_FN and args:
        t = scalar(args[0], env)
        return t if t in NUM | {"dateTime", "string"} else None
    if fn in SHARED_FN and args:                     # v1.13.20: MIN / MAX of two values, MOD
        if len(args) == 1:
            t = scalar(args[0], env)
            return t if t in NUM | {"dateTime", "string", "boolean"} else None
        return widen(scalar(a, env) for a in args[:2])
    if fn == "TRUNC" and args:                       # whole number unless it keeps digits
        if len(args) == 1 or (args[1][0] == "num" and args[1][1] == 0):
            return "int64"
        t = scalar(args[0], env)
        return t if t in NUM else None
    if fn == "CURRENCY":
        return "decimal"
    if fn == "DIVIDE" and len(args) >= 2:            # like "/", and the alternate result shares the column
        q = _arith("/", scalar(args[0], env), scalar(args[1], env))
        return widen([q, scalar(args[2], env)]) if len(args) > 2 and q else q
    if fn == "SELECTEDVALUE" and args:               # the column's type, shared with the alternate result
        return widen(scalar(a, env) for a in args[:2])
    if fn == "LOOKUPVALUE" and args:
        alt = [args[-1]] if len(args) % 2 == 0 else []
        return widen(scalar(a, env) for a in [args[0]] + alt)
    if fn in ITER_SAME and len(args) >= 2:
        return scalar(args[1], env.with_row(table(args[0], env)))
    if fn in PASS_FIRST and args:
        return scalar(args[0], env)
    if fn in BRANCH:
        if fn in ("IF", "IF.EAGER"):
            res = args[1:3]
        elif fn == "SWITCH":
            res = [args[i] for i in range(2, len(args), 2)] + ([args[-1]] if len(args) > 3 and len(args) % 2 == 0
                                                                else [])
        else:
            res = args
        return widen(scalar(a, env) for a in res)      # v1.13.20: any untyped branch: untyped
    if fn == "CONVERT" and len(args) == 2 and args[1][0] == "name":
        return TYPE_WORDS.get(args[1][1].upper())
    return None


def _schema_of_table(model, name):
    t = model.tables.get(name)
    if t is None:
        return None
    return {x: c.data_type for x, c in t.columns.items()}


def _named_pairs(args, env, start):
    out = {}
    k = start
    while k + 1 < len(args):
        a = args[k]
        if a and a[0] == "str":
            out[a[1]] = scalar(args[k + 1], env)
            k += 2
        else:
            k += 1
    return out


def _cols_of(node, env):
    """A column reference as a one-column schema (its own name), or None."""
    if node and node[0] == "col":
        t = node[1]
        x = node[2]
        return {x: scalar(node, env)} if t or x.casefold() in env.row or env.home else None
    return None


def _merge(*schemas):
    out = {}
    for s in schemas:
        for k, v in (s or {}).items():
            if k.casefold() not in {x.casefold() for x in out}:
                out[k] = v
    return out


def table(node, env):
    """{column: type} (in order) of a parsed DAX table expression, or None when it isn't one the rule reads."""
    if not isinstance(node, tuple) or not node:
        return None
    k = node[0]
    if k == "table":
        return _schema_of_table(env.model, node[1])
    if k == "name":
        v = env.vars.get(node[1].casefold())
        if isinstance(v, dict):
            return v
        return _schema_of_table(env.model, node[1])
    if k == "var":
        return table(node[2], _bind(node[1], env))
    if k == "ctor":
        rows = node[1]
        if not rows:
            return {}
        width = max(len(r) for r in rows)
        names = ["Value"] if width == 1 else [f"Value{i}" for i in range(1, width + 1)]
        return {names[i]: widen(scalar(r[i], env) for r in rows if i < len(r)) for i in range(width)}
    if k != "call":
        return None
    fn, args = node[1], node[2]
    if fn in ("SELECTCOLUMNS", "ADDCOLUMNS") and args:
        base = table(args[0], env) or {}
        new = _named_pairs(args, env.with_row(base), 1)
        if fn == "ADDCOLUMNS":
            return _merge(base, new)
        out = {}
        for i in range(1, len(args) - 1, 2):
            if args[i] and args[i][0] == "str":
                out[args[i][1]] = new.get(args[i][1])
        return out
    if fn == "SUMMARIZE" and args:
        base = table(args[0], env) or {}
        out, inner = {}, env.with_row(base)
        k_ = 1
        while k_ < len(args):
            a = args[k_]
            if a and a[0] == "str" and k_ + 1 < len(args):
                out[a[1]] = scalar(args[k_ + 1], inner)
                k_ += 2
                continue
            c = _cols_of(a, inner)
            if c:
                out.update(c)
            k_ += 1
        return out
    if fn == "SUMMARIZECOLUMNS":
        out = {}
        k_ = 0
        while k_ < len(args):
            a = args[k_]
            if a and a[0] == "str" and k_ + 1 < len(args):
                out[a[1]] = scalar(args[k_ + 1], env)
                k_ += 2
                continue
            if a and a[0] == "col":
                out.update(_cols_of(a, env) or {})
            k_ += 1                                       # a filter table adds no column
        return out
    if fn in ("GENERATE", "GENERATEALL") and len(args) >= 2:
        a = table(args[0], env) or {}
        b = table(args[1], env.with_row(a)) or {}
        return _merge(a, b)
    if fn in ("CROSSJOIN", "NATURALINNERJOIN", "NATURALLEFTOUTERJOIN"):
        return _merge(*(table(a, env) or {} for a in args))
    if fn in ("UNION",):
        parts = [table(a, env) or {} for a in args]
        if not parts:
            return None
        first = list(parts[0])
        out = {}
        for i, name in enumerate(first):
            out[name] = widen([list(p.values())[i] if i < len(p) else None for p in parts])
        return out
    if fn == "DATATABLE":
        out = {}
        for i in range(0, len(args) - 1, 2):
            a, b = args[i], args[i + 1]
            if a and a[0] == "str" and b and b[0] == "name":
                out[a[1]] = TYPE_WORDS.get(b[1].upper())
        return out
    if fn == "ROW":
        return _named_pairs(args, env, 0)
    if fn in ("VALUES", "DISTINCT", "ALL", "ALLNOBLANKROW", "ALLSELECTED") and args and args[0][0] == "col":
        return _merge(*(_cols_of(a, env) or {} for a in args))
    if fn == "TREATAS" and len(args) >= 2:
        src = list((table(args[0], env) or {}).values())
        return {a[2]: (src[i] if i < len(src) else scalar(a, env)) for i, a in enumerate(args[1:]) if a[0] == "col"}
    if fn == "TOPN" and len(args) >= 2:
        return table(args[1], env)
    if fn in ("CALENDAR", "CALENDARAUTO"):
        return {"Date": "dateTime"}
    if fn == "GENERATESERIES" and args:
        return {"Value": widen(scalar(a, env) for a in args[:3])}
    if fn in SAME_TABLE and args:
        return table(args[0], env)
    return None


def _parse(expr):
    from . import daxeval as DE
    try:
        return DE.parse(expr or "")
    except Exception:                                    # noqa: BLE001  not read: the caller's older rules decide
        return None


def _told(t):
    return None if t == BLANK_T else t


def parses(expr):
    """v1.13.20: True when the formula reads as DAX: the rule above then decides alone (no guess after it)."""
    return _parse(expr) is not None


def scalar_type(model, expr, home=None):
    node = _parse(expr)
    return _told(scalar(node, _Env(model, home))) if node is not None else None


def table_types(model, expr):
    node = _parse(expr)
    sch = table(node, _Env(model)) if node is not None else None
    return None if sch is None else {k: _told(v) for k, v in sch.items()}


def output_type(model, t, col):
    """The type of DAX table t's column col from its formula: by the output name its sourceColumn gives ([Name]), or
    a carried column (Table[Column]) by that column. None when the formula doesn't tell."""
    return output_type_told(model, t, col)[1]


def output_type_told(model, t, col):
    """(found, type): found is True when the formula's structure names the column (its type, or None: it truly can't
    be told, v1.13.20), False when the rule can't follow the formula (the caller's older rules may)."""
    expr = t.partitions[0][1] if t.partitions else ""
    src = (col.source_column or col.name).strip()
    m = re.fullmatch(r"('(?:[^']|'')+'|[^\[\]]+?)\s*\[([^\]]+)\]", src)
    if m and m.group(1).strip():
        typ = _col_type(model, tmdl.unquote(m.group(1).strip()), m.group(2))
        if typ:
            return True, typ
    name = m.group(2) if m else (src[1:-1] if src.startswith("[") and src.endswith("]") else src)
    sch = table_types(model, expr)
    if not sch:
        return False, None
    for k, v in sch.items():
        if k.casefold() == name.casefold():
            return True, v
    return False, None
