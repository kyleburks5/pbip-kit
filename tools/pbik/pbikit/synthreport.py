"""v1.13.22: the made-up report's own pieces (the report stage of `pbik synth run`).

1. Report-level measures. A report can define measures of its own (definition/reportExtensions.json; a reference's
   are in layout.json `reportMeasures`). The made-up report gets every one of them exactly (same name, table,
   formula, type and format), so the visuals bound to them are built. Before that, what each one reads is looked up
   in the made-up model: one that reads a table, column or measure the made-up model doesn't have is never copied
   and is a problem, listed by name in the list on this computer (NOT_EVALUATED). The one exception, said as a
   count: a measure no visual uses whose reads are all in the person's model but outside the report's slice (it
   isn't needed). In Desktop, each copied one is evaluated too (evaluate).
2. Left-out visuals. When the build can't make a visual, the visual is left out and so is every reference to it:
   page interactions, bookmarks, group membership (a group left with no members goes too), drill-through lists and
   any other place a layout names it (leave_out). Each one removed is listed, so one visual never sinks a page.
"""
import copy
import json
import pathlib
import re

from . import names as N

NOT_EVALUATED = "report measure can't be evaluated"
NOT_EVALUATED_RULE = ("every report-level measure must read only what the made-up model has (its list says what "
                      "each one reads that isn't there)")
STRINGS = re.compile(r'"(?:[^"]|"")*"|//[^\n]*|--[^\n]*|/\*[\s\S]*?\*/')
REFS = re.compile(r"'((?:[^']|'')+)'(?:\s*\[([^\]]+)\])?|([A-Za-z_][\w.]*)\s*\[([^\]]+)\]|\[([^\]]+)\]")


# ---------------------------------------------------------------- 1. report-level measures
def gather(root, layout, skip=()):
    """{name: {expression, table, dataType?, formatString?, dataCategory?, description?}}: the layout's
    `reportMeasures`, then the ones the project's own reports define (a report named in `skip`, the made-up one,
    isn't read)."""
    from .fromreport import report_measures as from_files
    out = {k: dict(v) for k, v in ((layout or {}).get("reportMeasures") or {}).items()}
    for rep in sorted(pathlib.Path(root).glob("*.Report")) if root else []:
        if rep.name in skip:
            continue
        for k, v in from_files(rep).items():
            out.setdefault(k, v)
    return out


def extension_entry(name, m):
    """The reportExtensions.json entry, as written: the type given, or the type of the formula's result."""
    from . import daxtype as DT
    e = {"name": name, "expression": m["expression"],
         "dataType": m.get("dataType") or ("Text" if DT.is_text_expression(m["expression"]) else "Double")}
    for k in ("dataCategory", "formatString", "displayFolder", "description"):
        if m.get(k):
            e[k] = m[k]
    e["table"] = m.get("table")
    return e


def missing(c, expr, also=()):
    """What a formula reads that contract c doesn't have, as written: 'Table', Table[Name], [Name]. `also`: other
    names a bare [Name] may be (the report's own measures). Text and comments are never names; a bare [Name] may be
    a column read in a row (any table's column), or a name the formula gives in text ("Name", ADDCOLUMNS)."""
    tables = c["tables"]
    given = {N.key(x[1:-1].replace('""', '"')) for x in re.findall(r'"(?:[^"]|"")*"', expr or "")}
    text = STRINGS.sub(" ", expr or "")
    out = []
    every_col = {N.key(x) for tb in tables.values() for x in tb.get("columns") or {}}
    every_measure = {N.key(x) for tb in tables.values() for x in tb.get("measures") or {}} | {N.key(x) for x in also}
    for m in REFS.finditer(text):
        qt, qn, ut, un, bare = m.groups()
        if bare is not None:
            k = N.key(bare)
            if k not in every_measure and k not in every_col and k not in given:
                out.append(f"[{bare}]")
            continue
        t, n = (qt.replace("''", "'"), qn) if qt is not None else (ut, un)
        if qt is None and t.upper() in ("VAR", "RETURN"):
            continue
        tt = N.find(tables, t)
        if tt is None:
            out.append(f"'{t}'" if n is None else f"{t}[{n}]")
            continue
        if n is not None and not N.find(tables[tt].get("columns") or {}, n) and \
                not N.find(tables[tt].get("measures") or {}, n):
            out.append(f"{t}[{n}]")
    return list(dict.fromkeys(out))


