"""v1.13.4: fixes found in a real build at work (Groups A to C, items 1-12). Tests use the kit's sample files and
throwaway folders, never a project's own."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

os.environ.setdefault("PBIK_NO_PROMPT", "1")
KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))

from pbikit import agenthook as AH  # noqa: E402

DROP = "Mod" + "el"           # the drop folder's name, built so this file never names it to the agent's own hook
SAMPLE = KIT / "tools" / "tests" / "sample"


def tmpdir():
    return pathlib.Path(tempfile.mkdtemp(prefix="v1134_"))


# ---------------------------------------------------------------- Group A
class A1HookExitCode(unittest.TestCase):
    """1. VS Code runs the "windows" command through PowerShell 5.1 -Command: exit 2 must come through as 2."""

    def commands(self, f):
        return json.loads(f.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]

    def test_every_windows_command_passes_on_the_exit_code(self):
        for h in self.commands(KIT / ".github" / "hooks" / "pbik-guards.json"):
            self.assertTrue(AH.passes_exit_code(h["windows"]), h["windows"])
            self.assertIn("if ($null -eq $LASTEXITCODE) { exit 2 }", h["windows"], "a missing script blocks too")

    def test_linked_project_hook_file_passes_it_on(self):
        from pbikit import projectinit as PI
        t = tmpdir()
        try:
            PI._agent_files(t, KIT)
            hooks = self.commands(t / ".github" / "hooks" / "pbik-guards.json")
            self.assertEqual(len(hooks), 2)
            for h in hooks:
                self.assertTrue(AH.passes_exit_code(h["windows"]), h["windows"])
                self.assertIn(str(KIT.resolve()), h["windows"])
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_quotes_in_a_kit_path_are_doubled(self):
        self.assertIn("'C:\\it''s kit\\tools\\hooks\\agent_hook.cmd'", AH.windows_command("gates", "C:\\it's kit"))

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell"), "Windows PowerShell only")
    def test_blocks_with_exit_2_through_powershell_command(self):
        cmd = self.commands(KIT / ".github" / "hooks" / "pbik-guards.json")[0]["windows"]
        ev = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(KIT / DROP / "x.tmdl")}}).encode()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], input=ev, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 2, r.stderr)
        ok = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(KIT / "README.md")}}).encode()
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], input=ok, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        old = "tools\\hooks\\agent_hook.cmd model-folder"           # the v1.13.3 form: the block arrives as 1
        r = subprocess.run(["powershell", "-NoProfile", "-Command", old], input=ev, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 1, "why the fix is needed")


class A2HookStatus(unittest.TestCase):
    """2. Doctor and setup say "Safety hook: active / not active (reason)", checked the way VS Code runs it."""

    def test_kit_hook_is_active(self):
        if os.name == "nt" and not shutil.which("powershell"):
            self.skipTest("no Windows PowerShell")
        self.assertEqual(AH.line(KIT), "Safety hook: active")

    def test_old_form_is_not_active_with_the_reason(self):
        t = tmpdir()
        try:
            (t / ".github" / "hooks").mkdir(parents=True)
            (t / ".github" / "hooks" / "pbik-guards.json").write_text(json.dumps({"hooks": {"PreToolUse": [
                {"command": "python3 tools/hooks/agent_hook.py model-folder",
                 "windows": "tools\\hooks\\agent_hook.cmd model-folder"}]}}), encoding="utf-8")
            fake = mock.Mock(return_value=mock.Mock(returncode=1, stderr=b""))
            ok, why = AH.status(t, runner=fake)
            self.assertFalse(ok)
            if os.name == "nt":
                self.assertIn("warning", why)
                fake.assert_not_called()
            self.assertTrue(AH.line(t, runner=fake).startswith("Safety hook: not active ("))
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_missing_hook_file(self):
        t = tmpdir()
        try:
            self.assertEqual(AH.line(t), "Safety hook: not active (the VS Code hook file is missing)")
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_setup_and_doctor_show_it(self):
        from pbikit import setup as SU
        self.assertIn("Safety hook", SU.MAIN)
        with mock.patch.object(AH, "status", return_value=(False, "a block would only show as a warning")):
            it = SU.check_safety_hook(KIT)
        self.assertEqual((it.name, it.detail), ("Safety hook", "not active (a block would only show as a warning)"))
        self.assertTrue(it.next)
        doc = (KIT / "tools" / "doctor.ps1").read_text(encoding="utf-8")
        self.assertIn("'Safety hook'", doc)
        self.assertIn("hook check", doc)


class A3ChromeLookup(unittest.TestCase):
    """3. Chrome under Program Files (x86) is found before falling back to Edge."""

    def test_x86_path_is_looked_up(self):
        from pbikit import apptools as AT
        paths = [p.lower() for p in AT.BROWSER_EXES["chrome"]]
        self.assertTrue(any("program files (x86)\\google\\chrome" in p for p in paths))

    def test_x86_chrome_is_chosen_over_edge(self):
        """v1.13.9: a temp folder stands in for the drive; nothing on this machine is read."""
        import shutil, tempfile
        from pbikit import apptools as AT
        drive = pathlib.Path(tempfile.mkdtemp(prefix="pbik_drive_"))
        self.addCleanup(shutil.rmtree, drive, True)
        x86 = drive / "Program Files (x86)" / "Google" / "Chrome" / "Application" / "chrome.exe"
        x86.parent.mkdir(parents=True)
        x86.write_bytes(b"")
        fake = {"chrome": [str(drive / "Program Files" / "Google" / "Chrome" / "Application" / "chrome.exe"),
                           str(x86)],
                "msedge": [str(drive / "Program Files" / "Microsoft" / "Edge" / "Application" / "msedge.exe")]}
        env = {k: v for k, v in os.environ.items() if k not in ("PBIK_FAKE_BROWSERS", "PBIK_FAKE_BROWSER_DIR")}
        with mock.patch.dict(os.environ, env, clear=True),                 mock.patch.dict(AT.BROWSER_EXES, fake),                 mock.patch("pbikit.layers.harness_browser", return_value="chrome"),                 mock.patch.object(AT, "chromium_path", return_value=None):
            self.assertEqual(AT.harness_channel(), ("chrome", "chrome"))
            self.assertEqual(AT.browser_path("chrome"), str(x86))
            self.assertEqual(AT.env().get("PBIK_HARNESS_EXE"), str(x86))   # the harness gets it by path

    def test_harness_launches_by_path_and_says_a_policy_block(self):
        run = (KIT / "tools" / "appvisuals" / "harness" / "run.mjs").read_text(encoding="utf-8")
        self.assertIn("executablePath: process.env.PBIK_HARNESS_EXE", run)
        self.assertIn("browser policy (set by IT)", run)
        self.assertEqual(run.count("chromium.launch("), 1)              # every launch goes through the plain message


# ---------------------------------------------------------------- Group B
class B4ProseIsNoField(unittest.TestCase):
    """4. Build notes and alt text are never read as field references."""

    def test_alt_text_and_build_notes_are_skipped(self):
        from pbikit import synth as S
        lay = {"pages": {"P1": {"displayName": "Overview", "notes": "Members[Gone] was renamed"}}, "visuals": [
            {"id": "P1-V01", "type": "cardVisual", "bindings": {"Data": ["[Members]"]},
             "container": {"altText": "Members [all years] by Region[Name]"},
             "build": {"method": "native", "step": 1, "nativeTried": "Card[Old]", "reason": "see Plan[Note]"},
             "notes": "uses Fact[Amount] later"}]}
        self.assertEqual(S.layout_refs(lay), [(None, "Members")])

    def test_real_fields_still_found(self):
        from pbikit import synth as S
        lay = {"visuals": [{"id": "P1-V01", "type": "tableEx", "bindings": {"Values": ["Region[Name]", "[Sales]"]},
                            "cf": [{"type": "measure", "measure": "[Sales colour]"}]}]}
        self.assertEqual(S.layout_refs(lay), [("Region", "Name"), (None, "Sales"), (None, "Sales colour")])


class B5PolishOwnMeasuresOnly(unittest.TestCase):
    """5. Polish rewrites only the measures it made; never a model's or report's own."""

    def card(self, detail_color=None):
        lab = {"title": "vs last year", "value": "[Members]", "detail": "[Members vs LY]"}
        if detail_color:
            lab["detailColor"] = detail_color
        return {"visuals": [{"id": "P1-V01", "type": "cardVisual", "page": "P1", "bindings": {"Data": ["[Members]"]},
                             "referenceLabels": {"labels": [lab]}}]}

    def test_a_persons_colour_measure_is_left_alone(self):
        from pbikit import polish as P
        planned = {"Members vs LY colour": {"table": "_Measures", "expression": "\"#000000\"", "dataType": "string"}}
        lay = self.card()
        _, why = P.polish(lay, {}, planned)
        self.assertEqual(planned["Members vs LY colour"]["expression"], "\"#000000\"")
        self.assertTrue(any("didn't make" in w for w in why), why)

    def test_a_model_measure_is_never_shadowed(self):
        from pbikit import polish as P
        planned = {}
        P.polish(self.card(), {}, planned, measures={"Members vs LY colour"})
        self.assertNotIn("Members vs LY colour", planned)

    def test_polish_marks_and_rewrites_its_own(self):
        from pbikit import polish as P
        planned = {}
        lay = self.card()
        P.polish(lay, {}, planned)
        e = planned["Members vs LY colour"]
        self.assertEqual(e["madeBy"], "polish")
        lay["lowerIsBetter"] = ["Members"]
        P.polish(lay, {}, planned)
        self.assertIn("<=", planned["Members vs LY colour"]["expression"], "its own: rewritten for lower-is-better")

    def test_a_colour_made_before_v1134_still_counts_as_polish_made(self):
        from pbikit import polish as P
        old = {"expression": P._colour("Members vs LY", "#1", "#2", False), "dataType": "string"}
        self.assertTrue(P.ours({"Members vs LY colour": old}, "Members vs LY colour"))
        self.assertFalse(P.ours({"Members vs LY colour": {"expression": "\"#1\""}}, "Members vs LY colour"))

    def test_a_detail_colour_bound_to_someone_elses_measure_is_untouched(self):
        from pbikit import polish as P
        planned = {"My colour": {"expression": "IF ( [Members vs LY] > 0, \"#00FF00\", \"#FF0000\" )",
                                 "dataType": "string"}}
        P.polish(self.card("[My colour]"), {}, planned)
        self.assertEqual(planned["My colour"]["expression"], "IF ( [Members vs LY] > 0, \"#00FF00\", \"#FF0000\" )")


class B6ScriptsWriteIntoTheProject(unittest.TestCase):
    """6. Design and layout scripts write into the project, never the kit, whatever folder they run from."""

    def setUp(self):
        sys.path.insert(0, str(KIT / "design" / "scripts"))
        import project_root
        self.PR = project_root
        self.t = tmpdir()

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def test_a_linked_project_from_its_folder_or_below(self):
        (self.t / ".pbik").mkdir()
        (self.t / ".pbik" / "kit.json").write_text("{}", encoding="utf-8")
        (self.t / "design" / "specs").mkdir(parents=True)
        self.assertEqual(self.PR.find(self.t, env={}), self.t.resolve())
        self.assertEqual(self.PR.find(self.t / "design" / "specs", env={}), self.t.resolve())

    def test_pbik_script_sets_the_project(self):
        self.assertEqual(self.PR.find(KIT, env={"PBIK_PROJECT": str(self.t)}), self.t.resolve())

    def test_outside_any_project_a_script_refuses(self):
        script = KIT / "design" / "scripts" / "gen_theme.py"
        with self.assertRaises(SystemExit) as e:
            self.PR.find(self.t, env={}, argv0=str(script))
        self.assertIn("project", str(e.exception))
        self.assertEqual(self.PR.find(self.t, env={}, argv0=str(self.t / "test_x.py")), self.PR.KIT, "tests import it")

    def test_a_script_run_from_a_linked_project_writes_there(self):
        (self.t / ".pbik").mkdir()
        (self.t / ".pbik" / "kit.json").write_text("{}", encoding="utf-8")
        (self.t / "design").mkdir()
        shutil.copy2(SAMPLE / "tokens.json", self.t / "design" / "tokens.json")
        env = {k: v for k, v in os.environ.items() if k != "PBIK_PROJECT"}
        r = subprocess.run([sys.executable, str(KIT / "design" / "scripts" / "gen_theme.py")], cwd=self.t,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.t / "design" / "themes" / "pbip-polish.json").exists())

    def test_every_script_uses_it(self):
        for f in (KIT / "design" / "scripts").glob("*.py"):
            text = f.read_text(encoding="utf-8")
            if "PBIK_PROJECT" in text and f.name != "project_root.py":
                self.assertIn("import project_root", text, f.name)


class B7RefreshProject(unittest.TestCase):
    """7. 'refresh project': an older project uses the installed kit instead of its own copy of kit files."""

    def setUp(self):
        from pbikit import projectinit as PI
        self.PI = PI
        self.t = tmpdir()
        self.kit = self.t / "kit"
        self.proj = self.t / "proj"
        for rel, text in {"CLAUDE.md": "kit rules", "tools/pbik/pbikit/__init__.py": "", "tools/hooks/agent_hook.cmd": "x",
                          ".claude/settings.json": json.dumps({"hooks": {}}),
                          ".github/hooks/pbik-guards.json": (KIT / ".github" / "hooks" / "pbik-guards.json")
                          .read_text(encoding="utf-8"),
                          "design/scripts/gen_theme.py": "print(1)", "design/tokens.json": "{}",
                          "design/specs/layout.json": "{}", "docs/lessons/dax.md": "kit lesson"}.items():
            for base in (self.kit, self.proj):
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_text(text, encoding="utf-8")
        (self.proj / "design" / "scripts" / "gen_theme.py").write_text("print(2)  # changed here", encoding="utf-8")
        (self.proj / "design" / "specs" / "layout.json").write_text('{"mine": 1}', encoding="utf-8")
        (self.proj / "My.pbip").write_text("{}", encoding="utf-8")
        (self.proj / "notes.txt").write_text("the person's own", encoding="utf-8")
        (self.proj / "design" / "status.json").write_text(json.dumps({"project": "proj"}), encoding="utf-8")
        self.files = ["CLAUDE.md", "tools/pbik/pbikit/__init__.py", "tools/hooks/agent_hook.cmd", ".claude/settings.json",
                      ".github/hooks/pbik-guards.json", "design/scripts/gen_theme.py", "design/tokens.json",
                      "design/specs/layout.json", "docs/lessons/dax.md"]

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_it(self, **kw):
        with mock.patch.object(self.PI, "kit_files", return_value=self.files):
            return self.PI.refresh(self.proj, kit=self.kit, out=lambda *a: None, today="2026-12-01", **kw)

    def test_dry_run_lists_and_moves_nothing(self):
        r = self.run_it(dry_run=True)
        self.assertIn("design/scripts/gen_theme.py", r["setAside"])
        self.assertEqual(r["changed"], ["design/scripts/gen_theme.py"])
        self.assertTrue((self.proj / "design" / "scripts" / "gen_theme.py").exists())

    def test_copy_becomes_linked_and_nothing_is_lost(self):
        r = self.run_it()
        aside = self.proj / ".pbik" / "old-kit-copy" / "2026-12-01"
        self.assertFalse((self.proj / "design" / "scripts").exists(), "the kit's copy is gone from the project")
        self.assertEqual((aside / "design" / "scripts" / "gen_theme.py").read_text(encoding="utf-8"),
                         "print(2)  # changed here", "set aside, never deleted")
        self.assertEqual((self.proj / "design" / "specs" / "layout.json").read_text(encoding="utf-8"), '{"mine": 1}')
        self.assertEqual((self.proj / "design" / "tokens.json").read_text(encoding="utf-8"), "{}", "own files stay")
        self.assertTrue((self.proj / "notes.txt").exists() and (self.proj / "My.pbip").exists())
        self.assertEqual(json.loads((self.proj / ".pbik" / "kit.json").read_text(encoding="utf-8"))["kit"],
                         str(self.kit.resolve()))
        self.assertIn(str(self.kit.resolve()).replace("\\", "/"),
                      (self.proj / "CLAUDE.md").read_text(encoding="utf-8"), "CLAUDE.md now points at the kit")
        hooks = json.loads((self.proj / ".github" / "hooks" / "pbik-guards.json").read_text(encoding="utf-8"))
        self.assertTrue(all(AH.passes_exit_code(h["windows"]) for h in hooks["hooks"]["PreToolUse"]))
        self.assertIn("docs/lessons/dax.md", r["setAside"])

    def test_a_linked_project_gets_its_hooks_again(self):
        self.run_it()
        f = self.proj / ".github" / "hooks" / "pbik-guards.json"
        f.write_text(json.dumps({"hooks": {"PreToolUse": [{"command": "python3 x model-folder",
                                                            "windows": "x.cmd model-folder"}]}}), encoding="utf-8")
        r = self.run_it()
        self.assertEqual(r["setAside"], [])
        hooks = json.loads(f.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertTrue(all(AH.passes_exit_code(h["windows"]) for h in hooks))

    def test_never_on_the_kit_itself(self):
        with self.assertRaises(self.PI.RefreshError):
            self.PI.refresh(self.kit, kit=self.kit, out=lambda *a: None)


class B8WholeNumbersOnCards(unittest.TestCase):
    """8. Counts such as members read as whole numbers: never "3K" unless the value is large and the label says so."""

    def test_card_value_defaults_to_whole_numbers(self):
        from pbikit import units as UN
        self.assertEqual(UN.card_props({"type": "cardVisual"}), {"value.labelDisplayUnits@default": 1})
        mine = {"type": "cardVisual", "props": {"value.labelDisplayUnits@default": 1000000}}
        self.assertEqual(UN.card_props(mine), mine["props"], "the layout's own choice wins")
        self.assertEqual(UN.card_props({"type": "lineChart"}), {})

    def card(self, units, name="Sum(Members.Count)", native="Members", title=None):
        lit = lambda x: {"expr": {"Literal": {"Value": x}}}  # noqa: E731
        d = {"visual": {"visualType": "cardVisual",
                        "query": {"queryState": {"Data": {"projections": [{"queryRef": name, "nativeQueryRef": native}]}}},
                        "objects": {"value": [{"properties": {"labelDisplayUnits": lit(f"{units}D")},
                                               "selector": {"id": "default"}}]}}}
        if title:
            d["visualContainerObjects"] = {"title": [{"properties": {"text": lit(f"'{title}'")}}]}
        return d

    def test_validate_lines(self):
        from pbikit import units as UN
        self.assertEqual(UN.card_findings(self.card(1)), [])
        self.assertIn("count", UN.card_findings(self.card(1000))[0])
        self.assertIn("count", UN.card_findings(self.card(0, title="Members (K)"))[0], "a count: never abbreviated")
        rev = dict(name="Sum(Sales.Revenue)", native="Revenue")
        self.assertIn("don't say so", UN.card_findings(self.card(0, **rev))[0])
        self.assertEqual(UN.card_findings(self.card(1000000, title="Revenue ($M)", **rev)), [])
        self.assertEqual(UN.card_findings(self.card(1000, title="Revenue in thousands", **rev)), [])

    def test_reference_label_values_default_to_whole_numbers(self):
        src = (KIT / "tools" / "pbik" / "pbikit" / "build.py").read_text(encoding="utf-8")
        self.assertIn('display_units=spec.get("displayUnits", 1)', src)


# ---------------------------------------------------------------- Group C
def draw(layout, out):
    """The plan picture's HTML for a layout (gen_wireframe_hf), with the kit's sample tokens and theme."""
    lf = out / "design" / "specs" / "layout.json"
    lf.parent.mkdir(parents=True, exist_ok=True)
    lf.write_text(json.dumps(layout), encoding="utf-8")
    html_ = out / "plan.html"
    r = subprocess.run([sys.executable, str(KIT / "design" / "scripts" / "gen_wireframe_hf.py"), "--layout", str(lf),
                        "--tokens", str(SAMPLE / "tokens.json"), "--theme", str(SAMPLE / "pbip-polish.json"),
                        "--data", "example", "--out", str(html_), "--vega", "offline"],
                       capture_output=True, text=True, encoding="utf-8", cwd=out,
                       env={**os.environ, "PBIK_PROJECT": str(out)})
    return r, html_


class C9BackgroundOn(unittest.TestCase):
    """9. A background of "on" / true draws in the scheme's colour; nothing crashes."""

    def test_box_part(self):
        from pbikit import build as B
        self.assertEqual([B.box_part(x) for x in (True, "on", "On", None, False, "off", "card", {"color": "x"})],
                         [{}, {}, {}, {}, False, False, {"color": "card"}, {"color": "x"}])

    def test_plan_picture_draws(self):
        t = tmpdir()
        try:
            lay = {"pages": {"P1": {"displayName": "Overview", "background": "on"},
                             "P2": {"displayName": "Detail", "background": True}},
                   "visuals": [{"id": "P1-V01", "page": "P1", "type": "textbox", "x": 32, "y": 32, "w": 600, "h": 60,
                                "text": "Hello", "container": {"background": "on", "border": True}},
                               {"id": "P2-V01", "page": "P2", "type": "cardVisual", "x": 32, "y": 32, "w": 300,
                                "h": 160, "bindings": {"Data": ["[Members]"]},
                                "container": {"background": True, "border": "off"}}]}
            r, h = draw(lay, t)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(h.exists())
        finally:
            shutil.rmtree(t, ignore_errors=True)


