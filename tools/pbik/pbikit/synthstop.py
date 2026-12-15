"""v1.13.15: the pre-check, the stop report and the shape fixture, all name-free.

    pbik synth precheck <script>          what the made-up model can do with this script, by kind, before anything
    pbik synth stop-report [--root .]     the last stop (or collect-all list) again, in plain words

The pre-check reads the script first and counts, by kind (table sources, formula forms, column kinds, relationship
kinds, features), what is supported and proven by the kit's tests, copied but untested, left out on purpose, or
unsupported. Any unsupported item stops before the contract is made. No table, column, measure or file name is
printed.

The stop report (design/reviews/synth-stop.md) says what stopped, the kind of shape, the counts and the rule that
applies, with no names. Beside it, synth-stop-fixture.tmdl is the name-free twin (synthtwin.py) of the tables that
stopped and the tables they read, and synth-stop-fixture.json a small description of the shape: copied home, either
becomes a kit test without retyping (`pbik synth run synth-stop-fixture.tmdl`).

v1.13.21: which table, column or file each problem is about is in a list kept on this computer (NAMES_FILE, in the
git-ignored .pbik folder), numbered like the report; the report says so. A fixture that can't be made never stops the
report being written.
"""
import json
import pathlib
import re

from . import synthpipe as SP

KNOWN_FUNCTIONS = None
REVIEWS = pathlib.Path("design") / "reviews"
STOP_MD, STOP_FIXTURE, STOP_JSON = "synth-stop.md", "synth-stop-fixture.tmdl", "synth-stop-fixture.json"
NAMES_FILE = pathlib.Path(".pbik") / "synth-stop-names.txt"      # v1.13.21: never leaves the computer (git-ignored)
NAMES_WORDS = "The names (which table, which file) are in a list on this computer only; they are not in this report."
PROVEN, UNTESTED, LEFT_OUT, UNSUPPORTED = "supported and proven", "copied, untested", "left out on purpose", \
    "unsupported"
STATUSES = (PROVEN, UNTESTED, LEFT_OUT, UNSUPPORTED)


def known_functions():
    """DAX functions the kit's own engine works out (read from its source, so it never drifts)."""
    global KNOWN_FUNCTIONS
    if KNOWN_FUNCTIONS is None:
        src = (pathlib.Path(__file__).with_name("daxeval.py")).read_text(encoding="utf-8")
        KNOWN_FUNCTIONS = set(re.findall(r'"([A-Z][A-Z0-9.]{1,30})"', src))
    return KNOWN_FUNCTIONS


def proven_functions():
    """Functions the shape library (synthshapes.py) builds and checks in the kit tests."""
    from . import synthshapes as SS
    return set(SS.PROVEN_FUNCTIONS)


def functions_of(expr):
    from . import daxeval as DE
    try:
        node = DE.parse(expr or "")
    except Exception:                                    # noqa: BLE001  not parsed: unsupported, said by kind
        return None
    out = set()

    def walk(n):
        if isinstance(n, tuple):
            if n and n[0] == "call":
                out.add(n[1])
            for x in n[1:]:
                walk(x)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(node)
    return out


def _form_status(expr):
    fns = functions_of(expr)
    if fns is None:
        return UNSUPPORTED, "a formula the kit can't read"
    unknown = fns - known_functions()
    if unknown:
        return UNSUPPORTED, f"{len(unknown)} function(s) the kit's engine doesn't work out"
    if fns - proven_functions():
        return UNTESTED, "functions the engine knows but no kit test builds"
    return PROVEN, ""


