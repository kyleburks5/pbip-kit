"""v1.13.15 acceptance models (Phase 10): three differently shaped made-up model scripts, generic names only (no
real names, IDs, values or sources).

    import acceptance; text, layout = acceptance.large()      # also star(), snowflake()
    python acceptance.py <folder> [large|star|snowflake]       # writes <shape>.tmdl and <shape>-layout.json

- large(): the v1.13.14 scale rehearsal (about 100 tables, 400 relationships, 1,000+ measures, a calendar-named
  query table, typed-in lists, 20 slicer pages) plus DAX tables of many forms (a named-step join, ADDCOLUMNS, UNION,
  CROSSJOIN, TOPN, DISTINCT, NATURALINNERJOIN, EXCEPT, FILTER, ROW, a fixed CALENDAR), a calculation group and a
  field parameter, with a page that slices by them;
- large() also has the v1.13.19 work shapes (work_shapes: 16 incremental-refresh facts, three formula tables with
  untyped columns, a month table and a reporting-period table not marked as date tables, a year slicer; v1.13.20:
  a measure reading the month table's Year without its table name, inside FILTER; v1.13.21: a typed-in option table
  with repeated labels and different order numbers, a summarised fact whose whole-number key joins text codes, count
  and flag columns on a fact, and a layout that names the project's own theme; v1.13.22: a page of text cards, KPI
  cards and tables bound to report-level measures, "don't filter other visuals" between them, and one visual that
  can't be built);
- star(): a small star (one fact, four lookups, a typed-in list);
- snowflake(): a wide snowflake (lookup chains three deep, two wide facts of 40+ columns, shared lookups).
"""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "synth_11311"))
from fixtures import Script, _typed_in  # noqa: E402


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scale = _load("scale14", HERE.parent / "synth_11314" / "scale.py")
zoo = _load("zoo15", HERE.parent / "synth_zoo" / "zoo.py")

T = "\t"


