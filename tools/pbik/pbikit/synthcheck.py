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
    keys = ("slice", "plannedMeasures", "plannedColumns", "seed", "hints", "dateRange")
    body = {k: g.get(k) for k in keys} | {"contract": S.content_hash(c), "generator": G.GEN_VERSION, "check": 1}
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
        for (t, col), e in lits.items():
            have = (values.get(t) or {}).get(col) or []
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


def _check(c, g, names):
    """Make the rows in memory and run the measures, fixing blanks in `g` (made-up values) up to ROUNDS times.
    Returns (results, fixes)."""
    fixes, results = [], []
    for _ in range(ROUNDS):
        cc = copy.deepcopy(c)
        gg = copy.deepcopy(g)
        G.calculated_tables(cc, gg)
        values = G.generate_values(cc, gg)
        results = DE.run(cc, gg, values, names)
        if not any(r["status"] == "blank" for r in results):
            break
        said = _fix(cc, g, values, results)
        if not said:
            break
        fixes += said
    return results, fixes


def run(root, layout=None, contract=None, write=True, force=False):
    """Generate the made-up rows in memory and run the measures on them, fixing what can be fixed. Returns the result
    {tables, relationships, measures, value, blank, error, unchecked, seconds, results, fixes, lines}."""
    t0 = time.time()
    root = pathlib.Path(root)
    c = copy.deepcopy(contract or S.load_contract(root, need_approval=False))
    gf = S.specs(root) / "generate.json"
    g = S.read_json(gf) or {"seed": 1, "hints": {}, "plannedMeasures": {}, "deviations": []}
    g0 = json.dumps(g, sort_keys=True, default=str)
    S.with_planned_columns(c, g)
    if layout and pathlib.Path(layout).exists():
        sl, _ = S.slice_contract(c, S.read_json(layout), g.get("plannedMeasures"))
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
    if not g.get("dateRange"):
        g["dateRange"] = SV.default_range()
    SV.fit_dates(c, g)
    stamp = _stamp(c, g)
    old = S.read_json(check_file(root))
    if old and old.get("stamp") == stamp and not force:
        return dict(old, cached=True)
    results, fixes = _check(c, g, names)
    count = lambda s: sum(1 for r in results if r["status"] == s)      # noqa: E731
    rels = [r for r in c["relationships"] if S.split_field(r["from"])[0] in sl and S.split_field(r["to"])[0] in sl]
    res = {"stamp": _stamp(c, g), "contractHash": S.content_hash(S.load_contract(root, need_approval=False))
           if contract is None else S.content_hash(contract),
           "tables": len(sl), "relationships": len(rels), "measures": len(results), "value": count("value"),
           "blank": count("blank"), "error": count("error"), "unchecked": count("not checked"),
           "seconds": round(time.time() - t0, 1), "results": results, "fixes": fixes, "skipped": skipped,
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
    return out


def summary_line(root, c):
    """The check's first line for the approval window, when it was made from this contract, else None."""
    x = S.read_json(check_file(root))
    if not x or x.get("contractHash") != S.content_hash(c):
        return None
    return x["lines"][0]


# ---------------------------------------------------------------- v1.13.6: the slice check
def wireframe_refs(path):
    """A layout-like dict of the fields a wireframe names: a layout.json as it is; an HTML wireframe's visible text
    (`Table[Column]`, `[Measure]`, and measure names written out in full, matched against the model later)."""
    p = pathlib.Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        return json.loads(text), None
    import html as H, re
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    attrs = " ".join(re.findall(r'\bdata-(?:field|measure|fields|bind\w*)\s*=\s*"([^"]*)"', body, re.I))
    words = H.unescape(re.sub(r"<[^>]+>", " ", body)) + " " + H.unescape(attrs)
    return {"visuals": [{"bindings": {"Values": [words]}}]}, words


def slice_check(source, measures=None, wireframe=None, out=None):
    """Build only the slice the named measures (or a wireframe's fields) need from a model (a TMDL script, a
    .SemanticModel folder or a model.bim), make its rows in memory and evaluate each measure, picking 2-3 selections
    when needed. Nothing is written and no value is shown: pass / blank / error with the likely cause and the time.
    No report or project needed. Returns {tables, columns, relationships, results, missing, seconds, lines}."""
    t0 = time.time()
    said = []
    c = S.build_contract(source, notes=said.append)
    if wireframe:
        layout, words = wireframe_refs(wireframe)
        if words is not None:                        # measure names written out in an HTML wireframe
            low = " " + " ".join(words.split()).casefold() + " "
            named = [m for tb in c["tables"].values() for m in tb["measures"]
                     if f" {m.casefold()} " in low or f"[{m.casefold()}]" in low]
            layout["visuals"].append({"bindings": {"Values": [f"[{m}]" for m in named]}})
    else:
        layout = {"visuals": [{"bindings": {"Values": [f"[{m.strip().strip('[]')}]" for m in measures or []]}}]}
    sl, missing = S.slice_contract(c, layout)
    if wireframe and words is not None:
        missing = []                                 # prose in a wireframe is not a list of fields
    top = [m for t, e in sl.items() for m in e["measures"]]
    if measures:
        want = {m.strip().strip("[]").casefold() for m in measures}
        top = [m for m in top if m.casefold() in want]
    else:
        ix = S.Index(c)
        hits = [ix.resolve(t, n) for t, n in S.layout_refs(layout)]
        want = {h[2].casefold() for h in hits if h and h[0] == "measure"}
        top = [m for m in top if m.casefold() in want]
    g = {"seed": 1, "hints": {}, "plannedMeasures": {}, "deviations": [], "slice": sl, "dateRange": SV.default_range()}
    SV.fit_dates(c, g)
    results, fixes = _check(c, g, top) if top else ([], [])
    rels = [r for r in c["relationships"] if S.split_field(r["from"])[0] in sl and S.split_field(r["to"])[0] in sl]
    res = {"model": c["model"], "tables": len(sl), "modelTables": len(c["tables"]),
           "columns": sum(len(e["columns"]) for e in sl.values()), "relationships": len(rels),
           "results": results, "fixes": fixes, "missing": missing, "seconds": round(time.time() - t0, 1)}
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
        out.append(f"not found   {x}: not in the model")
    return out
