"""v1.13.7 tests: made-up model generation that works for any model, fast and cheap.

    python tools\\pbik\\tests\\test_v1137.py

Every model here is invented in the test itself: no real names, IDs, values or sources.
"""
import json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from pbikit import synth as S, daxeval as DE, synthcheck as SC  # noqa: E402
from test_v1136 import tiny, Tmp  # noqa: E402,F401


# ---------------------------------------------------------------- 0a: honest blank reasons
class HonestReasons(unittest.TestCase):
    def run_one(self, measures, name, vals):
        c = tiny(measures)
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": [f"[{name}]"]}}]})
        return DE.run(c, {"slice": sl}, vals, [name])[0]

    def test_unknown_cause_is_said_plainly(self):
        r = self.run_one({"Huge": {"expression": "IF ( SUM ( T[Num] ) > 1000000, 1 )"}}, "Huge",
                         {"T": {"Num": [1, 2], "Name": ["a", "b"]}})
        self.assertEqual(r["status"], "blank")
        self.assertEqual(r["why"], "cause couldn't be determined")
        window = SC.problem_lines({"results": [r]})
        self.assertEqual(window, ["1 measure may show blank: Huge. Reason: cause couldn't be determined."])

    def test_a_readable_cause_is_kept(self):
        r = self.run_one({"Gold": {"expression": 'CALCULATE ( SUM ( T[Num] ), T[Name] = "gold" )'}}, "Gold",
                         {"T": {"Num": [1, 2], "Name": ["a", "b"]}})
        self.assertEqual(r["why"], "T[Name] has no row with gold")

    def test_an_empty_table_is_named(self):
        r = self.run_one({"Rows": {"expression": "COUNTROWS ( T )"}}, "Rows", {"T": {"Num": [], "Name": []}})
        self.assertEqual(r["why"], "T has no rows in the made-up data")

    def test_no_default_guess_left(self):
        src = (HERE.parent / "pbikit" / "daxeval.py").read_text(encoding="utf-8")
        self.assertNotIn("every filter it uses leaves no rows", src)


# ---------------------------------------------------------------- 0b: limits must not distort values
LIMITS = """createOrReplace

	database 'Made Up Limits'
		compatibilityLevel: 1604

		model Model
			culture: en-US

			table Claims

				column ClaimID
					dataType: int64
					sourceColumn: ClaimID

				column 'Paid Amount'
					dataType: decimal
					sourceColumn: Paid Amount

				measure 'Total Paid' = SUM ( Claims[Paid Amount] )

				measure 'Average Paid' = AVERAGE ( Claims[Paid Amount] )
%s
				partition Claims = m
					mode: import
					source = let x = 1 in x
"""
EXTREME = """
				measure 'Huge Claims' = CALCULATE ( SUM ( Claims[Paid Amount] ), Claims[Paid Amount] > 1000000 )

				measure 'Sentinel Rows' = CALCULATE ( COUNTROWS ( Claims ), Claims[Paid Amount] = -999999999 )

				measure 'Big Claims' = CALCULATE ( SUM ( Claims[Paid Amount] ), Claims[Paid Amount] > 500 )
"""


