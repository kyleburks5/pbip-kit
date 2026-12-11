"""v1.13.12: copy by default. The made-up model copies every property the real model script sets, as written.

Before v1.13.12 the made-up model carried a hand-picked list of properties (type, hidden, format string, ...): a
property nobody had listed was dropped without a word, and the mirror check, which compared its own fixed list, often
didn't see it. Now:

- `read(source)` reads every object of the script (a TMDL folder, a TMDL script or TMSL, which is turned into TMDL
  first) into a tree that keeps every property line as written, known or not (`Node`).
- The contract records each object's properties as written (`props`), and the generator writes them all back, except
  what is on EXCEPTIONS below: one short list, in this one place, each with its reason. Nothing is on a "to copy"
  list, so a property the kit has never heard of is copied too (and said, `unknown`).
- The mirror check (synthmirror.py) reads the script again on its own and compares every property of every object it
  finds, except EXCEPTIONS, naming the table, column and property of any difference.
- KIT_ADDS lists the few things the kit writes that a script may leave out, each with its reason; it never writes
  one the script states otherwise.

KNOWN is the TMDL property list per object (Microsoft's TMDL and Tabular Object Model reference); it is used for the
inventory (`pbik synth props`) and to say when a property is new to the kit. It is never a list of what to copy.
"""
import json, re

from . import names as N, tmdl

# ---------------------------------------------------------------- what TMDL allows (the inventory, never a copy list)
KNOWN = {
    "database": ["compatibilityLevel", "compatibilityMode", "language", "collation", "readWriteMode", "description",
                 "annotation"],
    "model": ["culture", "collation", "defaultMode", "defaultDataView", "defaultPowerBIDataSourceVersion",
              "discourageImplicitMeasures", "discourageReportMeasures", "forceUniqueNames", "sourceQueryCulture",
              "valueFilterBehavior", "dataAccessOptions", "storageLocation", "dataSourceVariablesOverrideBehavior",
              "dataSourceDefaultMaxConnections", "maxParallelismPerQuery", "maxParallelismPerRefresh",
              "automaticAggregationOptions", "directLakeBehavior", "selectionExpressionBehavior", "disableAutoExists",
              "description", "annotation", "extendedProperty", "ref"],
    "table": ["description", "isHidden", "isPrivate", "dataCategory", "showAsVariationsOnly", "excludeFromModelRefresh",
              "excludeFromAutomaticAggregations", "alternateSourcePrecedence", "systemManaged", "lineageTag",
              "sourceLineageTag", "defaultDetailRowsDefinition", "refreshPolicy", "calculationGroup", "calendar",
              "annotation", "extendedProperty", "changedProperty", "partition"],
    "column": ["dataType", "description", "isHidden", "isUnique", "isKey", "isNullable", "isAvailableInMdx",
               "isDefaultLabel", "isDefaultImage", "isNameInferred", "isDataTypeInferred", "alignment",
               "tableDetailPosition", "displayFolder", "formatString", "summarizeBy", "sortByColumn", "dataCategory",
               "sourceProviderType", "sourceColumn", "keepUniqueRows", "encodingHint", "lineageTag", "sourceLineageTag",
               "relatedColumnDetails", "variation", "alternateOf", "annotation", "extendedProperty", "changedProperty"],
    "measure": ["description", "isHidden", "displayFolder", "formatString", "formatStringDefinition", "dataType",
                "dataCategory", "detailRowsDefinition", "kpi", "isSimpleMeasure", "lineageTag", "sourceLineageTag",
                "annotation", "extendedProperty", "changedProperty"],
    "hierarchy": ["description", "isHidden", "displayFolder", "hideMembers", "lineageTag", "sourceLineageTag",
                  "annotation", "extendedProperty", "changedProperty"],
    "level": ["column", "description", "lineageTag", "sourceLineageTag", "annotation", "extendedProperty",
              "changedProperty"],
    "relationship": ["fromColumn", "toColumn", "fromCardinality", "toCardinality", "crossFilteringBehavior",
                     "securityFilteringBehavior", "isActive", "joinOnDateBehavior", "relyOnReferentialIntegrity",
                     "annotation", "extendedProperty", "changedProperty"],
    "partition": ["mode", "source", "dataView", "queryGroup", "description", "annotation"],
    "calendar": ["description", "lineageTag", "calendarColumnGroup", "annotation"],
    "calculationGroup": ["precedence", "description", "noSelectionExpression", "multipleOrEmptySelectionExpression",
                         "calculationItem"],
    "role": ["modelPermission", "description", "member", "tablePermission", "annotation"],
    "perspective": ["perspectiveTable", "annotation"],
    "cultureInfo": ["linguisticMetadata", "translations"],
    "expression": ["kind", "description", "queryGroup", "lineageTag", "annotation"],
    "function": ["description", "lineageTag", "annotation"],
}