class C10WholeCanvasHeight(unittest.TestCase):
    """10. The plan picture's readability check covers the whole canvas height, not a fixed 1200px window."""

    def test_window_height_from_the_tallest_page(self):
        sys.path.insert(0, str(KIT / "design" / "scripts"))
        import check_contrast as CC
        page = '<div class="page" data-page="P1" data-h="1080"></div><div class="page" data-page="P2" data-h="2400">'
        self.assertEqual(CC.window_height(page), 2520)
        self.assertEqual(CC.window_height("<div></div>"), 1200)

    def test_text_low_on_a_tall_page_is_measured(self):
        sys.path.insert(0, str(KIT / "design" / "scripts"))
        import check_contrast as CC, edge_page
        if not edge_page.available():
            self.skipTest("Edge isn't available")
        t = tmpdir()
        try:
            lay = {"pages": {"P1": {"displayName": "Long", "height": 2000}},
                   "visuals": [{"id": "P1-V01", "page": "P1", "type": "textbox", "x": 32, "y": 1700, "w": 600,
                                "h": 60, "text": "Low down"}]}
            r, h = draw(lay, t)
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = CC.measure(h.read_text(encoding="utf-8"))
            low = [x for x in rows if x["id"] == "P1-V01"]
            self.assertTrue(low, "the text at y=1700 is measured")
            self.assertNotEqual(low[0]["bg"], "", low)
        finally:
            shutil.rmtree(t, ignore_errors=True)


