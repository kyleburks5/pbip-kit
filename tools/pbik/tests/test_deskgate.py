"""v1.13.23: the one safety gate (pbikit/deskgate.py): nothing writes report files or touches a Desktop window without it.

    python tools/pbik/tests/test_deskgate.py

The Desktop windows are made up (test_v11323.Window), the files and the commands are real. Made-up data only.
"""
import argparse, ast, contextlib, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))
os.environ["PBIK_NO_PROMPT"] = "1"

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(HERE.parent)]

import test_v11323 as T  # noqa: E402  its tests run in their own suite: only its golden project and window are used here
from pbikit import cli, deskgate as DG, desktop as D, reviewloop as RL, setup as SU, synthrun as SR, updates as UP  # noqa: E402

SAY = DG.UNSAVED
PLAIN = "Desktop has unsaved changes. Save, or close without saving, then type continue."
RUN, DESKTOP_PIDS, STOP, PIPE_STATE, FAST_PIDS = D.run, D.desktop_pids, D.stop_window, DG._pipe_state, DG._fast_pids


def words(parser, pre=()):
    """Every command pbik has, as its words, from the parser itself: a new one can't be forgotten here."""
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs:
        yield pre
    for s in subs:
        for name, p in s.choices.items():
            yield from words(p, pre + (name,))


def commands():
    seen = []

    def catch(self, *a, **k):
        seen.append(self)
        raise KeyError("parsed")
    with mock.patch.object(argparse.ArgumentParser, "parse_args", catch), contextlib.suppress(KeyError):
        cli._main(["status"])
    return sorted(set(words(seen[0])))


class Base(T.Golden):
    def setUp(self):
        self.root = self.copy()
        self.report = self.root / self.rep.name
        self.w = T.Window(self, self.root)

    def mine(self, dirty=True):
        """The kit's window from an earlier command, with a person's edits in it."""
        with contextlib.redirect_stdout(io.StringIO()):
            D.open_report(self.root, self.report.with_suffix(".pbip"))
        self.w.new_command()
        self.w.did.clear()
        self.w.person(dirty)

    def files(self):
        return {str(f.relative_to(self.root)): f.read_bytes() for f in sorted(self.root.rglob("*")) if f.is_file() and DG.covered(f)}

    def pbik(self, *args):
        out, here = io.StringIO(), os.getcwd()
        os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    code = cli.main(list(args))
                except SystemExit as e:
                    code = e.code
        finally:
            os.chdir(here)
        return code or 0, out.getvalue()

    def synth(self):
        with mock.patch.object(SR.DesktopCheck, "query", lambda *a, **k: [["5"]]), \
                mock.patch.object(SR.DesktopCheck, "verify", lambda *a, **k: {"problems": [], "line": "ok"}), \
                mock.patch.object(SR, "default_approve", lambda *a: True):
            return self.pbik("synth", "run", "model.tmdl", "--layout", "design/specs/layout.json", "--name", self.report.stem)

    def do(self, how):
        rep, lay = self.report.name, "design/specs/layout.json"
        return self.synth() if how == "synth run" else self.pbik(*{
            "build": ["build", rep, lay], "review": ["review"], "theme": ["theme", "apply", rep, self.theme()],
            "reload": ["desktop", "reload"], "close": ["desktop", "close"]}[how])

    def theme(self):
        return json.loads((self.root / "design/specs/layout.json").read_text(encoding="utf-8"))["theme"]

    def stopped(self, how, before):
        code, text = self.do(how)
        self.assertNotEqual(code, 0, (how, text))
        self.assertIn(PLAIN, text, how)
        self.assertTrue(text.strip().endswith(SAY), (how, text[-500:]))
        self.assertEqual([x for x in self.w.did if x != "said"], [], (how, "nothing done to any window"))
        self.assertEqual(self.w.lost, [])
        self.assertEqual(self.files(), before, (how, "nothing written"))
        return text


EVERY = ("build", "theme", "review", "synth run", "reload", "close")


