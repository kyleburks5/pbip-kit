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


if __name__ == "__main__":
    unittest.main()
