"""v1.13.23: the one safety gate before the kit writes report files or touches a Power BI Desktop window.

`check(report, doing)` is the only place that decides. It lists every open Desktop window, asks each one which file it has
open and whether anything there is unsaved, and goes on ONLY when every window showing this report is confirmed clean right
now, or none shows it. A check that fails, is unclear, isn't answered or takes longer than LIMIT seconds counts as
"unsaved": `Stop`, with the plain sentence, and nothing is written, reloaded, closed or opened.

Windows are told apart by the report file they have open and their process id, never by being "the only one".

Nothing can go round it: `install()` (run when pbikit is imported) listens to Python's own audit events, so every write,
rename or removal inside a report (X.Report, X.SemanticModel, X.pbip), every start of Desktop, and every reload,
recalculation or closing of a window passes here, whoever wrote the code that does it and whether it remembered to ask
or not. A write burst is confirmed at its first write; a pause longer than GAP seconds, or anything done in Desktop in
between, means it is asked again. What another program writes (git, when a version comes back) can't be seen this way:
the one place that does it holds the gate itself (`holding`).

The one unsaved mark that doesn't stop it is the kit's own: in a window this very run opened itself, saw clean right after
opening, and then recalculated or reloaded (desktop.own_marks). That is why the person is told to leave that window alone
before it opens (`hands_off`). LOOK (a picture, a recalculation: neither can lose an edit) also goes on in a window this
run opened that Desktop marked unsaved by itself.
"""
import contextlib, io, json, os, pathlib, re, subprocess, sys, threading, time

WRITE, TOUCH, LOOK = "write", "touch", "look"
LIMIT = 120.0                                            # seconds for the whole check, however many windows
ASKS = 3                                                 # times a window that fails to answer is asked, within LIMIT
GAP = 15.0                                               # a write burst: no longer pause than this between two writes
UNSAVED = ("Desktop has unsaved changes. Save, or close without saving, then type continue. Even if you save, "
           "the next build puts back whatever the plan sets, so a change made there by hand won't last.")
NO_ANSWER = ("I couldn't get a clear answer from Desktop about unsaved changes, so I take it that there are some. If saving "
             "doesn't help, close Desktop.")
LOCKED = "This report is on live data that is locked, so I can't ask Desktop what is unsaved there. Close Desktop first."
HANDS_OFF = "Don't edit the report window the kit opens until the summary appears, or your edits could be lost."


class Stop(SystemExit):
    """The gate said no. `said`: the plain words for the person, always ending with UNSAVED. A SystemExit with code 4, so
    nothing that catches ordinary errors can swallow it and carry on."""

    def __init__(self, why=None):
        super().__init__(4)
        self.why, self.said = why, (why + " " if why else "") + UNSAVED

    def __str__(self):
        return self.said


def is_stop(text):
    return isinstance(text, str) and text.endswith(UNSAVED)


class Unclear(Exception):
    """The computer couldn't say which Desktop windows are open."""


_local = threading.local()
_bursts = {}                                             # {report: time of the last write in a confirmed burst}
_held = {}                                               # {report: how many `holding` blocks are open}
_touch = [0.0]                                           # when a TOUCH or LOOK was last let through
_said = [False]                                          # the warning was given in this run


# ---------------------------------------------------------------- which report
def key_of(report):
    """One name for X.Report, X.SemanticModel and X.pbip: the full path without its ending."""
    p = os.path.abspath(os.fspath(report))
    p = p[4:] if p.startswith("\\\\?\\") else p
    return os.path.normcase(re.sub(r"(?i)\.(Report|SemanticModel|pbip)$", "", p))


INSIDE = re.compile(r"(?i)^(.*?[\\/][^\\/]+)\.(?:Report|SemanticModel)(?:[\\/]|$)")
APART = re.compile(r"(?i)[\\/]\.pbik[\\/](?!diagnostic[\\/])")      # the kit's own cleaned copies and backups: never opened


def covered(path):
    """The report a path belongs to ("...\\X"), or None."""
    try:
        p = os.fsdecode(os.fspath(path))
    except TypeError:                                    # a file number, not a path
        return None
    low = p.lower()
    if ".report" not in low and ".semanticmodel" not in low and not low.endswith(".pbip"):
        return None
    p = os.path.abspath(p)
    p = p[4:] if p.startswith("\\\\?\\") else p
    if APART.search(p):
        return None
    m = INSIDE.match(p)
    return m.group(1) if m else p[:-len(".pbip")] if p.lower().endswith(".pbip") else None


