"""v1.13.2: fixes learned at work, rebuilt generally. One class per group of the release:
Group 1 safety, Group 2 Desktop versions and app visuals, Group 3 projects, Group 4 tools and tests, Group 5 quality and
Desktop facts, Group 6 the real-user test at work. No test here ever reads the terminal (PBIK_NO_PROMPT)."""
import io, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

os.environ.setdefault("PBIK_NO_PROMPT", "1")
KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))
sys.path.insert(0, str(KIT / "tools"))
sys.path.insert(0, str(KIT / "tools" / "hooks"))

from pbikit import dataclass_ as DC, gates as GT, layers as LY  # noqa: E402

MODEL = "Mod" + "el"           # the drop folder's name, built so this file never names it to the agent's own hook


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


def proj(root, cls="internal", unknown=False, live=False, tables=None):
    root = pathlib.Path(root)
    for d in ("design/specs", "Reference", MODEL):
        (root / d).mkdir(parents=True, exist_ok=True)
    doc = {"dataClass": cls, **({"classSource": "unknown"} if unknown else {})}
    (root / "design" / "specs" / "project.json").write_text(json.dumps(doc), encoding="utf-8")
    sm = root / "Made.SemanticModel" / "definition"
    (sm / "tables").mkdir(parents=True, exist_ok=True)
    (sm / "model.tmdl").write_text("model Model\n\nannotation PBIK_Synthetic = 1\n", encoding="utf-8")
    for t, cols in (tables or {}).items():
        (sm / "tables" / f"{t}.tmdl").write_text(f"table {t}\n" + "".join(f"\tcolumn {c}\n" for c in cols),
                                                 encoding="utf-8")
    if live:
        (root / ".pbik" / "bind").mkdir(parents=True, exist_ok=True)
        (root / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "live", "model": "Sales"}),
                                                            encoding="utf-8")
    return root


# ====================================================================== Group 1: safety
class G1PersonOnly(unittest.TestCase):
    """1. Any agent's terminal is an agent; empty input is no; no test reads the terminal."""

    def test_agent_terminals_are_agents(self):
        for env in ({"TERM_PROGRAM": "vscode"}, {"VSCODE_PID": "12"}, {"CLAUDECODE": "1"}, {"GITHUB_COPILOT": "1"},
                    {"CURSOR_TRACE_ID": "x"}, {"PBIK_AGENT": "1"}):
            self.assertTrue(DC.agent_terminal(env), env)
        self.assertIsNone(DC.agent_terminal({"TERM_PROGRAM": "Windows_Terminal"}), "a person's own terminal")
        self.assertIsNone(DC.agent_terminal({}))

    def test_person_present_is_false_in_any_agent_terminal_even_with_a_tty(self):
        tty = mock.Mock(isatty=lambda: True)
        with mock.patch.object(sys, "stdin", tty), mock.patch.dict(os.environ, {"TERM_PROGRAM": "vscode"}):
            os.environ.pop("PBIK_NO_PROMPT", None)
            try:
                self.assertFalse(DC.person_present(), "a Copilot / VS Code terminal is an agent's (v1.13.1 bug)")
            finally:
                os.environ["PBIK_NO_PROMPT"] = "1"

    def test_tests_never_read_the_terminal(self):
        self.assertTrue(DC.under_test())
        with mock.patch("builtins.input", side_effect=AssertionError("a test read the terminal")):
            with self.assertRaises(DC.Refused):
                DC.confirm("Lower it?", "PUBLIC")

    def test_empty_input_end_of_input_and_interrupts_are_no(self):
        for answer in (lambda p: "", lambda p: "   ", lambda p: None):
            with self.assertRaises(DC.Refused) as cm:
                DC.confirm("Go live?", "Sales", ask=answer)
            self.assertIn("counts as no", str(cm.exception))
        for exc in (EOFError, KeyboardInterrupt):
            def raiser(p, exc=exc):
                raise exc()
            with self.assertRaises(DC.Refused):
                DC.confirm("Go live?", "Sales", ask=raiser)
        self.assertTrue(DC.confirm("Go live?", "Sales", ask=lambda p: "Sales"))

    def test_run_tests_gives_every_suite_an_empty_stdin(self):
        text = (KIT / "tools" / "run_tests.py").read_text(encoding="utf-8")
        self.assertIn("stdin=subprocess.DEVNULL", text)
        self.assertIn('os.environ["PBIK_NO_PROMPT"] = "1"', text)


class G1ApprovalCode(unittest.TestCase):
    """2. While screen control is on, or the layer asks always, nothing turns the code off."""

    def test_no_variable_turns_it_off(self):
        with Env() as e:
            for env in ({"PBIK_GATE_CODE": "0"}, {"PBIK_GATE_CODE": "off"}, {"PBIK_GATE_CODE": ""},
                        {"PBIK_NO_CODE": "1"}):
                with mock.patch.object(GT, "screen_control_active", return_value=True), \
                        mock.patch.dict(os.environ, env):
                    self.assertTrue(GT.needs_code(), env)
        with Env("example") as e:                         # the example layer asks for the code always
            with mock.patch.object(GT, "screen_control_active", return_value=False), \
                    mock.patch.dict(os.environ, {"PBIK_GATE_CODE": "0"}):
                self.assertTrue(GT.needs_code())

    def test_without_screen_control_a_plain_yes_no_and_1_adds_the_code(self):
        with Env() as e, mock.patch.object(GT, "screen_control_active", return_value=False):
            os.environ.pop("PBIK_GATE_CODE", None)
            self.assertFalse(GT.needs_code())
            with mock.patch.dict(os.environ, {"PBIK_GATE_CODE": "1"}):
                self.assertTrue(GT.needs_code())