class TwoWindows(Base):
    """The second blocker: windows are told apart by the report they show and their process, never by being the only one."""

    def test_edits_in_the_kits_window_and_another_report_open(self):
        self.mine()
        self.w.others = {900: {"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": False}}
        before = self.files()
        for how in EVERY:
            with self.subTest(how):
                self.stopped(how, before)
                self.w.new_command()

    def test_the_same_report_open_twice_with_edits_in_the_second(self):
        self.mine(dirty=False)
        self.w.others = {900: {"currentFilePath": str(self.report.with_suffix(".pbip")), "hasUnsavedChanges": True}}
        before = self.files()
        for how in EVERY:
            with self.subTest(how):
                self.stopped(how, before)
                self.w.new_command()

    def test_a_second_window_that_gives_no_answer(self):
        self.mine(dirty=False)
        self.w.others = {900: None}
        before = self.files()
        for how in EVERY:
            with self.subTest(how):
                self.stopped(how, before)
                self.w.new_command()

    def test_edits_in_another_report_dont_matter_and_its_window_is_never_touched(self):
        self.mine(dirty=False)
        pid = self.w.pid
        self.w.others = {900: {"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": True}}
        code, text = self.do("theme")
        self.assertEqual(code, 0, text)
        self.w.new_command()
        code, text = self.do("build")
        self.assertNotIn(SAY, text)
        self.assertIn(D.OTHER, text, "the picture waits until one window is left")
        self.w.new_command()
        closed = []
        with mock.patch.object(D, "stop_window", lambda p: (closed.append(p), self.w.stop(p))):
            code, text = self.do("close")
        self.assertEqual((code, closed), (0, [pid]), text)
        self.assertNotIn("close another window", self.w.did)

    def test_a_reload_goes_to_the_window_with_the_report(self):
        self.mine(dirty=False)
        self.w.others = {900: {"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": True}}
        code, text = self.do("reload")
        self.assertEqual((code, [x for x in self.w.did if "another" in x]), (0, []), text)
        self.assertIn("reload", self.w.did)