# Objects inside another that the kit writes itself (their own properties are copied one level down).
CHILD_OBJECTS = {"table": {"column", "measure", "hierarchy", "partition", "refreshPolicy"}, "hierarchy": {"level"},
                 "model": {"table", "relationship", "role", "perspective", "cultureInfo", "expression", "function",
                           "dataSource", "queryGroup", "ref"},
                 "database": {"model"}}

# What is NOT copied as written, each with its reason: (object kind or "*", property key or "annotation <name>").
# The generator skips these and the mirror check doesn't compare them. Nothing else is ever left out.
EXCEPTIONS = {
    ("*", "lineageTag"): "the made-up model is its own model: it gets its own stable tags (Desktop tells objects of "
                         "different models apart by them)",
    ("*", "sourceLineageTag"): "names the object in the real data source; the made-up model has no source",
    ("column", "dataType"): "written from the contract's type: the script's own, worked out the same way when the "
                            "script leaves it out (v1.13.11), or a deviation a person approved",
    ("column", "sourceColumn"): "a table whose rows are made up reads them from its own generated columns "
                                "([Column]); a table that keeps its own DAX copies it as written",
    ("column", "variation"): "points at one of Power BI's automatic date tables, which are never copied; the kit's own "
                             "hidden date table stands in for it",
    ("table", "partition"): "the rows: made up (a DAX table keeps its own DAX); the real source is never copied",
    ("table", "refreshPolicy"): "incremental refresh holds Power Query source text, never copied",
    ("table", "showAsVariationsOnly"): "only Power BI's automatic date tables have it, and they are never copied",
    ("model", "annotation __PBI_TimeIntelligenceEnabled"): "the kit's own hidden date tables stand in for Power BI's "
                                                           "automatic ones; turning it on would make Desktop add a "
                                                           "second set",
    ("model", "annotation PBI_QueryOrder"): "lists the real model's Power Query queries; the made-up model has none",
    ("database", "name"): "the real model's name; the made-up model is named for the project",
    ("relationship", "name"): "an identity like lineageTag: the made-up model gets its own",
    ("model", "role"): "row-level security: filters and members are about real people and real access (flagged, "
                       "never copied)",
    ("model", "expression"): "Power Query queries and parameters hold source text and connections",
    ("model", "dataSource"): "a connection to the real data",
    ("model", "queryGroup"): "folders of Power Query queries, which aren't copied",
    ("model", "perspective"): "names objects across the whole real model, most of them not in the made-up slice; "
                              "changes no number or visual",
    ("model", "cultureInfo"): "Q&A wording and translations for the whole real model (it names objects the made-up "
                              "model doesn't have); changes no number or visual",
    ("*", "annotation <source text>"): "an annotation that holds source text (M code, a connection) is never copied",
    ("*", "<outside the slice>"): "an object the report doesn't use (a table, column, measure or relationship to a "
                                  "table that isn't made); anything a copied property points at is kept in the slice",
    ("model", "function <not called>"): "a DAX function nothing in the made-up model calls",
}

