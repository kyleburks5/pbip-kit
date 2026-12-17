"""The core: the general kit, released as a whole and replaced as a whole (v1.12.6, docs/architecture/core-and-layers.md).

    pbik core verify                    does this kit's core match the record of its release (core-manifest.json)?
    pbik core release [--out DIR]       (where the core is made) the release zip, manifest, version and changelog
    pbik core import <zip> [--dry-run]  replace the core wholesale with a release; keep layers/, projects/, local settings
    pbik core source --here             (once) mark this folder as the place the core is made

Core files are every file of the kit except: layers/<name>/ (a company layer; layers/example/ ships with the core),
projects/, releases/, .pbik/, kit.local.json, the files `pbik layer sync` writes, and the Model and Reference drop
folders. core-manifest.json at the kit root records each core file's SHA-256 (text files with LF line ends, so a
checkout's line endings don't count), the core version, pbik's version and the release date.

Release refuses unless pbik is numbered above the last work kit version in MERGE-NOTES.md and the version is above
the last release. Import refuses while the working core has edits its release doesn't have (it lists them: each
belongs in the layer or on the bring-home list), checks every file of the zip against the zip's manifest, keeps a
backup zip of the old core in .pbik/core-backups/ (import it with --allow-older to go back), removes every old core
file, writes the new ones, syncs the layer, runs every test suite and says the result in plain words.
"""
import datetime, fnmatch, hashlib, io, json, os, pathlib, re, shutil, subprocess, sys, zipfile

KIT = pathlib.Path(__file__).resolve().parents[3]
MANIFEST = "core-manifest.json"
RELEASE_DIR = "_release"                 # inside a zip: the release's own manifest and changelog (never extracted)
SOURCE_MARK = pathlib.Path(".pbik") / "core-source"
BACKUPS = pathlib.Path(".pbik") / "core-backups"
NOT_CORE = ("projects/*", "releases/*", ".pbik/*", ".git/*", "kit.local.json", MANIFEST, "Model/*", "Reference/*",
            ".claude/rules/layer/*", ".claude/commands/layer/*", ".github/prompts/layer-*.prompt.md",
            ".github/instructions/layer*.instructions.md")
PRIVATE = ("design/udf/library/",)       # used with the author's permission: private, never public (export check)
WORK_RE = re.compile(r"Last work kit version: pbik (\d+\.\d+\.\d+)")


class CoreError(Exception):
    pass


def vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3]) + (0,) * max(0, 3 - len(re.findall(r"\d+", str(v))))


def _lp(p):
    """A path Windows can open past 260 characters (the Desktop reference's file names are long)."""
    s = str(pathlib.Path(p).resolve())
    return "\\\\?\\" + s if os.name == "nt" and not s.startswith("\\\\?\\") else s


def is_core(rel):
    rel = rel.replace("\\", "/")
    if rel.startswith("layers/") and not rel.startswith("layers/example/"):
        return False
    if "/__pycache__/" in f"/{rel}" or rel.endswith(".pyc"):
        return False
    return not any(fnmatch.fnmatch(rel, g) for g in NOT_CORE)


def digest(data):
    """SHA-256 of a file's bytes; text (no NUL in the first 8 KB) with CRLF read as LF."""
    if b"\0" not in data[:8192]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with open(_lp(path), "rb") as f:
        return digest(f.read())


def _git_files(root):
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "-co", "--exclude-standard"],
                           cwd=root, capture_output=True)
    except OSError:
        return None
    if r.returncode:
        return None
    return sorted({x for x in r.stdout.decode("utf-8", "replace").split("\0") if x})


def core_files(root=None, with_git=True):
    """Relative paths of the core files present here (git's view: tracked and not ignored), or None without git."""
    root = pathlib.Path(root or KIT)
    files = _git_files(root) if with_git else None
    if files is None:
        return None
    return [f for f in files if is_core(f) and os.path.isfile(_lp(root / f))]


def version_info(root=None):
    """(kit version from VERSIONS.md's newest release row, pbik version)."""
    root = pathlib.Path(root or KIT)
    text = (root / "VERSIONS.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| v(\d+\.\d+(?:\.\d+)?) \|", text.split("## Releases", 1)[-1], re.M)
    if not rows:
        raise CoreError("VERSIONS.md has no release rows")
    init = (root / "tools" / "pbik" / "pbikit" / "__init__.py").read_text(encoding="utf-8")
    pbik = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", init).group(1)
    return rows[-1], pbik


def work_version(root=None):
    root = pathlib.Path(root or KIT)
    m = WORK_RE.search((root / "MERGE-NOTES.md").read_text(encoding="utf-8")) if (root / "MERGE-NOTES.md").exists() else None
    return m.group(1) if m else None


