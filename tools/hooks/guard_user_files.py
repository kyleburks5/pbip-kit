r"""Never move or change a user's files (v1.13.2, rule 32): anything outside the project is only ever copied in.

In a real-user test the agent "moved" the person's earlier report into the Reference folder instead of copying it.
This check (run by agent_hook.py's model-folder check, before every agent step) blocks, for a path outside the project:
- Edit and Write;
- a shell command that moves, renames, deletes or writes it. v1.13.21 (KF-18): shell_changes.py reads what each command
  does to files, so a redirection, sed -i, Set-Content, python -c and a script file that is run are covered too, and a
  word such as "del" or "move" in a search, a message or a text being saved raises no alarm.
The project folder is the session's folder (CLAUDE_PROJECT_DIR, else the event's cwd). Temp folders, the agent's own
settings (~/.claude) and the kit's per-person folder (~/.pbik) are not the person's files. Copying in (cp, copy,
Copy-Item, robocopy without /MOV) is always fine: that is the way to bring a file in. The kit's own released scripts
(core-manifest.json lists each with its fingerprint) aren't read: they have their own rules.

After a block the agent stops and asks the person (MESSAGE): it never tries another way round. A path the command itself
doesn't tell is refused too, whatever it turns out to be: UNKNOWN_MESSAGE asks for it written out in full.
"""
import hashlib, json, os, pathlib, re

import shell_changes as SC

MESSAGE = ("Blocked: this step would move, rename, delete or change a file outside this project. Anything outside is only "
           "ever copied in (Copy-Item or cp into the Reference folder); the original stays exactly as it was. Stop and "
           "ask the person now: say in plain words what you wanted to change and why, and wait for their answer. Never "
           "try it another way (another command, a script, another tool), and don't retry it.")
UNKNOWN_MESSAGE = ("Blocked: this step would change a file, but the path it gives can't be worked out from the command "
                   "(a name that isn't set in the same step, or a list made on the spot), so the check can't tell "
                   "whether it is inside this project. Write every path out in full and run the same step again: the "
                   "check then reads the real path. If that path is outside the project, don't run it: stop and ask the "
                   "person. Never hide a path from this check (in a script, another command or another tool).")
KIT = pathlib.Path(__file__).resolve().parents[2]
WORDS = re.compile(r"(?i)(?:^|[;&|(\s])(mv|move|move-item|mi|ren|rename|rename-item|rni|rm|del|erase|rmdir|rd|"
                   r"remove-item|ri)(?=\s)|robocopy\b[^;&|]*\s/(mov|move)\b|>|\bsed\b|-content\b|out-file")


def _norm(p):
    return os.path.normcase(os.path.normpath(SC.plain_path(str(p).strip().strip("\"'"))))


def _safe_roots(project):
    roots = [project]
    for v in ("TEMP", "TMP", "TMPDIR", "PBIK_TEMP", "PBIK_HOME"):
        if os.environ.get(v):
            roots.append(os.environ[v])
    home = os.path.expanduser("~")
    roots += [os.path.join(home, ".pbik"), os.path.join(home, ".claude"), os.path.join(home, ".pbik-tools"), "/tmp", "/dev"]
    return [_norm(r) for r in roots if r]


def outside(path, project):
    p = _norm(path)
    return not any(p == r or p.startswith(r.rstrip("\\/") + os.sep) for r in _safe_roots(project))


def project_dir(event):
    return os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()


def kit_script(path):
    """A script of the kit exactly as released (its fingerprint is in core-manifest.json)."""
    try:
        rel = pathlib.Path(path).resolve().relative_to(KIT).as_posix()
        want = json.loads((KIT / "core-manifest.json").read_text(encoding="utf-8"))["files"].get(rel)
        data = pathlib.Path(path).read_bytes()
    except (OSError, ValueError, KeyError):
        return False
    return bool(want) and hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == want


def blocked(event):
    """False, or the message that says why the step is refused."""
    tool, inp = event.get("tool_name", ""), event.get("tool_input") or {}
    project = project_dir(event)
    if tool in ("Edit", "Write", "NotebookEdit"):
        f = str(inp.get("file_path") or inp.get("notebook_path") or "")
        return MESSAGE if f and os.path.isabs(os.path.expanduser(f)) and outside(f, project) else False
    if tool in ("Bash", "PowerShell"):
        cmd = str(inp.get("command", ""))
        try:
            res = SC.changes(cmd, event.get("cwd") or project, tool == "PowerShell", exempt=kit_script)
        except Exception:                                # noqa: BLE001  it couldn't be read: the plain rule, never a pass
            return MESSAGE if WORDS.search(cmd) and any(outside(p, project) for p in SC.named_paths(cmd)) else False
        named, unknown = None, False
        for ch in res.changes:
            if ch.lost or ch.unknown:                    # the command itself doesn't tell the path, or the folder it
                unknown = True                           # moved to: refused, never guessed
                continue
            if ch.path is not None:
                if outside(ch.path, project):
                    return MESSAGE
                continue
            if named is None:                            # a script works it out: any outside path the command names
                named = any(outside(p, project) for p in res.named)
            if named:
                return MESSAGE
        return UNKNOWN_MESSAGE if unknown else False
    return False
