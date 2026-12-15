"""v1.13.15: the name-free twin of a model script, and the verifier that proves it holds no original name or literal.

    pbik synth twin <script> --out <twin.tmdl>        (a script, a .SemanticModel folder or a model.bim)

The twin is made mechanically from the script, never by hand: every table, column, measure, hierarchy, level,
calculation item, role, display folder and DAX variable is renamed to a generic label; every text literal in a
formula becomes a neutral value ("Text 01"), every number above 31 a neutral number that keeps the numbers' order,
every decimal number of any size (v1.13.21) one that keeps the order and the whole part (0.4537 stays between 0 and 1),
and every year inside a date literal moves 28 years back (a calendar keeps its length, weekdays and leap days). Typed-in rows have
their text replaced by the same neutral values. What stays is the structure: types, format strings (any text in them
removed), hidden and key marks, data categories, sort-by columns, relationships (direction, activity, cardinality),
calculation groups, field parameters and the shape of every formula. Query sources (M) become one neutral line;
descriptions and annotations are left out.

`verify(source, twin_text)` fails (returns the leaks, as kinds and counts, never the names) if any original name or
literal appears in the twin. The stop report (synthstop.py) uses `twin_of` on the few tables that stopped, so a stop
at work becomes a home test without retyping and without a real name.
"""
import base64
import json
import re
import zlib

T = "\t"
KEYWORDS = {"VAR", "RETURN", "TRUE", "FALSE", "IN", "NOT", "AND", "OR", "ASC", "DESC", "BLANK", "DEFINE", "EVALUATE",
            "MEASURE", "ORDER", "BY", "STRING", "INTEGER", "DOUBLE", "CURRENCY", "DATETIME", "BOOLEAN", "DAY", "MONTH",
            "QUARTER", "YEAR", "WEEK", "HOUR", "MINUTE", "SECOND", "SKIP", "DENSE", "REL", "ABS", "BOTH", "NONE",
            "ONEWAY", "ONEWAY_RIGHTFILTERSLEFT", "ONEWAY_LEFTFILTERSRIGHT", "STARTOFMONTH"}
TOKEN = re.compile(r'''(?P<cmt>//[^\n]*|--[^\n]*|/\*[\s\S]*?\*/)|(?P<str>"(?:[^"]|"")*")|(?P<tq>'(?:[^']|'')+')|'''
                   r'''(?P<br>\[[^\]]*\])|(?P<num>(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)|(?P<id>[A-Za-z_][\w.]*)|'''
                   r'''(?P<ws>\s+)|(?P<op>.)''')
NEUTRAL_M = 'let Source = "made up" in Source'


