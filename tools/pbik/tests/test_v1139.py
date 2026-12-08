"""v1.13.9 tests: a made-up model built from a real model script must load in Desktop, open fast, and have every
slicer and measure work.

    python tools\\pbik\\tests\\test_v1139.py

Every model here is invented (tests/synth_1139/fixture.py): no real names, IDs, values or sources.
"""
import copy, datetime as dt, json, os, pathlib, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "synth_1139"))

from pbikit import synth as S, synthgen as G, synthcheck as SC, synthload as SL, daxeval as DE  # noqa: E402
import fixture as F  # noqa: E402
import test_v1135 as V  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v1139_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        os.environ["PBIK_ENGINE_DEPS"] = "off"

    def tearDown(self):
        os.environ.pop("PBIK_ENGINE_DEPS", None)

    def project(self, map_rows=180, gen=None, layout=None):
        """The fixture as an approved project. Returns the layout path."""
        src, lay = F.write(self.root / "ref", map_rows)
        if layout is not None:
            lay.write_text(json.dumps(layout), encoding="utf-8")
        c = S.contract(str(src), self.root)[0]
        for kind, res in (("m-code", "synthesize"), ("connection", "synthesize"), ("enter-data", "synthesize")):
            try:
                S.resolve(self.root, kind, res, every=True, out=lambda *a: None)
            except S.ContractError:
                pass
        S.approve(self.root, "Test Person", ask=V.say(c["model"]), out=lambda *a: None)
        g = {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "hints": {}, "plannedMeasures": {},
             "deviations": []}
        g.update(gen or {})
        S.write_json(self.root / "design/specs/generate.json", g)
        return lay

    def values(self, lay):
        """(contract, generate.json, made-up values) as the generator makes them."""
        S.slice_(self.root, lay)
        c = S.load_contract(self.root)
        g = S.read_json(self.root / "design/specs/generate.json")
        S.with_planned_columns(c, g)
        G.calculated_tables(c, g)
        return c, g, G.generate_values(c, g)


# ---------------------------------------------------------------- Group A: values match types and keys
class A1MonthEndKeys(Tmp):
    def test_month_end_id_keys_are_yyyymmdd_on_both_sides(self):
        c, g, v = self.values(self.project())
        ids = v["Calendar"]["MonthEndID"]
        self.assertEqual(len(ids), len(set(ids)))
        for x in ids:
            self.assertIsInstance(x, int)
            d = dt.date(x // 10000, x // 100 % 100, x % 100)
            self.assertEqual(d, G.month_end(d))                 # a month-end ID is a month end
        self.assertTrue(set(v["Claims"]["MonthEndID"]) <= set(ids))
        self.assertTrue(set(v["Map Months"]["MonthEndID"]) <= set(ids) if "Map Months" in v else True)
        self.assertEqual(sorted(set(v["Calendar"]["Month Name"])), sorted(G.MONTHS))   # names in the text column
        self.assertTrue(all(isinstance(x, int) and 1 <= x <= 12 for x in v["Calendar"]["Month No"]))

    def test_a_month_name_in_a_number_column_fails_the_check(self):
        c, g, v = self.values(self.project())
        bad = copy.deepcopy(v)
        bad["Calendar"]["MonthEndID"][0] = "Jan"
        res = SL.check(c, g, bad)
        self.assertTrue(any("Calendar[MonthEndID] is a whole-number column but would hold 'Jan'" in e
                            for e in res["errors"]), res["errors"])

    def test_the_type_decides_never_the_name(self):
        d = dt.date(2024, 3, 31)
        self.assertEqual(G.date_part("Month", d, "int64"), 3)
        self.assertEqual(G.date_part("Month", d, "string"), "Mar")
        self.assertEqual(G.date_part("Year", d, "string"), "2024")
        self.assertEqual(G.date_part("Day of Month", d, "int64"), 31)
        self.assertEqual(G.date_part("Year Month", d, "int64"), 202403)
        self.assertIsNone(G.date_part("Month", d, "boolean"))
        self.assertTrue(G.is_date_id("MonthEndID", "int64") and G.is_date_id("Day Key", "int64"))
        self.assertFalse(G.is_date_id("Month Number", "int64"))
        self.assertEqual(G.id_day("MonthEndID", dt.date(2024, 2, 3)), dt.date(2024, 2, 29))


class A2DailyKey(Tmp):
    def test_a_daily_id_key_is_unique(self):
        c, g, v = self.values(self.project())
        ids = v["Days"]["DayID"]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), (dt.date(2026, 12, 31) - dt.date(2022, 1, 1)).days + 1)
        self.assertEqual(sorted(set(v["Days"]["Day of Month"])), list(range(1, 32)))   # a day part beside it
        self.assertTrue(set(v["Claims"]["DayID"]) <= set(ids))

    def test_a_forced_duplicate_fails(self):
        c, g, v = self.values(self.project())
        bad = copy.deepcopy(v)
        bad["Days"]["DayID"][1] = bad["Days"]["DayID"][0]
        res = SL.check(c, g, bad)
        self.assertTrue(any("Days[DayID] is the one side of a relationship but" in e and "more than once" in e
                            for e in res["errors"]), res["errors"])


