"""v1.13.15: estimate against engine. A seeded generator of DAX table formulas of many shapes, each built on a small
made-up model, comparing the rule-based size estimate (synthload.estimate) with the rows the engine really builds.

    pbik synth shapes [--cases 200] [--seed 7]        (the kit tests run a fixed-seed small run)

Shapes: named steps (VAR ... RETURN with the row's key compared), ADDCOLUMNS, GENERATE, SUMMARIZE, SUMMARIZECOLUMNS,
SELECTCOLUMNS, UNION, DATATABLE, NATURALINNERJOIN, CROSSJOIN, FILTER, TOPN, DISTINCT, VALUES, CALENDAR, ROW,
TREATAS, EXCEPT, INTERSECT, table constructors, and nestings of them. An estimate under the engine's size is a bug:
the made-up model could pass the size check and still be over the ceiling. Each result is counted by verdict:
  ok             the estimate is at or above the engine's size (an upper bound, as it must be);
  under          the estimate is below the engine's size (a bug, listed with its shape);
  not estimated  the estimate can't tell (the engine's size is then the only size: still safe);
  not built      the engine refused the formula (listed: a formula the generator shouldn't make).
Names in the made-up model are generic; results carry shapes and numbers only.
"""
import random

PROVEN_FUNCTIONS = ("ADDCOLUMNS", "GENERATE", "SUMMARIZE", "SUMMARIZECOLUMNS", "SELECTCOLUMNS", "UNION", "DATATABLE",
                    "NATURALINNERJOIN", "CROSSJOIN", "FILTER", "TOPN", "DISTINCT", "VALUES", "CALENDAR", "ROW",
                    "TREATAS", "EXCEPT", "INTERSECT", "ALL", "DATE", "SUM", "COUNTROWS", "BLANK", "GENERATESERIES",
                    "ALLNOBLANKROW", "MAX", "MIN", "YEAR", "MONTH", "CALCULATETABLE", "AVERAGE", "DIVIDE", "IF",
                    "SELECTEDVALUE", "RELATED", "FORMAT", "CALCULATE", "DATESYTD", "SAMEPERIODLASTYEAR", "SWITCH",
                    "SELECTEDMEASURE", "NAMEOF", "TRUE", "FALSE", "AND", "OR", "NOT", "CONCATENATE", "ISBLANK",
                    "COUNT", "DISTINCTCOUNT", "SUMX", "MAXX", "EDATE", "USERELATIONSHIP", "ALLSELECTED",
                    "REMOVEFILTERS", "KEEPFILTERS", "LOOKUPVALUE", "QUARTER", "WEEKDAY", "EOMONTH", "INT", "ROUND")
SMALL = {"Fact X": 300, "Fact Y": 200}


class E:
    """A table expression and its columns: [(name, type, reference in a row context, key domain or None)]."""

    def __init__(self, text, cols, form):
        self.text, self.cols, self.form = text, cols, form

    def names(self):
        return {c[0].lower() for c in self.cols}


BASE = {
    "Dim A": [("A Key", "int64", "A"), ("A Name", "string", None)],
    "Dim B": [("B Key", "string", "B"), ("B Band", "string", None)],
    "Fact X": [("X Date", "dateTime", "D"), ("X A Key", "int64", "A"), ("X B Key", "string", "B"),
               ("X Amount", "decimal", None), ("X Qty", "int64", None)],
    "Fact Y": [("Y A Key", "int64", "A"), ("Y Value", "double", None)],
}


def _q(n):
    return "'" + n.replace("'", "''") + "'"


