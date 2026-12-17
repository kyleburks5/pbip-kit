"""v1.13.15: the one-command run. A whole model goes from its script to a report open in Desktop with no stops.

    pbik synth run <script> [--layout layout.json] [--name <Report>] [--collect-all] [--no-open]

Stages, in order: precheck (what the kit can do with the script), contract (the script read, every flag resolved by
the one rule per kind below), build (synthpipe: the ordered build, in memory), invariants (synthinvariants: all of
them, together), approval (the person-only window, unchanged; skipped when this contract is already approved),
write (the made-up model folder), mirror check (synthmirror), report (pbik build from the layout), bind map (every
name the report uses found), open (Desktop opens the report; the first open is timed), known-number check (in the
open Desktop: every table's rows, every key found, every measure's value, every slicer changes a number). One summary
at the end with the time of every stage.

v1.13.21: with a layout only the report's slice is made (synth.report_slice: the fields the layout shows and everything
they depend on); the contract keeps the whole model. Without one the whole model is made, and the run says so.

It stops with a stop report (synthstop.py) on the first thing it can't do and never works around anything. v1.13.21: a
stage that fails in any way, a "not found" that ends the program included, is a recorded stop with its stop report and
run log, never a silent end.
--collect-all runs every stage anyway (v1.13.19: every one, to the slicer checks), recording each problem. A table the
kit can't make or that failed is left empty and listed (v1.13.21: never a placeholder row); a column with no type gets
a text type, marked as a stand-in. It ends with one name-free list of every problem with counts by
kind, and says which stages ran and which were skipped, and why. It is diagnostic only: it is never approved (the
approval stage runs the window's own checks and approves nothing), its model and report are written apart
(.pbik/diagnostic/) with a mark saying so, and the Desktop window it opens on them is closed again after the checks.

The run log (design/reviews/synth-run-log.json) keeps each stage's time and result, and no names. The contract
records the kit and Desktop versions it was made with; a machine with other versions is warned about.
"""
import contextlib
import datetime as dt
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

from . import synth as S, synthpipe as SP, synthinvariants as IV, synthstop as ST, refusals as RF, synthdates as SD
from . import deskgate as DG, synthreport as RP

STATE = pathlib.Path(".pbik") / "synth-run.json"
LOG = pathlib.Path("design") / "reviews" / "synth-run-log.json"
DIAGNOSTIC = pathlib.Path(".pbik") / "diagnostic"
DIAG_MARK = "PBIK_Diagnostic"
FIRST_OPEN_LIMIT_S = 60
DIAGNOSTIC_CLEAN = "diagnostic clean (not usable, cannot be approved)"   # v1.13.16: never "ok"
DIAGNOSTIC_EXIT = 5
AUTO = {"m-code": "synthesize", "connection": "synthesize", "entity": "synthesize", "rls": "not reproduced",
        "enter-data": S.COPY_ROWS, "refresh-policy": "not copied"}
STAGES = ("precheck", "contract", "build", "invariants", "approval", "binding check", "write", "mirror check", "report",
          "bind map", "open", "known-number check", "review")


class RunStop(Exception):
    def __init__(self, stage, problems):
        super().__init__(stage)
        self.stage, self.problems = stage, problems


def versions():
    from . import __version__ as pbik_v
    kit = None
    try:
        kit = json.loads((pathlib.Path(__file__).resolve().parents[3] / "core-manifest.json").read_text(
            encoding="utf-8")).get("version")
    except (OSError, ValueError):
        pass
    try:
        from . import versions as V
        desk = V.detect_desktop()
    except Exception:                                    # noqa: BLE001  not on Windows, or no Desktop: said
        desk = None
    return {"kit": kit, "pbik": pbik_v, "desktop": desk}


def stamp_warning(c, now):
    old = c.get("stamp") or {}
    diff = [k for k in ("kit", "desktop") if old.get(k) and now.get(k) and old[k] != now[k]]
    if not diff:
        return None
    return ("This model's contract was made with " + ", ".join(f"{k} {old[k]}" for k in diff) + "; this machine has "
            + ", ".join(f"{k} {now[k]}" for k in diff) + ". The run goes on; if Desktop refuses something, run the "
            "after-update routine first.")


def state_file(root):
    return pathlib.Path(root) / STATE


def blocking(root, c):
    """The run's invariant violations for contract `c`, or None when no run was made from it (the gate and approve
    use the older load check then)."""
    st = S.read_json(state_file(root))
    hs = {S.content_hash(c), S.content_hash(SD.without_picks(c))}   # v1.13.18: before or after the window's picks
    if not st or not (hs & ({st.get("contractHash")} | set(st.get("answerHashes") or []))):
        return None
    return {"errors": list(st.get("violations") or []), "kinds": dict(st.get("violationKinds") or {}),
            "lines": list(st.get("windowLines") or []), "diagnostic": bool(st.get("diagnostic"))}


def _resolve_flags(root):
    c = S.read_json(S.specs(root) / "contract.json")
    kinds = sorted({f["kind"] for f in c["flags"] if not f.get("resolution")})
    for k in kinds:
        if k not in AUTO:
            raise RunStop("contract", [{"kind": "flag with no rule", "rule": "a flag kind the one-run rules don't "
                                        "cover needs a person's decision", "counts": {"flags": 1}}])
        S.resolve(root, k, AUTO[k], why="v1.13.15 one-run rule", every=True, out=lambda *a: None)
    return S.read_json(S.specs(root) / "contract.json")


LAYOUT_COPY = "synth-layout.json"


def inside_layout(root, layout):
    """v1.13.16 (review 1): the layout the run builds from, always inside the project. A layout from outside is copied
    into design/specs/ and the run works on the copy (the build may snap it to the grid); the original file and its
    folder are never written. Returns (path or None, the line saying so or None)."""
    if not layout:
        return None, None
    lp = pathlib.Path(layout).resolve()
    root = pathlib.Path(root).resolve()
    if not lp.is_file():
        raise SystemExit(f"layout not found: {layout}")
    try:
        lp.relative_to(root)
        return lp, None
    except ValueError:
        pass
    copy = S.specs(root) / LAYOUT_COPY
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(lp.read_bytes())
    return copy, ("The layout is outside the project: it was copied into the project (design/specs/"
                  f"{LAYOUT_COPY}) and the run works on the copy; the original is never changed.")


UNFINISHED = "stage didn't finish"


def unfinished(nm, e, said=""):
    """v1.13.21: a stage that crashed or ended the program, as a problem: the rule names no file or field (it goes in
    the stop report, which may go home); what it said goes in `where` (the names file, this computer only)."""
    how = "it ended the program" if isinstance(e, SystemExit) else type(e).__name__
    own = "" if isinstance(e, SystemExit) and not isinstance(e.code, str) else str(e)
    return {"kind": UNFINISHED, "rule": f"the {nm} stage didn't finish ({how})", "stage": nm, "counts": {},
            "where": " ".join(x for x in (own, " ".join(said.split())[-1000:]) if x)}


NEVER_COPIED = {"model", "reference", "data", ".git", ".pbik"}       # a project's top folders that may hold data
DESIGN_LEFT = {"reference", "reviews", "specs"}                      # design folders the report stage never reads


def copy_design(root, base, layout):
    """v1.13.21: the files of the project the report stage reads (its design folder: tokens, themes, templates,
    images; project.json; every file the layout names by a relative path), copied beside the diagnostic model. The old
    copy is cleared first, so it never hides a file the project no longer has. Never references, reviews or data."""
    root, base = pathlib.Path(root).resolve(), pathlib.Path(base).resolve()
    shutil.rmtree(base / "design", ignore_errors=True)
    for d in sorted((root / "design").glob("*")):
        if d.is_dir() and d.name.lower() not in DESIGN_LEFT:
            shutil.copytree(d, base / "design" / d.name, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("node_modules", ".git", "__pycache__"))
        elif d.is_file():
            (base / "design").mkdir(parents=True, exist_ok=True)
            shutil.copy2(d, base / "design" / d.name)
    named = [pathlib.Path("design") / "specs" / "project.json", pathlib.Path(".pbik") / "kit.json"]

    def walk(x):
        for v in x.values() if isinstance(x, dict) else x if isinstance(x, list) else ():
            if isinstance(v, (dict, list)):
                walk(v)
            elif isinstance(v, str) and 2 < len(v) < 260 and "." in v and "\n" not in v:
                named.append(pathlib.Path(v))
    walk(layout or {})
    for rel in named:
        try:
            src = (root / rel).resolve()
            inside = src.relative_to(root)
            if rel.is_absolute() or not src.is_file():
                continue
        except (OSError, ValueError):                    # not a path, or outside the project: the build says so
            continue
        if inside.parts[0].lower() in NEVER_COPIED and inside.as_posix() != ".pbik/kit.json":
            continue
        (base / inside).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, base / inside)


