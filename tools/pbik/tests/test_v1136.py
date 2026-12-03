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


# ---------------------------------------------------------------- 3: measures the check skips
class Skipped(Tmp):
    def test_each_skipped_measure_has_a_reason(self):
        from pbikit import synthcheck as SC
        sys.path.insert(0, str(HERE))
        import test_v1135 as V
        V.made_up(self.root)
        lay = self.root / "small_layout.json"
        S.write_json(lay, {"visuals": [{"id": "P1-V01", "bindings": {"Values": ["[Total Paid]"]}}]})
        res = SC.run(self.root, lay)
        c = S.read_json(self.root / "design/specs/contract.json")
        every = [m for t in c["tables"].values() for m in t["measures"]]
        checked = {r["measure"] for r in res["results"]}
        self.assertEqual(sorted(checked | {x["measure"] for x in res["skipped"]}), sorted(every))
        self.assertTrue(all(x["why"] == "not used by the report" for x in res["skipped"]))
        self.assertIn(f"{len(res['skipped'])} measures skipped", res["lines"][0])
        said = [x for x in res["lines"] if x.startswith("Skipped (not blank, not checked): ")]
        self.assertEqual(len(said), 1)
        for x in res["skipped"]:
            self.assertIn(x["measure"], said[0])
        self.assertFalse(any(" is blank" in x for x in res["lines"]))


# ---------------------------------------------------------------- 4: the slice check
WHOLE = HERE / "synth_whole" / "model.tmdl"


class SliceCheck(Tmp):
    def test_measures_only_their_slice(self):
        from pbikit import synthcheck as SC
        res = SC.slice_check(WHOLE, ["Total Paid", "[Female Members]", "Nope"])
        self.assertEqual([r["measure"] for r in res["results"]], ["Total Paid", "Female Members"])
        self.assertTrue(all(r["status"] == "value" for r in res["results"]))
        self.assertLess(res["tables"], res["modelTables"])               # never the whole model
        self.assertEqual(res["missing"], ["[Nope]"])
        text = " | ".join(res["lines"])
        self.assertIn("2 pass, 0 blank, 0 error", text)
        for r in res["results"]:
            if abs(r["value"]) >= 100:
                self.assertNotIn(str(round(r["value"])), text)           # no values shown
        self.assertEqual(list(self.root.rglob("*.json")), [])            # nothing written

    def test_html_wireframe(self):
        from pbikit import synthcheck as SC
        wf = self.root / "wire.html"
        wf.write_text('<html><body><div data-id="P1-V01"><h3>Total Paid</h3></div>'
                      '<div data-id="P1-V02" data-measure="Readmit Rate">rate</div><p>Spouse Paid by month</p>'
                      '<style>.x{}</style></body></html>', encoding="utf-8")
        res = SC.slice_check(WHOLE, wireframe=wf)
        self.assertEqual(sorted(r["measure"] for r in res["results"]), ["Readmit Rate", "Spouse Paid", "Total Paid"])
        self.assertTrue(all(r["status"] == "value" for r in res["results"]), res["lines"])

    def test_two_picks_named(self):
        from pbikit import synthcheck as SC
        f = self.root / "toggles.tmdl"
        f.write_text(TOGGLE_SCRIPT, encoding="utf-8")
        res = SC.slice_check(f, ["Both"])
        self.assertEqual(res["results"][0]["status"], "value", res["lines"])
        self.assertIn(" and ", res["lines"][1])


# ---------------------------------------------------------------- 5: never fail silently
class NeverSilent(Tmp):
    def test_window_lists_measures_still_blank(self):
        from pbikit import synthcheck as SC, gates as GT
        sys.path.insert(0, str(HERE))
        import test_v1135 as V
        V.made_up(self.root)
        cf = self.root / "design/specs/contract.json"
        c = S.read_json(cf)
        c["tables"]["_Measures"]["measures"]["Never"] = {
            "expression": "IF ( [Total Paid] = -1, 1 )"}          # blank whatever the made-up rows hold
        c["tables"]["_Measures"]["measures"]["Path"] = {"expression": "PATHLENGTH ( \"a|b\" )"}
        S.write_json(cf, c)
        lay = self.root / "small_layout.json"
        S.write_json(lay, {"visuals": [{"id": "P1-V01", "bindings": {"Values": ["[Total Paid]", "[Never]", "[Path]"]}}]})
        SC.run(self.root, lay)
        text = GT.model_summary(c, self.root)
        blank = [x for x in text if "may show blank" in x]
        self.assertEqual(len(blank), 1, text)
        self.assertTrue(blank[0].startswith("1 measure may show blank: Never. Reason: "), blank)
        self.assertTrue(any(x.startswith("1 measure couldn't be checked here: Path. Reason: it uses") for x in text), text)
        self.assertFalse(any("Total Paid" in x for x in text))


TOGGLE_SCRIPT = """createOrReplace

	table T
		column Num
			dataType: int64
			sourceColumn: Num

		measure Both = IF ( NOT ISBLANK ( SELECTEDVALUE ( Show[Show] ) ) && NOT ISBLANK ( SELECTEDVALUE ( Mode[Mode] ) ), COUNTROWS ( T ) )

		partition T = m
			source = Sql.Database("example.invalid", "db")

	table Show
		column Show
			dataType: string
			sourceColumn: Show

		partition Show = m
			source = Sql.Database("example.invalid", "db")

	table Mode
		column Mode
			dataType: string
			sourceColumn: Mode

		partition Mode = m
			source = Sql.Database("example.invalid", "db")
"""


if __name__ == "__main__":
    unittest.main(verbosity=1)
