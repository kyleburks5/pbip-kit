"""v1.13.15: the invariants of a made-up model, checked before the approval window and reported together.

Every one is measured on the rows the build made (synthpipe.build) and the script's own definition (the contract):

  keys found      every relationship's many-side keys exist on its one side;
  one side unique the one side's keys are unique and not blank;
  key types       the two sides of a join are a pair Desktop joins (KEY_PAIRS below);
  column types    every column's values fit the type the script states;
  DAX tables      every calculated table built every column the script declares, each of its declared type;
  sort order      a sort-by column is there, isn't the column itself, and isn't sorted by it or made from it
                  (v1.13.21, Desktop tests: a label repeated with different sort values is accepted);
  size            every table at or under the ceiling, except the tables the script fixes (synthpipe rule 2).

Keys found (v1.13.16, review 3): a hard rule for every key the kit makes. A many-side key the engine builds (a
calculated column, or a column of a calculated table) comes from the script's own formula: when some of its keys
aren't on the one side, that is a counted warning ("N keys don't match; Desktop adds a blank row"), not a stop,
because Desktop accepts the model and shows those rows under a blank one-side row.

A table that couldn't be made (collect-all only, v1.13.21) is left empty and is a problem of its own: the joins that
touch it, or a DAX table that reads it, aren't checked for keys, so one failure is never listed as several.

Any violation is a hard error: the approval window opens with no Yes. Each violation has a kind, the rule in plain
words, a count, and (for this machine only) where it is; reports that leave the machine use the kind and counts only.
"""
from . import synthpipe as SP

KINDS = {
    "keys found": "every key on the many side of a relationship must exist on its one side",
    "one side unique": "the one side of a relationship must have unique, non-blank keys",
    "key types": "the two columns of a relationship must be types Desktop joins: any two number types except "
                 "fixed decimal (only with fixed decimal), text only with text, and whole number with text",
    "column types": "every value must fit the type the script gives its column",
    "DAX table columns": "a calculated table must build every column the script declares, of its declared type",
    "sort order": "a column must be sorted by another column of its table, one that is there and isn't sorted by it in "
                  "turn (a label repeated with different sort values is fine)",
    "size": f"no made-up table may have more than {SP.CEILING:,} rows unless the script fixes its size",
}
# v1.13.21: what Desktop opens but can never use (not a refusal, so not in the refusal catalogue): a stop all the same
STOPS = {
    "sort made from its label": "a sort column is worked out from the column it sorts, so Desktop can't work the table "
                                "out: it opens, but the table never fills",
}
SORT_KINDS = {"sort": "sort order", "sort-loop": "sort made from its label"}      # synthload.sort_problems
NUMBER = {"int64", "double"}
ENGINE_KEYS = "engine keys don't match"


def engine_built(c, plan, t, x):
    """True when column x of table t is built by the engine from the script's formula (a calculated column, or any
    column of a calculated table), never made by the kit."""
    col = ((c["tables"].get(t) or {}).get("columns") or {}).get(x) or {}
    return bool(col.get("expression")) or plan.kinds.get(t) == SP.CALC


def engine_warning(n, where):
    return {"kind": ENGINE_KEYS, "line": f"{n} keys don't match; Desktop adds a blank row", "where": where, "count": n}


def pair_ok(a, b):
    """The key type pairs (v1.13.13 Desktop tests): any pair of whole and decimal numbers; fixed decimal only with fixed
    decimal; text only with text, or with a whole number."""
    if a == b:
        return True
    if "decimal" in (a, b):
        return False
    if {a, b} <= NUMBER:
        return True
    return {a, b} == {"int64", "string"}


def _jk(v):
    from .daxeval import jk
    return jk(v)


def _column(c, vals, t, x, cache):
    """A column's values: made, built by the engine, or a calculated column worked out by the local evaluator."""
    if x in (vals.get(t) or {}):
        return vals[t][x]
    col = (c["tables"].get(t) or {}).get("columns", {}).get(x) or {}
    if col.get("expression") and t in vals:
        if t not in cache:
            g = {"slice": SP.whole_slice(c)}
            cache[t] = SP.LocalEngine().columns(c, g, vals, t)
        return cache[t].get(x)
    return None


