"""v1.13.20: which columns something reads, resolved the way DAX resolves them. Name-free: references only.

A column is read when a measure, a calculated column, a DAX table, a calculation item, a format formula or detail-rows
formula (any DAX property), a sort-by, a group-by, a hierarchy level, a relationship or a visual names it, directly or
through a DAX table that copies it.

- A qualified reference (T[C]) reads T[C].
- An unqualified reference ([C]) is resolved as DAX does: a column of a row context in scope (the iterated table of
  FILTER, SUMX, ADDCOLUMNS, ...; the calculated column's own table; a variable holding a table), else the measure of
  that name. A reference that can't be resolved (no row context has it and no measure has its name, a row context whose
  columns can't be told, a formula that doesn't parse) counts every column of that name as read: ask rather than skip.
- A DAX table's column that is read reads the column it copies (its lineage: Table[Column] in its sourceColumn, or the
  column of that name in the formula's own result), through any number of copies. A column whose lineage can't be
  told reads every column of its name in the tables the formula names.

    reads(c, used)      {(table, column)}: `used` [(table or None, name)] the layout's visuals name
    grouped(c, used)    v1.13.21: of those, the columns whose values are shown, grouped, sorted by or joined on: a
                        visual, a sort-by, a group-by, a hierarchy level, a relationship, or a formula that groups by
                        them (GROUPS below), directly or through a DAX table's copy or a calculated column that is
                        itself one. A column formulas only add up, count or compare with a value isn't. One a formula
                        sets equal to another table's column that is itself shown or grouped (Days[Year] = MAX (
                        Years[Year] ), the slicer's, also through a variable or a measure) is a key. A formula that
                        can't be parsed counts every column it names: ask rather than skip.
"""
import re

from . import names as N, tmdl

NO_ROW_FN = {"CALCULATE", "CALCULATETABLE", "KEEPFILTERS", "REMOVEFILTERS", "USERELATIONSHIP", "CROSSFILTER", "ALL",
             "ALLEXCEPT", "ALLSELECTED", "ALLNOBLANKROW", "TREATAS", "VALUES", "DISTINCT", "SELECTEDVALUE",
             "ISFILTERED", "ISCROSSFILTERED", "HASONEVALUE", "HASONEFILTER", "FILTERS", "ISINSCOPE", "NAMEOF"}
SAME_TABLE = {"FILTER", "CALCULATETABLE", "KEEPFILTERS", "DISTINCT", "VALUES", "ALL", "ALLNOBLANKROW", "ALLSELECTED",
              "ALLEXCEPT", "SAMPLE", "RELATEDTABLE", "ORDERBY", "INDEX", "OFFSET", "WINDOW", "EXCEPT", "INTERSECT",
              "REMOVEFILTERS", "ADDMISSINGITEMS", "SUBSTITUTEWITHINDEX"}
COMPARES = {"EXCEPT", "INTERSECT", "TOCSV", "TOJSON", "EVALUATEANDLOG", "CONTAINSROW"}   # every column's value counts
JOINS = {"NATURALINNERJOIN", "NATURALLEFTOUTERJOIN"}                                    # the common columns count
GROUPS = {"SUMMARIZE", "SUMMARIZECOLUMNS", "GROUPBY", "VALUES", "DISTINCT", "SELECTEDVALUE", "HASONEVALUE",
          "HASONEFILTER", "ISINSCOPE", "NAMEOF", "TREATAS", "LOOKUPVALUE", "ORDERBY", "PARTITIONBY", "MATCHBY",
          "ROLLUP", "ROLLUPGROUP", "ROLLUPADDISSUBTOTAL", "ROLLUPISSUBTOTAL"}     # the columns they are given directly
_REF = re.compile(r"('(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[((?:[^\]]|\]\])+)\]")


class _Env:
    def __init__(self, rows=(), vars_=None, unknown=False):
        self.rows, self.vars, self.unknown = list(rows), dict(vars_ or {}), unknown

    def with_rows(self, schemas):
        rows, unknown = list(self.rows), self.unknown
        for s in schemas:
            if s is None:
                unknown = True
            else:
                rows.append(s)
        return _Env(rows, self.vars, unknown)

    def with_var(self, name, value):
        v = dict(self.vars)
        v[name.casefold()] = value
        return _Env(self.rows, v, self.unknown)