class A3SharedKeyType(Tmp):
    # v1.13.11: never unified. Desktop joins a whole number and its text (2 and "2", Desktop test 2026-12-07), so
    # each side keeps the type the script gives it and the made-up keys match the way Desktop compares them.
    def test_every_relationship_key_is_found_on_both_sides(self):
        c, g, v = self.values(self.project())
        self.assertEqual(c["tables"]["Claims"]["columns"]["PlanCode"]["type"], "string")   # as written
        self.assertEqual(c["tables"]["Plans"]["columns"]["PlanCode"]["type"], "int64")
        self.assertTrue(all(isinstance(x, str) for x in v["Claims"]["PlanCode"]))
        for r in c["relationships"]:
            (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
            if ft in v and tt in v:
                self.assertTrue({DE.jk(x) for x in v[ft][fc]} <= {DE.jk(x) for x in v[tt][tc]}, r)
        self.assertEqual(SL.check(c, g, v)["errors"], [])

    def test_keys_that_cant_match_across_types_are_an_error(self):
        c, g, v = self.values(self.project())
        v["Claims"]["PlanCode"] = ["Plan A"] * len(v["Claims"]["PlanCode"])
        res = SL.check(c, g, v)
        self.assertTrue(any("aren't in Plans[PlanCode]" in e for e in res["errors"]), res["errors"])

    def test_the_written_model_keeps_each_side_as_written(self):
        lay = self.project()
        res = SC.make(self.root, lay, "Plans")
        self.assertEqual(res["written"], "written", res["lines"])
        text = (self.root / "Plans.SemanticModel/definition/tables/Claims.tmdl").read_text(encoding="utf-8")
        self.assertRegex(text, r"column PlanCode\n\t\tdataType: string")


class A4YearFromDate(Tmp):
    LAY = dict(F.LAYOUT, visuals=F.LAYOUT["visuals"] + [
        {"id": "P1-V06", "type": "tableEx", "bindings": {"Values": ["Claims[Service Date]", "Claims[Service Year]"]}}])

    def test_year_is_the_dates_year_even_with_a_fixed_year_list(self):
        lay = self.project(gen={"hints": {"Claims": {"values": {"Service Year": [2023, 2023, 2024]}}}},
                           layout=self.LAY)
        c, g, v = self.values(lay)
        for d, y in zip(v["Claims"]["Service Date"], v["Claims"]["Service Year"]):
            self.assertEqual(y, d.year)

    def test_totals_differ_by_year(self):
        c, g, v = self.values(self.project(layout=self.LAY))
        by = {}
        for d, amt in zip(v["Claims"]["Service Date"], v["Claims"]["Paid Amount"]):
            by[d.year] = by.get(d.year, 0) + amt
        full = [by[y] for y in (2022, 2023, 2024, 2025)]
        self.assertGreater(max(full) / min(full), 1.1, by)        # a gentle trend, not five near-equal years
        counts = {}
        for d in v["Claims"]["Service Date"]:
            counts[d.year] = counts.get(d.year, 0) + 1
        self.assertLess(counts[2022], counts[2025])

    def test_disconnected_year_table_has_each_year_once(self):
        c, g, v = self.values(self.project())
        self.assertEqual(v["Years"]["Year"], [2022, 2023, 2024, 2025, 2026])


class A5LoadCheck(Tmp):
    def test_a_model_desktop_would_refuse_is_never_written(self):
        lay = self.project(gen={"hints": {"Plans": {"values": {"PlanCode": [1, 1, 2]}}}})
        S.slice_(self.root, lay)
        with self.assertRaises(S.ContractError) as e:
            G.generate(self.root, "Plans")
        self.assertIn("the made-up model wasn't written, because Desktop would refuse it", str(e.exception))
        self.assertIn("Plans[PlanCode] is the one side of a relationship", str(e.exception))
        self.assertFalse((self.root / "Plans.SemanticModel" / "definition" / "tables").exists())

    def test_the_check_runs_before_approval_and_is_said(self):
        lay = self.project(gen={"hints": {"Plans": {"values": {"PlanCode": [1, 1, 2]}}}})
        res = SC.run(self.root, lay)
        self.assertTrue(res["load"]["errors"])
        self.assertTrue(any(x.startswith("The made-up model would not load in Desktop: ")
                            for x in SC.problem_lines(res)))
        self.assertTrue(any(x.startswith("won't load: ") for x in SC.short_lines(res)))

    def test_a_good_model_passes_and_has_no_errors(self):
        res = SC.make(self.root, self.project(), "Plans")
        self.assertEqual(res["load"]["errors"], [])
        self.assertEqual(res["written"], "written")
        self.assertEqual((res["blank"], res["error"], res["unchecked"]), (0, 0, 0), res["lines"])

    def test_value_types(self):
        self.assertTrue(SL.fits(3, "int64") and not SL.fits(True, "int64") and not SL.fits("3", "int64"))
        self.assertTrue(SL.fits(dt.date(2024, 1, 1), "dateTime") and not SL.fits("2024-01-01", "dateTime"))
        self.assertTrue(SL.fits(None, "int64") and SL.fits(2.5, "decimal") and not SL.fits("x", "double"))


# ---------------------------------------------------------------- Group B: size and speed
class B6TableSizes(Tmp):
    def test_a_typed_in_map_keeps_its_rows(self):
        c, g, v = self.values(self.project())
        self.assertLessEqual(len(v["Plan Map"]["MapID"]), 180)
        self.assertEqual(len(set(v["Plan Map"]["MapID"])), len(v["Plan Map"]["MapID"]))
        self.assertTrue(set(v["Plan Map"]["PlanCode"]) <= set(v["Plans"]["PlanCode"]))   # keys from the lookup

    def test_a_dax_table_over_the_cap_is_refused_by_name(self):
        lay = self.project(gen={"maxTableRows": 5000})
        S.slice_(self.root, lay)
        with self.assertRaises(S.ContractError) as e:
            G.generate(self.root, "Plans")
        self.assertIn("Map Months would have about 10,800 rows, over the cap of 5,000", str(e.exception))
        res = SC.make(self.root, lay, "Plans")
        self.assertTrue(any("Map Months" in x for x in res["load"]["errors"]))
        self.assertIn("not written", res["written"])

    def test_estimates(self):
        c, g, v = self.values(self.project())
        self.assertEqual(SL.estimate(c, g, "Map Months", v), 180 * 60)
        c2 = copy.deepcopy(c)
        c2["tables"]["Map Months"]["expression"] = "GENERATE ( 'Plan Map', Days )"
        self.assertEqual(SL.estimate(c2, g, "Map Months", v), 180 * len(v["Days"]["DayID"]))
        c2["tables"]["Map Months"]["expression"] = "GENERATESERIES ( 1, 1000000, 1 )"
        self.assertEqual(SL.estimate(c2, g, "Map Months", v), 1000000)


class B7FactRows(Tmp):
    def test_default_rows_per_year(self):
        self.assertEqual(G.FACT_ROWS_PER_YEAR, 1200)
        c, g, v = self.values(self.project())
        self.assertEqual(len(v["Claims"]["Paid Amount"]), 1200 * 5)

    def test_changing_the_row_setting_rewrites_the_model(self):
        lay = self.project()
        self.assertEqual(SC.make(self.root, lay, "Plans")["written"], "written")
        self.assertEqual(SC.make(self.root, lay, "Plans")["written"], "unchanged")
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["rowsPerYear"] = 600
        S.write_json(gf, g)
        self.assertEqual(SC.make(self.root, lay, "Plans")["written"], "written")
        text = (self.root / "Plans.SemanticModel/definition/tables/Claims.tmdl").read_text(encoding="utf-8")
        self.assertEqual(text.count("\t\t\t\t\t\t{ "), 600 * 5)


class B8OpenSize(Tmp):
    def test_open_size_is_said(self):
        res = SC.make(self.root, self.project(), "Plans")
        line = next(x for x in res["load"]["said"] if x.startswith("Expected open size"))
        self.assertIn("it should open in seconds", line)
        self.assertFalse(res["load"]["slow"])

    def test_a_large_model_warns(self):
        line, slow = SL.open_size({"rows": {"Claims": 900_000}, "estimated": {"Map Months": 300_000}})
        self.assertTrue(slow)
        self.assertIn("It may open slowly", line)
        self.assertIn("Desktop builds Map Months from DAX when it opens", line)

    def test_no_desktop_queries_or_traces(self):
        src = (HERE.parent / "pbikit" / "synthload.py").read_text(encoding="utf-8")
        self.assertNotIn("import desktop", src)
        self.assertNotIn("Trace", src)

    def test_engine_is_not_asked_while_desktop_opens(self):
        from pbikit import enginedeps as E, desktop as D
        c = S.read_json(self.root / "x.json") or V.S.build_contract(V.SCRIPT)
        with mock.patch.dict(os.environ, {"PBIK_ENGINE_DEPS": "on"}), \
                mock.patch.object(D, "just_opened", return_value=True), \
                mock.patch.object(E, "local_desktop_ports", side_effect=AssertionError("asked the engine")):
            got = E.read(c, use_cache=False)
        self.assertEqual(got["method"], E.TEXT)
        self.assertIn("still opening", got["why"])


# ---------------------------------------------------------------- Group C items 12, 13 (the measure check)
class C12SummarizeColumns(Tmp):
    def test_summarizecolumns_is_checked(self):
        res = SC.make(self.root, self.project(), "Plans")
        r = next(x for x in res["results"] if x["measure"] == "Paid By Region")
        self.assertEqual(r["status"], "value", r)

    def test_a_cross_table_condition_is_listed_with_its_reason(self):
        from test_v1136 import tiny
        c = tiny({"X": {"expression": "CALCULATE ( SUM ( T[Num] ), T[Num] > U[N] )"}},
                 tables={"U": {"columns": {"N": {"type": "int64"}}, "measures": {}, "source": "m"}})
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": ["[X]"]}}]})
        r = DE.run(c, {"slice": sl}, {"T": {"Num": [1, 2], "Name": ["a", "b"]}, "U": {"N": [1]}}, ["X"])[0]
        self.assertEqual(r["status"], "not checked")
        self.assertIn("compares columns of more than one table", r["why"])


# ---------------------------------------------------------------- Group C items 9, 10, 11, 13
KIT = HERE.parents[2]
TPL = KIT / "design" / "templates"


def _cat_filter(name, entity, prop, values, hidden=False):
    lit = [[{"Literal": {"Value": "'" + v + "'" if isinstance(v, str) else f"{v}L"}}] for v in values]
    f = {"name": name, "field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
         "type": "Categorical",
         "filter": {"Version": 2, "From": [{"Name": "a", "Entity": entity, "Type": 0}],
                    "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {
                        "Source": "a"}}, "Property": prop}}], "Values": lit}}}]}}
    if hidden:
        f["isHiddenInViewMode"] = True
    return f


