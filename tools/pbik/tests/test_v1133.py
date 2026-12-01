"""v1.13.3: what a report polished by hand in Desktop taught the kit (Group 7, items 36-45), and the known-number check
under the live lock (item 46). Tests read the kit's sample tokens and theme, never a project's own."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

os.environ.setdefault("PBIK_NO_PROMPT", "1")
KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))

from pbikit import handpolish as HP, dataclass_ as DC, knownnumber as KN  # noqa: E402

SAMPLE = KIT / "tools" / "tests" / "sample"


def lay(*visuals, pages=None):
    return {"pages": pages or {"P1": {"displayName": "Overview"}}, "visuals": list(visuals), "retired": []}


class TextSizes(unittest.TestCase):
    """36. Larger default text for controls, titles and table headers on a wide canvas."""

    def test_tokens_and_theme(self):
        tok = json.loads((SAMPLE / "tokens.json").read_text(encoding="utf-8"))["fontPt"]   # the kit's defaults
        self.assertEqual((tok["visualTitle"], tok["tableHeader"]), (14, 14))
        self.assertTrue(11 <= tok["control"] <= 12 and 11 <= tok["chip"] <= 12 and 11 <= tok["comparison"] <= 12)
        out = pathlib.Path(tempfile.mkdtemp()) / "t.json"
        try:
            subprocess.run([sys.executable, str(KIT / "design" / "scripts" / "gen_theme.py"), "--tokens",
                            str(SAMPLE / "tokens.json"), "--out", str(out)],
                           check=True, capture_output=True)
            vs = json.loads(out.read_text(encoding="utf-8"))["visualStyles"]
            self.assertEqual(vs["*"]["*"]["title"][0]["fontSize"], 14)
            self.assertEqual(vs["tableEx"]["*"]["columnHeaders"][0]["fontSize"], 14)
            self.assertEqual(vs["pivotTable"]["*"]["columnHeaders"][0]["fontSize"], 14)
            self.assertEqual(vs["slicer"]["*"]["items"][0]["textSize"], 12)
            self.assertEqual(vs["advancedSlicerVisual"]["*"]["value"][0]["fontSize"], 12)
            self.assertEqual(vs["cardVisual"]["*"]["referenceLabelTitle"][0]["titleFontSize"], 12)
            self.assertEqual(vs["cardVisual"]["*"]["referenceLabelDetail"][0]["detailFontSize"], 11)
        finally:
            shutil.rmtree(out.parent, ignore_errors=True)


class ViewSwitchers(unittest.TestCase):
    """37. A row of bookmark buttons becomes one bookmark navigator."""

    def test_polish_turns_button_pairs_into_a_navigator(self):
        b = lambda i, x, bm: {"id": f"P1-V0{i}", "name": f"view-{i}", "page": "P1", "type": "actionButton",  # noqa
                              "x": x, "y": 100, "w": 120, "h": 36, "action": {"type": "Bookmark", "bookmark": bm}}
        L = lay(b(3, 32, "Chart view"), b(4, 160, "Table view"))
        said = HP.view_switchers(L)
        self.assertEqual(len(said), 1)
        nav = [v for v in L["visuals"] if v["type"] == "bookmarkNavigator"][0]
        self.assertEqual((nav["x"], nav["w"]), (32, 248))
        self.assertEqual(nav["tabOrder"], 300, "keeps the first button's place in the reading order")
        self.assertEqual(sorted(L["retired"]), ["P1-V03", "P1-V04"], "IDs retire, never reused")
        self.assertEqual(L["pages"]["P1"]["bookmarkGroups"][0]["bookmarks"], ["Chart view", "Table view"])
        self.assertNotIn(nav["id"], ("P1-V03", "P1-V04"))

    def test_lone_buttons_stay(self):
        L = lay({"id": "P1-V01", "page": "P1", "type": "actionButton", "x": 32, "y": 10, "w": 100, "h": 36,
                 "action": {"type": "Bookmark", "bookmark": "Reset"}})
        self.assertEqual(HP.view_switchers(L), [])


class OwnContainers(unittest.TestCase):
    """38. A panel is drawn by the visual itself, the shadow from the colour scheme."""

    def test_shape_behind_one_visual_becomes_the_visuals_own_container(self):
        L = lay({"id": "P1-V01", "page": "P1", "type": "shape", "x": 32, "y": 100, "w": 600, "h": 400,
                 "style": {"fill": "card", "radius": 16}},
                {"id": "P1-V02", "page": "P1", "type": "lineChart", "x": 52, "y": 120, "w": 560, "h": 360})
        tokens = json.loads((SAMPLE / "tokens.json").read_text(encoding="utf-8"))
        said = HP.own_containers(L, tokens)
        self.assertEqual(len(said), 1)
        v = L["visuals"][0]
        self.assertEqual((v["x"], v["y"], v["w"], v["h"]), (32, 100, 600, 400))
        self.assertEqual(v["container"]["padding"], [20, 20, 20, 20])
        self.assertTrue(v["container"]["shadow"]["color"].startswith("#") or v["container"]["shadow"]["color"] == "shadow")
        self.assertIn("P1-V01", L["retired"])

    def test_shared_panels_stay(self):
        L = lay({"id": "P1-V01", "page": "P1", "type": "shape", "pattern": "panel", "x": 32, "y": 100, "w": 900,
                 "h": 400}, {"id": "P1-V02", "page": "P1", "type": "lineChart", "x": 52, "y": 120, "w": 400, "h": 300})
        self.assertEqual(HP.own_containers(L), [])

    def test_build_shadow_from_the_scheme(self):
        src = (KIT / "tools" / "pbik" / "pbikit" / "build.py").read_text(encoding="utf-8")
        self.assertIn('(ctx.tokens.get("colors") or {}).get("shadow")', src)
        self.assertIn('if c == "panel":', src)


class DesktopDrops(unittest.TestCase):
    """39 and 40. Settings Desktop drops are never written."""

    def test_no_outline_colour_on_pills(self):
        from pbikit import build as B
        d = {"visual": {"objects": {"outline": [{"properties": {"lineColor": {"solid": {}}, "show": {}}},
                                                {"selector": {"id": "selected"}, "properties": {"lineColor": {}}}]}}}
        B.drop_what_desktop_drops(None, "P1-V01", {"type": "advancedSlicerVisual"}, d)
        self.assertNotIn("lineColor", json.dumps(d))
        self.assertIn("show", json.dumps(d))

    def test_persistent_user_state_and_gone_visuals(self):
        from pbikit import build as B, bookmarks as BK
        self.assertIn("isPersistentUserStateDisabled", B.DROPPED_SETTINGS)
        doc = BK.bookmark_doc(mock.Mock(schema_version=lambda k: "s"), {"name": "x", "hide": ["P1-V01", "P1-V09"]}, "p1",
                              {"P1-V01": "v01"}, {"P1-V01": "cardVisual"})
        self.assertNotIn("P1-V09", json.dumps(doc), "a visual that no longer exists is never written")


class ColumnWidths(unittest.TestCase):
    """41 and 45. Tables fill their width by default; matrix widths never name a year."""

    def test_default_fit_and_year_keys(self):
        from pbikit import build as B
        ctx = mock.Mock(tokens={"table": {"fitColumns": True}})
        self.assertTrue(B.default_fit(ctx, {"type": "tableEx", "bindings": {"Values": ["T[A]", "[M]"]}}))
        self.assertFalse(B.default_fit(ctx, {"type": "pivotTable", "bindings": {"Columns": ["Date[Year]"],
                                                                                "Values": ["[M]"]}}))
        self.assertFalse(B.default_fit(mock.Mock(tokens={}), {"type": "tableEx", "bindings": {"Values": ["T[A]"]}}),
                         "older projects build as before")
        self.assertTrue(json.loads((SAMPLE / "tokens.json").read_text(encoding="utf-8"))["table"]["fitColumns"])
        for y in ("2024", "FY2025", "FY 24", "2023/24", "'2026"):
            self.assertTrue(B.YEAR_KEY.match(y), y)
            self.assertTrue(HP.is_year_label(y), y)
        for fixed in ("YoY", "CAGR", "Historical", "[Revenue]"):
            self.assertFalse(HP.is_year_label(fixed), fixed)

    def test_validate_flags_year_widths(self):
        d = {"visual": {"objects": {"columnWidth": [
            {"selector": {"data": [{"scopeId": {"Comparison": {"Right": {"Literal": {"Value": "'2025'"}}}}}]}},
            {"selector": {"metadata": "_Measures.YoY"}}]}}}
        self.assertEqual(HP.year_width_selectors(d), ["2025"])


class FilteredBy(unittest.TestCase):
    """42. A "Filtered by" label in front of applied-filter pills."""

    def test_label_added_once(self):
        L = lay({"id": "P1-V05", "page": "P1", "type": "advancedSlicerVisual", "pattern": "filter-pills", "x": 32,
                 "y": 120, "w": 600, "h": 36})
        self.assertEqual(len(HP.filtered_by(L)), 1)
        lab = [v for v in L["visuals"] if v["type"] == "textbox"][0]
        self.assertEqual((lab["text"], lab["x"], lab["tabOrder"]), ("Filtered by", 32, 499))
        self.assertEqual(L["visuals"][0]["x"], 32 + 96 + 8)
        self.assertEqual(HP.filtered_by(L), [], "never twice")


class ContrastAfterReadBack(unittest.TestCase):
    """43. The AA contrast check runs right after Desktop's changes are read back."""

    def test_roundtrip_runs_it(self):
        src = (KIT / "tools" / "pbik" / "pbikit" / "roundtrip.py").read_text(encoding="utf-8")
        self.assertIn("HP.contrast_lines(rep.path)", src)
        rep = KIT / "tools" / "fixtures" / "rep4" / "Toy Sales.Report"
        lines = HP.contrast_lines(rep)
        self.assertIsInstance(lines, list)
        self.assertTrue(all("WCAG AA" in x for x in lines))


