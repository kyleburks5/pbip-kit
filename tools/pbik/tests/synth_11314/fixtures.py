"""The v1.13.14 made-up fixtures. Everything here is invented: generic names (sales table, store table, store group
map, month list), no real names, IDs, values or sources.

    import fixtures as FX; FX.write(folder, "group_join") -> (script path, layout path)

Shapes:
- group_join (A): a sales fact and a store-to-group map; a calculated table that groups the fact, then joins the map
  row by row (GENERATE over the map's columns of a FILTER on the store key), and one that groups the fact's own columns
  (SUMMARIZECOLUMNS). Their size is at most the fact rows times the map rows per store;
- cross_join (A): the same fact and map multiplied by a real CROSSJOIN (refused over the cap);
- calendar_named (B): a query table named "Calendar" with a date column and a text "Months" key, the many side of a
  join to a short typed-in month list, next to a real date table (marked as a date table) that still gets one row per
  day;
- slicer_pages (C): one page where the slicer's field reaches the page's measure, one where it reaches none (strip
  text and a number from a table the slicer's list doesn't join);
- group_join_query_map (G): group_join with the map loaded by a query instead of typed in;
- word_filter_on_number (G): a measure compares a whole-number column with a word;
- three_errors (D, I): different hard errors at once (keys across types, a DAX table over the cap; the tests add
  words as made-up values of a whole-number column).
"""
import json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "synth_11311"))
from fixtures import Script, _layout, _typed_in  # noqa: E402  the v1.13.11 script writer

# the map is typed into the model (Enter data): 8 stores, each in 2 groups
MAP_ROWS = [[str(k), g] for k in range(1, 9) for g in ("Group A", "Group B" if k % 2 else "Group C")]

GROUP_JOIN_DAX = """
GENERATE (
    SUMMARIZE ( 'Sales Table', 'Sales Table'[Store Key], 'Sales Table'[Order Date] ),
    SELECTCOLUMNS (
        FILTER ( 'Store Group Map', 'Store Group Map'[Store Key] = 'Sales Table'[Store Key] ),
        "Group Name", 'Store Group Map'[Group Name]
    )
)"""   # SELECTCOLUMNS: Desktop refuses a table with two columns named Store Key (Desktop 2.160 test, 2026-12-09)

GROUP_COLUMNS_DAX = """
SUMMARIZECOLUMNS (
    'Sales Table'[Store Key],
    'Sales Table'[Order Date],
    "Sales Amount", SUM ( 'Sales Table'[Amount] )
)"""


def _base(s, typed_map=True):
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", [])], lines=["dataCategory: Time"])
    s.table("Store Table", [("Store Key", "int64", []), ("Store Name", "string", [])])
    s.table("Store Group Map", [("Store Key", "int64", []), ("Group Name", "string", [])],
            source=None if not typed_map else _typed_in(MAP_ROWS, ["Store Key", "Group Name"],
                             ', #"Typed" = Table.TransformColumnTypes(Source,{{"Store Key", Int64.Type}}) in #"Typed"'))
    s.table("Sales Table", [("Store Key", "int64", []), ("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Sales Table'[Amount] )")])
    s.rel("Sales Table", "Store Key", "Store Table", "Store Key")
    s.rel("Sales Table", "Order Date", "Date Table", "Date")
    s.rel("Store Group Map", "Store Key", "Store Table", "Store Key")


def group_join(typed_map=True):
    s = Script()
    _base(s, typed_map)
    s.table("Store Day Groups", [("Store Key", "int64", [], None, "Sales Table[Store Key]"),   # as Desktop writes a
                                 ("Order Date", "dateTime", [], None, "Sales Table[Order Date]"),   # column taken as is
                                 ("Group Name", "string", [])],
            calc=GROUP_JOIN_DAX)
    s.table("Store Day Sales", [("Store Key", "int64", [], None, "Sales Table[Store Key]"),
                                ("Order Date", "dateTime", [], None, "Sales Table[Order Date]"),
                                ("Sales Amount", "decimal", [])],
            calc=GROUP_COLUMNS_DAX)
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Store Day Groups'[Group Name]", "'Store Day Groups'[Store Key]"]}),
                   ("tableEx", {"Values": ["'Store Day Sales'[Store Key]", "'Store Day Sales'[Sales Amount]"]})])
    return s.text(), lay


