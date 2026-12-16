"""pbik desktop state | reload | screenshot: a thin wrapper over .claude/scripts/pbi-bridge.ps1 (Desktop Bridge).

If PowerShell, the script or the bridge pipe isn't there, pbik says so and exits with code 3 (no traceback), so a
caller can tell "couldn't check" from "clean". reload refuses while Desktop reports unsaved changes.

Unsaved changes (v1.13.23): an unsaved mark found at the start of a step is a person's edit, whatever the kit did in an
earlier one: nothing is reloaded or closed, and the person is told UNSAVED. The kit's own marks (Desktop's on opening,
its recalculation, its reload) count as its own only in a window this very run opened itself and saw clean right after
opening (`claim`, kept in memory, never on disk); `settle` then ends the step clean: closed, and opened fresh. A window
that marks itself on opening is never closed by the kit: the person saves it (or closes it), and the next step goes on.
A check that fails or isn't answered is never "clean" (`edited`): the window is left alone and the person is told.
Exit codes: 0 ok, 3 bridge not available, 4 unsaved changes (state --fail-if-dirty, reload), 5 Desktop still
opening after the wait (say "still opening", never "not ready").
"""
import contextlib, io, json, os, pathlib, shutil, subprocess, sys, time

UNAVAILABLE, DIRTY = 3, 4
UNSAVED = "Desktop has unsaved changes. Save, or close without saving, then type continue."
HANDS_OFF = "Don't edit the report window the kit opens until the summary appears, or your edits could be lost."
OTHER = "Desktop has something else open. Save it if you need to and close Desktop, then type continue."
DIRTY_KEYS = ("isdirty", "dirty", "hasunsavedchanges", "unsavedchanges", "unsaved", "ismodified", "modified")


def find_bridge(start=None):
    p = pathlib.Path(start or os.getcwd()).resolve()
    for d in [p, *p.parents, pathlib.Path(__file__).resolve().parents[3]]:       # v1.13.2: a linked project uses the kit's
        f = d / ".claude" / "scripts" / "pbi-bridge.ps1"
        if f.exists():
            return f
    return None


def unavailable(msg, check_version=False):
    print(f"Desktop bridge not available: {msg}")
    if check_version:                   # roadmap gap 23: say when this Desktop can't reload external changes at all
        from . import versions as V
        issue = V.reload_issue(os.environ.get("PBIK_DESKTOP_VERSION") or V.detect_desktop())
        print(issue or "It needs the August 2026 Desktop or later with the preview option \"Detect and reload "
                       "external PBIP changes\" turned on (Options > Preview features, then restart).")
    sys.exit(UNAVAILABLE)


NOT_READY = 5
READY_WAIT = float(os.environ.get("PBIK_DESKTOP_WAIT", "300"))     # seconds to wait for Desktop to finish opening


def opening_file(root="."):
    return pathlib.Path(root) / ".pbik" / "desktop-opening.txt"


_OPENED_AT = [0.0]                               # this process opened Desktop (setup's test report: another folder)


def just_opened(root=".", within=None):
    """True when `pbik desktop open` started Desktop in the last few minutes (its bridge pipe may not exist yet)."""
    import time
    if time.time() - _OPENED_AT[0] < (within or READY_WAIT):
        return True
    f = opening_file(root)
    try:
        return time.time() - float(f.read_text(encoding="utf-8").strip()) < (within or READY_WAIT)
    except (OSError, ValueError):
        return False


def _call(ps, script, action, args):
    pid = os.environ.get("PBIK_DESKTOP_PID")     # v1.13.2: two Desktops open: the one to talk to
    extra = ["-ProcessId", str(int(pid))] if pid and pid.isdigit() else []
    r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-File", str(script), action, *args, *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    return r.returncode, r.stdout or "", (r.stdout or "") + (r.stderr or "")


def _not_ready(low, opening):
    """Desktop is up but still opening: the bridge says HostNotReady, or (right after `desktop open`) no pipe yet."""
    if "hostnotready" in low or "not ready to accept" in low:
        return True
    if ("task was cancelled" in low or "-32800" in low) and desktop_open():
        return True                              # v1.13.1: Desktop is up but still loading the report
    no_pipe = "no desktop bridge pipe" in low or "pipe" in low and ("timeout" in low or "not found" in low)
    return bool(opening and no_pipe and desktop_open())


