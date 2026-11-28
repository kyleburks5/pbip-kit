"""v1.12.2 and v1.12.3 tests (made-up data only).

    python tools\\pbik\\tests\\test_v112.py

v1.12.2: the app-visual template's scenarios follow its click modes, the base theme follows the target Desktop,
golden screenshots run with the neutral theme, calculated tables written into the model files, and made-up data for
trends always has at least 12 periods.
"""
import json, os, pathlib, re, shutil, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

TEMPLATE = KIT / "tools" / "appvisuals" / "template"
SELECTION_CHECKS = {"selectCalls", "minSelectCalls", "lastMulti", "lastSelectCount", "clears"}
FILTER_CHECKS = {"minFilters", "filterValues", "lastFilterSize", "filterRemoved"}


def click_modes():
    """(default, [modes]) from the template's settings.ts: the Clicks dropdown."""
    s = (TEMPLATE / "src" / "kit" / "settings.ts").read_text(encoding="utf-8")
    block = s[s.index('name: "clickMode"'):]
    block = block[:block.index("});")]
    modes = json.loads(re.search(r"enumItems\((\[[^\]]*\])", block).group(1))
    default = re.search(r'value: \{ value: "(\w+)"', block).group(1)
    return default, modes


def scenario_mode(sc, default):
    return (((sc.get("objects") or {}).get("interaction") or {}).get("clickMode")) or default


def checks_used(sc):
    out = set()
    for s in sc.get("steps", []):
        out |= set((s.get("expect") or {}).keys())
    return out


class ClickScenarioTests(unittest.TestCase):
    """Since v1.11 the template's clicks default to "Filter the page" (filters, not selections): the scenarios must
    check what each click mode sends (the work kit's v1.18 Desktop checks found scenario.json still checking
    selections)."""

    def scenarios(self):
        return {f.name: json.loads(f.read_text(encoding="utf-8")) for f in sorted((TEMPLATE / "test").glob("scenario*.json"))}

    def test_every_click_mode_has_a_scenario(self):
        default, modes = click_modes()
        self.assertEqual(sorted(modes), ["crossFilter", "filter"])
        seen = {scenario_mode(sc, default) for sc in self.scenarios().values() if checks_used(sc) & (SELECTION_CHECKS | FILTER_CHECKS)}
        self.assertEqual(seen, set(modes), "one scenario per click mode")

    def test_scenarios_check_what_their_mode_sends(self):
        default, _ = click_modes()
        for name, sc in self.scenarios().items():
            used, mode = checks_used(sc), scenario_mode(sc, default)
            if mode == "filter":
                self.assertFalse(used & SELECTION_CHECKS, f"{name}: filter mode sends no selections ({used & SELECTION_CHECKS})")
            else:
                self.assertFalse(used & FILTER_CHECKS, f"{name}: cross-highlight sends no filters ({used & FILTER_CHECKS})")

    def test_default_scenario_follows_the_default_mode(self):
        default, _ = click_modes()
        sc = self.scenarios()["scenario.json"]
        self.assertEqual(scenario_mode(sc, default), default)
        self.assertIn("minFilters", checks_used(sc))

    def test_headline_wording_is_current(self):
        # the headline reads "1 of 240 items selected" ({1} is "240 items"), checked in the harness on 2026-11-28
        for name, sc in self.scenarios().items():
            for s in sc["steps"]:
                t = (s.get("expect") or {}).get("text") or ""
                self.assertFalse(re.search(r"\d+ of \d+ selected", t), f"{name}: old wording {t!r}")

    def test_harness_knows_min_filters(self):
        self.assertIn("e.minFilters", (KIT / "tools" / "appvisuals" / "harness" / "run.mjs").read_text(encoding="utf-8"))
        self.assertIn("`minFilters`", (KIT / "tools" / "appvisuals" / "harness" / "README.md").read_text(encoding="utf-8"))


