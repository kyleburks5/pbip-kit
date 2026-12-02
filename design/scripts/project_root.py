"""Where a design or layout script writes (v1.13.4): always the project, never the kit, whatever folder it runs from.

    PBIK_PROJECT (set by `pbik script`)                  that folder
    run inside a project (the current folder or above)   that project: a linked project (.pbik/kit.json), a folder with
                                                          a *.pbip or design/specs/layout.json, or a kit copy that is
                                                          the project itself
    anywhere else                                        refused when run as a script ("run it from the project
                                                          folder"); imported by the kit's own tests, the kit folder

A linked project has no design/scripts of its own: before v1.13.4 a script run from one by its kit path wrote into
the kit.
"""
import os, pathlib, sys

KIT = pathlib.Path(__file__).resolve().parents[2]


def _is_project(d):
    return ((d / ".pbik" / "kit.json").exists() or (d / "design" / "specs" / "layout.json").exists()
            or any(d.glob("*.pbip")))


def find(cwd=None, env=None, argv0=None):
    env = os.environ if env is None else env
    if env.get("PBIK_PROJECT"):
        return pathlib.Path(env["PBIK_PROJECT"]).resolve()
    here = pathlib.Path(cwd or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if d == KIT:
            return KIT                   # inside this kit copy: the copy is the project (or the master kit's tests)
        if _is_project(d):
            return d
    a0 = pathlib.Path(argv0 if argv0 is not None else (sys.argv[0] if sys.argv and sys.argv[0] else "")).resolve()
    if a0.parent == pathlib.Path(__file__).resolve().parent and a0.name != "project_root.py":
        raise SystemExit(f"{a0.stem}: run it from the project's folder (or as `pbik script {a0.stem}`): it writes into "
                         "the project, never into the kit")
    return KIT


ROOT = find()