def run(action, *args, bridge=None, wait=None, sleep=None):
    """Run one bridge action. While Desktop is still opening, wait (up to PBIK_DESKTOP_WAIT seconds) with a plain
    "Still waiting for Power BI Desktop to finish opening" line every 30 seconds, instead of failing "not ready"
    (walkthrough fix 4)."""
    import time
    from . import progress as PR
    script = pathlib.Path(bridge) if bridge else find_bridge()
    if not script or not script.exists():
        unavailable("the kit's Desktop connection script is missing from this project")
    ps = shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh")
    if not ps:
        unavailable("PowerShell is not on PATH")
    wait = READY_WAIT if wait is None else wait
    sleep = sleep or time.sleep
    end = time.monotonic() + wait
    with PR.still("waiting for Power BI Desktop to finish opening"):
        while True:
            code, stdout, out = _call(ps, script, action, args)
            low = out.lower()
            if code == 0 or not _not_ready(low, just_opened(within=120)) or time.monotonic() >= end:
                break
            sleep(3)
    if code != 0:
        if _not_ready(low, just_opened(within=120)):
            print("Power BI Desktop is still opening the report. I'll try again in a moment.")
            sys.exit(NOT_READY)
        if "no desktop bridge pipe" in low or "pipe" in low and ("timeout" in low or "not found" in low):
            unavailable("Power BI Desktop is not open, or its Desktop Bridge preview is off", check_version=True)
        if "running scripts is disabled" in low or "execution polic" in low:
            unavailable("Windows settings block the kit's Desktop connection script (PowerShell's execution policy)")
        if "multiple desktop instances" in low:
            unavailable("several Power BI Desktop windows are open; close all but one")
        print(plain_desktop_error(out))
        for ln in out.strip().splitlines()[:20]:         # for the agent only (pbik --report json keeps it apart)
            print("[raw] " + ln)
        sys.exit(code)
    return stdout


DESKTOP_ERRORS = [
    (r"unsaved|dirty", "Power BI Desktop has unsaved changes"),
    (r"no (report|file) (is )?open|no active (report|document)", "Power BI Desktop has no report open"),
    (r"page .*not found|unknown page|no such page", "that page isn't in the report Desktop has open"),
    (r"access (is )?denied|unauthori[sz]ed", "Windows refused the connection to Power BI Desktop"),
    (r"time(d)? ?out", "Power BI Desktop didn't answer in time"),
    (r"not ready|busy|loading", "Power BI Desktop is busy"),
    (r"out of memory|insufficient memory", "Power BI Desktop ran out of memory"),
    (r"schema|invalid json|failed to (load|parse)", "Power BI Desktop couldn't read the report files"),
]


def plain_desktop_error(text):
    """A raw Desktop or bridge error in plain words (v1.7 live walkthrough fix 14): never a stack trace."""
    import re as _re
    low = (text or "").lower()
    for pat, said in DESKTOP_ERRORS:
        if _re.search(pat, low):
            return f"error: {said}. I'll check it before going on."
    return ("error: Power BI Desktop couldn't do that step. I'll look at what it said before going on. If Desktop "
            "shows an error box, copy its message (Copy details) and paste it here: Desktop keeps no error log I can "
            "read")


def wait_ready(bridge=None, wait=None, tries=30, pause=3.0):
    """After `desktop open`: wait until Desktop answers (still-opening lines meanwhile). Returns True when ready."""
    for attempt in range(tries):
        try:
            run("state", bridge=bridge, wait=wait)
            return True
        except SystemExit as e:
            if e.code in (NOT_READY, UNAVAILABLE):
                return False
            if attempt + 1 == tries:     # Desktop answers "task cancelled" (exit 1) while it is still loading the report
                raise
            time.sleep(pause)
    return False