def read_manifest(root=None):
    f = pathlib.Path(root or KIT) / MANIFEST
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except ValueError:
        raise CoreError(f"{MANIFEST} isn't valid JSON")


def build_manifest(root=None, version=None, today=None, files=None):
    root = pathlib.Path(root or KIT)
    kv, pbik = version_info(root)
    files = files if files is not None else core_files(root)
    if files is None:
        raise CoreError("git isn't available here: the release needs git to tell core files from ignored ones")
    hashes = {f: file_hash(root / f) for f in files}
    whole = hashlib.sha256("".join(f"{k}\0{v}\n" for k, v in sorted(hashes.items())).encode()).hexdigest()
    return {"core": "pbip-kit core", "version": version or kv, "pbik": pbik,
            "released": today or datetime.date.today().isoformat(), "count": len(hashes), "sha256": whole,
            "private": [p for p in PRIVATE if any(f.startswith(p) for f in hashes)],
            "note": "Generated by pbik core release. Every core file and its SHA-256 (text read with LF line ends). "
                    "Edit the core only where it is made; company content goes in layers/<name>/.",
            "files": dict(sorted(hashes.items()))}


# ---------------------------------------------------------------- verify
def is_source(root=None):
    root = pathlib.Path(root or KIT)
    try:
        return pathlib.Path((root / SOURCE_MARK).read_text(encoding="utf-8").strip()).resolve() == root.resolve()
    except OSError:
        return False


def mark_source(root=None):
    root = pathlib.Path(root or KIT)
    (root / SOURCE_MARK).parent.mkdir(parents=True, exist_ok=True)
    (root / SOURCE_MARK).write_text(str(root.resolve()) + "\n", encoding="utf-8")
    hooks_on(root)


HOOKS = "tools/hooks/git"


def hooks_on(root=None):
    """v1.13.1: switch on the kit's git hooks (the export check before every commit, tag and push)."""
    root = pathlib.Path(root or KIT)
    if (root / HOOKS).is_dir():
        subprocess.run(["git", "config", "core.hooksPath", HOOKS], cwd=root, capture_output=True)


def hooks_are_on(root=None):
    root = pathlib.Path(root or KIT)
    r = subprocess.run(["git", "config", "core.hooksPath"], cwd=root, capture_output=True, text=True)
    return r.stdout.strip().replace("\\", "/") == HOOKS


