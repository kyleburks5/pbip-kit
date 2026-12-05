"""v1.13 pilot-minimum: setup framework, projects and routes, show-don't-ask, plain approvals and the known-number
check, self-help, history and updates. Each rule that matters is enforced in code and tested here."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))

from pbikit import layers as LY, setup as SU, updates as UP  # noqa: E402

DOCTOR = """PASS  Python                     3.10.1
PASS  pip                        21.2.4
WARN  jsonschema                 not installed
      fallback: python -m pip install --user jsonschema (pbik validate skips the schema checks)
FAIL  Git                        git is not on PATH
      ask IT: Git for Windows (git-scm.com or the Company Portal): the kit commits after each step
WARN  Desktop Bridge             no Desktop open with the bridge
      fallback: manual reload in the /build click list: File > Close without saving
PASS  Power BI Desktop           2.160.1151.0 (Store)
PASS  Kit folder                 C:\\kits\\pbip-kit
"""


class Env:
    def __init__(self, layer="none"):
        self.layer = layer

    def __enter__(self):
        self.home = pathlib.Path(tempfile.mkdtemp(prefix="pbik_home_"))
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_root_"))
        self.p = mock.patch.dict(os.environ, {"PBIK_HOME": str(self.home), "PBIK_LOCAL": str(self.home / "kit.local.json"),
                                              "PBIK_LAYER": self.layer})
        self.p.start()
        return self

    def __exit__(self, *a):
        self.p.stop()
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.root, ignore_errors=True)


class SetupFramework(unittest.TestCase):
    def test_doctor_lines_become_a_plain_checklist(self):
        items = {i.name: i for i in SU.from_doctor(SU.parse_doctor(DOCTOR))}
        self.assertEqual(items["Python"].status, SU.GREEN)
        self.assertEqual(items["Report file checker"].status, SU.YELLOW)
        self.assertEqual(items["Git (saves versions)"].status, SU.RED)
        for i in items.values():
            for word in ("python -m", "pbik ", ".ps1", "/build", "doctor"):
                self.assertNotIn(word, i.next, f"{i.name}: plain next step, no commands")
        self.assertTrue(all(i.next for i in items.values() if i.status != SU.GREEN), "one next step per non-green")

    def run_setup(self, e, **kw):
        lines = []
        code, items, q = SU.run(e.root, doctor=lambda: SU.parse_doctor(DOCTOR), desktop=False, build=False,
                                out=lines.append, **kw)
        return code, {i.name: i for i in items}, q, "\n".join(lines)

    def test_one_question_where_reports_go_then_none(self):
        with Env() as e:
            code, items, q, text = self.run_setup(e, check_only=True)
            self.assertIn("Where should I save your reports", q)
            self.assertIn("outside OneDrive", q)
            self.assertEqual(text.count("QUESTION:"), 1, "one question only")
            folder = e.root / "reports"
            code, items, q, text = self.run_setup(e, check_only=False, reports=str(folder),
                                                  runner=lambda *a, **k: (0, "ok"))
            self.assertIsNone(q)
            self.assertTrue(folder.is_dir())
            self.assertEqual(items["Where reports are saved"].status, SU.GREEN)
            bad = e.root / "OneDrive - Example Co" / "reports"
            self.assertEqual(SU.run(e.root, reports=str(bad), doctor=lambda: [], build=False, out=lambda x: None)[0], 2)

    def test_report_file_request_text_and_safe_rerun(self):
        with Env("example") as e:
            code, items, q, text = self.run_setup(e, check_only=True)
            self.assertEqual(code, 1, "a red item")
            rep = (e.root / ".pbik" / "setup-report.md").read_text(encoding="utf-8")
            self.assertIn("Git (saves versions)", rep)
            req = (e.root / ".pbik" / "it-request.md").read_text(encoding="utf-8")
            self.assertIn("Example Co.", req, "the layer's ticket text")
            self.assertIn("Git", req)
            again = self.run_setup(e, check_only=True)
            self.assertEqual(again[0], code)
            self.assertEqual(json.loads((e.root / ".pbik" / "setup-report.json").read_text(encoding="utf-8"))["summary"],
                             SU.summary_line(list(again[1].values())))

    def test_installs_without_admin_and_a_block_turns_red(self):
        with Env() as e:
            calls = []

            def runner(cmd, **kw):
                calls.append(cmd)
                return 1, "ERROR: ProxyError: Cannot connect to proxy (407 Proxy Authentication Required)"
            code, items, q, text = self.run_setup(e, runner=runner)
            pip = [c for c in calls if "pip" in c]
            self.assertTrue(pip and "--user" in pip[0], "Python packages for this user only")
            self.assertEqual(items["Report file checker"].status, SU.RED)
            self.assertIn("won't work around", items["Report file checker"].next)

    def test_build_test_makes_and_deletes_a_tiny_report(self):
        before = set(pathlib.Path(tempfile.gettempdir()).glob("pbik-setup-test-*"))
        ok, detail, opened = SU.build_test(KIT, desktop=False)
        self.assertTrue(ok, detail)
        self.assertEqual(set(pathlib.Path(tempfile.gettempdir()).glob("pbik-setup-test-*")), before, "deleted")


class UpdateCheck(unittest.TestCase):
    def test_newer_release_offered(self):
        out = "a\trefs/tags/v1.12.7\nb\trefs/tags/v1.13.0\nc\trefs/tags/v1.13.0^{}\nd\trefs/tags/pre-x\n"

        def runner(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, out, "")
        with Env() as e:
            LY.set_local("coreSource", "https://example.com/kit.git")
            with mock.patch.object(UP.CO, "is_source", return_value=False), \
                    mock.patch.object(UP, "current", return_value="1.12.7"):
                v, line = UP.check(KIT, runner=runner)
                self.assertEqual(v, "1.13.0")
                self.assertIn("update framework", line)
            with mock.patch.object(UP.CO, "is_source", return_value=False), \
                    mock.patch.object(UP, "current", return_value="1.13.0"):
                self.assertIsNone(UP.check(KIT, runner=runner)[0])
            with mock.patch.object(UP.CO, "is_source", return_value=False):
                fail = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 128, "", "fatal")   # noqa: E731
                self.assertIn("couldn't check", UP.check(KIT, runner=fail)[1])

    def test_never_mid_build(self):
        with Env() as e:
            (e.root / ".pbik").mkdir()
            (e.root / ".pbik" / "building").write_text("x", encoding="utf-8")
            lines = []
            with mock.patch.object(UP.CO, "is_source", return_value=False):
                self.assertEqual(UP.apply(e.root, out=lines.append), 1)
            self.assertIn("a build is running", lines[0])


from pbikit import projects as PJ, dataclass_ as DC, gates as GT  # noqa: E402


def proj(root, cls="internal", unknown=False):
    root = pathlib.Path(root)
    for d in ("design/specs", "Reference", "Model"):
        (root / d).mkdir(parents=True, exist_ok=True)
    doc = {"dataClass": cls, **({"classSource": "unknown"} if unknown else {})}
    (root / "design" / "specs" / "project.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def own_pbip(root, synthetic=False):
    (root / "Mine.pbip").write_text("{}", encoding="utf-8")
    sm = root / "Mine.SemanticModel"
    (sm / ".pbi").mkdir(parents=True)
    (sm / ".pbi" / "cache.abf").write_bytes(b"\0data")
    (sm / "definition").mkdir()
    (sm / "definition" / "model.tmdl").write_text("model Model\n", encoding="utf-8")


class ProjectsAndRoutes(unittest.TestCase):
    def test_new_project_in_the_projects_area(self):
        with Env() as e:
            with self.assertRaises(PJ.ProjectError):
                PJ.new("Sales", out=lambda x: None)          # setup's question first
            LY.set_local("reportsFolder", str(e.root / "reports"))
            p = PJ.new("Sales review", out=lambda x: None)
            self.assertEqual(p.parent, e.root / "reports")
            self.assertTrue((p / "Reference").is_dir() and (p / ".git").is_dir())
            self.assertIsNone(PJ.declared_class(p), "not known until someone says")
            self.assertEqual(DC.data_class(p), "restricted", "guarded as restricted meanwhile")
            self.assertEqual(PJ.find("sales REVIEW"), p)
            self.assertEqual(PJ.listing(), [p])

    def test_reference_safety(self):
        with Env() as e:
            p = proj(e.root)
            ref = p / "Reference"
            (ref / "wireframe.html").write_text("<html><body>Sales</body></html>", encoding="utf-8")
            self.assertEqual(PJ.scan(p), [])
            (ref / "rows.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            (ref / "notes.txt").write_text("\n".join(f"{i},North,{i * 7},2026-01-0{i % 9 + 1}" for i in range(30)),
                                           encoding="utf-8")
            (ref / "people.md").write_text("ann@example.com bob@example.com cy@example.com", encoding="utf-8")
            (ref / "Old.SemanticModel" / ".pbi").mkdir(parents=True)
            (ref / "Old.SemanticModel" / ".pbi" / "cache.abf").write_bytes(b"\0")
            found = dict(PJ.scan(p))
            self.assertEqual(found["Reference/rows.csv"], "a data file")
            self.assertIn("rows of data", found["Reference/notes.txt"])
            self.assertIn("email", found["Reference/people.md"])
            self.assertIn("data cache", found["Reference/Old.SemanticModel/.pbi"])
            self.assertNotIn("wireframe", " ".join(found))
            text = " ".join(PJ.scan_lines(p))
            for jargon in ("TMDL", "contract", "bind"):
                self.assertNotIn(jargon, text)

    def test_routes(self):
        with Env() as e:
            p = proj(e.root / "c")
            self.assertEqual(PJ.detect_route(p)["route"], "C")
            self.assertTrue(PJ.detect_route(p)["empty"], "the one question for an empty project")
            (p / "Model" / "Sales.tmdl").write_text("createOrReplace\n  database x\n", encoding="utf-8")
            self.assertEqual(PJ.detect_route(p)["route"], "B")
            a = proj(e.root / "a", "internal")
            own_pbip(a)
            r = PJ.detect_route(a)
            self.assertEqual((r["route"], r["privacy"]), ("A", False), "v1.13.10: internal is on the policy's list")
            self.assertIn("screenshots and checks on it are allowed", r["line"])
            for cls, unknown, why in (("restricted", False, "restricted data"), ("restricted", True, "isn't known")):
                x = proj(e.root / f"x{unknown}", cls, unknown)
                own_pbip(x)
                r = PJ.detect_route(x)
                self.assertEqual(r["route"], "B", "never real data")
                self.assertIn(why, r["line"])
            u = proj(e.root / "u", "restricted", unknown=True)
            own_pbip(u)
            self.assertEqual(PJ.detect_route(u)["route"], "B")
            DC.set_class(u, "public", ask=lambda prompt: "PUBLIC")       # someone states it (a window, in the app)
            self.assertEqual((PJ.declared_class(u), PJ.detect_route(u)["route"]), ("public", "A"))
            d = proj(e.root / "d")
            (d / "Reference" / "Old.Report" / "definition").mkdir(parents=True)
            (d / "Reference" / "Old.Report" / "definition.pbir").write_text("{}", encoding="utf-8")
            self.assertEqual(PJ.detect_route(d)["route"], "D")

    def test_privacy_mode_and_screenshot_policy_in_code(self):
        """v1.13.10 screenshot policy (core): public and internal real data may be screenshotted and checked;
        restricted and a class that isn't known may not. A layer's list replaces the core's."""
        live = lambda p: ((p / ".pbik" / "bind").mkdir(parents=True),  # noqa: E731
                          (p / ".pbik" / "bind" / "state.json").write_text(
                              json.dumps({"mode": "live", "model": "M"}), encoding="utf-8"))
        with Env() as e:
            self.assertEqual(PJ.real_data_classes(), ("public", "internal"))
            for cls in ("public", "internal"):
                a = proj(e.root / f"a-{cls}", cls)
                own_pbip(a)
                PJ.record_route(a, PJ.detect_route(a))
                self.assertFalse(PJ.privacy_mode(a))
                self.assertTrue(PJ.real_data(a), "route A is real data")
                for action in ("dax", "screenshot"):
                    self.assertIsNone(DC.guard(a, action), f"{cls} own data: {action} allowed")
                c = proj(e.root / f"c-{cls}", cls)
                self.assertIsNone(DC.guard(c, "screenshot"), "made-up data: yes")
                live(c)
                self.assertIsNone(DC.guard(c, "screenshot"), f"{cls} live data: screenshots allowed")
            r = proj(e.root / "r", "restricted")
            live(r)
            self.assertIsNotNone(DC.guard(r, "screenshot"), "restricted live data: never")
            self.assertIsNotNone(DC.guard(r, "dax"), "restricted live data: no queries either")
            u = proj(e.root / "u", "restricted", unknown=True)
            live(u)
            self.assertIsNotNone(DC.guard(u, "screenshot"), "a class that isn't known: never")
            with self.assertRaises(GT.GateError):
                GT.prepare("bind-live", u)                     # unknown never goes live
        with Env("example") as e:                              # the example layer allows public only
            self.assertEqual(PJ.real_data_classes(), ("public",))
            a = proj(e.root / "a", "internal")
            own_pbip(a)
            PJ.record_route(a, PJ.detect_route(a))
            for action in ("dax", "screenshot"):
                self.assertIn("privacy mode", DC.guard(a, action))
            with self.assertRaises(GT.GateError):
                GT.prepare("bind-live", a)                     # no windows on route A in privacy mode
            c = proj(e.root / "c", "public")
            live(c)
            self.assertIsNone(DC.guard(c, "screenshot"), "the layer allows public real data")


