"""v1.13.22 tests: the report stage on what the work run met. Made-up shapes only.

    python tools/pbik/tests/test_v11322.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import datetime as dt, json, os, pathlib, re, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")                              # no Desktop window, ever

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(KIT / "tools" / "hooks"))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthpipe as SP, synthrun as SR, synthstop as ST, synthdates as SD  # noqa: E402
from pbikit import synthtwin as TW, synthreport as RP, kitmeasures as KM  # noqa: E402
from fixtures import Script, _layout  # noqa: E402
import importlib.util  # noqa: E402
sys.path.insert(0, str(HERE))
import test_live as TL  # noqa: E402  the go-live fixture (made-up model and report)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SH = _load("shapes22", HERE / "synth_11322" / "shapes.py")
SH21 = _load("shapes21b", HERE / "synth_11321" / "shapes.py")
TODAY = dt.date(2026, 12, 14)


def quiet(*a, **k):
    return None


def folder_with(text, lay=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11322_"))
    (root / "design" / "specs").mkdir(parents=True)
    src = root / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = None
    if lay is not None:
        lp = root / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
    return root, src, lp


def run(root, src, lp, **k):
    k.setdefault("approve", lambda r, o: True)
    k.setdefault("open_desktop", False)
    return SR.run(src, root, layout=lp, today=TODAY, out=quiet, **k)


def problems(res):
    return [ST._plain(p) for p in res["problems"]]


def where(res):
    return " | ".join(str(getattr(p, "where", None) or (p.get("where") if isinstance(p, dict) else "") or "")
                      for p in res["problems"])


def report_of(root, collect):
    return (root / SR.DIAGNOSTIC if collect else root) / "Made Up.Report"


def built_ids(rep):
    return {f.parent.name.split("_")[0] for f in (rep / "definition" / "pages").rglob("visual.json")}


def extensions(rep):
    f = rep / "definition" / "reportExtensions.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    return {m["name"]: dict(m, table=e["name"]) for e in d["entities"] for m in e["measures"]}


def page_doc(rep):
    return json.loads(next((rep / "definition" / "pages").rglob("page.json")).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1. report-level measures come over exactly
class ReportMeasures(unittest.TestCase):
    def check_exact(self, rep, measures):
        got = extensions(rep)
        self.assertEqual(set(got), set(measures))
        for nm, m in measures.items():
            for k in ("table", "expression", "formatString", "dataType"):
                if m.get(k):
                    self.assertEqual(got[nm][k], m[k], (nm, k))

    def test_measures_in_the_layout_are_copied_and_their_visuals_kept(self):
        for collect in (False, True):
            with self.subTest(collect=collect):
                root, src, lp = folder_with(SH.model(), SH.layout(broken=False))
                res = run(root, src, lp, collect_all=collect)
                self.assertEqual(problems(res), [])
                rep = report_of(root, collect)
                self.check_exact(rep, SH.REPORT_MEASURES)
                self.assertEqual(built_ids(rep), {v["id"] for v in SH.layout(broken=False)["visuals"]})
                self.assertIn("4 report-level measure(s) copied", "\n".join(res["lines"]))

    def test_measures_of_the_projects_own_report_are_copied(self):
        root, src, lp = folder_with(SH.model(), SH.layout(broken=False, in_layout=False))
        d = root / "Their Report.Report" / "definition"
        d.mkdir(parents=True)
        (d / "reportExtensions.json").write_text(json.dumps(SH.extensions_doc(SH.REPORT_MEASURES)), encoding="utf-8")
        res = run(root, src, lp, collect_all=True)
        self.assertEqual(problems(res), [])
        self.check_exact(report_of(root, True), SH.REPORT_MEASURES)

    def test_a_measure_without_a_type_gets_the_type_of_its_result(self):
        got = RP.extension_entry("Words", {"expression": "FORMAT ( [Sold Amount], \"0\" ) & \" x\"",
                                           "table": "Region"})
        self.assertEqual(got["dataType"], "Text")
        self.assertEqual(RP.extension_entry("N", {"expression": "[Sold Amount] * 2", "table": "Region"})["dataType"],
                         "Double")

    def test_a_measure_that_cant_be_evaluated_is_listed_by_name(self):
        lay = SH.layout(broken=False)
        lay["reportMeasures"].update(SH.UNREADABLE)
        lay["visuals"].append(SH._v("P1-V10", "cardVisual", {"Data": ["[Lost Share]"]}, 10, "P1"))
        for collect in (False, True):
            with self.subTest(collect=collect):
                root, src, lp = folder_with(SH.model(), lay)
                res = run(root, src, lp, collect_all=collect)
                kinds = [p["kind"] for p in problems(res)]
                self.assertIn(RP.NOT_EVALUATED, kinds)
                self.assertIn("Lost Share", where(res))
                names = (root / ST.NAMES_FILE).read_text(encoding="utf-8")
                self.assertIn("Lost Share", names)
                self.assertNotIn("Lost Share", "\n".join(ST.read(root)))        # name-free: it may go home
                rep = report_of(root, collect)
                self.check_exact(rep, SH.REPORT_MEASURES)                     # the others are copied all the same
                self.assertIn("P1-V05", built_ids(rep))
                self.assertNotIn("P1-V10", built_ids(rep))                    # its visual is listed, not built

    def test_an_unused_measure_reading_what_the_model_doesnt_have_is_still_listed(self):
        lay = SH.layout(broken=False)
        lay["reportMeasures"].update(SH.UNREADABLE)                     # no visual uses it
        root, src, lp = folder_with(SH.model(), lay)
        res = run(root, src, lp)
        self.assertEqual([p["kind"] for p in problems(res)], [RP.NOT_EVALUATED])
        self.assertIn("Lost Share", where(res))

    def test_an_unused_measure_on_tables_the_report_doesnt_need_is_said_not_a_stop(self):
        lay = SH.layout(broken=False)
        lay["reportMeasures"].update(SH.SPARE)                          # reads a model table outside the slice
        root, src, lp = folder_with(SH.model(), lay)
        res = run(root, src, lp)
        self.assertEqual(problems(res), [])
        said = "\n".join(res["lines"])
        self.assertIn("1 report-level measure(s) not copied: no visual uses them and they read tables this "
                      "report's made-up model doesn't need.", said)
        self.assertNotIn("Spare Count", said)
        self.check_exact(report_of(root, False), SH.REPORT_MEASURES)

    def test_what_a_measure_reads_is_found(self):
        c = {"tables": {"Region": {"columns": {"Region Key": {}, "Region Name": {}}, "measures": {}},
                        "Sales Facts": {"columns": {"Amount": {}}, "measures": {"Sold Amount": {}}}}}
        self.assertEqual(RP.missing(c, "DIVIDE ( [Sold Amount], COUNTROWS ( Region ) )"), [])
        self.assertEqual(RP.missing(c, "SUM ( 'Sales Facts'[Amount] ) + SUMX ( Region, [Region Key] )"), [])
        self.assertEqual(RP.missing(c, "COUNTROWS ( 'Not In Model' )"), ["'Not In Model'"])
        self.assertEqual(RP.missing(c, "[Gone Measure] + 1"), ["[Gone Measure]"])
        self.assertEqual(RP.missing(c, "SUM ( Region[Gone] )"), ["Region[Gone]"])
        self.assertEqual(RP.missing(c, "\"'Not In Model'\" & [Sold Amount]"), [])        # text is never a name
        self.assertEqual(RP.missing(c, "[Other] * 2", also={"Other"}), [])              # another report measure

    def test_desktop_evaluates_every_report_measure(self):
        asked = []

        def query(root, dax, timeout=None):
            asked.append(dax)
            if "Gap Share" in dax and "DEFINE" in dax:
                raise RuntimeError("ERROR made-up failure")
            if dax.startswith("DEFINE"):
                return [["#value"]]
            return [["1"] * 200]
        got = RP.evaluate(query, ".", {k: RP.extension_entry(k, v) for k, v in SH.REPORT_MEASURES.items()})
        self.assertEqual(got["failed"], ["Gap Share"])
        self.assertEqual(got["valued"], 3)
        self.assertTrue(any("DEFINE" in q and "MEASURE 'Sales Facts'[Amount Words] =" in q for q in asked))


# ---------------------------------------------------------------- 2-3. a left-out visual never sinks a page
class LeftOut(unittest.TestCase):
    def test_every_reference_to_a_left_out_visual_goes(self):
        lay = SH.layout(broken=True)
        new, removed = RP.leave_out(lay, {SH.BROKEN.replace("P9", "P1")})
        gone = "P1-V09"
        self.assertNotIn(gone, json.dumps(new))
        kinds = {r["kind"] for r in removed}
        self.assertEqual(kinds, {"interaction", "bookmark", "group"})
        self.assertEqual(sum(r["kind"] == "interaction" for r in removed), 6 + 1)    # 6 to it, 1 from it
        groups = [r for r in removed if r["kind"] == "group"]
        self.assertTrue(any("P1-V08" in r["what"] and "no members left" in r["what"] for r in groups))
        self.assertNotIn("P1-V08", {v["id"] for v in new["visuals"]})               # an empty group goes too
        self.assertIn("P1-V07", {v["id"] for v in new["visuals"]})
        self.assertEqual(lay, SH.layout(broken=True))                              # the person's layout untouched

    def test_a_reference_anywhere_else_goes_too(self):
        lay = SH.layout(broken=True)
        lay["pages"]["P2"] = {"displayName": "Detail", "drillthrough": {"fields": ["Region[Region Name]"],
                                                                         "from": ["P1-V09", "P1-V05"]}}
        lay["visuals"].append(SH._v("P1-V10", "actionButton", {}, 10, "P1", action={"type": "Bookmark",
                                                                                       "bookmark": "Focus broken"},
                                    tabAfter="P1-V09"))
        new, removed = RP.leave_out(lay, {"P1-V09"})
        self.assertNotIn("P1-V09", json.dumps(new))
        self.assertEqual(new["pages"]["P2"]["drillthrough"]["from"], ["P1-V05"])
        self.assertIn("drill-through", {r["kind"] for r in removed})

    def test_the_broken_visual_is_listed_and_the_rest_built(self):
        for collect in (False, True):
            with self.subTest(collect=collect):
                root, src, lp = folder_with(SH.model(), SH.layout(broken=True))
                before = lp.read_text(encoding="utf-8")
                res = run(root, src, lp, collect_all=collect)
                stages = {s: r for s, _, r in res["stages"]}
                self.assertNotEqual(stages["report"], "stopped")
                self.assertNotIn("skipped", stages["bind map"])                  # it went on
                rep = report_of(root, collect)
                self.assertEqual(built_ids(rep), {f"P1-V0{k}" for k in range(1, 8)})
                inter = page_doc(rep).get("visualInteractions") or []
                self.assertEqual(len(inter), 6 * 5)                              # every pair but the broken one's
                self.assertNotIn("P1-V09", json.dumps(inter))
                ps = problems(res)
                self.assertEqual([p["kind"] for p in ps], ["visual not built"])
                self.assertEqual(ps[0]["counts"], {"visuals": 1, "references removed": 10})
                self.assertIn("P1-V09", where(res))
                self.assertIn("removed", where(res))
                said = "\n".join(res["lines"])
                self.assertIn("1 visual(s) left out (listed); 10 reference(s) to them removed (7 interaction(s), "
                              "2 bookmark(s), 1 group(s)); the rest of each page was built.", said)
                mine = json.loads(lp.read_text(encoding="utf-8"))               # never taken out of the person's
                self.assertEqual({v["id"] for v in mine["visuals"]},             # own layout (a normal run snaps it
                                 {v["id"] for v in json.loads(before)["visuals"]})   # to the grid, as build does)
                self.assertEqual(mine["pages"], json.loads(before)["pages"])
                if not collect:
                    self.assertFalse(res["ok"])
                    self.assertIsNone(res.get("stopped"))
                    head = (root / "design" / "reviews" / "synth-stop.md").read_text(encoding="utf-8")
                    self.assertNotIn("stopped", head.splitlines()[0])            # nothing stopped: every stage ran
                    self.assertIn("every stage ran", head.splitlines()[0])


# ---------------------------------------------------------------- 4a. a count column summed on a card
class SummedCount(unittest.TestCase):
    def rows(self, binds):
        s = Script()
        SH21.add_visits(s)
        root, src, lp = folder_with(s.text())
        c, _ = S.contract(str(src), str(root), layout=_layout(binds), notes=quiet)
        return {r["column"] for r in SD.rows_of(c) if r["table"] == "Visits"}

    def test_a_count_column_summed_directly_is_never_offered(self):
        for agg in ("Sum", "Average", "Max", "Count"):
            with self.subTest(agg=agg):
                got = self.rows([("cardVisual", {"Data": [f"{agg}(Visits[Counter 1])", "[Visit Rows]"]})])
                self.assertNotIn("Counter 1", got)

    def test_shown_or_grouped_as_well_it_is_offered(self):
        got = self.rows([("cardVisual", {"Data": ["Sum(Visits[Counter 1])"]}),
                         ("tableEx", {"Values": ["Visits[Counter 1]", "[Visit Rows]"]})])
        self.assertIn("Counter 1", got)


# ---------------------------------------------------------------- 4b. a table the kit can't make is named
class UnsupportedNamed(unittest.TestCase):
    def test_the_precheck_names_the_table(self):
        text, lay = SH21.two_reports()
        lay["visuals"].append(dict(lay["visuals"][1], id="P1-V03", name="v3",
                                   bindings={"Values": ["'Odd Table'[Odd Name]"]}))
        for collect in (False, True):
            with self.subTest(collect=collect):
                root, src, lp = folder_with(text, lay)
                res = run(root, src, lp, collect_all=collect)
                self.assertIn("unsupported", [p["kind"] for p in problems(res)])
                self.assertIn("Odd Table", (root / ST.NAMES_FILE).read_text(encoding="utf-8"))
                self.assertNotIn("Odd Table", "\n".join(ST.read(root)))


# ---------------------------------------------------------------- 4c. a decimal without its leading zero
class LeadingDot(unittest.TestCase):
    def setUp(self):
        s = Script()
        s.table("Facts", [("Amount", "decimal", [])],
                measures=[("Quarter Of", "SUM ( Facts[Amount] ) * .25"), ("Tiny", "SUM ( Facts[Amount] ) + .0042")])
        root, self.src, _ = folder_with(s.text())
        self.c, _ = S.contract(str(self.src), str(root), layout={}, notes=quiet)
        self.text, self.names = TW.twin_of(self.c, str(self.src))

    def test_it_is_replaced_and_keeps_its_size(self):
        self.assertNotRegex(self.text, r"(?<![\d])\.25(?!\d)|0\.25(?!\d)|\.0042|0042")
        self.assertEqual(TW.verify(self.c, self.text, str(self.src)), {})
        self.assertEqual(int(float(self.names.number(0.25))), 0)
        self.assertEqual(int(float(self.names.number(0.0042))), 0)

    def test_a_leaked_one_is_caught(self):
        leaked = re.sub(r"\* [0-9.]+", "* .25", self.text, count=1)
        self.assertNotEqual(leaked, self.text)
        self.assertEqual(TW.verify(self.c, leaked, str(self.src)).get("number"), 1)


# ---------------------------------------------------------------- 4d. Desktop closed during the check (KF-20)
class DesktopClosed(unittest.TestCase):
    def setUp(self):
        text = SH.model()
        root, src, lp = folder_with(text)
        self.root = root
        c, _ = S.contract(str(src), str(root), layout={}, notes=quiet)
        self.c = c
        self.vals, self.plan = SP.build(c, str(src), today=TODAY)

    def closes_after(self, n):
        k = {"n": 0}

        def query(root, dax, timeout=None):
            k["n"] += 1
            if k["n"] > n:
                raise RuntimeError("ERROR no Power BI Desktop is running")
            return [[str(self.plan.rows.get(t, 0)) for t in self.c["tables"]]]
        return query

    def test_closed_during_the_measures_is_said_as_closed(self):
        with self.assertRaises(SR.DesktopClosed):
            SR.verify(self.closes_after(2), self.root, self.c, self.plan, {})

    def test_closed_before_the_tables_is_said_as_closed(self):
        with self.assertRaises(SR.DesktopClosed):
            SR.verify(self.closes_after(0), self.root, self.c, self.plan, {})

    def test_the_run_says_so(self):
        root, src, lp = folder_with(SH.model(), SH.layout(broken=False))

        class Fake:
            def open(self, base, pbip):
                return 5.0

            def probe(self, *a):
                return None

            def verify(self, *a):
                raise SR.DesktopClosed()
        with mock.patch("pbikit.synthrun.close_diagnostic", return_value=None):
            res = run(root, src, lp, open_desktop=True, desktop=Fake())
        ps = problems(res)
        self.assertEqual([p["kind"] for p in ps], ["Desktop closed during the check"])
        self.assertIn("running it again is enough", ps[0]["rule"])
        self.assertNotIn("measures fail", "\n".join(res["lines"]))


# ---------------------------------------------------------------- 5. project backup
class ProjectBackup(unittest.TestCase):
    def project(self):
        parent = pathlib.Path(tempfile.mkdtemp(prefix="pbik_backup_"))
        root = parent / "Team Report"
        for rel, body in (("design/specs/layout.json", "{}"), ("Model/model.tmdl", "x"), (".git/HEAD", "ref"),
                          ("Team Report.Report/definition/report.json", "{}")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(body, encoding="utf-8")
        return parent, root

    def files(self, root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def test_a_whole_copy_beside_it(self):
        from pbikit import projectinit as PI
        parent, root = self.project()
        before = self.files(root)
        dest = PI.backup(root, version="1.13.22", out=quiet)
        self.assertEqual(dest, parent / "Team Report-before-1.13.22")
        self.assertEqual(self.files(dest), before)
        self.assertEqual(self.files(root), before)                               # the project itself untouched

    def test_never_over_an_earlier_backup(self):
        from pbikit import projectinit as PI
        parent, root = self.project()
        first = PI.backup(root, version="1.13.22", out=quiet)
        (first / "note.txt").write_text("kept", encoding="utf-8")
        second = PI.backup(root, version="1.13.22", out=quiet)
        self.assertEqual(second, parent / "Team Report-before-1.13.22-2")
        self.assertEqual((first / "note.txt").read_text(encoding="utf-8"), "kept")

    def test_the_version_defaults_to_the_kits(self):
        from pbikit import projectinit as PI
        parent, root = self.project()
        dest = PI.backup(root, out=quiet)
        self.assertRegex(dest.name, r"^Team Report-before-\d+\.\d+\.\d+$")

    def test_from_the_command_line(self):
        parent, root = self.project()
        r = subprocess.run([sys.executable, str(HERE.parent / "pbik.py"), "project", "backup", "--root", str(root),
                            "--version", "1.13.22"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((parent / "Team Report-before-1.13.22" / "Model" / "model.tmdl").exists())
        self.assertIn("nothing was moved or deleted", r.stdout)

    def test_the_safety_check_allows_it(self):
        import guard_user_files as G
        parent, root = self.project()
        for cmd in ("pbik project backup", "pbik --report json project backup",
                    f"python {KIT / 'tools' / 'pbik' / 'pbik.py'} project backup"):
            with self.subTest(cmd=cmd):
                with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(root)}):
                    self.assertFalse(G.blocked({"tool_name": "Bash", "tool_input": {"command": cmd},
                                                "cwd": str(root)}))

    def test_the_kit_says_to_run_from_the_projects_own_folder(self):
        said = (KIT / "docs" / "guides" / "project-backup.md").read_text(encoding="utf-8")
        self.assertIn("a chat opened in the project's own folder", said)
        self.assertIn("pbik project backup", (KIT / "tools" / "pbik" / "README.md").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 6. kit-written measures (blind builds)
def blind_layout(*names):
    """A wireframe's layout: one card per measure name it asks for."""
    return _layout([("cardVisual", {"Data": [f"[{n}]"]}) for n in names])


