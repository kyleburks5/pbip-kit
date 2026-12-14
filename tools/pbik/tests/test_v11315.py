"""v1.13.15 tests ("works in one run"): the ordered build, the invariants, the estimate against the engine, the
pre-check and stop report, the one-command run, collect-all, the table-by-table test and the refusal catalogue.

    python tools/pbik/tests/test_v11315.py

Every model here is invented (tests/synth_11315/): generic names, no real names, IDs, values or sources.
"""
import datetime as dt, importlib.util, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, daxeval as DE, synthpipe as SP, synthinvariants as IV  # noqa: E402

TODAY = dt.date(2026, 12, 10)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SH = _load("shapes15", HERE / "synth_11315" / "shapes.py")


def contract_of(text, folder=None):
    folder = pathlib.Path(folder or tempfile.mkdtemp(prefix="pbik_v11315_"))
    src = folder / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    return S.build_contract(str(src), str(folder)), str(src)


def build(text, layout=None, **kw):
    c, src = contract_of(text)
    vals, plan = SP.build(c, src, layout=layout, today=TODAY, **kw)
    return c, vals, plan


class OrderedBuildTests(unittest.TestCase):
    """Phase 1: one ordered build (read, classify, order, make, build in the engine)."""

    def test_tables_are_classified_by_how_the_script_defines_them(self):
        c, vals, plan = build(SH.star([SH.with_typed_map, SH.with_derived_one_side, SH.with_fixed_calendar])[0])
        kinds = {}
        for k in plan.kinds.values():
            kinds[k] = kinds.get(k, 0) + 1
        self.assertEqual(kinds, {SP.QUERY: 5, SP.TYPED: 1, SP.CALC: 2})
        self.assertTrue(plan.fixed["Long Calendar"] and plan.fixed["Region Group Map"])
        self.assertFalse(plan.fixed["Product Keys"])

    def test_no_decision_depends_on_a_name(self):
        _, va, pa = build(*SH.star())
        _, vb, pb = build(*SH.star(names=SH.MISLEADING))
        role = {SH.DEFAULT[k]: SH.MISLEADING[k] for k in ("date", "region", "product", "fact")}
        self.assertEqual({role[t]: k for t, k in pa.kinds.items()}, pb.kinds)
        self.assertEqual({role[t]: n for t, n in pa.rows.items()}, pb.rows)
        self.assertEqual([role[t] for t in pa.order], pb.order)

    def test_dimensions_come_first_and_every_foreign_key_is_a_real_key(self):
        c, vals, plan = build(*SH.star())
        self.assertLess(plan.order.index("Region"), plan.order.index("Fact Sales"))
        self.assertLess(plan.order.index("Date Table"), plan.order.index("Fact Sales"))
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])
        self.assertLessEqual(plan.rows["Region"], 100)
        self.assertGreaterEqual(plan.rows["Fact Sales"], 1000)

    def test_typed_in_keys_are_held_by_their_one_side(self):
        c, vals, plan = build(SH.star([SH.with_typed_map])[0])
        self.assertTrue({7, 31, 44} <= set(vals["Region"]["Region Key"]))
        self.assertEqual(vals["Region Group Map"]["Group"], ["North", "South", "North"])   # copied as written
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])

    def test_a_dax_one_side_built_from_its_many_side_comes_after_it(self):
        c, vals, plan = build(SH.star([SH.with_derived_one_side])[0])
        self.assertLess(plan.order.index("Fact Sales"), plan.order.index("Product Keys"))
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])

    def test_a_dax_table_over_the_ceiling_is_shrunk_until_it_fits(self):
        c, vals, plan = build(SH.star([SH.with_big_join])[0])
        self.assertTrue(plan.shrunk)
        self.assertLessEqual(plan.rows["Pairs"], SP.CEILING)
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])

    def test_a_table_the_script_fixes_is_never_shrunk(self):
        c, vals, plan = build(SH.star([SH.with_fixed_calendar])[0])
        self.assertGreater(plan.rows["Long Calendar"], SP.CEILING)
        self.assertTrue(plan.fixed["Long Calendar"])
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])

    def test_tables_in_a_circle_stop_the_build_by_name(self):
        with self.assertRaises(SP.Stop) as cm:
            build(*SH.circle())
        self.assertEqual(cm.exception.kind, "tables in a circle")
        self.assertIn("Beta", cm.exception.where)

    def test_a_one_side_built_through_other_dax_tables_from_its_many_side(self):
        c, vals, plan = build(*SH.derived_far())
        self.assertEqual(plan.order[-1], "Gamma")
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])

    def test_every_slicer_value_appears_a_few_times_in_each_fact(self):
        c, vals, plan = build(*SH.star())
        self.assertEqual(plan.floor, [])
        self.assertIn(("Region", "Region Name"), plan.slicers)

    def test_values_follow_type_and_format_never_name(self):
        c, vals, plan = build(*SH.star(names=SH.MISLEADING))
        f = vals["Month List"]
        self.assertTrue(all(v > 0 for v in f["Year"]))                     # a currency format: positive amounts
        self.assertTrue(all(0 <= v <= 1 for v in f["Share"]))               # a percent format: 0 to 1
        self.assertTrue(all(isinstance(v, int) and 0 < v < 100 for v in f["Units"]))

    def test_the_estimate_is_never_under_the_engine(self):
        c, vals, plan = build(SH.star([SH.with_derived_one_side, SH.with_big_join])[0])
        self.assertEqual(plan.estimate_bugs, [])


