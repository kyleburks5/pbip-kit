"""v1.13.19 tests (the work collect-all's 12 problems from 4 causes, the renamer's false alarm, the v1.13.18 review's
stop-report count, and collect-all reaching every stage), on made-up shapes (synth_11319/shapes.py).

    python tools/pbik/tests/test_v11319.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import datetime as dt, json, os, pathlib, re, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")                              # no Desktop window, ever

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))
sys.path.insert(0, str(HERE / "synth_11319"))

from pbikit import synth as S, synthpipe as SP, synthrun as SR, synthstop as ST, synthdates as SD  # noqa: E402
from fixtures import Script, _layout  # noqa: E402
import shapes as SH  # noqa: E402

TODAY = dt.date(2026, 12, 10)


def folder_with(text, lay=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11319_"))
    (root / "design" / "specs").mkdir(parents=True)
    src = root / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = None
    if lay is not None:
        lp = root / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
    return root, src, lp


def contract_of(text, lay=None):
    root, src, lp = folder_with(text, lay)
    c, _ = S.contract(str(src), str(root), layout=lay or {})
    return root, src, lp, c


def quiet(*a, **k):
    return None


def picker(picks):
    """An approval that records the person's picks in the contract first, as the window does."""
    def approve(root, out):
        cf = S.specs(root) / "contract.json"
        S.write_json(cf, SD.record_picks(S.read_json(cf), picks))
        return True
    return approve


def types_of(c, t):
    return {x: v.get("type") for x, v in c["tables"][t]["columns"].items()}


# ---------------------------------------------------------------- 1. incremental-refresh facts
TMSL_POLICY = {"createOrReplace": {"object": {"database": "Made Up"}, "database": {"name": "Made Up", "model": {
    "culture": "en-US",
    "expressions": [{"name": "RangeStart", "kind": "m", "expression": "#datetime(2020, 1, 1, 0, 0, 0) meta "
                     "[IsParameterQuery=true, Type=\"DateTime\", IsParameterQueryRequired=true]"},
                    {"name": "RangeEnd", "kind": "m", "expression": "#datetime(2026, 1, 1, 0, 0, 0) meta "
                     "[IsParameterQuery=true, Type=\"DateTime\", IsParameterQueryRequired=true]"}],
    "tables": [
        {"name": "Area", "columns": [{"name": "Area Key", "dataType": "int64", "sourceColumn": "Area Key"},
                                     {"name": "Area Name", "dataType": "string", "sourceColumn": "Area Name"}],
         "partitions": [{"name": "Area", "source": {"type": "m", "expression": "let Source = #table({}, {}) in Source"}}]},
        {"name": "Ledger 01",
         "refreshPolicy": {"policyType": "basic", "rollingWindowGranularity": "month", "rollingWindowPeriods": 66,
                           "incrementalGranularity": "month", "incrementalPeriods": 2,
                           "sourceExpression": SH.RANGE_M},
         "columns": [{"name": "Posting Date", "dataType": "dateTime", "sourceColumn": "Posting Date"},
                     {"name": "Area Key", "dataType": "int64", "sourceColumn": "Area Key"},
                     {"name": "Amount", "dataType": "decimal", "sourceColumn": "Amount"}],
         "measures": [{"name": "Ledger Amount", "expression": "SUM ( 'Ledger 01'[Amount] )"}],
         "partitions": [{"name": f"Ledger 01-{y}", "mode": "import",
                         "source": {"type": "policyRange", "start": f"{y}-01-01T00:00:00",
                                    "end": f"{y + 1}-01-01T00:00:00", "granularity": "year"}}
                        for y in (2023, 2024, 2025)]}],
    "relationships": [{"name": "r1", "fromTable": "Ledger 01", "fromColumn": "Area Key", "toTable": "Area",
                       "toColumn": "Area Key"}]}}}}


