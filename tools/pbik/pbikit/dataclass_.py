"""Project data classes (public / internal / restricted), the restricted guard, and person-only confirmation.

docs/design/synth-to-live.md. The class is project.json `dataClass` (default internal). Restricted means the report
works on the synthetic model only: while it is bound live, or with no synthetic model in the project, live DAX
queries (run-dax.ps1) and screenshots refuse.
"""
import datetime, json, os, pathlib, sys

CLASSES = ("public", "internal", "restricted")
DEFAULT = "internal"
SYNTH_MARK = "PBIK_Synthetic"


class Refused(Exception):
    """A person-only step was refused (not a person at a terminal, or the typed text didn't match)."""


def project_file(root):
    return pathlib.Path(root) / "design" / "specs" / "project.json"


def read_project(root):
    f = project_file(root)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def data_class(root):
    from .layers import default_class          # v1.12.6: the active layer's default class (project.json wins)
    return read_project(root).get("dataClass") or default_class() or DEFAULT


def set_class(root, cls, ask=None, initial=False):
    """Set dataClass. Lowering it (restricted -> internal, ...) is person-only; a brand-new project's first class
    (initial, the person's own words when they asked for the project) lowers nothing (v1.13.1)."""
    if cls not in CLASSES:
        raise ValueError(f"data class must be one of {', '.join(CLASSES)}")
    old = data_class(root)
    if not initial and CLASSES.index(cls) < CLASSES.index(old):
        confirm(f"Lower the data class from {old} to {cls}?", cls.upper(), ask)
    f = project_file(root)
    d = read_project(root)
    d["dataClass"] = cls
    d.pop("classSource", None)                  # v1.13: a stated class replaces "not known"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    return old


def bind_state(root):
    f = pathlib.Path(root) / ".pbik" / "bind" / "state.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def is_synthetic(model_folder):
    if not model_folder:
        return False
    f = pathlib.Path(model_folder) / "definition" / "model.tmdl"
    return f.exists() and SYNTH_MARK in f.read_text(encoding="utf-8")


def synthetic_models(root):
    return [p for p in pathlib.Path(root).glob("*.SemanticModel") if is_synthetic(p)]


# v1.13.3: the one thing the live lock allows: the known-number check, one measure reference compared on this
# machine (run-dax.ps1 -Known: the value goes to a window on the person's screen; the agent gets only the verdict)
MEASURE_REF = __import__("re").compile(r"^\s*(?:'(?:[^']|'')+'|[A-Za-z_][\w ]*)?\[[^\[\]]+\]\s*$")


def known_number_guard(root, measure):
    """None when the known-number check may run (the report is live, and `measure` is one measure reference and
    nothing else), else the reason."""
    st = bind_state(root)
    if not (st and st.get("mode") == "live"):
        return "the number check runs only right after going live"
    if MEASURE_REF.match(str(measure or "")) or _filtered_ok(root, str(measure or "")):
        return None
    return "the number check reads one measure (like [Revenue]) and nothing else"


# v1.13.22: a key visual's number on its own filters: CALCULATE ( one measure reference, or the formula of one of the
# report's own measures exactly as the report defines it, then only TREATAS ( { literals }, Table[Column] ) filters )
_LIT = r'(?:"(?:[^"]|"")*"|-?\d+(?:\.\d+)?|TRUE|FALSE)'
_COL = r"(?:'(?:[^']|'')+'|[A-Za-z_][\w ]*)\[[^\[\]]+\]"
_TREAT = rf"TREATAS \( \{{ {_LIT}(?:, {_LIT})* \}}, {_COL} \)"
FILTERED = __import__("re").compile(rf"^\s*CALCULATE \( (?P<inner>.+?)(?P<f>(?:, {_TREAT})*) \)\s*$", 16)


