"""v1.13.23: the last answer is the report's own, right before anything is written, closed or reloaded (pbikit/deskgate.py).

    python tools/pbik/tests/test_deskgate_timing.py

Two and three Desktop windows, one of them slow (up to the gate's two minutes), and somebody editing while it is waited for:
on every path nothing is lost, nothing is written, and the person is told before, not after. Made-up windows and a made-up
clock (test_deskgate.Base, test_v11323.Window); the files and the commands are real.
"""
import json, os, pathlib, subprocess, sys, tempfile, unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import test_deskgate as G  # noqa: E402  its tests run in their own suite: only its project and its helpers are used here
from pbikit import deskgate as DG, desktop as D, reviewloop as RL, setup as SU, updates as UP, versioning as VS  # noqa: E402

PATHS = {"build": None, "review": None, "synth run": None, "theme": None, "reload": None, "close": None,
         "new measure": ["measure", "ext", "add", "{rep}", "Zed", "--expression", "1"],
         "new table": ["model", "table", "add", "{model}", "--name", "Extra", "--column", "A:int64", "--expression",
                       'DATATABLE ( "A", INTEGER, { { 1 } } )']}


class Slow(G.Base):
    """The windows answer on a made-up clock; `on[n]` happens while the n-th slow answer is waited for."""

    def setUp(self):
        super().setUp()
        self.now, self.takes, self.waits, self.on, self.asks, self.at_ask, self.order = [1000.0], {}, 0, {}, 0, {}, []
        now = self.now

        class Clock:
            monotonic = staticmethod(lambda: now[0])
            sleep = staticmethod(lambda s: now.__setitem__(0, now[0] + s))
        real = self.w.run

        def run(action, *a, pid=None, timeout=None, **k):
            who = pid or self.w.pid
            if action == "state":
                self.order.append(who)
                self.asks += 1
                self.at_ask.pop(self.asks, lambda: None)()
            t = self.takes.get(who, 0)
            if t and action == "state":
                self.waits += 1
                self.on.pop(self.waits, lambda: None)()
                now[0] += min(t, timeout or t)
                if timeout is not None and t > timeout:
                    raise SystemExit(1)
            return real(action, *a, pid=pid, **k)
        for obj, name, new in ((DG, "time", Clock), (D, "run", run)):
            m = mock.patch.object(obj, name, new)
            m.start()
            self.addCleanup(m.stop)

    def another(self, pid=900, edited=True, takes=0):
        """Somebody else's report: its edits are nobody's business here."""
        self.w.others[pid] = {"currentFilePath": f"C:/Other/{pid}.pbip", "hasUnsavedChanges": edited}
        self.takes[pid] = takes

    def sibling(self, pid=901, how="pbir", edited=False, takes=0):
        """Another report on this report's model, opened through its .pbip or its definition.pbir."""
        d = self.root / "Two.Report"
        with DG.paused():
            d.mkdir(exist_ok=True)
            (d / "definition.pbir").write_text(json.dumps({"version": "4.0", "datasetReference": {"byPath": {"path": f"../{self.report.stem}.SemanticModel"}}}), encoding="utf-8")
            (self.root / "Two.pbip").write_text(json.dumps({"artifacts": [{"report": {"path": "Two.Report"}}]}), encoding="utf-8")
        self.w.others[pid] = {"currentFilePath": str(d / "definition.pbir" if how == "pbir" else self.root / "Two.pbip"), "hasUnsavedChanges": edited}
        self.takes[pid] = takes

    def do(self, how):
        args = PATHS.get(how)
        return super().do(how) if args is None else self.pbik(*({"{rep}": self.report.name, "{model}": f"{self.report.stem}.SemanticModel"}.get(x, x) for x in args))

    def stopped(self, how, before):
        if how == "new table":                           # it doesn't run at all with Desktop open: its check is the second line
            with mock.patch("pbikit.desktop.desktop_open", lambda: False):
                return super().stopped(how, before)
        return super().stopped(how, before)

    def again(self):
        self.w.new_command()
        self.w.did.clear()
        self.w.person(False)
        self.waits, self.asks = 0, 0
        self.on.clear()
        self.order.clear()


