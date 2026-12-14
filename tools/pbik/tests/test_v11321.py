"""v1.13.21 tests: what a work collect-all found after it built every table. Made-up shapes only.

    python tools/pbik/tests/test_v11321.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import datetime as dt, json, os, pathlib, re, subprocess, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")                              # no Desktop window, ever

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(KIT / "tools" / "hooks"))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthpipe as SP, synthrun as SR, synthstop as ST, synthdates as SD  # noqa: E402
from pbikit import synthinvariants as IV, synthload as SL, refusals as RF, synthtwin as TW  # noqa: E402
from fixtures import Script, _layout, _typed_in  # noqa: E402
import importlib.util  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SH = _load("shapes21", HERE / "synth_11321" / "shapes.py")
TODAY = dt.date(2026, 12, 14)


def quiet(*a, **k):
    return None


def folder_with(text, lay=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11321_"))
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
    c, _ = S.contract(str(src), str(root), layout=lay or {}, notes=quiet)
    return root, src, lp, c


def made(text):
    root, src, lp, c = contract_of(text)
    vals, plan = SP.build(c, str(src), today=TODAY)
    return c, vals, plan


def run(root, src, lp, **k):
    k.setdefault("approve", lambda r, o: True)
    k.setdefault("open_desktop", False)
    return SR.run(src, root, layout=lp, today=TODAY, out=quiet, **k)


def problems(res):
    return [ST._plain(p) for p in res["problems"]]


def where(res):
    return " | ".join(str(getattr(p, "where", None) or (p.get("where") if isinstance(p, dict) else "") or "")
                      for p in res["problems"])


# ---------------------------------------------------------------- 1. sort order: what Desktop refuses, no more
SAMPLE_TOKENS = KIT / "tools" / "tests" / "sample" / "tokens.json"      # the shipped sample, never the project's own


class SortOrder(unittest.TestCase):
    """Desktop tests of 2026-12-14 (2.160.1233.0, made-up tables): a label repeated with different order numbers opens
    and refreshes; a sort column that isn't there, a column sorted by itself and two columns that sort each other are
    refused; a sort column worked out from its label opens, but the table never fills."""

    def sort(self, label_line, extra=()):
        s = Script()
        s.table("Choice List", [("Choice", "string", [label_line] if label_line else []),
                                ("Choice Order", "int64", [])] + list(extra),
                source=_typed_in([r[:2] for r in SH.OPTION_ROWS], ["Choice", "Choice Order"]))
        return s.text()

    def kinds(self, text):
        c, vals, plan = made(text)
        inv = IV.check(c, vals, plan)["violations"]
        load = SL.check(c, dict(plan.g), vals)
        return [v["kind"] for v in inv], load["kinds"], RF.caught(inv)

    def test_a_repeated_label_with_different_order_numbers_is_accepted(self):
        bad, load, _ = self.kinds(self.sort("sortByColumn: 'Choice Order'"))
        self.assertEqual((bad, load), ([], {}))

    def test_the_typed_in_rows_stay_as_written(self):
        s = Script()
        SH.add_choices(s)
        c, vals, plan = made(s.text())
        self.assertEqual(list(zip(vals["Choice List"]["Choice"], vals["Choice List"]["Choice Order"])),
                         [(r[0], int(r[1])) for r in SH.OPTION_ROWS])

    def test_a_second_run_with_an_option_table_asks_nothing_until_its_labels_change(self):
        # found in the Desktop acceptance run, 2026-12-14: the approval records the kept labels, and the next run,
        # which compared without them, asked again
        from pbikit import gates as GT
        s = Script()
        SH.add_choices(s)
        lay = _layout([("slicer", {"Values": ["'Choice List'[Choice]"]}), ("cardVisual", {"Data": ["[Picked Choice]"]})])
        root, src, lp = folder_with(s.text(), lay)
        asked = []

        def approve(r, out):
            asked.append(1)
            GT.prepare("synth-approve", r)
            return GT.run("synth-approve", r, dialog=lambda *a, **k: ("yes", {}), out=out) == "approved"
        for _ in range(2):
            self.assertEqual(problems(run(root, src, lp, approve=approve)), [])
        self.assertEqual(len(asked), 1)
        s = Script()
        with mock.patch.object(SH, "OPTION_ROWS", [["Other"] + list(SH.OPTION_ROWS[0][1:])] + SH.OPTION_ROWS[1:]):
            SH.add_choices(s)
        pathlib.Path(src).write_text(s.text(), encoding="utf-8")
        self.assertEqual(problems(run(root, src, lp, approve=approve)), [])
        self.assertEqual(len(asked), 2)                              # a changed label asks again

    def refused(self, text):
        bad, load, caught = self.kinds(text)
        self.assertEqual(bad, ["sort order"])
        self.assertEqual(load, {"sort": 1})
        self.assertEqual(caught, {"R-06": 1})

    def test_a_sort_column_that_isnt_there_is_refused(self):
        self.refused(self.sort("sortByColumn: 'Not There'"))

    def test_a_column_sorted_by_itself_is_refused(self):
        self.refused(self.sort("sortByColumn: Choice"))

    def test_two_columns_that_sort_each_other_are_refused(self):
        s = Script()
        s.table("Choice List", [("Choice", "string", ["sortByColumn: 'Choice Order'"]),
                                ("Choice Order", "int64", ["sortByColumn: Choice"])],
                source=_typed_in([r[:2] for r in SH.OPTION_ROWS], ["Choice", "Choice Order"]))
        self.refused(s.text())

    def never_fills(self, text):
        bad, load, caught = self.kinds(text)
        self.assertEqual(bad, ["sort made from its label"])
        self.assertEqual(load, {"sort-loop": 1})
        self.assertEqual(caught, {})                          # Desktop opens it: not a refusal, but it stops
        root, src, lp = folder_with(text)
        res = run(root, src, lp)
        self.assertEqual(res["stopped"], "invariants")
        self.assertIn("never fills", "\n".join(ST.read(root)))
        self.assertIn("Choice List[Choice]", where(res))

    def test_a_sort_column_made_from_its_label_stops_with_a_clear_message(self):
        self.never_fills(self.sort("sortByColumn: 'Choice Length'",
                                   [("Choice Length", "int64", [], "LEN ( 'Choice List'[Choice] )")]))

    def test_a_sort_column_made_from_its_label_in_two_steps_stops_too(self):
        self.never_fills(self.sort("sortByColumn: 'Choice Step'",
                                   [("Choice Length", "int64", [], "LEN ( [Choice] )"),
                                    ("Choice Step", "int64", [], "'Choice List'[Choice Length] * 2")]))

    def test_a_sort_column_made_from_another_column_is_accepted(self):
        bad, load, _ = self.kinds(self.sort("sortByColumn: 'Order Twice'",
                                            [("Order Twice", "int64", [], "'Choice List'[Choice Order] * 2")]))
        self.assertEqual((bad, load), ([], {}))


# ---------------------------------------------------------------- 2. whole number joined to text
class NumberToText(unittest.TestCase):
    def setUp(self):
        s = Script()
        SH.add_text_codes(s)
        self.text = s.text()

    def test_the_text_codes_are_plain_digits(self):
        c, vals, plan = made(self.text)
        codes = vals["Depot List"]["Depot Code"]
        for v in codes:
            self.assertRegex(v, r"^(0|[1-9]\d*)$")               # no letters, no ".0", no leading zeros
        self.assertEqual(len(set(codes)), len(codes))

    def test_every_number_key_matches(self):
        c, vals, plan = made(self.text)
        codes = set(vals["Depot List"]["Depot Code"])
        for t in ("Depot Months", "Depot Totals"):
            nums = vals[t]["Depot No"]
            self.assertGreater(len(set(nums)), 3)
            self.assertTrue(all(isinstance(n, int) for n in nums))
            self.assertEqual({str(n) for n in nums} - codes, set(), t)
        inv = IV.check(c, vals, plan)
        self.assertEqual((inv["violations"], inv["warnings"]), ([], []))
        self.assertEqual(plan.stand_ins, {})

    def test_a_chain_of_text_keys_reached_by_a_number(self):
        s = Script()
        s.table("Zone", [("Zone Code", "string", []), ("Zone Name", "string", [])])
        s.table("Bay", [("Zone Code", "string", []), ("Bay Key", "int64", [])])
        s.table("Moves", [("Zone No", "int64", []), ("Bay Key", "int64", []), ("Qty", "int64", [])])
        s.rel("Bay", "Zone Code", "Zone", "Zone Code")
        s.rel("Moves", "Zone No", "Zone", "Zone Code")
        s.rel("Moves", "Bay Key", "Bay", "Bay Key", "isActive: false")
        c, vals, plan = made(s.text())
        self.assertEqual({str(n) for n in vals["Moves"]["Zone No"]} - set(vals["Zone"]["Zone Code"]), set())
        self.assertEqual(set(vals["Bay"]["Zone Code"]) - set(vals["Zone"]["Zone Code"]), set())

    def test_a_dax_lookup_of_text_codes(self):
        s = Script()
        s.table("Items", [("Item Code", "string", []), ("Price", "decimal", [])])
        s.table("Code List", [("Item Code", "string", [], None, "Items[Item Code]")],
                calc="DISTINCT ( Items[Item Code] )")
        s.table("Sales", [("Item No", "int64", []), ("Amount", "decimal", [])])
        s.rel("Sales", "Item No", "Code List", "Item Code")
        c, vals, plan = made(s.text())
        self.assertEqual({str(n) for n in vals["Sales"]["Item No"]} - set(vals["Code List"]["Item Code"]), set())

    def test_text_joined_to_text_is_unchanged(self):
        s = Script()
        s.table("Area", [("Area Code", "string", []), ("Area Name", "string", [])])
        s.table("Facts", [("Area Code", "string", []), ("Amount", "decimal", [])])
        s.rel("Facts", "Area Code", "Area", "Area Code")
        c, vals, plan = made(s.text())
        self.assertEqual(vals["Area"]["Area Code"][0], "K00001")


# ---------------------------------------------------------------- 3. never a silent placeholder row
class NoPlaceholderRows(unittest.TestCase):
    def test_the_run_stops_and_names_the_table(self):
        text, lay = SH.unmatched()
        root, src, lp = folder_with(text, lay)
        res = run(root, src, lp)
        self.assertFalse(res["ok"])
        self.assertIn("Counted", where(res))
        report = "\n".join(ST.read(root))
        self.assertIn("no common key", report)
        self.assertIn(ST.NAMES_WORDS, report)                        # the report says where the names are ...
        names = (root / ST.NAMES_FILE).read_text(encoding="utf-8")
        self.assertIn("Counted", names)                              # ... on this computer only
        self.assertNotIn("Counted", report)
        self.assertFalse((root / "Made Up.SemanticModel").exists())

    def test_collect_all_leaves_it_empty_and_lists_it(self):
        text, lay = SH.unmatched()
        root, src, lp = folder_with(text, lay)
        res = run(root, src, lp, collect_all=True)
        self.assertEqual([p["kind"] for p in problems(res)], ["no common key"])   # itself, once, nothing caused by it
        self.assertTrue(all(v == [] for v in res["values"]["Counted"].values()), "no placeholder row")
        t = (root / SR.DIAGNOSTIC / "Made Up.SemanticModel" / "definition" / "tables" / "Counted.tmdl").read_text(
            encoding="utf-8")
        self.assertNotIn("stand-in", t)
        self.assertRegex(t, r"FALSE \(\)")                           # a valid empty table, never `{ }`
        self.assertIn("1 table not made", "\n".join(res["lines"]))
        self.assertGreater(len(res["values"]["Other Facts"]["Amount"]), 100)     # the others are still made
        self.assertIn("Counted", (root / ST.NAMES_FILE).read_text(encoding="utf-8"))

    def test_a_dax_table_that_failed_is_left_empty_in_the_copy(self):
        s = Script()
        s.table("Area", [("Area Key", "int64", []), ("Area Name", "string", [])])
        s.table("Wrong", [("Area Key", "int64", []), ("Missing", "string", [])],
                calc="SELECTCOLUMNS ( Area, \"Area Key\", Area[Area Key] )")
        root, src, lp = folder_with(s.text())
        res = run(root, src, lp, collect_all=True)
        self.assertEqual([p["kind"] for p in problems(res)], ["DAX table columns"])
        t = (root / SR.DIAGNOSTIC / "Made Up.SemanticModel" / "definition" / "tables" / "Wrong.tmdl").read_text(
            encoding="utf-8")
        self.assertRegex(t, r"FALSE \(\)")

    def test_the_picks_build_never_drops_a_problem(self):
        self.assertNotRegex((HERE.parent / "pbikit" / "synthrun.py").read_text(encoding="utf-8"),
                            r"collect=\[\] if collect_all")          # a list nobody reads hides the problem


# ---------------------------------------------------------------- 4. collect-all's copy has what the report needs
class ThemeFolder(unittest.TestCase):
    def with_theme(self):
        text, lay = SH.model()
        root, src, lp = folder_with(text, dict(lay, theme=SH.THEME))
        SH.write_theme(root)
        (root / "design" / "tokens.json").write_bytes(SAMPLE_TOKENS.read_bytes())
        return root, src, lp

    def test_a_layout_naming_a_project_theme_builds_its_report(self):
        root, src, lp = self.with_theme()
        res = run(root, src, lp, collect_all=True)
        self.assertEqual(problems(res), [])
        self.assertEqual(SR.result_word(res), SR.DIAGNOSTIC_CLEAN)
        rep = root / SR.DIAGNOSTIC / "Made Up.Report"
        doc = json.loads((rep / "definition" / "report.json").read_text(encoding="utf-8"))
        self.assertIn("team-colours", json.dumps(doc["themeCollection"]["customTheme"]))
        self.assertEqual((root / SR.DIAGNOSTIC / "design" / "tokens.json").read_bytes(),
                         SAMPLE_TOKENS.read_bytes())

    def test_a_file_of_the_project_outside_design_is_copied_too(self):
        root, src, lp = self.with_theme()
        lay = json.loads(lp.read_text(encoding="utf-8"))
        (root / "brand").mkdir()
        (root / "brand" / "colours.json").write_bytes((root / SH.THEME).read_bytes())
        lp.write_text(json.dumps(dict(lay, theme="brand/colours.json")), encoding="utf-8")
        res = run(root, src, lp, collect_all=True)
        self.assertEqual(problems(res), [])

    def test_a_layout_kept_anywhere_in_the_project_finds_the_theme(self):
        root, src, lp = self.with_theme()
        lp = lp.replace(root / "my-layout.json")                # found in the Desktop acceptance run, 2026-12-14
        S.write_json(S.specs(root) / "project.json", {"targetDesktop": "2.155.756.0"})
        for collect in (False, True):
            with self.subTest(collect=collect):
                res = run(root, src, lp, collect_all=collect)
                self.assertEqual(problems(res), [])
                rep = (root / SR.DIAGNOSTIC if collect else root) / "Made Up.Report"
                doc = json.loads((rep / "definition" / "report.json").read_text(encoding="utf-8"))
                self.assertIn("team-colours", json.dumps(doc["themeCollection"]["customTheme"]))

    def test_the_copy_never_takes_references_or_data(self):
        root, src, lp = self.with_theme()
        for d in ("design/reference", "Model", "Reference", "data"):
            (root / d).mkdir(parents=True, exist_ok=True)
            (root / d / "secret.txt").write_text("x", encoding="utf-8")
        run(root, src, lp, collect_all=True)
        self.assertEqual(list((root / SR.DIAGNOSTIC).rglob("secret.txt")), [])

    def test_an_old_copy_never_hides_a_missing_theme(self):
        root, src, lp = self.with_theme()
        run(root, src, lp, collect_all=True)
        (root / SH.THEME).unlink()
        res = run(root, src, lp, collect_all=True)
        self.assertIn("report", [p["stage"] for p in problems(res)])


# ---------------------------------------------------------------- 5. never a silent crash
class NeverSilent(unittest.TestCase):
    def check(self, root, res, stage):
        self.assertIn(stage, [p["stage"] for p in problems(res)])
        self.assertIn(f"({stage})", "\n".join(ST.read(root)))
        log = json.loads((root / SR.LOG).read_text(encoding="utf-8"))
        self.assertEqual(next(s["result"] for s in log["stages"] if s["stage"] == stage), "stopped")
        return log

    def missing_theme(self):
        text, lay = SH.model()
        return folder_with(text, dict(lay, theme="design/themes/not-there.json"))

    def test_a_not_found_in_the_report_stage_is_recorded_by_collect_all(self):
        root, src, lp = self.missing_theme()
        res = run(root, src, lp, collect_all=True)
        log = self.check(root, res, "report")
        self.assertIn("bind map", [s["stage"] for s in log["stages"]])           # it went on to the next stages
        self.assertIn("known-number check", [s["stage"] for s in log["stages"]])
        self.assertIn("not-there.json", (root / ST.NAMES_FILE).read_text(encoding="utf-8"))
        self.assertNotIn("not-there", "\n".join(ST.read(root)))                  # name-free: it may go home

    def test_a_not_found_in_the_report_stage_is_recorded_by_the_run(self):
        root, src, lp = self.missing_theme()
        res = run(root, src, lp)
        self.assertEqual(res["stopped"], "report")
        self.check(root, res, "report")

    def test_an_exit_or_a_crash_in_any_stage_is_recorded(self):
        text, lay = SH.model()
        for target, stage in (("pbikit.synthstop.precheck", "precheck"), ("pbikit.synth.contract", "contract"),
                              ("pbikit.synthpipe.build", "build"), ("pbikit.synthinvariants.check", "invariants"),
                              ("pbikit.synthgen.write_model", "write"), ("pbikit.synthmirror.check", "mirror check"),
                              ("pbikit.bind.map_draft", "bind map")):
            for boom in (SystemExit(2), RuntimeError("made-up failure")):
                for collect in (True, False):
                    with self.subTest(stage=stage, boom=type(boom).__name__, collect=collect):
                        root, src, lp = folder_with(text, lay)
                        with mock.patch(target, side_effect=boom):
                            res = run(root, src, lp, collect_all=collect)
                        self.assertFalse(res["ok"])
                        self.check(root, res, stage)

    def test_a_layout_that_isnt_there_is_recorded(self):
        text, lay = SH.model()
        root, src, lp = folder_with(text, lay)
        for collect in (True, False):
            res = run(root, src, root / "design" / "specs" / "gone.json", collect_all=collect)
            self.check(root, res, "layout")

    def test_a_stop_report_that_cant_make_its_fixture_is_still_written(self):
        text, lay = SH.unmatched()
        root, src, lp = folder_with(text, lay)
        with mock.patch("pbikit.synthtwin.twin_of", side_effect=RuntimeError("made-up failure")):
            run(root, src, lp)
        self.assertIn("no common key", "\n".join(ST.read(root)))
        self.assertTrue((root / SR.LOG).exists())


# ---------------------------------------------------------------- 6. the target Desktop's own format
class TargetDesktop(unittest.TestCase):
    def built(self, project, collect, desktop="2.160.1233.0"):
        text, lay = SH.model()
        root, src, lp = folder_with(text, lay)
        if project is not None:
            (root / "design" / "specs" / "project.json").write_text(json.dumps(project), encoding="utf-8")
        with mock.patch("pbikit.versions.detect_desktop", return_value=desktop):
            res = run(root, src, lp, collect_all=collect)
        self.assertEqual(problems(res), [])
        base = root / SR.DIAGNOSTIC if collect else root
        defn = base / "Made Up.Report" / "definition"
        rep = json.loads((defn / "report.json").read_text(encoding="utf-8"))
        vs = {re.search(r"visualContainer/([\d.]+)/", json.loads(f.read_text(encoding="utf-8"))["$schema"]).group(1)
              for f in defn.rglob("visual.json")}
        self.assertTrue(vs)
        return rep, max(tuple(int(x) for x in v.split(".")) for v in vs)

    def is_155(self, got):
        rep, newest = got
        base = rep["themeCollection"]["baseTheme"]
        self.assertEqual(base["name"], "Fluent2-CY26SU05")
        self.assertEqual(base["reportVersionAtImport"]["visual"], "2.10.0")
        self.assertIn("/report/3.3.0/", rep["$schema"])
        self.assertLessEqual(newest, (2, 10, 0))

    def test_the_recorded_desktop_decides(self):
        for collect in (True, False):
            for project in ({"targetDesktop": "2.155.756.0"},
                            {"targetDesktop": "latest", "desktop": {"version": "2.155.756.0"}},
                            {"targetDesktop": "2.160.1151.0", "desktop": {"version": "2.155.756.0"}},
                            {"targetDesktop": "2.155.756.0", "desktop": {"version": "2.160.1151.0"}}):
                with self.subTest(collect=collect, project=project):
                    self.is_155(self.built(project, collect))

    def test_this_computers_older_desktop_decides_when_the_project_names_none(self):
        self.is_155(self.built(None, True, desktop="2.155.756.0"))

    def test_a_newer_desktop_gets_its_own_format(self):
        rep, newest = self.built(None, True)
        self.assertEqual(rep["themeCollection"]["baseTheme"]["name"], "Fluent2-CY26SU11")


# ---------------------------------------------------------------- 7. sums are never offered as date parts
class DatePartsOffered(unittest.TestCase):
    def asked(self, text, lay=None):
        _, _, _, c = contract_of(text, lay)
        self.c = c
        return sorted(r["field"] for r in SD.rows_of(c) if not r["decided"])

    def test_counts_and_flags_are_never_offered(self):
        s = Script()
        SH.add_visits(s)
        self.assertEqual(self.asked(s.text()), [])
        line = SD.unread_line(self.c)
        self.assertIn("9 ", line)                                     # eight counts and flags, and the band
        self.assertIn("only added up, counted or compared", line)

    def test_a_column_shown_in_the_layout_is_offered(self):
        s = Script()
        SH.add_visits(s)
        lay = _layout([("slicer", {"Values": ["Visits[Visit Band]"]}), ("cardVisual", {"Data": ["[Visit Rows]"]})])
        self.assertEqual(self.asked(s.text(), lay), ["Visits[Visit Band]"])

    def one(self, want, measures=(), cols=(), tables=(), hierarchies=()):
        s = Script()
        s.table("Days Seen", [("Seen On", "dateTime", []), ("Part", "int64", []), ("Amount", "decimal", [])] + list(cols),
                measures=list(measures), hierarchies=hierarchies)
        for a, k in tables:
            s.table(*a, **k)
        got = self.asked(s.text())
        self.assertEqual("Days Seen[Part]" in got, want, got)

    def test_each_way_of_grouping_offers_it(self):
        P = "'Days Seen'[Part]"
        for nm, expr in {"summarize": f"SUMX ( SUMMARIZE ( 'Days Seen', {P} ), 1 )",
                         "summarizecolumns": f"COUNTROWS ( SUMMARIZECOLUMNS ( {P}, \"x\", COUNTROWS ( 'Days Seen' ) ) )",
                         "groupby": f"COUNTROWS ( GROUPBY ( 'Days Seen', {P} ) )",
                         "values": f"COUNTROWS ( VALUES ( {P} ) )", "distinct": f"MAXX ( DISTINCT ( {P} ), [Part] )",
                         "selected": f"SELECTEDVALUE ( {P} )", "scope": f"IF ( ISINSCOPE ( {P} ), 1 )"}.items():
            with self.subTest(nm):
                self.one(True, [("M", expr)])

    def test_each_place_in_the_model_that_groups_by_it_offers_it(self):
        P = "'Days Seen'[Part]"
        with self.subTest("a label's sort-by"):
            self.one(True, cols=[("Label", "string", ["sortByColumn: Part"])])
        with self.subTest("a hierarchy"):
            self.one(True, hierarchies=[("Parts", ["Part"])])
        with self.subTest("a DAX table's group"):
            self.one(True, tables=[(("Copy", [("Part", "int64", [], None, "Days Seen[Part]")]),
                                    {"calc": f"DISTINCT ( {P} )"})])
        with self.subTest("a calculated sort column"):
            self.one(True, cols=[("Label", "string", ["sortByColumn: Step"]),
                                 ("Step", "int64", [], "[Part] * 100 + 1")])

    def test_only_worked_with_never_offers_it(self):
        P = "'Days Seen'[Part]"
        for nm, expr in {"sum": f"SUM ( {P} )", "sumx": f"SUMX ( 'Days Seen', {P} * 2 )",
                         "equal": f"CALCULATE ( COUNTROWS ( 'Days Seen' ), {P} = 1 )",
                         "in": f"CALCULATE ( COUNTROWS ( 'Days Seen' ), {P} IN {{ 1, 2 }} )",
                         "filter": "COUNTROWS ( FILTER ( 'Days Seen', [Part] = 1 ) )",
                         "max": f"MAX ( {P} )", "distinctcount": f"DISTINCTCOUNT ( {P} )"}.items():
            with self.subTest(nm):
                self.one(False, [("M", expr)])
        with self.subTest("a calculated flag nothing shows"):
            self.one(False, cols=[("Big", "boolean", [], "[Part] > 3")])
        with self.subTest("a total in a DAX table"):
            self.one(False, tables=[(("Sums", [("Total", "int64", [], None, "[Total]")]),
                                     {"calc": f"ROW ( \"Total\", SUM ( {P} ) )"})])

    def joined(self, expr, extra=()):
        """The columns asked about when a measure compares 'Days Seen'[Part] with a slicer's own column."""
        s = Script()
        s.table("Days Seen", [("Seen On", "dateTime", []), ("Part", "int64", []), ("Flag", "int64", []),
                              ("Amount", "decimal", [])],
                measures=[("M", expr), ("Flagged", "CALCULATE ( COUNTROWS ( 'Days Seen' ), 'Days Seen'[Flag] = 1 )"),
                          *extra])
        s.table("Parts Shown", [("Part Shown", "int64", [])], source=_typed_in([["2023"], ["2024"]], ["Part Shown"]))
        lay = _layout([("slicer", {"Values": ["'Parts Shown'[Part Shown]"]}), ("cardVisual", {"Data": ["[M]"]})])
        return self.asked(s.text(), lay)

    def test_compared_with_a_slicers_column_it_is_a_key_and_offered(self):
        P, Q = "'Days Seen'[Part]", "'Parts Shown'[Part Shown]"
        pick = [("Pick", f"MAX ( {Q} )")]
        for nm, expr, extra in [
                ("direct", f"CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} = MAX ( {Q} ) )", ()),
                ("variable", f"VAR y = MAX ( {Q} ) RETURN CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} = y )", ()),
                ("a measure", f"VAR y = [Pick] RETURN CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} = y )", pick),
                ("last year", f"CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} = [Pick] - 1 )", pick),
                ("in", f"CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} IN VALUES ( {Q} ) )", ()),
                ("row", f"SUMX ( FILTER ( 'Days Seen', [Part] = MAX ( {Q} ) ), [Amount] )", ())]:
            with self.subTest(nm):
                self.assertEqual(self.joined(expr, extra), ["Days Seen[Part]"])

    def test_compared_with_its_own_table_or_a_limit_it_is_not(self):
        P, Q = "'Days Seen'[Part]", "'Parts Shown'[Part Shown]"
        for nm, expr in {"its own largest": f"CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} = MAX ( {P} ) )",
                         "a limit": f"CALCULATE ( SUM ( 'Days Seen'[Amount] ), {P} > MAX ( {Q} ) )"}.items():
            with self.subTest(nm):
                self.assertEqual(self.joined(expr), [])

    def test_a_blank_measure_names_a_column_left_unasked(self):
        from pbikit import daxeval as DE
        s = Script()
        s.table("Days Seen", [("Seen On", "dateTime", []), ("Part", "int64", []), ("Amount", "decimal", [])],
                measures=[("M", "CALCULATE ( SUM ( 'Days Seen'[Amount] ), 'Days Seen'[Part] = YEAR ( TODAY () ) )")])
        self.assertEqual(self.asked(s.text()), [])
        line = DE.left_column(self.c, "CALCULATE ( SUM ( 'Days Seen'[Amount] ), 'Days Seen'[Part] = YEAR ( TODAY () ) )")
        self.assertIn("Days Seen[Part]", line)
        self.assertIn("left as is", line)

    def test_a_formula_that_cant_be_read_still_asks(self):
        self.one(True, [("M", "SUMX ( 'Days Seen', 'Days Seen'[Part] ) )")])


