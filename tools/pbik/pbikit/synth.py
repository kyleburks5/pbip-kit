"""Synthetic models: the contract, its approval, the slice, generation and verification (docs/design/synth-to-live.md).

The contract describes a model's structure (tables, typed columns, measures, relationships) and flags what needs a
person's review (Enter-data rows, M code, connection strings, RLS, entity tables). It never copies M code,
connection strings, RLS expressions or row values, except option-table rows a person kept at approval.
"""
import base64, hashlib, json, pathlib, re, tempfile, zlib

from . import dataclass_ as DC, names as N, tmdl

SPECS = pathlib.Path("design") / "specs"
COPY_ROWS = "copy as written"           # v1.13.15: the one-run rule for typed-in rows (synthrun.AUTO)
RESOLUTIONS = {"enter-data": ["synthesize", "drop", COPY_ROWS], "m-code": ["synthesize", "drop"],
               "connection": ["synthesize", "drop"], "rls": ["not reproduced"], "entity": ["synthesize", "drop"],
               "refresh-policy": ["not copied"]}           # v1.13.19: incremental refresh, never copied
ENTITY_RE = re.compile(r"\b(account|member|customer|client|patient|employee|person|people|user|staff|student|"
                       r"contact|vendor|supplier|guest|subscriber)s?\b", re.I)
CONNECTORS = re.compile(r"\b(Sql\.Databases?|Oracle\.Database|Odbc\.\w+|OleDb\.\w+|AnalysisServices\.\w+|"
                        r"Web\.Contents|File\.Contents|Folder\.\w+|SharePoint\.\w+|Snowflake\.\w+|Databricks\.\w+|"
                        r"PowerPlatform\.\w+|Lakehouse\.\w+|Fabric\.\w+|PowerBI\.\w+|AzureStorage\.\w+)\s*\(")
CONN_TEXT = re.compile(r"(Data Source\s*=|Server\s*=|https?://|\\\\[\w.-]+\\)", re.I)
ENTER_DATA = re.compile(r'Binary\.FromText\(\s*"([A-Za-z0-9+/=]+)"')


class ContractError(Exception):
    pass


class HardErrors(ContractError):
    """v1.13.18: every hard error the made-up rows would have, found together: `errors` (plain lines, the table and
    column named) and `kinds` ({kind: count}, synthload.KIND_WORDS), so none is found only after another is fixed."""

    def __init__(self, errors, kinds):
        from .synthload import counts_line
        self.errors, self.kinds = list(errors), dict(kinds)
        super().__init__(counts_line(self.errors, self.kinds) + ": "
                         + "; ".join(f"{k}) {x}" for k, x in enumerate(self.errors, 1)))


def errors_of(e):
    """{errors, kinds} of a ContractError: every hard error for HardErrors, else its one line."""
    if isinstance(e, HardErrors):
        return {"errors": list(e.errors), "kinds": dict(e.kinds)}
    return {"errors": [str(e)], "kinds": {}}


def specs(root):
    return pathlib.Path(root) / SPECS


def read_json(f, default=None):
    f = pathlib.Path(f)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def write_json(f, d):
    f = pathlib.Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(d, indent=2, ensure_ascii=False) + "\n"
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        f.write_text(text, encoding="utf-8")
        return True
    return False


def content_hash(d, skip=("approval", "stamp")):
    """v1.13.15: the versions stamp (kit, Desktop) is never part of what is approved: another machine is warned."""
    body = {k: v for k, v in d.items() if k not in skip}
    return hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- reading a model
def decode_enter_data(source):
    """Rows of an Enter-data partition (Binary.FromText deflated JSON, or a #table literal), else None."""
    m = ENTER_DATA.search(source or "")
    if m:
        try:
            raw = zlib.decompress(base64.b64decode(m.group(1)), -15)
            return json.loads(raw.decode("utf-8"))
        except (ValueError, zlib.error):
            return None
    t = re.match(r"\s*#table\s*\(\s*(?:type table \[[^\]]*\]|\{[^}]*\})\s*,\s*\{(.*)\}\s*\)\s*$", source or "", re.S)
    if t:
        rows = re.findall(r"\{([^{}]*)\}", t.group(1))
        return [[x.strip().strip('"') for x in r.split(",")] for r in rows if r.strip()]
    return None


def _roles_tmdl(texts):
    """[(role, table)] from TMDL role blocks."""
    out, role = [], None
    for text in texts:
        for ln in text.splitlines():
            s = ln.strip()
            if tmdl.level(ln) == 0 and s.startswith("role "):
                role = tmdl.split_decl(s[5:])[0]
            elif s.startswith("tablePermission ") and role:
                out.append((role, tmdl.split_decl(s[len("tablePermission "):])[0]))
    return out


def _from_tmsl(d):
    """A TMSL createOrReplace (JSON) as (tmdl.Model-like, roles, parameters)."""
    db = (d.get("createOrReplace") or d).get("database") or d.get("database") or d
    mod = db.get("model", {})
    model = tmdl.Model(pathlib.Path("."))
    expr = lambda e: "\n".join(e) if isinstance(e, list) else (e or "")          # noqa: E731
    for t in mod.get("tables", []):
        tb = model.tables.setdefault(t["name"], tmdl.Table(t["name"], "tmsl"))
        tb.data_category = t.get("dataCategory")
        tb.hidden, tb.variations_only = bool(t.get("isHidden")), bool(t.get("showAsVariationsOnly"))   # v1.13.11
        tb.annotations = {a["name"]: expr(a.get("value")) for a in t.get("annotations", [])}
        for h in t.get("hierarchies", []):
            tb.hierarchies[h["name"]] = [[lv["name"], lv.get("column")] for lv in h.get("levels", [])]
        for c in t.get("columns", []):
            col = tmdl.Column(t["name"], c["name"], expr(c.get("expression")) or None, "tmsl", 0)
            col.data_type, col.sort_by = c.get("dataType"), c.get("sortByColumn")
            col.source_column = c.get("sourceColumn")
            col.data_category = c.get("dataCategory")
            col.hidden = bool(c.get("isHidden"))
            col.is_key, col.format_string = bool(c.get("isKey")), c.get("formatString")      # v1.13.11
            col.summarize_by = c.get("summarizeBy")
            col.annotations = {a["name"]: expr(a.get("value")) for a in c.get("annotations", [])}
            var = next(iter(c.get("variations") or []), None)
            if var:
                col.variation = {"name": var.get("name"), "relationship": var.get("relationship"),
                                 "defaultHierarchy": "{}.{}".format(*(lambda h: (h.get("table"), h.get("hierarchy")))(
                                     var.get("defaultHierarchy") or {})), "isDefault": bool(var.get("isDefault"))}
            pm = (c.get("extendedProperties") or [])
            pm = next((x.get("value") for x in pm if x.get("name") == "ParameterMetadata"), None)
            col.parameter_metadata = json.dumps(pm) if isinstance(pm, (dict, list)) else pm
            col.group_by = next((g for g in (c.get("relatedColumnDetails") or {}).get("groupByColumns") or []
                                 for g in [g.get("groupingColumn") if isinstance(g, dict) else g] if g), None)
            tb.columns[c["name"]] = col
        if t.get("refreshPolicy"):                        # v1.13.19: read (never copied)
            rp = t["refreshPolicy"]
            tb.refresh_policy = {k: (expr(v) if isinstance(v, (list, str)) else str(v)) for k, v in rp.items()}
        if t.get("calculationGroup"):                     # v1.13.7: copied as is
            cg = t["calculationGroup"]
            tb.calc_group = {"precedence": cg.get("precedence", 0), "items": [
                dict({"name": i["name"], "expression": expr(i.get("expression"))},
                     **({"ordinal": i["ordinal"]} if "ordinal" in i else {}),
                     **({"formatString": expr((i.get("formatStringDefinition") or {}).get("expression"))}
                        if i.get("formatStringDefinition") else {}))
                for i in cg.get("calculationItems", [])]}
        for m in t.get("measures", []):
            ms = tmdl.Measure(t["name"], m["name"], expr(m.get("expression")), "tmsl", 0)
            ms.format_string, ms.data_type = m.get("formatString"), m.get("dataType")
            ms.data_category = m.get("dataCategory")
            tb.measures[m["name"]] = ms
        for p in t.get("partitions", []):
            src = p.get("source", {})
            tb.partitions.append([src.get("type", "m"), expr(src.get("expression") or src.get("query")), 0])
    for r in mod.get("relationships", []):
        rel = tmdl.Relationship(r.get("name", ""), "tmsl", 0)
        rel.from_column, rel.to_column = (r["fromTable"], r["fromColumn"]), (r["toTable"], r["toColumn"])
        rel.both_ways = str(r.get("crossFilteringBehavior", "")).lower() == "bothdirections"
        rel.active = r.get("isActive", True) is not False
        rel.from_card, rel.to_card = r.get("fromCardinality", "many"), r.get("toCardinality", "one")
        rel.join_on_date = r.get("joinOnDateBehavior")
        model.relationships.append(rel)
    model.annotations = {a["name"]: expr(a.get("value")) for a in mod.get("annotations", [])}
    roles = [(ro["name"], tp["name"]) for ro in mod.get("roles", []) for tp in ro.get("tablePermissions", [])]
    params = [e["name"] for e in mod.get("expressions", []) if CONN_TEXT.search(expr(e.get("expression")))
              or '"' in expr(e.get("expression"))]
    return model, roles, params, db.get("name")