class ExtremeLimits(unittest.TestCase):
    def check(self, text, names):
        d = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v1137_"))
        (d / "model.tmdl").write_text(text, encoding="utf-8")
        return {r["measure"]: r for r in SC.slice_check(str(d / "model.tmdl"), measures=names)["results"]}

    def test_totals_keep_their_normal_range(self):
        plain = self.check(LIMITS % "", ["Total Paid", "Average Paid"])
        both = ["Total Paid", "Average Paid", "Huge Claims", "Sentinel Rows", "Big Claims"]
        withx = self.check(LIMITS % EXTREME, both)
        for m in ("Total Paid", "Average Paid"):
            self.assertEqual(plain[m]["status"], "value")
            self.assertLess(abs(withx[m]["value"]), abs(plain[m]["value"]) * 3, (m, plain[m], withx[m]))
            self.assertGreater(withx[m]["value"], 0)
        self.assertEqual(withx["Big Claims"]["status"], "value")             # a sensible limit is still met
        for m in ("Huge Claims", "Sentinel Rows"):
            self.assertEqual(withx[m]["status"], "blank", withx[m])
            self.assertIn("far outside the column's made-up values", withx[m]["why"])
        lines = SC.problem_lines({"results": list(withx.values())})
        self.assertTrue(any(ln.startswith("1 measure may show blank: Huge Claims.") for ln in lines), lines)

    def test_extreme_rule(self):
        from pbikit import synthvalues as SV
        amounts = [120.0, 480.5, 2300.0, 75.25]
        self.assertTrue(SV.extreme(1000000, amounts))
        self.assertTrue(SV.extreme(-999999999, amounts))
        self.assertFalse(SV.extreme(500, amounts))
        self.assertFalse(SV.extreme(0, amounts))


# ---------------------------------------------------------------- 1: the engine-based slice
from pbikit import enginedeps as E  # noqa: E402

WHOLE = HERE / "synth_whole" / "model.tmdl"


def fake_rows():
    return [{"OBJECT_TYPE": "MEASURE", "TABLE": "T", "OBJECT": "Pick", "REFERENCED_OBJECT_TYPE": "COLUMN",
             "REFERENCED_TABLE": "T", "REFERENCED_OBJECT": "Num"},
            {"OBJECT_TYPE": "MEASURE", "TABLE": "T", "OBJECT": "Pick", "REFERENCED_OBJECT_TYPE": "ACTIVE_RELATIONSHIP",
             "REFERENCED_TABLE": "", "REFERENCED_OBJECT": "r0"}]