from pbikit import asks as AS, plan as PL  # noqa: E402


class ShowDontAsk(unittest.TestCase):
    def test_question_cap_in_code(self):
        with Env() as e:
            p = proj(e.root / "p")
            with self.assertRaises(AS.AskError):
                AS.ask(p, [("Which total?", "Revenue")], empty=False)     # nothing before the plan picture
            with self.assertRaises(AS.AskError):
                AS.ask(p, [("What's this report for?", "")], empty=True)  # every question needs a default
            lines = AS.ask(p, [("What's this report for?", "A monthly sales check")], empty=True)
            self.assertIn("if you're not sure: A monthly sales check", lines[0])
            with self.assertRaises(AS.AskError):
                AS.ask(p, [("What's this report for?", "x")], empty=True)  # only once
            (p / "design" / "plan").mkdir(parents=True)
            (p / "design" / "plan" / "page-1.png").write_bytes(b"x")       # the picture is out
            with self.assertRaises(AS.AskError):
                AS.ask(p, [("A?", "a"), ("B?", "b")])                      # past the cap of 2
            AS.ask(p, [("Which year?", "this year")])
            with self.assertRaises(AS.AskError):
                AS.ask(p, [("One more?", "no")])
            took = AS.best(p)
            self.assertEqual([q["answer"] for q in took], ["A monthly sales check", "this year"])

    def test_key_choices_box(self):
        layout = {"pages": {"P1": {"displayName": "Sales"}}, "visuals": [
            {"id": "P1-V01", "page": "P1", "type": "cardVisual", "name": "rev", "bindings": {"Data": ["[Revenue]"]},
             "container": {"title": "Revenue"}}]}
        kc = PL.key_choices(layout, {})
        self.assertTrue(kc[0]["choice"].startswith("Main number:"))
        kc = PL.key_choices(layout, {}, ["Main number: Revenue = sales excluding tax | Revenue with tax; Gross sales",
                                         "Months run January to December"])
        self.assertEqual(kc[0]["also"], ["Revenue with tax", "Gross sales"])
        self.assertIn("also available: Revenue with tax, Gross sales", PL.key_lines(kc)[0])
        with self.assertRaises(PL.PlanError):
            PL.key_choices(layout, {}, ["Months first", "Main number: x"])            # the main number first
        with self.assertRaises(PL.PlanError):
            PL.key_choices(layout, {}, ["Main number: a", "b", "c", "d"])            # at most 3
        text = PL.short_list(pathlib.Path(tempfile.gettempdir()), layout,
                             {"keyChoices": kc, "assumptions": ["Colours from the clean preset"]})
        self.assertLess(text.index("## Key choices"), text.index("Page Sales"), "the box comes first")
        self.assertIn("<details><summary>Other assumptions (1;", text)

    def test_context_and_repeated_corrections(self):
        with Env("example") as e:
            p = proj(e.root / "p")
            (p / "Example Orders.SemanticModel" / "definition" / "tables").mkdir(parents=True)
            (p / "Example Orders.SemanticModel" / "definition" / "tables" / "Orders.tmdl").write_text(
                "table Orders\n\t/// Every order placed, one row each\n\tcolumn Amount\n", encoding="utf-8")
            ctx = "\n".join(AS.context(p))
            self.assertIn("Model notes: Example Orders", ctx, "the layer's model notes are read first")
            self.assertIn("1 table, column or measure description", ctx)
            self.assertIsNone(AS.correction(p, "Revenue excludes tax", "Example Orders"))
            self.assertIn("model notes", AS.correction(p, "revenue excludes tax!", "Example Orders"))
            self.assertIsNone(AS.correction(p, "Revenue excludes tax", "Example Orders"), "offered once")
            doc = GT.prepare("model-notes", p, model="Example Orders", note="Revenue excludes tax")
            self.assertIn("Only the model's owner", doc["summary"])


