"""Core and layers (v1.12.6, docs/architecture/core-and-layers.md): every plug-in point is off without a layer and
works with the example layer; kit.local.json; the generated Claude Code / Copilot files; core verify, release and
import on a small made-up kit."""
import contextlib, io, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest, zipfile
from unittest import mock

KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))
sys.path.insert(0, str(KIT / "tools"))
sys.path.insert(0, str(KIT / "design" / "scripts"))

from pbikit import layers as LY, core as CO, dataclass_ as DC, gates, honest as HD, packs, apptools  # noqa: E402


class Env:
    """A clean pbik home and kit.local.json, and the active layer, for one test."""

    def __init__(self, layer="none"):
        self.layer = layer

    def __enter__(self):
        self.home = tempfile.mkdtemp(prefix="pbik_home_")
        self.p = mock.patch.dict(os.environ, {"PBIK_HOME": self.home, "PBIK_LOCAL": os.path.join(self.home, "kit.local.json"),
                                              "PBIK_LAYER": self.layer})
        self.p.start()
        os.environ.pop("PBIK_GATE_CODE", None)
        return self

    def __exit__(self, *a):
        self.p.stop()
        shutil.rmtree(self.home, ignore_errors=True)


def project(tmp, doc=None, column=None):
    root = pathlib.Path(tmp)
    (root / "design" / "specs").mkdir(parents=True, exist_ok=True)
    (root / "design" / "specs" / "project.json").write_text(json.dumps(doc or {}), encoding="utf-8")
    if column:
        t = root / "M.SemanticModel" / "definition" / "tables"
        t.mkdir(parents=True)
        (t / "People.tmdl").write_text(f"table People\n\n\tcolumn {column}\n\t\tdataType: int64\n", encoding="utf-8")
    return root


class NoLayerIsTheCore(unittest.TestCase):
    """Without a layer every hook gives what the kit gave before layers existed."""

    def test_every_hook_off(self):
        with Env("none"):
            self.assertIsNone(LY.active())
            self.assertEqual(LY.project_defaults(), {})
            self.assertEqual(LY.with_defaults({"a": 1}), {"a": 1})
            self.assertEqual(LY.gate_code_policy(), "screen-control")
            self.assertEqual(LY.guarded_classes(), ("restricted",))
            self.assertEqual(LY.restricted_patterns(), [])
            self.assertEqual(LY.harness_browser(), "chromium")
            self.assertIsNone(LY.org_chart_layout())
            self.assertIsNone(LY.template_file("cardVisual"))
            self.assertIsNone(LY.preset_file("clean"))
            self.assertEqual(LY.wireframe_extras(), {})
            self.assertIsNone(LY.pack_folder())
            self.assertEqual(LY.lesson_files(), [])
            self.assertNotIn("PBIK_HARNESS_CHANNEL", apptools.env())
            with mock.patch.object(gates, "screen_control_active", return_value=False):
                self.assertFalse(gates.needs_code())
            tmp = tempfile.mkdtemp()
            try:
                root = project(tmp, {}, column="Salary")
                self.assertEqual(DC.data_class(root), "internal")
                self.assertIsNone(DC.guard(root, "screenshot"))
                self.assertEqual(HD.settings(root)["mode"], "fade")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