def precheck(c):
    """{kind: {status: count}}, the unsupported reasons (kind words only) and ok (no unsupported item)."""
    out = {k: {s: 0 for s in STATUSES} for k in ("table sources", "formula forms", "column kinds",
                                                 "relationship kinds", "features")}
    why, probs, named = [], {}, []

    def add(kind, status, reason="", problem="unsupported"):
        out[kind][status] += 1
        if status == UNSUPPORTED and reason:
            why.append(f"{kind}: {reason}")
            k = (problem, f"{kind}: {reason}")
            probs[k] = probs.get(k, 0) + 1

    for t, tb in c["tables"].items():
        src = tb.get("source")
        if tb.get("calculationGroup"):
            add("table sources", PROVEN)
            add("features", PROVEN)                     # a calculation group
            for it in tb["calculationGroup"].get("items") or []:
                st, r = _form_status(it.get("expression"))
                add("formula forms", st if st != UNSUPPORTED else UNTESTED, r)   # measures: Desktop works them out
        elif src in ("enter-data", "m", "measures") or (src == "calculated" and tb.get("expression")):
            add("table sources", PROVEN)
        elif not tb.get("columns"):
            add("table sources", PROVEN)
        else:                                           # v1.13.22 (KF-23): one problem per table, named
            out["table sources"][UNSUPPORTED] += 1       # (in the list on this computer, never the report)
            why.append(f"table sources: a table loaded as '{src or 'none'}'")
            named.append({"kind": "unsupported", "rule": f"table sources: a table loaded as '{src or 'none'}'",
                          "where": t, "counts": {"items": 1}})
        if src == "calculated" and tb.get("expression"):
            st, r = _form_status(tb["expression"])
            add("formula forms", st, r)
        for x, col in tb["columns"].items():
            if col.get("expression"):
                st, r = _form_status(col["expression"])
                add("formula forms", st, r)
            typ = col.get("type")
            if typ not in SP.KNOWN_TYPES:
                out["column kinds"][UNSUPPORTED] += 1         # v1.13.18: one problem per column, never grouped
                why.append("column kinds: a column whose type the script doesn't state")
                named.append({"kind": "unknown type", "rule": "a column whose data type the script doesn't state",
                              "where": f"{t}[{x}]", "counts": {}})
            elif col.get("parameterMetadata"):
                add("column kinds", PROVEN)
                add("features", PROVEN)                 # a field parameter
            elif col.get("groupBy"):
                add("column kinds", UNTESTED)
            else:
                add("column kinds", PROVEN)
        if tb.get("hierarchies"):
            add("features", UNTESTED)                   # hierarchies: copied as written, compared by the mirror check
    from . import daxeval as DE                          # v1.13.15 (R-09): each DAX table's written source names
    empty = {t: {x: [] for x, v in (tb.get("columns") or {}).items() if not v.get("expression")}
             for t, tb in c["tables"].items() if tb.get("source") != "calculated"}
    m_ = DE.Model(c, {"slice": None}, empty)             # against the names Desktop gives (the formula read on
    for t, tb in c["tables"].items():                    # empty tables: names only, no rows)
        if tb.get("source") != "calculated" or not tb.get("expression") or tb.get("calculationGroup"):
            continue
        try:
            m_.tab(t)
        except DE.SourceMismatch:
            add("column kinds", UNSUPPORTED, "a DAX table column whose written source name isn't the one Desktop "
                "gives it (Desktop refuses it, R-09)", "DAX table column source")
        except (DE.DaxError, DE.Unsupported, RecursionError):
            pass                                         # the build says why, by kind
    from . import synthinvariants as IV
    for ft, fc, tt, tc, r in SP.relations(c):
        a = c["tables"][ft]["columns"].get(fc, {}).get("type")
        b = c["tables"][tt]["columns"].get(tc, {}).get("type")
        fromc = str(r.get("fromCardinality") or _rel_prop(r, "fromCardinality") or "many")
        toc = str(r.get("toCardinality") or _rel_prop(r, "toCardinality") or "one")
        if not IV.pair_ok(a, b):                        # refusal R-03, caught before anything is built; v1.13.18:
            out["relationship kinds"][UNSUPPORTED] += 1  # one problem per relationship, never grouped
            why.append("relationship kinds: a relationship between column types Desktop doesn't join")
            named.append({"kind": "key types", "rule": "a relationship between column types Desktop doesn't join",
                          "where": f"{ft}[{fc}] ({a}) -> {tt}[{tc}] ({b})", "counts": {}})
        elif fromc == "one" and toc == "one":
            add("relationship kinds", UNTESTED)
        else:
            add("relationship kinds", PROVEN)
    for f in c.get("flags") or []:
        if f.get("kind") == "rls":
            add("features", LEFT_OUT)                   # row filters: never reproduced in a made-up model
    auto = (c.get("autoDateTime") or {}).get("tablesLeftOut") or 0
    for _ in range(auto):
        add("features", LEFT_OUT)                       # Power BI's own date tables: Desktop makes them again
    if c.get("functionDefs"):
        for _ in c["functionDefs"]:
            add("features", UNTESTED)                   # the model's own DAX functions: copied as written
    unsupported = sum(v[UNSUPPORTED] for v in out.values())
    return {"items": out, "why": list(dict.fromkeys(why)), "ok": unsupported == 0, "unsupported": unsupported,
            "problems": [{"kind": k, "rule": w, "counts": {"items": n}} for (k, w), n in probs.items()] + named}


def _rel_prop(r, key):
    for p in r.get("props") or []:
        if p["key"] == key:
            return p["lines"][0].split(":", 1)[1].strip()
    return None


def precheck_lines(res):
    out = []
    for kind, counts in res["items"].items():
        parts = [f"{n} {s}" for s, n in counts.items() if n]
        out.append(f"{kind}: " + (", ".join(parts) if parts else "none"))
    if res["ok"]:
        out.append("Nothing unsupported: the made-up model can be made.")
    else:
        out.append(f"{res['unsupported']} unsupported item(s), so I stopped before making anything: "
                   + "; ".join(res["why"]))
    return out


# ---------------------------------------------------------------- the stop report
def tables_in(c, where):
    """Contract tables a local 'where' text names (for the fixture only; never written out)."""
    hit = []
    for t in sorted(c["tables"], key=len, reverse=True):
        if re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", where or ""):
            if not any(t in h for h in hit):
                hit.append(t)
    return hit


