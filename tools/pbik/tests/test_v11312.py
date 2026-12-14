"""v1.13.12 tests: the made-up model copies every property the real script sets, by default; the mirror check compares
every property.

    python tools\\pbik\\tests\\test_v11312.py

Every model here is invented (tests/synth_11312/fixtures.py): generic names, no real names, IDs, values or sources.
"""
import importlib.util, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, synthcheck as SC, synthmirror as MI, tmdl  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FX = _load("fixtures12", HERE / "synth_11312" / "fixtures.py")


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11312_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        os.environ["PBIK_ENGINE_DEPS"] = "off"

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def project(self, shape, edit=None):
        src, lay = FX.write(self.root / "ref", shape)
        c = S.contract(str(src), self.root)[0]
        if edit:
            edit(c)
            S.write_json(self.root / "design/specs/contract.json", c)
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

    def make(self, shape, edit=None):
        lay = self.project(shape, edit)
        res = SC.make(self.root, lay, "Out")
        return res, self.root / "Out.SemanticModel"

    def mirror(self, folder):
        return MI.check(self.root, folder, S.load_contract(self.root))[0]


def formats(folder):
    m = tmdl.load(folder)
    return {(t.name, x.name): x.format_string for t in m.tables.values() for x in t.columns.values()}


# ---------------------------------------------------------------- step 1: number formats on columns
class NumberFormats(Tmp):
    def test_every_kind_of_column_format_is_copied_as_written(self):
        res, folder = self.make("formats")
        self.assertEqual(res["written"], "written", res["lines"])
        got = formats(folder)
        self.assertEqual(got[("Fact Table", "Units")], "#,0")
        self.assertEqual(got[("Fact Table", "Weight")], "#,0.000")
        self.assertEqual(got[("Fact Table", "Amount")], FX.CURRENCY)
        self.assertEqual(got[("Fact Table", "Rate")], "0.0%")
        self.assertEqual(got[("Date Table", "Year")], "0")
        self.assertEqual(self.mirror(folder), [])

    def test_three_whole_number_columns_keep_their_format_whatever_the_contract_recorded(self):
        # the v1.13.11 refusal: the contract carried only the properties its builder knew; Units, Visits and Calls
        # lost "#,0" and the mirror check refused the model. A contract that didn't record every property is never
        # written from: it stops and says to make the contract again.
        def older(c):
            c["version"] = 1
            for t in c["tables"].values():
                for col in t["columns"].values():
                    col.pop("formatString", None)
                    col.pop("props", None)
        res, folder = self.make("formats", edit=older)
        if res["written"] == "written":
            got = formats(folder)
            for x in ("Units", "Visits", "Calls"):
                self.assertEqual(got[("Fact Table", x)], "#,0", x)
        else:
            self.assertIn("make the contract again", res["written"])
            self.assertNotIn("format None", res["written"])

    def test_a_calculation_group_column_keeps_its_format_and_sort(self):
        res, folder = self.make("calcgroup")
        self.assertEqual(res["written"], "written", res["lines"])
        m = tmdl.load(folder)
        self.assertEqual(m.tables["Time Calc"].columns["Ordinal"].format_string, "#,0")
        self.assertEqual(m.tables["Time Calc"].columns["Name"].sort_by, "Ordinal")
        self.assertEqual(self.mirror(folder), [])


    def test_the_three_column_variant_keeps_hash_comma_zero(self):
        res, folder = self.make("threecols")
        self.assertEqual(res["written"], "written", res["lines"])
        got = formats(folder)
        for x in ("Units", "Visits", "Calls"):
            self.assertEqual(got[("Fact Table", x)], "#,0", x)
        self.assertEqual(self.mirror(folder), [])


