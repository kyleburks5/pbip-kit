"""Calculated tables written into the model files (v1.12.2).

    pbik model table add <Model.SemanticModel> --name "Date" --expression "CALENDAR ( ... )" --column "Date:dateTime"

Why: calculated tables the agent added through the modeling MCP while Desktop had the model open didn't appear in
Desktop and weren't saved (the work kit's v1.18 Desktop checks). The likely cause, not confirmed in Desktop: the MCP
changes Desktop's open, in-memory model, and Desktop shows and saves only what it knows from its own editing: a new
table reaches its field list and its saved TMDL only through Desktop, and the kit's own rule (close Desktop without
saving after a reload) then drops whatever was left in memory. Measures and columns showed up; tables didn't. The kit
can't change how Desktop treats external changes, so it writes calculated tables into the TMDL directly, as
`pbik synth generate` already does for every made-up table, while Desktop is closed; Desktop reads them on open, and
a Calculate-only recalculation fills them.

The table is written as Desktop saves a calculated table: `partition <name> = calculated`, `mode: import`, the DAX as
the source, and one `column` per result column with `sourceColumn: [<name>]` (Desktop needs the columns declared).
Columns come from `--column Name:type` (int64, double, decimal, string, boolean, dateTime), or from a DATATABLE's own
column list. `ref table` is added to model.tmdl. An existing table is replaced only with --replace.
"""
import pathlib, re, uuid

from . import synthgen as SG

TYPES = ("int64", "double", "decimal", "string", "boolean", "dateTime")
DATATABLE_TYPES = {"INTEGER": "int64", "DOUBLE": "double", "CURRENCY": "decimal", "STRING": "string",
                   "BOOLEAN": "boolean", "DATETIME": "dateTime"}


BAD_CHARS = re.compile(r'[<>:"/\\|?*]')


class CalcTableError(Exception):
    pass


def definition(model):
    m = pathlib.Path(model)
    d = m / "definition" if (m / "definition").is_dir() else m
    if not (d / "model.tmdl").exists():
        raise CalcTableError(f"{model}: no definition/model.tmdl (a TMDL semantic model folder)")
    return d


def datatable_columns(expr):
    """[(name, type)] of a DATATABLE ( "Name", TYPE, ... ) expression, else []."""
    m = re.search(r"DATATABLE\s*\((.*)", expr or "", re.I | re.S)
    if not m:
        return []
    head = m.group(1).split("{", 1)[0]
    return [(n, DATATABLE_TYPES[t.upper()]) for n, t in re.findall(r'"([^"]+)"\s*,\s*(\w+)', head)
            if t.upper() in DATATABLE_TYPES]


def parse_columns(specs):
    out = []
    for s in specs or []:
        name, _, typ = s.rpartition(":")
        if not name or typ not in TYPES:
            raise CalcTableError(f"--column {s!r}: use Name:type with type one of {', '.join(TYPES)}")
        out.append((name, typ))
    return out


def table_text(name, expr, columns, hidden=()):
    L = [f"table {SG.q(name)}", f"\tlineageTag: {SG.tag(name)}", ""]
    for c, typ in columns:
        L += [f"\tcolumn {SG.q(c)}", f"\t\tdataType: {typ}"]
        if c in hidden:
            L.append("\t\tisHidden")
        L += [f"\t\tlineageTag: {SG.tag(name, c)}",
              f"\t\tsummarizeBy: {'sum' if typ in ('int64', 'double', 'decimal') else 'none'}",
              f"\t\tsourceColumn: [{c}]"]
        if typ == "dateTime":
            L.append("\t\tformatString: m/d/yyyy")
        L.append("")
    body = expr.strip().splitlines()
    L += [f"\tpartition {SG.q(name)} = calculated", "\t\tmode: import"]
    if len(body) == 1:
        L.append(f"\t\tsource = {body[0]}")
    else:
        L += ["\t\tsource ="] + ["\t\t\t\t" + ln.rstrip() for ln in body]
    return "\n".join(L + [""]) + "\n"


def add(model, name, expr, columns=None, replace=False, desktop_open=None):
    """Write the calculated table. Returns the .tmdl path. Refuses while Desktop is open (it would keep its own
    in-memory model and could save over the file)."""
    from .desktop import desktop_open as _open
    if (desktop_open or _open)():
        raise CalcTableError("Power BI Desktop is open: close it (File > Close, don't save) so it doesn't save its own "
                             "model over the new table; then add the table and reopen the report")
    from . import deskgate as DG
    DG.check(model, DG.WRITE)                              # v1.13.23: the one gate, before the two files change
    defn = definition(model)
    cols = list(columns or []) or datatable_columns(expr)
    if not cols:
        raise CalcTableError(f"{name}: give the table's columns (--column Name:type), or write it as a DATATABLE")
    if len({c for c, _ in cols}) != len(cols):
        raise CalcTableError(f"{name}: a column name is used twice")
    tables = defn / "tables"
    f = tables / (BAD_CHARS.sub("_", name) + ".tmdl")
    mt = (defn / "model.tmdl").read_text(encoding="utf-8")
    ref = f"ref table {SG.q(name)}"
    if (f.exists() or re.search(rf"^{re.escape(ref)}\s*$", mt, re.M)) and not replace:
        raise CalcTableError(f"{name}: the model already has this table (--replace to write it again)")
    tables.mkdir(exist_ok=True)
    f.write_text(table_text(name, expr, cols), encoding="utf-8")
    if not re.search(rf"^{re.escape(ref)}\s*$", mt, re.M):
        lines = mt.splitlines()
        last = max((i for i, ln in enumerate(lines) if ln.startswith("ref table ")), default=None)
        if last is None:
            lines += ["", ref]
        else:
            lines.insert(last + 1, ref)
        (defn / "model.tmdl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f