def _visual(vid, page, typ, binds, k):
    return {"id": vid, "name": vid.lower().replace("-", ""), "page": page, "type": typ,
            "x": 32 + 312 * ((k - 1) % 6), "y": 32 + 160 * ((k - 1) // 6), "w": 288, "h": 136,
            "bindings": binds, "build": {"method": "native"}}


EXTRA_DAX = {
    # a named-step join: each key of a fact's summary looks up its lookup's name through a variable
    "Key Name Join": ([("Attribute 02 Key", "int64", {"source": "Activity C[Attribute 02 Key]"}), ("Attribute 02 Name", "string")],
                      "GENERATE ( SUMMARIZE ( 'Activity C', 'Activity C'[Attribute 02 Key] ), "
                      "VAR __k = 'Activity C'[Attribute 02 Key] RETURN SELECTCOLUMNS ( FILTER ( 'Attribute 02', "
                      "'Attribute 02'[Attribute 02 Key] = __k ), \"Attribute 02 Name\", 'Attribute 02'[Attribute 02 Name] ) )"),
    "Status Weights": ([("Status", "string", {"source": "Status List[Status]"}), ("Weight", "int64")],
                       "ADDCOLUMNS ( 'Status List', \"Weight\", LEN ( 'Status List'[Status] ) )"),
    "All Keys": ([("K", "int64")],
                 "UNION ( SELECTCOLUMNS ( 'Attribute 03', \"K\", 'Attribute 03'[Attribute 03 Key] ), "
                 "SELECTCOLUMNS ( 'Attribute 04', \"K\", 'Attribute 04'[Attribute 04 Key] ) )"),
    "Channel Sizes": ([("Channel", "string", {"source": "Channel List[Channel]"}), ("Size Band", "string", {"source": "Size Band List[Size Band]"})],
                      "CROSSJOIN ( 'Channel List', 'Size Band List' )"),
    "Top Days": ([("Order Date", "dateTime", {"source": "Activity D[Order Date]"}), ("Day Amount", "decimal")],
                 "TOPN ( 10, SUMMARIZECOLUMNS ( 'Activity D'[Order Date], \"Day Amount\", SUM ( 'Activity D'[Amount] ) ), "
                 "[Day Amount] )"),
    "Used Statuses": ([("Status", "string", {"source": "Activity E[Status]"})], "DISTINCT ( 'Activity E'[Status] )"),
    "Joined Lookups": ([("K", "int64"), ("Name 5", "string"), ("Name 6", "string")],
                       "NATURALINNERJOIN ( SELECTCOLUMNS ( 'Attribute 05', \"K\", 'Attribute 05'[Attribute 05 Key] + 0, "
                       "\"Name 5\", 'Attribute 05'[Attribute 05 Name] ), SELECTCOLUMNS ( 'Attribute 06', \"K\", "
                       "'Attribute 06'[Attribute 06 Key] + 0, \"Name 6\", 'Attribute 06'[Attribute 06 Name] ) )"),
    "Keys Not Used": ([("Attribute 07 Key", "int64", {"source": "Attribute 07[Attribute 07 Key]"})],
                      "EXCEPT ( VALUES ( 'Attribute 07'[Attribute 07 Key] ), VALUES ( 'Activity F'[Attribute 07 Key] ) )"),
    "Large Rows": ([("Amount", "decimal"), ("Order Date", "dateTime")],
                   "FILTER ( SELECTCOLUMNS ( 'Activity G', \"Amount\", 'Activity G'[Amount], \"Order Date\", "
                   "'Activity G'[Order Date] ), [Amount] > 500 )"),
    "Settings": ([("Threshold", "int64"), ("Label", "string")], "ROW ( \"Threshold\", 500, \"Label\", \"made up\" )"),
    "Fixed Days": ([("Date", "dateTime")], "CALENDAR ( DATE ( 2020, 1, 1 ), DATE ( 2024, 12, 31 ) )"),
}


def _dax_block(name, cols, dax):
    return zoo.table(name, cols, dax=dax)


def large():
    text, lay = scale.build()
    blocks = [_dax_block(n, cols, dax) for n, (cols, dax) in EXTRA_DAX.items()]
    blocks.append(zoo.table("Time Calc", [("Calc", "string", {"source": "Name", "sortBy": "Ordinal"}),
                                          ("Ordinal", "int64", {"source": "Ordinal", "hidden": True})],
                            calc_group=(10, [("Current", "SELECTEDMEASURE ( )", 0),
                                             ("YTD", "CALCULATE ( SELECTEDMEASURE ( ), DATESYTD ( 'Date Table'[Date] ) )", 1),
                                             ("PY", "CALCULATE ( SELECTEDMEASURE ( ), "
                                                    "SAMEPERIODLASTYEAR ( 'Date Table'[Date] ) )", 2)])))
    blocks.append(zoo.table("Show Measure",
                            [("Show Measure", "string", {"source": "[Value1]", "groupBy": "Show Measure Fields"}),
                             ("Show Measure Fields", "string", {"source": "[Value2]", "hidden": True, "param": True}),
                             ("Show Measure Order", "int64", {"source": "[Value3]", "hidden": True})],
                            dax='{ ( "Amount", NAMEOF ( [Activity A Amount] ), 0 ), '
                                '( "Quantity", NAMEOF ( [Activity A Quantity] ), 1 ) }'))
    i = text.index("\n\t\t\trelationship ")
    text = text[:i] + "\n" + "\n\n".join(blocks) + "\n" + text[i:]
    rels = [zoo.rel("00000000-0000-4000-9000-000000000001", ("Key Name Join", "Attribute 02 Key"),
                    ("Attribute 02", "Attribute 02 Key"))]
    text = text.rstrip("\n") + "\n" + "\n".join(rels) + "\n"
    vs = [_visual("P22-V01", "P22", "advancedSlicerVisual", {"Values": ["'Time Calc'[Calc]"]}, 1),
          _visual("P22-V02", "P22", "advancedSlicerVisual", {"Values": ["'Key Name Join'[Attribute 02 Name]"]}, 2),
          _visual("P22-V03", "P22", "cardVisual", {"Data": ["[Activity A Amount]"]}, 3),
          _visual("P22-V04", "P22", "cardVisual", {"Data": ["[Activity C Amount]"]}, 4),
          _visual("P22-V05", "P22", "tableEx", {"Values": ["'Status Weights'[Status]", "'Channel Sizes'[Channel]",
                                                           "'Top Days'[Day Amount]", "'Settings'[Label]",
                                                           "'Fixed Days'[Date]"]}, 7)]
    vs += [_visual("P23-V01", "P23", "slicer", {"Values": ["'Date Table'[Year]"]}, 1),     # v1.13.16: the
           _visual("P23-V02", "P23", "cardVisual", {"Data": ["[Activity A Amount]"]}, 2)]  # date-values check
    lay["visuals"] += vs
    lay["pages"]["P22"] = {"displayName": "Calculated forms"}
    lay["pages"]["P23"] = {"displayName": "Year check"}
    return work_shapes(text, lay)


def work_shapes(text, lay):
    """v1.13.19: the shapes a work collect-all found, added to the large model (synth_11319/shapes.py): 16
    incremental-refresh facts, a field parameter, a summarised table, a display-rows table, a month table with an
    untyped calculated column (year x 100 + the month of its month end) and a reporting-period table (neither marked
    as a date table; read and unread ID columns), and a page with a year slicer on the month table's year."""
    sh = _load("shapes19", HERE.parent / "synth_11319" / "shapes.py")
    s = Script()
    head = len(s.L)
    sh.add_months(s)
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Month Facts", [("Month End", "dateTime", []), ("Month Start", "dateTime", []), ("Area Key", "int64", []),
                            ("Period Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Month Amount", "SUM ( 'Month Facts'[Amount] )"),
                      ("Year Amount", "CALCULATE ( [Month Amount], 'Month List'[Year] = MAX ( 'Month List'[Year] ) )"),
                      # v1.13.20: the month table's Year without its table name, in FILTER's row context
                      ("Months Of 2024", "COUNTROWS ( FILTER ( 'Month List', [Year] = 2024 ) )")])
    ledgers = sh.add_refresh(s, 16)
    sh.add_param(s, ["Activity A Amount", "Activity A Quantity", "Activity C Amount", "Month Amount", "Year Amount"])
    sh.add_summary(s)
    sh.add_display(s)
    sh21 = _load("shapes21", HERE.parent / "synth_11321" / "shapes.py")      # v1.13.21: repeated labels with other
    sh21.add_choices(s)                                                       # order numbers, a whole-number key on a
    sh21.add_text_codes(s)                                                    # summarised fact joined to text codes,
    sh21.add_visits(s)                                                        # count and flag columns on a fact
    sh22 = _load("shapes22", HERE.parent / "synth_11322" / "shapes.py")      # v1.13.22: report-level measures
    sh22.add_sales(s, rel=False)
    s.rel("Sales Facts", "Region Key", "Region", "Region Key")
    s.rel("Month Facts", "Month End", "Month List", "Month End")
    s.rel("Month Facts", "Month Start", "Month List", "Month Start", "isActive: false")
    s.rel("Month Facts", "Area Key", "Area", "Area Key")
    s.rel("Month Facts", "Period Key", "Reporting Period", "Period Key")
    for nm in ledgers:
        s.rel(nm, "Month End", "Month List", "Month End")
        s.rel(nm, "Area Key", "Area", "Area Key")
    body = s.L[head:]
    cut = next(i for i, ln in enumerate(body) if ln.strip().startswith("relationship "))
    tables = "\n".join(body[:cut])
    rels = "\n".join(body[cut:]).replace("00000000-0000-4000-8000-", "00000000-0000-4000-a000-")
    params = "\n".join("\t\t\t" + x for x in sh.RANGE_PARAMS)
    i = text.index("\n\t\t\ttable ")
    text = text[:i] + "\n" + params + text[i:]
    i = text.index("\n\t\t\trelationship ")
    text = text[:i] + "\n" + tables + "\n" + text[i:]
    text = text.rstrip("\n") + "\n" + rels + "\n"
    vs = [_visual("P24-V01", "P24", "slicer", {"Values": ["'Month List'[Year]"]}, 1),
          _visual("P24-V02", "P24", "cardVisual", {"Data": ["[Ledger 01 Amount]"]}, 2),
          _visual("P24-V03", "P24", "cardVisual", {"Data": ["[Year Amount]"]}, 3),
          _visual("P24-V04", "P24", "cardVisual", {"Data": ["[Months In Year]"]}, 4),
          _visual("P24-V05", "P24", "cardVisual", {"Data": ["[Summary A]"]}, 5),
          _visual("P24-V06", "P24", "cardVisual", {"Data": ["[Display Count]"]}, 6),
          _visual("P24-V07", "P24", "advancedSlicerVisual", {"Values": ["'Pick Measure'[Pick Measure]"]}, 7),
          _visual("P24-V08", "P24", "tableEx", {"Values": ["'Display Rows'[Metric]", "'Group Dim'[Group Name]",
                                                           "[Summary B]", "[Ledger 02 Amount]"]}, 8),
          _visual("P24-V09", "P24", "cardVisual", {"Data": ["[Months Of 2024]"]}, 9)]
    lay["visuals"] += vs
    vs = [_visual("P25-V01", "P25", "slicer", {"Values": ["'Choice List'[Choice]"]}, 1),
          _visual("P25-V02", "P25", "slicer", {"Values": ["Visits[Visit Band]"]}, 2),
          _visual("P25-V03", "P25", "cardVisual", {"Data": ["[Depot Cost]"]}, 3),
          _visual("P25-V04", "P25", "cardVisual", {"Data": ["[Month Cost Total]"]}, 4),
          _visual("P25-V05", "P25", "cardVisual", {"Data": ["[Visit Rows]"]}, 5),
          _visual("P25-V06", "P25", "tableEx", {"Values": ["'Depot List'[Depot Name]", "[Depot Cost]",
                                                           "[Month Cost Total]"]}, 7)]
    lay["visuals"] += vs
    spec, vs = sh22.report_page("P26")             # v1.13.22: text cards, KPI cards and tables on report-level
    lay["visuals"] += vs                          # measures, "don't filter other visuals" between them, and one
    lay["pages"]["P26"] = spec                    # visual that can't be built (P26-V09)
    lay.setdefault("reportMeasures", {}).update(sh22.REPORT_MEASURES)
    lay["pages"]["P24"] = {"displayName": "Work shapes"}
    lay["pages"]["P25"] = {"displayName": "More work shapes"}
    lay["theme"] = sh21.THEME                          # the project's own theme, by its relative path
    return text, lay