# What the kit writes when the script leaves it out, and why. Never written over what the script states.
KIT_ADDS = {
    ("database", "compatibilityLevel"): ("1606", "a model folder states its level; 1606 is the kit's tested default"),
    ("model", "culture"): ("en-US", "a model folder Desktop opens states its culture"),
    ("model", "defaultPowerBIDataSourceVersion"): ("powerBI_V3", "a model folder Desktop opens states it"),
    ("model", "discourageImplicitMeasures"): (None, "Desktop needs it on a model with a calculation group"),
    ("column", "sourceColumn"): (None, "a DAX table's column names its output column ([Column]) when the script "
                                       "doesn't"),
    ("column", "dataType"): (None, "always written: the type is worked out (v1.13.11) when the script leaves it out"),
}

def source_text(text):
    """An annotation value that holds source text (M code, a connection): synth.kept_annotations' own test."""
    from . import synth as S
    return not S.kept_annotations({"x": text or ""})


# ---------------------------------------------------------------- the tree: every line as written
HEAD = re.compile(r"^([A-Za-z_][\w]*)\s*(?:(:)\s*(.*)|(=)\s*(.*))?$")


class Node:
    """One TMDL line with what belongs to it: `head` (the line, stripped), `expr` (continuation lines of an expression,
    indentation relative to the node), `doc` (/// lines above it), `kids` (properties and objects one level deeper)."""

    __slots__ = ("head", "expr", "doc", "kids")

    def __init__(self, head, doc=None):
        self.head, self.expr, self.doc, self.kids = head, [], list(doc or []), []

    # what the line is
    @property
    def kw(self):
        return re.match(r"[A-Za-z_]\w*", self.head).group(0) if re.match(r"[A-Za-z_]", self.head) else self.head

    @property
    def form(self):
        """'value' (key: value), 'expr' (key = ...), 'flag' (a bare word), or 'object' (keyword name [= ...])."""
        m = HEAD.match(self.head)
        if m:
            return "value" if m.group(2) else "expr" if m.group(4) else "flag"
        return "object"

    @property
    def name(self):
        if self.form != "object":
            return None
        return tmdl.split_decl(self.head[len(self.kw):])[0]

    @property
    def value(self):
        """The text after `:` or `=` on the line (with the expression's own lines)."""
        if self.form == "value":
            return HEAD.match(self.head).group(3).strip()
        if self.form == "expr":
            return _unfence("\n".join([HEAD.match(self.head).group(5)] + self.expr))
        if self.form == "object":
            e = tmdl.split_decl(self.head[len(self.kw):])[1]
            return _unfence("\n".join(([e] if e else []) + self.expr)) if e is not None else None
        return None

    @property
    def key(self):
        """Its identity among its siblings: the property name, or `keyword name` for an object."""
        if self.form == "object":
            return f"{self.kw} {self.name}"
        if self.kw == "changedProperty":
            return f"changedProperty {self.value}"
        return self.kw

    def child(self, kw, name=None):
        for k in self.kids:
            if k.kw == kw and (name is None or N.same(k.name or "", name)):
                return k
        return None

    def children(self, kw):
        return [k for k in self.kids if k.kw == kw]

    # writing it back
    def lines(self, level=0):
        """The node as TMDL lines at `level`, exactly as written (its own indentation kept inside expressions)."""
        pad = "\t" * level
        out = [pad + "/// " + d if d else pad + "///" for d in self.doc]
        out.append(pad + self.head)
        out += [pad + e if e.strip() else "" for e in self.expr]
        for k in self.kids:
            if k.form == "object" and out and out[-1] != "":
                out.append("")
            out += k.lines(level + 1)
        return out

    def text(self):
        """One line, whitespace folded, identities (lineageTag) inside it aside: what the mirror check compares."""
        def strip(n):
            m = Node(n.head, n.doc)
            m.expr, m.kids = n.expr, [strip(k) for k in n.kids if k.kw not in ("lineageTag", "sourceLineageTag")]
            return m
        return " ".join(" ".join(strip(self).lines(0)).split())

    def to_json(self):
        return {"key": self.key, "lines": self.lines(0)}


