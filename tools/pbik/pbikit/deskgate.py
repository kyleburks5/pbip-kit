"""v1.13.23: the one safety gate before the kit writes report files or touches a Power BI Desktop window.

`check(report, doing)` is the only place that decides. It lists every open Desktop window, asks each one which file it has
open and whether anything there is unsaved, and goes on ONLY when every window showing this report (or another report on the
same model) is confirmed clean, or none shows it. A check that fails, is unclear, isn't answered or takes longer than LIMIT
seconds counts as "unsaved": `Stop`, with the plain sentence, and nothing is written, reloaded, closed or opened.

The last answer is the report's own. Windows answer one after another, and one can take up to LIMIT seconds, so an answer
given before another window was waited for says nothing any more: the windows that count are asked again after every other
one, the report's own last, and what follows happens right after that answer. Nothing is trusted for a time: every write,
every close, every reload asks again right before it (`_again`, `acting`).

Windows are told apart by the report file they have open and their process id, never by being "the only one".

Nothing can go round it: `install()` (run when pbikit is imported) listens to Python's own audit events, so every write,
rename or removal inside a report (X.Report, X.SemanticModel, X.pbip), every start of Desktop, and every reload,
recalculation or closing of a window passes here, whoever wrote the code that does it and whether it remembered to ask
or not. What another program writes (git, when a version comes back) can't be seen this way: the one place that does it
asks before each of those steps itself (versioning._restore).

A step that writes many files is one `whole`: when the gate says no in the middle of it, every file it changed is put back
byte for byte before the person is told, so a report is never left half changed behind an edit (wholestep.py).

What is left (docs/guides/build-guide.md says it to people): an edit made in the split second between Desktop's last "nothing
unsaved" and the write or the close right after it; and edits in the window the kit itself opened and recalculated, whose
mark looks the same as the kit's own.

The one unsaved mark that doesn't stop it is the kit's own: in a window this very run opened itself, saw clean right after
opening, and then recalculated or reloaded (desktop.own_marks). That is why the person is told to leave that window alone
before it opens (`hands_off`), and again in the summary (`reminder`). LOOK (a picture, a recalculation: neither can lose an
edit) also goes on in a window this run opened that Desktop marked unsaved by itself.
"""
import contextlib, io, json, os, pathlib, re, subprocess, sys, threading, time

WRITE, TOUCH, LOOK = "write", "touch", "look"
LIMIT = 120.0                                            # seconds for the whole check, however many windows
ASKS = 3                                                 # times a window that fails to answer is asked, within LIMIT
FRESH = 10.0                                             # the answers one step goes on are never further apart than this
BUDGET = 300.0                                           # seconds one `whole` may spend waiting for answers in all
UNSAVED = ("Desktop has unsaved changes. Save, or close without saving, then type continue. Even if you save, "
           "the next build puts back whatever the plan sets, so a change made there by hand won't last.")
NO_ANSWER = ("I couldn't get a clear answer from Desktop about unsaved changes, so I take it that there are some. If saving "
             "doesn't help, close Desktop.")
LOCKED = "This report is on live data that is locked, so I can't ask Desktop what is unsaved there. Close Desktop first."
SAVED = ("Desktop saved this report while I was changing its files, so I stopped, put back what I had changed and left what was "
         "saved. Type continue and I'll go on from there. The next build puts back whatever the plan sets, so a change made "
         "there by hand won't last.")
HANDS_OFF = "Don't edit the report window the kit opens until the summary appears, or your edits could be lost."
REMINDER = ("I opened the report window myself during this run. " + HANDS_OFF + " If you did change something there "
            "meanwhile, check that it's still there.")


class Stop(SystemExit):
    """The gate said no. `said`: the plain words for the person, always ending with UNSAVED (or SAVED). A SystemExit with
    code 4, so nothing that catches ordinary errors can swallow it and carry on. `put_back`: what the stopped step had
    changed is as it was before it (None: there was no such step)."""
    put_back = None

    def __init__(self, why=None, said=None):
        super().__init__(4)
        self.why, self.said = why, said or (why + " " if why else "") + UNSAVED

    def __str__(self):
        return self.said