def default_approve(root, out):
    """The person-only window, unchanged: opened by the agent, answered by the person."""
    from . import gates as GT
    GT.prepare("synth-approve", root)
    GT.open_window("synth-approve", root)
    out("A window has opened: approve the made-up model.")
    doc = GT.wait("synth-approve", root, out=out)
    return doc.get("result") == "approved"


def run(source, root=".", name="Made Up", layout=None, collect_all=False, approve=None, open_desktop=True,
        today=None, engine=None, out=print, desktop=None, review_desk=None):
    """Returns the result dict: {"ok", "stages": [(stage, seconds, result)], "problems", "summary", ...}."""
    from .newreport import bad_name
    root, unsafe = pathlib.Path(root).resolve(), bad_name(name)
    if unsafe:                                           # v1.13.23 (A8): it names folders, so nothing is written first
        raise ValueError(unsafe)
    S.specs(root).mkdir(parents=True, exist_ok=True)
    res = {"ok": False, "stages": [], "problems": [], "diagnostic": collect_all, "lines": [], "warnings": [],
           "openSeconds": None, "noLayout": not layout}
    asked, layout, lay, c = layout, None, None, None
    now = versions()
    started = time.time()
    ctx = {}

    def stage(nm, fn):
        t0, err = time.time(), io.StringIO()
        try:
            with contextlib.redirect_stderr(err):        # what a stage says as it ends the program is kept (v1.13.21)
                r = fn()
            if err.getvalue():
                sys.stderr.write(err.getvalue())
            res["stages"].append((nm, round(time.time() - t0, 2), r if isinstance(r, str) else "done"))
            return r
        except RunStop as e:
            res["stages"].append((nm, round(time.time() - t0, 2), "stopped"))
            for p in e.problems:
                if isinstance(p, SP.Stop):
                    p.stage = nm
                elif isinstance(p, dict):
                    p.setdefault("stage", nm)
            res["problems"] += e.problems
            if not collect_all:
                raise
            return None
        except DG.Stop as e:                             # v1.13.23: unsaved changes in Desktop end the run, whatever the
            res["stages"].append((nm, round(time.time() - t0, 2), "stopped"))      # stage and the mode
            res["problems"].append({"kind": "unsaved changes in Desktop", "rule": e.said, "counts": {}, "stage": nm})
            ctx["told"] = e.said
            raise RunStop(nm, [])
        except SP.Stop as e:
            e.stage = nm
            res["stages"].append((nm, round(time.time() - t0, 2), "stopped"))
            res["problems"].append(e)
            if not collect_all:
                raise RunStop(nm, [e])
            return None
        except (Exception, SystemExit) as e:             # noqa: BLE001  v1.13.21: in both modes, recorded and said
            res["stages"].append((nm, round(time.time() - t0, 2), "stopped"))
            p = unfinished(nm, e, err.getvalue())
            res["problems"].append(p)
            if not collect_all:
                raise RunStop(nm, [p])
            return None

    def skip(nm, why):
        res["stages"].append((nm, 0.0, f"skipped: {why}"))

    def sliced(cc):
        """v1.13.21: the report's slice of a contract ({table: {columns, measures}}), or None for the whole model."""
        if lay is None:
            return None
        try:
            return S.report_slice(root, cc, lay)
        except S.ContractError:
            from . import synthload as SL
            if SL.sort_problems(cc):                     # a sort column that isn't there: the invariants list it
                return None
            raise

    diag = root / DIAGNOSTIC

    try:
        # ---------------------------------------------------------------- a person's unsaved edits (v1.13.23): before
        from . import reviewloop as RL0                  # anything is written, so they and the files stay together
        there = (diag if collect_all else root) / f"{name}.Report"
        said = DG.why_not(there) if collect_all else RL0.wait_for_person(root, there, asked, "synth run")
        if said:
            res["lines"].append(said)
            res["problems"].append({"kind": "unsaved changes in Desktop", "rule": said, "counts": {}, "stage": "start"})
            raise RunStop("start", [])
        from . import desktop as DK0
        over = None if collect_all else DK0.saved_over(root, there)
        res["lines"] += [over] if over else []
        res["lines"] += [] if collect_all else RL0.recover(root)   # a fix left by a run that was stopped from outside
        # ---------------------------------------------------------------- layout (a stage only when it can't be read)
        def read_layout():
            lp, copied = inside_layout(root, asked)      # v1.13.16: never a file outside the project
            got = json.loads(lp.read_text(encoding="utf-8")) if lp else None
            if copied:
                res["lines"].append(copied)
            return lp, got
        if asked:
            got = stage("layout", read_layout)
            if got:
                layout, lay = got
                res["stages"].pop()

        # ---------------------------------------------------------------- precheck
        def precheck():
            c0 = S.build_contract(str(source), str(root))
            pc = ST.precheck(S.cut(c0, sliced(c0)))      # v1.13.21: what the report needs, and no more
            ctx["precheck"] = pc
            if not pc["ok"]:
                raise RunStop("precheck", [dict(x) for x in pc["problems"]])
            return f"{sum(sum(v.values()) for v in pc['items'].values())} item(s), none unsupported"
        stage("precheck", precheck)

        # ---------------------------------------------------------------- contract
        def contract():
            before = S.read_json(S.specs(root) / "contract.json") or {}
            c, _ = S.contract(str(source), str(root), notes=lambda *a: None, layout=lay or {})
            c = _resolve_flags(root)
            sl = sliced(c)
            SD.narrow(c, sl)                             # v1.13.21: nothing asked about a table it doesn't make
            if before.get("approval") and not c.get("approval"):   # the same model again: the approval holds
                c["approval"] = before["approval"]                  # (it names the content it approved, so any
                kept = [t for t, tb in (before.get("tables") or {}).items() if tb.get("rows") and any(
                    f.get("table") == t and f.get("resolution") == S.KEEP_ROWS for f in c["flags"])]
                for t in kept:                                      # v1.13.21: the labels the approval recorded, read
                    c["tables"][t]["rows"] = S.kept_rows(c, root, t)   # again from the script: changed ones ask again
                if not S.approved(c):                               # change still asks again)
                    c["approval"] = None
                    for t in kept:
                        c["tables"][t].pop("rows", None)
            warn = stamp_warning(c, now)
            if warn:
                res["lines"].append(warn)
            c["stamp"] = now
            S.write_json(S.specs(root) / "contract.json", c)
            ctx["c"], ctx["slice"] = c, sl
            n, every = len(c["tables"] if sl is None else sl), len(c["tables"])
            res["tables"] = {"built": n, "inModel": every, "only": None if sl is None else "the report's"}
            return f"{every} table(s), {len(c['relationships'])} relationship(s)"
        stage("contract", contract)
        c = ctx.get("c")

        # ---------------------------------------------------------------- build
        def fitted(cm):
            """v1.13.23 (C1, C2): the project's own made-up-data settings (generate.json), the years the report shows
            and every value its filters, slicers and own measures name."""
            from . import synthfit as SF
            g = S.read_json(S.specs(root) / "generate.json") or {}
            rng_, ctx["years_why"] = SF.date_range(cm, g, lay, today)
            exprs = [("report measure " + m, e.get("expression")) for m, e in
                     (S.report_measures(root, lay, cm) if lay else {}).items() if isinstance(e, dict) and e.get("expression")]
            ctx["need"] = SF.needed(cm, g, lay, exprs)
            return {"seed": g.get("seed", 1), "date_range": rng_, "extra": ctx["need"], "hints": g.get("hints"),
                    "rows_per_year": g.get("rowsPerYear")}

        def build():
            cm = S.cut(c, ctx["slice"])
            collect = [] if collect_all else None
            if collect_all:                              # v1.13.19: a column with no type gets a labelled stand-in
                ctx["stand_in_cols"] = SP.stand_in_types(cm)   # type (its problem is the precheck's own)
            vals, plan = SP.build(cm, str(source), layout=lay, today=today, engine=engine, collect=collect, **fitted(cm))
            res["lines"] += [f"Made-up years: {plan.g['dateRange'][0][:4]} to {plan.g['dateRange'][1][:4]} ({ctx['years_why']})."]
            res["lines"] += list(getattr(plan, "said", None) or [])
            if collect_all:
                res["problems"] += [dict(ST._plain(p), stage="build", where=p.where) for p in _dedupe(collect)
                                    if p.kind != "unsupported table source"]    # the precheck's own problem
                ctx["stand_ins"] = plan.stand_ins
            ctx.update(cm=cm, vals=vals, plan=plan)
            s = SP.summary(plan)
            return f"{s['tables']} table(s), {s['rows']:,} row(s), largest {s['largest']:,}"
        if c is not None:
            stage("build", build)
        else:
            skip("build", "no contract was made")

        # ---------------------------------------------------------------- invariants
        def invariants():
            inv = IV.check(ctx["cm"], ctx["vals"], ctx["plan"])
            also = [S.content_hash(SD.without_picks(c))]   # v1.13.18: the window's picks change only the date
            ctx["inv"] = inv                               # table's own open columns (checked again after it)
            _save_state(root, c, ctx, collect_all, also)
            for w in inv.get("warnings") or []:
                res["warnings"].append({"kind": w["kind"], "rule": w["line"], "counts": {"keys": w["count"]},
                                        "where": w["where"]})
            if inv["violations"]:
                raise RunStop("invariants", [dict(v, counts={"count": v["count"]}) for v in inv["violations"]])
            return f"{inv['counts']['relationships']} relationship(s), {inv['counts']['keys checked']:,} key(s): all hold"
        if "plan" in ctx:
            stage("invariants", invariants)
        else:
            skip("invariants", "the build made no rows to check")

        # ---------------------------------------------------------------- approval
        def approval():
            cc = S.read_json(S.specs(root) / "contract.json")
            if collect_all:                              # v1.13.19: the window's own checks run; nothing approved
                seen = {f"{_kind_of(p)}: {_where_of(p)}" for p in res["problems"]}   # (each problem listed once)
                found = [p for p in window_problems(root, cc) if p["where"] not in seen]
                if found:
                    raise RunStop("approval", found)
                return "the window's checks ran and found nothing; never approved (collect-all is diagnostic)"
            if S.approved(cc):
                return "already approved"
            ok = (approve or default_approve)(root, out)
            if not ok:                                   # v1.13.19: the problems the window found, each listed, so
                found = window_problems(root, cc)        # the stop report has the window's count
                raise RunStop("approval", found or [{"kind": "not approved", "rule": "the person didn't approve "
                                                     "the made-up model", "counts": {}}])
            return "approved"
        if c is not None:
            stage("approval", approval)
        else:
            skip("approval", "no contract was made")

        def date_picks():                                # v1.13.18: the person's picks: the rows made again with
            c = S.read_json(S.specs(root) / "contract.json")   # them and every invariant checked again
            got = SD.picks(c)
            if not got:
                return "none picked" + (": collect-all asks nobody, every column beside a date is left as is"
                                        if collect_all else "")
            if got != SD.picks(ctx.get("cm") or {}):
                cm = S.cut(c, ctx["slice"])
                collect = [] if collect_all else None
                if collect_all:
                    SP.stand_in_types(cm)
                vals, plan = SP.build(cm, str(source), layout=lay, today=today, engine=engine, collect=collect, **fitted(cm))
                inv = IV.check(cm, vals, plan)
                known_ = {(_kind_of(p), _where_of(p)) for p in res["problems"]}   # v1.13.21: what only the picks'
                found = [p for p in _dedupe(collect or []) if (p.kind, p.where) not in known_]    # build found is
                found += [dict(v, counts={"count": v["count"]}) for v in inv["violations"]        # listed too
                          if (v["kind"], v["where"]) not in known_]
                if not found or collect_all:
                    ctx.update(cm=cm, vals=vals, plan=plan, inv=inv, stand_ins=plan.stand_ins)
                if found:
                    raise RunStop("date picks", found)
            res["lines"].append("The columns beside dates were filled as you picked: "
                                + "; ".join(f"{f} {SD.words_of(p)}" for f, p in got.items()) + ".")
            return "done"
        if "plan" in ctx:
            stage("date picks", date_picks)
        else:
            skip("date picks", "the build made no rows to fill")

        # ---------------------------------------------------------------- bindings on the made-up rows (v1.13.23)
        def bindings():
            from . import synthfit as SF
            for ln in SF.missing(ctx.get("need") or {}, ctx["vals"], ctx["cm"]):
                res["lines"].append("Not in the made-up data: " + ln + ".")
            try:
                found = SF.binding_warnings(ctx["cm"], ctx["plan"].g, ctx["vals"], lay)
            except Exception as e:                       # noqa: BLE001  a check that can't run says so, never stops
                return f"couldn't check the bindings ({type(e).__name__})"
            res["bindings"] = found
            res["lines"] += ["Check the binding: " + w["line"] + "." for w in found]
            return f"{len(found)} binding(s) to look at" if found else "every binding responds"
        if "vals" in ctx and lay:
            stage("binding check", bindings)
        else:
            skip("binding check", "no layout given" if not lay else "the build made no rows to check")

        # ---------------------------------------------------------------- write
        def clear_window():
            """v1.13.23: the window an earlier run left open holds the model that is about to be replaced: closed first, so
            a stop there (someone edited in it) comes before anything is written."""
            if not open_desktop or not hasattr(desktop or DesktopCheck, "clear"):
                return
            why = (desktop or DesktopCheck()).clear(diag if collect_all else root, there)
            if why:
                raise DG.Stop(said=why)

        def write():
            from . import synthgen as G
            folder = (root / DIAGNOSTIC / f"{name}.SemanticModel") if collect_all else root / f"{name}.SemanticModel"
            g = dict(ctx["plan"].g, plannedMeasures={}, prepared=[])
            clear_window()
            ctx["files"] = DG.begin(there)               # v1.13.23: the model and the report change together or not at all
            G.write_model(ctx["cm"], g, ctx["vals"], folder, S.content_hash(c))
            if collect_all:
                mt = folder / "definition" / "model.tmdl"
                mt.write_text(mt.read_text(encoding="utf-8") + f"\nannotation {DIAG_MARK} = diagnostic only: never "
                              "approved, not a usable model\n", encoding="utf-8")
                (folder / "DIAGNOSTIC-ONLY.txt").write_text(
                    "Written by pbik synth run --collect-all. Diagnostic only: never approved, not a usable model. "
                    "A table that couldn't be made is empty (never a placeholder row) and named in the list on this "
                    "computer. Stand-in types (text) are used for columns whose type the script doesn't state.\n",
                    encoding="utf-8")
            ctx["folder"], ctx["g"] = folder, g
            return f"{len(list((folder / 'definition' / 'tables').glob('*.tmdl')))} table file(s)"
        if "vals" in ctx:
            stage("write", write)
        else:
            skip("write", "the build made no rows to write")

        # ---------------------------------------------------------------- mirror check
        def mirror():
            from . import synthmirror as MI
            errs, notes = MI.check(root, ctx["folder"], c, ctx["g"])
            stand = [p for t in ctx.get("stand_ins") or {} for p in (f"{t}[", f"{t}:", f"{t} ", f"table {t}:")]
            stand += [f"{t}[{x}]" for t, x in ctx.get("stand_in_cols") or []]      # v1.13.21: that table, never
            errs = [e for e in errs if not e.startswith(tuple(stand)) and DIAG_MARK not in e]   # one named like it
            if errs:
                raise RunStop("mirror check", [{"kind": "mirror difference", "rule": "the made-up model must copy "
                                                "every property of the script", "counts": {"differences": len(errs)},
                                                "where": "; ".join(errs[:20])}])
            return f"every property copied ({len(notes)} note(s))"
        if "folder" in ctx:
            stage("mirror check", mirror)
        else:
            skip("mirror check", "no model was written")

        # ---------------------------------------------------------------- report and bind map
        def report():
            from . import build as B, newreport as NR, versions as V
            if collect_all:                              # v1.13.19: built too, beside the diagnostic model
                base = diag                              # v1.13.21: from a fresh copy of the project's design files
                copy_design(root, base, lay)
                shutil.rmtree(base / f"{name}.Report", ignore_errors=True)
                (S.specs(base)).mkdir(parents=True, exist_ok=True)
                S.write_json(S.specs(base) / "contract.json", c)
                lp = S.specs(base) / "layout.json"
                S.write_json(lp, lay)
            else:
                base, lp = root, layout
            rep = base / f"{name}.Report"
            target = V.oldest_named(root, now.get("desktop"))   # v1.13.21: the oldest Desktop it must open in
            res["target"] = target
            rp = RP.plan(root, lay, ctx["c"], ctx["cm"], skip={rep.name})   # v1.13.22: the report's own measures
            ctx["report_copy"] = rp["copy"]
            ids = {v.get("id") for v in lay.get("visuals") or []}
            from . import kitmeasures as KM
            lay0 = KM.rebind(lay, rp["rename"])           # v1.13.22: a near match the person took: the model's
            if lay0 != lay:                               # measure, in a working copy (never the person's layout)
                lp = S.specs(base) / "synth-report-layout.json" if not collect_all else lp
                S.write_json(lp, lay0)
            left, said, removed, work = [], {}, [], lay0
            while True:
                buf, ebuf = io.StringIO(), io.StringIO()
                try:                                          # the build's own "nothing written" isn't said: the
                    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(ebuf), \
                            V.building_for(target):           # visual is left out and the rest built
                        NR.ensure(rep, quiet=True, target=target)
                        RP.write_extensions(rep, rp["copy"])
                        B.build(str(rep), str(lp), map_path=str(S.specs(base) / "visual-map.json"), root=base)
                    break
                except SystemExit as e:
                    errs = [x[len("error: "):] for x in buf.getvalue().splitlines() if x.startswith("error: ")]
                    new = {x.split(":", 1)[0] for x in errs} & ids - set(left)
                    if not new:
                        sys.stderr.write(ebuf.getvalue())
                        raise e
                    left += sorted(new)                # v1.13.22: in both modes, a visual the build refused is
                    for x in errs:                     # left out (listed), and so is every reference to it; the
                        if x.split(":", 1)[0] in new:  # rest of each page is built
                            said.setdefault(x.split(":", 1)[0], []).append(x)
                    work, removed = RP.leave_out(lay0, set(left))
                    if not collect_all:                # never the person's own layout: a working copy beside it
                        lp = S.specs(base) / "synth-report-layout.json"
                    S.write_json(lp, work)
            ctx["report"], ctx["base"], ctx["built_from"] = rep, base, lp
            if not collect_all:
                from . import desktop as DK2
                DK2.mark_built(root, rep)
            n = len(work.get("visuals") or [])
            res["lines"] += RP.lines(rp)
            probs = [dict(p, stage="report") for p in RP.problems(rp)]
            orig = RP.by_origin(removed)
            for vid in left:
                e = "; ".join(said[vid])
                refs = orig.get(vid) or []
                probs.append({"kind": "name not found" if "not a " in e or "not in" in e else "visual not built",
                              "rule": "every visual must be built; one that can't is left out with every reference "
                                      "to it", "counts": {"visuals": 1, "references removed": len(refs)},
                              "where": e + ("; removed: " + ", ".join(r["what"] for r in refs) if refs else ""),
                              "stage": "report"})
            line = RP.left_line(left, removed)
            if line:
                res["lines"].append(line)
            ctx["report_problems"] = probs
            res["problems"] += probs                   # recorded; the later stages still run on what was built
            return f"{n} visual(s)" + (f", {len(left)} left out (listed)" if left else "")
        def all_written():
            DG.end(ctx["files"])                         # the gate, once more: the end of the one step
            return "done"
        if not layout:
            skip("report", "the layout couldn't be read" if asked else "no layout given")
        elif "folder" not in ctx:
            skip("report", "no model was written")
        else:
            stage("report", report)
        if "folder" in ctx:
            stage("files", all_written)
            res["stages"].pop()

        def bind_map():
            from . import bind as BD
            m = BD.map_draft(str(ctx["report"]), str(ctx["base"]), out=lambda *a: None)
            if m.get("unmatched"):
                raise RunStop("bind map", [{"kind": "name not found", "rule": "every name the report uses must be in "
                                            "the model", "counts": {"names": len(m["unmatched"])},
                                            "where": "; ".join(m["unmatched"][:20])}])
            return "every name the report uses is in the model"
        if "report" in ctx:
            stage("bind map", bind_map)
        else:
            skip("bind map", "no report was built")

        # ---------------------------------------------------------------- open and known-number check
        def open_():
            dk = desktop or DesktopCheck()
            if collect_all:                              # v1.13.19: the diagnostic copy, opened apart; the checks'
                dk.query_root = root                     # queries run under this project's rules
            ctx["dk"] = dk
            try:
                dk.report_measures = ctx.get("report_copy") or None
            except AttributeError:                       # a stand-in that takes no settings
                pass
            DG.hands_off(out)                            # before the window is there (v1.13.23)
            t0 = time.monotonic()
            try:                                         # v1.13.15: never wait on a refused or quiet Desktop
                secs = dk.open(ctx["base"], ctx["report"].with_suffix(".pbip"))
                ctx["open_s"] = secs
                if secs is None:
                    raise RunStop("open", [{"kind": "not opened", "rule": "Desktop didn't open the report",
                                            "counts": {}}])
                res["openSeconds"] = round(secs)             # v1.13.15: a recorded result, never a stop
                if secs > FIRST_OPEN_LIMIT_S:
                    res["warnings"].append({"kind": "slow first open", "rule": f"the target is {FIRST_OPEN_LIMIT_S} "
                                            "seconds or less", "counts": {"seconds": round(secs)}})
                dk.probe(root, ctx["cm"], ctx["plan"])
            except (DesktopEdited, DG.Stop) as e:
                ctx["told"] = str(e)                     # the last line the person reads
                raise RunStop("open", [{"kind": "unsaved changes in Desktop", "rule": str(e), "counts": {}}])
            except DesktopRefused:
                raise RunStop("open", [{"kind": "Desktop refused the model", "rule": "Desktop opened the window "
                                        "but didn't load the model (its own message says why: copy it with Copy "
                                        "details); nothing waits on it",
                                        "counts": {"seconds": round(time.monotonic() - t0)}}])
            except DesktopQuiet as e:
                raise RunStop("open", [{"kind": "Desktop not answering", "rule": "Desktop didn't answer within "
                                        f"{e.seconds} seconds; nothing waits on it", "counts": {"seconds": e.seconds}}])
            ctx["loaded"] = True
            warn = f" (warning: over the {FIRST_OPEN_LIMIT_S} s target)" if secs > FIRST_OPEN_LIMIT_S else ""
            return f"opened in {secs:.0f} s{warn}, the model loaded"
        if not open_desktop:
            skip("open", "the run was asked not to open Desktop")
        elif "report" not in ctx:
            skip("open", "no report was built")
        else:
            stage("open", open_)

        def known():
            try:
                chk = ctx["dk"].verify(root, ctx["cm"], ctx["plan"], lay)
            except DesktopQuiet as e:
                raise RunStop("known-number check", [{"kind": "Desktop not answering", "rule": "a check query got no "
                                                      f"answer within {e.seconds} seconds; nothing waits on it",
                                                      "counts": {"seconds": e.seconds}}])
            except DesktopClosed:                        # v1.13.22 (KF-20): said as what happened
                raise RunStop("known-number check", [{"kind": CLOSED_KIND, "rule": CLOSED_RULE, "counts": {}}])
            ctx["desktop"] = chk
            res["warnings"] += chk.get("warnings") or []
            bad = [p for p in chk["problems"]]
            if bad:
                raise RunStop("known-number check", bad)
            return chk["line"]
        if ctx.get("loaded"):
            stage("known-number check", known)
        else:
            skip("known-number check", "nothing open" if "open_s" not in ctx else "the model didn't load")
        if hasattr(ctx.get("dk"), "leave") and not collect_all:
            ctx["dk"].leave(ctx["base"])
            ctx["left"] = True
        # ---------------------------------------------------------------- the review and polish loop (v1.13.23)
        def review():
            from . import build as B, desktop as D, reviewloop as RL, versions as V
            rep, lp = ctx["report"], pathlib.Path(ctx["built_from"])

            def again():
                with contextlib.redirect_stdout(io.StringIO()), V.building_for(res["target"]), DG.whole(rep):
                    B.build(str(rep), str(lp), map_path=str(S.specs(root) / "visual-map.json"), root=root)
                D.mark_built(root, rep)
            dk = review_desk
            if dk is None and not ctx.get("loaded"):
                dk = RL.NoDesk("the run was asked not to open Desktop" if not open_desktop else "the model isn't open in Desktop")
            also = [layout] if pathlib.Path(layout).resolve() != lp.resolve() else []
            r = RL.run(root, rep, lp, again, desk=dk, slicers=(ctx.get("desktop") or {}).get("slicers"), also=also, out=out, warned=bool(ctx.get("loaded")))
            ctx["review"] = r
            res["lines"] += r["lines"]
            ctx["unsaved"] = DG.is_stop(r["stop"])       # never reported as done: the person has to act first
            return f"{r['rounds']} round(s), " + (f"{r['fidelity']:g}% like the wireframe, " if r["fidelity"] is not None else
                                                  "no wireframe to compare with, ") + f"polish {r['polish']}/10"
        if collect_all:
            skip("review", "collect-all is diagnostic only")
        elif "report" not in ctx:
            skip("review", "no report was built")
        else:
            stage("review", review)
        if collect_all and "open_s" in ctx:              # v1.13.19: the diagnostic window is closed again
            why = close_diagnostic(ctx["base"], ctx["report"])
            res["lines"].append("The diagnostic Desktop window was closed (nothing in it is kept)." if why is None
                                else "The diagnostic Desktop window is closed already." if why == NOTHING_OPEN
                                else f"The diagnostic Desktop window is still open ({why}): save it or close it "
                                     "without saving before the next run.")
        res["ok"] = not res["problems"] and not collect_all and not ctx.get("unsaved")
    except RunStop as e:
        res["stopped"] = e.stage
        DG.drop(ctx.get("files"), undo=bool(ctx.get("told")))   # unsaved changes: the model and the report are as they were
        if "report" in ctx and all(s != "review" for s, _, _ in res["stages"]):   # v1.13.23: never left out in silence
            skip("review", f"the run stopped at the {e.stage}")
        if "open_s" in ctx and not ctx.get("left") and not collect_all and hasattr(ctx.get("dk"), "leave"):
            said = ctx["dk"].leave(ctx["base"])          # its own recalculation's mark never waits for the next step
            res["lines"] += [said] if said else []
        if DG.reminder() and DG.reminder() not in res["lines"]:
            res["lines"].append(DG.reminder())
        if ctx.get("told"):
            res["lines"].append(ctx["told"])
            if not collect_all:
                RL0.waiting(root, root / f"{name}.Report", asked, "synth run", ctx["told"])
    finally:
        DG.drop(ctx.get("files"))
    res["seconds"] = round(time.time() - started, 1)
    res["summary"] = SP.summary(ctx["plan"]) if "plan" in ctx else None
    res["values"] = ctx.get("vals")                       # the rows written (kept in memory only, never logged)
    res["precheck"] = ctx.get("precheck")
    res["invariants"] = ctx.get("inv")
    res["desktop"] = ctx.get("desktop")
    res["review"] = ctx.get("review")
    res["fixed"] = sorted(((t, n) for t, n in (ctx["plan"].rows.items() if "plan" in ctx else [])
                           if ctx["plan"].fixed.get(t) and ctx["plan"].kinds.get(t) != SP.MEASURES), key=lambda x: -x[1])
    try:
        if res["problems"]:
            res["stopLines"] = ST.write(root, res["problems"], ctx.get("cm") or c, str(source),
                                        stage=res.get("stopped") or "all stages", diagnostic=collect_all)
            _save_stop(root, res, collect_all)
        else:
            (root / ST.NAMES_FILE).unlink(missing_ok=True)     # the last stop's names: nothing stopped this time
    finally:                                             # v1.13.21: the run log is written whatever happened
        _write_log(root, res, now)
    res["lines"] = summary_lines(res) + res["lines"]     # v1.13.23: the run first, then what the report check did, last
    return res