# ---------------------------------------------------------------- 8. no edits outside the project, however made
class OutsideEdits(unittest.TestCase):
    """KF-18: an edit written into a script, a direct command-line write, and no alarm on ordinary words."""

    def setUp(self):
        import guard_user_files as U
        self.U = U
        base = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11321_")).resolve()
        self.proj, self.out, self.tmp = base / "mine", base / "other", base / "scratch"
        for d in (self.proj, self.out, self.tmp):
            d.mkdir()
        (self.out / "layout.json").write_text("{}", encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.proj), "TEMP": str(self.tmp),
                                                "TMP": str(self.tmp), "PBIK_TEMP": "", "PBIK_HOME": str(self.tmp)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.f = (self.out / "layout.json").as_posix()
        self.p = (self.proj / "a.json").as_posix()

    def hit(self, cmd, tool="Bash"):
        return bool(self.U.blocked({"tool_name": tool, "tool_input": {"command": cmd}, "cwd": str(self.proj)}))

    def script(self, text, name="edit.py"):
        f = self.tmp / name
        f.write_text(text, encoding="utf-8")
        return f.as_posix()

    def test_a_script_that_writes_outside_is_blocked(self):
        s = self.script(f"import pathlib\npathlib.Path(r'{self.f}').write_text('x')\n")
        arg = self.script("import sys, json\nwith open(sys.argv[1], 'w') as f:\n    json.dump({}, f)\n", "arg.py")
        var = self.script(f"import pathlib\np = pathlib.Path(r'{self.f}')\ns = p.read_text()\np.write_text(s)\n", "v.py")
        sh = self.script(f"sed -i s/a/b/ '{self.f}'\n", "edit.sh")
        ps = self.script(f'Set-Content -Path "{self.f}" -Value x\n', "edit.ps1")
        js = self.script(f"require('fs').writeFileSync('{self.f}', 'x')\n", "edit.js")
        for cmd, tool in ((f'python "{s}"', "Bash"), (f'python -I "{s}"', "PowerShell"), (f'python "{var}"', "Bash"),
                          (f'cd "{self.tmp.as_posix()}" && python edit.py', "Bash"), (f'python "{arg}" "{self.f}"', "Bash"),
                          (f'bash "{sh}"', "Bash"), (f'powershell -NoProfile -File "{ps}"', "Bash"),
                          (f'& "{ps}"', "PowerShell"), (f'node "{js}"', "Bash")):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd, tool))

    def test_a_script_that_only_reads_outside_or_writes_inside_runs(self):
        for text in (f"print(open(r'{self.f}').read())\n",
                     f"t = open(r'{self.f}').read()\nopen(r'{self.p}', 'w').write(t)\n",
                     f"import shutil\nshutil.copy(r'{self.f}', r'{self.p}')\n"):      # copying in is the way
            with self.subTest(text):
                self.assertFalse(self.hit(f'python "{self.script(text)}"'))

    def test_direct_writes_are_blocked(self):
        f, out = self.f, self.out.as_posix()
        for cmd in (f"sed -i 's/a/b/' '{f}'", f"echo x > '{f}'", f"echo x >> {f}", f"echo x | tee '{f}'",
                    f"python -c \"open(r'{f}','w').write('x')\"",
                    f"python - <<'EOF'\nimport pathlib\npathlib.Path('{f}').write_text('x')\nEOF",
                    f"cat > '{f}' <<'EOF'\nx\nEOF", f"cp a.json '{f}'", f"touch '{f}'", f"truncate -s 0 '{f}'",
                    f"cd '{out}' && rm layout.json", f"cd '{out}' && echo x > layout.json"):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd))
        for cmd in (f"Set-Content -Path '{f}' -Value x", f"'x' | Out-File '{f}'", f"'x' > '{f}'",
                    f"Add-Content '{f}' x", f"New-Item -ItemType File -Force '{f}'", f"Clear-Content '{f}'",
                    f"[IO.File]::WriteAllText('{f}', 'x')", f"Copy-Item a.json -Destination '{f}'",
                    f"Get-Item '{f}' | Remove-Item", f"Rename-Item '{f}' b.json"):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd, "PowerShell"))

    def test_ordinary_words_raise_no_alarm(self):
        d, f, p = self.out.as_posix(), self.f, self.p
        for cmd in (f"grep -rn 'del ' '{d}'", f"grep -n \"move \" {f}", f"ls {d}; echo 'never move or del files'",
                    f"cat {f} | grep del", f"git -C '{d}' log --grep='move the file'",
                    f"python -c \"print('rm the row'); print(open(r'{f}').read())\"",
                    f"echo \"a -> b\" && cat '{f}'", f"cat '{f}' 2>&1 | head", f"cat '{f}' 2>/dev/null",
                    f"cat '{f}' > '{p}'", f"cp '{f}' '{p}'", f"sed 's/a/b/' '{f}'", f"rm '{p}'; ls '{d}'",
                    f"find '{d}' -name '*.json'", f"cat > '{p}' <<'EOF'\nrm the old row and move {f}\nEOF"):
            with self.subTest(cmd):
                self.assertFalse(self.hit(cmd))
        for cmd in (f"Get-ChildItem '{d}' | Select-Object Name  # del nothing", f"Select-String 'move ' '{f}'",
                    f"Write-Output 'rename, move, del'; Get-Content '{f}'", f"Copy-Item '{f}' '{p}'",
                    f"if (1 -gt 0) {{ Get-Content '{f}' }}"):
            with self.subTest(cmd):
                self.assertFalse(self.hit(cmd, "PowerShell"))

    def test_a_test_text_written_into_the_project_raises_no_alarm(self):
        """The false alarm this release met: a step that saves a test file whose text has the words and made-up
        folders, and changes nothing outside."""
        body = f"CASES = ['mv {self.f} .', 'rm -rf {self.out.as_posix()}', 'del C:/Reports/old.json']\n"
        cmd = (f"cat > tests/test_x.py <<'E'\n{body}E\npython tests/test_x.py 2>&1 | sort | "
               f"tee '{(self.tmp / 'before.txt').as_posix()}' | tail -90")
        self.assertFalse(self.hit(cmd))

    def test_real_moves_and_deletes_are_still_blocked(self):
        f, d = self.f, self.out.as_posix()
        for cmd in (f"mv '{f}' .", f"rm -rf '{d}'", f"ls && rm {f}", f"find '{d}' -delete",
                    f"find '{d}' -name x -exec rm {{}} \\;", f"ls '{f}' | xargs rm", f"sudo rm '{f}'",
                    f"cmd /c del \"{f}\"", f"robocopy '{d}' x /MOV", f"bash -c \"rm '{f}'\"",
                    f"powershell -Command \"Remove-Item '{f}'\""):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd))

    def test_a_change_in_a_folder_that_cant_be_told_is_blocked(self):
        # v1.13.21: after a cd it can't work out, the check judged a change as made in the project
        for cmd in ('cd "$NOT_SET_ANYWHERE" && rm layout.json', 'd=$(cat where.txt); cd "$d" && echo x > layout.json',
                    'for n in $(cat list.txt); do f=${n%%:*}; cd "$f" && echo x > ../log.txt; done',
                    'cd "$NOT_SET_ANYWHERE"; cd sub; rm layout.json'):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd))
        self.assertTrue(self.hit("Set-Location $notSet; Remove-Item layout.json", "PowerShell"))
        for cmd in ('cd "$NOT_SET_ANYWHERE" && ls', f"cd \"$NOT_SET_ANYWHERE\"; cd '{self.proj.as_posix()}' && rm a.json",
                    f"(cd \"$NOT_SET_ANYWHERE\" && ls) > '{self.p}'; rm a.json",
                    f"cd \"$NOT_SET_ANYWHERE\" && echo x > '{self.p}'"):
            with self.subTest(cmd):
                self.assertFalse(self.hit(cmd))

    UNKNOWN = (('rm "$NOT_SET_ANYWHERE"', "Bash"), ('echo x > "$NOT_SET_ANYWHERE"', "Bash"),
               ('rm "$NOT_SET_ANYWHERE/layout.json"', "Bash"), ('cp a.json "$NOT_SET_ANYWHERE"', "Bash"),
               ("sed -i s/a/b/ $(cat list.txt)", "Bash"), ("cat list.txt | xargs rm", "Bash"),
               ('for f in $(cat list.txt); do rm "$f"; done', "Bash"), ('while read f; do rm "$f"; done < list.txt', "Bash"),
               ('f=a.json; for f in $(cat list.txt); do rm "$f"; done', "Bash"),       # the name is given again
               ('f=a.json; read f; rm "$f"', "Bash"), ('A=sub; A=$(cat where.txt); rm "$A/x"', "Bash"),
               ('git -C "$NOT_SET_ANYWHERE" commit -m x', "Bash"), ('x=a.json; rm "${x^^}"', "Bash"),
               ('rm "sub/$NOT_SET_ANYWHERE/../../../other/layout.json"', "Bash"),
               ("python - \"$NOT_SET_ANYWHERE\" <<'E'\nimport sys\nopen(sys.argv[1], 'w').write('x')\nE", "Bash"),
               ("Remove-Item $notSet", "PowerShell"), ("'x' | Out-File $notSet", "PowerShell"),
               ("'x' > $notSet", "PowerShell"), ("[IO.File]::WriteAllText($notSet, 'x')", "PowerShell"),
               ("[IO.File]::WriteAllText(\"$notSet\\a.json\", 'x')", "PowerShell"),
               ("Get-Content list.txt | Remove-Item", "PowerShell"),
               ("Get-ChildItem . | ForEach-Object { Get-Content $_ } | Remove-Item", "PowerShell"),
               ("Get-ChildItem . | ForEach-Object { Remove-Item $other }", "PowerShell"))

    def test_an_unknown_path_in_the_command_itself_is_refused(self):
        for cmd, tool in self.UNKNOWN:
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd, tool))

    def test_the_message_says_to_write_the_path_out_in_full(self):
        def why(cmd):
            return self.U.blocked({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.proj)})
        for cmd in ('rm "$NOT_SET_ANYWHERE"', 'cd "$NOT_SET_ANYWHERE" && rm a.json'):
            self.assertRegex(why(cmd), r"(?i)write (the|every) path out in full")
        self.assertEqual(why(f"rm '{self.f}'"), self.U.MESSAGE)                 # a path outside: stop and ask, as before
        self.assertEqual(why(f"rm \"$NOT_SET_ANYWHERE\"; rm '{self.f}'"), self.U.MESSAGE)
        ev = {"tool_name": "Bash", "tool_input": {"command": 'rm "$NOT_SET_ANYWHERE"'}, "cwd": str(self.proj)}
        r = subprocess.run([sys.executable, str(KIT / "tools" / "hooks" / "agent_hook.py"), "model-folder"],
                           input=json.dumps(ev), capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertRegex(r.stderr, r"(?i)write every path out in full")

    def test_a_path_set_earlier_in_the_step_is_followed(self):
        p, o, t = self.proj.as_posix(), self.out.as_posix(), self.tmp.as_posix()
        same = (('F="%s/a.json"; rm "$F"', "Bash"), ('export D="%s"; echo x > "$D/a.json"', "Bash"),
                ('D="%s"; F="$D/a.json"; sed -i s/a/b/ "$F"', "Bash"), ('D="%s"; D+=/sub; rm "$D/x"', "Bash"),
                ('for f in "%s/a" "%s/b"; do rm "$f"; done', "Bash"),
                ('for n in a:1 b:2; do f=${n%%%%:*}; echo x > "%s/$f.log"; done', "Bash"),
                ('D="%s"; X=$(cp a.json "$D/b.json"); echo "$X"', "Bash"),
                ("python - \"%s/a.json\" <<'E'\nimport sys\nopen(sys.argv[1], 'w').write('x')\nE", "Bash"),
                ("$f = '%s/a.json'; [IO.File]::WriteAllText($f, 'x')", "PowerShell"),
                ("$d = '%s'; $f = \"$d/a.json\"; Remove-Item $f", "PowerShell"),
                ("$d = '%s'; [IO.File]::WriteAllText(\"$d/a.json\", 'x')", "PowerShell"),
                ("ls '%s/sub' | xargs rm", "Bash"), ("grep -rl old '%s/sub' | sort | xargs sed -i s/old/new/", "Bash"),
                ("Get-ChildItem '%s/sub' | Where-Object { $_.Name -like 'x*' } | Remove-Item", "PowerShell"),
                ("Get-ChildItem '%s/sub' | ForEach-Object { Remove-Item $_.FullName }", "PowerShell"))
        for cmd, tool in same:
            for where, bad in ((p, False), (t, False), (o, True)):
                c = cmd % ((where,) * len(re.findall(r"(?<!%)(?:%%)*%s", cmd)))
                with self.subTest(c):
                    self.assertEqual(self.hit(c, tool), bad)
        for cmd, tool in ((f"for f in a.json '{self.f}'; do rm \"$f\"; done", "Bash"),       # any one of them
                          (f"L='a.json {self.f}'; for f in $L; do rm \"$f\"; done", "Bash"),
                          (f"S='{self.f}'; s=a.json; rm \"$S\"", "Bash"),              # two names in bash
                          (f"L=a.json; L='{self.f}'; for f in $L; do rm \"$f\"; done", "Bash"),
                          (f"f=a.json; f='{self.f}'; rm \"$f\"", "Bash"), ("ls ../other | xargs rm", "Bash"),
                          (f"if true; then D='{o}'; fi; rm \"$D/layout.json\"", "Bash")):
            with self.subTest(cmd):
                self.assertTrue(self.hit(cmd, tool))
        for cmd, tool in (("T=$(mktemp -d); cp a.json \"$T/b.json\"", "Bash"), ('rm "part$NOT_SET_ANYWHERE.json"', "Bash"),
                          ("for i in 1 2 3; do echo $i > q$i.txt; done", "Bash"), ('echo "$NOT_SET_ANYWHERE"', "Bash"),
                          ("git ls-files docs | xargs sed -i s/a/b/", "Bash"),
                          ("L='a b c'; for f in $L; do echo x > $f.log & done; for f in $L; do cat $f.log; done", "Bash"), ("'x' > $null", "PowerShell"),
                          ("Get-Content a.json | Out-Null; $x = 1", "PowerShell"), ('cat "$NOT_SET_ANYWHERE" > a.json', "Bash")):
            with self.subTest(cmd):
                self.assertFalse(self.hit(cmd, tool))

    def test_the_kits_own_commands_run(self):
        d = self.out.as_posix()
        pbik = (KIT / "tools" / "pbik" / "pbik.py").as_posix()
        for cmd in (f"python '{pbik}' synth run '{self.f}' --layout '{self.f}'", f"python '{pbik}' status --root '{d}'",
                    f"cd '{KIT.as_posix()}' && python tools/pbik/pbik.py validate '{d}'"):
            with self.subTest(cmd):
                self.assertFalse(self.hit(cmd))

    def test_after_a_block_the_agent_stops_and_asks(self):
        self.assertRegex(self.U.MESSAGE, r"(?i)stop and ask")
        self.assertRegex(self.U.MESSAGE, r"(?i)never (try|retry)[^.]*another way")
        self.assertRegex((KIT / "CLAUDE.md").read_text(encoding="utf-8"), r"(?is)after any block[^.]*stop and ask")

    def test_the_hook_itself_blocks_it(self):
        s = self.script(f"open(r'{self.f}', 'a').write('x')\n")
        ev = {"tool_name": "Bash", "tool_input": {"command": f"python '{s}'"}, "cwd": str(self.proj)}
        r = subprocess.run([sys.executable, str(KIT / "tools" / "hooks" / "agent_hook.py"), "model-folder"],
                           input=json.dumps(ev), capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("stop and ask", r.stderr.lower())


# ---------------------------------------------------------------- 9. the renamer replaces decimals too
class RenamerDecimals(unittest.TestCase):
    def setUp(self):
        s = Script()
        s.table("Facts", [("Amount", "decimal", []), ("Rate", "double", [])],
                measures=[("Rated", "SUM ( Facts[Amount] ) * 0.4537 + 12.75"),
                          ("Banded", "COUNTROWS ( FILTER ( Facts, Facts[Rate] > 3.1416 && Facts[Rate] < 17.25 ) )"),
                          ("Less", "SUM ( Facts[Amount] ) - 0.0625"), ("Half", "SUM ( Facts[Amount] ) * 0.5"),
                          ("Whole", "SUM ( Facts[Amount] ) * 7 + 480.125"), ("Small", "SUM ( Facts[Amount] ) * 1.5E-3")])
        s.table("Rates", [("Rate Name", "string", []), ("Rate", "double", [])],
                source=_typed_in([["a", "2.718"], ["b", "-0.35"], ["c", "19.99"], ["d", "4"], ["e", "1234.56"]],
                                 ["Rate Name", "Rate"]))
        self.root, self.src, _, self.c = contract_of(s.text())
        self.text, self.names = TW.twin_of(self.c, str(self.src))
        self.got = TW.read_twin(self.text)["numbers"]

    MINE = (0.4537, 12.75, 3.1416, 17.25, 0.0625, 0.5, 480.125, 0.0015, 2.718, -0.35, 0.35, 19.99, 1234.56)

    def test_no_decimal_of_the_script_is_in_the_copy(self):
        self.assertEqual([x for x in self.MINE if x in self.got], [])
        for x in self.MINE:
            self.assertNotRegex(self.text, r"(?<![\d.])" + re.escape(str(abs(x))) + r"(?![\d])")

    def test_the_order_and_the_size_are_kept(self):
        n = lambda x: float(self.names.number(x))  # noqa: E731
        small = sorted(x for x in self.MINE if 0 < x <= 31)
        self.assertEqual(sorted(small, key=n), small)
        for x in small:
            self.assertEqual(int(n(x)), int(x))                      # a share stays a share
        self.assertIn(7.0, self.got)                                 # small whole numbers are structure, kept

    def test_the_check_finds_no_false_alarm(self):
        self.assertEqual(TW.verify(self.c, self.text, str(self.src)), {})

    def test_a_leaked_decimal_is_caught_wherever_it_is(self):
        for x in (0.4537, 3.1416, 0.0625):
            with self.subTest(x):
                leaked = self.text.replace(f" {self.names.number(x)}", f" {x}", 1)
                self.assertNotEqual(leaked, self.text)
                self.assertEqual(TW.verify(self.c, leaked, str(self.src)).get("number"), 1)

    def test_a_table_that_copies_whole_tables_keeps_no_column_name(self):
        s = Script()
        s.table("Tone List", [("Tone", "string", [])], source=_typed_in([["a"], ["b"]], ["Tone"]))
        s.table("Shade List", [("Shade", "string", [])], source=_typed_in([["c"], ["d"]], ["Shade"]))
        s.table("Pairs", [("Tone", "string", [], None, "Tone List[Tone]"), ("Shade", "string", [], None, "Shade List[Shade]")],
                calc="CROSSJOIN ( 'Tone List', 'Shade List' )")
        _, src, _, c = contract_of(s.text())
        text, _ = TW.twin_of(c, str(src))
        self.assertEqual(TW.verify(c, text, str(src)), {})

    def test_the_copy_still_builds(self):
        root, src, lp = folder_with(self.text)
        c, _ = S.contract(str(src), str(root), layout={}, notes=quiet)
        SP.build(c, str(src), today=TODAY)

    def test_a_neutral_decimal_is_never_one_of_the_scripts_own(self):
        s = Script()
        s.table("Facts", [("Amount", "decimal", [])], measures=[
            (f"M{k}", f"SUM ( Facts[Amount] ) * {k / 20}") for k in range(1, 20)])
        root, src, _, c = contract_of(s.text())
        text, _ = TW.twin_of(c, str(src))
        self.assertEqual(TW.verify(c, text, str(src)), {})
        self.assertEqual(len(TW.read_twin(text)["numbers"]), 19)


# ---------------------------------------------------------------- 10. with a layout, only what the report needs
class ReportSlice(unittest.TestCase):
    def tables(self, res, root, collect=False):
        base = root / SR.DIAGNOSTIC if collect else root
        files = {f.stem for f in (base / "Made Up.SemanticModel" / "definition" / "tables").glob("*.tmdl")}
        self.assertEqual(files, set(res["values"]))
        return files

    def test_a_layout_builds_only_its_slice_and_what_it_depends_on(self):
        text, lay = SH.two_reports()
        for collect in (False, True):
            with self.subTest(collect=collect):
                root, src, lp = folder_with(text, lay)
                res = run(root, src, lp, collect_all=collect)
                self.assertEqual(problems(res), [])              # the table it can't make isn't needed
                self.assertEqual(self.tables(res, root, collect), SH.USED)
                said = "\n".join(res["lines"])
                self.assertIn("Built only what the report needs: 4 of the model's 7 tables", said)
                self.assertEqual(res["summary"]["tables"], 4)
                log = json.loads((root / SR.LOG).read_text(encoding="utf-8"))
                self.assertEqual(log["tables"], {"built": 4, "inModel": 7, "only": "the report's"})

    def test_what_the_slice_holds(self):
        text, lay = SH.two_reports()
        root, src, lp = folder_with(text, lay)
        run(root, src, lp)
        t = {f.stem: f.read_text(encoding="utf-8") for f in (root / "Made Up.SemanticModel").rglob("tables/*.tmdl")}
        self.assertIn("Area Order", t["Area"])                   # the label's sort column
        self.assertNotIn("Area Note", t["Area"])                 # a column nothing needs
        self.assertNotIn("Spare", t["Orders"])                   # a measure nothing needs
        self.assertIn("Band Size", t["Orders"])                  # a column the DAX table reads
        self.assertIn("Summed", t["Order Summary"])              # a measure the shown measure reads
        c = S.read_json(S.specs(root) / "contract.json")         # the contract keeps the whole model
        self.assertEqual(len(c["tables"]), 7)

    def test_without_a_layout_the_whole_model_is_built_and_said(self):
        text, _ = SH.two_reports()
        root, src, lp = folder_with(text.replace("= entity", "= m"))
        res = run(root, src, None)
        self.assertEqual(problems(res), [])
        self.assertEqual(len(self.tables(res, root)), 7)
        self.assertIn("No layout given: built the whole model, 7 tables", "\n".join(res["lines"]))
        log = json.loads((root / SR.LOG).read_text(encoding="utf-8"))
        self.assertEqual(log["tables"], {"built": 7, "inModel": 7, "only": None})

    def test_without_a_layout_a_table_it_cant_make_still_stops(self):
        text, _ = SH.two_reports()
        root, src, lp = folder_with(text)
        self.assertEqual(run(root, src, None)["stopped"], "precheck")

    def test_date_questions_are_only_about_the_slice(self):
        s = Script()
        SH.add_visits(s)
        s.table("Other Days", [("Seen On", "dateTime", []), ("Part", "int64", []), ("Label", "string",
                                                                                     ["sortByColumn: Part"])])
        lay = _layout([("slicer", {"Values": ["Visits[Visit Band]"]}), ("cardVisual", {"Data": ["[Visit Rows]"]})])
        root, src, lp = folder_with(s.text(), lay)
        run(root, src, lp)
        c = S.read_json(S.specs(root) / "contract.json")
        self.assertEqual({r["table"] for r in SD.rows_of(c)}, {"Visits"})

    def test_a_year_from_a_date_brings_its_date(self):
        s = Script()
        s.table("Days", [("Day", "dateTime", []), ("Zed", "int64", []), ("Spare", "int64", [])],
                source='let Source = Sql.Database("db.example.invalid", "made_up"), '
                       'S0 = Table.AddColumn(Source, "Zed", each Date.Year([Day]), Int64.Type) in S0')
        root, src, lp = folder_with(s.text(), _layout([("slicer", {"Values": ["Days[Zed]"]})]))
        res = run(root, src, lp)
        self.assertEqual(problems(res), [])
        v = res["values"]["Days"]
        self.assertEqual(sorted(v), ["Day", "Zed"])
        self.assertEqual(v["Zed"], [d.year for d in v["Day"]])


# ---------------------------------------------------------------- acceptance: the shapes are in the large model
class AcceptanceModel(unittest.TestCase):
    def test_the_large_model_has_every_shape(self):
        ACC = _load("acceptance21", HERE / "synth_11315" / "acceptance.py")
        text, lay = ACC.large()
        for t in ("Choice List", "Depot List", "Depot Totals", "Depot Months", "Visits"):
            self.assertRegex(text, rf"(?m)^\t\t\ttable '?{re.escape(t)}'?$")
        self.assertEqual(lay["theme"], SH.THEME)
        self.assertEqual({v["page"] for v in lay["visuals"]} - set(lay["pages"]), set())
        used = json.dumps(lay["visuals"])
        for x in ("'Choice List'[Choice]", "[Depot Cost]", "Visits[Visit Band]"):
            self.assertIn(x, used)


if __name__ == "__main__":
    unittest.main()