def reference_report(folder, report_filters=(), page_filters=(), bookmarks=()):
    """A tiny invented reference report: one page, report and page filters, bookmarks."""
    rep = pathlib.Path(folder) / "Ref.Report"
    d = rep / "definition"
    (d / "pages" / "aa11").mkdir(parents=True)
    (rep / "definition.pbir").write_text(json.dumps({"version": "4.0", "datasetReference": {
        "byPath": {"path": "../Ref.SemanticModel"}}}), encoding="utf-8")
    (d / "report.json").write_text(json.dumps({"filterConfig": {"filters": list(report_filters)}}), encoding="utf-8")
    (d / "pages" / "pages.json").write_text(json.dumps({"pageOrder": ["aa11"], "activePageName": "aa11"}),
                                            encoding="utf-8")
    (d / "pages" / "aa11" / "page.json").write_text(json.dumps({
        "name": "aa11", "displayName": "Plans", "width": 1920, "height": 1080,
        "filterConfig": {"filters": list(page_filters)}}), encoding="utf-8")
    if bookmarks:
        (d / "bookmarks").mkdir()
        for b in bookmarks:
            (d / "bookmarks" / f"{b['name']}.bookmark.json").write_text(json.dumps(b), encoding="utf-8")
    return rep


class C9CleanButtonSlicer(Tmp):
    def test_every_button_slicer_starts_from_the_clean_template(self):
        from pbikit import build as B
        clean = json.loads((TPL / "advancedSlicerVisual.json").read_text(encoding="utf-8"))
        named = json.loads((TPL / "advancedSlicerVisual.button-slicer-single.json").read_text(encoding="utf-8"))
        self.assertIn("filterConfig", named)                      # the template that carried saved state
        got, dropped = B.clean_button_slicer(named, clean)
        self.assertNotIn("filterConfig", got)
        self.assertNotIn("syncGroup", got["visual"])
        gen = (got["visual"].get("objects") or {}).get("general") or []
        self.assertFalse(any("filter" in (e.get("properties") or {}) for e in gen))
        self.assertIn("filters", dropped)
        self.assertEqual(got["visual"]["query"], clean["visual"]["query"])

    def test_the_built_year_buttons_hold_no_saved_selection(self):
        import shutil, subprocess
        root = self.root
        SC.make(root, self.project(), "Plans")
        shutil.copy(KIT / "tools" / "tests" / "sample" / "tokens.json", root / "design" / "tokens.json")
        lay = dict(F.LAYOUT, pages={"P1": {"displayName": "Plans", "filters": [     # C10: an unanswered filter
            {"field": "Plans[Plan Name]", "values": [], "ask": True}]}})
        (root / "design/specs/layout.json").write_text(json.dumps(lay), encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE.parent / "pbik.py"), "build", "Plans.Report",
                            "design/specs/layout.json", "--templates", str(TPL)], cwd=root, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertIn("clean button-slicer template", r.stdout)
        v = next((root / "Plans.Report/definition/pages").glob("*/visuals/P1-V01_*/visual.json"))
        d = json.loads(v.read_text(encoding="utf-8"))
        self.assertNotIn("filterConfig", d)
        self.assertNotIn("2024L", json.dumps(d))
        page = json.loads(next((root / "Plans.Report/definition/pages").glob("*/page.json")).read_text(
            encoding="utf-8"))
        self.assertNotIn("Plan Name", json.dumps(page.get("filterConfig") or {}))   # left out until answered
        self.assertIn("Amount Type", (root / "Plans.Report/definition/report.json").read_text(encoding="utf-8"))