def cross_join():
    s = Script()
    _base(s)
    s.table("Every Pair", [("Order Date", "dateTime", []), ("Store Key", "int64", [], None, "Store Group Map[Store Key]"),
                           ("Group Name", "string", [], None, "Store Group Map[Group Name]")],
            calc="CROSSJOIN ( SELECTCOLUMNS ( 'Sales Table', \"Order Date\", 'Sales Table'[Order Date] ), "
                 "'Store Group Map' )")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Every Pair'[Group Name]"]})])
    return s.text(), lay


# the short typed-in list (Enter data): one row per plan month code
MONTH_CODES = [[f"M{k:02d}", str(k)] for k in range(1, 13)]


def calendar_named():
    s = Script()
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", []), ("Month", "string", [])],
            lines=["dataCategory: Time"])
    s.table("Sales Table", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Sales Table'[Amount] )")])
    # a query table named like a calendar, not a date table (not marked, nothing joins its date): one row per plan
    # month, its "Months" column a key into the typed-in list
    s.table("Calendar", [("Month Start", "dateTime", []), ("Months", "string", []), ("Plan Amount", "decimal", [])],
            measures=[("Total Plan", "SUM ( 'Calendar'[Plan Amount] )")])
    s.table("Month List", [("Months", "string", []), ("Month Order", "int64", [])],
            source=_typed_in(MONTH_CODES, ["Months", "Month Order"],
                             ', #"Typed" = Table.TransformColumnTypes(Source,{{"Month Order", Int64.Type}}) in #"Typed"'))
    s.rel("Sales Table", "Order Date", "Date Table", "Date")
    s.rel("Calendar", "Months", "Month List", "Months")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Month List'[Months]", "[Total Plan]"]}),
                   ("tableEx", {"Values": ["'Date Table'[Year]", "[Total Amount]"]})])
    return s.text(), lay


def slicer_pages():
    """Page 1: a store slicer and the sales total (the slicer matters). Page 2: a slicer on a list no table joins,
    with a strip of text and the sales total (no measure there depends on the slicer's field)."""
    s = Script()
    _base(s)
    s.table("Sales Table 2", [("Note", "string", [])],
            measures=[("Page Title", '"Sales by store"'),
                      ("Strip Text", "\"Figures are made up; \" & FORMAT ( COUNTROWS ( 'Date Table' ), \"0\" ) & \" days\"")])
    s.table("Colour List", [("Colour", "string", [])],
            source=_typed_in([["Red"], ["Blue"], ["Green"]], ["Colour"]))
    lay = {"pages": {"P1": {"displayName": "Stores"}, "P2": {"displayName": "Colours"}}, "retired": [], "visuals": [
        {"id": "P1-V01", "name": "v1", "page": "P1", "type": "advancedSlicerVisual", "x": 32, "y": 32, "w": 300,
         "h": 100, "bindings": {"Values": ["'Store Table'[Store Name]"]}, "build": {"method": "native"}},
        {"id": "P1-V02", "name": "v2", "page": "P1", "type": "cardVisual", "x": 32, "y": 152, "w": 300, "h": 100,
         "bindings": {"Data": ["[Total Amount]"]}, "build": {"method": "native"}},
        {"id": "P1-V03", "name": "v3", "page": "P1", "type": "cardVisual", "x": 32, "y": 272, "w": 300, "h": 100,
         "bindings": {"Data": ["[Page Title]"]}, "build": {"method": "native"}},
        {"id": "P2-V01", "name": "v4", "page": "P2", "type": "advancedSlicerVisual", "x": 32, "y": 32, "w": 300,
         "h": 100, "bindings": {"Values": ["'Colour List'[Colour]"]}, "build": {"method": "native"}},
        {"id": "P2-V02", "name": "v5", "page": "P2", "type": "cardVisual", "x": 32, "y": 152, "w": 300, "h": 100,
         "bindings": {"Data": ["[Strip Text]"]}, "build": {"method": "native"}},
        {"id": "P2-V03", "name": "v6", "page": "P2", "type": "cardVisual", "x": 32, "y": 272, "w": 300, "h": 100,
         "bindings": {"Data": ["[Total Amount]"]}, "build": {"method": "native"}}]}
    return s.text(), lay