class InvariantTests(unittest.TestCase):
    """Phase 2: every invariant, checked together, each violation a hard error."""

    def test_key_type_pairs(self):
        self.assertTrue(IV.pair_ok("int64", "double"))
        self.assertTrue(IV.pair_ok("int64", "string"))
        self.assertTrue(IV.pair_ok("decimal", "decimal"))
        self.assertFalse(IV.pair_ok("decimal", "int64"))
        self.assertFalse(IV.pair_ok("decimal", "double"))
        self.assertFalse(IV.pair_ok("string", "double"))
        self.assertFalse(IV.pair_ok("dateTime", "string"))

    def test_every_violation_is_reported_together_with_counts(self):
        c, vals, plan = build(*SH.star())
        vals["Region"]["Region Key"][1] = vals["Region"]["Region Key"][0]          # one side not unique
        vals["Fact Sales"]["Product Key"][0] = "missing"                          # a key not found
        vals["Fact Sales"]["Units"][0] = "text"                                    # a value of another type
        vals["Fact Sales"]["Amount"] = vals["Fact Sales"]["Amount"] * 4            # over the ceiling
        res = IV.check(c, vals, plan)
        kinds = IV.by_kind(res)
        for k in ("one side unique", "keys found", "column types", "size"):
            self.assertIn(k, kinds)
        self.assertGreater(res["counts"]["keys checked"], 0)
        self.assertNotIn("Region", "\n".join(IV.lines(res, names=False)))

    def test_a_fixed_decimal_joined_to_a_whole_number_is_a_violation(self):
        text = SH.star()[0].replace("column 'Region Key'\n\t\t\t\t\tdataType: int64", "column 'Region Key'\n"
                                                                                 "\t\t\t\t\tdataType: decimal", 1)
        c, vals, plan = build(text)
        self.assertIn("key types", IV.by_kind(IV.check(c, vals, plan)))


class EvaluatorTests(unittest.TestCase):
    def test_natural_joins_build(self):
        m = DE.Model({"tables": {}, "relationships": []}, {"slice": {}}, {})
        e = DE.Engine(m)
        a = 'SELECTCOLUMNS ( { 1, 2, 3 }, "K", [Value], "A", [Value] * 10 )'
        b = 'SELECTCOLUMNS ( { 2, 3, 4 }, "K", [Value], "B", [Value] * 100 )'
        inner = e.table(DE.parse(f"NATURALINNERJOIN ( {a}, {b} )"), DE.Ctx())
        self.assertEqual(sorted(inner.rows), [(2, 20, 200), (3, 30, 300)])
        left = e.table(DE.parse(f"NATURALLEFTOUTERJOIN ( {a}, {b} )"), DE.Ctx())
        self.assertEqual(sorted(left.rows, key=str), [(1, 10, None), (2, 20, 200), (3, 30, 300)])

    def test_generate_over_an_empty_table_is_empty(self):
        m = DE.Model({"tables": {}, "relationships": []}, {"slice": {}}, {})
        tv = DE.Engine(m).table(DE.parse('GENERATE ( FILTER ( SELECTCOLUMNS ( { 1 }, "U", [Value] ), FALSE () ), '
                                         'VAR k = [U] RETURN ROW ( "X", k ) )'), DE.Ctx())
        self.assertEqual(tv.rows, [])
        self.assertEqual([c[1] for c in tv.cols], ["U", "X"])

    def test_topn_orders_by_text(self):
        m = DE.Model({"tables": {}, "relationships": []}, {"slice": {}}, {})
        tv = DE.Engine(m).table(DE.parse('TOPN ( 2, DATATABLE ( "L", STRING, { { "b" }, { "a" }, { "c" } } ), [L] )'),
                                DE.Ctx())
        self.assertEqual(sorted(tv.rows), [("b",), ("c",)])          # descending by default: c, b

    def test_a_one_word_table_name_in_quotes_is_read(self):
        from pbikit import synthgen as G
        c = {"tables": {"Alpha": {}, "Beta Two": {}, "Gamma": {}}}
        self.assertEqual(G.dax_tables(c, "SELECTCOLUMNS ( 'Alpha', \"K\", 'Alpha'[Key] ) + 'Beta Two'[X] + Gamma[Y]"),
                         {"Alpha", "Beta Two", "Gamma"})

    def test_datatable_of_several_columns_builds(self):
        node = DE.parse('DATATABLE ( "A", STRING, "B", INTEGER, { { "x", 1 }, { "y", 2 } } )')
        m = DE.Model({"tables": {}, "relationships": []}, {"slice": {}}, {})
        tv = DE.Engine(m).table(node, DE.Ctx())
        self.assertEqual(tv.rows, [("x", 1), ("y", 2)])


