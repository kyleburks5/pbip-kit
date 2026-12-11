"""v1.13.11 tests: the made-up model mirrors the real model script exactly; only the data is swapped.

    python tools\\pbik\\tests\\test_v11311.py

Every model here is invented (tests/synth_11311/fixtures.py): generic names, no real names, IDs, values or sources.
Shapes: A a bridge between a text-key DAX table and the dates; B a hidden template date table and a visible copy with no
types; C automatic date/time tables; D a measures-only table whose only column was removed in its query; E a calculated
"Others" lookup of a fact column. Plus the rules: no type is ever unified or guessed, and the mirror check.
"""
import json, os, pathlib, re, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthgen as G, synthcheck as SC, synthload as SL, synthmirror as MI, tmdl  # noqa: E402
from pbikit import daxeval as DE  # noqa: E402
import fixtures as FX  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11311_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        os.environ["PBIK_ENGINE_DEPS"] = "off"

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def project(self, shape, text=None, layout=None):
        src, lay = FX.write(self.root / "ref", shape)
        if text is not None:
            src.write_text(text, encoding="utf-8")
        if layout is not None:
            lay.write_text(json.dumps(layout), encoding="utf-8")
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

    def make(self, shape, **kw):
        lay = self.project(shape, **kw)
        res = SC.make(self.root, lay, "Out")
        return res, self.root / "Out.SemanticModel"

    def values(self, lay):
        S.slice_(self.root, lay)
        c = S.load_contract(self.root)
        g = S.read_json(self.root / "design/specs/generate.json")
        G.calculated_tables(c, g)
        return c, g, G.generate_values(c, g)

    def mirror(self, folder):
        c = S.load_contract(self.root)
        return MI.check(self.root, folder, c)[0]


def cols(folder):
    m = tmdl.load(folder)
    return m, {(t.name, x.name): x for t in m.tables.values() for x in t.columns.values()}


# ---------------------------------------------------------------- A: the bridge
class ABridge(Tmp):
    def test_the_bridge_date_key_stays_a_date_and_the_model_writes(self):
        res, folder = self.make("bridge")
        self.assertEqual(res["written"], "written", res["lines"])
        m, cs = cols(folder)
        self.assertEqual(cs[("Bridge Table", "Date")].data_type, "dateTime")
        self.assertEqual(cs[("Bridge Table", "Period")].data_type, "string")
        self.assertEqual(cs[("Date Table", "Date")].data_type, "dateTime")
        self.assertEqual(cs[("Fact Table", "Order Date")].data_type, "dateTime")
        self.assertEqual(self.mirror(folder), [])

    def test_the_bridge_is_not_marked_as_a_date_table(self):
        _, folder = self.make("bridge")
        m, cs = cols(folder)
        self.assertIsNone(m.tables["Bridge Table"].data_category)
        self.assertFalse(cs[("Bridge Table", "Date")].is_key)

    def test_both_periods_give_different_numbers(self):
        res, _ = self.make("bridge")
        self.assertFalse([s for s in res["selections"] if s.get("why")], res["selections"])

    def test_generate_is_worked_out_locally(self):
        lay = self.project("bridge")
        c, g, v = self.values(lay)
        self.assertEqual(set(v["Bridge Table"]["Period"]), {"Year to date", "Last 24 months"})
        self.assertEqual(SL.check(c, g, v)["errors"], [])