class TestIsolation(unittest.TestCase):
    """44. No test reads a project's own colour scheme."""

    def test_no_test_reads_the_projects_scheme(self):
        tests = sorted({*(KIT / "tools").rglob("test_*.py"), *(KIT / "design" / "scripts").glob("test_*.py")})
        bad = []
        for f in tests:
            if f.name == "test_kit.py":
                continue
            t = f.read_text(encoding="utf-8")
            needles = ['KIT / "design" / "' + 'tokens.json"', 'KIT / "design" / "themes" / "' + 'pbip-polish.json"']
            if any(n in t for n in needles):
                bad.append(f.name)
        self.assertEqual(bad, [])


class KnownNumberWhileLocked(unittest.TestCase):
    """46. After going live on restricted data, the known-number check still runs; the lock allows exactly that."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_known_"))
        (self.root / "design" / "specs").mkdir(parents=True)
        (self.root / "design" / "specs" / "project.json").write_text(json.dumps({"dataClass": "restricted"}),
                                                                     encoding="utf-8")
        (self.root / ".pbik" / "bind").mkdir(parents=True)
        (self.root / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "live", "model": "Sales"}),
                                                                 encoding="utf-8")
        self.home = mock.patch.dict(os.environ, {"PBIK_HOME": tempfile.mkdtemp(), "PBIK_LAYER": "none"})
        self.home.start()

    def tearDown(self):
        self.home.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def test_locked_for_everything_but_the_number_check(self):
        for action in ("dax", "screenshot", "audit"):
            self.assertIn("locked", DC.guard(self.root, action))
        self.assertIsNone(DC.guard(self.root, "known-number", measure="[Revenue]"))
        self.assertIsNone(DC.guard(self.root, "known-number", measure="'Sales Facts'[Net Revenue]"))
        for sneaky in ("[Revenue] ) EVALUATE Sales", "SUM ( Sales[Amount] )", "Sales", "",
                       "[Revenue], \"x\", [Cost]", "[A][B]"):
            self.assertTrue(DC.guard(self.root, "known-number", measure=sneaky), sneaky)

    def test_not_live_no_number_check(self):
        (self.root / ".pbik" / "bind" / "state.json").write_text(json.dumps({"mode": "local"}), encoding="utf-8")
        self.assertTrue(DC.guard(self.root, "known-number", measure="[Revenue]"))

    def test_the_agent_sees_only_the_verdict(self):
        seen = []
        line = KN.check(self.root, "1,000", measure="[Revenue]", query=lambda dax: "1003",
                        window=seen.append, now="2026-11-30T12:00:00")
        self.assertEqual(line, "The number check for Revenue: matches." if "Revenue:" in line else line)
        self.assertNotIn("1003", line)
        self.assertNotIn("1,003", line)
        self.assertIn("1,003.00", seen[0], "the real value only in the person's window")
        log = (self.root / "design" / "live-check.json").read_text(encoding="utf-8")
        self.assertNotIn("1003", log)
        line = KN.check(self.root, "900", measure="[Revenue]", query=lambda dax: "1000", window=lambda t: None)
        self.assertIn("about 11% off", line)
        with self.assertRaises(KN.KnownError):
            KN.check(self.root, "1", measure="SUM ( Sales[Amount] )", query=lambda dax: "1", window=lambda t: None)

    def test_the_runner_prints_only_the_verdict(self):
        ps = (KIT / ".claude" / "scripts" / "run-dax.ps1").read_text(encoding="utf-8")
        self.assertIn("--guard known-number --measure $Measure", ps)
        self.assertIn('Write-Output "VERDICT: $verdict"', ps)
        known = ps[ps.index("if ($knownMode) {\n        $cmd"):ps.index('Write-Output "VERDICT')]
        printed = [ln.split("Write-Output", 1)[1] for ln in known.splitlines() if "Write-Output" in ln]
        self.assertTrue(all("$actual" not in ln and "$raw" not in ln and "$Known" not in ln for ln in printed),
                        "no value is ever printed in the number check")
        r = subprocess.run([sys.executable, str(KIT / "tools" / "pbik" / "pbik.py"), "project", "class", "--guard",
                            "known-number", "--measure", "[Revenue]", "--root", str(self.root)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, str(KIT / "tools" / "pbik" / "pbik.py"), "project", "class", "--guard",
                            "dax", "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
