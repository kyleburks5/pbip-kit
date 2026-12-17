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

from pbikit import build as B, cli, deskgate as DG, desktop as D, fidelity as FD, houserules as HR, layers as LY, reviewloop as RL  # noqa: E402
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
        self.addCleanup(self.clear, t)
        with DG.paused():                                # the test's own copy: the window of the case before may still "not answer"
            shutil.copytree(self.p, t / "p")
        return t / "p"

    @staticmethod
    def clear(t):
        with DG.paused():                                # the test's own copy, whatever its made-up window holds
            shutil.rmtree(t, True)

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

    def test_b1_a_page_of_its_own_is_left_alone(self):
        """/smoke's page in a project with a wireframe: `"wireframe": false` keeps the loop from drawing it there."""
        p = self.copy()
        lf = p / "design/specs/smoke-layout.json"
        lay = {"wireframe": False, "pages": {"P0": {"displayName": "_smoke"}},
               "visuals": [{"id": "P0-V01", "name": "smoke-card", "page": "P0", "type": "cardVisual", "x": 32, "y": 32, "w": 300, "h": 160,
                            "bindings": {"Data": ["[Renewal Rate]"]}}]}
        lf.write_text(json.dumps(lay), encoding="utf-8")
        here = os.getcwd()
        try:
            os.chdir(p)
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(["build", self.rep.name, str(lf), "--map", "design/specs/smoke-visual-map.json"])
        finally:
            os.chdir(here)
        self.assertEqual(code or 0, 0, out.getvalue())
        self.assertIn("this page isn't made from a wireframe", out.getvalue())
        self.assertEqual([v["id"] for v in load(lf)["visuals"]], ["P0-V01"])
        self.assertIn('"wireframe": False', (KIT / "design/scripts/smoke.py").read_text(encoding="utf-8"))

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
        self.assertEqual(r["stop"], D.UNSAVED)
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
        theirs = json.dumps({"currentFilePath": "C:/Other/Theirs.pbip", "hasUnsavedChanges": True})
        with mock.patch.object(D, "desktop_pids", return_value=[4242]), self.assertRaises(RL.DeskStop) as e, \
                mock.patch.object(D, "run", lambda *a, **k: theirs):
            RL.Desk().show(self.copy(), self.rep)
        self.assertTrue(e.exception.close)
        self.assertEqual(e.exception.say, D.OTHER, "never told to throw away what is in it")

    def test_b1_restricted_after_go_live(self):
        """The real guard, through the whole loop: nothing is asked of Desktop once restricted data is live."""
        from pbikit import dataclass_ as DC
        p = self.copy()
        (p / "design/specs/project.json").write_text(json.dumps({"dataClass": "restricted", "houseRules": {"no-side-nav": True}}), encoding="utf-8")
        calls = []
        touch = lambda what, gives=None: (lambda *a, **k: calls.append(what) or gives)   # noqa: E731
        with mock.patch.object(DC, "under_test", return_value=False), mock.patch.object(D, "desktop_pids", touch("pids", [4242])), \
                mock.patch.object(D, "run", touch("run", "{}")), mock.patch.object(D, "_call", touch("call", (1, "", ""))), \
                mock.patch.object(D, "start_desktop", touch("start")), mock.patch.object(D, "stop_window", touch("stop")):
            self.assertIsNone(RL.Desk().ready(p), "on made-up data it may look")
            self.assertIn("pids", calls)
            (p / ".pbik/bind").mkdir(parents=True, exist_ok=True)
            (p / ".pbik/bind/state.json").write_text(json.dumps({"mode": "live", "model": "M"}), encoding="utf-8")
            calls.clear()
            r = self.loop(p, RL.Desk())
        self.assertEqual(set(calls) - {"pids"}, set(), "no window read, opened, reloaded, pictured or closed")
        for k in ("desktop", "picture"):
            self.assertEqual(r["steps"][k][0], "skipped")
            self.assertIn("locked", r["steps"][k][1])
        self.assertIsNotNone(r["fidelity"], "compared from the files")

    # ---- only a real gain is kept
    def scored(self, p, series, desk=None, fix=None, rebuild=None):
        """The loop on a project whose rounds score `series`: [(likeness, polish), ...], with a fix that always finds something."""
        real, seen, at = FD.compare, [], {"n": -1}

        class Pol(dict):
            t = 0

        def compare(*a, **k):
            at["n"] += 1
            return {**real(*a, **k), "percent": series[min(at["n"], len(series) - 1)][0]}

        def compute(*a, **k):
            q = Pol(real_compute(*a, **k))
            q.t = series[min(at["n"], len(series) - 1)][1]
            return q
        real_compute = SC.compute

        def one(root, layout, res, spec, tried, most=None):
            seen.append(1)
            if len(seen) > 1 and fix != "again":
                return []
            layout["visuals"][0]["x"] += 1
            return [f"change {len(seen)}"]
        self.rebuilder(p)()
        with mock.patch.object(FD, "compare", compare), mock.patch.object(SC, "compute", compute), mock.patch.object(RL, "fix", one), \
                mock.patch.object(RL, "polish_fix", lambda *a: []), mock.patch.object(SC, "total", lambda q: getattr(q, "t", 0)):
            return RL.run(p, p / self.rep.name, p / "design/specs/layout.json", rebuild or self.rebuilder(p), desk=desk or StandIn())

    def state(self, p):
        return (p / "design/specs/layout.json").read_bytes(), D.files_hash(p / self.rep.name)

    def test_b1_only_a_real_gain_is_kept(self):
        for name, was, now, kept in (("no gain at all", (80, 6), (80, 6), False),
                                     ("+0.1% for polish 9 to 3", (80, 9), (80.1, 3), False),
                                     ("+5% for one polish point", (80, 9), (85, 8), False),
                                     ("polish up, likeness down", (80, 6), (79.9, 9), False),
                                     ("under the noise", (80, 6), (80.4, 6), False),
                                     ("likeness up, polish held", (80, 6), (80.5, 6), True),
                                     ("polish up, likeness held", (80, 6), (80, 7), True)):
            with self.subTest(name):
                p = self.copy()
                self.rebuilder(p)()
                before = self.state(p)
                r = self.scored(p, [was, now, was if not kept else now])
                self.assertEqual(r["fixes"], ["change 1"] if kept else [])
                self.assertEqual(r["undone"], [] if kept else ["change 1"])
                self.assertEqual(self.state(p) == before, not kept, "the layout and the report")
                self.assertEqual((r["fidelity"], r["polish"]), now if kept else was)
                text = "\n".join(r["lines"])
                if kept:
                    self.assertIn("Fixed: change 1", text)
                else:
                    self.assertIn("Taken back (it didn't make the report better): change 1", text)
                    self.assertFalse((p / "design/specs/layout.before-fixes.json").exists())

    def test_b1_files_never_outvote_a_picture(self):
        self.assertFalse(RL.better((99, 9, False), (80, 6, True)), "seen in a picture, then only in the files: no proof of a gain")
        self.assertTrue(RL.better((80.5, 6, True), (80, 6, True)))

    def test_b1_a_crash_after_a_fix_takes_it_back(self):
        p = self.copy()
        self.rebuilder(p)()
        before = self.state(p)
        real, n = SC.compute, []

        def breaks(*a, **k):
            n.append(1)
            if len(n) == 2:
                raise KeyError("x")
            return real(*a, **k)

        def one(root, layout, res, spec, tried, most=None):
            layout["visuals"][0]["x"] += 40
            return ["moved the title"]
        with mock.patch.object(SC, "compute", breaks), mock.patch.object(RL, "fix", one), mock.patch.object(FD, "TARGET", 99.9):
            r = self.loop(p)
        self.assertEqual(len(n), 2)
        self.assertEqual(self.state(p), before)
        self.assertEqual((r["fixes"], r["undone"]), ([], ["moved the title"]))
        self.assertIn("  Taken back: moved the title", r["lines"])
        self.assertIn("taken back", r["steps"]["fix"][1])
        self.assertIn("not fully checked", r["lines"][-1])

    def test_b1_a_crash_later_still_names_the_fix_that_was_kept(self):
        p = self.copy()
        real, n = RL.Tries.start, []

        def start(self_, done, layout):
            real(self_, done, layout)
            n.append(1)
            if len(n) == 2:
                raise_at.append(1)
        raise_at = []
        show = StandIn()
        show.show = lambda *a: (_ for _ in ()).throw(KeyError("y")) if raise_at else None
        with mock.patch.object(RL.Tries, "start", start):
            r = self.scored(p, [(70, 5), (75, 5), (80, 5)], desk=show, fix="again")
        self.assertEqual((r["fixes"], r["undone"]), (["change 1"], ["change 2"]))
        self.assertIn("  Fixed: change 1", r["lines"])

    def test_b1_a_small_step_that_gains_nothing_is_tried_bigger(self):
        """A table still cut off: one step less padding may gain nothing. It is taken back, then two steps at once."""
        v = {"id": "P1-V01", "props": {"grid.rowPadding": 4, "values.fontSize": 12}}
        d = {"check": "whole", "reason": None, "key": "k", "ids": ["P1-V01"], "what": "", "name": ""}
        for steps, want in (((), 3), ((("steps", 1),), 2), ((("steps", 1), ("steps", 2)), 1)):
            lay = {"visuals": [copy.deepcopy(v)]}
            RL.fix(self.p, lay, {"differences": [d], "parts": []}, {}, set(steps))
            self.assertEqual(lay["visuals"][0]["props"]["grid.rowPadding"], want)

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


