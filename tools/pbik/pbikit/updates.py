"""Kit updates (v1.13): a quick check for a newer core release, and "update framework".

    pbik update check            is a newer kit release out? (at /kit-start and in setup; a few seconds at most)
    pbik update apply [--to V]   "update framework": the newest release (or V), through the core import, what's new,
                                 then the setup check again

Where releases come from: kit.local.json `coreSource` (this machine), else the active layer's `policy.updateSource`
(a company's own copy of the core), else the kit's git remote `origin`. A release is a tag v<major>.<minor>.<patch>
with core-manifest.json in it (docs/architecture/core-and-layers.md); an annotated tag's message may name the core
fingerprint, which the import then expects. Never during a build (a build in progress, or Desktop holding unsaved
changes), never silent: apply always says what it will do and what changed.
"""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile

from . import layers as LY, core as CO

KIT = pathlib.Path(__file__).resolve().parents[3]
TAG = re.compile(r"refs/tags/v(\d+\.\d+\.\d+)(\^\{\})?$")
BUILD_LOCK = pathlib.Path(".pbik") / "building"


def source(root=KIT):
    loc = LY.local_settings(root).get("coreSource")
    if loc:
        return loc
    pol = LY.policy("updateSource", None, root)
    if pol:
        return pol
    try:
        r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def releases(src, timeout=8, runner=None):
    """The release versions at the source, newest last, or None when it can't be reached."""
    try:
        r = (runner or subprocess.run)(["git", "ls-remote", "--tags", src], capture_output=True, text=True,
                                       timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    vs = {m.group(1) for ln in r.stdout.splitlines() for m in [TAG.search(ln.split("\t")[-1])] if m}
    return sorted(vs, key=CO.vt)


def current(root=KIT):
    try:
        m = CO.read_manifest(root) or {}
    except CO.CoreError:
        m = {}
    return m.get("version") or CO.version_info(root)[0]


def check(root=KIT, runner=None):
    """(newer version or None, plain line)."""
    if CO.is_source(root):
        return None, "This is where the kit is made: no update check."
    src = source(root)
    if not src:
        return None, "I couldn't tell where kit updates come from (no update source)."
    vs = releases(src, runner=runner)
    cur = current(root)
    if vs is None:
        return None, f"Kit {cur}: I couldn't check for a newer one (no connection to the update source)."
    newer = [v for v in vs if CO.vt(v) > CO.vt(cur)]
    if not newer:
        return None, f"Kit {cur} is the newest."
    return newer[-1], f"Kit {newer[-1]} is out (you have {cur}). Update now? Say 'update framework'."


def update_item(root=KIT, runner=None):
    from .setup import Item, GREEN, YELLOW
    v, line = check(root, runner)
    return Item(YELLOW if v else GREEN, "Kit update", line.split(" Say ")[0] if v else line,
                "Say 'update framework' when you're not in the middle of a build." if v else "", "kit")


def busy(root=KIT):
    """Why an update must wait, or None: a build running here, or Desktop holding unsaved changes."""
    if (pathlib.Path(root) / BUILD_LOCK).exists():
        return "a build is running"
    from . import deskgate as DG
    try:
        DG.check(None, DG.TOUCH)                       # v1.13.23: every open window, through the one gate
    except DG.Stop as e:
        return ("Power BI Desktop doesn't say whether it has unsaved changes" if e.why else
                "Power BI Desktop has unsaved changes")
    return None


def tag_fingerprint(src, version, runner=None):
    """The core fingerprint named in an annotated tag's message, or None."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-tag-"))
    try:
        run = runner or subprocess.run
        r = run(["git", "init", "-q", str(tmp)], capture_output=True, text=True)
        r = run(["git", "-C", str(tmp), "fetch", "-q", "--depth", "1", src, f"refs/tags/v{version}:refs/tags/v{version}"],
                capture_output=True, text=True, timeout=120)
        if r.returncode:
            return None
        r = run(["git", "-C", str(tmp), "tag", "-l", "--format=%(contents)", f"v{version}"], capture_output=True,
                text=True)
        m = re.search(r"fingerprint:?\s*([0-9a-f]{12,64})", r.stdout or "")
        return m.group(1) if m else None
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def whats_new(folder, since):
    """VERSIONS.md release rows newer than `since` in a downloaded core, as plain lines."""
    f = pathlib.Path(folder) / "VERSIONS.md"
    if not f.exists():
        return []
    rows = re.findall(r"^\| v(\d+\.\d+(?:\.\d+)?) \| [^|]*\| [^|]*\| [^|]*\| [^|]*\| (.*?) \|\s*$",
                      f.read_text(encoding="utf-8"), re.M)
    return [f"{v}: {note.split('. ')[0][:200]}" for v, note in rows if CO.vt(v) > CO.vt(since)]


def apply(root=KIT, to=None, out=print, runner=None, tests=True, setup_after=True):
    root = pathlib.Path(root)
    if CO.is_source(root):
        out("This is where the kit is made, so it isn't updated from a release.")
        return 1
    why = busy(root)
    if why:
        out(f"Not now: {why}. Finish or save it, close Desktop, then say 'update framework' again.")
        return 1
    src = source(root)
    newest, line = check(root, runner)
    version = to or newest
    if not version:
        out(line)
        return 0
    cur = current(root)
    out(f"Updating the kit from {cur} to {version}: the kit's own files are replaced, your reports, your company "
        "layer and this laptop's settings stay as they are. Then I run every test and the setup check.")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-update-"))
    try:
        dest = tmp / f"core-{version}"
        r = (runner or subprocess.run)(["git", "-c", "core.longpaths=true", "clone", "-q", "--depth", "1", "--branch",
                                        f"v{version}", src, str(dest)], capture_output=True, text=True, timeout=900)
        if r.returncode:
            out("I couldn't download the new kit: " + ((r.stderr or "").strip().splitlines() or ["no message"])[-1])
            return 1
        for ln in whats_new(dest, cur):
            out(f"New in {ln}")
        code = CO.import_release(dest, root=root, expect=tag_fingerprint(src, version, runner), tests=tests, out=out,
                                 ready=lambda: busy(root))     # v1.13.23: asked again after the download, last
    finally:
        shutil.rmtree(CO._lp(tmp), ignore_errors=True)
    if code == 0 and setup_after:
        from . import setup as SU
        SU.run(root, check_only=True, build=False, out=out)
    return code
