"""v1.13.15: the name-free twin of a model script, and the verifier that proves it holds no original name or literal.

    pbik synth twin <script> --out <twin.tmdl>        (a script, a .SemanticModel folder or a model.bim)

The twin is made mechanically from the script, never by hand: every table, column, measure, hierarchy, level,
calculation item, role, display folder and DAX variable is renamed to a generic label; every text literal in a
formula becomes a neutral value ("Text 01"), every number above 31 a neutral number that keeps the numbers' order,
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
                   r'''(?P<br>\[[^\]]*\])|(?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(?P<id>[A-Za-z_][\w.]*)|'''
                   r'''(?P<ws>\s+)|(?P<op>.)''')
NEUTRAL_M = 'let Source = "made up" in Source'


def _q(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def _k(x):
    return str(x).strip().lower()


class Names:
    """The rename maps: tables, bracket names (columns and measures share one map, as DAX shares one name space for
    [x]), other objects, text literals, numbers and years."""

    def __init__(self, c):
        self.tables, self.brackets, self.other, self.text, self.nums = {}, {}, {}, {}, {}
        for k, t in enumerate(c["tables"], 1):
            self.tables[_k(t)] = f"Table {k:03d}"
        n = 0
        for t, tb in c["tables"].items():
            for x in list(tb["columns"]) + list(tb.get("measures") or {}):
                if _k(x) not in self.brackets:
                    n += 1
                    self.brackets[_k(x)] = f"Field {n:04d}"
        years = []
        numbers = set()
        for expr in self.all_dax(c):
            years += [int(m.group(1)) for m in re.finditer(r"\bDATE\s*\(\s*(\d{4})\s*,", expr or "", re.I)]
            for m in TOKEN.finditer(expr or ""):
                if m.lastgroup == "num":
                    numbers.add(float(m.group()))
        self.year_shift = -28 if years else 0          # 28 years: the same weekdays and leap days, always past
        big = sorted(x for x in numbers if abs(x) > 31 and not (1900 <= x <= 2100 and x == int(x)))
        for k, x in enumerate(big, 1):
            self.nums[x] = 100 * k if x == int(x) else round(100 * k + 0.5, 1)
        self.virtual = {}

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

    def table(self, t):
        if _k(t) not in self.tables:
            self.tables[_k(t)] = f"Table {len(self.tables) + 1:03d}"
        return self.tables[_k(t)]

    def bracket(self, x):
        if _k(x) not in self.brackets:
            self.virtual.setdefault(_k(x), f"Name {len(self.virtual) + 1:03d}")
            return self.virtual[_k(x)]
        return self.brackets[_k(x)]

    def obj(self, kind, x):
        key = (kind, _k(x))
        if key not in self.other:
            self.other[key] = f"{kind} {sum(1 for k in self.other if k[0] == kind) + 1:02d}"
        return self.other[key]

    def literal(self, v):
        if _k(v) not in self.text:
            self.text[_k(v)] = f"Text {len(self.text) + 1:02d}"
        return self.text[_k(v)]

    def number(self, x, year=False):
        if year and 1900 <= x <= 2100:
            return str(int(x) + self.year_shift)
        if abs(x) <= 31 or x not in self.nums:
            return str(int(x)) if x == int(x) else str(x)
        v = self.nums[x]
        return str(int(v)) if v == int(v) else str(v)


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
    names = Names(c)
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
    if t:
        tn = t[1:-1].replace("''", "'") if t.startswith("'") else t
        return names.table(tn) + "[" + new + "]"         # unquoted, as Desktop writes it (R-09)
    return "[" + new + "]"


def _neutral(v, names):
    if v is None or v == "":
        return v
    s = str(v)
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        x = float(s)
        if names.nums.get(x) is not None or abs(x) <= 31:
            return names.number(x)
        return names.number(x, year=True) if 1900 <= x <= 2100 else str(int(x) % 1000 + 32) if x == int(x) else s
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
            elif m.lastgroup == "num" and abs(float(m.group())) > 31 and not 1900 <= float(m.group()) <= 2100:
                out["number"].add(float(m.group()))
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


def verify(c, twin_text, source=None):
    """{kind: count} of original names and literals found in the twin (empty when it is clean). Names are checked as
    whole words (case ignored) wherever they appear; text literals inside the twin's strings; numbers as tokens."""
    orig = originals(c, source)
    low = twin_text.lower()
    leaks = {}
    for n in orig["name"]:
        k = n.strip().lower()
        if len(k) < 3 or k in TMDL_WORDS or k.upper() in KEYWORDS:
            continue
        if re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", low):
            leaks["name"] = leaks.get("name", 0) + 1
    strings = {m.group()[1:-1].lower() for m in TOKEN.finditer(twin_text) if m.lastgroup == "str"}
    for s in orig["text"]:
        if s.lower() in strings and s.lower() not in TMDL_WORDS:
            leaks["text"] = leaks.get("text", 0) + 1
    nums = {float(m.group()) for m in TOKEN.finditer(twin_text) if m.lastgroup == "num"}
    for x in orig["number"]:
        if x in nums and x not in {100.0 * k for k in range(1, 1000)}:
            leaks["number"] = leaks.get("number", 0) + 1
    return leaks