class ExampleLayerHooks(unittest.TestCase):
    def test_project_defaults_under_project_json(self):
        with Env("example"):
            tmp = tempfile.mkdtemp()
            try:
                self.assertEqual(HD.settings(project(tmp, {}))["mode"], "suppress")
                self.assertEqual(HD.settings(project(tmp, {"honestData": {"mode": "fade"}}))["mode"], "fade")
                from pbikit import versions as V
                d = V.target_for(project(tmp, {"routes": {"deneb": False}}))[1]
                self.assertEqual(d["routes"], {"deneb": False}, "project.json wins key by key")
                self.assertEqual(d["honestData"]["mode"], "suppress")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_approval_window_code_always(self):
        with Env("example"):
            with mock.patch.object(gates, "screen_control_active", return_value=False):
                self.assertTrue(gates.needs_code())
            with mock.patch.dict(os.environ, {"PBIK_GATE_CODE": "0"}):
                self.assertFalse(gates.needs_code(), "the env override still wins (tests)")

    def test_data_class_and_restricted_data(self):
        with Env("example"):
            tmp = tempfile.mkdtemp()
            try:
                root = project(tmp, {"dataClass": "public"}, column="Salary Band")
                why = DC.guard(root, "screenshot")
                self.assertIn("Salary Band", why)
                self.assertIn("no synthetic model", why)
                root2 = project(tempfile.mkdtemp(dir=tmp), {})
                self.assertEqual(DC.data_class(root2), "internal")
                self.assertIn("internal project", DC.guard(root2, "dax"))
                self.assertIsNone(DC.guard(project(tempfile.mkdtemp(dir=tmp), {"dataClass": "public"}), "dax"))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_harness_browser_machine_wins(self):
        with Env("example"):
            self.assertEqual(LY.harness_browser(), "chromium")
            LY.set_local("harnessBrowser", "msedge")
            self.assertEqual(LY.harness_browser(), "msedge")
            self.assertEqual(apptools.env()["PBIK_HARNESS_CHANNEL"], "msedge")

    def test_org_chart_layout_on_kit_visuals_that_declare_it(self):
        with Env("example"):
            tmp = pathlib.Path(tempfile.mkdtemp())
            try:
                (tmp / "capabilities.json").write_text(json.dumps(
                    {"objects": {"tree": {"properties": {"layout": {"type": {"text": True}}}}}}), encoding="utf-8")
                self.assertEqual(LY.kit_visual_props({}, tmp), {"tree.layout@none": "d3tree"})
                self.assertEqual(LY.kit_visual_props({"props": {"tree.layout@none": "flextree"}}, tmp), {})
                (tmp / "capabilities.json").write_text("{}", encoding="utf-8")
                self.assertEqual(LY.kit_visual_props({}, tmp), {})
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_folders(self):
        with Env("example"):
            self.assertTrue(LY.template_file("cardVisual.example-card"))
            self.assertIsNone(LY.template_file("cardVisual"), "no layer template: the core's")
            import gen_tokens
            self.assertEqual(gen_tokens.layer_preset("example-brand").name, "example-brand.json")
            self.assertIn("example-brand", gen_tokens.preset_names())
            self.assertIn((LY.pack_folder(), True), packs.pack_folders(tempfile.gettempdir()))
            from pbikit import catalog as CAT
            self.assertEqual(CAT.catalog_path("work"), KIT / "layers" / "example" / "catalogs" / "work.json",
                             "a company catalog is written into the layer, not the core")
            self.assertEqual(CAT.catalog_path("home"), CAT.CATALOGS / "home.json")
            import pattern_choices
            self.assertIn("example-brand", pattern_choices.known_presets())
            import gen_wireframe_hf as W
            html = W.layer_extras("<html><head></head><body>BODYTEXT</body></html>")
            self.assertIn("layer-footer", html)
            self.assertLess(html.index("</head>"), html.index("BODYTEXT"))
            self.assertLess(html.index("BODYTEXT"), html.index("layer-footer\">"))

    def test_lessons_load_after_core(self):
        import lessons
        les, probs = lessons.layer_lessons()
        self.assertEqual(probs, [])
        self.assertIn("EX-01", [x["id"] for x in les])
        self.assertEqual(lessons.check()[1], [])