class RefreshPolicyFacts(unittest.TestCase):
    """Shape 1: a fact with an incremental-refresh policy is an ordinary query-loaded fact; the policy isn't copied."""

    def test_the_precheck_takes_both_forms_as_query_tables(self):
        text, lay = SH.model("refresh")
        root, src, lp, c = contract_of(text, lay)
        for t in ("Ledger 01", "Ledger 02"):                   # range partitions, and one query partition
            self.assertEqual(c["tables"][t]["source"], "m", t)
            self.assertIn("refreshPolicy", c["tables"][t])
        pc = ST.precheck(c)
        self.assertTrue(pc["ok"], pc["why"])
        kinds = [f["kind"] for f in c["flags"]]
        self.assertEqual(kinds.count("refresh-policy"), 2)
        said = c["tables"]["Ledger 01"]["refreshPolicy"]
        self.assertIn("keeps 66 month", said)
        self.assertIn("refreshes the last 2 month", said)
        self.assertNotIn("NativeQuery", json.dumps(c))          # no source text in the contract
        self.assertNotIn("db.example.invalid", json.dumps(c))

    def test_a_published_model_script_too(self):
        root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11319_"))
        src = root / "model.bim"
        src.write_text(json.dumps(TMSL_POLICY), encoding="utf-8")
        c = S.build_contract(str(src), str(root))
        self.assertEqual(c["tables"]["Ledger 01"]["source"], "m")
        self.assertIn("3 range partition(s)", c["tables"]["Ledger 01"]["refreshPolicy"])
        self.assertTrue(ST.precheck(c)["ok"])

    def test_the_run_writes_one_plain_partition_and_no_policy_and_the_joins_hold(self):
        text, lay = SH.model("refresh")
        root, src, lp = folder_with(text, lay)
        res = SR.run(src, root, layout=lp, approve=lambda r, o: True, open_desktop=False, today=TODAY, out=quiet)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["invariants"]["violations"], [])
        for t in ("Ledger 01", "Ledger 02"):
            body = (root / "Made Up.SemanticModel" / "definition" / "tables" / f"{t}.tmdl").read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r"^\s*partition ", body, re.M)), 1, t)
            self.assertNotIn("refreshPolicy", body)
            self.assertNotIn("policyRange", body)
            self.assertNotIn("RangeStart", body)
            self.assertGreater(res["values"][t]["Amount"].__len__(), 1)

    def test_the_window_says_refresh_policy_not_copied_with_a_count(self):
        from pbikit import gates as GT
        text, lay = SH.model("refresh")
        root, src, lp, c = contract_of(text, lay)
        for f in c["flags"]:
            S.resolve(root, f["id"], SR.AUTO[f["kind"]], out=quiet)
        lines = GT.model_summary(S.read_json(S.specs(root) / "contract.json"), root)
        handled = next(x for x in lines if "handled automatically" in x)
        self.assertIn("refresh policy not copied: 2 tables", handled)
        self.assertIn("links to data sources aren't copied", handled)


# ---------------------------------------------------------------- 2. untyped columns in formula-built tables
class FormulaTableTypes(unittest.TestCase):
    """Shape 2: the type rule runs before the first check, for the three forms."""

    def setUp(self):
        text, lay = SH.model("formula")
        self.root, self.src, self.lp, self.c = contract_of(text, lay)

    def test_a_field_parameter_label_fields_and_order(self):
        self.assertEqual(types_of(self.c, "Pick Measure"), {"Pick Measure": "string", "Pick Measure Fields": "string",
                                                            "Pick Measure Order": "int64"})

    def test_a_summarised_table_sums_and_key(self):
        ty = types_of(self.c, "Summary Rows")
        self.assertEqual(ty["Sum A"], "decimal")
        self.assertEqual(ty["Sum B"], "decimal")
        self.assertEqual(ty["Group Key"], "string")           # from the map, where it is text
        from pbikit import synthinvariants as IV
        self.assertTrue(IV.pair_ok("string", types_of(self.c, "Group Dim")["Group Key"]))

    def test_display_rows_metric_columns(self):
        ty = types_of(self.c, "Display Rows")
        self.assertEqual((ty["Metric"], ty["Metric Order"]), ("string", "int64"))

    def test_the_first_check_passes_and_the_run_builds(self):
        pc = ST.precheck(self.c)
        self.assertTrue(pc["ok"], pc["why"])
        res = SR.run(self.src, self.root, layout=self.lp, approve=lambda r, o: True, open_desktop=False, today=TODAY,
                     out=quiet)
        self.assertTrue(res["ok"], [getattr(p, "where", p) for p in res["problems"]])

    def test_a_type_that_truly_cant_be_told_still_stops_and_is_named(self):
        s = Script()
        s.table("Facts", [("Amount", "decimal", [])], measures=[("Total", "SUM ( Facts[Amount] )")])
        s.table("Mixed", [("Either", None, [], None, "[Either]")],
                calc='SELECTCOLUMNS ( Facts, "Either", IF ( Facts[Amount] > 5, 1, "low" ) )')
        root, src, lp, c = contract_of(s.text(), _layout([("cardVisual", {"Data": ["[Total]"]})]))
        pc = ST.precheck(c)
        self.assertFalse(pc["ok"])
        self.assertIn("Mixed[Either]", [p.get("where") for p in pc["problems"]])


