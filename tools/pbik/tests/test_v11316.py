"""v1.13.16 tests (the independent review's "not yet"): a layout from outside the project is never changed, keys
the engine builds may miss (counted), placeholder date values by evidence or one choice, the collect-all wording.

    python tools/pbik/tests/test_v11316.py

Every model here is invented (tests/synth_11315/): generic names, no real names, IDs, values or sources.
"""
import datetime as dt, hashlib, importlib.util, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pbikit import synth as S, synthpipe as SP  # noqa: E402

TODAY = dt.date(2026, 12, 10)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SH = _load("shapes15_16", HERE / "synth_11315" / "shapes.py")


def project(text):
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11316_run_"))
    (folder / "design" / "specs").mkdir(parents=True)
    src = folder / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    return folder, src


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


class OutsideLayoutTests(unittest.TestCase):
    """Review 1: `pbik synth run --layout` never changes a file outside the project."""

    def outside_layout(self, lay):
        lay = json.loads(json.dumps(lay))
        lay["visuals"][0]["x"] = 35                       # off the grid: a build would snap it and rewrite the file
        other = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11316_elsewhere_"))
        (other / "specs").mkdir()
        lp = other / "specs" / "layout.json"
        lp.write_text(json.dumps(lay, indent=1) + "\n", encoding="utf-8")
        return other, lp

    def run_it(self, src, folder, lp):
        from pbikit import synthrun as SR
        return SR.run(src, folder, name="Made Up", layout=lp, approve=lambda root, out: True, open_desktop=False,
                      today=TODAY, out=lambda *a: None)

    def test_an_outside_layout_is_byte_for_byte_unchanged_and_no_map_is_written_beside_it(self):
        text, lay = SH.star([SH.with_typed_map])
        folder, src = project(text)
        other, lp = self.outside_layout(lay)
        before = {p.name: sha(p) for p in other.rglob("*") if p.is_file()}
        res = self.run_it(src, folder, lp)
        self.assertTrue(res["ok"], res["lines"])
        after = {p.name: sha(p) for p in other.rglob("*") if p.is_file()}
        self.assertEqual(before, after)                  # nothing changed, nothing added (no visual-map.json)
        copy = folder / "design" / "specs" / "synth-layout.json"
        self.assertTrue(copy.exists())                   # the run worked on its own copy, inside the project
        self.assertTrue((folder / "design" / "specs" / "visual-map.json").exists())
        self.assertTrue(any("copied into the project" in x for x in res["lines"]), res["lines"])

    def test_a_layout_inside_the_project_is_used_where_it_is(self):
        text, lay = SH.star([SH.with_typed_map])
        folder, src = project(text)
        lp = folder / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
        res = self.run_it(src, folder, lp)
        self.assertTrue(res["ok"], res["lines"])
        self.assertFalse((folder / "design" / "specs" / "synth-layout.json").exists())


def with_calc_column_key(s):
    """A relationship whose many-side key is a calculated column the engine works out (most won't match)."""
    s.table("Fact Visits", [("Region Key", "int64", []), ("Visits", "int64", []),
                            ("Next Key", "int64", [], "'Fact Visits'[Region Key] * 1000 + 1")])
    s.rel("Fact Visits", "Next Key", "Region", "Region Key")


def with_calc_table_key(s):
    """A relationship whose many side is a calculated table the engine builds (shifted keys: most won't match)."""
    s.table("Shifted Keys", [("Shifted", "int64", [], None, "[Shifted]")],
            calc="DISTINCT ( SELECTCOLUMNS ( 'Fact Sales', \"Shifted\", 'Fact Sales'[Region Key] * 1000 + 1 ) )")
    s.rel("Shifted Keys", "Shifted", "Region", "Region Key")


def build(text, **kw):
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11316_"))
    src = folder / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    c = S.build_contract(str(src), str(folder))
    vals, plan = SP.build(c, str(src), today=TODAY, **kw)
    return c, vals, plan