def _same(a, b):
    try:
        if a.resolve() == b.resolve():
            return True
    except OSError:
        pass
    try:
        return os.path.samefile(a, b)                    # a mapped drive, a link, a short name
    except (OSError, ValueError):
        return False


def shows(state, report):
    """True, False, or None (it doesn't say): does this window have this report, or a report on its model, open?"""
    f = state.get("currentFilePath") if isinstance(state, dict) else None
    if not f or not isinstance(f, str):
        return None
    f, stem = pathlib.Path(f), pathlib.Path(key_of(report))
    rep, model, pbip = (pathlib.Path(f"{stem}{x}") for x in (".Report", ".SemanticModel", ".pbip"))
    if _same(f, pbip) or key_of(f) == str(stem) or any(_same(d, rep) or _same(d, model) for d in f.parents):
        return True
    if f.suffix.lower() == ".pbip":
        try:
            folders = [f.parent / a["report"]["path"] for a in json.loads(f.read_text(encoding="utf-8-sig"))["artifacts"]]
        except (OSError, ValueError, KeyError, TypeError):
            folders = [f.with_suffix(".Report")]
        for d in folders:
            if _same(d, rep):
                return True
            try:
                ref = json.loads((d / "definition.pbir").read_text(encoding="utf-8-sig"))["datasetReference"].get("byPath") or {}
                if ref.get("path") and _same(d / ref["path"], model):
                    return True
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
    return None if not f.exists() and f.stem.lower() == stem.name.lower() else False


# ---------------------------------------------------------------- asking Desktop
def _pids(end):
    from . import desktop as D
    for n in range(ASKS):
        try:
            return D.desktop_pids(strict=True)
        except Unclear:
            if n + 1 == ASKS or time.monotonic() >= end:
                raise
            time.sleep(1)


def _ask(pid, end, read=None):
    """What this window says: its state; None when it gives no clear answer in time; False when it was closed meanwhile."""
    from . import desktop as D
    said = None
    for n in range(ASKS):
        left = end - time.monotonic()
        if left <= 0:
            break
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                st = read(pid) if read else json.loads(D.run("state", pid=pid, wait=left, timeout=left))
            if isinstance(st, dict):
                said = st
                if D.dirty_flag(st) is not None:
                    return st
        except SystemExit as e:
            if e.code == D.NOT_READY:                    # it was waited for until the time was up
                break
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            pass
        try:
            if pid not in D.desktop_pids(strict=True):
                return False
        except Unclear:
            pass
        if n + 1 < ASKS:
            time.sleep(max(0.0, min(2.0, end - time.monotonic())))
    return said


def check(report, doing=WRITE, read=None, limit=None):
    """Go on only when it is safe: returns [(process id, state)] of the windows showing `report` (all clean, or with the
    kit's own marks), [] when none does; raises Stop otherwise. `report` None: every open window counts (a kit update).
    `read(pid)` gives a window's state instead of the bridge (tests)."""
    was = getattr(_local, "busy", False)
    _local.busy = True
    try:
        found = _check(report, doing, read, limit)
    finally:
        _local.busy = was
    if doing != WRITE:
        _touch[0] = time.monotonic()
    return found


def _check(report, doing, read, limit, existed=True):
    from . import dataclass_ as DC, desktop as D
    end, out = time.monotonic() + (LIMIT if limit is None else limit), []
    try:
        pids = _pids(end)
    except Unclear:
        raise _no(NO_ANSWER) from None
    if not pids:
        return out
    if report is not None and DC.live_locked(pathlib.Path(key_of(report)).parent):
        raise _no(LOCKED)                               # nothing is asked of Desktop on locked live data
    for pid in pids:
        st = _ask(pid, end, read)
        if st is False:
            continue
        if report is not None and st is not None and shows(st, report) is False:
            continue                                     # another report: not touched, whatever is in it
        if not existed and (st is None or shows(st, report) is None):
            continue                                     # files that aren't there yet: no window can have them open
        flag = D.dirty_flag(st) if st is not None else None
        if flag is False or flag and (D.own_marks(pid) or doing == LOOK and D.marked_itself(pid)):
            out.append((pid, st))
            continue
        raise _no(None if flag else NO_ANSWER)
    return out