# ---------------------------------------------------------------- 3. an untyped calculated column
class UntypedCalculatedColumn(unittest.TestCase):
    """Shape 3: the type comes from what the formula returns: the year x 100 + the month number is a whole number."""

    def test_year_times_100_plus_month_is_a_whole_number(self):
        text, lay = SH.model("months")
        root, src, lp, c = contract_of(text, lay)
        ty = types_of(c, "Month List")
        self.assertEqual((ty["Month No"], ty["Month Sort"]), ("int64", "int64"))
        self.assertTrue(ST.precheck(c)["ok"])
        self.assertEqual(types_of(c, "Year Span"), {"Low": "int64", "High": "int64"})

    def test_a_calculated_column_whose_type_cant_be_told_still_stops(self):
        s = Script()
        s.table("Facts", [("Amount", "decimal", []), ("Label", "string", []),
                          ("Odd", None, [], "IF ( Facts[Amount] > 1, Facts[Label], Facts[Amount] )")],
                measures=[("Total", "SUM ( Facts[Amount] )")])
        root, src, lp, c = contract_of(s.text(), _layout([("cardVisual", {"Data": ["[Total]"]})]))
        self.assertIn("Facts[Odd]", [p.get("where") for p in ST.precheck(c)["problems"]])


# ---------------------------------------------------------------- 4. year and ID columns beside dates
class ColumnsBesideDates(unittest.TestCase):
    """Shape 4: the per-column choice on any table with a date column, only for read columns, with the new parts."""

    def setUp(self):
        self.text, self.lay = SH.model("months")

    def rows(self, c):
        return {r["field"]: r for r in SD.rows_of(c)}

    def test_only_the_read_column_is_asked_and_the_rest_counted(self):
        root, src, lp, c = contract_of(self.text, self.lay)
        rows = self.rows(c)
        self.assertEqual(sorted(rows), ["Month List[Year]"])            # only the year is read
        self.assertEqual(SD.unread(c), 5 + 1 + 28)                      # 2 day IDs, a year ID, 2 labels; a name;
        r = rows["Month List[Year]"]                                    # 28 day IDs
        self.assertEqual(r["choice"], SD.LEAVE)
        self.assertFalse(r["decided"])
        self.assertEqual(r["dates"], ["Month Start", "Month End"])
        for part in ("year", "yyyymm", "yyyymmdd", "month", "quarter", "day"):
            self.assertIn(part, r["options"])
        self.assertIn("read by nothing", "\n".join(SD.lines(c)))

    def test_the_window_offers_a_part_of_each_date_and_shows_the_hint(self):
        root, src, lp, c = contract_of(self.text, self.lay)
        w = {r["field"]: r for r in SD.window_rows(c)}["Month List[Year]"]
        values = dict(w["options"])
        self.assertEqual(values["year@Month End"], "year of Month End")
        self.assertEqual(values["yyyymm@Month Start"], "year-month number yyyymm of Month Start")
        self.assertEqual(values["yyyymmdd@Month End"], "date as number yyyymmdd of Month End")
        self.assertEqual(w["default"], SD.LEAVE)
        self.assertEqual((w["hint"]["part"], w["hint"]["from"]), ("year", "Month End"))
        self.assertIn("Month List[Month Sort]", w["hint"]["why"])
        from pbikit import gates as GT
        text = GT.rows_text(SD.window_rows(c))
        self.assertIn("note\tMonth List[Year]", text)                  # the hint on its own line
        self.assertNotIn("year@Month End", text)                       # the window gets option numbers only

    def test_nothing_filled_unless_picked(self):
        root, src, lp = folder_with(self.text, self.lay)
        res = SR.run(src, root, layout=lp, approve=lambda r, o: True, open_desktop=False, today=TODAY, out=quiet)
        self.assertTrue(res["ok"], res["problems"])
        v = res["values"]["Month List"]
        self.assertFalse(all(y == d.year for y, d in zip(v["Year"], v["Month End"])))

    def test_year_of_month_end_fills_real_years_and_the_yyyymm_column_agrees(self):
        root, src, lp = folder_with(self.text, self.lay)
        res = SR.run(src, root, layout=lp, approve=picker({"Month List[Year]": "year@Month End"}),
                     open_desktop=False, today=TODAY, out=quiet)
        self.assertTrue(res["ok"], res["problems"])
        v = res["values"]["Month List"]
        self.assertEqual(v["Year"], [d.year for d in v["Month End"]])
        self.assertGreater(len(set(v["Year"])), 1)                     # a year slicer lists several real years
        from pbikit import synthinvariants as IV
        cm = S.read_json(S.specs(root) / "contract.json")
        sort = IV._column(cm, res["values"], "Month List", "Month Sort", {})
        self.assertEqual(sort, [d.year * 100 + d.month for d in v["Month End"]])
        self.assertEqual(res["invariants"]["violations"], [])
        self.assertIn("Month List[Year] year of Month End", "\n".join(res["lines"]))

    def test_a_date_as_number_of_another_date(self):
        # v1.13.21: asked because a slicer shows it (a column a measure only takes the smallest of isn't)
        lay = json.loads(json.dumps(self.lay))
        lay["visuals"].append(dict(lay["visuals"][0], id="P9-V01", type="slicer",
                                   bindings={"Values": ["'Month List'[Start Day ID]"]}))
        root, src, lp = folder_with(self.text, lay)
        res = SR.run(src, root, layout=lp, approve=picker({"Month List[Start Day ID]": "yyyymmdd@Month Start"}),
                     open_desktop=False, today=TODAY, out=quiet)
        self.assertTrue(res["ok"], res["problems"])
        v = res["values"]["Month List"]
        self.assertEqual(v["Start Day ID"], [d.year * 10000 + d.month * 100 + d.day for d in v["Month Start"]])

    def test_a_visual_reading_a_column_makes_it_asked(self):
        lay = json.loads(json.dumps(self.lay))
        lay["visuals"].append({"id": "P1-V09", "name": "v9", "page": "P1", "type": "tableEx", "x": 32, "y": 900,
                               "w": 400, "h": 100, "bindings": {"Values": ["'Month List'[Year ID]"]},
                               "build": {"method": "native"}})
        root, src, lp, c = contract_of(self.text, lay)
        self.assertIn("Month List[Year ID]", self.rows(c))

    def test_names_decide_nothing(self):
        renamed = self.text.replace("[Year]", "[Alpha]").replace("column Year\n", "column Alpha\n").replace(
            "sourceColumn: Year\n", "sourceColumn: Alpha\n")
        root, src, lp, c = contract_of(renamed, json.loads(json.dumps(self.lay).replace("[Year]", "[Alpha]")))
        rows = self.rows(c)
        self.assertEqual(sorted(rows), ["Month List[Alpha]"])
        self.assertEqual(rows["Month List[Alpha]"]["hint"]["part"], "year")

    def test_a_wrong_date_column_is_refused(self):
        root, src, lp, c = contract_of(self.text, self.lay)
        with self.assertRaises(S.ContractError):
            SD.pick(c, "Month List", "Year", "year@Area Name")


