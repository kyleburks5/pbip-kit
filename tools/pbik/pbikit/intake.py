"""`pbik model intake`: the model drop folder (docs/design/phase1-usability.md, section 3).

The user drops a copy of the model into the project's Model folder (never the old design/reference/model): a TMDL folder, a single TMDL createOrReplace script, a
.SemanticModel folder or a TMSL / JSON export (.bim, .json). v1.13.2: intake never deletes anything. It first lists
the data files in the folder from their names only (cache.abf and any .abf, .pbi folders, data folders, .pbix / .pbit,
.parquet, .csv, .xlsx, .xls, .cache) and stops with one question: take them out of the Model folder, or say "leave
them" (`--leave-data`) and intake reads only the model's definition files, never the data files. Then it detects the
format, git-ignores the folder, writes the contract (synth contract) and logs what it did in
design/reviews/model-intake.md (file names only).
"""
import datetime, json, pathlib, shutil

from . import dataclass_ as DC

DATA_SUFFIX = {".abf", ".pbix", ".pbit", ".parquet", ".csv", ".xlsx", ".xls", ".cache"}
DATA_DIRS = {".pbi", "data"}


class IntakeError(Exception):
    pass


def data_files(folder):
    """Data files in the drop folder, found from names only (nothing is opened, nothing is deleted)."""
    out = []
    for f in sorted(folder.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(folder)
        if f.suffix.lower() in DATA_SUFFIX or any(p.lower() in DATA_DIRS for p in rel.parts[:-1]):
            out.append(f)
    return out


class DataFilesFound(IntakeError):
    """v1.13.2: data files sit in the Model folder: listed, never deleted; the person decides."""

    def __init__(self, names, restricted=False):
        self.names = names
        shown = ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")
        super().__init__(f"the Model folder holds {len(names)} data file(s): {shown}. I never delete your files. "
                         "Take them out of the Model folder (only the model's definition is needed), or say "
                         "'leave them' and I'll read only the model's definition files, never these"
                         + (". Warning: this is a restricted project: restricted models should be given as a script "
                            "only (a TMDL or TMSL script, no data), not as a saved project with its data cache"
                            if restricted else ""))


def detect(folder, skip=()):
    """[(format, path)] of the models in the drop folder (data files in `skip` are never opened)."""
    found = []
    for p in sorted(folder.iterdir()):
        if p.name.startswith(".") or p.name in skip or p.suffix.lower() in DATA_SUFFIX:
            continue
        if p.is_dir():
            if p.name.endswith(".SemanticModel"):
                found.append(("semantic model folder", p))
            elif list(p.glob("*.tmdl")) or list((p / "definition").glob("*.tmdl")):
                found.append(("TMDL folder", p))
        elif p.suffix.lower() == ".tmdl":
            head = p.read_text(encoding="utf-8-sig")[:4000].lstrip()
            if head.startswith("createOrReplace"):
                found.append(("TMDL script", p))
        elif p.suffix.lower() in (".bim", ".json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
            except ValueError:
                continue
            body = (d.get("createOrReplace") or {}).get("database") or d.get("database") or d
            if isinstance(body, dict) and isinstance(body.get("model"), dict):
                found.append(("TMSL export", p))
    return found


def drop_dir(root="."):
    """The Model folder (pbikit/drops.py); the old design/reference/model is never read."""
    from . import drops
    return drops.model_dir(pathlib.Path(root).resolve())


def open_drop(root=".", open_folder=False):
    """Make the Model folder (git-ignored); nothing in it is read. It never opens File Explorer (walkthrough fix 10):
    the agent names the folder."""
    from . import drops
    drops.make(root)
    d = drop_dir(root)
    (d / ".gitignore").write_text("*\n", encoding="utf-8")
    return d


def intake(root=".", folder=None, out=print, leave_data=False):
    """List data files (never delete them: v1.13.2), detect the model, write the contract. Returns {format, removed,
    contract}; `removed` is always [] now and `left` names the data files left in place (with leave_data)."""
    from . import synth as S
    root = pathlib.Path(root).resolve()
    from . import drops
    folder = pathlib.Path(folder) if folder else drop_dir(root)
    for w in drops.old_lines(root):
        out(w)
    if not folder.is_dir() or not drops.entries(folder):
        raise IntakeError("put a copy of the model in the Model folder first")
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    left = [str(x.relative_to(folder)).replace("\\", "/") for x in data_files(folder)]   # names only
    models = detect(folder, skip=set(left))         # names and definition files only, never a data file
    if not models:
        raise IntakeError("no model found: drop a TMDL folder, a TMDL script, a .SemanticModel folder or a TMSL "
                          "export (a .pbix or .pbit can't be read: save the report as a Power BI project first)"
                          + (f". I left the {len(left)} data file(s) there as they are" if left else ""))
    if left and not leave_data:
        raise DataFilesFound(left, DC.data_class(root) == "restricted")
    if left:
        out(f"left {len(left)} data file(s) in the Model folder as they are; I read only the model's definition.")
    removed = []                                    # v1.13.2: nothing is ever deleted
    if len(models) > 1:
        raise IntakeError(f"{len(models)} models found; drop one at a time")
    fmt, path = models[0]
    pack = (DC.read_project(root).get("pack") or {}).get("path")
    if pack and pathlib.Path(pack, "pack.json").exists():  # reuse: only what changed since the pack
        from . import packs as PK
        d = PK.drift(pack, path, out=lambda *a: None, drift_file=S.specs(root) / "drift.json")
        log(root, fmt, path.name, removed, d["contract"])
        out(f"read the model ({fmt}): {len(d['changes'])} change(s) since the model pack"
            + ("; I'll open the approval window Approve model changes" if d["changes"] or d["newFlags"] else
               "; nothing to approve"))
        return {"format": fmt, "removed": removed, "contract": d["contract"], "drift": d}
    c, _ = S.contract(path, root, notes=out)
    log(root, fmt, path.name, removed, c)
    seen = recognise(root, c, out)                    # a model approved before: its pack, no model approval (A2)
    if seen:
        return intake(root, folder, out, leave_data) if seen == "newer" else {"format": fmt, "removed": removed,
                                                                  "contract": S.read_json(S.specs(root) /
                                                                                          "contract.json"),
                                                                  "pack": True}
    out(f"read the model ({fmt}): {len(c['tables'])} tables, "
        f"{sum(len(t['measures']) for t in c['tables'].values())} measures, {len(c['flags'])} flag(s)")
    for ln in grouped_lines(c):                      # grouped by default, never a list by technical kind (A9)
        out(ln)
    return {"format": fmt, "removed": removed, "contract": c}


def recognise(root, c, out=print):
    """Match the model against the pack folders by its tables and columns (no values). A match starts the project
    from that pack: its approved setup, synthetic model and data class (never lower than the project's own: loosening
    stays the person's approval). Returns "same", "newer" or None."""
    from . import packs as PK, status as ST
    try:
        m = PK.match(root, c)
    except (PK.PackError, OSError, ValueError):
        return None
    if not m:
        return None
    kind, folder, info = m
    before = DC.data_class(root)
    (pathlib.Path(root) / "design" / "specs" / "contract.json").unlink(missing_ok=True)
    PK.project_new(root, folder, out=lambda *a: None)
    after = DC.data_class(root)
    if DC.CLASSES.index(after) < DC.CLASSES.index(before):
        DC.set_class(root, before)
        note = (f" Its data class is {after}; this project stays {before} unless you loosen it in the approval "
                "window.")
    else:
        note = ""
    ST.update(root, done="model" if kind == "same" else None, pack=info["name"], dataClass=DC.data_class(root))
    if kind == "same":
        out(f"This is {info['name']}, the model you approved before (version {info['current']}): no model approval "
            f"needed.{note}")
        out("next: I'll draw the plan as a picture")
    else:
        out(f"This looks like a newer version of {info['name']} (approved before); I'll check only what changed.{note}")
    return kind


def grouped_lines(c, most=10):
    """The plain, grouped summary of a model's flags: the counts, then each item that needs the person and why,
    then the next step in words (never a slash command; v1.7 A9, walkthrough notes 8-10)."""
    from . import rules as R
    g = R.groups(c)
    out = [R.summary_line(c) + "."]
    if g["keep"]:
        out.append(f"The {len(g['keep'])} option table(s) keep their exact labels and order; you'll see their rows in "
                   "the approval window and just check them.")
    if g["you"]:
        out.append(f"{len(g['you'])} need you:")
        groups = similar(g["you"])
        for kind, names in groups[:most]:
            what = R.PLAIN.get(kind, kind)
            out.append(f"  - {names[0]}: {what}" if len(names) == 1 else
                       f"  - {len(names)} like this ({span(names)}): {what}")
        if len(groups) > most:
            out.append(f"  - and {len(groups) - most} more groups of the same kinds")
        one = len(groups) == 1
        out.append("next: tell me " + ("once, for all of them," if one and len(g["you"]) > 1 else
                                       "for each group" if not one else "") +
                   " whether to make up values or leave them out; then I'll open the approval window")
    else:
        out.append("next: I'll open the approval window (Approve the model): check it, then click Yes or No")
    return out


def similar(flags):
    """[(kind, [table names])]: flags of one kind on tables named alike (Manual Targets 1..5) as one group."""
    import re
    out = {}
    for f in flags:
        name = f.get("table") or "the model"
        stem = re.sub(r"[\s_-]*\d+$", "", name)
        out.setdefault((f["kind"], stem), []).append(name)
    return [(k, v) for (k, _), v in out.items()]


def span(names):
    """'Manual Targets 1 to 5' for a numbered run, else the names joined."""
    import re
    m = [re.match(r"(.*?)(\d+)$", n) for n in names]
    if all(m) and len({x.group(1) for x in m}) == 1:
        nums = sorted(int(x.group(2)) for x in m)
        return f"{m[0].group(1)}{nums[0]} to {nums[-1]}"
    return ", ".join(names)


def log(root, fmt, name, removed, c):
    f = root / "design" / "reviews" / "model-intake.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    text = f.read_text(encoding="utf-8") if f.exists() else ("# Model intake\n\nWhat `pbik model intake` read "
                                                              "(file names only; it never deletes anything).\n")
    text += (f"\n## {datetime.datetime.now().isoformat(timespec='minutes')}: {fmt} `{name}`\n\n"
             f"- Contract: {len(c['tables'])} tables, {len(c['flags'])} flags.\n"
             "- Deleted: nothing (intake never deletes files).\n")
    f.write_text(text, encoding="utf-8")