from pbikit import knownnumber as KN  # noqa: E402


class PlainApprovals(unittest.TestCase):
    def test_window_in_plain_words(self):
        doc = {"summary": "Connect the report to Sales.", "details": "\n".join(f"name {i} is Name {i}" for i in range(6))}
        text = GT.window_text("bind-live", doc)
        for part in ("What happens", "What's safe", "Check these", "and 3 more (Show details)", "No (cancel) changes nothing"):
            self.assertIn(part, text)
        self.assertNotIn("name 4 is", text, "only what needs attention")
        for jargon in ("bind map", "TMDL", "contract"):
            self.assertNotIn(jargon, GT.window_text("synth-approve", {"summary": "x"}))

    def test_approver_from_the_sign_in_and_code_rule(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PBIK_APPROVER", None)
            who = GT.approver()
            self.assertTrue(who and "(" not in who, "a sign-in name, never typed")
        with Env() as e, mock.patch.object(GT, "screen_control_active", return_value=False):
            os.environ.pop("PBIK_GATE_CODE", None)
            self.assertFalse(GT.needs_code())
        with Env("example") as e, mock.patch.object(GT, "screen_control_active", return_value=False):
            os.environ.pop("PBIK_GATE_CODE", None)
            self.assertTrue(GT.needs_code(), "the layer asks for the code always")


class KnownNumber(unittest.TestCase):
    def live(self, root):
        (root / ".pbik" / "bind").mkdir(parents=True)
        (root / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "live", "model": "M"}), encoding="utf-8")

    def test_only_the_verdict_leaves_the_window(self):
        with Env() as e:
            p = proj(e.root / "p", "public")
            with self.assertRaises(KN.KnownError):
                KN.check(p, "1,200", "[Revenue]", query=lambda d: "1199")      # not live yet
            self.live(p)
            shown = []
            line = KN.check(p, "1.2m", "[Revenue]", query=lambda d: "1203456.78", window=shown.append)
            self.assertIn("matches", line)
            self.assertNotIn("1203456", line)
            self.assertNotIn("1,203,456", line)
            self.assertIn("1,203,456.78", shown[0], "the real value only in the window")
            log = (p / "design" / "live-check.json").read_text(encoding="utf-8")
            self.assertNotIn("1203456", log)
            self.assertNotIn("1200000", log, "the person's number isn't saved either")
            line = KN.check(p, "1000000", "[Revenue]", query=lambda d: "1203456", window=lambda t: None)
            self.assertIn("about 20% off", line)
            self.assertIn("Skipped", KN.check(p, "skip"))

    def test_numbers_people_type(self):
        for text, v in (("1,234", 1234), ("$1.5k", 1500), ("2.5M", 2.5e6), ("12%", 0.12), ("-40", -40)):
            self.assertAlmostEqual(KN.parse_number(text), v)


