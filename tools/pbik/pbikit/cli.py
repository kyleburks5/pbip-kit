"""pbik command line. `pbik <command> --help` for each command's options."""
import argparse, contextlib, json, pathlib, sys

from . import __version__, deskgate as DG


def versions_default():
    return pathlib.Path("design") / "specs" / "project.json"


def main(argv=None):
    """`pbik --report json <command> ...` prints a machine summary (pbikit/summary.py) for the agent."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = _enter_project(argv)
    if argv is None:
        return 2
    if argv[:2] == ["--report", "json"] or argv[:1] == ["--report=json"]:
        rest = argv[2:] if argv[0] == "--report" else argv[1:]
        from . import summary
        words = [a for a in rest if not a.startswith("-")][:2]
        code, text = summary.run_json(" ".join(words), lambda: _logged(rest))
        print(text)
        return code
    return _logged(argv)


class _Tee:
    """stderr as it is, keeping the last line for the project's log (v1.13)."""

    def __init__(self, inner):
        self.inner, self.last = inner, ""

    def write(self, s):
        if s.strip():
            self.last = s.strip().splitlines()[-1]
        return self.inner.write(s)

    def __getattr__(self, k):
        return getattr(self.inner, k)


def _logged(argv):
    """_main, with one line in the project's log (.pbik/log.jsonl): the command, its exit and the plain problem."""
    words = [a for a in argv if not a.startswith("-")][:2] or [a.lstrip("-") for a in argv[:1]] or ["help"]
    tee = _Tee(sys.stderr)
    sys.stderr, code, problem = tee, 1, ""
    import time as _time
    t0 = _time.monotonic()
    try:
        code = _main(argv)
        return code
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        problem = "" if code == 0 or isinstance(e.code, int) else str(e.code)   # a bare code: stderr's last line says why
        if isinstance(e, DG.Stop):                        # v1.13.23: the gate's own words, whichever command it was
            problem = e.said
            print(e.said)
            return code
        raise
    except Exception as e:                                # noqa: BLE001  logged, then raised as before
        problem = f"{type(e).__name__}: {e}"
        raise
    finally:
        sys.stderr = tee.inner
        try:
            from . import selfhelp as SH
            SH.record(".", words, code if isinstance(code, int) else 0, problem or tee.last,
                      seconds=_time.monotonic() - t0)
        except Exception:                                 # noqa: BLE001  the log never breaks a command
            pass


def find_project(name, start=None):
    """A project by name: a folder, or projects/<name> in the current folder, above it, or in the kit."""
    p = pathlib.Path(name)
    if p.is_dir():
        return p.resolve()
    from . import projects as PJ                     # v1.13: the projects area (kit.local.json reportsFolder)
    found = PJ.find(name)
    if found:
        return found.resolve()
    here = pathlib.Path(start or ".").resolve()
    kit = pathlib.Path(__file__).resolve().parents[3]
    for base in [here, *here.parents, kit]:
        cand = base / "projects" / name
        if cand.is_dir():
            return cand
    return None


def _enter_project(argv):
    """`pbik --in <project> ...` (anywhere before the command): run in that project's folder (v1.7, A7)."""
    import os
    for i, a in enumerate(argv):
        if a == "--in" or a.startswith("--in="):
            name = a.split("=", 1)[1] if "=" in a else (argv[i + 1] if i + 1 < len(argv) else "")
            rest = argv[:i] + argv[i + (1 if "=" in a else 2):]
            folder = find_project(name)
            if not folder:
                print(f"pbik: there is no project called {name!r}", file=sys.stderr)
                return None
            os.chdir(folder)
            return rest
        if not a.startswith("-") and a not in ("json",):
            break                                          # --in only before the command
    return argv


# v1.13.2: the steps an unclassified project refuses (reading where it is, asking, the approval windows, setting the
# class, self-help and the kit's own commands still run)
CLASS_STEPS = {"build", "measure", "theme", "resource", "validate", "roundtrip", "copy", "values", "model", "synth",
               "bind", "plan", "layout", "score", "cards", "open", "udf", "visual", "live", "desktop", "start"}
CLASS_FREE_START = {"route", "context", "detect"}       # (request saves the brief, so it waits for a class)
CLASS_QUESTION = ("this project's data class isn't set yet, so I won't do any step. Is its data public, internal or "
                  "restricted? (If you're not sure, say restricted.)")


def class_stop(args):
    """The one plain message an unclassified project gives for every step, or None."""
    c = getattr(args, "cmd", None)
    if c not in CLASS_STEPS or (c == "start" and getattr(args, "sub", None) in CLASS_FREE_START):
        return None
    root = getattr(args, "root", None)
    root = pathlib.Path(root if isinstance(root, str) and root else ".")
    try:
        from . import dataclass_ as DC
        d = DC.read_project(root)
    except (OSError, ValueError):
        return None
    if d.get("classSource") == "unknown":
        return CLASS_QUESTION
    return None


# v1.13.23: the commands that change a report or a model, and which one: asked of the one gate (deskgate) before they start,
# so nothing at all is changed when it says no. `build`, `review` and `synth run` ask it themselves, with their summary.
# Whatever isn't here is still stopped at its first write: the gate listens to every write in the process.
WRITERS = {
    ("theme", "apply"): lambda a: a.report, ("resource", "add"): lambda a: a.report,
    ("measure", "ext", "add"): lambda a: a.report, ("measure", "ext", "remove"): lambda a: a.report,
    ("copy", "page"): lambda a: a.target, ("schemas", "lower"): lambda a: a.report,
    ("model", "table", "add"): lambda a: a.model, ("visual", "add"): lambda a: a.report,
    ("visual", "remove"): lambda a: a.report, ("visual", "refresh"): lambda a: ".", 
    ("udf", "install"): lambda a: a.root if a.model == "synthetic" else a.model,
    ("bind", "prepare"): lambda a: a.report, ("bind", "live"): lambda a: a.report, ("bind", "local"): lambda a: a.report,
    ("versions", "back"): lambda a: a.root, ("versions", "undo-build"): lambda a: a.root,
    ("start", "model"): lambda a: a.root,
}


def written(argv, args):
    """The reports the command is about to change (a project folder means every report and model in it), [] when none."""
    words = [getattr(args, "cmd", None), getattr(args, "sub", None), getattr(args, "op", None)]
    which = next((WRITERS[k] for n in (3, 2) if (k := tuple(words[:n])) in WRITERS), None)
    at = which(args) if which else None
    if not at:
        return []
    p = pathlib.Path(at)
    if p.suffix.lower() in (".report", ".semanticmodel", ".pbip"):
        return [p]
    if pathlib.Path(f"{p}.Report").is_dir():
        return [pathlib.Path(f"{p}.Report")]
    if p.is_dir() and not (p / "definition").is_dir():
        return sorted({x.with_suffix(".Report") for pat in ("*.Report", "*.SemanticModel", "*.pbip") for x in p.glob(pat)})
    return [p]


def gated(argv, args, go):
    """Run a command that changes a report: the gate first, then a word when a save replaced what the last build made."""
    from . import desktop as D
    at = written(argv, args)
    for r in at:
        said = DG.why_not(r)
        if said:
            print(said)
            return 4
    mine = []
    for r in at:
        rep = pathlib.Path(r).with_suffix(".Report")
        over = D.saved_over(rep.parent, rep)
        if over:
            print(over)
        mine += [rep] if D.built_file(rep.parent).is_file() else []
    with DG.whole(*at) if at else contextlib.nullcontext():   # every write asks again; a stop in the middle puts all back
        code = go()
    for rep in mine:                                      # this command's own change isn't a person's save
        D.note_files(rep.parent, rep)
    return code