class RefusalCatalogueTests(unittest.TestCase):
    """Phase 6c: every kind of thing Desktop refuses, caught before the model is written, each with its own case."""

    def caught(self, problems):
        from pbikit import refusals as RF
        return set(RF.caught(problems))

    def test_r01_duplicate_column_names_stop_the_build(self):
        with self.assertRaises(SP.Stop) as cm:
            build(SH.star([SH.with_duplicate_columns])[0])
        self.assertEqual(cm.exception.kind, "duplicate column names")
        self.assertEqual(self.caught([cm.exception]), {"R-01"})

    def test_r02_size(self):
        c, vals, plan = build(*SH.star())
        for x in vals["Fact Sales"]:
            vals["Fact Sales"][x] = vals["Fact Sales"][x] * 4
        self.assertIn("R-02", self.caught(IV.check(c, vals, plan)["violations"]))

    def test_r03_key_types(self):
        text = SH.star()[0].replace("column 'Region Key'\n\t\t\t\t\tdataType: int64", "column 'Region Key'\n"
                                    "\t\t\t\t\tdataType: decimal", 1)
        c, vals, plan = build(text)
        self.assertIn("R-03", self.caught(IV.check(c, vals, plan)["violations"]))

    def test_r04_one_side_unique(self):
        c, vals, plan = build(*SH.star())
        vals["Region"]["Region Key"][1] = vals["Region"]["Region Key"][0]
        self.assertIn("R-04", self.caught(IV.check(c, vals, plan)["violations"]))

    def test_r05_column_types(self):
        c, vals, plan = build(*SH.star())
        vals["Fact Sales"]["Units"][0] = "text"
        self.assertIn("R-05", self.caught(IV.check(c, vals, plan)["violations"]))

    def test_r06_sort_order(self):
        text = SH.star()[0].replace("column 'Region Name'\n\t\t\t\t\tdataType: string",
                                    "column 'Region Name'\n\t\t\t\t\tdataType: string\n"
                                    "\t\t\t\t\tsortByColumn: 'Region Key'", 1)
        c, vals, plan = build(text)
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])
        vals["Region"]["Region Name"][1] = vals["Region"]["Region Name"][0]      # v1.13.21: a repeated label is fine
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])               # (Desktop test, 2026-12-14)
        c["tables"]["Region"]["columns"]["Region Name"]["sortBy"] = "Region Name"   # sorted by itself: refused
        self.assertIn("R-06", self.caught(IV.check(c, vals, plan)["violations"]))

    def test_r07_tables_in_a_circle(self):
        with self.assertRaises(SP.Stop) as cm:
            build(*SH.circle())
        self.assertEqual(self.caught([cm.exception]), {"R-07"})

    def test_r08_a_declared_column_the_formula_doesnt_give(self):
        with self.assertRaises(SP.Stop) as cm:
            build(SH.star([SH.with_missing_declared_column])[0])
        self.assertEqual(cm.exception.kind, "DAX table columns")
        self.assertEqual(self.caught([cm.exception]), {"R-08"})

    def test_the_catalogue_and_its_document_agree(self):
        from pbikit import refusals as RF
        doc = (HERE.parents[2] / "docs" / "design" / "desktop-refusals.md").read_text(encoding="utf-8")
        ids = [e["id"] for e in RF.CATALOGUE]
        self.assertEqual(len(ids), len(set(ids)))
        for e in RF.CATALOGUE:
            self.assertIn(e["id"], doc)
            self.assertTrue(e["refusal"] and e["check"] and e["source"])
        for k in IV.KINDS:
            if k not in ("keys found",):
                self.assertIsNotNone(RF.lookup(k), k)


def project(text, lay=None):
    """A made-up project folder with the script and (optionally) a layout file."""
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11315_run_"))
    (folder / "design" / "specs").mkdir(parents=True)
    src = folder / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    lp = None
    if lay is not None:
        lp = folder / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
    return folder, src, lp


def showing(lay, *fields):
    """v1.13.21: the layout with a table that shows these fields too: the run builds only what the report needs."""
    lay = json.loads(json.dumps(lay))
    lay["visuals"].append(dict(lay["visuals"][0], id="P1-V99", name="v99", type="tableEx", y=900,
                               bindings={"Values": list(fields)}))
    return lay


def names_of(text):
    from pbikit import synthtwin as TW
    c, src = contract_of(text)
    from pbikit import synthstop as ST
    fns = ST.known_functions()
    return [n for n in TW.originals(c, src)["name"] if len(n) >= 4 and n.upper() not in fns]


class ShapeTests(unittest.TestCase):
    """Phase 3: varied formula shapes, the estimate against the engine (a fixed-seed small run)."""

    def test_a_fixed_seed_run_has_no_under_estimate(self):
        from pbikit import synthshapes as SS
        res = SS.run(12, seed=7, today=TODAY)
        self.assertEqual(res["counts"]["under"], 0, res["under"])
        self.assertEqual(res["counts"]["not estimated"], 0)
        self.assertGreaterEqual(res["counts"]["ok"], 8)
        self.assertTrue(any(f for f, _, _ in SS.cases(12, 7, 3)))
        self.assertIn("formula shape(s), seed 7", SS.lines(res)[0])


class PrecheckAndStopReportTests(unittest.TestCase):
    """Phase 4: the pre-check counts by kind; the stop report and its fixture carry no name from the script."""

    def test_the_precheck_counts_by_kind_and_passes_a_supported_model(self):
        from pbikit import synthstop as ST
        c, _ = contract_of(SH.star([SH.with_typed_map, SH.with_derived_one_side])[0])
        pc = ST.precheck(c)
        self.assertTrue(pc["ok"])
        for k in ("table sources", "formula forms", "column kinds", "relationship kinds"):
            self.assertIn(k, pc["items"])
        text = "\n".join(ST.precheck_lines(pc))
        for n in ("Region", "Fact Sales", "Product Keys"):
            self.assertNotIn(n, text)

    def test_an_unknown_function_is_unsupported_and_stops(self):
        from pbikit import synthstop as ST
        c, _ = contract_of(SH.star([SH.with_unknown_function])[0])
        pc = ST.precheck(c)
        self.assertFalse(pc["ok"])
        self.assertEqual(pc["unsupported"], 1)

    def test_the_stop_report_and_fixture_name_nothing_from_the_script(self):
        from pbikit import synthstop as ST
        text = SH.star([SH.with_duplicate_columns])[0]
        folder, src, _ = project(text)
        c = S.build_contract(str(src), str(folder))
        with self.assertRaises(SP.Stop) as cm:
            SP.build(c, str(src), today=TODAY)
        ST.write(folder, [cm.exception], c, str(src), stage="build")
        out = folder / "design" / "reviews"
        files = [out / "synth-stop.md", out / "synth-stop-fixture.tmdl", out / "synth-stop-fixture.json"]
        for f in files:
            self.assertTrue(f.exists(), f.name)
        body = "\n".join(f.read_text(encoding="utf-8") for f in files).lower()
        for n in names_of(text):
            self.assertNotRegex(body, r"(?<![\w])" + __import__("re").escape(n.lower()) + r"(?![\w])", n)
        self.assertIn("R-01", (out / "synth-stop.md").read_text(encoding="utf-8"))
        # the fixture is the same shape: it builds to the same stop
        fc = S.build_contract(str(files[1]), str(folder))
        with self.assertRaises(SP.Stop) as again:
            SP.build(fc, str(files[1]), today=TODAY)
        self.assertEqual(again.exception.kind, "duplicate column names")