class C10ReferenceFilters(Tmp):
    def test_the_toggle_filter_is_carried_and_a_name_is_asked_for(self):
        from pbikit import fromreport as FR
        self.project()
        c = S.load_contract(self.root)
        rep = reference_report(self.root / "refrep",
                               report_filters=[_cat_filter("f1", "Amount Type", "Amount Type", ["Paid"])],
                               page_filters=[_cat_filter("f2", "Plans", "Plan Name", ["Invented Customer Co"])])
        lay, _, _ = FR.from_report(rep, c)
        self.assertEqual(lay["report"]["filters"], [{"field": "'Amount Type'[Amount Type]", "values": ["Paid"]}])
        pf = next(iter(lay["pages"].values()))["filters"][0]
        self.assertEqual(pf["values"], [])
        self.assertTrue(pf["ask"])
        self.assertNotIn("Invented Customer Co", json.dumps(lay))
        self.assertTrue(any("Plans[Plan Name]" in q for q in lay["questions"]))


class C11Selections(Tmp):
    def test_every_slicer_lists_values_and_changes_a_number(self):
        res = SC.make(self.root, self.project(), "Plans")
        sel = res["selections"]
        self.assertEqual({r["visual"] for r in sel}, {"P1-V01", "P1-V02"})
        for r in sel:
            self.assertIsNone(r["why"], r)
            self.assertGreater(r["listed"], 0)
        self.assertTrue(next(r for r in sel if r["visual"] == "P1-V01")["changes"])

    def test_a_toggle_dependent_slicer_without_its_toggle_lists_nothing(self):
        lay = self.project(layout=dict(F.LAYOUT, report={}))
        res = SC.make(self.root, lay, "Plans")
        r = next(x for x in res["selections"] if x["visual"] == "P1-V02")
        self.assertEqual(r["listed"], 0)
        self.assertIn("lists no values", r["why"])
        self.assertTrue(any("P1-V02" in x for x in SC.lines(res)) or any("P1-V02" in x for x in res["lines"]))