def read_model(source):
    """(model, roles, parameters, name) from a TMDL folder, a TMDL createOrReplace script or a TMSL script."""
    p = pathlib.Path(source)
    if p.is_dir():
        model = tmdl.load(p)
        if not model.tables:                    # the folder around the model: one model folder inside it is the model
            inner = sorted({d.parent for d in p.rglob("tables") if d.is_dir() and len(d.relative_to(p).parts) <= 4})
            if len(inner) == 1:
                p = inner[0].parent if inner[0].name == "definition" else inner[0]
                model = tmdl.load(p)
        if not model.tables:                    # v1.13.6: a .SemanticModel saved as model.bim (TMSL), not TMDL
            bims = [b for b in (p / "model.bim", *sorted(p.glob("*.SemanticModel/model.bim"))) if b.is_file()]
            if len(bims) == 1:
                m2, roles, params, _ = _from_tmsl(json.loads(bims[0].read_text(encoding="utf-8-sig")))
                if m2.tables:
                    owner = bims[0].parent
                    return m2, roles, params, (owner.name[:-len(".SemanticModel")]
                                               if owner.name.endswith(".SemanticModel") else owner.name)
        folder = model.folder
        roles = _roles_tmdl(f.read_text(encoding="utf-8-sig") for f in sorted(folder.glob("roles/*.tmdl")))
        roles += _roles_tmdl(f.read_text(encoding="utf-8-sig") for f in sorted(folder.glob("*.tmdl")))
        params = []
        for f in folder.glob("expressions.tmdl"):
            for m in re.finditer(r"^expression\s+(.+?)\s*=(.*)$", f.read_text(encoding="utf-8-sig"), re.M):
                if '"' in m.group(2) or CONN_TEXT.search(m.group(2)):
                    params.append(tmdl.split_decl(m.group(1))[0])
        name = p.name[:-len(".SemanticModel")] if p.name.endswith(".SemanticModel") else p.name
        if not model.tables:
            raise ContractError(f"I found no tables in the model folder {p.name}, so I stopped: export the whole model "
                                "again (TMDL or TMSL) and drop it in the Model folder")
        return model, roles, params, name
    text = p.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("{"):
        out = _from_tmsl(json.loads(text))
        if p.name.lower() == "model.bim" and p.parent.name.endswith(".SemanticModel"):
            out = out[:3] + (p.parent.name[:-len(".SemanticModel")],)
    else:
        ded = script_lines(text)
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "script.tmdl"
            f.write_text("\n".join(ded), encoding="utf-8")
            model = tmdl.Model(pathlib.Path(d))
            tmdl._parse(model, f)
        db = re.search(r"^[ \t]*database[ \t]+(.+?)[ \t]*$", text, re.M)     # a whole-model script names its model
        out = (model, _roles_tmdl(["\n".join(ded)]), [], tmdl.unquote(db.group(1)) if db else p.stem)
    if not out[0].tables:
        raise ContractError(f"I read the model script {p.name} but found no tables in it, so I stopped: it may be cut "
                            "short or not a model script. Export the whole model again (TMDL or TMSL) and drop it in "
                            "the Model folder")
    return out


def refresh_policy(t):
    """v1.13.19: {"said": the policy in words, "source": its query text (date evidence only, never copied)} for a
    table with an incremental-refresh policy or range partitions (a published model's), else None. The policy is
    never copied: the made-up model loads the table as an ordinary query table with one plain partition."""
    rp = getattr(t, "refresh_policy", None)
    kinds = [(p[0] or "").lower() for p in t.partitions]
    if rp is None and "policyrange" not in kinds:
        return None
    rp = rp or {}
    m_part = next((p for p in t.partitions if (p[0] or "").lower() == "m" and p[1]), None)
    src = rp.get("sourceExpression") or (m_part[1] if m_part else "")
    words = []
    if rp.get("rollingWindowPeriods"):
        words.append(f"keeps {rp['rollingWindowPeriods']} {rp.get('rollingWindowGranularity', '')}(s)".replace(" (s)", ""))
    if rp.get("incrementalPeriods"):
        words.append(f"refreshes the last {rp['incrementalPeriods']} {rp.get('incrementalGranularity', '')}(s)")
    if rp.get("pollingExpression"):
        words.append("detects changes")
    n = kinds.count("policyrange")
    if n:
        words.append(f"{n} range partition(s)")
    said = (str(rp.get("policyType") or "basic") + " policy" + (": " + ", ".join(words) if words else ""))
    return {"said": said, "source": src}


TOP_DECL = re.compile(r"^(table|relationship|role)\s")


def _dedent(line, n):
    """`line` with n indentation levels (a tab or 4 spaces each) taken off the front."""
    k = 0
    while n and k < len(line):
        if line[k] == "\t":
            k, n = k + 1, n - 1
        elif line.startswith("    ", k):
            k, n = k + 4, n - 1
        else:
            break
    return line[k:]


def script_lines(text):
    """v1.13.5: a TMDL script in any layout (`createOrReplace` around one object, several objects, or the whole
    database > model > tables nesting) as plain TMDL lines with tables and relationships at the top level. The
    lines above that level (createOrReplace, database, model and their properties) are left out."""
    lines = [ln for ln in text.splitlines() if ln.strip() not in ("createOrReplace", "create", "alter")]
    levels = [tmdl.level(ln) for ln in lines if TOP_DECL.match(ln.strip())]
    if not levels:
        return lines
    top = min(levels)
    return [_dedent(ln, top) if ln.strip() else "" for ln in lines if not ln.strip() or tmdl.level(ln) >= top]


# ---------------------------------------------------------------- the contract
TYPE_FN = {"int64": r"YEAR|MONTH|DAY|QUARTER|WEEKDAY|WEEKNUM|HOUR|MINUTE|SECOND|INT|TRUNC|COUNTROWS|COUNT|COUNTA|"
                     r"DISTINCTCOUNT|DATEDIFF|LEN|RANKX|ROWNUMBER|RANK",
           "dateTime": r"DATE|EOMONTH|EDATE|TODAY|NOW|DATEVALUE|STARTOFMONTH|ENDOFMONTH|STARTOFYEAR|ENDOFYEAR",
           "string": r"FORMAT|CONCATENATE|CONCATENATEX|LEFT|RIGHT|MID|UPPER|LOWER|TRIM|SUBSTITUTE|REPLACE|COMBINEVALUES|"
                     r"UNICHAR|REPT|FIXED",
           "boolean": r"ISBLANK|ISERROR|ISNUMBER|ISTEXT|AND|OR|NOT|CONTAINSSTRING|HASONEVALUE|ISFILTERED",
           "double": r"DIVIDE|AVERAGE|AVERAGEX|SQRT|POWER|LN|LOG|EXP|ROUND|ROUNDUP|ROUNDDOWN|PERCENTILE\.\w+|MEDIAN"}


def _col_type(model, table, name):
    t = model.tables.get(table) if table else None
    c = t.columns.get(name) if t else None
    return c.data_type if c else None


def expr_type(model, expr, home=None):
    """v1.13.5: the data type a DAX expression returns, read from its form (a column it copies, the function it
    starts with, its literals), or None. For columns a script states no type for (DAX tables, calculated columns)."""
    from . import synthtypes as TY                   # v1.13.19: the formula's own structure first; v1.13.20: alone
    if TY.parses(expr):                              # when it reads as DAX (no guess after it: an untyped branch
        return TY.scalar_type(model, expr, home)     # stops, named)
    code, strings = tmdl.strip_dax(expr or "")
    e = code.strip()
    while e.startswith("(") and e.endswith(")"):
        e = e[1:-1].strip()
    if re.match(r"VAR\b", e, re.I):                  # v1.13.11: VAR ... RETURN x: the type of x
        ret = list(re.finditer(r"\bRETURN\b", expr or "", re.I))
        if ret:
            return expr_type(model, (expr or "")[ret[-1].end():], home)
    if re.fullmatch(r"BLANK\s*\(\s*\)", e, re.I):
        return None
    m = re.fullmatch(r"(?:RELATED\s*\(\s*)?('(?:[^']|'')+'|[\w.]+)?\s*\[([^\]]+)\]\s*\)?", e, re.I)
    if m:
        return _col_type(model, tmdl.unquote(m.group(1)) if m.group(1) else home, m.group(2))
    if re.fullmatch(r'""', e):
        return "string"
    if re.fullmatch(r"-?\d+", e):
        return "int64"
    if re.fullmatch(r"-?\d*\.\d+", e):
        return "double"
    if re.fullmatch(r"(TRUE|FALSE)\s*(\(\s*\))?", e, re.I):
        return "boolean"
    fn = re.match(r"([A-Z][A-Z0-9.]*)\s*\(", e, re.I)
    if fn:
        name = fn.group(1).upper()
        for typ, pat in TYPE_FN.items():
            if re.fullmatch(pat, name):
                return typ
        if name in ("IF", "SWITCH", "COALESCE", "IF.EAGER"):
            return branch_type(model, expr, name, home)
    if "&" in e and strings:
        return "string"
    if re.search(r"(?<![<>=!])=(?!=)|<>|>=|<=|[<>]", e) and not re.search(r"[A-Z]\s*\(", e, re.I):
        return "boolean"
    if "/" in e:
        return "double"
    return None


def _call_args(expr, name):
    """The top-level arguments of the first call of `name` in a DAX text (strings kept), or None."""
    m = re.search(r"\b" + re.escape(name) + r"\s*\(", expr or "", re.I)
    if not m:
        return None
    out, depth, cur, j, text = [], 0, "", m.end(), expr
    while j < len(text):
        ch = text[j]
        if ch == '"':
            k = j + 1
            while k < len(text):
                if text[k] == '"' and text[k + 1:k + 2] == '"':
                    k += 2
                    continue
                if text[k] == '"':
                    break
                k += 1
            cur += text[j:k + 1]
            j = k + 1
            continue
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            if depth == 0:
                out.append(cur.strip())
                return out
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
            j += 1
            continue
        cur += ch
        j += 1
    return None


def branch_type(model, expr, fn, home=None):
    """v1.13.11: the type an IF / SWITCH / COALESCE returns: its result branches' type when they agree (whole and
    decimal numbers make a decimal number; a BLANK () branch says nothing), else None."""
    args = _call_args(expr, fn) or []
    fn = fn.upper()
    if fn in ("IF", "IF.EAGER"):
        res = args[1:3]
    elif fn == "SWITCH":
        res = [args[k] for k in range(2, len(args), 2)] + ([args[-1]] if len(args) > 3 and len(args) % 2 == 0 else [])
    else:
        res = args
    types = {expr_type(model, a, home) for a in res if not re.fullmatch(r"\s*BLANK\s*\(\s*\)\s*", a, re.I)}
    if None in types:                                # v1.13.20: a branch that can't be typed: none
        return None
    if types <= {"int64", "double"} and len(types) == 2:
        return "double"
    return types.pop() if len(types) == 1 else None


def branches_disagree(model, expr, home=None):
    """v1.13.13: True when an IF / SWITCH / COALESCE's result branches have types that don't make one type (a whole
    number and a text): the column's type can't be told, and must not be taken from a same-named column."""
    code = tmdl.strip_dax(expr or "")[0].strip()
    fn = re.match(r"(IF|IF\.EAGER|SWITCH|COALESCE)\s*\(", code, re.I)
    if not fn:
        return False
    args = _call_args(expr, fn.group(1)) or []
    name = fn.group(1).upper()
    res = args[1:3] if name in ("IF", "IF.EAGER") else \
        [args[k] for k in range(2, len(args), 2)] + ([args[-1]] if len(args) > 3 and len(args) % 2 == 0 else []) \
        if name == "SWITCH" else args
    types = {expr_type(model, a, home) for a in res if not re.fullmatch(r"\s*BLANK\s*\(\s*\)\s*", a, re.I)}
    if None in types:                                # v1.13.20: a branch that can't be typed counts as disagreeing
        return True
    return len(types) > 1 and not types <= {"int64", "double", "decimal"}