from pbikit import versioning as VS, selfhelp as SH  # noqa: E402


def mini_project(root):
    root = pathlib.Path(root)
    (root / "tools" / "pbik" / "pbikit").mkdir(parents=True)
    (root / "CLAUDE.md").write_text("# kit\n", encoding="utf-8")
    (root / ".gitignore").write_text(".pbik/\n", encoding="utf-8")
    proj(root, "public")
    (root / "design" / "status.json").write_text(json.dumps({"project": root.name, "done": ["start"]}),
                                                 encoding="utf-8")
    (root / "Sales.Report" / "definition").mkdir(parents=True)
    (root / "Sales.Report" / "definition" / "report.json").write_text('{"v": 1}', encoding="utf-8")
    for a in (["init", "-q"], ["config", "user.name", "Test"], ["config", "user.email", "t@example.com"],
              ["add", "-A"], ["commit", "-qm", "project start: Sales"]):
        subprocess.run(["git", *a], cwd=root, capture_output=True)
    return root


class SelfHelpAndHistory(unittest.TestCase):
    def test_versions_save_list_back_undo(self):
        with Env() as e:
            p = mini_project(e.root / "Sales")
            rf = p / "Sales.Report" / "definition" / "report.json"
            rf.write_text('{"v": 2}', encoding="utf-8")
            (p / "Sales.SemanticModel" / ".pbi").mkdir(parents=True)
            (p / "Sales.SemanticModel" / ".pbi" / "cache.abf").write_bytes(b"\0data")
            ok, left = VS.save(p, "after a build")
            self.assertTrue(ok)
            self.assertEqual(left, ["Sales.SemanticModel/.pbi/cache.abf"], "a data cache never goes in a version")
            self.assertNotIn("cache.abf", VS.git(p, "ls-files").stdout)
            self.assertTrue((p / "design" / "progress.md").exists(), "the progress file is saved with it")
            rf.write_text('{"v": 3}', encoding="utf-8")
            VS.save(p, "after a build")
            listing = VS.lines(p)
            self.assertTrue(listing[0].startswith("1. today "), listing)
            self.assertIn("after a build", listing[0])
            with self.assertRaises(VS.VersionError):
                VS.undo_build(p, desktop_open=lambda: True)          # Desktop first
            VS.undo_build(p, desktop_open=lambda: False)
            self.assertEqual(rf.read_text(encoding="utf-8"), '{"v": 2}')
            VS.back(p, len(VS.history(p)), desktop_open=lambda: False)   # the oldest: the project's start
            self.assertEqual(rf.read_text(encoding="utf-8"), '{"v": 1}')
            (p / ".pbik" / "bind").mkdir(parents=True)
            (p / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "live"}), encoding="utf-8")
            with self.assertRaises(VS.VersionError):
                VS.back(p, 1, desktop_open=lambda: False)           # live has its own way back

    def test_log_continue_and_what_went_wrong(self):
        with Env() as e:
            p = mini_project(e.root / "Sales")
            home = "C:" + chr(92) + "Users" + chr(92) + "someone"     # built here, so the kit stays clean
            SH.record(p, ["build", "Sales.Report"], 1, f"pbik: {home}{chr(92)}x failed for someone@example.com")
            SH.record(p, ["validate", "Sales.Report"], 0)
            rows = SH.read_log(p)
            self.assertEqual([r["command"] for r in rows], ["build Sales.Report", "validate Sales.Report"])
            self.assertNotIn("someone", rows[0]["problem"])
            self.assertIn("<path>", rows[0]["problem"])
            self.assertIn("next is", SH.continue_lines(p)[0])
            self.assertIn("Last problem", (p / "design" / "progress.md").read_text(encoding="utf-8"))
            self.assertIn("'build Sales.Report'", SH.went_wrong(p)[0])
            SH.record(p, ["bind", "live"], 1, "Access is denied (403) to the workspace")
            self.assertIn("missing access", " ".join(SH.went_wrong(p)), "can't be fixed here: the message to send")

    def test_fix_two_tries_then_a_problem_report(self):
        with Env() as e:
            p = mini_project(e.root / "Sales")
            LY.set_local("reportsFolder", str(e.root / "reports"))
            out = []
            fail = {"build": lambda: (False, "the build failed at Sales[Amount] for someone@example.com")}
            self.assertEqual(SH.fix(p, "build", actions=fail, out=out.append), 1)
            self.assertEqual(SH.fix(p, "build", actions=fail, out=out.append), 2)
            reports = list((e.root / "reports" / "Problem reports").glob("problem-report-*.md"))
            self.assertEqual(len(reports), 1)
            text = reports[0].read_text(encoding="utf-8")
            self.assertNotIn("someone@example.com", text)
            self.assertEqual(SH.fix(p, "build", actions=fail, out=out.append), 2, "no third try")
            ok = {"build": lambda: (True, "")}
            (p / ".pbik" / "attempts.json").unlink()
            self.assertEqual(SH.fix(p, "build", actions=ok, out=out.append), 0)
            self.assertIn("Fixed: the check is green", out[-1])

    def test_problem_report_place_dates_and_last_failure(self):
        """The report says where it really went, keeps its own dates, and always shows the last failure."""
        with Env() as e:
            p = mini_project(e.root / "Sales")
            SH.record(p, ["desktop", "screenshot"], 2, "pbik: no page named 12345 here")
            for _ in range(30):                                   # pushes the failure out of the recent 25
                SH.record(p, ["validate", "Sales.Report"], 0)
            SH.record(p, [], 0)
            f = SH.problem_report(p, kit=e.root / "nokit")
            self.assertIn("hidden .pbik folder", SH.report_place(f), "no reports folder: says so")
            text = f.read_text(encoding="utf-8")
            self.assertRegex(text.splitlines()[0], r"^# Problem report \(\d{8}-\d{4}\)$")
            self.assertRegex(text, r"\n- \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d: desktop screenshot -> exit 2: .*<number>")
            self.assertNotIn("12345", text, "numbers in the problem are still scrubbed")
            self.assertIn("(unnamed)", text)
            LY.set_local("reportsFolder", str(e.root / "reports"))
            self.assertIn("Problem reports folder", SH.report_place(SH.problem_report(p)))

    def test_health_check(self):
        with Env() as e:
            p = mini_project(e.root / "Sales")
            (p / "design" / "specs" / "layout.json").write_text(json.dumps({"visuals": [
                {"id": "P1-V01", "type": "cardVisual"}, {"id": "P1-V02", "type": "shape"}]}), encoding="utf-8")

            def runner(*a):
                if a[0] == "validate":
                    return 1, "error: P1-V03 slicer has no field\n1 error(s)"
                return 0, ""
            rows = {item: (ok, line) for ok, item, line in SH.health(p, runner=runner)}
            self.assertFalse(rows["Slicers"][0])
            self.assertEqual(rows["Blank visuals"], (False, "1 visual(s) show nothing"))
            self.assertTrue(rows["Base theme"][0])