class NoAnswer(Base):
    def test_a_window_the_person_opened_that_answers_with_an_error(self):
        self.w.pid, self.w.silent = 77, 10 ** 6
        self.w.person()
        before = self.files()
        for how in EVERY:
            with self.subTest(how):
                text = self.stopped(how, before)
                self.assertIn(DG.NO_ANSWER, text)
                self.assertNotIn("[raw]", text)
                self.w.new_command()

    def test_a_review_that_would_first_put_something_back_rewrites_nothing(self):
        """What the last build left half-tried is exactly what used to be rewritten under the open edits."""
        lf = self.root / "design/specs/layout.json"
        was = lf.read_text(encoding="utf-8")
        (self.root / RL.TRIAL_COPY).parent.mkdir(exist_ok=True)
        (self.root / RL.TRIAL_COPY).write_text(was, encoding="utf-8")
        trial = was.replace('"x": ', '"x":  ', 1)
        (self.root / RL.TRIAL).write_text(json.dumps({"layout": "design/specs/layout.json", "trial": RL.text_hash(trial), "done": ["x"]}), encoding="utf-8")
        lf.write_text(trial, encoding="utf-8")
        self.w.pid, self.w.silent = 77, 10 ** 6
        self.stopped("review", self.files())
        self.assertEqual(lf.read_text(encoding="utf-8"), trial)
        self.assertTrue((self.root / RL.TRIAL).is_file(), "kept for the next run")

    def gate(self, answer):
        self.w.pid = 77
        with mock.patch.object(D, "run", answer):
            return DG.why_not(self.report)

    def test_only_a_clear_no_is_clean(self):
        mine = str(self.report.with_suffix(".pbip"))

        def boom(e):
            def f(*a, **k):
                raise e
            return f
        ok = json.dumps({"currentFilePath": mine, "hasUnsavedChanges": False})
        self.assertIsNone(self.gate(lambda *a, **k: ok))
        self.assertEqual(self.gate(lambda *a, **k: ok.replace("false", "true")), SAY)
        for name, answer in (("no flag", lambda *a, **k: json.dumps({"currentFilePath": mine})), ("empty", lambda *a, **k: ""),
                             ("not JSON", lambda *a, **k: "busy"), ("null", lambda *a, **k: "null"), ("a list", lambda *a, **k: "[]"),
                             ("null flag", lambda *a, **k: ok.replace("false", "null")), ("text flag", lambda *a, **k: ok.replace("false", '"no"')),
                             ("no file named, no flag", lambda *a, **k: "{}"),
                             ("no file named, unsaved", lambda *a, **k: '{"hasUnsavedChanges": true}'),
                             *((type(e).__name__ + str(e), boom(e)) for e in (SystemExit(1), SystemExit(D.UNAVAILABLE), SystemExit(D.NOT_READY), OSError("x"),
                                                                              ValueError("x"), RuntimeError("x"), subprocess.TimeoutExpired("x", 1)))):
            with self.subTest(name):
                said = self.gate(answer)
                self.assertTrue(said and said.endswith(SAY), said)

    def test_a_window_found_by_any_name_of_the_same_file(self):
        rep = self.report
        for said in (str(rep.with_suffix(".pbip")).upper(), str(rep / "definition.pbir"), str(rep / "definition/report.json"),
                     "\\\\?\\" + str(rep.with_suffix(".pbip")), str(rep.with_suffix(".pbip")).replace("\\", "/"),
                     str(rep.with_suffix(".SemanticModel") / "definition.pbism")):
            with self.subTest(said):
                self.assertTrue(DG.shows({"currentFilePath": said}, rep))
        twin = self.root / "Another name.pbip"
        with DG.paused():
            twin.write_text(json.dumps({"artifacts": [{"report": {"path": rep.name}}]}), encoding="utf-8")
        self.assertTrue(DG.shows({"currentFilePath": str(twin)}, rep), "another .pbip that opens the same report")
        self.assertIs(DG.shows({"currentFilePath": "C:/Other/Theirs.pbip"}, rep), False)
        self.assertIsNone(DG.shows({}, rep))

    def test_windows_cant_say_which_programs_run(self):
        before = self.files()

        def unclear(strict=False):
            if strict:
                raise DG.Unclear()
            return []
        with mock.patch.object(D, "desktop_pids", unclear):
            for how in ("build", "theme", "review", "synth run"):
                with self.subTest(how):
                    self.stopped(how, before)
                    self.w.new_command()

    def test_a_failed_list_of_programs_is_unclear_not_empty(self):
        from pbikit import dataclass_ as DC
        with mock.patch.dict(os.environ), mock.patch.object(DC, "test_program", lambda: False), mock.patch.object(DC, "under_test", lambda: False):
            os.environ.pop("PBIK_DESKTOP_PIDS", None)
            for r in (subprocess.TimeoutExpired("tasklist", 20), OSError("x"), subprocess.CompletedProcess([], 1, "", "ERROR")):
                side = {"side_effect": r} if isinstance(r, BaseException) else {"return_value": r}
                with mock.patch.object(D.subprocess, "run", **side):
                    self.assertRaises(DG.Unclear, DESKTOP_PIDS, strict=True)

    def test_two_minutes_then_a_plain_stop(self):
        """A Desktop that never answers: each request is cut off at what is left of the two minutes, never 15 of them."""
        now = [0.0]

        class Clock:
            monotonic = staticmethod(lambda: now[0])
            sleep = staticmethod(lambda s: now.__setitem__(0, now[0] + s))

        def hangs(cmd, **k):
            now[0] += k["timeout"]
            raise subprocess.TimeoutExpired(cmd, k["timeout"])
        self.w.pid = 77
        with mock.patch.object(D, "run", RUN), mock.patch.object(DG, "time", Clock), mock.patch.object(D.subprocess, "run", hangs), \
                mock.patch.object(D, "find_bridge", lambda *a: pathlib.Path(__file__)), mock.patch.object(D, "just_opened", lambda **k: False):
            said = DG.why_not(self.report)
        self.assertEqual(DG.LIMIT, 120)
        self.assertLessEqual(now[0], DG.LIMIT + 1)
        self.assertGreater(now[0], DG.LIMIT / 2)
        self.assertEqual(said, DG.NO_ANSWER + " " + SAY)
        self.assertNotRegex(said, r"Timeout|Error|Traceback")

    def test_a_locked_live_report_stops_while_a_window_is_open(self):
        from pbikit import dataclass_ as DC
        self.w.pid = 77
        with mock.patch.object(DC, "live_locked", lambda root: "locked"):
            self.assertEqual(DG.why_not(self.report), DG.LOCKED + " " + SAY)
            self.assertEqual(self.w.asked, 0, "nothing is asked of Desktop there")


# Commands that can't change a report that exists: they read, or write the plan, the project's records or the kit. Were one of
# them to write into a report after all, the gate's listener stops it at that write (NothingGoesRound).
READS = """
templates harvest|measure ext list|validate|catalog refresh|catalog show|catalog list|roundtrip|values|info|model check|model intake|model packs|
model rules|model register|model drift|model approve|schemas fetch|schemas support|project show|project record|project check|project setup|
project name|project master|project init|project refresh|project backup|project new|project class|cards list|machine show|machine set|
machine move|layer list|layer show|layer use|layer sync|layer check|layer new|core verify|core release|core import|core source|continue|
diagnose|went-wrong|problem-report|log|health|versions save|update check|guide|live known-visuals|live known|ask put|ask answer|ask best|
notes correction|projects new|projects list|projects scan|synth contract|synth resolve|synth props|synth approve|synth slice|
synth generate|synth check|synth make|synth after-write|synth slice-check|synth precheck|synth stop-report|synth shapes|synth twin|
synth pieces|synth verify|bind check|bind production-check|bind map draft|bind map approve|bind picker|start detect|start route|
start context|start request|start brief|start inputs|start check|start starters|plan show|plan picture|plan check|plan open|plan compare|
plan approve|layout from-report|layout polish|layout panels|wireframe read|wireframe layout|score|mode|status|open|step|gate prepare|
gate open|gate wait|gate tasks|udf list|udf show|udf check|udf render|udf inline|udf desktop|visual new|visual build|visual test|
visual handoff|visual list|references|hook check|tools check|tools ready|tools install|tools run|desktop state|desktop observe|
desktop basetheme|desktop port|desktop screenshot"""
# They ask the gate themselves (tested here or in test_v11323 one by one), or only run other commands that do.
OWN = {"build", "review", "synth run", "desktop reload", "desktop close", "desktop open", "update apply", "setup",
       "gate run", "fix", "script"}


