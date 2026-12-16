"""Self-help (v1.13): the project's progress and log, and the phrases a person uses when something is off.

    pbik continue                "continue my report": exactly where it stopped, from the progress file
    pbik log [--last N]          what ran, what failed, when (no data values)
    pbik diagnose                "something's wrong": setup, report or the last error, and the fix to run
    pbik went-wrong              "what went wrong?": the last failure in plain words
    pbik health [<Report>]       "check my report": slicers, blank visuals, model drift, export rule, Desktop
                                 version, base theme
    pbik fix <setup|build|theme> run the fix, then its check again: "fixed" only when the check is green; two tries,
                                 then it stops and writes a problem report
    pbik problem-report          "report a problem": one file with the setup report, the error, versions and steps,
                                 stripped of data, names and paths

Files (per project, never data values): .pbik/log.jsonl (every pbik command: when, which, exit, the plain problem),
design/progress.md (the stage, approvals, what's left; rewritten by `continue` and after each save), .pbik/attempts.json
(fix tries). Some things can't be fixed from here (an IT block, missing access, a tenant setting, a licence): they are
recognised and the message to send is given instead of a third try.
"""
import datetime, getpass, json, os, pathlib, re, subprocess, sys

from . import layers as LY

KIT = pathlib.Path(__file__).resolve().parents[3]
LOG = pathlib.Path(".pbik") / "log.jsonl"
ATTEMPTS = pathlib.Path(".pbik") / "attempts.json"
PROGRESS = pathlib.Path("design") / "progress.md"
MAX_TRIES = 2
NOT_HERE = [("an IT block", r"(?i)blocked|group policy|applocker|not allowed by your organi[sz]ation|smartscreen"),
            ("missing access", r"(?i)access (is )?denied|unauthori[sz]ed|\b401\b|\b403\b|forbidden|no permission"),
            ("a tenant setting", r"(?i)tenant|admin portal|not enabled for your organi[sz]ation"),
            ("a licence", r"(?i)licen[cs]e|pro or premium|premium per user|capacity required")]
QUIET = {"status", "log", "continue", "went-wrong", "diagnose", "versions"}


# ---------------------------------------------------------------- the log (no data values)
def scrub(text, root=None):
    """Remove paths, names, emails and long numbers from a line that leaves the machine or the project."""
    t = str(text or "")
    t = re.sub(r"(?i)[a-z]:[\\/][^\s'\"<>|]*", "<path>", t)
    t = re.sub(r"(?:/Users|/home)/[^\s'\"<>|]*", "<path>", t)
    t = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", t)
    names = set()
    try:
        names.add(getpass.getuser())
    except Exception:                    # noqa: BLE001
        pass
    for k in ("USERNAME", "USERDOMAIN", "COMPUTERNAME"):
        if os.environ.get(k):
            names.add(os.environ[k])
    try:
        names.add(subprocess.run(["git", "config", "user.name"], capture_output=True, text=True).stdout.strip())
    except OSError:
        pass
    for n in sorted((x for x in names if x and len(x) >= 3), key=len, reverse=True):
        t = re.sub(re.escape(n), "<name>", t, flags=re.I)
        for part in n.split():
            if len(part) >= 3:
                t = re.sub(rf"\b{re.escape(part)}\b", "<name>", t, flags=re.I)
    if root:
        from . import asks as AS
        for field in _model_names(root):
            t = re.sub(rf"(?<![\w]){re.escape(field)}(?![\w])", "<field>", t)
    t = re.sub(r"(?<![\d.v])\d{4,}(?:[.,]\d+)?(?![\d.])", "<number>", t)
    return t


def _model_names(root):
    out = set()
    for f in pathlib.Path(root).glob("*.SemanticModel/definition/tables/*.tmdl"):
        try:
            for m in re.finditer(r"^\s*(?:table|column|measure)\s+'?([^'=\n]+?)'?\s*(?:=|$)",
                                 f.read_text(encoding="utf-8"), re.M):
                if len(m.group(1).strip()) >= 3:
                    out.add(m.group(1).strip())
        except OSError:
            continue
    return sorted(out, key=len, reverse=True)


EXTRA = {}         # v1.13.7: counts and times a command adds to its log line (numbers only, never values)


def record(root, words, code, problem="", seconds=None):
    """One log line per pbik command (the CLI writes it): no arguments, no values, the problem scrubbed. v1.13.7: the
    time it took, and what a command put in EXTRA (synth make: tables, measures OK / blank, dependencies, time)."""
    root = pathlib.Path(root)
    if not (root / "design").is_dir() or (words and words[0] in QUIET):
        return
    f = root / LOG
    f.parent.mkdir(parents=True, exist_ok=True)
    line = {"when": datetime.datetime.now().isoformat(timespec="seconds"), "command": " ".join(words[:2]),
            "exit": code}
    if seconds is not None:
        line["seconds"] = round(seconds, 1)
    for k, v in EXTRA.items():
        if isinstance(v, (int, float, str)) and not isinstance(v, bool):
            line[k] = v
    EXTRA.clear()
    if code and problem:
        line["problem"] = scrub(problem, root)[:300]
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False) + "\n")