from pbikit import guides as GU  # noqa: E402


class Guides(unittest.TestCase):
    def test_core_guides_plain_and_slots_filled_by_the_layer(self):
        for name in ("setup", "build"):
            with Env():
                text, pics = GU.render(name, KIT)
            self.assertNotIn("<!-- slot", text, "an unfilled slot is left out")
            for jargon in ("TMDL", "contract", "bind map", "pbik "):
                self.assertNotIn(jargon, text, f"{name}: no kit jargon")
            self.assertNotRegex(text, r"\s--[a-z]", f"{name}: no command flags")
            self.assertEqual(pics, [])
        with Env("example") as e:
            text, pics = GU.render("setup", KIT)
            self.assertIn("Example Co. service portal", text, "the layer's ticket text")
            self.assertIn("images/preview-features.svg", text)
            self.assertEqual([p.name for p in pics], ["preview-features.svg"])
            f = GU.write("build", KIT, dest=e.root / "Guides")
            self.assertTrue((e.root / "Guides" / "images" / "finished-page.svg").exists())
            self.assertIn("public", f.read_text(encoding="utf-8"), "the layer's screenshot policy")
        for phrase in ("set me up", "new project", "Key choices", "something's wrong", "report a problem",
                       "go back to", "one number you already know"):
            self.assertIn(phrase, (KIT / "docs" / "guides" / "build-guide.md").read_text(encoding="utf-8") +
                          (KIT / "docs" / "guides" / "setup-guide.md").read_text(encoding="utf-8"))