class EngineKeyTests(unittest.TestCase):
    """Review 3: keys the engine builds may miss (a counted warning, Desktop adds a blank row); keys the kit makes
    must all match (a hard rule)."""

    def check(self, extra):
        from pbikit import synthinvariants as IV
        text, _ = SH.star([extra])
        c, vals, plan = build(text)
        return IV.check(c, vals, plan)

    def assert_warned(self, inv):
        self.assertNotIn("keys found", [v["kind"] for v in inv["violations"]], inv["violations"])
        w = [x for x in inv["warnings"] if x["kind"] == "engine keys don't match"]
        self.assertEqual(len(w), 1, inv["warnings"])
        self.assertGreater(w[0]["count"], 0)
        self.assertIn(f"{w[0]['count']} keys don't match; Desktop adds a blank row", w[0]["line"])

    def test_a_calculated_column_key_that_misses_is_a_counted_warning(self):
        self.assert_warned(self.check(with_calc_column_key))

    def test_a_calculated_table_key_that_misses_is_a_counted_warning(self):
        self.assert_warned(self.check(with_calc_table_key))

    def test_a_generated_key_that_misses_is_still_a_hard_stop(self):
        from pbikit import synthinvariants as IV
        text, _ = SH.star()
        c, vals, plan = build(text)
        self.assertEqual(IV.check(c, vals, plan)["violations"], [])
        keys = vals["Fact Sales"]["Region Key"]
        keys[0] = max(k for k in keys if k is not None) + 999_999       # one made-up key with no one side
        inv = IV.check(c, vals, plan)
        self.assertIn("keys found", [v["kind"] for v in inv["violations"]])
        self.assertEqual(inv["warnings"], [])

    def test_the_run_goes_on_and_the_warning_reaches_the_summary_and_the_window(self):
        from pbikit import synthrun as SR
        text, lay = SH.star([with_calc_table_key])
        folder, src = project(text)
        lp = folder / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
        res = SR.run(src, folder, layout=lp, approve=lambda *a: True, open_desktop=False, today=TODAY,
                     out=lambda *a: None)
        self.assertTrue(res["ok"], res["lines"])
        self.assertIn("engine keys don't match", [w["kind"] for w in res["warnings"]])
        st = json.loads((folder / ".pbik" / "synth-run.json").read_text(encoding="utf-8"))
        self.assertTrue(any("Desktop adds a blank row" in x for x in st["windowLines"]), st["windowLines"])
        self.assertEqual(st["violations"], [])
        from pbikit import synthcheck as SC                         # the approval window keeps its Yes
        self.assertEqual(SC.load_errors(folder, S.read_json(S.specs(folder) / "contract.json"))["errors"], [])
        self.assertTrue(any("Desktop adds a blank row" in x for x in SR.summary_lines(res)))

    def test_desktop_counts_engine_key_misses_as_a_warning_and_kit_key_misses_as_a_problem(self):
        from pbikit import synthrun as SR
        text, lay = SH.star([with_calc_table_key])
        c, vals, plan = build(text)
        rels = SP.relations(c)

        def query(root, dax, timeout=None):
            if "EXCEPT" in dax:                          # every relationship misses 3 keys in this made-up Desktop
                return [["3"] * dax.count("EXCEPT")]
            n = dax.count("COUNTROWS") or dax.count("IFERROR")
            if "COUNTROWS" in dax:
                return [[str(plan.rows.get(t, 0)) for t in [t for t in c["tables"]
                                                              if plan.kinds.get(t) != SP.MEASURES]][:n]]
            return [["#value"] * n]
        chk = SR.verify(query, ".", c, plan, None)
        kinds = [p["kind"] for p in chk["problems"]]
        self.assertIn("keys not found in Desktop", kinds)
        bad = [p for p in chk["problems"] if p["kind"] == "keys not found in Desktop"][0]
        self.assertEqual(bad["counts"]["relationships"], len(rels) - 1)  # every kit key
        self.assertEqual([w["kind"] for w in chk["warnings"]], ["engine keys don't match"])
        self.assertEqual(chk["warnings"][0]["counts"]["keys"], 3)


sys.path.insert(0, str(HERE / "synth_11311"))
from fixtures import Script, SQL, _layout  # noqa: E402


