"""v1.13.6 tests: gaps found rebuilding a made-up model at work on 1.13.5.

    python tools\\pbik\\tests\\test_v1136.py

Every model here is invented in the test itself: no real names, IDs, values or sources.
"""
import os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, daxeval as DE  # noqa: E402


def tiny(measures, columns=None, rels=None, tables=None):
    """A contract dict: table T (Num, Name, Unused, Label = [Num] & " - " & [Name]) plus what the test adds."""
    t = {"columns": columns or {"Num": {"type": "int64"}, "Name": {"type": "string"}, "Unused": {"type": "string"},
                                "Label": {"type": "string", "expression": '[Num] & " - " & [Name]'}},
         "measures": measures, "source": "m"}
    c = {"model": "Tiny", "tables": {"T": t}, "relationships": rels or [], "flags": [], "rules": []}
    c["tables"].update(tables or {})
    return c


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v1136_"))
        (self.root / "design" / "specs").mkdir(parents=True)


# ---------------------------------------------------------------- 1: columns behind a calculated column
class OwnTableColumns(Tmp):
    def test_bare_names_are_the_columns_own_table(self):
        c = tiny({"Labels": {"expression": "COUNTROWS ( VALUES ( T[Label] ) )"}})
        sl, missing = S.slice_contract(c, {"visuals": [{"bindings": {"Values": ["[Labels]"]}}]})
        self.assertEqual(missing, [])
        self.assertEqual(sl["T"]["columns"], ["Num", "Name", "Label"])        # both it reads, itself, not Unused
        vals = {"T": {"Num": [1, 2, 2], "Name": ["a", "b", "b"], "Unused": ["x", "y", "z"]}}
        res = DE.run(c, {"slice": sl}, vals, ["Labels"])
        self.assertEqual((res[0]["status"], res[0].get("value")), ("value", 2), res)


# ---------------------------------------------------------------- 2: measures that need two selections at once
TOGGLES = {"Show": {"columns": {"Show": {"type": "string"}}, "measures": {}, "source": "enter-data"},
           "Mode": {"columns": {"Mode": {"type": "string"}}, "measures": {}, "source": "enter-data"}}
TOGGLE_MEASURES = {
    "Show Pick": {"expression": "SELECTEDVALUE ( Show[Show] )"},
    "Mode Pick": {"expression": "SELECTEDVALUE ( Mode[Mode] )"},
    "Both": {"expression": "IF ( NOT ISBLANK ( [Show Pick] ) && NOT ISBLANK ( [Mode Pick] ), SUM ( T[Num] ) )"}}


class TwoSelections(Tmp):
    def test_blank_unless_both_picked(self):
        c = tiny(TOGGLE_MEASURES, tables=TOGGLES)
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": ["[Both]", "[Show Pick]", "[Mode Pick]"]}}]})
        vals = {"T": {"Num": [1, 2, 3], "Name": ["a", "b", "c"]}, "Show": {"Show": ["Yes", "No"]},
                "Mode": {"Mode": ["Paid", "Allowed"]}}
        res = {r["measure"]: r for r in DE.run(c, {"slice": sl}, vals, ["Both", "Show Pick", "Mode Pick"])}
        self.assertEqual(res["Both"]["status"], "value", res)
        self.assertEqual(res["Both"]["value"], 6)
        self.assertIn("Show[Show] is", res["Both"]["when"])
        self.assertIn(" and Mode[Mode] is", res["Both"]["when"])
        self.assertNotIn(" and ", res["Show Pick"]["when"])            # one pick is enough for these


if __name__ == "__main__":
    unittest.main(verbosity=1)