def window_problems(root, c):
    """v1.13.19: what the approval window found (its load check), one problem per line it lists, with the window's
    counts by kind, so the stop report says the same count as the window."""
    from . import synthcheck as SC, synthload as SL
    try:
        load = SC.load_errors(root, c)
    except Exception:                                    # noqa: BLE001  the approval's own refusal still holds
        return []
    errs = [e for e in load.get("errors") or [] if "collect-all is diagnostic only" not in e]
    kinds = dict(load.get("kinds") or {})
    seq = [k for k, n in kinds.items() for _ in range(n)]
    if len(seq) != len(errs):
        seq = ["would not load"] * len(errs)
    return [{"kind": SL.KIND_WORDS.get(k, (k, k))[0], "rule": "the approval window found it: the made-up model would "
             "not load in Desktop", "where": e, "counts": {}} for k, e in zip(seq, errs)]


def _kind_of(p):
    return p.kind if isinstance(p, SP.Stop) else p.get("kind")


def _where_of(p):
    return getattr(p, "where", "") if isinstance(p, SP.Stop) else p.get("where", "")


NOTHING_OPEN = "no Desktop window is open any more"


def close_diagnostic(base, report, pids=None, kill=None, read_state=None):
    """v1.13.19: close the Desktop window collect-all opened on its diagnostic copy: only when it is the one window
    open, it is the window this run opened (its process on record), the diagnostic report's files are as written
    (nothing saved), and the gate says so. Returns None after closing, else the plain reason it didn't."""
    from . import desktop as D
    rec = S.read_json(D.record_file(base)) or {}
    pids = D.desktop_pids() if pids is None else pids
    if not pids:
        return NOTHING_OPEN
    if len(pids) != 1:
        return "more than one Power BI Desktop window is open"
    if not rec.get("pid") or rec["pid"] != pids[0]:
        return "the open Desktop window isn't the one this run opened"
    if rec.get("files") and D.files_hash(report) != rec["files"]:
        return "the diagnostic report's files changed (a save?)"
    try:
        with DG.acting(report, DG.TOUCH, pids[0], read=(lambda pid: read_state()) if read_state else None) as here:
            if pids[0] not in dict(here):
                return "the open Desktop window shows another report"
            if (kill or D.stop_window)(pids[0]) is False and pids[0] in D.desktop_pids():
                return "it has unsaved changes, or doesn't say"
    except DG.Stop as e:                                 # v1.13.23: an unsaved mark this run didn't make is a person's
        return "Desktop doesn't say whether it has unsaved changes" if e.why else "it has unsaved changes"
    D._OWN.discard(pids[0])
    D.record_file(base).unlink(missing_ok=True)
    return None