def _unfence(text):
    """An expression without its ``` fences (a fenced and an unfenced expression are the same DAX)."""
    text = text.strip()
    if text.startswith("```"):
        text = text[3:]
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def _dedent(line, n):
    k = 0
    while n and k < len(line):
        if line[k] == "\t":
            k, n = k + 1, n - 1
        elif line.startswith("    ", k):
            k, n = k + 4, n - 1
        else:
            break
    return line[k:]


BLOCK_EQ = {"calendarColumnGroup", "changedProperty"}       # `key = word` lines whose deeper lines are properties


def parse(text):
    """A TMDL text (a file or a script) as a list of top-level Nodes."""
    root = Node("")
    stack = [(-1, root)]
    doc = []
    lines = (text or "").replace("\r", "").split("\n")
    k = 0
    while k < len(lines):
        raw = lines[k]
        k += 1
        s = raw.strip()
        if not s:
            continue
        lv = tmdl.level(raw)
        if s.startswith("///"):
            doc.append(s[3:].strip())
            continue
        while stack[-1][0] >= lv:
            stack.pop()
        node = Node(s, doc)
        doc = []
        stack[-1][1].kids.append(node)
        form = node.form
        if re.search(r"=\s*```\s*$", s):                         # a fenced expression: everything to the closing fence
            while k < len(lines) and lines[k].strip() != "```":
                node.expr.append(_dedent(lines[k], lv))
                k += 1
            if k < len(lines):
                node.expr.append(_dedent(lines[k], lv))
                k += 1
        elif node.kw in BLOCK_EQ:                                  # `calendarColumnGroup = year`: a block, not DAX
            pass
        elif form == "expr" or (form == "object" and node.value is not None):
            depth = lv + 1 if form == "expr" else lv + 2
            body = []
            while k < len(lines) and (not lines[k].strip() or tmdl.level(lines[k]) >= depth):
                body.append(_dedent(lines[k], lv) if lines[k].strip() else "")
                k += 1
            while body and not body[-1]:
                body.pop()
            node.expr = body
        stack.append((lv, node))
    return root.kids


# ---------------------------------------------------------------- TMSL (JSON) as TMDL
def _tv(v):
    """A scalar as a TMDL value."""
    if isinstance(v, bool):
        return "true" if v else "false"
    v = str(v)
    return '"' + v.replace('"', '""') + '"' if ('"' in v or v != v.strip()) else v


def _q(name):
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name or "") else "'" + (name or "").replace("'", "''") + "'"


def _expr_text(e):
    return "\n".join(e) if isinstance(e, list) else (e or "")


def _expr_lines(head, e, level):
    """`head = expression` as TMDL lines (one line, or the expression's lines two levels deeper)."""
    t = _expr_text(e)
    pad = "\t" * level
    if "\n" not in t:
        return [pad + f"{head} = {t}"]
    return [pad + f"{head} ="] + ["\t" * (level + 2) + x if x.strip() else "" for x in t.split("\n")]


TMSL_SKIP = {"name", "columns", "measures", "hierarchies", "partitions", "levels", "expression", "annotations",
             "extendedProperties", "description", "type"}
TMSL_EXPR = {"formatStringDefinition", "detailRowsDefinition", "defaultDetailRowsDefinition", "kpi",
             "noSelectionExpression", "multipleOrEmptySelectionExpression"}


