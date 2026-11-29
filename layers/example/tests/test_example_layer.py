"""The example layer's own tests: run by tools/run_tests.py only while the example layer is active
(`pbik layer use example`). A real layer's tests check its own content the same way."""
import os, pathlib, sys, unittest

KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))

from pbikit import layers as LY  # noqa: E402


@unittest.skipUnless(os.environ.get("PBIK_LAYER") == "example", "the example layer isn't active")
class ExampleLayerTests(unittest.TestCase):
    def test_the_layer_checks_clean(self):
        self.assertEqual(LY.check("example"), [])

    def test_every_plug_in_point_is_present(self):
        self.assertEqual(LY.project_defaults()["honestData"]["mode"], "suppress")
        self.assertEqual(LY.gate_code_policy(), "always")
        self.assertIn("internal", LY.guarded_classes())
        self.assertIn("*Salary*", LY.restricted_patterns())
        self.assertEqual(LY.org_chart_layout(), "d3tree")
        self.assertTrue(LY.template_file("cardVisual.example-card"))
        self.assertTrue(LY.preset_file("example-brand"))
        self.assertEqual(set(LY.wireframe_extras()), {"css", "html"})
        self.assertEqual([f.name for f in LY.lesson_files()], ["example.md"])
        self.assertEqual(len(LY.bring_home()), 1)
        self.assertTrue(LY.pack_folder())


if __name__ == "__main__":
    unittest.main()
