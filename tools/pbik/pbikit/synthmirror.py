"""v1.13.11: the mirror check. The real model script is the source of truth; the made-up model is a copy of it where
only the data is swapped. After every write, the made-up model is compared with the real script, read again on its own
(never through the contract, so a mistake in reading it once can't hide itself), and every difference is an error.

v1.13.12: it compares EVERY property of every object, not a fixed list (synthprops.read on both sides): the database
and the model, each table, column, measure (its DAX too), hierarchy and level, each calendar and calculation group
(as table properties), each relationship between two tables both models have, and each DAX function both have. Every
difference names the object and the property. Only synthprops.EXCEPTIONS (each with its reason) and
synthprops.KIT_ADDS where the script states nothing are left out. Plus, as in v1.13.11: each column's data type (a type
the script leaves out is worked out the same way the contract does; one that can't be is an error); every hierarchy of
a made-up table is there; no relationship the script doesn't have.

What the kit adds on purpose, and nothing else, is left out: the hidden placeholder column of a measures-only table
(the script's table has no column), the kit's planned measures (annotation PBIK_Planned), and the hidden date table
that stands in for Power BI's automatic date/time table (marked with synthgen.AUTO_MARK; its join must be
date-part-only where the script's automatic join is). Power BI's own automatic date tables in the script are never
compared as tables (they aren't copied). A type a person approved as a deviation in generate.json is said as a note,
not an error.
"""
import pathlib

from . import names as N, tmdl

AUTO_MARK = "PBIK_AutoDateFor"


def _same(a, b):
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def _planned(col):
    """v1.13.17: a column the kit wrote for the plan (annotation PBIK_Planned), never in the real model."""
    return "PBIK_Planned" in (getattr(col, "annotations", None) or {})


def script_model(root, c):
    """The real model as the script states it (types worked out as the contract does), or None when the script is no
    longer where the contract says it came from."""
    from . import synth as S
    src = pathlib.Path(c.get("source") or "")
    if not src.is_absolute():
        src = pathlib.Path(root) / src
    if not src.exists():
        return None
    m = S.read_model(str(src))[0]
    S.infer_types(m)
    return m


def script_source(root, c):
    src = pathlib.Path(c.get("source") or "")
    return src if src.is_absolute() else pathlib.Path(root) / src


def _calc(t):
    """A calculated table's DAX, whitespace folded; None for any other table."""
    for kind, expr, _ in t.partitions:
        if kind.lower() == "calculated" and expr:
            return " ".join(expr.split())
    return None


