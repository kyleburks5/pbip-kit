"""v1.13.5: check the made-up model before anyone approves it (docs/design/synth-to-live.md).

After the made-up rows are generated, every measure the report uses (before a plan exists: every measure of the
model) runs on them locally (daxeval). A blank or failing measure is fixed in the made-up data where the cause can be
read (a filter value missing from its column, a year outside the dates) and checked again, before the approval
window opens: one approval, not one per fix. Fixes go to generate.json (made-up values), never to the approved
description of the model. The result is kept in design/specs/synth-check.json, so an unchanged model isn't checked
twice, and said in plain words: tables built, relationships copied, measures checked, time taken.
"""
import copy, datetime as dt, json, pathlib, time

from . import synth as S, synthgen as G, synthvalues as SV, daxeval as DE

CHECK_FILE = "synth-check.json"
ROUNDS = 3


def check_file(root):
    return S.specs(root) / CHECK_FILE


def _whole_slice(c):
    return {t: {"columns": list(e["columns"]), "measures": list(e["measures"])} for t, e in c["tables"].items()}


def _stamp(c, g):
    keys = ("slice", "plannedMeasures", "plannedColumns", "seed", "hints", "dateRange", "rowsPerYear", "maxTableRows",
            "filterValues")
    body = {k: g.get(k) for k in keys} | {"contract": S.content_hash(c), "generator": G.GEN_VERSION, "check": 2}
    import hashlib
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _fix(c, g, values, results):
    """Fixes in generate.json for blank measures, when the cause can be read: a filter value missing from its column
    (added to the column's values) or a year outside the dates (the range widened by a year). Returns plain lines."""
    said = []
    for r in results:
        if r["status"] != "blank":
            continue
        expr = next((tb["measures"][m]["expression"] for tb in c["tables"].values() for m in tb.get("measures", {})
                     if m.casefold() == r["measure"].casefold()), None) or \
            (g.get("plannedMeasures", {}).get(r["measure"]) or {}).get("expression")
        lits, _ = SV.filter_literals(c, [("m", expr or "")], list(g["slice"]))
        one_keys = {S.split_field(x["to"]) for x in c.get("relationships") or []}
        for (t, col), e in lits.items():
            have = (values.get(t) or {}).get(col) or []
            ctype = ((c["tables"].get(t) or {}).get("columns", {}).get(col) or {}).get("type") or "string"
            if ctype != "string" or (t, col) in one_keys:  # v1.13.14: never a word in a number column, never a
                continue                                   # lookup's key (a drawn value would repeat it)
            miss = [v for v in e["values"] if isinstance(v, str) and v not in have]
            hint = g.setdefault("hints", {}).setdefault(t, {})
            if miss and have and not (c["tables"][t].get("rows")):
                pool = list(dict.fromkeys((hint.get("values") or {}).get(col) or list(dict.fromkeys(have))))[:20]
                hint.setdefault("values", {})[col] = list(dict.fromkeys(miss + pool))
                said.append(f"{t}[{col}] now has {', '.join(miss[:3])} ({r['measure']} filters on it)")
        years = SV.literal_years([("m", expr or "")])
        a, b = (dt.date.fromisoformat(x) for x in g.get("dateRange") or SV.default_range())
        if years and min(years) < a.year and b.year - min(years) < 10 and not g.get("dateRangeSet"):
            g["dateRange"] = [dt.date(min(years), 1, 1).isoformat(), b.isoformat()]
            said.append(f"dates now start in {min(years)} ({r['measure']} names that year)")
    return said


TIME_LIMIT_S = 300          # v1.13.7: the whole model step (slice, generate, check, fix) stops at 5 minutes