def _tmsl_props(d, level, unknown, where):
    """A TMSL object's scalar properties and known child blocks as TMDL lines (its children objects aside)."""
    pad = "\t" * level
    out = []
    for k, v in d.items():
        if k in TMSL_SKIP:
            continue
        if k in TMSL_EXPR:
            ex = v.get("expression") if isinstance(v, dict) else v
            if isinstance(v, dict) and k == "kpi":
                out.append(pad + "kpi")
                for kk, vv in v.items():
                    out += (_expr_lines(kk, vv, level + 1) if kk.endswith("Expression")
                            else [pad + "\t" + f"{kk}: {_tv(vv)}"])
                continue
            out += _expr_lines(k, ex, level)
        elif k == "variations":
            for var in v or []:
                out += [pad + f"variation {_q(var.get('name', 'Variation'))}"]
                if var.get("isDefault"):
                    out.append(pad + "\tisDefault")
                if var.get("relationship"):
                    out.append(pad + f"\trelationship: {var['relationship']}")
                dh = var.get("defaultHierarchy") or {}
                if dh:
                    out.append(pad + f"\tdefaultHierarchy: {_q(dh.get('table'))}.{_q(dh.get('hierarchy'))}")
        elif k == "relatedColumnDetails":
            out.append(pad + "relatedColumnDetails")
            for g in (v or {}).get("groupByColumns") or []:
                out.append(pad + f"\tgroupByColumn: {_q(g.get('groupingColumn') if isinstance(g, dict) else g)}")
        elif k == "alternateOf":
            out.append(pad + "alternateOf")
            for kk, vv in (v or {}).items():
                out.append(pad + f"\t{kk}: {_tv(vv)}")
        elif k == "changedProperties":
            for cp in v or []:
                out.append(pad + f"changedProperty = {cp.get('property') if isinstance(cp, dict) else cp}")
        elif k == "dataAccessOptions":
            out.append(pad + "dataAccessOptions")
            for kk, vv in (v or {}).items():
                out.append(pad + "\t" + (kk if vv is True else f"{kk}: {_tv(vv)}"))
        elif k == "sortByColumn" or k == "groupByColumn":
            out.append(pad + f"{k}: {_q(v)}")
        elif isinstance(v, bool):
            out.append(pad + (k if v else f"{k}: false"))
        elif isinstance(v, (str, int, float)):
            out.append(pad + f"{k}: {_tv(v)}")
        else:
            unknown.append(f"{where}: {k}")
            out.append(pad + f"{k}: {_tv(json.dumps(v))}")
    return out


def _tmsl_tail(d, level):
    pad = "\t" * level
    out = []
    for e in d.get("extendedProperties") or []:
        val = e.get("value")
        out += ["", pad + f"extendedProperty {_q(e['name'])} = "
                + (json.dumps(val) if isinstance(val, (dict, list)) else _tv(val))]
    for a in d.get("annotations") or []:
        out += ["", pad + f"annotation {_q(a['name'])} = " + _expr_text(a.get("value")).replace("\n", " ")]
    return out


def _doc(d, level):
    return ["\t" * level + "/// " + x for x in (d.get("description") or "").split("\n")] if d.get("description") else []