# ---------------------------------------------------------------- 5. the renamer's false alarms
def leaky_model():
    s = Script()
    cols = [(f"Attr {k}", "int64", []) for k in range(1, 40)]
    s.table("Wide Facts", cols + [("Amount", "decimal", []), ("Max", "int64", []), ("Note", "string", [])],
            measures=[("Big", "CALCULATE ( SUM ( 'Wide Facts'[Amount] ), 'Wide Facts'[Attr 1] > 32 )"),
                      ("Bigger", "SUM ( 'Wide Facts'[Amount] ) * 45"),
                      ("Top", "MAX ( 'Wide Facts'[Max] )"),
                      ("Tagged", "CALCULATE ( [Big], 'Wide Facts'[Note] = \"secret label\" )")])
    return s.text()


class RenamerFalseAlarms(unittest.TestCase):
    """Shape 5: whole names and literals compared in their own positions; a real leak is still caught."""

    def setUp(self):
        from pbikit import synthtwin as TW
        self.TW = TW
        root, self.src, lp = folder_with(leaky_model())
        self.c = S.build_contract(str(self.src), str(root))
        self.text, self.names = TW.twin_of(self.c, str(self.src))

    def test_both_false_alarms_pass(self):
        self.assertEqual(self.TW.verify(self.c, self.text, str(self.src)), {})
        self.assertIn("MAX (", self.text)                              # the function, kept

    def test_labels_avoid_the_scripts_own_numbers(self):
        labels = list(self.names.brackets.values()) + list(self.names.tables.values())
        for lab in labels:
            self.assertNotIn(int(lab.split()[-1]), (32, 45), lab)

    def test_a_real_leaked_name_is_caught(self):
        leaked = self.text.replace(self.names.brackets["attr 7"], "Attr 7", 1)
        self.assertEqual(self.TW.verify(self.c, leaked, str(self.src)).get("name"), 1)

    def test_a_leaked_table_name_is_caught(self):
        leaked = self.text.replace(self.names.tables["wide facts"], "Wide Facts", 1)
        self.assertGreaterEqual(self.TW.verify(self.c, leaked, str(self.src)).get("name", 0), 1)

    def test_a_real_leaked_number_is_caught(self):
        n = self.names.number(45.0)
        leaked = self.text.replace(f"* {n}", "* 45", 1)
        self.assertNotEqual(leaked, self.text)
        self.assertEqual(self.TW.verify(self.c, leaked, str(self.src)).get("number"), 1)

    def test_a_real_leaked_text_is_caught(self):
        t = self.names.literal("secret label")
        leaked = self.text.replace(f'"{t}"', '"secret label"', 1)
        self.assertNotEqual(leaked, self.text)
        self.assertEqual(self.TW.verify(self.c, leaked, str(self.src)).get("text"), 1)