class EveryCommand(Base):
    def test_every_command_is_known_here(self):
        """A new command has to be put somewhere: in cli.WRITERS when it changes a report."""
        have = {" ".join(c) for c in commands()}
        reads = {x.strip() for x in READS.replace("\n", "").split("|")}
        writers = {" ".join(k) for k in cli.WRITERS}
        self.assertEqual(have - reads - writers - OWN, set(), "a new command: does it change a report (cli.WRITERS) or touch Desktop?")
        self.assertEqual((reads | writers | OWN) - have, set(), "gone")
        self.assertFalse(reads & writers | reads & OWN | writers & OWN)

    def calls(self):
        rep, png = self.report.name, self.root / "x.png"
        png.write_bytes(next((KIT / "tools/regression/cases").rglob("*.png")).read_bytes())
        page = json.loads(next((self.report / "definition/pages").glob("*/page.json")).read_text(encoding="utf-8"))["displayName"]
        return {
            ("theme", "apply"): [rep, self.theme()], ("resource", "add"): [rep, "x.png"],
            ("measure", "ext", "add"): [rep, "New one", "--expression", "1"], ("measure", "ext", "remove"): [rep, "New one"],
            ("copy", "page"): [rep, page, rep, "--key", "P2"], ("schemas", "lower"): [rep],
            ("model", "table", "add"): [f"{self.report.stem}.SemanticModel", "--name", "Extra", "--column", "A:int64",
                                        "--expression", 'DATATABLE ( "A", INTEGER, { { 1 } } )'],
            ("visual", "add"): ["x", "--report", rep], ("visual", "remove"): ["x", "--report", rep], ("visual", "refresh"): ["x"],
            ("udf", "install"): ["Park.Card1"], ("bind", "prepare"): [rep], ("bind", "live"): [rep, "--by", "x"], ("bind", "local"): [rep],
            ("versions", "back"): ["1"], ("versions", "undo-build"): [], ("start", "model"): [],
        }

    def test_every_command_that_changes_a_report_stops_before_anything(self):
        calls = self.calls()
        self.assertEqual(set(calls), set(cli.WRITERS))
        self.mine()
        before = self.files()
        for k, args in calls.items():
            with self.subTest(" ".join(k)):
                with DG.paused():                        # its own check alone, without the listener behind it
                    code, text = self.pbik(*k, *args)
                self.assertEqual((code, text.strip()), (4, SAY))
                self.assertEqual((self.files(), self.w.did), (before, []))

    def test_a_command_that_forgot_to_ask_is_stopped_at_its_first_write(self):
        """The same commands with their own check taken out, as a new command that was never put on the list would be."""
        calls = self.calls()
        self.mine()
        with DG.paused():                                # so the theme has something to write
            for f in (self.report / "StaticResources").rglob("*.json"):
                f.write_bytes(f.read_bytes() + b"\n")
        before, hit = self.files(), []
        with mock.patch.object(cli, "written", lambda *a: []), mock.patch.object(RL, "wait_for_person", lambda *a: None):
            for k, args in [*calls.items(), (("build",), [self.report.name, "design/specs/layout.json"])]:
                with self.subTest(" ".join(k)):
                    code, text = self.pbik(*k, *args)
                    self.w.new_command()
                    hit += [" ".join(k)] if SAY in text else []
                    self.assertEqual((self.files(), self.w.did), (before, []), text)
        self.assertGreaterEqual(len(hit), 5, f"only these got as far as a write: {hit}")


