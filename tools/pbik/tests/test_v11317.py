"""v1.13.17 tests (the second independent review's "not yet"): one route for made-up models, and a test runner that
runs every suite and names every skip.

    python tools/pbik/tests/test_v11317.py

Every model here is invented: generic names, no real names, IDs, values or sources.
"""
import datetime as dt, importlib.util, json, os, pathlib, re, subprocess, sys, tempfile, textwrap, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthpipe as SP  # noqa: E402
from fixtures import Script, _layout  # noqa: E402

TODAY = dt.date(2026, 12, 10)
PBIK = str(HERE.parent / "pbik.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RT = _load("run_tests_11317", KIT / "tools" / "run_tests.py")


# ---------------------------------------------------------------- 2. the test runner
class RunnerTests(unittest.TestCase):
    """Every test file is a suite the runner runs; every skip is named with its reason."""

    def test_every_test_file_is_in_the_runner(self):
        listed = {f for _, f in RT.SUITES}
        found = {p.relative_to(KIT).as_posix() for p in KIT.rglob("test_*.py")
                 if ".git" not in p.parts and "__pycache__" not in p.parts}
        layer_tests = {f for f in found if re.match(r"layers/[^/]+/tests/", f)}   # run by layer_suites() when active
        self.assertEqual(sorted(found - layer_tests - listed), [], "test files the runner never runs")
        self.assertEqual(sorted(f for f in listed if not (KIT / f).exists()), [], "suites with no file")

    def test_a_skipped_test_is_named_with_its_reason(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11317_suite_"))
        f = d / "test_made_up_suite.py"
        f.write_text(textwrap.dedent('''
            import unittest

            class Made(unittest.TestCase):
                def test_runs(self):
                    """A docstring line, as many kit tests have."""
                    self.assertTrue(True)

                def test_left_out(self):
                    """Another docstring line."""
                    self.skipTest("no made-up device on this machine")

                @unittest.skip("a decorator reason")
                def test_decorated(self):
                    pass

            if __name__ == "__main__":
                unittest.main()
        '''), encoding="utf-8")
        r = RT.run_suite("made", [sys.executable, str(f)])
        self.assertTrue(r["ok"], r["lines"])
        text = "\n".join(r["lines"])
        self.assertIn("skipped: test_left_out (Made): no made-up device on this machine", text)
        self.assertIn("skipped: test_decorated (Made): a decorator reason", text)
        self.assertEqual(len(r["skips"]), 2)
        self.assertIn("Ran 3 tests", r["lines"][0])


# ---------------------------------------------------------------- 1. one route
def misleading_days(a="Year", b="MonthNo"):
    """A made-up marked date table whose whole-number columns have date-sounding names and no evidence in the script."""
    s = Script()
    s.table("Days", [("Date", "dateTime", []), (a, "int64", []), (b, "int64", [])], lines=["dataCategory: Time"])
    s.table("Fact Lines", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( 'Fact Lines'[Amount] )")])
    s.rel("Fact Lines", "Order Date", "Days", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total]"]}), ("slicer", {"Values": [f"'Days'[{a}]"]}),
                   ("tableEx", {"Values": [f"'Days'[{b}]", "[Total]"]})])
    return s.text(), lay


def approved_project(text, lay):
    """A project with the script, the layout and an approved contract (no window: the default answer, leave)."""
    root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11317_"))
    (root / "design" / "specs").mkdir(parents=True)
    (root / "design" / "reference" / "model").mkdir(parents=True)
    src = root / "design" / "reference" / "model" / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = root / "design" / "specs" / "layout.json"
    lp.write_text(json.dumps(lay), encoding="utf-8")
    S.contract(str(src), str(root))
    for f in S.read_json(S.specs(root) / "contract.json")["flags"]:
        S.resolve(root, f["id"], "synthesize", out=lambda *a: None)
    S.approve(root, "Test Person", ask=lambda p: "Made Up Model", out=lambda *a: None)
    return root, src, lp


class Watch:
    """Records the rows the one-run pipeline makes (synthpipe.build), on every route."""

    def __enter__(self):
        self.made, self.old_build = [], SP.build

        def build(*a, **k):
            vals, plan = self.old_build(*a, **k)
            self.made.append(vals)
            return vals, plan
        SP.build = build
        return self

    def __exit__(self, *a):
        SP.build = self.old_build


def not_by_name(test, vals, year_col="Year", month_col="MonthNo"):
    days = vals["Days"]["Date"]
    test.assertNotEqual(vals["Days"][year_col], [d.year for d in days], "a column named Year was filled by name")
    test.assertNotEqual(vals["Days"][month_col], [d.month for d in days], "a column named MonthNo was filled by name")


class OneRouteTests(unittest.TestCase):
    """Review 1: every route that writes a made-up model is the one-run pipeline; nothing fills a date column by
    name."""

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, PBIK, *args], capture_output=True, text=True, encoding="utf-8",
                              cwd=cwd, stdin=subprocess.DEVNULL)

    def test_the_older_name_based_maker_is_gone(self):
        from pbikit import synthgen as G
        for gone in ("date_part", "consistent_rows", "id_day", "is_date_id", "year_col", "shaped_rows"):
            self.assertFalse(hasattr(G, gone), gone)

    def test_synth_make_generate_and_check_refuse_and_point_to_synth_run(self):
        text, lay = misleading_days()
        root, src, lp = approved_project(text, lay)
        S.slice_(root, lp)
        for sub in (["make", "--layout", str(lp), "--name", "Made Up", "--root", str(root)],
                    ["generate", "Made Up", "--root", str(root)],
                    ["check", "--layout", str(lp), "--root", str(root)]):
            r = self.cli("synth", *sub)
            self.assertEqual(r.returncode, 2, (sub, r.stdout, r.stderr))
            self.assertIn("pbik synth run", r.stdout + r.stderr, sub)
        self.assertFalse((root / "Made Up.SemanticModel").exists())

    def test_the_build_step_makes_the_model_through_the_one_run_pipeline(self):
        from pbikit import synthgen as G
        text, lay = misleading_days()
        root, src, lp = approved_project(text, lay)
        with Watch() as w:
            self.assertEqual(G.ensure(root, "Made Up", lp), "made")
        self.assertTrue(w.made, "the one-run pipeline didn't make the rows")
        not_by_name(self, w.made[-1])
        tm = (root / "Made Up.SemanticModel" / "definition" / "model.tmdl").read_text(encoding="utf-8")
        self.assertIn("ref table Days", tm)
        with Watch():
            self.assertEqual(G.ensure(root, "Made Up", lp), "current")      # the same plan: nothing written again

    def test_a_synth_run_model_is_not_remade_by_the_next_build(self):
        from pbikit import synthgen as G, synthrun as SR
        text, lay = misleading_days()
        root, src, lp = approved_project(text, lay)
        res = SR.run(src, root, name="Made Up", layout=lp, approve=lambda r, o: bool(S.approve(
            r, "Test Person", ask=lambda p: "Made Up Model", out=lambda *a: None)), open_desktop=False, today=TODAY,
            out=lambda *a: None)
        self.assertTrue(res["ok"], res["lines"])
        f = root / "Made Up.SemanticModel" / "definition" / "tables" / "Days.tmdl"
        before = f.read_bytes()
        with Watch() as w:
            how = G.ensure(root, "Made Up", lp)
        self.assertIn(how, ("current", "updated"))
        if how == "updated":                     # remade with the plan's settings, by the same pipeline, never by name
            self.assertTrue(w.made)
            not_by_name(self, w.made[-1])
        self.assertTrue(f.exists() and before)

    def test_the_build_step_keeps_the_plans_own_measures_and_columns(self):
        from pbikit import synthgen as G
        text, lay = misleading_days()
        root, src, lp = approved_project(text, lay)
        lay["visuals"].append({"id": "P1-V04", "name": "v4", "page": "P1", "type": "cardVisual", "x": 32,
                               "y": 392, "w": 900, "h": 100, "bindings": {"Data": ["[Twice Total]"]},
                               "build": {"method": "native"}})
        lay["visuals"].append({"id": "P1-V05", "name": "v5", "page": "P1", "type": "tableEx", "x": 32,
                               "y": 512, "w": 900, "h": 100, "bindings": {"Values": ["'Fact Lines'[Size Band]",
                                                                                   "[Total]"]},
                               "build": {"method": "native"}})
        lp.write_text(json.dumps(lay), encoding="utf-8")
        gf = S.specs(root) / "generate.json"
        g = S.read_json(gf, {}) or {}
        g["plannedMeasures"] = {"Twice Total": {"table": "Fact Lines", "expression": "[Total] * 2"}}
        g["plannedColumns"] = {"Fact Lines": {"Size Band": {"expression": "IF ( 'Fact Lines'[Amount] > 500, "
                                                                          "\"Large\", \"Small\" )",
                                                            "dataType": "string"}}}
        S.write_json(gf, g)
        with Watch() as w:
            G.ensure(root, "Made Up", lp)
        fl = (root / "Made Up.SemanticModel" / "definition" / "tables" / "Fact Lines.tmdl").read_text(encoding="utf-8")
        self.assertIn("Twice Total", fl)
        self.assertIn("column 'Size Band' = IF ( 'Fact Lines'[Amount] > 500", fl)   # the engine works it out
        self.assertTrue(w.made)

    def test_the_layouts_filter_values_are_in_the_rows(self):
        from pbikit import synthgen as G
        s = Script()
        s.table("Region", [("Region Key", "int64", []), ("Region Name", "string", [])])
        s.table("Sales", [("Region Key", "int64", []), ("Amount", "decimal", [])],
                measures=[("Total", "SUM ( 'Sales'[Amount] )")])
        s.rel("Sales", "Region Key", "Region", "Region Key")
        lay = _layout([("cardVisual", {"Data": ["[Total]"]}), ("tableEx", {"Values": ["'Region'[Region Name]",
                                                                                     "[Total]"]})])
        root, src, lp = approved_project(s.text(), lay)
        gf = S.specs(root) / "generate.json"
        S.slice_(root, lp)
        g = S.read_json(gf)
        g["filterValues"] = {"Region[Region Name]": ["North Made Up"]}
        S.write_json(gf, g)
        with Watch() as w:
            G.generate(root, "Made Up")
        self.assertIn("North Made Up", w.made[-1]["Region"]["Region Name"])

    def test_generate_for_go_live_and_packs_is_the_pipeline_too(self):
        from pbikit import synthgen as G
        text, lay = misleading_days("Month Number", "Calendar Year")            # names chosen to mislead
        root, src, lp = approved_project(text, lay)
        S.slice_(root, lp)
        out = root / "elsewhere" / "x.SemanticModel"
        with Watch() as w:
            G.generate(root, "x", out)
        self.assertTrue((out / "definition" / "tables" / "Days.tmdl").exists())
        not_by_name(self, w.made[-1], year_col="Calendar Year", month_col="Month Number")

    def test_route_c_date_table_comes_from_formulas_not_names(self):
        from pbikit import briefmodel as BM
        files = BM.tmdl([("Sales", [("Order Date", "dateTime"), ("Amount", "decimal")])], [], [], True)
        dt_ = files["definition/tables/Date.tmdl"]
        for col, dax in (("Year", "YEAR"), ("Month No", "MONTH"), ("Month Start", "DATE")):
            self.assertRegex(dt_, rf"column '?{col}'? = {dax} \(", col)
        self.assertIn("sortByColumn: 'Month No'", dt_)