def _check(c, g, names, deadline=None, reuse=None, keep=None):
    """Make the rows in memory and run the measures, fixing blanks in `g` (made-up values) up to ROUNDS times.
    `reuse` {measure: result}: results still valid (their key unchanged), not run again. Stops at `deadline`
    (time.monotonic()). Returns (results, fixes, limits): limits are plain lines for every limit reached. `keep`, a
    dict, is given the last made-up rows (values, c, g) for the load check (v1.13.9)."""
    fixes, results, limits = [], [], []
    reuse = dict(reuse or {})
    todo = [n for n in names if n not in reuse]
    if not todo:
        return [reuse[n] for n in names], fixes, limits
    for k in range(ROUNDS):
        cc = copy.deepcopy(c)
        gg = copy.deepcopy(g)
        G.calculated_tables(cc, gg)
        values = G.generate_values(cc, gg)
        if keep is not None:
            keep.update(values=values, c=cc, g=gg)
        got = {r["measure"]: r for r in DE.run(cc, gg, values, todo, deadline)}
        results = [reuse.get(n) or got[n] for n in names]
        if not any(r["status"] == "blank" and not r.get("limit") for r in got.values()):
            break
        if deadline is not None and time.monotonic() > deadline:
            limits.append("the time limit stopped the automatic fixes")
            break
        said = _fix(cc, g, values, list(got.values()))
        if not said:
            break
        fixes += said
        if k == ROUNDS - 1:
            left = [r["measure"] for r in got.values() if r["status"] == "blank"]
            limits.append(f"{ROUNDS} automatic fix rounds used (the limit)" + (f"; still blank: {', '.join(left)}"
                                                                                if left else ""))
            cc = copy.deepcopy(c)                       # the last fix, checked once more (no further fix)
            gg = copy.deepcopy(g)
            G.calculated_tables(cc, gg)
            values = G.generate_values(cc, gg)
            if keep is not None:
                keep.update(values=values, c=cc, g=gg)
            got = {r["measure"]: r for r in DE.run(cc, gg, values, todo, deadline)}
            results = [reuse.get(n) or got[n] for n in names]
    if any(r.get("why") == DE.TIME_LIMIT for r in results):
        n = sum(1 for r in results if r.get("why") == DE.TIME_LIMIT)
        limits.append(f"the {TIME_LIMIT_S // 60}-minute limit was reached: {n} measure(s) left unchecked")
    if any(r.get("limit") for r in results):
        limits.append(f"the selection cap ({DE.COMBO_MAX_TRIES:,} combinations a measure) was reached")
    return results, fixes, list(dict.fromkeys(limits))


def measure_keys(c, g, names, deps=None):
    """v1.13.7, rebuild only what changed: {measure: key}. A key changes when the measure's own DAX (or a measure,
    column or table it reaches) changes, or when the made-up rows it can see change (the slice's columns, hints,
    seed, dates, the filter values the model names, the generator). An unchanged key reuses the last result."""
    import hashlib
    planned = g.get("plannedMeasures") or {}
    lits, _ = SV.filter_literals(c, SV.model_exprs(c, g), list(g.get("slice") or c["tables"]))
    common = {"slice": {t: e["columns"] for t, e in (g.get("slice") or {}).items()}, "hints": g.get("hints"),
              "seed": g.get("seed"), "dates": g.get("dateRange"), "gen": G.GEN_VERSION, "rels": c["relationships"],
              "lits": sorted([f"{t}[{col}]", e["values"], e["nums"]] for (t, col), e in lits.items()),
              "planned": g.get("plannedColumns")}
    out = {}
    for n in names:
        sl, _ = S.slice_contract(c, {"visuals": [{"bindings": {"Values": [f"[{n}]"]}}]}, planned, deps)
        body = {"common": common, "closure": sl, "dax": sorted(
            [t, m, (c["tables"].get(t, {}).get("measures", {}).get(m) or planned.get(m) or {}).get("expression")]
            for t, e in sl.items() for m in e["measures"]),
            "cols": sorted([t, x, c["tables"][t]["columns"].get(x)] for t, e in sl.items() if t in c["tables"]
                           for x in e["columns"])}
        out[n] = hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return out