class NothingGoesRound(Base):
    """The listener: every way Python has to change a file, and every way the kit has to touch a window."""

    def ways(self):
        rep, f, new = self.report, self.report / "definition/report.json", self.report / "definition/new.json"
        other = self.root / "other.json"
        other.write_text("{}", encoding="utf-8")
        return {
            "open w": lambda: open(f, "w", encoding="utf-8"), "open a": lambda: open(f, "a", encoding="utf-8"), "open r+": lambda: open(f, "r+b"), "open x": lambda: open(new, "x", encoding="utf-8"),
            "os.open": lambda: os.open(f, os.O_WRONLY), "os.open rw": lambda: os.open(f, os.O_RDWR), "os.open create": lambda: os.open(new, os.O_CREAT),
            "write_text": lambda: f.write_text("{}", encoding="utf-8"), "write_bytes": lambda: f.write_bytes(b"{}"), "unlink": f.unlink, "touch": new.touch,
            "os.remove": lambda: os.remove(f), "rename away": lambda: f.rename(other.with_name("gone.json")), "replace": lambda: other.replace(f),
            "os.replace": lambda: os.replace(other, f), "mkdir": lambda: (rep / "more").mkdir(), "makedirs": lambda: os.makedirs(rep / "a/b"),
            "shutil.copy": lambda: shutil.copy(other, f), "shutil.copy2": lambda: shutil.copy2(other, f), "copyfile": lambda: shutil.copyfile(other, f),
            "move in": lambda: shutil.move(str(other), str(new)), "move the folder": lambda: shutil.move(str(rep), str(self.root / "elsewhere")),
            "rmtree": lambda: shutil.rmtree(rep), "rmtree, errors ignored": lambda: shutil.rmtree(rep, ignore_errors=True),
            "copytree": lambda: shutil.copytree(self.root / "design", rep / "design"), "truncate": lambda: os.truncate(f, 0),
            "a temp file": lambda: tempfile.mkstemp(dir=rep), "the .pbip": lambda: rep.with_suffix(".pbip").write_text("{}", encoding="utf-8"),
            "the model": lambda: (rep.with_suffix(".SemanticModel") / "definition/model.tmdl").write_text("", encoding="utf-8"),
        }

    def test_every_way_to_write(self):
        ways = self.ways()
        self.mine()
        before = self.files()
        for name, way in ways.items():
            with self.subTest(name):
                self.assertRaises(DG.Stop, way)
                self.assertEqual(self.files(), before)

    def test_every_way_to_touch_a_window(self):
        self.mine()
        ps = "powershell"
        starts = {
            "reload": [ps, "-File", "C:/k/pbi-bridge.ps1", "reload", "-ProcessId", "5"], "recalculate": [ps, "-File", "C:/k/calc-model.ps1", "-Port", "1"],
            "close": [ps, "-Command", "Stop-Process -Id 5001"], "taskkill": ["taskkill", "/PID", "5001"],
            "close by name": [ps, "-Command", "Stop-Process -Name PBIDesktop"], "close them all": [ps, "-Command", "Get-Process PBIDesktop | Stop-Process"],
            "start": ["C:/Program Files/Microsoft Power BI Desktop/bin/PBIDesktop.exe", "x.pbip"],
        }
        for name, cmd in starts.items():
            with self.subTest(name):
                self.assertRaises(DG.Stop, subprocess.Popen, cmd)
                self.assertRaises(DG.Stop, subprocess.Popen, subprocess.list2cmdline(cmd))
        with self.assertRaises(DG.Stop):
            os.startfile(str(self.root / "nothing.pbip"))
        for cmd in ([ps, "-File", "C:/k/pbi-bridge.ps1", "state"], [ps, "-File", "C:/k/pbi-bridge.ps1", "screenshot", "-PageId", "x"]):
            self.assertIsNone(DG.TOUCHING.search(subprocess.list2cmdline(cmd)), "looking isn't touching")

    def test_asked_again_before_every_single_write(self):
        """Confirmed a moment ago is not confirmed: no time during which an answer is trusted."""
        self.mine(dirty=False)
        f = self.report / "definition/report.json"
        for _ in range(3):
            f.write_bytes(f.read_bytes())
            self.w.person()
            self.assertRaises(DG.Stop, f.write_text, "{}")
            self.w.person(False)
        n = self.w.asked
        for _ in range(5):
            f.write_bytes(f.read_bytes())
        self.assertGreaterEqual(self.w.asked, n + 5)
        DG.check(self.report, DG.TOUCH)                  # nor does an answer to something else count for a window
        self.w.person()
        self.assertRaises(DG.Stop, subprocess.Popen, ["powershell", "-Command", "Stop-Process -Id 5001"])

    def test_everything_else_is_free(self):
        self.mine()
        (self.root / "design/x.json").write_text("{}", encoding="utf-8")
        (self.root / ".pbik/backup/X.Report").mkdir(parents=True)

    def test_it_is_on_in_every_program_that_imports_the_kit(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import pbikit; from pbikit import desktop as D\n"
                "D.desktop_pids = lambda strict=False: [5]\nD.run = lambda *a, **k: '{\"hasUnsavedChanges\": true}'\n"
                "open(sys.argv[2], 'w')")
        f = self.report / "definition/report.json"
        was = f.read_bytes()
        r = subprocess.run([sys.executable, "-c", code, str(HERE.parent), str(f)], capture_output=True, text=True)
        self.assertEqual((r.returncode, f.read_bytes()), (4, was), r.stderr)