class C11FilterValuesAreMade(Tmp):
    def test_a_value_the_report_filter_keeps_is_in_the_made_up_rows(self):
        """Desktop test round (v1.13.9): a toggle table with no measure naming its labels still holds the value
        the report filter keeps, so the page isn't blank."""
        lay = dict(F.LAYOUT, visuals=[v for v in F.LAYOUT["visuals"] if v["id"] in ("P1-V01", "P1-V04")])
        c, g, v = self.values(self.project(layout=lay))
        self.assertEqual(g.get("filterValues"), {"Amount Type[Amount Type]": ["Paid"]})
        self.assertIn("Paid", v["Amount Type"]["Amount Type"])

    def test_every_label_that_must_stay_stays_in_a_small_table(self):
        for seed in range(1, 30):
            g = {"seed": seed, "slice": {}}
            c = {"tables": {"T": {"columns": {"Kind": {"type": "string"}}, "measures": {}, "source": "m"}},
                 "relationships": [], "flags": [{"kind": "enter-data", "table": "T", "rows": 2}]}
            g["slice"] = {"T": {"columns": ["Kind"], "measures": []}}
            g["filterValues"] = {"T[Kind]": ["Paid"]}
            g["dateRange"] = ["2022-01-01", "2024-12-31"]
            self.assertIn("Paid", G.generate_values(c, g)["T"]["Kind"], seed)