def run(root, layout=None, contract=None, write=True, force=False, deadline=None, engine=True):
    """Generate the made-up rows in memory and run the measures on them, fixing what can be fixed. Returns the result
    {tables, relationships, measures, value, blank, error, unchecked, seconds, results, fixes, limits, dependencies,
    reused, lines}. v1.13.7: the slice follows the engine's dependency map when Desktop is open (else the DAX text,
    said); measures whose key is unchanged since the last check are not run again; hard limits (3 fix rounds, the
    time limit, the selection cap) stop the check and are listed, never looped."""
    t0 = time.time()
    deadline = deadline if deadline is not None else time.monotonic() + TIME_LIMIT_S
    root = pathlib.Path(root)
    c = copy.deepcopy(contract or S.load_contract(root, need_approval=False))
    gf = S.specs(root) / "generate.json"
    g = S.read_json(gf) or {"seed": 1, "hints": {}, "plannedMeasures": {}, "deviations": []}
    g0 = json.dumps(g, sort_keys=True, default=str)
    g["_root"] = str(root)                           # v1.13.17: where the rows' script is (the one-run pipeline)
    S.with_planned_columns(c, g)
    dep = {"method": "whole model", "deps": None}
    if layout and pathlib.Path(layout).exists():     # v1.13.9: report-level measures checked like planned ones
        g["plannedMeasures"] = S.with_report_measures(root, S.read_json(layout), c, g.get("plannedMeasures"))
        if engine:
            from . import enginedeps as E           # v1.13.9: the limit scales with the model, within the deadline
            dep = S.deps_for(c, g.get("plannedMeasures"),
                             timeout=max(5, min(E.timeout_for(c), int(deadline - time.monotonic()))))
        sl, _ = S.slice_contract(c, S.read_json(layout), g.get("plannedMeasures"), dep.get("deps"))
        names = [m for e in sl.values() for m in e["measures"]]
    else:                                            # before a plan: the whole model, every measure
        sl = _whole_slice(c)
        names = [m for e in c["tables"].values() for m in e["measures"]]
    dropped = set()
    for f in c["flags"]:
        if f.get("resolution") == "drop" and f.get("table") in sl:
            sl.pop(f.get("table"), None)
            dropped.add(f.get("table"))
    names = [m for m in names if any(m in e["measures"] for e in sl.values())]
    skipped = skipped_measures(c, g, sl, names, dropped)
    g["slice"] = sl
    if layout and pathlib.Path(layout).exists():     # v1.13.9: the values the layout's filters keep are made
        fv = {k: v for k, v in S.layout_filter_values(c, S.read_json(layout)).items() if S.split_field(k)[0] in sl}
        if fv:
            g["filterValues"] = fv
        else:
            g.pop("filterValues", None)
    if not g.get("dateRange"):
        g["dateRange"] = SV.default_range()
    SV.fit_dates(c, g)
    stamp = _stamp(c, g)
    old = S.read_json(check_file(root))
    if old and old.get("stamp") == stamp and not force:
        return dict(old, cached=True)
    keys = measure_keys(c, g, names, dep.get("deps"))
    reuse = {} if force or not old else {
        r["measure"]: dict(r, reused=True) for r in old.get("results", [])
        if r["status"] == "value" and (old.get("keys") or {}).get(r["measure"]) == keys.get(r["measure"])}
    keep = {}
    try:
        results, fixes, limits = _check(c, g, names, deadline, reuse, keep)
        load = load_of(c, g, keep)                   # v1.13.9: the rows the way Desktop loads them
    except S.ContractError as e:                     # v1.13.17: the one-run pipeline stopped, by name: listed as
        results, fixes, limits = [], [], []          # a hard error (it blocks approval), never a crash
        load, keep = {"errors": [str(e)], "kinds": {}, "said": [], "slow": []}, {}
    sels = selections_of(keep, layout) if keep else []   # v1.13.9: every slicer lists values and changes a number
    count = lambda s: sum(1 for r in results if r["status"] == s)      # noqa: E731
    rels = [r for r in c["relationships"] if S.split_field(r["from"])[0] in sl and S.split_field(r["to"])[0] in sl]
    res = {"stamp": _stamp(c, g), "contractHash": S.content_hash(S.load_contract(root, need_approval=False))
           if contract is None else S.content_hash(contract),
           "tables": len(sl), "relationships": len(rels), "measures": len(results), "value": count("value"),
           "blank": count("blank"), "error": count("error"), "unchecked": count("not checked"),
           "seconds": round(time.time() - t0, 1), "results": results, "fixes": fixes, "skipped": skipped,
           "limits": limits, "dependencies": dep["method"], "dependencyNote": _dep_line(dep),
           "reused": sum(1 for r in results if r.get("reused")), "keys": keys, "load": load, "selections": sels,
           "scope": "report" if layout and pathlib.Path(layout).exists() else "model"}
    res["lines"] = lines(res)
    if write:
        if fixes:                                    # the fixes are made-up values: generate.json, never the contract
            saved = S.read_json(gf) or {"seed": 1, "plannedMeasures": {}, "deviations": []}
            saved["hints"], saved["dateRange"] = g.get("hints", {}), g["dateRange"]
            if json.dumps(saved, sort_keys=True, default=str) != g0:
                S.write_json(gf, saved)
        S.write_json(check_file(root), {k: v for k, v in res.items()})
    return res


