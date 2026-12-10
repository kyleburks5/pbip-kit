"""The v1.13.14 scale rehearsal: one large made-up model script in the size and shapes of a big real model, with
generic names only (no real names, IDs, values or sources).

    import scale; text, layout = scale.build()          # or: python scale.py <folder>  (writes scale.tmdl, layout.json)

About 100 tables, 400 relationships and 1,000+ measures:
- 8 fact tables ("Activity A" .. "Activity H"), each joined to the date table and to 49 attribute lookups
  (8 x 50 = 400 relationships);
- 77 attribute lookups ("Attribute 01" .. "Attribute 77": a whole-number key and a name);
- a date table marked as a date table, with a text "Month Code" joined to a typed-in 12-row month list;
- query tables with calendar-like names that are not date tables ("Planning Calendar", "Calendar Weeks");
- typed-in lists (status, channel, size band) joined to the facts by text keys;
- a typed-in store-to-group map and calculated tables that group a fact and join the map, or group one table's
  columns (SUMMARIZECOLUMNS), plus a field-parameter-like DATATABLE and a GENERATESERIES;
- 130+ measures per fact (sums, counts, averages, filtered totals, ratios, year to date, last year);
- a layout of 20 slicer pages (two slicers, four cards and a table each).
"""
import json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "synth_11311"))
from fixtures import Script, _typed_in  # noqa: E402

FACTS = [f"Activity {x}" for x in "ABCDEFGH"]
ATTRS = [f"Attribute {k:02d}" for k in range(1, 78)]
LISTS = {"Status List": ["Open", "Closed", "Pending", "Held"], "Channel List": ["Online", "Store", "Phone"],
         "Size Band List": ["Small", "Medium", "Large", "Extra Large"]}
MONTH_CODES = [[f"M{k:02d}", str(k)] for k in range(1, 13)]
MAP_ROWS = [[str(k), g] for k in range(1, 9) for g in ("Group A", "Group B" if k % 2 else "Group C")]


def _attrs_for(i):
    """49 attributes per fact: the first 30 shared by every fact, then 19 of the other 47 (rotating)."""
    rest = ATTRS[30:]
    return ATTRS[:30] + [rest[(i * 7 + k) % len(rest)] for k in range(19)]


def _measures(f):
    q = f"'{f}'"
    ms = [(f"{f} Amount", f"SUM ( {q}[Amount] )"), (f"{f} Quantity", f"SUM ( {q}[Quantity] )"),
          (f"{f} Rows", f"COUNTROWS ( {q} )"), (f"{f} Average Amount", f"AVERAGE ( {q}[Amount] )"),
          (f"{f} Largest Amount", f"MAX ( {q}[Amount] )"),
          (f"{f} Amount YTD", f"TOTALYTD ( [{f} Amount], 'Date Table'[Date] )"),
          (f"{f} Amount LY", f"CALCULATE ( [{f} Amount], SAMEPERIODLASTYEAR ( 'Date Table'[Date] ) )"),
          (f"{f} Amount Change", f"[{f} Amount] - [{f} Amount LY]"),
          (f"{f} Amount Change %", f"DIVIDE ( [{f} Amount Change], [{f} Amount LY] )"),
          (f"{f} Per Row", f"DIVIDE ( [{f} Amount], [{f} Rows] )")]
    for s in LISTS["Status List"]:
        ms.append((f"{f} {s} Amount", f"CALCULATE ( [{f} Amount], {q}[Status] = \"{s}\" )"))
    for ch in LISTS["Channel List"]:
        ms.append((f"{f} {ch} Rows", f"CALCULATE ( [{f} Rows], {q}[Channel] = \"{ch}\" )"))
    for a in _attrs_for(FACTS.index(f))[:30]:
        ms.append((f"{f} {a} Count", f"DISTINCTCOUNT ( {q}[{a} Key] )"))
    for k in range(1, 81):
        ms.append((f"{f} Scenario {k:02d}", f"[{f} Amount] * {1 + k / 100:.2f}"))
    return ms