def _named_all(code_with_strings, name):
    """v1.13.11: every expression a DAX table gives the output column `name` (UNION branches name it more than once)."""
    out = []
    for m in re.finditer(r'"' + re.escape(name.replace('"', '""')) + r'"\s*,', code_with_strings, re.I):
        k, depth, j, text = m.end(), 0, m.end(), code_with_strings
        while j < len(text):
            ch = text[j]
            if ch == '"':
                j = text.find('"', j + 1)
                if j < 0:
                    break
            elif ch in "({[":
                depth += 1
            elif ch in ")}]":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                break
            j += 1
        out.append(text[k:j].strip())
    return out


def _named_exprs(code_with_strings):
    """{"name": expression} for `"name", expression` pairs in ADDCOLUMNS / SELECTCOLUMNS / SUMMARIZE / ROW and the
    like (the expression up to the next top-level comma)."""
    out, text = {}, code_with_strings
    for m in re.finditer(r'"((?:[^"]|"")+)"\s*,', text):
        k, depth, j = m.end(), 0, m.end()
        while j < len(text):
            ch = text[j]
            if ch == '"':
                j = text.find('"', j + 1)
                if j < 0:
                    break
            elif ch in "({[":
                depth += 1
            elif ch in ")}]":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                break
            j += 1
        out.setdefault(m.group(1).replace('""', '"'), text[k:j].strip())
    return out


def table_column_type(model, t, col):
    """v1.13.5: the type of a DAX table's column when the script doesn't state it, from where the column comes from:
    the model column it copies (VALUES ( T[C] ), SELECTCOLUMNS ( T, "C", T[C] )), DATATABLE's declared type,
    GENERATESERIES / CALENDAR, or the expression that makes it."""
    from . import synthtypes as TY                   # v1.13.19: the formula's own structure first: the type of the
    found, typ = TY.output_type_told(model, t, col)  # column or value each output column comes from (v1.13.20: when
    if found:                                        # it names the column, its answer stands, even "can't be told")
        return typ
    expr = t.partitions[0][1] if t.partitions else ""
    src = (col.source_column or col.name).strip()
    m = re.fullmatch(r"('(?:[^']|'')+'|[\w.]+)\s*\[([^\]]+)\]", src)
    if m:                                           # sourceColumn: 'Sales'[Region]
        return _col_type(model, tmdl.unquote(m.group(1)), m.group(2))
    name = src[1:-1] if src.startswith("[") and src.endswith("]") else src
    nocomment = re.sub(r"(//|--)[^\n]*", "", expr or "")
    dt_ = re.search(r'"' + re.escape(name) + r'"\s*,\s*(INTEGER|STRING|DOUBLE|CURRENCY|DATETIME|BOOLEAN)\b', nocomment, re.I)
    if dt_ and re.match(r"\s*DATATABLE\b", nocomment, re.I):
        return {"INTEGER": "int64", "STRING": "string", "DOUBLE": "double", "CURRENCY": "decimal",
                "DATETIME": "dateTime", "BOOLEAN": "boolean"}[dt_.group(1).upper()]
    hits = _named_all(nocomment, name)
    for hit in hits:                                 # v1.13.11: every place the table names it, not just the first
        typ = expr_type(model, hit)
        if typ:
            return typ
    if any(branches_disagree(model, hit) for hit in hits):
        return None                                  # v1.13.13: IF ( .., a number, a text ): never a guess by name
    for hit in hits:                                 # a bare [Column]: the column of a table the expression reads
        m = re.fullmatch(r"\s*\[([^\]]+)\]\s*", tmdl.strip_dax(hit)[0])
        if m:
            types = {model.tables[x].columns[m.group(1)].data_type for x in read_tables(model, nocomment, t.name)
                     if m.group(1) in model.tables[x].columns} - {None}
            if len(types) == 1:
                return types.pop()
    lit = constructor_type(nocomment, name, t)
    if lit:
        return lit
    if name.casefold() == "value" and re.search(r"\bGENERATESERIES\s*\(", nocomment, re.I):
        args = re.search(r"GENERATESERIES\s*\((.*)\)", nocomment, re.I | re.S).group(1)
        return "double" if re.search(r"\d\.\d", args) else "int64"
    if name.casefold() == "date" and re.search(r"\bCALENDAR(AUTO)?\s*\(", nocomment, re.I):
        return "dateTime"
    for m in re.finditer(r"('(?:[^']|'')+'|[\w.]+)\s*\[([^\]]+)\]", tmdl.strip_dax(nocomment)[0]):
        if m.group(2).casefold() == name.casefold():  # VALUES ( T[C] ), SUMMARIZE ( T, T[C] ), a table constructor's column
            typ = _col_type(model, tmdl.unquote(m.group(1)), m.group(2))
            if typ:
                return typ
    return None


def read_tables(model, expr, own=None):
    """v1.13.11: the model's tables a DAX expression names ('A b', A[x], or A on its own), other than `own`."""
    code = tmdl.strip_dax(expr or "")[0]
    out = []
    for x in model.tables:
        if x == own:
            continue
        pat = (r"'" + re.escape(x.replace("'", "''")) + r"'") if not re.fullmatch(r"\w+", x) else             r"(?<![\w'\[])" + re.escape(x) + r"(?!\s*\()"
        if re.search(pat, code, re.I):
            out.append(x)
    return out


def constructor_type(expr, name, t):
    """v1.13.11: a column a DAX table constructor ({ ( "a", 1 ), ... } or { "Others" }) makes, typed from its values,
    when the table is only that constructor and the column is its n-th."""
    e = expr.strip()
    if not (e.startswith("{") and e.endswith("}")):
        return None
    rows = re.findall(r"\(([^()]*)\)", e[1:-1]) or [e[1:-1]]
    names = list(t.columns)
    k = next((i for i, x in enumerate(names) if x.casefold() == name.casefold()), None)
    if k is None:
        return None
    types = set()
    for r in rows:
        vals = [v.strip() for v in re.findall(r'"(?:[^"]|"")*"|[^,]+', r)]
        if len(vals) != len(names):
            return None
        v = vals[k]
        types.add("string" if v.startswith('"') else "int64" if re.fullmatch(r"-?\d+", v) else
                  "double" if re.fullmatch(r"-?\d*\.\d+", v) else "boolean" if re.fullmatch(r"TRUE|FALSE", v, re.I)
                  else None)
    return types.pop() if len(types) == 1 and None not in types else None


def infer_types(model):
    """v1.13.5: types the script doesn't state (DAX tables' columns, some calculated columns), from their source.
    Two passes, so a DAX table built from another one gets its types too. Returns {(table, column)} filled."""
    filled = set()
    for _ in range(3):
        for t in model.tables.values():
            calc = bool(t.partitions) and (t.partitions[0][0] or "").lower() == "calculated"
            for col in t.columns.values():
                if col.data_type:
                    continue
                typ = (expr_type(model, col.expression, t.name) if col.expression else
                       table_column_type(model, t, col) if calc else None)
                if typ:
                    col.data_type = typ
                    filled.add((t.name, col.name))
    return filled


def rel_entry(r):
    """A relationship in the contract: its two columns, and (only when not the default) both-way filtering, inactive,
    and the cardinality (v1.13.5)."""
    e = {"from": f"{r.from_column[0]}[{r.from_column[1]}]", "to": f"{r.to_column[0]}[{r.to_column[1]}]"}
    if r.both_ways:
        e["crossFilter"] = "both"
    if not r.active:
        e["active"] = False
    if (r.from_card or "many").lower() != "many":
        e["fromCardinality"] = r.from_card.lower()
    if (r.to_card or "one").lower() != "one":
        e["toCardinality"] = r.to_card.lower()
    if r.join_on_date:                                  # v1.13.11: a date-part-only join, as the model has it
        e["joinOnDate"] = r.join_on_date
    return e


AUTO_MARKS = ("__PBI_LocalDateTable", "__PBI_TemplateDateTable")


def is_auto_date(t):
    """v1.13.11: one of Power BI's own automatic date/time tables (a hidden table per date column, and the hidden
    template they copy): by its annotation, else by its name and its 'shown as variations only' mark."""
    if any(str(t.annotations.get(k, "")).lower() == "true" for k in AUTO_MARKS):
        return True
    return bool(t.variations_only and re.match(r"(LocalDateTable|DateTableTemplate)_", t.name))


SOURCE_LIKE = re.compile(r"\blet\b[\s\S]*\bin\b|Binary\.FromText", re.I)


def kept_annotations(ann):
    """v1.13.11: annotations copied as written, except any that holds source text (M code, a connection)."""
    return {k: v for k, v in (ann or {}).items()
            if not (CONN_TEXT.search(v or "") or CONNECTORS.search(v or "") or SOURCE_LIKE.search(v or ""))}


DATA_SUFFIX = {".abf", ".pbix", ".pbit", ".parquet", ".csv", ".xlsx", ".xls", ".cache", ".db", ".sqlite"}
DATA_DIRS = {".pbi", "data", "cache"}


def data_caches(source):
    """v1.13.6: data files beside a model (a saved PBIP's .pbi/cache.abf, exports), found from their names only: never
    opened, never read. [relative names]."""
    p = pathlib.Path(source)
    base = p if p.is_dir() else p.parent if p.name.lower() == "model.bim" else None
    if base is None:
        return []
    if base.name == "definition":
        base = base.parent
    out = []
    files = base.rglob("*") if p.is_dir() else [*base.glob("*"), *(base / ".pbi").rglob("*")]   # a model.bim: its folder
    for f in sorted(set(files)):
        rel = f.relative_to(base)
        if f.is_file() and (f.suffix.lower() in DATA_SUFFIX or any(x.lower() in DATA_DIRS for x in rel.parts[:-1])):
            out.append(rel.as_posix())
    return out


def input_notes(source, root=None):
    """v1.13.6: what reading this model leaves out, in plain lines: data caches ignored (one line), and a warning when a
    restricted project's model comes as a saved project with a data cache in it."""
    caches = data_caches(source)
    if not caches:
        return []
    shown = ", ".join(caches[:3]) + (f" and {len(caches) - 3} more" if len(caches) > 3 else "")
    out = [f"Ignored {len(caches)} data file(s) beside the model ({shown}): never opened; only the model's "
           "definition was read."]
    try:
        restricted = root is not None and DC.data_class(root) == "restricted"
    except Exception:                            # noqa: BLE001  no project: no class to check
        restricted = False
    if restricted:
        out.append("Warning: this is a restricted project, and the model came as a saved Power BI project with a data "
                   "cache in it. Restricted models should be given as a script only (a TMDL or TMSL script, no "
                   "data): please remove this copy and drop a script instead.")
    return out


