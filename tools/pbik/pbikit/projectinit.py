"""`pbik project init <name>`: a new report project in its own folder beside the kit (or --parent).

One folder = one project (v1.7): the usual way is that the person copies the kit to a new folder and opens it, and
`pbik project setup` turns that copy into the project on first run. `project init` does the same from the master kit
for someone who'd rather the agent made the copy: the kit's git-tracked files, minus the master-only ones, in
<parent>/<name>, with the Model and Reference folders and its own git repository. Never inside the master kit. Sets
the data class, writes design/status.json, makes a first commit, and, with --from-pack, starts from a model pack at
the plan step. Raising the data class is an agent step; lowering it later is the "Loosen the data class" task (a
person).

v1.13.2, linked projects (the default for new projects): a project holds only its own files and uses the installed
kit, so it never goes stale after "update framework". In the folder: design/specs/project.json and design/status.json,
the project's own design/tokens.json and theme, the Model and Reference folders, .pbik/kit.json (where the kit is,
its version, and this machine's layer and target Desktop when the project was made), and small agent files that point
at the kit: CLAUDE.md (imports the kit's), .claude/settings.json (the kit's safety hooks), .github/copilot-
instructions.md and .vscode/settings.json. pbik, the design scripts (`pbik script <name>`), the templates and the
Desktop scripts all come from the kit. `copy=True` keeps the old full copy (a kit copied by hand is set up as a
project by `pbik project setup`).
"""
import fnmatch, pathlib, re, shutil, subprocess

from . import dataclass_ as DC

KIT = pathlib.Path(__file__).resolve().parents[3]


class InitError(Exception):
    pass


def slug(name):
    s = re.sub(r"[^A-Za-z0-9 _-]+", "", name or "").strip()
    if not s:
        raise InitError("give the project a name (letters, digits, spaces, '-' or '_')")
    return s


def _master_only_globs(kit=KIT):
    f = pathlib.Path(kit) / "tools" / "master-only.txt"
    if not f.exists():
        return []
    return [g for g in (ln.split("#", 1)[0].strip() for ln in f.read_text(encoding="utf-8").splitlines()) if g]


def kit_files(kit=KIT):
    r = subprocess.run(["git", "ls-files", "-z"], cwd=kit, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise InitError("the kit isn't a git repository: copy it by hand")
    return [f for f in r.stdout.split("\0") if f]


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, encoding="utf-8")


LINK = pathlib.Path(".pbik") / "kit.json"
# the project's own starters, copied once (the project changes them); everything else comes from the kit
OWN_FILES = ("design/tokens.json", "design/themes/pbip-polish.json")


def linked_kit(root):
    """The kit a linked project uses (its .pbik/kit.json), or None for a copied project or the kit itself."""
    import json
    f = pathlib.Path(root) / LINK
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    k = pathlib.Path(d.get("kit") or "")
    return k if (k / "tools" / "pbik" / "pbikit").is_dir() else None


def machine_choices(kit=KIT):
    """v1.13.2: this machine's choices a new project inherits before its first build: the active layer and the target
    Desktop (and the other kit.local.json keys)."""
    from . import layers as LY
    loc = LY.local_settings(kit)
    return {k: loc[k] for k in ("layer", "targetDesktop", "allowPreviewVisuals", "harnessBrowser", "node",
                                "noDownloads") if loc.get(k) not in (None, "", False)}


