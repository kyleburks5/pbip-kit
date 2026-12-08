"""v1.13.13 tests: the made-up model joins keys of any two number types, keeps each side's type as written, and works
out an untyped calculated-table key from where it comes from.

    python tools\\pbik\\tests\\test_v11313.py

Every model here is invented (tests/synth_11313/fixtures.py): generic names, no real names, IDs, values or sources.
"""
import importlib.util, json, os, pathlib, sys, tempfile, unittest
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


FX = _load("fixtures13", HERE / "synth_11313" / "fixtures.py")


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11313_"))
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


def types(folder):
    m = tmdl.load(folder)
    return {(t.name, x.name): x.data_type for t in m.tables.values() for x in t.columns.values()}


# ---------------------------------------------------------------- step 1: keys across number types
class NumberKeys(Tmp):
    CASES = (("decimal_key", "double", "int64"), ("whole_on_many", "int64", "double"))

    def test_a_fixed_decimal_joined_to_another_number_type_is_refused_by_name(self):
        # Desktop 2.160 (2026-12-08): a fixed decimal key joined to a whole or a decimal number found no key at all
        for shape, fact, dim in (("fixed_key", "fixed-decimal", "whole-number"),
                                 ("fixed_on_decimal", "fixed-decimal", "decimal-number")):
            with self.subTest(shape=shape):
                self.setUp()
                with self.assertRaises(S.ContractError) as e:
                    self.make(shape)
                self.assertIn(f"Sales Table[Product Key] ({fact}) and Product Table[Product Key] ({dim})",
                              str(e.exception))
                self.assertIn("fixed decimal", str(e.exception))
                self.assertFalse((self.root / "Out.SemanticModel").exists())

    def test_whole_and_decimal_number_keys_join_and_the_model_writes(self):
        for shape, fact, dim in self.CASES:
            with self.subTest(shape=shape):
                self.setUp()
                res, folder = self.make(shape)
                self.assertEqual(res["written"], "written", res["lines"])
                ty = types(folder)
                self.assertEqual(ty[("Sales Table", "Product Key")], fact)      # as written
                self.assertEqual(ty[("Product Table", "Product Key")], dim)
                self.assertEqual(self.mirror(folder), [])

    def test_every_many_side_key_is_found_with_equal_values(self):
        for shape, fact, dim in self.CASES:
            with self.subTest(shape=shape):
                self.setUp()
                c, g, v = self.values(self.project(shape))
                self.keys_found(c, v)
                self.assertEqual(SL.check(c, g, v)["errors"], [])
                many = v["Sales Table"]["Product Key"]
                one = v["Product Table"]["Product Key"]
                for side, typ in ((many, fact), (one, dim)):              # each value in its own column's type
                    want = int if typ == "int64" else float
                    self.assertTrue(all(type(x) is want for x in side if x is not None), (shape, typ, side[:3]))
                    self.assertTrue(all(float(x).is_integer() for x in side if x is not None))

    def test_a_number_and_a_date_stay_refused_by_name(self):
        text = FX.decimal_key()[0].replace("column 'Product Key'\n\t\t\t\t\tdataType: int64",
                                           "column 'Product Key'\n\t\t\t\t\tdataType: dateTime")
        self.assertNotEqual(text, FX.decimal_key()[0])
        with self.assertRaises(S.ContractError) as e:
            self.make("decimal_key", text=text)
        self.assertIn("Sales Table[Product Key] (decimal-number) and Product Table[Product Key] (date)", str(e.exception))
        self.assertFalse((self.root / "Out.SemanticModel").exists())

    def test_a_date_and_text_stay_refused(self):
        c = {"tables": {"A": {"columns": {"K": {"type": "dateTime"}}}, "B": {"columns": {"K": {"type": "string"}}}}}
        self.assertIn("joined across types", SL.cross_type(c, {"from": "A[K]", "to": "B[K]"}))
        c["tables"]["A"]["columns"]["K"]["type"] = "double"
        self.assertIn("joined across types", SL.cross_type(c, {"from": "A[K]", "to": "B[K]"}))   # decimal and text
        for a, b in (("double", "int64"), ("int64", "double"), ("int64", "string"), ("decimal", "decimal")):
            c["tables"]["A"]["columns"]["K"]["type"], c["tables"]["B"]["columns"]["K"]["type"] = a, b
            self.assertIsNone(SL.cross_type(c, {"from": "A[K]", "to": "B[K]"}), (a, b))
        for a, b in (("decimal", "int64"), ("double", "decimal"), ("dateTime", "int64")):
            c["tables"]["A"]["columns"]["K"]["type"], c["tables"]["B"]["columns"]["K"]["type"] = a, b
            self.assertIn("joined across types", SL.cross_type(c, {"from": "A[K]", "to": "B[K]"}) or "", (a, b))

    def test_a_fractional_key_on_a_whole_number_side_is_refused_by_name(self):
        c = {"tables": {"F": {"columns": {"K": {"type": "int64"}}}, "D": {"columns": {"K": {"type": "double"}}}}}
        out = {"F": {"K": [1.5, 2.0]}, "D": {"K": [1.5, 2.0]}}
        with self.assertRaises(S.ContractError) as e:
            G.own_types(c, {("F", "K"): ("D", "K")}, out)
        self.assertIn("F[K]", str(e.exception))
        self.assertIn("D[K]", str(e.exception))


# ---------------------------------------------------------------- step 2: an untyped key in a calculated table
class UntypedCalcKey(Tmp):
    def test_the_key_type_comes_from_its_source_column_never_text(self):
        lay = self.project("untyped_calc_key")
        c, g, v = self.values(lay)
        self.assertEqual(c["tables"]["Store Pick"]["columns"]["Store Key"]["type"], "int64")
        self.assertEqual(c["tables"]["Store Pick"]["columns"]["Pick Label"]["type"], "string")
        self.keys_found(c, v)
        self.assertEqual(SL.check(c, g, v)["errors"], [])

    def test_the_model_writes_and_mirrors_clean(self):
        res, folder = self.make("untyped_calc_key")
        self.assertEqual(res["written"], "written", res["lines"])
        self.assertEqual(self.mirror(folder), [])

    def _variant(self, expr):
        base = FX.untyped_calc_key()[0]
        text = base.replace("\"Store Key\", 'Store Table'[Store Key]", "\"Store Key\", " + expr)
        self.assertNotEqual(text, base)
        return text

    def test_a_key_whose_source_cant_be_found_stops_and_names_the_column(self):
        for expr in ("BLANK ( )", "[Unknown Measure]", "'Missing Table'[Missing Column]",
                     "IF ( TRUE (), 'Store Table'[Store Key], 'Store Table'[Store Name] )"):   # branches disagree
            with self.subTest(expr=expr):
                self.setUp()
                with self.assertRaises(S.ContractError) as e:
                    self.values(self.project("untyped_calc_key", text=self._variant(expr)))
                self.assertIn("Store Pick[Store Key]", str(e.exception))
                self.assertIn("rather than guess", str(e.exception))

    def test_a_function_that_keeps_its_columns_type_is_typed_from_it(self):
        lay = self.project("untyped_calc_key", text=self._variant("SELECTEDVALUE ( 'Store Table'[Store Key] )"))
        c, g, v = self.values(lay)
        self.assertEqual(c["tables"]["Store Pick"]["columns"]["Store Key"]["type"], "int64")
        # its keys are blank, as the engine makes them: SELECTCOLUMNS gives a row context, not a filter context


if __name__ == "__main__":
    unittest.main(verbosity=2)