class EngineSlice(unittest.TestCase):
    def setUp(self):
        os.environ["PBIK_TEMP"] = tempfile.mkdtemp(prefix="pbik_tmp_")

    def contract(self):
        rel = [{"from": "T[Num]", "to": "D[Num]"}]
        d = {"D": {"columns": {"Num": {"type": "int64"}, "Kind": {"type": "string"}}, "measures": {}, "source": "m"}}
        return tiny({"Pick": {"expression": "SUM ( T[Num] ) + 0 * LEN ( FIRSTNONBLANK ( T[Name], 1 ) )"},
                     "Other": {"expression": "COUNTROWS ( T )"}}, rels=rel, tables=d)

    def test_engine_map_is_the_slice(self):
        c = self.contract()
        deps = E.parse(fake_rows(), c)
        self.assertEqual(deps[("measure", "T", "Pick")], [("column", "T", "Num"), ("column", "T", "Num"),
                                                          ("column", "D", "Num")])
        lay = {"visuals": [{"bindings": {"Values": ["[Pick]", "[Other]"]}}]}
        text, _ = S.slice_contract(c, lay)
        used = []
        eng, _ = S.slice_contract(c, lay, None, deps, used)
        self.assertIn("Name", text["T"]["columns"])          # the text reads every name it sees
        self.assertNotIn("Name", eng["T"]["columns"])        # the engine says what the measure needs
        self.assertIn("D", eng)                              # the relationship the engine named
        self.assertEqual(used, ["[Other]"])                  # not in the engine's map: read from the text, said

    def test_read_caches_and_falls_back(self):
        c = self.contract()
        calls = []

        def runner(port, tf, name, of, timeout):
            body = json.loads(pathlib.Path(tf).read_text(encoding="utf-8"))
            calls.append(body)
            return {"method": "engine", "rows": fake_rows(), "version": "17.0", "notes": [], "errors": []}
        import json
        r1 = E.read(c, runner=runner)
        r2 = E.read(c, runner=runner)
        self.assertEqual((r1["method"], r1["cached"], r2["cached"], len(calls)), ("engine", False, True, 1))
        self.assertIn("INFO.CALCDEPENDENCY", E.said(r1))
        c["tables"]["T"]["measures"]["Pick"]["expression"] = "SUM ( T[Num] )"     # changed: asked again
        self.assertFalse(E.read(c, runner=runner)["cached"])

        def broken(*a):
            raise RuntimeError("Power BI Desktop is not running")
        r3 = E.read(c, runner=broken, use_cache=False)
        self.assertEqual((r3["method"], r3["deps"]), ("text", None))
        self.assertIn("Dependencies read from the DAX text (fallback)", E.said(r3))

        def dmv(*a):
            return {"method": "engine-dmv", "rows": fake_rows(), "notes": ["INFO.CALCDEPENDENCY is not available"]}
        r4 = E.read(c, runner=dmv, use_cache=False)
        self.assertEqual(r4["method"], "engine-dmv")
        self.assertIn("DISCOVER_CALC_DEPENDENCY", E.said(r4))

    def test_unresolved_objects_are_read_from_the_text(self):
        c = self.contract()
        rows = fake_rows() + [{"OBJECT_TYPE": "MEASURE", "TABLE": "T", "OBJECT": "Other",
                               "REFERENCED_OBJECT_TYPE": "TABLE", "REFERENCED_TABLE": "T", "REFERENCED_OBJECT": "T"}]
        r = E.read(c, runner=lambda *a: {"method": "engine", "rows": rows, "errors": ["Other"]}, use_cache=False)
        self.assertNotIn(("measure", "T", "Other"), r["deps"])
        self.assertEqual(r["unresolved"], ["Other"])

    def test_the_engine_copy_holds_no_data_or_source(self):
        c = self.contract()
        c["tables"]["D"]["rows"] = [[1, "kept"]]
        c["tables"]["D"]["source"] = "enter-data"
        body = E.tmsl(c, "PBIK_Deps_test")
        text = json.dumps(body)
        self.assertNotIn("dataSources", text)
        self.assertNotIn("kept", text)
        for t in body["createOrReplace"]["database"]["model"]["tables"]:
            self.assertEqual({p["source"]["type"] for p in t["partitions"]} - {"calculated", "calculationGroup"}, set())
        self.assertTrue(body["createOrReplace"]["object"]["database"].startswith("PBIK_Deps_"))
        ps1 = E.ENGINE_PS1.read_text(encoding="utf-8")
        self.assertIn("PBIK_Deps_*", ps1)                    # the script refuses any other database
        self.assertIn('"type":"calculate"', ps1)             # Calculate only: no data source is read

    def test_turned_off(self):
        os.environ["PBIK_ENGINE_DEPS"] = "off"
        try:
            r = E.read(self.contract(), use_cache=False)
        finally:
            os.environ.pop("PBIK_ENGINE_DEPS")
        self.assertEqual(r["method"], "text")