class EditWhileAnotherWindowIsSlow(Slow):
    def test_two_windows(self):
        """The blocker: this report answered "nothing unsaved", and was edited while the other window was waited for."""
        self.mine(dirty=False)
        before = self.files()
        for takes in (20, 60, 110):
            self.another(takes=takes)
            for how in PATHS:
                with self.subTest(how, takes=takes):
                    self.again()
                    self.on[1] = self.w.person
                    self.stopped(how, before)
                    self.assertGreaterEqual(self.waits, 1, "the other window was waited for")
                    self.assertEqual(self.order[-1], self.w.pid, "the report's own window was asked last")

    def test_three_windows(self):
        """One is slow, one is another report on the same model."""
        self.mine(dirty=False)
        self.another(takes=45)
        self.sibling()
        before = self.files()
        for how in PATHS:
            with self.subTest(how):
                self.again()
                self.on[1] = self.w.person
                self.stopped(how, before)

    def test_three_windows_and_the_edit_is_in_the_other_report_on_the_model(self):
        for kind in ("pbir", "pbip"):
            self.mine(dirty=False)
            self.another(takes=45)
            self.sibling(how=kind)
            before = self.files()
            for how in PATHS:
                with self.subTest(how, opened=kind):
                    self.again()
                    self.w.others[901]["hasUnsavedChanges"] = False
                    self.on[1] = lambda: self.w.others[901].update(hasUnsavedChanges=True)
                    self.stopped(how, before)
            self.w.others.clear()
            self.w.pid = None
            self.w.new_command()

    def test_the_edit_at_every_wait(self):
        """Not only at the first one: an edit made while any later answer is waited for is never lost, and always said."""
        self.mine(dirty=False)
        for how in ("close", "reload", "theme", "synth run"):
            n = 0
            while True:
                n += 1
                with self.subTest(how, wait=n):
                    self.w.others.clear()
                    self.w.pid = None
                    self.again()
                    self.mine(dirty=False)
                    self.another(takes=20)
                    self.again()
                    self.on[n] = self.w.person
                    code, text = self.do(how)
                    if self.on:                          # there were fewer waits than that
                        break
                    self.assertEqual(self.w.lost, [], how)
                    self.assertTrue(code and G.PLAIN in text or D.OTHER in text, (how, code, text[-400:]))
            self.assertGreater(n, 1, how)

    def test_too_slow_to_be_sure(self):
        """Two windows count and one needs a minute for each answer: there is never a moment at which both just said "clean"."""
        self.mine(dirty=False)
        self.sibling(takes=70)
        before = self.files()
        for how in ("build", "theme", "close"):
            with self.subTest(how):
                self.again()
                t = self.now[0]
                self.takes[self.w.pid] = 0
                with mock.patch.object(DG, "FRESH", -1.0):
                    self.assertIn(DG.NO_ANSWER, self.stopped(how, before))
                self.assertLessEqual(self.now[0] - t, DG.LIMIT + 5)

    def test_a_window_that_needs_the_whole_two_minutes(self):
        self.mine(dirty=False)
        self.another(takes=500)
        before = self.files()
        for how in PATHS:
            with self.subTest(how):
                self.again()
                t = self.now[0]
                self.on[1] = self.w.person
                self.stopped(how, before)
                self.assertLessEqual(self.now[0] - t, DG.LIMIT + 5)

    def test_the_kit_goes_on_when_nobody_edits(self):
        self.mine(dirty=False)
        self.another(takes=20)
        for how in ("theme", "new measure", "close"):
            with self.subTest(how):
                self.again()
                code, text = self.do(how)
                self.assertEqual((code, self.w.lost), (0, []), text)

    def test_a_window_opened_while_another_is_waited_for(self):
        self.mine(dirty=False)
        self.another(takes=40)
        before = self.files()
        self.again()
        self.on[1] = lambda: self.w.others.update({902: {"currentFilePath": str(self.report.with_suffix(".pbip")), "hasUnsavedChanges": True}})
        self.stopped("theme", before)