from pbikit import cardstyles as CS  # noqa: E402


class CustomCardStyle(unittest.TestCase):
    """v1.13.10: cardStyle "custom" writes the project's own SVG measure through the card path."""
    SVG = '"data:image/svg+xml;utf8,<svg xmlns=\'http://www.w3.org/2000/svg\'><rect fill=\'%23FFFFFF\'/></svg>"'

    def test_custom_expression_becomes_the_card_measure(self):
        v = {"id": "P1-V07", "type": "cardVisual", "x": 0, "y": 0, "w": 444, "h": 200,
             "container": {"altText": "Flights, July 2025, up 2% on July 2024"},
             "cardStyle": {"style": "custom", "expression": self.SVG}}
        out, measures, errors = CS.expand_layout({"visuals": [v]}, {"colors": {}}, {})
        self.assertEqual(errors, [])
        self.assertEqual(measures["img P1-V07"], self.SVG)
        self.assertEqual(out[0]["template"], "cardVisual.svg-kpi-card")
        self.assertEqual(out[0]["build"]["step"], 2)

    def test_custom_refuses_a_raw_hex_colour_or_no_svg(self):
        for expr in ('"data:image/svg+xml;utf8,<svg><rect fill=\'#FFFFFF\'/></svg>"', '"hello"', None):
            with self.assertRaises(CS.CardStyleError):
                CS.measure("custom", {"expression": expr}, {"colors": {}}, 100, 100)


