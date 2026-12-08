"""The v1.13.5 made-up fixture (model.tmdl, a whole-model TMDL script) in the two other forms a model arrives in, for
the v1.13.6 input-route tests: a saved project's .SemanticModel folder (definition/ with one file per table, plus a
.pbi/cache.abf stand-in that must never be read) and a model.bim (TMSL JSON). Written into a folder given by the test.
Everything in it is invented.
"""
import json, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "model.tmdl"
sys.path.insert(0, str(HERE.parents[1]))

from pbikit import synth as S, tmdl  # noqa: E402

TOP = re.compile(r"^(table|relationship|role)\s+(.+?)\s*$")


def folder_form(out):
    """<out>/Made Up.SemanticModel/definition/: database.tmdl, model.tmdl, tables/<name>.tmdl, relationships.tmdl, and
    .pbi/cache.abf (bytes that are not a cache: reading it would fail loudly)."""
    sm = pathlib.Path(out) / "Made Up.SemanticModel"
    d = sm / "definition"
    (d / "tables").mkdir(parents=True)
    lines = S.script_lines(SCRIPT.read_text(encoding="utf-8"))
    blocks, cur = [], None
    for ln in lines:
        m = TOP.match(ln) if ln and not ln[0].isspace() else None
        if m:
            cur = [m.group(1), tmdl.split_decl(m.group(2))[0], [ln]]
            blocks.append(cur)
        elif cur:
            cur[2].append(ln)
    (d / "database.tmdl").write_text("database 'Made Up Health'\n\tcompatibilityLevel: 1604\n", encoding="utf-8")
    (d / "model.tmdl").write_text("model Model\n\tculture: en-US\n", encoding="utf-8")
    rels = []
    for kind, name, body in blocks:
        text = "\n".join(body).rstrip() + "\n"
        if kind == "table":
            (d / "tables" / f"{name}.tmdl").write_text(text, encoding="utf-8")
        else:
            rels.append(text)
    (d / "relationships.tmdl").write_text("\n".join(rels), encoding="utf-8")
    (sm / ".pbi").mkdir()
    (sm / ".pbi" / "cache.abf").write_bytes(b"\xff\xfe not a model \x00")
    (sm / "definition.pbism").write_text('{"version": "4.0"}\n', encoding="utf-8")
    return sm


def _lines(text):
    return text.split("\n") if text and "\n" in text else text


def _every_prop(e, table, column):
    """v1.13.12: the column's other one-line properties (flags and `key: value`), as TMSL holds them, so the bim form
    states what the script states (not a hand-picked list)."""
    from pbikit import synthprops as P
    tn = P.read(SCRIPT).tables.get(table)
    cn = tn.child("column", column) if tn is not None else None
    for k in (cn.kids if cn is not None else []):
        if k.kw in e or k.kw in ("annotation", "lineageTag") or k.form not in ("flag", "value"):
            continue
        e[k.kw] = True if k.form == "flag" else tmdl.unquote_value(k.value)


def bim_form(out):
    """<out>/model.bim: the same model as TMSL JSON, as a model.bim holds it."""
    model, roles, _, _ = S.read_model(SCRIPT)
    tables = []
    for t in model.tables.values():
        cols = []
        for c in t.columns.values():
            e = {"name": c.name, **({"dataType": c.data_type} if c.data_type else {})}   # as the script states it
            if c.expression:
                e.update(type="calculated", expression=_lines(c.expression))
            elif c.source_column:
                e["sourceColumn"] = c.source_column
                if any(p[0] == "calculated" for p in t.partitions):
                    e["type"] = "calculatedTableColumn"
            if c.sort_by:
                e["sortByColumn"] = c.sort_by
            for k, v in (("isHidden", c.hidden), ("isKey", c.is_key), ("dataCategory", c.data_category),  # v1.13.11
                         ("formatString", c.format_string), ("summarizeBy", c.summarize_by)):
                if v:
                    e[k] = v
            if c.annotations:
                e["annotations"] = [{"name": k, "value": v} for k, v in c.annotations.items()]
            if c.description:
                e["description"] = c.description
            _every_prop(e, t.name, c.name)                  # v1.13.12: every other property the script states
            cols.append(e)
        ms = []
        for m in t.measures.values():
            e = {"name": m.name, "expression": _lines(m.expression)}
            if m.description:                               # v1.13.12: descriptions, as TMSL holds them
                e["description"] = m.description
            for k, v in (("formatString", m.format_string), ("dataType", m.data_type),
                         ("dataCategory", m.data_category)):
                if v:
                    e[k] = v
            ms.append(e)
        parts = [{"name": t.name, "source": {"type": p[0], "expression": _lines(p[1])}} for p in t.partitions]
        e = {"name": t.name, "columns": cols, "measures": ms, "partitions": parts}
        if t.description:
            e["description"] = t.description
        if t.data_category:
            e["dataCategory"] = t.data_category
        if t.hidden:                                    # v1.13.11: structure, as a model.bim holds it
            e["isHidden"] = True
        if t.annotations:
            e["annotations"] = [{"name": k, "value": v} for k, v in t.annotations.items()]
        if t.hierarchies:
            e["hierarchies"] = [{"name": h, "levels": [{"name": a, "column": b} for a, b in lv]}
                                for h, lv in t.hierarchies.items()]
        tables.append(e)
    rels = []
    for r in model.relationships:
        e = {"name": r.name, "fromTable": r.from_column[0], "fromColumn": r.from_column[1],
             "toTable": r.to_column[0], "toColumn": r.to_column[1]}
        if r.both_ways:
            e["crossFilteringBehavior"] = "bothDirections"
        if not r.active:
            e["isActive"] = False
        if (r.from_card or "many").lower() != "many":
            e["fromCardinality"] = r.from_card
        if (r.to_card or "one").lower() != "one":
            e["toCardinality"] = r.to_card
        if r.join_on_date:
            e["joinOnDateBehavior"] = r.join_on_date
        rels.append(e)
    by_role = {}
    for role, table in roles:
        by_role.setdefault(role, []).append({"name": table, "filterExpression": "TRUE ()"})
    body = {"name": "Made Up Health", "compatibilityLevel": 1604,
            "model": {"culture": "en-US", "tables": tables, "relationships": rels,
                      "roles": [{"name": k, "modelPermission": "read", "tablePermissions": v}
                                for k, v in by_role.items()]}}
    f = pathlib.Path(out) / "model.bim"
    f.write_text(json.dumps(body, indent=2), encoding="utf-8")
    return f