def _agent_files(target, kit):
    """The small files an agent needs in the project folder, pointing at the installed kit (never copies of it)."""
    import json
    k = str(pathlib.Path(kit).resolve())
    kp = k.replace("\\", "/")
    py = f'python "{kp}/tools/pbik/pbik.py"'
    (target / "CLAUDE.md").write_text(
        "# Report project (pbip-kit, linked)\n\n"
        "This folder holds one report project's own files only. The kit it uses is installed at\n"
        f"`{kp}` and is never copied here, so an update of the kit reaches this project at once.\n\n"
        f"- Run pbik as `pbik` (installed), or `{py}`; where the kit's instructions say\n"
        "  `python tools/pbik/pbik.py <command>`, run that instead.\n"
        "- Where they say `python design/scripts/<script>.py ...`, run `pbik script <script> ...` (it runs the kit's\n"
        "  script on this project).\n"
        f"- The kit's commands are in `{kp}/.claude/commands/` (start.md is the main flow) and its rules in\n"
        f"  `{kp}/.claude/rules/`.\n\n"
        f"@{kp}/CLAUDE.md\n", encoding="utf-8")
    src_of = lambda rel: next((b / rel for b in (pathlib.Path(kit), KIT) if (b / rel).exists()), KIT / rel)  # noqa
    hooks = json.loads(src_of(".claude/settings.json").read_text(encoding="utf-8"))
    for grp in hooks.get("hooks", {}).values():          # the same safety hooks, found in the kit, not here
        for m in grp:
            for h in m.get("hooks", []):
                h["command"] = h["command"].replace("os.environ.get('CLAUDE_PROJECT_DIR') or '.'", repr(kp))
    (target / ".claude").mkdir(parents=True, exist_ok=True)
    (target / ".claude" / "settings.json").write_text(json.dumps(hooks, indent=2) + "\n", encoding="utf-8")
    gh = target / ".github"
    (gh / "hooks").mkdir(parents=True, exist_ok=True)
    (gh / "copilot-instructions.md").write_text(
        "# Report project (pbip-kit, linked)\n\n"
        f"Follow the kit's instructions in `{kp}/.github/copilot-instructions.md` and its prompts in\n"
        f"`{kp}/.github/prompts/`. Run pbik as `pbik` or `{py}`; design scripts as `pbik script <name>`.\n",
        encoding="utf-8")
    from . import agenthook as AH
    gh_hooks = json.loads(src_of(".github/hooks/pbik-guards.json").read_text(encoding="utf-8"))
    for h in gh_hooks["hooks"]["PreToolUse"]:
        check = h["command"].split()[-1]
        h["command"] = f'python3 "{kp}/tools/hooks/agent_hook.py" {check}'
        h["windows"] = AH.windows_command(check, k)      # v1.13.4: passes on exit 2 (PowerShell -Command)
    (gh / "hooks" / "pbik-guards.json").write_text(json.dumps(gh_hooks, indent=2) + "\n", encoding="utf-8")
    vs = target / ".vscode"
    vs.mkdir(exist_ok=True)
    src = pathlib.Path(kit) / ".vscode" / "settings.json"
    (vs / "settings.json").write_text(src.read_text(encoding="utf-8") if src.exists() else "{}\n", encoding="utf-8")


def init_linked(target, kit, cls):
    """v1.13.2: a project with only its own files, using the installed kit."""
    import json
    from . import __version__
    target.mkdir(parents=True, exist_ok=True)
    for rel in OWN_FILES:
        src = pathlib.Path(kit) / rel
        if src.exists():
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target / rel)
    _agent_files(target, kit)
    (target / LINK).parent.mkdir(parents=True, exist_ok=True)
    (target / LINK).write_text(json.dumps({"kit": str(pathlib.Path(kit).resolve()), "pbik": __version__,
                                           "machine": machine_choices(kit)}, indent=2) + "\n", encoding="utf-8")
    (target / ".gitignore").write_text("Model/\nReference/\n.pbik/*\n!.pbik/kit.json\n*.abf\n.pbi/cache.abf\n"
                                       "_snapshots/\n", encoding="utf-8")


# ---------------------------------------------------------------- v1.13.4: "refresh project"
# a project's own work, never set aside even where the kit has a file of the same name
PROJECT_OWN = ("design/specs/", "design/status.json", "design/reference/", "design/wireframes/", "design/reviews/",
               "design/udf/packages.json", "data/", "Model/", "Reference/", "_snapshots/", ".git/", ".pbik/",
               "kit.local.json", ".gitignore", *OWN_FILES)
SET_ASIDE = pathlib.Path(".pbik") / "old-kit-copy"


class RefreshError(Exception):
    pass


def installed_kit(root, kit=None):
    """The installed kit a project should use: --kit, the project's .pbik/kit.json, the kit this pbik runs from (when
    that isn't the project), or the kit `setup framework` recorded for this person."""
    from . import layers as LY
    root = pathlib.Path(root).resolve()
    cands = [kit, linked_kit(root), None if KIT.resolve() == root else KIT, (LY._read(LY.person_file()) or {}).get("kit")]
    for c in cands:
        if c and (pathlib.Path(c) / "tools" / "pbik" / "pbikit").is_dir() and pathlib.Path(c).resolve() != root:
            return pathlib.Path(c).resolve()
    return None