def dirty_flag(obj):
    """Find an unsaved-changes flag anywhere in the state JSON (None if the bridge doesn't report one)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in DIRTY_KEYS and isinstance(v, bool):
                return v
        for v in obj.values():
            f = dirty_flag(v)
            if f is not None:
                return f
    elif isinstance(obj, list):
        for v in obj:
            f = dirty_flag(v)
            if f is not None:
                return f
    return None


def state(bridge=None, fail_if_dirty=False, quiet=False):
    raw = run("state", bridge=bridge)
    try:
        st = json.loads(raw)
    except json.JSONDecodeError:
        st = None
    flag = dirty_flag(st) if st is not None else None
    if not quiet:
        print(raw.strip())
        print("\nunsaved changes:", {True: "YES", False: "no", None: "unknown (no flag in the bridge state)"}[flag])
    if fail_if_dirty and flag:
        sys.exit(DIRTY)
    return flag


def look(bridge=None, read_state=None):
    """Desktop's state as it is now, or None when it can't be read (SystemExit when there is no bridge)."""
    try:
        return read_state() if read_state else json.loads(run("state", bridge=bridge))
    except (json.JSONDecodeError, ValueError):
        return None


_OWN = set()                                     # windows whose unsaved marks this very step made itself
_RUN = {}                                        # windows this run opened itself: {pid: seen clean right after opening}


def claim(pids=None):
    """Count the unsaved marks from here on as this step's own, only in a window this run opened itself and saw clean
    right after opening. Any other window's mark stays a person's. Returns True when one was claimed."""
    ok = [p for p in (desktop_pids() if pids is None else pids) if _RUN.get(p) is True]
    _OWN.update(ok)
    return bool(ok)


def marked_itself(pid):
    """True for a window this run opened that wasn't seen clean: Desktop's own mark on opening, as far as the kit knows."""
    return _RUN.get(pid) is False


def own_marks(pid):
    """True while the unsaved marks in this window are the ones the running step made (opening, recalculating,
    reloading). In memory only: the next step, or the next command, takes any unsaved mark for a person's edit."""
    return pid in _OWN


def quiet_after(bridge=None, read_state=None, tries=8, pause=2.0):
    """Right after the kit's own open or reload: Desktop may say "unsaved" for some seconds and then clear it by itself
    (seen in 2.161). Returns the state once it is clean, or the last one read."""
    st = None
    for n in range(tries):
        try:
            st = look(bridge, read_state)
        except SystemExit:
            st = None
        if st is not None and dirty_flag(st) is False:
            return st
        if n + 1 < tries:
            time.sleep(pause)
    return st


def reload(bridge=None, force=False, report=None, root=".", tidy=True):
    """Reload the report from its files. Never while Desktop has unsaved changes or doesn't say (`force` doesn't change
    that). The kit's window from an earlier run is closed and opened again instead: a mark a reload leaves there could
    not be told from a person's. Ends clean (`tidy`): a reload that left its own mark is closed and opened fresh."""
    try:
        st = look(bridge)
    except SystemExit:
        if not is_mine(root):
            raise
        print(UNSAVED)                                    # the kit's window, and no answer: never taken for clean
        sys.exit(DIRTY)
    flag = dirty_flag(st) if st is not None else None
    folder = pathlib.Path(report) if report else next(pathlib.Path(root).glob("*.Report"), None)
    if flag:
        print(UNSAVED)
        sys.exit(DIRTY)
    if flag is None:
        print("Desktop doesn't say whether it has unsaved changes, so I'm not reloading it.")
        print(UNSAVED)
        sys.exit(DIRTY)
    pids = desktop_pids()
    if tidy and folder and len(pids) == 1 and pids[0] not in _RUN and is_mine(root, pids):
        why = close(root, folder, bridge)
        if why:
            print(why)
            sys.exit(DIRTY)
        gone()
        code, lines = open_report(root, folder.with_suffix(".pbip"), bridge=bridge)
        print("\n".join(lines))
        if code:
            sys.exit(code)
        print("Reloaded (closed and opened again).")
        return
    print(run("reload", bridge=bridge).strip())
    if folder:
        after = quiet_after(bridge)
        if after is not None:
            remember_reload(root, folder, after)
            if dirty_flag(after):                         # its own reload's mark
                claim()
                if tidy:
                    print(settle(root, folder, bridge)[1])
    print("Reloaded.")
    print("Reloading resets filters and slicer selections to what the files hold (Microsoft Learn, external editing): "
          "a screenshot now shows the report's default state.")