def tmsl_to_tmdl(d, unknown=None):
    """A TMSL database (createOrReplace or model.bim) as TMDL text, every property as TMSL states it. `unknown`, a
    list, is told each property this can only copy as JSON text."""
    unknown = unknown if unknown is not None else []
    db = (d.get("createOrReplace") or d).get("database") or d.get("database") or d
    mod = db.get("model", {}) if "model" in db else db
    L = ["database " + _q(db.get("name") or "Model")]
    for k in ("compatibilityLevel", "compatibilityMode", "language", "collation"):
        if k in db:
            L.append(f"\t{k}: {_tv(db[k])}")
    L += ["", "\tmodel Model"] + _tmsl_props({k: v for k, v in mod.items() if k not in (
        "tables", "relationships", "roles", "perspectives", "cultures", "expressions", "functions", "dataSources",
        "queryGroups")}, 2, unknown, "model") + _tmsl_tail(mod, 2) + [""]
    for t in mod.get("tables", []):
        L += _doc(t, 2) + [f"\t\ttable {_q(t['name'])}"]
        L += _tmsl_props({k: v for k, v in t.items() if k not in ("calculationGroup", "refreshPolicy")}, 3, unknown,
                         f"table {t['name']}")
        if t.get("calculationGroup"):
            cg = t["calculationGroup"]
            L += ["", "\t\t\tcalculationGroup"] + _tmsl_props({k: v for k, v in cg.items()
                                                                if k != "calculationItems"}, 4, unknown, t["name"])
            for i in cg.get("calculationItems", []):
                L += [""] + _doc(i, 4) + _expr_lines(f"calculationItem {_q(i['name'])}", i.get("expression"), 4)
                L += _tmsl_props(i, 5, unknown, f"{t['name']} item {i['name']}")
        for c in t.get("columns", []):
            if c.get("type") == "rowNumber":
                continue
            L += [""] + _doc(c, 3)
            L += (_expr_lines(f"column {_q(c['name'])}", c["expression"], 3) if c.get("expression")
                  else [f"\t\t\tcolumn {_q(c['name'])}"])
            L += _tmsl_props(c, 4, unknown, f"{t['name']}[{c['name']}]") + _tmsl_tail(c, 4)
        for m in t.get("measures", []):
            L += [""] + _doc(m, 3) + _expr_lines(f"measure {_q(m['name'])}", m.get("expression"), 3)
            L += _tmsl_props(m, 4, unknown, f"{t['name']}[{m['name']}]") + _tmsl_tail(m, 4)
        for h in t.get("hierarchies", []):
            L += [""] + _doc(h, 3) + [f"\t\t\thierarchy {_q(h['name'])}"]
            L += _tmsl_props(h, 4, unknown, f"{t['name']} hierarchy {h['name']}") + _tmsl_tail(h, 4)
            for lv in h.get("levels", []):
                L += [""] + _doc(lv, 4) + [f"\t\t\t\tlevel {_q(lv['name'])}"]
                L += [f"\t\t\t\t\tcolumn: {_q(lv.get('column'))}"] + _tmsl_props(
                    {k: v for k, v in lv.items() if k not in ("column", "ordinal")}, 5, unknown,
                    f"{t['name']} level {lv['name']}") + _tmsl_tail(lv, 5)
        for p in t.get("partitions", []):
            src = p.get("source", {})
            L += ["", f"\t\t\tpartition {_q(p.get('name') or t['name'])} = {src.get('type', 'm')}"]
            L += _expr_lines("source", src.get("expression") or src.get("query") or "", 4)
        L += _tmsl_tail(t, 3) + [""]
    for r in mod.get("relationships", []):
        L += [f"\t\trelationship {_q(r.get('name') or 'r')}",
              f"\t\t\tfromColumn: {_q(r['fromTable'])}.{_q(r['fromColumn'])}",
              f"\t\t\ttoColumn: {_q(r['toTable'])}.{_q(r['toColumn'])}"]
        L += _tmsl_props({k: v for k, v in r.items() if k not in ("fromTable", "fromColumn", "toTable", "toColumn")},
                         3, unknown, "relationship") + _tmsl_tail(r, 3) + [""]
    for kind, key in (("role", "roles"), ("perspective", "perspectives"), ("cultureInfo", "cultures"),
                      ("expression", "expressions"), ("function", "functions"), ("dataSource", "dataSources"),
                      ("queryGroup", "queryGroups")):
        for o in mod.get(key, []):
            if kind == "function":
                L += _doc(o, 2) + _expr_lines(f"function {_q(o['name'])}", o.get("expression"), 2) + [""]
            else:
                L += [f"\t\t{kind} {_q(o.get('name') or o.get('folder') or kind)}", ""]   # left out: named only
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- a model, every object as written
class Model:
    """Every object of a model as Nodes: database and model properties, tables (by name), relationships, and the
    model-level objects (role, perspective, cultureInfo, expression, function, dataSource, queryGroup)."""

    def __init__(self):
        self.database, self.model = [], []         # property Nodes
        self.tables = N.CIDict()                    # name -> table Node
        self.relationships = []                     # relationship Nodes
        self.objects = {}                           # kind -> [Node]
        self.unknown = []                           # TMSL properties copied as JSON text

    def add(self, node, where=None):
        kw = node.kw
        if kw == "table":
            self.tables[node.name] = node
        elif kw == "relationship":
            self.relationships.append(node)
        elif kw == "database":
            self.database += [k for k in node.kids if k.kw != "model"]
            for k in node.kids:
                if k.kw == "model":
                    self.add(k)
        elif kw == "model":
            for k in node.kids:
                if k.kw in CHILD_OBJECTS["model"]:
                    if k.kw != "ref":
                        self.add(k)
                else:
                    self.model.append(k)
        elif kw in ("createOrReplace", "create", "alter"):
            for k in node.kids:
                self.add(k)
        elif kw == "annotation" and where == "model":
            self.model.append(node)
        elif kw in CHILD_OBJECTS["model"] and kw != "ref":
            self.objects.setdefault(kw, []).append(node)


