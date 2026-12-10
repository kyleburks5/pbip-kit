"""v1.13.15: the table-by-table test. The model is split into pieces, one per table: the table with only the tables
it depends on (what its formulas read, all the way down, and the one sides they join to). Each piece is built alone
with the ordered build (synthpipe) and checked with the invariants (synthinvariants); the result is pass or fail per
table, with counts and a name-free reason for each failure, so one bad table never hides another.

    pbik synth pieces <script>
"""
import json
import time

from . import synth as S, synthpipe as SP, synthinvariants as IV


def piece(c, t):
    """The contract of table t's piece: t, what it reads (transitively) and the one sides of those."""
    kinds = SP.classify(c)
    deps = SP.formula_deps(c, kinds)
    keep, todo = {t}, [t]
    while todo:
        x = todo.pop()
        for y in deps.get(x, ()):
            if y not in keep:
                keep.add(y)
                todo.append(y)
    for ft, fc, tt, tc, r in SP.relations(c):
        if ft in keep and tt not in keep and not (deps.get(tt) and ft in deps[tt]):
            keep.add(tt)
            for y in deps.get(tt, ()):              # a DAX one side needs what it reads
                keep.add(y)
    sub = json.loads(json.dumps(c))
    sub["tables"] = {k: v for k, v in c["tables"].items() if k in keep}
    sub["relationships"] = [r for r in c["relationships"] if S.split_field(r["from"])[0] in keep
                            and S.split_field(r["to"])[0] in keep]
    return sub


def run(source, root=".", today=None, only=None):
    """{"results": [{kind, status, reason, rows, tables}], "passed", "failed", "byReason", "seconds"}. Names stay in
    `where` for this machine; lines() prints none."""
    c = S.build_contract(str(source), str(root))
    try:
        kinds = SP.classify(c)
    except SP.Stop as e:
        return {"results": [{"status": "fail", "reason": e.kind, "kind": "?", "where": e.where}], "passed": 0,
                "failed": 1, "byReason": {e.kind: 1}, "seconds": 0}
    out = []
    t0 = time.time()
    for t in c["tables"]:
        if only and t not in only:
            continue
        if kinds[t] == SP.MEASURES:
            continue
        sub = piece(c, t)
        entry = {"kind": kinds[t], "tables": len(sub["tables"]), "where": t}
        try:
            vals, plan = SP.build(sub, str(source), today=today)
            inv = IV.check(sub, vals, plan)
            if inv["violations"]:
                entry.update(status="fail", reason="invariant: " + ", ".join(IV.by_kind(inv)))
            else:
                entry.update(status="pass", rows=plan.rows.get(t))
        except SP.Stop as e:
            entry.update(status="fail", reason=e.kind)
        out.append(entry)
    failed = [x for x in out if x["status"] == "fail"]
    by = {}
    for x in failed:
        by[x["reason"]] = by.get(x["reason"], 0) + 1
    return {"results": out, "passed": len(out) - len(failed), "failed": len(failed), "byReason": by,
            "seconds": round(time.time() - t0, 1)}


def lines(res):
    out = [f"{res['passed'] + res['failed']} table(s) built alone: {res['passed']} pass, {res['failed']} fail"
           + (" (" + ", ".join(f"{n} {r}" for r, n in res["byReason"].items()) + ")" if res["failed"] else "")
           + f", {res['seconds']} s."]
    for k, x in enumerate(res["results"], 1):
        if x["status"] == "fail":
            out.append(f"  table {k} ({x['kind']}, a piece of {x['tables']} table(s)): fail, {x['reason']}")
    return out