def used_measures(layout, report_ms):
    """Names of the report measures the layout's visuals and pages use, and the report measures those read."""
    from . import synth as S
    ks = {N.key(k): k for k in report_ms}
    got = {ks[N.key(n)] for _, n in S.layout_refs(layout or {}) if N.key(n) in ks}
    todo = list(got)
    while todo:
        x = todo.pop()
        for b in re.findall(r"\[([^\]]+)\]", STRINGS.sub(" ", report_ms[x].get("expression") or "")):
            y = ks.get(N.key(b))
            if y and y not in got:
                got.add(y)
                todo.append(y)
    return got


def plan(root, layout, c, made, skip=()):
    """{"copy": {name: entry}, "bad": {name: [what it reads that isn't there]}, "unneeded": [names],
    "rehomed": [names]} for the report measures, against the whole contract c and the made-up model's `made`."""
    ms = gather(root, layout, skip)
    ms = {k: v for k, v in ms.items()                            # a model measure of that name wins (as in Desktop)
          if not any(N.find(tb.get("measures") or {}, k) for tb in c["tables"].values()) and v.get("expression")}
    used = used_measures(layout, ms)
    home = next((t for t, tb in made["tables"].items() if tb.get("measures")), next(iter(made["tables"]), None))
    out = {"copy": {}, "bad": {}, "unneeded": [], "rehomed": [], "kit": [], "rename": {}, "ask": [], "cannot": []}
    from . import kitmeasures as KM               # v1.13.22: what the wireframe asks for that the model lacks
    km = KM.resolve(c, layout, KM.answers(root), report_ms=ms)
    out["rename"], out["ask"], out["cannot"] = KM.renames(km), km["ask"], km["cannot"]
    for k, e in km["write"].items():
        if missing(made, e["expression"], also=ms):
            out["bad"][k] = missing(made, e["expression"], also=ms)
            continue
        x = KM.as_extension(k, e)
        x["table"] = N.find(made["tables"], e["table"]) or home
        out["copy"][k] = x
        out["kit"].append(k)
    for k in sorted(ms):
        m = ms[k]
        gone = missing(made, m["expression"], also=ms)
        if not gone:
            e = extension_entry(k, m)
            t = N.find(made["tables"], m.get("table") or "")
            if t is None:
                out["rehomed"].append(k)
                t = home
            e["table"] = t
            out["copy"][k] = e
        elif k not in used and not missing(c, m["expression"], also=ms):
            out["unneeded"].append(k)
        else:
            out["bad"][k] = gone
    return out


def write_extensions(rep, entries):
    """definition/reportExtensions.json with exactly these measures (none: the file goes)."""
    from .report import Report
    rep = Report(rep)
    f = rep.ext_file()
    if not entries:
        if f.exists():
            f.unlink()
        return
    ents = {}
    for e in entries.values():
        x = {k: v for k, v in e.items() if k != "table"}
        ents.setdefault(e["table"], []).append(x)
    d = {"$schema": rep.schema_version("reportExtension"), "name": "extension",
         "entities": [{"name": t, "measures": ms} for t, ms in ents.items()]}
    rep.write(f, d)
    rep.reset_cache()


def problems(p):
    if not p["bad"]:
        return []
    return [{"kind": NOT_EVALUATED, "rule": NOT_EVALUATED_RULE, "counts": {"measures": len(p["bad"])},
             "where": "; ".join(f"{k} (reads {', '.join(v)})" for k, v in p["bad"].items())}]


