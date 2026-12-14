"""v1.13.21 shapes: made-up descriptions of the shapes the work collect-all found after every table was built (generic
names only: no real names, IDs, values or sources). Each adds its tables to a Script; `model()` has them all.

1. add_choices: a small typed-in option table whose text label is sorted by an order column; the same label appears
   once per group, each time with another order number (Desktop opens and refreshes it, v1.13.21 Desktop test).
2. add_text_codes: a lookup whose key is text, joined from a summarised fact (a DAX table) and from a query-loaded
   summary, both with a whole-number key.
3. unmatched(): a fact whose whole-number key joins a typed-in lookup of codes with letters: no key can ever match, so
   the kit can't make that fact.
4. THEME / write_theme: a layout that names a project theme by a relative path, and that theme.
5. add_visits: a fact with a date, count and flag columns that measures only add up or compare, and one band column a
   slicer shows.
6. two_reports(): two separate stars and a table loaded in a way the kit can't make; the layout uses one star only.
"""
import json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "synth_11311"))
from fixtures import Script, _typed_in, _layout  # noqa: E402

OPTION_ROWS = [["High", "1", "A"], ["Low", "2", "A"], ["High", "3", "B"], ["Low", "4", "B"], ["High", "5", "C"],
               ["Low", "6", "C"]]
THEME = "design/themes/team-colours.json"
COUNT_FLAGS = [f"Counter {k}" for k in range(1, 5)] + [f"Flag {k}" for k in range(1, 5)]


def add_choices(s, name="Choice List"):
    s.table(name, [("Choice", "string", ["sortByColumn: 'Choice Order'"]), ("Choice Order", "int64", []),
                   ("Choice Group", "string", [])],
            source=_typed_in(OPTION_ROWS, ["Choice", "Choice Order", "Choice Group"]),
            measures=[("Picked Choice", f"SELECTEDVALUE ( '{name}'[Choice], \"all\" )")])


def add_text_codes(s):
    s.table("Depot List", [("Depot Code", "string", []), ("Depot Name", "string", [])])
    s.table("Trips", [("Depot No", "int64", []), ("Trip Cost", "decimal", [])],
            measures=[("Trip Total", "SUM ( Trips[Trip Cost] )")])
    s.table("Depot Totals", [("Depot No", "int64", [], None, "Trips[Depot No]"),
                             ("Cost", "decimal", [], None, "[Cost]")],
            calc='SUMMARIZECOLUMNS ( Trips[Depot No], "Cost", SUM ( Trips[Trip Cost] ) )',
            measures=[("Depot Cost", "SUM ( 'Depot Totals'[Cost] )")])
    s.table("Depot Months", [("Depot No", "int64", []), ("Month Cost", "decimal", [])],
            measures=[("Month Cost Total", "SUM ( 'Depot Months'[Month Cost] )"),
                      ("First Depots", "CALCULATE ( [Month Cost Total], 'Depot List'[Depot Code] = \"North\" )")])
    s.rel("Depot Totals", "Depot No", "Depot List", "Depot Code")
    s.rel("Depot Months", "Depot No", "Depot List", "Depot Code")


def add_visits(s):
    ms = [(f"Total {x}", f"SUM ( Visits[{x}] )") for x in COUNT_FLAGS[:4]]
    ms += [(f"Rows With {x}", f"CALCULATE ( COUNTROWS ( Visits ), Visits[{x}] = 1 )") for x in COUNT_FLAGS[4:6]]
    ms += [(f"Rows With {x}", f"COUNTROWS ( FILTER ( Visits, Visits[{x}] = 1 ) )") for x in COUNT_FLAGS[6:]]
    s.table("Visits", [("Visit Date", "dateTime", []), ("Visit Band", "int64", [])]
            + [(x, "int64", []) for x in COUNT_FLAGS], measures=ms + [("Visit Rows", "COUNTROWS ( Visits )")])