def load_of(c, g, keep):
    """v1.13.9: {errors, said, slow} of the load check on the made-up rows (made again when every measure was reused)."""
    if "values" not in keep:
        cc, gg = copy.deepcopy(c), copy.deepcopy(g)
        G.calculated_tables(cc, gg)
        keep.update(values=G.generate_values(cc, gg), c=cc, g=gg)
    got = G.load_check(keep["c"], keep["g"], keep["values"])
    return {"errors": got["errors"], "kinds": got.get("kinds") or {}, "said": got["said"], "slow": got["slow"]}


def load_errors(root, c):
    """v1.13.14: the load check's hard errors for contract c ({errors, kinds}): from the last check when it was made
    from this contract, else the load check run now (the report's slice when there is a layout, else the whole
    model). Every hard error blocks approval; warnings never do."""
    from . import synthrun as SR                     # v1.13.15: a one-run build of this contract decides
    run_ = SR.blocking(root, c)
    if run_ is not None:
        return {"errors": run_["errors"] + (["collect-all is diagnostic only and is never approved"]
                                            if run_["diagnostic"] else []), "kinds": run_["kinds"]}
    x = S.read_json(check_file(root))
    if x and x.get("contractHash") == S.content_hash(c) and "load" in x:
        load = x.get("load") or {}
        return {"errors": list(load.get("errors") or []), "kinds": dict(load.get("kinds") or {})}
    lay = S.specs(root) / "layout.json"
    try:
        res = run(root, lay if lay.exists() else None, contract=c, write=False, engine=False, force=True)
    except S.ContractError as e:                     # the made-up rows can't be made: said, and it blocks too
        return {"errors": [str(e)], "kinds": {}}
    load = res.get("load") or {}
    return {"errors": list(load.get("errors") or []), "kinds": dict(load.get("kinds") or {})}


def blocked_lines(load):
    """v1.13.14: the window's and the refusal's words when the made-up model would not load."""
    from . import synthload as SL
    errs = load.get("errors") or []
    if not errs:
        return []
    return [f"This can't be approved yet: the made-up model would not load in Desktop, "
            f"{SL.counts_line(errs, load.get('kinds'))}. Each is listed below; fix them and prepare it again."]


def selections_of(keep, layout):
    """v1.13.9: the selections check (synthselect.py) on the made-up rows, for the layout's slicers."""
    if not layout or not pathlib.Path(layout).exists():
        return []
    from . import synthselect as SS
    try:
        lay = S.read_json(layout)
        return SS.check(keep["c"], keep["g"], keep["values"], lay) +             SS.extra_row_check(keep["c"], keep["g"], keep["values"], lay)     # v1.13.11
    except Exception as e:                           # noqa: BLE001  said, never a stop
        return [{"visual": None, "field": None, "listed": 0, "changes": None,
                 "why": f"the selections check didn't run ({e})"}]


def _dep_line(dep):
    if dep["method"] == "whole model":
        return None
    from . import enginedeps as E
    return E.said(dep)