def is_stop(text):
    return isinstance(text, str) and text.endswith((UNSAVED, SAVED))


class Unclear(Exception):
    """The computer couldn't say which Desktop windows are open."""


_local = threading.local()
_known = {}                                              # {report: the windows there were at the last full check}
_acting = []                                             # the step being done to a window right now (`acting`)
_whole = [None]                                          # the step whose files go back together (`whole`)
_said = [False]                                          # the warning was given in this run
_opened = [False]                                        # this run opened a window of its own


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
        with contextlib.suppress(OSError, ValueError):   # a linked folder or a short name (SUBHEA~1.REP) can still lead there
            p = os.path.realpath(p)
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


def _model_of(folder):
    """The model folder a report folder is built on (its definition.pbir); False when it names none on this computer; None
    when it can't be read."""
    f = pathlib.Path(folder) / "definition.pbir"
    try:
        ref = json.loads(f.read_text(encoding="utf-8-sig")).get("datasetReference") or {}
        at = (ref.get("byPath") or {}).get("path")
        return pathlib.Path(folder) / at if at else False
    except FileNotFoundError:
        return False
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _own(f, report):
    """This very report is what the window has open (not another report on its model)."""
    stem, f = pathlib.Path(key_of(report)), pathlib.Path(f)
    return key_of(f) == str(stem) or _same(f, pathlib.Path(f"{stem}.pbip")) or any(
        _same(d, pathlib.Path(f"{stem}.Report")) for d in f.parents)


def shows(state, report):
    """True, False, or None (it doesn't say): does this window have this report, or a report on its model, open? A report
    is opened through its X.pbip, or through the definition.pbir in its own folder: both are followed to the model."""
    f = state.get("currentFilePath") if isinstance(state, dict) else None
    if not f or not isinstance(f, str):
        return None
    f, stem = pathlib.Path(f), pathlib.Path(key_of(report))
    rep, model = (pathlib.Path(f"{stem}{x}") for x in (".Report", ".SemanticModel"))
    if _own(f, report) or any(_same(d, model) for d in f.parents):
        return True
    mine = _model_of(rep)                                # a report can sit on a model with another name
    models, unsure = [model] + ([mine] if mine else []), False
    if f.suffix.lower() == ".pbip":
        try:
            folders = [f.parent / a["report"]["path"] for a in json.loads(f.read_text(encoding="utf-8-sig"))["artifacts"]]
        except (OSError, ValueError, KeyError, TypeError):
            folders = [f.with_suffix(".Report")]
    else:
        folders = [d for d in f.parents if d.suffix.lower() == ".report" or (d / "definition.pbir").is_file()][:1]
    for d in folders:
        if _same(d, rep):
            return True
        on = _model_of(d)
        if on and any(_same(on, m) for m in models):
            return True
        unsure = unsure or on is None or bool(on) and mine is None
    if unsure:                                           # which model it is on can't be read: never taken for another one
        return None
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


def check(report, doing=WRITE, read=None, limit=None, last=None):
    """Go on only when it is safe: returns [(process id, state)] of the windows showing `report` (all clean, or with the
    kit's own marks), [] when none does; raises Stop otherwise. `report` None: every open window counts (a kit update).
    `last`: the window about to be closed or reloaded, asked after all others. `read(pid)` gives a window's state
    instead of the bridge (tests)."""
    with _quiet():
        return _check(report, doing, read, limit, last=last)


@contextlib.contextmanager
def _quiet():
    """The gate's own calls don't ask the gate."""
    was, _local.busy = getattr(_local, "busy", False), True
    try:
        yield
    finally:
        _local.busy = was


