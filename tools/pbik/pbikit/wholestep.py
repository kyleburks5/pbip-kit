"""v1.13.23: one step that changes a report, whole or not at all (deskgate.whole uses it, nothing else does).

Every file is kept in memory right before the kit changes it: in the report, in its model, and in the kit's own notes about
them (design/specs, .pbik), which would otherwise describe files that aren't there. When the gate says no in the middle,
`undo` puts each one back byte for byte. A file someone else wrote meanwhile (a Save in Desktop) is never overwritten and
never put back: the step stops there (SAVED).
"""
import contextlib, hashlib, os, pathlib, re

FOLDER = "folder"


def state_of(p):
    """What is at a path: None (nothing), FOLDER, or its content's hash."""
    if os.path.isdir(p):
        return FOLDER
    try:
        return hashlib.sha1(pathlib.Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def files_in(folder):
    """Every file Desktop's Save may write in a report or a model (its own cache in .pbi is left out)."""
    for at, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() != ".pbi"]
        for f in files:
            yield os.path.join(at, f)


def stamp(p):
    try:
        s = os.stat(p)
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


class Whole:
    # the kit's notes; not its log, its saved versions, its temp files, and what it knows about the windows
    NOTES = re.compile(r"(?i)^(?:design[\\/]specs|\.pbik)[\\/](?!log\.jsonl|versions[\\/]|tmp[\\/]|desktop|building)")

    def __init__(self, reports=()):
        self.roots, self.projects = {}, []               # {report: written to}, [the projects they are in]
        self.stamps, self.was, self.ours, self.late = {}, {}, {}, []
        self.waited = 0.0
        self.add(reports)

    def add(self, reports):
        from .deskgate import key_of
        for r in reports:
            stem = key_of(r)
            if stem in self.roots:
                continue
            self.roots[stem] = False
            for x in (".Report", ".SemanticModel"):
                for p in files_in(stem + x):
                    self.stamps.setdefault(os.path.normcase(p), stamp(p))
            if os.path.dirname(stem) not in self.projects:
                self.projects.append(os.path.dirname(stem))

    def written(self):
        return [r for r, wrote in self.roots.items() if wrote]

    def note(self, path):
        """Is this one of the kit's own notes about the report?"""
        try:
            p = os.path.normcase(os.path.abspath(os.fsdecode(os.fspath(path))))
        except TypeError:
            return False
        return any(p.startswith(r + os.sep) and self.NOTES.match(p[len(r) + 1:]) for r in self.projects)

    def catch_up(self):
        """What the kit's last change left: told apart later from what someone else writes."""
        for p in self.late:
            self.ours[os.path.normcase(p)] = state_of(p)
        self.late = []

    def moved(self, p):
        return stamp(p) != self.stamps[os.path.normcase(p)]

    def keep(self, path, inside=None):
        """Right before the kit changes `path`: what is there now. `inside`: the report it is in, None for a note."""
        from .deskgate import key_of, saved_meanwhile
        p = os.path.abspath(os.fsdecode(os.fspath(path)))
        k = os.path.normcase(p)
        if inside is not None:
            self.roots[key_of(inside)] = True
            if state_of(p) != self.ours[k] if k in self.ours else k in self.stamps and self.moved(p):
                raise saved_meanwhile()
        if k not in self.was:
            state = state_of(p)
            self.was[k] = (p, state, pathlib.Path(p).read_bytes() if state not in (None, FOLDER) else None)
        self.late.append(p)

    def keep_folder(self, folder, to=None):
        """Before a folder moves (`to`), or before another program changes it: every file in it."""
        from .deskgate import covered
        for at, _, files in os.walk(folder):
            for x in [at, *(os.path.join(at, f) for f in files)]:
                self.keep(x, covered(x))
                if to is not None:
                    y = os.path.join(os.fsdecode(os.fspath(to)), os.path.relpath(x, folder))
                    self.keep(y, covered(y))

    def made(self, folder):
        """After another program wrote a file or a folder: what is there now is this step's own."""
        self.catch_up()
        if not os.path.isdir(folder):
            self.late.append(os.path.abspath(folder))
            return
        for at, _, files in os.walk(os.path.abspath(folder)):
            for x in [at, *(os.path.join(at, f) for f in files)]:
                self.was.setdefault(os.path.normcase(x), (x, None, None))
                self.late.append(x)

    def finish(self):
        """The end of the step: nobody else wrote to the report meanwhile."""
        from .deskgate import covered, saved_meanwhile
        self.catch_up()
        if self.written() and (any(covered(p) and state_of(p) != self.ours.get(k) for k, (p, _, _) in self.was.items())
                               or any(self.moved(k) for k in self.stamps if k not in self.was)):
            raise saved_meanwhile()

    def undo(self):
        """Everything as it was. False when a file was left, because someone else wrote it meanwhile or Windows refused."""
        self.catch_up()
        clean, made = True, []
        for k, (p, before, data) in self.was.items():
            now = state_of(p)
            if now == before:
                continue
            if now != self.ours.get(k):
                clean = False
                continue
            try:
                if before is None and now == FOLDER:
                    made.append(p)
                elif before is None:
                    os.remove(p)
                elif before == FOLDER:
                    os.makedirs(p, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    pathlib.Path(p).write_bytes(data)
            except OSError:
                clean = False
        for p in sorted(made, key=len, reverse=True):
            with contextlib.suppress(OSError):           # not empty: something else is in it
                os.rmdir(p)
        return clean
