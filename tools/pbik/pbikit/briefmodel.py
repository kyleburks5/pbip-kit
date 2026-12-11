"""v1.13.1 route C: the made-up model from the requirements, in one kit step (no hand-written model, no window).

    pbik start brief "<what the report is for>"            the brief typed in the chat, saved in the Reference folder
    pbik start model --table "Sales: Order Date date, Region text, Amount number" [--table ...]
                     [--measure "Sales: Total Sales = SUM ( Sales[Amount] )" ...]
                     [--relate "Sales[Order Date] -> Date[Date]" ...] [--date-table] [--name <model>]

`start model` is for route C only (nothing in the Model folder, no Power BI project of the person's own): it writes a
small model definition under design/reference/brief-model/, makes its contract, gives every table made-up rows and
records the approval as the kit's own. There is no person's model behind it, so nothing real needs approving; the
plan OK is the person's approval. Routes A and B keep the model approval window.
"""
import pathlib, re

from . import synth as S

TYPES = {"date": "dateTime", "datetime": "dateTime", "text": "string", "string": "string", "number": "decimal",
         "decimal": "decimal", "whole": "int64", "integer": "int64", "int": "int64", "count": "int64",
         "true/false": "boolean", "boolean": "boolean", "yes/no": "boolean"}
FORMATS = {"dateTime": "Short Date", "decimal": "#,0", "int64": "#,0"}
BY = "the kit (route C: made from your requirements; nothing real to approve)"


class BriefError(Exception):
    pass


def save_brief(root, text):
    """The brief typed in the chat, saved as Reference/brief.md (one file; a new brief replaces it)."""
    text = (text or "").strip()
    if not text:
        raise BriefError("say in a sentence what the report is for")
    from . import drops
    drops.make(root)
    f = pathlib.Path(root) / "Reference" / "brief.md"
    f.write_text(text + "\n", encoding="utf-8")
    return f


def _q(name):
    return f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) else name


def parse_table(spec):
    """'Sales: Order Date date, Region text, Amount number' -> ("Sales", [(column, tmdl type)])."""
    if ":" not in spec:
        raise BriefError(f"{spec!r}: write a table as 'Name: column type, column type'")
    name, cols = spec.split(":", 1)
    out = []
    for c in [x.strip() for x in cols.split(",") if x.strip()]:
        parts = c.rsplit(" ", 1)
        if len(parts) != 2 or parts[1].lower() not in TYPES:
            raise BriefError(f"{c!r}: give each column a type ({', '.join(sorted(set(TYPES)))})")
        out.append((parts[0].strip(), TYPES[parts[1].lower()]))
    if not out:
        raise BriefError(f"{name.strip()}: no columns")
    return name.strip(), out


def parse_measure(spec):
    """'Sales: Total Sales = SUM ( Sales[Amount] )' -> ("Sales", "Total Sales", "SUM ( Sales[Amount] )")."""
    m = re.match(r"\s*([^:]+):\s*([^=]+?)\s*=\s*(.+)$", spec or "")
    if not m:
        raise BriefError(f"{spec!r}: write a measure as 'Table: Name = DAX'")
    return m.group(1).strip(), m.group(2).strip(), m.group(3).strip()


def parse_relate(spec):
    m = re.match(r"\s*([^\[]+)\[([^\]]+)\]\s*->\s*([^\[]+)\[([^\]]+)\]\s*$", spec or "")
    if not m:
        raise BriefError(f"{spec!r}: write a link as 'Sales[Order Date] -> Date[Date]'")
    return [x.strip() for x in m.groups()]


DATE_FORMULAS = {   # v1.13.17: the kit's own date table: every part from the date, by formula (the engine works it out)
    "Month Start": ("DATE ( YEAR ( 'Date'[Date] ), MONTH ( 'Date'[Date] ), 1 )", []),
    "Month": ("FORMAT ( 'Date'[Date], \"mmm\" )", ["sortByColumn: 'Month No'"]),
    "Month No": ("MONTH ( 'Date'[Date] )", []),
    "Year": ("YEAR ( 'Date'[Date] )", []),
}


