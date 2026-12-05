"""Projects and routes (v1.13, docs/guides/build-guide.md).

    pbik projects new <name> [--class C]   a new report project in the projects area (kit.local.json reportsFolder)
    pbik projects list                     the projects there, the last one used first
    pbik projects scan [<folder>]          reference safety: data caches, data files, real-looking data refused
    pbik start route                       which route this project takes, in one plain line (and records it)

The projects area is the folder chosen at setup ("Where should I save your reports?"): outside the kit, outside
OneDrive, never in the kit's repository and never touched by an update. Each project is its own folder (and its own
git repository) with a Reference folder for pictures, wireframes and requirements and a Model folder for a model's
definition.

Routes (`start route`), checked in this order:
- D  an existing report to improve: a report folder (or a .pbip with its report) in Reference: polish score first,
     then "polish" or "redesign".
- A  the person's own Power BI project with its data loaded (a .pbip in the project folder whose model holds data):
     built on the real fields, no approval windows, privacy mode on (no screenshots, no data values, no queries; the
     Desktop Bridge may open, reload and check pages, never screenshot). Measures added to the person's own model are
     a note in the chat, not a window.
- B  a published model's definition in the Model folder (a saved project's model, TMDL, a model export): a made-up
     copy of the model, then go live.
- C  references only (or nothing): a made-up model from the requirements, live later.
A restricted model, or one whose data classification isn't known, never uses real data: route A becomes the made-up
copy of that model (B) and the reason is said in plain words. Going live is refused for them too (the approval
window isn't opened).
"""
import fnmatch, json, os, pathlib, re

from . import layers as LY, dataclass_ as DC

KIT = pathlib.Path(__file__).resolve().parents[3]
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".parquet", ".pbix", ".pbit", ".abf", ".cache", ".db",
            ".sqlite", ".mdb", ".accdb", ".feather", ".avro", ".orc", ".sav", ".dta"}