def skipped_measures(c, g, sl, names, dropped=()):
    """v1.13.6: [{measure, why}] for every model (and planned) measure the check didn't run, with the reason, so a
    skipped measure is never taken for a blank one."""
    done = {n.casefold() for n in names}
    out = []
    for t, tb in c["tables"].items():
        for m in tb.get("measures", {}):
            if m.casefold() in done:
                continue
            why = ("its table is left out of the made-up model" if t in dropped
                   else "not used by the report")
            out.append({"measure": m, "why": why})
    for m in (g.get("plannedMeasures") or {}):
        if m.casefold() not in done and not any(x["measure"].casefold() == m.casefold() for x in out):
            out.append({"measure": m, "why": "planned, not used by the report"})
    return out


def lines(res):
    """The result in plain words."""
    pl = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")             # noqa: E731
    head = (f"Made-up model: {pl(res['tables'], 'table')} built, {pl(res['relationships'], 'relationship')} copied, "
            f"{pl(res['measures'], 'measure')} checked")
    bad = res["blank"] + res["error"]
    if not res["measures"]:
        head += ""
    elif not bad and not res["unchecked"]:
        head += ": all return a value"
    elif not bad:
        head += f": {res['value']} return a value, {res['unchecked']} not checked here"
    else:
        head += f": {res['value']} return a value, {bad} don't"
    skipped = res.get("skipped") or []
    if skipped:
        head += f", {pl(len(skipped), 'measure')} skipped"
    out = [head + f" ({res['seconds']} s)."]
    for x in res.get("fixes", []):
        out.append(f"Fixed in the made-up data: {x}.")
    for r in res["results"]:
        if r["status"] == "value" and " and " in (r.get("when") or ""):     # v1.13.6: needs picks together
            out.append(f"{r['measure']} returns a value when {r['when']} (picked together).")
        if r["status"] == "blank":
            out.append(f"{r['measure']} is blank: {r.get('why') or DE.UNKNOWN_CAUSE}.")
        elif r["status"] == "error":
            out.append(f"{r['measure']} fails: {r.get('why', '')}.")
        elif r["status"] == "not checked":
            out.append(f"{r['measure']} not checked here: it {r.get('why', '')}.")
    load = res.get("load") or {}
    for x in load.get("errors") or []:               # v1.13.9: what Desktop would refuse, before anyone approves
        out.append(f"Desktop would refuse the made-up model: {x}.")
    out += [x if x.endswith(".") else x + "." for x in load.get("said") or []]
    from . import synthselect as SS
    out += SS.lines(res.get("selections") or [])
    by = {}
    for x in skipped:                                # v1.13.6: skipped, never confused with blank
        by.setdefault(x["why"], []).append(x["measure"])
    for why, ms in by.items():
        out.append(f"Skipped (not blank, not checked): {', '.join(ms)}. Reason: {why}.")
    return out


def problem_lines(res):
    """v1.13.6, never silent: the measures still without a value after the automatic fixes, said plainly for the
    approval window ("2 measures may show blank: X, Y. Reason: ..."), one line per reason."""
    pl = lambda n: f"{n} measure" + ("" if n == 1 else "s")               # noqa: E731
    out = []
    for status, says in (("blank", "may show blank"), ("error", "may not work"),
                         ("not checked", "couldn't be checked here")):
        by = {}
        for r in res.get("results", []):
            if r["status"] == status:
                why = r.get("why") or DE.UNKNOWN_CAUSE
                by.setdefault(f"it {why}" if status == "not checked" else why, []).append(r["measure"])
        for why, ms in by.items():
            out.append(f"{pl(len(ms))} {says}: {', '.join(ms)}. Reason: {why}.")
    load = res.get("load") or {}
    for x in load.get("errors") or []:               # v1.13.9: never approved without saying it
        out.append(f"The made-up model would not load in Desktop: {x}.")
    if load.get("slow"):
        out += [x for x in load.get("said") or [] if x.startswith("Expected open size")]
    for r in res.get("selections") or []:          # v1.13.9: a slicer that lists nothing or changes nothing
        if r.get("why"):
            out.append(f"Slicer {r['visual']} ({r['field']}) may not work: {r['why']}.")
    open_ = [r for r in res.get("selections") or [] if r.get("unchecked")]
    if open_:                                       # v1.13.14: not checked is said as such, with the count
        out.append(f"{len(open_)} slicer{'s' if len(open_) != 1 else ''} couldn't be checked here (not a fault): "
                   + "; ".join(f"{r['visual']} ({r['field']}): {r['unchecked']}" for r in open_) + ".")
    return out