def visuals():
    return [("advancedSlicerVisual", {"Values": ["'Choice List'[Choice]"]}),
            ("cardVisual", {"Data": ["[Picked Choice]"]}),
            ("advancedSlicerVisual", {"Values": ["'Depot List'[Depot Name]"]}),
            ("cardVisual", {"Data": ["[Depot Cost]"]}), ("cardVisual", {"Data": ["[Month Cost Total]"]}),
            ("slicer", {"Values": ["Visits[Visit Band]"]}), ("cardVisual", {"Data": ["[Visit Rows]"]}),
            ("cardVisual", {"Data": [f"[Total {x}]" for x in COUNT_FLAGS[:4]]}),
            ("cardVisual", {"Data": [f"[Rows With {x}]" for x in COUNT_FLAGS[4:]]})]


def model():
    s = Script()
    add_choices(s)
    add_text_codes(s)
    add_visits(s)
    return s.text(), _layout(visuals())


def unmatched():
    """A made-up lookup of codes with letters joined from a whole-number key: no key can match."""
    s = Script()
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Letter Codes", [("Code", "string", [])], source=_typed_in([["A1"], ["B2"], ["C3"]], ["Code"]))
    s.table("Counted", [("Code No", "int64", []), ("Area Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Counted Amount", "SUM ( Counted[Amount] )")])
    s.table("Other Facts", [("Area Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Other Amount", "SUM ( 'Other Facts'[Amount] )")])
    s.rel("Counted", "Code No", "Letter Codes", "Code")
    s.rel("Counted", "Area Key", "Area", "Area Key")
    s.rel("Other Facts", "Area Key", "Area", "Area Key")
    return s.text(), _layout([("advancedSlicerVisual", {"Values": ["Area[Area Name]"]}),
                              ("slicer", {"Values": ["'Letter Codes'[Code]"]}),
                              ("cardVisual", {"Data": ["[Other Amount]"]}),
                              ("cardVisual", {"Data": ["[Counted Amount]"]})])


USED = {"Area", "Orders", "Order Summary", "Band List"}          # two_reports: what the layout needs, and no more


def two_reports():
    """The layout shows one card, one label and one slicer. It needs: the measure (through another measure), the DAX
    table it sums, the fact that table reads, the label's sort column, the table a calculated column reads, and the
    joins between them. A second star, a spare measure and a table the kit can't make are not needed."""
    s = Script()
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", ["sortByColumn: 'Area Order'"]),
                     ("Area Order", "int64", []), ("Area Note", "string", [])])
    s.table("Band List", [("Band", "int64", []), ("Band Label", "string", [])])
    s.table("Orders", [("Area Key", "int64", []), ("Amount", "decimal", []), ("Unused", "string", []),
                       ("Band Size", "int64", [], "COUNTROWS ( 'Band List' )")],
            measures=[("Spare", "SUM ( Orders[Amount] ) + [Far Total]")])
    s.table("Order Summary", [("Area Key", "int64", [], None, "Orders[Area Key]"),
                              ("Total", "decimal", [], None, "[Total]"), ("Size", "int64", [], None, "[Size]")],
            calc='SUMMARIZECOLUMNS ( Orders[Area Key], "Total", SUM ( Orders[Amount] ), "Size", '
                 'MAX ( Orders[Band Size] ) )',
            measures=[("Summed", "SUM ( 'Order Summary'[Total] )"), ("Shown", "[Summed] + 0")])
    s.table("Far List", [("Far Key", "int64", []), ("Far Name", "string", [])])
    s.table("Far Facts", [("Far Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Far Total", "SUM ( 'Far Facts'[Amount] )")])
    s.table("Odd Table", [("Odd Key", "int64", []), ("Odd Name", "string", [])])
    s.rel("Orders", "Area Key", "Area", "Area Key")
    s.rel("Order Summary", "Area Key", "Area", "Area Key")
    s.rel("Far Facts", "Far Key", "Far List", "Far Key")
    text = s.text().replace("partition 'Odd Table' = m", "partition 'Odd Table' = entity")
    assert "= entity" in text
    return text, _layout([("cardVisual", {"Data": ["[Shown]"]}),
                          ("advancedSlicerVisual", {"Values": ["Area[Area Name]"]})])


def write_theme(root):
    """The project's own theme file, where its layout names it."""
    f = pathlib.Path(root) / THEME
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"name": "Team colours", "dataColors": ["#1F4E79", "#C55A11", "#548235"]}, indent=1),
                 encoding="utf-8")
    return f