TEXT_EXT = {".txt", ".md", ".html", ".htm", ".json", ".xml"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class ProjectError(Exception):
    pass


def area(root=KIT):
    v = LY.local_settings(root).get("reportsFolder")
    return pathlib.Path(v) if v else None


def new(name, cls=None, root=KIT, out=print):
    """A new project in the projects area. cls None: the layer's default class, else "not known" (kept on the
    made-up model until someone says what the data is)."""
    from . import projectinit as PI, status as ST
    base = area(root)
    if not base:
        raise ProjectError("I don't know where to save reports yet: say 'set me up' first (one question).")
    base.mkdir(parents=True, exist_ok=True)
    declared = cls or LY.default_class(root)
    target = PI.init(name, parent=base, cls=declared or "restricted", kit=pathlib.Path(root), out=lambda *a: None)
    if not declared:                                 # not known: guarded as restricted, said as "not known"
        f = DC.project_file(target)
        d = DC.read_project(target)
        d["classSource"] = "unknown"
        f.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        ST.update(target, dataClass="not known yet")
        PI.git(target, "commit", "-qam", "data classification not known yet")
    out(f"Your project {target.name} is ready, in {base.name}{chr(92)}{target.name}. Put pictures, wireframes or "
        "requirements in its Reference folder, a model's definition in its Model folder, or save your own Power BI "
        f"project (with its data) straight into the {target.name} folder, beside Model and Reference. Or just tell me "
        "what the report is for. Then say 'start'.")
    return target


def listing(root=KIT):
    base = area(root)
    if not base or not base.is_dir():
        return []
    ps = [p for p in base.iterdir() if (p / "design" / "status.json").exists()]
    return sorted(ps, key=lambda p: (p / "design" / "status.json").stat().st_mtime, reverse=True)


def find(name, root=KIT):
    """A project in the projects area by its name (as typed, or as its folder is named)."""
    from . import projectinit as PI
    want = {name.lower(), PI.slug(name).lower()}
    return next((p for p in listing(root) if p.name.lower() in want), None)


# ---------------------------------------------------------------- reference safety
def looks_like_data(path):
    """A plain reason when a text file looks like real data (a table of values, or people's emails), else None."""
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")[:200_000]
    except OSError:
        return None
    if len(EMAIL.findall(text)) >= 3:
        return "it holds email addresses"
    if text.lower().count("<tr") >= 15:
        return "it holds a table with many rows"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for sep in (",", "\t", ";", "|"):
        counts = [ln.count(sep) for ln in lines if ln.count(sep) >= 3]
        if len(counts) >= 15 and max(set(counts), key=counts.count) and \
                counts.count(max(set(counts), key=counts.count)) >= 15:
            if sum(bool(re.search(r"\d", ln)) for ln in lines) >= 15:
                return "it looks like rows of data"
    try:
        doc = json.loads(text)
        rows = doc if isinstance(doc, list) else next((v for v in doc.values() if isinstance(v, list)), []) \
            if isinstance(doc, dict) else []
        if len(rows) >= 15 and all(isinstance(r, dict) for r in rows[:15]):
            return "it holds a list of records"
    except (ValueError, AttributeError, StopIteration):
        pass
    return None


def scan(project="."):
    """[(file, plain reason)] that must come out of the Reference folder (and data caches anywhere they'd be shared)."""
    project = pathlib.Path(project)
    out = []
    ref = project / "Reference"
    for p in sorted(ref.rglob("*")) if ref.is_dir() else []:
        rel = p.relative_to(project).as_posix()
        if "Live pick" in p.parts:
            continue
        if p.is_dir() and p.name == ".pbi":
            out.append((rel, "a data cache (Desktop's saved copy of the data)"))
        elif p.is_file():
            ext = p.suffix.lower()
            if "/.pbi/" in f"/{rel}/":
                continue
            if ext in DATA_EXT:
                out.append((rel, "a data file" if ext not in (".abf", ".cache") else "a data cache"))
            elif ext in TEXT_EXT:
                why = looks_like_data(p)
                if why:
                    out.append((rel, why))
    # data caches in the project itself are fine (route A) but must never be saved in git or copied
    for c in project.glob("*.SemanticModel/.pbi/cache.abf"):
        if _tracked(project, c):
            out.append((c.relative_to(project).as_posix(), "a data cache saved in the project's history"))
    return out


def _tracked(project, path):
    import subprocess
    r = subprocess.run(["git", "ls-files", "--error-unmatch", str(path.relative_to(project))], cwd=project,
                       capture_output=True)
    return r.returncode == 0


def scan_lines(project="."):
    found = scan(project)
    if not found:
        return []
    return ([f"I set aside {len(found)} file(s) in the Reference folder and never read them: it's for pictures, "
             "wireframes and requirements, never data. Everything else carries on."] +
            [f"{f}: {why}. For the model, use the model pack or the Model folder instead." for f, why in found])


# ---------------------------------------------------------------- routes
ROUTES = {"A": "your own Power BI project with its data", "B": "a made-up copy of your published model, then live",
          "C": "a made-up model from your requirements, live later", "D": "improving an existing report"}


def declared_class(root="."):
    """The project's data class as someone stated it, or None when it isn't known."""
    d = DC.read_project(root)
    if d.get("classSource") == "unknown":
        return None
    return d.get("dataClass") or LY.default_class()


def own_pbip(root="."):
    """The person's own Power BI project saved in the project folder with its data loaded, or None."""
    for pbip in sorted(pathlib.Path(root).glob("*.pbip")):
        sm = pbip.with_suffix(".SemanticModel")
        if (sm / ".pbi" / "cache.abf").exists() and not DC.is_synthetic(sm):
            return pbip
    return None


def detect_route(root="."):
    """{"route", "line", "why", "privacy"}."""
    from . import start as SS, intake as IN
    root = pathlib.Path(root)
    cls = declared_class(root)
    safe = cls in ("public", "internal")
    ins = SS.detect(root)
    model = IN.detect(root / "Model") if (root / "Model").is_dir() else []
    pbip = own_pbip(root)
    why = ""
    if any(k == "from report" for k, _ in ins["inputs"]):
        route = "D"
    elif pbip and safe:
        route = "A"
    elif pbip:
        route = "B"
        why = ("Its data classification isn't known yet" if cls is None else f"It is {cls} data") + \
              ", so I won't use the real data: I'll build on a made-up copy of your project's model instead"
    elif model:
        route = "B"
    else:
        route = "C"
    if route == "B" and not safe and not why:
        why = ("Its data classification isn't known yet" if cls is None else f"It is {cls} data") + \
              ", so it stays on made-up data and won't go live"
    label = "a made-up copy of your project's model" if route == "B" and pbip else ROUTES[route]
    if route == "A":                              # v1.13.1: name the file found, so the person knows it's the right one
        label = f"your own Power BI project ({pbip.name}) with its data"
    line = f"Route {route}: {label}." + (f" {why}." if why else "")
    if why and cls is None:                       # v1.13.1: say how to move on
        line += " Tell me what kind of data it is (for example \"it's made-up public data\") to change that."
    privacy = route == "A" and cls not in real_data_classes()
    if privacy:
        line += " Privacy mode is on: no screenshots, no data values and no queries."
    elif route == "A":                            # v1.13.10: the screenshot policy allows this class
        line += f" Its data is {cls}, so screenshots and checks on it are allowed."
    if route == "D":
        line += " First I score it, then you choose 'polish' or 'redesign'."
    empty = route == "C" and not ins["inputs"] and not ins["requirements"] and not (root / "design" / "reference" /
                                                                                 "brd.md").exists()
    return {"route": route, "line": line, "why": why, "privacy": privacy, "empty": empty, "class": cls}


def record_route(root, r):
    from . import status as ST
    f = DC.project_file(root)
    d = DC.read_project(root)
    d["route"] = r["route"]
    if r["privacy"]:
        d["privacyMode"] = True
    else:
        d.pop("privacyMode", None)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    ST.update(root, route=r["route"])


def privacy_mode(root="."):
    return bool(DC.read_project(root).get("privacyMode"))


def real_data(root="."):
    """True when the project is on real data: its own project (route A) or bound live."""
    st = DC.bind_state(root)
    return (privacy_mode(root) or DC.read_project(root).get("route") == "A" or
            bool(st and st.get("mode") == "live"))


# v1.13.10: the screenshot policy. Real data may be screenshotted and checked (queries, audits) for these classes;
# restricted and a class that isn't known never. A layer's `realDataScreenshots` list replaces it (a company may
# allow fewer classes, or name its own such as confidential or PHI, which are then never on the list).
REAL_DATA_CLASSES = ("public", "internal")


def real_data_classes():
    v = (LY.policy("dataClassification", {}) or {}).get("realDataScreenshots")
    return tuple(c for c in v if c != "restricted") if isinstance(v, list) else REAL_DATA_CLASSES


def screenshots_allowed(root="."):
    """The screenshot policy: made-up data yes; real data only for the policy's classes (core: public and internal;
    a layer may change the list); restricted or not known: no."""
    if privacy_mode(root):
        return False, "privacy mode: this report uses your real data, so I don't take screenshots"
    if not real_data(root):
        return True, ""
    cls = declared_class(root)
    if cls and cls in real_data_classes():
        return True, ""
    return False, ("this report shows real data" + ("" if cls else " of an unknown classification") +
                   ", so I don't take screenshots of it: you can look in Desktop yourself")