# ---------------------------------------------------------------- 6. the window and the stop report agree
class WindowAndStopReportAgree(unittest.TestCase):
    """v1.13.18 review: a problem the window finds in the row-making step is in the stop report too, same count."""

    def test_the_stop_report_lists_what_the_window_found(self):
        from pbikit import synthcheck as SC, synthload as SL
        text, lay = SH.model("refresh")
        root, src, lp = folder_with(text, lay)
        found = {"errors": ["Ledger 01[Area Key] -> Area[Area Key]: 3 keys aren't in Area[Area Key]",
                            "Area[Area Name]: a label with more than one sort value"],
                 "kinds": {"missing": 1, "sort": 1}}
        was = SC.load_errors
        SC.load_errors = lambda r, c: found                            # the window's own check finds two
        try:
            res = SR.run(src, root, layout=lp, approve=lambda r, o: False, open_desktop=False, today=TODAY,
                         out=quiet)
        finally:
            SC.load_errors = was
        self.assertFalse(res["ok"])
        self.assertEqual(res["stopped"], "approval")
        window = SL.counts_line(found["errors"], found["kinds"])
        self.assertEqual(window, "2 problems (1 key not found, 1 sort column Desktop refuses)")   # v1.13.21: new words
        report = "\n".join(ST.read(root))
        self.assertIn("2 problem(s): 1 key not found, 1 sort column Desktop refuses.", report)
        for e in found["errors"]:
            self.assertIn(e, json.dumps([getattr(p, "where", None) or p.get("where") for p in res["problems"]]))

    def test_a_plain_no_is_still_one_problem(self):
        text, lay = SH.model("refresh")
        root, src, lp = folder_with(text, lay)
        res = SR.run(src, root, layout=lp, approve=lambda r, o: False, open_desktop=False, today=TODAY, out=quiet)
        self.assertEqual(SR._kinds(res["problems"]), {"not approved": 1})