# ---------------------------------------------------------------- the rules: no unify, no guess
class RulesNoUnifyNoGuess(Tmp):
    def test_a_text_to_date_join_is_refused_never_unified(self):
        text = FX.SHAPES["bridge"]()[0].replace("column 'Order Date'\n\t\t\t\t\tdataType: dateTime",
                                                "column 'Order Date'\n\t\t\t\t\tdataType: string")
        with self.assertRaises(S.ContractError) as e:      # v1.13.14: refused at approval, by name
            self.make("bridge", text=text)
        self.assertIn("Fact Table[Order Date] (text) and Date Table[Date] (date) are joined across types", str(e.exception))
        self.assertFalse((self.root / "Out.SemanticModel").exists())
        c = S.load_contract(self.root, need_approval=False)
        self.assertEqual(c["tables"]["Fact Table"]["columns"]["Order Date"]["type"], "string")   # as written

    def test_a_text_date_key_under_a_shaped_fact_date_is_refused_by_name_not_a_crash(self):
        # full suite: a hand-written contract typed the date table's key text; drawing seasonal fact dates crashed
        base = FX.SHAPES["bridge"]()[0]
        text = base.replace("column Date\n\t\t\t\t\tdataType: dateTime\n\t\t\t\t\tsourceColumn: Date",
                            "column Date\n\t\t\t\t\tdataType: string\n\t\t\t\t\tsourceColumn: Date")
        self.assertNotEqual(text, base)
        src, lay = FX.write(self.root / "ref", "bridge")
        src.write_text(text, encoding="utf-8")
        c = S.contract(str(src), self.root)[0]
        for kind in ("m-code", "connection", "enter-data"):
            try:
                S.resolve(self.root, kind, "synthesize", every=True, out=lambda *a: None)
            except S.ContractError:
                pass
        S.write_json(self.root / "design/specs/generate.json",
                     {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "plannedMeasures": {}, "deviations": [],
                      "hints": {"Fact Table": {"seasonality": [1] * 11 + [3]}}})
        res = SC.run(self.root, lay, engine=False)          # v1.13.14: listed with every other error, no crash
        self.assertTrue(any("joined across types" in x and "Fact Table[Order Date]" in x
                            for x in res["load"]["errors"]), res["load"]["errors"])
        with self.assertRaises(S.ContractError) as e:      # and refused at approval, by name
            S.approve(self.root, "Test Person", ask=lambda p: c["model"], out=lambda *a: None)
        self.assertIn("joined across types", str(e.exception))
        self.assertIn("Fact Table[Order Date]", str(e.exception))

    def test_a_type_that_cant_be_found_stops_and_names_the_column(self):
        # v1.13.19: SELECTEDVALUE ( [Date] ) now takes the date column's type; a number on one branch and text on
        # the other is a type that truly can't be worked out
        text = FX.SHAPES["chained"]()[0].replace('"Quarter", "Q" & QUARTER ( [Date] ),',
                                                 '"Quarter", IF ( MONTH ( [Date] ) > 6, 1, "low" ),')
        with self.assertRaises(S.ContractError) as e:      # v1.13.17: stopped at approval, by name (the one-run
            self.project("chained", text=text)              # pipeline checks every type before building)
        self.assertIn("Date Template[Quarter]", str(e.exception))
        self.assertIn("Date Table[Quarter]", str(e.exception))

    def test_never_text_by_default(self):
        text = FX.SHAPES["chained"]()[0].replace('"Quarter", "Q" & QUARTER ( [Date] ),',
                                                 '"Quarter", IF ( MONTH ( [Date] ) > 6, 1, "low" ),')
        with self.assertRaises(S.ContractError):
            self.project("chained", text=text)
        c = S.load_contract(self.root, need_approval=False)
        self.assertIsNone(c["tables"]["Date Template"]["columns"]["Quarter"]["type"])

    def test_types_from_if_switch_var_and_constructors(self):
        m = tmdl.Model(pathlib.Path("."))
        self.assertEqual(S.expr_type(m, "IF ( MONTH ( [Date] ) >= 7, YEAR ( [Date] ) + 1, YEAR ( [Date] ) )"), "int64")
        self.assertEqual(S.expr_type(m, 'SWITCH ( TRUE (), [x] > 1, "High", "Low" )'), "string")
        self.assertEqual(S.expr_type(m, "VAR a = 1 RETURN DATE ( 2024, 1, a )"), "dateTime")
        self.assertIsNone(S.expr_type(m, "IF ( [x], BLANK (), BLANK () )"))


# ---------------------------------------------------------------- B: chained date tables
class BChained(Tmp):
    def test_types_from_the_template(self):
        res, folder = self.make("chained")
        self.assertEqual(res["written"], "written", res["lines"])
        _, cs = cols(folder)
        want = {"Date": "dateTime", "Year": "int64", "Month Number": "int64", "Month Name": "string",
                "Quarter": "string", "Fiscal Year": "int64"}
        for t in ("Date Template", "Date Table"):
            for x, typ in want.items():
                self.assertEqual(cs[(t, x)].data_type, typ, (t, x))

    def test_both_tables_kept_and_structure_copied(self):
        _, folder = self.make("chained")
        m, cs = cols(folder)
        self.assertIn("Date Template", m.tables)
        self.assertTrue(m.tables["Date Template"].hidden)
        self.assertFalse(m.tables["Date Table"].hidden)
        self.assertEqual(m.tables["Date Table"].data_category, "Time")
        self.assertEqual(cs[("Date Table", "Month Name")].sort_by, "Month Number")
        self.assertEqual(cs[("Date Table", "Month Name")].data_category, "Months")
        self.assertIsNone(cs[("Date Template", "Month Name")].sort_by)      # nothing invented
        self.assertTrue(cs[("Date Table", "Month Number")].hidden)
        self.assertEqual(cs[("Date Table", "Date")].format_string, "Short Date")
        self.assertEqual(cs[("Date Table", "Year")].annotations.get("SummarizationSetBy"), "User")
        self.assertEqual(m.tables["Date Table"].annotations.get("PBI_Id"), "made-up-0001")
        self.assertEqual([lv for lv, _ in m.tables["Date Table"].hierarchies["Calendar"]],
                         ["Year", "Quarter", "Month Name"])
        self.assertEqual(self.mirror(folder), [])

    def test_fact_dates_are_found_in_the_date_table(self):
        lay = self.project("chained")
        c, g, v = self.values(lay)
        self.assertTrue(set(v["Fact Table"]["Order Date"]) <= set(v["Date Table"]["Date"]))
        self.assertEqual(SL.check(c, g, v)["errors"], [])