def _main(argv=None):
    ap = argparse.ArgumentParser(prog="pbik", description="pbip-kit's PBIR / TMDL tool (Python standard library).")
    ap.add_argument("--version", action="version", version=f"pbik {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("templates", help="visual templates").add_subparsers(dest="sub", required=True)
    h = t.add_parser("harvest", help="copy the visuals on the 'Patterns' page (or, with --clean, any page) into "
                                     "design/templates/")
    h.add_argument("report")
    h.add_argument("--out", default="design/templates")
    h.add_argument("--page", help="page name or display name (default: Patterns; with --clean, every page)")
    h.add_argument("--clean", action="store_true",
                   help="strip titles, alt text, saved selections, images, bindings, names and per-member formatting; "
                        "map colours to tokens; leak-check; never touch the <type>.json defaults")
    h.add_argument("--pick", help="--clean: JSON file {\"templates\": {\"<visual folder>\": \"<template name>\"}}")
    h.add_argument("--log", help="--clean: Markdown report of what was removed and mapped")
    h.add_argument("--label", default="study", help="--clean: the source label written to index.json and the report")

    b = sub.add_parser("build", help="create or update pages and visuals from layout.json")
    b.add_argument("report")
    b.add_argument("layout")
    b.add_argument("--prune", action="store_true", help="remove ID'd visuals that are no longer in layout.json")
    b.add_argument("--reset", action="store_true", help="rebuild every visual from its template")
    b.add_argument("--reset-ids", help="comma list of visual IDs to rebuild from their template (the rest keep what "
                                      "Desktop saved)")
    b.add_argument("--map", help="ID map file (default: visual-map.json next to layout.json)")
    b.add_argument("--tokens", help="tokens.json (default: design/tokens.json)")
    b.add_argument("--templates", help="templates folder (default: design/templates)")
    b.add_argument("--no-custom-visuals", action="store_true",
                   help="build each Deneb visual's native or SVG `fallback` instead (same ID and folder; "
                        "project.json customVisuals false does the same)")
    b.add_argument("--project", help="project.json (default: next to layout.json): targetDesktop caps $schema versions")
    b.add_argument("--strict", action="store_true",
                   help="a property, setting or value outside Microsoft's cached schema is an error (default: warning)")

    m = sub.add_parser("measure", help="report extension measures").add_subparsers(dest="sub", required=True)
    me = m.add_parser("ext", help="reportExtensions.json measures").add_subparsers(dest="op", required=True)
    a = me.add_parser("add", help="add or update an extension measure")
    a.add_argument("report")
    a.add_argument("name")
    a.add_argument("--expression", required=True)
    a.add_argument("--data-category", help="e.g. ImageUrl (for SVG measures)")
    a.add_argument("--data-type", help="Text (default), Double, Integer, Decimal, Boolean, DateTime")
    a.add_argument("--table", help="home table (default: _Measures)")
    a.add_argument("--format-string")
    a.add_argument("--description")
    ls_ = me.add_parser("list")
    ls_.add_argument("report")
    rm = me.add_parser("remove")
    rm.add_argument("report")
    rm.add_argument("name")

    th = sub.add_parser("theme", help="themes").add_subparsers(dest="sub", required=True)
    ta = th.add_parser("apply", help="register a theme JSON and set it as the custom theme")
    ta.add_argument("report")
    ta.add_argument("theme")

    rs = sub.add_parser("resource", help="registered resources").add_subparsers(dest="sub", required=True)
    ra = rs.add_parser("add", help="register an image once under RegisteredResources")
    ra.add_argument("report")
    ra.add_argument("file")
    ra.add_argument("--name")
    ra.add_argument("--type", default="Image", choices=["Image", "ShapeMap"],
                    help="Image (default) or ShapeMap (a TopoJSON map for the shape map visual; unverified in Desktop)")

    v = sub.add_parser("validate", help="schema checks and kit rules")
    v.add_argument("report")
    v.add_argument("--layout", help="also check visual IDs against this layout.json")
    v.add_argument("--port", help="Desktop model port (or 'auto') for button slicer item counts")
    v.add_argument("--catalog", help="settings catalog file (default: project.json `catalog`, else home)")
    v.add_argument("--no-catalog", action="store_true", help="skip the settings catalog check")
    v.add_argument("--no-a11y", action="store_true", help="skip the accessibility checks")
    v.add_argument("--project", help="project.json (default: <project>/design/specs/project.json): target and catalog")
    v.add_argument("--strict", action="store_true",
                   help="properties pbik wrote that aren't in Microsoft's cached schema are errors (default: warnings)")

    ca = sub.add_parser("catalog", help="settings Desktop saved").add_subparsers(dest="sub", required=True)
    cr = ca.add_parser("refresh", help="scan Desktop-saved files and merge them into the catalog")
    cr.add_argument("folders", nargs="+", help="project or *.Report folders")
    cr.add_argument("--catalog", help="catalog file (default: --name, else tools/pbik/catalogs/home.json)")
    cr.add_argument("--name", help="named catalog, e.g. home (default) or work (tools/pbik/catalogs/<name>.json)")
    cr.add_argument("--desktop", help="the Desktop version that saved the files (default: detected)")
    cr.add_argument("--all", action="store_true", help="also files Desktop didn't save (with a final newline)")
    cs = ca.add_parser("show", help="print the catalog")
    cs.add_argument("--catalog")
    cs.add_argument("--name", help="named catalog")
    ca.add_parser("list", help="the catalogs, their size and the Desktop version each came from")
    cs.add_argument("--type", help="visual type, or container / page")
    cs.add_argument("--object")

    rt = sub.add_parser("roundtrip", help="what Desktop rewrote on save, as proposed pbik fixes (read-only)")
    rt.add_argument("report")
    rt.add_argument("--rev", help="pbik's files at this git revision (default HEAD)")
    rt.add_argument("--to", help="Desktop's files at this git revision (default: the working tree)")
    rt.add_argument("--before", help="pbik's files from a copy of the report folder instead of git")
    rt.add_argument("--out", help="also write the list to this .md file")
    rt.add_argument("--name-new", action="store_true",
                    help="give visuals Desktop added (no ID) their proposed ID, folder name and alt text (writes)")
    rt.add_argument("--layout", help="layout.json, for retired IDs (default design/specs/layout.json)")

    cp = sub.add_parser("copy", help="copy between reports").add_subparsers(dest="sub", required=True)
    cpp = cp.add_parser("page", help="copy a page (visual IDs renumbered, filter and binding names made unique)")
    cpp.add_argument("source")
    cpp.add_argument("page", help="page name (id) or display name in the source report")
    cpp.add_argument("target")
    cpp.add_argument("--key", required=True, help="the layout page key the copy gets (P<n>): visual IDs move to it")
    cpp.add_argument("--as", dest="as_name", help="display name in the target (default: the same)")
    cpp.add_argument("--bookmarks", action="store_true", help="also copy the bookmarks that belong to that page alone")

    va = sub.add_parser("values", help="model values written into the report files, for a privacy review (read-only)")
    va.add_argument("report")
    va.add_argument("--out", help="also write the list to this .md file")

    i = sub.add_parser("info", help="pages and visuals by ID")
    i.add_argument("report")
    i.add_argument("--json", action="store_true")

    mo = sub.add_parser("model", help="semantic model").add_subparsers(dest="sub", required=True)
    mc = mo.add_parser("check", help="TMDL checks: descriptions, format strings, references, relationships")
    mc.add_argument("model")
    mc.add_argument("--folder", help="only measures in this display folder (e.g. Model)")
    mtb = mo.add_parser("table", help="calculated tables written into the TMDL (Desktop closed)").add_subparsers(
        dest="op", required=True)
    mta = mtb.add_parser("add", help="add a calculated table to the model files (the modeling MCP's didn't persist)")
    mta.add_argument("model", help="the .SemanticModel folder")
    mta.add_argument("--name", required=True)
    mta.add_argument("--expression", required=True, help="the table's DAX (a DATATABLE gives its own columns)")
    mta.add_argument("--column", action="append", default=[], help="Name:type (int64, double, decimal, string, "
                                                                    "boolean, dateTime); repeat per column")
    mta.add_argument("--replace", action="store_true", help="write over a table the model already has")
    mi = mo.add_parser("intake", help="the model drop folder: list data files (never deleted), detect the format, "
                                      "write the contract")
    mi.add_argument("--root", default=".")
    mi.add_argument("--leave-data", action="store_true",
                    help="the person said 'leave them': read only the model's definition, never the data files")
    mi.add_argument("--folder", help="drop folder (default: the Model folder)")
    mi.add_argument("--open", action="store_true", help="make the drop folder and open it for the user (reads nothing)")
    mpk = mo.add_parser("packs", help="model packs in the project's pack folders (project.json packFolders)")
    mpk.add_argument("--root", default=".")
    mpk.add_argument("--add-folder", help="remember a pack folder for every project (your own settings, not a file "
                                          "in any repository)")
    mpk.add_argument("--team", action="store_true", help="with --add-folder: it is the team folder")
    mrp = mo.add_parser("rules", help="rules a person made that the kit's rule library could learn")
    mrp.add_argument("--root", default=".")
    mr = mo.add_parser("register", help="save the approved contract, synthetic model and bind map as a model pack")
    mr.add_argument("project")
    mr.add_argument("--to", required=True, help="the packs folder (outside the kit and any git repository)")
    mr.add_argument("--allow-repo", action="store_true",
                    help="allow a git repository that isn't the kit's or the project's (the .gitignore still keeps it out)")
    md = mo.add_parser("drift", help="what changed between a pack and a new TMDL (resolutions pre-filled)")
    md.add_argument("pack")
    md.add_argument("tmdl")
    mp = mo.add_parser("approve", help="person-only: approve the drift, regenerate affected tables, bump the version")
    mp.add_argument("pack")
    mp.add_argument("--by", required=True)

    sc = sub.add_parser("schemas", help="schema cache").add_subparsers(dest="sub", required=True)
    sf = sc.add_parser("fetch", help="download the $schema files a report declares into tools/pbik/schemas/")
    sf.add_argument("report")
    sf.add_argument("--project", help="project.json: also fetch the target Desktop's schema versions")
    sl = sc.add_parser("lower", help="lower every file's $schema to the target Desktop's (project.json), e.g. to open "
                                     "the Patterns report in an older Desktop")
    sl.add_argument("report")
    sl.add_argument("--project", help="project.json (default: <project>/design/specs/project.json)")
    su = sc.add_parser("support", help="PBIR schema versions by Desktop release (tools/pbik/schema-support.json)")
    su.add_argument("--refresh", action="store_true", help="re-read Microsoft's CHANGELOGs and Desktop archive (online)")

    pj = sub.add_parser("project", help="design/specs/project.json: target Desktop and catalog")
    pjs = pj.add_subparsers(dest="sub", required=True)
    ps_ = pjs.add_parser("show", help="target Desktop, its release month, pinned schema versions, catalog")
    ps_.add_argument("--project", default=str(versions_default()))
    pr = pjs.add_parser("record", help="write this machine's Desktop version into project.json (/model)")
    pr.add_argument("--project", default=str(versions_default()))
    pr.add_argument("--version", help="Desktop version (default: detected from the installed Desktop)")
    pc = pjs.add_parser("check", help="installed Desktop against targetDesktop: exit 5 if Desktop is newer "
                                      "(run /update first), 3 if its version can't be found (/build runs it first)")
    pc.add_argument("--project", default=str(versions_default()))
    pc.add_argument("--version", help="Desktop version (default: detected from the installed Desktop)")

    pst = pjs.add_parser("setup", help="first run in a fresh copy of the kit: make this folder the project (Model and "
                                       "Reference folders, data class, status, its own git)")
    pst.add_argument("--root", default=".")
    pst.add_argument("--name", help="the project's name (default: the folder's name)")
    pst.add_argument("--class", dest="cls", default="restricted", choices=["public", "internal", "restricted"])
    pnm = pjs.add_parser("name", help="the report's name: from the wireframe, requirements or model, not the folder")
    pnm.add_argument("--root", default=".")
    pnm.add_argument("--set", help="the name the person chose")
    pms = pjs.add_parser("master", help="(the maintainer) mark this folder as the master kit, so it is never set up")
    pms.add_argument("--here", action="store_true", required=True)
    pms.add_argument("--root", default=".")
    pin = pjs.add_parser("init", help="a new report project beside the kit: its own files only (it uses the installed "
                                      "kit), git, data class")
    pin.add_argument("--copy", action="store_true", help="the old way: a full copy of the kit's files (goes stale)")
    pin.add_argument("name")
    pin.add_argument("--parent", help="folder to create it in (default: beside the kit)")
    pin.add_argument("--class", dest="cls", default="restricted", choices=["public", "internal", "restricted"])
    pin.add_argument("--from-pack", dest="init_pack", help="start from this model pack, at the plan step")
    prf = pjs.add_parser("refresh", help="v1.13.4 'refresh project': use the installed kit instead of the project's own "
                                         "copy of kit files (set aside inside the project, nothing deleted); a linked "
                                         "project gets its safety hooks and agent files again")
    prf.add_argument("--root", default=".")
    prf.add_argument("--kit", help="the installed kit's folder (default: found)")
    prf.add_argument("--dry-run", action="store_true", help="list the kit files it would set aside")
    pbk = pjs.add_parser("backup", help="v1.13.22: a whole copy of the project beside it, <project>-before-<version>"
                                        " (copy only, never deletes; run it from a chat opened in the project's folder)")
    pbk.add_argument("--root", default=".")
    pbk.add_argument("--version", help="the version in the folder's name (default: this kit's)")
    pnw = pjs.add_parser("new", help="start a project at the plan step from a model pack")
    pnw.add_argument("folder", nargs="?", default=".")
    pnw.add_argument("--from-pack", required=True, help="the pack folder (<packs>/<model>)")
    pcl = pjs.add_parser("class", help="data class: public, internal (default) or restricted (synthetic model only)")
    pcl.add_argument("value", nargs="?", choices=["public", "internal", "restricted"])
    pcl.add_argument("--root", default=".", help="project folder (default: the current folder)")
    pcl.add_argument("--measure", help="--guard known-number: the one measure the number check reads")
    pcl.add_argument("--guard", choices=["dax", "screenshot", "audit", "known-number"],
                     help="exit 2 with the reason when this may not run; 'ok (made-up model only)' when queries may "
                          "only see the made-up model")

    crd = sub.add_parser("cards", help="the card style library: named card patterns /plan offers").add_subparsers(
        dest="sub", required=True)
    crd.add_parser("list", help="every card style, the method it takes (card method rule) and when to use it")
    mch = sub.add_parser("machine", help="this machine's settings (kit.local.json): target Desktop, preview visuals "
                                         "and the harness browser, so home and work can differ").add_subparsers(
        dest="sub", required=True)
    mch.add_parser("show", help="the settings and the preview features in use here")
    mcs = mch.add_parser("set", help="targetDesktop <version|latest>, allowPreviewVisuals <on|off> or harnessBrowser "
                                     "<chromium|msedge|chrome>")
    mcs.add_argument("key", choices=["targetDesktop", "allowPreviewVisuals", "harnessBrowser"])
    mcs.add_argument("value")
    mch.add_parser("move", help="copy the machine settings still in ~/.pbik/settings.json into kit.local.json")
    lyr = sub.add_parser("layer", help="company layers on top of the core (docs/architecture/core-and-layers.md)"
                         ).add_subparsers(dest="sub", required=True)
    lyr.add_parser("list", help="the layers in layers/ and which one is active")
    lyr.add_parser("show", help="the active layer: what it adds, its policies, open bring-home items")
    lyu = lyr.add_parser("use", help="make a layer active on this machine (or none), then sync it")
    lyu.add_argument("name")
    lyu.add_argument("--example", action="store_true", help="turn the made-up example layer on in a kit that has a "
                                                            "company layer (on purpose, to try it)")
    lyr.add_parser("sync", help="write the Claude Code and Copilot files from the active layer")
    lyc = lyr.add_parser("check", help="check a layer's layer.json, files and command names")
    lyc.add_argument("name", nargs="?")
    lyn = lyr.add_parser("new", help="a new, empty layer with every plug-in folder")
    lyn.add_argument("name")
    lyn.add_argument("--description", default="")
    cor = sub.add_parser("core", help="the core: verify, release, import (docs/architecture/core-and-layers.md)"
                         ).add_subparsers(dest="sub", required=True)
    cor.add_parser("verify", help="does the working core match its release record (core-manifest.json)?")
    crl = cor.add_parser("release", help="where the core is made: zip, manifest, version and changelog")
    crl.add_argument("--out", help="folder for the release files (default: releases/)")
    cim = cor.add_parser("import", help="replace the core wholesale with a release zip; keep layers, projects, settings")
    cim.add_argument("release", help="a release zip, GitHub's zip of a release tag (or the extracted folder), or a "
                                     "checkout of the tag")
    cim.add_argument("--into", help="the kit to import into (default: the kit this pbik runs from); run the "
                                    "downloaded core's pbik with --into <kit> when that kit has no core import yet")
    cim.add_argument("--expect", help="the core fingerprint to expect (the first characters pbik core verify shows "
                                      "where the core is made)")
    cim.add_argument("--dry-run", action="store_true", help="say what would change, change nothing")
    cim.add_argument("--allow-older", action="store_true", help="go back to an older core (a backup) on purpose")
    cim.add_argument("--first", action="store_true", help="a kit with no core record yet (MERGE-NOTES step 2)")
    cim.add_argument("--no-tests", action="store_true", help="don't run the test suites afterwards")
    csr = cor.add_parser("source", help="mark this folder as the place the core is made")
    csr.add_argument("--here", action="store_true", required=True)
    for name_, help_ in (("continue", "v1.13 'continue my report': where it stopped"),
                         ("diagnose", "v1.13 'something's wrong': setup, report or the last error, and the fix"),
                         ("went-wrong", "v1.13 'what went wrong?': the last failure in plain words"),
                         ("problem-report", "v1.13 'report a problem': one file, stripped of data, names and paths")):
        sp_ = sub.add_parser(name_, help=help_)
        sp_.add_argument("--root", default=".")
    lg = sub.add_parser("log", help="v1.13 what ran, what failed, when (no data values)")
    lg.add_argument("--last", type=int, default=10)
    lg.add_argument("--root", default=".")
    hl = sub.add_parser("health", help="v1.13 'check my report': slicers, blank visuals, model drift, export rule, "
                                       "Desktop version, base theme")
    hl.add_argument("report", nargs="?")
    hl.add_argument("--root", default=".")
    fx = sub.add_parser("fix", help="v1.13 run a fix and its check again; two tries, then a problem report")
    fx.add_argument("what", choices=["setup", "build", "theme"])
    fx.add_argument("--root", default=".")
    vs = sub.add_parser("versions", help="v1.13 'show my versions', 'go back to <time>', 'undo the last build'")
    vss = vs.add_subparsers(dest="sub")
    vsb = vss.add_parser("back", help="the report files as they were then")
    vsb.add_argument("which", help="a number from the list, or a time like 14:05")
    vss.add_parser("undo-build", help="the report files as they were before the last build")
    vsv = vss.add_parser("save", help="save a version now")
    vsv.add_argument("why")
    vs.add_argument("--root", default=".")
    up = sub.add_parser("update", help="v1.13 kit updates: check, apply ('update framework')").add_subparsers(
        dest="sub", required=True)
    up.add_parser("check", help="is a newer kit release out?")
    upa = up.add_parser("apply", help="update the kit: the core import, what's new, the setup check")
    upa.add_argument("--to", help="a release version (default: the newest)")
    gd = sub.add_parser("guide", help="v1.13 write the setup or build guide, the layer's parts filled in")
    gd.add_argument("which", choices=["setup", "build"])
    lv = sub.add_parser("live", help="v1.13 the known-number check at go-live").add_subparsers(dest="sub",
                                                                                               required=True)
    lvv = lv.add_parser("known-visuals", help="v1.13.22: each key visual against the original report's number on the "
                                              "same filters (VISUAL=number, or VISUAL=skip); --list says what to read")
    lvv.add_argument("values", nargs="*")
    lvv.add_argument("--list", action="store_true")
    lvv.add_argument("--port", type=int)
    lvv.add_argument("--root", default=".")
    lvk = lv.add_parser("known", help="compare one number the person knows (or 'skip'); only the verdict is printed")
    lvk.add_argument("value")
    lvk.add_argument("--measure", help="the measure (default: the main number in the key choices)")
    lvk.add_argument("--port", type=int)
    lvk.add_argument("--root", default=".")
    ak = sub.add_parser("ask", help="v1.13 the question cap: put, answer, best").add_subparsers(dest="sub",
                                                                                                required=True)
    akp = ak.add_parser("put", help="ask a batch: --q <question> --default <answer>, repeated")
    akp.add_argument("--q", action="append", default=[])
    akp.add_argument("--default", action="append", default=[])
    akp.add_argument("--root", default=".")
    aka = ak.add_parser("answer", help="record the answer to question n")
    aka.add_argument("n")
    aka.add_argument("text")
    aka.add_argument("--root", default=".")
    akb = ak.add_parser("best", help="'use your best judgement': every open question takes its default")
    akb.add_argument("--root", default=".")
    nt = sub.add_parser("notes", help="v1.13 model notes: record a correction, add a note (owner approves)"
                        ).add_subparsers(dest="sub", required=True)
    ntc = nt.add_parser("correction", help="record a correction the person made")
    ntc.add_argument("text")
    ntc.add_argument("--model")
    ntc.add_argument("--root", default=".")
    prj = sub.add_parser("projects", help="v1.13 projects area: new, list, reference safety scan").add_subparsers(
        dest="sub", required=True)
    prn = prj.add_parser("new", help="a new report project in the projects area")
    prn.add_argument("name")
    prn.add_argument("--class", dest="cls", choices=["public", "internal", "restricted"])
    prj.add_parser("list", help="the projects, the last one used first")
    prs = prj.add_parser("scan", help="refuse data caches, data files and real-looking data in references")
    prs.add_argument("folder", nargs="?", default=".")
    stp = sub.add_parser("setup", help="v1.13 setup framework: every check, installs, a build test, the checklist")
    stp.add_argument("--check-only", action="store_true", help="check only, install nothing ('check my setup')")
    stp.add_argument("--reports-folder", help="where reports are saved (the one setup question)")
    stp.add_argument("--offline", action="store_true", help="skip the network checks")
    stp.add_argument("--no-desktop", action="store_true", help="don't open the test report in Desktop")
    stp.add_argument("--no-build-test", action="store_true", help="skip the throwaway build test")
    stp.add_argument("--no-update-check", action="store_true", help="don't look for a newer kit")
    sy = sub.add_parser("synth", help="synthetic model: contract, approval, slice, generate, verify")
    sys_ = sy.add_subparsers(dest="sub", required=True)
    syc = sys_.add_parser("contract", help="contract.json from a TMDL folder or a createOrReplace script")
    syc.add_argument("source")
    syc.add_argument("--root", default=".")
    syc.add_argument("--out")
    syc.add_argument("--no-library", action="store_true", help="don't apply the kit's rule library")
    syr = sys_.add_parser("resolve", help="resolve a flag (or --every flag of a kind) and record the rule")
    syr.add_argument("flag", help="flag ID (F3), or a kind with --every")
    syr.add_argument("resolution")
    syr.add_argument("--why")
    syr.add_argument("--every", action="store_true")
    syr.add_argument("--root", default=".")
    sys_.add_parser("props", help="v1.13.12: every property TMDL allows, and whether the made-up model copies and "
                                  "the mirror check compares it (the exceptions, with their reasons)")
    sya = sys_.add_parser("approve", help="person-only: approve the contract and its resolutions")
    sya.add_argument("--by", required=True)
    sya.add_argument("--root", default=".")
    sysl = sys_.add_parser("slice", help="generate.json slice: the fields layout.json and planned measures need")
    sysl.add_argument("layout")
    sysl.add_argument("--root", default=".")
    syg = sys_.add_parser("generate", help="retired (v1.13.17): refuses; use `pbik synth run`")
    syg.add_argument("name")
    syg.add_argument("--root", default=".")
    syk = sys_.add_parser("check", help="retired (v1.13.17): refuses; `pbik synth run` checks every measure in Desktop")
    syk.add_argument("--layout", help="layout.json: check the measures the report uses (default: every measure)")
    syk.add_argument("--root", default=".")
    syk.add_argument("--force", action="store_true", help="check again even if nothing changed")
    sym = sys_.add_parser("make", help="retired (v1.13.17): refuses; use `pbik synth run`")
    sym.add_argument("--layout", help="layout.json: the measures the report uses (default: every measure)")
    sym.add_argument("--name", help="write <name>.SemanticModel when the contract is approved")
    sym.add_argument("--root", default=".")
    sym.add_argument("--force", action="store_true", help="check every measure again, even unchanged ones")
    syw = sys_.add_parser("after-write", help="v1.13.9: pbik steps run after every write of the made-up model")
    syw.add_argument("--add", action="append", help="a pbik command, e.g. \"validate --layout design/specs/layout.json\"")
    syw.add_argument("--clear", action="store_true", help="no steps")
    syw.add_argument("--root", default=".")
    syq = sys_.add_parser("slice-check", help="v1.13.6: build only the slice some measures (or a wireframe) need from a "
                                              "model script, folder or model.bim and check each measure; no report "
                                              "needed, nothing written, no values shown")
    syq.add_argument("source", help="a TMDL script, a .SemanticModel folder (or its definition/) or a model.bim")
    syqg = syq.add_mutually_exclusive_group(required=True)
    syqg.add_argument("--measures", nargs="+", help="measure names (one argument each; quote names with spaces)")
    syqg.add_argument("--wireframe", help="a wireframe (HTML) or layout.json: the measures it names")
    syrun = sys_.add_parser("run", help="v1.13.15: a whole model from its script to a report open in Desktop, in "
                                        "one run (precheck, contract, build, invariants, approval, write, mirror "
                                        "check, report, bind map, open, known-number check)")
    syrun.add_argument("source", help="the model script (TMDL script, .SemanticModel folder or model.bim)")
    syrun.add_argument("--layout", help="layout.json for the report (no report without one)")
    syrun.add_argument("--name", default="Made Up", help="the report and model name (default: Made Up)")
    syrun.add_argument("--root", default=".")
    syrun.add_argument("--collect-all", action="store_true", help="run every stage and list every problem "
                                                                  "(diagnostic only: never approved)")
    syrun.add_argument("--no-open", action="store_true", help="stop before opening Desktop")
    sypc = sys_.add_parser("precheck", help="v1.13.15: what the made-up model can do with a script, by kind, no names")
    sypc.add_argument("source")
    sypc.add_argument("--root", default=".")
    sysr = sys_.add_parser("stop-report", help="v1.13.15: the last stop (or collect-all list), name-free")
    sysr.add_argument("--root", default=".")
    sysh = sys_.add_parser("shapes", help="v1.13.15: generated formula shapes, the size estimate against the engine")
    sysh.add_argument("--cases", type=int, default=200)
    sysh.add_argument("--seed", type=int, default=7)
    sysh.add_argument("--depth", type=int, default=3)
    sytw = sys_.add_parser("twin", help="v1.13.15: a name-free structural twin of a model script, verified")
    sytw.add_argument("source")
    sytw.add_argument("--out", required=True, help="the twin script to write (.tmdl)")
    sytw.add_argument("--root", default=".")
    sypi = sys_.add_parser("pieces", help="v1.13.15: build each table alone with only what it reads; pass or fail "
                                          "per table, no names in the reasons")
    sypi.add_argument("source")
    sypi.add_argument("--root", default=".")
    syv = sys_.add_parser("verify", help="the synthetic model against the contract slice")
    syv.add_argument("model")
    syv.add_argument("--root", default=".")

    bi = sub.add_parser("bind", help="synthetic model <-> published model (docs/design/synth-to-live.md)")
    bis = bi.add_subparsers(dest="sub", required=True)
    bic = bis.add_parser("check", help="every field the report uses exists in the contract (through bind-map.json)")
    bic.add_argument("report")
    bic.add_argument("--root", help="project folder (default: the report's)")
    bpc = bis.add_parser("production-check", help="v1.13.22: every reference the report uses (tables, columns, model "
                                                  "measures, report measures) against the production model's names "
                                                  "and types; nothing switches until it is clean")
    bpc.add_argument("--report", help="the report (default: the project's)")
    bpc.add_argument("--root", default=".")
    bpc.add_argument("--from", dest="from_", help="a fresh copy of the published model's definition (TMDL or TMSL "
                                                  "script, or a project folder): names and types only; remembered")
    bpc.add_argument("--list", action="store_true", help="list every reference too")
    bip = bis.add_parser("prepare", help="planned measures -> report-level measures, values checked")
    bip.add_argument("report")
    bip.add_argument("--root")
    bip.add_argument("--port", help="Desktop port (or auto) of the open synthetic model, to compare values")
    bil = bis.add_parser("live", help="person-only: rewrite references per the map and connect to the published model")
    bil.add_argument("report")
    bil.add_argument("--by", required=True)
    bil.add_argument("--workspace")
    bil.add_argument("--model")
    bil.add_argument("--id", help="semantic model ID, or a link with /datasets/<id>/, /semanticmodels/<id>/, "
                                  "/modeling/<id>/")
    bil.add_argument("--from", dest="from_", help="a Desktop-saved report connected to the model (safest)")
    bil.add_argument("--root")
    bim = bis.add_parser("map", help="design/specs/bind-map.json: synthetic -> live names").add_subparsers(
        dest="op", required=True)
    bmd = bim.add_parser("draft", help="match names the contract lacks to similar contract names")
    bmd.add_argument("report")
    bmd.add_argument("--root")
    bma = bim.add_parser("approve", help="person-only: rerun the check through the map and approve it")
    bma.add_argument("report")
    bma.add_argument("--by", required=True)
    bma.add_argument("--root")
    bpk = bis.add_parser("picker", help="Desktop as the model picker: make and open the folder, or --scan for the pick")
    bpk.add_argument("--root", default=".")
    bpk.add_argument("--open", action="store_true", help="open the folder in File Explorer")
    bpk.add_argument("--scan", action="store_true", help="say which published model the newest pick connects to")
    blo = bis.add_parser("local", help="back to the synthetic model (refuses while Desktop is open)")
    blo.add_argument("report")
    blo.add_argument("--root")
    blo.add_argument("--restore-backup", action="store_true",
                     help="put the whole pre-live backup back (typed 'restore'; changes made while live are lost)")

    sa = sub.add_parser("start", help="the start of a build: what the person gave, and the starter layouts")
    sas = sa.add_subparsers(dest="sub", required=True)
    sad = sas.add_parser("detect", help="what is in the inputs folder, and the path the kit takes")
    sad.add_argument("--root", default=".")
    sar = sas.add_parser("route", help="v1.13: the route (A own data, B published model, C references, D improve) "
                                       "in one plain line; refuses data in the Reference folder")
    sar.add_argument("--root", default=".")
    sax = sas.add_parser("context", help="v1.13: what I read before planning (model notes, requirements, references, "
                                         "the model's descriptions)")
    sax.add_argument("--root", default=".")
    srq = sas.add_parser("request", help="v1.13.2: a plain-words request is enough: route, model pack, references, "
                                         "the live-connection choice and the earlier report's measures, in one step")
    srq.add_argument("text", nargs="+", help="the person's request, in their words")
    srq.add_argument("--root", default=".")
    sbr = sas.add_parser("brief", help="v1.13.1: save the brief typed in the chat in the Reference folder")
    sbr.add_argument("text")
    sbr.add_argument("--root", default=".")
    smo = sas.add_parser("model", help="v1.13.1 route C: the made-up model from the requirements (no window)")
    smo.add_argument("--table", action="append", default=[], help="'Sales: Order Date date, Region text, Amount number'")
    smo.add_argument("--measure", action="append", default=[], help="'Sales: Total Sales = SUM ( Sales[Amount] )'")
    smo.add_argument("--relate", action="append", default=[], help="'Sales[Order Date] -> Date[Date]'")
    smo.add_argument("--no-date-table", action="store_true", help="don't add a Date table")
    smo.add_argument("--name", help="the model's name (default: Made-up model)")
    smo.add_argument("--root", default=".")
    sai = sas.add_parser("inputs", help="make the Reference folder (never opens File Explorer)")
    sai.add_argument("--root", default=".")
    sac = sas.add_parser("check", help="at the start of every build: what the Model and Reference folders hold, and "
                                       "what is missing, one line each")
    sac.add_argument("--root", default=".")
    sast = sas.add_parser("starters", help="the starter layouts, filled with the model's names")
    sast.add_argument("--root", default=".")
    sast.add_argument("--kpi", action="append", default=[], help="a measure for the next KPI slot (up to 4)")
    sast.add_argument("--date", help="the date field, e.g. Calendar[Date]")
    sast.add_argument("--category", help="the category field, e.g. Region[Name]")
    sast.add_argument("--detail", help="the field inside the category (the profile explorer's second picker), "
                                       "e.g. Store[Name]")
    sast.add_argument("--title")
    pl = sub.add_parser("plan", help="the plan as a picture: drawn pages and a short list")
    pls = pl.add_subparsers(dest="sub", required=True)
    pls_ = pls.add_parser("show", help="draw the plan (design/plan/) and write the short list")
    pls_.add_argument("--root", default=".")
    pls_.add_argument("--layout")
    pls_.add_argument("--purpose", action="append", default=[], help="P1=what the page helps people decide")
    pls_.add_argument("--assume", action="append", default=[], help="an assumption shown in the list")
    pls_.add_argument("--key", action="append", default=[], help="v1.13 key choice: 'Main number: ... | alt; alt' "
                                                                  "first, at most 3")
    pls_.add_argument("--key-measure", help="the main number's measure (the known-number check uses it)")
    plp = pls.add_parser("picture", help="draw any layout (a starter, a draft) as one picture per page")
    plp.add_argument("layout")
    plp.add_argument("--out", required=True)
    plc = pls.add_parser("check", help="before the build: exit 1 if the plan changed after the person's OK")
    plc.add_argument("--root", default=".")
    plc.add_argument("--layout")
    plo = pls.add_parser("open", help="open the plan pictures (or any pictures) beside the chat")
    plo.add_argument("files", nargs="*", help="pictures (default: the plan's page pictures)")
    plo.add_argument("--root", default=".")
    plm = pls.add_parser("compare", help="after the build: the Desktop screenshot against the approved preview")
    plm.add_argument("--root", default=".")
    plm.add_argument("--no-desktop", action="store_true", help="the report files only (no Desktop open)")
    plm.add_argument("--assume-saved", action="store_true")
    pla = pls.add_parser("approve", help="the person said OK in the chat: record the plan")
    pla.add_argument("--root", default=".")
    pla.add_argument("--layout")
    la = sub.add_parser("layout", help="draft layouts from other sources").add_subparsers(dest="sub", required=True)
    lfr = la.add_parser("from-report", help="an existing report (.Report folder) as a draft layout.json")
    lfr.add_argument("report")
    lfr.add_argument("--out", default="design/specs/layout.reference.json")
    lpo = la.add_parser("polish", help="the kit's polish defaults into layout.json before the plan picture (KPI change "
                                       "lines, coloured comparisons, header band)")
    lpo.add_argument("--root", default=".")
    lpo.add_argument("--layout")
    lpa = la.add_parser("panels", help="the panel style layout: one panel per member of a small dimension (2-6), "
                                       "from a spec (design/specs/panels.json; docs/patterns/panel-style-layout.md)")
    lpa.add_argument("spec", nargs="?", default="design/specs/panels.json")
    lpa.add_argument("--root", default=".")
    lpa.add_argument("--layout")
    lpa.add_argument("--no-png", action="store_true", help="keep the icons as SVG (no Edge render)")

    wf_ = sub.add_parser("wireframe", help="v1.13.23: an HTML wireframe read as an exact design spec").add_subparsers(
        dest="sub", required=True)
    wfr = wf_.add_parser("read", help="its parts (places, colours, fonts, kinds) and a reference picture")
    wfr.add_argument("html")
    wfr.add_argument("--out", default="design/specs/wireframe", help="folder for <name>.spec.json and "
                                                                     "<name>.reference.png")
    wfr.add_argument("--static", action="store_true", help="read it as text, without a browser (lower precision)")
    wfl = wf_.add_parser("layout", help="layout.json from it, in its own places, colours, fonts and words")
    wfl.add_argument("html")
    wfl.add_argument("--out", help="default design/specs/layout.json")
    wfl.add_argument("--root", default=".")
    wfl.add_argument("--model", help="the model script or folder whose names the headings are matched to")
    wfl.add_argument("--static", action="store_true")

    rvw = sub.add_parser("review", help="v1.13.23: the last build's check again: picture, comparison with the wireframe, "
                                        "polish score, fixes (every build runs it by itself)")
    rvw.add_argument("report", nargs="?")
    rvw.add_argument("--layout")
    rvw.add_argument("--root", default=".")
    sc_ = sub.add_parser("score", help="the polish score (10 items; target 7 before showing colleagues)")
    sc_.add_argument("report", nargs="?")
    sc_.add_argument("--layout", help="default: the layout the last build used, else design/specs/layout.json")
    sc_.add_argument("--root", default=".")
    sc_.add_argument("--item", action="append", default=[],
                     help="the agent's own checks: 1=pass (matches the approved picture), 3=pass (KPI cards filled), "
                          "7=pass (interactions working)")
    sc_.add_argument("--final", action="store_true", help="the build's final score: record it in the build history")
    sc_.add_argument("--hand-minutes", type=float, help="the person's hand-polish minutes (wrap-up)")
    md_ = sub.add_parser("mode", help="the build option: guided or quick (no value: the default and why)")
    md_.add_argument("value", nargs="?", choices=["guided", "quick"])
    md_.add_argument("--root", default=".")
    md_.add_argument("--report-type")

    sts = sub.add_parser("status", help="where the project is, in one plain line (design/status.json)")
    sts.add_argument("--root", default=".")
    sts.add_argument("--done", help="mark this stage done (start, model, page purpose, plan, theme, build, checks, "
                                    "polish, result, live, wrap-up)")
    sts.add_argument("--mode", choices=["guided", "quick"])
    sts.add_argument("--path", dest="path_taken", help="the start path (from wireframe, from picture, from report, "
                                                        "starter layouts)")
    sts.add_argument("--report-type")
    sts.add_argument("--pack")
    sts.add_argument("--class", dest="data_class", choices=["public", "internal", "restricted"])
    sts.add_argument("--plan-hash")
    sts.add_argument("--score", type=int)
    sts.add_argument("--json", action="store_true", help="the whole status file")
    sop = sub.add_parser("open", help="say which folder is the project (never opens File Explorer)")
    sop.add_argument("--root", default=".")

    stp = sub.add_parser("step", help="mark a workflow step for token tracking (tools/usage.py)")
    stp.add_argument("event", choices=["start", "end", "note"])
    stp.add_argument("step")
    stp.add_argument("--outcome")
    stp.add_argument("--interaction", action="store_true", help="with note: one reply from the person or one "
                                                                 "approval window (the step names which)")
    stp.add_argument("--root", default=".")
    ga = sub.add_parser("gate", help="person-only steps: an approval window with a typed code (the agent opens it)")
    gas = ga.add_subparsers(dest="sub", required=True)
    gp = gas.add_parser("prepare", help="the agent: write the plain summary of what the person approves")
    gp.add_argument("gate", choices=["synth-approve", "map-approve", "model-approve", "bind-live", "bind-local",
                                     "class-lower", "pack-register", "model-notes"])
    gp.add_argument("--root", default=".")
    gp.add_argument("--note", help="model-notes: the note to add (the owner approves it)")
    gp.add_argument("--report")
    gp.add_argument("--pack")
    gp.add_argument("--from", dest="from_")
    gp.add_argument("--workspace")
    gp.add_argument("--model")
    gp.add_argument("--id", dest="mid")
    gp.add_argument("--to-class", choices=["public", "internal", "restricted"])
    gp.add_argument("--to", help="the team pack folder (pack-register)")
    gp.add_argument("--use-approved", action="store_true",
                    help="bind-live, v1.13.22: no fresh copy of the production model's definition; the window warns "
                         "that the production model may have changed (only when the person can't give one)")
    gr = gas.add_parser("run", help="show the approval window and wait; apply on Yes with the typed code")
    gr.add_argument("gate")
    gr.add_argument("--root", default=".")
    go = gas.add_parser("open", help="the agent: open the approval window in its own process, return at once")
    go.add_argument("gate")
    go.add_argument("--root", default=".")
    gw = gas.add_parser("wait", help="the agent: wait for the person's answer in the approval window")
    gw.add_argument("gate")
    gw.add_argument("--root", default=".")
    gw.add_argument("--minutes", type=float, default=30)
    gt = gas.add_parser("tasks", help="write .vscode/tasks.json (one task per gate)")
    gt.add_argument("--root", default=".")

    ud = sub.add_parser("udf", help="the kit's UDF libraries: an optional toolbelt of DAX functions (KPI cards)")
    uds = ud.add_subparsers(dest="sub", required=True)
    ul = uds.add_parser("list", help="the functions in plain words, by role (turned-off ones are not offered)")
    ul.add_argument("--role", choices=["card", "chart", "microchart", "icon", "number", "format", "helper"])
    ul.add_argument("--all", action="store_true", help="also the turned-off functions")
    ul.add_argument("--root", default=".")
    ush = uds.add_parser("show", help="one function: arguments, what it brings along, the tables it needs")
    ush.add_argument("name")
    ush.add_argument("--root", default=".")
    uc = uds.add_parser("check", help="fingerprints, turned on, and the model tables a function reads")
    uc.add_argument("names", nargs="*")
    uc.add_argument("--model", help="a TMDL folder (default: the project's contract)")
    uc.add_argument("--root", default=".")
    ur = uds.add_parser("render", help="install text with the report's design tokens (tmdl, or a query to test)")
    ur.add_argument("names", nargs="*")
    ur.add_argument("--format", choices=["tmdl", "query"], default="tmdl")
    ur.add_argument("--rename", help="Old.=New. (a test beside a model that already has the functions)")
    ur.add_argument("--out")
    ur.add_argument("--root", default=".")
    ui = uds.add_parser("install", help="add functions (and what they call) to the synthetic model; to your own "
                                        "model only with --own-model")
    ui.add_argument("names", nargs="+")
    ui.add_argument("--model", default="synthetic", help="synthetic (default) or a TMDL folder")
    ui.add_argument("--own-model", action="store_true", help="the person asked for their own model to get them")
    ui.add_argument("--root", default=".")
    uin = uds.add_parser("inline", help="a call expanded into plain DAX that needs no UDF (for a live model)")
    uin.add_argument("expression", nargs="?", help="DAX with a call (default: the function's example)")
    uin.add_argument("--function")
    uin.add_argument("--out")
    uin.add_argument("--root", default=".")
    udk = uds.add_parser("desktop", help="the Desktop version check before using UDFs")
    udk.add_argument("--version", help="a Desktop version instead of the installed one")
    udk.add_argument("--model", help="a TMDL folder: its compatibility level")
    udk.add_argument("--root", default=".")

    vi = sub.add_parser("visual", help="kit custom visuals and Deneb charts (docs/design/app-visuals.md)")
    vis = vi.add_subparsers(dest="sub", required=True)
    vn = vis.add_parser("new", help="a custom visual from the app-visual template, or --deneb a Deneb chart")
    vn.add_argument("name")
    vn.add_argument("--deneb", action="store_true")
    vn.add_argument("--display")
    vn.add_argument("--from", dest="start", help="a kit visual starter (tools/appvisuals/starters), e.g. spatial-canvas")
    vb = vis.add_parser("build", help="lint, package and check (custom); check the spec (Deneb)")
    vb.add_argument("name")
    vt = vis.add_parser("test", help="the offline harness: screenshots, frames and checks")
    vt.add_argument("name")
    vt.add_argument("--scenario")
    vt.add_argument("--out")
    vt.add_argument("--record", action="store_true", help="also record a video of the run")
    vt.add_argument("--update-golden", action="store_true", help="accept the screenshots as the new golden look")
    vt.add_argument("--all", action="store_true", help="every scenario in the visual's test folder")
    vh = vis.add_parser("handoff", help="the IT review pack: checks, licences, screenshots, the package")
    vh.add_argument("name")
    va = vis.add_parser("add", help="register in the report and (with --layout) add the layout entry")
    va.add_argument("name")
    va.add_argument("--report", required=True)
    va.add_argument("--layout")
    va.add_argument("--id")
    va.add_argument("--page")
    va.add_argument("--box", help="x,y,w,h")
    va.add_argument("--bind", action="append", default=[], help="Role=Table[Field] (repeat)")
    va.add_argument("--title")
    vf = vis.add_parser("refresh", help="the visual's kit runtime (src/kit) from the template")
    vf.add_argument("name")
    vl = vis.add_parser("list", help="the project's app visuals and where they are used")
    vl.add_argument("--report")
    vr = vis.add_parser("remove", help="unregister a custom visual no page uses")
    vr.add_argument("name")
    vr.add_argument("--report", required=True)
    rfs = sub.add_parser("references", help="v1.13.2: clean the Reference folder into .pbik/references (design only; "
                                             "data files set aside, never read; nothing refused)")
    rfs.add_argument("--root", default=".")
    scr = sub.add_parser("script", help="v1.13.2: run one of the kit's design scripts (design/scripts/<name>.py) on "
                                         "this project (a linked project has none of its own)")
    scr.add_argument("name", help="the script's name, e.g. audit_ids or gen_wireframe_hf")
    scr.add_argument("args", nargs=argparse.REMAINDER)
    hk = sub.add_parser("hook", help="v1.13.4: the VS Code safety hook, run as VS Code runs it")
    hks = hk.add_subparsers(dest="sub", required=True)
    hkc = hks.add_parser("check", help="one line: 'Safety hook: active' or 'Safety hook: not active (reason)'")
    hkc.add_argument("--root", default=".")
    tl = sub.add_parser("tools", help="the app-visual toolchain outside the repo (docs/design/app-visuals.md)")
    tls = tl.add_subparsers(dest="sub", required=True)
    tlc = tls.add_parser("check", help="each item: installed / missing / wrong version, and the fix")
    tlc.add_argument("--json", action="store_true")
    tls.add_parser("ready", help="one line: 'App visuals: ready (installed Node X)' or the exact reason they're off")
    tli = tls.add_parser("install", help="install the pinned items (no admin rights)")
    tli.add_argument("--only", help="comma list: node,npm,sources,deneb,playwright")
    tli.add_argument("--record", action="store_true", help="(the maintainer) record new checksums and the lockfile")
    tlr = tls.add_parser("run", help="run a kit tool (node, npm, pbiviz, eslint, tsc, playwright) with the kit's Node")
    tlr.add_argument("tool")
    tlr.add_argument("args", nargs=argparse.REMAINDER)
    dk = sub.add_parser("desktop", help="Power BI Desktop through .claude/scripts/pbi-bridge.ps1")
    dk.add_argument("--bridge", help="path to pbi-bridge.ps1 (default: found above the current folder)")
    dk.add_argument("--pid", type=int, help="v1.13.2: the PBIDesktop.exe process id when two Desktops are open "
                                            "(Task Manager > Details)")
    ds = dk.add_subparsers(dest="sub", required=True)
    st = ds.add_parser("state")
    st.add_argument("--fail-if-dirty", action="store_true", help="exit 4 when Desktop has unsaved changes")
    rl = ds.add_parser("reload", help="reload the report (not the model); refuses while unsaved")
    rl.add_argument("--force", action="store_true", help="kept for older habits: it changes nothing. A window that has "
                                                         "unsaved changes, or doesn't say, is never reloaded")
    rl.add_argument("--report", help="the report folder (default: the project's one)")
    rl.add_argument("--root", default=".")
    dcl = ds.add_parser("close", help="close Desktop without saving, only when its only unsaved changes are its own "
                                      "reload marks (else it says why and leaves it open)")
    dcl.add_argument("--report")
    dcl.add_argument("--root", default=".")
    dop = ds.add_parser("open", help="open the project's report in Power BI Desktop")
    dop.add_argument("--root", default=".")
    dop.add_argument("--no-wait", action="store_true", help="return at once instead of waiting until Desktop answers")
    dob = ds.add_parser("observe", help="record what a Desktop release writes (base theme, schema versions) from a "
                                        "report that Desktop made and saved (tools/pbik/desktop-observed.json)")
    dob.add_argument("report", help="the Desktop-made .Report folder (or its .pbip)")
    dob.add_argument("--desktop", required=True, help="that Desktop's exact version (Help > About)")
    dob.add_argument("--released", help="its release month, YYYY-MM (default: the month in the base theme's name)")
    dbt = ds.add_parser("basetheme", help="every report's base theme against the target Desktop: exit 1 if one is "
                                          "newer (cards draw blank)")
    dbt.add_argument("--root", default=".")
    dpo = ds.add_parser("port", help="the open Desktop model's port (no port needed; fails at once when Desktop is "
                                     "closed); --pid picks one of two open Desktops")
    dpo.add_argument("--pid", type=int, help="the PBIDesktop.exe process id (Task Manager > Details)")
    sh = ds.add_parser("screenshot")
    sh.add_argument("--page", required=True, help="page name (id), or display name with --report")
    sh.add_argument("--out", required=True)
    sh.add_argument("--report")
    sh.add_argument("--region", help="x,y,w,h in page units, e.g. 0,0,1920,1080")
    sh.add_argument("--scale", type=int, default=1)

    args = ap.parse_args(argv)
    c = args.cmd
    why = class_stop(args)
    if why:                                             # v1.13.2: no step without a data class
        print(f"pbik: {why}", file=sys.stderr)
        return 2
    return gated(argv, args, lambda: _do(argv, args, c))


def _do(argv, args, c):
    if c == "templates":
        if args.clean:
            from .harvestclean import harvest_clean
            harvest_clean(args.report, args.out, args.page, args.pick, args.log, args.label)
        else:
            from .templates import harvest
            harvest(args.report, args.out, args.page or "Patterns")
    elif c == "build":
        from .build import build
        from . import reviewloop as RL0_
        from .newreport import bad_name as bad_, report_folder as rfold_
        at0_ = pathlib.Path(args.report if pathlib.Path(args.report, "definition").is_dir() else rfold_(args.report)).resolve()
        if not at0_.is_dir() and bad_(at0_.name[:-len(".Report")]):
            print(f"pbik: {bad_(at0_.name[:-len('.Report')])}", file=sys.stderr)
            return 2
        said0_ = RL0_.wait_for_person(at0_.parent, at0_, args.layout, "build")    # v1.13.23: before anything is written
        if said0_:
            for x in RL0_.stopped("Desktop has unsaved changes; nothing was changed") + [said0_]:
                print(x)
            return 4
        from . import desktop as D0_
        over_ = D0_.saved_over(at0_.parent, at0_)
        if over_:
            print(over_)
        from . import synthgen as SG_, synth as S_
        name_ = pathlib.Path(args.report).name
        name_ = name_[:-len(".Report")] if name_.endswith(".Report") else name_

        def model_():
            said_ = []                                  # the made-up model first, made or updated from this plan (v1.12)
            how_ = SG_.ensure(".", name_, args.layout, notes=said_, announce=print)   # v1.13.9: said before
            if how_ in ("made", "updated"):
                print(f"{'made' if how_ == 'made' else 'updated'} the made-up model {name_}.SemanticModel from the plan")
                for x in said_:
                    print(f"  {x}")
            elif how_ == "stale":                       # v1.12: never a silent skip
                for x in said_:
                    print(f"note: {x}")
        lock_ = pathlib.Path(".pbik") / "building"      # v1.13: never update the kit during a build
        made_lock_ = (pathlib.Path("design").is_dir() and not lock_.exists())
        if made_lock_:
            lock_.parent.mkdir(exist_ok=True)
            lock_.write_text("build", encoding="utf-8")
        def once(quiet=False, prune=False, reset=False, reset_ids=None):
            return build(args.report, args.layout, prune=prune, reset=reset, map_path=args.map, reset_ids=reset_ids,
                         tokens_path=args.tokens, templates=args.templates, no_custom_visuals=args.no_custom_visuals,
                         project=args.project, strict=args.strict, quiet=quiet)
        from . import reviewloop as RL_
        try:
            with DG.whole(at0_):                        # v1.13.23: the model and the report change together, or not at all
                for x in RL_.recover(at0_.parent):      # a fix left by a build that was stopped from outside
                    print(x)
                model_()
                once(prune=args.prune, reset=args.reset,
                     reset_ids={x.strip() for x in (args.reset_ids or '').split(',') if x.strip()})
        except S_.ContractError as e:
            print(f"pbik: the made-up model: {e}", file=sys.stderr)
            return 2
        except DG.Stop as e:
            for x in RL_.stopped("Desktop has unsaved changes; " + ("the report's files are as they were" if e.put_back else
                                                                    "not every file could be put back as it was")):
                print(x)
            raise
        except (Exception, SystemExit):                 # v1.13.23: no build ends without saying each step
            for x in RL_.stopped("the report couldn't be written (the reason is above)"):
                print(x)
            raise
        finally:
            if made_lock_:
                lock_.unlink(missing_ok=True)
        from . import versioning as VS_
        saved_, left_ = VS_.save(".", "after a build")  # v1.13: a version after every build (projects only)
        if left_:
            print(f"note: {len(left_)} data file(s) left out of the saved version (data never goes in a version)")
        from . import desktop as D_
        from .newreport import report_folder
        rf_ = pathlib.Path(args.report if pathlib.Path(args.report, "definition").is_dir() else report_folder(args.report))
        for at_ in {pathlib.Path(".").resolve(), rf_.resolve().parent}:   # v1.13.23: also when run from another folder
            D_.mark_built(at_, rf_)                   # the agent's own change, for desktop close (D1)
        from . import status as ST_
        ST_.mark(".", "theme", "build")                 # the theme is applied with every build (v1.7 live fix 6)
        said_open = D_.refresh_note(".", name_)        # v1.13.2: a made-up model opened by hand needs one Refresh
        if said_open:
            print(said_open)

        def again():                                    # v1.13.23 (B1): the review and polish loop, in every build
            import contextlib as cl_, io as io_
            with cl_.redirect_stdout(io_.StringIO()):
                with DG.whole(rf_):
                    once(quiet=True)
            for at_ in {pathlib.Path(".").resolve(), rf_.resolve().parent}:
                D_.mark_built(at_, rf_)
        res_ = RL_.run(rf_.resolve().parent, rf_, args.layout, again, out=print)
        for x in res_["lines"]:
            print(x)
        if DG.is_stop(res_["stop"]):                    # unsaved changes met on the way: never reported as done
            return 4
    elif c == "review":
        return review_cmd(args)
    elif c == "udf":
        return udf_cmd(args)
    elif c == "visual":
        from . import appvisual as AV
        try:
            if args.sub == "new":
                AV.new(args.name, args.deneb, args.display, start=args.start)
            elif args.sub == "build":
                AV.build(args.name)
            elif args.sub == "test":
                if args.all:
                    return 1 if AV.test_all(args.name, update_golden=args.update_golden) else 0
                return AV.test(args.name, args.scenario, args.out, args.record, update_golden=args.update_golden)
            elif args.sub == "handoff":
                AV.handoff(args.name)
            elif args.sub == "add":
                return AV.add(args.name, args.report, args.layout, args.id, args.page, args.box, args.bind, args.title)
            elif args.sub == "list":
                return AV.listing(args.report)
            elif args.sub == "refresh":
                AV.refresh(args.name)
            else:
                return AV.remove(args.name, args.report)
        except AV.VisualError as e:
            print(f"pbik: {e}")
            return 1
    elif c == "references":
        from . import references as RF
        r = RF.prepare(args.root)
        for ln in r["lines"] or ["There's nothing in the Reference folder yet."]:
            print(ln)
        print(f"next: I read the cleaned copies only ({RF.OUT.as_posix()})")
        return 0
    elif c == "script":
        import os, subprocess
        kit = pathlib.Path(__file__).resolve().parents[3]
        name = args.name[:-3] if args.name.endswith(".py") else args.name
        f = kit / "design" / "scripts" / f"{name}.py"
        if not f.exists() or not name.replace("_", "").isalnum():
            print(f"pbik: the kit has no design script called {args.name!r}", file=sys.stderr)
            return 2
        env = {**os.environ, "PBIK_PROJECT": str(pathlib.Path.cwd())}
        return subprocess.run([sys.executable, str(f), *args.args], env=env).returncode
    elif c == "hook":
        from . import agenthook as AH
        ok, why = AH.status(pathlib.Path(args.root).resolve())
        print("Safety hook: active" if ok else f"Safety hook: not active ({why})")
        return 0 if ok else 1
    elif c == "tools":
        from . import apptools as AT
        if args.sub == "check":
            return AT.check(args.json)
        if args.sub == "ready":
            ok, line = AT.ready()
            print(line)
            return 0 if ok else 1
        if args.sub == "install":
            return AT.install([x.strip() for x in args.only.split(",")] if args.only else None, args.record)
        code, out = AT.run(args.tool, *args.args, cwd=".", capture=False)
        return code
    elif c == "measure":
        from . import extensions as X
        if args.op == "add":
            X.add(args.report, args.name, args.expression, args.data_category, args.data_type, args.table,
                  args.format_string, args.description)
        elif args.op == "list":
            X.list_(args.report)
        else:
            X.remove(args.report, args.name)
    elif c == "theme":
        from .theme import apply
        apply(args.report, args.theme)
    elif c == "resource":
        from .theme import resource_add
        resource_add(args.report, args.file, args.name, args.type)
    elif c == "validate":
        from .validate import validate
        bad = validate(args.report, args.layout, port=args.port, catalog=args.catalog,
                       use_catalog=not args.no_catalog, use_a11y=not args.no_a11y,
                       project=args.project, strict_schema=args.strict).errors
        if not bad:
            from . import status as ST_
            ST_.mark(pathlib.Path(args.report).resolve().parent, "checks")
        return 1 if bad else 0
    elif c == "catalog":
        from . import catalog as CAT
        if args.sub == "refresh":
            CAT.refresh(args.folders, args.catalog, args.all, args.name, args.desktop)
        elif args.sub == "list":
            CAT.list_catalogs()
        else:
            CAT.show(CAT.catalog_path(args.name, args.catalog), args.type, args.object)
    elif c == "roundtrip":
        from .roundtrip import roundtrip
        roundtrip(args.report, args.rev, args.to, args.before, args.out, args.name_new, args.layout)
    elif c == "copy":
        from .copy import copy_page
        copy_page(args.source, args.page, args.target, args.key, args.as_name, args.bookmarks)
    elif c == "values":
        from .values import values
        values(args.report, args.out)
    elif c == "info":
        from .info import info
        info(args.report, args.json)
    elif c == "model" and args.sub == "packs":
        from . import packs as PK
        if args.add_folder:
            PK.add_pack_folder(args.add_folder, args.team)
            print(f"I'll look for model packs in that {'team ' if args.team else ''}folder in every project.")
        found = PK.list_packs(args.root)
        for name, v, cls, folder, team in found:
            print(f"{name}: version {v}, data class {cls}{' (team folder)' if team else ''}")
        if not found:
            print("no model packs in the pack folders")
    elif c == "model" and args.sub == "rules":
        from . import rules as R
        from .synth import read_json, specs
        props = R.write_proposals(args.root, R.propose(read_json(specs(args.root) / "contract.json") or {}))
        print(f"{len(props)} rule(s) proposed for the library")
    elif c == "model" and args.sub == "intake":
        from . import intake as IN, synth as S3
        if args.open:
            IN.open_drop(args.root)
            print("Put a copy of your semantic model export in the Model folder of this project (never your only "
                  "file), then say done.")
            return 0
        try:
            IN.intake(args.root, args.folder, leave_data=args.leave_data)
        except (IN.IntakeError, S3.ContractError) as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "model" and args.sub in ("register", "drift", "approve"):
        from . import dataclass_ as DC, packs as PK, synth as S
        try:
            if args.sub == "register":
                PK.register(args.project, args.to, pathlib.Path(__file__).resolve().parents[3],
                            allow_repo=args.allow_repo)
            elif args.sub == "drift":
                PK.drift(args.pack, args.tmdl)
            else:
                PK.approve(args.pack, args.by)
        except (PK.PackError, S.ContractError, DC.Refused) as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "model" and args.sub == "table":
        from . import calctable as CT
        try:
            f = CT.add(args.model, args.name, args.expression, CT.parse_columns(args.column), args.replace)
        except CT.CalcTableError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
        print(f"wrote the calculated table {args.name} into the model files ({f.name}, listed in model.tmdl)")
        print("next: open the report in Desktop, then a Calculate-only recalculation fills it (no data source read)")
        return 0
    elif c == "model":
        from .modelcheck import check
        return 1 if check(args.model, args.folder) else 0
    elif c == "project":
        from . import versions as V
        if args.sub == "setup":
            from . import projectsetup as PS
            try:
                PS.setup(args.root, args.name, args.cls)
            except PS.SetupError as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "name":
            from . import projectsetup as PS, status as ST
            if args.set:
                ST.update(args.root, reportName=args.set.strip())
                print(f"Report name: {args.set.strip()}.")
                return 0
            name, why = PS.report_name(args.root)
            ST.update(args.root, reportName=name)
            print(f"Report name: {name} (from {why}).")
            print("next: I'll use it for the report and its files; say another name if you'd like one")
            return 0
        if args.sub == "master":
            from . import projectsetup as PS
            PS.mark_master(args.root)
            print("This folder is marked as the master kit: status says so, and it is never set up as a project.")
            return 0
        if args.sub == "init":
            from . import projectinit as PI, packs as PK
            try:
                PI.init(args.name, args.parent, args.cls, args.init_pack, copy=args.copy)
            except (PI.InitError, PK.PackError) as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "refresh":
            from . import projectinit as PI
            try:
                r = PI.refresh(args.root, args.kit, args.dry_run)
            except (PI.RefreshError, PI.InitError) as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            if args.dry_run:
                print(f"{len(r['setAside'])} kit file(s) would be set aside ({len(r['changed'])} changed here); "
                      f"installed kit: {r['kit']}")
            return 0
        if args.sub == "backup":
            from . import projectinit as PI
            try:
                PI.backup(args.root, args.version)
            except (PI.InitError, OSError) as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "new":
            from . import packs as PK
            try:
                PK.project_new(args.folder, args.from_pack)
            except PK.PackError as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "class":
            from . import dataclass_ as DC
            if args.guard:
                why = DC.guard(args.root, args.guard, measure=args.measure)
                print(why or ("ok (made-up model only)" if DC.made_up_only(args.root) else "ok"))
                return 2 if why else 0
            if args.value:
                try:
                    old = DC.set_class(args.root, args.value)
                except DC.Refused as e:
                    print(f"pbik: {e}", file=sys.stderr)
                    return 2
                print(f"data class: {old} -> {args.value}")
            else:
                print(f"data class: {DC.data_class(args.root)}")
            return 0
        if args.sub == "show":
            V.show(args.project)
        elif args.sub == "check":
            return V.check(args.project, args.version)
        else:
            V.record(args.project, args.version)
    elif c == "schemas" and args.sub == "lower":
        from . import versions as V
        return V.lower(args.report, args.project)
    elif c == "schemas" and args.sub == "support":
        from . import versions as V
        if args.refresh:
            return 1 if V.refresh()[1] else 0
        V.show_support()
    elif c == "schemas":
        from . import schemas, versions as V
        from .objects import load
        from .report import Report, SCHEMA
        rep = Report(args.report)
        rep.project = args.project
        urls = set()
        for kind in V.KINDS:                      # the target's own versions, so validate can check what pbik writes
            cap = rep.target.cap(kind)
            if cap:
                urls.add(SCHEMA.format(kind, cap))
        for f in list(rep.defn.rglob("*.json")) + [rep.path / "definition.pbir"]:
            if f.exists():
                try:
                    u = load(f).get("$schema")
                except Exception:
                    u = None
                if u:
                    urls.add(u)
        fetched, failed = schemas.fetch(sorted(urls))
        print(f"{len(urls)} declared schema(s); downloaded {len(fetched)} file(s) into {schemas.CACHE}")
        for x in failed:
            print(f"failed: {x}")
        return 1 if failed else 0
    elif c == "synth":
        return synth_cmd(args)
    elif c == "bind":
        return bind_cmd(args)
    elif c == "start":
        from . import start as SR, status as ST
        if args.sub == "context":
            from . import asks as AS
            print("\n".join(AS.context(args.root)))
            return 0
        if args.sub in ("brief", "model"):              # v1.13.1
            from . import briefmodel as BM
            try:
                if args.sub == "brief":
                    BM.save_brief(args.root, args.text)
                    print("Saved your brief in the Reference folder: I'll take what the report is for from it.")
                else:
                    BM.make(args.root, args.table, args.measure, args.relate, not args.no_date_table, args.name)
                    print("next: I'll pick the starter layout that fits and show you the plan picture")
            except BM.BriefError as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "request":
            from . import request as RQ
            try:
                RQ.handle(args.root, " ".join(args.text))
            except RQ.RequestError as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            return 0
        if args.sub == "route":
            from . import projects as PJ, updates as UP, references as RF, request as RQ, dataclass_ as DC_
            pk = (DC_.read_project(args.root).get("pack") or {}).get("path")
            why_pk = RQ.needs_reregister(pk) if pk and pathlib.Path(pk, "pack.json").exists() else None
            if why_pk:                                    # v1.13.2: said in the first reply, with its one window
                print(f"The model pack this report uses needs registering again after the update ({why_pk}). I'll "
                      "open one approval window (Share the model pack); nothing else changes.")
            for ln in RF.prepare(args.root)["lines"]:    # v1.13.2: cleaned, never refused; the request carries on
                print(ln)
            r = PJ.detect_route(args.root)
            PJ.record_route(args.root, r)
            print(r["line"])
            if r["empty"]:
                print("QUESTION: What's this report for? (one sentence is plenty)")
            v, line = UP.check()
            if v:
                print(line)
            return 0
        if args.sub == "detect":
            d = SR.detect(args.root)
            for ln in SR.say(d):
                print(ln)
            ST.update(args.root, done=None, path=d["path"], **({"reportType": d["reportType"]}
                                                               if d["reportType"] else {}))
        elif args.sub == "inputs":
            SR.open_inputs(args.root)
            print("Put a copy of your wireframe, screenshots, requirements or an existing report in the Reference "
                  "folder of this project, then say done.")
        elif args.sub == "check":
            for ln in SR.check(args.root):
                print(ln)
        else:
            fs = SR.write_starters(args.root, args.kpi, args.date, args.category, args.title, args.detail)
            print(f"{len(fs)} starter layouts: " + ", ".join(SR.STARTER_NAMES.get(f.name.split('.')[0], f.stem)
                                                              for f in fs) + ".")
            print("next: I'll show the one that fits best as the plan picture; the others go in its Key choices "
                  "(\"Layout: ... | other; other\")")
    elif c == "plan":
        from . import plan as PL
        try:
            if args.sub == "show":
                purposes = dict(x.split("=", 1) for x in args.purpose if "=" in x)
                notes = []
                pngs, text, h = PL.show(args.root, args.layout, purposes, args.assume, notes=notes, key=args.key or None, key_measure=args.key_measure)
                print(text.rstrip())
                print(f"drew {len(pngs)} page picture(s)")
                for n in notes:
                    print(n)
                print("next: I'll show you the picture; say OK, or what to change")
            elif args.sub == "picture":
                notes = []
                pngs = PL.picture(args.layout, args.out, notes=notes)
                print(f"drew {len(pngs)} page picture(s)")
                for n in notes:
                    print(n)
            elif args.sub == "compare":
                code, lines = PL.compare(args.root, not args.no_desktop, args.assume_saved)
                for ln in lines:
                    print(ln)
                return 0 if code in (0, 1) else 3
            elif args.sub == "check":
                if PL.changed_since_approval(args.root, args.layout):
                    ch = PL.changes_since_approval(args.root, args.layout)
                    print("What you approved changed after your OK: " + "; ".join(ch) + ".")
                    print("next: I'll show you the plan picture again before building")
                    return 1
                print("The plan is the one you approved (my own fixes and polish since then don't change it).")
            elif args.sub == "open":
                files = args.files or sorted((pathlib.Path(args.root) / PL.PLAN_DIR).glob("page-*.png"))
                if not files:
                    print("pbik: there are no pictures to open yet", file=sys.stderr)
                    return 2
                how = PL.open_beside(files)
                print(f"Opened {len(files)} picture(s) " + ("beside the chat." if how == "vscode" else
                                                             "in the picture viewer."))
            else:
                PL.approve(args.root, args.layout)
                from . import status as ST, versioning as VS_
                try:
                    VS_.save(args.root, "after you approved the plan")      # v1.13.1: every approval
                except Exception:                                          # noqa: BLE001  a save never stops it
                    pass
                nxt = ST.read(args.root).get("next")
                print("Plan approved.")
                print(f"next: {ST.PLAIN.get(nxt, nxt)}")
        except PL.PlanError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "wireframe":
        from . import wirelayout as WL, wireread as WR
        return WL.command(args) if args.sub == "layout" else WR.command(args)
    elif c == "layout" and args.sub == "panels":
        from . import panelstyle as PS
        try:
            for line in PS.run(args.root, args.spec, args.layout, render_png=not args.no_png):
                print(line)
        except PS.PanelError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
        print("next: I'll run the polish and show you the plan picture")
    elif c == "layout" and args.sub == "polish":
        from . import polish as PO
        said, why_not = PO.run(args.root, args.layout)
        print(f"polish: {len(said)} change(s)" + (": " + "; ".join(said) if said else ""))
        for x in why_not:
            print(f"note: {x}")
        print("next: I'll show you the plan picture with these in it")
    elif c == "layout":
        from . import fromreport as FR
        from .synth import write_json
        try:
            from .synth import read_json as _rj, specs as _sp
            layout, findings, left_out = FR.from_report(args.report, contract=_rj(_sp(".") / "contract.json"))
        except FR.FromReportError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
        write_json(pathlib.Path(args.out), layout)
        print(f"read the report: {len(layout['pages'])} page(s), {len(layout['visuals'])} visual(s)"
              + (f"; left out {len(left_out)}: " + "; ".join(left_out) if left_out else ""))
        for vid, feat, native, _ in findings:
            print(f"note {vid}: {feat}: {native}")
        for q_ in layout.get("questions") or []:       # v1.13.9: filter values that may be names are asked for
            print(f"QUESTION: {q_}")
        if layout.get("reportMeasures"):
            print(f"kept {len(layout['reportMeasures'])} report-level measure(s): the made-up model check follows them")
        print("next: I'll turn it into a plan and show it to you as a picture")
    elif c == "score":
        from . import score as SC, status as ST, history as HI, steps as STP
        if args.hand_minutes is not None and not args.report:
            HI.set_hand_minutes(args.hand_minutes)
            print(f"Thanks: {args.hand_minutes:g} minute(s) of hand polish recorded.")
            return 0
        report = args.report or next((str(x) for x in pathlib.Path(args.root).glob("*.Report")), None)
        from . import reviewloop as RL_
        from .synth import read_json as rj_
        was_ = rj_(pathlib.Path(args.root) / RL_.STATE) or {}
        if not args.layout and was_.get("report") == pathlib.Path(str(report)).name:
            args.layout = was_.get("layout")           # v1.13.23 (B3): the layout that was built
        args.layout = args.layout or "design/specs/layout.json"
        lf = pathlib.Path(args.root) / args.layout
        if not report or not lf.exists():
            print("pbik: there is no built report or layout to score yet", file=sys.stderr)
            return 2
        import json as _j
        wire_ = rj_(pathlib.Path(args.root) / RL_.REVIEW / "fidelity.json") if was_.get("layout") == args.layout else None
        res = SC.compute(report, _j.loads(lf.read_text(encoding="utf-8")), SC.parse_items(args.item), layout_path=lf, wire=wire_)
        st = ST.read(args.root)
        SC.write_review(args.root, res, st.get("mode"), layout=args.layout)
        print(f"Scored the layout {args.layout}.")
        for ln in SC.say(res):
            print(ln)
        t_ = SC.total(res)
        ST.update(args.root, score=t_)
        if args.final:
            ST.mark(args.root, "polish", "result")
            mins = round(sum((e - s).total_seconds() for _, s, e, _ in STP.windows(args.root)) / 60, 1)
            HI.record(st.get("mode", "guided"), st.get("reportType") or st.get("path"), t_,
                      len(STP.interactions(args.root)), mins, args.hand_minutes)
    elif c == "mode":
        from . import status as ST, history as HI
        st = ST.read(args.root)
        if args.value:
            ST.update(args.root, mode=args.value)
            print(f"Build option: {ST.MODE_WORDS[args.value]}.")
        else:
            rt = args.report_type or st.get("reportType") or st.get("path")
            team = HI.team_default(args.root)
            m, why = HI.default_mode(rt, team)
            if st.get("mode"):
                print(f"Build option: {ST.MODE_WORDS[st['mode']]} (chosen for this project).")
                print(f"next: no question: you chose {ST.MODE_WORDS[st['mode']]} for this project")
            else:                        # once per project; another project's choice is only a suggestion (fix 9)
                ST.update(args.root, mode=m)            # v1.13.1: recorded, never asked before the plan picture
                print(f"Build option: {ST.MODE_WORDS[m]} ({why}).")
                print("next: no question: the plan says which build option, and 'switch to guided' or 'finish the "
                      "rest quickly' changes it any time")
            tip = HI.suggestion(rt)
            if tip:
                print(tip)
    elif c == "status":
        from . import status as ST
        fields = dict(mode=args.mode, path=args.path_taken, reportType=args.report_type, pack=args.pack,
                      dataClass=args.data_class, planHash=args.plan_hash, score=args.score)
        if args.done or any(v is not None for v in fields.values()):
            try:
                ST.update(args.root, done=args.done, **fields)
            except ValueError as e:
                print(f"pbik: {e}", file=sys.stderr)
                return 2
        if args.json:
            import json as _j
            print(_j.dumps(ST.read(args.root), indent=1, ensure_ascii=False))
        else:
            ST.show(args.root)
    elif c == "open":
        folder = pathlib.Path(args.root).resolve()       # never File Explorer (v1.7 live walkthrough fix 14)
        print(f"Your project is the folder {folder.name}; its Model and Reference folders are inside it.")
    elif c == "step":
        from . import steps as STP
        if args.event == "note":
            if not args.interaction:
                print("pbik: step note needs --interaction", file=sys.stderr)
                return 2
            STP.interaction(args.root, args.step)
            print(f"interactions so far: {len(STP.interactions(args.root))}")
        else:
            STP.mark(args.root, args.event, args.step, args.outcome)
            print(f"step {args.step}: {args.event}")
    elif c == "gate":
        from . import gates as GT, synth as S2, dataclass_ as DC2
        try:
            if args.sub == "prepare":
                d = GT.prepare(args.gate, args.root, args.report, args.pack, args.from_, args.workspace, args.model,
                               args.mid, args.to_class, args.to, note=args.note,
                               use_approved=getattr(args, "use_approved", False))
                print(d["summary"])
                print(GT.next_line(d))
            elif args.sub == "run":
                return 0 if GT.run(args.gate, args.root) == "approved" else 1
            elif args.sub == "open":
                d = GT.open_window(args.gate, args.root)
                print(GT.opened_line(d))
                print("next: I'll wait for your answer")
            elif args.sub == "wait":
                r = GT.wait(args.gate, args.root, timeout=args.minutes * 60,
                            out=lambda x: print(x, flush=True))
                if r["result"] == "approved":
                    print(f"Approved by {r.get('by')}. {r.get('said', '')}".strip())
                elif r["result"] == "declined":
                    print("Not approved: nothing changed."
                          + (f" ({r['why']})" if r.get("why", "no") != "no" else ""))
                elif r["result"] == "failed":
                    print(f"error: it didn't work: {r.get('why')}")
                    print("next: I'll tell you what failed and what to do; nothing is left half-done")
                else:
                    print("No answer in the approval window yet.")
                return 0 if r["result"] == "approved" else 1
            else:
                from .synth import write_json
                write_json(pathlib.Path(args.root) / ".vscode" / "tasks.json", GT.tasks_json())
                print("wrote .vscode/tasks.json")
        except (GT.GateError, S2.ContractError, DC2.Refused) as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "cards":
        from . import cardstyles as CS
        for ln in CS.lines_list():
            print(ln)
        return 0
    elif c == "machine":
        from . import versions as V_, preview as PV, layers as LY_
        try:
            if args.sub == "set":
                v = V_.set_machine(args.key, args.value)
                print(f"this machine: {args.key} {('on' if v else 'off') if isinstance(v, bool) else v}")
                return 0
            if args.sub == "move":
                moved = LY_.move_person_settings()
                print(f"moved into {LY_.local_file().name}: {', '.join(moved)}" if moved else
                      f"nothing to move: {LY_.local_file().name} already holds this machine's settings")
                return 0
        except ValueError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
        ms = V_.machine_settings()
        src = LY_.local_settings(with_source=True)[1]
        t = V_.target_for(".")[0]
        print(f"targetDesktop        {ms['targetDesktop']}  (this project's target: {t.desktop}, set by {t.source})")
        print(f"allowPreviewVisuals  {'on' if ms['allowPreviewVisuals'] else 'off'}")
        for ln in PV.lines(".", t):
            print(ln)
        print(f"harnessBrowser       {LY_.harness_browser()}")
        print(f"layer                {LY_.active() or 'none (the core alone)'}")
        print(f"file                 {V_.machine_file()}"
              + ("" if all(s != "per-person settings" for s in src.values()) else
                 f" (some still from {LY_.person_file()}: pbik machine move)"))
        return 0
    elif c == "layer":
        from . import layers as LY_
        try:
            if args.sub == "list":
                act = LY_.active()
                for n in LY_.available():
                    print(f"{'*' if n == act else ' '} {n}")
                if not LY_.available():
                    print("no layers in layers/")
                if act and act not in LY_.available():
                    print(f"active layer {act!r} has no folder in layers/")
                return 0
            if args.sub == "show":
                for ln in LY_.describe():
                    print(ln)
                return 0
            if args.sub == "use":
                LY_.use(args.name, example_on_purpose=args.example, out=None)
                on = LY_.active()
                if on:                               # v1.13.1: what changes, in plain words
                    desc = (LY_._read(LY_.layers_dir() / on / "layer.json") or {}).get("title") or on
                    said = LY_.plain_summary(on)
                    print(f"The {desc} layer is on" + (": " + "; ".join(said) + "." if said else "."))
                else:
                    print("No company layer is on: the kit runs on its own.")
                try:                                 # the guides in the reports folder follow at once (not at setup)
                    from . import guides as GU, setup as SU_
                    if SU_.reports_folder() and SU_.reports_folder().is_dir():
                        for g in ("setup", "build"):
                            GU.write(g)
                        print("The guides in your reports folder are updated to match.")
                except Exception:                    # noqa: BLE001  guides never stop a layer switch
                    pass
                return 0
            if args.sub == "sync":
                LY_.sync()
                return 0
            if args.sub == "check":
                name = args.name or LY_.active()
                if not name:
                    print("no active layer to check (pbik layer check <name>)")
                    return 0
                probs = LY_.check(name)
                for p_ in probs:
                    print(f"problem: {p_}")
                print(f"layer {name}: " + ("fine" if not probs else f"{len(probs)} problem(s)"))
                return 1 if probs else 0
            if args.sub == "new":
                d = LY_.new(args.name, description=args.description)
                print(f"made layers/{d.name}/ with every plug-in folder; make it active with pbik layer use {d.name}")
                return 0
        except LY_.LayerError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c in ("continue", "diagnose", "went-wrong", "problem-report", "log", "health", "fix"):
        from . import selfhelp as SH
        if c == "continue":
            from . import projectsetup as PS_, projects as PJ_
            root_ = args.root
            if PS_.kind(pathlib.Path(root_).resolve()) == "master":       # v1.13.1: never a progress file in the kit
                ps_ = PJ_.listing(root_)
                if not ps_:
                    print("There's no report project yet. Say 'new project <name>' to start one.")
                    return 0
                root_ = ps_[0]
                others_ = [p.name for p in ps_[1:]]
                print("\n".join(SH.continue_lines(root_)))
                if others_:
                    print("Your other projects: " + ", ".join(others_) + " (say 'continue <name>' for one of them).")
                return 0
            print("\n".join(SH.continue_lines(root_)))
        elif c == "went-wrong":
            print("\n".join(SH.went_wrong(args.root)))
        elif c == "problem-report":
            f = SH.problem_report(args.root)
            print(f"The problem report is ready: {f.name}, {SH.report_place(f)} "
                  "(no data, names or paths in it). Send it to the person who looks after the kit.")
        elif c == "log":
            for r in SH.read_log(args.root, args.last):
                print(f"{r['when']}  {r['command']:<22} {'ok' if not r['exit'] else 'failed: ' + r.get('problem', '')}")
        elif c == "health":
            rows = SH.health(args.root, args.report)
            for ok, item, line in rows:
                print(f"{'[green] ' if ok else '[yellow]'} {item}: {line}")
            return 0 if all(r[0] for r in rows) else 1
        elif c == "fix":
            return SH.fix(args.root, args.what)
        else:
            area, lines, fix_ = SH.diagnose(args.root)
            print("\n".join(lines))
            if fix_:
                print(f"next: I'll run the {fix_} fix and check it again")
        return 0
    elif c == "versions":
        from . import versioning as VS
        try:
            if args.sub == "back":
                said_ = VS.back(args.root, args.which)
                print(f"Done: {said_}. " + ("Reopen the report in Desktop to see it." if VS.has_report(args.root) else
                                             "There was no report yet at that time; your plan is kept."))
            elif args.sub == "undo-build":
                said_ = VS.undo_build(args.root)
                print(f"Done: {said_}. " + ("Reopen the report in Desktop to see it." if VS.has_report(args.root) else
                                             "That was the first build, so there's no report now; your plan is "
                                             "kept, and 'build' makes it again."))
            elif args.sub == "save":
                ok, _ = VS.save(args.root, args.why)
                print("Saved a version." if ok else "Nothing new to save.")
            else:
                print("\n".join(VS.lines(args.root)))
            return 0
        except VS.VersionError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "update":
        from . import updates as UP
        if args.sub == "check":
            print(UP.check()[1])
            return 0
        return UP.apply(to=args.to)
    elif c == "guide":
        from . import guides as GU
        f = GU.write(args.which)
        print(f"The {args.which} guide is ready: {f.name}, in the Guides folder of your reports folder.")
        return 0
    elif c == "live":
        from . import knownnumber as KN
        try:
            if args.sub == "known-visuals":          # v1.13.22
                if args.list or not args.values:
                    from . import synthreport as RP
                    lay = json.loads((pathlib.Path(args.root) / "design" / "specs" / "layout.json")
                                     .read_text(encoding="utf-8"))
                    for k in KN.key_visuals(lay, report_measures=RP.gather(args.root, lay)):
                        print(k["ask"])
                    return 0
                vals = dict(x.split("=", 1) for x in args.values if "=" in x)
                for ln in KN.check_visuals(args.root, vals, port=args.port):
                    print(ln)
                return 0
            print(KN.check(args.root, args.value, args.measure, args.port))
            return 0
        except KN.KnownError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "ask":
        from . import asks as AS
        try:
            if args.sub == "put":
                if len(args.q) != len(args.default):
                    raise AS.AskError("every question needs a default")
                for ln in AS.ask(args.root, list(zip(args.q, args.default))):
                    print(ln)
            elif args.sub == "answer":
                AS.answer(args.root, args.n, args.text)
                print("Got it.")
            else:
                took = AS.best(args.root)
                print(f"Using my best judgement: {len(took)} answer(s) taken from the defaults." if took else
                      "No open questions.")
            return 0
        except AS.AskError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "notes":
        from . import asks as AS
        offer = AS.correction(args.root, args.text, args.model)
        print(offer or "Noted.")
        return 0
    elif c == "projects":
        from . import projects as PJ
        try:
            if args.sub == "new":
                PJ.new(args.name, args.cls)
                return 0
            if args.sub == "list":
                ps = PJ.listing()
                print("\n".join(p.name for p in ps) if ps else "no projects yet: say 'new project <name>'")
                return 0
            lines = PJ.scan_lines(args.folder)
            print("\n".join(lines) if lines else "The Reference folder is safe: no data in it.")
            return 1 if lines else 0
        except Exception as e:                      # noqa: BLE001  plain words for every refusal
            from . import projectinit as PI
            if isinstance(e, (PJ.ProjectError, PI.InitError)):
                print(f"pbik: {e}", file=sys.stderr)
                return 2
            raise
    elif c == "setup":
        from . import setup as SU
        upd = None
        if not args.no_update_check:
            from . import updates as UP
            upd = UP.update_item()
        code, _items, _q = SU.run(check_only=args.check_only, reports=args.reports_folder, offline=args.offline,
                                  desktop=not args.no_desktop, build=not args.no_build_test, update=upd)
        return code
    elif c == "core":
        from . import core as CO
        try:
            if args.sub == "verify":
                return CO.verify()
            if args.sub == "release":
                CO.release(out_dir=args.out)
                return 0
            if args.sub == "import":
                return CO.import_release(args.release, root=args.into, dry_run=args.dry_run,
                                         allow_older=args.allow_older, first=args.first, tests=not args.no_tests,
                                         expect=args.expect)
            if args.sub == "source":
                CO.mark_source()
                print("this folder is now where the core is made (pbik core release runs here)")
                return 0
        except CO.CoreError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    elif c == "desktop" and args.sub in ("observe", "basetheme"):
        from . import basetheme as BT, versions
        try:
            if args.sub == "observe":
                e = BT.observe(args.report, args.desktop, args.released)
                print(f"recorded Desktop {e['desktop']} ({e['released']}): base theme {e['baseTheme']}, schemas "
                      + ", ".join(f"{k} {v}" for k, v in sorted(e["schemas"].items())))
                return 0
            t = versions.target_for(args.root)[0]
            bad = BT.check_reports(args.root, t)
            for folder, msg in bad:
                print(f"{folder.name}: {msg}")
            if not bad:
                print(f"ok: every report's base theme fits target Desktop {t.desktop}")
            return 1 if bad else 0
        except (BT.BaseThemeError, ValueError) as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 2
    if c == "desktop" and getattr(args, "pid", None) and args.sub != "port":
        import os
        os.environ["PBIK_DESKTOP_PID"] = str(args.pid)
    if c == "desktop" and args.sub == "port":
        from . import slicerfit as SF
        try:
            print(SF.require_port(None, pid=args.pid))
            return 0
        except RuntimeError as e:
            print(f"pbik: {e}", file=sys.stderr)
            return 3
    elif c == "desktop":
        from . import desktop as D
        if args.sub == "state":
            D.state(args.bridge, args.fail_if_dirty)
        elif args.sub == "reload":
            D.reload(args.bridge, args.force, report=args.report, root=args.root)
        elif args.sub == "close":
            why = D.close(args.root, args.report, args.bridge)
            if why:
                print(why if DG.is_stop(why) else f"I left Desktop open: {why}. Save your work there if you need it, close it, then type continue.")
                return 4
            print("Closed Desktop (it had no unsaved changes).")
            print("next: I'll open the report again")
        elif args.sub == "open":
            pbip = next(pathlib.Path(args.root).glob("*.pbip"), None)
            if not pbip:
                print("pbik: there is no report in this project yet", file=sys.stderr)
                return 2
            was_open = bool(D.desktop_pids())
            code, lines = D.open_report(args.root, pbip, bridge=args.bridge, wait=not args.no_wait, warn=False)
            if code == 0 and not args.no_wait and not was_open:
                from .synth import read_json as rj_
                if (rj_(D.record_file(args.root)) or {}).get("opensClean"):   # v1.13.23: it stays clean for the person
                    if D.needs_numbers(pbip):
                        lines.append("The numbers are right, though Desktop shows a bar asking for a refresh. Click Refresh and "
                                     "save once, and it's gone for good.")
                else:                          # it marks itself unsaved anyway: then with its numbers worked out
                    said = D.calculate(args.root, pbip)
                    if said:
                        lines.append(said)
                        D.own_calculation(args.root, next(pathlib.Path(args.root).glob("*.Report"), None), args.bridge)
            for ln in lines:
                print(ln)
            return code
        else:
            D.screenshot(args.page, args.out, args.report, args.region, args.scale, args.bridge)
    return 0


def review_cmd(args):
    """v1.13.23: the last build's loop again (after Desktop was closed: "continue")."""
    from . import desktop as D, reviewloop as RL
    from .build import build
    from .synth import read_json
    root = pathlib.Path(args.root)
    was = read_json(root / RL.STATE) or {}
    rep = args.report or (root / was["report"] if was.get("report") else next(iter(sorted(root.glob("*.Report"))), None))
    lay = args.layout or was.get("layout") or "design/specs/layout.json"
    if not rep or not (root / lay).is_file():
        print("pbik: there is no built report to check yet", file=sys.stderr)
        return 2

    def again():
        import contextlib as cl, io
        with cl.redirect_stdout(io.StringIO()), DG.whole(rep):
            build(str(rep), str(root / lay), quiet=True, root=root)
        D.mark_built(root, rep)
    said = RL.wait_for_person(root, rep, root / lay, None)   # the gate, before anything is read, shown or written
    if said:
        for x in RL.stopped("Desktop has unsaved changes; nothing was changed") + [said]:
            print(x)
        return 4
    if was.get("notRun") and not args.report:
        print("The last build stopped before it changed anything: run it again first.")
        return 2
    over = D.saved_over(root, rep)
    if over:
        print(over)
    with DG.whole(rep):
        back = RL.recover(root)                          # a fix left by a build that was stopped from outside
        for x in back:
            print(x)
        if back:
            again()
    r = RL.run(root, rep, root / lay, again, out=print)
    for x in r["lines"]:
        print(x)
    return 4 if r["stop"] else 0


def udf_cmd(args):
    from . import udf as U
    try:
        by = U.load(args.root)
        if args.sub == "list":
            for ln in U.lines_list(by, args.role, args.all):
                print(ln)
            return 0
        if args.sub == "show":
            for ln in U.lines_show(by, args.name):
                print(ln)
            return 0
        if args.sub == "check":
            names = U.closure(by, args.names) if args.names else list(by)
            tables = U.model_tables(args.root, args.model)
            dt = U.date_table(args.root, args.model)
            probs = U.check(by, names, tables, dt)
            if dt and dt != U.LIB_DATE and any(r["table"] == U.LIB_DATE for n in names
                                                for r in by[n].get("requires", [])):
                print(f"note            'Date' is mapped to the model's own date table, {dt}")
            for p in probs:
                print(f"error           {p}")
            for d in U.drift(args.root):
                print(f"warning         {d}")
            print(f"{len(names)} function(s) checked" + ("" if tables is not None else
                  " (no contract or model, so the tables they read weren't checked)") + ": "
                  + ("OK" if not probs else f"{len(probs)} problem(s)"))
            return 1 if probs else 0
        if args.sub == "render":
            text = U.render(by, args.names, U.load_tokens(args.root), args.format, args.rename,
                            date_table=U.date_table(args.root))
            if args.out:
                pathlib.Path(args.out).write_text(text, encoding="utf-8")
                print(f"rendered {len(U.closure(by, args.names) if args.names else by)} function(s)")
            else:
                sys.stdout.write(text)
            return 0
        if args.sub == "install":
            folder, names = U.install(args.root, args.names, args.model, args.own_model)
            where = "the synthetic model" if args.model == "synthetic" else "your model"
            if folder is None:
                print(f"{len(names)} function(s) recorded for the synthetic model; they go in when it is made")
            else:
                print(f"{len(names)} function(s) added to {where} (compatibility level {U.MIN_LEVEL}): "
                      + ", ".join(names))
            return 0
        if args.sub == "inline":
            expr = args.expression
            if not expr:
                k = U.find(by, args.function or "")
                if not k or not by[k].get("example"):
                    print("pbik: give a DAX expression with a call, or a function that has an example", file=sys.stderr)
                    return 2
                expr = by[k]["example"]
            text = U.inline(expr, by, U.load_tokens(args.root), date_table=U.date_table(args.root))
            probs = U.inline_problems(text, by)
            for p in probs:
                print(f"error           {p}")
            note, over = U.size_note(text)
            if args.out:
                pathlib.Path(args.out).write_text(text, encoding="utf-8")
            else:
                print(text)
            print(f"warning         {note}" if over else f"{note}; no function needed in the model")
            return 1 if probs else 0
        facts, probs = U.desktop_check(args.root, args.version, args.model)
        for f in facts:
            print(f)
        for p in probs:
            print(f"error           {p}")
        return 1 if probs else 0
    except U.UdfError as e:
        print(f"pbik: {e}", file=sys.stderr)
        return 2


def bind_cmd(args):
    from . import bind as BD, dataclass_ as DC, synth as S
    try:
        if args.sub == "production-check":           # v1.13.22
            rep = args.report or BD.default_report(args.root)
            if not rep:
                print("pbik: there is no built report to check yet", file=sys.stderr)
                return 2
            if args.from_:
                BD.remember_production(args.root, args.from_)
            pc = BD.production_check(rep, args.root)
            if args.list:
                for r in BD.references(rep, args.root):
                    print(f"  {r['kind']}: " + (f"{r['table']}[{r['name']}]" if r["table"] and r["name"] else
                                                 f"[{r['name']}]" if r["name"] else str(r["table"]))
                          + (f" ({r['type']})" if r.get("type") else ""))
            if pc["ok"]:
                print(f"All {pc['checked']} reference(s) the report uses are in the production model with the same "
                      f"name and type (checked against {pc['source']}).")
                return 0
            print(BD.production_problem(pc)[0].upper() + BD.production_problem(pc)[1:])
            for x in pc["missing"] + pc["differ"]:
                print(f"  {x}")
            return 1
        if args.sub == "picker":
            from . import picker as PKR
            if args.scan:
                try:
                    ws, model, mid, _ = PKR.picked(args.root)
                except PKR.PickError as e:
                    print(f"pbik: {e}", file=sys.stderr)
                    return 2
                print(f"You picked {model} in workspace {ws}.")
                print("next: I'll get the switch ready, then open the approval window Connect to the live model")
            else:
                PKR.prepare(args.root)
                print("In Power BI Desktop: File > New, Get data > Power BI semantic models, pick the model, then "
                      "File > Save as, type Power BI project (.pbip), into the Live pick folder inside your Reference "
                      "folder, and close it. Then say saved.")
            return 0
        if args.sub == "check":
            r = BD.check(args.report, args.root)
            for x in r.notes:
                print(f"note            {x}")
            for x in r.stale:
                print(f"stale reference {x}")
            for x in r.errors:
                print(f"error           {x}")
            print(f"{len(r.errors)} error(s), {len(r.stale)} stale reference(s), {len(r.notes)} note(s)")
            return 0 if r.ok() else 1
        if args.sub == "prepare":
            query = None
            if args.port:
                query = BD.port_query(args.report, args.port)
            BD.prepare(args.report, args.root, query)
            return 0
        if args.sub == "live":
            BD.live(args.report, args.by, args.workspace, args.model, args.id, args.from_, args.root)
            return 0
        if args.sub == "local":
            proj = pathlib.Path(args.root or pathlib.Path(args.report).resolve().parent)
            if DC.live_locked(proj):              # v1.13.2: only a person lifts the lock (window, or own terminal)
                DC.confirm("Switch the report back to the made-up model?", "LOCAL")
            BD.local(args.report, args.root, restore_backup=args.restore_backup)
            return 0
        if args.op == "draft":
            m = BD.map_draft(args.report, args.root)
            print(f"bind-map.json drafted: {len(m['tables'])} table(s), {len(m['fields'])} field(s), "
                  f"{len(m['unmatched'])} unmatched. Review it; a person runs `pbik bind map approve --by <name>`")
            return 1 if m["unmatched"] else 0
        BD.map_approve(args.report, args.by, args.root)
        print("bind-map.json approved.")
        return 0
    except (BD.BindError, S.ContractError, DC.Refused) as e:
        print(f"pbik: {e}", file=sys.stderr)
        return 2


def synth_one_run(args):
    """v1.13.15: the one-run commands."""
    from . import synth as S, synthstop as ST
    if args.sub == "run":
        from . import synthrun as SR
        from .newreport import bad_name
        if bad_name(args.name):
            print(f"pbik: {bad_name(args.name)}", file=sys.stderr)
            return 2
        res = SR.run(args.source, args.root, args.name, args.layout, collect_all=args.collect_all,
                     open_desktop=not args.no_open)
        for x in res["lines"]:
            print(x)
        for x in [] if DG.is_stop((res["lines"] or [""])[-1]) else res.get("stopLines") or []:   # the person's turn: nothing after it
            if x.strip():
                print(x)
        if args.collect_all and not res["problems"]:
            return SR.DIAGNOSTIC_EXIT                  # v1.13.16: diagnostic clean, never "ok"
        return 0 if res["ok"] else 4 if DG.is_stop((res["lines"] or [""])[-1]) else 1
    if args.sub == "precheck":
        c = S.build_contract(args.source, args.root)
        res = ST.precheck(c)
        for x in ST.precheck_lines(res):
            print(x)
        return 0 if res["ok"] else 1
    if args.sub == "stop-report":
        for x in ST.read(args.root):
            print(x)
        return 0
    if args.sub == "shapes":
        from . import synthshapes as SS
        res = SS.run(args.cases, args.seed, args.depth)
        for x in SS.lines(res):
            print(x)
        return 1 if res["under"] else 0
    if args.sub == "twin":
        from . import synthtwin as TW
        c = S.build_contract(args.source, args.root)
        text, _ = TW.twin_of(c, args.source)
        leaks = TW.verify(c, text, args.source)
        if leaks:
            print("The twin still holds originals (" + ", ".join(f"{n} {k}" for k, n in leaks.items())
                  + "), so it wasn't written.")
            return 1
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
        print(f"Wrote the twin: {len(c['tables'])} table(s), {len(c['relationships'])} relationship(s); no original "
              "name or literal in it.")
        return 0
    from . import synthpieces as PC
    res = PC.run(args.source, args.root)
    for x in PC.lines(res):
        print(x)
    return 0 if not res["failed"] else 1


RETIRED_SYNTH = {   # v1.13.17: the older route's commands refuse; every made-up model comes from the one-run pipeline
    "make": "it was the older one-step route.",
    "generate": "it wrote the model outside the one-run pipeline.",
    "check": "it checked the measures on rows the one run doesn't make; the one run checks every measure in Desktop.",
}


def synth_cmd(args):
    from . import dataclass_ as DC, synth as S
    try:
        if args.sub == "props":                                  # v1.13.12: the property inventory
            from . import synthprops as P
            print("| Object | Property | Read | Copied | Compared | Why not |")
            print("| --- | --- | --- | --- | --- | --- |")
            for row in P.inventory():
                print("| " + " | ".join(row) + " |")
            return 0
        if args.sub in ("run", "precheck", "stop-report", "shapes", "twin", "pieces"):
            return synth_one_run(args)
        if args.sub == "contract":
            c, out = S.contract(args.source, args.root, args.out, library=not args.no_library, notes=print)
            print(f"{out}: {len(c['tables'])} table(s), {len(c['relationships'])} relationship(s), "
                  f"{len(c['flags'])} flag(s)")
            for f in c["flags"]:
                print(f"  {f['id']} {f['kind']:10} {f.get('table') or '(model)'}: {f['detail']}"
                      + (f" -> {f['resolution']} (rule {f.get('rule')})" if f.get("resolution") else ""))
            ch_, was_ = S.changes_since_approval(args.root, c)     # v1.13.9: why the approval no longer holds
            if was_ and ch_:
                print(f"The last approval no longer holds: {len(ch_)} change(s) since it was approved:")
                for x in ch_:
                    print(f"  {x}")
            elif was_:
                print("Same as the approved model: the approval still holds after a new approval click")
            return 0
        if args.sub == "resolve":
            for f in S.resolve(args.root, args.flag, args.resolution, args.why, args.every):
                print(f"{f['id']} -> {f['resolution']}")
            print("Approval cleared: a person runs `pbik synth approve --by <name>`")
            return 0
        if args.sub == "approve":
            S.approve(args.root, args.by)
            print("Contract approved.")
            return 0
        from . import synthgen as G
        if args.sub in RETIRED_SYNTH:                   # v1.13.17: one route for made-up models
            print(f"pbik synth {args.sub} is retired: {RETIRED_SYNTH[args.sub]} Make the made-up model with "
                  "`pbik synth run <model script> --layout design/specs/layout.json` (one run: build, checks, the "
                  "approval window, write, report, open, Desktop check); `pbik build` keeps it up to date with the "
                  "plan through the same pipeline.", file=sys.stderr)
            return 2
        if args.sub == "slice":
            g, missing = S.slice_(args.root, args.layout)
            print(f"generate.json slice: {len(g['slice'])} table(s), "
                  f"{sum(len(e['columns']) for e in g['slice'].values())} column(s), "
                  f"{sum(len(e['measures']) for e in g['slice'].values())} measure(s)")
            for x in missing:
                print(f"  not in the contract or plannedMeasures: {x}")
            return 1 if missing else 0
        if args.sub == "generate":
            said = []
            folder_ = G.generate(args.root, args.name, notes=said)
            print(f"wrote {folder_}")
            for x in said:
                print(x)
            errs_, _ = G.verify(args.root, folder_)    # v1.13.11: the mirror check after every write, loudly
            for x in errs_:
                print(f"error {x}")
            return 1 if errs_ else 0
        if args.sub == "check":
            from . import synthcheck as SC
            res = SC.run(args.root, args.layout, force=args.force)
            for x in res["lines"]:
                print(x)
            return 1 if res["blank"] or res["error"] else 0
        if args.sub == "make":
            from . import synthcheck as SC
            res = SC.make(args.root, args.layout, args.name, force=args.force)
            for x in res["lines"]:
                print(x)
            bad_ = (res.get("load") or {}).get("errors") or any(r.get("why") for r in res.get("selections") or [])
            return 1 if res["blank"] or res["error"] or res["unchecked"] or res["limits"] or bad_ else 0
        if args.sub == "after-write":                   # v1.13.9: steps run after every write of the made-up model
            gf_ = S.specs(args.root) / "generate.json"
            g_ = S.read_json(gf_) or {}
            if args.clear:
                g_.pop("afterWrite", None)
            for x in args.add or []:
                g_.setdefault("afterWrite", [])
                if x not in g_["afterWrite"]:
                    g_["afterWrite"].append(x)
            if args.clear or args.add:
                S.write_json(gf_, g_)
            steps_ = g_.get("afterWrite") or []
            print(f"{len(steps_)} step(s) after every write of the made-up model" + (": " + "; ".join(steps_)
                                                                                     if steps_ else ""))
            return 0
        if args.sub == "slice-check":
            from . import synthcheck as SC
            res = SC.slice_check(args.source, args.measures, args.wireframe)
            for x in res["lines"]:
                print(x)
            return 1 if any(r["status"] in ("blank", "error") for r in res["results"]) or res["missing"] else 0
        errs, notes = G.verify(args.root, args.model)
        for x in notes:
            print(f"note  {x}")
        for x in errs:
            print(f"error {x}")
        print(f"{len(errs)} error(s), {len(notes)} note(s)")
        return 1 if errs else 0
    except (S.ContractError, DC.Refused) as e:
        print(f"pbik: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
