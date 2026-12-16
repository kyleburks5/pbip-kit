"""v1.13.1: the fixes from the v1.13.0 Desktop checklist (a brand-new user's walk through setup, the four routes,
history, self-help and the example layer). One test per finding that code can hold."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))
sys.path.insert(0, str(KIT / "design" / "scripts"))

from pbikit import (briefmodel as BM, dataclass_ as DC, desktop as D, fromreport as FR, layers as LY,  # noqa: E402
                    polish as PO, projectinit as PI, projects as PJ, projectsetup as PS, score as SC,
                    selfhelp as SH, setup as SU, start as SR, versioning as VS)


class Home:
    """A throwaway per-person home and kit.local.json, so nothing reaches the real ones."""
    def __enter__(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="pbik_home_"))
        self.p = mock.patch.dict(os.environ, {"PBIK_HOME": str(self.home),
                                              "PBIK_LOCAL": str(self.home / "kit.local.json"), "PBIK_LAYER": "none"})
        self.p.start()
        return self

    def __exit__(self, *a):
        self.p.stop()
        shutil.rmtree(self.home, ignore_errors=True)


class NewProjects(unittest.TestCase):
    """Findings 10, 27, 35, 42: what a new project holds, and its first data class."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v1131_"))
        with Home():
            cls.pub = PI.init("Public one", parent=cls.tmp, cls="public", out=lambda *a: None)
            cls.c = PI.init("Route C one", parent=cls.tmp, cls="internal", out=lambda *a: None)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_new_project_takes_the_class_it_was_asked_for(self):
        self.assertEqual(DC.read_project(self.pub)["dataClass"], "public", "not refused as 'lowering' (finding 27)")

    def test_lowering_later_still_needs_a_person(self):
        with self.assertRaises(DC.Refused):
            DC.set_class(self.c, "public", ask=None)

    def test_the_kit_sample_and_maintainer_notes_stay_in_the_kit(self):
        for rel in ("reference/desktop-nov-2026", "MERGE-NOTES.md", "docs/MERGE-NOTES.md",
                    "design/reviews/pbik-roadmap.md", "design/reviews/harvest-udf-kpi.md"):
            self.assertFalse((self.pub / rel).exists(), rel)
        self.assertEqual(PJ.scan(self.pub), [], "nothing in a new project's Reference folder is refused (finding 10)")

    def test_route_c_brief_and_model_in_one_step(self):
        root = self.c
        BM.save_brief(root, "Monthly sales by region, made-up data")
        self.assertEqual(PJ.detect_route(root)["route"], "C")
        check = SR.check(root)
        self.assertIn("Model: not needed", check[0], "route C asks for no model (finding 11)")
        self.assertNotIn("put the model", "\n".join(check))
        said = SR.say(SR.detect(root))
        self.assertNotIn("tell me what", said[-1], "the brief answers it: no question (finding 12)")
        lines = []
        BM.make(root, ["Sales: Order Date date, Region text, Amount number"],
                ["Sales: Total Sales = SUM ( Sales[Amount] )"], name="Monthly sales", out=lines.append)
        c = json.loads((root / "design" / "specs" / "contract.json").read_text(encoding="utf-8"))
        from pbikit import synth as S
        self.assertTrue(S.approved(c), "no model window on route C (finding 14)")
        self.assertIn("Month Start", c["tables"]["Date"]["columns"], "a month-start column for monthly trends")
        self.assertIn("Nothing real to approve", lines[0])
        self.assertIn("made-up model I made from your requirements", SR.check(root)[0])
        self.assertEqual(PS.report_name(root)[0], "Monthly sales by region", "named from the brief (finding 29)")
        SR.write_starters(root, ["[Total Sales]"], "Date[Date]", "Sales[Region]")
        lay = json.loads((root / "design/specs/starters/executive-summary.layout.json").read_text(encoding="utf-8"))
        cards = [v for v in lay["visuals"] if v["type"] == "cardVisual"]
        self.assertEqual(len(cards), 1, "only the KPI given gets a card (finding 18)")
        self.assertEqual(cards[0]["w"], SR.span_w(12))
        self.assertEqual(set(lay["retired"]) >= {"P1-V03", "P1-V04", "P1-V05"}, True)
        self.assertEqual(cards[0]["referenceLabels"]["labels"][0]["value"], "[Total Sales vs LY]", "finding 19")
        trend = next(v for v in lay["visuals"] if v["type"] == "lineChart")
        self.assertEqual(trend["bindings"]["Category"], ["Date[Month Start]"], "a trend by month (finding 24)")
        g = json.loads((root / "design/specs/generate.json").read_text(encoding="utf-8"))
        self.assertIn("SAMEPERIODLASTYEAR ( 'Date'[Date] )", g["plannedMeasures"]["Total Sales vs LY"]["expression"])

    def test_route_c_model_is_refused_on_other_routes(self):
        root = self.pub
        (root / "Model" / "x.SemanticModel").mkdir(parents=True, exist_ok=True)
        try:
            with self.assertRaises(BM.BriefError):
                BM.make(root, ["Sales: Amount number"])
        finally:
            shutil.rmtree(root / "Model" / "x.SemanticModel")


