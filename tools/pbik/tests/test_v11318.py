"""v1.13.18 tests (the v1.13.17 review's findings): every hard error listed together, the date table's columns filled
only as the person picks (or as the script's evidence says), the default row counts said as they are, and no code
path that reads a column's name to decide its values.

    python tools/pbik/tests/test_v11318.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import ast, datetime as dt, json, os, pathlib, re, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthpipe as SP  # noqa: E402
from fixtures import Script, SQL, _layout  # noqa: E402

TODAY = dt.date(2026, 12, 10)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def folder_with(text, lay=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11318_"))
    (root / "design" / "specs").mkdir(parents=True)
    src = root / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = None
    if lay is not None:
        lp = root / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
    return root, src, lp


def resolved_contract(text, lay):
    root, src, lp = folder_with(text, lay)
    S.contract(str(src), str(root))
    for f in S.read_json(S.specs(root) / "contract.json")["flags"]:
        S.resolve(root, f["id"], "synthesize", out=lambda *a: None)
    return root, src, lp


# ---------------------------------------------------------------- 1. every hard error together
def three_problems():
    """Two joins across types (a fixed decimal key under a whole-number key, twice) and a column with no type."""
    s = Script()
    s.table("Product Table", [("Product Key", "int64", []), ("Product Name", "string", [])])
    s.table("Store Table", [("Store Key", "int64", []), ("Store Name", "string", [])])
    s.table("Sales Table", [("Product Key", "decimal", []), ("Store Key", "decimal", []), ("Priority", None, []),
                            ("Amount", "decimal", [])], measures=[("Total", "SUM ( 'Sales Table'[Amount] )")])
    s.rel("Sales Table", "Product Key", "Product Table", "Product Key")
    s.rel("Sales Table", "Store Key", "Store Table", "Store Key")
    lay = _layout([("cardVisual", {"Data": ["[Total]"]}),
                   ("tableEx", {"Values": ["'Product Table'[Product Name]", "'Store Table'[Store Name]",
                                          "'Sales Table'[Priority]", "[Total]"]})])
    return s.text(), lay


class AllHardErrorsTogether(unittest.TestCase):
    """Finding 1: every check runs, every problem is collected; a column with no type hides nothing."""

    def check_three(self, errs, kinds):
        self.assertEqual(len(errs), 3, errs)
        self.assertEqual(kinds, {"across": 2, "notype": 1})
        text = "\n".join(errs)
        for words in ("Sales Table[Product Key]", "Sales Table[Store Key]", "Sales Table[Priority]"):
            self.assertIn(words, text)

    def test_the_load_check_lists_three_problems_with_counts_by_kind(self):
        from pbikit import synthcheck as SC, synthgen as G, synthload as SL
        text, lay = three_problems()
        root, src, lp = resolved_contract(text, lay)
        load = SC.load_errors(root, S.read_json(S.specs(root) / "contract.json"))
        self.check_three(load["errors"], load["kinds"])
        line = SL.counts_line(load["errors"], load["kinds"])
        self.assertEqual(line, "3 problems (1 column with no type, 2 joins across types)")
        refusal = G.refusal(load["errors"], load["kinds"])
        for k, x in enumerate(load["errors"], 1):
            self.assertIn(f"{k}) {x}", refusal)
        self.assertNotIn("more)", refusal)

    def test_the_check_lists_all_three_before_anything_is_written(self):
        from pbikit import synthcheck as SC
        text, lay = three_problems()
        root, src, lp = resolved_contract(text, lay)
        res = SC.run(root, lp, engine=False)
        self.check_three(res["load"]["errors"], res["load"]["kinds"])
        self.assertFalse((root / "Made Up.SemanticModel").exists())

    def test_approve_refuses_naming_all_three(self):
        text, lay = three_problems()
        root, src, lp = resolved_contract(text, lay)
        with self.assertRaises(S.ContractError) as e:
            S.approve(root, "Test Person", ask=lambda p: "x", out=lambda *a: None)
        msg = str(e.exception)
        self.assertIn("3 problems (1 column with no type, 2 joins across types)", msg)
        for k in (1, 2, 3):
            self.assertIn(f"{k}) ", msg)
        self.assertFalse(S.approved(S.read_json(S.specs(root) / "contract.json")))

    def test_the_window_says_three_problems_and_offers_no_yes(self):
        from pbikit import gates as GT
        text, lay = three_problems()
        root, src, lp = resolved_contract(text, lay)
        doc = GT.prepare("synth-approve", root)
        self.assertIn("3 problems (1 column with no type, 2 joins across types)", doc["summary"])
        self.assertTrue(doc.get("blocked"))

    def test_synth_run_stops_with_all_three_in_the_stop_report(self):
        from pbikit import synthrun as SR, synthstop as ST
        text, lay = three_problems()
        root, src, lp = folder_with(text, lay)
        res = SR.run(src, root, layout=lp, approve=lambda r, o: True, open_desktop=False, today=TODAY,
                     out=lambda *a: None)
        self.assertFalse(res["ok"])
        kinds = SR._kinds(res["problems"])
        self.assertEqual(kinds, {"unknown type": 1, "key types": 2}, res["problems"])
        report = "\n".join(ST.read(root))
        self.assertIn("3 problem(s): 1 unknown type, 2 key types.", report)
        for k in (1, 2, 3):
            self.assertIn(f"\n{k}. **", report)


# ---------------------------------------------------------------- 2. the date table: picked, never guessed
def days_model(cols=(("Alpha", "int64"), ("Beta", "int64")), label=None, source=None, extra_lines=None):
    """A made-up marked date table (query-loaded) and a fact joined on its date."""
    s = Script()
    spec = [("Date", "dateTime", [])] + [(x, t, list((extra_lines or {}).get(x, []))) for x, t in cols]
    if label:
        spec.append(label)
    s.table("Days", spec, source=source, lines=["dataCategory: Time"])
    s.table("Fact Lines", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( 'Fact Lines'[Amount] )")]       # v1.13.21: only a column something groups by
            + [(f"Count {i}", f"COUNTROWS ( VALUES ( Days[{x}] ) )") for i, (x, _) in enumerate(cols)])  # is asked
    s.rel("Fact Lines", "Order Date", "Days", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total]"]}), ("slicer", {"Values": [f"'Days'[{cols[0][0]}]"]}),
                   ("tableEx", {"Values": [f"[Count {i}]" for i in range(len(cols))]})])  # v1.13.21: in the slice
    return s.text(), lay


def built(text, picks=None):
    """(contract, the Days rows) for picks {column: part}."""
    from pbikit import synthdates as SD
    root, src, _ = folder_with(text)
    c = S.build_contract(str(src), str(root))
    for col, part in (picks or {}).items():
        SD.pick(c, "Days", col, part)
    vals, plan = SP.build(c, str(src), today=TODAY)
    return c, vals["Days"]


def parts(days):
    return {"year": [d.year for d in days], "month": [d.month for d in days], "day": [d.day for d in days],
            "quarter": [(d.month - 1) // 3 + 1 for d in days]}


def date_part_of(v, col):
    hit = [k for k, xs in parts(v["Date"]).items() if v[col] == xs]
    if v[col] == [MONTHS[d.month - 1] for d in v["Date"]]:
        hit.append("monthName")
    return hit[0] if hit else None


def rows_of(c):
    return {(r["table"], r["column"]): r for r in (c.get("dateChoices") or {}).get("columns", [])}


class DateChoicesPickedOnly(unittest.TestCase):
    """Finding 2: one row per whole-number or text column, each left as is unless the person picks a part."""

    def test_no_evidence_offers_one_row_per_column_all_left_by_default_and_nothing_filled(self):
        c, v = built(days_model(cols=(("Alpha", "int64"), ("Beta", "int64"), ("Gamma", "string")))[0])
        rows = rows_of(c)
        self.assertEqual(sorted(x for _, x in rows), ["Alpha", "Beta", "Gamma"])
        for r in rows.values():
            self.assertEqual(r["choice"], "leave")
            self.assertFalse(r.get("decided"))
        self.assertEqual(rows[("Days", "Alpha")]["options"],          # v1.13.19: and yyyymm, yyyymmdd
                         ["leave", "year", "month", "quarter", "day", "yyyymm", "yyyymmdd"])
        self.assertEqual(rows[("Days", "Gamma")]["options"],
                         ["leave", "year", "month", "monthName", "quarter", "day", "yyyymm", "yyyymmdd"])
        for col in ("Alpha", "Beta", "Gamma"):
            self.assertIsNone(date_part_of(v, col), col)
        self.assertNotIn("datePlaceholders", c)                            # the single box is gone

    def test_misleading_names_and_swapped_order_are_filled_only_as_picked(self):
        text = days_model(cols=(("Month Number", "int64"), ("Year", "int64"), ("Month", "string")))[0]
        c, v = built(text)
        for col in ("Month Number", "Year", "Month"):                     # nothing picked: nothing filled
            self.assertIsNone(date_part_of(v, col), col)
        c, v = built(text, {"Year": "year", "Month Number": "month", "Month": "monthName"})
        self.assertEqual(date_part_of(v, "Year"), "year")
        self.assertEqual(date_part_of(v, "Month Number"), "month")
        self.assertEqual(date_part_of(v, "Month"), "monthName")
        c, v = built(text, {"Month Number": "year"})                      # the pick decides, never the name
        self.assertEqual(date_part_of(v, "Month Number"), "year")
        self.assertIsNone(date_part_of(v, "Year"))
        self.assertIsNone(date_part_of(v, "Month"))

    def test_names_decide_nothing(self):
        a = rows_of(built(days_model(cols=(("Year", "int64"), ("Month Number", "int64")))[0])[0])
        b = rows_of(built(days_model(cols=(("Alpha", "int64"), ("Beta", "int64")))[0])[0])
        strip = lambda rows: [(r["options"], r["choice"], bool(r.get("decided"))) for r in rows.values()]  # noqa
        self.assertEqual(len(a), 2)
        self.assertEqual(strip(a), strip(b))

    def test_a_whole_number_column_is_never_offered_month_names(self):
        from pbikit import synthdates as SD
        c, _ = built(days_model()[0])
        with self.assertRaises(S.ContractError):
            SD.pick(c, "Days", "Alpha", "monthName")

    def test_a_text_month_sorted_by_a_month_number_filled_from_the_date_gets_month_names(self):
        # the month number is picked: the text column sorted by it follows, shown decided with the reason
        text = days_model(cols=(("Month No", "int64"), ("Month Label", "string")),
                          extra_lines={"Month Label": ["sortByColumn: 'Month No'"]})[0]
        c, v = built(text, {"Month No": "month"})
        row = rows_of(c)[("Days", "Month Label")]
        self.assertTrue(row["decided"])
        self.assertIn("sorted by Days[Month No]", row["reason"])
        self.assertEqual(date_part_of(v, "Month No"), "month")
        self.assertEqual(date_part_of(v, "Month Label"), "monthName")
        c, v = built(text)                                             # left: plain labels, one per sort value
        self.assertIsNone(date_part_of(v, "Month Label"))
        pairs = set(zip(v["Month Label"], v["Month No"]))
        self.assertEqual(len(pairs), len(set(v["Month Label"])))

    def test_the_query_computing_a_column_is_evidence_shown_decided_with_the_reason(self):
        src = SQL.replace(" in Source", ', Added = Table.AddColumn(Source, "Beta", each Date.Year([Date]), '
                                        'Int64.Type) in Added')
        c, v = built(days_model(source=src)[0])
        row = rows_of(c)[("Days", "Beta")]
        self.assertTrue(row["decided"])
        self.assertEqual(row["choice"], "year")
        self.assertIn("query computes it from the date", row["reason"])
        self.assertEqual(date_part_of(v, "Beta"), "year")
        self.assertFalse(rows_of(c)[("Days", "Alpha")].get("decided"))

    def test_a_label_computed_from_the_date_and_sorted_by_a_column_is_a_hint(self):
        # v1.13.20: only a column whose own formula is exactly a date part is decided; a number sorting a month
        # label is a hint, left as is unless picked, with one plain sort value per label (Desktop's rule)
        label = ("Gamma", "string", ["sortByColumn: Alpha"], 'FORMAT ( [Date], "mmm" )')
        c, v = built(days_model(label=label)[0])
        row = rows_of(c)[("Days", "Alpha")]
        self.assertFalse(row["decided"])
        self.assertEqual(row["choice"], "leave")
        self.assertEqual(row["hint"]["part"], "month")
        self.assertIsNone(date_part_of(v, "Alpha"))
        labels = [d.strftime("%b") for d in v["Date"]]
        self.assertEqual(len(set(zip(labels, v["Alpha"]))), len(set(labels)))
        self.assertNotIn(("Days", "Gamma"), rows_of(c))               # a formula column: Desktop works it out

    def test_a_text_column_sorted_by_an_evidence_column_is_decided(self):
        src = SQL.replace(" in Source", ', Added = Table.AddColumn(Source, "Alpha", each Date.Month([Date]), '
                                        'Int64.Type) in Added')
        text = days_model(cols=(("Alpha", "int64"), ("Gamma", "string")), source=src,
                          extra_lines={"Gamma": ["sortByColumn: Alpha"]})[0]
        c, v = built(text)
        row = rows_of(c)[("Days", "Gamma")]
        self.assertTrue(row["decided"])
        self.assertEqual(date_part_of(v, "Alpha"), "month")
        self.assertEqual(date_part_of(v, "Gamma"), "monthName")

    def test_the_window_shows_a_row_per_column_and_records_each_pick(self):
        from pbikit import synthrun as SR, gates as GT
        text, lay = days_model(cols=(("Alpha", "int64"), ("Beta", "int64"), ("Gamma", "string")))
        root, src, lp = folder_with(text, lay)
        seen = []

        def dialog(title, text_, code=False, details="", blocked=False, choices=None):
            seen.append(choices)
            return "yes", {"Days[Alpha]": "year", "Days[Gamma]": "monthName"}

        def approve(r, out):
            GT.prepare("synth-approve", r)
            return GT.run("synth-approve", r, dialog=dialog, out=out) == "approved"
        res = SR.run(src, root, layout=lp, approve=approve, open_desktop=False, today=TODAY, out=lambda *a: None)
        self.assertTrue(res["ok"], res["lines"])
        self.assertEqual(len(seen), 1)
        offered = {r["field"]: r for r in seen[0]}
        self.assertEqual(sorted(offered), ["Days[Alpha]", "Days[Beta]", "Days[Gamma]"])
        self.assertEqual(offered["Days[Alpha]"]["default"], "leave")
        c = S.read_json(S.specs(root) / "contract.json")
        self.assertTrue(S.approved(c))                                  # the approval covers the picks
        rows = rows_of(c)
        self.assertEqual((rows[("Days", "Alpha")]["choice"], rows[("Days", "Beta")]["choice"],
                          rows[("Days", "Gamma")]["choice"]), ("year", "leave", "monthName"))
        v = res["values"]["Days"]
        self.assertEqual(date_part_of(v, "Alpha"), "year")
        self.assertIsNone(date_part_of(v, "Beta"))
        self.assertEqual(date_part_of(v, "Gamma"), "monthName")
        self.assertNotIn("$fill", GT.DIALOG_PS)                         # the one grouped box is gone
        self.assertNotIn("yes+fill", GT.YES)

    def test_a_second_run_keeps_the_picks_and_asks_nothing(self):
        from pbikit import synthrun as SR, gates as GT
        text, lay = days_model()
        root, src, lp = folder_with(text, lay)
        asked = []

        def approve(r, out):
            asked.append(1)
            GT.prepare("synth-approve", r)
            return GT.run("synth-approve", r, dialog=lambda *a, **k: ("yes", {"Days[Beta]": "month"}),
                          out=out) == "approved"
        for _ in range(2):
            res = SR.run(src, root, layout=lp, approve=approve, open_desktop=False, today=TODAY,
                         out=lambda *a: None)
            self.assertTrue(res["ok"], res["lines"])
            self.assertEqual(date_part_of(res["values"]["Days"], "Beta"), "month")
        self.assertEqual(len(asked), 1)

    def test_approving_without_the_window_leaves_every_column(self):
        text, lay = days_model()
        root, src, lp = resolved_contract(text, lay)
        c = S.approve(root, "Test Person", ask=lambda p: "Made Up Model", out=lambda *a: None)
        self.assertEqual(len(rows_of(c)), 2)
        self.assertTrue(all(r["choice"] == "leave" for r in rows_of(c).values()))


# ---------------------------------------------------------------- 3. the default row counts, said as they are
class SliceCheckSaysTheDateColumnIsLeft(unittest.TestCase):
    """v1.13.18: the slice check has no person to pick, so a date column stays as it is there; a measure it leaves
    blank because it reads such a column says so (never "cause couldn't be determined")."""
    def test_a_blank_measure_reading_a_left_date_column_names_it(self):
        from pbikit import synthcheck as SC
        whole = HERE / "synth_whole"                       # 'Date'[Year] = MAX ( 'Report Years'[Year] ), Year left
        res = SC.slice_check(str(whole / "model.tmdl"), wireframe=str(whole / "layout.json"))
        r = next(r for r in res["results"] if r["measure"] == "Selected Year Paid")
        self.assertEqual(r["status"], "blank")
        self.assertIn("Date[Year]", r["why"])
        self.assertIn("left as is", r["why"])


class DefaultRows(unittest.TestCase):
    """Finding 3: a fact gets FACT_ROWS (3,000) rows in total by default, within the ceiling and the slicer floor."""

    def test_the_default_fact_size_with_no_setting(self):
        from pbikit import synthgen as G
        text, lay = days_model()
        root, src, lp = resolved_contract(text, lay)
        S.approve(root, "Test Person", ask=lambda p: "Made Up Model", out=lambda *a: None)
        S.slice_(root, lp)
        g = S.read_json(S.specs(root) / "generate.json")
        self.assertNotIn("rowsPerYear", g)                              # nothing set by the test
        v = G.generate_values(S.load_contract(root), g, root=root)
        self.assertEqual(len(v["Fact Lines"]["Amount"]), SP.FACT_ROWS)
        self.assertEqual(SP.FACT_ROWS, 3000)
        self.assertLessEqual(SP.FACT_ROWS, SP.CEILING)

    def test_the_writer_and_the_guide_say_so(self):
        from pbikit import synthgen as G
        self.assertFalse(hasattr(G, "FACT_ROWS_PER_YEAR"))
        self.assertNotRegex(G.__doc__, r"1,200")
        self.assertIn("3,000", G.__doc__)
        guide = (KIT / "tools" / "pbik" / "README.md").read_text(encoding="utf-8")
        self.assertIn("3,000 rows in total by default", guide)


# ---------------------------------------------------------------- 4. no column name decides a value
VALUE_MODULES = ("synthpipe", "synthgen", "synthvalues", "synthdates", "synthinvariants", "synthload", "synthshapes",
                 "synthpieces", "synthselect")


class NoNameDecidesAValue(unittest.TestCase):
    """Finding 4: the dead name-pattern code is gone, and no code path matches a column's name to decide values."""

    def test_the_dead_name_code_is_gone(self):
        from pbikit import synthgen as G, synthvalues as SV
        for gone in ("ID_RE", "DATEID_RE", "YEAR_RE", "END_RE", "START_RE"):
            self.assertFalse(hasattr(G, gone), gone)
        for gone in ("pool_for", "label_entry", "is_flag", "is_personal_col", "library", "LABELS_FILE"):
            self.assertFalse(hasattr(SV, gone), gone)
        self.assertFalse((KIT / "tools" / "pbik" / "rules" / "labels.json").exists())
        for f in (HERE).glob("test_*.py"):
            if f.name != pathlib.Path(__file__).name:
                self.assertNotIn("pool_for", f.read_text(encoding="utf-8"), f.name)

    def test_no_value_module_matches_a_pattern_against_a_column_name(self):
        """Static: no regular expression or word test in the value modules reads a variable that holds a column's
        name (x, col, cname, column, name) to decide what goes in the rows."""
        names = {"x", "col", "cname", "column", "name", "c_name", "colname"}
        # functions whose variable of that name holds something else, each with its reason
        other = {"_literal": "reads a DAX literal's text: a value the formula writes",
                 "_value": "reads a DAX literal's text: a value the formula writes",
                 "q": "quotes a name for writing TMDL; decides no value"}
        bad = []
        for mod in VALUE_MODULES:
            p = KIT / "tools" / "pbik" / "pbikit" / f"{mod}.py"
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if isinstance(fn, ast.FunctionDef):
                    for inner_ in ast.walk(fn):
                        inner_.__dict__.setdefault("_in", fn.name)
            for node in ast.walk(tree):
                if getattr(node, "_in", None) in other:
                    continue
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and \
                        isinstance(node.func.value, ast.Name) and node.func.value.id == "re" and \
                        node.func.attr in ("search", "match", "fullmatch") and len(node.args) > 1:
                    arg = node.args[1]
                    inner = arg.args[0] if isinstance(arg, ast.Call) and arg.args else arg
                    if isinstance(inner, ast.Name) and inner.id in names:
                        bad.append(f"{mod}.py:{node.lineno}")
        self.assertEqual(bad, [])

    def test_renaming_every_column_changes_no_value_kind(self):
        """Behaviour: the same script with every table and column renamed (misleading names in, neutral names out)
        gets the same kinds of values in every column."""
        mis = days_model(cols=(("Year", "int64"), ("Month Number", "int64"), ("Month", "string"),
                               ("Is Active", "string"), ("Risk Band", "string")))[0]
        ren = {"Days": "T1", "Fact Lines": "T2", "Year": "C1", "Month Number": "C2", "Month": "C3",
               "Is Active": "C4", "Risk Band": "C5", "Order Date": "C6", "Amount": "C7", "Total": "M1"}

        def rename(text):
            for a, b in sorted(ren.items(), key=lambda kv: -len(kv[0])):
                text = re.sub(rf"(?<![\w']){re.escape(a)}(?![\w'])", b, text).replace(f"'{a}'", b)
            return text

        def kinds(text, days, cols):
            root, src, _ = folder_with(text)
            c = S.build_contract(str(src), str(root))
            vals, _ = SP.build(c, str(src), today=TODAY)
            v = vals[days]
            out = []
            for col in cols:
                xs = v[col]
                out.append((sorted({type(x).__name__ for x in xs}), date_part_of(dict(v, **{"_": xs}), "_")
                            if "Date" in v else None, set(map(str, xs)) <= set(MONTHS) | {"Y", "N", "Low", "High"}))
            return out
        a = kinds(mis, "Days", ["Year", "Month Number", "Month", "Is Active", "Risk Band"])
        b = kinds(rename(mis), "T1", ["C1", "C2", "C3", "C4", "C5"])
        self.assertEqual(a, b)
        self.assertTrue(all(k[1] is None and not k[2] for k in a), a)    # no date part, no library labels


if __name__ == "__main__":
    unittest.main()