def _check(report, doing, read=None, limit=None, existed=True, last=None, others=()):
    """Ask round after round, until the windows that count have all answered "clean" within FRESH seconds of each other,
    after every other window, and the report's own one last. `others`: windows known to show another report."""
    from . import dataclass_ as DC, desktop as D
    end, others = time.monotonic() + (LIMIT if limit is None else limit), set(others)
    took, rank, ghosts, first = {}, {}, set(), True
    while True:
        if not first and time.monotonic() >= end:
            raise _no(NO_ANSWER)                         # no moment at which every window had just said "clean"
        pids = _listed(end)
        listed = time.monotonic()
        if not pids:
            return _remember(report, read, pids, (), [])
        if first and report is not None and DC.live_locked(pathlib.Path(key_of(report)).parent):
            raise _no(LOCKED)                            # nothing is asked of Desktop on locked live data
        first, here, more, at = False, [], set(), {}
        turn = sorted((p for p in pids if p not in others), key=lambda p: (p == last, rank.get(p, 0), -took.get(p, 0)))
        for n, pid in enumerate(turn):
            if n and n + 1 == len(turn) and time.monotonic() - listed > FRESH:
                more = set(_listed(end)) - set(pids)     # a window opened while another one was waited for
            t0 = time.monotonic()
            st = _ask(pid, end, read)
            took[pid], at[pid] = time.monotonic() - t0, time.monotonic()
            if st is False:
                continue
            if report is not None and st is not None and shows(st, report) is False:
                others.add(pid)                          # another report: not touched, whatever is in it
                continue
            if not existed and (st is None or shows(st, report) is None):
                continue                                 # files that aren't there yet: no window can have them open
            flag = D.dirty_flag(st) if st is not None else None
            if not (flag is False or flag and (D.own_marks(pid) or doing == LOOK and D.marked_itself(pid))):
                raise _no(None if flag else NO_ANSWER)
            rank[pid] = 2 if report is not None and _own(st.get("currentFilePath") or "", report) else 1
            here.append((pid, st))
        late = (_fast_pids() or set()) - set(pids) - ghosts
        if late:                                         # opened during the last answer? `ghosts`: the list doesn't show them
            more |= set(_listed(end)) & late
            ghosts |= late - more
        if more:
            continue
        if not here:
            return _remember(report, read, pids, others, here)
        weight, done = {p: rank[p] + 2 * (p == last) for p, _ in here}, here[-1][0]
        if done == turn[-1] and (len(here) == 1 or weight[done] == max(weight.values())
                                 and time.monotonic() - min(at[p] for p in weight) <= FRESH):
            return _remember(report, read, pids, others, here)


def _listed(end):
    try:
        return _pids(end)
    except Unclear:
        raise _no(NO_ANSWER) from None


def _remember(report, read, pids, others, here):
    """Which windows there were, for `_quick`: never what they answered."""
    if report is not None and read is None:
        _known[key_of(report)] = {"pids": set(pids), "others": set(others), "here": [(p, st.get("currentFilePath")) for p, st in here]}
    return here


def _no(why):
    """Once the gate has said no, nothing is remembered."""
    _known.clear()
    return Stop(why)


def why_not(report, doing=WRITE):
    """The plain words when the gate says no, else None."""
    try:
        check(report, doing)
    except Stop as e:
        return e.said
    return None