def build():
    s = Script(model="Scale Rehearsal Model")
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", []), ("Month", "string", []),
                           ("Month Number", "int64", []), ("Month Code", "string", [])],
            lines=["dataCategory: Time"])
    s.table("Month Code List", [("Month Code", "string", []), ("Month Order", "int64", [])],
            source=_typed_in(MONTH_CODES, ["Month Code", "Month Order"],
                             ', #"Typed" = Table.TransformColumnTypes(Source,{{"Month Order", Int64.Type}}) in #"Typed"'))
    s.rel("Date Table", "Month Code", "Month Code List", "Month Code")
    for a in ATTRS:
        s.table(a, [(f"{a} Key", "int64", []), (f"{a} Name", "string", [])])
    for name, vals in LISTS.items():
        col = name[:-5]
        s.table(name, [(col, "string", [])], source=_typed_in([[v] for v in vals], [col]))
    for i, f in enumerate(FACTS):
        cols = [("Order Date", "dateTime", []), ("Amount", "decimal", []), ("Quantity", "int64", []),
                ("Status", "string", []), ("Channel", "string", []), ("Size Band", "string", [])]
        cols += [(f"{a} Key", "int64", []) for a in _attrs_for(i)]
        s.table(f, cols, measures=_measures(f))
        s.rel(f, "Order Date", "Date Table", "Date")
        for a in _attrs_for(i)[:49 - 3]:
            s.rel(f, f"{a} Key", a, f"{a} Key")
        for name in LISTS:
            s.rel(f, name[:-5], name, name[:-5])
    s.table("Planning Calendar", [("Month Start", "dateTime", []), ("Month Code", "string", []),
                                  ("Plan Amount", "decimal", [])],
            measures=[("Plan Amount Total", "SUM ( 'Planning Calendar'[Plan Amount] )")])
    s.rel("Planning Calendar", "Month Code", "Month Code List", "Month Code")
    s.table("Calendar Weeks", [("Week Start", "dateTime", []), ("Week Label", "string", [])])
    s.table("Store Group Map", [("Attribute 01 Key", "int64", []), ("Group Name", "string", [])],
            source=_typed_in(MAP_ROWS, ["Attribute 01 Key", "Group Name"],
                             ', #"Typed" = Table.TransformColumnTypes(Source,{{"Attribute 01 Key", Int64.Type}}) '
                             'in #"Typed"'))
    s.rel("Store Group Map", "Attribute 01 Key", "Attribute 01", "Attribute 01 Key")
    s.table("Day Groups", [("Attribute 01 Key", "int64", [], None, "Activity A[Attribute 01 Key]"),
                           ("Order Date", "dateTime", [], None, "Activity A[Order Date]"),
                           ("Group Name", "string", [])],
            calc="GENERATE ( SUMMARIZE ( 'Activity A', 'Activity A'[Attribute 01 Key], 'Activity A'[Order Date] ), "
                 "SELECTCOLUMNS ( FILTER ( 'Store Group Map', 'Store Group Map'[Attribute 01 Key] = "
                 "'Activity A'[Attribute 01 Key] ), \"Group Name\", 'Store Group Map'[Group Name] ) )")
    s.table("Day Totals", [("Attribute 01 Key", "int64", [], None, "Activity B[Attribute 01 Key]"),
                           ("Order Date", "dateTime", [], None, "Activity B[Order Date]"),
                           ("Day Amount", "decimal", [])],
            calc="SUMMARIZECOLUMNS ( 'Activity B'[Attribute 01 Key], 'Activity B'[Order Date], "
                 "\"Day Amount\", SUM ( 'Activity B'[Amount] ) )")
    s.table("Measure Picker", [("Pick", "string", []), ("Pick Order", "int64", [])],
            calc='DATATABLE ( "Pick", STRING, "Pick Order", INTEGER, { { "Amount", 1 }, { "Quantity", 2 } } )')
    s.table("Step Series", [("Value", "int64", [])], calc="GENERATESERIES ( 1, 50, 1 )")
    s.table("Report Measures", [], measures=[("Report Title", "\"Scale rehearsal (made-up data)\""),
                                             ("Plan Gap", "[Activity A Amount] - [Plan Amount Total]")])
    visuals, pages = [], {}
    for p in range(1, 21):
        pid = f"P{p}"
        pages[pid] = {"displayName": f"Page {p:02d}"}
        f = FACTS[(p - 1) % len(FACTS)]
        a1, a2 = ATTRS[(p * 3) % 30], LISTS_KEYS[(p - 1) % 3]
        spec = [("advancedSlicerVisual", {"Values": [f"'{a1}'[{a1} Name]"]}),
                ("advancedSlicerVisual", {"Values": [a2]}),
                ("cardVisual", {"Data": [f"[{f} Amount]"]}), ("cardVisual", {"Data": [f"[{f} Rows]"]}),
                ("cardVisual", {"Data": [f"[{f} Amount Change %]"]}), ("cardVisual", {"Data": ["[Report Title]"]}),
                ("tableEx", {"Values": ["'Date Table'[Year]", f"[{f} Amount]", f"[{f} Amount LY]"]})]
        for k, (typ, binds) in enumerate(spec, 1):
            visuals.append({"id": f"{pid}-V{k:02d}", "name": f"p{p}v{k}", "page": pid, "type": typ,
                            "x": 32 + 312 * ((k - 1) % 6), "y": 32 + 160 * ((k - 1) // 6), "w": 288, "h": 136,
                            "bindings": binds, "build": {"method": "native"}})
    visuals.append({"id": "P21-V01", "name": "p21v1", "page": "P21", "type": "tableEx", "x": 32, "y": 32, "w": 900,
                    "h": 400, "bindings": {"Values": ["'Day Groups'[Group Name]", "'Day Totals'[Day Amount]",
                                                      "'Measure Picker'[Pick]", "'Step Series'[Value]",
                                                      "'Month Code List'[Month Code]", "[Plan Amount Total]"]},
                    "build": {"method": "native"}})
    pages["P21"] = {"displayName": "Calculated tables"}
    lay = {"pages": pages, "retired": [], "visuals": visuals}
    return s.text(), lay


LISTS_KEYS = ["'Status List'[Status]", "'Channel List'[Channel]", "'Size Band List'[Size Band]"]


def counts(text):
    import re
    return {"tables": len(re.findall(r"^\t\t\ttable ", text, re.M)),
            "relationships": len(re.findall(r"^\t\t\trelationship ", text, re.M)),
            "measures": len(re.findall(r"^\t\t\t\tmeasure ", text, re.M))}


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    text, lay = build()
    (out / "scale.tmdl").write_text(text, encoding="utf-8")
    (out / "layout.json").write_text(json.dumps(lay, indent=1), encoding="utf-8")
    print(json.dumps(counts(text)))