def build_contract(source, root=None, notes=None, visual_reads=None):
    """`notes`: a callable told what was left out (data caches ignored, the restricted warning); `visual_reads`
    (v1.13.19):
    [(table, column)] the layout's visuals name, so a column a visual reads counts as read."""
    for x in input_notes(source, root):
        (notes or (lambda *a: None))(x)
    model, roles, params, name = read_model(source)
    infer_types(model)
    auto = {t.name for t in model.tables.values() if is_auto_date(t)}   # v1.13.11: never copied as tables
    from . import synthprops as P                     # v1.13.12: every property as written (copy by default)
    pm = P.read(source)
    unknown = list(pm.unknown)
    src = pathlib.Path(source)
    try:
        rel = str(src.resolve().relative_to(pathlib.Path(root or ".").resolve())).replace("\\", "/")
    except ValueError:
        rel = str(src.resolve())
    tables, flags, m_texts = {}, [], {}

    def flag(kind, table, detail):
        flags.append({"id": f"F{len(flags) + 1}", "kind": kind, "table": table, "detail": detail,
                      "resolution": None})

    for t in model.tables.values():
        if t.name in auto:
            continue
        part = t.partitions[0] if t.partitions else ["", "", 0]
        policy = refresh_policy(t)                     # v1.13.19: an incremental-refresh fact is a query-loaded
        if policy is not None:                         # table: one plain partition, the policy never copied
            part = ["m", policy["source"], 0]
        kind, srcx = (part[0] or "").lower(), part[1] or ""
        entry = {"columns": {}, "measures": {}}
        tnode = pm.tables.get(t.name)
        if tnode is not None:                          # v1.13.12: every property of the table as written
            entry["props"] = P.props("table", tnode, unknown, t.name)
            if tnode.doc:
                entry["doc"] = list(tnode.doc)
            hp = {}
            for hn in tnode.children("hierarchy"):
                hp[hn.name] = {"props": P.props("hierarchy", hn, unknown, f"{t.name} hierarchy {hn.name}"),
                               "levels": {ln.name: dict({"props": P.props("level", ln, unknown, f"{t.name} level "
                                                                                                f"{ln.name}")},
                                                        **({"doc": list(ln.doc)} if ln.doc else {}))
                                          for ln in hn.children("level")}}
                if hn.doc:
                    hp[hn.name]["doc"] = list(hn.doc)
            if hp:
                entry["hierarchyProps"] = hp
        rows = decode_enter_data(srcx) if kind == "m" else None
        entry["source"] = "enter-data" if rows is not None else "calculated" if kind == "calculated" else \
            "m" if kind == "m" else kind or "none"
        if t.data_category:                            # v1.13.5: a date table stays marked as one
            entry["dataCategory"] = t.data_category
        if t.hidden:                                   # v1.13.11: structure as written
            entry["hidden"] = True
        if kept_annotations(t.annotations):
            entry["annotations"] = kept_annotations(t.annotations)
        if t.hierarchies:
            entry["hierarchies"] = {h: [list(x) for x in lv] for h, lv in t.hierarchies.items()}
        if not t.columns and t.measures:               # v1.13.11: a measures-only table, whatever its source
            entry["source"] = "measures"
        for c in t.columns.values():
            col = {"type": c.data_type}                # v1.13.11: never text by default (none: stop at the slice)
            if c.sort_by:
                col["sortBy"] = c.sort_by
            if c.expression:
                col["expression"] = c.expression
            if kind in ("calculated", "calculationgroup") and c.source_column and not c.expression:
                col["sourceColumn"] = c.source_column  # a DAX table's output column ([Value] for a year list)
            if getattr(c, "parameter_metadata", None):  # v1.13.7: a field parameter, copied as is
                col["parameterMetadata"] = c.parameter_metadata
            if getattr(c, "group_by", None):
                col["groupBy"] = c.group_by
            if c.hidden:
                col["hidden"] = True
            for k, v in (("isKey", c.is_key), ("dataCategory", c.data_category), ("formatString", c.format_string),
                         ("summarizeBy", c.summarize_by), ("annotations", kept_annotations(c.annotations))):
                if v:
                    col[k] = v
            if c.variation and N.find(auto, tmdl.split_ref(c.variation.get("defaultHierarchy", "") or "x.y")[0] or ""):
                col["autoDate"] = True                 # v1.13.11: Power BI made a hidden date table for it
            cnode = tnode.child("column", c.name) if tnode is not None else None
            if cnode is not None:                      # v1.13.12: every property as written
                col["props"] = P.props("column", cnode, unknown, f"{t.name}[{c.name}]")
                if cnode.doc:
                    col["doc"] = list(cnode.doc)
            entry["columns"][c.name] = col
        for m in t.measures.values():
            ms = {"expression": m.expression}
            for k, v in (("formatString", m.format_string), ("dataType", m.data_type),
                         ("dataCategory", m.data_category)):
                if v:
                    ms[k] = v
            mnode = tnode.child("measure", m.name) if tnode is not None else None
            if mnode is not None:                      # v1.13.12: every property as written
                ms["props"] = P.props("measure", mnode, unknown, f"{t.name}[{m.name}]")
                if mnode.doc:
                    ms["doc"] = list(mnode.doc)
            entry["measures"][m.name] = ms
        if kind == "calculated":
            entry["expression"] = srcx
        elif kind == "m":
            m_texts[t.name] = srcx                     # v1.13.16: read for date evidence only, never copied
        if getattr(t, "calc_group", None) is not None:  # v1.13.7: a calculation group, copied as is
            entry["source"] = "calculationGroup"
            entry["calculationGroup"] = t.calc_group
        if policy is not None:
            entry["refreshPolicy"] = policy["said"]    # what it was, in words (the policy itself is never copied)
        tables[t.name] = entry
        if not entry["columns"]:
            continue                                   # a measures-only table: nothing to synthesize
        if policy is not None:
            flag("refresh-policy", t.name, "incremental refresh (" + policy["said"] + "); not copied")
        if rows is not None:
            flag("enter-data", t.name, f"{len(rows)} row(s) typed into the model (Enter data)")
            flags[-1]["rows"] = len(rows)
        elif kind == "m":
            used = sorted(set(m.group(1) for m in CONNECTORS.finditer(srcx)))
            flag("m-code", t.name, "Power Query source" + (f" ({', '.join(used)})" if used else ""))
            if used or CONN_TEXT.search(srcx):
                flag("connection", t.name, "connects to an external source; not copied")
        if ENTITY_RE.search(t.name) or any(ENTITY_RE.search(c) for c in entry["columns"] if "name" in c.lower()):
            entry["entity"] = True
            flag("entity", t.name, "looks like account, member or other entity data")
    for p_ in params:
        flag("connection", None, f"model parameter {p_!r} holds a source value; not copied")
    for role, table in roles:
        flag("rls", table, f"row-level security role {role!r} (filter not copied)")
    rels, auto_cols = [], {}
    for r in model.relationships:
        if r.from_column and r.to_column:
            if N.find(auto, r.to_column[0]) or N.find(auto, r.from_column[0]):
                f_ = r.from_column if not N.find(auto, r.from_column[0]) else r.to_column
                auto_cols[f"{f_[0]}[{f_[1]}]"] = {"joinOnDate": r.join_on_date} if r.join_on_date else {}
                continue                               # v1.13.11: an automatic date table's join: said, not copied
            rels.append(rel_entry(r))
            rnode = P.find_relationship(pm, r)
            if rnode is not None:                      # v1.13.12: every property as written
                rels[-1]["props"] = P.props("relationship", rnode, unknown, "relationship "
                                            f"{rels[-1]['from']} -> {rels[-1]['to']}")
    out = {"version": 2, "model": name, "source": rel, "tables": tables, "relationships": rels, "flags": flags,
           "rules": [], "approval": None}
    out["modelProps"] = [n.to_json() for n in pm.model if not (n.kw == "annotation" and P.source_text(n.value))]
    out["databaseProps"] = [n.to_json() for n in pm.database]
    left = {k: sorted(n.name or "" for n in v) for k, v in pm.objects.items() if k != "function"}
    if left:                                           # v1.13.12: left out on purpose (synthprops.EXCEPTIONS), said
        out["leftOut"] = left
    if pm.objects.get("function"):                     # the model's own DAX functions, as written
        out["functionDefs"] = {n.name: {"lines": n.lines(0)} for n in pm.objects["function"]}
    for x in unknown:                                  # copied as written all the same
        (notes or (lambda *a: None))(f"{x}: a property the kit doesn't know yet; copied as written")
    if auto or str(model.annotations.get("__PBI_TimeIntelligenceEnabled", "")).strip() == "1":
        out["autoDateTime"] = {"enabled": str(model.annotations.get("__PBI_TimeIntelligenceEnabled", "")).strip()
                               == "1", "tablesLeftOut": len(auto), "columns": auto_cols}
    from . import synthdates as SD                     # v1.13.16: date-table values by evidence or one choice
    SD.annotate(out, m_texts, visual_reads)
    if src.is_dir():                                   # DAX functions (UDF study G-04): names and the kit's mark
        from . import udf as U
        fns = U.model_functions(model.folder)
        if fns:
            out["functions"] = fns
            out["compatibilityLevel"] = U.compatibility_level(model.folder)
    return out


def option_table(c, f):
    """True when the kit's rule library keeps this table's rows as option labels (a small label + order table)."""
    if f.get("kind") != "enter-data":
        return False
    from . import rules as R
    return any(r.get("resolution") == KEEP_ROWS and R.matches(r, c, f) for r in R.load_library().get("rules", []))


def apply_rules(contract):
    """Pre-fill unresolved flags from the contract's rules (kind, table or '*'). Returns the flags it filled."""
    filled = []
    for f in contract["flags"]:
        if f.get("resolution"):
            continue
        rules = sorted(contract.get("rules", []), key=lambda r: r.get("table") == "*")   # a table's own rule first
        for r in rules:
            if r.get("table") == "*" and option_table(contract, f):
                continue                  # an answer for every table of a kind never reaches an option table (fix 11)
            if r["kind"] == f["kind"] and (r.get("table") == "*" or N.same(r.get("table"), f.get("table"))):
                f["resolution"], f["rule"] = r["resolution"], r["id"]
                filled.append(f)
                break
    return filled


def contract(source, root=".", out=None, library=True, notes=None, layout=None):
    """Write design/specs/contract.json from a model; rules (and resolutions they cover) carry over, then the kit's
    rule library (tools/pbik/rules/library.json) resolves what is still open (library=False: not). `layout` (a dict;
    default the project's design/specs/layout.json): the columns its visuals read count as read (v1.13.19)."""
    out = pathlib.Path(out) if out else specs(root) / "contract.json"
    if layout is None:
        layout = read_json(specs(root) / "layout.json")
    used = [(t, x) for t, x in layout_refs(layout, aggregated=False)] if isinstance(layout, dict) else None
    c = build_contract(source, root, notes, used)
    old = read_json(out)
    if old:
        c["rules"] = old.get("rules", [])
        from . import synthdates as SD                 # v1.13.16: the person's date-values answer holds
        SD.carry_choice(old, c)
    apply_rules(c)
    if library:
        from . import rules as R
        R.apply_library(c)
    write_json(out, c)
    return c, out