def read(source):
    """Every object of a TMDL folder (or the folder around one), a TMDL script, TMSL or model.bim, as a Model."""
    import pathlib
    p = pathlib.Path(source)
    out = Model()
    if p.is_dir():
        folder = p / "definition" if (p / "definition").is_dir() else p
        if not (folder / "tables").is_dir() and not list(folder.glob("*.tmdl")):
            inner = sorted({d.parent for d in p.rglob("tables") if d.is_dir() and len(d.relative_to(p).parts) <= 4})
            if len(inner) == 1:
                folder = inner[0]
            else:
                bims = [b for b in (p / "model.bim", *sorted(p.glob("*.SemanticModel/model.bim"))) if b.is_file()]
                if len(bims) == 1:
                    return read(bims[0])
        for f in sorted(folder.rglob("*.tmdl")):
            where = "model" if f.name == "model.tmdl" else None
            for node in parse(f.read_text(encoding="utf-8-sig")):
                out.add(node, where)
        return out
    text = p.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("{"):
        text = tmsl_to_tmdl(json.loads(text), out.unknown)
    for node in parse(text):
        out.add(node)
    return out


# ---------------------------------------------------------------- what is copied
def excepted(kind, node):
    """The reason this property of a `kind` object isn't copied, or None (it is copied as written)."""
    key = node.key
    for k in ((kind, key), ("*", key), (kind, node.kw), ("*", node.kw)):
        if k in EXCEPTIONS:
            return EXCEPTIONS[k]
    if node.kw == "annotation" and source_text(node.value):
        return EXCEPTIONS[("*", "annotation <source text>")]
    return None


def props(kind, node, unknown=None, where=None):
    """The properties of an object Node as the contract records them: every child that isn't an object the kit writes
    itself, as written ({key, lines}). Source text never goes in (an annotation holding M code or a connection).
    `unknown`, a list, is told a property KNOWN doesn't list (still recorded and copied)."""
    out = []
    skip = CHILD_OBJECTS.get(kind, set())
    for k in node.kids:
        if k.kw in skip:
            continue
        if k.kw == "annotation" and source_text(k.value):
            continue
        if unknown is not None and k.kw not in KNOWN.get(kind, []):
            unknown.append(f"{where or kind}: {k.kw}")
        out.append(k.to_json())
    return out


def doc(node):
    return list(node.doc) if node is not None else []


def write(kind, plist, level, skip=(), keep=()):
    """Contract properties as TMDL lines at `level`, leaving out EXCEPTIONS (unless in `keep`: an exception that
    doesn't apply to this object) and the keys in `skip` (what the kit writes itself on that object)."""
    out = []
    for p in plist or []:
        node = node_of(p)
        if node.kw in skip or (node.kw not in keep and excepted(kind, node)):
            continue
        if node.form == "object" and out and out[-1] != "":
            out.append("")
        out += ["\t" * level + x if x.strip() else "" for x in retag(node, kind).lines(0)]
    return out


def retag(node, where=""):
    """The node with every lineageTag inside it made the kit's own (EXCEPTIONS: identities aren't copied) and every
    sourceLineageTag taken out; everything else as written."""
    import hashlib, uuid
    path = f"{where}/{node.key}"
    kids = []
    for k in node.kids:
        if k.kw == "sourceLineageTag":
            continue
        if k.kw == "lineageTag":
            k = Node("lineageTag: " + str(uuid.UUID(hashlib.sha1(path.encode("utf-8")).hexdigest()[:32])))
        else:
            k = retag(k, path)
        kids.append(k)
    out = Node(node.head, node.doc)
    out.expr, out.kids = list(node.expr), kids
    return out


