"""Plain-words requests (v1.13.2): a short request is enough.

    pbik start request "build a report on Sales from this wireframe, use my earlier report for measures"

From the request and what is in the project, without the person knowing to ask, the kit:
1. saves the request as the brief, and copies (never moves) any earlier report or wireframe named by its path into
   the Reference folder;
2. cleans every reference (pbikit/references.py) and carries on whatever is in it;
3. finds the model the request names among the model packs: approved before or not, and whether its pack needs
   registering again after an update (said plainly in the first reply, with the one approval window it takes);
4. picks the route (pbikit/projects.py);
5. raises the live-connection choice when the report will be live-connected: field parameters and helper tables
   can't be added to a live-connected report, so the options are add them to the model, a composite model, or
   measures only (the default, shown in the plan's Key choices: never a question before the plan picture);
6. reads the earlier report's measures (names and expressions from its reportExtensions.json, and the model measures
   its visuals use), into design/specs/earlier-report.json, for the plan to reuse.
"""
import json, pathlib, re, shutil

from . import names as N

LIVE_CHOICE = ("Live-connected reports can't add field parameters or helper tables, so if the design needs a "
               "switcher, I'll use measures only (the default); the other ways are adding them to the model (its "
               "owner does it) or a composite model (the report keeps its own small tables).")
LIVE_KEY = "Live connection: measures only | add field parameters to the model; composite model"
PATH_RE = re.compile(r"""(?ix)(?:"([^"]+\.(?:report|pbip|html?|png|jpe?g))"|'([^']+\.(?:report|pbip|html?|png|jpe?g))'|
                         ((?:[a-z]:[\\/]|\\\\|/)[^\s"']+\.(?:report|pbip|html?|png|jpe?g)))""")


class RequestError(Exception):
    pass


def bring_in(root, text, out=print):
    """Copy files and report folders the request names by path into the Reference folder (copies only, rule 32)."""
    from . import drops
    ref = drops.make(root) or drops.reference_dir(root)
    ref = drops.reference_dir(root)
    copied = []
    for m in PATH_RE.finditer(text or ""):
        p = pathlib.Path(next(g for g in m.groups() if g)).expanduser()
        if p.suffix.lower() == ".pbip":
            p = p.with_suffix(".Report")
        if not p.exists():
            continue
        try:
            if pathlib.Path(root).resolve() in p.resolve().parents:
                continue                                       # already in the project
        except OSError:
            continue
        dst = ref / p.name
        if dst.exists():
            continue
        if p.is_dir():
            shutil.copytree(p, dst, ignore=shutil.ignore_patterns(".pbi", "cache.abf", "localSettings.json"))
        else:
            shutil.copy2(p, dst)
        copied.append(p.name)
    if copied:
        out(f"Copied {', '.join(copied)} into the Reference folder (your originals are untouched).")
    return copied


def model_named(root, text):
    """(pack name, pack folder) of a model pack the request names, or (name guessed from 'on <Model>', None)."""
    from . import packs as PK
    packs = PK.list_packs(root)
    low = f" {N.key(text or '')} "
    for name, _, _, folder, _ in sorted(packs, key=lambda p: -len(p[0])):
        if f" {N.key(name)} " in low or N.key(name) in low.replace(" ", ""):
            return name, folder
    m = re.search(r"(?i)\b(?:on|from|for) (?:the )?([A-Z][\w&-]*(?: [A-Z][\w&-]*){0,4}) (?:model|semantic model|dataset)",
                  text or "")
    return (m.group(1), None) if m else (None, None)