def summary_line(root, c):
    """The check's first line for the approval window, when it was made from this contract, else None."""
    x = S.read_json(check_file(root))
    if not x or x.get("contractHash") != S.content_hash(c):
        return None
    return x["lines"][0]


# ---------------------------------------------------------------- v1.13.7: the one model step
def make(root, layout=None, name=None, force=False, limit_s=TIME_LIMIT_S):
    """Slice, generate, check and fix as one step: the agent reads only its short lines, never steps through DAX.
    Runs the check (engine dependencies, made-up rows in memory, up to 3 fix rounds, reuse of unchanged measures),
    then, with `name` and an approved contract, writes <name>.SemanticModel once from the fixed values (only when what
    it is made from changed). Everything stops at `limit_s` seconds and lists what's left. Records the time in the
    project log. Returns the check result with `lines` (short_lines) and `written`."""
    t0 = time.time()
    deadline = time.monotonic() + limit_s
    root = pathlib.Path(root)
    res = run(root, layout, force=force, deadline=deadline)
    res = dict(res, limits=list(res.get("limits") or []))
    written = None
    if name and layout and pathlib.Path(layout).exists():
        try:
            S.load_contract(root)                   # approved, else nothing is written
            if time.monotonic() > deadline:
                res["limits"].append(f"the {limit_s // 60}-minute limit was reached before the model was written")
            else:
                folder = root / f"{name}.SemanticModel"
                from . import dataclass_ as DC
                if folder.exists() and not DC.is_synthetic(folder):
                    written = "not written: that folder is the person's own model"
                else:
                    g, missing = S.slice_(root, layout)
                    f = folder / "definition" / "model.tmdl"
                    stamp = G.plan_stamp(S.read_json(S.specs(root) / "generate.json", {}))
                    if missing:
                        written = "not written: the plan uses fields the model doesn't have: " + ", ".join(missing)
                    elif f.exists() and f"{G.PLAN_MARK} = {stamp}" in f.read_text(encoding="utf-8"):
                        written = "unchanged"
                    else:
                        if folder.exists():          # v1.13.9: a rewrite is said first, with its reason
                            res["announce"] = G.announce_line(name, G.rewrite_reasons(
                                root, S.read_json(S.specs(root) / "generate.json", {})))
                        G.generate(root, name)
                        errs, _ = G.verify(root, folder)
                        written = "written" if not errs else ("written, but it doesn't match the contract: "
                                                                + "; ".join(errs[:3]))
                        if not errs:
                            res["afterWrite"] = G.after_write(root)
        except S.ContractError as e:
            written = f"not written: {e}"
    res["seconds"] = round(time.time() - t0, 1)
    res["written"] = written
    res["lines"] = ([res["announce"]] if res.get("announce") else []) + short_lines(res) + \
        ([] if written in (None, "written", "unchanged") else [f"model: {written}"]) + \
        [x for x in res.get("afterWrite") or [] if x.startswith("after the write")]
    try:
        from . import selfhelp as SH
        SH.EXTRA.update({"seconds": res["seconds"], "tables": res["tables"], "relationships": res["relationships"],
                         "measures": res["measures"], "ok": res["value"], "blank": res["blank"],
                         "error": res["error"], "unchecked": res["unchecked"], "reused": res.get("reused", 0),
                         "dependencies": res.get("dependencies"), "limits": len(res["limits"])})
    except Exception:                                 # noqa: BLE001  the log never breaks the step
        pass
    return res