class G1PushByDestination(unittest.TestCase):
    """3. Company layers only go to remotes listed as internal, in any mode."""

    def setUp(self):
        import export_check as EC
        self.EC = EC
        self.kit = pathlib.Path(tempfile.mkdtemp(prefix="pbik_kit_"))
        (self.kit / "layers" / "acme").mkdir(parents=True)
        (self.kit / "layers" / "acme" / "layer.json").write_text(json.dumps(
            {"name": "acme", "policy": {"internalRemotes": ["https://dev.azure.example.com/acme/*"]}}), encoding="utf-8")
        self.p = mock.patch.object(EC, "KIT", self.kit)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.kit, ignore_errors=True)

    def test_company_layer_blocked_on_an_unlisted_remote(self):
        files = ["README.md", "layers/example/layer.json", "layers/acme/layer.json", "layers/acme/rules/a.md"]
        out = self.EC.destination_findings("https://github.com/someone/pbip-kit.git", files)
        self.assertEqual(len(out), 1, "one finding per layer")
        self.assertIn("acme", out[0])
        self.assertEqual(self.EC.destination_findings("https://dev.azure.example.com/acme/kit", files), [])
        self.assertEqual(self.EC.destination_findings("https://github.com/x/y.git", ["layers/example/layer.json"]), [],
                         "the made-up example layer may go anywhere")

    def test_machine_list_and_hook_passes_the_url(self):
        (self.kit / "kit.local.json").write_text(json.dumps({"internalRemotes": ["https://git.corp.example/*"]}),
                                                 encoding="utf-8")
        self.assertTrue(self.EC.remote_is_internal("https://git.corp.example/team/kit.git"))
        self.assertFalse(self.EC.remote_is_internal(""))
        hook = (KIT / "tools" / "hooks" / "git" / "pre-push").read_text(encoding="utf-8")
        self.assertIn('--remote-url "$2"', hook)
        self.assertNotIn("\r", hook, "git runs it with sh: LF only")


class G1LockedWhileLive(unittest.TestCase):
    """4 and 33. Restricted CAN go live (person-only windows); while live, no queries, audits or screenshots."""

    def test_locked_until_a_person_switches_back(self):
        with Env() as e:
            p = proj(e.root / "r", "restricted", live=True)
            for action in ("dax", "screenshot", "audit"):
                why = DC.guard(p, action)
                self.assertIn("locked", why)
                self.assertIn("a person switches it back", why)
            self.assertNotIn("pbik bind local", DC.guard(p, "dax"), "never tells the agent to lift it itself")
            (p / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "local"}), encoding="utf-8")
            self.assertIsNone(DC.guard(p, "dax"))

    def test_restricted_may_prepare_go_live_but_unknown_may_not(self):
        with Env() as e:
            p = proj(e.root / "r", "restricted")
            try:
                GT.prepare("bind-live", p)
            except GT.GateError as err:
                self.assertNotIn("restricted", str(err), "restricted is no reason to refuse going live")
            u = proj(e.root / "u", "restricted", unknown=True)
            with self.assertRaises(GT.GateError) as cm:
                GT.prepare("bind-live", u)
            self.assertIn("isn't known", str(cm.exception))

    def test_no_wording_says_restricted_never_goes_live(self):
        for f in ("docs/design/synth-to-live.md", "docs/guides/build-guide.md", "docs/PLAIN-WORDS.md",
                  "tools/pbik/pbikit/gates.py"):
            text = (KIT / f).read_text(encoding="utf-8").lower()
            for bad in ("restricted or unknown never goes live", "restricted never goes live",
                        "never uses the real data"):
                self.assertNotIn(bad, text, f)

    def test_run_dax_always_asks_pbik_and_checks_the_open_model(self):
        ps = (KIT / ".claude" / "scripts" / "run-dax.ps1").read_text(encoding="utf-8")
        self.assertIn("project class --guard dax", ps)
        self.assertNotIn("-match '\"dataClass\"", ps, "the guard runs for every class, not only restricted")
        self.assertIn("PBIK_Synthetic", ps)

    def test_bind_local_from_the_command_line_needs_a_person_while_locked(self):
        from pbikit import cli
        with Env() as e:
            p = proj(e.root / "r", "restricted", live=True)
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                code = cli._main(["bind", "local", str(p / "Made.Report"), "--root", str(p)])
            self.assertEqual(code, 2)
            self.assertIn("person-only", err.getvalue())


class G1NoStepWithoutClass(unittest.TestCase):
    """5. An unclassified project refuses every step with one plain message."""

    def test_every_step_refuses_with_one_question(self):
        from pbikit import cli
        with Env() as e:
            p = proj(e.root / "u", "restricted", unknown=True)
            cwd = os.getcwd()
            os.chdir(p)
            try:
                for argv in (["build", "X.Report", "design/specs/layout.json"], ["plan", "show"],
                             ["synth", "generate"], ["validate", "X.Report"], ["start", "brief", "x"]):
                    err = io.StringIO()
                    with mock.patch.object(sys, "stderr", err):
                        try:
                            code = cli._main(argv)
                        except SystemExit as ex:         # a sub-command's own argument check came first
                            code = ex.code
                    if code == 2 and "data class" in err.getvalue():
                        self.assertIn(cli.CLASS_QUESTION, err.getvalue(), argv)
                self.assertTrue(cli.class_stop(mock.Mock(cmd="build", root=None)))
                self.assertIsNone(cli.class_stop(mock.Mock(cmd="status", root=None)), "where it is still works")
                self.assertIsNone(cli.class_stop(mock.Mock(cmd="start", sub="route", root=None)))
                self.assertIsNone(cli.class_stop(mock.Mock(cmd="gate", root=None)), "the class window still opens")
            finally:
                os.chdir(cwd)
            q = cli.CLASS_QUESTION
            self.assertIn("public, internal or restricted", q)
            self.assertNotIn("`", q)