def desktop_open():
    """True when Power BI Desktop is running (PBIK_DESKTOP_OPEN=1/0 overrides, for tests)."""
    env = os.environ.get("PBIK_DESKTOP_OPEN")
    if env in ("0", "1"):
        return env == "1"
    if os.name != "nt":
        return False
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq PBIDesktop.exe", "/NH"], capture_output=True, text=True,
                           errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return "PBIDesktop.exe" in (r.stdout or "")


def screenshot(page, out, report=None, region=None, scale=1, bridge=None):
    from . import dataclass_ as DC
    from .report import Report
    why = DC.guard(Report(report).path.parent if report else pathlib.Path.cwd(), "screenshot")
    if why:
        print(f"pbik: {why}", file=sys.stderr)
        sys.exit(2)
    page_id = page
    if report:
        hit = Report(report).page_by(page)
        if not hit:
            print(f"pbik: no page {page!r} in {report}")
            sys.exit(2)
        page_id = hit[0]
    pathlib.Path(out).resolve().parent.mkdir(parents=True, exist_ok=True)     # e.g. a new project's _snapshots
    args = ["-PageId", page_id, "-Out", str(pathlib.Path(out).resolve()), "-Scale", str(scale)]
    if region:
        ps = shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh")
        script = pathlib.Path(bridge) if bridge else find_bridge()
        if ps and script and script.exists():
            code, stdout, raw = _call(ps, script, "screenshot", [*args, "-Region", region])
            if code == 0:
                print(stdout.strip())
                return
            if not NO_PAGE_EXACT.search(raw or ""):
                args += ["-Region", region]              # any other error: the usual plain handling below
            else:
                print(PAGE_EXACT_NOTE)
        else:
            args += ["-Region", region]
    print(run("screenshot", *args, bridge=bridge).strip())


# v1.13.4, Desktop 2.155 (work): the bridge has no page-exact capture (report.snapshot.capture/v2); the screenshot is the
# visible canvas (capture v1, with the Filters strip) and review.md says "not page-exact"
NO_PAGE_EXACT = __import__("re").compile(r"(?i)capture/v2|unknown method|method not found|-32601|not supported|"
                                         r"no handler|unrecognized method")
PAGE_EXACT_NOTE = ("note: not page-exact: this Desktop has no page-exact capture (Desktop 2.155), so the screenshot is "
                   "the visible canvas (Filters strip included); say so in review.md. The fidelity check still runs: it "
                   "finds the page in the picture (v1.13.23)")


def capture(page_id, out, region=None, scale=2, bridge=None):
    """v1.13.23 (B2): a picture of the page for the build's own comparison. "page" when this Desktop takes a page-exact
    one; "canvas" when it has none (2.155, 2.157): then the visible canvas, at twice its size so the page keeps its detail."""
    pathlib.Path(out).resolve().parent.mkdir(parents=True, exist_ok=True)
    args = ["-PageId", page_id, "-Out", str(pathlib.Path(out).resolve()), "-Scale", str(scale)]
    ps = shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh")
    script = pathlib.Path(bridge) if bridge else find_bridge()
    if region and ps and script and script.exists():
        code, _, raw = _call(ps, script, "screenshot", [*args, "-Region", region])
        if code == 0:
            return "page"
        if not NO_PAGE_EXACT.search(raw or ""):
            run("screenshot", *args, "-Region", region, bridge=bridge)     # any other error: waited for, or said plainly
            return "page"
    run("screenshot", *args, bridge=bridge)
    return "canvas"


# ---------------------------------------------------------------- closing Desktop (v1.7, decision D1)
VOLATILE = ("time", "timestamp", "date", "now", "elapsed", "uptime", "memory", "lastactivity")


def record_file(root="."):
    return pathlib.Path(root) / ".pbik" / "desktop.json"


def normalise(obj):
    """The bridge state without values that change on their own (times, memory)."""
    if isinstance(obj, dict):
        return {k: normalise(v) for k, v in sorted(obj.items()) if not any(w in k.lower() for w in VOLATILE)}
    if isinstance(obj, list):
        return [normalise(v) for v in obj]
    return obj


