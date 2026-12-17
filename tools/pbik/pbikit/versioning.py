"""Local history for a project (v1.13): every project is its own git repository; a version is saved after every
build and every approval, and the person can list them and go back.

    pbik versions                      "show my versions": the saved versions, newest first, with plain times
    pbik versions back <n | time>      "go back to <time>": the report files as they were then (Desktop closed first)
    pbik versions undo-build           "undo the last build": the report files as they were before it
    pbik versions save "<why>"         save a version now (build and approvals do it themselves)

Going back covers the report files only (the <Name>.Report folders); the switch to live has its own way back
("back to made-up data"), so a live report is refused here. Data-cache protection is in code: a version never holds a
data cache or a data file (they are left out, and the person is told), whatever the .gitignore says.
"""
import datetime, pathlib, re, subprocess

DATA = re.compile(r"(?i)(\.pbi/cache\.abf$|\.abf$|\.pbix$|\.pbit$|\.csv$|\.tsv$|\.xlsx?$|\.xlsm$|\.parquet$|"
                  r"(^|/)\.pbi/cache|(^|/)data/[^/]+\.(json|txt)$)")
PREFIX = "Saved: "


class VersionError(Exception):
    pass


def git(root, *args, check=False):
    r = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise VersionError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else
                           "git failed")
    return r


def is_project_repo(root):
    from . import projectsetup as PS, core as CO
    root = pathlib.Path(root)
    if PS.kind(root) != "project" or CO.is_source(root):
        return False
    return git(root, "rev-parse", "--is-inside-work-tree").returncode == 0 and \
        pathlib.Path(git(root, "rev-parse", "--show-toplevel").stdout.strip()).resolve() == root.resolve()


