"""v1.13.15: the Desktop refusal catalogue. Every kind of thing Power BI Desktop refuses to load, found in this kit's
Desktop tests, each with the check that finds it before the made-up model is written (docs/design/desktop-refusals.md
says the same in plain words; a test keeps the two in step and gives every entry its own made-up case).

The one-run build (synthrun.py) looks every problem up here: a problem whose kind is in the catalogue is a refusal
caught before Desktop ever sees it, said with its ID.
"""

CATALOGUE = [
    {"id": "R-01", "kind": "duplicate column names",
     "refusal": "a DAX table formula that gives two columns the same name (CROSSJOIN, GENERATE or ADDCOLUMNS of "
                "tables that share a column name)",
     "check": "the ordered build stops when the engine's result has a repeated column name",
     "source": "v1.13.14 scale rehearsal; v1.13.15 formula shapes"},
    {"id": "R-02", "kind": "size",
     "refusal": "a table too big to open (a DAX table of millions of rows built from made-up tables)",
     "check": "the size invariant: no made-up table over the ceiling unless the script fixes its size",
     "source": "v1.13.9 (a DAX table of 45 million rows); v1.13.15 ceiling 10,000"},
    {"id": "R-03", "kind": "key types",
     "refusal": "a relationship between column types Desktop doesn't join (fixed decimal with anything but fixed "
                "decimal, text with a decimal number, a date with text)",
     "check": "the key-types invariant",
     "source": "v1.13.11 and v1.13.13 Desktop tests (whole number with text joins; 3 matches 3.0)"},
    {"id": "R-04", "kind": "one side unique",
     "refusal": "a many-to-one relationship whose one side has a repeated or blank key",
     "check": "the one-side-unique invariant",
     "source": "v1.13.9 load check"},
    {"id": "R-05", "kind": "column types",
     "refusal": "a value that doesn't fit its column's type (month names in a whole-number column)",
     "check": "the column-types invariant",
     "source": "v1.13.9 load check"},
    {"id": "R-06", "kind": "sort order",
     "refusal": "a column sorted by a column that isn't there, by itself, or by a column it sorts in turn (a label "
                "repeated with different sort values is accepted)",
     "check": "the sort-order invariant",
     "source": "v1.13.21 Desktop tests (five made-up tables)"},
    {"id": "R-07", "kind": "tables in a circle",
     "refusal": "a circular dependency: tables that depend on each other through formulas and relationships (a sort "
                "column made from the column it sorts is the same circle, lesson D-05, but Desktop opens that model and "
                "the table never fills: the run stops on it under its own name)",
     "check": "the build order stops on a circle",
     "source": "Rep 7 (lesson D-05); v1.13.15 build order"},
    {"id": "R-08", "kind": "DAX table columns",
     "refusal": "a DAX table that doesn't give a column the script declares for it",
     "check": "the DAX-table-columns invariant",
     "source": "v1.13.11 bridge and template fixtures"},
    {"id": "R-09", "kind": "DAX table column source",
     "refusal": "a relationship on a DAX table column whose written source name isn't the one Desktop gives it "
                "(Table[Column] for a column the formula takes as is, [Name] for one it makes; case ignored): "
                "Desktop marks the column invalid and refuses the model",
     "check": "the pre-check and the ordered build (the engine's source names, Desktop's rule exactly)",
     "source": "v1.13.11 (a calculated lookup) and the v1.13.15 large acceptance model"},
]
ALIASES = {"over the ceiling": "R-02"}


def lookup(kind):
    """The catalogue entry for a problem kind, or None."""
    for e in CATALOGUE:
        if e["kind"] == kind:
            return e
    rid = ALIASES.get(kind)
    return next((e for e in CATALOGUE if e["id"] == rid), None) if rid else None


def caught(problems):
    """{catalogue ID: count} of the problems that are Desktop refusals caught before writing."""
    out = {}
    for p in problems:
        k = getattr(p, "kind", None) or (p.get("kind") if isinstance(p, dict) else None)
        e = lookup(k)
        if e:
            out[e["id"]] = out.get(e["id"], 0) + 1
    return out


def lines():
    return [f"{e['id']} {e['refusal']}. Caught by: {e['check']}." for e in CATALOGUE]