def desktop_pids():
    """Process ids of running Power BI Desktop windows (PBIK_DESKTOP_PIDS="1,2" overrides, for tests)."""
    env = os.environ.get("PBIK_DESKTOP_PIDS")
    if env is not None:
        return [int(x) for x in env.split(",") if x.strip()]
    if os.name != "nt":
        return []
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq PBIDesktop.exe", "/NH", "/FO", "CSV"],
                           capture_output=True, text=True, errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for ln in (r.stdout or "").splitlines():
        parts = [p.strip('"') for p in ln.split('","')]
        if len(parts) > 1 and parts[0].lower().startswith("pbidesktop") and parts[1].isdigit():
            out.append(int(parts[1]))
    return out


def files_hash(report_folder):
    """A hash of the report's files on disk (to tell whether Desktop saved since the agent's reload)."""
    import hashlib
    h = hashlib.sha1()
    base = pathlib.Path(report_folder)
    for f in sorted(base.rglob("*")) if base.is_dir() else []:
        if f.is_file() and ".pbi" not in f.parts:
            h.update(str(f.relative_to(base)).encode("utf-8"))
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


def remember_reload(root, report_folder, state_json, pids=None):
    """After the agent's own reload: the state Desktop is in when its only unsaved changes are its reload marks."""
    import datetime
    from .synth import read_json, write_json
    pids = desktop_pids() if pids is None else pids
    was = read_json(record_file(root)) or {}
    kept = {k: was[k] for k in ("opensClean", "numbers") if k in was and was.get("pid") in pids}     # still the same window
    write_json(record_file(root), {**kept, "pid": pids[0] if len(pids) == 1 else None, "state": normalise(state_json),
                                   "files": files_hash(report_folder), "report": str(pathlib.Path(report_folder)),
                                   "at": datetime.datetime.now().isoformat(timespec="seconds")})


def is_mine(root, pids=None):
    """True when the one open window is the one the kit opened for this project (on record)."""
    from .synth import read_json
    pids = desktop_pids() if pids is None else pids
    return len(pids) == 1 and (read_json(record_file(root)) or {}).get("pid") == pids[0]


def start_desktop(pbip):
    if hasattr(os, "startfile"):
        os.startfile(str(pathlib.Path(pbip).resolve()))          # noqa: S606


def open_report(root, pbip, bridge=None, wait=True, start=None, pids=None, ready=None, read_state=None,
                settle=None):
    """Open the report in Desktop once (v1.7 live walkthrough fix 7). Never a second window: when the window the
    kit opened still has it, it is used; when another Desktop window is open, the person is asked. The new window's
    process and its state right after opening (Desktop's own on-open marks) are recorded, so the kit may reload or
    close it later when nothing else changed. Returns (exit code, plain lines)."""
    import datetime, time
    from .dataclass_ import under_test
    from .synth import read_json, write_json
    if start is None and under_test():                   # v1.13.23: no test opens Desktop, whatever it runs
        return 3, ["a test run never opens Desktop"]
    root = pathlib.Path(root)
    pids_now = (pids or desktop_pids)()
    rec = read_json(record_file(root)) or {}
    if pids_now:
        if rec.get("pid") in pids_now and len(pids_now) == 1:
            return 0, ["Power BI Desktop already has the report open (the window I opened): I'll use it."]
        return 4, ["Power BI Desktop is already open in a window I didn't open, so I won't open a second one. "
                   "Save your work there if you need it, close it and say done, and I'll open the report."]
    (start or start_desktop)(pbip)
    opening_file(root).parent.mkdir(parents=True, exist_ok=True)
    opening_file(root).write_text(str(time.time()), encoding="utf-8")
    _OPENED_AT[0] = time.time()
    new = []
    for _ in range(60):                                          # the new process appears within a few seconds
        new = (pids or desktop_pids)()
        if new:
            break
        (settle or time.sleep)(1)
    folder = next(root.glob("*.Report"), None)
    write_json(record_file(root), {"pid": new[0] if len(new) == 1 else None, "opened": True,
                                   "report": str(folder) if folder else None,
                                   "files": files_hash(folder) if folder else None,
                                   "at": datetime.datetime.now().isoformat(timespec="seconds")})
    if len(new) == 1:
        _RUN[new[0]] = False                                     # this run's own window; clean only once seen so
    lines = ["Opening the report in Power BI Desktop."]
    if not wait:
        return 0, lines
    if not (ready or wait_ready)(bridge):
        return NOT_READY, lines + ["Power BI Desktop is still opening the report. I'll check again in a moment."]
    clean = settled_open(root, folder, read_state, bridge)
    return 0, lines + ["Power BI Desktop has the report open." + ("" if clean else " " + MARKS_ITSELF)]