# ---------------------------------------------------------------- C: automatic date/time
class CAutoDate(Tmp):
    def test_automatic_date_tables_are_not_copied(self):
        self.project("autodate")
        c = S.load_contract(self.root)
        self.assertEqual(list(c["tables"]), ["Fact Table"])
        self.assertTrue(c["autoDateTime"]["enabled"])
        self.assertEqual(c["autoDateTime"]["tablesLeftOut"], 3)
        self.assertEqual(c["autoDateTime"]["columns"]["Fact Table[Ship Time]"], {"joinOnDate": "datePartOnly"})
        self.assertTrue(c["tables"]["Fact Table"]["columns"]["Ship Time"]["autoDate"])

    def test_one_hidden_date_table_for_the_levels_used_with_a_date_part_join(self):
        res, folder = self.make("autodate")
        self.assertEqual(res["written"], "written", res["lines"])
        m, cs = cols(folder)
        self.assertEqual(sorted(m.tables), ["Date (Ship Time)", "Fact Table"])
        self.assertEqual([t for t in m.tables.values() if not t.hidden], [m.tables["Fact Table"]])   # none visible
        dt_ = m.tables["Date (Ship Time)"]
        self.assertEqual(dt_.annotations.get(MI.AUTO_MARK), "Fact Table[Ship Time]")
        self.assertEqual([lv for lv, _ in dt_.hierarchies["Date Hierarchy"]], ["Year", "Quarter", "Month", "Day"])
        rel = [r for r in m.relationships if r.to_column[0] == "Date (Ship Time)"]
        self.assertEqual(len(rel), 1)
        self.assertEqual(rel[0].join_on_date, "datePartOnly")
        self.assertEqual(rel[0].from_column, ("Fact Table", "Ship Time"))
        self.assertEqual(self.mirror(folder), [])
        g = S.read_json(self.root / "design/specs/generate.json")
        self.assertTrue(any(n.startswith("date levels:") and "Year and Month" in n for n in g["notes"]), g["notes"])

    def test_the_fact_gets_full_rows_and_its_time_column_keeps_times(self):
        # Desktop round 1: the auto joins aren't in the contract, so the fact was made as a lookup (8 rows)
        lay = self.project("autodate")
        c, g, v = self.values(lay)
        ship = v["Fact Table"]["Ship Time"]
        self.assertGreater(len(ship), 100)
        self.assertTrue(any(getattr(x, "hour", 0) or getattr(x, "minute", 0) for x in ship if x is not None))

    def test_the_mirror_check_wants_the_date_part_join(self):
        _, folder = self.make("autodate")
        f = folder / "definition" / "relationships.tmdl"
        f.write_text(f.read_text(encoding="utf-8").replace("\tjoinOnDateBehavior: datePartOnly\n", ""),
                     encoding="utf-8")
        self.assertTrue(any("must be datePartOnly" in e for e in self.mirror(folder)))

    def test_a_level_of_a_column_without_automatic_dates_is_refused(self):
        lay = FX.SHAPES["autodate"]()[1]
        lay["visuals"][1]["bindings"]["Values"][0]["dateLevel"] = "'Fact Table'[Amount]"
        lay_p = self.project("autodate", layout=lay)
        with self.assertRaises(S.ContractError) as e:
            S.slice_(self.root, lay_p)
        self.assertIn("no automatic date levels", str(e.exception))

    def test_build_binds_the_stand_in_on_the_made_up_model_and_the_variation_elsewhere(self):
        from pbikit import build as B
        _, folder = self.make("autodate")

        class Res:
            model = tmdl.load(folder)

            def parse(self, text):
                t, c = S.split_field(text.replace("'", ""))
                return None, t, c

        class Ctx:
            res, unverified = Res(), set()
        p = B.date_level(Ctx, {"dateLevel": "'Fact Table'[Ship Time]", "level": "Year"})
        h = p["field"]["HierarchyLevel"]["Expression"]["Hierarchy"]
        self.assertEqual(h["Expression"], {"SourceRef": {"Entity": "Date (Ship Time)"}})
        self.assertEqual(h["Hierarchy"], "Date Hierarchy")
        Ctx.res.model = None
        p = B.date_level(Ctx, {"dateLevel": "'Fact Table'[Ship Time]", "level": "Month"})
        h = p["field"]["HierarchyLevel"]["Expression"]["Hierarchy"]["Expression"]
        self.assertEqual(h["PropertyVariationSource"]["Property"], "Ship Time")
        self.assertIn("date-variations", Ctx.unverified)

    def test_a_table_shows_every_level_a_matrix_drills(self):
        # Desktop round 1: levels marked active/inactive in a table showed only the active one (Year)
        from pbikit import build as B
        lv = {"field": {"HierarchyLevel": {}}}
        table, matrix = {"type": "tableEx"}, {"type": "pivotTable"}
        self.assertNotIn("active", B.level_active(table, dict(lv), [lv]))
        self.assertEqual(B.level_active(matrix, dict(lv), [])["active"], True)
        self.assertEqual(B.level_active(matrix, dict(lv), [lv])["active"], False)


