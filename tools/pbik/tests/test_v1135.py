"""v1.13.5 tests: the made-up model mirrors the real model exactly (structure copied, only values invented).

    python tools\\pbik\\tests\\test_v1135.py

The fixture (tests/synth_whole/model.tmdl, written by make_fixture.py) is a made-up whole-model TMDL script: a
bridge table, a both-direction and an inactive relationship, a DAX year table, a DAX column-header table, a DAX table
built from a fact column, a calculated column reading two columns, an age band sorted by its ID and measures filtering
on literal values. Nothing in it is real.
"""
import os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
WHOLE = HERE / "synth_whole"
SCRIPT = WHOLE / "model.tmdl"
LAYOUT = WHOLE / "layout.json"
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, tmdl  # noqa: E402


def say(*texts):
    it = iter(texts)
    return lambda prompt: next(it)


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v1135_"))
        (self.root / "design" / "specs").mkdir(parents=True)


# ---------------------------------------------------------------- Group A: reading the model script
class ReadScript(Tmp):
    def test_whole_model_script(self):
        model, _, _, name = S.read_model(SCRIPT)
        self.assertEqual(name, "Made Up Health")
        self.assertEqual(len(model.tables), 12)
        self.assertEqual(len(model.relationships), 7)
        self.assertIn("RETURN", model.tables["Claims"].columns["Cost Band"].expression)

    def test_any_indent(self):
        """One level, whole model, and four spaces per level all read the same."""
        text = SCRIPT.read_text(encoding="utf-8")
        spaces = "\n".join(ln.replace("\t", "    ") for ln in text.splitlines())
        one = "createOrReplace\n\n" + "\n".join(
            ln[2:] if ln.startswith("\t\t\t") else ln for ln in text.splitlines()
            if ln.startswith("\t\t\t") or not ln.strip())
        for i, t in enumerate((spaces, one)):
            f = self.root / f"s{i}.tmdl"
            f.write_text(t, encoding="utf-8")
            model = S.read_model(f)[0]
            self.assertEqual(len(model.tables), 12, i)
            self.assertEqual(len(model.relationships), 7, i)

    def test_zero_tables_stops(self):
        f = self.root / "empty.tmdl"
        f.write_text("createOrReplace\n\n\tdatabase X\n\t\tcompatibilityLevel: 1604\n", encoding="utf-8")
        with self.assertRaises(S.ContractError) as e:
            S.contract(f, self.root)
        self.assertIn("no tables", str(e.exception))
        self.assertFalse((self.root / "design/specs/contract.json").exists())

    def test_prose_is_not_a_field(self):
        layout = S.read_json(LAYOUT)
        refs = S.layout_refs(layout)
        self.assertNotIn(("Provider", "ProviderKey"), refs)
        self.assertNotIn(("Members", "all years"), refs)
        self.assertIn(("Groups", "Group Label"), refs)
        for k in ("buildNote", "altText", "description", "visualDescription", "_why", "purpose", "notes"):
            self.assertTrue(S.is_prose_key(k), k)
        for k in ("field", "measure", "Values", "Category", "by", "target"):
            self.assertFalse(S.is_prose_key(k), k)


def made_up(root, layout=LAYOUT, date_range=("2022-01-01", "2026-11-30")):
    """The fixture's contract, every flag resolved, approved, sliced from the layout and generated."""
    from pbikit import synthgen as G
    S.contract(SCRIPT, root)
    for kind, res in (("m-code", "synthesize"), ("connection", "synthesize"), ("entity", "synthesize"),
                      ("rls", "not reproduced"), ("enter-data", "synthesize")):
        try:
            S.resolve(root, kind, res, every=True, out=lambda *a: None)
        except S.ContractError:
            pass
    from pbikit import synthdates as SD          # v1.13.17: the person ticks the date box (the script gives no evidence)
    cf = root / "design/specs/contract.json"
    S.write_json(cf, SD.record(S.read_json(cf), True))
    S.approve(root, "Test Person", ask=say("Made Up Health"), out=lambda *a: None)
    S.write_json(root / "design/specs/generate.json", {"seed": 3, "dateRange": list(date_range), "hints": {}, "rowsPerYear": 1200,
                                                      "plannedMeasures": {}, "deviations": []})
    S.slice_(root, layout)
    notes = []
    folder = G.generate(root, "MadeUp", notes=notes)
    return folder, notes


