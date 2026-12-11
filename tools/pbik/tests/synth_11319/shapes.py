"""v1.13.19 shapes: made-up descriptions of the shapes a work collect-all found (generic names only: no real names,
IDs, values or sources). Each returns (script text, layout) or adds its tables to a Script.

    import shapes as SH; text, lay = SH.model("refresh")      # refresh, param, summary, display, monthcalc, months,
                                                              # all (every shape in one model)

1. refresh: query-loaded facts with an incremental-refresh policy (a rolling window, no change detection) whose
   source reads two range parameters, turns them into date text and sends a native query; written as Desktop saves
   them (one query partition) and as a published model holds them (one range partition per period).
2. param: a field parameter whose three columns state no type; summary: SELECTCOLUMNS over GENERATEALL of a
   SUMMARIZECOLUMNS joined to a typed-in map through a named step; display: a UNION of two CROSSJOINs (a category
   list with a metric DATATABLE, and a one-row Total with a filtered metric list).
3. monthcalc: on a query-loaded month table, an untyped column = the year column x 100 + the month number of the
   month-end date (another untyped column), the sort-by of a month-year label, read by 4 measures.
4. months: that month table (two dates joined and read, two day IDs, a year, a year ID, three text columns; only the
   year read) and a reporting-period table (28 dates with 28 day IDs beside them, no ID read); neither marked as a
   date table.
"""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "synth_11311"))
from fixtures import Script, _typed_in, _layout  # noqa: E402

T = "\t"
RANGE_PARAMS = ['expression RangeStart = #datetime(2020, 1, 1, 0, 0, 0) meta [IsParameterQuery=true, Type="DateTime", '
                'IsParameterQueryRequired=true]',
                'expression RangeEnd = #datetime(2026, 1, 1, 0, 0, 0) meta [IsParameterQuery=true, Type="DateTime", '
                'IsParameterQueryRequired=true]', ""]
RANGE_M = ['let',
           '    StartText = DateTime.ToText(RangeStart, "yyyy-MM-dd"),',
           '    EndText = DateTime.ToText(RangeEnd, "yyyy-MM-dd"),',
           '    Source = Sql.Database("db.example.invalid", "made_up"),',
           '    Rows = Value.NativeQuery(Source, "select * from made_up_rows where d >= \'" & StartText & "\' and d < \'"'
           ' & EndText & "\'")',
           'in',
           '    Rows']


def refresh_table(s, name, cols, measures=(), keep=(66, "month"), fresh=(2, "month"), form="ranges", periods=3):
    """A query-loaded fact with a basic refresh policy. form "ranges": one range partition per period (a published
    model); form "m": one query partition (as Desktop saves it)."""
    from fixtures import _q
    L, q = s.L, _q(name)
    L.append(T * 3 + f"table {q}")
    L.append("")
    L += [T * 4 + "refreshPolicy", T * 5 + "policyType: basic", T * 5 + f"rollingWindowGranularity: {keep[1]}",
          T * 5 + f"rollingWindowPeriods: {keep[0]}", T * 5 + f"incrementalGranularity: {fresh[1]}",
          T * 5 + f"incrementalPeriods: {fresh[0]}", T * 5 + "sourceExpression ="]
    L += [T * 7 + x for x in RANGE_M]
    L.append("")
    for cname, typ, extra in cols:
        L += [T * 4 + f"column {_q(cname)}", T * 5 + f"dataType: {typ}", T * 5 + f"sourceColumn: {cname}"]
        L += [T * 5 + e for e in extra]
        L.append("")
    for mname, expr in measures:
        L += [T * 4 + f"measure {_q(mname)} = {expr}", ""]
    if form == "m":
        L += [T * 4 + f"partition {q} = m", T * 5 + "mode: import", T * 5 + "source ="]
        L += [T * 7 + x for x in RANGE_M]
        L.append("")
    else:
        for k in range(periods):
            y = 2023 + k
            L += [T * 4 + f"partition '{name}-{y}' = policyRange", T * 5 + "mode: import",
                  T * 5 + f"start: {y}-01-01T00:00:00", T * 5 + f"end: {y + 1}-01-01T00:00:00",
                  T * 5 + "granularity: year", ""]
    L.append("")


