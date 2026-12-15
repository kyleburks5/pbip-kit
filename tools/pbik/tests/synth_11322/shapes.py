"""v1.13.22 shapes: made-up descriptions of what the work run's report stage met (generic names only: no real names,
IDs, values or sources).

1. add_sales: a small fact with a target, a region lookup and two model measures.
2. REPORT_MEASURES: measures the report itself defines (reportExtensions.json, or layout `reportMeasures`), not the
   model script: a text one for transparent text cards, number ones for KPI cards and table columns, each with its
   own table and format. UNREADABLE reads a table the made-up model doesn't have.
3. report_page(): a page of text cards, KPI cards and tables bound to those measures, with "don't filter other
   visuals" settings between them (page `interactions`), a group, a bookmark and a drill-through page.
4. BROKEN: one visual that can't be built (a template that isn't there), referred to by an interaction, a group, a
   bookmark and a bookmark navigator's button.
"""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "synth_11311"))
from fixtures import Script  # noqa: E402

REPORT_MEASURES = {
    "Amount Words": {"expression": "FORMAT ( [Sold Amount], \"#,0\" ) & \" sold\"", "table": "Sales Facts",
                     "dataType": "Text"},
    "Amount Gap": {"expression": "[Sold Amount] - [Sold Target]", "table": "Sales Facts", "dataType": "Double",
                   "formatString": "#,0.00"},
    "Gap Share": {"expression": "DIVIDE ( [Sold Amount] - [Sold Target], [Sold Target] )", "table": "Region",
                  "dataType": "Double", "formatString": "0.0%;-0.0%;0.0%"},
    "Region Count": {"expression": "COUNTROWS ( Region )", "table": "Region", "dataType": "Integer",
                     "formatString": "0"},
}
UNREADABLE = {"Lost Share": {"expression": "DIVIDE ( [Sold Amount], COUNTROWS ( 'Not In Model' ) )",
                             "table": "Sales Facts", "dataType": "Double", "formatString": "0.0"}}
SPARE = {"Spare Count": {"expression": "COUNTROWS ( 'Spare List' )", "table": "Region", "dataType": "Integer",
                         "formatString": "0"}}
BROKEN = "P9-V09"


def add_sales(s, rel=True):
    s.table("Spare List", [("Spare Key", "int64", []), ("Spare Name", "string", [])])     # nothing on the page reads it
    s.table("Region", [("Region Key", "int64", []), ("Region Name", "string", [])])
    s.table("Sales Facts", [("Sale Day", "dateTime", []), ("Region Key", "int64", []), ("Amount", "decimal", []),
                            ("Target", "decimal", [])],
            measures=[("Sold Amount", "SUM ( 'Sales Facts'[Amount] )"),
                      ("Sold Target", "SUM ( 'Sales Facts'[Target] )")])
    if rel:
        s.rel("Sales Facts", "Region Key", "Region", "Region Key")


def _v(vid, typ, binds, k, page="P9", **more):
    return dict({"id": vid, "name": vid.lower().replace("-", ""), "page": page, "type": typ,
                 "x": 32 + 312 * ((k - 1) % 6), "y": 32 + 176 * ((k - 1) // 6), "w": 288, "h": 152,
                 "bindings": binds, "build": {"method": "native"}}, **more)


def report_visuals(page="P9", broken=True):
    """Text cards (transparent), KPI cards and tables on report-level measures, then the broken visual."""
    p = page[1:]
    clear = {"props": {"background.show": False}}
    vs = [_v(f"P{p}-V01", "cardVisual", {"Data": ["[Amount Words]"]}, 1, page, **clear),
          _v(f"P{p}-V02", "cardVisual", {"Data": ["[Region Count]"]}, 2, page, **clear),
          _v(f"P{p}-V03", "kpi", {"Indicator": ["[Sold Amount]"], "Goal": ["[Sold Target]"],
                                  "TrendLine": ["'Sales Facts'[Sale Day]"]}, 3, page),
          _v(f"P{p}-V04", "cardVisual", {"Data": ["[Amount Gap]", "[Gap Share]"]}, 4, page),
          _v(f"P{p}-V05", "tableEx", {"Values": ["Region[Region Name]", "[Amount Gap]", "[Gap Share]"]}, 5, page),
          _v(f"P{p}-V06", "tableEx", {"Values": ["Region[Region Name]", "[Sold Amount]", "[Amount Words]"]}, 6, page),
          _v(f"P{p}-V07", "group", {}, 7, page, members=[f"P{p}-V01", f"P{p}-V02"]),
          _v(f"P{p}-V08", "group", {}, 8, page, members=[f"P{p}-V0{9 if broken else 4}"])]
    if broken:
        vs.append(_v(f"P{p}-V09", "cardVisual", {"Data": ["[Amount Gap]"]}, 9, page, template="not-a-template"))
    for g in vs:                                     # a group takes its members' box
        if g["type"] == "group":
            for k in ("x", "y", "w", "h", "bindings", "build"):
                g.pop(k, None)
    return vs


def report_page(page="P9", broken=True):
    """(page spec, visuals): "don't filter other visuals" between every pair of measure visuals (and the broken one),
    a bookmark that hides the broken one and shows a text card."""
    p = page[1:]
    ids = [f"P{p}-V0{k}" for k in range(1, 7)] + ([f"P{p}-V09"] if broken else [])
    inter = [{"source": a, "targets": [b for b in ids if b != a], "type": "NoFilter"} for a in ids]
    marks = [{"name": "Words only", "show": [f"P{p}-V01"], "hide": [f"P{p}-V09"] if broken else [f"P{p}-V04"]},
             {"name": "Focus broken", "focus": f"P{p}-V09" if broken else f"P{p}-V05"}]
    spec = {"displayName": "Report measures", "interactions": inter, "bookmarks": marks}
    return spec, report_visuals(page, broken)


def layout(broken=True, in_layout=True):
    """A layout of the report page alone; `reportMeasures` carried in it when in_layout."""
    spec, vs = report_page("P1", broken)
    lay = {"pages": {"P1": spec}, "retired": [], "visuals": vs}
    if in_layout:
        lay["reportMeasures"] = dict(REPORT_MEASURES)
    return lay


def model():
    s = Script()
    add_sales(s)
    return s.text()


def extensions_doc(measures):
    """reportExtensions.json as Desktop saves it, for these measures."""
    ents = {}
    for nm, m in measures.items():
        x = {"name": nm, "expression": m["expression"], "dataType": m.get("dataType", "Double")}
        if m.get("formatString"):
            x["formatString"] = m["formatString"]
        ents.setdefault(m["table"], []).append(x)
    return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/reportExtension/1.0.0/schema.json",
            "name": "extension", "entities": [{"name": t, "measures": ms} for t, ms in ents.items()]}