def _dedupe(stops):
    seen, out = set(), []
    for s in stops:
        k = (s.kind, s.where)
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def _save_state(root, c, ctx, diagnostic, also=()):
    inv = ctx["inv"]
    plan = ctx["plan"]
    fixed = [(t, n) for t, n in plan.rows.items() if plan.fixed.get(t) and plan.kinds.get(t) != SP.MEASURES]
    lines = [f"{len(fixed)} table(s) fixed by the script (never shrunk): " +
             "; ".join(f"{t} {n:,} rows" for t, n in sorted(fixed, key=lambda x: -x[1])[:12])] if fixed else []
    lines += IV.lines(inv)
    st = {"contractHash": S.content_hash(c), "violations": [f"{v['kind']}: {v['where']}" for v in inv["violations"]],
          "violationKinds": IV.by_kind(inv), "windowLines": lines, "diagnostic": diagnostic,
          "summary": SP.summary(plan), "at": dt.datetime.now().isoformat(timespec="seconds"),
          "answerHashes": list(also)}       # v1.13.16: the same contract with either date-values answer recorded
    f = state_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")


def _save_stop(root, res, diagnostic):
    """A run that stopped blocks the gate too (whatever stage it stopped at): the state lists every problem kind
    against the contract on disk, so the approval window opens with no Yes."""
    cf = S.specs(root) / "contract.json"
    if not cf.exists():
        return
    c = S.read_json(cf)
    f = state_file(root)
    st = S.read_json(f) if f.exists() else {}
    if st.get("contractHash") != S.content_hash(c):
        st = {"windowLines": [], "violationKinds": {}}
    kinds = _kinds(res["problems"])
    each = []                                            # v1.13.18: one line per problem (this machine only), so the
    for p in res["problems"]:                            # window counts problems, not kinds
        k = p.kind if isinstance(p, SP.Stop) else p.get("kind")
        w = getattr(p, "where", "") if isinstance(p, SP.Stop) else p.get("where", "")
        each.append(f"{k}: {w}" if w else f"{k}: {(p.rule if isinstance(p, SP.Stop) else p.get('rule')) or ''}")
    st.update(contractHash=S.content_hash(c), diagnostic=diagnostic or bool(st.get("diagnostic")),
              violations=list(dict.fromkeys(list(st.get("violations") or []) + each)),
              violationKinds=dict(st.get("violationKinds") or {}, **kinds),
              stopped=res.get("stopped") or "all stages", at=dt.datetime.now().isoformat(timespec="seconds"))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")