def save(root, why, now=None):
    """Save a version of the project; returns (saved?, left out data files). Only in a project's own repository."""
    root = pathlib.Path(root)
    if not is_project_repo(root):
        return False, []
    try:                                             # the progress file goes into the same version
        from . import selfhelp as SH
        SH.progress(root)
    except Exception:                                # noqa: BLE001  progress never stops a save
        pass
    git(root, "add", "-A")
    staged = [ln for ln in git(root, "diff", "--cached", "--name-only").stdout.splitlines() if ln.strip()]
    left = [f for f in staged if DATA.search(f)]
    for f in left:                                   # data-cache protection: never in a version
        git(root, "rm", "-q", "--cached", "--", f)
    if not [f for f in staged if f not in left]:
        return False, left
    when = (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")
    r = git(root, "-c", "user.name=pbip-kit", "-c", "user.email=pbip-kit@users.noreply.github.com", "commit", "-q",
            "-m", f"{PREFIX}{why} ({when})") if not _has_identity(root) else git(root, "commit", "-q", "-m",
                                                                                f"{PREFIX}{why} ({when})")
    return r.returncode == 0, left


def _has_identity(root):
    return bool(git(root, "config", "user.name").stdout.strip() and git(root, "config", "user.email").stdout.strip())


def history(root, n=20):
    """[(sha, datetime, why)] newest first: the saved versions and the project's start."""
    r = git(root, "log", f"-{n * 3}", "--format=%h%x09%cI%x09%s")
    out = []
    for ln in r.stdout.splitlines():
        sha, when, subj = (ln.split("\t") + ["", ""])[:3]
        if subj.startswith(PREFIX) or subj.startswith("project start"):
            why = re.sub(r"\s*\(\d{4}-\d\d-\d\d \d\d:\d\d\)$", "", subj[len(PREFIX):] if subj.startswith(PREFIX)
                         else "the project was made")
            out.append((sha, datetime.datetime.fromisoformat(when), why))
    return out[:n]


def plain_time(dt, now=None):
    now = now or datetime.datetime.now(dt.tzinfo)
    d = (now.date() - dt.date()).days
    day = "today" if d == 0 else "yesterday" if d == 1 else dt.strftime("%a %d %b")
    return f"{day} {dt.strftime('%H:%M')}"


def lines(root, now=None):
    h = history(root)
    if not h:
        return ["No saved versions yet: one is saved after every build and every approval."]
    return [f"{i}. {plain_time(dt, now)}: {why}" for i, (sha, dt, why) in enumerate(h, 1)]


def pick(root, which, now=None):
    h = history(root)
    if not h:
        raise VersionError("there are no saved versions yet")
    w = str(which).strip().lower()
    if w.isdigit() and 1 <= int(w) <= len(h):
        return h[int(w) - 1]
    m = re.search(r"(\d{1,2})[:.](\d\d)", w)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        day = 1 if "yesterday" in w else 0
        for sha, dt, why in h:
            nowd = (now or datetime.datetime.now(dt.tzinfo)).date()
            if (dt.hour, dt.minute) == (hh, mm) and (nowd - dt.date()).days == day:
                return sha, dt, why
        for sha, dt, why in h:                       # the last version saved at or before that time
            if (dt.hour, dt.minute) <= (hh, mm) and ((now or datetime.datetime.now(dt.tzinfo)).date() -
                                                    dt.date()).days == day:
                return sha, dt, why
    raise VersionError(f"I can't find a version for {which!r}: say a number from the list, or a time like 14:05")


def _refuse_if_unsafe(root, desktop_open=None):
    from . import dataclass_ as DC, desktop as D
    st = DC.bind_state(root)
    if st and st.get("mode") == "live":
        raise VersionError("this report is live: say 'back to made-up data' first (going live has its own undo)")
    if (desktop_open or D.desktop_open)():
        raise VersionError("close Power BI Desktop first (don't save), then ask again: Desktop would write its own "
                           "copy over the old version")


def back(root, which, desktop_open=None, now=None):
    root = pathlib.Path(root)
    if not is_project_repo(root):
        raise VersionError("going back works in a report project")
    _refuse_if_unsafe(root, desktop_open)
    sha, dt, why = pick(root, which, now)
    return _restore(root, sha, f"went back to {plain_time(dt, now)} ({why})")


def _restore(root, sha, why):
    then = [ln for ln in git(root, "ls-tree", "-r", "--name-only", sha).stdout.splitlines()]
    folders = sorted({ln.split("/")[0] for ln in then if ln.split("/")[0].endswith(".Report")} |
                     {p.name for p in root.glob("*.Report")})
    if not folders:
        raise VersionError("there are no report files to go back to")
    import shutil
    from . import deskgate as DG
    for f in folders:                                     # v1.13.23: asked for every report before the first one changes
        DG.check(root / f, DG.WRITE)
    with DG.whole(*(root / f for f in folders)) as w:     # and they all go back, or none does
        def bring(at):
            """What git writes isn't seen by the gate: asked right before it, and its files noted as this step's own."""
            DG.check(root / at, DG.WRITE)
            git(root, "checkout", sha, "--", at, check=True)
            w.made(root / at)
        for f in folders:
            shutil.rmtree(root / f, ignore_errors=True)
            if any(ln.startswith(f + "/") for ln in then):
                bring(f)
            pbip = f[:-len(".Report")] + ".pbip"          # v1.13.1: the file that opens it goes back with it
            if pbip in then:
                w.keep(root / pbip, root / f)
                bring(pbip)
            elif (root / pbip).exists():
                (root / pbip).unlink()
    save(root, why)
    return why


def has_report(root):
    return any(pathlib.Path(root).glob("*.Report/definition"))


def undo_build(root, desktop_open=None, now=None):
    root = pathlib.Path(root)
    if not is_project_repo(root):
        raise VersionError("undo works in a report project")
    _refuse_if_unsafe(root, desktop_open)
    h = history(root)
    i = next((k for k, (_, _, why) in enumerate(h) if why.startswith("after a build")), None)
    if i is None or i + 1 >= len(h):
        raise VersionError("there's no build to undo yet")
    sha, dt, why = h[i + 1]
    return _restore(root, sha, f"undid the last build (back to {plain_time(dt, now)})")