def compare(script, made, deviations=(), script_props=None, made_props=None):
    """(errors, notes): the made-up model (a tmdl.Model) against the real script (a tmdl.Model). `script_props` and
    `made_props` (synthprops.Model) are both models read again with every property; without them only the
    structure is compared."""
    from . import synth as S, synthprops as P
    errs, notes = [], []
    dev = {(N.key(d.get("table")), N.key(d.get("column"))) for d in deviations or []}
    auto = {t.name for t in script.tables.values() if S.is_auto_date(t)}
    kit_auto = {t.name: t.annotations.get(AUTO_MARK) for t in made.tables.values() if t.annotations.get(AUTO_MARK)}
    sp, mp = script_props or P.Model(), made_props or P.Model()
    if script_props is not None and made_props is not None:
        kit_model = {("model", k) for k in ("culture", "defaultPowerBIDataSourceVersion",
                                              "discourageImplicitMeasures")}
        errs += P.compare_props("database", "the database", sp.database, mp.database,
                                kit_adds={"compatibilityLevel"} if not any(
                                    n.kw == "compatibilityLevel" for n in sp.database) else ())
        errs += P.compare_props("model", "the model", sp.model,
                                [n for n in mp.model if n.key not in _kit_marks()],
                                skip={"ref"}, kit_adds={k for _, k in kit_model})
        for name in set(_fn_names(sp)) & set(_fn_names(mp)):
            a, b = _fn_names(sp)[name], _fn_names(mp)[name]
            if a.text() != b.text():
                errs.append(f"DAX function {name}: not as the real model writes it")
        import re
        made_text = "\n".join(n.text() for t in mp.tables.values() for n in t.kids)
        for name in set(_fn_names(sp)) - set(_fn_names(mp)):       # called here, but not copied
            if re.search(r"(?<![\w.'\]])" + re.escape(name) + r"\s*\(", made_text, re.I):
                errs.append(f"DAX function {name}: called in the made-up model but not copied")
    for t in made.tables.values():
        if t.name in kit_auto:
            continue
        st = N.find(script.tables, t.name)
        if not st or st in auto:
            errs.append(f"table {t.name}: not in the real model")
            continue
        s = script.tables[st]
        sn, mn = sp.tables.get(st), mp.tables.get(t.name)
        measures_only = not s.columns and s.measures
        same_dax = _calc(s) is not None and _calc(s) == _calc(t)   # the script's DAX table kept as written
        own_rows = same_dax or bool(getattr(s, "calc_group", None))
        if sn is not None and mn is not None:          # v1.13.12: every table property, as written
            errs += _doc(t.name, sn, mn)
            errs += P.compare_props("table", f"table {t.name}", P_kids(sn, "table"), P_kids(mn, "table"))
        elif bool(s.hidden) != bool(t.hidden):
            errs.append(f"table {t.name}: {'hidden' if s.hidden else 'shown'} in the real model, "
                        f"{'hidden' if t.hidden else 'shown'} here")
        for col in t.columns.values():
            if measures_only and col.name == "_" and col.hidden:
                continue                                   # the placeholder of a measures-only table
            sc = N.find(s.columns, col.name)
            if not sc and _planned(col):
                continue                                   # v1.13.17: the kit's own planned column
            if not sc:
                errs.append(f"{t.name}[{col.name}]: not in the real model")
                continue
            sc = s.columns[sc]
            where = f"{t.name}[{col.name}]"
            if not sc.data_type:
                errs.append(f"{where}: the real model's type can't be worked out from the script")
            elif sc.data_type != col.data_type:
                line = f"{where}: type {col.data_type}, real model {sc.data_type}"
                (notes if (N.key(t.name), N.key(col.name)) in dev else errs).append(
                    line + (" (an approved deviation)" if (N.key(t.name), N.key(col.name)) in dev else ""))
            scn = sn.child("column", col.name) if sn is not None else None
            mcn = mn.child("column", col.name) if mn is not None else None
            if scn is not None and mcn is not None:        # v1.13.12: every column property, as written
                errs += _doc(where, scn, mcn)
                errs += P.compare_props("column", where, P_kids(scn, "column"), P_kids(mcn, "column"),
                                        skip={"dataType"}, keep={"sourceColumn"} if own_rows and not sc.expression
                                        else (), kit_adds={"sourceColumn"} if own_rows else ())
                if sc.expression and " ".join(sc.expression.split()) != " ".join((col.expression or "").split()):
                    errs.append(f"{where}: its DAX is not as the real model writes it")
        if sn is not None and mn is not None:          # v1.13.12: every measure the real model has, as written
            for mm in mn.children("measure"):
                if mm.child("annotation", "PBIK_Planned") is not None:
                    continue                               # the kit's own planned measure
                sm = sn.child("measure", mm.name)
                where = f"{t.name}[{mm.name}] (measure)"
                if sm is None:
                    errs.append(f"{where}: not in the real model")
                    continue
                errs += _doc(where, sm, mm)
                if " ".join((sm.value or "").split()) != " ".join((mm.value or "").split()):
                    errs.append(f"{where}: its DAX is not as the real model writes it")
                errs += P.compare_props("measure", where, P_kids(sm, "measure"), P_kids(mm, "measure"))
            for sh in sn.children("hierarchy"):        # every hierarchy, every property, every level
                mh = mn.child("hierarchy", sh.name)
                where = f"{t.name}: hierarchy {sh.name}"
                if mh is None:
                    errs.append(f"{where} missing")
                    continue
                errs += _doc(where, sh, mh)
                errs += P.compare_props("hierarchy", where, P_kids(sh, "hierarchy"), P_kids(mh, "hierarchy"))
                sl_, ml_ = sh.children("level"), mh.children("level")
                if [N.key(x.name) for x in sl_] != [N.key(x.name) for x in ml_]:
                    errs.append(f"{where} has other levels than the real model")
                    continue
                for a, b in zip(sl_, ml_):
                    errs += _doc(f"{where} level {a.name}", a, b)
                    errs += P.compare_props("level", f"{where} level {a.name}", P_kids(a, "level"),
                                            P_kids(b, "level"))
        else:
            names = {N.key(x) for x in t.columns}
            for h, levels in s.hierarchies.items():
                if not all(N.key(cn or "") in names for _, cn in levels):
                    continue
                got = N.find(t.hierarchies, h)
                if not got:
                    errs.append(f"{t.name}: hierarchy {h} missing")
                elif [(N.key(a), N.key(b or "")) for a, b in t.hierarchies[got]] != \
                        [(N.key(a), N.key(b or "")) for a, b in levels]:
                    errs.append(f"{t.name}: hierarchy {h} has other levels than the real model")
    key = lambda r: tuple(N.key(v) for v in r.from_column + r.to_column)        # noqa: E731
    mine = {key(r): r for r in made.relationships if r.from_column and r.to_column}
    real = {key(r): r for r in script.relationships if r.from_column and r.to_column}
    have = lambda tc: (N.find(made.tables, tc[0]) and N.find(made.tables[N.find(made.tables, tc[0])].columns,  # noqa
                                                               tc[1]))
    auto_joins = {}
    for k, r in real.items():
        a, b = r.from_column, r.to_column
        if N.find(auto, a[0]) or N.find(auto, b[0]):
            own = b if N.find(auto, a[0]) else a
            auto_joins[(N.key(own[0]), N.key(own[1]))] = r.join_on_date
            continue
        if not (have(a) and have(b)):
            continue
        name = f"relationship {a[0]}[{a[1]}] -> {b[0]}[{b[1]}]"
        got = mine.get(k)
        if not got:
            errs.append(f"{name}: missing")
            continue
        sr, mr = P.find_relationship(sp, r), P.find_relationship(mp, got)
        if sr is not None and mr is not None:          # v1.13.12: every relationship property, as written
            errs += P.compare_props("relationship", name, sr.kids, mr.kids)
            continue
        for what, x, y in (("filter direction", r.both_ways, got.both_ways), ("active state", r.active, got.active),
                           ("from cardinality", (r.from_card or "many").lower(), (got.from_card or "many").lower()),
                           ("to cardinality", (r.to_card or "one").lower(), (got.to_card or "one").lower()),
                           ("date-part-only join", r.join_on_date or "", got.join_on_date or "")):
            if x != y:
                errs.append(f"{name}: {what} {y!r}, real model {x!r}")
    for k, r in mine.items():
        a, b = r.from_column, r.to_column
        if N.find(kit_auto, b[0]):
            want = auto_joins.get((N.key(a[0]), N.key(a[1])))
            if want and not _same(want, r.join_on_date):
                errs.append(f"{a[0]}[{a[1]}]: its date table join must be {want}, as Power BI's own is")
            continue
        if k not in real:
            errs.append(f"relationship {a[0]}[{a[1]}] -> {b[0]}[{b[1]}]: not in the real model")
    return errs, notes