# ---------------------------------------------------------------- D: a measures-only table
class DMeasuresOnly(Tmp):
    def test_read_as_measures_only_not_as_typed_in_data(self):
        self.project("measureonly")
        c = S.load_contract(self.root)
        tb = c["tables"]["Measures Table"]
        self.assertEqual(tb["source"], "measures")
        self.assertEqual(tb["columns"], {})
        self.assertFalse([f for f in c["flags"] if f.get("table") == "Measures Table"])
        self.assertIsNone(G.script_rows(c, "Measures Table"))

    def test_one_hidden_placeholder_no_rows_no_query_and_its_measures(self):
        res, folder = self.make("measureonly")
        self.assertEqual(res["written"], "written", res["lines"])
        text = (folder / "definition/tables/Measures Table.tmdl").read_text(encoding="utf-8")
        m = tmdl.load(folder)
        t = m.tables["Measures Table"]
        self.assertEqual(list(t.columns), ["_"])
        self.assertTrue(t.columns["_"].hidden)
        self.assertIn(G.MEASURES_ONLY_SOURCE, text)
        self.assertNotIn("Binary.FromText", text)
        self.assertNotIn("RemoveColumns", text)
        self.assertEqual(sorted(t.measures), ["Average Amount", "Discounted Amount", "Order Count", "Total Amount"])
        self.assertIn("Discount", m.tables["Fact Table"].columns)
        self.assertIn("Amount", m.tables["Fact Table"].columns)
        ok = {r["measure"]: r["status"] for r in res["results"]}
        self.assertEqual(ok["Average Amount"], "value")
        self.assertEqual(ok["Discounted Amount"], "value")
        self.assertEqual(self.mirror(folder), [])

    def test_the_placeholder_has_no_rows(self):
        lay = self.project("measureonly")
        c, g, v = self.values(lay)
        self.assertNotIn("Measures Table", {t for t, x in v.items() if any(x.values())})


