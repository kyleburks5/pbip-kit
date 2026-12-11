"""v1.13.14 tests: the size estimate of a grouped-then-joined DAX table, key copy before any date-part rule, the
slicer check, the load check blocking approval, and one preflight list of every hard error.

    python tools/pbik/tests/test_v11314.py

Every model here is invented (tests/synth_11314/fixtures.py): generic names, no real names, IDs, values or sources.
"""
import copy, importlib.util, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, synthgen as G, synthcheck as SC, synthload as SL, synthmirror as MI, tmdl  # noqa: E402
from pbikit import daxeval as DE  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FX = _load("fixtures14", HERE / "synth_11314" / "fixtures.py")


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11314_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        os.environ["PBIK_ENGINE_DEPS"] = "off"

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def project(self, shape, text=None):
        src, lay = FX.write(self.root / "ref", shape, text)
        c = S.contract(str(src), self.root)[0]
        for kind in ("m-code", "connection", "enter-data"):
            try:
                S.resolve(self.root, kind, "synthesize", every=True, out=lambda *a: None)
            except S.ContractError:
                pass
        it = iter([c["model"]])
        S.approve(self.root, "Test Person", ask=lambda p: next(it), out=lambda *a: None)
        S.write_json(self.root / "design/specs/generate.json",
                     {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "hints": {}, "plannedMeasures": {},
                      "deviations": []})
        return lay

    def make(self, shape, text=None):
        lay = self.project(shape, text)
        res = SC.make(self.root, lay, "Out")
        return res, self.root / "Out.SemanticModel"

    def values(self, lay):
        S.slice_(self.root, lay)
        c = S.load_contract(self.root)
        g = S.read_json(self.root / "design/specs/generate.json")
        G.calculated_tables(c, g)
        return c, g, G.generate_values(c, g)

    def mirror(self, folder):
        return MI.check(self.root, folder, S.load_contract(self.root))[0]

    def keys_found(self, c, v):
        for r in c["relationships"]:
            (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
            if ft in v and tt in v and fc in v[ft] and tc in v[tt]:
                many = {DE.jk(x) for x in v[ft][fc] if x is not None}
                self.assertTrue(many, r)
                self.assertTrue(many <= {DE.jk(x) for x in v[tt][tc]}, r)


# ---------------------------------------------------------------- step A: the size of a grouped-then-joined table
class SizeEstimate(Tmp):
    def test_group_then_join_is_capped_at_fact_rows_times_map_rows_per_store(self):
        c, g, v = self.values(self.project("group_join"))
        fact = len(v["Sales Table"]["Amount"])
        keys = v["Store Group Map"]["Store Key"]
        per_store = len(keys) / len(set(keys))
        n = SL.estimate(c, g, "Store Day Groups", v)
        self.assertIsNotNone(n)
        self.assertLessEqual(n, fact * per_store + 1e-9)

    def test_grouping_one_tables_columns_is_capped_at_its_rows(self):
        c, g, v = self.values(self.project("group_join"))
        n = SL.estimate(c, g, "Store Day Sales", v)
        self.assertIsNotNone(n)
        self.assertLessEqual(n, len(v["Sales Table"]["Amount"]))

    def test_a_real_cross_join_is_still_refused(self):
        lay = self.project("cross_join")
        c, g, v = self.values(lay)
        n = SL.estimate(c, g, "Every Pair", v)
        self.assertEqual(n, len(v["Sales Table"]["Amount"]) * len(v["Store Group Map"]["Store Key"]))
        gf = self.root / "design/specs/generate.json"
        gen = S.read_json(gf)
        gen["maxTableRows"] = n - 1
        S.write_json(gf, gen)
        res = SC.make(self.root, lay, "Out")
        self.assertTrue(any(x.startswith("Every Pair would have about") for x in res["load"]["errors"]),
                        res["load"]["errors"])
        self.assertIn("not written", res["written"])

    def test_the_grouped_join_model_is_written(self):
        res, folder = self.make("group_join")
        self.assertEqual(res["load"]["errors"], [])
        self.assertEqual(res["written"], "written")


# ---------------------------------------------------------------- step B: keys before any date-part rule
class KeyCopyFirst(Tmp):
    def test_every_key_is_found(self):
        c, g, v = self.values(self.project("calendar_named"))
        self.keys_found(c, v)

    def test_a_query_table_named_like_a_calendar_is_not_a_date_table(self):
        c, g, v = self.values(self.project("calendar_named"))
        days = sorted(set(v["Calendar"]["Month Start"]))
        every_day = len(days) == len(v["Calendar"]["Month Start"]) and (days[-1] - days[0]).days + 1 == len(days)
        self.assertFalse(every_day)                    # not built as a date table (one row per day) from its name
        self.assertTrue(set(v["Calendar"]["Months"]) <= set(v["Month List"]["Months"]))

    def test_the_real_date_table_still_gets_one_row_per_day(self):
        c, g, v = self.values(self.project("calendar_named"))
        d = v["Date Table"]["Date"]
        self.assertEqual(len(d), len(set(d)))
        self.assertEqual((max(d) - min(d)).days + 1, len(d))
        self.assertEqual((min(d).month, min(d).day, max(d).month, max(d).day), (1, 1, 12, 31))

    def test_the_model_loads(self):
        res, folder = self.make("calendar_named")
        self.assertEqual(res["load"]["errors"], [])
        self.assertEqual(res["written"], "written")


# ---------------------------------------------------------------- step C: the slicer check
class SlicerCheck(Tmp):
    def selections(self):
        from pbikit import synthselect as SS
        lay = self.project("slicer_pages")
        c, g, v = self.values(lay)
        return {r["visual"]: r for r in SS.check(c, g, v, S.read_json(lay))}

    def test_the_slicer_that_matters_is_checked_on_its_measure_only(self):
        r = self.selections()["P1-V01"]
        self.assertTrue(r["changes"])
        self.assertIsNone(r["why"])
        self.assertEqual(r["compared"], ["Total Amount"])        # the page title doesn't use the store field

    def test_a_slicer_no_measure_depends_on_couldnt_be_checked(self):
        r = self.selections()["P2-V01"]
        self.assertIsNone(r["why"])
        self.assertIsNone(r["changes"])
        self.assertEqual(r["compared"], [])
        self.assertEqual(r["leftOut"], 2)

    def test_the_window_says_couldnt_be_checked_with_the_count(self):
        from pbikit import synthselect as SS
        res = {"results": [], "selections": list(self.selections().values())}
        lines = SC.problem_lines(res)
        self.assertFalse(any("may not work" in x for x in lines), lines)
        hit = [x for x in lines if "couldn't be checked" in x]
        self.assertEqual(len(hit), 1, lines)
        self.assertIn("1 slicer couldn't be checked", hit[0])
        self.assertIn("P2-V01", hit[0])
        self.assertIn("2 measures on its page", hit[0])
        said = SS.lines(res["selections"])
        self.assertIn("1 couldn't be checked", said[0])


# ---------------------------------------------------------------- steps D and I: a model that won't load
class WontLoad(Tmp):
    HINT = {"Sales Table": {"values": {"Priority Rank": ["High", "Low"]}}}   # words for a whole-number column

    def contract_only(self, shape, hints=None):
        src, lay = FX.write(self.root / "ref", shape)
        c = S.contract(str(src), self.root)[0]
        for kind in ("m-code", "connection", "enter-data"):
            try:
                S.resolve(self.root, kind, "synthesize", every=True, out=lambda *a: None)
            except S.ContractError:
                pass
        S.write_json(self.root / "design/specs/generate.json",
                     {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "hints": hints or {},
                      "plannedMeasures": {}, "deviations": []})
        main = self.root / "design/specs/layout.json"
        main.write_text(lay.read_text(encoding="utf-8"), encoding="utf-8")
        return main

    # step I: one list of every hard error, with the counts, before anything is written
    def test_three_errors_are_listed_together(self):
        """v1.13.18: restored at full strength: three hard errors of two kinds, every one listed with the counts."""
        lay = self.contract_only("three_errors", self.HINT)
        res = SC.run(self.root, lay, engine=False)
        errs = res["load"]["errors"]
        self.assertEqual(len(errs), 3, errs)
        self.assertEqual(res["load"]["kinds"], {"notype": 1, "across": 2})
        text = G.refusal(errs, res["load"]["kinds"])
        self.assertIn("3 problems (", text)
        for words in ("1 column with no type", "2 joins across types"):
            self.assertIn(words, text)
        for words in ("Sales Table[Note]", "Sales Table[Product Key]", "Sales Table[Store Key]"):
            self.assertTrue(any(words in x for x in errs), words)
        for k, x in enumerate(errs, 1):
            self.assertIn(f"{k}) {x}", text)
        self.assertNotIn("more)", text)

    def test_nothing_is_written(self):
        """v1.13.18: the writer's rows step itself refuses with all three (not only because nothing is approved)."""
        self.contract_only("three_errors", self.HINT)
        c = S.load_contract(self.root, need_approval=False)
        g = dict(S.read_json(self.root / "design/specs/generate.json"), slice={t: {} for t in c["tables"]})
        with self.assertRaises(S.HardErrors) as e:
            G.generate_values(c, g, root=self.root)
        self.assertEqual(len(e.exception.errors), 3)
        self.assertEqual(e.exception.kinds, {"notype": 1, "across": 2})
        with self.assertRaises(S.ContractError):
            G.generate(self.root, "Out")
        self.assertFalse((self.root / "Out.SemanticModel" / "definition" / "tables").exists())

    # step D: the approve step refuses in code
    def test_approve_refuses_when_the_model_wont_load(self):
        self.contract_only("three_errors", self.HINT)
        with self.assertRaises(S.ContractError) as e:
            S.approve(self.root, "Test Person", ask=lambda p: "x", out=lambda *a: None)
        msg = str(e.exception)
        self.assertIn("would not load in Desktop", msg)
        self.assertIn("3 problems", msg)
        self.assertFalse(S.approved(S.read_json(self.root / "design/specs/contract.json")))

    def test_every_hard_error_blocks_not_only_two(self):
        lay = self.contract_only("cross_join")                      # one error only: a DAX table over the cap
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["maxTableRows"] = 1000
        S.write_json(gf, g)
        with self.assertRaises(S.ContractError):
            S.approve(self.root, "Test Person", ask=lambda p: "x", out=lambda *a: None)

    # step D: the window says so and offers no Yes
    def test_the_window_offers_no_yes(self):
        from pbikit import gates as GT
        self.contract_only("three_errors", self.HINT)
        doc = GT.prepare("synth-approve", self.root)
        self.assertNotIn("Nothing needs you", doc["summary"])
        self.assertIn("can't be approved yet", doc["summary"])
        self.assertIn("3 problems", doc["summary"])
        self.assertTrue(doc.get("blocked"))
        self.assertNotIn("Yes or No", GT.next_line(doc))
        self.assertIn("no Yes", GT.next_line(doc))
        self.assertIn("click Close", GT.opened_line(doc))
        self.assertNotIn("Yes or No", GT.opened_line(doc))
        seen = []

        def dialog(title, text, code=False, details="", blocked=False):
            seen.append(blocked)
            return "yes"                                 # even a Yes from a stub approves nothing
        self.assertEqual(GT.run("synth-approve", self.root, dialog=dialog, out=lambda *a: None), "declined")
        self.assertEqual(seen, [True])
        self.assertFalse(S.approved(S.read_json(self.root / "design/specs/contract.json")))
        self.assertIn("$y.Visible = $false", GT.DIALOG_PS)     # the real window hides Yes in blocked mode

    def test_warnings_stay_warnings(self):
        from pbikit import gates as GT
        self.contract_only("slicer_pages")                 # a slicer that couldn't be checked: a warning only
        doc = GT.prepare("synth-approve", self.root)
        self.assertIn("Nothing needs you", doc["summary"])
        self.assertFalse(doc.get("blocked"))
        S.approve(self.root, "Test Person", ask=lambda p: next(iter([S.load_contract(
            self.root, need_approval=False)["model"]])), out=lambda *a: None)


# ---------------------------------------------------------------- step G: guesses replaced by rules from the script
class SweepFixes(Tmp):
    def test_a_query_loaded_map_is_not_sized_like_a_fact(self):
        # the map comes from a query (not typed in): it has no numbers or dates of its own, so it is a map
        c, g, v = self.values(self.project("group_join_query_map"))
        fact = len(v["Sales Table"]["Amount"])
        keys = v["Store Group Map"]["Store Key"]
        self.assertLess(len(keys), fact)
        self.assertLessEqual(len(keys), 2 * len(v["Store Table"]["Store Key"]))
        self.keys_found(c, v)
        n = SL.estimate(c, g, "Store Day Groups", v)
        self.assertLessEqual(n, SL.cap(g))

    def test_the_query_map_model_loads(self):
        res, folder = self.make("group_join_query_map")
        self.assertEqual(res["load"]["errors"], [])
        self.assertTrue(any(x.startswith("Store Group Map: a map") for x in res["load"]["said"]), res["load"]["said"])
        self.assertEqual(res["written"], "written")

    def test_the_automatic_fix_never_puts_words_in_a_number_column(self):
        res, folder = self.make("word_filter_on_number")
        self.assertEqual(res["load"]["errors"], [])
        self.assertFalse(any("Priority Rank] now has" in x for x in res.get("fixes") or []), res.get("fixes"))

    def test_a_natural_join_is_not_sized_as_its_first_table(self):
        c, g, v = self.values(self.project("group_join"))
        c = copy.deepcopy(c)
        c["tables"]["Store Day Sales"]["expression"] = "NATURALINNERJOIN ( 'Store Table', 'Store Group Map' )"
        n = SL.estimate(c, g, "Store Day Sales", v)
        many = len(v["Store Group Map"]["Store Key"])
        self.assertTrue(n is None or n >= many, n)


if __name__ == "__main__":
    unittest.main()