# ---------------------------------------------------------------- 7. collect-all reaches every stage
class FakeDesktop:
    """Stands in for Desktop: opens in 5 s and reports one slicer that changes nothing."""
    query_root = None

    def __init__(self):
        self.opened = None

    def open(self, base, pbip):
        self.opened = (pathlib.Path(base), pathlib.Path(pbip))
        return 5.0

    def probe(self, root, c, plan):
        return None

    def verify(self, root, c, plan, layout):
        return {"problems": [{"kind": "slicer changes nothing", "rule": "a slicer must change a number",
                              "counts": {"slicers": 1}, "where": "P1: 'Area'[Area Name]"}],
                "warnings": [], "line": "Desktop: checked"}


def broken_model():
    """A first-check problem (a table loaded in a way the kit can't make), a column with no type, and a later
    problem: the layout names a measure the model doesn't have (the report build finds it; collect-all leaves that one
    visual out, says so, and the bind map and Desktop stages still run)."""
    s = Script()
    s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
    s.table("Facts", [("Area Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( Facts[Amount] )")])
    s.table("Mixed", [("Either", None, [], None, "[Either]")],
            calc='SELECTCOLUMNS ( Facts, "Either", IF ( Facts[Amount] > 5, 1, "low" ) )')
    s.rel("Facts", "Area Key", "Area", "Area Key")
    text = s.text().replace("partition Area = m", "partition Area = entity")
    lay = _layout([("cardVisual", {"Data": ["[Total]"]}), ("cardVisual", {"Data": ["[Not In Model]"]}),
                   ("advancedSlicerVisual", {"Values": ["Area[Area Name]"]}),
                   ("tableEx", {"Values": ["Mixed[Either]"]})])       # v1.13.21: in the report's slice, so it is built
    return text, lay