# ---------------------------------------------------------------- E: the "Others" lookup
class EOthers(Tmp):
    def test_every_member_once_plus_the_extra_row_and_every_key_found(self):
        lay = self.project("others")
        c, g, v = self.values(lay)
        members, lookup = v["Fact Table"]["Member"], v["Member Lookup"]["Member"]
        self.assertEqual(sorted(lookup), sorted(set(members)) + ["Others"])
        self.assertEqual(len(lookup), len(set(lookup)))
        self.assertNotIn("Others", members)
        self.assertEqual(SL.check(c, g, v)["errors"], [])

    def test_the_lookup_column_names_its_source_as_the_real_model_does(self):
        # Desktop round: a calculated lookup whose column comes from the fact names it Fact Table[Member]; written
        # [Member], Desktop refused the model ("relationship uses an invalid column"); quoted, it refused it too
        _, folder = self.make("others")
        m = tmdl.load(folder)
        self.assertEqual(m.tables["Member Lookup"].columns["Member"].source_column, "Fact Table[Member]")
        self.assertEqual(self.mirror(folder), [])
        f = folder / "definition" / "tables" / "Member Lookup.tmdl"
        f.write_text(f.read_text(encoding="utf-8").replace("sourceColumn: Fact Table[Member]",
                                                           "sourceColumn: [Member]"), encoding="utf-8")
        self.assertTrue(any("source" in e and "Fact Table[Member]" in e for e in self.mirror(folder)),
                        self.mirror(folder))

    def test_the_top_n_measure_gives_a_value_for_a_top_member_and_for_the_extra_row(self):
        res, folder = self.make("others")
        self.assertEqual(res["written"], "written", res["lines"])
        picked = [s for s in res["selections"] if "picks" in s]
        self.assertEqual(len(picked), 1, res["selections"])
        self.assertIsNone(picked[0]["why"])
        vals = picked[0]["picks"]
        self.assertIn("Others", vals)
        for p_, ms in vals.items():
            self.assertIsInstance(ms["Top Members Amount"], (int, float), p_)
        self.assertEqual(self.mirror(folder), [])

    def test_the_extra_rows_measure_is_blank_by_design_and_said_so(self):
        res, _ = self.make("others")
        r = next(x for x in res["results"] if x["measure"] == "Others Amount")
        self.assertEqual(r["status"], "blank")
        self.assertIn("adds itself", r["why"])

    def test_a_made_up_member_named_like_the_extra_row_is_renamed(self):
        lay = self.project("others")
        S.slice_(self.root, lay)
        c = S.load_contract(self.root)
        g = S.read_json(self.root / "design/specs/generate.json")
        G.calculated_tables(c, g)
        out = {"Fact Table": {"Member": ["North", "Others", "others", "Others (member)", "South"],
                              "Order Date": [None] * 5, "Amount": [1.0] * 5}}
        said = G.extra_rows_unique(c, g, out)
        got = out["Fact Table"]["Member"]
        self.assertFalse([x for x in got if x.casefold() == "others"], got)
        self.assertEqual(len(set(got)), len(set(["North", "Others", "others", "Others (member)", "South"])))
        self.assertTrue(said and "renamed" in said[0])
        rows = DE.table_values(c, g, "Member Lookup", out)
        self.assertEqual(len(rows["Member"]), len({str(x).casefold() for x in rows["Member"]}))

    def test_both_directions_kept(self):
        _, folder = self.make("others")
        m = tmdl.load(folder)
        self.assertTrue(m.relationships[0].both_ways)


# ---------------------------------------------------------------- the mirror check
class MirrorCheck(Tmp):
    def test_every_difference_is_named(self):
        _, folder = self.make("chained")
        f = folder / "definition/tables/Date Table.tmdl"
        text = f.read_text(encoding="utf-8")
        text = text.replace("column Year\n\t\tdataType: int64", "column Year\n\t\tdataType: string", 1)
        text = re.sub(r"\thierarchy Calendar[\s\S]*?(?=\n\tpartition)", "", text)
        f.write_text(text, encoding="utf-8")
        errs = self.mirror(folder)
        self.assertTrue(any("Date Table[Year]: type string, real model int64" in e for e in errs), errs)
        self.assertTrue(any("hierarchy Calendar missing" in e for e in errs), errs)

    def test_a_relationship_setting_is_compared(self):
        _, folder = self.make("others")
        f = folder / "definition/relationships.tmdl"
        f.write_text(f.read_text(encoding="utf-8").replace("\tcrossFilteringBehavior: bothDirections\n", ""),
                     encoding="utf-8")
        errs = self.mirror(folder)                        # v1.13.12: every property, named
        self.assertTrue(any("property crossFilteringBehavior missing" in e for e in errs), errs)

    def test_verify_fails_loudly_on_a_difference(self):
        _, folder = self.make("bridge")
        f = folder / "definition/tables/Bridge Table.tmdl"
        f.write_text(f.read_text(encoding="utf-8").replace("dataType: dateTime", "dataType: string"),
                     encoding="utf-8")
        errs, _ = G.verify(self.root, folder)
        self.assertTrue(any(e.startswith("mirror: Bridge Table[Date]") for e in errs), errs)

    def test_a_missing_script_is_an_error_not_a_pass(self):
        _, folder = self.make("bridge")
        (self.root / "ref" / "bridge.tmdl").unlink()
        self.assertTrue(any("isn't there any more" in e for e in self.mirror(folder)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