def needs_reregister(folder):
    """v1.13.2: a registered pack that must be registered again after an update: its approval no longer matches its
    contract under this kit version (the approval check changed), or its pack.json lacks what this version needs."""
    from . import packs as PK
    from .synth import approved, read_json
    try:
        info = PK.pack_info(folder)
        c = read_json(PK.version_dir(folder) / "contract.json")
    except (PK.PackError, OSError, ValueError):
        return "its files can't be read"
    if not c:
        return "its approved model description is missing"
    if not approved(c):
        return "this kit version checks approvals differently, so its approval has to be given again"
    if not info.get("versions") or "dataClass" not in info:
        return "it was saved by an older kit version"
    return None


def earlier_measures(root):
    """{"from": report name, "measures": [{name, expression}], "uses": [model measure names]} from the cleaned copy
    of the first earlier report in the references, or None."""
    from . import references as RF
    base = pathlib.Path(root) / RF.OUT
    reps = sorted(p for p in base.rglob("*.Report") if p.is_dir()) if base.is_dir() else []
    if not reps:
        return None
    rep = reps[0]
    measures, uses = [], []
    ext = rep / "definition" / "reportExtensions.json"
    if ext.exists():
        try:
            d = json.loads(ext.read_text(encoding="utf-8"))
        except ValueError:
            d = {}
        for ent in d.get("entities", []):
            for m in ent.get("measures", []):
                measures.append({"name": m.get("name"), "expression": m.get("expression"),
                                 "table": ent.get("name")})
    def walk(x):
        if isinstance(x, dict):
            m = x.get("Measure")
            if isinstance(m, dict) and isinstance(m.get("Property"), str):
                name = m["Property"]
                if name not in uses and not any(y["name"] == name for y in measures):
                    uses.append(name)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for f in sorted((rep / "definition").rglob("visual.json")):
        try:
            walk(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            continue
    out = {"from": rep.name, "measures": measures, "uses": uses}
    spec = pathlib.Path(root) / "design" / "specs" / "earlier-report.json"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def wants_live(route, folder, text):
    return route in ("B",) or bool(folder) or bool(re.search(r"(?i)\b(live|published|semantic model|dataset)\b",
                                                             text or ""))


def handle(root, text, out=print):
    """The whole plain-words start. Returns a dict of what was found and decided."""
    from . import briefmodel as BM, projects as PJ, references as RF
    if not (text or "").strip():
        raise RequestError("say in a sentence what the report is for")
    root = pathlib.Path(root)
    BM.save_brief(root, text)
    bring_in(root, text, out)
    for ln in RF.prepare(root)["lines"]:
        out(ln)
    name, folder = model_named(root, text)
    pack_line = None
    if folder:
        why = needs_reregister(folder)
        if why:
            pack_line = (f"The model pack for {name} needs registering again after the update ({why}). I'll open one "
                         "approval window (Share the model pack); nothing else changes.")
        else:
            pack_line = f"{name} was approved before: I'll start from its approved description (no model window)."
    elif name:
        pack_line = (f"I don't have {name} yet: put a copy of its definition in the Model folder (or I'll make a "
                     "made-up model from your requirements).")
    if pack_line:
        out(pack_line)
    r = PJ.detect_route(root)
    PJ.record_route(root, r)
    out(r["line"])
    early = earlier_measures(root)
    if early:
        names_ = [m["name"] for m in early["measures"]] + early["uses"]
        out(f"Read {len(names_)} measure(s) from your earlier report {early['from']}: "
            + ", ".join(names_[:6]) + (f" and {len(names_) - 6} more" if len(names_) > 6 else "")
            + ". I'll reuse them.")
    live = wants_live(r.get("route"), folder, text)
    if live:
        out(LIVE_CHOICE)
    doc = {"request": text, "model": name, "pack": str(folder) if folder else None, "route": r.get("route"),
           "reregister": bool(pack_line and "registering again" in pack_line), "live": live,
           "keyChoices": [LIVE_KEY] if live else [], "earlierReport": early["from"] if early else None}
    spec = root / "design" / "specs" / "request.json"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out("next: I'll draw the plan as a picture" + (" (the live-connection choice is in its Key choices)" if live else ""))
    return doc