def P_kids(node, kind):
    """The property Nodes of an object (the objects the kit writes itself, one level down, aside)."""
    from . import synthprops as P
    skip = P.CHILD_OBJECTS.get(kind, set())
    return [k for k in node.kids if k.kw not in skip]


def _doc(where, a, b):
    if [" ".join(x.split()) for x in a.doc] != [" ".join(x.split()) for x in b.doc]:
        return [f"{where}: description {' '.join(b.doc) or 'none'!r}, real model {' '.join(a.doc) or 'none'!r}"]
    return []


def _fn_names(pm):
    return {n.name: n for n in pm.objects.get("function", [])}


def _kit_marks():
    """The kit's own model annotations (the synthetic mark, the plan stamp): never in a real model."""
    from . import dataclass_ as DC
    return {f"annotation {DC.SYNTH_MARK}", "annotation PBIK_SynthPlan"}


def check(root, folder, c, g=None):
    """(errors, notes) for a written made-up model folder. No script to read: one error that says so."""
    from . import synthprops as P
    script = script_model(root, c)
    if script is None:
        return [f"the real model script ({c.get('source')}) isn't there any more, so the made-up model can't be "
                "compared with it: put it back in the Model folder"], []
    return compare(script, tmdl.load(folder), (g or {}).get("deviations"), P.read(script_source(root, c)),
                   P.read(folder))