def read_log(root, last=None):
    f = pathlib.Path(root) / LOG
    try:
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        rows = []
    return rows[-last:] if last else rows


def last_failure(root, resolved=False):
    """The last failure still standing: one whose command worked on a later try doesn't count (v1.13.1). With
    resolved=True: the last failure that later worked, or None."""
    ok_after, standing, done = set(), None, None
    for r in reversed(read_log(root)):
        cmd = r.get("command")
        if not r.get("exit"):
            ok_after.add(cmd)
        elif cmd in ok_after:
            done = done or r
        else:
            standing = standing or r
    return done if resolved else standing


# ---------------------------------------------------------------- progress ("continue my report")
def progress(root):
    from . import status as ST, asks as AS
    root = pathlib.Path(root)
    st = ST.read(root)
    done = st.get("done") or []
    nxt = ST.next_stage(done) if hasattr(ST, "next_stage") else None
    lines = [f"# Progress: {root.name}", "",
             f"- Route: {st.get('route', 'not chosen yet')}",
             f"- Done: {', '.join(done) if done else 'nothing yet'}",
             f"- Next: {nxt or 'finished'}"]
    gl = root / ".pbik" / "gates.log"
    appr = []
    for g in sorted((root / "design" / "reviews").glob("approvals*.md")) + ([gl] if gl.exists() else []):
        appr += [x.strip("- ") for x in g.read_text(encoding="utf-8").splitlines() if x.strip()][-5:]
    lines.append(f"- Approvals: {len(appr)} recorded" + (f" (last: {appr[-1][:80]})" if appr else ""))
    open_q = [q for q in AS.read(root)["questions"] if q.get("answer") is None]
    lines.append(f"- Open questions: {len(open_q)}" + (": " + "; ".join(q["question"] for q in open_q) if open_q else ""))
    lf = last_failure(root)
    if lf:
        lines.append(f"- Last problem: {lf['command']} at {lf['when'][11:16]}: {lf.get('problem', 'it failed')}")
    left = [s for s in ST.STAGES if s not in done]
    lines.append(f"- Left: {', '.join(left) if left else 'nothing'}")
    (root / PROGRESS).parent.mkdir(parents=True, exist_ok=True)
    (root / PROGRESS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def continue_lines(root):
    lines = progress(root)
    nxt = next((x for x in lines if x.startswith("- Next: ")), "- Next: start")[8:]
    say = [f"Picking up {pathlib.Path(root).name}: next is {nxt}."]
    from .synth import read_json
    from . import reviewloop as RL
    was = read_json(pathlib.Path(root) / RL.STATE) or {}
    if was.get("notRun"):                                # v1.13.23: it stopped before writing anything
        how = "`pbik synth run`" if was["notRun"] == "synth run" else "`pbik build`"
        say.append(f"The last step stopped before it changed anything, because Desktop had unsaved changes. First: {how} again, the same way.")
    elif (pathlib.Path(root) / RL.TRIAL).is_file():      # v1.13.23: stopped from outside in the middle of a fix
        say.append("The last build was stopped in the middle of trying a fix. First: `pbik build` again, the same way: it puts the layout back as it was first.")
    elif was.get("waiting"):                             # v1.13.23: stopped for an open Desktop
        say.append("The last build's check stopped because Desktop was open. First: `pbik review` (picture, comparison, score and fixes).")
    say += [x[2:] for x in lines if x.startswith(("- Open questions: ", "- Last problem: ")) and
            not x.endswith(": 0")]
    return say


# ---------------------------------------------------------------- report health ("check my report")
def _pbik(root, *args, timeout=600):
    r = subprocess.run([sys.executable, str(KIT / "tools" / "pbik" / "pbik.py"), *args], cwd=root, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout + r.stderr)


def health(root, report=None, runner=None):
    """[(ok, item, plain line)]."""
    root = pathlib.Path(root)
    run = runner or (lambda *a: _pbik(root, *a))
    rep = report or next((p.name for p in sorted(root.glob("*.Report"))), None)
    out = []
    if not rep:
        return [(False, "Report", "there is no built report here yet")]
    layout = root / "design" / "specs" / "layout.json"
    code, text = run("validate", rep, *(["--layout", str(layout)] if layout.exists() else []))
    slicer = [ln for ln in text.splitlines() if "slicer" in ln.lower() and ("error" in ln.lower() or "warn" in ln.lower())]
    out.append((not slicer, "Slicers", "fine" if not slicer else f"{len(slicer)} slicer problem(s)"))
    try:
        lay = json.loads(layout.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lay = {}
    blank = [v["id"] for v in lay.get("visuals", []) if v.get("type") not in
             ("shape", "textbox", "image", "actionButton", "group", "basicShape", "pageNavigator", "bookmarkNavigator")
             and not v.get("bindings") and not v.get("decorative") and v.get("type") != "custom"]
    out.append((not blank, "Blank visuals", "none" if not blank else f"{len(blank)} visual(s) show nothing"))
    code_d, text_d = run("bind", "check", rep) if (root / ".pbik" / "bind" / "state.json").exists() else (0, "")
    out.append((code_d == 0, "Model changes", "the report's fields are all in the model" if code_d == 0 else
                "the model changed: some fields the report uses aren't there any more"))
    exp = [ln for ln in text.splitlines() if "export" in ln.lower() and "error" in ln.lower()]
    out.append((not exp, "Exporting pages", "every page exports as it looks" if not exp else
                "a page that is exported uses a visual that can't be"))       # v1.13.1: no kit rule names
    code_p, _ = run("project", "check")
    out.append((code_p == 0, "Desktop version", "this Desktop matches the report's target" if code_p == 0 else
                "this Desktop is newer than the report's target: rebuild before sharing"))
    code_b, _ = run("desktop", "basetheme", "--root", ".")
    out.append((code_b == 0, "Base theme", "fits this Desktop" if code_b == 0 else
                "doesn't fit this Desktop: a rebuild replaces it ('fix my report theme')"))
    errs = re.search(r"(\d+) error\(s\)", text)
    out.append((code == 0, "Report checks", "pass" if code == 0 else f"{errs.group(1) if errs else 'some'} error(s)"))
    return out


# ---------------------------------------------------------------- "something's wrong" and "what went wrong?"
def cannot_fix_here(text):
    for what, pat in NOT_HERE:
        if re.search(pat, text or ""):
            return what
    return None


def message_to_send(what, text, root=None):
    return (f"This needs someone else ({what}), so I won't keep trying. Message to send: \"Hello, the Power BI report "
            f"kit on my laptop stopped with: {scrub(text, root)[:200]}. It looks like {what}. Could you help? "
            "The problem report is attached.\"")


def went_wrong(root):
    lf = last_failure(root)
    if not lf:
        fixed = last_failure(root, resolved=True)
        return ["Nothing is failing in this project." + (
            f" The last failure ('{fixed['command']}' at {fixed['when'][11:16]}) worked on the next try." if fixed
            else "")]
    lines = [f"The last thing that failed was '{lf['command']}' at {lf['when'][11:16]} on {lf['when'][:10]}: "
             f"{lf.get('problem', 'no details')}."]
    w = cannot_fix_here(lf.get("problem", ""))
    lines.append(message_to_send(w, lf.get("problem", ""), root) if w else
                 "Say 'something's wrong' and I'll run the right fix.")
    return lines


def diagnose(root, kit=KIT):
    """(area, plain lines, the fix to run or None)."""
    from . import setup as SU
    rep = SU.last_report(kit) or SU.last_report_anywhere()
    reds = [i for i in (rep or {}).get("items", []) if i["status"] == "red"]
    if rep is None or reds:
        return ("setup", ["Your setup " + ("hasn't been checked yet." if rep is None else
                          f"has {len(reds)} red item(s): " + ", ".join(i["item"] for i in reds) + ".")], "setup")
    lf = last_failure(root)
    if lf and (datetime.datetime.now() - datetime.datetime.fromisoformat(lf["when"])).total_seconds() < 6 * 3600:
        w = cannot_fix_here(lf.get("problem", ""))
        if w:
            return ("last error", went_wrong(root), None)
        fix = "build" if lf["command"].startswith(("build", "validate")) else "theme" if "theme" in lf["command"] \
            else None
        return ("last error", went_wrong(root)[:1], fix)
    bad = [h for h in health(root) if not h[0]]
    if bad:
        return ("report", [f"{n}: {t}" for _, n, t in bad],
                "theme" if any(n == "Base theme" for _, n, _ in bad) else "build")
    return ("nothing", ["I can't find anything wrong: setup is fine, nothing failed recently, the report checks "
                        "pass. Tell me what you see."], None)


# ---------------------------------------------------------------- fixes: re-check, two tries, then stop
def _attempts(root):
    try:
        return json.loads((pathlib.Path(root) / ATTEMPTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_attempts(root, d):
    f = pathlib.Path(root) / ATTEMPTS
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")


def fix(root, what, kit=KIT, actions=None, out=print):
    """Run a fix and its check again. 0 fixed (green), 1 not yet, 2 stopped (two tries, or can't be fixed here)."""
    root = pathlib.Path(root)
    tries = _attempts(root)
    t = tries.get(what, {"tries": 0})
    if t["tries"] >= MAX_TRIES:
        f = problem_report(root, kit, why=f"'{what}' still failing after {MAX_TRIES} tries")
        out(f"I've tried this twice, so I've stopped. I wrote a problem report ({f.name}, {report_place(f)}) to send "
            "to the person who looks after the kit.")
        return 2
    acts = actions or {"setup": lambda: _fix_setup(kit), "build": lambda: _fix_build(root),
                       "theme": lambda: _fix_build(root)}
    if what not in acts:
        out(f"I don't have a fix for {what!r}: say 'something's wrong' and I'll look.")
        return 1
    ok, text = acts[what]()
    if ok:
        tries.pop(what, None)
        _save_attempts(root, tries)
        out("Fixed: the check is green again.")
        return 0
    w = cannot_fix_here(text)
    t["tries"] += 1
    tries[what] = t
    _save_attempts(root, tries)
    if w:
        out(message_to_send(w, text, root))
        problem_report(root, kit, why=w)
        return 2
    if t["tries"] >= MAX_TRIES:
        f = problem_report(root, kit, why=f"'{what}' failed {MAX_TRIES} times")
        out(f"Not fixed after {MAX_TRIES} tries, so I've stopped. The problem report ({f.name}, {report_place(f)}) is ready "
            "to send.")
        return 2
    out(f"Not fixed yet: {scrub(text, root)[:200]}. I can try once more.")
    return 1


def _fix_setup(kit):
    from . import setup as SU
    lines = []
    code, items, _ = SU.run(kit, check_only=False, build=True, desktop=False, out=lines.append)
    reds = [i for i in items if i.status == SU.RED]
    return not reds, "; ".join(f"{i.name}: {i.detail}" for i in reds)


def _fix_build(root):
    rep = next((p.name for p in sorted(pathlib.Path(root).glob("*.Report"))), None)
    layout = pathlib.Path(root) / "design" / "specs" / "layout.json"
    if not rep or not layout.exists():
        return False, "there's no report and plan to build from"
    code, text = _pbik(root, "build", rep, str(layout))
    if code:
        return False, (text.strip().splitlines() or ["the build failed"])[-1]
    code, text = _pbik(root, "validate", rep, "--layout", str(layout))
    return code == 0, "" if code == 0 else (text.strip().splitlines() or ["the checks failed"])[-1]


# ---------------------------------------------------------------- "report a problem"
def problem_report(root, kit=KIT, why=""):
    from . import __version__, setup as SU, status as ST
    root, kit = pathlib.Path(root), pathlib.Path(kit)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    base = SU.reports_folder(kit)
    folder = (base / "Problem reports") if base else (root / ".pbik")
    folder.mkdir(parents=True, exist_ok=True)
    rep = SU.last_report(kit) or SU.last_report_anywhere() or {}      # v1.13.1: the kit's setup, seen from a project
    st = ST.read(root) if (root / "design").is_dir() else {}
    lines = [f"# Problem report ({stamp})", "", f"Why: {why or 'asked for'}", "",
             f"Kit: pbik {__version__}; layer {LY.active(kit) or 'none'}; Windows {os.environ.get('OS', '?')}; "
             f"Python {sys.version.split()[0]}", "",
             "## Setup", "", rep.get("summary", "not checked yet")]
    lines += [f"- {i['status']}: {i['item']}: {i['detail']}" for i in rep.get("items", []) if i["status"] != "green"]
    lines += ["", "## Steps", "", f"Route {st.get('route', '?')}; done: {', '.join(st.get('done') or []) or 'none'}"]
    text = [f"# Problem report ({stamp})"] + [scrub(x, root) for x in lines[1:]]

    def row(r):                          # the time is ours, not data: kept whole; the rest is scrubbed
        rest = f"{r.get('command') or '(unnamed)'} -> exit {r['exit']}" + (f": {r['problem']}" if r.get("problem") else "")
        return f"- {r['when']}: {scrub(rest, root)}"
    lf = last_failure(root)
    fixed = None if lf else last_failure(root, resolved=True)
    text += ["", "## Last failure", "", row(lf) if lf else (row(fixed) + " (worked on a later try)") if fixed
             else "none recorded"]
    text += ["", "## Recent commands", ""] + [row(r) for r in read_log(root, last=25)]
    f = folder / f"problem-report-{stamp}.md"
    f.write_text("\n".join(text) + "\n", encoding="utf-8")
    return f


def report_place(f):
    """Where a problem report went, in plain words (never a path)."""
    return ("in the Problem reports folder of your reports folder" if pathlib.Path(f).parent.name == "Problem reports"
            else "inside this project, in its hidden .pbik folder (no reports folder has been chosen yet)")