def node_of(p):
    """A contract property ({key, lines}) as its Node again."""
    nodes = parse("\n".join(p["lines"]))
    return nodes[0] if nodes else Node(p.get("key") or "")


def compare_props(kind, where, script_props, made_props, skip=(), keep=(), kit_adds=()):
    """Errors for every property that differs between the script and the made-up model (EXCEPTIONS and `skip`
    aside; `keep`: an exception that doesn't apply here; `kit_adds`: keys the kit may write when the script has
    none), each naming the object and the property."""
    def table(plist):
        out = {}
        for p in plist:
            if p.kw in skip or (p.kw not in keep and excepted(kind, p)):
                continue
            k, n = p.key, 2
            while k in out:                            # a key written twice (two calendar groups): both compared
                k, n = f"{p.key} #{n}", n + 1
            out[k] = p.text()
        return out
    a, b = table(script_props), table(made_props)
    errs = []
    for k in a:
        if k not in b:
            errs.append(f"{where}: property {k} missing (real model: {_short(a[k])})")
        elif a[k] != b[k]:
            errs.append(f"{where}: property {k} is {_short(b[k])}, real model {_short(a[k])}")
    for k in b:
        if k not in a and k not in kit_adds:
            errs.append(f"{where}: property {k} is not in the real model ({_short(b[k])})")
    return errs


def _short(text, n=80):
    return text if len(text) <= n else text[:n - 3] + "..."


# ---------------------------------------------------------------- references a copied property makes
REF_KEYS = re.compile(r"^(sortByColumn|groupByColumn|column|primaryColumn|associatedColumn|baseColumn|"
                      r"alternateOfColumn)$")
DAX_PROPS = {"formatStringDefinition", "detailRowsDefinition", "defaultDetailRowsDefinition", "noSelectionExpression",
             "multipleOrEmptySelectionExpression", "targetExpression", "statusExpression", "trendExpression"}


def references(plist, home):
    """(columns, dax): the columns a list of contract properties points at ((table, column); a bare name is a column
    of `home`), and the DAX texts they hold (a format string expression, detail rows, KPI expressions)."""
    cols, dax = [], []

    def walk(node):
        if node.form == "value" and REF_KEYS.match(node.kw):
            t, c = tmdl.split_ref(node.value)
            cols.append((t or home, tmdl.unquote(c)))
        if node.form in ("expr", "object") and node.kw in DAX_PROPS and node.value:
            dax.append(node.value)
        if node.kw == "variation":
            return                                      # an exception: never followed
        for k in node.kids:
            walk(k)
    for p in plist or []:
        walk(node_of(p))
    return cols, dax


def rel_ends(node):
    """((table, column), (table, column)) of a relationship Node."""
    f, t = node.child("fromColumn"), node.child("toColumn")
    return (tmdl.split_ref(f.value) if f else (None, None)), (tmdl.split_ref(t.value) if t else (None, None))


def find_relationship(model, r):
    """The relationship Node of `model` that joins the same two columns as tmdl.Relationship `r`."""
    want = tuple(N.key(v or "") for v in tuple(r.from_column) + tuple(r.to_column))
    for node in model.relationships:
        a, b = rel_ends(node)
        if tuple(N.key(v or "") for v in a + b) == want:
            return node
    return None


def inventory():
    """[(object, property, read, copied, compared, why not)]: every property TMDL allows (KNOWN), what the kit does
    with it today. Read: always (as written). Copied and compared: unless on EXCEPTIONS (the reason given)."""
    rows = []
    for kind, keys in KNOWN.items():
        model_level = kind in ("role", "perspective", "cultureInfo", "expression")
        for k in keys:
            why = (EXCEPTIONS.get(("model", kind)) if model_level else None) or EXCEPTIONS.get((kind, k)) or \
                EXCEPTIONS.get(("*", k))
            if kind == "model" and k == "ref":
                why = "written by the kit for the tables it makes"
            rows.append((kind, k, "yes", "no" if why else "yes", "no" if why else "yes", why or ""))
    return rows
