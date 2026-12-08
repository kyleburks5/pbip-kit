"""The v1.13.11 made-up fixtures: model scripts in the four shapes the made-up model step got wrong, plus the bridge
crash. Everything here is invented: generic names (fact table, date table, bridge table, lookup table), no real names,
IDs, values or sources.

    import fixtures as FX; FX.write(folder, "bridge") -> (script path, layout path)

Shapes: bridge (A), chained (B: a hidden template date table and a visible copy with no types), autodate (automatic
date/time tables), measureonly (a measures-only table whose only column was removed in its query), others (a
calculated lookup of a fact column's members plus one typed-in "Others" row).
"""
import json, pathlib

T = "\t"
SQL = 'let Source = Sql.Database("db.example.invalid", "made_up") in Source'


def _q(name):
    return name if name.replace("_", "a").isalnum() and not name[0].isdigit() else "'" + name.replace("'", "''") + "'"


class Script:
    def __init__(self, model="Made Up Model", model_lines=()):
        self.L = ["createOrReplace", "", T + f"database {_q(model)}", T * 2 + "compatibilityLevel: 1604", "",
                  T * 2 + "model Model", T * 3 + "culture: en-US"]
        self.L += [T * 3 + x for x in model_lines]
        self.L.append("")
        self.rels = 0

    def table(self, name, cols=(), measures=(), source=None, calc=None, lines=(), hierarchies=(), annotations=()):
        """cols: (name, type or None, [extra lines]); source: M code (default an SQL source); calc: DAX."""
        L, q = self.L, _q(name)
        L.append(T * 3 + f"table {q}")
        L += [T * 4 + x for x in lines]
        L.append("")
        for spec in cols:
            cname, typ, extra = spec[:3]
            expr = spec[3] if len(spec) > 3 else None
            L.append(T * 4 + f"column {_q(cname)}" + (f" = {expr}" if expr else ""))
            if typ:
                L.append(T * 5 + f"dataType: {typ}")
            if not expr:
                src = spec[4] if len(spec) > 4 else (f"[{cname}]" if calc is not None else cname)
                L.append(T * 5 + f"sourceColumn: {src}")   # Desktop: Fact Table[Member] for a column taken as is
            L += [T * 5 + e for e in extra]
            L.append("")
        for mname, expr, *extra in measures:          # v1.13.12: optional extra lines (formatString, ...)
            L.append(T * 4 + f"measure {_q(mname)} = {expr}")
            L += [T * 5 + e for e in (extra[0] if extra else [])]
            L.append("")
        for hname, levels in hierarchies:
            L.append(T * 4 + f"hierarchy {_q(hname)}")
            L.append("")
            for lv in levels:
                L += [T * 5 + f"level {_q(lv)}", T * 6 + f"column: {_q(lv)}", ""]
        if calc is not None:
            L += [T * 4 + f"partition {q} = calculated", T * 5 + "mode: import", T * 5 + "source = ```"]
            L += [T * 6 + x for x in calc.strip().splitlines()]
            L += [T * 6 + "```", ""]
        else:
            L += [T * 4 + f"partition {q} = m", T * 5 + "mode: import", T * 5 + "source = " + (source or SQL), ""]
        L += [T * 4 + f"annotation {k} = {v}" for k, v in annotations]
        L.append("")

    def rel(self, ft, fc, tt, tc, *extra):
        self.rels += 1
        self.L += [T * 3 + f"relationship 00000000-0000-4000-8000-{self.rels:012d}"]
        self.L += [T * 4 + x for x in extra]
        self.L += [T * 4 + f"fromColumn: {_q(ft)}.{_q(fc)}", T * 4 + f"toColumn: {_q(tt)}.{_q(tc)}", ""]

    def text(self):
        return "\n".join(self.L) + "\n"


def _layout(visuals, page="Main"):
    out = []
    for k, (typ, binds) in enumerate(visuals, 1):
        out.append({"id": f"P1-V{k:02d}", "name": f"v{k}", "page": "P1", "type": typ, "x": 32, "y": 32 + 120 * (k - 1),
                    "w": 900, "h": 100, "bindings": binds, "build": {"method": "native"}})
    return {"pages": {"P1": {"displayName": page}}, "retired": [], "visuals": out}