class BaseThemeTests(unittest.TestCase):
    """A base theme from a newer Desktop than the target drew every card blank (work kit, v1.18 Desktop checks): the
    base theme now follows the target, from what a Desktop-made report recorded."""

    def setUp(self):
        from pbikit import basetheme as BT, versions as V, newreport as NR
        self.BT, self.V, self.NR = BT, V, NR
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_bt_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_record_comes_from_desktop_made_reports(self):
        for r in self.BT.releases():
            self.assertTrue(r["source"] and r["baseTheme"] and r["reportVersionAtImport"], r)
            self.assertTrue(self.BT.theme_file(r["baseTheme"]).exists(), r["baseTheme"])

    def test_newer_theme_than_target_is_an_issue(self):
        self.assertIsNotNone(self.BT.issue("Fluent2-CY26SU09", "2.155.756.0"))      # first written by 2.159
        self.assertIsNone(self.BT.issue("Fluent2-CY26SU09", "2.159.1231.0"))
        self.assertIsNone(self.BT.issue("Fluent2-CY26SU09", "latest"))
        t = self.V.Target("2.155.756.0")                                           # June 2026 in schema-support
        self.assertIsNotNone(self.BT.issue("Fluent2-CY26SU11", t), "an unrecorded name: by the month in it")
        self.assertIsNone(self.BT.issue("CY24SU10", t))

    def test_no_recorded_release_for_an_older_target_stops(self):
        with self.assertRaises(self.BT.BaseThemeError) as e:
            self.BT.target_release("2.150.0.0")
        self.assertIn("pbik desktop observe", str(e.exception))

    def test_new_report_takes_the_targets_theme(self):
        r = self.BT.target_release("2.159.1231.0")
        self.NR.create(self.tmp / "A.Report", target="2.159.1231.0")
        name, d = self.BT.report_theme(self.tmp / "A.Report" / "definition")
        self.assertEqual(name, r["baseTheme"])
        self.assertTrue((self.tmp / "A.Report" / "StaticResources" / "SharedResources" / "BaseThemes" / f"{name}.json").exists())

    def test_apply_replaces_a_newer_theme(self):
        self.NR.create(self.tmp / "B.Report", target="2.159.1231.0")
        defn = self.tmp / "B.Report" / "definition"
        rj = json.loads((defn / "report.json").read_text(encoding="utf-8"))
        rj["themeCollection"]["baseTheme"]["name"] = "Fluent2-CY27SU01"
        rj["resourcePackages"][0]["items"][0].update(name="Fluent2-CY27SU01", path="BaseThemes/Fluent2-CY27SU01.json")
        (defn / "report.json").write_text(json.dumps(rj), encoding="utf-8")
        themes = self.tmp / "B.Report" / "StaticResources" / "SharedResources" / "BaseThemes"
        (themes / "Fluent2-CY27SU01.json").write_text("{}", encoding="utf-8")
        t = self.V.Target("2.159.1231.0")
        self.assertIsNotNone(self.BT.issue("Fluent2-CY27SU01", t))
        self.assertTrue(self.BT.apply(self.tmp / "B.Report", self.BT.target_release(t), quiet=True))
        name, rj = self.BT.report_theme(defn)
        self.assertEqual(name, "Fluent2-CY26SU09")
        self.assertEqual(rj["resourcePackages"][0]["items"][0]["path"], "BaseThemes/Fluent2-CY26SU09.json")
        self.assertFalse((themes / "Fluent2-CY27SU01.json").exists())
        self.assertFalse(self.BT.apply(self.tmp / "B.Report", self.BT.target_release(t), quiet=True), "idempotent")

    def test_observe_records_a_desktop_made_report(self):
        self.NR.create(self.tmp / "C.Report", target="2.159.1231.0")
        obs = self.tmp / "observed.json"
        e = self.BT.observe(self.tmp / "C.Report", "2.159.1231.0 (26.10)+abc", path=obs)
        self.assertEqual(e["desktop"], "2.159.1231.0")
        self.assertEqual(e["released"], "2026-09")
        self.assertIn("report", e["schemas"])
        self.assertEqual(json.loads(obs.read_text(encoding="utf-8"))["releases"][0]["baseTheme"], "Fluent2-CY26SU09")

    def test_check_reports_and_cli(self):
        self.NR.create(self.tmp / "D.Report", target="2.159.1231.0")
        self.assertEqual(self.BT.check_reports(self.tmp, self.V.Target("2.159.1231.0")), [])
        bad = self.BT.check_reports(self.tmp, self.V.Target("2.155.756.0"))
        self.assertEqual([f.name for f, _ in bad], ["D.Report"])