class KitWritten(unittest.TestCase):
    def contract(self):
        root, src, lp = folder_with(SH.model())
        c, _ = S.contract(str(src), str(root), layout={}, notes=quiet)
        return c

    def test_an_exact_model_measure_is_used(self):
        got = KM.resolve(self.contract(), blind_layout("sold amount"))
        self.assertEqual(got["model"], {"sold amount": "Sold Amount"})
        self.assertEqual((got["ask"], got["write"], got["cannot"]), ([], {}, []))

    def test_a_near_match_is_asked_never_written(self):
        got = KM.resolve(self.contract(), blind_layout("Sold Amounts"))
        self.assertEqual([(a["wanted"], a["closest"]) for a in got["ask"]], [("Sold Amounts", "Sold Amount")])
        self.assertEqual(got["write"], {})

    def test_a_missing_one_becomes_a_marked_report_measure(self):
        got = KM.resolve(self.contract(), blind_layout("Total Target", "Average Amount", "Region Count Of Things"))
        w = got["write"]
        self.assertEqual(w["Total Target"]["expression"], "SUM ( 'Sales Facts'[Target] )")
        self.assertEqual(w["Average Amount"]["expression"], "AVERAGE ( 'Sales Facts'[Amount] )")
        for e in w.values():
            self.assertEqual(e["displayFolder"], KM.FOLDER)
            self.assertIn("Kit-written", e["description"])
            self.assertEqual(e["table"], "Sales Facts")
        self.assertEqual(w["Total Target"]["columns"], ["Sales Facts[Target]"])
        self.assertEqual(got["cannot"], ["Region Count Of Things"])           # no formula the kit can be sure of

    def test_a_formula_the_plan_gives_is_used_and_checked(self):
        lay = blind_layout("Target Gap")
        lay["kitMeasures"] = {"Target Gap": {"expression": "SUM ( 'Sales Facts'[Target] ) - [Sold Amount]"}}
        got = KM.resolve(self.contract(), lay)
        self.assertEqual(got["write"]["Target Gap"]["columns"], ["Sales Facts[Target]"])
        self.assertEqual(got["write"]["Target Gap"]["measures"], ["Sold Amount"])
        lay["kitMeasures"]["Target Gap"]["expression"] = "SUM ( 'Gone'[Target] )"
        self.assertEqual(KM.resolve(self.contract(), lay)["cannot"], ["Target Gap"])

    def window(self, lay, answer):
        """A blind build through `synth run`, the approval window answered by a stand-in person."""
        from pbikit import gates as GT
        root, src, lp = folder_with(SH.model(), lay)
        shown = []

        def dialog(title, text, code=False, details="", choices=None):
            shown.append({"text": text, "choices": choices or []})
            return "yes", answer(choices or [])
        res = run(root, src, lp, approve=lambda r, o: bool(GT.prepare("synth-approve", r)) and GT.run(
            "synth-approve", r, dialog=dialog, out=quiet) == "approved")             # as the real window flow
        return root, res, shown

    def test_the_window_asks_about_a_near_match_and_the_answer_is_used(self):
        lay = blind_layout("Sold Amounts", "Total Target")
        root, res, shown = self.window(lay, lambda ch: {r["field"]: "model" for r in ch
                                                         if r["field"].startswith("measure:")})
        row = next(r for r in shown[0]["choices"] if r["field"] == "measure:[Sold Amounts]")
        self.assertEqual(row["options"][0], ("model", "use the model's [Sold Amount]"))
        self.assertIn("Total Target = SUM ( 'Sales Facts'[Target] ) (uses Sales Facts[Target])", shown[0]["text"])
        self.assertIn("saved in the report only, never in the model", shown[0]["text"])
        self.assertEqual(problems(res), [])
        rep = report_of(root, False)
        ext = extensions(rep)
        self.assertEqual(set(ext), {"Total Target"})                          # the near match used the model's
        self.assertEqual(ext["Total Target"]["displayFolder"], KM.FOLDER)
        card = next((rep / "definition" / "pages").rglob("P1-V01_*/visual.json")).read_text(encoding="utf-8")
        self.assertIn('"Property": "Sold Amount"', card)
        self.assertNotIn("Sold Amounts", card)
        self.assertIn("Sold Amounts", S.read_json(lp_of(root))["visuals"][0]["bindings"]["Data"][0])   # theirs kept

    def test_a_near_match_answered_write_is_written_or_listed(self):
        lay = blind_layout("Sold Amounts")
        root, res, shown = self.window(lay, lambda ch: {r["field"]: "write" for r in ch
                                                         if r["field"].startswith("measure:")})
        got = KM.resolve(S.read_json(S.specs(root) / "contract.json"), lay, KM.answers(root))
        self.assertEqual(got["ask"], [])
        self.assertEqual(got["cannot"], ["Sold Amounts"])                     # listed: the plan must give a formula