class C13ReportMeasures(Tmp):
    def test_report_measures_are_followed_into_the_model(self):
        src, _ = F.write(self.root / "ref")
        lay = {"reportMeasures": {"Paid Share": {"expression": "DIVIDE ( [Total Paid], [Total Allowed] )",
                                                 "table": "Claims"}},
               "visuals": [{"bindings": {"Values": ["[Paid Share]", "[Nowhere Measure]"]}}]}
        f = self.root / "w.json"
        f.write_text(json.dumps(lay), encoding="utf-8")
        res = SC.slice_check(str(src), wireframe=str(f), engine=False)
        text = "\n".join(res["lines"])
        self.assertNotIn("not found   Paid Share", text)
        self.assertIn("Nowhere Measure", " ".join(res["missing"]))
        self.assertIn("in neither the report nor the model", text)
        self.assertIn("Claims", {t for t in S.slice_contract(S.build_contract(str(src)), lay,
                                                              S.report_measures(None, lay, S.build_contract(
                                                                  str(src))))[0]})

    def test_the_projects_own_report_measures_count(self):
        lay = self.project()
        ext = self.root / "Plans.Report" / "definition"
        ext.mkdir(parents=True)
        (ext / "reportExtensions.json").write_text(json.dumps({"name": "extension", "entities": [
            {"name": "Claims", "measures": [{"name": "Paid Twice", "expression": "[Total Paid] * 2"}]}]}),
            encoding="utf-8")
        d = json.loads(lay.read_text(encoding="utf-8"))
        d["visuals"][3]["bindings"]["Data"].append("[Paid Twice]")
        lay.write_text(json.dumps(d), encoding="utf-8")
        g, missing = S.slice_(self.root, lay)
        self.assertEqual(missing, [])
        self.assertIn("Paid Twice", g.get("reportMeasures") or {})