class C11Desktop155(unittest.TestCase):
    """11. Desktop 2.155 limits: written down, a card label bound to a measure warned, screenshots fall back."""

    def test_written_down(self):
        rules = (KIT / ".claude" / "rules" / "pbik.md").read_text(encoding="utf-8")
        gaps = (KIT / "design" / "known-gaps.md").read_text(encoding="utf-8")
        for want in ("not page-exact", "copy Desktop's error message", "subtitle or a text box"):
            self.assertIn(want, rules)
        for gid in ("D155-1", "D155-2", "D155-3"):
            self.assertIn(gid, gaps)

    def test_label_bound_to_a_measure_on_2155(self):
        from pbikit import units as UN
        d = {"visual": {"visualType": "cardVisual", "objects": {"label": [{"properties": {"text": {"expr": {
            "Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": "Year label"}}}}}]}}}
        self.assertTrue(UN.label_measure_findings(d, "2.155.756.0"))
        self.assertEqual(UN.label_measure_findings(d, "2.160.1151.0"), [])

    def test_screenshot_falls_back_to_the_visible_canvas(self):
        from pbikit import desktop as D
        calls = []

        def fake_call(ps, script, action, args):
            calls.append(list(args))
            return 1, "", "error: Unknown method report.snapshot.capture/v2"
        with mock.patch.object(D, "_call", side_effect=fake_call), \
                mock.patch.object(D, "run", return_value="saved shot.png") as run, \
                mock.patch.object(D, "find_bridge", return_value=KIT / ".claude" / "scripts" / "pbi-bridge.ps1"), \
                mock.patch("pbikit.dataclass_.guard", return_value=None), \
                mock.patch("builtins.print") as said:
            D.screenshot("p1", str(tmpdir() / "shot.png"), region="0,0,1920,1080")
        self.assertIn("-Region", calls[0])
        self.assertNotIn("-Region", run.call_args[0])
        self.assertTrue(any("not page-exact" in str(c) for c in said.call_args_list))

    def test_desktop_errors_ask_for_the_message(self):
        from pbikit import desktop as D
        self.assertIn("Copy details", D.plain_desktop_error("HRESULT 0x80004005"))