def base_script(extra_tables=()):
    """The small made-up model every case builds on (generic names, no real data), as a TMDL script."""
    T = "\t"
    L = ["createOrReplace", "", T + "database 'Shape Model'", T * 2 + "compatibilityLevel: 1604", "",
         T * 2 + "model Model", T * 3 + "culture: en-US", ""]
    src = 'let Source = Sql.Database("db.example.invalid", "made_up") in Source'

    def table(name, cols, part, lines=(), measures=()):
        L.append(T * 3 + f"table {_q(name)}")
        L.extend(T * 4 + x for x in lines)
        L.append("")
        for n, ty, sc in cols:
            L.extend([T * 4 + f"column {_q(n)}", T * 5 + f"dataType: {ty}", T * 5 + f"sourceColumn: {sc}", ""])
        for n, e in measures:
            L.extend([T * 4 + f"measure {_q(n)} = {e}", ""])
        L.extend([T * 4 + f"partition {_q(name)} = {part[0]}", T * 5 + "mode: import", T * 5 + f"source = {part[1]}", ""])
    table("Date Table", [("Date", "dateTime", "Date")], ("m", src), ["dataCategory: Time"])
    for t, cols in BASE.items():
        table(t, [(n, ty, n) for n, ty, _ in cols], ("m", src),
              measures=[("Total X", "SUM ( 'Fact X'[X Amount] )")] if t == "Fact X" else ())
    for name, expr, cols in extra_tables:
        table(name, [(n, ty, f"[{n}]") for n, ty in cols], ("calculated", expr))
    for k, (ft, fc, tt, tc) in enumerate([("Fact X", "X Date", "Date Table", "Date"),
                                          ("Fact X", "X A Key", "Dim A", "A Key"),
                                          ("Fact X", "X B Key", "Dim B", "B Key"),
                                          ("Fact Y", "Y A Key", "Dim A", "A Key")], 1):
        L += [T * 3 + f"relationship 00000000-0000-4000-8000-{k:012d}",
              T * 4 + f"fromColumn: {_q(ft)}.{_q(fc)}", T * 4 + f"toColumn: {_q(tt)}.{_q(tc)}", ""]
    return "\n".join(L) + "\n"


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.k = 0

    def name(self, stem="C"):
        self.k += 1
        return f"{stem}{self.k}"

    # ------------------------------------------------------------ leaves
    def leaf(self):
        r = self.r
        pick = r.choice(["base", "base", "values", "all", "calendar", "datatable", "row", "ctor", "series",
                         "treatas"])
        if pick == "base":
            t = r.choice(list(BASE))
            return E(f"'{t}'", [(n, ty, f"'{t}'[{n}]", d) for n, ty, d in BASE[t]], "table")
        if pick in ("values", "all"):
            t = r.choice(list(BASE))
            n, ty, d = r.choice(BASE[t])
            fn = "VALUES" if pick == "values" and r.random() < 0.5 else "DISTINCT" if pick == "values" else "ALL"
            return E(f"{fn} ( '{t}'[{n}] )", [(n, ty, f"'{t}'[{n}]", d)], fn)
        if pick == "calendar":
            n = self.name("Day")
            return E(f'SELECTCOLUMNS ( CALENDAR ( DATE ( 2024, 1, 1 ), DATE ( 2024, {self.r.randint(1, 6)}, 28 ) ), '
                     f'"{n}", [Date] )', [(n, "dateTime", f"[{n}]", "D")], "SELECTCOLUMNS(CALENDAR)")
        if pick == "datatable":
            a, b = self.name("L"), self.name("N")
            rows = ", ".join(f'{{ "v{k}", {k} }}' for k in range(1, r.randint(2, 6)))
            return E(f'DATATABLE ( "{a}", STRING, "{b}", INTEGER, {{ {rows} }} )',
                     [(a, "string", f"[{a}]", None), (b, "int64", f"[{b}]", "A")], "DATATABLE")
        if pick == "row":
            a, b = self.name("R"), self.name("S")
            return E(f'ROW ( "{a}", 1, "{b}", "x" )', [(a, "int64", f"[{a}]", "A"), (b, "string", f"[{b}]", None)],
                     "ROW")
        if pick == "ctor":
            a = self.name("V")
            vals = ", ".join(str(k) for k in range(1, r.randint(2, 8)))
            return E(f'SELECTCOLUMNS ( {{ {vals} }}, "{a}", [Value] )', [(a, "int64", f"[{a}]", "A")],
                     "SELECTCOLUMNS({table constructor})")
        if pick == "series":
            a = self.name("G")
            return E(f'SELECTCOLUMNS ( GENERATESERIES ( 1, {r.randint(3, 30)}, 1 ), "{a}", [Value] )',
                     [(a, "int64", f"[{a}]", "A")], "SELECTCOLUMNS(GENERATESERIES)")
        return E("TREATAS ( VALUES ( 'Dim A'[A Key] ), 'Fact Y'[Y A Key] )", [("Y A Key", "int64", "'Fact Y'[Y A Key]",
                                                                             "A")], "TREATAS(VALUES)")

    # ------------------------------------------------------------ shapes
    def gen(self, depth):
        if depth <= 0:
            return self.leaf()
        r = self.r
        forms = [self.filter_, self.select, self.add, self.summarize, self.summarizecolumns, self.generate_join,
                 self.generate, self.crossjoin, self.natural, self.union, self.except_, self.topn, self.distinct]
        for _ in range(8):
            e = r.choice(forms)(depth)
            if e is not None:
                return e
        return self.leaf()

    def _only_new(self, e, keep=2):
        """SELECTCOLUMNS of a few columns under new names (so two tables never share a name)."""
        cols = self.r.sample(e.cols, min(keep, len(e.cols)))
        new = [(self.name(), ty, None, d, ref) for (n, ty, ref, d) in cols]
        text = f"SELECTCOLUMNS ( {e.text}, " + ", ".join(f'"{n}", {ref}' for n, _, _, _, ref in new) + " )"
        return E(text, [(n, ty, f"[{n}]", d) for n, ty, _, d, _ in new], f"SELECTCOLUMNS({e.form})")

    def filter_(self, depth):
        e = self.gen(depth - 1)
        num = [c for c in e.cols if c[1] in ("int64", "double", "decimal")]
        if num:
            n, ty, ref, d = self.r.choice(num)
            cond = f"{ref} > {self.r.choice([0, 1, 2, 5, 100, 500])}"
        else:
            n, ty, ref, d = self.r.choice(e.cols)
            cond = f"NOT ISBLANK ( {ref} )"
        return E(f"FILTER ( {e.text}, {cond} )", e.cols, f"FILTER({e.form})")

    def select(self, depth):
        return self._only_new(self.gen(depth - 1), self.r.randint(1, 3))

    def add(self, depth):
        e = self.gen(depth - 1)
        n = self.name("Add")
        num = [c for c in e.cols if c[1] in ("int64", "double")]
        expr, ty = (f"{num[0][2]} * 2", num[0][1]) if num else ("1", "int64")
        return E(f'ADDCOLUMNS ( {e.text}, "{n}", {expr} )', e.cols + [(n, ty, f"[{n}]", None)],
                 f"ADDCOLUMNS({e.form})")

    def summarize(self, depth):
        t = self.r.choice(list(BASE))
        cols = self.r.sample(BASE[t], self.r.randint(1, min(2, len(BASE[t]))))
        refs = ", ".join(f"'{t}'[{n}]" for n, _, _ in cols)
        out = [(n, ty, f"'{t}'[{n}]", d) for n, ty, d in cols]
        text = f"SUMMARIZE ( '{t}', {refs} )"
        if t == "Fact X" and self.r.random() < 0.5:
            s = self.name("Sum")
            text = f"SUMMARIZE ( '{t}', {refs}, \"{s}\", SUM ( 'Fact X'[X Amount] ) )"
            out.append((s, "decimal", f"[{s}]", None))
        return E(text, out, "SUMMARIZE")

    def summarizecolumns(self, depth):
        t = self.r.choice(["Fact X", "Fact Y"])
        cols = [c for c in BASE[t] if c[2]]
        pick = self.r.sample(cols, self.r.randint(1, min(2, len(cols))))
        s = self.name("Tot")
        val = "SUM ( 'Fact X'[X Amount] )" if t == "Fact X" else "SUM ( 'Fact Y'[Y Value] )"
        text = "SUMMARIZECOLUMNS ( " + ", ".join(f"'{t}'[{n}]" for n, _, _ in pick) + f', "{s}", {val} )'
        return E(text, [(n, ty, f"'{t}'[{n}]", d) for n, ty, d in pick] + [(s, "decimal", f"[{s}]", None)],
                 "SUMMARIZECOLUMNS")

    def _keyed(self, depth):
        for _ in range(6):
            e = self.gen(depth - 1)
            keys = [c for c in e.cols if c[3] in ("A", "B")]
            if keys:
                return e, self.r.choice(keys)
        return None, None

    def generate_join(self, depth):
        """The named-step join: a variable holds the outer row's key, then the inner table is filtered by it."""
        a, ka = self._keyed(depth)
        if a is None:
            return None
        inner_t = {"A": ["Dim A", "Fact X", "Fact Y"], "B": ["Dim B", "Fact X"]}[ka[3]]
        t = self.r.choice(inner_t)
        kcol, ktyp = next((n, ty) for n, ty, d in BASE[t] if d == ka[3])
        if ktyp != ka[1]:
            return None                                    # DAX compares a key only with a key of its own type
        b = self._only_new(E(f"FILTER ( '{t}', '{t}'[{kcol}] = __k )", [(n, ty, f"'{t}'[{n}]", d)
                                                                       for n, ty, d in BASE[t]], "FILTER"), 1)
        a2 = self._only_new(a, 2) if a.form == "table" else a
        ka2 = next((c for c in a2.cols if c[3] == ka[3]), None)
        if ka2 is None or a2.names() & b.names():
            return None
        text = f"GENERATE ( {a2.text}, VAR __k = {ka2[2]} RETURN {b.text} )"
        return E(text, a2.cols + b.cols, f"GENERATE({a2.form}, VAR..RETURN FILTER)")

    def generate(self, depth):
        a, b = self._only_new(self.gen(depth - 1)), self._only_new(self.gen(depth - 1), 1)
        return E(f"GENERATE ( {a.text}, {b.text} )", a.cols + b.cols, f"GENERATE({a.form}, {b.form})")

    def crossjoin(self, depth):
        a, b = self._only_new(self.gen(depth - 1), 1), self._only_new(self.gen(depth - 1), 1)
        return E(f"CROSSJOIN ( {a.text}, {b.text} )", a.cols + b.cols, f"CROSSJOIN({a.form}, {b.form})")

    def natural(self, depth):
        a, ka = self._keyed(depth)
        b, kb = self._keyed(depth)
        if a is None or b is None or ka[3] != kb[3]:
            return None
        k, x, y = self.name("J"), self.name(), self.name()
        oa, ob = [c for c in a.cols if c is not ka], [c for c in b.cols if c is not kb]
        ta = f'SELECTCOLUMNS ( {a.text}, "{k}", {ka[2]} & ""' + (f', "{x}", {oa[0][2]}' if oa else "") + " )"
        tb = f'SELECTCOLUMNS ( {b.text}, "{k}", {kb[2]} & ""' + (f', "{y}", {ob[0][2]}' if ob else "") + " )"
        cols = [(k, "string", f"[{k}]", ka[3] + " as text")] + ([(x, oa[0][1], f"[{x}]", oa[0][3])] if oa else []) + \
            ([(y, ob[0][1], f"[{y}]", ob[0][3])] if ob else [])
        return E(f"NATURALINNERJOIN ( {ta}, {tb} )", cols, f"NATURALINNERJOIN({a.form}, {b.form})")

    def _same_shape(self, depth):
        a, ka = self._keyed(depth)
        b, kb = self._keyed(depth)
        if a is None or b is None or ka[3] != kb[3]:
            return None, None, None
        u = self.name("U")
        return (f'SELECTCOLUMNS ( {a.text}, "{u}", {ka[2]} & "" )', f'SELECTCOLUMNS ( {b.text}, "{u}", {kb[2]} & "" )',
                (u, a.form, b.form, ka[3] + " as text"))

    def union(self, depth):
        ta, tb, info = self._same_shape(depth)
        if ta is None:
            return None
        u, fa, fb, d = info
        return E(f"UNION ( {ta}, {tb} )", [(u, "string", f"[{u}]", d)], f"UNION({fa}, {fb})")

    def except_(self, depth):
        ta, tb, info = self._same_shape(depth)
        if ta is None:
            return None
        u, fa, fb, d = info
        fn = self.r.choice(["EXCEPT", "INTERSECT"])
        return E(f"{fn} ( {ta}, {tb} )", [(u, "string", f"[{u}]", d)], f"{fn}({fa}, {fb})")

    def topn(self, depth):
        e = self.gen(depth - 1)
        n = self.r.choice([1, 3, 5, 10])
        return E(f"TOPN ( {n}, {e.text}, {e.cols[0][2]} )", e.cols, f"TOPN({e.form})")

    def distinct(self, depth):
        e = self.gen(depth - 1)
        return E(f"DISTINCT ( {e.text} )", e.cols, f"DISTINCT({e.form})")


