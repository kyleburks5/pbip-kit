r"""The kit's safety hook for VS Code Copilot, as VS Code runs it (v1.13.4).

VS Code starts a hook's "windows" command through Windows PowerShell 5.1 with -Command. PowerShell turns a native
program's exit code 2 (block) into 1 unless the command passes it on, and VS Code then treats the block as a warning.
Every "windows" command therefore ends with `; exit $LASTEXITCODE` (windows_command), and the check (status) runs the
hook the same way: powershell -NoProfile -Command, with an event that must be blocked, expecting exit 2.
"""
import json, os, pathlib, shutil, subprocess

KIT = pathlib.Path(__file__).resolve().parents[3]
HOOK_FILE = pathlib.Path(".github") / "hooks" / "pbik-guards.json"
DROP = "Mod" + "el"                 # the drop folder's name, built so this file never names it to the agent's own hook


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def windows_command(check, kit=None):
    """The "windows" command for one check: the kit's own hook file uses the relative path, a linked project the kit's
    full path. The real exit code is passed on (exit 2 blocks); a hook script that can't be found blocks too (PowerShell
    leaves $LASTEXITCODE empty then, which would otherwise exit 0)."""
    cmd = "tools\\hooks\\agent_hook.cmd" if kit is None else str(pathlib.Path(kit) / "tools" / "hooks" /
                                                                     "agent_hook.cmd")
    return f"& {_ps_quote(cmd)} {check}; if ($null -eq $LASTEXITCODE) {{ exit 2 }}; exit $LASTEXITCODE"


def passes_exit_code(cmd):
    return "exit $LASTEXITCODE" in (cmd or "")


def _event(root):
    return json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(pathlib.Path(root) / DROP / "x.tmdl")},
                       "cwd": str(root)}).encode()


def status(root=None, runner=None):
    """(active, reason). Reads the project's hook file and runs its model-folder command as VS Code would."""
    root = pathlib.Path(root or os.getcwd())
    f = root / HOOK_FILE
    if not f.exists():
        return False, "the VS Code hook file is missing"
    try:
        hooks = json.loads(f.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    except (OSError, ValueError, KeyError, TypeError):
        return False, "the VS Code hook file can't be read"
    h = next((x for x in hooks if str(x.get("command", "")).split()[-1:] == ["model-folder"]
              or "model-folder" in str(x.get("windows", ""))), None)
    if not h:
        return False, "the hook file has no Model-folder check"
    if os.name == "nt":
        cmd = h.get("windows") or ""
        if not passes_exit_code(cmd):
            return False, "a block would only show as a warning (the hook doesn't pass on its exit code)"
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if not ps:
            return False, "Windows PowerShell isn't available to run it"
        argv = [ps, "-NoProfile", "-Command", cmd]
    else:
        sh = shutil.which("bash") or shutil.which("sh")
        if not sh:
            return False, "no shell to run it"
        argv = [sh, "-c", h.get("command", "")]
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    try:
        r = (runner or subprocess.run)(argv, input=_event(root), capture_output=True, cwd=str(root), env=env,
                                       timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"it couldn't be started ({e.__class__.__name__})"
    if r.returncode == 2:
        return True, ""
    err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    why = next((ln for ln in err if "Fix:" in ln), "")
    return False, (why.split("stopped this step: ", 1)[-1] if why else
                   f"a test step it should block came back with exit code {r.returncode}, not 2")


def line(root=None, runner=None):
    ok, why = status(root, runner)
    return "Safety hook: active" if ok else f"Safety hook: not active ({why})"