class Wording(unittest.TestCase):
    def test_unknown_class_route_line_is_one_plain_sentence(self):
        with mock.patch.object(PJ, "declared_class", return_value=None), \
                mock.patch.object(PJ, "own_pbip", return_value=pathlib.Path("Sales.pbip")), \
                mock.patch("pbikit.start.detect", return_value={"inputs": [], "requirements": []}):
            line = PJ.detect_route(tempfile.gettempdir())["line"]
        self.assertNotIn("Because", line)
        self.assertNotIn("published model", line, "the person's own project (finding 36)")
        self.assertIn("Tell me what kind of data it is", line)

    def test_score_says_how_unchecked_items_count(self):
        res = {n: (True, "") for n in range(1, 13)}
        res.update({13: (None, ""), 14: (None, ""), 15: (None, "")})
        self.assertIn("3 not checked yet, counted as not passed", SC.say(res)[0], "finding 41")

    def test_layer_summary_is_plain(self):
        said = " ".join(LY.plain_summary("example", KIT))
        for word in ("honestData", "d3tree", "harness", "generated", "screenshotGuard"):
            self.assertNotIn(word, said, "finding 61")
        self.assertIn("approval windows also ask for a short code", said)

    def test_master_kit_status_points_to_the_v113_way_in(self):
        from pbikit import status as ST
        lines = []
        with Home(), mock.patch.object(PS, "kind", return_value="master"):
            ST.show(KIT, out=lines.append)
        self.assertIn("set me up", lines[0], "finding 1")
        self.assertNotIn("copy this whole folder", " ".join(lines))

    def test_target_line_has_no_setting_name(self):
        items = {i.name: i for i in SU.from_doctor([("PASS", "Target Desktop", "targetDesktop 2.160.1151.0 (this "
                                                     "project's target: 2.160.1151.0, set by this machine)", "")])}
        self.assertEqual(items["Desktop version to build for"].detail,
                         "reports are built for Desktop 2.160.1151.0 (set on this laptop)", "finding 5")