class Source(unittest.TestCase):
    """What a listener inside Python can't see has to be in this list, each with the gate around it."""
    OUTSIDE = {("tools/pbik/pbikit/versioning.py", "_restore"): "git writes the files: DG.check right before it",
               ("tools/pbik/pbikit/versioning.py", "bring"): "the part of it that runs git",
               ("tools/pbik/pbikit/desktop.py", "stop_window"): "called by the two gated closes only",
               ("tools/pbik/pbikit/desktop.py", "start_desktop"): "called by the gated open only",
               ("tools/pbik/pbikit/plan.py", "open_beside"): "opens pictures",
               ("tools/pbik/pbikit/desktop.py", "calculate"): "DG.acting around it",
               ("design/scripts/edge_page.py", "stop_edge"): "the browser's own process"}
    LOOKS = re.compile(r"(?i)stop-process|taskkill|calc-model\.ps1|copy-item|move-item|remove-item|set-content|out-file|robocopy|xcopy|expand-archive|start-process")
    GIT = {"checkout", "restore", "reset", "clean", "stash", "switch", "revert", "merge", "pull", "apply", "am", "rebase"}

    def kit(self):
        for top in ("tools", "design", ".claude", "layers"):
            for f in sorted((KIT / top).rglob("*.py")):
                r = f.relative_to(KIT).as_posix()
                if "/tests/" not in r and not f.name.startswith("test_") and "node_modules" not in r and not r.startswith("tools/hooks/"):
                    yield r, f.read_text(encoding="utf-8")

    def test_every_program_started_that_could_change_files_or_windows(self):
        found = set()
        for r, text in self.kit():
            for fn in [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef)]:
                says = [x.value for s in fn.body[1 if ast.get_docstring(fn) else 0:] for x in ast.walk(s)
                        if isinstance(x, ast.Constant) and isinstance(x.value, str)]     # a command is often put together first
                for c in [n for n in ast.walk(fn) if isinstance(n, ast.Call)]:
                    name = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                    texts = [x.value for a in c.args for x in ast.walk(a) if isinstance(x, ast.Constant) and isinstance(x.value, str)]
                    starts = name in ("run", "Popen", "check_output", "call", "check_call", "run_")
                    git = (name.endswith("git") or starts and "git" in texts) and self.GIT & set(texts)
                    if name in ("startfile", "TerminateProcess", "system", "popen") or git or starts and any(self.LOOKS.search(x) for x in says):
                        found.add((r, fn.name))
        self.assertEqual(found, set(self.OUTSIDE), "this starts another program that can change files or windows: put the gate around it")

    def body(self, file, fn):
        text = (KIT / file).read_text(encoding="utf-8")
        return ast.get_source_segment(text, next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == fn))

    def test_the_gate_is_around_each_of_them(self):
        git = self.body("tools/pbik/pbikit/versioning.py", "bring")
        self.assertRegex(git, r"DG\.check\(root / at, DG\.WRITE\)\n\s+git\(")
        self.assertRegex(self.body("tools/pbik/pbikit/desktop.py", "calculate"), r"with DG\.acting\(pbip, DG\.LOOK[^\n]*\n\s+r = run_\(")
        used = {"stop_window": set(), "start_desktop": set()}
        for r, text in self.kit():
            for fn in [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef)]:
                for n in ast.walk(fn):
                    nm = n.attr if isinstance(n, ast.Attribute) else getattr(n, "id", "")
                    if nm in used:
                        used[nm].add((r.rsplit("/", 1)[-1], fn.name))
        self.assertEqual(used, {"stop_window": {("desktop.py", "close"), ("synthrun.py", "close_diagnostic")},
                                "start_desktop": {("desktop.py", "open_report")}})
        for file, fn in (("desktop.py", "close"), ("synthrun.py", "close_diagnostic"), ("desktop.py", "open_report"), ("desktop.py", "reload")):
            text = self.body("tools/pbik/pbikit/" + file, fn)
            act = max(text.find(x) for x in ("stop_window)(", "start_desktop)(", 'run("reload"'))
            last = text.rindex("with DG.acting(", 0, act)
            self.assertNotRegex(text[last:act], r"files_hash\((?!folder\) if)|gone\(|sleep", (fn, "nothing slow between the last answer and the act"))

    def test_only_the_bridge_scripts_touch_desktop(self):
        for f in [x for top in (".claude", "tools", "design") for x in (KIT / top).rglob("*.ps1") if "node_modules" not in x.parts]:
            text = f.read_text(encoding="utf-8-sig", errors="replace")
            hits = re.findall(r"(?im)^(?!\s*#).*\b(file\.reload/v1|Stop-Process|CloseMainWindow|Start-Process[^\n]*pbi|RequestRefresh)", text)
            self.assertTrue(not hits or f.name in ("pbi-bridge.ps1", "calc-model.ps1"), (f.name, hits))

    def test_nothing_in_the_kit_turns_it_off(self):
        for r, text in self.kit():
            if not r.endswith("deskgate.py"):
                self.assertNotRegex(text, r"paused\(|new_run\(|_local\.busy|deskgate\._|DG\.(_|LIMIT|FRESH|BUDGET)", r)
        self.assertIn("_deskgate.install()", (KIT / "tools/pbik/pbikit/__init__.py").read_text(encoding="utf-8"))

    def test_every_script_that_names_a_reports_files_and_writes_uses_the_kit(self):
        """A script of its own, without pbikit, would have no listener."""
        for r, text in self.kit():
            if r.startswith("tools/pbik/pbikit/") or r in ("design/scripts/gen_theme.py", "tools/walkthrough/make_inputs.py"):
                continue                                 # inside it; writes a theme beside the plan; makes new example files
            if re.search(r"\.Report\b|SemanticModel|visual\.json", text) and re.search(r"write_text|write_bytes|rmtree|copytree|\.unlink\(|copy2?\(", text):
                self.assertIn("pbikit", text, r)