class RightBeforeEveryWrite(Slow):
    """No time during which an answer is trusted: an edit made between any two writes stops the next one, and what the step had
    changed by then is put back byte for byte."""

    def every(self, how, most=400):
        self.mine(dirty=False)
        before, n, hit, notes = self.files(), 0, 0, lambda: {p: p.read_bytes() for p in (self.root / "design/specs").glob("*.json")}
        was = notes()
        while n < most:
            n += 1
            self.again()
            self.at_ask = {n: self.w.person}
            with mock.patch.object(RL, "run", lambda *a, **k: {"lines": [], "stop": None}):
                code, text = self.do(how)
            if self.at_ask:
                break
            with self.subTest(how, ask=n):
                self.assertEqual((code, self.w.lost, self.files()), (4, [], before), text[-600:])
                self.assertTrue(text.strip().endswith(G.SAY), text[-300:])
                self.assertEqual(notes(), was, "the kit's own notes fit the files")
                hit += 1
        return hit

    def test_a_theme_change(self):
        with DG.paused():                                # so there is something to change
            for f in (self.report / "StaticResources").rglob("*.json"):
                f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertGreater(self.every("theme"), 3)

    def test_new_measures(self):
        self.assertGreater(self.every("new measure"), 2)

    def test_a_build(self):
        with DG.paused():
            pages = sorted((self.report / "definition/pages").rglob("visual.json"))
            for f in pages[::3]:
                d = json.loads(f.read_text(encoding="utf-8"))
                d["position"]["x"] += 7
                f.write_text(json.dumps(d, indent=2), encoding="utf-8")
            G.shutil.rmtree(pages[1].parent)             # one to make again, folder and all
        self.assertGreater(self.every("build"), 6)

    def test_a_save_in_the_middle(self):
        """The person saves while the kit writes: Desktop's files are never overwritten, the kit's own go back."""
        f, g = self.report / "definition/report.json", self.report / "definition/version.json"
        self.mine(dirty=False)
        was = g.read_bytes()
        with self.assertRaises(DG.Stop) as e, DG.whole(self.report):
            g.write_text("{}", encoding="utf-8")
            self.w.saves()
            saved = f.read_bytes()
            f.write_text("{}", encoding="utf-8")
        self.assertEqual((f.read_bytes(), g.read_bytes(), e.exception.said), (saved, was, DG.SAVED))
        self.assertTrue(DG.is_stop(DG.SAVED))
        with self.assertRaises(DG.Stop), DG.whole(self.report):      # the save comes after the last write
            g.write_text("{}", encoding="utf-8")
            with DG.paused():
                f.write_bytes(saved + b"\n")
        self.assertEqual((f.read_bytes(), g.read_bytes()), (saved + b"\n", was))

    def test_everything_goes_back(self):
        """New files and folders, removed ones, moved ones."""
        self.mine(dirty=False)
        rep, before = self.report, self.files()
        page = next((rep / "definition/pages").glob("*/visuals/*"))
        folders = sorted(str(x) for x in self.root.rglob("*") if x.is_dir())
        with self.assertRaises(DG.Stop) as e, DG.whole(rep):
            (rep / "a/b").mkdir(parents=True)
            (rep / "a/b/c.json").write_text("{}", encoding="utf-8")
            (rep / "definition/report.json").write_text("{}", encoding="utf-8")
            (rep / "definition/report.json").write_text("{ }", encoding="utf-8")
            G.shutil.rmtree(page)
            (rep / "definition/pages").rename(rep / "definition/elsewhere")
            G.shutil.copytree(rep / "definition/elsewhere", rep / "copy")
            os.replace(rep / "definition/version.json", rep / "definition/v.json")
            self.w.person()
            (rep / "definition/v.json").unlink()
        self.assertTrue(e.exception.put_back)
        self.assertEqual(self.files(), before)
        self.assertEqual(sorted(str(x) for x in self.root.rglob("*") if x.is_dir()), folders)

    def test_an_error_that_isnt_the_gate_changes_nothing_here(self):
        self.mine(dirty=False)
        with self.assertRaises(KeyError), DG.whole(self.report):
            (self.report / "definition/version.json").write_text("{}", encoding="utf-8")
            raise KeyError("x")
        self.assertEqual((self.report / "definition/version.json").read_text(encoding="utf-8"), "{}")
        self.assertIsNone(DG._whole[0])

    def test_an_earlier_version_comes_back_whole_or_not_at_all(self):
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *a], cwd=self.root,   # noqa: E731
                                        capture_output=True, text=True, check=True)
        git("init", "-q")
        git("config", "core.autocrlf", "false")
        git("add", "-A")
        git("commit", "-qm", "one")
        f = self.report / "definition/report.json"
        with DG.paused():
            f.write_bytes(f.read_bytes() + b"\n")
            (self.report / "new.json").write_text("{}", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "two")
        sha = git("rev-parse", "HEAD~1").stdout.strip()
        self.mine(dirty=False)
        before, n, stops = self.files(), 0, 0
        while True:
            n += 1 + n // 3                              # 1, 2, 3, 5, 7, 10, 14 ... of the about hundred questions
            self.again()
            self.at_ask = {n: self.w.person}
            try:
                with mock.patch.object(VS, "save", lambda *a: ([], [])):
                    VS._restore(self.root, sha, "x")
            except DG.Stop:
                self.assertEqual(self.files(), before, n)
                stops += 1
                continue
            self.assertTrue(self.at_ask, "an edit that was there when it was asked about always stops it")
            break
        self.assertGreater(stops, 5)
        self.assertNotEqual(self.files(), before)