# ---------------------------------------------------------------- asking again in a moment, before every single write
def _fast_pids():
    """The running Desktop windows from Windows itself, in a few milliseconds; None when it can't say."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes as W

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD), ("th32ParentProcessID", W.DWORD),
                    ("pcPriClassBase", W.LONG), ("dwFlags", W.DWORD), ("szExeFile", W.WCHAR * 260)]
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = W.HANDLE, (W.DWORD, W.DWORD)
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (W.HANDLE, ctypes.POINTER(Entry))
        k.CloseHandle.argtypes = (W.HANDLE,)
        snap = k.CreateToolhelp32Snapshot(2, 0)
        if not snap or snap == W.HANDLE(-1).value:
            return None
        try:
            e, out = Entry(dwSize=ctypes.sizeof(Entry)), set()
            more = k.Process32FirstW(snap, ctypes.byref(e))
            if not more:
                return None
            while more:
                if e.szExeFile.lower().startswith("pbidesktop"):
                    out.add(int(e.th32ProcessID))
                more = k.Process32NextW(snap, ctypes.byref(e))
            return out
        finally:
            k.CloseHandle(snap)
    except (OSError, AttributeError, ValueError, TypeError):
        return None


def _pipe_state(pid, wait=3.0):
    """What the window says, asked straight through its bridge pipe (the same question as `pbi-bridge.ps1 state`, in
    milliseconds instead of seconds); None when there is no clear answer at once: then the full check is done."""
    box = []
    if os.name != "nt":
        return None
    import _winapi as WA                                 # (Python's own open() refuses a named pipe)

    def go():
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "application.state.get/v1",
                           "params": {"client": "pbip-polish", "args": {}}}).encode("utf-8")
        with contextlib.suppress(Exception):
            h = WA.CreateFile(rf"\\.\pipe\pbi-desktop-bridge-{int(pid)}", WA.GENERIC_READ | WA.GENERIC_WRITE, 0, 0, WA.OPEN_EXISTING, 0, 0)
            try:
                WA.WriteFile(h, b"Content-Length: %d\r\n\r\n" % len(body) + body)
                head, data = b"", b""
                while not head.endswith(b"\r\n\r\n"):
                    b = WA.ReadFile(h, 1)[0]
                    if not b or len(head) > 4096:
                        return
                    head += b
                size = int(re.search(rb"(?i)content-length:\s*(\d+)", head).group(1))
                while len(data) < size:
                    b = WA.ReadFile(h, size - len(data))[0]
                    if not b:
                        return
                    data += b
                box.append(json.loads(data.decode("utf-8")).get("result"))
            finally:
                WA.CloseHandle(h)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(wait)
    return box[0] if box and isinstance(box[0], dict) else None


def _quick(k):
    """The same windows as at the last full check, and every one that counts says "clean" right now? False: not sure."""
    from . import desktop as D
    was = _known.get(k)
    if was is None or _fast_pids() != was["pids"]:
        return False
    for pid, f in was["here"]:
        if D.own_marks(pid):
            continue
        st = _pipe_state(pid)
        if st is None or st.get("currentFilePath") != f or D.dirty_flag(st) is not False:
            return False
    return True


def _again(root):
    """Right before one write in the report at `root` ("...\\X"): asked again, every time."""
    k = key_of(root)
    if _quick(k):
        return
    t0 = time.monotonic()
    _check(root, WRITE, existed=any(os.path.exists(root + x) for x in (".Report", ".SemanticModel", ".pbip")),
           others=(_known.get(k) or {}).get("others", ()))
    if _whole[0] is not None:
        _whole[0].waited += time.monotonic() - t0
        if _whole[0].waited > BUDGET:                    # a window so slow that the step would take hours
            raise _no(NO_ANSWER)


# ---------------------------------------------------------------- doing one thing to a window
@contextlib.contextmanager
def acting(report, doing=TOUCH, last=None, read=None):
    """The last check and the one thing done right after it: `with acting(report, TOUCH, pid) as here: stop_window(pid)`.
    Everything slow belongs before it. A second thing done inside, or one that comes late, is asked about again."""
    here = check(report, doing, read=read, last=last)
    step = {"report": report, "doing": doing, "last": last, "read": read, "at": time.monotonic()}
    _acting.append(step)
    try:
        yield here
    finally:
        _acting.remove(step)


def _touches(pid=None):
    step = _acting[-1] if _acting else {"report": None, "doing": TOUCH, "last": pid, "read": None, "at": None}
    if step["at"] is None or time.monotonic() - step["at"] > 2.0:    # nobody just asked
        _check(step["report"], step["doing"], step["read"], last=step["last"])
    step["at"] = None
    _known.clear()


# ---------------------------------------------------------------- one step, whole or not at all
def saved_meanwhile():
    _known.clear()
    return Stop("Desktop saved the report meanwhile", said=SAVED)


@contextlib.contextmanager
def whole(*reports):
    """A step that writes a report: finished whole, or (the gate says no in the middle, or at its very end) put back whole,
    before the person is told. Inside another one it belongs to that one."""
    w = begin(*reports)
    try:
        yield _whole[0]
        end(w)
    except Stop as e:
        if w is not None and _whole[0] is w:
            e.put_back = drop(w, undo=True)
        raise
    finally:
        drop(w)


def begin(*reports):
    """The start of such a step, for one that can't be a `with` block: `end` or `drop` must follow. None inside another one."""
    from .wholestep import Whole
    if _whole[0] is not None:
        _whole[0].add(reports)
        return None
    _whole[0] = Whole(reports)
    return _whole[0]