class AfterwardsSaid(Base):
    def test_a_save_that_replaced_the_kits_files_is_said_once(self):
        self.do("build")
        self.w.new_command()
        for how, again in (("build", "build"), ("review", "review"), ("synth run", "build"), ("theme", "build")):
            with self.subTest(how):
                f = self.report / "definition/report.json"
                with DG.paused():                        # a person's save there writes Desktop's own copy of the files
                    f.write_bytes(f.read_bytes() + b"\n")
                code, text = self.do(how)
                self.assertEqual((code, text.count(D.SAVED_OVER)), (0, 1), text)
                self.w.new_command()
                self.assertNotIn(D.SAVED_OVER, self.do(again)[1], "said once, and the kit's own changes aren't a save")
                self.w.new_command()

    def test_a_saved_hand_edit_is_undone_by_the_next_build_as_said(self):
        self.do("build")
        self.w.new_command()
        vf = next(f for f in sorted((self.report / "definition/pages").rglob("visual.json")))
        d = json.loads(vf.read_text(encoding="utf-8"))
        x = d["position"]["x"]
        d["position"]["x"] = x + 37
        with DG.paused():
            vf.write_text(json.dumps(d, indent=2), encoding="utf-8")
        self.do("build")
        self.assertEqual(json.loads(vf.read_text(encoding="utf-8"))["position"]["x"], x)

    def test_edits_made_while_a_fix_is_tried(self):
        """The gate stops between the fix and its taking back: the plan is the one before it, the report says so, and the next
        build puts them together again."""
        sm = self.report.with_suffix(".SemanticModel")
        (sm / ".pbi").mkdir(exist_ok=True)
        (sm / ".pbi/cache.abf").write_bytes(b"x")        # no recalculation, so no mark of the kit's own (the one known limit)
        lf = self.root / "design/specs/layout.json"
        was, n = lf.read_bytes(), [0]

        def one(root, layout, res, spec, tried, most=None):
            n[0] += 1
            if n[0] > 1:
                return []
            layout["visuals"][0]["x"] += 5
            return ["a change"]
        real = self.w.capture

        def capture(*a, **k):
            got = real(*a, **k)
            if n[0]:
                self.w.person()                          # somebody edits there after the fix went in
            return got
        with mock.patch.object(RL, "fix", one), mock.patch.object(RL.FD, "TARGET", 100.1), mock.patch.object(D, "capture", capture), \
                mock.patch.object(RL, "polish_fix", lambda *a: []), mock.patch.object(RL, "better", lambda *a: False):
            code, text = self.do("build")
        self.assertEqual((code, self.w.lost), (4, []), text)
        self.assertTrue(text.strip().endswith(SAY))
        self.assertIn("the next build takes it out", text)
        self.assertEqual(lf.read_bytes().replace(b"\r\n", b"\n"), was.replace(b"\r\n", b"\n"))
        self.w.person(False)
        self.w.new_command()
        code, text = self.do("build")
        self.assertEqual(code, 0, text)
        self.assertFalse((self.root / RL.TRIAL).is_file())

    def test_a_page_shown_fitted_for_a_picture_is_put_back(self):
        pf = next((self.report / "definition/pages").glob("*/page.json"))
        was = pf.read_bytes()
        (self.root / RL.VIEW).write_text(json.dumps({"page": RL.rel(self.root, pf), "was": was.decode("utf-8")}), encoding="utf-8")
        pf.write_bytes(was + b" ")
        RL.recover(self.root)
        self.assertEqual((pf.read_bytes(), (self.root / RL.VIEW).exists()), (was, False))