def tmdl(tables, measures, relates, date_table):
    """{relative path: text} for a small model definition."""
    files = {"definition.pbism": '{\n  "version": "4.2",\n  "settings": {}\n}\n',
             "definition/database.tmdl": "database\n\tcompatibilityLevel: 1600\n",
             "definition/model.tmdl": "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"}
    if date_table and not any(t.lower() == "date" for t, _ in tables):
        tables = tables + [("Date", [("Date", "dateTime"), ("Month Start", "dateTime"), ("Month", "string"),
                                     ("Month No", "int64"), ("Year", "int64")])]
        first = next(((t, c) for t, cs in tables for c, ty in cs if ty == "dateTime" and t != "Date"), None)
        if first and not any(r[2] == "Date" for r in relates):
            relates = relates + [[first[0], first[1], "Date", "Date"]]
    names = {t for t, _ in tables}
    for t, _, _ in measures:
        if t not in names:
            raise BriefError(f"measure on {t}: there is no table {t}")
    for t, cols in tables:
        lines = [f"table {_q(t)}"] + (["\tdataCategory: Time"] if t == "Date" and date_table else []) + [""]
        for mt, mn, dax in measures:
            if mt == t:
                lines += [f"\tmeasure {_q(mn)} = {dax}", "\t\tformatString: #,0", ""]
        made = DATE_FORMULAS if t == "Date" and date_table else {}
        for c, ty in cols:
            if c in made:                         # v1.13.17: worked out from the date by its formula, never by name
                lines += [f"\tcolumn {_q(c)} = {made[c][0]}", f"\t\tdataType: {ty}"]
                if FORMATS.get(ty):
                    lines.append(f"\t\tformatString: {FORMATS[ty]}")
                lines += [f"\t\t{x}" for x in made[c][1]] + [""]
                continue
            lines += [f"\tcolumn {_q(c)}", f"\t\tdataType: {ty}"]
            if t == "Date" and c == "Date":
                lines.append("\t\tisKey")
            if FORMATS.get(ty):
                lines.append(f"\t\tformatString: {FORMATS[ty]}")
            lines += [f"\t\tsourceColumn: {c}", ""]
        cols = [(c, ty) for c, ty in cols if c not in made]
        header = ", ".join(f'"{c}"' for c, _ in cols)
        lines += [f"\tpartition {_q(t)} = m", "\t\tmode: import", f"\t\tsource = #table({{{header}}}, {{}})", ""]
        files[f"definition/tables/{t}.tmdl"] = "\n".join(lines)
    rel = []
    for i, (ft, fc, tt, tc) in enumerate(relates, 1):
        rel += [f"relationship r{i}", f"\tfromColumn: {_q(ft)}.{_q(fc)}", f"\ttoColumn: {_q(tt)}.{_q(tc)}", ""]
    if rel:
        files["definition/relationships.tmdl"] = "\n".join(rel)
    return files


def make(root, tables, measures=(), relates=(), date_table=True, name=None, out=print):
    """Write the model, its contract, made-up rows for every table, and the kit's own approval."""
    from . import projects as PJ
    root = pathlib.Path(root)
    r = PJ.detect_route(root)
    if r["route"] != "C":
        raise BriefError(f"this is route {r['route']}: the made-up model comes from your model there, with its own "
                         "approval window")
    ts = [parse_table(t) for t in tables]
    if not ts:
        raise BriefError("give at least one table (for example 'Sales: Order Date date, Region text, Amount number')")
    ms = [parse_measure(m) for m in measures]
    rs = [parse_relate(x) for x in relates]
    name = name or "Made-up model"
    folder = root / "design" / "reference" / "brief-model" / f"{name}.SemanticModel"
    for rel, text in tmdl(ts, ms, rs, date_table).items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text, encoding="utf-8")
    c, cfile = S.contract(str(folder), root)
    if any(f["kind"] == "enter-data" and not f.get("resolution") for f in c["flags"]):
        S.resolve(root, "enter-data", "synthesize", why="made-up rows (route C)", every=True, out=lambda *a: None)
    c = S.read_json(cfile)
    open_ = [f["id"] for f in c["flags"] if not f.get("resolution")]
    if open_:
        raise BriefError("the model needs a decision first: " + ", ".join(open_))
    import datetime
    c["approval"] = {"by": BY, "date": datetime.date.today().isoformat(), "hash": S.content_hash(c)}
    S.write_json(cfile, c)
    from . import status as ST
    ST.update(root, done="model")
    nt = len(c["tables"])
    nm = sum(len(t["measures"]) for t in c["tables"].values())
    out(f"Made the made-up model {name} from your requirements: {nt} table{'s' if nt != 1 else ''}, "
        f"{nm} measure{'s' if nm != 1 else ''}, every table with made-up rows. Nothing real to approve: your OK on "
        "the plan picture is the approval.")
    return folder