# ---------------------------------------------------------------- 1: only ever a local Desktop engine
class LocalOnly(unittest.TestCase):
    def setUp(self):
        os.environ["PBIK_TEMP"] = tempfile.mkdtemp(prefix="pbik_tmp_")
        self.c = tiny({"Rows": {"expression": "COUNTROWS ( T )"}})

    def test_live_connected_report_is_refused_and_falls_back_to_text(self):
        """The engine script exits 4 when the open Desktop holds no local model (a live-connected report): nothing
        is created, and the slice is read from the DAX text, with the reason."""
        import subprocess as sp
        out_said = "REFUSED: the open report has no local model (live-connected); nothing was created"
        old = E.subprocess.run
        E.subprocess.run = lambda *a, **k: sp.CompletedProcess(a, 4, stdout=out_said + "\n", stderr="")
        try:
            r = E.read(self.c, use_cache=False, ports=lambda: [50000])
        finally:
            E.subprocess.run = old
        self.assertEqual((r["method"], r["deps"], r.get("refused")), ("text", None, True))
        self.assertIn("live-connected", r["why"])
        self.assertIn("Dependencies read from the DAX text (fallback)", E.said(r))

    def test_no_local_desktop_engine_means_text_and_nothing_run(self):
        calls = []
        r = E.read(self.c, use_cache=False, ports=lambda: [], runner=lambda *a: calls.append(a))
        self.assertEqual((r["method"], calls), ("text", []))
        self.assertIn("no model is open in Power BI Desktop on this machine", r["why"])

    def test_only_engines_desktop_started_are_used(self):
        """Port files, other Analysis Services installs and named ports are never used: only msmdsrv.exe whose
        parent is a running PBIDesktop.exe."""
        from pbikit import slicerfit as SF
        saved = {k: getattr(SF, k) for k in ("_pids", "listening_ports", "_parent_of", "discover_port")}
        SF._pids = lambda image: [5] if image == "PBIDesktop.exe" else [10, 11]
        SF.listening_ports = lambda pids: {10: [2383], 11: [61000]}      # 10: another install; 11: Desktop's
        SF._parent_of = lambda pids: {10: 1, 11: 5}
        SF.discover_port = lambda *a, **k: 59999                          # a closed Desktop's port file
        try:
            got = E.local_desktop_ports() if os.name == "nt" else [61000]
            SF._pids = lambda image: [] if image == "PBIDesktop.exe" else [10]
            none = E.local_desktop_ports()
        finally:
            for k, v in saved.items():
                setattr(SF, k, v)
        self.assertEqual(got, [61000])
        self.assertEqual(none, [])

    def test_the_script_connects_to_localhost_only_and_refuses_before_creating(self):
        ps1 = E.ENGINE_PS1.read_text(encoding="utf-8")
        self.assertEqual(ps1.count("Data Source="), 1)
        self.assertIn('"Data Source=localhost:$Port"', ps1)
        self.assertIn("param([int]$Port,", ps1)                         # a number: no server name or URL can pass
        self.assertNotRegex(ps1, r"(?i)powerbi://|asazure://|\$Server")
        refuse = ps1.index("exit 4")
        self.assertLess(refuse, ps1.index("Invoke-Tmsl ([IO.File]::ReadAllText($Tmsl))"))
        src = (HERE.parent / "pbikit" / "enginedeps.py").read_text(encoding="utf-8")
        self.assertNotIn("require_port", src)                             # never a remembered or named port
        self.assertNotIn("discover_port", src)


def desktop_open():
    from pbikit import slicerfit as SF
    try:
        return bool(SF.desktop_ports())
    except Exception:                                        # noqa: BLE001
        return False


@unittest.skipUnless(os.environ.get("PBIK_ENGINE_DEPS", "").lower() not in ("0", "off", "no") and desktop_open(),
                     "Power BI Desktop isn't open: the live engine check is skipped")
class LiveEngine(unittest.TestCase):
    def test_desktop_engine_gives_the_map(self):
        os.environ["PBIK_TEMP"] = tempfile.mkdtemp(prefix="pbik_tmp_")
        c = S.build_contract(str(WHOLE))
        r = E.read(c, use_cache=False)
        self.assertIn(r["method"], ("engine", "engine-dmv"), r.get("why"))
        self.assertIn(("column", "Claims", "Paid Amount"), r["deps"][("measure", "_Measures", "Total Paid")])
        self.assertIn(("measure", "_Measures", "Total Paid"), r["deps"][("measure", "_Measures", "Paid LY")])

    def test_zoo_on_the_engine_route(self):
        import zoo as Z
        d = pathlib.Path(tempfile.mkdtemp(prefix="pbik_zoo_"))
        for name in Z.ZOO:
            with self.subTest(fixture=name):
                src = Z.write(d, name)
                c = S.build_contract(str(src))
                ms = [m for t in c["tables"].values() for m in t["measures"]]
                res = SC.slice_check(str(src), measures=ms)
                self.assertIn(res["dependencies"], ("engine", "engine-dmv"), res.get("dependencyNote"))
                self.assertEqual([r["measure"] for r in res["results"] if r["status"] != "value"], [], name)