def _write_log(root, res, now):
    """Stage times and results, counts, versions: no names."""
    f = pathlib.Path(root) / LOG
    f.parent.mkdir(parents=True, exist_ok=True)
    doc = {"at": dt.datetime.now().isoformat(timespec="seconds"), "versions": now, "diagnostic": res["diagnostic"],
           "ok": res["ok"], "result": result_word(res), "stopped": res.get("stopped"), "seconds": res["seconds"],
           "stages": [{"stage": s, "seconds": t, "result": r if s != "contract" or r == "stopped" else "done"}
                      for s, t, r in res["stages"]],
           "problems": _kinds(res["problems"]), "summary": res.get("summary"), "tables": res.get("tables"),
           "reportFor": res.get("target"),
           "refusalsCaught": RF.caught(res["problems"]), "refusalCatalogue": len(RF.CATALOGUE),
           "openSeconds": res.get("openSeconds"), "openTargetSeconds": FIRST_OPEN_LIMIT_S,
           "warnings": _kinds(res.get("warnings") or [])}
    if res["diagnostic"]:
        doc["note"] = "collect-all: diagnostic only, never approved, not a usable model"
    f.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _kinds(problems):
    out = {}
    for p in problems:
        k = p.kind if isinstance(p, SP.Stop) else p.get("kind")
        out[k] = out.get(k, 0) + 1
    return out