def star():
    s = Script(model="Small Star")
    s.table("Day List", [("Date", "dateTime", []), ("Year", "int64", [], "YEAR ( [Date] )")],
            lines=["dataCategory: Time"])
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Item", [("Item Key", "int64", []), ("Item Name", "string", []), ("Item Group", "string", [])])
    s.table("Kind List", [("Kind", "string", [])], source=_typed_in([["A"], ["B"], ["C"]], ["Kind"]))
    s.table("Events", [("Event Date", "dateTime", []), ("Area Key", "int64", []), ("Item Key", "int64", []),
                       ("Kind", "string", []), ("Value", "decimal", ["formatString: \\$#,0.00"]),
                       ("Count", "int64", [])],
            measures=[("Total Value", "SUM ( Events[Value] )"), ("Total Count", "SUM ( Events[Count] )"),
                      ("Value per Count", "DIVIDE ( [Total Value], [Total Count] )", ["formatString: 0.0%"]),
                      ("Value YTD", "TOTALYTD ( [Total Value], 'Day List'[Date] )")])
    s.rel("Events", "Event Date", "Day List", "Date")
    s.rel("Events", "Area Key", "Area", "Area Key")
    s.rel("Events", "Item Key", "Item", "Item Key")
    s.rel("Events", "Kind", "Kind List", "Kind")
    vs = [_visual("P1-V01", "P1", "advancedSlicerVisual", {"Values": ["Area[Area Name]"]}, 1),
          _visual("P1-V02", "P1", "advancedSlicerVisual", {"Values": ["'Kind List'[Kind]"]}, 2),
          _visual("P1-V03", "P1", "cardVisual", {"Data": ["[Total Value]"]}, 3),
          _visual("P1-V04", "P1", "cardVisual", {"Data": ["[Value per Count]"]}, 4),
          _visual("P1-V05", "P1", "tableEx", {"Values": ["Item[Item Group]", "[Total Value]", "[Value YTD]"]}, 7)]
    return s.text(), {"pages": {"P1": {"displayName": "Overview"}}, "retired": [], "visuals": vs}