# ---------------------------------------------------------------- v1.13.6: the slice check
def wireframe_refs(path):
    """A layout-like dict of the fields a wireframe names: a layout.json as it is; an HTML wireframe's visible text
    (`Table[Column]`, `[Measure]`, and measure names written out in full, matched against the model later)."""
    p = pathlib.Path(path)
    if p.is_dir():                                   # v1.13.9: a report folder (its fields and report-level measures)
        from . import fromreport as FR
        return FR.from_report(p)[0], None
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        return json.loads(text), None
    import html as H, re
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    attrs = " ".join(re.findall(r'\bdata-(?:field|measure|fields|bind\w*)\s*=\s*"([^"]*)"', body, re.I))
    words = H.unescape(re.sub(r"<[^>]+>", " ", body)) + " " + H.unescape(attrs)
    return {"visuals": [{"bindings": {"Values": [words]}}]}, words


def slice_check(source, measures=None, wireframe=None, out=None, engine=True):
    """Build only the slice the named measures (or a wireframe's fields) need from a model (a TMDL script, a
    .SemanticModel folder or a model.bim), make its rows in memory and evaluate each measure, picking 2-3 selections
    when needed. Nothing is written and no value is shown: pass / blank / error with the likely cause and the time.
    No report or project needed. Returns {tables, columns, relationships, results, missing, seconds, lines}."""
    t0 = time.time()
    deadline = time.monotonic() + TIME_LIMIT_S
    said = []
    c = S.build_contract(source, notes=said.append)
    from . import synthdates as SD                   # v1.13.17: no person to tick the date box here: checked as if
    if SD.question(c) and SD.chosen(c) is None:      # ticked, and said (the approval window still asks)
        SD.record(c, True)
        cols = ", ".join(f"{x['table']}[{x['column']}]" for x in c["datePlaceholders"]["columns"])
        said.append(f"checked as if the date box were ticked ({cols} from the date); the approval window asks")
    dep = S.deps_for(c) if engine else {"method": "text", "deps": None, "why": "the engine route wasn't asked for"}
    if wireframe:
        layout, words = wireframe_refs(wireframe)
        if words is not None:                        # measure names written out in an HTML wireframe
            low = " " + " ".join(words.split()).casefold() + " "
            named = [m for tb in c["tables"].values() for m in tb["measures"]
                     if f" {m.casefold()} " in low or f"[{m.casefold()}]" in low]
            layout["visuals"].append({"bindings": {"Values": [f"[{m}]" for m in named]}})
    else:
        layout = {"visuals": [{"bindings": {"Values": [f"[{m.strip().strip('[]')}]" for m in measures or []]}}]}
    planned = S.report_measures(None, layout, c)     # v1.13.9: report-level measures are followed into the model
    if planned and engine:
        dep = S.deps_for(c, planned)
    sl, missing = S.slice_contract(c, layout, planned, dep.get("deps"))
    if wireframe and words is not None:
        missing = []                                 # prose in a wireframe is not a list of fields
    top = [m for t, e in sl.items() for m in e["measures"]]
    if measures:
        want = {m.strip().strip("[]").casefold() for m in measures}
        top = [m for m in top if m.casefold() in want]
    else:
        ix = S.Index(c, planned)
        hits = [ix.resolve(t, n) for t, n in S.layout_refs(layout)]
        want = {h[2].casefold() for h in hits if h and h[0] in ("measure", "planned")}
        top = [m for m in top if m.casefold() in want]
    g = {"seed": 1, "hints": {}, "plannedMeasures": planned, "deviations": [], "slice": sl,
         "dateRange": SV.default_range()}
    SV.fit_dates(c, g)
    results, fixes, limits = _check(c, g, top, deadline) if top else ([], [], [])
    rels = [r for r in c["relationships"] if S.split_field(r["from"])[0] in sl and S.split_field(r["to"])[0] in sl]
    res = {"model": c["model"], "tables": len(sl), "modelTables": len(c["tables"]),
           "columns": sum(len(e["columns"]) for e in sl.values()), "relationships": len(rels),
           "results": results, "fixes": fixes, "missing": missing, "seconds": round(time.time() - t0, 1),
           "limits": limits, "dependencies": dep["method"], "dependencyNote": _dep_line(dep)}
    res["lines"] = slice_lines(res) + said
    return res