class CollectAllEveryStage(unittest.TestCase):
    """Collect-all carries on past the first check and the build with labelled stand-ins and lists problems from
    every stage, saying which ran and which were skipped, and why."""

    def run_it(self, desktop=None, open_desktop=True):
        text, lay = broken_model()
        root, src, lp = folder_with(text, lay)
        res = SR.run(src, root, layout=lp, collect_all=True, open_desktop=open_desktop, today=TODAY, out=quiet,
                     desktop=desktop)
        return root, res

    def test_problems_from_the_first_check_and_a_later_stage(self):
        root, res = self.run_it(FakeDesktop())
        stages = {p.stage if isinstance(p, SP.Stop) else p.get("stage") for p in res["problems"]}
        self.assertIn("precheck", stages)
        self.assertIn("report", stages)
        self.assertIn("known-number check", stages)
        self.assertEqual(next(r for st, _, r in res["stages"] if st == "bind map"),
                         "every name the report uses is in the model")
        kinds = SR._kinds(res["problems"])
        self.assertEqual(kinds.get("unsupported"), 1)                  # the table source, once
        self.assertEqual(kinds.get("unknown type"), 1)                 # the column, once
        self.assertEqual(kinds.get("name not found"), 1)
        report = "\n".join(ST.read(root))
        self.assertIn("(report)", report)
        self.assertNotIn("DAX table columns", report)                # the stand-in isn't listed twice
        self.assertIn("(precheck)", report)

    def test_every_stage_is_in_the_summary_and_each_ran(self):
        dk = FakeDesktop()
        root, res = self.run_it(dk)
        names = [s for s, _, r in res["stages"]]
        self.assertEqual(names, list(SR.STAGES[:5]) + ["date picks"] + list(SR.STAGES[5:]))
        for s, _, r in res["stages"]:
            if s != "review":                                     # v1.13.23: a diagnostic copy is never scored
                self.assertFalse(str(r).startswith("skipped"), (s, r))
        line = next(x for x in res["lines"] if x.startswith("Stages:"))
        self.assertIn("13 of 14 ran", line)
        self.assertIn("skipped: review (collect-all is diagnostic only)", line)
        self.assertEqual(dk.opened[0].name, "diagnostic")             # the diagnostic copy, apart
        self.assertTrue((root / SR.DIAGNOSTIC / "Made Up.Report").is_dir())
        self.assertFalse((root / "Made Up.Report").exists())           # never the real report
        self.assertFalse((root / "Made Up.SemanticModel").exists())
        self.assertFalse(res["ok"])

    def test_the_stand_ins_are_labelled(self):
        root, res = self.run_it(FakeDesktop())
        folder = root / SR.DIAGNOSTIC / "Made Up.SemanticModel"
        self.assertTrue((folder / "DIAGNOSTIC-ONLY.txt").exists())
        mixed = (folder / "definition" / "tables" / "Mixed.tmdl").read_text(encoding="utf-8")
        self.assertIn("dataType: string", mixed)
        self.assertIn("Stand-in", (folder / "DIAGNOSTIC-ONLY.txt").read_text(encoding="utf-8"))

    def test_skipped_stages_say_why(self):
        root, res = self.run_it(open_desktop=False)
        line = next(x for x in res["lines"] if x.startswith("Stages:"))
        self.assertIn("11 of 14 ran", line)
        self.assertIn("open (the run was asked not to open Desktop)", line)
        self.assertIn("known-number check (nothing open)", line)

    def test_a_clean_model_is_diagnostic_clean_with_every_stage(self):
        text, lay = SH.model("formula")
        root, src, lp = folder_with(text, lay)
        dk = FakeDesktop()
        dk.verify = lambda *a: {"problems": [], "warnings": [], "line": "Desktop: checked"}
        res = SR.run(src, root, layout=lp, collect_all=True, today=TODAY, out=quiet, desktop=dk)
        self.assertEqual(res["problems"], [])
        self.assertEqual(SR.result_word(res), SR.DIAGNOSTIC_CLEAN)
        self.assertIn("13 of 14 ran; skipped: review (collect-all is diagnostic only)", "\n".join(res["lines"]))

    def test_the_diagnostic_window_is_closed_only_when_it_is_the_one_opened(self):
        from pbikit import desktop as D
        base = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11319_"))
        rep = base / "Made Up.Report"
        (rep / "definition").mkdir(parents=True)
        (rep / "definition" / "report.json").write_text("{}", encoding="utf-8")
        S.write_json(D.record_file(base), {"pid": 41, "files": D.files_hash(rep)})
        killed = []
        env = mock.patch.dict(os.environ, {"PBIK_DESKTOP_PIDS": "41"})
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(SR.close_diagnostic(base, rep, pids=[7], kill=killed.append),
                         "the open Desktop window isn't the one this run opened")
        self.assertIsNotNone(SR.close_diagnostic(base, rep, pids=[41, 7], kill=killed.append))
        self.assertEqual(SR.close_diagnostic(base, rep, pids=[], kill=killed.append), SR.NOTHING_OPEN)
        from pbikit import deskgate as DG
        with DG.paused():                                # a save in Desktop
            (rep / "definition" / "report.json").write_text('{"saved": 1}', encoding="utf-8")
        self.assertIn("changed", SR.close_diagnostic(base, rep, pids=[41], kill=killed.append))
        self.assertEqual(killed, [])
        S.write_json(D.record_file(base), {"pid": 41, "files": D.files_hash(rep)})
        for st in ({"hasUnsavedChanges": True}, {}):     # v1.13.23: a person's edit, or no answer: left alone
            self.assertIn("unsaved", SR.close_diagnostic(base, rep, pids=[41], kill=killed.append, read_state=lambda: st))
        self.assertEqual(killed, [])
        self.assertIsNone(SR.close_diagnostic(base, rep, pids=[41], kill=killed.append,
                                              read_state=lambda: {"hasUnsavedChanges": False}))
        self.assertEqual(killed, [41])