def cases(n, seed=7, depth=3):
    """n generated cases: [(form, DAX text, [(column, type)])]."""
    g = Gen(seed)
    out = []
    while len(out) < n:
        e = g.gen(g.r.randint(1, depth))
        names = [c[0].lower() for c in e.cols]
        if len(set(names)) != len(names):
            continue                                       # a duplicate column name: Desktop refuses (catalogue)
        out.append((e.form, e.text, [(c[0], c[1]) for c in e.cols]))
    return out


def run(n=24, seed=7, depth=3, today=None):
    """Build each case on the small made-up model and compare. {"counts": {verdict: n}, "under": [...],
    "unbuilt": [...], "cases": n}. Shapes and numbers only."""
    import datetime as dt
    import pathlib
    import tempfile
    from . import synth as S, synthpipe as SP
    today = today or dt.date(2026, 12, 10)
    counts = {"ok": 0, "under": 0, "not estimated": 0, "not built": 0}
    under, unbuilt = [], []
    folder = pathlib.Path(tempfile.mkdtemp(prefix="pbik_shapes_"))
    for k, (form, text, cols) in enumerate(cases(n, seed, depth)):
        src = folder / f"case{k}.tmdl"
        src.write_text(base_script([("Case", text, cols)]), encoding="utf-8")
        c = S.build_contract(str(src), str(folder))
        try:
            vals, plan = SP.build(c, str(src), today=today, override=dict(SMALL))
        except SP.Stop as e:
            counts["not built"] += 1
            unbuilt.append({"form": form, "why": e.kind})
            continue
        est, built = plan.estimates.get("Case"), plan.engine_rows.get("Case")
        if built is None:
            counts["not built"] += 1
            unbuilt.append({"form": form, "why": "skipped"})
        elif est is None:
            counts["not estimated"] += 1
        elif est < built:
            counts["under"] += 1
            under.append({"form": form, "estimate": est, "built": built, "dax": text})
        else:
            counts["ok"] += 1
    return {"counts": counts, "under": under, "unbuilt": unbuilt, "cases": n, "seed": seed}


def lines(res):
    k = res["counts"]
    out = [f"{res['cases']} formula shape(s), seed {res['seed']}: {k['ok']} estimated at or above the engine's size, "
           f"{k['under']} under it (bugs), {k['not estimated']} not estimated, {k['not built']} not built."]
    for u in res["under"]:
        out.append(f"  under: {u['form']}: estimate {u['estimate']:,}, built {u['built']:,}")
    for u in res["unbuilt"]:
        out.append(f"  not built: {u['form']} ({u['why']})")
    return out
