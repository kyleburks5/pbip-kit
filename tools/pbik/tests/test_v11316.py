"""v1.13.16 tests (the independent review's "not yet"): a layout from outside the project is never changed, keys
the engine builds may miss (counted), placeholder date values by evidence or one choice, the collect-all wording.

    python tools/pbik/tests/test_v11316.py

Every model here is invented (tests/synth_11315/): generic names, no real names, IDs, values or sources.
"""
import datetime as dt, hashlib, importlib.util, json, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_NO_PROMPT", "1")                                # no approval window and no Desktop, ever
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
        lay["visuals"].append(dict(lay["visuals"][0], id="P1-V99", name="v99", type="tableEx", y=900,     # v1.13.21:
                                   bindings={"Values": ["'Shifted Keys'[Shifted]", "Region[Region Name]"]}))   # in the slice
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


# v1.13.18: the date-value tests of v1.13.16 (one grouped box, filled in script order) are retired with that box; their
# cases are tested in test_v11318 DateChoicesPickedOnly: no evidence -> one row per column, all left; names decide
# nothing; the query computing a column and a label sorted by a column are evidence (decided, with the reason); the
# window records each pick, a second run keeps them, approving without the window leaves every column.


class CollectAllWordingTests(unittest.TestCase):
    """Review 5: a clean collect-all never says "ok"."""

    def test_a_clean_collect_all_says_diagnostic_clean_and_never_ok(self):
        import subprocess
        text, lay = SH.star([SH.with_typed_map])
        folder, src = project(text)
        lp = folder / "design" / "specs" / "layout.json"
        lp.write_text(json.dumps(lay), encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE.parent / "pbik.py"), "--report", "json", "synth", "run", str(src),
                            "--root", str(folder), "--layout", str(lp), "--collect-all", "--no-open"], capture_output=True,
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
