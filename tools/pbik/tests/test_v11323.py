"""v1.13.23 tests: the wireframe is the spec (A), the review and polish loop in every build (B), made-up data that fills
the visuals (C).

    python tools/pbik/tests/test_v11323.py

Everything is made up (a fictional subscription service). No test opens Desktop: the loop gets a stand-in that hands over
the picture the real Desktop drew of the golden build (tools/regression/cases/fidelity-dashboard/desktop.png).
"""
import contextlib, copy, datetime as dt, io, json, os, pathlib, random, re, shutil, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))   # never the person's own settings
os.environ.setdefault("PBIK_DESKTOP_PIDS", "")                              # no Desktop window, ever
os.environ.setdefault("PBIK_NO_PROMPT", "1")

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
GOLD = KIT / "tools" / "regression" / "cases" / "fidelity-dashboard"
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import build as B, cli, desktop as D, fidelity as FD, houserules as HR, layers as LY, reviewloop as RL  # noqa: E402
from pbikit import score as SC, synth as S, synthfit as SF, synthpipe as SP, synthrun as SR, synthvalues as SV  # noqa: E402
from pbikit import wirelayout as WL, wireread as WR  # noqa: E402
from fixtures import Script, _layout  # noqa: E402

TODAY = dt.date(2026, 6, 30)
BROWSER = WR.can_render()[0]
quiet = lambda *a, **k: None   # noqa: E731
load = lambda f: json.loads(pathlib.Path(f).read_text(encoding="utf-8"))   # noqa: E731


def project(where, rule=True):
    where = pathlib.Path(where)
    (where / "Reference").mkdir(parents=True)
    specs = where / "design" / "specs"
    specs.mkdir(parents=True)
    shutil.copy(GOLD / "wireframe.html", where / "Reference" / "wireframe.html")
    shutil.copy(GOLD / "model.tmdl", where / "model.tmdl")
    shutil.copy(GOLD / "fields.json", specs / "wireframe-fields.json")
    shutil.copy(GOLD / "generate.json", specs / "generate.json")
    shutil.copytree(KIT / "design" / "templates", where / "design" / "templates")
    shutil.copytree(KIT / "design" / "themes", where / "design" / "themes")
    shutil.copy(KIT / "tools" / "tests" / "sample" / "tokens.json", where / "design" / "tokens.json")
    (specs / "project.json").write_text(json.dumps({"dataClass": "public", "houseRules": {"no-side-nav": rule}}), encoding="utf-8")
    return where


class StandIn(RL.Desk):
    """The golden build's picture from the real Desktop, as page-exact or as the visible canvas."""

    def __init__(self, how="page", picture=None, fail=None):
        self.how, self.picture, self.fail, self.shown, self.shots = how, picture or GOLD / "desktop.png", fail, 0, 0

    def ready(self, root):
        return None

    def show(self, root, report):
        self.shown += 1
        if self.fail:
            raise self.fail

    def shoot(self, root, report, page, out):
        self.shots += 1
        shutil.copy(self.picture, out)
        return self.how

    def wait(self, seconds):
        pass


@unittest.skipUnless(BROWSER, "no browser to draw the wireframe")
class Golden(unittest.TestCase):
    """One golden project, built once; each test works on a copy of it."""
    @classmethod
    def setUpClass(cls):
        cls.base = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-"))
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.p = project(cls.base / "p")
        cls.layout, cls.spec, cls.said = WL.from_file(cls.p / "Reference" / "wireframe.html", cls.p, source=cls.p / "model.tmdl")
        cls.desk = StandIn()
        cls.res = SR.run(str(cls.p / "model.tmdl"), str(cls.p), name="Subscription Health", layout=str(cls.p / "design/specs/layout.json"),
                         approve=lambda r, o: True, today=TODAY, out=quiet, open_desktop=False, review_desk=cls.desk)
        cls.rep = cls.p / "Subscription Health.Report"
        cls.ref = cls.p / "design/specs/wireframe/wireframe.reference.png"

    def copy(self):
        t = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-c-"))
        self.addCleanup(shutil.rmtree, t, True)
        shutil.copytree(self.p, t / "p")
        return t / "p"

    def by(self, kind, spec=None):
        return [e for e in (spec or self.spec)["elements"] if e["kind"] == kind]

    def vs(self, kind, layout=None):
        keys = {e["key"] for e in self.by(kind)}
        return [v for v in (layout or self.layout)["visuals"] if v.get("wire") in keys]

    def rebuilder(self, p):
        def again():
            with contextlib.redirect_stdout(io.StringIO()):
                B.build(str(p / self.rep.name), str(p / "design/specs/layout.json"), root=p, quiet=True)
        return again

    def loop(self, p, desk=None, **kw):
        self.rebuilder(p)()
        return RL.run(p, p / self.rep.name, p / "design/specs/layout.json", self.rebuilder(p), desk=desk or StandIn(), **kw)