REAL_SLEEP = D.time.sleep


class Window:
    """A simulated Power BI Desktop: one window, its unsaved mark, and who made it. Nothing real is started."""

    def __init__(self, test, root, opens_clean=True, reload_marks=False, saving_helps=True, exact=True):
        self.root, self.opens_clean, self.reload_marks = pathlib.Path(root), opens_clean, reload_marks
        self.saving_helps, self.exact = saving_helps, exact      # saved once, it opens clean; it takes page-exact pictures
        self.silent, self.asked, self.at = 0, 0, {}              # checks that fail next; checks made; {event: what happens then}
        self.pid, self.next, self.dirty, self.mine, self.did, self.lost, self.during = None, 5000, False, False, [], [], None
        self.others = {}                                         # more windows: {pid: its state, or None: it never answers}
        self.file = None                                         # what the window says it has open (default: this report)
        DG.new_run()
        test.addCleanup(DG.new_run)
        from pbikit import dataclass_ as DC
        for obj, name, new in ((DC, "under_test", lambda: False), (D, "desktop_pids", lambda strict=False: ([self.pid] if self.pid else []) + list(self.others)),
                               (D, "run", self.run), (D, "start_desktop", self.start), (D, "stop_window", self.stop),
                               (D, "calculate", self.calculate), (D, "capture", self.capture), (D, "_OWN", set()), (D, "_RUN", {})):
            m = mock.patch.object(obj, name, new)
            m.start()
            test.addCleanup(m.stop)
        m = mock.patch.object(D.time, "sleep", lambda s: None)
        m.start()
        test.addCleanup(m.stop)

    def new_command(self):
        """What the kit remembers in memory ends with a command."""
        D._OWN.clear()
        D._RUN.clear()
        DG.new_run()

    def person(self, edits=True):
        self.dirty, self.mine = edits, edits

    def saves(self):
        """A person saves in the window: Desktop writes the report's files its own way, and the mark goes."""
        f = next(self.root.glob("*.Report")) / "definition/report.json"
        with DG.paused():                                        # Desktop writes it, not the kit
            f.write_text(json.dumps(load(f), separators=(",", ":")), encoding="utf-8")
        self.person(False)
        self.opens_clean = self.opens_clean or self.saving_helps

    def run(self, action, *a, pid=None, **k):
        if pid is None and len(D.desktop_pids()) > 1:            # as the real script: it can't guess
            raise SystemExit(D.UNAVAILABLE)
        if pid in self.others:
            if action != "state":
                self.did.append(f"{action} another window")
            if self.others[pid] is None:
                raise SystemExit(1)
            return json.dumps(self.others[pid])
        if action == "state":
            self.asked += 1
            if self.silent:
                self.silent -= 1
                raise SystemExit(D.UNAVAILABLE)
            return json.dumps({"currentFilePath": self.file or str(next(self.root.glob("*.pbip"))), "hasUnsavedChanges": self.dirty})
        assert action == "reload", action
        self._ends("reload")
        self.dirty = self.reload_marks
        return '{"success": true}'

    def _ends(self, how):
        self.did.append(how)
        self.at.pop(how, lambda: None)()
        if self.mine:
            self.lost.append(how)
        self.mine = False

    def start(self, pbip):
        self.did.append("open")
        self.at.pop("open", lambda: None)()
        self.next += 1
        self.pid, self.dirty, self.mine = self.next, not self.opens_clean, False

    def stop(self, pid):
        if pid != self.pid:
            self.did.append("close another window")
            return
        self._ends("close")
        self.pid, self.dirty = None, False

    def calculate(self, *a, **k):
        self.did.append("calculate")
        self.dirty = True
        return "Recalculated the made-up model (no data source is read)."

    def capture(self, page, out, region=None, **k):
        self.did.append("picture")
        shutil.copy(GOLD / "desktop.png", out)
        if self.during:
            self.during()
        return "page" if self.exact or not region else "canvas"