class RightBeforeEveryClose(Slow):
    def test_an_edit_at_every_question_before_the_close(self):
        """Every time Desktop is asked anything on the way to a close, a reload or an earlier run's window being closed."""
        for how in ("close", "reload", "synth run"):
            n = 0
            while n < 60:
                n += 1
                self.w.others.clear()
                self.w.pid = None
                self.again()
                self.mine(dirty=False)
                self.again()
                if how != "synth run":
                    self.another(takes=1)
                self.at_ask = {n: self.w.person}
                before, did = self.files(), []
                with mock.patch.object(self.w, "_ends", lambda x, real=self.w._ends: (did.append(x), real(x))):
                    code, text = self.do(how)
                if self.at_ask or did:                   # asked less often, or the window was closed before the edit could come
                    break
                with self.subTest(how, ask=n):
                    self.assertEqual((self.w.lost, self.files()), ([], before), text[-500:])
                    self.assertTrue(code == 4 and text.strip().endswith(G.SAY), (code, text[-300:]))
            self.assertGreater(n, 1, how)

    def test_the_closing_command_asks_desktop_itself_first(self):
        """PowerShell takes a second to start: what it runs looks at Desktop once more, and refuses."""
        ran = []
        with mock.patch.object(D.subprocess, "run", lambda cmd, **k: (ran.append(cmd), subprocess.CompletedProcess(cmd, 4))[1]):
            D_stop = G.STOP
            self.assertIs(D_stop(5001), False)
            D._OWN.add(5001)
            D_stop(5001)
        self.assertRegex(ran[0][-1], r"pbi-bridge\.ps1' state -ProcessId 5001 .*hasUnsavedChanges -eq \$false.*\{ Stop-Process -Id 5001 \} else \{ exit 4 \}")
        self.assertEqual(ran[1][-1], "Stop-Process -Id 5001", "its own marks say unsaved anyway")
        self.mine(dirty=False)
        with mock.patch.object(D, "stop_window", lambda pid: (self.w.person(), False)[1]):
            code, text = self.do("close")
        self.assertEqual((code, text.strip(), self.w.lost, self.w.pid is None), (4, G.SAY, [], False))

    def test_an_earlier_runs_window_is_closed_before_anything_is_written(self):
        self.mine(dirty=False)
        before, at = self.files(), []
        real = self.w._ends
        with mock.patch.object(self.w, "_ends", lambda how: (at.append((how, self.files() == before)), real(how))):
            code, text = self.do("synth run")
        self.assertEqual(code, 0, text[-800:])
        self.assertEqual(at[0], ("close", True))

    def test_somebody_elses_window_with_the_report_stops_a_run_before_it_writes(self):
        self.w.pid = 77
        before = self.files()
        code, text = self.do("synth run")
        self.assertEqual((code == 0, self.files(), self.w.did), (False, before, ["said"] if "said" in self.w.did else []))
        self.assertIn(D.OTHER, text)

    def test_setups_own_window(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-gate-setup-"))
        self.addCleanup(self.clear, tmp)
        (tmp / "Setup test.Report/definition").mkdir(parents=True)
        (tmp / "Setup test.pbip").write_text("{}", encoding="utf-8")
        real = self.w.start

        def start(pbip):                                 # a second window is opened while the test runs, and it is slow
            real(pbip)
            self.another(takes=30)
        self.w.root, self.w.pid = tmp, None
        self.on[1] = self.w.person
        with mock.patch.object(D, "start_desktop", start), mock.patch.object(D, "settled_open", lambda *a, **k: True), mock.patch.object(D, "wait_ready", lambda *a: True):
            SU.desktop_test(tmp)
        self.assertFalse(self.on, "it was waited for")
        self.assertEqual((self.w.lost, self.w.pid is None, "close" in self.w.did), ([], False, False))

    def test_the_update_asks_again_after_the_download(self):
        from pbikit import core as CO
        self.another(takes=20, edited=False)
        self.another(pid=903, edited=False)
        self.on[1] = lambda: self.w.others[903].update(hasUnsavedChanges=True)
        self.assertEqual(UP.busy(self.root), "Power BI Desktop has unsaved changes", "edited while the other one was waited for")
        self.w.others[903]["hasUnsavedChanges"] = False
        wrote, said = [], []
        with mock.patch.object(CO, "is_source", lambda r: False), mock.patch.object(UP, "check", lambda *a: ("9.9.9", "")), \
                mock.patch.object(UP, "source", lambda r: "x"), mock.patch.object(UP, "whats_new", lambda *a: []), \
                mock.patch.object(UP, "tag_fingerprint", lambda *a: None), \
                mock.patch.object(CO, "read_release", lambda z: (self.w.others[903].update(hasUnsavedChanges=True), ({"version": "9.9.9"}, {"a.txt": b"x"}))[1]), \
                mock.patch.object(CO, "read_manifest", lambda r: {"version": "1.0.0", "files": {}}), mock.patch.object(CO, "drift", lambda *a: {}), \
                mock.patch.object(CO, "drift_lines", lambda d: []), mock.patch.object(CO, "backup", lambda root, *a: root / "old.zip"), \
                mock.patch("pbikit.projectsetup.is_kit", lambda r: True), mock.patch("pbikit.projectsetup.kind", lambda r: "kit"), \
                mock.patch.object(CO, "_remove", lambda *a: wrote.append(a)):
            code = UP.apply(self.root, out=said.append, runner=lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""), setup_after=False)
        self.assertEqual((code, wrote, (self.root / "a.txt").exists()), (1, [], False), said)
        self.assertIn("nothing changed: Power BI Desktop has unsaved changes", said[-1])