# ---------------------------------------------------------------- Group B: copy the structure
class CopyStructure(Tmp):
    def test_only_used_tables_and_what_they_need(self):
        folder, _ = made_up(self.root)
        names = {f.stem for f in (folder / "definition" / "tables").glob("*.tmdl")}
        self.assertNotIn("Provider", names)              # unused (named only in a build note)
        for t in ("Claims", "Members", "Gender", "Age Band", "Member Group", "Groups", "Date", "Report Years",
                  "Amount Headers", "Claim Types", "_Measures"):
            self.assertIn(t, names)

    def test_bridge_on_the_path(self):
        c = S.build_contract(SCRIPT)
        self.assertEqual(S.bridge_tables(c, ["Groups", "Claims"]), ["Member Group", "Members"])
        self.assertEqual(S.bridge_tables(c, ["Gender", "Members"]), [])

    def test_relationships_copied(self):
        c = S.build_contract(SCRIPT)
        rels = {r["from"]: r for r in c["relationships"]}
        self.assertEqual(rels["Member Group[MemberKey]"].get("crossFilter"), "both")
        self.assertIs(rels["Claims[PaidDateKey]"].get("active"), False)
        self.assertNotIn("active", rels["Claims[ServiceDateKey]"])
        folder, _ = made_up(self.root)
        m = tmdl.load(folder)
        got = {r.from_column: r for r in m.relationships}
        self.assertTrue(got[("Member Group", "MemberKey")].both_ways)
        self.assertFalse(got[("Claims", "PaidDateKey")].active)
        self.assertTrue(got[("Claims", "ServiceDateKey")].active)
        self.assertEqual(len(m.relationships), 7)

    def test_types_kept_or_taken_from_the_source(self):
        c = S.build_contract(SCRIPT)
        self.assertEqual(c["tables"]["Report Years"]["columns"]["Year"]["type"], "int64")      # GENERATESERIES
        self.assertEqual(c["tables"]["Claim Types"]["columns"]["Claim Type"]["type"], "string")  # from Claims
        self.assertEqual(c["tables"]["Claims"]["columns"]["Paid Amount"]["type"], "decimal")
        self.assertEqual(c["tables"]["Date"].get("dataCategory"), "Time")
        folder, _ = made_up(self.root)
        from pbikit import synthgen as G
        self.assertEqual(G.verify(self.root, folder), ([], []))

    def test_calculated_column_and_its_columns(self):
        folder, _ = made_up(self.root)
        text = (folder / "definition/tables/Claims.tmdl").read_text(encoding="utf-8")
        self.assertIn("\tcolumn 'Cost Band' =\n\t\t\tVAR amt", text)    # never on the column's own line
        m = tmdl.load(folder)
        cols = m.tables["Claims"].columns
        self.assertIn("Paid Amount", cols)
        self.assertIn("Claim Type", cols)
        self.assertIn("RETURN", cols["Cost Band"].expression)
        self.assertEqual(cols["Cost Band"].data_type, "string")

    def test_dax_tables_keep_their_dax(self):
        folder, _ = made_up(self.root)
        d = folder / "definition/tables"
        years = (d / "Report Years.tmdl").read_text(encoding="utf-8")
        self.assertIn("GENERATESERIES ( YEAR ( TODAY () ) - 4", years)
        self.assertIn("sourceColumn: [Value]", years)
        self.assertNotIn("Year 1", years)
        self.assertIn('{ { "Paid", 1 }, { "Allowed", 2 } }', (d / "Amount Headers.tmdl").read_text(encoding="utf-8"))
        self.assertIn("DISTINCT ( SELECTCOLUMNS ( Claims", (d / "Claim Types.tmdl").read_text(encoding="utf-8"))

    def test_sort_by_ids_unique(self):
        from pbikit import synthgen as G
        ids = [3, 1, 2, 2, 5]
        labels = G.labels_by_id(ids, ["65-74", "18-34", "0-17", "0-17", "75+"], "Age Band")
        self.assertEqual(labels, ["65-74", "0-17", "18-34", "18-34", "75+"])
        self.assertEqual(G.labels_by_id([1, 2, 3], ["A"], "X"), ["A", "X 1", "X 2"])
        c = S.build_contract(SCRIPT)
        g = {"slice": {"Age Band": {"columns": ["AgeBandID", "Age Band"], "measures": []},
                       "Members": {"columns": ["MemberKey", "AgeBandID"], "measures": []}},
             "dateRange": ["2024-01-01", "2024-12-31"], "seed": 1}
        vals = G.generate_values(c, g)["Age Band"]
        pairs = set(zip(vals["AgeBandID"], vals["Age Band"]))
        self.assertEqual(len(pairs), len(set(vals["AgeBandID"])))       # one label per ID
        self.assertEqual(len(pairs), len(set(vals["Age Band"])))        # and one ID per label
        self.assertEqual(sorted(vals["AgeBandID"]), list(range(1, len(vals["AgeBandID"]) + 1)))   # IDs untouched