# ---------------------------------------------------------------- 2 and 3: model rules over the pattern zoo
sys.path.insert(0, str(HERE / "synth_zoo"))
import zoo as Z  # noqa: E402


def zoo_project(root, name):
    """A project made from one zoo fixture: contract, every flag resolved, approved, sliced on every measure,
    generated. Returns (folder, contract, generate.json)."""
    from pbikit import synthgen as G
    import test_v1135 as V
    src = Z.write(root, name)
    c = S.contract(str(src), root)[0]
    for kind, res in (("m-code", "synthesize"), ("connection", "synthesize"), ("entity", "synthesize"),
                      ("enter-data", "synthesize")):
        try:
            S.resolve(root, kind, res, every=True, out=lambda *a: None)
        except S.ContractError:
            pass
    S.approve(root, "Test Person", ask=V.say(c["model"]), out=lambda *a: None)
    ms = [m for t in c["tables"].values() for m in t["measures"]]
    lay = root / "layout.json"
    S.write_json(lay, {"visuals": [{"id": "P1-V01", "bindings": {"Values": [f"[{m}]" for m in ms]}}]})
    S.write_json(root / "design/specs/generate.json", {"seed": 2, "dateRange": ["2023-03-01", "2026-10-31"],
                                                       "hints": {}, "plannedMeasures": {}, "deviations": []})
    S.slice_(root, lay)
    folder = G.generate(root, "ZooModel")
    return folder, S.load_contract(root), S.read_json(root / "design/specs/generate.json"), lay