# ---------------------------------------------------------------- step 5: the kitchen sink
class KitchenSink(Tmp):
    def setUp(self):
        super().setUp()
        self.notes = []

    def project(self, shape, edit=None):
        src, lay = FX.write(self.root / "ref", shape)
        S.contract(str(src), self.root, notes=self.notes.append)
        for kind, how in (("m-code", "synthesize"), ("connection", "synthesize"), ("enter-data", "synthesize"),
                          ("rls", "drop"), ("entity", "synthesize")):
            try:
                S.resolve(self.root, kind, how, every=True, out=lambda *a: None)
            except S.ContractError:
                pass
        c = S.load_contract(self.root, need_approval=False)
        if edit:
            edit(c)
            S.write_json(self.root / "design/specs/contract.json", c)
        it = iter([c["model"]])
        S.approve(self.root, "Test Person", ask=lambda p: next(it), out=lambda *a: None)
        S.write_json(self.root / "design/specs/generate.json",
                     {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "hints": {}, "plannedMeasures": {},
                      "deviations": []})
        return lay

    def test_the_kitchen_sink_is_written_and_mirrors_clean(self):
        res, folder = self.make("sink")
        self.assertEqual(res["written"], "written", res["lines"])
        self.assertEqual(self.mirror(folder), [])
        self.assertEqual(self.notes, [], "every property in the sink is one the kit knows")

    def test_the_sink_uses_most_of_the_inventory(self):
        from pbikit import synthprops as P
        src, _ = FX.write(self.root / "ref", "sink")
        pm = P.read(src)
        seen = set()

        def walk(kind, node):
            for k in node.kids:
                seen.add((kind, k.kw))
                sub = {"column": "column", "measure": "measure", "hierarchy": "hierarchy", "level": "level",
                       "calendar": "calendar", "calculationGroup": "calculationGroup"}.get(k.kw)
                if sub:
                    walk(sub, k)
        for t in pm.tables.values():
            walk("table", t)
        for n in pm.model:
            seen.add(("model", n.kw))
        for r in pm.relationships:
            walk("relationship", r)
        for kind in ("role", "perspective", "expression", "function"):
            self.assertTrue(pm.objects.get(kind), kind)
        used = {(k, p) for k, ps in P.KNOWN.items() for p in ps if (k, p) in seen}
        self.assertGreaterEqual(len(used), 60, sorted(used))

    def test_what_is_left_out_is_said_and_unused_functions_too(self):
        lay = self.project("sink")
        S.slice_(self.root, lay)
        from pbikit import synthgen as G
        notes = []
        G.generate(self.root, "Out", notes=notes)
        text = " ".join(notes)
        for word in ("row-level security role", "perspective", "Power Query query or parameter",
                     "DAX function(s) nothing in the made-up model calls"):
            self.assertIn(word, text)
        d = self.root / "Out.SemanticModel" / "definition"
        self.assertIn("Sink.Twice", (d / "functions.tmdl").read_text(encoding="utf-8"))
        self.assertNotIn("Sink.Unused", (d / "functions.tmdl").read_text(encoding="utf-8"))
        self.assertNotIn("db.example.invalid", "".join(f.read_text(encoding="utf-8") for f in d.rglob("*.tmdl")))
        self.assertNotIn("00000000-0000-4000-8000", "".join(f.read_text(encoding="utf-8") for f in d.rglob("*.tmdl")),
                         "no lineageTag of the real model is copied")

    def test_removing_any_one_property_is_named_by_the_mirror_check(self):
        # teeth: every copied property line of every column and measure, taken out one at a time, is caught
        _, folder = self.make("sink")
        f = folder / "definition" / "tables" / "Fact Table.tmdl"
        base = f.read_text(encoding="utf-8")
        lines = base.split("\n")
        checked = 0
        for k, ln in enumerate(lines):
            if ln.startswith("	partition"):
                break                                      # the rows: on EXCEPTIONS (made up)
            s = ln.strip()
            if ln.startswith("\t\t") and not ln.startswith("\t\t\t") and s and not s.startswith(
                    ("dataType", "lineageTag", "sourceColumn", "annotation", "///")) and ":" in s:
                key = s.split(":")[0]
                f.write_text("\n".join(lines[:k] + lines[k + 1:]), encoding="utf-8")
                errs = self.mirror(folder)
                self.assertTrue(any(f"property {key} missing" in e for e in errs), (s, errs))
                checked += 1
        f.write_text(base, encoding="utf-8")
        self.assertGreaterEqual(checked, 20)
        self.assertEqual(self.mirror(folder), [])

    def test_a_changed_description_and_a_changed_dax_are_named(self):
        _, folder = self.make("sink")
        f = folder / "definition" / "tables" / "Fact Table.tmdl"
        f.write_text(f.read_text(encoding="utf-8").replace("/// Every unit sold.", "/// Something else.")
                     .replace("SUM ( 'Fact Table'[Amount] )", "MAX ( 'Fact Table'[Amount] )"), encoding="utf-8")
        errs = self.mirror(folder)
        self.assertTrue(any("Fact Table[Total Units] (measure): description" in e for e in errs), errs)
        self.assertTrue(any("Fact Table[Total Amount] (measure): its DAX" in e for e in errs), errs)

    def test_a_level_column_the_report_doesnt_use_is_kept_with_its_hierarchy(self):
        _, folder = self.make("sink")
        m = tmdl.load(folder)
        self.assertIn("Category Order", m.tables["Product Lookup"].columns)      # Category's sort-by column
        self.assertIn("Product Tree", m.tables["Product Lookup"].hierarchies)
        self.assertIn("Calendar", m.tables["Date Table"].hierarchies)


