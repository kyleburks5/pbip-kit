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


if __name__ == "__main__":
    unittest.main()