def values(root):
    """The made-up values of the fixture (in memory, as generate writes them)."""
    from pbikit import synthgen as G
    made_up(root)
    c = S.load_contract(root)
    g = S.read_json(root / "design/specs/generate.json")
    G.calculated_tables(c, g)
    return c, g, G.generate_values(c, g)


# ---------------------------------------------------------------- Group C: values that make the real measures work
class Values(Tmp):
    def test_filter_literals_read(self):
        from pbikit import synthvalues as SV
        c = S.build_contract(SCRIPT)
        g = {"slice": {t: {"columns": list(e["columns"]), "measures": list(e["measures"])} for t, e in c["tables"].items()}}
        lits, refused = SV.filter_literals(c, SV.model_exprs(c, g), list(g["slice"]))
        self.assertIn("Drug", lits[("Claims", "Claim Type")]["values"])
        self.assertIn("Female", lits[("Gender", "Gender")]["values"])
        self.assertIn("Y", lits[("Claims", "Readmit Flag")]["values"])
        self.assertEqual(lits[("Age Band", "Age Band")]["values"], ["65-74", "75+"])
        self.assertIn((">", 500), lits[("Claims", "Paid Amount")]["nums"])          # from the calculated column
        self.assertEqual(refused, [])

    def test_values_present_in_realistic_shares(self):
        _, _, v = values(self.root)
        types = v["Claims"]["Claim Type"]
        self.assertTrue(0.15 < types.count("Drug") / len(types) < 0.5)
        flag = v["Claims"]["Readmit Flag"]                  # v1.13.17: the formula's value beside others, never a
        self.assertGreater(len(set(flag)), 1)                # partner guessed from it ("N" for "Y")
        self.assertTrue(0.1 < flag.count("Y") / len(flag) < 0.5)
        paid = v["Claims"]["Paid Amount"]
        self.assertTrue(any(x > 500 for x in paid) and any(x <= 500 for x in paid))
        self.assertIn("Spouse", v["Members"]["Relationship"])

    def test_option_tables_get_real_labels(self):
        _, _, v = values(self.root)
        # v1.13.17: labels are the formulas' values beside neutral ones; never a list picked by the column's name
        self.assertIn("Female", v["Gender"]["Gender"])
        self.assertGreater(len(set(v["Gender"]["Gender"])), 1)
        self.assertTrue({"65-74", "75+"} <= set(v["Age Band"]["Age Band"]))
        ids = v["Age Band"]["AgeBandID"]
        self.assertEqual(len(set(zip(ids, v["Age Band"]["Age Band"]))), len(set(ids)))      # one label per ID
        self.assertGreater(len(set(v["Groups"]["Group Label"])), 1)
        from pbikit import synthvalues as SV
        self.assertEqual(SV.pool_for("Risk Band", "Risk", None)[0], ["Low", "Moderate", "High", "Very High"])
        self.assertEqual(SV.pool_for("HCC Type", "HCC", None)[0][0], "Community")
        self.assertIsNone(SV.pool_for("Member Name", "Members", None))    # never a person's name

    def test_personal_values_refused(self):
        from pbikit import synthvalues as SV
        c = S.build_contract(SCRIPT)
        lits, refused = SV.filter_literals(c, [("measure X", 'CALCULATE ( [Total Paid], Groups[Group Label] = '
                                                            '"123-45-6789" )')], ["Groups"])
        self.assertNotIn(("Groups", "Group Label"), lits)
        self.assertEqual(refused, [("measure X", "SSN-like number")])

    def test_years_and_date_ids(self):
        import datetime as dt
        _, g, v = values(self.root)
        d = v["Date"]
        self.assertEqual(len(set(d["DateKey"])), len(d["DateKey"]))     # v1.13.17: a unique key, never yyyymmdd
        self.assertEqual(set(d["Year"]), {2022, 2023, 2024, 2025, 2026})  # by its name; Year from the ticked box
        keys = set(d["DateKey"])
        self.assertTrue(set(v["Claims"]["ServiceDateKey"]) <= keys)     # facts match the date table
        self.assertTrue(set(v["Claims"]["PaidDateKey"]) <= keys)
        from pbikit import synthvalues as SV
        self.assertEqual(SV.default_range(dt.date(2026, 12, 1)), ["2022-01-01", "2026-11-30"])
        g2 = {"slice": {"Cal": {"columns": ["Date"], "measures": []}}}
        c2 = {"tables": {"Cal": {"source": "calculated", "columns": {"Date": {"type": "dateTime"}}, "measures": {},
                                 "expression": "CALENDAR ( DATE ( 2019, 1, 1 ), DATE ( 2021, 12, 31 ) )"}}}
        self.assertTrue(SV.fit_dates(c2, g2))
        self.assertEqual(g2["dateRange"], ["2019-01-01", "2021-12-31"])  # the model's own calendar
        g3 = {"dateRange": ["2022-01-01", "2026-11-30"], "slice": {"_M": {"columns": [], "measures": ["Old"]}}}
        c3 = {"tables": {"_M": {"columns": {}, "measures": {"Old": {"expression":
                                                                    "CALCULATE ( [X], 'Date'[Year] = 2020 )"}}}}}
        SV.fit_dates(c3, g3, dt.date(2026, 12, 1))
        self.assertEqual(g3["dateRange"][0], "2020-01-01")               # the year a measure names is in the data
        from pbikit import synthgen as G
        self.assertTrue(G.DATEID_RE.search("Service Dt SK") and G.DATEID_RE.search("DateKey"))
        self.assertFalse(G.DATEID_RE.search("Member Key"))