class CardTextSizes(unittest.TestCase):
    """v1.13.11: card text on a 1920 x 1080 page: title 16, subtitle 13, value 34, A-vs-B 28, comparison 13, labels
    12 px; nothing under 12, and validate warns on a card image measure with smaller text."""
    SPEC = {"measure": "[Sales]", "compare": "[Sales PY]", "period": "'Calendar'[Month Start]", "category": "T[C]",
            "average": "[Avg]", "title": "Revenue", "subtitle": "USD | Jan-Dec"}

    def test_every_style_meets_the_minimums(self):
        from pbikit import cardstyles as CS
        tokens = {"colors": {}}
        for st in CS.STYLES:
            if st == "custom":
                continue
            d = CS.measure(st, self.SPEC, tokens, 446, 224)
            sizes = CS.svg_text_sizes(d)
            self.assertTrue(sizes, st)
            self.assertEqual(CS.small_text(d), [], f"{st}: text under {CS.TEXT_MIN_PX} px")
            self.assertIn(f"font-size='{CS.TEXT_PX['title']}'", d, st)
            self.assertIn(f"font-size='{CS.TEXT_PX['value']}'", d, st)

    def test_small_text_found(self):
        from pbikit import cardstyles as CS
        self.assertEqual(CS.small_text("<text font-size='9'>a</text><text font-size='13.5'>b</text>"
                                       "<text style='font-size:11px'>c</text>"), [9.0, 11.0])
        self.assertEqual(CS.small_text("<text font-size='12'>a</text>"), [])

    def test_validate_warns_on_a_small_card_image(self):
        from pbikit import validate as VA
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_cardtext_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        v = tmp / "pages" / "p1" / "visuals" / "P1-V01_card"
        v.mkdir(parents=True)
        img = {"image": [{"properties": {"imageUrl": {"expr": {"Measure": {"Expression": {"SourceRef": {
            "Schema": "extension", "Entity": "_M"}}, "Property": "img P1-V01"}}}}}]}
        (v / "visual.json").write_text(json.dumps({"visual": {"visualType": "cardVisual", "objects": img}}),
                                       encoding="utf-8")
        self.assertEqual(VA.card_image_measures(tmp), {"img P1-V01"})