def resolve(root, target, resolution, why=None, every=False, cfile=None, out=print):
    """Resolve a flag (by ID) or every flag of a kind; record the rule behind it."""
    cfile = pathlib.Path(cfile) if cfile else specs(root) / "contract.json"
    c = read_json(cfile)
    if c is None:
        raise ContractError("no contract: run `pbik synth contract` first")
    # an answer for every table of a kind never reaches the option tables that keep their labels: those stay as they
    # are (v1.7 live walkthrough fix 11)
    hits = [f for f in c["flags"] if f["id"] == target or (every and f["kind"] == target
                                                             and f.get("resolution") != KEEP_ROWS)]
    if not hits and every and any(f["kind"] == target for f in c["flags"]):
        raise ContractError(f"every {target} table is an option table that keeps its labels")
    if not hits:
        raise ContractError(f"no flag {target!r}")
    for f in hits:
        allowed = allowed_resolutions(c, f)
        if resolution not in allowed:
            raise ContractError(f"{f['id']} ({f['kind']}) can be resolved as: {', '.join(allowed)}")
    rid = f"R{len(c.get('rules', [])) + 1}"
    table = "*" if every else hits[0].get("table")
    rule = {"id": rid, "kind": hits[0]["kind"], "table": table, "resolution": resolution, "why": why or ""}
    c.setdefault("rules", []).append(rule)
    for f in hits:
        f["resolution"], f["rule"] = resolution, rid
        if resolution == KEEP_ROWS and f.get("rows", 0) > OPTION_WARN_ROWS:
            out(f"warning: {f['table']} has {f['rows']} rows (over {OPTION_WARN_ROWS}); keeping them is allowed up to "
                f"{OPTION_MAX_ROWS}, but is it really an option table?")
    c["approval"] = None
    write_json(cfile, c)
    return hits


KEEP_ROWS = "keep rows: option labels"
OPTION_WARN_ROWS = 200                   # kept rows: a warning above this
OPTION_MAX_ROWS = 1000                   # and refused above this


def is_entity(c, table):
    t = N.find(c["tables"], table or "")
    return bool(t and c["tables"][t].get("entity")) or any(
        f["kind"] == "entity" and N.same(f.get("table"), table) for f in c["flags"])


def allowed_resolutions(c, f):
    out = list(RESOLUTIONS.get(f["kind"], []))
    if f["kind"] == "enter-data" and not is_entity(c, f.get("table")) and f.get("rows", 0) <= OPTION_MAX_ROWS:
        out.append(KEEP_ROWS)                    # small option / toggle tables only, never entity data
    return out


def approved(c):
    a = c.get("approval") if c else None
    return bool(a) and a.get("hash") == content_hash(c)


def approve(root, by, ask=None, cfile=None, out=print):
    """Person-only: print what is approved, ask for the model name typed, record by / date / hash."""
    cfile = pathlib.Path(cfile) if cfile else specs(root) / "contract.json"
    c = read_json(cfile)
    if c is None:
        raise ContractError("no contract: run `pbik synth contract` first")
    st = DC.stamp(by)
    open_ = [f["id"] for f in c["flags"] if not f.get("resolution")]
    if open_:
        raise ContractError(f"unresolved flag(s): {', '.join(open_)} (`pbik synth resolve`)")
    out(f"Contract for model {c['model']!r}: {len(c['tables'])} table(s), "
        f"{sum(len(t['columns']) for t in c['tables'].values())} column(s), "
        f"{sum(len(t['measures']) for t in c['tables'].values())} measure(s), {len(c['relationships'])} relationship(s)")
    for f in c["flags"]:
        out(f"  {f['id']} {f['kind']:10} {f.get('table') or '(model)'}: {f['detail']} -> {f['resolution']}")
    from . import synthcheck as SC                   # v1.13.14: never approved while the made-up model won't load
    load = SC.load_errors(root, c)
    if load["errors"]:
        from . import synthload as SL
        raise ContractError("not approved: the made-up model would not load in Desktop, "
                            + SL.counts_line(load["errors"], load["kinds"]) + ": "
                            + "; ".join(f"{k}) {x}" for k, x in enumerate(load["errors"], 1)))
    extra = approve_hooks(c, root, ask, out)
    DC.confirm(f"Approve this contract as {st['by']}?", c["model"], ask)
    for hook in extra:
        hook()
    # v1.13.18: a date table's columns stay as they are unless the person picked a part in the window (recorded in
    # the contract before this approval, so the approval covers each pick)
    c["approval"] = dict(st, hash=content_hash(c))
    write_json(cfile, c)
    if cfile == specs(root) / "contract.json":       # v1.13.9: kept, to say what changes before the next approval
        write_json(specs(root) / APPROVED_FILE, c)
    if cfile == specs(root) / "contract.json":       # v1.13.2: kept per model, for the next report on it
        try:
            from . import packs as PK
            PK.remember(root, out=lambda *a: None)
        except Exception:                             # noqa: BLE001  keeping a copy never stops an approval
            pass
    return c


APPROVED_FILE = "contract.approved.json"      # v1.13.9: the contract as last approved, to say what changed since


def contract_changes(old, new):
    """v1.13.9: plain lines for what differs between the contract a person approved and this one (tables, columns
    and their types, measures and their DAX, relationships, DAX tables, flags)."""
    out = []
    ot, nt = old.get("tables") or {}, new.get("tables") or {}
    for t in sorted(set(nt) - set(ot)):
        out.append(f"table {t} added")
    for t in sorted(set(ot) - set(nt)):
        out.append(f"table {t} removed")
    for t in sorted(set(ot) & set(nt)):
        a, b = ot[t], nt[t]
        for x in sorted(set(b.get("columns") or {}) - set(a.get("columns") or {})):
            out.append(f"{t}: column {x} added")
        for x in sorted(set(a.get("columns") or {}) - set(b.get("columns") or {})):
            out.append(f"{t}: column {x} removed")
        for x in sorted(set(a.get("columns") or {}) & set(b.get("columns") or {})):
            ca, cb = a["columns"][x], b["columns"][x]
            if ca.get("type") != cb.get("type"):
                out.append(f"{t}[{x}]: type {ca.get('type')} is now {cb.get('type')}")
            if (ca.get("expression") or "") != (cb.get("expression") or ""):
                out.append(f"{t}[{x}]: its DAX changed")
            if ca.get("sortBy") != cb.get("sortBy"):
                out.append(f"{t}[{x}]: sorts by {cb.get('sortBy') or 'nothing'} now")
        for m in sorted(set(b.get("measures") or {}) - set(a.get("measures") or {})):
            out.append(f"measure {m} added")
        for m in sorted(set(a.get("measures") or {}) - set(b.get("measures") or {})):
            out.append(f"measure {m} removed")
        for m in sorted(set(a.get("measures") or {}) & set(b.get("measures") or {})):
            if " ".join((a["measures"][m].get("expression") or "").split()) != \
                    " ".join((b["measures"][m].get("expression") or "").split()):
                out.append(f"measure {m}: its DAX changed")
        if " ".join((a.get("expression") or "").split()) != " ".join((b.get("expression") or "").split()):
            out.append(f"table {t}: its DAX changed")
        if a.get("source") != b.get("source"):
            out.append(f"table {t}: loaded another way ({a.get('source')} is now {b.get('source')})")
    key = lambda r: (r.get("from"), r.get("to"))                        # noqa: E731
    orl, nrl = {key(r): r for r in old.get("relationships") or []}, {key(r): r for r in new.get("relationships") or []}
    for k in sorted(set(nrl) - set(orl), key=str):
        out.append(f"relationship {k[0]} -> {k[1]} added")
    for k in sorted(set(orl) - set(nrl), key=str):
        out.append(f"relationship {k[0]} -> {k[1]} removed")
    for k in sorted(set(orl) & set(nrl), key=str):
        if orl[k] != nrl[k]:
            out.append(f"relationship {k[0]} -> {k[1]}: its settings changed")
    of = {(f.get("kind"), f.get("table")): f.get("resolution") for f in old.get("flags") or []}
    nf = {(f.get("kind"), f.get("table")): f.get("resolution") for f in new.get("flags") or []}
    for k in sorted(set(nf) - set(of), key=str):
        out.append(f"new item to decide: {k[0]} on {k[1] or 'the model'}")
    for k in sorted(set(of) & set(nf), key=str):
        if of[k] != nf[k]:
            out.append(f"{k[0]} on {k[1] or 'the model'}: {of[k]} is now {nf[k] or 'undecided'}")
    if old.get("source") != new.get("source"):
        out.append(f"read from another file ({new.get('source')})")
    return out


def changes_since_approval(root, c=None):
    """v1.13.9: (lines, approved_before): what changed since the contract was last approved, or ([], False) when it
    never was. Said before the approval window opens, so a new approval never just appears."""
    old = read_json(specs(root) / APPROVED_FILE)
    c = c if c is not None else read_json(specs(root) / "contract.json")
    if not old or not c:
        return [], False
    if content_hash(old) == content_hash(c):
        return [], True
    return contract_changes(old, c) or ["details only (names written differently, order)"], True


def type_header(source):
    """Column names of an Enter-data partition, in order (its `type table [#"A" = _t, ...]`)."""
    m = re.search(r"type table \[(.*?)\]\s*\)?\s*$", source or "", re.S)
    return [x.strip().strip('#"') for x in re.findall(r'(#"[^"]+"|\w+)\s*=', m.group(1))] if m else None


def kept_rows(c, root, table):
    """{columns, rows} of an Enter-data table, read again from the contract's source, typed per the contract."""
    model = read_model(pathlib.Path(root) / c["source"] if not pathlib.Path(c["source"]).is_absolute()
                       else c["source"])[0]
    t = N.find(model.tables, table)
    src = model.tables[t].partitions[0][1] if t and model.tables[t].partitions else ""
    rows = decode_enter_data(src)
    if rows is None:
        raise ContractError(f"{table}: no Enter-data rows found in {c['source']}")
    cols = type_header(src) or list(c["tables"][table]["columns"])
    types = {k: v["type"] for k, v in c["tables"][table]["columns"].items()}

    def typed(v, col):
        typ = types.get(col)
        if v is None or typ not in ("int64", "double", "decimal"):
            return v
        try:
            return int(v) if typ == "int64" else float(v)
        except ValueError:
            return v
    return {"columns": cols, "rows": [[typed(v, cols[i]) for i, v in enumerate(r)] for r in rows]}


def personal_in_rows(table, x):
    """v1.13.2: why an option table's rows can't be kept as they are (a value or column that looks like personal
    data, or a column on the layer's restricted or warning list), or None."""
    import fnmatch
    from . import personal as P, layers as LY
    pats = [p.lower() for p in LY.restricted_patterns() + LY.warning_patterns()]
    for col in x.get("columns", []):
        if P.HARD_NAMES.search(str(col)) or any(fnmatch.fnmatch(str(col).lower(), p) for p in pats):
            return f"column {col} may hold personal data"
    for i, r in enumerate(x.get("rows", []), 1):
        for v in r:
            kind = P.looks_personal(v) if isinstance(v, str) else None
            if kind:
                return f"row {i} has what looks like {'an' if kind[0] in 'aeiou' else 'a'} {kind}"
    return None