MARKS_ITSELF = ("It says \"unsaved\" already, by itself: this report hasn't been saved in this Desktop version yet. Save it "
                "once, or close it without saving, before the next build: I never reload or close a window with unsaved changes.")


def settled_open(root, folder, read_state=None, bridge=None, tries=8, pause=2.0, open_tries=None):
    """Right after the kit opened its window: wait out Desktop's own start, remember the state and whether it opens this
    report clean (`opensClean`). Marks still there are left for the person: nothing proves whose they are. An unanswered
    check is never clean. Returns True when clean."""
    from .synth import write_json
    rec = remember_open(root, folder, read_state, bridge, **({"tries": open_tries} if open_tries else {}))
    if not rec:
        return False
    if not dirty_flag(rec.get("state")):
        clean = dirty_flag(rec.get("state")) is False
    else:
        st = quiet_after(bridge, read_state, 1 if read_state else tries, pause)
        clean = dirty_flag(st) is False
        if st is not None:
            rec["state"] = normalise(st)
    rec["opensClean"] = clean
    _OWN.discard(rec.get("pid"))
    if rec.get("pid") in _RUN:
        _RUN[rec["pid"]] = clean
    write_json(record_file(root), rec)
    return clean


def needs_numbers(pbip):
    """True when the kit's made-up model has no saved numbers (.pbi/cache.abf), or they are older than the model: Desktop
    then works them out when it opens, under a bar that says "need to be manually refreshed" until a recalculation."""
    from . import dataclass_ as DC
    sm = pathlib.Path(pbip).with_suffix(".SemanticModel")
    if not DC.is_synthetic(sm):
        return False
    cache = sm / ".pbi" / "cache.abf"
    if not cache.is_file():
        return True
    return max((f.stat().st_mtime for f in (sm / "definition").rglob("*") if f.is_file()), default=0) > cache.stat().st_mtime + 60


def with_numbers(root, pbip, report, bridge=None):
    """The kit's own recalculation, for its picture, only in a window this run opened: `settle` must follow."""
    if not any(p in _RUN for p in desktop_pids()) or not needs_numbers(pbip) or not calculate(root, pbip):
        return False
    own_calculation(root, report, bridge)
    return True


def own_calculation(root, report, bridge=None):
    """After `calculate`: wait for the mark it leaves, and remember it as this step's own where it can be (`claim`)."""
    from .synth import write_json
    wait_dirty(bridge)                                    # Desktop marks it a moment later
    rec = remember_open(root, report, bridge=bridge)
    if rec:
        rec["numbers"] = rec.get("pid")
        write_json(record_file(root), rec)
    claim()


def calculate(root, pbip, runner=None, port=None):
    """v1.13.1: a Calculate-only recalculation of the kit's own made-up model right after Desktop opens it (it reads
    no data source), so Desktop doesn't show "calculated objects need to be manually refreshed". Never on the
    person's own model (route A: no queries). Returns a plain line, or None when not done."""
    from . import dataclass_ as DC
    sm = pathlib.Path(pbip).with_suffix(".SemanticModel")
    if not DC.is_synthetic(sm):
        return None
    script = (find_bridge(root) or pathlib.Path()).parent / "calc-model.ps1"
    if not script.exists():
        return None
    if port is None:
        from . import slicerfit as SF
        port = SF.discover_port()
    if not port:
        return None
    ps = shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh")
    run_ = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                                 errors="replace", timeout=600))
    r = run_([ps, "-NoProfile", "-NonInteractive", "-File", str(script), "-Port", str(port)])
    return "Recalculated the made-up model (no data source is read)." if "calculated" in (r.stdout or "") else None