# ---------------------------------------------------------------- 1. incremental-refresh facts
def add_refresh(s, n=2, prefix="Ledger", month_table="Month List"):
    """n refresh-policy facts joined to the month table's month end; every third written as Desktop saves it."""
    names = []
    for k in range(1, n + 1):
        nm = f"{prefix} {k:02d}"
        keep, fresh = ((66, "month"), (2, "month")) if k % 3 else ((5, "year"), (1 + k % 2, "month"))
        refresh_table(s, nm, [("Month End", "dateTime", []), ("Area Key", "int64", []), ("Amount", "decimal", [])],
                      measures=[(f"{nm} Amount", f"SUM ( '{nm}'[Amount] )")], keep=keep, fresh=fresh,
                      form="m" if k % 3 == 0 else "ranges")
        names.append(nm)
    return names


def refresh_model():
    s = Script(model_lines=RANGE_PARAMS)
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Day List", [("Date", "dateTime", []), ("Year", "int64", [], "YEAR ( [Date] )")],
            lines=["dataCategory: Time"])
    names = []
    for k, (keep, fresh, form) in enumerate([((66, "month"), (2, "month"), "ranges"),
                                             ((5, "year"), (1, "month"), "m")], 1):
        nm = f"Ledger {k:02d}"
        refresh_table(s, nm, [("Posting Date", "dateTime", []), ("Area Key", "int64", []),
                              ("Amount", "decimal", [])], measures=[(f"{nm} Amount", f"SUM ( '{nm}'[Amount] )")],
                      keep=keep, fresh=fresh, form=form)
        s.rel(nm, "Posting Date", "Day List", "Date")
        s.rel(nm, "Area Key", "Area", "Area Key")
        names.append(nm)
    lay = _layout([("cardVisual", {"Data": ["[Ledger 01 Amount]"]}), ("cardVisual", {"Data": ["[Ledger 02 Amount]"]}),
                   ("advancedSlicerVisual", {"Values": ["Area[Area Name]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- 2a. a field parameter, no types stated
def add_param(s, measures, name="Pick Measure"):
    rows = ", ".join(f'( "Choice {k}", NAMEOF ( [{m}] ), {k} )' for k, m in enumerate(measures))
    s.table(name, [(name, None, [f"sortByColumn: '{name} Order'", "", "relatedColumnDetails",
                                 T + f"groupByColumn: '{name} Fields'"], None, "[Value1]"),
                   (f"{name} Fields", None, ["isHidden", "", "extendedProperty ParameterMetadata =",
                                             T * 2 + "{", T * 3 + '"version": 3,', T * 3 + '"kind": 2', T * 2 + "}"],
                    None, "[Value2]"),
                   (f"{name} Order", None, ["isHidden", 'formatString: 0'], None, "[Value3]")],
            calc="{\n" + rows.replace("), (", "),\n(") + "\n}")


# ---------------------------------------------------------------- 2b. a summarised table through a named-step join
SUMMARY_DAX = """
SELECTCOLUMNS (
    GENERATEALL (
        SUMMARIZECOLUMNS (
            'Ledger Wide'[G1], 'Ledger Wide'[G2], 'Ledger Wide'[G3], 'Ledger Wide'[G4], 'Ledger Wide'[G5],
            'Ledger Wide'[G6], 'Ledger Wide'[G7], 'Ledger Wide'[G8], 'Ledger Wide'[G9], 'Ledger Wide'[Code],
            TREATAS ( VALUES ( 'Code Map'[Code] ), 'Ledger Wide'[Code] ),
            "Sum A", SUM ( 'Ledger Wide'[Amount A] ),
            "Sum B", SUM ( 'Ledger Wide'[Amount B] )
        ),
        VAR k = [Code]
        RETURN FILTER ( 'Code Map', 'Code Map'[Code] = k )
    ),
    "G1", [G1], "G2", [G2], "G3", [G3], "G4", [G4], "G5", [G5], "G6", [G6], "G7", [G7], "G8", [G8], "G9", [G9],
    "Sum A", [Sum A],
    "Sum B", [Sum B],
    "Group Key", [Group Key]
)"""


def add_summary(s):
    s.table("Group Dim", [("Group Key", "int64", []), ("Group Name", "string", [])])
    s.table("Code Map", [("Code", "string", []), ("Group Key", "string", [])],
            source=_typed_in([["c1", "1"], ["c2", "2"], ["c3", "3"], ["c4", "1"]], ["Code", "Group Key"]))
    wide = [(f"G{k}", "string" if k % 2 else "int64", []) for k in range(1, 10)]
    s.table("Ledger Wide", wide + [("Code", "string", []), ("Amount A", "decimal", []), ("Amount B", "decimal", [])],
            measures=[("Wide Amount", "SUM ( 'Ledger Wide'[Amount A] )")])
    out = [(f"G{k}", "string" if k % 2 else "int64", [], None, f"[G{k}]") for k in range(1, 10)]
    s.table("Summary Rows", out + [("Sum A", None, [], None, "[Sum A]"), ("Sum B", None, [], None, "[Sum B]"),
                                   ("Group Key", None, [], None, "[Group Key]")],
            measures=[("Summary A", "SUM ( 'Summary Rows'[Sum A] )"), ("Summary B", "SUM ( 'Summary Rows'[Sum B] )")],
            calc=SUMMARY_DAX)
    s.rel("Summary Rows", "Group Key", "Group Dim", "Group Key")


# ---------------------------------------------------------------- 2c. display rows: a UNION of two CROSSJOINs
DISPLAY_DAX = """
UNION (
    CROSSJOIN (
        ADDCOLUMNS ( SUMMARIZE ( 'Band Dim', 'Band Dim'[Band Label], 'Band Dim'[Band Sort] ), "Is Total", 0 ),
        DATATABLE ( "Metric", STRING, "Metric Order", INTEGER, { { "First", 1 }, { "Second", 2 }, { "Third", 3 } } )
    ),
    CROSSJOIN (
        ROW ( "Band Label", "Total", "Band Sort", MAXX ( 'Band Dim', 'Band Dim'[Band Sort] ) + 1, "Is Total", 1 ),
        FILTER (
            DATATABLE ( "Metric", STRING, "Metric Order", INTEGER, { { "First", 1 }, { "Second", 2 }, { "Third", 3 } } ),
            [Metric Order] <= 2
        )
    )
)"""


def add_display(s):
    s.table("Band Dim", [("Band Key", "int64", []), ("Band Label", "string", ["sortByColumn: 'Band Sort'"]),
                         ("Band Sort", "int64", [])])
    s.table("Display Rows", [("Band Label", "string", [], None, "Band Dim[Band Label]"),
                             ("Band Sort", "int64", [], None, "Band Dim[Band Sort]"),
                             ("Is Total", "int64", [], None, "[Is Total]"),
                             ("Metric", None, [], None, "[Metric]"), ("Metric Order", None, [], None, "[Metric Order]")],
            measures=[("Display Count", "COUNTROWS ( 'Display Rows' )")], calc=DISPLAY_DAX)


def formula_model():
    s = Script()
    s.table("Facts", [("Amount", "decimal", []), ("Count", "int64", [])],
            measures=[("Amount Total", "SUM ( Facts[Amount] )"), ("Count Total", "SUM ( Facts[Count] )"),
                      ("Amount Max", "MAX ( Facts[Amount] )"), ("Amount Min", "MIN ( Facts[Amount] )"),
                      ("Row Count", "COUNTROWS ( Facts )")])
    add_param(s, ["Amount Total", "Count Total", "Amount Max", "Amount Min", "Row Count"])
    add_summary(s)
    add_display(s)
    lay = _layout([("advancedSlicerVisual", {"Values": ["'Pick Measure'[Pick Measure]"]}),
                   ("cardVisual", {"Data": ["[Summary A]"]}), ("cardVisual", {"Data": ["[Display Count]"]}),
                   ("tableEx", {"Values": ["'Display Rows'[Metric]", "'Group Dim'[Group Name]", "[Summary B]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- 3 and 4. the month table and the reporting periods
def add_months(s, name="Month List", periods="Reporting Period", n_period_dates=28):
    s.table(name, [("Month Start", "dateTime", []), ("Month End", "dateTime", []),
                   ("Start Day ID", "int64", []), ("End Day ID", "int64", []),
                   ("Year", "int64", []), ("Year ID", "int64", []),
                   ("Month Label", "string", ["sortByColumn: 'Month Sort'"]), ("Half Label", "string", []),
                   ("Season Label", "string", []),
                   ("Month No", None, [], "MONTH ( 'Month List'[Month End] )"),
                   ("Month Sort", None, [], "'Month List'[Year] * 100 + 'Month List'[Month No]")],
            measures=[("Month Rows", f"COUNTROWS ( '{name}' )"),
                      ("Latest Month", f"MAX ( '{name}'[Month Sort] )"),
                      ("Earliest Month", f"MIN ( '{name}'[Month Sort] )"),
                      ("Month Span", f"[Latest Month] - [Earliest Month]"),
                      ("Months In Year", f"CALCULATE ( DISTINCTCOUNT ( '{name}'[Month Sort] ), "
                                         f"'{name}'[Year] = MAX ( '{name}'[Year] ) )"),
                      ("First Start", f"MIN ( '{name}'[Month Start] )")])
    pcols = []
    for k in range(1, n_period_dates + 1):
        pcols += [(f"Date {k:02d}", "dateTime", []), (f"Day ID {k:02d}", "int64", [])]
    s.table(periods, [("Period Key", "int64", []), ("Period Name", "string", [])] + pcols,
            measures=[("Period Count", f"COUNTROWS ( '{periods}' )"),
                      ("Last Period Date", f"MAX ( '{periods}'[Date 01] )")])
    s.table("Year Pick", [("Year", None, [], None, f"{name}[Year]")],
            calc=f"DISTINCT ( '{name}'[Year] )")
    s.table("Year Span", [("Low", None, [], None, "[Low]"), ("High", None, [], None, "[High]")],
            calc=f"ROW ( \"Low\", MIN ( '{name}'[Year] ), \"High\", MAX ( '{name}'[Year] ) )")
    s.table("Year Rows", [("Year", "int64", [], None, f"{name}[Year]"), ("Rows", "int64", [], None, "[Rows]")],
            calc=f"ADDCOLUMNS ( VALUES ( '{name}'[Year] ), \"Rows\", CALCULATE ( COUNTROWS ( '{name}' ) ) )")


def months_model(n_period_dates=28):
    s = Script()
    add_months(s, n_period_dates=n_period_dates)
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Month Facts", [("Month End", "dateTime", []), ("Month Start", "dateTime", []),
                            ("Area Key", "int64", []), ("Period Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Month Amount", "SUM ( 'Month Facts'[Amount] )"),
                      ("Year Amount", "CALCULATE ( [Month Amount], 'Month List'[Year] = MAX ( 'Month List'[Year] ) )")])
    s.rel("Month Facts", "Month End", "Month List", "Month End")
    s.rel("Month Facts", "Month Start", "Month List", "Month Start", "isActive: false")
    s.rel("Month Facts", "Area Key", "Area", "Area Key")
    s.rel("Month Facts", "Period Key", "Reporting Period", "Period Key")
    lay = _layout([("advancedSlicerVisual", {"Values": ["'Month List'[Year]"]}),
                   ("cardVisual", {"Data": ["[Month Amount]"]}), ("cardVisual", {"Data": ["[Year Amount]"]}),
                   ("cardVisual", {"Data": ["[Months In Year]"]}),
                   ("tableEx", {"Values": ["'Year Pick'[Year]", "'Year Span'[Low]", "'Year Rows'[Rows]"]})])
    return s.text(), lay


def all_model(n_refresh=2):
    s = Script(model_lines=RANGE_PARAMS)
    add_months(s)
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    names = add_refresh(s, n_refresh)
    for nm in names:
        s.rel(nm, "Month End", "Month List", "Month End")
        s.rel(nm, "Area Key", "Area", "Area Key")
    s.table("Facts", [("Amount", "decimal", []), ("Count", "int64", [])],
            measures=[("Amount Total", "SUM ( Facts[Amount] )"), ("Count Total", "SUM ( Facts[Count] )"),
                      ("Amount Max", "MAX ( Facts[Amount] )"), ("Amount Min", "MIN ( Facts[Amount] )"),
                      ("Row Count", "COUNTROWS ( Facts )")])
    add_param(s, ["Amount Total", "Count Total", "Amount Max", "Amount Min", "Row Count"])
    add_summary(s)
    add_display(s)
    lay = _layout([("advancedSlicerVisual", {"Values": ["'Month List'[Year]"]}),
                   ("cardVisual", {"Data": [f"[{names[0]} Amount]"]}),
                   ("advancedSlicerVisual", {"Values": ["'Pick Measure'[Pick Measure]"]}),
                   ("cardVisual", {"Data": ["[Summary A]"]}), ("cardVisual", {"Data": ["[Display Count]"]}),
                   ("cardVisual", {"Data": ["[Months In Year]"]})])
    return s.text(), lay


MODELS = {"refresh": refresh_model, "formula": formula_model, "months": months_model, "all": all_model}


def model(name):
    return MODELS[name]()


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for nm in (sys.argv[2:] or MODELS):
        text, lay = MODELS[nm]()
        (out / f"{nm}.tmdl").write_text(text, encoding="utf-8")
        (out / f"{nm}-layout.json").write_text(json.dumps(lay, indent=1), encoding="utf-8")