def days_model(a="Alpha", b="Beta", source=None, label=None):
    """A made-up marked date table (query-loaded) with two whole-number columns and a fact joined on the date."""
    s = Script()
    cols = [("Date", "dateTime", []), (a, "int64", []), (b, "int64", [])]
    if label:
        cols.append(label)
    s.table("Days", cols, source=source, lines=["dataCategory: Time"])
    s.table("Fact Lines", [("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total", "SUM ( 'Fact Lines'[Amount] )")])
    s.rel("Fact Lines", "Order Date", "Days", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total]"]}), ("slicer", {"Values": [f"'Days'[{a}]"]})])
    return s.text(), lay


def built(text, choice=None):
    from pbikit import synthdates as SD
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pbik_v11316_d_"))
    src = folder / "model.tmdl"
    src.write_text(text, encoding="utf-8")
    c = S.build_contract(str(src), str(folder))
    if choice is not None:
        SD.record(c, choice)
    vals, plan = SP.build(c, str(src), today=TODAY)
    return c, vals["Days"]


class DateValueTests(unittest.TestCase):
    """Review 4: a made-up date table's whole-number columns from the script's evidence, or one choice (default no);
    never from a column's name."""

    def assertYears(self, v, col):
        self.assertEqual(v[col], [d.year for d in v["Date"]])

    def assertMonths(self, v, col):
        self.assertEqual(v[col], [d.month for d in v["Date"]])

    def test_no_evidence_offers_one_grouped_choice_in_script_order_and_leaves_plain_numbers(self):
        c, v = built(days_model()[0])
        dp = c["datePlaceholders"]
        self.assertIsNone(dp["choice"])                                   # nothing decided yet: default no
        self.assertEqual([(x["column"], x["part"]) for x in dp["columns"]], [("Alpha", "year"), ("Beta", "month")])
        self.assertNotEqual(v["Alpha"], [d.year for d in v["Date"]])     # plain numbers
        from pbikit import synthdates as SD
        q = SD.question(c)
        self.assertTrue(q.startswith("Fill these whole-number columns from the date column's year and month numbers?"))

    def test_names_decide_nothing(self):
        c, v = built(days_model(a="Month Number", b="Year")[0])           # names chosen to mislead
        self.assertEqual([(x["column"], x["part"]) for x in c["datePlaceholders"]["columns"]],
                         [("Month Number", "year"), ("Year", "month")])  # script order, never the name
        self.assertNotEqual(v["Year"], [d.year for d in v["Date"]])      # and no fill by name

    def test_the_answer_yes_fills_and_no_leaves_plain_numbers(self):
        text = days_model()[0]
        c, v = built(text, choice=True)
        self.assertEqual(c["datePlaceholders"]["choice"], "fill")
        self.assertYears(v, "Alpha")
        self.assertMonths(v, "Beta")
        c, v = built(text, choice=False)
        self.assertEqual(c["datePlaceholders"]["choice"], "leave")
        self.assertNotEqual(v["Alpha"], [d.year for d in v["Date"]])

    def test_a_query_that_computes_the_column_is_evidence(self):
        src = SQL.replace(" in Source", ', Added = Table.AddColumn(Source, "Beta", each Date.Year([Date]), '
                                        'Int64.Type) in Added')
        c, v = built(days_model(source=src)[0])
        self.assertEqual(c["tables"]["Days"]["dateParts"]["Beta"]["part"], "year")
        self.assertYears(v, "Beta")                                       # filled with no question
        self.assertEqual([(x["column"], x["part"]) for x in c["datePlaceholders"]["columns"]], [("Alpha", "month")])

    def test_a_label_computed_from_the_date_and_sorted_by_the_column_is_evidence(self):
        label = ("Gamma", "string", ["sortByColumn: Alpha"], 'FORMAT ( [Date], "mmm" )')
        c, v = built(days_model(label=label)[0])
        self.assertEqual(c["tables"]["Days"]["dateParts"]["Alpha"]["part"], "month")
        self.assertMonths(v, "Alpha")
        self.assertEqual([(x["column"], x["part"]) for x in c["datePlaceholders"]["columns"]], [("Beta", "year")])

    def test_the_window_shows_one_unticked_box_and_records_the_answer_in_the_contract(self):
        from pbikit import synthrun as SR, gates as GT
        for answer, want in (("yes+fill", "fill"), ("yes", "leave")):
            text, lay = days_model()
            folder, src = project(text)
            lp = folder / "design" / "specs" / "layout.json"
            lp.write_text(json.dumps(lay), encoding="utf-8")
            seen = []

            def dialog(title, text_, code=False, details="", blocked=False, choice=None):
                seen.append(choice)
                return answer

            def approve(root, out):
                GT.prepare("synth-approve", root)
                return GT.run("synth-approve", root, dialog=dialog, out=out) == "approved"
            res = SR.run(src, folder, layout=lp, approve=approve, open_desktop=False, today=TODAY,
                         out=lambda *a: None)
            self.assertTrue(res["ok"], res["lines"])
            self.assertEqual(len(seen), 1)
            self.assertTrue(seen[0].startswith("Fill these whole-number columns"))
            c = S.read_json(S.specs(folder) / "contract.json")
            self.assertEqual(c["datePlaceholders"]["choice"], want)
            self.assertTrue(S.approved(c))                               # the approval covers the answer
            tm = (folder / "Made Up.SemanticModel" / "definition" / "tables" / "Days.tmdl")
            self.assertTrue(tm.exists())
            vals = res["values"]["Days"]
            same = vals["Alpha"] == [d.year for d in vals["Date"]]
            self.assertEqual(same, want == "fill")
        self.assertIn("$fill.Checked = $false", GT.DIALOG_PS)            # unticked by default
        self.assertEqual(GT.ANSWERS[10], "yes+fill")                     # one click, no code of its own

    def test_a_second_run_keeps_the_answer_and_asks_nothing(self):
        from pbikit import synthrun as SR, gates as GT
        text, lay = days_model()
        folder, src = project(text)
        asked = []

        def approve(root, out):
            asked.append(1)
            GT.prepare("synth-approve", root)
            return GT.run("synth-approve", root, dialog=lambda *a, **k: "yes+fill", out=out) == "approved"
        for _ in range(2):
            res = SR.run(src, folder, approve=approve, open_desktop=False, today=TODAY, out=lambda *a: None)
            self.assertTrue(res["ok"], res["lines"])
            v = res["values"]["Days"]
            self.assertEqual(v["Alpha"], [d.year for d in v["Date"]])
        self.assertEqual(len(asked), 1)

    def test_approving_without_the_window_records_the_default_no(self):
        text, _ = days_model()
        folder, src = project(text)
        S.contract(str(src), str(folder))
        for f in S.read_json(S.specs(folder) / "contract.json")["flags"]:
            S.resolve(folder, f["id"], "synthesize", out=lambda *a: None)
        c = S.approve(folder, "Test Person", ask=lambda p: "Made Up Model", out=lambda *a: None)
        self.assertEqual(c["datePlaceholders"]["choice"], "leave")
        self.assertTrue(S.approved(c))


class CollectAllWordingTests(unittest.TestCase):
    """Review 5: a clean collect-all never says "ok"."""

    def test_a_clean_collect_all_says_diagnostic_clean_and_never_ok(self):
        import subprocess
        text, lay = SH.star([SH.with_typed_map])
        folder, src = project(text)
        lp = folder / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE.parent / "pbik.py"), "--report", "json", "synth", "run", str(src),
                            "--root", str(folder), "--layout", str(lp), "--collect-all"], capture_output=True,
                           text=True, encoding="utf-8")
        doc = json.loads(r.stdout)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["result"], "diagnostic clean (not usable, cannot be approved)")
        self.assertTrue(any("diagnostic clean (not usable, cannot be approved)" in f for f in doc["facts"]))
        self.assertFalse([n for n in doc["needs"] if n.get("kind") == "error"], doc["needs"])
        log = json.loads((folder / "design" / "reviews" / "synth-run-log.json").read_text(encoding="utf-8"))
        self.assertEqual(log["result"], "diagnostic clean (not usable, cannot be approved)")


if __name__ == "__main__":
    unittest.main()