class OneRunTests(unittest.TestCase):
    """Phase 5: one command from the script to the report (Desktop left out here; the approval stubbed)."""

    def run_it(self, text, lay, **kw):
        from pbikit import synthrun as SR
        folder, src, lp = project(text, lay)
        res = SR.run(src, folder, name="Made Up", layout=lp, approve=lambda root, out: True, open_desktop=False,
                     today=TODAY, out=lambda *a: None, **kw)
        return folder, res

    def test_a_supported_model_goes_through_every_stage_with_no_stop(self):
        text, lay = SH.star([SH.with_typed_map, SH.with_derived_one_side, SH.with_fixed_calendar])
        folder, res = self.run_it(text, showing(lay, "'Long Calendar'[Date]"))
        self.assertTrue(res["ok"], res["lines"])
        stages = [s for s, _, _ in res["stages"]]
        for s in ("precheck", "contract", "build", "invariants", "approval", "write", "mirror check", "report",
                  "bind map", "open", "known-number check"):
            self.assertIn(s, stages)
        self.assertTrue((folder / "Made Up.SemanticModel" / "definition" / "model.tmdl").exists())
        self.assertIn(("Long Calendar", 13149), res["fixed"])
        log = (folder / "design" / "reviews" / "synth-run-log.json").read_text(encoding="utf-8")
        for n in names_of(text):
            self.assertNotIn(n, log)
        self.assertIn("refusalCatalogue", log)

    def test_a_refused_key_pair_stops_at_the_precheck_and_writes_no_contract(self):
        text, lay = SH.star()
        folder, res = self.run_it(SH.with_decimal_key(text), lay)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stopped"], "precheck")                 # caught before anything is built
        self.assertFalse((S.specs(folder) / "contract.json").exists())
        self.assertTrue(any("R-03" in x for x in res["lines"]))

    def test_a_violation_stops_before_approval_and_the_gate_has_no_yes(self):
        from pbikit import synthrun as SR, gates as GT
        text, lay = SH.star([SH.with_typed_one_side_repeated])
        folder, res = self.run_it(text, showing(lay, "'Status List'[Label]", "'Fact Visits'[Visits]"))
        self.assertEqual(res["stopped"], "invariants")
        self.assertNotIn("approval", [s for s, _, _ in res["stages"]])
        c = S.read_json(S.specs(folder) / "contract.json")
        b = SR.blocking(folder, c)
        self.assertTrue(b and b["errors"])
        self.assertIn("one side unique", b["kinds"])
        from pbikit import synthcheck as SC
        self.assertTrue(SC.load_errors(folder, c)["errors"])         # the approval window shows no Yes
        self.assertTrue(any("R-04" in x for x in res["lines"]))

    def test_a_second_run_of_the_same_model_asks_no_second_approval(self):
        from pbikit import synthrun as SR
        text, lay = SH.star([SH.with_typed_map])
        folder, src, lp = project(text, lay)
        asked = []

        def approve(root, out):                                     # as the window does: the approval names
            asked.append(1)                                            # the content it approved
            cf = S.specs(root) / "contract.json"
            c = S.read_json(cf)
            c["approval"] = {"by": "Tester", "hash": S.content_hash(c)}
            S.write_json(cf, c)
            return True
        for _ in range(2):
            res = SR.run(src, folder, layout=lp, approve=approve, open_desktop=False, today=TODAY, out=lambda *a: None)
            self.assertTrue(res["ok"], res["lines"])
        self.assertEqual(len(asked), 1)
        src.write_text(text.replace("SUM ( 'Fact Sales'[Units] )", "SUM ( 'Fact Sales'[Units] ) + 0"), encoding="utf-8")
        SR.run(src, folder, layout=lp, approve=approve, open_desktop=False, today=TODAY, out=lambda *a: None)
        self.assertEqual(len(asked), 2)                              # a changed model asks again

    def test_a_different_machine_is_warned_about(self):
        from pbikit import synthrun as SR
        w = SR.stamp_warning({"stamp": {"kit": "1.0", "desktop": "2.1"}}, {"kit": "1.0", "desktop": "2.2"})
        self.assertIn("desktop 2.1", w)
        self.assertIsNone(SR.stamp_warning({"stamp": {"kit": "1.0"}}, {"kit": "1.0", "desktop": "2.2"}))