def export_gate(root, hook="release"):
    """The export check as a hard gate (v1.13.1): (exit code, plain message). The check comes from the kit being
    released, so it checks that kit's own files, commits and tags."""
    import importlib.util
    f = pathlib.Path(root) / "tools" / "export_check.py"
    if not f.exists():
        return 1, ("Stopped: this kit has no export check (tools/export_check.py), so nothing can be released from "
                   "it. Put it back from the last core release.")
    spec = importlib.util.spec_from_file_location("export_check_gate", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    code, msg = mod.gate(hook)
    return code, msg


def drift(root=None, man=None):
    """{"changed": [...], "missing": [...], "added": [...] or None without git} against the manifest."""
    root = pathlib.Path(root or KIT)
    man = man if man is not None else read_manifest(root)
    if not man:
        raise CoreError(f"no {MANIFEST} here: this kit has no record of a core release yet")
    rec = man.get("files") or {}
    changed, missing = [], []
    for f, h in rec.items():
        p = root / f
        if not os.path.isfile(_lp(p)):
            missing.append(f)
        elif file_hash(p) != h:
            changed.append(f)
    have = core_files(root)
    added = None if have is None else [f for f in have if f not in rec]
    return {"changed": changed, "missing": missing, "added": added}


def drift_lines(d):
    out = []
    for kind, label in (("changed", "changed"), ("missing", "removed"), ("added", "added")):
        for f in d.get(kind) or []:
            out.append(f"{f} ({label})")
    return out


def verify(root=None, out=print):
    """0 when the core matches its release record, 1 when it doesn't (or there's no record), 2 when it can't tell."""
    root = pathlib.Path(root or KIT)
    from . import projectsetup as PS
    if PS.kind(root) == "project":
        out("This is a report project, not a kit: the core check is for the kit folder itself (a project changes "
            "its own design files and drops the master-only ones).")
        return 0
    try:
        man = read_manifest(root)
        if not man:
            out(f"This kit has no record of a core release ({MANIFEST}), so its core can't be checked. The place the "
                "core is made creates one with pbik core release; a company kit gets one from pbik core import.")
            return 1
        d = drift(root, man)
    except CoreError as e:
        out(str(e))
        return 2
    lines = drift_lines(d)
    head = (f"core {man.get('version')} (pbik {man.get('pbik')}, released {man.get('released')}, fingerprint "
            f"{str(man.get('sha256', ''))[:12]})")
    if not lines:
        out(f"{head}: all {man.get('count')} core files match the release"
            + ("" if d["added"] is not None else " (git isn't available, so added files weren't looked for)") + ".")
        return 0
    out(f"{head}: {len(lines)} core file(s) differ from the release:")
    for ln in lines:
        out(f"  {ln}")
    if is_source(root):
        out("This is where the core is made, so these are unreleased core edits: pbik core release records them.")
    else:
        out("A core file is replaced wholesale by the next core import, so an edit here would be lost. Put "
            "company-specific content in the layer (layers/<name>/), and write a general improvement on the layer's "
            "bring-home list (layers/<name>/bring-home.md) as a description for the core, then undo the edit.")
    return 1


# ---------------------------------------------------------------- release
def changelog(root=None):
    root = pathlib.Path(root or KIT)
    text = (root / "VERSIONS.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    sec = text.split("## Releases", 1)[-1].split("\n## ", 1)[0]
    return "# Core changelog\n\nThe release rows of VERSIONS.md (newest last).\n\n## Releases" + sec.rstrip() + "\n"


def release(root=None, out_dir=None, today=None, out=print, force_not_source=False):
    root = pathlib.Path(root or KIT)
    if not (is_source(root) or force_not_source):
        raise CoreError("This folder isn't marked as the place the core is made, so it can't release one (a company "
                        "kit imports the core instead). Where the core is made, run pbik core source --here once.")
    kv, pbik = version_info(root)
    work = work_version(root)
    if work and vt(pbik) <= vt(work):
        raise CoreError(f"pbik {pbik} isn't above the work kit's pbik {work} (MERGE-NOTES.md): number the core higher")
    prev = read_manifest(root)
    if prev and vt(kv) < vt(prev.get("version", "0")):
        raise CoreError(f"core {kv} is below the last release {prev.get('version')}: add a newer row to VERSIONS.md")
    code, msg = export_gate(root, "release")        # v1.13.1: any finding stops the release
    if code:
        raise CoreError(msg)
    if msg:
        out(msg)                                     # the allow-list changes, said every time
    hooks_on(root)                                   # and the commit, tag and push that follow are gated too
    man = build_manifest(root, today=today)
    (root / MANIFEST).write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    dest = pathlib.Path(out_dir) if out_dir else root / "releases"
    dest.mkdir(parents=True, exist_ok=True)
    base = f"pbip-kit-core-{kv}"
    zf = dest / f"{base}.zip"
    log = changelog(root)
    with zipfile.ZipFile(zf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in man["files"]:
            with open(_lp(root / f), "rb") as fh:
                z.writestr(f, fh.read())
        z.writestr(MANIFEST, json.dumps(man, indent=1, ensure_ascii=False) + "\n")
        z.writestr(f"{RELEASE_DIR}/manifest.json", json.dumps(man, indent=1, ensure_ascii=False) + "\n")
        z.writestr(f"{RELEASE_DIR}/VERSION", f"{kv}\npbik {pbik}\n")
        z.writestr(f"{RELEASE_DIR}/CHANGELOG.md", log)
    (dest / f"{base}.manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (dest / f"{base}.CHANGELOG.md").write_text(log, encoding="utf-8")
    out(f"Core {kv} released (pbik {pbik}{f', above the work kit pbik {work}' if work else ''}): {man['count']} files, "
        f"{zf.name} ({zf.stat().st_size // 1024} KB) with its manifest and changelog in {dest.name}/.")
    if man["private"]:
        out("It holds the private UDF library (used with the author's permission): share the release only with kits "
            "allowed to have it, never publicly.")
    return zf, man


# ---------------------------------------------------------------- import
def _safe(name):
    n = name.replace("\\", "/")
    return not (n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"))


def _skippable(rel):
    """Files in a downloaded or checked-out core that aren't part of it: git's own folder, Python caches (running
    pbik from the download makes them), and paths that are never core (local settings, releases, .pbik/)."""
    rel = rel.replace("\\", "/")
    return rel.startswith(".git/") or rel == ".git" or not is_core(rel)


def _walk(folder):
    folder = pathlib.Path(folder)
    out = []
    for dp, dns, fns in os.walk(_lp(folder)):
        dns[:] = [d for d in dns if d not in (".git", "__pycache__")]
        for fn in fns:
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, _lp(folder)).replace("\\", "/")
            out.append(rel)
    return out


def read_release(src):
    """(manifest, {path: bytes}, kind) of a core source, every file checked against its manifest. A source is:
    - a release zip (`pbik core release`: the manifest in _release/manifest.json);
    - GitHub's download of a tag (Code > Download ZIP, or the tag's zip: one top folder holding core-manifest.json),
      as the zip or extracted;
    - a folder: an extracted download or a git checkout of the tag (core-manifest.json at its root)."""
    p = pathlib.Path(src)
    name = p.name
    if os.path.isdir(_lp(p)):
        mf = p / MANIFEST
        if not os.path.isfile(_lp(mf)):
            inner = [d for d in p.iterdir() if d.is_dir() and (d / MANIFEST).exists()]
            if len(inner) != 1:
                raise CoreError(f"{name} has no {MANIFEST}: not a core download or checkout")
            p, mf = inner[0], inner[0] / MANIFEST
        try:
            man = json.loads(pathlib.Path(_lp(mf)).read_text(encoding="utf-8"))
        except ValueError:
            raise CoreError(f"{name}: {MANIFEST} isn't valid JSON")
        files = {}
        for rel in _walk(p):
            if rel == MANIFEST or _skippable(rel):
                continue
            with open(_lp(p / rel), "rb") as fh:
                files[rel] = fh.read()
        kind = "folder"
    else:
        try:
            z = zipfile.ZipFile(_lp(p))
        except (OSError, zipfile.BadZipFile) as e:
            raise CoreError(f"{name} isn't a core release zip or download ({e})")
        with z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            bad = [n for n in names if not _safe(n)]
            if bad:
                raise CoreError(f"the zip has unsafe paths ({bad[0]}): not imported")
            if f"{RELEASE_DIR}/manifest.json" in names:
                man = json.loads(z.read(f"{RELEASE_DIR}/manifest.json"))
                top, kind = "", "release zip"
            else:
                tops = {n.split("/", 1)[0] for n in names}
                top = next(iter(tops)) + "/" if len(tops) == 1 else ""
                if f"{top}{MANIFEST}" not in names:
                    raise CoreError(f"{name} has no {RELEASE_DIR}/manifest.json or {MANIFEST}: not a core release "
                                    "or a download of a release tag")
                man = json.loads(z.read(f"{top}{MANIFEST}"))
                kind = "tag download"
            files = {}
            for n in names:
                rel = n[len(top):] if top and n.startswith(top) else n
                if rel.startswith(RELEASE_DIR + "/") or rel == MANIFEST or _skippable(rel):
                    continue
                files[rel] = z.read(n)
    rec = man.get("files") or {}
    wrong = [n for n, h in rec.items() if n not in files or digest(files[n]) != h]
    extra = [n for n in files if n not in rec]
    if wrong or extra:
        raise CoreError(f"the {kind} doesn't match its own manifest ({(wrong + extra)[0]}"
                        f"{f' and {len(wrong) + len(extra) - 1} more' if len(wrong) + len(extra) > 1 else ''}): not imported")
    not_core = [n for n in rec if not is_core(n)]
    if not_core:
        raise CoreError(f"the release lists files that aren't core files ({not_core[0]}): not imported")
    return {**man, "_source": kind}, files


def _remove(root, rel):
    p = root / rel
    try:
        os.remove(_lp(p))
    except FileNotFoundError:
        pass
    d = p.parent
    while d != root and d.is_dir():
        try:
            with os.scandir(_lp(d)) as it:
                if any(it):
                    break
            os.rmdir(_lp(d))
        except OSError:
            break
        d = d.parent


def backup(root, man, files_rel):
    root = pathlib.Path(root)
    (root / BACKUPS).mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    zf = root / BACKUPS / f"core-{(man or {}).get('version', 'unrecorded')}-{stamp}.zip"
    present = [f for f in files_rel if os.path.isfile(_lp(root / f))]
    rec = {}
    with zipfile.ZipFile(zf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in present:
            with open(_lp(root / f), "rb") as fh:
                data = fh.read()
            z.writestr(f, data)
            rec[f] = digest(data)
        bm = {**(man or {}), "files": rec, "count": len(rec), "note": "backup taken by pbik core import"}
        z.writestr(f"{RELEASE_DIR}/manifest.json", json.dumps(bm, indent=1) + "\n")
    return zf


def run_tests(root):
    r = subprocess.run([sys.executable, str(pathlib.Path(root) / "tools" / "run_tests.py"), "--all"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode, lines


def import_release(zpath, root=None, dry_run=False, allow_older=False, first=False, tests=True, out=print,
                   expect=None, ready=None):
    """Replace the core with a release. Returns 0 (imported, tests pass), 1 (refused or tests fail).
    ready: asked right before the first file changes: why it must wait, or None (the update's look at Desktop, v1.13.23).
    root: the kit to import into (`--into`; default: the kit this pbik runs from). Run it from the downloaded core to
    import into a kit whose own pbik has no `core import` yet (MERGE-NOTES step 2)."""
    root = pathlib.Path(root or KIT)
    from . import projectsetup as PS, layers as LY
    if not PS.is_kit(root):
        raise CoreError(f"{root} isn't a kit folder (no CLAUDE.md and tools/pbik): name the kit with --into")
    if PS.kind(root) == "project":
        raise CoreError("This is a report project: import the core into the kit, then copy the kit for new projects.")
    if os.path.isdir(_lp(zpath)) and pathlib.Path(zpath).resolve() == root.resolve():
        raise CoreError("the core to import is this kit itself: download or check out the release tag into a folder "
                        "of its own, and import from there with --into <kit>")
    new_man, files = read_release(zpath)
    kind = new_man.pop("_source", "release")
    fp = new_man.get("sha256", "")
    out(f"Read core {new_man.get('version')} (pbik {new_man.get('pbik')}) from the {kind}: all {len(files)} files match "
        f"its manifest; core fingerprint {fp[:12]}.")
    if expect and not fp.startswith(expect.lower()):
        raise CoreError(f"the core fingerprint {fp[:12]} isn't the expected {expect}: not imported (compare with "
                        "pbik core verify where the core is made)")
    cur = read_manifest(root)
    if cur:
        d = drift(root, cur)
        lines = drift_lines(d)
        if lines:
            out(f"Not imported: this kit's core has {len(lines)} edit(s) its release (core {cur.get('version')}) "
                "doesn't have. Each one would be lost:")
            for ln in lines:
                out(f"  {ln}")
            out("Move company content into the layer, write general improvements on the bring-home list, undo the "
                "edits (git can restore a core file), and import again.")
            return 1
        old = list((cur.get("files") or {}).keys())
        if not allow_older and vt(new_man.get("version", "0")) < vt(cur.get("version", "0")):
            raise CoreError(f"core {new_man.get('version')} is older than this kit's core {cur.get('version')}: "
                            "pass --allow-older to go back on purpose")
    elif first:
        have = core_files(root)
        if have is None:
            raise CoreError("git isn't available: a first import needs git to know the kit's files")
        old = have
    else:
        out(f"Not imported: this kit has no record of a core release ({MANIFEST}), so the import can't tell its core "
            "files from local edits. For the first import, move every company-only part into the layer first, then "
            "import with --first (every kit file outside layers/, projects/ and the local settings is then replaced).")
        return 1
    gone = [f for f in old if f not in files]
    out(f"Core {cur.get('version') if cur else '(none recorded)'} -> {new_man.get('version')} (pbik "
        f"{new_man.get('pbik')}): {len(files)} file(s) written, {len(gone)} old core file(s) removed; layers/, "
        "projects/ and the local settings are kept.")
    if dry_run:
        for f in gone[:40]:
            out(f"  would remove {f}")
        out("Dry run: nothing changed.")
        return 0
    bz = backup(root, cur, old)
    why = ready() if ready else None
    if why:
        out(f"Not imported, nothing changed: {why}.")
        return 1
    out(f"The old core is kept in {bz.relative_to(root).as_posix()} (import it with --allow-older to go back).")
    for f in old:
        _remove(root, f)
    for f, data in files.items():
        p = root / f
        os.makedirs(_lp(p.parent), exist_ok=True)
        with open(_lp(p), "wb") as fh:
            fh.write(data)
    (root / MANIFEST).write_text(json.dumps(new_man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        LY.sync(root, out=out)
    except LY.LayerError as e:
        out(f"The layer needs a look after the import: {e}")
    for ln in LY.layer_warnings(root):
        out(ln)
    if not tests:
        out("Imported. Tests not run (--no-tests).")
        return 0
    out("Running every test suite on the new core ...")
    code, lines = run_tests(root)
    summary = next((ln for ln in reversed(lines) if "suite(s) passed" in ln), "no test summary")
    if code == 0:
        out(f"Imported core {new_man.get('version')}: {summary}. The layer and projects were kept.")
        return 0
    fails = [ln for ln in lines if ln.startswith("FAIL")]
    out(f"Imported core {new_man.get('version')}, but tests failed: {summary}.")
    for ln in fails:
        out(f"  {ln}")
    out(f"To go back: pbik core import {bz.relative_to(root).as_posix()} --allow-older")
    return 1