class GoldenThemeTests(unittest.TestCase):
    """Court screenshot goldens recorded without a theme failed in every project with one (6 tests at work) while
    every behaviour check passed: scenarios with goldens now run with the neutral theme."""

    def setUp(self):
        from pbikit import appvisual as AV
        self.AV = AV
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_gt_"))
        (self.tmp / "design" / "themes").mkdir(parents=True)
        (self.tmp / "design" / "themes" / "pbip-polish.json").write_text('{"dataColors": ["#FF00AA"]}', encoding="utf-8")
        self.sc_path = self.tmp / "test" / "scenario.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def theme(self, sc):
        return self.AV.scenario_theme(sc, self.sc_path, self.tmp)

    def test_goldens_run_neutral_in_a_themed_project(self):
        self.assertIsNone(self.theme({"steps": [{"shot": "01", "golden": 0.02}]}))

    def test_behaviour_scenarios_use_the_project_theme(self):
        self.assertTrue(self.theme({"steps": [{"shot": "01"}]}).endswith("pbip-polish.json"))

    def test_explicit_choices(self):
        g = {"steps": [{"shot": "01", "golden": True}]}
        self.assertTrue(self.theme({**g, "theme": "project"}).endswith("pbip-polish.json"))
        self.assertTrue(self.theme({**g, "theme": "neutral"}).endswith("neutral-theme.json"))
        self.assertEqual(pathlib.Path(self.theme({**g, "theme": "dark.json"})), (self.tmp / "test" / "dark.json").resolve())

    def test_neutral_theme_sets_no_colours(self):
        d = json.loads(self.AV.NEUTRAL_THEME.read_text(encoding="utf-8"))
        self.assertFalse({"dataColors", "foreground", "background"} & set(d))

    def test_court_starter_goldens_run_neutral(self):
        test = KIT / "tools" / "appvisuals" / "starters" / "spatial-canvas" / "test"
        for f in test.glob("*.json"):
            sc = json.loads(f.read_text(encoding="utf-8"))
            if self.AV.has_goldens(sc):
                self.assertIn(sc.get("theme"), (None, "neutral"), f.name)


class CalcTableTests(unittest.TestCase):
    """Calculated tables added through the modeling MCP didn't appear in Desktop and weren't saved: the kit writes
    them into the TMDL (regression test for the work kit's v1.18 Desktop checks)."""

    def setUp(self):
        from pbikit import calctable as CT, tmdl
        self.CT, self.tmdl = CT, tmdl
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik_ct_"))
        self.model = self.tmp / "Example Live.SemanticModel"
        shutil.copytree(HERE / "synth_sample" / "Example Live.SemanticModel", self.model)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add(self, *a, **k):
        return self.CT.add(self.model, *a, desktop_open=lambda: False, **k)

    def test_table_persists_in_the_model_files(self):
        expr = "CALENDAR ( DATE ( 2025, 1, 1 ), DATE ( 2026, 12, 31 ) )"
        f = self.add("Dates", expr, [("Date", "dateTime")])
        m = self.tmdl.load(self.model / "definition")
        t = m.tables["Dates"]
        self.assertIn(("calculated", expr), [(p[0], p[1].strip()) for p in t.partitions])
        self.assertIn("Date", t.columns)
        self.assertIn("ref table Dates", (self.model / "definition" / "model.tmdl").read_text(encoding="utf-8"))
        self.assertIn("sourceColumn: [Date]", f.read_text(encoding="utf-8"))
        from pbikit.modelcheck import check
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            check(str(self.model))
        self.assertNotIn("Dates", out.getvalue(), "model check finds nothing wrong with the new table")

    def test_datatable_gives_its_columns(self):
        self.add("Status", 'DATATABLE ( "Status", STRING, "Order", INTEGER, { { "Open", 1 }, { "Closed", 2 } } )')
        t = self.tmdl.load(self.model / "definition").tables["Status"]
        self.assertEqual(sorted(t.columns), ["Order", "Status"])

    def test_refuses_without_columns_twice_or_with_desktop_open(self):
        with self.assertRaises(self.CT.CalcTableError):
            self.add("X", "CALENDARAUTO ()")
        self.add("Y", "CALENDARAUTO ()", [("Date", "dateTime")])
        with self.assertRaises(self.CT.CalcTableError):
            self.add("Y", "CALENDARAUTO ()", [("Date", "dateTime")])
        self.add("Y", "CALENDARAUTO ()", [("Date", "dateTime")], replace=True)
        self.assertEqual((self.model / "definition" / "model.tmdl").read_text(encoding="utf-8").splitlines().count("ref table Y"), 1)
        with self.assertRaises(self.CT.CalcTableError):
            self.CT.add(self.model, "Z", "CALENDARAUTO ()", [("Date", "dateTime")], desktop_open=lambda: True)

    def test_model_command_never_sends_calculated_tables_through_the_mcp(self):
        text = (KIT / ".claude" / "commands" / "model.md").read_text(encoding="utf-8")
        self.assertIn("pbik model table add", text)