class CopyRules(Tmp):
    def test_an_unknown_property_is_copied_as_written_and_said(self):
        text = FX.formats()[0].replace("formatString: #,0.000", "formatString: #,0.000\n\t\t\t\t\tfutureSetting: 42")
        src, lay = FX.write(self.root / "ref", "formats")
        src.write_text(text, encoding="utf-8")
        said = []
        S.contract(str(src), self.root, notes=said.append)
        self.assertTrue(any("futureSetting" in x and "copied as written" in x for x in said), said)
        for kind in ("m-code", "connection"):
            S.resolve(self.root, kind, "synthesize", every=True, out=lambda *a: None)
        c = S.load_contract(self.root, need_approval=False)
        it = iter([c["model"]])
        S.approve(self.root, "Test Person", ask=lambda p: next(it), out=lambda *a: None)
        S.write_json(self.root / "design/specs/generate.json", {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"],
                                                               "hints": {}, "plannedMeasures": {}, "deviations": []})
        res = SC.make(self.root, lay, "Out")
        self.assertEqual(res["written"], "written", res["lines"])
        self.assertIn("futureSetting: 42", (self.root / "Out.SemanticModel/definition/tables/Fact Table.tmdl")
                      .read_text(encoding="utf-8"))

    def test_a_property_pointing_outside_the_model_stops_by_name(self):
        text = FX.formats()[0].replace("formatString: #,0.000", "formatString: #,0.000\n\t\t\t\t\tsortByColumn: Ghost")
        src, lay = FX.write(self.root / "ref", "formats")
        src.write_text(text, encoding="utf-8")
        with self.assertRaises(S.ContractError) as e:        # v1.13.21: already refused at the approval, as Desktop
            self.project_from(src)                            # refuses a sort column that isn't there
            S.slice_(self.root, lay)
        self.assertIn("Fact Table[Weight]", str(e.exception))
        self.assertIn("Ghost", str(e.exception))

    def project_from(self, src):
        c = S.contract(str(src), self.root)[0]
        for kind in ("m-code", "connection"):
            try:
                S.resolve(self.root, kind, "synthesize", every=True, out=lambda *a: None)
            except S.ContractError:
                pass                                       # no flag of that kind
        c = S.load_contract(self.root, need_approval=False)
        it = iter([c["model"]])
        S.approve(self.root, "Test Person", ask=lambda p: next(it), out=lambda *a: None)
        S.write_json(self.root / "design/specs/generate.json", {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"],
                                                               "hints": {}, "plannedMeasures": {}, "deviations": []})

    def test_nothing_is_invented(self):
        # a date column with no format gets none, and a real measure with no format gets none (v1.13.12)
        res, folder = self.make("formats")
        m = tmdl.load(folder)
        self.assertIsNone(m.tables["Fact Table"].columns["Order Date"].format_string)
        self.assertIsNone(m.tables["Fact Table"].measures["Total Units"].format_string)
        self.assertIsNone(m.tables["Fact Table"].columns["Units"].summarize_by)

    def test_a_tmsl_model_keeps_every_property(self):
        bim = {"name": "Made Up", "compatibilityLevel": 1604, "model": {"culture": "en-US", "tables": [
            {"name": "Fact Table", "description": "Orders.", "columns": [
                {"name": "Units", "dataType": "int64", "sourceColumn": "Units", "formatString": "#,0",
                 "displayFolder": "Numbers", "description": "How many.", "isAvailableInMdx": False},
                {"name": "Rate", "dataType": "double", "sourceColumn": "Rate", "formatString": "0.0%"}],
             "measures": [{"name": "Total Units", "expression": "SUM ( 'Fact Table'[Units] )", "formatString": "#,0",
                           "displayFolder": "Numbers", "isHidden": True}],
             "partitions": [{"name": "p", "source": {"type": "m", "expression": "let Source = 1 in Source"}}]}]}}
        src = self.root / "ref" / "model.bim"
        src.parent.mkdir(parents=True)
        src.write_text(json.dumps(bim), encoding="utf-8")
        lay = self.root / "ref" / "layout.json"
        lay.write_text(json.dumps(FX._layout([("tableEx", {"Values": ["'Fact Table'[Units]", "'Fact Table'[Rate]",
                                                                      "[Total Units]"]})])), encoding="utf-8")
        self.project_from(src)
        res = SC.make(self.root, lay, "Out")
        self.assertEqual(res["written"], "written", res["lines"])
        text = (self.root / "Out.SemanticModel/definition/tables/Fact Table.tmdl").read_text(encoding="utf-8")
        for want in ("formatString: #,0", "displayFolder: Numbers", "/// How many.", "isAvailableInMdx: false",
                     "formatString: 0.0%", "/// Orders.", "isHidden"):
            self.assertIn(want, text)
        self.assertEqual(self.mirror(self.root / "Out.SemanticModel"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