def result_word(res):
    """One word for the run: done, stopped, or (collect-all with nothing found) diagnostic clean, never "ok"."""
    if res["diagnostic"]:
        return DIAGNOSTIC_CLEAN if not res["problems"] else "diagnostic: problems listed (not usable)"
    return "done" if res["ok"] else "stopped"


def stages_line(res):
    """v1.13.19: which stages ran and which were skipped, and why."""
    ran = [s for s, _, r in res["stages"] if not str(r).startswith("skipped")]
    skipped = [(s, str(r)[len("skipped: "):]) for s, _, r in res["stages"] if str(r).startswith("skipped")]
    stopped = [s for s, _, r in res["stages"] if r == "stopped"]
    line = f"Stages: {len(ran)} of {len(res['stages'])} ran"
    if stopped:
        line += f" ({len(stopped)} found problems: {', '.join(stopped)})"
    if skipped:
        line += "; skipped: " + "; ".join(f"{s} ({why})" for s, why in skipped)
    else:
        line += ", none skipped"
    return line + "."


def summary_lines(res):
    out = []
    if res["diagnostic"]:
        out.append("Collect-all (diagnostic only: never approved, not a usable model).")
    for s, t, r in res["stages"]:
        out.append(f"  {s:<20} {t:>7.1f} s  {r}")
    out.append(stages_line(res))
    tb = res.get("tables")
    if res.get("summary"):
        s = res["summary"]
        if tb and tb["only"]:                            # v1.13.21: the report's slice, or the whole model: said
            out.append(f"Built only what the report needs: {tb['built']} of the model's {tb['inModel']} tables (the "
                       "fields the layout shows and everything they depend on).")
        elif tb:
            why = "No layout given" if res.get("noLayout") else "The layout couldn't be cut down to its own tables"
            out.append(f"{why}: built the whole model, {tb['inModel']} tables.")
        if s.get("standIns"):
            n = s["standIns"]
            out.append(f"{n} table{'s' if n != 1 else ''} not made: left empty in the diagnostic copy (never a "
                       f"placeholder row), listed as {'problems' if n != 1 else 'a problem'}, named in the list on this "
                       "computer.")
        out.append(f"Tables: {s['tables']} ({', '.join(f'{n} {k}' for k, n in s['byKind'].items())}); "
                   f"{s['rows']:,} made-up rows, the largest table {s['largest']:,}; {s['fixedByScript']} fixed by the "
                   f"script; {s['shrunk']} shrunk; {s['estimateBugs']} estimate bug(s).")
    if res["problems"]:
        k = _kinds(res["problems"])
        out.append(f"{len(res['problems'])} problem(s): " + ", ".join(f"{n} {x}" for x, n in k.items()))
        caught = RF.caught(res["problems"])
        if caught:
            out.append("Desktop would refuse these; caught before the model was written: "
                       + ", ".join(f"{i} ({n})" for i, n in sorted(caught.items())) + ".")
    elif res["diagnostic"]:
        out.append(f"Result: {DIAGNOSTIC_CLEAN}; nothing found to fix, but a collect-all model is never approved "
                   "or used: run without collect-all for the real one.")
    elif res["ok"]:
        out.append(f"Done in one run, {res['seconds']:.0f} s, no stops.")
    if res.get("openSeconds") is not None:
        out.append(f"First open: {res['openSeconds']} s (target {FIRST_OPEN_LIMIT_S} s)"
                   + ("; warning: over the target, the other checks still ran."
                      if any(w.get("kind") == "slow first open" for w in res.get("warnings") or []) else "."))
    for w in res.get("warnings") or []:                  # v1.13.16: keys the engine builds, counted, not a stop
        if w.get("kind") == IV.ENGINE_KEYS:
            out.append(f"Warning: {w['rule']} (a relationship whose many-side key the script's formula builds).")
    out.append(f"Desktop refusal catalogue: {len(RF.CATALOGUE)} kinds, every one checked before writing.")
    return out


# ---------------------------------------------------------------- Desktop: open and check
QUERY_TIMEOUT_S = 120          # one DAX query against the opened model
PROBE_TIMEOUT_S = 90           # the first question after opening: is the model loaded at all?
OPEN_TIMEOUT_S = 240          # from opening to the model's first answer (target 60 s)
CALC_TIMEOUT_S = 300           # the Calculate-only recalculation after opening


LOADED_DAX = 'EVALUATE ROW ( "n", COUNTROWS ( INFO.VIEW.TABLES ( ) ) )'


def _count(rows):
    """The number in a one-row answer (run-dax prints a header line first when it has one)."""
    for r in reversed(rows or []):
        try:
            return int(float(str(r[-1]).strip()))
        except (ValueError, IndexError):
            continue
    return 0


class DesktopRefused(Exception):
    """Desktop opened the window but didn't load the model (it shows its own error; the engine has no model)."""


class DesktopEdited(Exception):
    """v1.13.23: Desktop has unsaved changes a person made: nothing is closed or reloaded."""


class DesktopQuiet(Exception):
    """Desktop didn't answer within its set time."""

    def __init__(self, seconds):
        super().__init__(f"no answer within {seconds} s")
        self.seconds = seconds