class GeneratedFiles(unittest.TestCase):
    def kit(self):
        t = pathlib.Path(tempfile.mkdtemp())
        shutil.copytree(KIT / "layers" / "example", t / "layers" / "example")
        shutil.copytree(KIT / ".claude" / "commands", t / ".claude" / "commands", ignore=shutil.ignore_patterns("layer"))
        return t

    def test_sync_writes_and_removes(self):
        t = self.kit()
        try:
            with Env("example"):
                LY.sync(t, out=None)
                rules = (t / ".claude" / "rules" / "layer" / "example.md").read_text(encoding="utf-8")
                self.assertIn("Made-up house rules", rules)
                self.assertIn("layers/example/lessons/example.md", rules)
                self.assertTrue((t / ".claude" / "commands" / "layer" / "example-hello.md").exists())
                p = (t / ".github" / "prompts" / "layer-example-hello.prompt.md").read_text(encoding="utf-8")
                self.assertTrue(p.startswith("---\nname: layer-example-hello\n"))
                self.assertNotIn("$ARGUMENTS", p)
                self.assertTrue((t / ".github" / "instructions" / "layer.instructions.md").exists())
                self.assertEqual(LY.sync(t, out=None), [], "a second sync writes nothing")
            with Env("none"):
                LY.sync(t, out=None)
                self.assertEqual(LY._generated(t), [])
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_a_layer_cannot_replace_a_core_command(self):
        t = self.kit()
        try:
            (t / "layers" / "example" / "commands" / "plan.md").write_text("x\n", encoding="utf-8")
            self.assertTrue(any("/plan" in p for p in LY.check("example", t)))
            with Env("example"):
                with self.assertRaises(LY.LayerError):
                    LY.sync(t, out=None)
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_new_layer_and_check(self):
        t = self.kit()
        try:
            d = LY.new("acme", t)
            self.assertEqual(LY.check("acme", t), [])
            self.assertTrue((d / "bring-home.md").read_text(encoding="utf-8").rstrip().endswith("## Items"))
            with self.assertRaises(LY.LayerError):
                LY.new("example", t)
            j = json.loads((d / "layer.json").read_text(encoding="utf-8"))
            j["policy"] = {"dataClassification": {"screenshotGuard": ["internal"]}, "colour": 1}
            (d / "layer.json").write_text(json.dumps(j), encoding="utf-8")
            probs = LY.check("acme", t)
            self.assertTrue(any("keep restricted" in p for p in probs))
            self.assertTrue(any("policy.colour" in p for p in probs))
        finally:
            shutil.rmtree(t, ignore_errors=True)


class LocalSettings(unittest.TestCase):
    def test_kit_local_then_person_file_then_default(self):
        with Env("none") as e:
            self.assertEqual(LY.local_settings()["targetDesktop"], "latest")
            pathlib.Path(e.home, "settings.json").write_text(json.dumps({"targetDesktop": "2.155.756.0",
                                                                         "allowPreviewVisuals": True}), encoding="utf-8")
            s, src = LY.local_settings(with_source=True)
            self.assertEqual((s["targetDesktop"], src["targetDesktop"]), ("2.155.756.0", "per-person settings"))
            from pbikit import versions as V
            self.assertEqual(V.machine_settings(), {"targetDesktop": "2.155.756.0", "allowPreviewVisuals": True})
            V.set_machine("targetDesktop", "2.160.1151.0")
            self.assertEqual(V.machine_settings()["targetDesktop"], "2.160.1151.0")
            self.assertEqual(LY.move_person_settings(), ["allowPreviewVisuals"])
            self.assertEqual(json.loads(pathlib.Path(e.home, "kit.local.json").read_text(encoding="utf-8")),
                             {"targetDesktop": "2.160.1151.0", "allowPreviewVisuals": True})
            with self.assertRaises(ValueError):
                V.set_machine("harnessBrowser", "firefox")
            V.set_machine("harnessBrowser", "chrome")
            self.assertEqual(LY.harness_browser(), "chrome")


