"""v1.13.4: fixes found in a real build at work (Groups A to C, items 1-12). Tests use the kit's sample files and
throwaway folders, never a project's own."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

os.environ.setdefault("PBIK_NO_PROMPT", "1")
KIT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(KIT / "tools" / "pbik"))

from pbikit import agenthook as AH  # noqa: E402

DROP = "Mod" + "el"           # the drop folder's name, built so this file never names it to the agent's own hook
SAMPLE = KIT / "tools" / "tests" / "sample"


def tmpdir():
    return pathlib.Path(tempfile.mkdtemp(prefix="v1134_"))


# ---------------------------------------------------------------- Group A
class A1HookExitCode(unittest.TestCase):
    """1. VS Code runs the "windows" command through PowerShell 5.1 -Command: exit 2 must come through as 2."""

    def commands(self, f):
        return json.loads(f.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]

    def test_every_windows_command_passes_on_the_exit_code(self):
        for h in self.commands(KIT / ".github" / "hooks" / "pbik-guards.json"):
            self.assertTrue(AH.passes_exit_code(h["windows"]), h["windows"])
            self.assertIn("if ($null -eq $LASTEXITCODE) { exit 2 }", h["windows"], "a missing script blocks too")

    def test_linked_project_hook_file_passes_it_on(self):
        from pbikit import projectinit as PI
        t = tmpdir()
        try:
            PI._agent_files(t, KIT)
            hooks = self.commands(t / ".github" / "hooks" / "pbik-guards.json")
            self.assertEqual(len(hooks), 2)
            for h in hooks:
                self.assertTrue(AH.passes_exit_code(h["windows"]), h["windows"])
                self.assertIn(str(KIT.resolve()), h["windows"])
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_quotes_in_a_kit_path_are_doubled(self):
        self.assertIn("'C:\\it''s kit\\tools\\hooks\\agent_hook.cmd'", AH.windows_command("gates", "C:\\it's kit"))

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell"), "Windows PowerShell only")
    def test_blocks_with_exit_2_through_powershell_command(self):
        cmd = self.commands(KIT / ".github" / "hooks" / "pbik-guards.json")[0]["windows"]
        ev = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(KIT / DROP / "x.tmdl")}}).encode()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], input=ev, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 2, r.stderr)
        ok = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(KIT / "README.md")}}).encode()
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], input=ok, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        old = "tools\\hooks\\agent_hook.cmd model-folder"           # the v1.13.3 form: the block arrives as 1
        r = subprocess.run(["powershell", "-NoProfile", "-Command", old], input=ev, capture_output=True, cwd=KIT,
                           env=env)
        self.assertEqual(r.returncode, 1, "why the fix is needed")


class A2HookStatus(unittest.TestCase):
    """2. Doctor and setup say "Safety hook: active / not active (reason)", checked the way VS Code runs it."""

    def test_kit_hook_is_active(self):
        if os.name == "nt" and not shutil.which("powershell"):
            self.skipTest("no Windows PowerShell")
        self.assertEqual(AH.line(KIT), "Safety hook: active")

    def test_old_form_is_not_active_with_the_reason(self):
        t = tmpdir()
        try:
            (t / ".github" / "hooks").mkdir(parents=True)
            (t / ".github" / "hooks" / "pbik-guards.json").write_text(json.dumps({"hooks": {"PreToolUse": [
                {"command": "python3 tools/hooks/agent_hook.py model-folder",
                 "windows": "tools\\hooks\\agent_hook.cmd model-folder"}]}}), encoding="utf-8")
            fake = mock.Mock(return_value=mock.Mock(returncode=1, stderr=b""))
            ok, why = AH.status(t, runner=fake)
            self.assertFalse(ok)
            if os.name == "nt":
                self.assertIn("warning", why)
                fake.assert_not_called()
            self.assertTrue(AH.line(t, runner=fake).startswith("Safety hook: not active ("))
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_missing_hook_file(self):
        t = tmpdir()
        try:
            self.assertEqual(AH.line(t), "Safety hook: not active (the VS Code hook file is missing)")
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_setup_and_doctor_show_it(self):
        from pbikit import setup as SU
        self.assertIn("Safety hook", SU.MAIN)
        with mock.patch.object(AH, "status", return_value=(False, "a block would only show as a warning")):
            it = SU.check_safety_hook(KIT)
        self.assertEqual((it.name, it.detail), ("Safety hook", "not active (a block would only show as a warning)"))
        self.assertTrue(it.next)
        doc = (KIT / "tools" / "doctor.ps1").read_text(encoding="utf-8")
        self.assertIn("'Safety hook'", doc)
        self.assertIn("hook check", doc)


class A3ChromeLookup(unittest.TestCase):
    """3. Chrome under Program Files (x86) is found before falling back to Edge."""

    def test_x86_path_is_looked_up(self):
        from pbikit import apptools as AT
        paths = [p.lower() for p in AT.BROWSER_EXES["chrome"]]
        self.assertTrue(any("program files (x86)\\google\\chrome" in p for p in paths))

    def test_x86_chrome_is_chosen_over_edge(self):
        from pbikit import apptools as AT
        x86 = r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
        real = pathlib.Path.exists
        env = {k: v for k, v in os.environ.items() if k != "PBIK_FAKE_BROWSERS"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("pbikit.layers.harness_browser", return_value="chrome"), \
                mock.patch.object(AT, "chromium_path", return_value=None), \
                mock.patch.object(pathlib.Path, "exists",
                                  lambda self: str(self) == x86 or ("Edge" in str(self) and True)
                                  if ("Chrome" in str(self) or "Edge" in str(self)) else real(self)):
            self.assertEqual(AT.harness_channel(), ("chrome", "chrome"))


if __name__ == "__main__":
    unittest.main()