class SharedModel(Slow):
    def test_a_report_opened_through_its_definition_file(self):
        self.sibling()
        for f in ("Two.Report/definition.pbir", "Two.Report/definition/report.json", "Two.pbip"):
            self.assertIs(DG.shows({"currentFilePath": str(self.root / f)}, self.report), True, f)
        with DG.paused():
            pbir = self.root / "Two.Report/definition.pbir"
            pbir.write_text(json.dumps({"datasetReference": {"byPath": {"path": "../Other.SemanticModel"}}}), encoding="utf-8")
            self.assertIs(DG.shows({"currentFilePath": str(pbir)}, self.report), False, "another model")
            pbir.write_text(json.dumps({"datasetReference": {"byConnection": {"connectionString": "x"}}}), encoding="utf-8")
            self.assertIs(DG.shows({"currentFilePath": str(pbir)}, self.report), False, "a published model")
            pbir.write_text("{", encoding="utf-8")
            self.assertIsNone(DG.shows({"currentFilePath": str(pbir)}, self.report), "it can't be read: not taken for another one")

    def test_a_model_with_another_name(self):
        """Both reports sit on "Shared.SemanticModel", and the one being built doesn't carry its name."""
        with DG.paused():
            for n in (self.report.name, "Two.Report"):
                (self.root / n).mkdir(exist_ok=True)
                (self.root / n / "definition.pbir").write_text(json.dumps({"version": "4.0", "datasetReference": {"byPath": {"path": "../Shared.SemanticModel"}}}), encoding="utf-8")
        self.assertIs(DG.shows({"currentFilePath": str(self.root / "Two.Report/definition.pbir")}, self.report), True)

    def test_edits_there_stop_every_path(self):
        self.mine(dirty=False)
        self.sibling(edited=True)
        before = self.files()
        for how in PATHS:
            with self.subTest(how):
                self.again()
                self.stopped(how, before)


class OtherNames(Slow):
    def test_a_write_through_another_name_of_the_folder(self):
        """A linked folder, or Windows' own short names: still this report."""
        self.mine()
        link = self.root.parent / (self.root.name + "-link")
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.report)], capture_output=True)
        if r.returncode:
            self.skipTest("no linked folders here")
        self.addCleanup(subprocess.run, ["cmd", "/c", "rmdir", str(link)], capture_output=True)      # the link only
        before = self.files()
        self.assertRaises(DG.Stop, (link / "definition/report.json").write_text, "{}")
        self.assertEqual(self.files(), before)