def approve_hooks(c, root, ask, out):
    """Option-table rows (resolution "keep rows: option labels"): print every kept table's rows and ask for
    "KEEP <n>" (n = rows kept). Returns callables run after the main confirmation."""
    keep = [f for f in c["flags"] if f.get("resolution") == KEEP_ROWS]
    for t in list(c["tables"]):
        if c["tables"][t].pop("rows", None) is not None and not any(N.same(f["table"], t) for f in keep):
            pass                                  # rows no longer kept: dropped
    if not keep:
        return []
    found = {}
    for f in keep:
        if KEEP_ROWS not in allowed_resolutions(c, f):
            raise ContractError(f"{f['table']}: rows can't be kept (entity data, or more than {OPTION_MAX_ROWS} rows)")
        found[f["table"]] = kept_rows(c, root, f["table"])
        bad = personal_in_rows(f["table"], found[f["table"]])      # v1.13.2: labels only, never personal data
        if bad:
            raise ContractError(f"{f['table']}: I won't keep these rows: {bad}. Option tables keep only labels; "
                                "this table gets made-up values instead")
        if len(found[f["table"]]["rows"]) > OPTION_WARN_ROWS:
            out(f"warning: {f['table']} keeps {len(found[f['table']]['rows'])} rows (over {OPTION_WARN_ROWS}): is it "
                "really an option table? Read every row before typing KEEP")
    n = sum(len(x["rows"]) for x in found.values())
    for t, x in found.items():
        out(f"Kept rows of {t} ({', '.join(x['columns'])}), in this order:")
        for r in x["rows"]:
            out("    " + " | ".join(str(v) for v in r))

    def keep_them():
        DC.confirm(f"These {n} row(s) go into the synthetic model as they are.", f"KEEP {n}", ask)
        for t, x in found.items():
            c["tables"][t]["rows"] = x
    return [keep_them]


# ---------------------------------------------------------------- the slice
REF_RE = re.compile(r"((?:'(?:[^']|'')+')|[^\[\]\(\),\"'{}:]*?)\[([^\[\]]+)\]")


# v1.13.4: prose in layout.json (alt text, build notes, the plan's reasons, notes) is never read as a field reference:
# "Members [all years]" in alt text is words, not a column
PROSE_KEYS = {"altText", "alt", "notes", "note", "comment", "comments", "description", "build", "nativeTried", "reason",
              "why", "_why", "register", "caption", "tooltipText", "help", "purpose", "question", "title", "subtitle",
              "heading", "summary", "assumptions", "assume", "buildNotes", "descriptions"}
PROSE_ENDS = ("note", "notes", "text", "description", "reason", "why", "comment", "comments", "caption", "help")


def is_prose_key(k):
    """v1.13.5: a layout.json key whose text is words for people (alt text, build notes, descriptions, titles), never
    field references, whatever its exact spelling (buildNote, altText, visualDescription, ...)."""
    kl = str(k).lower().lstrip("_")
    return k in PROSE_KEYS or kl in {x.lower() for x in PROSE_KEYS} or kl.endswith(PROSE_ENDS)


def layout_refs(layout, aggregated=True):
    """[(table or None, name)] named anywhere in layout.json strings (`Table[Column]`, `'T'[C]`, `[Measure]`), except
    prose (PROSE_KEYS: alt text, build notes). aggregated=False (v1.13.22, KF-24): a column only added up on a visual
    (`Sum(T[C])`, `Count(...)`, `Percentile(...)`) isn't named: it is never shown or grouped there."""
    from .objects import AGG_FUNCS
    out = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if not is_prose_key(k):
                    walk(v)
            return
        if isinstance(x, str):
            for m in REF_RE.finditer(x):
                fn = re.search(r"([A-Za-z]+)\s*\(\s*$", x[:m.start()])
                if not aggregated and fn and (fn.group(1).lower() in AGG_FUNCS or fn.group(1).lower() == "percentile"):
                    continue
                t = m.group(1).strip()
                t = t.split("(")[-1].strip() if t else t
                out.append((tmdl.unquote(t) if t else None, m.group(2)))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(layout.get("visuals", []))
    walk(layout.get("pages", {}))
    walk(layout.get("report", {}))                   # v1.13.9: report filters name fields too
    return list(dict.fromkeys(out))


def layout_filter_values(c, layout):
    """v1.13.9: {"Table[Column]": [text values]} the layout's categorical filters keep (report, page and visual
    filters, slicer selections): the made-up rows must hold them, or the filter keeps nothing and the page is blank."""
    out = {}
    lay = layout or {}
    specs_ = list(((lay.get("report") or {}).get("filters")) or [])
    for pg in (lay.get("pages") or {}).values():
        specs_ += list((pg or {}).get("filters") or [])
    for v in lay.get("visuals") or []:
        specs_ += list(v.get("filters") or [])
        if isinstance(v.get("selection"), dict):
            specs_.append(v["selection"])
    for f in specs_:
        if not isinstance(f, dict) or f.get("op") or f.get("invert"):
            continue
        t, col = split_field(f.get("field") or "")
        t = tmdl.unquote(t.strip()) if t else t
        vals = f.get("values") if isinstance(f.get("values"), list) else             [f.get("value")] if "value" in f else []
        vals = [x for x in vals if isinstance(x, (str, int, float)) and not isinstance(x, bool) and x != ""]
        tt = N.find(c["tables"], t or "") if t else None
        cc = N.find(c["tables"][tt].get("columns") or {}, col) if tt else None
        if not vals or not cc:
            continue
        got = out.setdefault(f"{tt}[{cc}]", [])
        got += [x for x in vals if x not in got]
    return out


TREND_ROLES = {"Category", "X", "Axis", "TrendVisualCategory"}     # the axis of a trend or a small chart in a card


def trend_refs(layout):
    """[(table or None, name)] bound on a trend axis anywhere in layout.json: a chart's Category / X / Axis, a card's
    trend axis (TrendVisualCategory, or the visual's `trend.axis`), a UDF card's `trend` field (v1.12.2)."""
    out = []

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for k in ("field", "column"):
                if isinstance(x.get(k), str):
                    yield x[k]
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)

    for v in layout.get("visuals", []):
        b = v.get("bindings") or {}
        found = [x for r, items in b.items() if r in TREND_ROLES for x in strings(items)]
        found += list(strings((v.get("trend") or {}).get("axis")))
        found += list(strings((v.get("udfCard") or {}).get("trend")))
        for text in found:
            for m in REF_RE.finditer(text):
                t = m.group(1).strip()
                t = t.split("(")[-1].strip() if t else t
                out.append((tmdl.unquote(t) if t else None, m.group(2)))
    return list(dict.fromkeys(out))


def trend_dates(c, layout, planned=None):
    """["Table[Column]"] of the date columns layout.json draws a trend over (see trend_refs)."""
    ix, out = Index(c, planned), []
    for table, name in trend_refs(layout):
        hit = ix.resolve(table, name)
        if hit and hit[0] == "column":
            col = c["tables"][hit[1]]["columns"].get(hit[2]) or {}
            if col.get("type") == "dateTime":
                out.append(f"{hit[1]}[{hit[2]}]")
    return sorted(set(out))


class Index:
    """Case-insensitive lookups over a contract (and planned measures)."""

    def __init__(self, c, planned=None):
        self.c, self.planned = c, planned or {}

    def table(self, name):
        return N.find(self.c["tables"], name)

    def column(self, table, name):
        t = self.table(table)
        return (t, N.find(self.c["tables"][t]["columns"], name)) if t else (None, None)

    def measure(self, name, table=None):
        """(home table, measure name, planned?) or None."""
        homes = [(t, N.find(tb["measures"], name)) for t, tb in self.c["tables"].items()]
        homes = sorted((h for h in homes if h[1]), key=lambda h: not (table and N.same(h[0], table)))
        if homes:                                     # the named table first
            return homes[0][0], homes[0][1], False
        p = N.find(self.planned, name)
        if p:
            return self.planned[p].get("table", "_Measures"), p, True
        return None

    def resolve(self, table, name, home=None):
        """('column', table, name) / ('measure', table, name) / ('planned', table, name) / None. v1.13.6: a name with
        no table in a calculated column (`home`) is that table's own column first, as in DAX."""
        if not table and home:
            t, col = self.column(home, name)
            if col:
                return "column", t, col
        if table:
            t, col = self.column(table, name)
            if col:
                return "column", t, col
        m = self.measure(name)
        if m:
            return ("planned" if m[2] else "measure"), m[0], m[1]
        return None


def _expr_refs(ix, expr, slice_, home=None):
    """Add what a DAX expression uses to the slice; return newly added measures (to follow). `home`: the table of a
    calculated column, where a bare [Name] is looked up first."""
    refs, variables, strings = tmdl.references(expr)
    new = []
    code = tmdl.strip_dax(expr or "")[0]
    for t in ix.c["tables"]:
        pat = r"'" + re.escape(t.replace("'", "''")) + r"'" if not re.fullmatch(r"\w+", t) else r"\b" + re.escape(t) + r"\b"
        if re.search(pat, code, re.I):
            slice_.setdefault(t, {"columns": [], "measures": []})
    for table, name in refs:
        if table and N.ci_in(table, variables):
            continue
        hit = ix.resolve(table, name, home)
        if not hit:
            continue
        kind, t, n = hit
        entry = slice_.setdefault(t, {"columns": [], "measures": []})
        key = "columns" if kind == "column" else "measures"
        if n not in entry[key]:
            entry[key].append(n)
            if kind != "column":
                new.append((t, n, kind == "planned"))
    return new


def _engine_refs(ix, deps, key, slice_):
    """v1.13.7: add what the engine says an object uses (enginedeps.parse) to the slice; return new measures to follow,
    like _expr_refs. None when the engine has no rows for this object (then the text is read instead)."""
    if not deps or key not in deps:
        return None
    new = []
    for kind, t, n in deps[key]:
        t = ix.table(t)
        if not t:
            continue
        entry = slice_.setdefault(t, {"columns": [], "measures": []})
        if kind == "table":
            continue
        if kind == "column":
            n = N.find(ix.c["tables"][t]["columns"], n)
            if n and n not in entry["columns"]:
                entry["columns"].append(n)
        elif kind == "measure":
            hit = ix.measure(n, t)
            if hit and hit[1] not in slice_.setdefault(hit[0], {"columns": [], "measures": []})["measures"]:
                slice_[hit[0]]["measures"].append(hit[1])
                new.append((hit[0], hit[1], hit[2]))
    return new