def end(w):
    """All written: asked once more, so an edit or a save made during the last write is met too, and put back."""
    from . import dataclass_ as DC
    if w is None:
        return
    try:
        with _quiet():
            for root in w.written():
                if not DC.live_locked(os.path.dirname(root)):    # (the step itself may have put it on locked live data)
                    _check(root, WRITE, others=(_known.get(root) or {}).get("others", ()))
            w.finish()
    except Stop as e:
        e.put_back = drop(w, undo=True)
        raise
    drop(w)


def drop(w, undo=False):
    """The step is over. `undo`: every file it changed goes back; returns False when one couldn't."""
    if w is None or _whole[0] is not w:
        return None
    _whole[0] = None
    with _quiet():
        return w.undo() if undo else True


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


def opened():
    """This run opened a window of its own: from now on its summary says the warning again."""
    _opened[0] = True


def reminder():
    """The warning again, for the summary of a run that opened a window itself; else None."""
    return REMINDER if _opened[0] else None


# ---------------------------------------------------------------- nothing goes round it
PATHS = {"open": (0,), "os.remove": (0,), "os.rename": (0, 1), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,),
         "os.link": (1,), "os.symlink": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1), "shutil.copyfile": (1,),
         "shutil.copytree": (1,), "_winapi.CopyFile2": (1,)}
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
TOUCHING = re.compile(r"""(?i)pbi-bridge\.ps1\W.*\breload\b|calc-model\.ps1|stop-process\s+(?:-force\s+)?-id\s+\d|\btaskkill\b"""
                      r"""|\b(?:stop-process|spps|kill)\b[^|;]*pbidesktop|pbidesktop[^;]*\|\s*(?:stop-process|spps|kill)\b"""
                      r"""|^"[^"]*pbidesktop\w*\.exe"|^[^"\s]*pbidesktop\w*\.exe""")


def _writes(args):
    mode, flags = args[1] if len(args) > 1 else None, args[2] if len(args) > 2 else 0
    if isinstance(mode, str):
        return any(c in mode for c in "wax+")
    return isinstance(flags, int) and bool(flags & WRITING)


def _write(event, path, to=None):
    """`path` is about to change (`to`: where a move takes it)."""
    root, w = covered(path), _whole[0]
    if root is None:
        if w is not None and w.note(path):
            w.keep(path)
        return
    if event in ("os.mkdir", "shutil.copytree") and os.path.isdir(path) or not os.path.lexists(path) \
            and event in ("shutil.rmtree", "os.remove", "os.rmdir"):
        return                                           # it is there, or gone, already: nothing changes
    _again(root)
    if w is not None:
        w.add([root])
        w.keep(path, root)
        if event in ("os.rename", "shutil.move") and os.path.isdir(path):
            w.keep_folder(path, to)


def _hook(event, args):
    if event not in PATHS and event not in ("subprocess.Popen", "os.startfile", "os.startfile/2", "os.kill"):
        return
    if getattr(_local, "busy", False) or getattr(_local, "paused", False):
        return
    if event == "open" and not _writes(args):
        return
    with _quiet():
        if event in PATHS:
            at = [args[n] for n in PATHS[event] if n < len(args)]
            if _whole[0] is not None and any(covered(p) or _whole[0].note(p) for p in at):
                _whole[0].catch_up()
            for n, p in enumerate(at):
                _write(event, p, at[1] if len(at) > 1 and not n else None)
        elif event == "subprocess.Popen":
            cmd = args[1] if len(args) > 1 else ""
            text = cmd if isinstance(cmd, str) else " ".join(map(str, cmd or ()))
            if TOUCHING.search(text):
                _touches()
        elif event == "os.kill":
            if args[0] in (_fast_pids() or ()):
                _touches(args[0])
        elif str(args[0]).lower().endswith((".pbip", ".pbix", ".pbir")):
            _touches()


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
    _known.clear()
    _acting.clear()
    _whole[0], _said[0], _opened[0] = None, False, False