# ---------------------------------------------------------------- Group D: check before asking
def tmdl_problems(folder):
    """What would stop Desktop opening the folder, read from the TMDL rules pbik writes by: tabs only, every line of
    an expression deeper than its object, no formula left on a column's line when it has more lines."""
    out = []
    for f in (pathlib.Path(folder) / "definition").rglob("*.tmdl"):
        lines = f.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            lead = ln[:len(ln) - len(ln.lstrip())]
            if ln.strip() and " " in lead.split("\t")[0]:
                out.append(f"{f.name}:{i + 1}: indented with spaces")
            if ln.startswith("\tcolumn ") and ln.rstrip().endswith("=") is False and " = " in ln \
                    and i + 1 < len(lines) and lines[i + 1].startswith("\t\t\t"):
                out.append(f"{f.name}:{i + 1}: formula starts on the column's line")
    return out


class CheckBeforeAsking(Tmp):
    def test_every_measure_returns_a_value(self):
        from pbikit import synthcheck as SC
        made_up(self.root)
        res = SC.run(self.root, LAYOUT)
        self.assertEqual(res["measures"], 13)
        self.assertEqual((res["blank"], res["error"], res["unchecked"]), (0, 0, 0), res["lines"])
        self.assertTrue(res["lines"][0].startswith("Made-up model: 11 tables built, 7 relationships copied, "
                                                   "13 measures checked: all return a value ("))
        self.assertTrue(SC.run(self.root, LAYOUT).get("cached"))        # unchanged: not checked twice

    def test_generated_model_opens_and_goes_live_without_type_changes(self):
        from pbikit import synthgen as G
        folder, _ = made_up(self.root)
        self.assertEqual(tmdl_problems(folder), [])
        m = tmdl.load(folder)                                            # reads back whole
        real = S.read_model(SCRIPT)[0]
        S.infer_types(real)
        for t in m.tables.values():
            for col in t.columns.values():
                if t.name == "_Measures":
                    continue
                self.assertEqual(col.data_type, real.tables[t.name].columns[col.name].data_type, f"{t.name}[{col.name}]")
            for ms in t.measures.values():
                self.assertEqual(G.norm_dax(ms.expression), G.norm_dax(real.tables[t.name].measures[ms.name].expression))

    def test_blank_measure_fixed_before_approval(self):
        """A measure filtering on a value the made-up rows lack (a hint a person set) is fixed in the made-up data,
        not in the approved description; one approval covers it."""
        from pbikit import synthcheck as SC
        made_up(self.root)
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["hints"] = {"Claims": {"values": {"Claim Type": ["Medical", "Dental"]}}}
        S.write_json(gf, g)
        before = S.read_json(self.root / "design/specs/contract.json")
        res = SC.run(self.root, LAYOUT)
        self.assertEqual((res["blank"], res["error"]), (0, 0), res["lines"])
        # v1.13.17: the formula's own value ("Drug") is kept beside the plan's values from the start (the one-run
        # pipeline), so nothing needs fixing afterwards
        from pbikit import synthgen as G
        c, g2 = S.load_contract(self.root), S.read_json(gf)
        g2["_root"] = str(self.root)
        self.assertIn("Drug", G.generate_values(c, g2)["Claims"]["Claim Type"])
        self.assertEqual(S.read_json(self.root / "design/specs/contract.json"), before)
        self.assertTrue(S.approved(before))

    def test_blank_and_unsupported_said_plainly(self):
        from pbikit import daxeval as DE, synthgen as G
        c = S.build_contract(SCRIPT)
        c["tables"]["_Measures"]["measures"]["Odd"] = {"expression": "CALCULATE ( [Total Paid], Gender[Gender] = "
                                                                     "\"Nobody\" && Gender[GenderKey] = 99 )"}
        c["tables"]["_Measures"]["measures"]["Path"] = {"expression": "PATHLENGTH ( \"a|b\" )"}
        g = {"slice": {t: {"columns": list(e["columns"]), "measures": list(e["measures"])}
                       for t, e in c["tables"].items() if t != "Provider"},
             "dateRange": ["2024-01-01", "2024-12-31"], "seed": 2}
        G.calculated_tables(c, g)
        res = {r["measure"]: r for r in DE.run(c, g, G.generate_values(c, g), ["Odd", "Path", "Total Paid"])}
        self.assertEqual(res["Odd"]["status"], "blank")
        self.assertEqual(res["Path"]["status"], "not checked")
        self.assertEqual(res["Total Paid"]["status"], "value")

    def test_evaluator_basics(self):
        from pbikit import daxeval as DE
        c = {"tables": {"F": {"columns": {"K": {"type": "int64"}, "V": {"type": "int64"}}, "measures": {
                 "S": {"expression": "SUM ( F[V] )"},
                 "A": {"expression": "CALCULATE ( [S], D[L] = \"a\" )"},
                 "X": {"expression": "SUMX ( FILTER ( F, RELATED ( D[L] ) = \"b\" ), F[V] * 2 )"},
                 "Y": {"expression": "VAR t = [S] RETURN DIVIDE ( [A], t )"},
                 "Z": {"expression": "CALCULATE ( [S], ALL ( D ), D[L] IN { \"a\", \"b\" } )"}}},
                        "D": {"columns": {"K": {"type": "int64"}, "L": {"type": "string"}}, "measures": {}}},
             "relationships": [{"from": "F[K]", "to": "D[K]"}]}
        vals = {"F": {"K": [1, 1, 2, 3], "V": [10, 20, 30, 40]}, "D": {"K": [1, 2, 3], "L": ["a", "b", "c"]}}
        g = {"slice": {"F": {"columns": ["K", "V"], "measures": ["S", "A", "X", "Y", "Z"]},
                       "D": {"columns": ["K", "L"], "measures": []}}}
        got = {r["measure"]: r.get("value") for r in DE.run(c, g, vals, ["S", "A", "X", "Y", "Z"])}
        self.assertEqual(got, {"S": 100, "A": 30, "X": 60, "Y": 0.3, "Z": 60})

    def test_packs_keep_the_fixes(self):
        from pbikit import packs as PK, synthcheck as SC
        os.environ["PBIK_REMEMBER_PACKS"] = "1"
        try:
            made_up(self.root)
            SC.run(self.root, LAYOUT)
            got = PK.remember(self.root, out=lambda *a: None)
            self.assertTrue(got)
            vd = PK.version_dir(got[0])
            self.assertTrue((vd / "generate.json").exists())
            self.assertTrue((vd / "synth-check.json").exists())
        finally:
            os.environ.pop("PBIK_REMEMBER_PACKS", None)


if __name__ == "__main__":
    unittest.main(verbosity=1)