def slice_lines(res):
    pl = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")             # noqa: E731
    n = {s: sum(1 for r in res["results"] if r["status"] == s) for s in ("value", "blank", "error", "not checked")}
    out = [f"Slice of {res['model']}: {pl(res['tables'], 'table')} of {res['modelTables']}, "
           f"{pl(res['columns'], 'column')}, {pl(res['relationships'], 'relationship')}; "
           f"{pl(len(res['results']), 'measure')} checked: {n['value']} pass, {n['blank']} blank, {n['error']} error"
           + (f", {n['not checked']} not checked here" if n["not checked"] else "") + f" ({res['seconds']} s)."]
    for x in res["fixes"]:
        out.append(f"Fixed in the made-up data: {x}.")
    word = {"value": "pass", "blank": "blank", "error": "error", "not checked": "not checked"}
    for r in res["results"]:
        line = f"{word[r['status']]:11} {r['measure']} ({r.get('seconds', 0):.2f} s)"
        if r["status"] == "value" and r.get("when"):
            line += f": when {r['when']}"
        elif r["status"] == "blank":
            line += f": likely cause: {r.get('why') or DE.UNKNOWN_CAUSE}"
        elif r["status"] == "error":
            line += f": likely cause: {r.get('why') or DE.UNKNOWN_CAUSE}"
        elif r["status"] == "not checked":
            line += f": it {r.get('why', '')}"
        out.append(line)
    for x in res["missing"]:
        out.append(f"not found   {x}: in neither the report nor the model")
    for x in res.get("limits") or []:
        out.append(f"limit       {x}")
    if res.get("dependencyNote"):
        out.append(res["dependencyNote"])
    return out


def short_lines(res):
    """v1.13.7: one short summary line (tables, relationships, measures OK / blank, time, how dependencies were read),
    then details for failures only: blank, failing and unchecked measures, and every limit reached."""
    n = {s: sum(1 for r in res["results"] if r["status"] == s) for s in ("value", "blank", "error", "not checked")}
    pl = lambda k, w: f"{k} {w}" + ("" if k == 1 else "s")             # noqa: E731
    how = {"engine": "engine", "engine-dmv": "engine", "text": "DAX text", "whole model": "whole model"}.get(
        res.get("dependencies"), res.get("dependencies") or "DAX text")
    head = (f"Made-up model: {pl(res['tables'], 'table')}, {pl(res['relationships'], 'relationship')}; "
            f"{pl(len(res['results']), 'measure')}: {n['value']} OK, {n['blank']} blank, {n['error']} error"
            + (f", {n['not checked']} not checked" if n["not checked"] else "")
            + f" ({res['seconds']} s; dependencies: {how}"
            + (f"; {res['reused']} reused" if res.get("reused") else "") + ").")
    out = [head]
    for r in res["results"]:
        if r["status"] == "blank":
            out.append(f"blank: {r['measure']}: {r.get('why') or DE.UNKNOWN_CAUSE}")
        elif r["status"] == "error":
            out.append(f"error: {r['measure']}: {r.get('why') or DE.UNKNOWN_CAUSE}")
        elif r["status"] == "not checked":
            out.append(f"not checked: {r['measure']}: {r.get('why') or ''}")
    for x in res.get("missing") or []:
        out.append(f"not found: {x}")
    for x in res.get("limits") or []:
        out.append(f"limit: {x}")
    load = res.get("load") or {}
    for x in load.get("errors") or []:               # v1.13.9: the load check's refusals, then a slow open
        out.append(f"won't load: {x}")
    for r in res.get("selections") or []:
        if r.get("why"):
            out.append(f"slicer: {r['visual']} ({r['field']}): {r['why']}")
        elif r.get("unchecked"):                    # v1.13.14
            out.append(f"slicer not checked: {r['visual']} ({r['field']}): {r['unchecked']}")
    if load.get("slow"):
        out += [x for x in load.get("said") or [] if x.startswith("Expected open size")]
    if res.get("dependencies") == "text" and res.get("dependencyNote") and "turned off" not in res["dependencyNote"]:
        out.append(res["dependencyNote"])          # why the engine wasn't used (Desktop closed, an old engine)
    return out