class RadialClockStarter(unittest.TestCase):
    """v1.13.10: the radial-clock visual starter (`pbik visual new <name> --from radial-clock`)."""
    START = KIT / "tools" / "appvisuals" / "starters" / "radial-clock"

    def test_new_from_radial_clock(self):
        from pbikit import appvisual as AV
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_clock_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertIn("radial-clock", AV.starters())
        d = AV.new("hour-clock", project=tmp, start="radial-clock")
        for f in ("src/settings.ts", "src/visual.ts", "style/visual.less", "test/scenario.json", "test/faceoff.json",
                  "test/reducedmotion.json", "test/nodata.json", "test/data/day.json"):
            self.assertTrue((d / f).exists(), f)
        self.assertFalse((d / "test" / "fetchmore.json").exists(), "the template's unit-chart scenarios are dropped")
        self.assertFalse((d / "test" / "golden").exists(), "the starter's goldens stay in the kit")
        caps = json.loads((d / "capabilities.json").read_text(encoding="utf-8"))
        roles = {r["name"] for r in caps["dataRoles"]}
        self.assertLessEqual({"Hour", "HourLabel", "Departures", "Delay", "Departures2", "Delay2", "Tooltips"}, roles)
        self.assertIn("motion", caps["objects"])

    def test_starter_rows_are_made_up_and_goldens_neutral(self):
        rows = json.loads((self.START / "test" / "data" / "faceoff.json").read_text(encoding="utf-8"))
        self.assertEqual({r["Label"] for r in rows} | {r["Label2"] for r in rows}, {"AAA · Site A", "BBB · Site B"})
        for f in ("scenario", "faceoff", "reducedmotion", "nodata"):
            sc = json.loads((self.START / "test" / f"{f}.json").read_text(encoding="utf-8"))
            self.assertNotIn("theme", sc, f"{f}: goldens run on the harness's neutral theme")
            for s in sc["steps"]:
                if isinstance(s, dict) and s.get("golden"):
                    self.assertTrue((self.START / "test" / "golden" / f / f"{s['shot']}.png").exists(), s["shot"])


class HarnessScriptsParse(unittest.TestCase):
    """v1.13.10: a literal line break inside a string in run.mjs (v1.13.9) stopped every harness run; every harness
    script must at least parse."""
    def test_node_check(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("needs Node on PATH")
        for f in sorted((KIT / "tools" / "appvisuals" / "harness").glob("*.*js")):
            r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{f.name}: {r.stderr.strip()[:300]}")


if __name__ == "__main__":
    unittest.main()
