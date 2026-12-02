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


if __name__ == "__main__":
    unittest.main(verbosity=1)
