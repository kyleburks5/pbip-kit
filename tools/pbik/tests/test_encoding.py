"""KF-8: every text file the kit writes is UTF-8, so "·", "é" and "–" come back unchanged.

    python tools\\pbik\\tests\\test_encoding.py

A label with "·" came back as "Â·" in a build (a CSV written in the system code page and read as UTF-8). The kit's own
writes all name UTF-8; this keeps it so, and runs such a label through the made-up model and the model reader.
"""
import ast, os, pathlib, sys, tempfile, unittest
os.environ.setdefault("PBIK_HOME", tempfile.mkdtemp(prefix="pbik_home_"))

HERE = pathlib.Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "synth_11311"))

from pbikit import synth as S, synthcheck as SC, tmdl  # noqa: E402
import fixtures as FX  # noqa: E402

LABEL = "North · Côte – East"


def text_writes_without_encoding(root):
    """[file:line] for every Path.write_text and text-mode open(..., 'w'/'a') in kit code that names no encoding."""
    bad = []
    files = [f for d in ("tools", "design/scripts") for f in (root / d).rglob("*.py")
             if "node_modules" not in f.parts and "__pycache__" not in f.parts]
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            kw = {k.arg for k in n.keywords}
            if isinstance(n.func, ast.Attribute) and n.func.attr == "write_text" and "encoding" not in kw:
                bad.append(f"{f.relative_to(root)}:{n.lineno}")
            elif isinstance(n.func, ast.Name) and n.func.id == "open" and "encoding" not in kw:
                mode = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "mode"), None)
                m = mode.value if isinstance(mode, ast.Constant) else "r"
                if isinstance(m, str) and any(c in m for c in "wa") and "b" not in m:
                    bad.append(f"{f.relative_to(root)}:{n.lineno}")
    return bad


class Encoding(unittest.TestCase):
    def test_every_kit_text_write_names_utf8(self):
        self.assertEqual(text_writes_without_encoding(KIT), [])

    def test_the_check_finds_a_write_without_one(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="pbik_enc_"))
        (d / "tools").mkdir()
        (d / "tools" / "w.py").write_text("import pathlib\npathlib.Path('x.csv').write_text('a')\n"
                                          "open('y.csv', 'w')\nopen('z.bin', 'wb')\n", encoding="utf-8")
        self.assertEqual(text_writes_without_encoding(d), ["tools\\w.py:2" if os.sep == "\\" else "tools/w.py:2",
                                                         "tools\\w.py:3" if os.sep == "\\" else "tools/w.py:3"])

    def test_a_label_with_non_ascii_comes_back_unchanged(self):
        root = pathlib.Path(tempfile.mkdtemp(prefix="pbik_enc_"))
        (root / "design" / "specs").mkdir(parents=True)
        os.environ["PBIK_ENGINE_DEPS"] = "off"
        try:
            text, lay = FX.SHAPES["others"]()
            text = text.replace('{ "Others" }', '{ "' + LABEL + '" }').replace('= \\"Others\\"', '= \\"' + LABEL + '\\"')
            src, lay_p = FX.write(root / "ref", "others")
            src.write_text(text, encoding="utf-8")
            c = S.contract(str(src), root)[0]
            it = iter([c["model"]])
            S.approve(root, "Test Person", ask=lambda p: next(it), out=lambda *a: None)
            S.write_json(root / "design/specs/generate.json",
                         {"seed": 2, "dateRange": ["2022-01-01", "2026-10-31"], "hints": {}, "plannedMeasures": {},
                          "deviations": []})
            res = SC.make(root, lay_p, "Out")
            self.assertEqual(res["written"], "written", res["lines"])
            m = tmdl.load(root / "Out.SemanticModel")
            src_dax = m.tables["Member Lookup"].partitions[0][1]
            self.assertIn(LABEL, src_dax)
            self.assertNotIn("Â", (root / "Out.SemanticModel" / "definition" / "tables" / "Member Lookup.tmdl")
                             .read_text(encoding="utf-8"))
        finally:
            os.environ.pop("PBIK_ENGINE_DEPS", None)


if __name__ == "__main__":
    unittest.main()