# ---------------------------------------------------------------- acceptance shapes are in the large model
class AcceptanceHasEveryShape(unittest.TestCase):
    def test_the_large_model_has_every_shape(self):
        sys.path.insert(0, str(HERE / "synth_11315"))
        import acceptance as A
        text, lay = A.large()
        root, src, lp, c = contract_of(text, lay)
        policy = [t for t, tb in c["tables"].items() if tb.get("refreshPolicy")]
        self.assertEqual(len(policy), 16)
        for t in ("Pick Measure", "Summary Rows", "Display Rows", "Month List", "Reporting Period"):
            self.assertIn(t, c["tables"])
            self.assertNotEqual(str(c["tables"][t].get("dataCategory") or "").lower(), "time")
        self.assertTrue(ST.precheck(c)["ok"], ST.precheck(c)["why"])
        slicers = [v for v in lay["visuals"] if v["type"] in ("slicer", "advancedSlicerVisual")
                   and "'Month List'[Year]" in json.dumps(v["bindings"])]
        self.assertTrue(slicers)
        self.assertIn("Month List[Year]", {r["field"] for r in SD.rows_of(c)})



class WindowWheelNeverPicks(unittest.TestCase):
    """The Desktop acceptance run: scrolling the window's column rows with the mouse wheel over a list changed the
    person's pick (year of a date became month number). The lists ignore the wheel and scroll the rows instead."""

    def test_every_list_ignores_the_wheel(self):
        from pbikit import gates as GT
        ps = GT.DIALOG_PS
        add = ps.index("$cb = New-Object Windows.Forms.ComboBox")
        guard = ps.find("$cb.Add_MouseWheel(", add)
        self.assertGreater(guard, add)
        self.assertLess(guard, ps.index("$combos += ", add))
        self.assertIn("HandledMouseEventArgs]$e).Handled = $true", ps[guard:guard + 200])

    def test_the_option_number_maps_back_to_its_value(self):
        from pbikit import gates as GT
        row = {"field": "T[Year]", "decided": False,
               "options": [("leave", "leave as is"), ("year@A", "year of A"), ("year@B", "year of B"),
                           ("month@A", "month number of A"), ("month@B", "month number of B")]}
        self.assertEqual(GT._option_value([row], "T[Year]", "2"), "year@B")
        self.assertEqual(GT._option_value([row], "T[Year]", "0"), "leave")



class WaitReadsAWholeAnswer(unittest.TestCase):
    """The star's Desktop run: the wait read the window's answer file while it was being written (empty) and the run
    stopped with a JSON error. It now looks again until the file is whole."""

    def test_an_empty_then_whole_answer_is_read(self):
        from pbikit import gates as GT
        root = pathlib.Path(tempfile.mkdtemp())
        res = GT.gate_dir(root) / "synth-approve.result.json"
        res.parent.mkdir(parents=True, exist_ok=True)
        res.write_text("", encoding="utf-8")
        ticks = []

        def sleep(_):
            ticks.append(1)
            if len(ticks) == 2:
                res.write_text(json.dumps({"gate": "synth-approve", "result": "approved"}), encoding="utf-8")
        t = iter(range(10_000))
        doc = GT.wait("synth-approve", root, clock=lambda: next(t), sleep=sleep, alive=lambda pid: True)
        self.assertEqual(doc["result"], "approved")


if __name__ == "__main__":
    unittest.main(verbosity=1)