def lines(p):
    out = []
    kit = len(p.get("kit") or [])
    if kit:
        out.append(f"{kit} kit-written measure(s) saved in the made-up report only, never in the model (display "
                   "folder Kit-written; the approval window lists each with its formula).")
    if p.get("ask"):
        out.append(f"{len(p['ask'])} measure(s) the wireframe asks for wait for an answer in the approval window (a "
                   "close model measure was found).")
    if p.get("cannot"):
        out.append(f"{len(p['cannot'])} measure(s) the wireframe asks for are in neither the model nor the plan (no "
                   "formula the kit can be sure of): their visuals are left out and listed.")
    if len(p["copy"]) > kit:
        out.append(f"{len(p['copy']) - kit} report-level measure(s) copied into the made-up report (same name, table, "
                   "formula and format)" + (f"; {len(p['rehomed'])} on another table, as theirs isn't in the "
                                             "made-up model" if p["rehomed"] else "") + ".")
    if p["unneeded"]:
        out.append(f"{len(p['unneeded'])} report-level measure(s) not copied: no visual uses them and they read tables "
                   "this report's made-up model doesn't need.")
    return out


def _q(t):
    return "'" + t.replace("'", "''") + "'"


def evaluate(query, root, entries, chunk=30):
    """In the open Desktop: each copied report measure, defined in the query (with the report measures it reads),
    at the grand total. {"valued": n, "blank": [names], "failed": [names]}."""
    keys = {N.key(k): k for k in entries}

    def needs(k, seen=None):
        seen = seen if seen is not None else []
        if k in seen:
            return seen
        seen.append(k)
        for b in re.findall(r"\[([^\]]+)\]", STRINGS.sub(" ", entries[k]["expression"])):
            if N.key(b) in keys:
                needs(keys[N.key(b)], seen)
        return seen

    def ask(names):
        defs = list(dict.fromkeys(x for k in names for x in needs(k)))
        q = "DEFINE\n" + "\n".join(f"MEASURE {_q(entries[x]['table'])}[{x}] = {entries[x]['expression']}"
                                   for x in defs)
        q += "\nEVALUATE ROW ( " + ", ".join(f'"m{i}", IFERROR ( IF ( ISBLANK ( [{k}] ), "#blank", "#value" ), '
                                            '"#error" )' for i, k in enumerate(names)) + " )"
        return query(root, q)[0]
    names = sorted(entries)
    valued, blank, failed = 0, [], []
    for i in range(0, len(names), chunk):
        part = names[i:i + chunk]
        try:
            row = ask(part)
            if len(row) != len(part):
                raise RuntimeError("short answer")
        except RuntimeError:
            row = []
            for k in part:
                try:
                    row.append(ask([k])[0])
                except RuntimeError:
                    row.append("#error")
        for k, v in zip(part, row):
            v = str(v).strip()
            if v == "#value":
                valued += 1
            elif v == "#blank":
                blank.append(k)
            else:
                failed.append(k)
    return {"valued": valued, "blank": blank, "failed": failed}


# ---------------------------------------------------------------- 2. left-out visuals and what refers to them
BM_LISTS = ("show", "hide", "targets", "spotlight", "elevate")
BM_DICTS = ("select", "sort")