class Unsaved(Golden):
    """An unsaved mark found at the start of a step is a person's edit; the kit's own steps end without one."""
    SAY = D.UNSAVED

    def test_the_sentence(self):
        """It asks for a save, and says what becomes of a hand edit: never that saving keeps it."""
        self.assertTrue(self.SAY.startswith("Desktop has unsaved changes. Save, or close without saving, then type continue."))
        self.assertIn("Even if you save, the next build puts back whatever the plan sets", self.SAY)

    def ends(self, text):
        self.assertTrue(text.strip().endswith(self.SAY), text[-600:])

    def build(self, p):
        out, here = io.StringIO(), os.getcwd()
        try:
            os.chdir(p)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = cli.main(["build", self.rep.name, "design/specs/layout.json"])
        finally:
            os.chdir(here)
        return code, out.getvalue()

    def touched(self, w):
        return [x for x in w.did if x in ("reload", "close", "open", "calculate")]

    def test_a_build_ends_clean(self):
        p = self.copy()
        w = Window(self, p)
        code, text = self.build(p)
        self.assertEqual(code, 0, text)
        self.assertIn("picture", w.did)
        self.assertIn("calculate", w.did, "the numbers, so no bar hides the page")
        self.assertEqual((w.pid is not None, w.dirty), (True, False), "open, and unsaved: no")
        self.assertIn("no unsaved changes", text)
        self.assertIn(D.HANDS_OFF, text)
        w.did.clear()
        w.new_command()
        self.assertEqual(self.build(p)[0], 0, "the next build isn't stopped by the kit's own marks")
        self.assertFalse(w.dirty)

    def ask(self, p, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = cli.main([*args, "--root", str(p)])
            except SystemExit as e:
                code = e.code
        return code or 0, out.getvalue()

    def synth(self, p, w, approve=None, query=None):
        """A whole `synth run` with the real Desktop steps; only the engine's answers are made up."""
        out = []
        with mock.patch.object(SR.DesktopCheck, "query", query or (lambda *a, **k: [["5"]])), \
                mock.patch.object(SR.DesktopCheck, "verify", lambda *a, **k: {"problems": [], "line": "ok"}), \
                contextlib.redirect_stdout(io.StringIO()):
            r = SR.run(str(p / "model.tmdl"), str(p), name="Subscription Health", layout=str(p / "design/specs/layout.json"),
                       approve=approve or (lambda *a: True), today=TODAY, out=lambda *a: (out.append(" ".join(map(str, a))), w.did.append("said")))
        return r, out

    def test_a_failed_check_is_never_clean(self):
        """The second review's blocker: unsaved edits there, and Desktop doesn't answer the first checks."""
        for n in (0, 1, 2, 3, 5, 20, 10 ** 6):
            for how in ("synth run", "build", "review", "reload", "close"):
                with self.subTest(how, failed=n):
                    p = self.copy()
                    w = Window(self, p)
                    with contextlib.redirect_stdout(io.StringIO()):
                        D.open_report(p, (p / self.rep.name).with_suffix(".pbip"))
                    w.new_command()
                    w.did.clear()
                    w.person()
                    w.silent, w.asked = n, 0
                    if how == "synth run":
                        r, _ = self.synth(p, w)
                        self.assertFalse(r["ok"])
                        text = "\n".join(r["lines"])
                        self.ends(text)
                    elif how == "build":
                        code, text = self.build(p)
                        self.assertEqual(code, 4)
                        self.ends(text)
                    elif how == "review":
                        code, text = self.ask(p, "review")
                        self.assertEqual(code, 4)
                        self.ends(text)
                    else:
                        code, text = self.ask(p, "desktop", how)
                        self.assertEqual(code, D.DIRTY)
                        self.assertIn(self.SAY, text)
                    self.assertEqual([x for x in w.did if x != "said"], [])
                    self.assertEqual((w.lost, w.dirty, w.pid is not None), ([], True, True))

    def test_checks_that_fail_later_in_the_run(self):
        """The edit comes after the first check, and the later ones fail."""
        for n in (0, 1, 2, 5, 20):
            with self.subTest(failed=n):
                p = self.copy()
                w = Window(self, p)
                with contextlib.redirect_stdout(io.StringIO()):
                    D.open_report(p, (p / self.rep.name).with_suffix(".pbip"))
                w.new_command()
                w.did.clear()

                def edits(*a):
                    w.person()
                    w.silent = n
                    return True
                r, _ = self.synth(p, w, approve=edits)
                self.assertIn(r["stopped"], ("write", "report", "open"))
                self.ends(r["lines"][-1])
                self.assertEqual(([x for x in w.did if x != "said"], w.lost, w.dirty), ([], [], True))

    def test_no_answer_from_a_window_the_kit_didnt_open(self):
        """No answer is never "clean", whoever opened the window: nothing is written."""
        p = self.copy()
        w = Window(self, p)
        w.pid, w.silent = 77, 10 ** 6
        w.person()
        was = D.files_hash(p / self.rep.name)
        code, text = self.build(p)
        self.assertEqual(code, 4)
        self.ends(text)
        r, _ = self.synth(p, w)
        self.assertEqual(r["stopped"], "start")
        self.ends(r["lines"][-1])
        self.assertEqual(D.files_hash(p / self.rep.name), was)
        self.assertEqual((self.touched(w), w.lost), ([], []))

    def test_only_a_window_seen_clean_by_this_run_is_claimed(self):
        p = self.copy()
        w = Window(self, p)
        pbip = (p / self.rep.name).with_suffix(".pbip")
        with contextlib.redirect_stdout(io.StringIO()):
            D.open_report(p, pbip)
            self.assertTrue(D.claim())
            w.new_command()
            self.assertFalse(D.claim(), "opened by an earlier run")
            D.close(p)
            w.opens_clean = False
            D.open_report(p, pbip)
            self.assertFalse(D.claim(), "never seen clean")
            self.assertEqual(D.close(p), D.UNSAVED)
            w.stop(w.pid)
            w.opens_clean = True
            w.at["open"] = lambda: setattr(w, "silent", 10 ** 6)
            with mock.patch.object(D, "wait_ready", lambda *a: True):
                D.open_report(p, pbip)
            w.silent = 0
            self.assertFalse(D.claim(), "it never answered, so it was never confirmed clean")

    def test_the_warning_comes_before_desktop_opens(self):
        say = "Don't edit the report window the kit opens until the summary appears, or your edits could be lost."
        self.assertEqual(D.HANDS_OFF, say)
        p = self.copy()
        w = Window(self, p)
        r, out = self.synth(p, w)
        self.assertEqual((r["ok"], out.count(say)), (True, 1), r["lines"])
        self.assertLess(w.did.index("said"), w.did.index("open"))
        for how in ("build", "review"):
            p = self.copy()
            w = Window(self, p)
            seen = []
            real = RL.Desk.show
            with mock.patch.object(RL.Desk, "show", lambda *a: (seen.append((sys.stdout.getvalue(), list(w.did))), real(*a))[1]):
                _, text = self.build(p) if how == "build" else self.ask(p, "review")
            self.assertIn(say, seen[0][0], how)
            self.assertEqual(seen[0][1], [], "Desktop isn't open yet")
            self.assertEqual(text.count(say), 2, "before it opens, and again in the summary")
            self.assertIn(DG.REMINDER, text[text.index("What this build did:"):])

    def test_a_desktop_that_marks_the_report_on_opening(self):
        """Seen in 2.161 for a report never saved there; 2.157 isn't on record, so it may do it too."""
        for exact in (True, False):
            for how in ("build", "synth run"):
                with self.subTest(how, exact=exact):
                    p = self.copy()
                    w = Window(self, p, opens_clean=False, exact=exact)
                    if how == "build":
                        code, text = self.build(p)
                        self.assertEqual(code, 0, text)
                    else:
                        r, _ = self.synth(p, w)
                        self.assertTrue(r["ok"], r["lines"])
                        text = "\n".join(r["lines"])
                    self.assertIn("picture", w.did)
                    self.assertRegex(text, r"Take a picture of the page: done")
                    self.assertNotIn("close", w.did, "nothing proves whose mark it is")
                    self.assertIn("Save it once", text)

    def test_save_then_continue_is_one_step(self):
        for helps in (True, False):                      # saved once, it opens clean from then on; or it never does
            for how in ("build", "changed", "theme", "review", "synth run", "reload", "close"):
                with self.subTest(how, helps=helps):
                    p = self.copy()
                    w = Window(self, p, opens_clean=False, saving_helps=helps)
                    self.build(p)
                    w.new_command()
                    if how != "review":                  # a step that writes stops first; "continue" after a build is review
                        code, text = self.build(p)
                        self.assertEqual((code, text.strip().splitlines()[-1]), (4, self.SAY))
                    w.saves()
                    w.did.clear()
                    w.new_command()
                    if how in ("changed", "theme"):
                        f = p / ("design/specs/layout.json" if how == "changed" else load(p / "design/specs/layout.json")["theme"])
                        d = load(f)
                        if how == "changed":
                            d["visuals"][0]["x"] += 10
                        else:
                            d["dataColors"] = ["#123456"]
                        f.write_text(json.dumps(d), encoding="utf-8")
                    if how == "synth run":
                        r, _ = self.synth(p, w)
                        self.assertTrue(r["ok"], r["lines"])
                        code, text = 0, "\n".join(r["lines"])
                    elif how in ("build", "changed", "theme"):
                        code, text = self.build(p)
                    elif how == "review":
                        code, text = self.ask(p, "review")
                    else:
                        code, text = self.ask(p, "desktop", how)
                    self.assertEqual(code, 0, text)
                    self.assertNotIn(self.SAY, text, "not asked a second time")
                    if how not in ("reload", "close"):
                        self.assertIn("picture", w.did)
                    if how == "review":
                        self.assertEqual(self.touched(w), [], "the saved window is looked at as it is")
                    self.assertEqual(w.lost, [])

    def test_a_fix_still_to_try_waits_for_the_save(self):
        """A Desktop that marks itself, and a fix worth trying: one look, the sentence, then review goes on after the save."""
        p = self.copy()
        lf = p / "design/specs/layout.json"
        lay = load(lf)
        for v in lay["visuals"]:
            if v["type"] in ("tableEx", "pivotTable", "clusteredColumnChart", "columnChart"):
                v.update(y=v["y"] - 120, w=v["w"] - 150)
        lf.write_text(json.dumps(lay), encoding="utf-8")
        w = Window(self, p, opens_clean=False)
        before = lf.read_bytes()
        code, text = self.build(p)
        self.assertEqual(text.strip().splitlines()[-1], self.SAY)
        self.assertEqual((lf.read_bytes(), w.lost), (before, []), "no fix is kept that nothing could check")
        w.saves()
        w.new_command()
        code, text = self.ask(p, "review")
        self.assertIn("Fixed: ", text)
        self.assertEqual((code, w.lost, w.dirty), (0, [], False), text)

    def test_a_reload_ends_clean(self):
        p = self.copy()
        w = Window(self, p, reload_marks=True)
        rep = p / self.rep.name
        with contextlib.redirect_stdout(io.StringIO()):
            D.open_report(p, rep.with_suffix(".pbip"))
            D.reload(report=rep, root=p)
        self.assertEqual(w.did, ["open", "reload", "close", "open"], "its own mark: closed and opened fresh")
        self.assertEqual((w.pid is not None, w.dirty), (True, False))
        w.reload_marks = False
        w.did.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            D.reload(report=rep, root=p)
        self.assertEqual((w.did, w.dirty), (["reload"], False), "a reload that leaves no mark: nothing more to do")

    def test_a_person_edits_then_a_build_runs(self):
        p = self.copy()
        w = Window(self, p)
        self.build(p)
        for again in (w.new_command, lambda: None):          # also within the same program
            again()
            w.person()
            w.did.clear()
            lf = p / "design/specs/layout.json"
            lay = load(lf)
            lay["visuals"][0]["x"] += 10
            lf.write_text(json.dumps(lay), encoding="utf-8")
            before = D.files_hash(p / self.rep.name)
            code, text = self.build(p)
            self.assertEqual(code, 4)
            self.assertEqual(text.strip().splitlines()[-1], self.SAY)
            self.assertEqual(w.did, [], "no reload, no close, not even a picture")
            self.assertEqual((w.lost, w.dirty), ([], True))
            self.assertEqual(D.files_hash(p / self.rep.name), before, "nothing was written under the open edits")
            from pbikit import selfhelp as SH
            self.assertIn("`pbik build` again", "\n".join(SH.continue_lines(p)))
        w.person(False)                                      # saved
        self.assertEqual(self.build(p)[0], 0)
        self.assertEqual(w.lost, [])

    def test_a_theme_change_never_closes_edits(self):
        p = self.copy()
        w = Window(self, p)
        self.build(p)
        rep = p / self.rep.name
        theme = next((rep / "StaticResources/RegisteredResources").glob("*.json"))
        touch = lambda f: f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8")   # noqa: E731
        for what, f in (("theme", theme), ("report.json", rep / "definition/report.json")):
            with DG.paused():
                touch(f)
            D.mark_built(p, rep)                             # as `pbik build` does after it wrote files
            w.new_command()
            w.person()
            w.did.clear()
            with self.subTest(what), self.assertRaises(RL.DeskStop) as e:
                RL.Desk().show(p, rep)
            self.assertEqual((e.exception.say, w.did, w.lost), (self.SAY, [], []))
            w.person(False)
            with contextlib.redirect_stdout(io.StringIO()):
                RL.Desk().show(p, rep)
            self.assertEqual(w.did[:2], ["close", "open"], "without edits it is opened fresh")
            with contextlib.redirect_stdout(io.StringIO()):
                D.settle(p, rep)
            self.assertFalse(w.dirty)

    def test_an_edit_while_the_kit_looks_stops_it(self):
        p = self.copy()
        sm = next(p.glob("*.SemanticModel"))
        (sm / ".pbi").mkdir(exist_ok=True)
        (sm / ".pbi/cache.abf").write_bytes(b"x")            # saved once in Desktop: no recalculation, no mark of the kit's
        w = Window(self, p)
        w.during = w.person
        r = self.loop(p, RL.Desk())
        self.assertEqual(r["stop"], self.SAY)
        self.assertEqual((w.lost, w.dirty), ([], True))
        self.assertNotIn("close", w.did)

    def test_no_command_gets_past_it(self):
        p = self.copy()
        w = Window(self, p)
        rep = p / self.rep.name
        with contextlib.redirect_stdout(io.StringIO()):
            D.open_report(p, rep.with_suffix(".pbip"))
        w.person()
        for args in (["reload"], ["reload", "--force"], ["close"]):
            out = io.StringIO()
            with self.subTest(args), contextlib.redirect_stdout(out):
                try:
                    code = cli.main(["desktop", *args, "--root", str(p)])
                except SystemExit as e:
                    code = e.code
                self.assertEqual(code, D.DIRTY)
                self.assertIn(self.SAY, out.getvalue())
        self.assertEqual((w.did, w.lost), (["open"], []))
        with contextlib.redirect_stdout(io.StringIO()):
            r = SR.run(str(p / "model.tmdl"), str(p), name="Subscription Health", layout=str(p / "design/specs/layout.json"),
                       approve=lambda *a: True, today=TODAY, out=quiet)
        self.assertEqual((r["ok"], r["stopped"], w.did, w.lost), (False, "start", ["open"], []))
        self.assertIn(self.SAY, r["lines"])
        from pbikit import updates as UP
        self.assertIn("unsaved", UP.busy(p))

    def test_the_bridge_script_refuses_too(self):
        """Whoever calls it: the reload asks for the unsaved mark first."""
        text = (KIT / ".claude/scripts/pbi-bridge.ps1").read_text(encoding="utf-8")
        part = text[text.index("'reload' {"):text.index("'screenshot' {")]
        self.assertLess(part.index("hasUnsavedChanges -ne $false"), part.index("file.reload/v1"), "no answer counts as unsaved")
        self.assertIn("throw", part[:part.index("file.reload/v1")])


class StoppedMidFix(Golden):
    """A build stopped from outside (a closed terminal, a time limit) while it tries a fix."""

    def stopped(self, when="compare", nth=2, series=False):
        p = self.copy()
        self.rebuilder(p)()
        lf, n, real = p / "design/specs/layout.json", [], FD.compare
        before = lf.read_bytes()

        def compare(*a, **k):
            n.append(1)
            if when == "compare" and len(n) == nth:
                raise KeyboardInterrupt                  # nothing in the kit catches it: like a killed program
            return {**real(*a, **k), "percent": 60 + 5 * len(n) if series else 60}

        def one(root, layout, res, spec, tried, most=None):
            layout["visuals"][0]["x"] += 40
            return [f"moved the title, {len(n)}"]
        with mock.patch.object(FD, "compare", compare), mock.patch.object(RL, "fix", one), \
                mock.patch.object(SC, "total", lambda q: 5), self.assertRaises(KeyboardInterrupt):
            self.loop(p)
        self.assertNotEqual(lf.read_bytes(), before)
        return p, lf, before

    def test_the_next_run_puts_the_layout_back_and_says_so(self):
        from pbikit import selfhelp as SH
        for how in ("build", "review", "synth run"):
            with self.subTest(how):
                p, lf, before = self.stopped()
                self.assertIn("in the middle of trying a fix", "\n".join(SH.continue_lines(p)))
                out, here = io.StringIO(), os.getcwd()
                try:
                    os.chdir(p)
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        if how == "synth run":
                            r = SR.run(str(p / "model.tmdl"), str(p), name="Subscription Health", layout=str(lf), approve=lambda *a: True,
                                       today=TODAY, out=quiet, open_desktop=False, review_desk=StandIn())
                            print("\n".join(r["lines"]))
                        else:
                            cli.main(["build", self.rep.name, str(lf)] if how == "build" else ["review", "--root", str(p)])
                finally:
                    os.chdir(here)
                self.assertIn("stopped in the middle of trying a fix (moved the title, 1). I put the layout back", out.getvalue())
                self.assertEqual(load(lf)["visuals"][0]["x"], json.loads(before)["visuals"][0]["x"])
                self.assertFalse((p / RL.TRIAL).exists() or (p / RL.TRIAL_COPY).exists())
                self.assertFalse(lf.with_name("layout.before-fixes.json").exists())
                self.assertEqual(RL.recover(p), [], "said once")

    def test_an_earlier_fix_that_helped_is_kept(self):
        p, lf, before = self.stopped(nth=3, series=True)
        self.assertEqual(len(RL.recover(p)), 1)
        self.assertEqual(load(lf)["visuals"][0]["x"], json.loads(before)["visuals"][0]["x"] + 40, "the first, not the second")
        self.assertTrue(lf.with_name("layout.before-fixes.json").exists())

    def test_a_half_written_layout_comes_back(self):
        p, lf, before = self.stopped()
        lf.write_text(lf.read_text(encoding="utf-8")[:500], encoding="utf-8")
        self.assertIn("I put the layout back", RL.recover(p)[0])
        self.assertEqual(lf.read_bytes(), before)

    def test_someones_change_since_then_is_kept(self):
        p, lf, before = self.stopped()
        lay = load(lf)
        lay["visuals"][1]["x"] += 5
        lf.write_text(json.dumps(lay), encoding="utf-8")
        now = lf.read_bytes()
        self.assertIn("I left it as it is", RL.recover(p)[0])
        self.assertEqual(lf.read_bytes(), now)
        self.assertEqual((p / "design/specs/layout.before-stopped-fix.json").read_bytes(), before)

    def test_a_normal_end_leaves_no_record(self):
        p = self.copy()
        self.loop(p)
        self.assertFalse((p / RL.TRIAL).exists())
        self.assertEqual(RL.recover(p), [])


class OpensClean(unittest.TestCase):
    """A new report carries what its Desktop writes on a first save, only where that Desktop is on record as writing it."""

    def test_the_property_follows_the_recorded_release(self):
        from pbikit import basetheme as BT, newreport as NR, versions as V
        t = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-o-"))
        self.addCleanup(shutil.rmtree, t, True)
        obs = load(BT.OBSERVED)
        old = next(r for r in obs["releases"] if r["desktop"].startswith("2.160."))
        new = copy.deepcopy(old)
        new.update(desktop="2.199.1.0", released="2029-01", reportProperties={"linguisticSchemaSyncVersion": 2})
        new["schemas"]["report"] = "3.5.0"
        (t / "observed.json").write_text(json.dumps({"releases": [old, new]}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"PBIK_DESKTOP_OBSERVED": str(t / "observed.json")}):
            NR.create(t / "New.Report", target="2.199.1.0")
            NR.create(t / "Old.Report", target=old["desktop"])
            rj = lambda n: load(t / f"{n}.Report/definition/report.json")   # noqa: E731
            self.assertEqual(rj("New")["linguisticSchemaSyncVersion"], 2)
            self.assertNotIn("linguisticSchemaSyncVersion", rj("Old"))
            with contextlib.redirect_stdout(io.StringIO()):
                e = BT.observe(t / "New.Report", "2.199.2.0", path=t / "observed.json")
                self.assertEqual(e["reportProperties"], {"linguisticSchemaSyncVersion": 2})
                self.assertNotIn("reportProperties", BT.observe(t / "Old.Report", "2.160.9.0", path=t / "observed.json"))
                pj = t / "project.json"
                pj.write_text(json.dumps({"targetDesktop": old["desktop"]}), encoding="utf-8")
                V.lower(str(t / "New.Report"), str(pj))
            self.assertNotIn("linguisticSchemaSyncVersion", rj("New"), "the older schema refuses it")
            self.assertIn("/report/3.4.0/", rj("New")["$schema"])


    def test_group_totals_stay_on_the_groups_row(self):
        t = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-g-"))
        self.addCleanup(shutil.rmtree, t, True)
        (t / "design/specs").mkdir(parents=True)
        for target, want in (("2.161.732.0", [{"rowSubtotalsPositionV2": "Top"}]), ("2.160.1151.0", None), ("2.155.756.0", None)):
            (t / "design/specs/project.json").write_text(json.dumps({"targetDesktop": target}), encoding="utf-8")
            with self.subTest(target):
                self.assertEqual(WL.theme_of(t, {})["visualStyles"]["pivotTable"]["*"].get("subTotals"), want)


class Names(Golden):
    def test_unsafe_names_are_made_safe(self):
        bad = ["..\\..\\evil", "../../evil", "a/b:c*d?", "say \"hi\" 'there'", "line\nbreak\ttab\x00nul\x1f", "con", "...", "\u202egnp.exe", "x" * 300, 7]
        lay = {"visuals": [{"id": f"P1-V{k:02d}", "name": n, "type": "card"} for k, n in enumerate(bad, 1)]}
        WL.safe_names(lay)
        for v in lay["visuals"]:
            self.assertRegex(v["name"], r"\A[A-Za-z0-9_-]+\Z")
            self.assertLessEqual(len(v["id"]) + 1 + len(v["name"]), 50)
            self.assertNotRegex(v.get("label", ""), r"[\x00-\x1f\x7f]")
        ok = {"visuals": [{"id": "P1-V01", "name": "Kept_as-is9", "type": "card"}]}
        self.assertEqual((WL.safe_names(ok), ok["visuals"][0]["name"]), ([], "Kept_as-is9"))

    def test_a_build_stays_in_its_folder(self):
        p = self.copy()
        lf = p / "design/specs/layout.json"
        lay = load(lf)
        lay["visuals"][0]["name"] = "../../../evil \"x\"\n"
        lf.write_text(json.dumps(lay), encoding="utf-8")
        self.rebuilder(p)()
        self.assertEqual([f for f in p.parent.rglob("*evil*") if f.parent.name != "visuals"], [])
        for bad in ("../../evil", "P1-V01/x", "P1-V01\n", 'P1-V1"a'):
            lay["visuals"][0]["id"] = bad
            lf.write_text(json.dumps(lay), encoding="utf-8")
            with self.subTest(bad), self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.rebuilder(p)()

    def test_report_names(self):
        from pbikit import newreport as NR
        for good in ("Orders Overview", "Réport (v1.2)", "R&D - 2026", "Bob's"):
            self.assertIsNone(NR.bad_name(good), good)
        for bad in ("", " ", "../evil", "a\\b", "a/b", 'say "x"', "a:b", "a\nb", "a\x07", "NUL", "com1.x", "dot.", " x", ".hidden"):
            self.assertTrue(NR.bad_name(bad), repr(bad))
        t = pathlib.Path(tempfile.mkdtemp(prefix="pbik-v11323-n-"))
        self.addCleanup(shutil.rmtree, t, True)
        (t / "p").mkdir()
        with self.assertRaises(ValueError):
            SR.run("none.tmdl", str(t / "p"), name="../evil")
        self.assertEqual(list(t.rglob("*")), [t / "p"], "nothing was written")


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

    def test_c4_a_declared_range_is_in_the_finished_rows(self):
        """Not only in the helper: every value the model got, and the rows written into its files."""
        lay = _layout([("tableEx", {"Values": ["Team[Team Name]", "Shots[X]", "Shots[Made]", "[Shots Taken]"]})])
        lay["visuals"][0]["expect"] = {"Shots[X]": {"min": 610, "max": 640}, "Shots[Made]": {"values": [3, 8]}}
        res = self.model(lay, {"seed": 3, "years": [2024, 2024]})
        self.assertFalse(res.get("stopped"), res.get("problems"))
        x, made = res["values"]["Shots"]["X"], res["values"]["Shots"]["Made"]
        self.assertGreater(len(x), 50)
        self.assertEqual((min(x), max(x)), (610, 640), "the whole range, and nothing outside it")
        self.assertGreater(len(set(x)), 10)
        self.assertEqual(set(made), {3, 8})
        self.assertTrue((self.tmp / "Shots.SemanticModel/definition/tables/Shots.tmdl").is_file())

    def test_c6_a_measure_no_slicer_changes_is_said(self):
        lay = _layout([("slicer", {"Values": ["Island[Colour]"]}), ("tableEx", {"Values": ["Team[Team Name]", "[Shots Taken]"]})])
        res = self.model(lay, {"seed": 3, "years": [2024, 2024]})
        self.assertIn(("measure no slicer changes", "P1-V02"), {(w["kind"], w["visual"]) for w in res["bindings"]})
        self.assertIn("Check the binding: P1-V02: none of the page's slicers changes Shots Taken.", "\n".join(map(str, res["lines"])))
        lay["visuals"][0]["bindings"] = {"Values": ["Team[Team Name]"]}
        res = self.model(lay, {"seed": 3, "years": [2024, 2024]})
        self.assertNotIn("measure no slicer changes", {w["kind"] for w in res["bindings"]}, "a slicer that works: no warning")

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