class PartA(Golden):
    def test_a1_every_part_is_read(self):
        n = {k: len(self.by(k)) for k in ("kpi", "chart", "table", "matrix", "chips", "pills", "range", "dropdown", "hidden")}
        self.assertEqual(n, {"kpi": 3, "chart": 3, "table": 3, "matrix": 1, "chips": 1, "pills": 1, "range": 1, "dropdown": 6, "hidden": 1})
        self.assertEqual({e["chart"] for e in self.by("chart")}, {"column"}, "columns, not a line")
        self.assertEqual(self.spec["mode"], "rendered")
        self.assertTrue(self.ref.is_file(), "the reference picture")

    def test_a1_static_fallback(self):
        sys.path.insert(0, str(KIT / "design" / "scripts"))
        import edge_page
        f = self.p / "Reference/wireframe.html"
        with mock.patch.object(WR, "can_render", return_value=(False, "there is no browser on this computer")):
            drawn = WR.read(f, side_nav=False)               # its panels are drawn by its script: said, never guessed
            self.assertRegex(" ".join(WR.lines(drawn)), r"\d+ part\(s\) of the wireframe are drawn by its script")
            plain = self.base / "plain.html"                 # the same page as plain HTML and CSS
            plain.write_text(re.sub(r"(?is)<script.*?</script>", "", edge_page.dom(f.read_text(encoding="utf-8"))), encoding="utf-8")
            s = WR.read(plain, side_nav=False)
        self.assertEqual({e["chart"] for e in self.by("chart", s)}, {"column"})
        self.assertNotEqual(s["mode"], "rendered")
        text = " ".join(WR.lines(s)).lower()
        self.assertIn("no browser", text)
        self.assertRegex(text, "less (exact|precise)|lower precision|approximate|estimate")
        for k, n in {"kpi": 3, "chart": 3, "table": 3, "matrix": 1, "pills": 1, "hidden": 1}.items():
            self.assertEqual(len(self.by(k, s)), n, k)

    def test_a2_colours_and_cards(self):
        kp = self.vs("kpi")
        self.assertEqual(len(kp), 3)
        fills = {json.dumps(v.get("cardStyle"), sort_keys=True) for v in kp}
        self.assertEqual(len(fills), 3, "each card its own accent")
        self.assertIn("delta-benchmark", json.dumps(kp[0]))
        res = FD.compare(self.spec, load(self.p / "design/specs/layout.json"), self.rep)
        for q in res["parts"]:
            if q["kind"] in ("panel", "band", "chart", "kpi", "matrix"):
                self.assertEqual(q["checks"].get("colours", 1), 1, q["why"])

    def test_a3_hidden_panel(self):
        have = {v["wire"]: v for v in FD.built(self.rep)[0].values() if v.get("wire")} if False else FD.built(self.rep)[0]
        ids = {v["id"] for v in self.layout["visuals"] if v.get("hidden")}
        self.assertTrue(ids)
        self.assertTrue(all(have[i]["hidden"] for i in ids))
        marks = [load(f) for f in (self.rep / "definition/bookmarks").glob("*.bookmark.json")]
        self.assertGreaterEqual(len(marks), 2, "one opens it, one closes it")
        text = "".join(f.read_text(encoding="utf-8") for f in (self.rep / "definition/pages").glob("*/visuals/*/visual.json"))
        used = [m["name"] for m in marks if m["name"] in text]
        self.assertGreaterEqual(len(used), 2, "a button for each")

    def test_a4_page_size(self):
        page = FD.built(self.rep)[1]
        self.assertEqual((page["width"], page["height"]), (1920, 1286))
        self.assertTrue(all(v["y"] + v["h"] <= page["height"] for v in self.layout["visuals"]), "nothing is cut off")

    def test_a5_no_side_navigation(self):
        self.assertFalse(self.by("rail"))
        self.assertTrue(any("no side navigation" in x and "removed" in x for x in HR.apply(self.layout, self.p)[1]))
        self.assertFalse(HR.known()["no-side-nav"]["on"], "off in the core")
        off = WR.read(self.p / "Reference/wireframe.html", side_nav=True)
        self.assertEqual(len(self.by("rail", off)), 1, "the rule off: the bar stays")

    def test_a5_an_agents_rail_goes_too(self):
        lay = copy.deepcopy(self.layout)
        lay["visuals"].append({"id": "P1-V90", "page": "P1", "type": "shape", "name": "rail", "x": 0, "y": 0, "w": 200, "h": 1286, "bindings": {}})
        out, said = HR.apply(lay, self.p)
        self.assertNotIn("P1-V90", [v["id"] for v in out["visuals"]])
        self.assertIn("P1-V90", [v["id"] for v in lay["visuals"]], "the plan itself isn't changed")

    def test_a5_a_layer_turns_it_on(self):
        with mock.patch.object(LY, "policy", lambda k, *a: {"no-side-nav": True} if k == "houseRules" else None):
            self.assertEqual(HR.on(self.base), {"no-side-nav"})
        self.assertEqual(HR.on(self.base), set())

    def test_a6_no_raw_names(self):
        for q in load(self.p / "design/reviews/fidelity.json")["parts"]:
            self.assertNotIn("raw names", q["why"].get("words", ""), q["name"])
        head = [b.get("displayName") for v in self.vs("table") for b in v["bindings"]["Values"]]
        self.assertIn("Renewal rate", head)

    def test_a7_dropdown_height(self):
        d = [v for v in self.vs("dropdown") if v["type"] == "slicer"]
        self.assertEqual(len(d), 6)
        self.assertTrue(all(v["h"] >= 76 for v in d))

    def test_a8_any_name_builds(self):
        p = self.copy()
        lay = load(p / "design/specs/layout.json")
        lay["visuals"][0]["name"] = "Title with spaces, (and) signs / é"
        (p / "design/specs/layout.json").write_text(json.dumps(lay), encoding="utf-8")
        self.rebuilder(p)()
        for f in (p / self.rep.name / "definition/pages").glob("*/visuals/*"):
            self.assertRegex(f.name, r"^[A-Za-z0-9_-]+$")

    def test_a9_leftovers(self):
        p = self.copy()
        self.rebuilder(p)()
        rep, lf = p / self.rep.name, p / "design/specs/layout.json"
        pages = rep / "definition/pages"
        own = next(f for f in pages.glob("*/visuals/*") if f.name.startswith(self.vs("chips")[0]["id"]))
        hand = own.parent / "my-own-visual"                     # made in Desktop: no ID
        shutil.copytree(own, hand)
        d = load(hand / "visual.json")
        d["name"] = hand.name
        (hand / "visual.json").write_text(json.dumps(d), encoding="utf-8")
        lay = load(lf)
        gone = [v["id"] for v in lay["visuals"] if v["id"] == self.vs("chips")[0]["id"] or v.get("hidden")]
        lay["visuals"] = [v for v in lay["visuals"] if v["id"] not in gone]
        lay["pages"]["P1"].pop("bookmarks")
        for v in lay["visuals"]:
            v.pop("action", None)
        lf.write_text(json.dumps(lay), encoding="utf-8")
        self.rebuilder(p)()
        self.assertFalse(own.exists(), "the kit's own leftover is cleared")
        self.assertTrue(hand.exists(), "a visual the person made stays")
        self.assertFalse(list((rep / "definition/bookmarks").glob("*.bookmark.json")), "its bookmarks go too")

    def test_a9_changed_by_hand_is_kept(self):
        p = self.copy()
        self.rebuilder(p)()
        rep, lf, vid = p / self.rep.name, p / "design/specs/layout.json", self.vs("chips")[0]["id"]
        f = next(x for x in (rep / "definition/pages").glob("*/visuals/*/visual.json") if x.parent.name.startswith(vid))
        d = load(f)
        d["position"]["x"] += 5
        f.write_text(json.dumps(d), encoding="utf-8")
        lay = load(lf)
        lay["visuals"] = [v for v in lay["visuals"] if v["id"] != vid]
        lf.write_text(json.dumps(lay), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            B.build(str(rep), str(lf), root=p)
        self.assertTrue(f.exists(), "changed by someone: never deleted")
        self.assertIn(vid, out.getvalue(), "and said")


class PartB(Golden):
    def test_b1_synth_run_runs_the_loop(self):
        r = self.res["review"]
        self.assertGreaterEqual(r["fidelity"], 90)
        self.assertGreaterEqual(r["polish"], 7)
        self.assertEqual(self.desk.shown, r["rounds"])
        self.assertIn("review", [s for s, _, _ in self.res["stages"]])

    def test_b1_every_build_command_runs_it(self):
        p = self.copy()
        out, here = io.StringIO(), os.getcwd()
        try:
            os.chdir(p)
            with contextlib.redirect_stdout(out):
                code = cli.main(["build", self.rep.name, "design/specs/layout.json"])
        finally:
            os.chdir(here)
        self.assertIn(code, (0, None))
        text = out.getvalue()
        for _, name in RL.STEPS:
            self.assertRegex(text, rf"(?m)^  {re.escape(name)}: ", name)
        self.assertIn("a test run never opens Desktop", text, "why there is no picture")

    def test_b1_it_repairs_a_wrong_build(self):
        p = self.copy()
        lf = p / "design/specs/layout.json"
        lay = load(lf)
        chart, kpi, pills = self.vs("chart")[0]["id"], self.vs("kpi")[0]["id"], self.vs("pills")[0]["id"]
        for v in lay["visuals"]:
            if v["id"] == chart:
                v.update(type="clusteredBarChart", id="P1-V80")
            elif v["id"] == kpi:
                v.update(x=v["x"] + 200)
        lay["visuals"] = [v for v in lay["visuals"] if v["id"] != pills]
        lay.setdefault("retired", []).extend([pills, chart])
        lay["pages"]["P1"].pop("interactions", None)
        lf.write_text(json.dumps(lay), encoding="utf-8")
        r = self.loop(p)
        self.assertGreater(r["rounds"], 1)
        now = {v["id"]: v for v in load(lf)["visuals"]}
        wire = self.vs("chart")[0]["wire"]
        self.assertEqual([v["type"] for v in now.values() if v.get("wire") == wire], ["clusteredColumnChart"])
        self.assertNotIn("P1-V80", now, "a new type takes a new ID")
        self.assertFalse(list((p / self.rep.name / "definition/pages").glob("*/visuals/P1-V80_*")))
        self.assertEqual(now[kpi]["x"], self.vs("kpi")[0]["x"])
        back = [v["id"] for v in now.values() if v.get("wire") == self.vs("pills")[0]["wire"]]
        self.assertTrue(back, "the missing part is added")
        self.assertNotIn(pills, back, "with a new ID: a retired one is never used again")
        self.assertGreaterEqual(r["fidelity"], 90)
        self.assertTrue((lf.parent / "layout.before-fixes.json").is_file())

    def test_b1_a_page_drawn_by_hand_is_brought_to_the_wireframe(self):
        """An agent's own layout, with no link to the wireframe in the Reference folder and half of it missing."""
        p = self.copy()
        lf = p / "design/specs/layout.json"
        lay = load(lf)
        for k in ("wireframe", "houseRules", "wireNotes", "theme"):
            lay.pop(k, None)
        keep = []
        for v in lay["visuals"]:
            v.pop("wire", None)
            v.pop("cardStyle", None)
            if not (v.get("hidden") or v.get("action") or v["type"] == "shape" or v["type"] == "cardVisual" and not v.get("bindings")):
                keep.append({**v, "props": {}})
        lay.update(visuals=keep, pages={"P1": {"displayName": "Subscription health", "width": 1920, "height": 1080}})
        lf.write_text(json.dumps(lay), encoding="utf-8")
        shutil.rmtree(p / self.rep.name)
        for f in ("visual-map.json", "built-files.json"):
            (lf.parent / f).unlink(missing_ok=True)
        r = self.loop(p, RL.NoDesk("not in this test"))
        self.assertGreaterEqual(r["fidelity"], 90, r["lines"])
        self.assertEqual(r["errors"], 0)
        now = load(lf)
        self.assertEqual(now["pages"]["P1"]["height"], 1286)
        self.assertEqual(len(now["pages"]["P1"]["bookmarks"]), 2, "the hidden panel opens and closes")
        self.assertIn("theme", now)

    def test_b1_at_most_five_rounds(self):
        p = self.copy()
        seen = []

        def never(root, layout, res, spec, tried, most=None):
            seen.append(1)
            layout["_n"] = len(seen)
            return [f"change {len(seen)}"]
        low = {"percent": 10}
        real = FD.compare

        def rising(*a, **k):
            r = real(*a, **k)
            low["percent"] += 1
            return {**r, "percent": low["percent"]}
        with mock.patch.object(RL, "fix", never), mock.patch.object(FD, "compare", rising):
            r = self.loop(p)
        self.assertEqual(r["rounds"], 5)

    def test_b1_a_worse_fix_is_taken_back(self):
        p = self.copy()
        self.rebuilder(p)()
        lf = p / "design/specs/layout.json"
        before = load(lf)

        def bad(root, layout, res, spec, tried, most=None):
            for v in layout["visuals"]:
                v.update(x=v["x"] / 2, snap=False)
            return ["squeezed the page"]
        with mock.patch.object(RL, "fix", bad), mock.patch.object(FD, "TARGET", 99.9):
            r = self.loop(p)
        self.assertEqual(load(lf), before)
        self.assertEqual(r["fixes"], [])
        self.assertIn("taken back", r["steps"]["fix"][1])

    def test_b1_a_fix_the_build_refuses_is_taken_back(self):
        p = self.copy()
        before = load(p / "design/specs/layout.json")

        def broken(root, layout, res, spec, tried, most=None):
            layout["visuals"][0]["type"] = "noSuchVisual"
            return ["a type that doesn't exist"]
        with mock.patch.object(RL, "fix", broken), mock.patch.object(FD, "TARGET", 99.9):
            r = self.loop(p)
        self.assertEqual(load(p / "design/specs/layout.json"), before)
        self.assertIn("taken back", r["steps"]["fix"][1])

    def test_b1_unsaved_changes_stop_it(self):
        p = self.copy()
        r = self.loop(p, StandIn(fail=RL.DeskStop("Desktop has changes I didn't make", close=True)))
        self.assertEqual(r["stop"], "Close Desktop without saving, then type continue.")
        self.assertEqual(r["lines"][-1], r["stop"])
        self.assertIn("changes I didn't make", r["steps"]["picture"][1])
        self.assertIsNotNone(r["fidelity"], "still compared, from the files")
        self.assertEqual(load(p / RL.STATE)["waiting"], r["stop"])
        from pbikit import selfhelp as SH
        self.assertIn("pbik review", "\n".join(SH.continue_lines(p)))

    def test_b1_a_dirty_desktop_is_never_reloaded_by_force(self):
        def dirty(*a, **k):
            print("pbik: Desktop has unsaved changes", file=sys.stderr)
            sys.exit(D.DIRTY)
        with self.assertRaises(RL.DeskStop) as e:
            RL.Desk()._quiet(dirty)
        self.assertTrue(e.exception.close)
        self.assertNotIn("force", pathlib.Path(RL.__file__).read_text(encoding="utf-8").lower())

    def test_b1_someone_elses_window(self):
        with mock.patch.object(D, "desktop_pids", return_value=[4242]), self.assertRaises(RL.DeskStop) as e:
            RL.Desk().show(self.copy(), self.rep)
        self.assertTrue(e.exception.close)

    def test_b1_restricted_after_go_live(self):
        from pbikit import dataclass_ as DC
        with mock.patch.object(DC, "guard", return_value="the report is on real data: the bridge is off"):
            self.assertIn("bridge is off", RL.Desk().ready(self.p))

    def canvas(self):
        """The golden picture inside a Desktop window: grey around it, a Filters strip at the right."""
        import base64
        out = self.base / "canvas.png"
        u = base64.b64encode((GOLD / "desktop.png").read_bytes()).decode()
        FD.edge().picture("<body style='margin:0;background:#E6E6E6;overflow:hidden'><img style='position:absolute;left:150px;top:24px;width:1600px' "
                          f"src='data:image/png;base64,{u}'><div style='position:absolute;right:0;top:0;width:40px;height:1140px;background:#fff'>"
                          "<p style='transform:rotate(90deg);font:14px Segoe UI'>Filters</p></div>", out, 1960, 1140)
        return out

    def test_b2_visible_canvas(self):
        p = self.copy()
        r = self.loop(p, StandIn("canvas", self.canvas()))
        self.assertIs(r["pictures"], True, "the check ran on the picture")
        self.assertGreaterEqual(r["fidelity"], 90)
        self.assertIn("no page-exact picture", r["steps"]["picture"][1])

    def test_b2_capture_falls_back(self):
        calls = []
        with mock.patch.object(D, "_call", return_value=(1, "", "Unknown method report.snapshot.capture/v2")), \
                mock.patch.object(D, "find_bridge", return_value=pathlib.Path(__file__)), \
                mock.patch.object(D, "run", lambda *a, **k: calls.append(a) or ""):
            self.assertTrue(D.NO_PAGE_EXACT.search("Unknown method report.snapshot.capture/v2"))
            how = D.capture("abc", self.base / "x.png", "0,0,1920,1080")
        self.assertEqual(how, "canvas")
        self.assertNotIn("-Region", calls[0])

    def test_b3_the_layout_it_scored(self):
        p = self.copy()
        other = p / "design/specs/second.json"
        shutil.copy(p / "design/specs/layout.json", other)
        (p / "design/specs/layout.json").write_text(json.dumps({"pages": {}, "visuals": []}), encoding="utf-8")
        r = RL.run(p, p / self.rep.name, other, quiet, desk=StandIn())
        self.assertEqual(r["layout"], "design/specs/second.json")
        self.assertTrue(any("design/specs/second.json" in x for x in r["lines"]))
        self.assertIn("second.json", "".join(f.read_text(encoding="utf-8") for f in (p / RL.REVIEW).glob("*.md")))
        self.assertGreaterEqual(r["polish"], 7)

    def test_b3_score_never_reads_another_layout(self):
        got = []

        class F:
            errors, warnings = [], []

        def v(rep, layout=None, use_a11y=True):
            got.append(load(layout))
            return F()
        lay = copy.deepcopy(self.layout)
        lay["visuals"] = lay["visuals"][:3]
        SC.compute(str(self.rep), lay, validate_fn=v)
        self.assertEqual(len(got[0]["visuals"]), 3)

    def test_b4_finds_what_is_wrong(self):
        lay = load(self.p / "design/specs/layout.json")
        white = self.base / "white.png"
        FD.edge().picture("<body style='margin:0;background:#F4F6FA'>", white, 1920, 1286)
        res = FD.compare(self.spec, lay, self.rep, self.ref, white)
        empty = {d["kind"] for d in res["differences"] if d["check"] == "filled"}
        self.assertTrue({"kpi", "chart", "table", "matrix"} <= empty, "visuals that draw nothing are found")
        self.assertLess(res["percent"], 90)
        gone, p = self.vs("matrix")[0]["id"], self.copy()
        shutil.rmtree(next((p / self.rep.name / "definition/pages").glob(f"*/visuals/{gone}_*")))
        res = FD.compare(self.spec, lay, p / self.rep.name)
        self.assertIn(("matrix", "missing"), [(d["kind"], d["check"]) for d in res["differences"]])

    def test_b4_side_by_side(self):
        self.assertTrue((self.p / "design/reviews/wireframe-and-build.png").is_file())
        inside = pathlib.Path(self.res["review"]["picture"])
        self.assertFalse(inside.is_absolute(), "in the project only")

    def test_b5_no_step_left_out(self):
        names = [n for _, n in RL.STEPS]
        for lines in (self.res["review"]["lines"], RL.stopped("no model"), self.loop(self.copy(), RL.NoDesk("Desktop isn't here"))["lines"]):
            for n in names:
                self.assertEqual(sum(1 for x in lines if x.startswith(f"  {n}: ")), 1, n)
            for x in lines[1:len(names) + 1]:
                if "skipped" in x:
                    self.assertRegex(x, r"skipped \(.{5,}\)", "with a reason")
        text = "\n".join(self.res["review"]["lines"])
        for want in ("Rounds used:", "Like the wireframe:", "Polish:"):
            self.assertIn(want, text)


    def test_b5_a_fault_in_the_check_is_said(self):
        p = self.copy()
        with mock.patch.object(SC, "compute", side_effect=KeyError("x")):
            r = self.loop(p)
        self.assertIn("not fully checked", r["lines"][-1])
        self.assertEqual(sum(1 for x in r["lines"] if "skipped (not reached)" in x), 2, "the score and the fixes")


class NoWireframe(unittest.TestCase):
    def test_a_plan_is_left_as_it_is(self):
        """Without a wireframe a fix that gains nothing is taken back: the plan is the person's."""
        out = RL.find_wireframe(pathlib.Path(tempfile.gettempdir()) / "pbik-not-there", {})
        self.assertIsNone(out[0])
        self.assertIn("no HTML wireframe", out[1])

    def test_steps_start_as_not_reached(self):
        self.assertTrue(all("not reached" in x for x in RL.Steps().lines()))


class PartC(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-d-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def model(self, layout, g=None, measures=()):
        s = Script()
        s.table("Dates", [("Date", "dateTime", ["isKey"]), ("Year", "int64", []), ("Month", "string", [])])
        s.table("Team", [("Team Key", "int64", []), ("Team Name", "string", [])])
        s.table("Island", [("Colour", "string", [])])
        s.table("Shots", [("Date", "dateTime", []), ("Team Key", "int64", []), ("X", "double", []), ("Made", "int64", []), ("Kind", "string", []), ("Amount", "double", [])],
                [("Shots Taken", "COUNTROWS ( Shots )"), ("Total Amount", "SUM ( Shots[Amount] )"),
                 ("Long Shots", 'CALCULATE ( COUNTROWS ( Shots ), Shots[Kind] = "Long" )'), *measures])
        s.rel("Shots", "Date", "Dates", "Date")
        s.rel("Shots", "Team Key", "Team", "Team Key")
        (self.tmp / "m.tmdl").write_text(s.text(), encoding="utf-8")
        (self.tmp / "design/specs").mkdir(parents=True, exist_ok=True)
        if g:
            (self.tmp / "design/specs/generate.json").write_text(json.dumps(g), encoding="utf-8")
        lf = self.tmp / "design/specs/layout.json"
        lf.write_text(json.dumps(layout), encoding="utf-8")
        return SR.run(str(self.tmp / "m.tmdl"), str(self.tmp), name="Shots", layout=str(lf), approve=lambda r, o: True, today=TODAY,
                      out=quiet, open_desktop=False)

    def rows(self, res):
        return res["vals"] if "vals" in res else None

    def test_c1_one_default(self):
        want = SV.default_range(TODAY)
        self.assertEqual([x[:4] for x in want], ["2021" if want[1][:4] == "2025" else want[0][:4], want[1][:4]])
        c = {"tables": {}}
        self.assertEqual([x[:4] for x in SP.default_range(c, TODAY)], [x[:4] for x in want], "both routes, one default")

    def test_c1_the_projects_own_settings_win(self):
        lay = _layout([("tableEx", {"Values": ["[Shots Taken]"]})])
        lay["visuals"][0]["container"] = {"title": {"text": "2019 to 2024"}}
        c = {"tables": {}}
        self.assertEqual(SF.date_range(c, {"years": 2}, lay, TODAY)[0], ["2025-01-01", "2026-12-31"])
        self.assertEqual(SF.date_range(c, {}, lay, TODAY)[0], ["2019-01-01", "2024-12-31"], "else the years the report shows")

    def test_c2_c3_c5_values(self):
        r = random.Random(1)
        vals = SF.labelled(["Long", "Short"], 400, r)
        self.assertEqual(set(vals), {"Long", "Short", "Other"})
        self.assertFalse([v for v in vals if re.match(r"Value \d", v)])
        n = sorted(vals.count(x) for x in set(vals))
        self.assertGreater(n[-1], 1.3 * n[0], "uneven")
        keys = SF.skewed(list(range(20)), 2000, r)
        n = sorted(keys.count(k) for k in range(20))
        self.assertGreater(n[-1], 3 * n[0])
        self.assertGreaterEqual(n[0], 3, "every key has rows")

    def test_c2_filters_and_picks_exist(self):
        lay = _layout([("tableEx", {"Values": ["Team[Team Name]", "[Shots Taken]"]}), ("slicer", {"Values": ["Dates[Year]"]})])
        lay["visuals"][0]["filters"] = [{"field": "Team[Team Name]", "values": ["Harbour"]}]
        lay["visuals"][1]["selection"] = {"field": "Dates[Year]", "values": [2023]}
        need = SF.needed({"tables": {"Team": {"columns": {"Team Name": {"type": "string"}}, "source": "query"},
                                     "Dates": {"columns": {"Year": {"type": "int64"}}, "source": "query"}}}, {}, lay)
        self.assertEqual(need, {("Team", "Team Name"): ["Harbour"], ("Dates", "Year"): [2023]})
        said = SF.missing(need, {"Team": {"Team Name": ["North"]}, "Dates": {"Year": [2023]}},
                          {"tables": {"Team": {"columns": {"Team Name": {}}, "source": "enterData"}, "Dates": {"columns": {"Year": {}}}}})
        self.assertEqual(len(said), 1)
        self.assertIn("typed into the model", said[0])

    def test_c4_declared_ranges(self):
        r = random.Random(2)
        x = SF.in_range({"min": 0, "max": 50}, "double", 500, r)
        self.assertTrue(min(x) == 0 and max(x) == 50)
        self.assertEqual(set(SF.in_range({"values": [0, 1]}, "int64", 100, r)), {0, 1})
        ids = SF.in_range({"unique": True}, "int64", 100, r)
        self.assertEqual(len(set(ids)), 100)
        self.assertNotRegex(pathlib.Path(SF.__file__).read_text(encoding="utf-8"), r"court|\bshot", "never by a name")
        c = {"tables": {"Shots": {"columns": {"X": {"type": "double"}}}}}
        got, said = SF.expected(c, {"visuals": [{"id": "P1-V01", "expect": {"Shots[X]": [0, 50], "Shots[Nope]": {"min": 0, "max": 1}}}]})
        self.assertEqual(got, {("Shots", "X"): {"min": 0, "max": 50}})
        self.assertEqual(len(said), 1)

    def test_c_whole_run(self):
        lay = _layout([("slicer", {"Values": ["Island[Colour]"]}), ("slicer", {"Values": [{"field": "Team[Team Name]", "displayName": "Team"}]}),
                       ("tableEx", {"Values": ["Team[Team Name]", "[Shots Taken]"]}), ("tableEx", {"Values": ["Island[Colour]", "[Total Amount]"]})])
        lay["visuals"][2]["expect"] = {"Shots[X]": {"min": 0, "max": 50}}
        res = self.model(lay, {"seed": 3, "years": [2022, 2024]})
        text = "\n".join(map(str, res["lines"]))
        self.assertFalse(res.get("stopped"), (res.get("stopped"), res.get("problems")))
        self.assertIn("Made-up years: 2022 to 2024 (the project's own settings)", text)
        kinds = {(w["kind"], w["visual"]) for w in res["bindings"]}
        self.assertIn(("every row the same", "P1-V04"), kinds)
        self.assertIn(("slicer with no path", "P1-V03"), kinds)
        self.assertNotIn(("measure no slicer changes", "P1-V03"), kinds)
        self.assertIn("Show it in Desktop: skipped", text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