class Reader:
    def __init__(self, c):
        self.c, self.tables = c, c["tables"]
        self.read, self.unresolved = set(), 0
        self.groups = set()                               # v1.13.21: read as a group, a sort or a key (GROUPS)
        self.measures = {m.casefold() for tb in self.tables.values() for m in (tb.get("measures") or {})}
        self._lineage = {}
        self.links, self._asking, self._behind = [], False, {}   # links: (columns set equal to, the columns behind it)

    # ---------------------------------------------------------------- names
    def table_of(self, name):
        return N.find(self.tables, name or "")

    def column_of(self, t, x):
        return N.find(self.tables[t]["columns"], x) if t in self.tables else None

    def add(self, t, x):
        tt = self.table_of(t)
        xx = self.column_of(tt, x) if tt else None
        if xx:
            self.read.add((tt, xx))

    def everywhere(self, x):
        """An unresolvable [x]: every column of that name counts as read."""
        self.unresolved += 1
        for t, tb in self.tables.items():
            xx = N.find(tb["columns"], x)
            if xx:
                self.read.add((t, xx))

    def own(self, t):
        """A model table's schema: {name: (name, {(table, column)})}."""
        return {x.casefold(): (x, {(t, x)}) for x in self.tables[t]["columns"]}

    # ---------------------------------------------------------------- table expressions: their columns and lineage
    def schema(self, node, env):
        """{name: (name, lineage set)} of a table expression, or None when it isn't one the reader can follow."""
        if not isinstance(node, tuple) or not node:
            return None
        k = node[0]
        if k == "table":
            t = self.table_of(node[1])
            return self.own(t) if t else None
        if k == "name":
            v = env.vars.get(node[1].casefold())
            if isinstance(v, dict):
                return v
            t = self.table_of(node[1])
            return self.own(t) if t and v is None else None
        if k == "var":
            return self.schema(node[2], self._bind(node[1], env, walk=False))
        if k == "ctor":
            width = max((len(r) for r in node[1]), default=1)
            names = ["Value"] if width == 1 else [f"Value{i}" for i in range(1, width + 1)]
            return {n.casefold(): (n, set()) for n in names}
        if k != "call":
            return None
        fn, args = node[1], node[2]
        if fn in ("SELECTCOLUMNS", "ADDCOLUMNS", "SUMMARIZE", "GROUPBY") and args:
            base = self.schema(args[0], env)
            inner = env.with_rows([base])
            out = dict(base or {}) if fn == "ADDCOLUMNS" else {}
            i = 1
            while i < len(args):
                a = args[i]
                if a and a[0] == "str" and i + 1 < len(args):
                    out[a[1].casefold()] = (a[1], self.lineage_of(args[i + 1], inner))
                    i += 2
                    continue
                if a and a[0] == "col":
                    out[a[2].casefold()] = (a[2], self.lineage_of(a, inner))
                i += 1
            return out if base is not None or fn != "ADDCOLUMNS" else None
        if fn == "SUMMARIZECOLUMNS":
            out, i = {}, 0
            while i < len(args):
                a = args[i]
                if a and a[0] == "str" and i + 1 < len(args):
                    out[a[1].casefold()] = (a[1], set())
                    i += 2
                    continue
                if a and a[0] == "col":
                    out[a[2].casefold()] = (a[2], self.lineage_of(a, env))
                i += 1
            return out
        if fn == "ROW" or fn == "DATATABLE":
            return {a[1].casefold(): (a[1], set()) for i, a in enumerate(args) if i % 2 == 0 and a and a[0] == "str"}
        if fn in ("GENERATE", "GENERATEALL", "CROSSJOIN") + tuple(JOINS):
            parts, inner = [], env
            for a in args:
                s = self.schema(a, inner)
                if s is None:
                    return None
                parts.append(s)
                inner = inner.with_rows([s])
            out = {}
            for s in parts:
                for kk, (n, lin) in s.items():
                    out[kk] = (out[kk][0], out[kk][1] | lin) if kk in out else (n, set(lin))
            return out
        if fn == "UNION" and args:
            parts = [self.schema(a, env) for a in args]
            if any(p is None for p in parts):
                return None
            first = list(parts[0].items())
            out = {}
            for i, (kk, (n, lin)) in enumerate(first):
                lin = set(lin)
                for p in parts[1:]:
                    if i < len(p):
                        lin |= list(p.values())[i][1]
                out[kk] = (n, lin)
            return out
        if fn in ("VALUES", "DISTINCT", "ALL", "ALLNOBLANKROW", "ALLSELECTED", "FILTERS", "TREATAS") and args:
            cols = [a for a in (args[1:] if fn == "TREATAS" else args) if a and a[0] == "col"]
            if cols:
                return {a[2].casefold(): (a[2], self.lineage_of(a, env)) for a in cols}
        if fn == "TOPN" and len(args) >= 2:
            return self.schema(args[1], env)
        if fn in ("CALENDAR", "CALENDARAUTO"):
            return {"date": ("Date", set())}
        if fn == "GENERATESERIES":
            return {"value": ("Value", set())}
        if fn == "CURRENTGROUP":
            v = env.vars.get("__currentgroup")
            return v if isinstance(v, dict) else None
        if fn in SAME_TABLE and args:
            return self.schema(args[0], env)
        return None

    def lineage_of(self, node, env):
        """The columns a scalar carries over unchanged (a column reference), else an empty set."""
        if isinstance(node, tuple) and node and node[0] == "col":
            if node[1]:
                t = self.table_of(node[1])
                x = self.column_of(t, node[2]) if t else None
                if x:
                    return {(t, x)}
                v = env.vars.get(node[1].casefold())
                if isinstance(v, dict) and node[2].casefold() in v:
                    return set(v[node[2].casefold()][1])
                return set()
            for s in reversed(env.rows):
                if node[2].casefold() in s:
                    return set(s[node[2].casefold()][1])
        return set()

    # ---------------------------------------------------------------- scalars and everything else: what is read
    def _bind(self, defs, env, walk=True):
        out = env
        for name, ex in defs:
            if walk:
                self.walk(ex, out)
            s = self.schema(ex, out)
            if s is None:                                 # a value: the columns it comes from (a tuple, never a table)
                s = tuple(self.behind(ex, out)) if walk and not self._asking else ()
            out = out.with_var(name, s)
        return out

    def behind(self, node, env):
        """The columns a value comes from, also through variables and measures."""
        got, todo = set(self._of(node, env)), [node]
        while todo:
            n = todo.pop()
            if isinstance(n, list):
                todo += n
            elif isinstance(n, tuple) and n:
                if n[0] == "name":
                    v = env.vars.get(str(n[1]).casefold())
                    got |= set().union(*(lin for _, lin in v.values())) if isinstance(v, dict) else set(v or ())
                elif n[0] == "col" and n[2].casefold() in self.measures:
                    got |= self.behind_measure(n[2].casefold())
                todo += [x for x in n[1:] if isinstance(x, (tuple, list))]
        return got

    def behind_measure(self, k):
        if k not in self._behind:
            from . import daxeval as DE
            self._behind[k] = set()                       # a measure that reads itself ends here
            for tb in self.tables.values():
                for m, mm in (tb.get("measures") or {}).items():
                    if m.casefold() != k:
                        continue
                    try:
                        node = DE.parse(mm.get("expression") or "")
                    except Exception:                     # noqa: BLE001  can't be parsed: its columns count as grouped
                        continue
                    was, self._asking = self._asking, False
                    try:
                        self._behind[k] = self.behind(node, _Env())
                    finally:
                        self._asking = was
        return self._behind[k]

    def link(self, one, other, env):
        """one = other: when `one` is a column, what the other side comes from."""
        if self._asking or not (isinstance(one, tuple) and one and one[0] == "col"):
            return
        cols = self._of(one, env)
        if cols:
            self.links.append((cols, self.behind(other, env)))

    def resolve(self, x, env):
        k = x.casefold()
        hits = [s for s in env.rows if k in s]
        if hits:
            for s in hits:
                for t, c in s[k][1]:
                    self.add(t, c)
            return
        if k in self.measures and not env.unknown:
            return                                        # the measure of that name
        self.everywhere(x)                                # can't be resolved: ask rather than skip

    def walk(self, node, env):
        if not isinstance(node, tuple) or not node:
            return
        k = node[0]
        if k == "in":
            self.link(node[1], node[2], env)
        elif k == "bin" and node[1] in ("=", "=="):
            self.link(node[2], node[3], env)
            self.link(node[3], node[2], env)
        if k == "col":
            if node[1]:
                t = self.table_of(node[1])
                if t:
                    self.add(t, node[2])
                elif isinstance(env.vars.get(node[1].casefold()), dict):
                    for t2, c2 in self.lineage_of(node, env):
                        self.add(t2, c2)
                else:
                    self.everywhere(node[2])
            else:
                self.resolve(node[2], env)
            return
        if k == "var":
            self.walk(node[2], self._bind(node[1], env))
            return
        if k == "call":
            fn, args = node[1], node[2]
            scopes, inner = [], env
            if fn == "GROUPBY" and args:
                base = self.schema(args[0], env)
                inner = env.with_var("__currentgroup", base if base is not None else ())
            for i, a in enumerate(args):
                here = inner if fn in NO_ROW_FN else inner.with_rows(scopes)
                if fn in GROUPS and a and a[0] == "col" and (fn != "LOOKUPVALUE" or i % 2 == 1):
                    self.groups |= self._of(a, here)      # LOOKUPVALUE ( result, search column, value, ... )
                self.walk(a, here)
                if fn not in NO_ROW_FN and _tableish(a):
                    scopes.append(self.schema(a, inner.with_rows(scopes)))
            if fn in COMPARES or fn in JOINS:
                parts = [self.schema(a, env) for a in args if _tableish(a)]
                common = None
                if fn in JOINS and all(p is not None for p in parts) and parts:
                    common = set.intersection(*(set(p) for p in parts))
                for p in parts:
                    if p is None:
                        continue
                    for kk, (_, lin) in p.items():
                        if common is None or kk in common:
                            for t, c in lin:
                                self.add(t, c)
                            if fn in JOINS:
                                self.groups |= set(lin)
            return
        for child in node[1:]:
            if isinstance(child, tuple):
                self.walk(child, env)
            elif isinstance(child, list):
                for x in child:
                    if isinstance(x, tuple):
                        self.walk(x, env)
                    elif isinstance(x, list):
                        for y in x:
                            self.walk(y, env)

    def _of(self, node, env):
        """The columns one node reads, on their own."""
        was, self.read = self.read, set()
        asking, self._asking = self._asking, True
        try:
            self.walk(node, env)
            return self.read
        finally:
            self.read, self._asking = was, asking

    def expr(self, text, home=None):
        """Read one DAX formula (home: the calculated column's own table)."""
        if not text or not str(text).strip():
            return
        from . import daxeval as DE
        try:
            node = DE.parse(text)
        except Exception:                                 # noqa: BLE001  not read as DAX: every name counts
            self.text(text)
            return
        env = _Env([self.own(home)] if home else [])
        self.walk(node, env)

    def text(self, text):
        """A formula the reader can't parse: qualified references as written, every unqualified one everywhere."""
        code = tmdl.strip_dax(text or "")[0]
        was, self.read = self.read, set()
        for m in _REF.finditer(code):
            x = m.group(2).replace("]]", "]")
            t = self.table_of(tmdl.unquote(m.group(1))) if m.group(1) else None
            if t:
                self.add(t, x)
            else:
                self.everywhere(x)
        self.groups |= self.read                          # can't be told what for: ask rather than skip
        self.read |= was

    # ---------------------------------------------------------------- DAX tables' columns: what they copy
    def lineage(self, t):
        """{column: {(table, column)}} a DAX table's columns copy."""
        if t in self._lineage:
            return self._lineage[t]
        self._lineage[t] = {}
        tb = self.tables[t]
        from . import daxeval as DE
        try:
            sch = self.schema(DE.parse(tb["expression"]), _Env())
        except Exception:                                 # noqa: BLE001
            sch = None
        from .synthgen import dax_tables
        named = dax_tables(self.c, tb["expression"]) - {t}
        out = {}
        for x, col in tb["columns"].items():
            if col.get("expression"):
                continue
            src = (col.get("sourceColumn") or x).strip()
            m = re.fullmatch(r"(.+?)\s*\[([^\]]+)\]", src)
            if m and m.group(1).strip():
                st = self.table_of(tmdl.unquote(m.group(1).strip()))
                sx = self.column_of(st, m.group(2)) if st else None
                if sx:
                    out[x] = {(st, sx)}
                    continue
            name = m.group(2) if m else (src[1:-1] if src.startswith("[") and src.endswith("]") else src)
            if sch is not None and name.casefold() in sch:
                out[x] = set(sch[name.casefold()][1])
            else:                                         # can't be told: every column of its name it may copy
                out[x] = {(u, N.find(self.tables[u]["columns"], name)) for u in named
                          if N.find(self.tables[u]["columns"], name)}
        self._lineage[t] = out
        return out

    def close(self):
        """Follow every read column of a DAX table to the columns it copies, through any number of copies."""
        todo = list(self.read)
        while todo:
            t, x = todo.pop()
            tb = self.tables.get(t) or {}
            if tb.get("source") != "calculated" or not tb.get("expression"):
                continue
            for src in self.lineage(t).get(x, ()):
                if src not in self.read:
                    self.read.add(src)
                    todo.append(src)
        return self.read

    def close_groups(self):
        """Follow every grouped column to what its values come from: the columns a DAX table's column copies, and every
        column a calculated column reads."""
        todo = list(self.groups)
        while todo:
            t, x = todo.pop()
            tb = self.tables.get(t) or {}
            src = set()
            col = (tb.get("columns") or {}).get(x) or {}
            if col.get("expression"):
                was, self.read = self.read, set()
                self.expr(col["expression"], home=t)
                src, self.read = self.read, was
            elif tb.get("source") == "calculated" and tb.get("expression"):
                src = set(self.lineage(t).get(x, ()))
            for p in src - self.groups:
                self.groups.add(p)
                todo.append(p)
        return self.groups