def _q(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def _k(x):
    return str(x).strip().lower()


class Names:
    """The rename maps: tables, bracket names (columns and measures share one map, as DAX shares one name space for
    [x]), other objects, text literals, numbers and years."""

    def __init__(self, c, source=None):
        self.tables, self.brackets, self.other, self.text, self.nums = {}, {}, {}, {}, {}
        years = []
        numbers, texts = set(), set()
        for expr in self.all_dax(c):
            years += [int(m.group(1)) for m in re.finditer(r"\bDATE\s*\(\s*(\d{4})\s*,", expr or "", re.I)]
            for m in TOKEN.finditer(expr or ""):
                if m.lastgroup == "num":
                    numbers.add(float(m.group()))
                elif m.lastgroup == "str":
                    texts.add(_k(m.group()[1:-1].replace('""', '"')))
        self.avoid_nums, self.avoid_text = numbers, texts     # v1.13.19: a label never holds one of the script's
        n = 0                                                  # own numbers or texts
        for t in c["tables"]:
            n = self._free(n, "Table {:03d}")
            self.tables[_k(t)] = f"Table {n:03d}"
        n = 0
        for t, tb in c["tables"].items():
            for x in list(tb["columns"]) + list(tb.get("measures") or {}):
                if _k(x) not in self.brackets:
                    n = self._free(n, "Field {:04d}")
                    self.brackets[_k(x)] = f"Field {n:04d}"
        self.year_shift = -28 if years else 0          # 28 years: the same weekdays and leap days, always past
        typed = {abs(x) for x in typed_decimals(c, source)}        # v1.13.21: the typed-in rows' decimals too
        taken = numbers | typed
        big = sorted(x for x in taken if abs(x) > 31 and not (1900 <= x <= 2100 and x == int(x)))
        k = 0
        for x in big:                                  # v1.13.20: in order, and never one of the script's own
            while True:                                # numbers, so the check can compare every number
                k += 1
                v = 100 * k if x == int(x) else round(100 * k + 0.5, 1)
                if float(v) not in taken:
                    break
            self.nums[x] = v
        self.taken = taken
        whole = {}                                     # v1.13.21: the small decimals, by their whole part
        for x in sorted(x for x in taken if x <= 31 and x != int(x)):
            whole.setdefault(int(x), []).append(x)
        for n, xs in whole.items():
            self._decimals(n, xs)
        self.virtual = {}

    def _decimals(self, n, xs):
        """Neutral decimals for `xs` (sorted, all between n and n + 1): between n and n + 1, in the same order, none
        of them one of the script's own numbers."""
        p, used = 2, self.taken | set(self.nums.values())
        while True:
            free = [v for v in (round(n + i / 10 ** p, p) for i in range(1, 10 ** p)) if v not in used]
            if len(free) >= len(xs):
                break
            p += 1
        for k, x in enumerate(xs):
            self.nums[x] = free[(2 * k + 1) * len(free) // (2 * len(xs))]

    def _free(self, n, pattern):
        """The next label number after n whose digits are none of the script's numbers and whose label is none of its
        texts (v1.13.19: so a label can never be taken for an original literal)."""
        n += 1
        while float(n) in self.avoid_nums or _k(pattern.format(n)) in self.avoid_text:
            n += 1
        return n

    @staticmethod
    def all_dax(c):
        for tb in c["tables"].values():
            yield tb.get("expression")
            for col in tb["columns"].values():
                yield col.get("expression")
            for m in (tb.get("measures") or {}).values():
                yield m.get("expression")
            for i in ((tb.get("calculationGroup") or {}).get("items") or []):
                yield i.get("expression")

    def _next(self, used, pattern):
        n = 0
        taken = set(used)
        while True:
            n = self._free(n, pattern)
            if pattern.format(n) not in taken:
                return pattern.format(n)

    def table(self, t):
        if _k(t) not in self.tables:
            self.tables[_k(t)] = self._next(self.tables.values(), "Table {:03d}")
        return self.tables[_k(t)]

    def bracket(self, x):
        if _k(x) not in self.brackets:
            if _k(x) not in self.virtual:
                self.virtual[_k(x)] = self._next(self.virtual.values(), "Name {:03d}")
            return self.virtual[_k(x)]
        return self.brackets[_k(x)]

    def obj(self, kind, x):
        key = (kind, _k(x))
        if key not in self.other:
            self.other[key] = self._next([v for k, v in self.other.items() if k[0] == kind], kind + " {:02d}")
        return self.other[key]

    def literal(self, v):
        if _k(v) not in self.text:
            self.text[_k(v)] = self._next(self.text.values(), "Text {:02d}")
        return self.text[_k(v)]

    def number(self, x, year=False):
        if x < 0:
            return "-" + self.number(-x, year)
        if year and 1900 <= x <= 2100:
            return str(int(x) + self.year_shift)
        if x != int(x) and x not in self.nums:           # a decimal no list had: replaced all the same
            self._decimals(int(x), [x])
        if x == int(x) and (x <= 31 or x not in self.nums):
            return str(int(x))
        v = self.nums[x]
        return str(int(v)) if v == int(v) else f"{v:.12f}".rstrip("0")


def typed_decimals(c, source):
    """Every decimal number typed into a typed-in table's rows (v1.13.21)."""
    from . import synth as S
    out = set()
    if not source or not any(tb.get("source") == "enter-data" for tb in c["tables"].values()):
        return out
    model = S.read_model(source)[0]
    for t, tb in c["tables"].items():
        if tb.get("source") == "enter-data" and t in model.tables and model.tables[t].partitions:
            for r in S.decode_enter_data(model.tables[t].partitions[0][1]) or []:
                out.update(float(v) for v in r if v is not None and re.fullmatch(r"-?\d+\.\d+", str(v))
                           and float(v) != int(float(v)))
    return out


def dax(expr, names, own_cols=()):
    """A formula with every name and literal replaced (its shape kept). `own_cols`: the output column names of the
    DAX table it defines (a string naming one is that column's new name)."""
    if not expr:
        return expr
    toks = [(m.lastgroup, m.group()) for m in TOKEN.finditer(expr)]
    toks = [x for x in toks if x[0] != "cmt"]
    declared = {_k(toks[i + 2][1]) for i in range(len(toks) - 2) if toks[i][0] == "id" and toks[i][1].upper() == "VAR"
                and toks[i + 1][0] == "ws" and toks[i + 2][0] == "id"}
    used_br = {_k(v[1:-1]) for kind, v in toks if kind == "br"}
    own = {_k(x) for x in own_cols}
    var_map = {v: f"__v{k}" for k, v in enumerate(sorted(declared), 1)}
    out = []
    for i, (kind, v) in enumerate(toks):
        nxt = next((toks[j] for j in range(i + 1, len(toks)) if toks[j][0] != "ws"), (None, ""))
        prev = next((toks[j] for j in range(i - 1, -1, -1) if toks[j][0] != "ws"), (None, ""))
        if kind == "tq":
            out.append("'" + names.table(v[1:-1].replace("''", "'")).replace("'", "''") + "'")
        elif kind == "br":
            out.append("[" + names.bracket(v[1:-1]) + "]")
        elif kind == "str":
            s = v[1:-1].replace('""', '"')
            if _k(s) in own or _k(s) in used_br or _k(s) in names.brackets:
                out.append('"' + names.bracket(s) + '"')
            elif s == "":
                out.append('""')
            else:
                out.append('"' + names.literal(s) + '"')
        elif kind == "num":
            year = prev[1] == "(" and _prev_fn(toks, i) == "DATE"
            out.append(names.number(float(v), year))
        elif kind == "id":
            if _k(v) in var_map:
                out.append(var_map[_k(v)])
            elif nxt[1] == "(" or v.upper() in KEYWORDS:
                out.append(v)
            elif _k(v) in names.tables:
                out.append(_q(names.table(v)))
            else:
                out.append(v)
        else:
            out.append(v)
    return "".join(out)


def _prev_fn(toks, i):
    j = i - 1
    while j >= 0 and toks[j][0] == "ws":
        j -= 1
    j -= 1                                               # the "("
    while j >= 0 and toks[j][0] == "ws":
        j -= 1
    return toks[j][1].upper() if j >= 0 and toks[j][0] == "id" else ""


FMT_TEXT = re.compile(r'"[^"]*"|\\[A-Za-z]')


def _fmt(fs):
    return FMT_TEXT.sub("", fs) if fs else fs


KEEP_COL = ("isHidden", "isKey", "dataCategory", "summarizeBy")
REL_KEEP = ("isActive", "crossFilteringBehavior", "fromCardinality", "toCardinality", "joinOnDateBehavior",
            "securityFilteringBehavior", "relyOnReferentialIntegrity")


def _prop(plist, key):
    for p in plist or []:
        if p["key"] == key:
            line = p["lines"][0]
            return line.split(":", 1)[1].strip() if ":" in line else True
    return None


def _typed_source(rows, header):
    raw = zlib.compress(json.dumps(rows).encode("utf-8"))[2:-4]
    b64 = base64.b64encode(raw).decode("ascii")
    head = ", ".join((c if " " not in c else '#"' + c + '"') + " = _t" for c in header)
    return ('let Source = Table.FromRows(Json.Document(Binary.Decompress(Binary.FromText("' + b64 + '", '
            'BinaryEncoding.Base64), Compression.Deflate)), let _t = ((type nullable text) meta '
            '[Serialized.Text = true]) in type table [' + head + ']) in Source')


def _block(expr, depth):
    lines = (expr or "").strip("\n").splitlines()
    if len(lines) <= 1:
        return " " + (expr or "").strip()
    return " ```\n" + "\n".join(T * depth + ln.strip() for ln in lines if ln.strip()) + "\n" + T * depth + "```"


def twin_of(c, source=None, only=None):
    """The twin script text of contract `c` (all tables, or `only` those, with the relationships among them)."""
    from . import synth as S
    names = Names(c, source)
    keep = [t for t in c["tables"] if only is None or t in only]
    groups = any((c["tables"][t].get("calculationGroup")) for t in keep)
    L = ["createOrReplace", "", T + "database 'Twin Model'", T * 2 + "compatibilityLevel: 1604", "",
         T * 2 + "model Model", T * 3 + "culture: en-US"]
    if groups:
        L.append(T * 3 + "discourageImplicitMeasures")
    L.append("")
    model = None
    for t in keep:
        tb = c["tables"][t]
        nt = names.table(t)
        own = [(col.get("sourceColumn") or x).strip("[]") for x, col in tb["columns"].items()]
        L.append(T * 3 + f"table {_q(nt)}")
        if tb.get("hidden"):
            L.append(T * 4 + "isHidden")
        if tb.get("dataCategory"):
            L.append(T * 4 + f"dataCategory: {tb['dataCategory']}")
        L.append("")
        cg = tb.get("calculationGroup")
        if cg:
            L += [T * 4 + "calculationGroup", T * 5 + f"precedence: {cg.get('precedence', 0)}", ""]
            for k, it in enumerate(sorted(cg.get("items") or [], key=lambda i: i.get("ordinal", 0)), 1):
                L.append(T * 5 + f"calculationItem {_q(names.obj('Item', it['name']))} =" +
                         _block(dax(it.get("expression"), names), 6))
                if it.get("ordinal") is not None:
                    L.append(T * 6 + f"ordinal: {it['ordinal']}")
                L.append("")
        for x, col in tb["columns"].items():
            nx = names.bracket(x)
            if col.get("expression"):
                L.append(T * 4 + f"column {_q(nx)} =" + _block(dax(col["expression"], names), 5))
            else:
                L.append(T * 4 + f"column {_q(nx)}")
            if col.get("type"):
                L.append(T * 5 + f"dataType: {col['type']}")
            fs = _fmt(col.get("formatString") or _prop(col.get("props"), "formatString"))
            if fs:
                L.append(T * 5 + f"formatString: {fs}")
            for kk in KEEP_COL:
                v = col.get(kk) if kk != "isHidden" else col.get("hidden")
                v = v if v is not None else _prop(col.get("props"), kk)
                if v is True:
                    L.append(T * 5 + kk)
                elif v:
                    L.append(T * 5 + f"{kk}: {v}")
            if col.get("sortBy"):
                L.append(T * 5 + f"sortByColumn: {_q(names.bracket(col['sortBy']))}")
            if not col.get("expression"):
                src = (col.get("sourceColumn") or x).strip("[]")
                if cg:
                    L.append(T * 5 + f"sourceColumn: {src}")      # Name and Ordinal: the group's own columns
                elif tb.get("source") == "calculated":
                    L.append(T * 5 + f"sourceColumn: {_calc_source(col, x, tb.get('expression'), names)}")
                else:
                    L.append(T * 5 + f"sourceColumn: {nx}")
            if col.get("parameterMetadata"):
                L.append(T * 5 + "extendedProperty ParameterMetadata =")
                L += [T * 6 + ln.strip() for ln in json.dumps(col["parameterMetadata"], indent=1).splitlines()]
            L.append("")
        for m, me in (tb.get("measures") or {}).items():
            L.append(T * 4 + f"measure {_q(names.bracket(m))} =" + _block(dax(me.get("expression"), names), 5))
            fs = _fmt(me.get("formatString"))
            if fs:
                L.append(T * 5 + f"formatString: {fs}")
            if _prop(me.get("props"), "displayFolder"):
                L.append(T * 5 + f"displayFolder: {names.obj('Folder', _prop(me.get('props'), 'displayFolder'))}")
            L.append("")
        for h, levels in (tb.get("hierarchies") or {}).items():
            L += [T * 4 + f"hierarchy {_q(names.obj('Hierarchy', t + '/' + h))}", ""]
            for lv, cn in levels:
                L += [T * 5 + f"level {_q(names.obj('Level', t + '/' + h + '/' + lv))}",
                      T * 6 + f"column: {_q(names.bracket(cn))}", ""]
        src = tb.get("source")
        if cg:
            L += [T * 4 + f"partition {_q(nt)} = calculationGroup", T * 5 + "mode: import", ""]
        elif src == "calculated":
            L += [T * 4 + f"partition {_q(nt)} = calculated", T * 5 + "mode: import",
                  T * 5 + "source =" + _block(dax(tb.get("expression"), names, own), 6), ""]
        elif src == "enter-data" and source:
            model = model or S.read_model(source)[0]
            part = model.tables[t].partitions[0]
            rows = S.decode_enter_data(part[1]) or []
            header = re.search(r"type table \[([^\]]*)\]", part[1] or "")
            cols = [x.split("=")[0].strip().strip('#"').strip('"') for x in header.group(1).split(",")] \
                if header else []
            new_rows = [[_neutral(v, names) for v in r] for r in rows]
            L += [T * 4 + f"partition {_q(nt)} = m", T * 5 + "mode: import",
                  T * 5 + "source = " + _typed_source(new_rows, [names.bracket(x) for x in cols]), ""]
        elif tb["columns"]:
            L += [T * 4 + f"partition {_q(nt)} = m", T * 5 + "mode: import", T * 5 + "source = " + NEUTRAL_M, ""]
        else:
            L += [T * 4 + f"partition {_q(nt)} = calculated", T * 5 + "mode: import",
                  T * 5 + 'source = FILTER ( ROW ( "_", "" ), FALSE () )', ""]
    for k, r in enumerate(c["relationships"], 1):
        (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
        if ft not in keep or tt not in keep:
            continue
        L.append(T * 3 + f"relationship 00000000-0000-4000-8000-{k:012d}")
        for key in REL_KEEP:
            v = _prop(r.get("props"), key)
            if v is True:
                L.append(T * 4 + key)
            elif v:
                L.append(T * 4 + f"{key}: {v}")
        L += [T * 4 + f"fromColumn: {_q(names.table(ft))}.{_q(names.bracket(fc))}",
              T * 4 + f"toColumn: {_q(names.table(tt))}.{_q(names.bracket(tc))}", ""]
    return "\n".join(L) + "\n", names


def _calc_source(col, x, expr, names):
    """A DAX table's output column: renamed when the formula names it (a string, or a column it carries over),
    kept when DAX makes the name itself (Value, Value1, Date from CALENDAR)."""
    raw = (col.get("sourceColumn") or x).strip()
    m = re.fullmatch(r"(.*?)\[([^\]]+)\]", raw)          # Table[Column] (Desktop writes the table unquoted) or [Name]
    t, name = ((m.group(1).strip() or None), m.group(2)) if m else (None, raw)
    said = {_k(v.group()[1:-1].replace('""', '"')) for v in TOKEN.finditer(expr or "") if v.lastgroup == "str"}
    said |= {_k(v.group()[1:-1]) for v in TOKEN.finditer(expr or "") if v.lastgroup == "br"}
    new = names.bracket(name) if _k(name) in said else name
    if t:                                                # Table[Column]: always a column carried over, also when the
        new = names.bracket(name)                        # formula names only the table (v1.13.21)
        tn = t[1:-1].replace("''", "'") if t.startswith("'") else t
        return names.table(tn) + "[" + new + "]"         # unquoted, as Desktop writes it (R-09)
    return "[" + new + "]"


def _neutral(v, names):
    if v is None or v == "":
        return v
    s = str(v)
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        x = float(s)
        if names.nums.get(abs(x)) is not None or abs(x) <= 31 or x != int(x):     # v1.13.21: every decimal
            return names.number(x)
        if 1900 <= x <= 2100:
            return names.number(x, year=True)
        v = int(x) % 1000 + 32                          # v1.13.20: never one of the script's own numbers
        while float(v) in names.avoid_nums:
            v += 1
        return str(v)
    return names.literal(s)


def originals(c, source=None):
    """What must never appear in a twin: every name of the script and every literal of its formulas and typed rows."""
    from . import synth as S
    out = {"name": set(), "text": set(), "number": set()}
    for t, tb in c["tables"].items():
        out["name"].add(t)
        out["name"].update(tb["columns"])
        out["name"].update(tb.get("measures") or {})
        for h, levels in (tb.get("hierarchies") or {}).items():
            out["name"].add(h)
            out["name"].update(lv for lv, _ in levels)
        for it in ((tb.get("calculationGroup") or {}).get("items") or []):
            out["name"].add(it["name"])
    for expr in Names.all_dax(c):
        for m in TOKEN.finditer(expr or ""):
            if m.lastgroup == "str" and len(m.group()) > 3:
                out["text"].add(m.group()[1:-1].replace('""', '"'))
            elif m.lastgroup == "num":
                x = float(m.group())
                if x != int(x) or x > 31 and not 1900 <= x <= 2100:      # v1.13.21: a decimal of any size; a small
                    out["number"].add(x)                                  # whole number is structure, kept
    out["number"] |= {abs(x) for x in typed_decimals(c, source)}
    if source:
        model = S.read_model(source)[0]
        for t, tb in c["tables"].items():
            if tb.get("source") == "enter-data":
                for r in S.decode_enter_data(model.tables[t].partitions[0][1]) or []:
                    out["text"].update(str(v) for v in r if v not in (None, "") and
                                       not re.fullmatch(r"-?\d+(\.\d+)?", str(v)))
    return out


TMDL_WORDS = {"table", "column", "measure", "partition", "relationship", "hierarchy", "level", "model", "database",
              "source", "mode", "import", "calculated", "datatype", "string", "int64", "double", "decimal", "boolean",
              "datetime", "formatstring", "sourcecolumn", "ishidden", "iskey", "datacategory", "time", "fromcolumn",
              "tocolumn", "culture", "summarizeby", "none", "sum", "ordinal", "name", "value", "date", "text", "field",
              "item", "folder", "twin", "made", "up", "let", "in", "type", "true", "false"}


NAME_PROPS = {"sourcecolumn", "sortbycolumn", "column", "groupbycolumn", "fromcolumn", "tocolumn", "displayfolder"}
DECLS = {"table", "column", "measure", "hierarchy", "level", "calculationitem", "partition", "expression", "role",
         "perspective"}


def _ref_names(val):
    """The names in a property value that names objects: Table[Column], [Column], 'T'.'C', T.C, or a plain name."""
    from . import tmdl
    v = val.strip()
    m = re.fullmatch(r"(.*?)\[([^\]]+)\]", v)
    if m:
        return [x for x in (tmdl.unquote(m.group(1).strip()) if m.group(1).strip() else None, m.group(2)) if x]
    t, x = tmdl.split_ref(v)
    if t and not re.fullmatch(r"[\d.]+", v):
        return [t, x]
    return [tmdl.unquote(v)]


def _typed_rows(m_text):
    """The values of a typed-in table's rows in an M source (decoded), or []."""
    m = re.search(r'Binary\.FromText\(\s*"([A-Za-z0-9+/=]+)"', m_text or "")
    if not m:
        return []
    try:
        raw = zlib.decompress(base64.b64decode(m.group(1)), -15)
        return [v for r in json.loads(raw.decode("utf-8")) for v in r]
    except (ValueError, zlib.error):
        return []


def read_twin(twin_text):
    """What the twin holds, each in its own position (v1.13.19): {"names": object names (declarations, properties
    that name objects, DAX table and column references, DAX identifiers that aren't function calls or keywords),
    "texts": DAX text literals and typed-in values, "numbers": DAX number literals and typed-in numbers}. A label's
    digits are part of a name, never a number; a function call is never a name."""
    from . import tmdl
    names, texts, numbers, dax_parts, free = set(), set(), set(), [], []
    fence = False
    for raw in twin_text.splitlines():
        st = raw.strip()
        if fence:
            if st == "```":
                fence = False
            else:
                dax_parts.append(st)
            continue
        if not st or st.startswith(("{", "}", '"')):
            continue                                 # an extended property's JSON (version, kind)
        if st.startswith("//"):                      # a comment or description: free text, read whole-word
            free.append(st.lstrip("/ "))
            continue
        word, _, rest = st.partition(" ")
        if word.lower() in DECLS and rest and ":" not in word:
            name, expr = tmdl.split_decl(rest)
            names.add(_k(name))
            if expr is not None:
                if expr.startswith("```"):
                    fence = True
                elif expr:
                    dax_parts.append(expr)
            continue
        m = re.match(r"([A-Za-z]+)\s*(:|=)\s*(.*)$", st)
        if not m:
            free.append(st)
            continue
        key, sep, val = m.group(1).lower(), m.group(2), m.group(3)
        if sep == "=":
            if val.startswith("```"):
                fence = True
            elif re.match(r"let\b", val):
                for v in _typed_rows(val):           # M: only typed-in rows carry values
                    if v in (None, ""):
                        continue
                    if re.fullmatch(r"-?\d+(\.\d+)?", str(v)):
                        numbers.add(float(v))
                    else:
                        texts.add(_k(v))
            elif val:
                dax_parts.append(val)
        elif key in NAME_PROPS:
            names.update(_k(x) for x in _ref_names(val))
    for part in dax_parts:
        free += [mm.group() for mm in TOKEN.finditer(part) if mm.lastgroup == "cmt"]
        toks = [(mm.lastgroup, mm.group()) for mm in TOKEN.finditer(part) if mm.lastgroup not in ("ws", "cmt")]
        for i, (kind, v) in enumerate(toks):
            nxt = toks[i + 1][1] if i + 1 < len(toks) else ""
            if kind == "tq":
                names.add(_k(v[1:-1].replace("''", "'")))
            elif kind == "br":
                names.add(_k(v[1:-1]))
            elif kind == "id" and nxt != "(" and v.upper() not in KEYWORDS:
                names.add(_k(v))
            elif kind == "str":
                texts.add(_k(v[1:-1].replace('""', '"')))
            elif kind == "num":
                numbers.add(float(v))
    return {"names": names, "texts": texts, "numbers": numbers, "free": "\n".join(free)}


def verify(c, twin_text, source=None):
    """{kind: count} of original names and literals found in the twin (empty when it is clean). v1.13.19: each is
    compared in its own position, as a whole: an original name with the twin's names (and its text literals), an
    original text with its text literals, an original number with its number literals; a comment or description line
    is free text, where an original name counts as a whole word. A label's digits are never a
    number and a DAX function call is never a name, so neither raises a false alarm."""
    orig = originals(c, source)
    got = read_twin(twin_text)
    leaks = {}
    for n in orig["name"]:
        k = _k(n)
        if len(k) < 3 or k in TMDL_WORDS or k.upper() in KEYWORDS:
            continue
        if k in got["names"] or k in got["texts"] or re.search(   # a comment or description: whole words
                r"(?<!\w)" + re.escape(n.strip()) + r"(?!\w)", got.get("free", ""), re.I):
            leaks["name"] = leaks.get("name", 0) + 1
    for t in orig["text"]:
        if _k(t) in got["texts"] and _k(t) not in TMDL_WORDS:
            leaks["text"] = leaks.get("text", 0) + 1
    held = {abs(x) for x in got["numbers"]}
    for x in orig["number"]:
        if x in held:                      # v1.13.20: every number (neutral ones never match one)
            leaks["number"] = leaks.get("number", 0) + 1
    return leaks