class TrendPeriodTests(unittest.TestCase):
    """Made-up data for a small chart in a card had one dated row, so the chart couldn't be judged: a date drawn as a
    trend always gets at least 12 periods."""

    def setUp(self):
        import test_synth as TS
        from pbikit import synth as S, synthgen as G, tmdl
        self.TS, self.S, self.G, self.tmdl = TS, S, G, tmdl
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_tp_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        TS.approved_project(self.root)
        lay = json.loads(TS.LAYOUT.read_text(encoding="utf-8"))
        lay["visuals"].append({"id": "P1-V09", "name": "orders-trend", "page": "P1", "type": "cardVisual",
                               "x": 32, "y": 640, "w": 444, "h": 200,
                               "bindings": {"Data": ["[Total Amount]"], "TrendVisualCategory": ["Orders[OrderDate]"]}})
        self.layout = self.root / "layout.json"
        self.layout.write_text(json.dumps(lay), encoding="utf-8")
        gf = self.root / "design" / "specs" / "generate.json"
        g = json.loads(gf.read_text(encoding="utf-8"))
        g["dateRange"], g["hints"] = ["2025-12-01", "2025-12-31"], {"Orders": {"rows": 1}}
        gf.write_text(json.dumps(g), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_trend_refs_find_axes(self):
        lay = {"visuals": [{"bindings": {"Category": ["T[Month]"], "Y": ["[M]"]}},
                           {"bindings": {"Data": ["[M]"]}, "trend": {"axis": "T[Date]"}},
                           {"udfCard": {"trend": "'D'[Day]"}}]}
        self.assertEqual(self.S.trend_refs(lay), [("T", "Month"), ("T", "Date"), ("D", "Day")])

    def test_slice_records_the_trend_date(self):
        g, _ = self.S.slice_(self.root, self.layout)
        self.assertIn("Orders[OrderDate]", g["trendDates"])

    def test_at_least_12_periods(self):
        self.S.slice_(self.root, self.layout)
        notes = []
        f = self.G.generate(self.root, "Trend Synthetic", notes=notes) if "notes" in self.G.generate.__code__.co_varnames             else self.G.generate(self.root, "Trend Synthetic")
        text = (f / "definition" / "tables" / "Orders.tmdl").read_text(encoding="utf-8")
        dates = re.findall(r'\{ "(\d{4})-(\d{2})-\d{2}"', text)
        self.assertGreaterEqual(len(set(dates)), 12, f"months in Orders: {sorted(set(dates))}")
        self.assertEqual(self.G.verify(self.root, f)[0], [])

    def test_no_change_without_a_trend(self):
        g = {"dateRange": ["2025-12-01", "2025-12-31"]}
        self.assertIsNone(self.G.ensure_periods(g))
        self.assertEqual(g["dateRange"], ["2025-12-01", "2025-12-31"])
        g["trendDates"] = ["T[D]"]
        self.assertIsNotNone(self.G.ensure_periods(g))
        self.assertEqual(g["dateRange"], ["2025-01-01", "2025-12-31"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