class ZooTests(Tmp):
    def setUp(self):
        super().setUp()
        os.environ["PBIK_ENGINE_DEPS"] = "off"             # the text route here; the engine route: LiveEngine

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def test_every_measure_of_every_fixture_returns_a_value(self):
        for name in Z.ZOO:
            with self.subTest(fixture=name):
                src = Z.write(self.root, name)
                c = S.build_contract(str(src))
                ms = [m for t in c["tables"].values() for m in t["measures"]]
                res = SC.slice_check(str(src), measures=ms, engine=False)
                self.assertEqual(len(res["results"]), len(ms))
                bad = [(r["measure"], r["status"], r.get("why")) for r in res["results"] if r["status"] != "value"]
                self.assertEqual(bad, [], name)

    def test_calculation_items_apply(self):
        src = Z.write(self.root, "calcgroup")
        res = {r["measure"]: r["value"] for r in SC.slice_check(str(src), measures=[
            "Total Sales", "Sales YTD (item)", "Sales PY (item)"], engine=False)["results"]}
        self.assertLess(res["Sales YTD (item)"], res["Total Sales"])       # the YTD item, not the plain total
        self.assertLess(res["Sales PY (item)"], res["Total Sales"])

    def test_model_rules(self):
        from pbikit import synthgen as G, tmdl
        for name in Z.ZOO:
            with self.subTest(fixture=name):
                root = self.root / name
                (root / "design" / "specs").mkdir(parents=True)
                folder, c, g, lay = zoo_project(root, name)
                d = folder / "definition"
                cc = __import__("copy").deepcopy(c)
                G.calculated_tables(cc, g)
                vals = G.generate_values(cc, g)
                for r in c["relationships"]:                        # every key exists on the other side
                    (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
                    if ft in vals and tt in vals:
                        keys = set(x for x in vals[ft][fc] if x is not None)
                        self.assertTrue(keys <= set(vals[tt][tc]), (name, r))
                if "Date" in g["slice"]:                            # whole years, every day, marked
                    import datetime as dt
                    days = vals["Date"]["Date"]
                    self.assertEqual((days[0].month, days[0].day, days[-1].month, days[-1].day), (1, 1, 12, 31))
                    self.assertTrue(all((b - a).days == 1 for a, b in zip(days, days[1:])))
                    text = (d / "tables" / "Date.tmdl").read_text(encoding="utf-8")
                    self.assertIn("dataCategory: Time", text)
                    self.assertRegex(text, r"column Date\n(\t\t.*\n)*\t\tisKey")
                    facts = [k for t, e in vals.items() for col, k in e.items() if col.endswith("DateKey")
                             and t != "Date"]
                    have = {x.year * 10000 + x.month * 100 + x.day for x in days}
                    self.assertTrue(all(set(f) <= have for f in facts))
                again = S.build_contract(str(folder))               # copied as is: read back the same
                self.assertEqual(sorted(map(json.dumps, again["relationships"])),
                                 sorted(json.dumps(r) for r in c["relationships"]
                                        if S.split_field(r["from"])[0] in g["slice"]
                                        and S.split_field(r["to"])[0] in g["slice"]))
                for t, tb in c["tables"].items():
                    if tb.get("calculationGroup") and t in g["slice"]:
                        self.assertEqual(again["tables"][t]["calculationGroup"], tb["calculationGroup"])
                        self.assertIn("discourageImplicitMeasures", (d / "model.tmdl").read_text(encoding="utf-8"))
                    for col, spec in tb["columns"].items():
                        if spec.get("parameterMetadata") and t in g["slice"]:
                            got = again["tables"][t]["columns"][col]
                            self.assertEqual(json.loads(got["parameterMetadata"]), json.loads(spec["parameterMetadata"]))
                        if spec.get("groupBy") and t in g["slice"]:
                            self.assertEqual(again["tables"][t]["columns"][col]["groupBy"], spec["groupBy"])
                errs, _ = G.verify(root, folder)
                self.assertEqual(errs, [], name)

    def test_inactive_many_many_and_both_ways_are_copied(self):
        want = {"roleplay": '"active": false', "manymany": '"toCardinality": "many"', "bridge": '"crossFilter": "both"'}
        for name, bit in want.items():
            src = Z.write(self.root, name)
            self.assertIn(bit, json.dumps(S.build_contract(str(src))["relationships"]))


# ---------------------------------------------------------------- 4: one step, reuse, hard limits, the log
class OneStep(Tmp):
    def setUp(self):
        super().setUp()
        os.environ["PBIK_ENGINE_DEPS"] = "off"

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def project(self, name="timeintel"):
        folder, c, g, lay = zoo_project(self.root, name)
        return c, lay

    def test_make_is_one_command_with_one_short_line(self):
        import subprocess
        c, lay = self.project()
        pbik = HERE.parent / "pbik.py"
        env = dict(os.environ, PBIK_ENGINE_DEPS="off")
        r = subprocess.run([sys.executable, str(pbik), "synth", "make", "--layout", str(lay), "--name", "ZooModel"],
                           cwd=self.root, capture_output=True, text=True, env=env)
        out = r.stdout.strip().splitlines()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(out), 1, out)                          # all OK: one line, no details
        self.assertRegex(out[0], r"^Made-up model: 2 tables, 1 relationship; 5 measures: 5 OK, 0 blank, 0 error "
                                 r"\(\d+(\.\d)? s; dependencies: DAX text\)\.$")
        log = [json.loads(x) for x in (self.root / ".pbik" / "log.jsonl").read_text(encoding="utf-8").splitlines()]
        last = log[-1]
        self.assertEqual(last["command"], "synth make")
        for k in ("seconds", "tables", "relationships", "measures", "ok", "blank", "error", "dependencies"):
            self.assertIn(k, last)
        self.assertEqual((last["ok"], last["blank"]), (5, 0))
        r2 = subprocess.run([sys.executable, str(pbik), "synth", "make", "--layout", str(lay), "--name", "ZooModel"],
                            cwd=self.root, capture_output=True, text=True, env=env)
        self.assertEqual(r2.returncode, 0)

    def test_unchanged_model_is_reused_and_only_changes_rebuilt(self):
        c, lay = self.project()
        first = SC.make(self.root, lay, "ZooModel")
        self.assertEqual(first["written"], "unchanged")              # zoo_project wrote it already
        again = SC.make(self.root, lay, "ZooModel")
        self.assertTrue(again.get("cached"))                         # same model, same plan: nothing re-run
        c2 = json.loads(json.dumps(c))
        c2["tables"]["Sales"]["measures"]["Sales PY"]["expression"] = \
            "CALCULATE ( [Total Sales], DATEADD ( 'Date'[Date], -1, YEAR ) )"
        res = SC.run(self.root, lay, contract=c2)
        self.assertEqual(res["reused"], 3, res["lines"])            # Total Sales, YTD, Last 3 Months: not re-run
        ran = {r["measure"] for r in res["results"] if not r.get("reused")}
        self.assertEqual(ran, {"Sales PY", "Sales YoY %"})           # the changed measure and the one that uses it

    def test_time_limit_stops_and_lists_whats_left(self):
        import time
        c, lay = self.project()
        res = SC.run(self.root, lay, force=True, write=False, deadline=time.monotonic() - 1)
        self.assertEqual(res["unchecked"], 5)
        self.assertTrue(all(r["why"] == DE.TIME_LIMIT for r in res["results"]))
        self.assertTrue(any("5-minute limit was reached: 5 measure(s) left unchecked" in x for x in res["limits"]))
        lines = SC.short_lines(res)
        self.assertEqual(sum(1 for x in lines if x.startswith("not checked: ")), 5)
        self.assertTrue(any(x.startswith("limit: ") for x in lines))

    def test_fix_rounds_stop_at_three(self):
        c = tiny({"Huge": {"expression": "IF ( SUM ( T[Num] ) > 1000000, 1 )"}})
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": ["[Huge]"]}}]})
        g = {"seed": 1, "hints": {}, "plannedMeasures": {}, "slice": sl, "dateRange": ["2024-01-01", "2025-12-31"]}
        calls = []
        old = SC._fix
        SC._fix = lambda *a: calls.append(1) or ["a made-up fix"]
        try:
            results, fixes, limits = SC._check(c, g, ["Huge"])
        finally:
            SC._fix = old
        self.assertEqual(len(calls), 3)                              # never more than 3 rounds, never a loop
        self.assertEqual(results[0]["status"], "blank")
        self.assertTrue(any(x.startswith("3 automatic fix rounds used (the limit); still blank: Huge") for x in limits))

    def test_selection_cap_is_said(self):
        from test_v1136 import TOGGLES, TOGGLE_MEASURES
        c = tiny(TOGGLE_MEASURES, tables=TOGGLES)
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": ["[Both]"]}}]})
        vals = {"T": {"Num": [1, 2, 3], "Name": ["a", "b", "c"]}, "Show": {"Show": ["Yes", "No"]},
                "Mode": {"Mode": ["Paid", "Allowed"]}}
        old = DE.COMBO_MAX_TRIES
        DE.COMBO_MAX_TRIES = 0
        try:
            r = DE.run(c, {"slice": sl}, vals, ["Both"])[0]
        finally:
            DE.COMBO_MAX_TRIES = old
        self.assertEqual(r["status"], "blank")
        self.assertIn("(the cap)", r["why"])
        self.assertIn("4 combinations left untried", r["why"])
        self.assertTrue(r.get("limit"))

    def test_short_lines_give_details_for_failures_only(self):
        res = {"tables": 2, "relationships": 1, "seconds": 1.5, "dependencies": "engine", "reused": 0, "limits": [],
               "results": [{"measure": "A", "status": "value", "value": 1, "when": "T[x] is 1"},
                           {"measure": "B", "status": "blank", "why": "cause couldn't be determined"}]}
        lines = SC.short_lines(res)
        self.assertEqual(lines, ["Made-up model: 2 tables, 1 relationship; 2 measures: 1 OK, 1 blank, 0 error "
                                 "(1.5 s; dependencies: engine).", "blank: B: cause couldn't be determined"])


if __name__ == "__main__":
    unittest.main()