def _kit_list(k):
    """The installed kit's files: git's list, else its release record (core-manifest.json, a kit imported from a
    release has no history of its own)."""
    import json
    try:
        return kit_files(k)
    except (InitError, OSError):
        pass
    try:
        return list(json.loads((pathlib.Path(k) / "core-manifest.json").read_text(encoding="utf-8"))["files"])
    except (OSError, ValueError, KeyError):
        raise RefreshError("I can't tell which files are the kit's: the installed kit has no file list") from None


def _own(rel):
    top = rel.split("/", 1)[0]
    return (any(rel == p or rel.startswith(p) for p in PROJECT_OWN)
            or top.endswith((".Report", ".SemanticModel")) or (("/" not in rel) and rel.endswith(".pbip")))


def refresh(root=".", kit=None, dry_run=False, out=print, today=None):
    """Make a project use the installed kit. A copied project (a full copy of the kit's files, before v1.13.2): its
    copies of kit files are set aside inside the project (.pbik/old-kit-copy/<date>/, nothing deleted) and it becomes
    a linked project. A linked project: its agent files (CLAUDE.md, the safety hooks, Copilot and VS Code files) and
    .pbik/kit.json are written again from the installed kit. Returns {"setAside": [...], "changed": [...], "kit": path}.
    """
    import datetime, json
    from . import __version__, projectsetup as PS
    root = pathlib.Path(root).resolve()
    if PS.is_master(root) or (PS.is_kit(root) and not PS.is_project(root)):
        raise RefreshError("this is the kit itself, not a project: there's nothing to refresh")
    k = installed_kit(root, kit)
    if not k:
        raise RefreshError("I can't find the installed kit: tell me the folder it is in")
    git_ok = (root / ".git").exists()
    clean = git_ok and not git(root, "status", "--porcelain").stdout.strip()
    moved, changed = [], []
    linked = (root / LINK).exists() and not PS.is_kit(root)
    if not linked:
        stamp = today or datetime.date.today().isoformat()
        dest = root / SET_ASIDE / stamp
        for rel in _kit_list(k):
            src = root / rel
            if _own(rel) or not src.is_file():
                continue
            mine = pathlib.Path(k) / rel
            try:
                if not mine.exists() or src.read_bytes() != mine.read_bytes():
                    changed.append(rel)
            except OSError:
                changed.append(rel)
            moved.append(rel)
            if not dry_run:
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest / rel))
        if not dry_run:                               # folders the move left empty (never one holding a file)
            for d in sorted({(root / r).parent for r in moved}, key=lambda p: len(p.parts), reverse=True):
                while d != root and d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
                    d = d.parent
    if dry_run:
        return {"setAside": moved, "changed": changed, "kit": str(k)}
    _agent_files(root, k)
    mc = machine_choices(root if (root / "kit.local.json").exists() else k)
    (root / LINK).parent.mkdir(parents=True, exist_ok=True)
    (root / LINK).write_text(json.dumps({"kit": str(k), "pbik": __version__, "machine": mc}, indent=2) + "\n",
                             encoding="utf-8")
    gi = root / ".gitignore"
    have = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    want = ["Model/", "Reference/", ".pbik/*", "!.pbik/kit.json", "*.abf", ".pbi/cache.abf", "_snapshots/"]
    gi.write_text("\n".join([ln for ln in have if ln.strip() not in (".pbik/", ".pbik")] +
                            [w for w in want if w not in have]) + "\n", encoding="utf-8")
    if clean:
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", f"refresh project: uses the installed kit ({k.name})")
    if moved:
        out(f"Your project now uses the installed kit, so every kit update reaches it at once. I set aside the "
            f"{len(moved)} kit file(s) it had its own copy of, inside the project (nothing deleted).")
        if changed:
            out(f"{len(changed)} of them had been changed in this project: " + ", ".join(changed[:5]) +
                (" ..." if len(changed) > 5 else "") + " (kept with the others; tell me if one should come back).")
    else:
        out("Your project already used the installed kit: I wrote its safety hooks and agent files again from it.")
    if git_ok and not clean:
        out("Not saved as a version yet: the project had unsaved changes of its own.")
    out("next: start a new chat in this project so the agent reads the refreshed files")
    return {"setAside": moved, "changed": changed, "kit": str(k)}