REFRESH_NOTE = ("If you open the report yourself, click Refresh once in Power BI Desktop (Home > Refresh): the "
                "made-up numbers are worked out inside Desktop and read no data source. When I open it for you, I do "
                "this myself.")


def refresh_note(root, name):
    """v1.13.2: the build says Refresh is needed when the made-up model hasn't been calculated in Desktop yet (no
    .pbi/cache.abf beside it): Desktop doesn't calculate a model's tables when a person opens the project by hand, so
    it would show no values. None when it isn't the kit's made-up model, or it was calculated already."""
    from . import dataclass_ as DC
    sm = pathlib.Path(root) / f"{name}.SemanticModel"
    if not DC.is_synthetic(sm) or (sm / ".pbi" / "cache.abf").exists():
        return None
    return REFRESH_NOTE


def wait_dirty(bridge=None, tries=10, pause=1.5, read_state=None):
    """After the kit's own recalculation: wait until Desktop reports it as unsaved (it does a moment later), so the
    state remembered next is the one a later close compares with."""
    for _ in range(tries):
        try:
            st = read_state() if read_state else json.loads(run("state", bridge=bridge))
        except (SystemExit, json.JSONDecodeError, ValueError):
            st = None
        if st and dirty_flag(st):
            return True
        time.sleep(pause)
    return False


def remember_open(root, folder, read_state=None, bridge=None, tries=20, wait=3.0):
    """Right after opening: Desktop's state with only its own on-open marks (compared before a reload or close)."""
    from .synth import read_json, write_json
    rec = read_json(record_file(root)) or {}
    st = None
    for attempt in range(tries):                 # Desktop answers "task cancelled" while it is still loading (v1.11)
        try:
            st = read_state() if read_state else json.loads(run("state", bridge=bridge))
            break
        except (SystemExit, json.JSONDecodeError, ValueError):
            if attempt + 1 < tries:
                time.sleep(wait)
    if st is None:
        return rec
    rec.update(state=normalise(st), files=files_hash(folder) if folder else rec.get("files"))
    write_json(record_file(root), rec)
    return rec


def mark_built(root, report_folder):
    """pbik build changed the report files after the reload: the agent's own change, not Desktop's."""
    from .synth import read_json, write_json
    rec = read_json(record_file(root))
    if rec:
        rec["built"] = files_hash(report_folder)
        write_json(record_file(root), rec)


def why_not_close(root, report_folder, state_json, pids=None):
    """None when it is proven that Desktop's only unsaved changes are its own reload marks; else the plain reason.
    Any doubt is a reason (D1): no reload by the agent on record, another Desktop window, a different process, a
    state that differs from right after the reload, or report files Desktop saved."""
    from .synth import read_json
    rec = read_json(record_file(root))
    pids = desktop_pids() if pids is None else pids
    if not rec or "state" not in rec:
        return "I didn't open or reload this report in Desktop myself, so I can't tell what changed there"
    if len(pids) != 1:
        return "more than one Power BI Desktop window is open" if pids else "Power BI Desktop isn't open"
    if rec.get("pid") != pids[0]:
        return "this Desktop window isn't the one I opened or reloaded"
    if state_json is None:
        return "Desktop doesn't report its state"
    if normalise(state_json) != rec.get("state"):
        return "something in Desktop changed after I opened or reloaded it (maybe yours)"
    if files_hash(report_folder) not in (rec.get("files"), rec.get("built")):
        return "the report's files changed in a way I didn't make (maybe a save in Desktop)"
    return None


def stop_window(pid):
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid}"], capture_output=True)