def neighbourhood(c, tables):
    """The tables that stopped, the tables their formulas read (all the way down) and their one sides."""
    kinds = {t: ("calculated" if c["tables"][t].get("source") == "calculated" else "") for t in c["tables"]}
    deps = {t: set(SP.tables_read(c, (c["tables"][t].get("expression") or "") + " ".join(
        x.get("expression") or "" for x in c["tables"][t]["columns"].values()))) - {t} for t in c["tables"]}
    keep, todo = set(tables), list(tables)
    while todo:
        x = todo.pop()
        for y in deps.get(x, ()):
            if y not in keep:
                keep.add(y)
                todo.append(y)
    for ft, fc, tt, tc, r in SP.relations(c):
        if ft in keep and tt not in keep:
            keep.add(tt)
    del kinds
    return [t for t in c["tables"] if t in keep]


def write(root, problems, c=None, source=None, stage="build", diagnostic=False):
    """Write the stop report and its fixture. `problems`: Stop exceptions (or dicts with kind, rule, counts).
    Returns the plain lines (name-free)."""
    root = pathlib.Path(root)
    d = root / REVIEWS
    d.mkdir(parents=True, exist_ok=True)
    rows = [_plain(p) for p in problems]
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    title = "Collect-all list (diagnostic only: never approved, never a usable model)" if diagnostic else \
        "The made-up model was made and every stage ran; some parts were left out" if stage == "all stages" else \
        "The made-up model stopped"                      # v1.13.22: a left-out visual doesn't stop the run
    L = [f"# {title}", "", f"Stage: {stage}. {len(rows)} problem(s): " +
         ", ".join(f"{n} {k}" for k, n in kinds.items()) + ".", ""]
    for k, r in enumerate(rows, 1):
        L.append(f"{k}. **{r['kind']}** ({r['stage']}): {r['rule']}." +
                 (f" Shape: {r['shape']}." if r.get("shape") else "") +
                 (" Counts: " + ", ".join(f"{a} {b:,}" if isinstance(b, int) else f"{a} {b}"
                                          for a, b in r["counts"].items()) + "." if r["counts"] else "") +
                 (f" Desktop refuses this ({r['refusal']}, docs/design/desktop-refusals.md): caught before writing."
                  if r.get("refusal") else ""))
    fixture_note = "No fixture: nothing points at particular tables."
    involved = []
    if c is not None:
        for p in problems:
            involved += tables_in(c, getattr(p, "where", "") or (p.get("where", "") if isinstance(p, dict) else ""))
    if involved and c is not None:
        from . import synthtwin as TW
        text = None
        try:
            keep = neighbourhood(c, list(dict.fromkeys(involved)))
            text, _ = TW.twin_of(c, source, only=keep)
            leaks = TW.verify(c, text, source)
        except (Exception, SystemExit):                  # noqa: BLE001  v1.13.21: the report is written anyway
            text = None
        if text is None:
            fixture_note = "No fixture: the name-free twin couldn't be made."
        elif leaks:
            fixture_note = "No fixture: the twin still held an original name or literal, so it wasn't written."
        else:
            (d / STOP_FIXTURE).write_text(text, encoding="utf-8")
            fixture_note = (f"Fixture: {STOP_FIXTURE} (a name-free twin of {len(keep)} table(s): the ones that stopped "
                            "and the ones they read). Copied home it becomes a kit test as it is.")
    (d / STOP_JSON).write_text(json.dumps({"stage": stage, "diagnostic": diagnostic, "problems": rows,
                                           "byKind": kinds}, indent=2) + "\n", encoding="utf-8")
    names = [f"{k}. {r['kind']} ({r['stage']}): {w}" for k, (r, p) in enumerate(zip(rows, problems), 1)
             for w in [str(getattr(p, "where", "") or (p.get("where", "") if isinstance(p, dict) else "") or "")] if w]
    nf = root / NAMES_FILE
    if names:                                            # v1.13.21: named on this computer, never in the report
        nf.parent.mkdir(parents=True, exist_ok=True)
        nf.write_text("\n".join(["The last made-up model run's problems, with names. Keep this file on this computer.",
                                 ""] + names) + "\n", encoding="utf-8")
        L += ["", NAMES_WORDS]
    else:
        nf.unlink(missing_ok=True)
    L += ["", fixture_note, ""]
    (d / STOP_MD).write_text("\n".join(L), encoding="utf-8")
    return L


def _plain(p):
    from . import refusals as RF
    if isinstance(p, SP.Stop):
        shape = p.shape.get("tables") if isinstance(p.shape, dict) else None
        out = {"kind": p.kind, "rule": p.rule, "stage": p.stage, "counts": dict(p.counts),
               "shape": "; ".join(", ".join(f"{a} {b}" for a, b in x.items()) for x in shape) if shape else ""}
    else:
        out = {"kind": p.get("kind"), "rule": p.get("rule"), "stage": p.get("stage", "check"),
               "counts": {k: v for k, v in (p.get("counts") or {"count": p.get("count", 1)}).items()},
               "shape": p.get("shape", "")}
    e = RF.lookup(out["kind"])
    if e:                                                # v1.13.15: a Desktop refusal caught before writing
        out["refusal"] = e["id"]
    return out


def read(root):
    f = pathlib.Path(root) / REVIEWS / STOP_MD
    return f.read_text(encoding="utf-8").splitlines() if f.exists() else ["No stop report: the last run didn't stop."]