class TheSummary(Slow):
    """Edits in the window the kit opened itself can't be told from its own mark: so it says so, again, at the end."""

    def test_the_warning_is_repeated_and_nothing_more_is_claimed(self):
        for how in ("build", "review", "synth run"):
            with self.subTest(how):
                self.w.pid, self.w.others = None, {}
                self.again()
                code, text = self.do(how)
                self.assertEqual(code, 0, text[-600:])
                self.assertIn("open", self.w.did)
                said = text.index("What this build did:")
                self.assertIn(DG.HANDS_OFF, text[:said], "before the window opens")
                self.assertIn(DG.REMINDER, text[said:], "and in the summary")
                self.assertNotIn("nothing is left unsaved", text)

    def test_no_unsaved_changes_only_when_the_last_look_saw_it(self):
        """Somebody edits in the window the kit opened fresh at the end, right before the summary is put together."""
        self.w.pid = None
        self.again()
        code, text = self.do("build")
        self.assertIn("no unsaved changes", text, "seen so by the last question")
        asks = self.asks
        for n in range(asks, 0, -1):
            self.w.pid = None
            self.again()
            self.at_ask = {n: self.w.person}
            code, text = self.do("build")
            if self.w.dirty:
                self.assertNotIn("no unsaved changes", text, n)
                self.assertTrue(code == 4 and text.strip().endswith(G.SAY), (n, code, text[-500:]))
                break
            if asks - n > 3:
                break
        self.assertTrue(self.w.dirty, "the edit came last")

    def test_a_run_that_opens_nothing_repeats_nothing(self):
        code, text = self.do("theme")
        self.assertEqual(code, 0, text)
        self.assertNotIn(DG.HANDS_OFF, text)


class FastRoute(unittest.TestCase):
    """Before every single write the windows are asked straight through their pipe; anything unclear there means the full check."""

    def setUp(self):
        self.f = r"C:\p\X.pbip"
        self.said = {"currentFilePath": self.f, "hasUnsavedChanges": False}
        self.pids = {5}
        DG._known["k"] = {"pids": {5}, "others": set(), "here": [(5, self.f)]}
        for name, new in (("_fast_pids", lambda: self.pids), ("_pipe_state", lambda pid: self.said)):
            m = mock.patch.object(DG, name, new)
            m.start()
            self.addCleanup(m.stop)
        self.addCleanup(DG.new_run)

    def test_only_a_clear_no_goes_on(self):
        self.assertTrue(DG._quick("k"))
        for said in (None, {}, dict(self.said, hasUnsavedChanges=True), dict(self.said, hasUnsavedChanges=None), {"hasUnsavedChanges": False},
                     dict(self.said, currentFilePath=r"C:\p\Y.pbip")):
            with self.subTest(said):
                self.said = said
                self.assertFalse(DG._quick("k"))

    def test_other_windows_than_before(self):
        for pids in (None, set(), {5, 6}, {6}):
            with self.subTest(pids):
                self.pids = pids
                self.assertFalse(DG._quick("k"))
        self.assertFalse(DG._quick("not asked yet"))

    def test_a_real_pipe(self):
        """The same question and the same framing as the bridge script, against a pipe made here."""
        mock.patch.stopall()
        if os.name != "nt":
            self.skipTest("Windows only")
        server = (r"$p = New-Object IO.Pipes.NamedPipeServerStream('pbi-desktop-bridge-999999'); [Console]::Out.WriteLine('ready'); "
                  r"$p.WaitForConnection(); $b = New-Object byte[] 4096; $n = $p.Read($b, 0, 4096); "
                  r"""$t = [Text.Encoding]::UTF8.GetBytes('{"jsonrpc":"2.0","id":1,"result":{"currentFilePath":"C:\\p\\X.pbip","hasUnsavedChanges":false}}'); """
                  r"""$h = [Text.Encoding]::ASCII.GetBytes("Content-Length: $($t.Length)`r`n`r`n"); $p.Write($h, 0, $h.Length); $p.Write($t, 0, $t.Length); $p.Flush(); """
                  r"$p.WaitForPipeDrain(); [Console]::Out.WriteLine([Text.Encoding]::UTF8.GetString($b, 0, $n)); $p.Dispose()")
        c = subprocess.Popen(["powershell", "-NoProfile", "-Command", server], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(c.stdout.readline().strip(), "ready")
            self.assertEqual(G.PIPE_STATE(999999, wait=20), self.said)
            self.assertIn("application.state.get/v1", c.communicate(timeout=30)[0])
        finally:
            c.kill()
            c.stdout.close()
        self.assertIsNone(G.PIPE_STATE(999998), "no pipe")

    def test_the_list_of_windows_from_windows_itself(self):
        mock.patch.stopall()
        if os.name == "nt":
            self.assertIsInstance(G.FAST_PIDS(), set)


if __name__ == "__main__":
    unittest.main()