def leave_out(layout, ids):
    """(a copy of the layout without the visuals `ids`, [{kind, what, id, origin}]): every interaction, bookmark,
    group membership, drill-through and other reference to them removed, each listed. A group left with no members
    goes too (listed with its last member). The layout given is never changed."""
    lay = copy.deepcopy(layout)
    gone = {i: i for i in ids}                         # id -> the left-out visual that took it
    removed = []

    def note(kind, what, vid):
        removed.append({"kind": kind, "what": what, "id": vid, "origin": gone.get(vid, vid)})

    while True:                                        # groups: members, then empty groups, until nothing changes
        more = False
        for g in lay.get("visuals") or []:
            if g.get("type") != "group" or g.get("id") in gone:
                continue
            ms = g.get("members") or []
            keep = [m for m in ms if m not in gone]
            if len(keep) == len(ms):
                continue
            for m in ms:
                if m in gone:
                    what = f"group {g['id']}: member {m}"
                    if not keep and m == [x for x in ms if x in gone][-1]:
                        what += " (no members left: the group goes too)"
                        gone[g["id"]] = gone[m]
                        more = True
                    note("group", what, m)
            g["members"] = keep
        if not more:
            break
    lay["visuals"] = [v for v in lay.get("visuals") or [] if v.get("id") not in gone]
    for pk, p in (lay.get("pages") or {}).items():
        inter = []
        for it in p.get("interactions") or []:
            src = it.get("source")
            key = "targets" if "targets" in it else "target"
            tg = it.get(key)
            if src in gone:
                note("interaction", f"page {pk}: interaction from {src}", src)
                continue
            if isinstance(tg, list):
                for t in tg:
                    if t in gone:
                        note("interaction", f"page {pk}: interaction {src} -> {t}", t)
                tg = [t for t in tg if t not in gone]
                if not tg:
                    continue
                it = dict(it, **{key: tg})
            elif tg in gone:
                note("interaction", f"page {pk}: interaction {src} -> {tg}", tg)
                continue
            inter.append(it)
        if "interactions" in p:
            p["interactions"] = inter
        for b in p.get("bookmarks") or []:
            nm = b.get("name")
            for k in BM_LISTS:
                if isinstance(b.get(k), list):
                    for x in b[k]:
                        if x in gone:
                            note("bookmark", f"page {pk}: bookmark {nm!r} {k} {x}", x)
                    b[k] = [x for x in b[k] if x not in gone]
            for k in BM_DICTS:
                if isinstance(b.get(k), dict):
                    for x in [x for x in b[k] if x in gone]:
                        note("bookmark", f"page {pk}: bookmark {nm!r} {k} {x}", x)
                        del b[k][x]
            f = b.get("focus")
            fid = f if isinstance(f, str) else (f or {}).get("visual") if isinstance(f, dict) else None
            if fid in gone:
                note("bookmark", f"page {pk}: bookmark {nm!r} focus {fid}", fid)
                b.pop("focus")
    _sweep(lay, gone, note)
    return lay, removed


def _sweep(lay, gone, note):
    """Any other place the layout names a left-out visual: a list item or a setting naming it goes (drill-through
    lists, tab-order or navigator settings, ...)."""
    def kind_of(path):
        return "drill-through" if any("drill" in str(p).lower() for p in path) else "other"

    def walk(x, path):
        if isinstance(x, dict):
            for k in list(x):
                v = x[k]
                if k in gone:
                    note(kind_of(path + [k]), f"{'/'.join(map(str, path))}: {k}", k)
                    del x[k]
                elif isinstance(v, str) and v in gone and not (k == "id" and len(path) == 2 and path[0] == "visuals"):
                    note(kind_of(path + [k]), f"{'/'.join(map(str, path + [k]))}: {v}", v)
                    del x[k]
                else:
                    walk(v, path + [k])
        elif isinstance(x, list):
            for i in range(len(x) - 1, -1, -1):
                v = x[i]
                if isinstance(v, str) and v in gone:
                    note(kind_of(path), f"{'/'.join(map(str, path))}: {v}", v)
                    del x[i]
                else:
                    walk(v, path + [i])
    walk(lay, [])


def by_origin(removed):
    out = {}
    for r in removed:
        out.setdefault(r["origin"], []).append(r)
    return out


def left_line(left, removed):
    if not left:
        return None
    kinds = {k: sum(r["kind"] == k for r in removed) for k in ("interaction", "bookmark", "group", "drill-through",
                                                                "other")}
    parts = ", ".join(f"{n} {k}(s)" for k, n in kinds.items() if n)
    return (f"{len(left)} visual(s) left out (listed); {len(removed)} reference(s) to them removed"
            + (f" ({parts})" if parts else "") + "; the rest of each page was built.")


def dumps(x):
    return json.dumps(x, ensure_ascii=False)