class DesktopCheck:
    """Open the report in Desktop and check the made-up model in the engine itself (queries see the made-up model
    only: it carries the synthetic mark). `query_root` (v1.13.19): the project whose rules the queries run under
    (collect-all opens its diagnostic copy from another folder)."""
    query_root = None

    def open(self, root, pbip, clock=time.monotonic, pause=time.sleep):
        """Open the report and wait, at most OPEN_TIMEOUT_S, for the model to answer a one-line query. Desktop's own
        ready loop isn't used: it kept asking a model Desktop had refused (v1.13.15 trial). Errors until the set
        time mean Desktop refused the model; no answer at all means it stopped answering. Returns the seconds to
        the first answer, or None when Desktop wasn't opened."""
        from . import desktop as D
        t0 = clock()
        rep = next(pathlib.Path(root).glob("*.Report"), None)
        if D.desktop_pids() and rep:                     # v1.13.23: the last run's window holds the model before this one
            try:                                         # any doubt, a failed check included, is never "clean"
                why = D.close(root, rep)
            except (Exception, SystemExit):              # noqa: BLE001
                why = D.UNSAVED
            if why or not D.gone():
                raise DesktopEdited(why if DG.is_stop(why) else D.OTHER)
        code, said = D.open_report(root, pbip, wait=False)
        if code != 0:
            if DG.is_stop(said[-1]):
                raise DesktopEdited(said[-1])
            return None
        last, quiet = None, True
        while True:                                      # a refused model leaves Desktop's empty model behind,
            try:                                         # which answers: so the question is "how many tables?"
                rows = self.query(root, LOADED_DAX, timeout=PROBE_TIMEOUT_S)
                if _count(rows) > 0:
                    break
                last, quiet = "the model has no tables (Desktop's empty model)", False
            except DesktopQuiet as e:
                last = str(e)
            except RuntimeError as e:
                last, quiet = str(e), False
            if clock() - t0 >= OPEN_TIMEOUT_S:
                if quiet:
                    raise DesktopQuiet(OPEN_TIMEOUT_S)
                raise DesktopRefused(last or "no model")
            pause(2)                                     # the open time is to the nearest few seconds
        secs = clock() - t0
        folder, clean = next(pathlib.Path(root).glob("*.Report"), None), False
        try:
            clean = D.settled_open(root, folder, open_tries=3)     # Desktop's on-open marks, for a safe close later
        except (Exception, SystemExit):                  # noqa: BLE001  close then asks the person instead
            pass
        try:                                             # bounded: a refused model never answers it
            if not (clean and self.filled(root, pbip)) and D.calculate(root, pbip, runner=lambda cmd: subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CALC_TIMEOUT_S)):
                D.own_calculation(root, folder)
        except (Exception, SystemExit):                  # noqa: BLE001  the probe that follows says what is wrong
            pass
        return secs

    def clear(self, root, rep):
        """Before the model is replaced: the window an earlier run left open with it is closed, when it is the kit's own and
        says "nothing unsaved". Returns the plain words when it can't be, None when no window has this report."""
        from . import desktop as D
        if not D.desktop_pids() or not DG.check(rep, DG.TOUCH):
            return None
        pid = D.own_pid(root)
        why = D.close(root, rep)
        if why or not D.gone(pid):
            return why if DG.is_stop(why) else D.OTHER
        return None

    def filled(self, root, pbip):
        """v1.13.23: Desktop worked the made-up tables out by itself on opening (2.161): no recalculation, no unsaved mark."""
        names = []
        for f in sorted((pathlib.Path(pbip).with_suffix(".SemanticModel") / "definition" / "tables").glob("*.tmdl")):
            m = re.match(r"(?m)^table (?:'((?:[^']|'')+)'|(\S+))", f.read_text(encoding="utf-8"))
            if m:
                names.append((m.group(1) or m.group(2)).replace("''", "'"))
        if not names:
            return False
        rows = self.query(root, "EVALUATE ROW ( \"n\", " + " + ".join(f"INT ( ISEMPTY ( {_q(t)} ) )" for t in names) + " )",
                          timeout=PROBE_TIMEOUT_S)
        return _count(rows) * 2 < len(names)             # an empty table can be meant to be empty; most of them can't

    def leave(self, root):
        """The end of this step: its own marks closed away (the review opens it again). Returns the line to say when a
        window was closed, or None; a window that marked itself on opening is left for the person."""
        from . import desktop as D
        rep = next(pathlib.Path(root).glob("*.Report"), None)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                if rep and any(D.own_marks(p) for p in D.desktop_pids()):
                    how, said = D.settle(root, rep, reopen=False)
                    return said if how == "closed" else None
        except (Exception, SystemExit):                  # noqa: BLE001  the review says what it finds
            pass
        return None

    def probe(self, root, c, plan):
        """Is the model loaded? One small count, within PROBE_TIMEOUT_S: an error means Desktop refused the model
        (it shows its own message), no answer means Desktop stopped answering. None when it answers."""
        t = next((t for t, n in plan.rows.items() if n and plan.kinds.get(t) != SP.MEASURES), None)
        if t is None:
            return None
        try:
            self.query(root, f'EVALUATE ROW ( "n", COUNTROWS ( {_q(t)} ) )', timeout=PROBE_TIMEOUT_S)
        except RuntimeError as e:
            raise DesktopRefused(str(e)) from e
        return None

    def query(self, root, dax, timeout=None):
        from . import slicerfit as SF
        script = SF.find_run_dax(pathlib.Path(root), pathlib.Path(__file__))
        root = self.query_root or root
        f = SF.kit_temp() / "pbik_synthrun.dax"
        f.write_text(dax, encoding="utf-8")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-File",
                            str(f), "-Root", str(root)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout or QUERY_TIMEOUT_S)
        except subprocess.TimeoutExpired as e:
            raise DesktopQuiet(timeout or QUERY_TIMEOUT_S) from e
        finally:
            f.unlink(missing_ok=True)
        lines = [ln for ln in (r.stdout or "").splitlines() if ln.strip()]
        if not lines or lines[0].startswith("ERROR"):
            raise RuntimeError((lines[0] if lines else "no answer")[:300])
        return [ln.split(SF.SEP) for ln in lines]

    report_measures = None                               # v1.13.22: set by the run (the copied report measures)

    def verify(self, root, c, plan, layout):
        return verify(self.query, root, c, plan, layout, report_measures=self.report_measures)


def _q(t):
    return "'" + t.replace("'", "''") + "'"


def _chunks(xs, n):
    for k in range(0, len(xs), n):
        yield xs[k:k + n]


class DesktopClosed(Exception):
    """v1.13.22 (KF-20): Desktop stopped answering at all during the check (it was closed): not a model problem."""


CLOSED_KIND = "Desktop closed during the check"
CLOSED_RULE = ("Desktop was closed while the check ran, so nothing was checked after that (nothing is wrong with the "
               "made-up model because of it); running it again is enough")


def alive(query, root):
    """Does Desktop still answer? A one-line query; an error means it is gone (closed)."""
    try:
        query(root, 'EVALUATE ROW ( "n", 1 )')
        return True
    except DesktopQuiet:
        return True                                      # slow, not closed: said by its own kind
    except RuntimeError:
        return False


def verify(query, root, c, plan, layout, chunk=60, report_measures=None):
    """In the open Desktop: every table's rows against the build, every relationship's keys found, every measure's
    value at the grand total (v1.13.22: the report's own measures too, defined in the query), every slicer changes
    a number. Problems are kinds and counts (names only in 'where'). Raises DesktopClosed when Desktop was closed
    during the check (KF-20), never "measures fail"."""
    try:
        got = _verify(query, root, c, plan, layout, chunk, report_measures)
    except RuntimeError:
        if not alive(query, root):
            raise DesktopClosed() from None
        raise
    if (got["failed"] or got.get("reportFailed")) and not alive(query, root):
        raise DesktopClosed()
    return got