def _filtered_ok(root, text):
    m = FILTERED.match(text)
    if not m:
        return False
    inner = m.group("inner").strip()
    if MEASURE_REF.match(inner):
        return True
    try:
        from . import synthreport as RP
        lay = json.loads((pathlib.Path(root) / "design" / "specs" / "layout.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lay = {}
    try:
        ms = RP.gather(root, lay if isinstance(lay, dict) else {})
    except Exception:                                    # noqa: BLE001  unreadable: refused
        return False
    return any((m_.get("expression") or "").strip() == inner for m_ in ms.values())


def guard(root, action, measure=None):
    """None when `action` (dax, screenshot, audit, known-number) may run, else the reason it may not."""
    if action == "known-number":                # v1.13.3: exactly this, and nothing else, passes the live lock
        return known_number_guard(root, measure)
    from . import projects as PJ                # v1.13: privacy mode (route A) and the screenshot policy
    if PJ.privacy_mode(root):
        return (f"privacy mode: this report is built on your own data, so no {action} "
                "(no screenshots, no data values, no queries)")
    why = _class_guard(root, action)            # the class guard first (its own words), then the screenshot policy
    if why or action != "screenshot":
        return why
    ok, why = PJ.screenshots_allowed(root)
    return None if ok else why


LOCKED = ("the report is bound to the live model ({model}), so it is locked: no queries, audits or screenshots "
          "until a person switches it back to the made-up model (the 'Back to the synthetic model' window)")


def live_locked(root):
    """v1.13.2: the lock after going live on guarded data (restricted, a class the layer guards, or a model holding a
    name on the layer's restricted-data list): the reason, or None. Only a person lifts it (bind-local window)."""
    from . import layers as LY
    st = bind_state(root)
    if not (st and st.get("mode") == "live"):
        return None
    cls = data_class(root)
    if cls in LY.guarded_classes() or read_project(root).get("classSource") == "unknown" or             LY.restricted_matches(root):
        return LOCKED.format(model=st.get("model") or "the published model")
    return None


def _class_guard(root, action):
    from . import layers as LY                  # v1.12.6: a layer may guard more classes, and names restricted data
    locked = live_locked(root)
    if locked:
        return f"{data_class(root)} data: {locked}"
    cls = data_class(root)
    hits = LY.restricted_matches(root) if cls != "restricted" else []
    if cls not in LY.guarded_classes() and not hits:
        return None
    if cls != "restricted":
        why = (f"restricted data ({', '.join(hits[:3])}, on the layer's restricted-data list)" if hits else
               f"{cls} project (the layer keeps {cls} reports on the made-up model for screenshots and DAX)")
        if not synthetic_models(root):
            return f"{why}: no synthetic model (`pbik synth run`), so no {action}"
        return None
    if not synthetic_models(root):
        return f"restricted project: no synthetic model (`pbik synth run`), so no {action}"
    return None


def made_up_only(root):
    """True when queries and screenshots may only ever see the made-up model (run-dax.ps1 then checks the open
    model carries the PBIK_Synthetic mark: v1.13.2)."""
    from . import layers as LY
    return data_class(root) in LY.guarded_classes() or read_project(root).get("classSource") == "unknown" or         bool(LY.restricted_matches(root))


# v1.13.2: environment variables any agent's shell sets. A person answers person-only steps in a terminal of their
# own (Windows Terminal, PowerShell): never in an editor's or agent's terminal, where an agent could type the answer.
AGENT_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "TERM_PROGRAM", "VSCODE_PID", "VSCODE_IPC_HOOK_CLI",
             "VSCODE_GIT_IPC_HANDLE", "VSCODE_INJECTION", "GITHUB_COPILOT", "COPILOT_AGENT", "COPILOT_CLI",
             "CURSOR_TRACE_ID", "CURSOR_AGENT", "AIDER", "CODEX_SANDBOX", "CLINE_ACTIVE", "WINDSURF", "PBIK_AGENT")
# v1.13.2: tests never read the terminal (tools/run_tests.py sets this; so does every test file's runner)
NO_PROMPT = "PBIK_NO_PROMPT"


def agent_terminal(env=None):
    """The name of the agent or editor terminal this runs in, or None. TERM_PROGRAM counts only for editors
    (vscode, cursor ...); Windows Terminal and a plain console set none of these."""
    env = os.environ if env is None else env
    for k in AGENT_ENV:
        v = env.get(k)
        if not v:
            continue
        if k == "TERM_PROGRAM" and v.lower() in ("windows_terminal", "apple_terminal", "iterm.app", "wezterm",
                                                 "tmux", "screen", "alacritty", "ghostty", "kitty"):
            continue
        return f"{k}={v}" if k == "TERM_PROGRAM" else k
    return None


def under_test():
    """True inside the kit's tests: they must never wait for a person."""
    return bool(os.environ.get(NO_PROMPT)) or test_program()


def test_program():
    """True when the program that runs is itself a test (never for `pbik` started by one)."""
    main = pathlib.Path(sys.argv[0] if sys.argv and sys.argv[0] else "").name.lower()
    return main.startswith("test_") or main in ("pytest", "py.test", "unittest") or "unittest" in main


def person_present():
    """True only when a person is at a terminal of their own: stdin is a TTY, no agent or editor terminal, not a test.
    Any doubt counts as an agent (v1.13.2: a Copilot terminal in VS Code used to count as a person)."""
    if under_test() or agent_terminal():
        return False
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def confirm(prompt, expected, ask=None):
    """Ask a person to type `expected` (case-sensitive). `ask` (tests, the approval window) replaces the terminal
    prompt. Empty input, end of input or an interrupted prompt is "no"."""
    if ask is None:
        if not person_present():
            where = agent_terminal()
            raise Refused("person-only step: a person approves it in the approval window, or types it in a terminal "
                          "of their own (an agent can't approve it" + (f"; this is an agent's terminal: {where}"
                                                                         if where else "") + ")")
        ask = input
    try:
        got = ask(f"{prompt}\nType {expected} to confirm: ")
    except (EOFError, KeyboardInterrupt, OSError):
        got = ""
    got = (got or "").strip()
    if not got:
        raise Refused("not confirmed (nothing was typed: that counts as no)")
    if got != expected:
        raise Refused(f"not confirmed (expected {expected!r})")
    return True


def stamp(by):
    if not (by or "").strip():
        raise Refused("--by <name> is required")
    return {"by": by.strip(), "date": datetime.date.today().isoformat()}