class CollectAllTests(unittest.TestCase):
    """Phase 6a and 6b: every problem in one list (diagnostic only); each DAX table tested alone."""

    def test_problems_in_three_stages_come_back_in_one_list(self):
        from pbikit import synthrun as SR
        text, lay = SH.star([SH.with_unknown_function, SH.with_duplicate_columns])
        lay = showing(lay, "'Odd Table'[Region Key]", "'Pairs Twice'[Region Key]")
        folder, src, lp = project(SH.with_decimal_key(text), lay)
        res = SR.run(src, folder, layout=lp, collect_all=True, open_desktop=False, today=TODAY,
                     approve=lambda *a: self.fail("collect-all never asks for approval"), out=lambda *a: None)
        self.assertFalse(res["ok"])
        stages = {(p.stage if isinstance(p, SP.Stop) else p.get("stage")) for p in res["problems"]}
        self.assertTrue({"precheck", "build", "invariants"} <= stages, stages)
        self.assertIn("Collect-all (diagnostic only", res["lines"][0])
        diag = folder / ".pbik" / "diagnostic"
        self.assertTrue(list(diag.rglob("DIAGNOSTIC-ONLY.txt")))
        self.assertFalse((folder / "Made Up.SemanticModel").exists())
        c = S.read_json(S.specs(folder) / "contract.json")
        self.assertTrue(SR.blocking(folder, c))
        md = (folder / "design" / "reviews" / "synth-stop.md").read_text(encoding="utf-8")
        self.assertIn("diagnostic", md.lower())
        for n in names_of(text):
            self.assertNotIn(n, md)

    def test_a_clean_model_lists_no_problem_in_collect_all(self):
        from pbikit import synthrun as SR
        text, lay = SH.star([SH.with_typed_map, SH.with_fixed_calendar])
        folder, src, lp = project(text, lay)
        res = SR.run(src, folder, layout=lp, collect_all=True, open_desktop=False, today=TODAY, out=lambda *a: None)
        self.assertEqual(res["problems"], [], res["lines"])          # the diagnostic mark is not a difference

    def test_each_dax_table_alone_two_fail_for_different_reasons(self):
        from pbikit import synthpieces as PC
        folder, src, _ = project(SH.star([SH.with_duplicate_columns, SH.with_missing_declared_column,
                                          SH.with_derived_one_side])[0])
        res = PC.run(src, folder, today=TODAY)
        self.assertEqual(res["failed"], 2)
        self.assertEqual(res["byReason"], {"duplicate column names": 1, "DAX table columns": 1})
        text = "\n".join(PC.lines(res))
        for n in ("Pairs Twice", "Keys Only", "Product Keys"):
            self.assertNotIn(n, text)


class TwinTests(unittest.TestCase):
    """Phase 9: a renamed twin keeps the structure and leaks nothing; it builds through the whole run."""

    def test_the_verifier_catches_a_name_left_behind(self):
        from pbikit import synthtwin as TW
        text = SH.star([SH.with_typed_map])[0]
        c, src = contract_of(text)
        twin, _ = TW.twin_of(c, src)
        self.assertEqual(TW.verify(c, twin, src), {})
        self.assertIn("name", TW.verify(c, twin + "\n// Region Group Map\n", src))

    def test_the_twin_builds_through_the_whole_run(self):
        from pbikit import synthtwin as TW, synthrun as SR
        text = SH.star([SH.with_typed_map, SH.with_derived_one_side, SH.with_fixed_calendar])[0]
        c, src = contract_of(text)
        twin, names = TW.twin_of(c, src)
        folder, tsrc, _ = project(twin)
        res = SR.run(tsrc, folder, approve=lambda *a: True, open_desktop=False, today=TODAY, out=lambda *a: None)
        self.assertTrue(res["ok"], res["lines"])
        _, vo, po = build(text)
        tc = S.build_contract(str(tsrc), str(folder))
        _, vt = SP.build(tc, str(tsrc), today=TODAY)[0], None
        self.assertEqual(sorted(po.rows.values()), sorted(res and SP.build(tc, str(tsrc), today=TODAY)[1].rows.values()))


class SlicerHonestyTests(unittest.TestCase):
    """Phase 7: a slicer that changes nothing says why in one line, with counts; never "may not work"."""

    def check(self, answer):
        from pbikit import synthrun as SR
        text = SH.star()[0]
        c, _ = contract_of(text)
        lay = {"pages": {"P1": {}}, "visuals": [
            {"id": "P1-V01", "page": "P1", "type": "slicer", "bindings": {"Values": ["Region[Region Name]"]}},
            {"id": "P1-V02", "page": "P1", "type": "slicer", "bindings": {"Values": ["Product[Band]"]}},
            {"id": "P1-V03", "page": "P1", "type": "cardVisual", "bindings": {"Data": ["[Units Sold]"]}}]}
        return SR._slicer_checks(answer, ".", c, lay)

    def test_each_reason_is_counted(self):
        def flat(root, dax):                       # every number the same: the data is too flat
            n = dax.count('", ')
            return [["5"] * n]
        res = self.check(flat)
        self.assertEqual(res["checked"], 2)
        self.assertEqual(res["why"], {"data too flat": 2})
        self.assertEqual(len(res["flat"]), 2)

        def broken(root, dax):
            raise RuntimeError("no engine")
        res = self.check(broken)
        self.assertEqual(res["why"], {"couldn't evaluate": 2})
        self.assertEqual(res["flat"], [])                         # not a fault: said, never "may not work"

    def test_a_quoted_table_name_is_read_without_its_quotes(self):
        from pbikit import synthrun as SR
        c, _ = contract_of(SH.star()[0])
        lay = {"pages": {"P1": {}}, "visuals": [
            {"id": "P1-V01", "page": "P1", "type": "slicer", "bindings": {"Values": ["'Date Table'[Year]"]}},
            {"id": "P1-V02", "page": "P1", "type": "cardVisual", "bindings": {"Data": ["[Units Sold]"]}}]}
        asked = []

        def moved(root, dax):
            asked.append(dax)
            return [["1", "2"]]
        res = SR._slicer_checks(moved, ".", c, lay)
        self.assertEqual(res["why"], {})
        self.assertIn("VALUES ( 'Date Table'[Year] )", asked[0])

    def test_a_measure_that_ignores_the_field_is_said(self):
        from pbikit import synthrun as SR
        c, _ = contract_of(SH.star()[0])
        lay = {"pages": {"P1": {}}, "visuals": [
            {"id": "P1-V01", "page": "P1", "type": "slicer", "bindings": {"Values": ["'Date Table'[Year]"]}},
            {"id": "P1-V02", "page": "P1", "type": "cardVisual", "bindings": {"Data": ["[Open Amount]"]}}]}
        lay["visuals"][0]["bindings"]["Values"] = ["Region[Region Name]"]
        c["tables"]["Fact Sales"]["measures"]["Open Amount"]["expression"] = "42"
        res = SR._slicer_checks(lambda r, d: self.fail("no query when nothing depends"), ".", c, lay)
        self.assertEqual(res["why"], {"no measure on its page depends on it": 1})
        line = SR.slicer_line(res)
        self.assertIn("1 slicer(s) checked", line)
        self.assertNotIn("may not work", line)