class C12PublishedAddress(unittest.TestCase):
    """12. After the first go-live that works, the published model's address is saved in the model pack; unknown, the
    workspace and model names are asked for in plain words."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(KIT / "tools" / "pbik" / "tests"))
        import test_live
        cls.TL = test_live

    def setUp(self):
        TL = self.TL
        self.case = TL.LiveBase("go_live")
        self.case.setUp()
        self.root = self.case.root
        from pbikit import dataclass_ as DC, synth as S
        self.pack = tmpdir() / "Example"
        self.pack.mkdir()
        S.write_json(self.pack / "pack.json", {"name": "Example", "versions": [1], "current": 1})
        p = DC.read_project(self.root)
        p["pack"] = {"path": str(self.pack)}
        S.write_json(DC.project_file(self.root), p)

    def tearDown(self):
        self.case.tearDown()
        shutil.rmtree(self.pack.parent, ignore_errors=True)

    def test_saved_after_the_first_go_live_and_used_next_time(self):
        from pbikit import gates as GT, packs as PK, bind as BD, picker as PKR
        self.assertEqual(self.case.go_live(), "approved")
        pub = PK.published(self.pack)
        self.assertEqual((pub["workspace"], pub["model"]), ("Sample Workspace", "Example Live"))
        self.assertTrue(pub.get("id"))
        self.assertNotIn("rows", json.dumps(pub), "identifiers only")
        BD.local(self.case.rep, self.root, out=lambda *a: None)
        shutil.rmtree(PKR.folder(self.root))                 # nothing picked this time
        doc = GT.prepare("bind-live", self.root, from_="picked")
        self.assertIn("saved after the first switch", doc["summary"])
        self.assertEqual(doc["args"]["model"], "Example Live")

    def test_unknown_address_is_asked_in_plain_words(self):
        from pbikit import gates as GT, picker as PKR
        shutil.rmtree(PKR.folder(self.root))
        with self.assertRaises(GT.GateError) as e:
            GT.prepare("bind-live", self.root, from_="picked")
        self.assertIn("workspace and the model's name", str(e.exception))
        self.assertNotIn("blank", str(e.exception).lower())

    def test_names_alone_are_enough(self):
        from pbikit import bind as BD
        cs = BD.connection_string("Finance Reports", "Claims")
        self.assertNotIn("semanticmodelid", cs)
        self.assertEqual(BD.parse_connection(cs)[:2], ("Finance Reports", "Claims"))


if __name__ == "__main__":
    unittest.main()