def with_planned_columns(c, g):
    """generate.json `plannedColumns` {table: {column: {expression, dataType}}}: calculated columns the plan adds to the
    made-up model (a "top 4 + Other" group, a band), merged into the contract in memory only (the approval hash is taken
    before). The table must be in the model; a name the model already has is an error (v1.12)."""
    for t, cols in (g.get("plannedColumns") or {}).items():
        if t not in c["tables"]:
            raise ContractError(f"plannedColumns names table {t!r}, which the model doesn't have")
        for name, spec in cols.items():
            if name in c["tables"][t]["columns"]:
                raise ContractError(f"plannedColumns {t}[{name}]: the model already has that column")
            if not spec.get("expression"):
                raise ContractError(f"plannedColumns {t}[{name}] needs an expression (DAX)")
            c["tables"][t]["columns"][name] = {"type": spec.get("dataType", "string"), "expression": spec["expression"],
                                              "planned": True, **({"sortBy": spec["sortBy"]} if spec.get("sortBy") else {})}
    return c


def report_slice(root, c, layout):
    """v1.13.21: what `synth run` makes for a layout: slice_contract's tables, columns and measures, plus every column
    a formula in it reads without naming its table (synthreads: [Name] inside FILTER ( Table, ... )), the columns its
    DAX tables copy and its tables' marked keys. None when the layout names no field of the model."""
    from . import synthreads as RD, synthprops as P
    if not isinstance(layout, dict) or not (layout_refs(layout) or date_level_refs(layout)):
        return None
    planned = report_measures(root, layout, c)
    also = [split_field(ref) for ref, _ in date_level_refs(layout)]
    also = [(tmdl.unquote((t or "").strip()), x) for t, x in also]
    while True:
        sl, _ = slice_contract(c, layout, planned, also=also)
        if not sl:
            return None
        r = RD.Reader(c)
        for m in planned.values():
            r.expr(m.get("expression"))
        more = []
        for t, e in sl.items():
            tb = c["tables"][t]
            for m in e["measures"]:
                r.expr((tb["measures"].get(m) or {}).get("expression"))
                for d in P.references((tb["measures"].get(m) or {}).get("props"), t)[1]:
                    r.expr(d)
            for x in e["columns"]:
                if tb["columns"][x].get("expression"):
                    r.expr(tb["columns"][x]["expression"], home=t)
            if tb.get("source") == "calculated" and tb.get("expression") and not tb.get("calculationGroup"):
                r.expr(tb["expression"])
                more += [p for src in r.lineage(t).values() for p in src]
            more += [(t, x) for x, col in tb["columns"].items() if col.get("isKey")]
            more += [(t, d) for row in (c.get("dateChoices") or {}).get("columns") or []      # a year needs its date
                     if row["table"] == t and row["column"] in e["columns"] for d in row.get("dates") or [row["from"]]]
        more = [(t, x) for t, x in sorted(set(more) | r.read)
                if t in sl and x in c["tables"][t]["columns"] and x not in sl[t]["columns"]]
        if not more:
            return sl
        also = also + more


def cut(c, sl):
    """A copy of contract c with only the slice `sl`'s tables, columns and measures, the relationships between them, and
    the flags and date choices about them (sl None: the whole contract)."""
    sub = json.loads(json.dumps(c))
    if sl is None:
        return sub
    sub["tables"] = {t: v for t, v in sub["tables"].items() if t in sl}
    for t, tb in sub["tables"].items():
        keep = set(sl[t]["columns"])
        tb["columns"] = {x: v for x, v in tb["columns"].items() if x in keep}
        tb["measures"] = {m: v for m, v in (tb.get("measures") or {}).items() if m in sl[t]["measures"]}
    sub["relationships"] = [r for r in sub["relationships"] if all(
        x in (sub["tables"].get(t) or {"columns": {}})["columns"] for t, x in map(split_field, (r["from"], r["to"])))]
    sub["flags"] = [f for f in sub.get("flags") or [] if not f.get("table") or f["table"] in sl]
    from . import synthdates as SD
    SD.narrow(sub, sl)
    return sub


def slice_contract(c, layout, planned=None, deps=None, used=None, also=()):
    """{table: {columns, measures}}: the fields layout.json uses, the measures they need, keys and sort-by columns.
    Also returns names layout.json uses that are in neither the contract nor the planned measures. v1.13.7: `deps`, the
    engine's dependency map (enginedeps.read), replaces reading the DAX text for every object it covers; an object it
    doesn't cover (one the engine couldn't resolve) is read from the text. `used`, a list, is told each object read
    from the text while `deps` was given. `also` (v1.13.21): [(table, column)] to follow beside the layout's."""
    bad = sorted({p.get("table") for p in (planned or {}).values() if p.get("table") and p["table"] not in c["tables"]})
    if bad:                                          # a planned measure's home table must be in the model (v1.12)
        raise ContractError(f"planned measures name table(s) the model doesn't have: {', '.join(bad)}; give them a table "
                            f"the model has (layout.json measureTable, e.g. {next(iter(c['tables']), '?')})")
    ix, out, missing, todo = Index(c, planned), {}, [], []
    for table, name in list(layout_refs(layout)) + list(also):
        hit = ix.resolve(table, name)
        if not hit:
            missing.append(f"{table}[{name}]" if table else f"[{name}]")
            continue
        kind, t, n = hit
        e = out.setdefault(t, {"columns": [], "measures": []})
        key = "columns" if kind == "column" else "measures"
        if n not in e[key]:
            e[key].append(n)
            if kind != "column":
                todo.append((t, n, kind == "planned"))
    done_cols, done_tables = set(), set()
    while True:                                      # v1.13.5: followed to the end, whatever pulls in what
        while todo:
            t, n, is_planned = todo.pop()
            expr = ((planned or {}).get(n, {}).get("expression") if is_planned
                    else c["tables"][t]["measures"][n]["expression"])
            got = _engine_refs(ix, deps, ("measure", t, n), out)
            if got is None and deps is not None and used is not None:
                used.append(f"[{n}]")
            todo += got if got is not None else _expr_refs(ix, expr, out)
        grew = False
        for t in list(out):                         # a DAX table: all its columns and what its DAX reads
            tb = c["tables"].get(t) or {}
            if tb.get("source") == "calculated" and tb.get("expression") and t not in done_tables:
                done_tables.add(t)
                grew = True
                for cn in tb["columns"]:
                    if cn not in out[t]["columns"]:
                        out[t]["columns"].append(cn)
                got = _engine_refs(ix, deps, ("table", t, t), out)
                if got is None and deps is not None and used is not None:
                    used.append(t)
                todo += got if got is not None else _expr_refs(ix, tb["expression"], out)
            if tb.get("calculationGroup") and t not in done_tables:     # v1.13.7: every column and item, as is
                done_tables.add(t)
                grew = True
                for cn in tb["columns"]:
                    if cn not in out[t]["columns"]:
                        out[t]["columns"].append(cn)
                for it in tb["calculationGroup"].get("items", []):
                    got = _engine_refs(ix, deps, ("item", t, it["name"]), out)
                    todo += got if got is not None else _expr_refs(ix, it["expression"], out)
        for col_owner in list(out):                 # calculated columns' own references (to the end), sort-by columns
            cols = c["tables"][col_owner]["columns"] if col_owner in c["tables"] else {}
            for cn in list(out[col_owner]["columns"]):
                if (col_owner, cn) in done_cols:
                    continue
                done_cols.add((col_owner, cn))
                grew = True
                if cols.get(cn, {}).get("expression"):
                    got = _engine_refs(ix, deps, ("column", col_owner, cn), out)
                    if got is None and deps is not None and used is not None:
                        used.append(f"{col_owner}[{cn}]")
                    todo += got if got is not None else _expr_refs(ix, cols[cn]["expression"], out, home=col_owner)
                sb = cols.get(cn, {}).get("sortBy")
                if sb and N.find(cols, sb) and N.find(cols, sb) not in out[col_owner]["columns"]:
                    out[col_owner]["columns"].append(N.find(cols, sb))
                todo += _prop_refs(ix, cols.get(cn, {}).get("props"), col_owner, out, f"{col_owner}[{cn}]")
        for t in list(out):                         # v1.13.12: what the copied properties point at stays in the slice
            tb = c["tables"].get(t) or {}
            if (t, None) not in done_cols:
                done_cols.add((t, None))
                grew = True
                todo += _prop_refs(ix, tb.get("props"), t, out, t)
                for h, levels in (tb.get("hierarchies") or {}).items():
                    for _, cn in levels:
                        hit = ix.column(t, cn or "")
                        if not hit[1]:
                            raise ContractError(f"{t}: hierarchy {h} has a level on column {cn}, which the model "
                                                "script doesn't have, so I stopped")
                        if hit[1] not in out[t]["columns"]:
                            out[t]["columns"].append(hit[1])
                    hp = (tb.get("hierarchyProps") or {}).get(h) or {}
                    todo += _prop_refs(ix, hp.get("props"), t, out, f"{t} hierarchy {h}")
            for m in out[t]["measures"]:
                if (t, "measure", m) not in done_cols and m in (tb.get("measures") or {}):
                    done_cols.add((t, "measure", m))
                    grew = True
                    todo += _prop_refs(ix, tb["measures"][m].get("props"), t, out, f"[{m}]")
        for t in bridge_tables(c, out):              # tables on the relationship path between two used tables
            out.setdefault(t, {"columns": [], "measures": []})
            grew = True
        for r in c["relationships"]:
            (ft, fc), (tt, tc) = split_field(r["from"]), split_field(r["to"])
            if ft in out and tt in out:
                for t, col in ((ft, fc), (tt, tc)):
                    if col not in out[t]["columns"]:
                        out[t]["columns"].append(col)
                        grew = True
        if not grew and not todo:
            break
    for t, e in out.items():                         # v1.13.7: a date table keeps its date column (marked, whole)
        tb = c["tables"].get(t) or {}
        dts = [x for x, v in tb.get("columns", {}).items() if v.get("type") == "dateTime" and not v.get("expression")]
        if dts and ((tb.get("dataCategory") or "").lower() == "time" or re.fullmatch(
                r"(dim[ _]?)?(date|dates|calendar)([ _]?(dim|table))?", t.strip(), re.I)):
            pick = next((x for x in dts if x.casefold() == "date"), dts[0])
            if pick not in e["columns"]:
                e["columns"].append(pick)
    for t, e in out.items():                         # a table referenced on its own needs one column
        if not e["columns"] and c["tables"].get(t, {}).get("columns"):
            e["columns"].append(next(iter(c["tables"][t]["columns"])))
        order = list(c["tables"][t]["columns"]) + list(c["tables"][t]["measures"]) + list(planned or {})
        for k in ("columns", "measures"):            # contract order, so files don't move between runs
            e[k].sort(key=lambda x: order.index(x) if x in order else len(order))
    return {t: out[t] for t in sorted(out)}, list(dict.fromkeys(missing))


