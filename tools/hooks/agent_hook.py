r"""The kit's safety checks before every agent step, for every agent session type the kit supports (v1.13.2).

    python tools/hooks/agent_hook.py model-folder    the agent never opens the Model folder, reads references only as
                                                     cleaned copies (guard_model_folder.py), and never moves or
                                                     changes a person's files outside the project (guard_user_files.py)
    python tools/hooks/agent_hook.py gates           approval windows: screen-control marker, no key/click drivers
                                                     while a window is open (guard_gates.py)
    python tools/hooks/agent_hook.py count           counts the person's message (count_messages.py); never blocks

Claude Code runs it from .claude/settings.json; VS Code Copilot (Local, Background and other modes) reads the same file
and .github/hooks/pbik-guards.json (agent_hook.cmd on Windows: it finds Python first). The event comes on stdin as
JSON, in Claude Code's shape (tool_name, tool_input, cwd) or Copilot's (toolName, toolInput, Copilot's own tool names
such as read_file or run_in_terminal): both are read.

Exit 0 lets the step run; exit 2 blocks it and the message on stderr says why, in plain words. A broken check never
lets a step through silently: if the check itself can't run (a missing file, an import error, an unreadable event that
names the Model folder), it blocks with the exact cause and the fix, never just "restart".
"""
import json, os, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
CHECKS = ("model-folder", "gates", "count")
# Copilot's (and other agents') tool names, by what they do: terminals run a command; everything else is read by
# scanning every path-like value in the tool's input
TERMINAL = ("run_in_terminal", "runinterminal", "run_command", "runcommand", "terminal", "shell", "bash",
            "powershell", "execute_command", "run_shell_command", "run_task")
COMMAND_KEYS = ("command", "cmd", "commandLine", "command_line", "script", "input")


def plain_block(cause, fix):
    print(f"The kit's safety check stopped this step: {cause}. Fix: {fix}", file=sys.stderr)
    return 2


def normalise(event):
    """Copilot's event in Claude Code's shape: tool_name, tool_input, cwd. Copilot terminal tools become Bash."""
    tool = str(event.get("tool_name") or event.get("toolName") or event.get("tool") or "")
    inp = event.get("tool_input") if "tool_input" in event else event.get("toolInput", event.get("input", {}))
    if isinstance(inp, str):
        try:
            inp = json.loads(inp)
        except ValueError:
            inp = {"command": inp}
    inp = inp if isinstance(inp, dict) else {}
    cwd = str(event.get("cwd") or event.get("workspaceFolder") or os.getcwd())
    low = tool.lower().replace("-", "_").split("__")[-1]
    if tool not in ("Bash", "PowerShell") and (low in TERMINAL or low.endswith("_terminal")):
        cmd = next((str(inp[k]) for k in COMMAND_KEYS if isinstance(inp.get(k), str)), "")
        return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd, "agent_tool": tool}
    return {"tool_name": tool, "tool_input": inp, "cwd": cwd}


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _strings(v)


def model_folder(event, raw):
    import guard_model_folder as G
    ev = normalise(event)
    known = ("Read", "Grep", "Glob", "Edit", "Write", "NotebookEdit", "Bash", "PowerShell")
    if ev["tool_name"] in known:
        hit = G.blocked(ev)
    else:                                   # another agent's tool: any path-like value naming the Model folder
        vals = list(_strings(ev["tool_input"]))
        cwd = ev["cwd"]
        hit = any(G.FOLDER.search(p + "/") for v in vals for p in G._resolved(v, cwd)) and \
            not any("pbik" in v for v in vals)
    if hit:
        print(G.MESSAGE, file=sys.stderr)
        return 2
    if ev["tool_name"] in known and G.reference_read(ev):        # v1.13.2: references as cleaned copies only
        print(G.REF_MESSAGE, file=sys.stderr)
        return 2
    import guard_user_files as U                                # v1.13.2: a person's files are only copied
    why = ev["tool_name"] in known and U.blocked(ev)
    if why:                                                     # v1.13.21: which of the two reasons
        print(why, file=sys.stderr)
        return 2
    return 0


def gates(event, raw):
    import guard_gates as G
    ev = normalise(event)
    return G.decide(ev)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    check = argv[0] if argv else ""
    if check not in CHECKS:
        return plain_block(f"the hook was started without a known check ({check or 'none'})",
                           "use 'model-folder' or 'gates' in the hook settings (.claude/settings.json)")
    sys.path.insert(0, str(HERE))
    if check == "count":                      # a message is never blocked, whatever happens
        try:
            import count_messages
            count_messages.main()
        except Exception:                     # noqa: BLE001
            pass
        return 0
    raw = ""
    try:
        data = sys.stdin.buffer.read() if hasattr(sys.stdin, "buffer") else sys.stdin.read().encode("utf-8")
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):              # PowerShell may pipe UTF-16 ...
            raw = data.decode("utf-16", errors="replace")
        else:                                                   # ... or UTF-8 with a BOM
            raw = data.decode("utf-8-sig", errors="replace")
        raw = raw.lstrip("﻿")
    except (OSError, ValueError) as e:
        return plain_block(f"it couldn't read the step it was asked about ({type(e).__name__})",
                           "start a new chat; if it happens again, run 'check my setup'")
    try:
        event = json.loads(raw) if raw.strip() else {}
        if not isinstance(event, dict):
            event = {}
    except ValueError:
        event = None
    try:
        if event is None:                     # unreadable: block only when it names the Model folder
            import guard_model_folder as G
            if check == "model-folder" and G.FOLDER.search(raw.replace("\\\\", "\\")) and "pbik" not in raw:
                print(G.MESSAGE + " (The check couldn't read this step, so it blocked it.)", file=sys.stderr)
                return 2
            return 0
        return model_folder(event, raw) if check == "model-folder" else gates(event, raw)
    except ImportError as e:
        return plain_block(f"a part of it is missing ({e})",
                           f"make sure the kit's tools/hooks folder is complete ({HERE}); 'update framework' "
                           "restores it")
    except Exception as e:                    # noqa: BLE001  never a silent allow
        return plain_block(f"it failed on its own ({type(e).__name__}: {e})",
                           "run 'something's wrong' in the chat; the problem report has what support needs")


if __name__ == "__main__":
    sys.exit(main())
