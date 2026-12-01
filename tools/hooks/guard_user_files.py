r"""Never move a user's files (v1.13.2, rule 32): anything outside the project is only ever copied.

In a real-user test the agent "moved" the person's earlier report into the Reference folder instead of copying it.
This check (run by agent_hook.py's model-folder check, before every agent step) blocks:
- a shell command that moves, renames or deletes (mv, move, Move-Item, ren, Rename-Item, rm, del, rmdir,
  Remove-Item, robocopy /MOV or /MOVE) and names a path outside the project folder;
- Edit and Write on a file outside the project folder.
The project folder is the session's folder (CLAUDE_PROJECT_DIR, else the event's cwd). Temp folders, the agent's own
settings (~/.claude) and the kit's per-person folder (~/.pbik) are not the person's files. Copying (cp, copy,
Copy-Item, robocopy without /MOV) is always fine: that is the way to bring a file in.
"""
import os, re

MESSAGE = ("Never move, rename, delete or change the person's files outside this project: copy them in instead "
           "(Copy-Item or cp into the Reference folder). The original stays exactly where it was.")
MOVERS = re.compile(r"(?i)(?:^|[;&|(\s])(mv|move|move-item|mi|ren|rename|rename-item|rni|rm|del|erase|rmdir|rd|"
                    r"remove-item|ri)(?=\s)|robocopy\b[^;&|]*\s/(mov|move)\b")
ABS_PATH = re.compile(r"""(?ix)(?:"([a-z]:[\\/][^"]*)"|'([a-z]:[\\/][^']*)'|([a-z]:[\\/][^\s"';|&]*)|
                          "(/[a-z]/[^"]*)"|'(/[a-z]/[^']*)'|(?<![\w.])(/[a-z]/[^\s"';|&]*)|
                          (~[\\/][^\s"';|&]*))""")


def _norm(p):
    p = os.path.expanduser(p.strip().strip("\"'"))
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)                     # Git Bash /c/x/... -> C:/x/...
    if m:
        p = f"{m.group(1)}:/{m.group(2)}"
    return os.path.normcase(os.path.normpath(p))


def _safe_roots(project):
    roots = [project]
    for v in ("TEMP", "TMP", "PBIK_TEMP", "PBIK_HOME"):
        if os.environ.get(v):
            roots.append(os.environ[v])
    home = os.path.expanduser("~")
    roots += [os.path.join(home, ".pbik"), os.path.join(home, ".claude"), os.path.join(home, ".pbik-tools")]
    return [_norm(r) for r in roots if r]


def outside(path, project):
    p = _norm(path)
    return not any(p == r or p.startswith(r.rstrip("\\/") + os.sep) for r in _safe_roots(project))


def project_dir(event):
    return os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()


def blocked(event):
    tool, inp = event.get("tool_name", ""), event.get("tool_input") or {}
    project = project_dir(event)
    if tool in ("Edit", "Write", "NotebookEdit"):
        f = str(inp.get("file_path") or inp.get("notebook_path") or "")
        return bool(f) and os.path.isabs(os.path.expanduser(f)) and outside(f, project)
    if tool in ("Bash", "PowerShell"):
        cmd = str(inp.get("command", ""))
        if not MOVERS.search(cmd):
            return False
        for m in ABS_PATH.finditer(cmd):
            p = next(g for g in m.groups() if g)
            if outside(p, project):
                return True
    return False
