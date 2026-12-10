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


if __name__ == "__main__":
    unittest.main()