# ---------------------------------------------------------------- A: a bridge between a text-key DAX table and the dates
BRIDGE_DAX = """
VAR EndDay = MAXX ( ALLNOBLANKROW ( 'Date Table'[Date] ), [Date] )
RETURN
UNION (
    GENERATE (
        SELECTCOLUMNS ( FILTER ( ALLNOBLANKROW ( 'Period Lookup' ), 'Period Lookup'[Period Order] = 1 ), "Period", [Period] ),
        SELECTCOLUMNS (
            FILTER ( ALLNOBLANKROW ( 'Date Table'[Date] ),
                'Date Table'[Date] >= DATE ( YEAR ( EndDay ), 1, 1 ) && 'Date Table'[Date] <= EndDay ),
            "Date", [Date] )
    ),
    GENERATE (
        SELECTCOLUMNS ( FILTER ( ALLNOBLANKROW ( 'Period Lookup' ), 'Period Lookup'[Period Order] = 2 ), "Period", [Period] ),
        SELECTCOLUMNS (
            FILTER ( ALLNOBLANKROW ( 'Date Table'[Date] ),
                'Date Table'[Date] > EDATE ( EndDay, -24 ) && 'Date Table'[Date] <= EndDay ),
            "Date", [Date] )
    )
)"""   # ALLNOBLANKROW: a calculated table that reads the one side of its own relationship (Desktop: circular otherwise)