def init(name, parent=None, cls="internal", from_pack=None, kit=KIT, out=print, copy=False):
    """Create the project folder; returns its path. v1.13.2: linked (only project files) unless copy=True."""
    if cls not in DC.CLASSES:
        raise InitError(f"data class must be one of {', '.join(DC.CLASSES)}")
    target = pathlib.Path(parent or kit.parent) / slug(name)
    if kit.resolve() in [target.resolve(), *target.resolve().parents]:
        raise InitError("a project never goes inside the master kit: pick a folder outside it")
    if target.exists() and any(target.iterdir()):
        raise InitError(f"a folder named {target.name!r} already exists and isn't empty: pick another name")
    from . import drops, projectsetup as PS
    if not copy:
        init_linked(target, kit, cls)
    else:
        files = kit_files(kit)
        skip = _master_only_globs(kit)                # v1.13.1: never copied (a deep sample path broke long folders)
        files = [f for f in files if not any(f == g or f.startswith(g.rstrip("/") + "/") or fnmatch.fnmatch(f, g)
                                             for g in skip)]
        for f in files:
            src, dst = kit / f, target / f
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        for p in PS.master_only(target):              # kit development files a project never uses
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in (target / PS.MARK, target / PS.LIST):
            if p.exists():
                p.unlink()
        mc = machine_choices(kit)                     # v1.13.2: the layer and target Desktop, before the first build
        if mc:
            import json
            (target / "kit.local.json").write_text(json.dumps(mc, indent=2) + "\n", encoding="utf-8")
    drops.make(target)
    gi = target / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    gi.write_text("\n".join(lines + [x for x in ("Model/", "Reference/") if x not in lines]) + "\n", encoding="utf-8")
    DC.set_class(target, cls, initial=True)
    if from_pack:
        from . import packs
        pack = pathlib.Path(from_pack)
        if not (pack / "pack.json").exists():         # a model name: look in the kit's pack folders
            pack = packs.find(kit, from_pack)
        packs.project_new(target, pack, out=lambda *a: None)
    from . import status as ST
    ST.update(target, done="start" if from_pack else None, dataClass=cls, path="model pack" if from_pack else None,
              setup="one folder",
              **({"pack": pathlib.Path(from_pack).name} if from_pack else {}))
    if from_pack:
        ST.update(target, done="model")
    git(target, "init", "-q")
    git(target, "add", "-A")
    r = git(target, "commit", "-q", "-m", f"project start: {target.name} (pbip-kit, data class {cls})")
    where = "in its own folder beside the kit" if target.parent == kit.parent else f"in {target.parent.name}"
    out(f"Your project {target.name} is ready {where} (data class {cls}"
        + (", started from an approved model" if from_pack else "") + "). Open that folder and ask me there; "
        "put your files in its Model and Reference folders."
        + ("" if r.returncode == 0 else " (First save point not made: set your name and email for git.)"))
    out("next: tell me what the report should help people decide, and share any wireframe, screenshot, report or "
        "requirements you have" if not from_pack else
        "next: tell me what the report should help people decide; I'll draw the plan as a picture")
    return target


# ---------------------------------------------------------------- v1.13.22: project backup
def kit_version(kit=None):
    """The version of the kit this pbik runs from (its release record), else pbik's own."""
    import json
    from . import __version__
    try:
        return json.loads((pathlib.Path(kit or KIT) / "core-manifest.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return __version__


def backup(root=".", version=None, out=print):
    """`pbik project backup`: a whole copy of the project in a folder beside it, "<project>-before-<version>" (the
    kit's version by default), before a new kit version runs on it. Copy only: nothing in the project is moved,
    changed or deleted, and an earlier backup is never written over (the next one gets "-2", "-3", ...)."""
    root = pathlib.Path(root).resolve()
    if not root.is_dir():
        raise InitError(f"there is no project folder at {root}")
    base = f"{root.name}-before-{version or kit_version()}"
    dest, k = root.parent / base, 1
    while dest.exists():
        k += 1
        dest = root.parent / f"{base}-{k}"
    shutil.copytree(root, dest, symlinks=True)
    n = sum(1 for p in dest.rglob("*") if p.is_file())
    out(f"Backed up the whole project ({n} file(s)) to {dest.name}, beside it; nothing was moved or deleted.")
    return dest