class SourceNameTests(unittest.TestCase):
    """v1.13.15 Desktop finding (refusal R-09): a DAX table's declared source names follow Desktop's rule exactly. A
    column the formula takes as is from a table is Table[Column]; a column it makes by name is [Name]; case ignored."""

    def test_the_large_fixture_declaration_is_refused_by_the_precheck(self):
        from pbikit import synthstop as ST, refusals as RF
        c, _ = contract_of(SH.star([SH.with_lineage_join_bare_source])[0])
        pc = ST.precheck(c)
        self.assertFalse(pc["ok"])
        kinds = {p["kind"] for p in pc["problems"]}
        self.assertEqual(kinds, {"DAX table column source"})
        self.assertEqual(RF.lookup("DAX table column source")["id"], "R-09")

    def test_the_build_refuses_it_too(self):
        with self.assertRaises(SP.Stop) as cm:
            build(SH.star([SH.with_lineage_join_bare_source])[0])
        self.assertEqual(cm.exception.kind, "DAX table column source")

    def test_the_name_desktop_gives_passes_and_case_is_ignored(self):
        from pbikit import synthstop as ST
        for case in (str, str.upper):
            text = SH.star([lambda s: SH.with_lineage_join_desktop_source(s, case)])[0]
            c, _ = contract_of(text)
            self.assertTrue(ST.precheck(c)["ok"], ST.precheck(c)["why"])
            c, vals, plan = build(text)
            self.assertEqual(IV.check(c, vals, plan)["violations"], [])
            self.assertTrue(vals["Region Join"]["Region Key"])

    def test_a_named_column_declared_as_taken_as_is_is_refused(self):
        from pbikit import synthstop as ST
        c, _ = contract_of(SH.star([SH.with_named_column_declared_as_lineage])[0])
        self.assertEqual({p["kind"] for p in ST.precheck(c)["problems"]}, {"DAX table column source"})

    def test_the_expected_name_in_each_form(self):
        m = DE.Model({"tables": {}, "relationships": []}, {"slice": {}}, {})
        e = DE.Engine(m)
        tv = e.table(DE.parse('SELECTCOLUMNS ( { 1 }, "A", [Value] )'), DE.Ctx())
        self.assertEqual(DE.source_names(m, tv), ["[A]"])
        self.assertEqual(DE.source_names(m, e.table(DE.parse("CALENDAR ( DATE ( 2020, 1, 1 ), DATE ( 2020, 1, 2 ) )"),
                                                    DE.Ctx())), ["[Date]"])
        self.assertEqual(DE.source_names(m, e.table(DE.parse("{ ( 1, 2 ) }"), DE.Ctx())), ["[Value1]", "[Value2]"])


class SourceNameQueryTableTests(unittest.TestCase):
    """The pre-check reads each DAX table's formula over the script's own tables with no rows: a query-loaded
    table still has its columns (it had none, so a wrong name over one was never checked)."""

    def test_a_wrong_name_over_a_query_loaded_table_is_refused(self):
        from pbikit import synthstop as ST

        def top(src):
            return lambda s: s.table("Top Regions", [("Region Key", "int64", [], None, src)],
                                     calc="SUMMARIZECOLUMNS ( 'Fact Sales'[Region Key] )")
        c, _ = contract_of(SH.star([top("[Region Key]")])[0])
        self.assertNotEqual(c["tables"]["Fact Sales"]["source"], "calculated")
        self.assertIn("DAX table column source", [p["kind"] for p in ST.precheck(c)["problems"]])
        c, _ = contract_of(SH.star([top("Fact Sales[Region Key]")])[0])
        self.assertEqual(ST.precheck(c)["problems"], [])


