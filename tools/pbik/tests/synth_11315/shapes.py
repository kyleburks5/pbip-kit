"""v1.13.15 made-up shapes for the ordered build: small generic models (no real names, IDs, values or sources).

    import shapes; text, layout = shapes.star()          # every builder returns (TMDL script text, layout dict)

`star(names=MISLEADING)` gives the same model misleading names (a fact called "Month List", a date table called
"Customer"), so a test proves the build decides nothing by name.
"""
import pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "synth_11311"))
from fixtures import Script, _typed_in, _layout  # noqa: E402

DEFAULT = {"date": "Date Table", "region": "Region", "product": "Product", "fact": "Fact Sales", "amount": "Amount",
           "rkey": "Region Key", "pkey": "Product Key", "rname": "Region Name", "band": "Band", "year": "Year"}
MISLEADING = {"date": "Customer", "region": "Calendar", "product": "Sales Fact", "fact": "Month List",
              "amount": "Year", "rkey": "Date", "pkey": "Month Name", "rname": "Order Date", "band": "Is Open",
              "year": "Amount ID"}   # every name chosen to mislead a name-based rule


def star(extra=None, names=None):
    n = dict(DEFAULT, **(names or {}))
    q = lambda x: "'" + x + "'"  # noqa: E731
    s = Script()
    s.table(n["date"], [("Date", "dateTime", []), (n["year"], "int64", [], "YEAR ( [Date] )")],
            lines=["dataCategory: Time"])
    s.table(n["region"], [(n["rkey"], "int64", []), (n["rname"], "string", [])])
    s.table(n["product"], [(n["pkey"], "string", []), ("Product Name", "string", []), (n["band"], "string", [])])
    s.table(n["fact"], [("Order Date", "dateTime", []), (n["rkey"], "int64", []), (n["pkey"], "string", []),
                        (n["amount"], "decimal", ["formatString: \\$#,0.00"]), ("Units", "int64", []),
                        ("Share", "double", ["formatString: 0.0%"])],
            measures=[("Total Amount", f"SUM ( {q(n['fact'])}[{n['amount']}] )"),
                      ("Units Sold", f"SUM ( {q(n['fact'])}[Units] )"),
                      ("Open Amount", f"CALCULATE ( [Total Amount], {q(n['product'])}[{n['band']}] = \"Open\" )")])
    s.rel(n["fact"], "Order Date", n["date"], "Date")
    s.rel(n["fact"], n["rkey"], n["region"], n["rkey"])
    s.rel(n["fact"], n["pkey"], n["product"], n["pkey"])
    for f in extra or ():
        f(s)
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("slicer", {"Values": [f"{q(n['region'])}[{n['rname']}]"]}),
                   ("slicer", {"Values": [f"{q(n['date'])}[{n['year']}]"]})])
    return s.text(), lay


def with_typed_map(s):
    s.table("Region Group Map", [("Region Key", "int64", []), ("Group", "string", [])],
            source=_typed_in([["7", "North"], ["31", "South"], ["44", "North"]], ["Region Key", "Group"]))
    s.rel("Region Group Map", "Region Key", "Region", "Region Key")


def with_derived_one_side(s):
    """A DAX one side built from its own many side (its keys come from the fact)."""
    s.table("Product Keys", [("Product Key", "string", [], None, "Fact Sales[Product Key]")],
            calc="DISTINCT ( 'Fact Sales'[Product Key] )")         # a column taken as is: Desktop's Table[Column]
    s.table("Fact Returns", [("Product Key", "string", []), ("Returned", "decimal", [])])
    s.rel("Fact Returns", "Product Key", "Product Keys", "Product Key")


def with_big_join(s):
    """A DAX table that multiplies two facts: far over the ceiling at the start, shrunk until it fits."""
    s.table("Fact Visits", [("Region Key", "int64", []), ("Visits", "int64", [])])
    s.rel("Fact Visits", "Region Key", "Region", "Region Key")
    s.table("Pairs", [("Region Key", "int64", []), ("Visits", "int64", [])],
            calc="CROSSJOIN ( SELECTCOLUMNS ( 'Fact Sales', \"Region Key\", 'Fact Sales'[Region Key] ), "
                 "SELECTCOLUMNS ( 'Fact Visits', \"Visits\", 'Fact Visits'[Visits] ) )")


def with_fixed_calendar(s):
    """A calendar whose size the script fixes (fixed dates): never shrunk, listed as fixed by the script."""
    s.table("Long Calendar", [("Date", "dateTime", [])],
            calc="CALENDAR ( DATE ( 1990, 1, 1 ), DATE ( 2025, 12, 31 ) )")