def close(root=".", report=None, bridge=None, kill=None, read_state=None):
    """Close the Desktop window for this report, only when proven safe (D1): it is the kit's own window and has no
    unsaved changes (so also right after a person saved there), or only the marks this very step made. Returns the
    reason it didn't, or None after closing."""
    folder = pathlib.Path(report) if report else next(pathlib.Path(root).glob("*.Report"), None)
    if not folder:
        return "there is no report in this project"
    try:
        st = read_state() if read_state else json.loads(run("state", bridge=bridge))
    except SystemExit:
        return UNSAVED if is_mine(root) else "the Desktop bridge isn't available, so I can't check Desktop"
    except (json.JSONDecodeError, ValueError):
        st = None
    pids = desktop_pids()
    if dirty_flag(st) and not (len(pids) == 1 and own_marks(pids[0])):
        return UNSAVED                                    # a person's edit, as far as anyone can tell
    if st is not None and dirty_flag(st) is None:
        return "Desktop doesn't say whether it has unsaved changes"
    if not (dirty_flag(st) is False and is_mine(root, pids)):     # clean and the kit's: nothing in it to lose
        why = why_not_close(root, folder, st)
        if why:
            return why
    (kill or stop_window)(pids[0])
    _OWN.discard(pids[0])
    _RUN.pop(pids[0], None)
    record_file(root).unlink(missing_ok=True)
    return None


def gone(tries=30, pause=1.0):
    """Wait until no Desktop window is left."""
    for _ in range(tries):
        if not desktop_pids():
            return True
        time.sleep(pause)
    return not desktop_pids()


def settle(root, report, bridge=None, reopen=True):
    """The end of a step that opened, recalculated or reloaded Desktop: "unsaved: no", or no window at all. Returns
    (how, plain line): "clean"; "reopened" (its own marks closed away, opened fresh); "closed"; "edited" (unsaved
    changes that aren't provably this step's own, or no answer: nothing touched)."""
    from .synth import read_json
    pids = desktop_pids()
    if not pids:
        return "closed", "Desktop is closed."
    st = look(bridge)
    if dirty_flag(st) is False:
        _OWN.discard(pids[0])
        return "clean", "Desktop has no unsaved changes."
    clean = (read_json(record_file(root)) or {}).get("opensClean")
    why = close(root, report, bridge)
    if why:
        return "edited", why
    gone()
    if reopen and clean:
        code, _ = open_report(root, pathlib.Path(report).with_suffix(".pbip"), bridge=bridge)
        if code == 0 and dirty_flag(look(bridge)) is False:
            return "reopened", "Desktop has the report open, with no unsaved changes."
        close(root, report, bridge)
        gone()
    return "closed", ("I closed Desktop again, so nothing is left unsaved there. Say \"open my report\" to look at it.")


def shows(state_json, pbip):
    """True, False, or None (it doesn't say): is this the file Desktop has open?"""
    f = (state_json or {}).get("currentFilePath") if isinstance(state_json, dict) else None
    if not f:
        return None
    try:
        return pathlib.Path(f).resolve() == pathlib.Path(pbip).resolve()
    except OSError:
        return None


def edited(root, report, strict=False, tries=3, pause=2.0):
    """UNSAVED when Desktop has this report open with unsaved changes, or has a window open that can't be confirmed clean
    (asked `tries` times: a failed or unanswered check is never "clean"); None when it's safe to go on. Asked before a
    build writes anything. One exception: a window the kit didn't open, where the bridge isn't there at all, doesn't
    stop a build, which only writes files and never touches that window; `strict` (synth run, which needs Desktop) stops
    there too. Never asks a project whose class turns the Desktop connection off, and never in a test run."""
    from . import dataclass_ as DC
    if not report or DC.under_test() or DC.guard(root, "screenshot") or not desktop_pids():
        return None
    st, code = None, None
    for n in range(tries):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                st = look()
            code = None
        except SystemExit as e:
            st, code = None, e.code
        except (OSError, RuntimeError, subprocess.SubprocessError):
            st, code = None, 1
        if dirty_flag(st) is not None or code == NOT_READY:       # NOT_READY: it was waited for already
            break
        if n + 1 < tries:
            time.sleep(pause)
    if not desktop_pids():                                # closed meanwhile
        return None
    if st is not None and shows(st, pathlib.Path(report).with_suffix(".pbip")) is False:
        return None                                       # another report: this build doesn't touch it
    if dirty_flag(st) is False:
        return None
    if st is None and code == UNAVAILABLE and not strict and not is_mine(root):
        return None
    return UNSAVED