# ---------------------------------------------------------------- core verify, release, import (a made-up kit)
def mini_kit(root, version="1.0.0", pbik="0.29.0", work="0.27.0", files=None):
    root = pathlib.Path(root)
    (root / "tools" / "pbik" / "pbikit").mkdir(parents=True, exist_ok=True)
    (root / "tools" / "pbik" / "pbikit" / "__init__.py").write_text(f'__version__ = "{pbik}"\n', encoding="utf-8")
    (root / "CLAUDE.md").write_text("# kit\n", encoding="utf-8")
    (root / "VERSIONS.md").write_text(f"# Versions\n\n## Releases\n\n| v{version} | 2026-11-28 | patch | {pbik} | x | y |\n",
                                      encoding="utf-8")
    (root / "MERGE-NOTES.md").write_text(f"**Last work kit version: pbik {work}**\n", encoding="utf-8")
    (root / ".gitignore").write_text("kit.local.json\n.pbik/\nprojects/\nreleases/\n", encoding="utf-8")
    for rel, text in (files or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=root, capture_output=True)
    return root


class CoreRecord(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.lines = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def say(self, x):
        self.lines.append(x)

    def release(self, name="src", **kw):
        src = mini_kit(self.tmp / name, files={"docs/a.md": "a\n", "docs/old.md": "old\n",
                                               "layers/example/layer.json": "{}\n", "layers/acme/layer.json": "{}\n"},
                       **kw)
        CO.mark_source(src)
        zf, man = CO.release(src, out=self.say)
        return src, zf, man

    def test_manifest_and_verify(self):
        src, zf, man = self.release()
        self.assertIn("docs/a.md", man["files"])
        self.assertIn("layers/example/layer.json", man["files"], "the example layer ships with the core")
        self.assertNotIn("layers/acme/layer.json", man["files"], "a company layer is never core")
        self.assertEqual(CO.verify(src, out=self.say), 0)
        (src / "docs" / "a.md").write_bytes(b"a\r\n")
        self.assertEqual(CO.verify(src, out=self.say), 0, "line endings don't count")
        (src / "docs" / "a.md").write_text("changed\n", encoding="utf-8")
        (src / "docs" / "new.md").write_text("n\n", encoding="utf-8")
        (src / "layers" / "acme" / "x.md").write_text("layer edit\n", encoding="utf-8")
        d = CO.drift(src)
        self.assertEqual((d["changed"], d["added"]), (["docs/a.md"], ["docs/new.md"]))
        (src / ".pbik" / "core-source").unlink()
        self.lines = []
        self.assertEqual(CO.verify(src, out=self.say), 1)
        text = "\n".join(self.lines)
        self.assertIn("docs/a.md (changed)", text)
        self.assertIn("bring-home list", text)

    def test_release_must_be_above_the_work_kit(self):
        src = mini_kit(self.tmp / "w", pbik="0.27.0", work="0.27.0")
        CO.mark_source(src)
        with self.assertRaises(CO.CoreError):
            CO.release(src, out=self.say)
        src2 = mini_kit(self.tmp / "n")
        with self.assertRaises(CO.CoreError):
            CO.release(src2, out=self.say)          # not where the core is made

    def test_release_zip_and_changelog(self):
        src, zf, man = self.release()
        with zipfile.ZipFile(zf) as z:
            names = z.namelist()
        self.assertIn("_release/CHANGELOG.md", names)
        self.assertIn("core-manifest.json", names)
        self.assertTrue((zf.parent / f"pbip-kit-core-1.0.0.manifest.json").exists())

    def test_import_replaces_wholesale_and_keeps_layers(self):
        src, zf, _ = self.release()
        kit = self.tmp / "company"
        shutil.copytree(src, kit, ignore=shutil.ignore_patterns(".pbik", "releases"))
        (kit / "layers" / "acme" / "rules.md").write_text("company\n", encoding="utf-8")
        (kit / "projects").mkdir()
        (kit / "projects" / "p.txt").write_text("p\n", encoding="utf-8")
        (kit / "kit.local.json").write_text('{"layer": "acme"}\n', encoding="utf-8")
        # the next core: a.md changed, old.md gone, b.md new
        (src / "docs" / "a.md").write_text("a2\n", encoding="utf-8")
        (src / "docs" / "old.md").unlink()
        (src / "docs" / "b.md").write_text("b\n", encoding="utf-8")
        (src / "VERSIONS.md").write_text((src / "VERSIONS.md").read_text(encoding="utf-8")
                                         + "| v1.0.1 | 2026-11-29 | patch | 0.29.0 | x | y |\n", encoding="utf-8")
        zf2, _ = CO.release(src, out=self.say)
        with Env("none"):
            self.assertEqual(CO.import_release(zf2, kit, dry_run=True, tests=False, out=self.say), 0)
            self.assertTrue((kit / "docs" / "old.md").exists(), "a dry run changes nothing")
            self.assertEqual(CO.import_release(zf2, kit, tests=False, out=self.say), 0)
        self.assertEqual((kit / "docs" / "a.md").read_text(encoding="utf-8"), "a2\n")
        self.assertFalse((kit / "docs" / "old.md").exists(), "never blends: an old core file is removed")
        self.assertTrue((kit / "docs" / "b.md").exists())
        self.assertEqual((kit / "layers" / "acme" / "rules.md").read_text(encoding="utf-8"), "company\n")
        self.assertTrue((kit / "projects" / "p.txt").exists())
        self.assertIn("acme", (kit / "kit.local.json").read_text(encoding="utf-8"))
        self.assertEqual(CO.read_manifest(kit)["version"], "1.0.1")
        self.assertEqual(len(list((kit / ".pbik" / "core-backups").glob("*.zip"))), 1)
        with Env("none"):
            with self.assertRaises(CO.CoreError):
                CO.import_release(zf, kit, tests=False, out=self.say)       # older: refused without --allow-older

    def test_import_refuses_local_core_edits(self):
        src, zf, _ = self.release()
        kit = self.tmp / "company"
        shutil.copytree(src, kit, ignore=shutil.ignore_patterns(".pbik", "releases"))
        (kit / "docs" / "a.md").write_text("edited at the company\n", encoding="utf-8")
        self.lines = []
        with Env("none"):
            self.assertEqual(CO.import_release(zf, kit, tests=False, out=self.say), 1)
        self.assertIn("docs/a.md (changed)", "\n".join(self.lines))
        self.assertEqual((kit / "docs" / "a.md").read_text(encoding="utf-8"), "edited at the company\n")

    def test_tampered_or_unsafe_zip_refused(self):
        src, zf, _ = self.release()
        bad = self.tmp / "bad.zip"
        with zipfile.ZipFile(zf) as z, zipfile.ZipFile(bad, "w") as o:
            for n in z.namelist():
                o.writestr(n, b"tampered\n" if n == "docs/a.md" else z.read(n))
        with self.assertRaises(CO.CoreError):
            CO.read_release(bad)
        evil = self.tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as o:
            o.writestr("../outside.txt", "x")
        with self.assertRaises(CO.CoreError):
            CO.read_release(evil)

    def test_first_import_needs_first(self):
        src, zf, _ = self.release()
        kit = mini_kit(self.tmp / "old", files={"docs/a.md": "work's own\n", "docs/work-only.md": "w\n",
                                                "layers/acme/layer.json": "{}\n"})
        with Env("none"):
            self.assertEqual(CO.import_release(zf, kit, tests=False, out=self.say), 1)
            self.assertEqual(CO.import_release(zf, kit, first=True, tests=False, out=self.say), 0)
        self.assertFalse((kit / "docs" / "work-only.md").exists())
        self.assertTrue((kit / "layers" / "acme" / "layer.json").exists())
        self.assertEqual(CO.verify(kit, out=self.say), 0)


class KitCoreRecord(unittest.TestCase):
    def test_kit_core_matches_its_release(self):
        """This kit's core matches core-manifest.json. Where the core is made, unreleased edits are expected (they
        are listed, not failed); anywhere else a changed core file fails here and says where the change belongs."""
        from pbikit import projectsetup as PS
        if PS.kind(KIT) == "project":
            self.skipTest("a report project: the core check is for the kit")
        lines = []
        code = CO.verify(KIT, out=lines.append)
        if code and CO.is_source(KIT) and CO.read_manifest(KIT):
            return
        self.assertEqual(code, 0, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