def lp_of(root):
    return root / "design" / "specs" / "layout.json"


# ---------------------------------------------------------------- 7. before and after switching to production
class ProductionCheck(unittest.TestCase):
    def setUp(self):
        from pbikit import bind as BD
        self.BD = BD
        self.root, src, lp = folder_with(SH.model(), SH.layout(broken=False))
        res = run(self.root, src, lp)
        self.assertEqual(problems(res), [])
        self.rep = report_of(self.root, False)

    def production(self, text):
        f = self.root / "Reference" / "production.tmdl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        return f

    def test_every_reference_is_listed_with_its_kind_and_type(self):
        refs = self.BD.references(self.rep, self.root)
        got = {(r["kind"], r["table"], r["name"]): r.get("type") for r in refs}
        self.assertEqual(got[("column", "Region", "Region Name")], "string")
        self.assertEqual(got[("column", "Sales Facts", "Sale Day")], "dateTime")
        self.assertEqual(got[("measure", "Sales Facts", "Sold Amount")], "number")
        self.assertEqual(got[("report measure", "Sales Facts", "Amount Words")], "text")
        self.assertIn(("table", "Region", None), got)
        reads = {(r["table"], r["name"]) for r in refs if r["kind"] == "read by a report measure"}
        self.assertIn(("Sales Facts", "Sold Target"), reads)                   # what a report measure reads, too

    def test_the_same_model_is_clean(self):
        got = self.BD.production_check(self.rep, self.root, self.production(SH.model()))
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["source"], "the production model's definition you gave")
        self.assertEqual(got["missing"] + got["differ"], [])

    def test_a_renamed_measure_and_a_changed_type_are_named(self):
        text = SH.model().replace("Sold Target", "Target Sold").replace(
            "column 'Region Name'\n\t\t\t\t\tdataType: string", "column 'Region Name'\n\t\t\t\t\tdataType: int64")
        self.assertIn("Target Sold", text)
        got = self.BD.production_check(self.rep, self.root, self.production(text))
        self.assertFalse(got["ok"])
        self.assertTrue(any("Sold Target" in x for x in got["missing"]), got["missing"])
        self.assertTrue(any("Region Name" in x and "string" in x and "int64" in x for x in got["differ"]), got)

    def test_nothing_switches_until_it_is_clean(self):
        bad = self.production(SH.model().replace("Sold Target", "Target Sold"))
        self.BD.remember_production(self.root, bad)
        with mock.patch("pbikit.synth.approved", return_value=True), \
                mock.patch.object(self.BD, "map_approved", return_value=True):     # the older checks pass first
            probs = self.BD.ready(self.rep, self.root, desktop_open=lambda: False)
            self.assertTrue(any("production model" in p and "Sold Target" in p for p in probs), probs)
            with self.assertRaises(self.BD.BindError) as cm:
                self.BD.live(self.rep, "tester", "Team Space", "Sales Model", root=self.root, ask=lambda *a: True,
                             desktop_open=lambda: False, verify=lambda *a: [])
            self.assertIn("Sold Target", str(cm.exception))
            self.assertIsNone(self.BD.DC.bind_state(self.root))                  # nothing switched
            self.BD.remember_production(self.root, self.production(SH.model()))
            self.assertEqual([p for p in self.BD.ready(self.rep, self.root, desktop_open=lambda: False)
                              if "production model" in p], [])

    def test_without_a_fresh_definition_it_stops_and_asks_for_one(self):
        got = self.BD.production_check(self.rep, self.root)                     # nothing given, nothing remembered
        self.assertFalse(got["ok"])
        self.assertTrue(got["need"])
        said = self.BD.production_problem(got)
        self.assertTrue(said.startswith("Export the latest model script and drop it here"), said)
        with mock.patch("pbikit.synth.approved", return_value=True), \
                mock.patch.object(self.BD, "map_approved", return_value=True):
            probs = self.BD.ready(self.rep, self.root, desktop_open=lambda: False)
            self.assertTrue(any(p.startswith("Export the latest model script") for p in probs), probs)
            with self.assertRaises(self.BD.BindError) as cm:
                self.BD.live(self.rep, "tester", "Team Space", "Sales Model", root=self.root, ask=lambda *a: True,
                             desktop_open=lambda: False, verify=lambda *a: [])
            self.assertIn("Export the latest model script", str(cm.exception))
            self.assertIsNone(self.BD.DC.bind_state(self.root))                  # nothing switched

    def test_the_approved_description_only_when_the_window_warned(self):
        got = self.BD.production_check(self.rep, self.root, use_approved=True)
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["source"], "the approved model description (from the model script given at the start)")
        self.assertIn("may have changed", self.BD.APPROVED_WARNING)


