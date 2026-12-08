"""v1.13.11: the mirror check. The real model script is the source of truth; the made-up model is a copy of it where
only the data is swapped. After every write, the made-up model is compared with the real script, read again on its own
(never through the contract, so a mistake in reading it once can't hide itself), and every difference is an error:

- each table: there in the script, hidden or not, its data category;
- each column: there in the script, the same data type (a type the script leaves out is worked out the same way the
  contract does; one that can't be is an error), hidden, key, data category, sort-by column, the format string the
  script gives, the annotations the script gives (source text never: synth.kept_annotations);
- each hierarchy whose levels' columns are all in the made-up table: the same levels;
- each relationship between two columns both models have: in both, with the same direction, active state,
  cardinalities and date-part-only setting; none that the script doesn't have.

What the kit adds on purpose, and nothing else, is left out: the hidden placeholder column of a measures-only table
(the script's table has no column), and the hidden date table that stands in for Power BI's automatic date/time table
(marked with synthgen.AUTO_MARK; its join must be date-part-only where the script's automatic join is). Power BI's own
automatic date tables in the script are never compared as tables (they aren't copied). A type a person approved as a
deviation in generate.json is said as a note, not an error.
"""
import pathlib

from . import names as N, tmdl

AUTO_MARK = "PBIK_AutoDateFor"


def _same(a, b):
    return (a or "").strip().casefold() == (b or "").strip().casefold()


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


def _calc(t):
    """A calculated table's DAX, whitespace folded; None for any other table."""
    for kind, expr, _ in t.partitions:
        if kind.lower() == "calculated" and expr:
            return " ".join(expr.split())
    return None


def compare(script, made, deviations=()):
    """(errors, notes): the made-up model (a tmdl.Model) against the real script (a tmdl.Model)."""
    from . import synth as S
    errs, notes = [], []
    dev = {(N.key(d.get("table")), N.key(d.get("column"))) for d in deviations or []}
    auto = {t.name for t in script.tables.values() if S.is_auto_date(t)}
    kit_auto = {t.name: t.annotations.get(AUTO_MARK) for t in made.tables.values() if t.annotations.get(AUTO_MARK)}
    for t in made.tables.values():
        if t.name in kit_auto:
            continue
        st = N.find(script.tables, t.name)
        if not st or st in auto:
            errs.append(f"table {t.name}: not in the real model")
            continue
        s = script.tables[st]
        if bool(s.hidden) != bool(t.hidden):
            errs.append(f"table {t.name}: {'hidden' if s.hidden else 'shown'} in the real model, "
                        f"{'hidden' if t.hidden else 'shown'} here")
        if not _same(s.data_category, t.data_category):
            errs.append(f"table {t.name}: data category {t.data_category or 'none'}, real model "
                        f"{s.data_category or 'none'}")
        for k, v in S.kept_annotations(s.annotations).items():
            if t.annotations.get(k) != v:
                errs.append(f"table {t.name}: annotation {k} not copied as written")
        measures_only = not s.columns and s.measures
        same_dax = _calc(s) is not None and _calc(s) == _calc(t)   # the script's DAX table kept as written
        for col in t.columns.values():
            if measures_only and col.name == "_" and col.hidden:
                continue                                   # the placeholder of a measures-only table
            sc = N.find(s.columns, col.name)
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
            for what, a, b in (("hidden", sc.hidden, col.hidden), ("key", sc.is_key, col.is_key)):
                if bool(a) != bool(b):
                    errs.append(f"{where}: {what} is {bool(b)}, real model {bool(a)}")
            if not _same(sc.data_category, col.data_category):
                errs.append(f"{where}: data category {col.data_category or 'none'}, real model "
                            f"{sc.data_category or 'none'}")
            if not _same(sc.sort_by, col.sort_by):
                errs.append(f"{where}: sorted by {col.sort_by or 'nothing'}, real model {sc.sort_by or 'nothing'}")
            if same_dax and sc.source_column and not sc.expression and \
                    (sc.source_column or "").strip() != (col.source_column or "").strip():
                errs.append(f"{where}: source {col.source_column!r}, real model {sc.source_column!r} "
                            f"(Desktop refuses a calculated table whose column source isn't as it wrote it)")
            if sc.format_string and sc.format_string != col.format_string:
                errs.append(f"{where}: format {col.format_string!r}, real model {sc.format_string!r}")
            for k, v in S.kept_annotations(sc.annotations).items():
                if col.annotations.get(k) != v:
                    errs.append(f"{where}: annotation {k} not copied as written")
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


def check(root, folder, c, g=None):
    """(errors, notes) for a written made-up model folder. No script to read: one error that says so."""
    script = script_model(root, c)
    if script is None:
        return [f"the real model script ({c.get('source')}) isn't there any more, so the made-up model can't be "
                "compared with it: put it back in the Model folder"], []
    return compare(script, tmdl.load(folder), (g or {}).get("deviations"))