def snowflake():
    s = Script(model="Wide Snowflake")
    s.table("Day List", [("Date", "dateTime", []), ("Year", "int64", [], "YEAR ( [Date] )"),
                         ("Month Number", "int64", [], "MONTH ( [Date] )")], lines=["dataCategory: Time"])
    chains = {"Place": ["Zone", "Country", "City", "Site"], "Thing": ["Family", "Class", "Line", "Unit"],
              "Party": ["Segment", "Tier", "Account"]}
    leaves = []
    for chain in chains.values():
        for k, lvl in enumerate(chain):
            cols = [(f"{lvl} Key", "int64", []), (f"{lvl} Name", "string", [])]
            if k:
                cols.append((f"{chain[k - 1]} Key", "int64", []))
            s.table(lvl, cols)
            if k:
                s.rel(lvl, f"{chain[k - 1]} Key", chain[k - 1], f"{chain[k - 1]} Key")
        leaves.append(chain[-1])
    for k in range(1, 13):
        s.table(f"Flag {k:02d}", [(f"Flag {k:02d} Key", "int64", []), (f"Flag {k:02d} Label", "string", [])])
    for f in ("Movements", "Balances"):
        cols = [("Posting Date", "dateTime", [])] + [(f"{x} Key", "int64", []) for x in leaves]
        cols += [(f"Flag {k:02d} Key", "int64", []) for k in range(1, 13)]
        cols += [(f"Measure {k:02d}", "decimal", []) for k in range(1, 21)]
        cols += [("Share", "double", ["formatString: 0.0%"]), ("Units", "int64", [])]
        ms = [(f"{f} Measure {k:02d}", f"SUM ( '{f}'[Measure {k:02d}] )") for k in range(1, 21)]
        ms += [(f"{f} Units", f"SUM ( '{f}'[Units] )"), (f"{f} Rows", f"COUNTROWS ( '{f}' )")]
        s.table(f, cols, measures=ms)
        s.rel(f, "Posting Date", "Day List", "Date")
        for x in leaves:
            s.rel(f, f"{x} Key", x, f"{x} Key")
        for k in range(1, 13):
            s.rel(f, f"Flag {k:02d} Key", f"Flag {k:02d}", f"Flag {k:02d} Key")
    vs, pages = [], {}
    for p, (a, b) in enumerate([("Zone", "Family"), ("Country", "Class"), ("Segment", "Tier"),
                                ("Flag 01", "Flag 02")], 1):
        pid = f"P{p}"
        pages[pid] = {"displayName": f"Page {p}"}
        la = f"'{a}'[{a} Label]" if a.startswith("Flag") else f"'{a}'[{a} Name]"
        lb = f"'{b}'[{b} Label]" if b.startswith("Flag") else f"'{b}'[{b} Name]"
        vs += [_visual(f"{pid}-V01", pid, "advancedSlicerVisual", {"Values": [la]}, 1),
               _visual(f"{pid}-V02", pid, "advancedSlicerVisual", {"Values": [lb]}, 2),
               _visual(f"{pid}-V03", pid, "cardVisual", {"Data": ["[Movements Measure 01]"]}, 3),
               _visual(f"{pid}-V04", pid, "cardVisual", {"Data": ["[Balances Measure 02]"]}, 4)]
    return s.text(), {"pages": pages, "retired": [], "visuals": vs}


SHAPES = {"large": large, "star": star, "snowflake": snowflake}

if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name in (sys.argv[2:] or SHAPES):
        text, lay = SHAPES[name]()
        (out / f"{name}.tmdl").write_text(text, encoding="utf-8")
        (out / f"{name}-layout.json").write_text(json.dumps(lay, indent=1), encoding="utf-8")
        if lay.get("theme"):                           # v1.13.21: the theme the layout names, in the project
            _load("shapes21", HERE.parent / "synth_11321" / "shapes.py").write_theme(out)
        print(name, json.dumps(scale.counts(text)))