def check(c, vals, plan):
    """{"violations": [{kind, rule, where, count}], "counts": {...}} (every violation at once)."""
    out, cache, warn = [], {}, []
    counts = {"relationships": 0, "keys checked": 0, "tables": 0, "columns": 0, "fixed by the script": 0}

    def bad(kind, where, n=1):
        out.append({"kind": kind, "rule": KINDS.get(kind) or STOPS[kind], "where": where, "count": n})

    empty = SP.not_made(c, plan)
    for ft, fc, tt, tc, r in SP.relations(c):
        counts["relationships"] += 1
        a = c["tables"][ft]["columns"].get(fc, {}).get("type")
        b = c["tables"][tt]["columns"].get(tc, {}).get("type")
        if not pair_ok(a, b):
            bad("key types", f"{ft}[{fc}] ({a}) -> {tt}[{tc}] ({b})")
        if ft in empty or tt in empty:
            continue
        many = _column(c, vals, ft, fc, cache)
        one = _column(c, vals, tt, tc, cache)
        if many is None or one is None:
            if ft in vals and tt in vals:
                bad("keys found", f"{ft}[{fc}] -> {tt}[{tc}]: a key column could not be worked out")
            continue
        ks = [_jk(v) for v in one]
        blanks = sum(1 for v in one if v is None or v == "")
        if len(set(ks)) != len(ks) or blanks:
            bad("one side unique", f"{tt}[{tc}]", (len(ks) - len(set(ks))) + blanks)
        have = set(ks)
        missing = {_jk(v) for v in many if v is not None and _jk(v) not in have}
        counts["keys checked"] += len(set(map(_jk, many)))
        if missing and engine_built(c, plan, ft, fc):
            warn.append(engine_warning(len(missing), f"{ft}[{fc}] -> {tt}[{tc}]"))
        elif missing:
            bad("keys found", f"{ft}[{fc}] -> {tt}[{tc}]", len(missing))
    from . import synthload as SL
    for t, tb in c["tables"].items():
        kind = plan.kinds.get(t)
        if kind == SP.MEASURES:
            continue
        counts["tables"] += 1
        tv = vals.get(t)
        if tv is None:
            continue
        n = max((len(v) for v in tv.values()), default=0)
        if plan.fixed.get(t):
            counts["fixed by the script"] += 1
        elif n > SP.CEILING:
            bad("size", f"{t}: {n:,} rows", n)
        for x, col in tb["columns"].items():
            if col.get("expression"):
                continue
            counts["columns"] += 1
            v = tv.get(x)
            if v is None or (kind == SP.CALC and n and len(v) != n):
                bad("DAX table columns" if kind == SP.CALC else "column types", f"{t}[{x}]: not built")
                continue
            wrong = 0 if col.get("standInType") else sum(  # v1.13.19: a collect-all stand-in type is already
                1 for y in v if y is not None and not SL.fits(y, col.get("type")))  # listed (unknown type)
            if wrong:
                bad("DAX table columns" if kind == SP.CALC else "column types",
                    f"{t}[{x}]: {wrong} value(s) not {col.get('type')}", wrong)
    for p in SL.sort_problems(c):                        # v1.13.21: what Desktop refuses, or can never fill
        bad(SORT_KINDS[p["kind"]], f"{p['where']}: {p['why']}")
    return {"violations": out, "counts": counts, "warnings": warn}


def by_kind(res):
    out = {}
    for v in res["violations"]:
        out[v["kind"]] = out.get(v["kind"], 0) + 1
    return out


def lines(res, names=True):
    """Plain lines: the counts, then every violation (with where it is only when `names`)."""
    k = res["counts"]
    head = (f"Checked {k['relationships']} relationship(s), {k['keys checked']:,} key value(s), {k['tables']} "
            f"table(s) and {k['columns']} column(s); {k['fixed by the script']} table(s) fixed by the script.")
    warn = [f"  warning: {w['line']}" + (f" ({w['where']})" if names else "") for w in res.get("warnings") or []]
    if not res["violations"]:
        return [head, "Every invariant holds."] + warn
    kinds = by_kind(res)
    out = [head, f"{len(res['violations'])} violation(s): " + ", ".join(f"{n} {x}" for x, n in kinds.items())]
    for v in res["violations"]:
        out.append(f"  {v['kind']}: {v['rule']}" + (f" ({v['where']})" if names else f" (count {v['count']})"))
    return out + warn