class GoLiveWindowWarning(TL.LiveBase):
    """v1.13.22: without a fresh production definition the go-live window opens only on request, with a warning."""

    def setUp(self):
        super().setUp()
        from pbikit import bind as BD
        f = BD.state_dir(self.root) / BD.PRODUCTION_FILE
        if f.exists():
            f.unlink()                                                           # no fresh copy given

    def test_no_fresh_copy_opens_no_window(self):
        from pbikit import gates as GT
        with self.assertRaises(GT.GateError) as cm:
            GT.prepare("bind-live", self.root, from_="picked")
        self.assertIn("Export the latest model script and drop it here", str(cm.exception))

    def test_going_ahead_with_the_approved_description_is_warned_and_works(self):
        from pbikit import bind as BD, gates as GT
        doc = GT.prepare("bind-live", self.root, from_="picked", use_approved=True)
        self.assertIn(BD.APPROVED_WARNING, doc["summary"])
        self.assertTrue(doc["args"]["use_approved"])
        self.assertEqual(GT.run("bind-live", self.root, dialog=TL.YES, out=TL.QUIET), "approved")

    def test_a_fresh_copy_needs_no_warning(self):
        from pbikit import bind as BD, gates as GT
        import test_synth as TS
        BD.remember_production(self.root, TS.LIVE)
        doc = GT.prepare("bind-live", self.root, from_="picked")
        self.assertNotIn(BD.APPROVED_WARNING, doc["summary"])
        self.assertEqual(GT.run("bind-live", self.root, dialog=TL.YES, out=TL.QUIET), "approved")