def _tableish(node):
    """A node that may be a table (its schema is worth asking for)."""
    return isinstance(node, tuple) and node and (node[0] in ("table", "name", "var", "ctor") or (
        node[0] == "call" and node[1] not in _SCALAR))


def _scalar_fns():
    from . import synthtypes as TY
    return (TY.INT_FN | TY.TEXT_FN | TY.BOOL_FN | TY.DOUBLE_FN | TY.SAME_FN | TY.SHARED_FN | TY.ITER_SAME | TY.BRANCH
            | {"DIVIDE", "SELECTEDVALUE", "LOOKUPVALUE", "TRUNC", "CURRENCY", "BLANK", "SELECTEDMEASURE", "RELATED",
               "EARLIER", "EARLIEST", "CALCULATE", "DATE", "EOMONTH", "EDATE", "TODAY", "NOW", "DATEVALUE", "TIME",
               "CONVERT", "SUMX", "COUNTX", "AVERAGEX", "RANKX", "CONCATENATEX", "SWITCH", "IF", "ISEMPTY"})


_SCALAR = _scalar_fns()


def reads(c, used=()):
    """{(table, column)} something in the script or the layout reads (see the module notes)."""
    return _read(c, used)[0].close()


def grouped(c, used=()):
    """{(table, column)} shown, grouped, sorted by or joined on (see the module notes)."""
    r, named = _read(c, used)
    r.groups |= named
    got = r.close_groups()
    while True:                                           # set equal to another table's shown or grouped column: a key
        more = {p for cols, behind in r.links for p in cols
                if p not in got and any(b in got and b[0] != p[0] for b in behind)}
        if not more:
            return got
        r.groups |= more
        got = r.close_groups()