class SweepTests(unittest.TestCase):
    """v1.13.15 sweep: formulas DAX rejects by its documented rules that the kit's engine had accepted."""

    def probe(self, dax, col="A", src=None):
        spec = (col, "int64", [], None, src) if src else (col, "int64", [])
        c, _ = contract_of(SH.star([lambda s: s.table("Probe", [spec], calc=dax)])[0])
        vals = {t: {x: [1, 2] for x, v in tb["columns"].items() if not v.get("expression")}
                for t, tb in c["tables"].items() if tb.get("source") != "calculated"}
        return DE.Model(c, {"slice": None}, vals).tab("Probe")

    def test_set_operations_need_the_same_number_of_columns(self):
        for fn in ("UNION", "INTERSECT", "EXCEPT"):
            with self.assertRaises(DE.DaxError, msg=fn):
                self.probe(f"{fn} ( SELECTCOLUMNS ( 'Region', \"A\", 'Region'[Region Key] ), "
                           "SELECTCOLUMNS ( 'Region', \"A\", 'Region'[Region Key], \"B\", 1 ) )")
        self.assertEqual(self.probe("UNION ( SELECTCOLUMNS ( 'Region', \"A\", 'Region'[Region Key] ), "
                                    "SELECTCOLUMNS ( 'Region', \"A\", 'Region'[Region Key] ) )").n, 4)

    def test_renamed_columns_keep_their_table_for_a_natural_join(self):
        # Desktop (2.160, the v1.13.15 large run): NATURALINNERJOIN of two SELECTCOLUMNS that copy plain columns of
        # different tables under one name: "An incompatible join column ... different data types or lineage"
        with self.assertRaises(DE.DaxError):
            self.probe("NATURALINNERJOIN ( SELECTCOLUMNS ( 'Region', \"K\", 'Region'[Region Key] ), "
                       "SELECTCOLUMNS ( 'Fact Sales', \"K\", 'Fact Sales'[Region Key] ) )", col="K", src="[K]")
        made = self.probe("NATURALINNERJOIN ( SELECTCOLUMNS ( 'Region', \"K\", 'Region'[Region Key] + 0 ), "
                          "SELECTCOLUMNS ( 'Fact Sales', \"K\", 'Fact Sales'[Region Key] + 0 ) )", col="K", src="[K]")
        self.assertEqual(made.n, 2)                      # columns the formula makes: joined by name

    def test_a_natural_join_never_joins_columns_of_different_model_tables(self):
        # DAX joins only columns of the same source table (same lineage): Region[Region Key] and
        # Fact Sales[Region Key] share a name but not a source, so DAX finds no join column
        with self.assertRaises(DE.DaxError):
            self.probe("NATURALINNERJOIN ( 'Region', 'Fact Sales' )", col="Region Key", src="Region[Region Key]")
        joined = self.probe("NATURALINNERJOIN ( 'Region', VALUES ( 'Region'[Region Key] ) )",
                            col="Region Key", src="Region[Region Key]")      # the same source table: joined
        self.assertEqual(joined.n, 2)


class DesktopRefusesTests(unittest.TestCase):
    """v1.13.15 Desktop finding: when Desktop refuses to load the model (or stops answering), the run stops with a
    stop report within set times instead of waiting."""

    class Refusing:                                  # a made-up Desktop that opens the window but loads no model
        def __init__(self, how):
            self.how = how

        def open(self, root, pbip):
            from pbikit import synthrun as SR
            if self.how == "refused at open":
                raise SR.DesktopRefused("the model has no tables")
            return 5.0

        def probe(self, root, c, plan):
            from pbikit import synthrun as SR
            if self.how == "refused":
                raise SR.DesktopRefused("ERROR: the model isn't loaded")
            raise SR.DesktopQuiet(SR.PROBE_TIMEOUT_S)

        def verify(self, root, c, plan, layout):
            raise AssertionError("never asked after a refusal")

    def run_it(self, how):
        from pbikit import synthrun as SR
        text, lay = SH.star()
        folder, src, lp = project(text, lay)
        res = SR.run(src, folder, layout=lp, approve=lambda *a: True, today=TODAY, out=lambda *a: None,
                     desktop=self.Refusing(how))
        return folder, res

    def test_a_refused_model_stops_at_open_with_a_stop_report(self):
        folder, res = self.run_it("refused")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stopped"], "open")
        self.assertEqual([p.get("kind") for p in res["problems"]], ["Desktop refused the model"])
        md = (folder / "design" / "reviews" / "synth-stop.md").read_text(encoding="utf-8")
        self.assertIn("Desktop refused the model", md)
        self.assertNotIn("known-number check", [s for s, _, r in res["stages"] if r == "stopped"])

    def test_a_refusal_found_while_opening_stops_the_same_way(self):
        folder, res = self.run_it("refused at open")
        self.assertEqual(res["stopped"], "open")
        self.assertEqual([p.get("kind") for p in res["problems"]], ["Desktop refused the model"])
        self.assertTrue((folder / "design" / "reviews" / "synth-stop.md").exists())

    def test_a_quiet_desktop_stops_too(self):
        folder, res = self.run_it("quiet")
        self.assertEqual(res["stopped"], "open")
        self.assertEqual([p.get("kind") for p in res["problems"]], ["Desktop not answering"])

    def test_a_query_past_its_time_is_said_not_waited_on(self):
        from pbikit import synthrun as SR
        import subprocess
        real = SR.subprocess.run

        def slow(*a, **kw):
            self.assertLessEqual(kw.get("timeout"), SR.QUERY_TIMEOUT_S)
            raise subprocess.TimeoutExpired("powershell", kw.get("timeout"))
        SR.subprocess.run = slow
        try:
            with self.assertRaises(SR.DesktopQuiet):
                SR.DesktopCheck().query(".", "EVALUATE { 1 }")
        finally:
            SR.subprocess.run = real

    def test_the_probe_reads_an_error_as_a_refusal(self):
        from pbikit import synthrun as SR
        c, vals, plan = build(*SH.star())
        d = SR.DesktopCheck()
        d.query = lambda root, dax, timeout=None: (_ for _ in ()).throw(RuntimeError("ERROR: no database"))
        with self.assertRaises(SR.DesktopRefused):
            d.probe(".", c, plan)
        d.query = lambda root, dax, timeout=None: [["3000"]]
        self.assertIsNone(d.probe(".", c, plan))


