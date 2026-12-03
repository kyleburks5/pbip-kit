"""v1.13.7 tests: made-up model generation that works for any model, fast and cheap.

    python tools\\pbik\\tests\\test_v1137.py

Every model here is invented in the test itself: no real names, IDs, values or sources.
"""
import os, pathlib, sys, tempfile, unittest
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


if __name__ == "__main__":
    unittest.main()