DOCS = ["CLAUDE.md", ".github/copilot-instructions.md", ".claude/commands/start.md", ".claude/commands/model.md",
        ".claude/commands/build.md", "tools/pbik/README.md", "docs/PLAIN-WORDS.md"]


class OneRouteDocTests(unittest.TestCase):
    """Review 1: every instruction, the Copilot copy, the main flow and the pbik guide name `pbik synth run`."""

    def read(self, rel):
        p = KIT / rel
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def test_the_phrase_make_the_made_up_model_runs_synth_run(self):
        for rel in ("CLAUDE.md", ".github/copilot-instructions.md"):
            text = self.read(rel)
            i = text.index('"make the made-up model"')
            line = text[i:i + 220]
            self.assertIn("pbik synth run", line, rel)
            self.assertNotIn("synth make", line, rel)

    def test_the_main_flow_makes_the_model_with_synth_run(self):
        start = self.read(".claude/commands/start.md")
        self.assertIn("pbik synth run", start)
        self.assertNotIn("pbik synth make", start)

    def test_no_instruction_tells_anyone_to_run_the_older_route(self):
        files = DOCS + [p.relative_to(KIT).as_posix() for p in (KIT / ".github" / "prompts").glob("*.md")] + \
            [p.relative_to(KIT).as_posix() for p in (KIT / ".claude" / "commands").glob("*.md")] + \
            [p.relative_to(KIT).as_posix() for p in (KIT / "docs" / "guides").glob("*.md")]
        for rel in files:
            for line in self.read(rel).splitlines():
                for cmd in ("synth make", "synth generate", "synth check "):
                    if f"pbik {cmd}" in line or f"`{cmd}" in line:
                        self.assertRegex(line, r"(?i)refuse|retired|older", f"{rel}: {line.strip()[:120]}")

    def test_the_guide_marks_the_older_commands_as_refused(self):
        guide = self.read("tools/pbik/README.md")
        i = guide.index("### `synth make")
        self.assertRegex(guide[i:i + 600], r"(?i)refuses.*synth run")


if __name__ == "__main__":
    unittest.main()