class SlowOpenTests(unittest.TestCase):
    """v1.13.15: the first-open time is a recorded result with a warning above 60 s, never a stop, so every other
    Desktop check still runs; a refusal, missing keys or broken relationships still stop."""

    class Slow:
        def __init__(self, secs, problems=()):
            self.secs, self.problems, self.checked = secs, list(problems), False

        def open(self, root, pbip):
            return self.secs

        def probe(self, root, c, plan):
            return None

        def verify(self, root, c, plan, layout):
            self.checked = True
            return {"problems": self.problems, "line": "every check passed"}

    def run_it(self, dk):
        from pbikit import synthrun as SR
        text, lay = SH.star()
        folder, src, lp = project(text, lay)
        return SR.run(src, folder, layout=lp, approve=lambda *a: True, today=TODAY, out=lambda *a: None, desktop=dk)

    def test_a_slow_open_is_recorded_and_warned_and_the_checks_run(self):
        dk = self.Slow(73.4)
        res = self.run_it(dk)
        self.assertTrue(dk.checked)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["openSeconds"], 73)
        self.assertEqual([w["kind"] for w in res["warnings"]], ["slow first open"])
        self.assertTrue(any("73 s" in ln and "60" in ln for ln in res["lines"]), res["lines"])

    def test_a_quick_open_is_recorded_with_no_warning(self):
        res = self.run_it(self.Slow(41.0))
        self.assertEqual((res["openSeconds"], res["warnings"]), (41, []))

    def test_missing_keys_still_stop_after_a_slow_open(self):
        bad = [{"kind": "missing keys", "rule": "every key found", "counts": {"relationships": 1}}]
        res = self.run_it(self.Slow(80.0, bad))
        self.assertFalse(res["ok"])
        self.assertEqual(res["stopped"], "known-number check")
        self.assertEqual(res["openSeconds"], 80)


class DesktopOpenWaitTests(unittest.TestCase):
    """The open step itself waits a set time for the model, never Desktop's own ready loop (it asked a refused
    model 'ready?' without end in the v1.13.15 Desktop trial)."""

    def opened(self, answers):
        from pbikit import synthrun as SR, desktop as D
        d, calls, clock = SR.DesktopCheck(), [], [0.0]
        seq = iter(answers)

        def query(root, dax, timeout=None):
            calls.append(dax)
            clock[0] += 10
            a = next(seq, answers[-1])
            if a == "quiet":
                raise SR.DesktopQuiet(timeout)
            if a == "error":
                raise RuntimeError("ERROR: no database")
            if a == "empty":                             # a refused model: Desktop's empty model answers, no tables
                return [["[n]"], ["0"]]
            return [["[n]"], ["111"]]
        d.query = query
        real = (D.open_report, D.remember_open, D.calculate)
        D.open_report = lambda *a, **kw: (self.assertFalse(kw.get("wait", True)) or (0, []))
        D.remember_open = lambda *a, **kw: {}
        D.calculate = lambda *a, **kw: None
        try:
            return d.open(".", pathlib.Path("X.pbip"), clock=lambda: clock[0], pause=lambda s: None), calls
        finally:
            D.open_report, D.remember_open, D.calculate = real

    def test_a_model_that_loads_after_a_while_is_timed_to_its_first_answer(self):
        secs, calls = self.opened(["error", "error", "ok"])
        self.assertEqual(secs, 30)
        self.assertEqual(len(calls), 3)

    def test_errors_until_the_set_time_are_a_refusal(self):
        from pbikit import synthrun as SR
        with self.assertRaises(SR.DesktopRefused):
            self.opened(["error"])

    def test_an_empty_model_answering_is_still_a_refusal(self):
        # the v1.13.15 trial: Desktop refused the model but its empty model answered a one-line query
        from pbikit import synthrun as SR
        with self.assertRaises(SR.DesktopRefused):
            self.opened(["empty"])

    def test_no_answer_until_the_set_time_is_quiet(self):
        from pbikit import synthrun as SR
        with self.assertRaises(SR.DesktopQuiet):
            self.opened(["quiet"])


class EmptyTableCountTests(unittest.TestCase):
    """Desktop counts the rows of an empty table as blank, not 0 (v1.13.15 large-model trial: a calculated table the
    script makes empty on purpose stopped the run as 'rows differ in Desktop: blank vs 0')."""

    def test_an_empty_table_matches_a_build_of_zero_rows(self):
        import re, types
        from pbikit import synthrun as R
        rows = {"Made Up Empty": 0, "Made Up Full": 4}

        def query(root, dax, timeout=None):              # answers like Desktop: COUNTROWS of nothing is blank
            out = []
            for t, plus in re.findall(r"COUNTROWS \( '([^']*)' \)( \+ 0)?", dax):
                n = rows[t]
                out.append("(blank)" if n == 0 and not plus else str(n))
            return [out]
        c = {"tables": {t: {} for t in rows}, "relationships": []}
        plan = types.SimpleNamespace(kinds={}, rows=dict(rows), stand_ins={}, fixed={})
        chk = R.verify(query, ".", c, plan, None)
        self.assertEqual([p["kind"] for p in chk["problems"]], [])
        self.assertEqual(chk["rows"], rows)


if __name__ == "__main__":
    unittest.main(verbosity=1)