def _prop_refs(ix, plist, home, out, where):
    """v1.13.12: the columns a copied property points at (sortByColumn, groupByColumn, a level's or a calendar's
    column, ...), added to the slice `out`; the DAX it holds (a format string expression, detail rows) read for
    references like any measure's. A column that isn't in the model stops, naming the property: a property is never
    dropped because what it points at isn't there."""
    from . import synthprops as P
    cols, dax = P.references(plist, home)
    todo = []
    for t, cn in cols:
        tt, hit = ix.column(t, cn)
        if not hit:
            raise ContractError(f"{where}: a property points at {t}[{cn}], which the model script doesn't have (or is "
                                "one of Power BI's own date tables), so I stopped rather than drop it")
        e = out.setdefault(tt, {"columns": [], "measures": []})
        if hit not in e["columns"]:
            e["columns"].append(hit)
    for expr in dax:
        todo += _expr_refs(ix, expr, out, home=home)
    return todo


def bridge_tables(c, used):
    """v1.13.5: tables not yet in `used` that sit on the shortest relationship path (either direction, active or not)
    between two used tables: a bridge between members and groups, a dimension between two facts."""
    adj = {}
    for r in c["relationships"]:
        a, b = split_field(r["from"])[0], split_field(r["to"])[0]
        if a and b and a != b:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
    used = [t for t in used if t in adj]
    add = set()
    for i, a in enumerate(used):
        prev, todo = {a: None}, [a]
        while todo:                                     # breadth first: the shortest path to every table
            nxt = []
            for t in todo:
                for u in sorted(adj.get(t, ())):
                    if u not in prev:
                        prev[u] = t
                        nxt.append(u)
            todo = nxt
        for b in used[i + 1:]:
            t = prev.get(b) if b in prev else None
            while t is not None and t != a:
                if t not in used:
                    add.add(t)
                t = prev[t]
    return sorted(add)


def split_field(text):
    m = re.fullmatch(r"(.+)\[(.+)\]", text)
    return (m.group(1), m.group(2)) if m else (None, text)


def load_contract(root, need_approval=True):
    c = read_json(specs(root) / "contract.json")
    if c is None:
        raise ContractError("no contract: run `pbik synth contract` first")
    if need_approval and not approved(c):
        raise ContractError("the contract isn't approved (or changed since): a person runs `pbik synth approve --by`")
    return c


def deps_for(c, planned=None, timeout=None):
    """v1.13.7: {method, deps, ...} from enginedeps.read: the engine's dependency map, cached by the definition's
    fingerprint; {method: "text", deps: None, why} when the engine can't be used."""
    from . import enginedeps as E
    return E.read(c, planned, timeout=timeout)


def report_measures(root, layout, c):
    """v1.13.9: report-level measures (a reference's, in layout.json `reportMeasures`, and the ones the project's own
    report defines in reportExtensions.json), as planned-measure entries homed on a model table. The check follows
    what they use into the model; they are never written into the made-up model (they live in the report)."""
    from .fromreport import report_measures as from_files
    out = dict((layout or {}).get("reportMeasures") or {})
    for rep_ in sorted(pathlib.Path(root).glob("*.Report")) if root else []:
        for k, v in from_files(rep_).items():
            out.setdefault(k, v)
    home = next((t for t, tb in c["tables"].items() if tb.get("measures")), next(iter(c["tables"]), None))
    if isinstance(layout, dict) and layout.get("visuals"):    # v1.13.22: kit-written measures, and the model
        from . import kitmeasures as KM                      # measure a near match may use, are followed too
        km = KM.resolve(c, layout, KM.answers(root), report_ms=out)
        for k, e in km["write"].items():
            out.setdefault(k, {"expression": e["expression"], "table": e["table"], "kit": True})
        for a in km["ask"]:
            out.setdefault(a["wanted"], {"expression": f"[{a['closest']}]", "table": home, "alias": True})
        for k, m in KM.renames(km).items():
            out.setdefault(k, {"expression": f"[{m}]", "table": home, "alias": True})
    fixed = {}
    for k, v in out.items():
        if any(N.find(tb.get("measures") or {}, k) for tb in c["tables"].values()):
            continue                                  # a model measure of that name wins (as in Desktop)
        e = dict(v)
        if not N.find(c["tables"], e.get("table") or ""):
            e["table"] = home
        else:
            e["table"] = N.find(c["tables"], e["table"])
        fixed[k] = e
    return fixed


def with_report_measures(root, layout, c, planned):
    """The planned measures plus the report-level ones (planned win on a name clash)."""
    return dict(report_measures(root, layout, c), **(planned or {}))


AUTO_LEVELS = ("Year", "Quarter", "Month", "Day")


def date_level_refs(layout):
    """v1.13.11: [(Table[Column], level)] for layout bindings {dateLevel: "Table[Column]", level: "Year"}: a level of
    the automatic date/time hierarchy Power BI gives a date column."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("dateLevel") and x.get("level"):
                out.append((x["dateLevel"], x["level"]))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(layout.get("visuals", []))
    return out


def auto_date_name(table, column):
    return f"Date ({column})"


def auto_date_levels(c, layout, sl):
    """{"Table[Column]": {table, levels, joinOnDate}} for the date levels the layout uses. Refuses a level of a column
    that has no automatic date levels in the model, or a level Power BI doesn't make."""
    out = {}
    for ref, level in date_level_refs(layout):
        m = REF_RE.fullmatch(ref.strip())
        t, col = (tmdl.unquote(m.group(1).strip()), m.group(2)) if m else (None, None)
        tt = N.find(c["tables"], t or "")
        cn = N.find(c["tables"][tt]["columns"], col) if tt else None
        if not cn:
            raise ContractError(f"layout.json uses the {level} level of {ref}, which the model doesn't have")
        info = c["tables"][tt]["columns"][cn]
        if not info.get("autoDate") or info.get("type") != "dateTime":
            raise ContractError(f"layout.json uses the {level} level of {ref}, but that column has no automatic "
                                "date levels in the model (automatic date/time is off for it)")
        lv = next((x for x in AUTO_LEVELS if x.casefold() == str(level).casefold()), None)
        if not lv:
            raise ContractError(f"{ref}: {level!r} isn't one of the automatic date levels ({', '.join(AUTO_LEVELS)})")
        key = f"{tt}[{cn}]"
        e = out.setdefault(key, {"table": auto_date_name(tt, cn), "levels": [], "joinOnDate": (
            (c.get("autoDateTime") or {}).get("columns", {}).get(key, {}).get("joinOnDate") or "datePartOnly")})
        if lv not in e["levels"]:
            e["levels"].append(lv)
        if tt in sl and cn not in sl[tt]["columns"]:
            sl[tt]["columns"].append(cn)
    for e in out.values():
        e["levels"].sort(key=AUTO_LEVELS.index)
    return out


def unknown_type_words(unknown):
    return ("I couldn't work out the data type of " + ", ".join(unknown) + " from the model script (it states none, "
            "and where the column comes from doesn't say), so I stopped rather than guess. Export the model again with "
            "its data types (as Desktop saves it) and drop it in the Model folder.")


def slice_(root, layout_path):
    c = load_contract(root)
    gf = specs(root) / "generate.json"
    from . import synthvalues as SV
    g = read_json(gf, {"seed": 1, "dateRange": SV.default_range(), "hints": {}, "plannedMeasures": {},
                       "deviations": []})
    chash = content_hash(c)                          # the approved contract, before planned columns join it
    with_planned_columns(c, g)
    lay = read_json(layout_path)
    rms = report_measures(root, lay, c)              # v1.13.9: report-level measures are followed, not "not found"
    planned = dict(rms, **(g.get("plannedMeasures") or {}))
    dep = deps_for(c, planned)                       # v1.13.7: the engine's map (cached), else the DAX text
    sl, missing = slice_contract(c, lay, planned, dep.get("deps"))
    if rms:
        g["reportMeasures"] = {k: v for k, v in rms.items() if not N.ci_in(k, g.get("plannedMeasures") or {})}
    else:
        g.pop("reportMeasures", None)
    for f in c["flags"]:
        if f.get("resolution") == "drop" and f.get("table") in sl:
            sl.pop(f["table"])
    for t, e in sl.items():                          # v1.13.11: a table's hierarchies come whole, as written
        tcols = c["tables"].get(t, {}).get("columns", {})
        for levels in (c["tables"].get(t, {}).get("hierarchies") or {}).values():
            for _, cn in levels:
                hit = N.find(tcols, cn or "")
                if hit and hit not in e["columns"]:
                    e["columns"].append(hit)
        e["columns"].sort(key=lambda x: list(tcols).index(x) if x in tcols else len(tcols))
    unknown = [f"{t}[{x}]" for t, e in sl.items() for x in e["columns"]
               if not (c["tables"].get(t, {}).get("columns", {}).get(x) or {}).get("type")]
    if unknown:                                      # v1.13.11: never a guessed type (rule: the script is the truth)
        raise ContractError(unknown_type_words(unknown))
    g["slice"], g["contractHash"] = sl, chash
    g["dependencies"] = dep["method"]
    autos = auto_date_levels(c, lay, sl)             # v1.13.11: Power BI's own date levels, from one hidden date table
    if autos:
        g["autoDates"] = autos
        g.setdefault("notes", [])
        g["notes"] = [x for x in g["notes"] if not x.startswith("date levels:")] + [
            "date levels: " + "; ".join(f"{k}'s {' and '.join(v['levels'])} come from one hidden date table "
                                        f"'{v['table']}' in the made-up model" for k, v in autos.items())
            + " (Power BI's own automatic date tables aren't copied: Desktop doesn't rebuild them from a script; "
              "the real model keeps its own)"]
    else:
        g.pop("autoDates", None)
    fv = {k: v for k, v in layout_filter_values(c, lay).items() if split_field(k)[0] in sl}
    if fv:                                           # v1.13.9: the values the layout's filters keep are made
        g["filterValues"] = fv
    else:
        g.pop("filterValues", None)
    from . import synthfit as SF                     # v1.13.23: the years the report shows, the ranges it declares
    for k, v in (("shownYears", sorted(SF.shown_years(lay))),
                 ("expect", {x.get("id"): x["expect"] for x in lay.get("visuals") or [] if x.get("expect")})):
        if v:
            g[k] = v
        else:
            g.pop(k, None)
    said = SV.fit_dates(c, g)                        # v1.13.5: real years; the model's own calendar's dates
    if said:
        g.setdefault("notes", [])
        g["notes"] = [x for x in g["notes"] if not x.startswith("dates run")] + [said]
    td = trend_dates(c, read_json(layout_path), g.get("plannedMeasures"))   # v1.12.2: at least 12 periods for these
    if td:
        g["trendDates"] = td
    else:
        g.pop("trendDates", None)
    write_json(gf, g)
    return g, missing