def _verify(query, root, c, plan, layout, chunk, report_measures):
    problems = []
    tables = [t for t in c["tables"] if plan.kinds.get(t) != SP.MEASURES]
    got = {}
    for part in _chunks(tables, chunk):
        row = query(root, "EVALUATE ROW ( " + ", ".join(f'"c{k}", COUNTROWS ( {_q(t)} ) + 0' for k, t in enumerate(part))
                    + " )")
        got.update({t: _int(v) for t, v in zip(part, row[0])})
    gone = SP.not_made(c, plan)                          # v1.13.21: a table that wasn't made is listed already
    off = [t for t in tables if got.get(t) != plan.rows.get(t) and t not in gone]
    over = [t for t in tables if (got.get(t) or 0) > SP.CEILING and not plan.fixed.get(t)]
    if off:
        problems.append({"kind": "rows differ in Desktop", "rule": "every table must have in Desktop the rows the "
                         "build measured", "counts": {"tables": len(off)},
                         "where": "; ".join(f"{t}: {got.get(t)} vs {plan.rows.get(t)}" for t in off[:20])})
    if over:
        problems.append({"kind": "over the ceiling in Desktop", "rule": f"no made-up table over {SP.CEILING:,} rows",
                         "counts": {"tables": len(over)}, "where": "; ".join(over[:20])})
    rels = [r for r in SP.relations(c) if r[0] not in gone and r[2] not in gone]
    miss, eng = [], []
    for part in _chunks(rels, chunk):
        exprs = []
        for k, (ft, fc, tt, tc, r) in enumerate(part):
            a = f"SELECTCOLUMNS ( FILTER ( {_q(ft)}, NOT ISBLANK ( {_q(ft)}[{fc}] ) ), \"k\", {_q(ft)}[{fc}] & \"\" )"
            b = f"SELECTCOLUMNS ( {_q(tt)}, \"k\", {_q(tt)}[{tc}] & \"\" )"
            exprs.append(f'"r{k}", COUNTROWS ( EXCEPT ( DISTINCT ( {a} ), DISTINCT ( {b} ) ) ) + 0')
        row = query(root, "EVALUATE ROW ( " + ", ".join(exprs) + " )")
        for (ft, fc, tt, tc, r), v in zip(part, row[0]):
            if _int(v) and IV.engine_built(c, plan, ft, fc):     # v1.13.16: the script's own formula: counted
                eng.append((_int(v), f"{ft}[{fc}] -> {tt}[{tc}]"))
            elif _int(v):
                miss.append(f"{ft}[{fc}] -> {tt}[{tc}]: {v}")
    warnings = []
    if eng:
        n = sum(k for k, _ in eng)
        warnings.append({"kind": IV.ENGINE_KEYS, "rule": f"{n} keys don't match; Desktop adds a blank row",
                         "counts": {"keys": n, "relationships": len(eng)}, "where": "; ".join(w for _, w in eng[:20])})
    if miss:
        problems.append({"kind": "keys not found in Desktop", "rule": "every many-side key must be on the one side",
                         "counts": {"relationships": len(miss)}, "where": "; ".join(miss[:20])})
    measures = [(t, m) for t, tb in c["tables"].items() for m in (tb.get("measures") or {})]
    blank, failed, valued = [], [], 0
    for part in _chunks(measures, chunk):
        exprs = [f'"m{k}", IFERROR ( IF ( ISBLANK ( [{m}] ), "#blank", "#value" ), "#error" )'
                 for k, (t, m) in enumerate(part)]
        try:
            row = query(root, "EVALUATE ROW ( " + ", ".join(exprs) + " )")[0]
        except RuntimeError:
            row = []
            for t, m in part:                           # one failing measure: ask them one at a time
                try:
                    row.append(query(root, f'EVALUATE ROW ( "m", IFERROR ( IF ( ISBLANK ( [{m}] ), "#blank", '
                                           f'"#value" ), "#error" ) )')[0][0])
                except RuntimeError:
                    row.append("#error")
        for (t, m), v in zip(part, row):
            v = v.strip()
            if v == "#value":
                valued += 1
            elif v == "#blank":
                blank.append(m)
            else:
                failed.append(m)
    if failed:
        problems.append({"kind": "measures fail in Desktop", "rule": "every measure must return a value or be listed",
                         "counts": {"measures": len(failed)}, "where": "; ".join(failed[:20])})
    rm = RP.evaluate(query, root, report_measures) if report_measures else {"valued": 0, "blank": [], "failed": []}
    if rm["failed"]:                                     # v1.13.22: the report's own measures, by name
        problems.append({"kind": "report measures fail in Desktop", "rule": "every report-level measure must return "
                         "a value or be listed", "counts": {"measures": len(rm["failed"])},
                         "where": "; ".join(rm["failed"])})
    slicers = _slicer_checks(query, root, c, layout)
    if slicers["flat"]:
        problems.append({"kind": "slicer changes nothing", "rule": "picking a slicer value must change a number on "
                         "its page (the made-up data is too flat for it)", "counts": {"slicers": len(slicers["flat"])},
                         "where": "; ".join(slicers["flat"][:20])})
    found = f"{len(rels)} relationship(s) with every key found" if not eng else (
        f"{len(rels) - len(eng)} relationship(s) with every key found, {len(eng)} built by the engine with "
        f"{sum(k for k, _ in eng)} key(s) that don't match (Desktop adds a blank row)")
    line = (f"Desktop: {len(tables)} table(s) match the build, {found}, "
            f"{valued} measure(s) return a value, {len(blank)} blank with nothing picked (couldn't be checked that "
            f"way), {len(failed)} fail; "
            + (f"report-level measures: {rm['valued']} return a value, {len(rm['blank'])} blank, "
               f"{len(rm['failed'])} fail; " if report_measures else "") + slicer_line(slicers))
    return {"problems": problems, "warnings": warnings, "line": line, "blank": blank, "failed": failed, "valued": valued,
            "slicers": slicers, "rows": got, "reportFailed": rm["failed"]}


def _int(v):
    try:
        return int(float(str(v).strip() or 0))
    except ValueError:
        return None


WHY_NO_DEP, WHY_FLAT, WHY_ERROR = "no measure on its page depends on it", "data too flat", "couldn't evaluate"


def slicer_line(s):
    """One line with counts and a reason for every slicer that changed nothing (v1.13.15, Phase 7)."""
    moved = s["checked"] - sum(s["why"].values())
    out = f"{s['checked']} slicer(s) checked: {moved} change a number"
    if s["why"]:
        out += "; " + ", ".join(f"{n} {w}" for w, n in s["why"].items())
    return out + "."


def _slicer_checks(query, root, c, layout):
    """Each slicer on a page with measures: picks its first and last value and compares the page's measures that
    depend on its field. Every slicer that changes nothing gets one reason: no measure on its page depends on it,
    the data is too flat (a fault), or the engine couldn't evaluate it."""
    out = {"checked": 0, "flat": [], "why": {}}
    if not layout:
        return out
    from . import synthselect as SS, daxeval as DE
    from .synth import split_field
    m_ = DE.Model(c, {"slice": None}, {})
    eng = DE.Engine(m_)
    by_page = {}
    for v in layout.get("visuals") or []:
        by_page.setdefault(v.get("page"), []).append(v)

    def why(w):
        out["why"][w] = out["why"].get(w, 0) + 1

    for page, vs in by_page.items():
        measures = []
        for v in vs:
            if (v.get("type") or "") in SS.SLICERS:
                continue
            for refs in (v.get("bindings") or {}).values():
                for ref in refs if isinstance(refs, list) else [refs]:
                    ref = ref.get("field") if isinstance(ref, dict) else ref     # v1.13.23: with its own heading
                    if isinstance(ref, str) and ref.startswith("["):
                        measures.append(ref)
        measures = list(dict.fromkeys(measures))
        if not measures:
            continue
        for v in vs:
            if (v.get("type") or "") not in SS.SLICERS:
                continue
            for refs in (v.get("bindings") or {}).values():
                for ref in refs if isinstance(refs, list) else [refs]:
                    ref = ref.get("field") if isinstance(ref, dict) else ref
                    if not (isinstance(ref, str) and "[" in ref and not ref.startswith("[")):
                        continue
                    t, x = split_field(ref)
                    if len(t) > 1 and t[0] == t[-1] == "'":          # 'Table Name' as written: the name itself
                        t = t[1:-1].replace("''", "'")
                    col = f"{_q(t)}[{x}]"
                    out["checked"] += 1
                    dep = [mm for mm in measures if SS.depends(m_, eng, mm.strip()[1:-1], DE.key(t), x)]
                    if not dep:
                        why(WHY_NO_DEP)
                        continue
                    changed, asked = False, 0
                    for order in ("ASC", "DESC"):
                        exprs = []
                        for k, mm in enumerate(dep):
                            exprs.append(f'"a{k}", {mm} + 0')
                            exprs.append(f'"b{k}", CALCULATE ( {mm}, TOPN ( 1, VALUES ( {col} ), {col}, {order} ) ) + 0')
                        try:
                            row = query(root, "EVALUATE ROW ( " + ", ".join(exprs) + " )")[0]
                        except RuntimeError:
                            continue
                        asked += 1
                        if any(a.strip() != b.strip() for a, b in zip(row[0::2], row[1::2])):
                            changed = True
                            break
                    if changed:
                        continue
                    if not asked:
                        why(WHY_ERROR)
                    else:
                        why(WHY_FLAT)
                        out["flat"].append(f"{page}: {ref}")
    return out