# ---------------------------------------------------------------- Group D items 15, 16
class D14CleanedReferences(Tmp):
    def test_filter_and_bookmark_values_never_reach_the_cleaned_copy(self):
        from pbikit import drops, references as R
        self.project()                                   # an approved model: Amount Type labels may stay
        ref = drops.reference_dir(self.root)
        rep = reference_report(ref, report_filters=[_cat_filter("f1", "Amount Type", "Amount Type", ["Paid"])],
                               page_filters=[_cat_filter("f2", "Plans", "Plan Name", ["Invented Customer Co"]),
                                             _cat_filter("f3", "Plans", "PlanCode", [918273])],
                               bookmarks=[{"name": "b1", "displayName": "Invented Customer Co view",
                                           "explorationState": {"version": "1.3", "sections": {"aa11": {
                                               "filters": {"byExpr": [_cat_filter(
                                                   "f4", "Plans", "Plan Name", ["Invented Customer Co"])]}}}}}])
        self.assertTrue(rep.exists())
        res = R.prepare(self.root)
        text = "".join(f.read_text(encoding="utf-8") for f in res["folder"].rglob("*.json"))
        self.assertNotIn("Invented Customer Co", text)
        self.assertNotIn("918273", text)
        self.assertIn("'Paid'", text)                    # an approved option label stays
        self.assertIn("Bookmark 1", text)
        self.assertTrue(any("filter or bookmark value" in x for x in res["lines"]), res["lines"])
        # the person's own reference is untouched
        self.assertIn("Invented Customer Co", (rep / "definition/pages/aa11/page.json").read_text(encoding="utf-8"))

    def test_without_an_approved_model_every_text_value_goes(self):
        from pbikit import references as R
        doc = {"filterConfig": {"filters": [_cat_filter("f1", "Amount Type", "Amount Type", ["Paid"])]},
               "objects": {"title": [{"properties": {"text": {"expr": {"Literal": {"Value": "'Plans'"}}}}}]}}
        got = R.clean_values(doc)
        self.assertNotIn("Paid", json.dumps(got))
        self.assertIn("'Plans'", json.dumps(got))       # formatting is design, kept


class D15RewriteSaid(Tmp):
    def test_a_rewrite_is_said_first_with_its_reason(self):
        lay = self.project()
        self.assertEqual(SC.make(self.root, lay, "Plans")["written"], "written")
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["rowsPerYear"] = 300
        S.write_json(gf, g)
        res = SC.make(self.root, lay, "Plans")
        self.assertEqual(res["written"], "written")
        self.assertTrue(res["lines"][0].startswith("The made-up model Plans.SemanticModel is being written again"))
        self.assertIn("the rows-per-year setting changed", res["lines"][0])

    def test_a_step_after_every_write_is_offered_then_run(self):
        lay = self.project()
        res = SC.make(self.root, lay, "Plans")
        self.assertTrue(any("after every write" in x for x in res["afterWrite"]))
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["afterWrite"] = ["pbik --help"]
        g["rowsPerYear"] = 300
        S.write_json(gf, g)
        res = SC.make(self.root, lay, "Plans")
        self.assertTrue(any(x.startswith("after the write: pbik --help") for x in res["lines"]), res["lines"])

    def test_the_build_announces_too(self):
        lay = self.project()
        SC.make(self.root, lay, "Plans")
        gf = self.root / "design/specs/generate.json"
        g = S.read_json(gf)
        g["rowsPerYear"] = 300
        S.write_json(gf, g)
        said = []
        G.ensure(self.root, "Plans", lay, notes=[], announce=said.append)
        self.assertEqual(len(said), 1)
        self.assertIn("being written again", said[0])