def _no(why):
    """Once the gate has said no, nothing confirmed before that counts any more."""
    _bursts.clear()
    return Stop(why)


def why_not(report, doing=WRITE):
    """The plain words when the gate says no, else None."""
    try:
        check(report, doing)
    except Stop as e:
        return e.said
    return None


@contextlib.contextmanager
def holding(report):
    """One step that must finish whole or be put back whole (switching to live and back, an earlier version): asked once,
    at its start, and nothing is done in Desktop inside it."""
    check(report, WRITE)
    k = key_of(report)
    _held[k] = _held.get(k, 0) + 1
    try:
        yield
    finally:
        _held[k] -= 1


def again():
    """Something was done in Desktop, or time was given to it: the next write asks again."""
    _bursts.clear()


# ---------------------------------------------------------------- the warning
def hands_off(out=None):
    """The warning, once a run, at the reader before Desktop opens: flushed at once, and straight to stderr when this
    command's own output is being held back (`--report json`, a step that collects what it prints)."""
    if _said[0]:
        return
    _said[0] = True
    (out or print)(HANDS_OFF)
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stdout.flush()
    if sys.stdout is not sys.__stdout__ and sys.__stderr__ is not None:
        with contextlib.suppress(OSError, ValueError, AttributeError):
            sys.__stderr__.write(HANDS_OFF + "\n")
            sys.__stderr__.flush()


# ---------------------------------------------------------------- nothing goes round it
PATHS = {"open": (0,), "os.remove": (0,), "os.rename": (0, 1), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,),
         "os.link": (1,), "os.symlink": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1), "shutil.copyfile": (1,),
         "shutil.copytree": (1,), "_winapi.CopyFile2": (1,)}
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
TOUCHING = re.compile(r"""(?i)pbi-bridge\.ps1\W.*\breload\b|calc-model\.ps1|stop-process\s+(?:-force\s+)?-id\s+\d|\btaskkill\b"""
                      r"""|^"[^"]*pbidesktop\w*\.exe"|^[^"\s]*pbidesktop\w*\.exe""")


def _writes(args):
    mode, flags = args[1] if len(args) > 1 else None, args[2] if len(args) > 2 else 0
    if isinstance(mode, str):
        return any(c in mode for c in "wax+")
    return isinstance(flags, int) and bool(flags & WRITING)


def _write(path):
    root = covered(path)
    if root is None:
        return
    k, now = key_of(root), time.monotonic()
    if _held.get(k):
        return
    if now - _bursts.get(k, -1e9) > GAP:
        _check(root, WRITE, None, None, any(os.path.exists(root + x) for x in (".Report", ".SemanticModel", ".pbip")))
    _bursts[k] = time.monotonic()


def _touches():
    again()
    if time.monotonic() - _touch[0] > GAP:               # nobody asked: every open window has to be clean then
        _check(None, TOUCH, None, None)
    _touch[0] = 0.0


def _hook(event, args):
    if event not in PATHS and event not in ("subprocess.Popen", "os.startfile", "os.startfile/2"):
        return
    if getattr(_local, "busy", False) or getattr(_local, "paused", False):
        return
    if event == "open" and not _writes(args):
        return
    _local.busy = True
    try:
        if event in PATHS:
            for n in PATHS[event]:
                if n < len(args):
                    _write(args[n])
        elif event == "subprocess.Popen":
            cmd = args[1] if len(args) > 1 else ""
            text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd or ()))
            if TOUCHING.search(text):
                _touches()
        elif str(args[0]).lower().endswith((".pbip", ".pbix", ".pbir")):
            _touches()
    finally:
        _local.busy = False


_installed = [False]


def install():
    if not _installed[0]:
        _installed[0] = True
        sys.addaudithook(_hook)


@contextlib.contextmanager
def paused():
    """For the tests only: what a person or Desktop itself does to the files (never used by the kit: a test checks)."""
    was = getattr(_local, "paused", False)
    _local.paused = True
    try:
        yield
    finally:
        _local.paused = was


def new_run():
    """For the tests only: what a run remembers ends with it."""
    _bursts.clear()
    _touch[0], _said[0] = 0.0, False