def _read(c, used):
    """(the Reader after every formula, {(table, column)} the model's own settings and the layout name)."""
    from . import synthpipe as SP, synthprops as P
    r, named = Reader(c), set()

    def name(t, x):
        tt = r.table_of(t)
        xx = r.column_of(tt, x) if tt else None
        if xx:
            named.add((tt, xx))
            r.read.add((tt, xx))
    for t, tb in c["tables"].items():
        for mm in (tb.get("measures") or {}).values():
            r.expr(mm.get("expression"))
            _, dax = P.references(mm.get("props"), t)
            for d in dax:
                r.expr(d)
        for x, col in tb["columns"].items():
            if col.get("expression"):
                r.expr(col["expression"], home=t)
            for key in ("sortBy", "groupBy"):
                hit = N.find(tb["columns"], col.get(key) or "")
                if hit:
                    name(t, hit)
            refs, dax = P.references(col.get("props"), t)
            for rt, rx in refs:
                name(rt, rx)
            for d in dax:
                r.expr(d, home=t)
        refs, dax = P.references(tb.get("props"), t)
        for rt, rx in refs:
            name(rt, rx)
        for d in dax:
            r.expr(d)
        if tb.get("expression") and tb.get("source") == "calculated":
            r.expr(tb["expression"])
        for it in ((tb.get("calculationGroup") or {}).get("items") or []):
            r.expr(it.get("expression"))
            r.expr(it.get("formatString"))
        for levels in (tb.get("hierarchies") or {}).values():
            for _, colname in levels:
                name(t, colname)
    for fn in (c.get("functionDefs") or {}).values():   # the model's own DAX functions: read as text
        r.text("\n".join(fn.get("lines") or []))
    for ft, fc, tt, tc, _ in SP.relations(c):
        name(ft, fc)
        name(tt, tc)
    for t, x in used or ():
        if t:
            name(t, x)
        elif x.casefold() not in r.measures:
            r.unresolved += 1
            for tt in r.tables:
                name(tt, x)
    return r, named