class D16ApprovalChanges(Tmp):
    def test_a_new_contract_lists_what_changed(self):
        self.project()
        src = self.root / "ref" / "plans.tmdl"
        text = src.read_text(encoding="utf-8").replace("measure 'Claim Count' = COUNTROWS ( Claims )",
                                                       "measure 'Claim Count' = DISTINCTCOUNT ( Claims[ClaimID] )")
        src.write_text(text, encoding="utf-8")
        c = S.contract(str(src), self.root)[0]
        ch, was = S.changes_since_approval(self.root, c)
        self.assertTrue(was)
        self.assertIn("measure Claim Count: its DAX changed", ch)
        from pbikit import gates as GT
        lines = GT.model_summary(c, self.root)
        self.assertTrue(any(x.startswith("Changed since you last approved it") and "Claim Count" in x
                            for x in (lines if isinstance(lines, list) else lines["lines"])))

    def test_never_approved_says_nothing(self):
        self.assertEqual(S.changes_since_approval(self.root, {"tables": {}}), ([], False))


# ---------------------------------------------------------------- Group E item 18
class E18SmokeKeepsTheModel(Tmp):
    def test_a_side_layout_never_shrinks_the_made_up_model(self):
        lay = self.project()
        main = self.root / "design/specs/layout.json"
        main.write_text(lay.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(SC.make(self.root, main, "Plans")["written"], "written")
        tables = self.root / "Plans.SemanticModel/definition/tables"
        before = sorted(f.name for f in tables.glob("*.tmdl"))
        self.assertIn("Days.tmdl", before)
        smoke = self.root / "design/specs/smoke-layout.json"          # one page with one card
        smoke.write_text(json.dumps({"pages": {"P0": {"displayName": "_smoke"}}, "visuals": [
            {"id": "P0-V01", "page": "P0", "type": "cardVisual", "x": 32, "y": 32, "w": 300, "h": 200,
             "bindings": {"Data": ["[Total Paid]"]}}]}), encoding="utf-8")
        notes = []
        how = G.ensure(self.root, "Plans", smoke, notes=notes)
        self.assertEqual(sorted(f.name for f in tables.glob("*.tmdl")), before)
        self.assertEqual(how, "current", notes)
        self.assertTrue(any("keeps every page's tables" in x for x in notes))


# ---------------------------------------------------------------- Group E item 17
class E17EngineTimeout(unittest.TestCase):
    def test_limit_scales_with_the_model(self):
        from pbikit import enginedeps as E
        small = {"tables": {"T": {"columns": {}, "measures": {}}}}
        big = {"tables": {f"T{k}": {"columns": {}, "measures": {f"m{j}": {} for j in range(40)}} for k in range(60)}}
        self.assertEqual(E.timeout_for(small), 122)
        self.assertGreater(E.timeout_for(big), 800)
        with mock.patch.dict(os.environ, {"PBIK_ENGINE_TIMEOUT": "45"}):
            self.assertEqual(E.timeout_for(big), 45)

    def test_timeout_is_said_whole_and_cleans_up(self):
        import subprocess
        from pbikit import enginedeps as E
        dropped = []
        with mock.patch.object(E.subprocess, "run", side_effect=subprocess.TimeoutExpired("ps", 7)), \
                mock.patch.object(E, "drop_temp", side_effect=lambda port, name, runner=None: dropped.append(name)), \
                mock.patch.object(E, "_ps", return_value="powershell"):
            with self.assertRaises(E.TimedOut) as e:
                E._run_ps(1234, "t.json", "PBIK_Deps_abc", "o.json", 7)
        self.assertEqual(str(e.exception), "timed out after 7 s")
        self.assertEqual(dropped, ["PBIK_Deps_abc"])
        c = {"tables": {"T": {"columns": {}, "measures": {}}}, "relationships": []}
        got = E.read(c, runner=lambda *a: (_ for _ in ()).throw(E.TimedOut("timed out after 7 s")), use_cache=False)
        self.assertIn("timed out after 7 s", got["why"])
        self.assertIn("temporary model was removed", got["why"])

    def test_only_kit_databases_are_dropped(self):
        from pbikit import enginedeps as E
        self.assertFalse(E.drop_temp(1, "Sales Model", runner=lambda c: self.fail("ran")))
        ps1 = (HERE.parent / "pbikit" / "enginedeps.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$DropOnly", ps1)
        self.assertIn("$_ -like 'PBIK_Deps_*' -and $_ -ne $Name", ps1)


if __name__ == "__main__":
    unittest.main()