class SetupDesktop(unittest.TestCase):
    """Findings 2, 3, 7, 9: the build test's Desktop window."""
    def fake(self, close_why, state=True):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_dt_"))
        stopped = []
        rec = {"pid": 42, **({"state": {"hasUnsavedChanges": False}} if state else {})}
        D_ = mock.Mock()
        D_.find_bridge.return_value = pathlib.Path("bridge.ps1")
        D_.desktop_pids.side_effect = [[], [42]]
        D_.open_report.return_value = (0, [])
        D_.record_file.return_value = tmp / "rec.json"
        (tmp / "rec.json").write_text(json.dumps(rec), encoding="utf-8")
        D_.close.return_value = close_why
        with mock.patch.object(SU.subprocess, "run", lambda *a, **k: stopped.append(a)):
            ok = SU.desktop_test(tmp, D=D_)
        D_.close.assert_called_once()
        shutil.rmtree(tmp, ignore_errors=True)
        return ok, stopped

    def test_the_window_the_kit_opened_is_closed_only_through_the_gate(self):
        """v1.13.23: one way to close a window, for setup's throwaway one too: refused, it stays open."""
        ok, stopped = self.fake("Desktop doesn't report its state")
        self.assertTrue(ok)
        self.assertEqual(stopped, [], "close refused: nothing else stops it")

    def test_no_state_means_not_answered(self):
        ok, _ = self.fake(None, state=False)
        self.assertFalse(ok, "green only when Desktop answered through the Bridge")

    def test_another_desktop_window_is_never_touched(self):
        D_ = mock.Mock()
        D_.find_bridge.return_value = pathlib.Path("b")
        D_.desktop_pids.return_value = [7]
        self.assertIsNone(SU.desktop_test(tempfile.gettempdir(), D=D_))
        D_.open_report.assert_not_called()

    def test_a_check_reuses_the_last_full_check(self):
        with Home() as h:
            root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_su_"))
            SU.write_report([SU.Item(SU.GREEN, "Desktop Bridge", "Desktop answered", group="desktop")], root)
            items = SU._from_last([SU.Item(SU.YELLOW, "Desktop Bridge", "no Desktop open", group="desktop")], root)
            self.assertEqual(items[0].status, SU.GREEN)
            self.assertIn("at the last full check", items[0].detail)
            self.assertIsNotNone(SU.last_report_anywhere(), "projects see the kit's setup (finding 56)")
            shutil.rmtree(root, ignore_errors=True)

    def test_a_cancelled_task_while_loading_is_not_ready(self):
        with mock.patch.object(D, "desktop_open", return_value=True):
            self.assertTrue(D._not_ready('{"code":-32800,"message":"the task was cancelled."}', False), "finding 22")
        with mock.patch.object(D, "desktop_open", return_value=False):
            self.assertFalse(D._not_ready("the task was cancelled.", False))

    def test_recalculation_only_on_the_made_up_model(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_calc_"))
        (tmp / "X.SemanticModel" / "definition").mkdir(parents=True)
        (tmp / "X.SemanticModel" / "definition" / "model.tmdl").write_text("model Model\n", encoding="utf-8")
        ran = []
        self.assertIsNone(D.calculate(tmp, tmp / "X.pbip", runner=ran.append, port=1), "never the person's model")
        self.assertEqual(ran, [])
        shutil.rmtree(tmp, ignore_errors=True)


class SelfHelp(unittest.TestCase):
    """Findings 46, 47, 51."""
    def log(self, rows):
        root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_sh_"))
        (root / SH.LOG).parent.mkdir(parents=True, exist_ok=True)
        (root / SH.LOG).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return root

    def test_a_failure_that_worked_next_time_is_not_the_problem(self):
        root = self.log([{"when": "2026-11-29T14:31:00", "command": "desktop screenshot", "exit": 2, "problem": "x"},
                         {"when": "2026-11-29T14:32:00", "command": "desktop screenshot", "exit": 0}])
        self.assertIsNone(SH.last_failure(root))
        self.assertIn("worked on the next try", SH.went_wrong(root)[0])
        shutil.rmtree(root, ignore_errors=True)

    def test_a_standing_failure_is_still_said(self):
        root = self.log([{"when": "2026-11-29T14:31:00", "command": "build x", "exit": 2, "problem": "broken"}])
        self.assertIn("broken", SH.went_wrong(root)[0])
        shutil.rmtree(root, ignore_errors=True)

    def test_a_project_reads_the_kits_setup_report(self):
        with Home():
            root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_dg_"))
            SU.write_report([SU.Item(SU.GREEN, "Python", "3.10")], root)
            empty = pathlib.Path(tempfile.mkdtemp(prefix="pbik_proj_"))
            with mock.patch.object(SH, "health", return_value=[]):
                area, lines, fix = SH.diagnose(empty, kit=empty)
            self.assertNotEqual(area, "setup", "the setup was checked at the kit: no false 'never checked'")
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(empty, ignore_errors=True)


class RouteD(unittest.TestCase):
    """Findings 40, 43: an existing report's IDs, titles, words and comparisons survive the reading."""
    def test_details_keep_what_polish_must_keep(self):
        L = lambda v: {"expr": {"Literal": {"Value": v}}}
        M = lambda p: {"expr": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": p}}}
        sel = {"metadata": "Sales.Total Sales", "id": "field-1"}
        v = {"visual": {"visualType": "cardVisual",
                        "visualContainerObjects": {"title": [{"properties": {"text": L("'Sales'")}}],
                                                   "general": [{"properties": {"altText": L("'Total sales'")}}]},
                        "objects": {"referenceLabel": [{"properties": {"value": M("Total Sales LY")}, "selector": sel}],
                                    "referenceLabelTitle": [{"properties": {"titleText": L("'last year'")},
                                                             "selector": sel}],
                                    "referenceLabelDetail": [{"properties": {"detailValue": M("Total Sales vs LY")},
                                                              "selector": sel}]}}}
        d = FR.details(v, "P1-V02_kpi-1")
        self.assertEqual((d["id"], d["name"]), ("P1-V02", "kpi-1"))
        self.assertEqual(d["container"], {"title": "Sales", "altText": "Total sales"})
        self.assertEqual(d["referenceLabels"]["labels"], [{"value": "[Total Sales LY]", "title": "last year",
                                                          "detail": "[Total Sales vs LY]"}])
        t = {"visual": {"objects": {"general": [{"properties": {"paragraphs": [{"textRuns": [
            {"value": "Monthly sales", "textStyle": {"fontFamily": "Segoe UI Semibold", "fontSize": "23pt"}}]}]}}]}}}
        self.assertEqual(FR.details(t, "P1-V01_title")["text"],
                         [{"runs": [{"text": "Monthly sales", "size": "title", "font": "semibold"}]}])

    def test_no_second_header_band(self):
        lay = {"pages": {"P1": {}}, "visuals": [
            {"id": "P1-V01", "page": "P1", "type": "shape", "x": 0, "y": 0, "w": 1920, "h": 104},
            {"id": "P1-V02", "page": "P1", "type": "textbox", "x": 32, "y": 24, "w": 900, "h": 56}]}
        PO.header_band(lay)
        self.assertEqual(len(lay["visuals"]), 2)


class SmallMultiples(unittest.TestCase):
    def test_small_charts_side_by_side_with_names(self):
        lay = {"pages": {"P1": {}}, "visuals": [{"id": "P1-V01", "page": "P1", "type": "lineChart", "x": 32, "y": 700,
                                                 "w": 1856, "h": 320, "bindings": {"Category": ["Date[Month Start]"],
                                                 "Y": ["[Total Sales]"], "Rows": ["Sales[Region]"]}}]}
        PO.polish(lay)
        props = lay["visuals"][0]["props"]
        self.assertEqual((props["smallMultiplesLayout.rowCount"], props["smallMultiplesLayout.columnCount"],
                          props["subheader.show"]), (1, 6, True), "finding 26 (as Desktop drew it, 2026-11-29)")


class Templates(unittest.TestCase):
    def test_bar_templates_carry_no_typed_colour_or_decimals(self):
        for f in [f for f in (KIT / "design" / "templates").glob("*Chart*.json")
                  if any(k in f.name.lower() for k in ("bar", "column"))]:
            o = (json.loads(f.read_text(encoding="utf-8")).get("visual") or {}).get("objects") or {}
            self.assertNotIn("dataPoint", o, f"{f.name}: the theme's colours (finding 32)")
            for lab in o.get("labels", []):
                prec = (((lab.get("properties", {}).get("labelPrecision") or {}).get("expr") or {}).get("Literal")
                        or {}).get("Value", "0L")
                self.assertEqual(prec, "0L", f"{f.name}: no forced decimals (finding 33)")

    def test_example_sums_look_like_totals(self):
        import example_values as EV
        self.assertGreater(EV.column_value("Sales[Amount]", "SUM"), 100_000, "finding 21")


class History(unittest.TestCase):
    def test_undoing_the_first_build_leaves_no_file_that_opens_nothing(self):
        root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_vs_"))
        try:
            for a in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "T"]):
                VS.git(root, *a)
            (root / "design").mkdir()
            (root / "design" / "status.json").write_text("{}", encoding="utf-8")
            VS.git(root, "add", "-A")
            VS.git(root, "commit", "-qm", "Saved: the project was made (2026-11-29 14:24)")
            (root / "R.Report" / "definition").mkdir(parents=True)
            (root / "R.Report" / "definition" / "report.json").write_text("{}", encoding="utf-8")
            (root / "R.pbip").write_text("{}", encoding="utf-8")
            VS.git(root, "add", "-A")
            VS.git(root, "commit", "-qm", "Saved: after a build (2026-11-29 14:31)")
            with mock.patch.object(VS, "is_project_repo", return_value=True), \
                    mock.patch.object(VS, "save", return_value=(True, [])):
                VS.undo_build(root, desktop_open=lambda: False)
            self.assertFalse((root / "R.pbip").exists(), "finding 45")
            self.assertFalse(VS.has_report(root))
        finally:
            shutil.rmtree(root, ignore_errors=True)


class LayerTicket(unittest.TestCase):
    def test_the_layers_ticket_text_carries_the_blocked_items(self):
        with Home(), mock.patch.dict(os.environ, {"PBIK_LAYER": "example"}):
            text = SU.request_text([SU.Item(SU.RED, "Git (saves versions)", "blocked by policy")], KIT)
        self.assertIn("Example Co.", text, "finding 62: the layer's own words")
        self.assertIn("- Git (saves versions): blocked by policy", text)


class Misc(unittest.TestCase):
    def test_a_report_named_without_its_folder_suffix(self):
        from pbikit import report as RP
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_rp_"))
        (tmp / "Sales.Report" / "definition").mkdir(parents=True)
        self.assertEqual(RP.Report(tmp / "Sales").path.name, "Sales.Report", "finding 25")
        shutil.rmtree(tmp, ignore_errors=True)

    def test_vscode_built_in_copilot_counts(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_vsc_"))
        (tmp / "bin").mkdir()
        (tmp / "abc123" / "resources" / "app" / "extensions" / "copilot").mkdir(parents=True)
        self.assertTrue(SU._builtin_copilot(str(tmp / "bin" / "code.cmd")), "finding 60")
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