def bridge():
    s = Script()
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", [])], lines=["dataCategory: Time"])
    s.table("Fact Table", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Fact Table'[Amount] )")])
    # the text-key DAX table: one row per period name, its key column typed by the script
    s.table("Period Lookup", [("Period", "string", []), ("Period Order", "int64", [])],
            calc='DATATABLE ( "Period", STRING, "Period Order", INTEGER, '
                 '{ { "Year to date", 1 }, { "Last 24 months", 2 } } )')
    # the bridge: one row per period and date it covers, imported, typed by the script
    s.table("Bridge Table", [("Period", None, []), ("Date", None, [])], calc=BRIDGE_DAX)
    s.rel("Bridge Table", "Period", "Period Lookup", "Period")
    s.rel("Bridge Table", "Date", "Date Table", "Date", "crossFilteringBehavior: bothDirections")
    s.rel("Fact Table", "Order Date", "Date Table", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("advancedSlicerVisual", {"Values": ["'Period Lookup'[Period]"]}),
                   ("tableEx", {"Values": ["'Date Table'[Year]", "[Total Amount]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- B: a hidden template and a visible copy
TEMPLATE_DAX = """
ADDCOLUMNS (
    CALENDAR ( DATE ( 2022, 1, 1 ), DATE ( 2026, 12, 31 ) ),
    "Year", YEAR ( [Date] ),
    "Quarter", "Q" & QUARTER ( [Date] ),
    "Month Number", MONTH ( [Date] ),
    "Month Name", FORMAT ( [Date], "mmm" ),
    "Fiscal Year", IF ( MONTH ( [Date] ) >= 7, YEAR ( [Date] ) + 1, YEAR ( [Date] ) ),
    "Weekday", WEEKDAY ( [Date], 2 )
)"""

VISIBLE_DAX = """
SELECTCOLUMNS (
    'Date Template',
    "Date", 'Date Template'[Date],
    "Year", 'Date Template'[Year],
    "Quarter", 'Date Template'[Quarter],
    "Month Number", 'Date Template'[Month Number],
    "Month Name", 'Date Template'[Month Name],
    "Fiscal Year", 'Date Template'[Fiscal Year]
)"""


def chained():
    s = Script()
    s.table("Date Template", [("Date", None, []), ("Year", None, []), ("Quarter", None, []),
                              ("Month Number", None, []), ("Month Name", None, []), ("Fiscal Year", None, []),
                              ("Weekday", None, [])],
            calc=TEMPLATE_DAX, lines=["isHidden"])
    s.table("Date Table", [("Date", None, ["formatString: Short Date"]),
                           ("Year", None, ["annotation SummarizationSetBy = User"]),
                           ("Quarter", None, []),
                           ("Month Number", None, ["isHidden"]),
                           ("Month Name", None, ["sortByColumn: 'Month Number'", "dataCategory: Months"]),
                           ("Fiscal Year", None, [])],
            calc=VISIBLE_DAX, lines=["dataCategory: Time"],
            hierarchies=[("Calendar", ["Year", "Quarter", "Month Name"])],
            annotations=[("PBI_Id", "made-up-0001")])
    s.table("Fact Table", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Fact Table'[Amount] )")])
    s.rel("Fact Table", "Order Date", "Date Table", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Date Table'[Month Name]", "'Date Table'[Year]", "[Total Amount]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- C: automatic date/time tables
LOCAL = ["LocalDateTable_0f1e2d3c-0000-4000-8000-00000000000a", "LocalDateTable_0f1e2d3c-0000-4000-8000-00000000000b"]
TEMPLATE = "DateTableTemplate_0f1e2d3c-0000-4000-8000-00000000000c"
LEVELS = [("Year", "int64", "YEAR ( [Date] )"), ("MonthNo", "int64", "MONTH ( [Date] )"),
          ("Month", "string", 'FORMAT ( [Date], "MMMM" )'), ("QuarterNo", "int64", "INT ( ( [MonthNo] + 2 ) / 3 )"),
          ("Quarter", "string", '"Qtr " & [QuarterNo]'), ("Day", "int64", "DAY ( [Date] )")]


def _date_table(s, name, src, marker):
    cols = [("Date", "dateTime", ["isHidden"])]
    cols += [(n, t, ["isHidden"] + (["sortByColumn: MonthNo"] if n == "Month" else
                                    ["sortByColumn: QuarterNo"] if n == "Quarter" else []), e) for n, t, e in LEVELS]
    s.table(name, cols, calc=src, lines=["isHidden", "showAsVariationsOnly"],
            hierarchies=[("Date Hierarchy", ["Year", "Quarter", "Month", "Day"])], annotations=[(marker, "true")])


def autodate():
    s = Script(model_lines=["", "annotation __PBI_TimeIntelligenceEnabled = 1"])
    rel = lambda k: f"00000000-0000-4000-8000-{k:012d}"
    s.table("Fact Table", [
        ("Order Date", "dateTime", ["", "variation Variation", T + "isDefault", T + f"relationship: {rel(1)}",
                                    T + f"defaultHierarchy: {LOCAL[0]}.'Date Hierarchy'"]),
        ("Ship Time", "dateTime", ["formatString: General Date", "", "variation Variation", T + "isDefault",
                                   T + f"relationship: {rel(2)}", T + f"defaultHierarchy: {LOCAL[1]}.'Date Hierarchy'"]),
        ("Amount", "decimal", [])], measures=[("Total Amount", "SUM ( 'Fact Table'[Amount] )")])
    for name, col in zip(LOCAL, ("Order Date", "Ship Time")):
        _date_table(s, name, f"Calendar ( Date ( Year ( MIN ( 'Fact Table'[{col}] ) ), 1, 1 ), "
                             f"Date ( Year ( MAX ( 'Fact Table'[{col}] ) ), 12, 31 ) )", "__PBI_LocalDateTable")
    _date_table(s, TEMPLATE, "Calendar ( Date ( 2015, 1, 1 ), Date ( 2015, 1, 1 ) )", "__PBI_TemplateDateTable")
    s.rel("Fact Table", "Order Date", LOCAL[0], "Date", "joinOnDateBehavior: datePartOnly")
    s.rel("Fact Table", "Ship Time", LOCAL[1], "Date", "joinOnDateBehavior: datePartOnly")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": [{"dateLevel": "'Fact Table'[Ship Time]", "level": "Year"},
                                           {"dateLevel": "'Fact Table'[Ship Time]", "level": "Month"},
                                           "[Total Amount]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- D: a measures-only table (its column removed)
def _typed_in(rows, cols, then=""):
    import base64, zlib
    raw = zlib.compress(json.dumps(rows).encode("utf-8"))[2:-4]
    b64 = base64.b64encode(raw).decode("ascii")
    header = ", ".join(f"{c} = _t" for c in cols)
    return ('let Source = Table.FromRows(Json.Document(Binary.Decompress(Binary.FromText("' + b64 + '", '
            'BinaryEncoding.Base64), Compression.Deflate)), let _t = ((type nullable text) meta '
            '[Serialized.Text = true]) in type table [' + header + '])' + then)


MEASURES = [("Total Amount", "SUM ( 'Fact Table'[Amount] )"),
            ("Order Count", "COUNTROWS ( 'Fact Table' )"),
            ("Average Amount", "DIVIDE ( [Total Amount], [Order Count] )"),
            ("Largest Amount", "MAX ( 'Fact Table'[Amount] )"),
            ("Discounted Amount", "SUMX ( 'Fact Table', 'Fact Table'[Amount] * ( 1 - 'Fact Table'[Discount] ) )")]


def measureonly():
    s = Script()
    s.table("Fact Table", [("Order Date", "dateTime", []), ("Region", "string", []), ("Amount", "decimal", []),
                           ("Discount", "double", []), ("Quantity", "int64", [])])
    s.table("Region Lookup", [("Region", "string", [])])
    s.table("Measures Table", [], measures=MEASURES,
            source=_typed_in([[""]], ["Column1"], ', #"Removed Columns" = Table.RemoveColumns(Source,{"Column1"}) '
                                                    'in #"Removed Columns"'))
    s.rel("Fact Table", "Region", "Region Lookup", "Region")
    lay = _layout([("cardVisual", {"Data": ["[Average Amount]", "[Discounted Amount]"]}),
                   ("tableEx", {"Values": ["'Region Lookup'[Region]", "[Average Amount]"]})])
    return s.text(), lay


# ---------------------------------------------------------------- E: a calculated "Others" lookup of a fact column
OTHERS_DAX = """
UNION ( DISTINCT ( 'Fact Table'[Member] ), { "Others" } )"""

TOPN_DAX = """
VAR TopMembers = CALCULATETABLE ( TOPN ( 3, ALL ( 'Fact Table'[Member] ), [Total Amount] ), ALL ( 'Member Lookup' ) )
VAR Picked = SELECTEDVALUE ( 'Member Lookup'[Member] )
RETURN
    IF (
        Picked = "Others",
        CALCULATE ( [Total Amount], ALL ( 'Member Lookup' ), NOT 'Fact Table'[Member] IN TopMembers ),
        IF ( Picked IN TopMembers, [Total Amount] )
    )"""


def others():
    s = Script()
    s.table("Fact Table", [("Member", "string", []), ("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Fact Table'[Amount] )"),
                      ("Others Amount", "CALCULATE ( [Total Amount], 'Member Lookup'[Member] = \"Others\" )"),
                      ("Top Members Amount", "```" + TOPN_DAX.replace("\n", "\n" + T * 5) + "\n" + T * 5 + "```")])
    s.table("Member Lookup", [("Member", "string", ["isNameInferred", "isDataTypeInferred"], None, "Fact Table[Member]")],
            calc=OTHERS_DAX)
    s.rel("Fact Table", "Member", "Member Lookup", "Member", "crossFilteringBehavior: bothDirections")
    lay = _layout([("tableEx", {"Values": ["'Member Lookup'[Member]", "[Top Members Amount]"]}),
                   ("cardVisual", {"Data": ["[Total Amount]", "[Others Amount]"]})])
    return s.text(), lay


SHAPES = {"bridge": bridge, "chained": chained, "autodate": autodate, "measureonly": measureonly, "others": others}


def write(folder, shape):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text, lay = SHAPES[shape]()
    f = folder / f"{shape}.tmdl"
    f.write_text(text, encoding="utf-8")
    lp = folder / "layout.json"
    lp.write_text(json.dumps(lay, indent=1), encoding="utf-8")
    return f, lp