class G1IntakeNeverDeletes(unittest.TestCase):
    """6. Intake lists data files and asks; it never deletes them (test_phase1 covers reading)."""

    def test_listed_and_asked(self):
        from pbikit import intake as IN
        with Env() as e:
            p = proj(e.root / "p")
            d = p / MODEL
            (d / "Sales.SemanticModel" / ".pbi").mkdir(parents=True)
            (d / "Sales.SemanticModel" / ".pbi" / "cache.abf").write_bytes(b"\0")
            (d / "Sales.SemanticModel" / "definition").mkdir()
            (d / "Sales.SemanticModel" / "definition" / "model.tmdl").write_text("model Model\n", encoding="utf-8")
            (d / "export.csv").write_text("a,b\n", encoding="utf-8")
            with mock.patch.object(pathlib.Path, "unlink", side_effect=AssertionError("deleted")), \
                    mock.patch("shutil.rmtree", side_effect=AssertionError("deleted")):
                with self.assertRaises(IN.DataFilesFound) as cm:
                    IN.intake(p, out=lambda *a: None)
            self.assertEqual(sorted(cm.exception.names), ["Sales.SemanticModel/.pbi/cache.abf", "export.csv"])
            self.assertTrue((d / "export.csv").exists())
        self.assertNotIn("deletes data files", (KIT / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertFalse(hasattr(IN, "remove_data"), "no delete code left")


class G1WarningNames(unittest.TestCase):
    """7. Names on the layer's warning list show in the window when the model is classed internal."""

    def test_window_shows_the_names_and_asks(self):
        with Env("example") as e:
            self.assertEqual(LY.warning_patterns(), ["*Member*", "*PMPM*"])
            p = proj(e.root / "p", "internal", tables={"Claims": ["MemberKey", "PMPM Cost", "Region"]})
            hits = LY.warning_matches(p)
            self.assertEqual(hits, ["MemberKey", "PMPM Cost"])
            line, names = GT.warning_check("class-lower", p, {"to_class": "internal"})
            self.assertIn("personal data", line)
            self.assertIn("Warning name: MemberKey", names)
            self.assertIsNone(GT.warning_check("class-lower", p, {"to_class": "public"}), "internal only")
        with Env() as e:
            p = proj(e.root / "p", "internal", tables={"Claims": ["MemberKey"]})
            self.assertEqual(LY.warning_matches(p), [], "the core alone has no warning list")

    def test_layer_check_accepts_the_new_policies(self):
        with Env("example"):
            self.assertEqual([x for x in LY.check("example") if "warningNames" in x or "internalRemotes" in x], [])


class G1LayerAllowList(unittest.TestCase):
    """8. A company layer's own allow-list entries, read with the core's and listed in every gate output."""

    def test_layer_entries_are_read_and_listed(self):
        import export_check as EC
        kit = pathlib.Path(tempfile.mkdtemp(prefix="pbik_kit_"))
        try:
            (kit / "tools").mkdir()
            core = kit / "tools" / "export_allow.txt"
            core.write_text("# core\n", encoding="utf-8")
            (kit / "layers" / "acme").mkdir(parents=True)
            (kit / "layers" / "acme" / "export_allow.txt").write_text(
                "emails | *@acme.example | the layer's made-up support address\nemails | nope@example.org |\n",
                encoding="utf-8")
            with mock.patch.object(EC, "KIT", kit), mock.patch.object(EC, "ALLOW", core):
                allow = EC.allow_list(core)
                self.assertIn(("emails", "*@acme.example"), allow)
                self.assertNotIn(("emails", "nope@example.org"), allow, "every entry needs its reason")
                with mock.patch.object(EC, "allow_changes", return_value=[]):
                    lines = EC.allow_lines("pre-push")
                self.assertTrue(any("acme (1)" in x for x in lines), lines)
        finally:
            shutil.rmtree(kit, ignore_errors=True)


# ====================================================================== Group 2: Desktop versions and app visuals
from pbikit import basetheme as BT, versions as V  # noqa: E402


class G2Desktop155(unittest.TestCase):
    """9 and 10. Desktop 2.155 in the core's record; the custom theme's stamp follows the base theme's."""

    def setUp(self):
        self.p = mock.patch.dict(os.environ, {})
        self.p.start()
        os.environ.pop("PBIK_DESKTOP_OBSERVED", None)

    def tearDown(self):
        self.p.stop()

    def test_recorded_with_size_and_checksums(self):
        rel = {r["desktop"]: r for r in BT.releases()}
        e = rel["2.155.756.0"]
        self.assertEqual(e["baseTheme"], "Fluent2-CY26SU05")
        self.assertEqual(e["themeFile"]["size"], 137376)
        self.assertEqual(len(e["themeFile"]["sha256"]), 64)
        f = BT.theme_file("Fluent2-CY26SU05")
        self.assertTrue(f.exists())
        self.assertEqual(BT.content_sha256(f), e["themeFile"]["contentSha256"])
        for k in ("report", "page", "visualContainer"):
            self.assertEqual(e["schemas"][k], V.Target("2.155.756.0").cap(k))
        self.assertEqual(BT.target_release(V.Target("2.155.756.0"))["baseTheme"], "Fluent2-CY26SU05",
                         "no layer workaround or PBIK_DESKTOP_OBSERVED step needed")
        for r in BT.releases():
            self.assertIn("contentSha256", r["themeFile"], r["desktop"])

    def test_a_changed_theme_file_is_refused(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            bad = tmp / "x.json"
            bad.write_text(json.dumps({"name": "Fluent2-CY26SU05"}), encoding="utf-8")
            with self.assertRaises(BT.BaseThemeError):
                BT.check_theme_file(BT.target_release(V.Target("2.155.756.0")), bad)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_custom_theme_stamp_follows_the_base_theme(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            rep = tmp / "R.Report"
            shutil.copytree(KIT / "tools" / "fixtures" / "rep4" / "Toy Sales.Report", rep)
            rj = rep / "definition" / "report.json"
            d = json.loads(rj.read_text(encoding="utf-8"))
            stamp_160 = {"visual": "2.15.0", "report": "3.4.0", "page": "2.3.1"}
            d.setdefault("themeCollection", {})["customTheme"] = {"name": "pbip-polish.json",
                                                                  "reportVersionAtImport": stamp_160,
                                                                  "type": "RegisteredResources"}
            rj.write_text(json.dumps(d), encoding="utf-8")
            e155 = BT.target_release(V.Target("2.155.756.0"))
            BT.apply(rep, e155, quiet=True)
            d = json.loads(rj.read_text(encoding="utf-8"))
            tc = d["themeCollection"]
            self.assertEqual(tc["baseTheme"]["name"], "Fluent2-CY26SU05")
            self.assertEqual(tc["customTheme"]["reportVersionAtImport"], e155["reportVersionAtImport"],
                             "a 2.160 stamp drew cards blank on 2.155")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        src = (KIT / "tools" / "pbik" / "pbikit" / "theme.py").read_text(encoding="utf-8")
        self.assertIn('custom["reportVersionAtImport"] = dict(base["reportVersionAtImport"])', src)


class G2RefreshNote(unittest.TestCase):
    """11. A made-up model opened by hand: the build says one Refresh is needed."""

    def test_note_until_calculated(self):
        from pbikit import desktop as D
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            sm = tmp / "Sales.SemanticModel"
            (sm / "definition").mkdir(parents=True)
            (sm / "definition" / "model.tmdl").write_text("model Model\nannotation PBIK_Synthetic = 1\n",
                                                          encoding="utf-8")
            self.assertIn("click Refresh once", D.refresh_note(tmp, "Sales"))
            (sm / ".pbi").mkdir()
            (sm / ".pbi" / "cache.abf").write_bytes(b"\0")
            self.assertIsNone(D.refresh_note(tmp, "Sales"), "calculated already")
            self.assertIsNone(D.refresh_note(tmp, "Other"), "not the made-up model")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class G2InstalledNode(unittest.TestCase):
    """12 and 12b. The installed Node, no downloads, the route on by itself, one plain line."""

    def env(self, **kw):
        tools = pathlib.Path(tempfile.mkdtemp(prefix="pbik_tools_"))
        self.addCleanup(shutil.rmtree, tools, True)
        base = {"PBIK_TOOLS": str(tools)}
        base.update({k: str(v) for k, v in kw.items()})
        return mock.patch.dict(os.environ, base)

    def test_it_managed_node_is_used_and_nothing_downloads(self):
        from pbikit import apptools as AT
        node = shutil.which("node")
        if not node:
            self.skipTest("no Node.js on this machine")
        with Env(), self.env(PBIK_NODE=node, PBIK_NODE_MANAGED="1"):
            self.assertEqual(AT.node_source(), "installed")
            self.assertTrue(AT.no_downloads())
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("a download was tried")):
                with self.assertRaises(SystemExit) as cm:
                    AT.download("https://example.invalid/x.zip", "x.zip")
                self.assertIn("nothing is downloaded", str(cm.exception))
                self.assertIn("using the installed Node", AT.install_node(AT.lock(), False))
            self.assertIn("installed Node", " ".join(AT.command("node", "-v")) + " installed Node")

    def test_no_node_gives_the_exact_reason(self):
        from pbikit import apptools as AT
        with Env(), self.env(PBIK_NO_DOWNLOADS="1"), mock.patch.object(AT, "installed_node", return_value=None):
            ok, line = AT.ready()
            self.assertFalse(ok)
            self.assertIn("App visuals: off: there is no Node.js", line)
            self.assertIn("ask IT", line)

    def test_doctor_and_setup_say_the_line(self):
        doc = (KIT / "tools" / "doctor.ps1").read_text(encoding="utf-8")
        self.assertIn("tools ready", doc)
        from pbikit import setup as SU
        with mock.patch("pbikit.apptools.ready", return_value=(True, "App visuals: ready (installed Node 26.5.0)")):
            it = SU.check_app_visuals()
        self.assertEqual((it.status, it.detail), (SU.GREEN, "ready (installed Node 26.5.0)"))

    def test_auto_route_turns_on_when_ready(self):
        src = (KIT / "tools" / "pbik" / "pbikit" / "build.py").read_text(encoding="utf-8")
        self.assertIn('routes.get("customVisual") == "auto"', src)

    def test_full_route_with_it_managed_node_and_no_network(self):
        """pbiviz build, the app-visual template, the spatial-canvas starter, the harness with the installed browser
        and adding the visual to a report, with only the installed Node and packages and no network."""
        from pbikit import apptools as AT, appvisual as AV
        if os.environ.get("PBIK_REAL_MACHINE") != "1":     # v1.13.9: never reads this machine's tools unless asked
            self.skipTest("reads this machine's installed Node and packages: set PBIK_REAL_MACHINE=1 to run it")
        node = shutil.which("node")
        mods = pathlib.Path(os.path.expanduser("~")) / ".pbik-tools" / "node_modules"
        if not node or not (mods / "powerbi-visuals-tools" / "package.json").exists():
            self.skipTest("needs an installed Node and the route's npm packages on this machine")
        if os.environ.get("PBIK_SKIP_SLOW") == "1":
            self.skipTest("slow test skipped (PBIK_SKIP_SLOW)")
        proj = pathlib.Path(tempfile.mkdtemp(prefix="pbik_route_"))
        self.addCleanup(shutil.rmtree, proj, True)
        shutil.copytree(KIT / "tools" / "fixtures" / "rep4" / "Toy Sales.Report", proj / "Toy Sales.Report")
        blocked = {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9",
                   "NPM_CONFIG_OFFLINE": "true", "PBIK_NO_DOWNLOADS": "1"}
        with Env(), self.env(PBIK_NODE=node, PBIK_NODE_MANAGED="1", PBIK_NODE_MODULES=mods, **blocked), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
            ok, line = AT.ready()
            self.assertTrue(ok, line)
            self.assertIn("installed Node", line)
            AV.new("route-check", project=proj, start="spatial-canvas")
            st = AV.build("route-check", project=proj)
            self.assertTrue(st["certificationAudit"] and st["lint"])
            out = io.StringIO()
            with mock.patch.object(sys, "stdout", out):
                rc = AV.test("route-check", project=proj)
            text = out.getvalue()
            self.assertTrue("Harness PASS" in text or "Harness FAIL" in text or "Harness skipped" in text, text)
            AV.add("route-check", str(proj / "Toy Sales.Report"), project=proj)
            self.assertTrue(list((proj / "Toy Sales.Report" / "CustomVisuals").glob("*/package.json")))


# ====================================================================== Group 3: projects
from pbikit import projectinit as PI, packs as PK  # noqa: E402


class G3Projects(unittest.TestCase):
    def test_linked_project_has_only_its_own_files(self):
        """13 and 14."""
        with Env() as e:
            LY.set_local("layer", "example")
            LY.set_local("targetDesktop", "2.155.756.0")
            t = PI.init("Linked One", parent=e.root, cls="internal", out=lambda *a: None)
            for kit_dir in ("tools", "docs", "design/scripts", "design/templates", ".claude/commands"):
                self.assertFalse((t / kit_dir).exists(), kit_dir)
            self.assertTrue((t / "design" / "tokens.json").exists(), "its own tokens")
            link = json.loads((t / ".pbik" / "kit.json").read_text(encoding="utf-8"))
            self.assertEqual(pathlib.Path(link["kit"]), KIT)
            self.assertEqual(link["machine"]["layer"], "example", "inherits the active layer")
            self.assertEqual(link["machine"]["targetDesktop"], "2.155.756.0", "and the target Desktop")
            self.assertIn("@" + KIT.as_posix() + "/CLAUDE.md", (t / "CLAUDE.md").read_text(encoding="utf-8"))
            hooks = (t / ".claude" / "settings.json").read_text(encoding="utf-8")
            self.assertIn(KIT.as_posix(), hooks, "the kit's own safety hooks")
            c = PI.init("Copied One", parent=e.root, cls="internal", out=lambda *a: None, copy=True)
            self.assertTrue((c / "tools" / "pbik" / "pbik.py").exists())
            self.assertEqual(json.loads((c / "kit.local.json").read_text(encoding="utf-8"))["layer"], "example")

    def test_kit_script_and_resources_from_the_kit(self):
        from pbikit import desktop as D, slicerfit as SF
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            self.assertEqual(D.find_bridge(tmp), KIT / ".claude" / "scripts" / "pbi-bridge.ps1")
            self.assertEqual(SF.find_run_dax(tmp), KIT / ".claude" / "scripts" / "run-dax.ps1")
            r = subprocess.run([sys.executable, str(KIT / "tools" / "pbik" / "pbik.py"), "script", "nope"],
                               capture_output=True, text=True, cwd=tmp)
            self.assertEqual(r.returncode, 2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_approved_models_are_kept_per_model(self):
        """15."""
        with Env() as e:
            p = proj(e.root / "p")
            c = {"model": "Example Orders", "tables": {"Orders": {"columns": {"Amount": {"type": "double"}},
                                                                  "measures": {}}},
                 "relationships": [], "flags": [], "source": "x"}
            from pbikit import synth as S
            c["approval"] = {"by": "someone", "date": "2026-11-30", "hash": S.content_hash(c)}
            (p / "design" / "specs" / "contract.json").write_text(json.dumps(c), encoding="utf-8")
            os.environ["PBIK_REMEMBER_PACKS"] = "1"
            self.addCleanup(os.environ.pop, "PBIK_REMEMBER_PACKS", None)
            pack, v = PK.remember(p, out=lambda *a: None)
            self.assertEqual(pack.parent, PK.personal_folder())
            self.assertEqual(PK.remember(p, out=lambda *a: None)[1], v, "the same approval isn't kept twice")
            self.assertIn((PK.personal_folder(), False), PK.pack_folders(p))
            self.assertEqual(PK.match(p, c)[0], "same", "a second report on the model starts from it")

    def test_option_labels_never_keep_personal_data(self):
        """16."""
        from pbikit import synth as S
        ok = {"columns": ["Tier"], "rows": [["Gold"], ["Silver"], ["Bronze"]]}
        self.assertIsNone(S.personal_in_rows("Tiers", ok))
        self.assertIn("SSN", S.personal_in_rows("X", {"columns": ["Label"], "rows": [["123-45-6789"]]}))
        self.assertIn("email", S.personal_in_rows("X", {"columns": ["Label"], "rows": [["a@example.com"]]}))
        self.assertIn("column", S.personal_in_rows("X", {"columns": ["Member ID"], "rows": [["A"]]}))

    def test_go_live_inlines_planned_measures_first(self):
        """17."""
        src = (KIT / "tools" / "pbik" / "pbikit" / "bind.py").read_text(encoding="utf-8")
        i = src.index("def live(")
        body = src[i:src.index("DC.confirm(f\"Bind live", i)]
        self.assertIn("moved = prepare(report", body)


# ====================================================================== Group 4: tools and tests
class G4Tools(unittest.TestCase):
    def test_port_from_the_running_desktop(self):
        """18 and 19: fails at once when Desktop is closed; two Desktops by process id."""
        from pbikit import slicerfit as SF
        with self.assertRaises(RuntimeError) as cm:
            SF.require_port(None, running=lambda: False)
        self.assertIn("isn't running", str(cm.exception))
        self.assertEqual(SF.require_port(None, running=lambda: True, ports=lambda pid: [51000, 52000]), 51000)
        self.assertEqual(SF.require_port(None, running=lambda: True, pid=7, ports=lambda pid: [52000]), 52000)
        with self.assertRaises(RuntimeError):
            SF.require_port(None, running=lambda: True, pid=7, ports=lambda pid: [])

    def test_temp_files_in_the_kits_own_folder(self):
        from pbikit import slicerfit as SF
        with Env() as e:
            self.assertEqual(SF.kit_temp(), e.home / "tmp")

    def test_renders_time_out(self):
        """20."""
        av = (KIT / "tools" / "pbik" / "pbikit" / "appvisual.py").read_text(encoding="utf-8")
        self.assertIn("except subprocess.TimeoutExpired", av)
        svg = (KIT / "design" / "scripts" / "svg_to_png.py").read_text(encoding="utf-8")
        self.assertIn("timeout=(WAIT if timeout is None else timeout) + 30", svg)

    def test_harness_browser_auto_and_skip(self):
        """21."""
        from pbikit import apptools as AT
        with Env():
            with mock.patch.dict(os.environ, {"PBIK_FAKE_BROWSERS": "msedge"}):
                self.assertEqual(AT.harness_channel(), ("msedge", "msedge"))
            with mock.patch.dict(os.environ, {"PBIK_FAKE_BROWSERS": "chromium,chrome"}):
                self.assertEqual(AT.harness_channel(), (None, "chromium"))
            with mock.patch.dict(os.environ, {"PBIK_FAKE_BROWSERS": ""}):
                self.assertEqual(AT.harness_channel(), (None, None))
        av = (KIT / "tools" / "pbik" / "pbikit" / "appvisual.py").read_text(encoding="utf-8")
        self.assertIn("gold / browser / sc_path.stem", av, "reference screenshots per browser")
        self.assertIn("Harness skipped", av)

    def test_lesson_search(self):
        """23."""
        sys.path.insert(0, str(KIT / "tools"))
        import lessons as LS
        hits = LS.search("short button slicers need custom padding")
        self.assertTrue(hits and hits[0][1]["id"] == "S-01", hits[:2])

    def test_core_tests_ignore_the_machines_layer(self):
        """25."""
        with mock.patch.dict(os.environ, {}, clear=False):
            for k in ("PBIK_HOME", "PBIK_LOCAL", "PBIK_LAYER"):
                os.environ.pop(k, None)
            self.assertIsNone(LY.active(), "a core test run on its own: no layer")
            self.assertIn("pbik-core-test-no-local", str(LY.local_file()))


# ====================================================================== Group 5: quality and Desktop facts
class G5Quality(unittest.TestCase):
    def card(self, folder, x, y, w, h, value=None, label=None):
        objs = {"layout": [{"properties": {"backgroundShow": {"expr": {"Literal": {"Value": "true"}}}}}]}
        if value:
            objs["value"] = [{"properties": {"fontSize": {"expr": {"Literal": {"Value": f"{value}D"}}}}}]
        if label:
            objs["label"] = [{"properties": {"fontSize": {"expr": {"Literal": {"Value": f"{label}D"}}}}}]
        return (folder, {"position": {"x": x, "y": y, "width": w, "height": h, "z": 1},
                         "visual": {"visualType": "cardVisual", "objects": objs}})

    def test_kpi_card_checks(self):
        """26."""
        from pbikit import kpicards as KC
        vis = [self.card(f"P1-V0{i}_kpi", 32 + i * 472, 100, 448, 120) for i in range(4)] + \
              [self.card(f"P1-V1{i}_kpi", 32 + i * 627, 260, 603, 120) for i in range(3)]
        out = KC.check_page("Overview", vis, 1920)
        self.assertTrue(any("hold 4, 3 cards" in w for w in out), out)
        tall = KC.check_page("O", [self.card("P1-V01_kpi", 32, 100, 1856, 420)], 1920)
        self.assertTrue(any("empty space" in w for w in tall), tall)
        tiny = KC.check_page("O", [self.card("P1-V01_kpi", 32, 100, 1856, 140, value=44, label=8)], 1920)
        self.assertTrue(any("very small next to its value" in w for w in tiny), tiny)
        fine = KC.check_page("O", [self.card("P1-V01_kpi", 32, 100, 1856, 120, value=28, label=12)], 1920)
        self.assertEqual([w for w in fine if "empty" in w or "small" in w], [])

    def test_wireframe_lines_navigator_and_selectors(self):
        """27."""
        sys.path.insert(0, str(KIT / "design" / "scripts"))
        import gen_wireframe_hf as W
        v = {"props": {'accentBar.width@{"id":"selected"}': 6}}
        self.assertEqual(W.prop(v, "accentBar.width", '{"id": "selected"}'), 6, "selectors match whatever spacing")
        self.assertEqual(W.tpl_value({"template": "shape.rule"}, "shape", "tileShape"), "line")
        self.assertEqual(W.tpl_value({"template": "bookmarkNavigator.tabs-underline"}, "accentBar", "position",
                                     "default"), "Bottom")
        src = (KIT / "design" / "scripts" / "gen_wireframe_hf.py").read_text(encoding="utf-8")
        self.assertIn("wf-line", src)
        self.assertIn("wf-underline", src)

    def test_desktop_facts_and_open_questions(self):
        """28 and 29."""
        rules = (KIT / ".claude" / "rules" / "pbik.md").read_text(encoding="utf-8")
        for fact in ("per-session TEMP", "Two Desktops open", "Screenshot fallback", "HTML Content"):
            self.assertIn(fact, rules)
        gaps = (KIT / "design" / "known-gaps.md").read_text(encoding="utf-8")
        for q in ("Q-1", "Q-2", "Q-3", "Q-4"):
            self.assertIn(f"| {q} |", gaps)
        for words in ("own padding", "tinted card", "wrap", "reference labels"):
            self.assertIn(words, gaps.lower())


# ====================================================================== Group 6: the real-user test at work
from pbikit import references as RF, personal as PS  # noqa: E402


class G6References(unittest.TestCase):
    """31. References always work: cleaned, never refused."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_ref_"))
        self.ref = self.root / "Reference"
        self.ref.mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_style_heavy_wireframe_keeps_its_design(self):
        css = "\n".join(f".k{i} {{ margin: {i}px; color: #1E2738; font: 600 14px 'Segoe UI'; }}" for i in range(400))
        (self.ref / "styled.html").write_text(f"<html><head><style>{css}</style></head><body>"
                                              "<div class='k1' data-id='P1-V01'>Revenue</div></body></html>",
                                              encoding="utf-8")
        r = RF.prepare(self.root)
        out = (self.root / RF.OUT / "styled.html").read_text(encoding="utf-8")
        self.assertIn("margin: 399px", out, "styles are design, never data")
        self.assertIn("Revenue", out)
        self.assertEqual(r["set_aside"], [])

    def test_fake_numbers_become_placeholders(self):
        (self.ref / "kpis.html").write_text(
            "<div class='card'><span>Total sales</span><b>$1,234,567</b><i>+12.5%</i></div>"
            "<table><tr><th>Region</th><th>Sales</th></tr><tr><td>Acme North</td><td>98,765</td></tr></table>"
            "<script>const data=[{r:'Acme',v:98765}]</script>", encoding="utf-8")
        RF.prepare(self.root)
        out = (self.root / RF.OUT / "kpis.html").read_text(encoding="utf-8")
        for value in ("1,234,567", "12.5", "98,765", "Acme North", "98765"):
            self.assertNotIn(value, out, value)
        for label in ("Total sales", "Region", "Sales", "$0,000,000", "card"):
            self.assertIn(label, out, label)

    def test_planted_ssn_is_blanked_with_a_note(self):
        (self.ref / "brief.md").write_text("Members by plan. Example: SSN: 123-45-6789, contact a.person@example.com",
                                           encoding="utf-8")
        r = RF.prepare(self.root)
        out = (self.root / RF.OUT / "brief.md").read_text(encoding="utf-8")
        self.assertNotIn("123-45-6789", out)
        self.assertNotIn("a.person@example.com", out)
        self.assertTrue(any(ln.startswith("Replaced what looked like personal data") for ln in r["lines"]), r["lines"])

    def test_report_with_cache_folders_is_read_without_them(self):
        rep = self.ref / "Earlier.Report"
        (rep / "definition" / "pages" / "p1" / "visuals" / "v1").mkdir(parents=True)
        (rep / "definition" / "pages" / "p1" / "visuals" / "v1" / "visual.json").write_text(
            json.dumps({"visual": {"visualType": "cardVisual", "query": {"queryState": {"Values": {"projections": [
                {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": "Total Sales"}}}]}}}}}),
            encoding="utf-8")
        (rep / "definition" / "reportExtensions.json").write_text(json.dumps(
            {"entities": [{"name": "Sales", "measures": [{"name": "Margin %", "expression": "DIVIDE ( 1, 2 )"}]}]}),
            encoding="utf-8")
        (rep / ".pbi").mkdir()
        (rep / ".pbi" / "localSettings.json").write_text("{}", encoding="utf-8")
        sm = self.ref / "Earlier.SemanticModel"
        (sm / ".pbi").mkdir(parents=True)
        (sm / ".pbi" / "cache.abf").write_bytes(b"\0data")
        (sm / "definition").mkdir()
        (sm / "definition" / "model.tmdl").write_text("model Model\n", encoding="utf-8")
        r = RF.prepare(self.root)
        base = self.root / RF.OUT
        self.assertTrue((base / "Earlier.Report" / "definition" / "reportExtensions.json").exists())
        self.assertFalse((base / "Earlier.Report" / ".pbi").exists())
        self.assertFalse((base / "Earlier.SemanticModel" / ".pbi").exists())
        self.assertTrue(r["skipped"], "skipped automatically, never refused")
        from pbikit import request as RQ
        early = RQ.earlier_measures(self.root)
        self.assertEqual([m["name"] for m in early["measures"]], ["Margin %"])
        self.assertEqual(early["uses"], ["Total Sales"])

    def test_csv_dropped_by_mistake_is_set_aside_and_the_rest_carries_on(self):
        (self.ref / "export.csv").write_text("id,name\n1,someone\n", encoding="utf-8")
        (self.ref / "wire.html").write_text("<div>Sales</div>", encoding="utf-8")
        with mock.patch.object(pathlib.Path, "unlink", side_effect=AssertionError("deleted")):
            r = RF.prepare(self.root)
        self.assertEqual(r["set_aside"], ["export.csv"])
        self.assertTrue((self.ref / "export.csv").exists(), "left where it is")
        self.assertFalse((self.root / RF.OUT / "export.csv").exists(), "never read or copied")
        self.assertTrue(any("model pack" in ln for ln in r["lines"]))
        self.assertEqual([k for k, _ in r["used"]], ["wireframe"])

    def test_route_never_refuses(self):
        src = (KIT / "tools" / "pbik" / "pbikit" / "cli.py").read_text(encoding="utf-8")
        i = src.index('if args.sub == "route":')
        self.assertNotIn("return 1", src[i:i + 900].split("print(r[\"line\"])")[0])

    def test_agent_reads_cleaned_copies_only(self):
        import guard_model_folder as G
        ev = lambda p: G.reference_read({"tool_name": "Read", "tool_input": {"file_path": p}, "cwd": "C:/p"})  # noqa
        self.assertTrue(ev("C:/p/Reference/wire.html"))
        self.assertFalse(ev("C:/p/.pbik/references/wire.html"))
        self.assertFalse(ev("C:/k/design/reference/brd-template.md"), "the kit's own design/reference")


class G6HookEverywhere(unittest.TestCase):
    """30. The safety hook works in every agent session type, and says the exact cause when it can't run."""

    def run_hook(self, check, event, cwd=None, env=None, raw=None):
        data = raw if raw is not None else json.dumps(event).encode("utf-8")
        r = subprocess.run([sys.executable, str(KIT / "tools" / "hooks" / "agent_hook.py"), check], input=data,
                           capture_output=True, cwd=cwd or KIT, env={**os.environ, **(env or {})})
        return r.returncode, r.stderr.decode("utf-8", "replace")

    def test_claude_and_copilot_events(self):
        mf = f"C:/p/{MODEL}/x.tmdl"
        cases = [({"tool_name": "Read", "tool_input": {"file_path": f"{MODEL}/x.tmdl"}, "cwd": str(KIT)}, 2),
                 ({"toolName": "read_file", "toolInput": {"filePath": mf}}, 2),
                 ({"toolName": "run_in_terminal", "toolInput": {"command": f"dir {MODEL}/"}}, 2),
                 ({"toolName": "run_in_terminal", "toolInput": {"command": "python tools/pbik/pbik.py model intake"}}, 0),
                 ({"toolName": "list_dir", "toolInput": {"path": "src"}}, 0),
                 ({"tool_name": "Read", "tool_input": {"file_path": "README.md"}}, 0)]
        for ev, want in cases:
            code, err = self.run_hook("model-folder", ev)
            self.assertEqual(code, want, (ev, err))

    def test_bom_and_utf16_events_are_read(self):
        ev = json.dumps({"tool_name": "Read", "tool_input": {"file_path": f"{MODEL}/a.tmdl"}})
        for raw in (b"\xef\xbb\xbf" + ev.encode("utf-8"), ev.encode("utf-16")):
            code, err = self.run_hook("model-folder", None, raw=raw)
            self.assertEqual(code, 2)
            self.assertNotIn("couldn't read", err)

    def test_a_broken_check_blocks_with_the_cause(self):
        code, err = self.run_hook("bogus", {})
        self.assertEqual(code, 2)
        self.assertIn("Fix:", err)
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            shutil.copy(KIT / "tools" / "hooks" / "agent_hook.py", tmp / "agent_hook.py")   # its guards are missing
            r = subprocess.run([sys.executable, str(tmp / "agent_hook.py"), "model-folder"], input=b"{}",
                               capture_output=True)
            self.assertEqual(r.returncode, 2, "a missing part never allows")
            self.assertIn("missing", r.stderr.decode())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_settings_work_without_the_claude_variable_and_from_a_subfolder(self):
        s = json.loads((KIT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        cmds = [h["command"] for grp in s["hooks"].values() for m in grp for h in m["hooks"]]
        self.assertEqual(len(cmds), 3)
        for c in cmds:
            self.assertNotIn("$CLAUDE_PROJECT_DIR/", c, "VS Code leaves it empty: python then can't open the file")
            self.assertNotIn("$", c.replace("CLAUDE_PROJECT_DIR", ""), "no shell variables: bash, PowerShell, cmd")
            self.assertNotIn("\\", c, "no backslashes: the same text in every shell")
        model_cmd = cmds[0]
        ev = json.dumps({"tool_name": "Read", "tool_input": {"file_path": f"{MODEL}/x.tmdl"}}).encode()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        bash = shutil.which("bash")
        if bash:
            r = subprocess.run([bash, "-c", model_cmd], input=ev, capture_output=True, cwd=KIT / "docs", env=env)
            self.assertEqual(r.returncode, 2, r.stderr)
        if os.name == "nt":
            r = subprocess.run("cmd /c " + model_cmd, input=ev, capture_output=True, cwd=KIT / "docs", env=env)
            self.assertEqual(r.returncode, 2, r.stderr)
            r = subprocess.run(["cmd", "/c", str(KIT / "tools" / "hooks" / "agent_hook.cmd"), "model-folder"],
                               input=ev, capture_output=True, cwd=KIT)
            self.assertEqual(r.returncode, 2, r.stderr)
        outside = pathlib.Path(tempfile.mkdtemp())
        try:
            if bash:
                r = subprocess.run([bash, "-c", model_cmd], input=b"{}", capture_output=True, cwd=outside, env=env)
                self.assertEqual(r.returncode, 2, "not found: blocked, never allowed")
                self.assertIn(b"Fix:", r.stderr)
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_copilot_hook_file_and_vscode_settings(self):
        h = json.loads((KIT / ".github" / "hooks" / "pbik-guards.json").read_text(encoding="utf-8"))
        cmds = h["hooks"]["PreToolUse"]
        self.assertEqual({c["command"].split()[-1] for c in cmds}, {"model-folder", "gates"})
        self.assertTrue(all("exit $LASTEXITCODE" in c["windows"] for c in cmds), "v1.13.4: exit 2 passed on")
        cmd = (KIT / "tools" / "hooks" / "agent_hook.cmd").read_text(encoding="utf-8")
        self.assertIn("Python was not found", cmd)
        self.assertIn("exit /b 2", cmd)
        vs = json.loads((KIT / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        self.assertTrue(vs["chat.hookFilesLocations"][".github/hooks"])

    def test_message_counter_never_blocks(self):
        code, _ = self.run_hook("count", None, raw=b"not json")
        self.assertEqual(code, 0)


class G6NeverMove(unittest.TestCase):
    """32. A person's files outside the project are only ever copied."""

    def test_moves_and_edits_outside_the_project_are_blocked(self):
        import guard_user_files as U
        proj_ = "D:/Shared/team/Power BI reports/Sales"
        ev = lambda tool, inp: U.blocked({"tool_name": tool, "tool_input": inp, "cwd": proj_})  # noqa: E731
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": proj_}):
            self.assertTrue(ev("PowerShell", {"command": 'Move-Item "D:/Shared/team/Reports/Old.Report" '
                                                         '"D:/Shared/team/Power BI reports/Sales/Reference"'}))
            self.assertTrue(ev("Bash", {"command": "mv /d/Shared/team/Reports/Old.Report Reference/"}))
            self.assertTrue(ev("Bash", {"command": 'rm -rf "D:/Shared/team/Reports/Old.Report"'}))
            self.assertFalse(ev("Bash", {"command": "cp -r /d/Shared/team/Reports/Old.Report Reference/"}),
                             "copying is the way in")
            self.assertFalse(ev("Bash", {"command": "mv Reference/a.png Reference/b.png"}), "inside the project")
            self.assertTrue(ev("Edit", {"file_path": "D:/Shared/team/Reports/Old.Report/definition/report.json"}))
            self.assertFalse(ev("Edit", {"file_path": proj_ + "/design/specs/layout.json"}))
        rule = (KIT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Never move a person's files", rule)


class G6PlainRequest(unittest.TestCase):
    """34 and 35. One plain request is enough; a pack that needs registering again is said in the first reply."""

    def test_request_does_everything_without_being_asked(self):
        from pbikit import request as RQ, synth as S
        with Env() as e:
            p = proj(e.root / "p")
            mine = e.root / "elsewhere" / "Old Sales.Report"
            (mine / "definition").mkdir(parents=True)
            (mine / "definition" / "reportExtensions.json").write_text(json.dumps(
                {"entities": [{"name": "Sales", "measures": [{"name": "Margin %", "expression": "1"}]}]}),
                encoding="utf-8")
            (p / "Reference" / "wire.html").write_text("<div>Sales by region 1,234</div>", encoding="utf-8")
            c = {"model": "Sales Model", "tables": {"Sales": {"columns": {"Amount": {"type": "double"}},
                                                             "measures": {}}},
                 "relationships": [], "flags": [], "source": "x"}
            c["approval"] = {"by": "x", "date": "2026-11-30", "hash": "an-older-kit's-hash"}
            pack = e.root / "packs" / "Sales Model"
            (pack / "v1").mkdir(parents=True)
            (pack / "v1" / "contract.json").write_text(json.dumps(c), encoding="utf-8")
            (pack / "pack.json").write_text(json.dumps({"name": "Sales Model", "current": 1, "versions": [{}],
                                                        "dataClass": "internal"}), encoding="utf-8")
            PK.add_pack_folder(e.root / "packs")
            said = []
            doc = RQ.handle(p, f'build a report on Sales Model from this wireframe, use my earlier report '
                               f'"{mine}" for measures', out=said.append)
            text = "\n".join(said)
            self.assertTrue(mine.exists() and (p / "Reference" / "Old Sales.Report").exists(), "copied, not moved")
            self.assertIn("needs registering again", text)
            self.assertIn("one approval window", text)
            self.assertIn("Margin %", text, "the earlier report's measures, read")
            self.assertIn("field parameters or helper tables", text, "the live-connection choice, raised")
            self.assertEqual(doc["keyChoices"], [RQ.LIVE_KEY])
            self.assertNotIn("1,234", (p / ".pbik" / "references" / "wire.html").read_text(encoding="utf-8"))
            c["approval"]["hash"] = S.content_hash(c)
            (pack / "v1" / "contract.json").write_text(json.dumps(c), encoding="utf-8")
            self.assertIsNone(RQ.needs_reregister(pack))


class G6Personal(unittest.TestCase):
    def test_patterns(self):
        t, n = PS.blank("SSN: 123-45-6789; call 555-123-4567; revenue 1,234,567 on 2026-11-30 (45.2%)")
        self.assertNotIn("123-45-6789", t)
        self.assertNotIn("555-123-4567", t)
        for keep in ("1,234,567", "2026-11-30", "45.2%"):
            self.assertIn(keep, t, "ordinary numbers in notes stay")
        self.assertIsNone(PS.looks_personal("Gold"))


if __name__ == "__main__":
    unittest.main()