class KeyVisuals(unittest.TestCase):
    def layout(self):
        lay = SH.layout(broken=False)
        lay["report"] = {"filters": [{"field": "Region[Region Name]", "values": ["North", "South"]}]}
        lay["pages"]["P1"]["filters"] = [{"field": "'Sales Facts'[Region Key]", "values": [1, 2]}]
        lay["visuals"][3]["filters"] = [{"field": "'Sales Facts'[Amount]", "type": "Range", "min": 5}]
        return lay

    def test_key_visuals_and_their_filters(self):
        from pbikit import knownnumber as KN
        got = KN.key_visuals(self.layout())
        self.assertEqual([k["visual"] for k in got], ["P1-V02", "P1-V03", "P1-V04"])   # cards and KPIs, in order
        k = got[1]                                                             # a model measure
        self.assertEqual(k["measure"], "[Sold Amount]")
        self.assertEqual(k["dax"], "CALCULATE ( [Sold Amount], TREATAS ( { \"North\", \"South\" }, "
                                   "Region[Region Name] ), TREATAS ( { 1, 2 }, 'Sales Facts'[Region Key] ) )")
        self.assertIn("Region Name is North or South", k["ask"])
        self.assertIn("the original report", k["ask"])
        self.assertTrue(got[0]["dax"].startswith("CALCULATE ( COUNTROWS ( Region ), TREATAS"))   # a report measure:
        self.assertFalse(got[2]["repeatable"])                                 # its own formula; a range filter:
        self.assertIn("compare it by hand", got[2]["ask"])                     # compared by hand

    def test_the_lock_allows_exactly_the_filtered_form(self):
        from pbikit import knownnumber as KN, dataclass_ as DC
        root, src, lp = folder_with(SH.model(), SH.layout(broken=False))
        run(root, src, lp)                                                     # a report with its own measures
        ks = KN.key_visuals(self.layout())
        with mock.patch.object(DC, "bind_state", return_value={"mode": "live"}):
            self.assertIsNone(DC.known_number_guard(root, ks[1]["dax"]))       # a model measure, filtered
            self.assertIsNone(DC.known_number_guard(root, ks[0]["dax"]))       # the report's own measure, as written
            for bad in ("EVALUATE Region", "CALCULATE ( [Sold Amount], Region )",
                        "CALCULATE ( [Sold Amount], TREATAS ( { [Other] }, Region[Region Name] ) )",
                        "CALCULATE ( COUNTROWS ( 'Sales Facts' ) )",           # not one of the report's measures
                        "CALCULATE ( [Sold Amount] ) ) UNION ( Region"):
                self.assertIsNotNone(DC.known_number_guard(root, bad), bad)

    def test_each_visual_compared_with_what_the_person_read(self):
        from pbikit import knownnumber as KN
        root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11322_kv_"))
        S.write_json(S.specs(root) / "layout.json", self.layout())
        live = {"P1-V02": 12.0, "P1-V03": 1000.0}
        shown = []

        def query(dax):
            return live["P1-V02" if "COUNTROWS ( Region )" in dax else "P1-V03"]
        with mock.patch.object(KN.DC_, "bind_state", return_value={"mode": "live"}):
            lines = KN.check_visuals(root, {"P1-V02": "12", "P1-V03": "1.2k", "P1-V04": "skip"}, query=query,
                                     window=shown.append, now="2026-12-14T12:00:00")
        said = "\n".join(lines)
        self.assertIn("P1-V02: matches", said)
        self.assertIn("P1-V03: about 17% off", said)
        self.assertIn("P1-V04: skipped", said)
        self.assertNotIn("1,000", said)                                        # values only in the person's window
        log = json.loads((root / "design" / "live-check.json").read_text(encoding="utf-8"))
        self.assertEqual(log["source"], "the original report's values on the same filters, entered by a person")
        self.assertEqual([v["verdict"] for v in log["visuals"]], ["matches", "about 17% off", "skipped"])
        self.assertNotIn("1000", json.dumps(log))


# ---------------------------------------------------------------- acceptance: the shapes are in the large model
class AcceptanceModel(unittest.TestCase):
    def test_the_large_model_has_the_report_measure_page(self):
        ACC = _load("acceptance22", HERE / "synth_11315" / "acceptance.py")
        text, lay = ACC.large()
        self.assertRegex(text, r"(?m)^\t\t\ttable 'Sales Facts'$")
        for k in SH.REPORT_MEASURES:
            self.assertIn(k, lay["reportMeasures"])
        page = lay["pages"]["P26"]
        self.assertTrue(page["interactions"])
        self.assertTrue(all(i["type"] == "NoFilter" for i in page["interactions"]))
        types = {v["type"] for v in lay["visuals"] if v["page"] == "P26"}
        self.assertTrue({"cardVisual", "kpi", "tableEx"} <= types)
        self.assertIn("P26-V09", {v["id"] for v in lay["visuals"]})                # the one that can't be built


if __name__ == "__main__":
    unittest.main()