def circle():
    """Two DAX tables that each read the other: no order can make either first."""
    s = Script()
    s.table("Alpha", [("Key", "int64", [])])
    s.table("Beta", [("Key", "int64", [])], calc="UNION ( SELECTCOLUMNS ( 'Alpha', \"Key\", 'Alpha'[Key] ), "
                                                 "SELECTCOLUMNS ( 'Gamma', \"Key\", 'Gamma'[Key] ) )")
    s.table("Gamma", [("Key", "int64", [])], calc="SELECTCOLUMNS ( 'Beta', \"Key\", 'Beta'[Key] )")
    return s.text(), _layout([])


def derived_far():
    """A one side built (through another DAX table) from its many side's own table."""
    s = Script()
    s.table("Alpha", [("Key", "int64", []), ("Beta Key", "int64", [])])
    s.table("Beta", [("Key", "int64", [])], calc="SELECTCOLUMNS ( 'Alpha', \"Key\", 'Alpha'[Beta Key] )")
    s.table("Gamma", [("Key", "int64", [])], calc="DISTINCT ( SELECTCOLUMNS ( 'Beta', \"Key\", 'Beta'[Key] ) )")
    s.rel("Alpha", "Beta Key", "Gamma", "Key")
    return s.text(), _layout([])


def with_duplicate_columns(s):
    """A DAX table whose formula gives two columns the same name (Desktop refuses it: refusal R-01)."""
    s.table("Pairs Twice", [("Region Key", "int64", [])],
            calc="CROSSJOIN ( SELECTCOLUMNS ( 'Region', \"Region Key\", 'Region'[Region Key] ), "
                 "SELECTCOLUMNS ( 'Fact Sales', \"Region Key\", 'Fact Sales'[Region Key] ) )")


def with_missing_declared_column(s):
    """A DAX table that declares a column its formula doesn't give (refusal R-08)."""
    s.table("Keys Only", [("Region Key", "int64", []), ("Label", "string", [])],
            calc="SELECTCOLUMNS ( 'Region', \"Region Key\", 'Region'[Region Key] )")


def with_sorted_name(s):
    """Region Name sorted by Region Key (for the sort-order refusal R-06)."""
    return s


def with_unknown_function(s):
    """A DAX table that calls a function no engine knows (made up): the pre-check calls it unsupported."""
    s.table("Odd Table", [("Region Key", "int64", [])],
            calc="MADEUPTABLEFN ( 'Region' )")


def with_decimal_key(text):
    """The star's Region key made a fixed decimal while the fact keeps a whole number (refusal R-03)."""
    return text.replace("column 'Region Key'\n\t\t\t\t\tdataType: int64",
                        "column 'Region Key'\n\t\t\t\t\tdataType: decimal", 1)


def with_typed_one_side_repeated(s):
    """A typed-in one side with a repeated key: copied as written, so the one-side-unique invariant stops it (R-04)."""
    s.table("Status List", [("Status Key", "int64", []), ("Label", "string", [])],
            source=_typed_in([["1", "Open"], ["1", "Shut"], ["2", "Held"]], ["Status Key", "Label"]))
    s.table("Fact Visits", [("Status Key", "int64", []), ("Visits", "int64", [])])
    s.rel("Fact Visits", "Status Key", "Status List", "Status Key")


def with_lineage_join_bare_source(s):
    """The large fixture's broken declaration (refusal R-09): a column the formula takes as is from 'Fact Sales'
    declared as [Region Key] (Desktop names it Fact Sales[Region Key]), with a relationship on it."""
    s.table("Region Join", [("Region Key", "int64", []), ("Region Name", "string", [])],
            calc="GENERATE ( SUMMARIZE ( 'Fact Sales', 'Fact Sales'[Region Key] ), VAR __k = 'Fact Sales'[Region Key] "
                 "RETURN SELECTCOLUMNS ( FILTER ( 'Region', 'Region'[Region Key] = __k ), \"Region Name\", "
                 "'Region'[Region Name] ) )")
    s.rel("Region Join", "Region Key", "Region", "Region Key")


def with_lineage_join_desktop_source(s, case=str):
    """The same table declared as Desktop names it: Fact Sales[Region Key] (case=str.upper: case ignored)."""
    s.table("Region Join", [("Region Key", "int64", [], None, case("Fact Sales") + "[" + case("Region Key") + "]"),
                            ("Region Name", "string", [])],
            calc="GENERATE ( SUMMARIZE ( 'Fact Sales', 'Fact Sales'[Region Key] ), VAR __k = 'Fact Sales'[Region Key] "
                 "RETURN SELECTCOLUMNS ( FILTER ( 'Region', 'Region'[Region Key] = __k ), \"Region Name\", "
                 "'Region'[Region Name] ) )")
    s.rel("Region Join", "Region Key", "Region", "Region Key")


def with_named_column_declared_as_lineage(s):
    """A column the formula makes by name ("K") declared as if taken as is (Region[K]): Desktop gives it [K]."""
    s.table("Key List", [("K", "int64", [], None, "Region[K]")],
            calc="SELECTCOLUMNS ( 'Region', \"K\", 'Region'[Region Key] )")