def three_errors():
    """Hard errors at once. v1.13.18: two joins of a fixed decimal key under a whole-number key and a column with no
    type, so three are listed together (a column with no type hides nothing); the DAX table that multiplies two
    fact-sized tables and the words given for a whole-number column are no longer errors (the pipeline shrinks the
    table, and never puts a word in a number column)."""
    s = Script()
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", [])], lines=["dataCategory: Time"])
    s.table("Product Table", [("Product Key", "int64", []), ("Product Name", "string", [])])
    s.table("Store Table", [("Store Key", "int64", []), ("Store Name", "string", [])])
    s.table("Sales Table", [("Product Key", "decimal", []), ("Store Key", "decimal", []), ("Order Date", "dateTime", []),
                            ("Priority", "string", []), ("Priority Rank", "int64", []), ("Note", None, []),
                            ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Sales Table'[Amount] )")])
    s.table("Return Table", [("Order Date", "dateTime", []), ("Refund", "decimal", [])])
    s.table("Every Pair", [("Amount", "decimal", []), ("Refund", "decimal", [])],
            calc="CROSSJOIN ( SELECTCOLUMNS ( 'Sales Table', \"Amount\", 'Sales Table'[Amount] ), "
                 "SELECTCOLUMNS ( 'Return Table', \"Refund\", 'Return Table'[Refund] ) )")
    s.rel("Sales Table", "Product Key", "Product Table", "Product Key")
    s.rel("Sales Table", "Store Key", "Store Table", "Store Key")
    s.rel("Sales Table", "Order Date", "Date Table", "Date")
    s.rel("Return Table", "Order Date", "Date Table", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Sales Table'[Priority]", "'Sales Table'[Priority Rank]", "'Product Table'[Product Name]",
                                          "'Store Table'[Store Name]", "'Sales Table'[Note]", "[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Every Pair'[Refund]"]})])
    return s.text(), lay


def group_join_query_map():
    """group_join with the map loaded by a query (no typed-in rows to count): a map has no numbers or dates of its
    own, so it is never sized like a fact."""
    return group_join(typed_map=False)


def word_filter_on_number():
    """A measure compares a whole-number column with a word (it gives an error in the real model too); the automatic
    fix for a blank measure must never put that word into the number column."""
    s = Script()
    _base(s)
    s.table("Sales Table 2", [("Note", "string", [])],
            measures=[("Rank High Amount", "CALCULATE ( [Total Amount], 'Store Table'[Store Key] = \"High\" )")])
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}), ("cardVisual", {"Data": ["[Rank High Amount]"]}),
                   ("tableEx", {"Values": ["'Store Table'[Store Name]", "[Total Amount]"]})])
    return s.text(), lay


SHAPES = {"group_join_query_map": group_join_query_map, "word_filter_on_number": word_filter_on_number,
          "three_errors": three_errors, "group_join": group_join, "cross_join": cross_join, "calendar_named": calendar_named,
          "slicer_pages": slicer_pages}


def write(folder, shape, text=None):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    t, lay = SHAPES[shape]()
    f = folder / f"{shape}.tmdl"
    f.write_text(text if text is not None else t, encoding="utf-8")
    lp = folder / "layout.json"
    lp.write_text(json.dumps(lay, indent=1), encoding="utf-8")
    return f, lp