class SetupAndUpdate(Base):
    def test_the_update_waits_for_any_window_with_edits_or_no_answer(self):
        self.assertIsNone(UP.busy(self.root))
        self.w.others = {900: {"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": False},
                         901: {"currentFilePath": "C:/Other/More.pbip", "hasUnsavedChanges": True}}
        self.assertEqual(UP.busy(self.root), "Power BI Desktop has unsaved changes")
        self.w.others[901] = None
        self.assertIn("doesn't say", UP.busy(self.root))
        self.w.others = {900: {"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": False}}
        self.assertIsNone(UP.busy(self.root))

    def test_setups_own_window(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-gate-setup-"))
        self.addCleanup(self.clear, tmp)
        (tmp / "Setup test.Report/definition").mkdir(parents=True)
        (tmp / "Setup test.pbip").write_text("{}", encoding="utf-8")
        for edit in (False, True):
            with self.subTest(edit=edit):
                self.w.root, self.w.pid = tmp, None
                self.w.did.clear()
                self.w.new_command()
                real = D.close
                with mock.patch.object(D, "close", lambda *a, **k: (self.w.person(edit), real(*a, **k))[1]):
                    SU.desktop_test(tmp)
                self.assertEqual(("close" in self.w.did, self.w.pid is None, self.w.lost), (not edit, not edit, []))


class Piped(T.Golden):
    """The first blocker, with real child processes: the reader at the other end of a pipe has the warning before Desktop opens."""

    def piped(self, *args):
        p, marks = self.copy(), pathlib.Path(tempfile.mkdtemp(prefix="pbik-gate-marks-"))
        self.addCleanup(shutil.rmtree, marks, True)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUNBUFFERED", "PBIK_DESKTOP_PIDS")}
        c = subprocess.Popen([sys.executable, str(HERE / "piped_run.py"), str(p), str(marks), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             stdin=subprocess.DEVNULL, env=env, cwd=p)
        got, came = {"out": [], "err": []}, []

        def read(name, pipe):
            for ln in iter(pipe.readline, b""):
                got[name].append(ln.decode("utf-8", "replace"))
                if DG.HANDS_OFF in got[name][-1] and not got[name][-1].lstrip().startswith('"'):
                    came.append(name)
                    (marks / "read.txt").write_text(name, encoding="utf-8")
        ts = [threading.Thread(target=read, args=x) for x in (("out", c.stdout), ("err", c.stderr))]
        for t in ts:
            t.start()
        for t in ts:
            t.join(400)
        c.wait(30)
        c.stdout.close()
        c.stderr.close()
        f = marks / "opened.jsonl"
        opened = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []
        return c.returncode, "".join(got["out"]), "".join(got["err"]), came, opened

    def test_it_arrives_before_desktop_opens(self):
        name, lay = self.rep.stem, "design/specs/layout.json"
        for args in (["synth", "run", "model.tmdl", "--layout", lay, "--name", name], ["build", self.rep.name, lay], ["review"]):
            for json_ in (False, True):
                with self.subTest(" ".join(args[:2]), json=json_):
                    code, out, err, came, opened = self.piped(*(["--report", "json"] if json_ else []), *args)
                    self.assertEqual(code, 0, out[-1500:] + err[-3000:])
                    self.assertTrue(opened, "Desktop was opened")
                    self.assertTrue(all(x["read before it opened"] for x in opened), "the reader had it before the first window opened")
                    if json_:
                        self.assertEqual(came, ["err"])
                        self.assertTrue(json.loads(out)["ok"], "the result is still one whole JSON text")
                    else:
                        self.assertEqual(came, ["out"] * 2, "before it opens, and again in the summary")
                        self.assertGreater(out.rindex(DG.HANDS_OFF), out.index("What this build did:"))


if __name__ == "__main__":
    unittest.main()
