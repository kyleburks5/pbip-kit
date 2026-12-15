"""pbik build: create or update pages and visuals from design/specs/layout.json, by visual ID, idempotently.

What layout.json drives (tools/pbik/README.md has the full key list):
- pages: display name, size, display option, background, page filters, visual interactions (NoFilter ...);
- visuals: folder '<ID>_<name>' from a template (design/templates/<type>.json), position and z-order, field bindings
  by role, sort, reference lines, visual filters (categorical, Top N), slicer default selection, button actions
  (page navigation by page id, clear all slicers, back, bookmark, web URL), container background / border / shadow /
  padding / title / subtitle, text box paragraphs, shape style, conditional formatting (measure colour, rules, data
  bars, gradient, image from measure) and raw properties.

Idempotent: every value is set in place, files are written only when their content changes, and properties pbik
wrote on an earlier run but no longer in layout.json are removed (tracked in the ID map). Visuals that left
layout.json are removed only with --prune.
"""
import copy, json, pathlib, re, shutil

KIT_ROOT = pathlib.Path(__file__).resolve().parents[3]       # the installed kit (v1.13.2: linked projects)

from . import bookmarks as BM
from . import deneb as DN
from . import fields as F
from . import fieldrefs as FR
from . import htmlcontent as HC
from . import deprecations as DEP
from . import schemaprops as SP
from . import unverified as UV
from . import versions
from . import basetheme as BT
from .objects import (b, chrome_off, colour_expr, drop_shadow, ex, i, load, n, native_ref, navigator_states, qref,
                      ref_labels, s, save, shape_objects, solid, solid_ex, theme_colour)
from .report import ID_RE, SCHEMA, Report, fail, stable_name

# roadmap gap 11: Microsoft's CHANGELOG for this kind isn't in schema-support.json, so targetDesktop doesn't cap it
MOBILE_SCHEMA = SCHEMA.format("visualContainerMobileState", "2.8.0")

TEXT_FIT = {"textbox": (-6, 12)}       # text boxes get 6px headroom and 12px extra height (audit_layout.py matches)
AXES = {"x": "xAxisReferenceLine", "category": "xAxisReferenceLine", "y": "y1AxisReferenceLine",
        "y1": "y1AxisReferenceLine", "value": "y1AxisReferenceLine", "y2": "y2AxisReferenceLine",
        "value2": "y2AxisReferenceLine"}
# Horizontal bar charts: the value axis is drawn along the bottom but is still y1 in PBIR (Rep 3 drivers-bars, saved by
# Desktop); xAxisReferenceLine is the category axis and draws nothing useful there.
HORIZONTAL = {"barChart", "clusteredBarChart", "hundredPercentStackedBarChart"}
TABLES = {"tableEx", "pivotTable"}
NO_QUERY = {"shape", "textbox", "actionButton", "image", "basicShape", "pageNavigator", "bookmarkNavigator"}
# Objects whose formatting Desktop keeps on selector {id: default} (counted in the Rep 4-7 files Desktop saved):
# per visual type, the objects, and whether `show` sits on that selector too (cards, button slicers) or stays
# selector-less (buttons, shapes).
STATEFUL = {
    "actionButton": ({"text", "fill", "outline", "icon", "shape", "glow"}, False),
    "shape": ({"fill", "outline"}, False),
    "cardVisual": ({"value", "label", "fillCustom", "outline", "shapeCustomRectangle", "accentBar", "image",
                    "cardCalloutArea", "divider", "shadowCustom", "glowCustom", "padding", "referenceLabelLayout"}, True),
    "advancedSlicerVisual": ({"value", "label", "fillCustom", "outline", "shapeCustomRectangle", "padding", "image"},
                             True),
}
SIZE_PROPS = re.compile(r"(size|fontsize)$", re.I)
LENGTH_PROPS = re.compile(r"(radius|curve|margin|padding|width|weight|top|bottom|left|right)$", re.I)
SLICER_MODES = {"list": "Basic", "basic": "Basic", "dropdown": "Dropdown", "between": "Between", "before": "Before",
                "after": "After"}
OPS = {"=": 0, "==": 0, ">": 1, ">=": 2, "<": 3, "<=": 4}
COLOUR_PROPS = re.compile(r"((color|colour)(primary|secondary)?|fill|fillcolor)$", re.I)   # v1.13.23: table bands
THEME_RE = re.compile(r"theme:(\d+)(?::(-?\d+(?:\.\d+)?))?")


# Roadmap gap 26: newer native visuals Microsoft Learn lists (What's new, October 2026; Azure Maps) that the kit's
# templates don't have yet. Their visualType ids aren't in any Desktop-saved file in the kit, so these are the names to
# look for once the Patterns page has them; the build warning below fires for any type without a template.
NEW_VISUALS = "the list slicer, the input slicer, Azure Maps (azureMap) and the Gantt chart"


# A tab stop hidden in Desktop's Selection pane (Tab order) is saved as this tabOrder (pbik-smoke-bulk save, Desktop
# 2.159.883.0, 2026-11-11; roadmap gap 21).
HIDDEN_TAB = -9999000


class BuildError(Exception):
    pass


class Ctx:
    def __init__(self, report, layout, tokens):
        self.report, self.layout, self.tokens = report, layout, tokens or {}
        self.res = F.Resolver(report, layout.get("measureTable"))
        self.owned_new = {}        # vid -> [[where, key, selector, prop]]
        self.strict = False        # --strict: a property outside Microsoft's schema is an error, not a warning
        self.filter_button = False  # v1.13.23: this Desktop's base theme has the table's "Filter (0)" button
        self.unverified = set()    # roadmap batch 2 features this build writes (pbikit/unverified.py)
        self.layout_orders = set()  # owners whose filterSortOrder pbik set on the last build (visual-map filterOrders)

    # tokens
    def colour(self, v):
        """'#hex', a tokens.json colour name, or a theme colour ({"theme": 0, "percent": -0.6} or "theme:0:-0.6",
        Desktop's ColorId: 0 background, 1 foreground, 2.. dataColors[0..]; and a shade) -> hex text or theme_colour()."""
        if v is None:
            return None
        if isinstance(v, dict) and "theme" in v:
            return theme_colour(v["theme"], v.get("percent", 0))
        if isinstance(v, str) and v.startswith("#"):
            return v
        if isinstance(v, str) and v.startswith("theme:"):
            m = THEME_RE.fullmatch(v)
            if not m:
                raise BuildError(f"colour {v!r}: write a theme colour as theme:<index> or theme:<index>:<percent>")
            return theme_colour(m.group(1), m.group(2) or 0)
        for path in (f"colors.{v}", str(v)):
            cur = self.tokens
            for part in path.split("."):
                cur = cur.get(part) if isinstance(cur, dict) else None
            if isinstance(cur, str) and (cur.startswith("#") or cur.startswith("theme:")):
                return self.colour(cur)
        raise BuildError(f"colour {v!r} is not a hex value, a theme colour or a tokens.json colour")

    def number(self, v, group="fontPt"):
        if isinstance(v, (int, float)):
            return v
        cur = self.tokens.get(group, {}).get(v) if isinstance(v, str) else None
        if cur is None:
            cur = self.tokens
            for part in str(v).split("."):
                cur = cur.get(part) if isinstance(cur, dict) else None
        if not isinstance(cur, (int, float)):
            raise BuildError(f"{v!r} is not a number or a tokens.json {group} value")
        return cur

    def font(self, v=None):
        fam = self.tokens.get("font", {}).get("family", "Segoe UI")
        if v in (None, "regular"):
            return fam
        if v in ("semibold", "bold", "light"):
            return f"{fam} {v.capitalize()}"
        if str(v).startswith("font."):                # v1.13.23: a font the layout's own tokens name
            return (self.tokens.get("font") or {}).get(v[5:], fam)
        return v

    def field(self, text):
        try:
            return self.res.field(text)
        except F.FieldError as e:
            raise BuildError(str(e))


# ---------------------------------------------------------------- object lists with ownership
def _sel_key(sel):
    return json.dumps(sel, sort_keys=True) if sel is not None else None


def set_prop(ctx, vid, d, where, key, selector, prop, value):
    """Set one property on the entry of <where>[key] with exactly this selector (created if missing), in place."""
    objs = d.setdefault("visual", {}).setdefault(where, {}) if where != "page" else d.setdefault("objects", {})
    lst = objs.setdefault(key, [])
    entry = next((e for e in lst if e.get("selector") == selector), None)
    if entry is None:
        entry = {"properties": {}}
        if selector is not None:
            entry["selector"] = selector
        lst.append(entry)
    entry.setdefault("properties", {})[prop] = value
    ctx.owned_new.setdefault(vid, []).append([where, key, _sel_key(selector), prop])


def ensure_entry(ctx, vid, d, where, key, selector):
    """An object entry with this selector and no properties (Desktop keeps some, e.g. columnFormatting: [{}])."""
    lst = d.setdefault("visual", {}).setdefault(where, {}).setdefault(key, [])
    if not any(e.get("selector") == selector for e in lst):
        e = {"properties": {}}
        if selector is not None:
            e["selector"] = selector
        lst.append(e)
    ctx.owned_new.setdefault(vid, []).append([where, key, _sel_key(selector), None])


def release(d, where, key, sel_key, prop):
    if where == "top":                          # a top-level key pbik owns (parentGroupName)
        d.pop(key, None)
        return
    if where == "query":                        # a query key pbik owns (options, roadmap gap 16)
        d.get("visual", {}).get("query", {}).pop(key, None)
        return
    if where == "group":                        # a group formatting property pbik wrote (roadmap gap 27)
        objs = (d.get("visualGroup") or {}).get("objects") or {}
        for e in list(objs.get(key, [])):
            if not e.get("selector"):
                e.get("properties", {}).pop(prop, None)
                if not e.get("properties"):
                    objs[key].remove(e)
        if key in objs and not objs[key]:
            del objs[key]
        if "objects" in d.get("visualGroup", {}) and not objs:
            del d["visualGroup"]["objects"]
        return
    if where == "annotations":                  # an annotation pbik wrote (roadmap gap 13)
        lst = d.get("annotations") or []
        lst[:] = [a for a in lst if a.get("name") != key]
        if "annotations" in d and not lst:
            del d["annotations"]
        return
    if where == "visual":                       # a visual-level key pbik owns (syncGroup)
        d.get("visual", {}).pop(key, None)
        return
    objs = d.get("visual", {}).get(where, {}) if where != "page" else d.get("objects", {})
    if prop is None:                            # an empty entry pbik added
        lst = objs.get(key, [])
        lst[:] = [e for e in lst if not (_sel_key(e.get("selector")) == sel_key and not e.get("properties"))]
        if key in objs and not objs[key]:
            del objs[key]
        return
    lst = objs.get(key, [])
    for e in list(lst):
        if _sel_key(e.get("selector")) == sel_key and prop in e.get("properties", {}):
            del e["properties"][prop]
            if not e["properties"]:
                lst.remove(e)
    if key in objs and not objs[key]:
        del objs[key]


def set_entries(ctx, vid, d, where, key, entries):
    """Write a whole list of entries (selector + properties) through set_prop."""
    for e in entries:
        for prop, val in e["properties"].items():
            set_prop(ctx, vid, d, where, key, e.get("selector"), prop, val)


# ---------------------------------------------------------------- value helpers
TOKEN_PATH = re.compile(r"[a-z][A-Za-z]*\.[A-Za-z][A-Za-z0-9]*")


def prop_value(ctx, prop, v):
    """Raw layout value -> PBIR property value."""
    if isinstance(v, dict):
        if "fx" in v:
            return solid_ex(fmt_field(ctx, v["fx"], prop))
        if "expr" in v:
            return ex(ctx.field(v["expr"]))
        if "int" in v:
            return i(v["int"])
        if "color" in v:
            return solid(ctx.colour(v["color"]))
        if "theme" in v:
            return solid(ctx.colour(v))
        if "raw" in v:
            return v["raw"]
        raise BuildError(f"{prop}: unknown value {v}")
    if isinstance(v, bool):
        return b(v)
    if isinstance(v, (int, float)):
        return n(v)
    if isinstance(v, str) and (v.startswith("#") or v.startswith("theme:") or COLOUR_PROPS.search(prop)):
        try:
            return solid(ctx.colour(v))
        except BuildError:
            if v.startswith(("#", "theme:")):
                raise
    if isinstance(v, str) and TOKEN_PATH.fullmatch(v) and v.split(".")[0] in ctx.tokens:
        # a token path ("control.radius"): its value, or stop. Writing the name as text put 'control.tileRadius' in a
        # number property, and Desktop's button slicers then took no clicks (Desktop review 2026-11-17)
        grp, name = v.split(".", 1)
        val = ctx.tokens[grp].get(name) if isinstance(ctx.tokens[grp], dict) else None
        if isinstance(val, bool) or val is None or isinstance(val, (dict, list)):
            raise BuildError(f"{prop}: token {v!r} doesn't exist in tokens.json ({grp}: "
                             f"{', '.join(k for k in ctx.tokens[grp] if not k.startswith('_'))})")
        if isinstance(val, (int, float)):
            return n(val)
        if isinstance(val, str) and val.startswith("#"):
            return solid(ctx.colour(val))
        return s(val)
    if isinstance(v, str) and SIZE_PROPS.search(prop):        # a token name ("kpi") is a size, never text
        return n(ctx.number(v, "fontPt"))
    if isinstance(v, str) and LENGTH_PROPS.search(prop):
        try:
            return n(ctx.number(v, "container"))
        except BuildError:
            pass
    return s(v)


def fmt_field(ctx, text, what):
    """A formatting value bound to data: a measure, or an aggregated column (Min(T[C]) / First(T[C]), which Desktop
    saves as Aggregation Function 3, Rep 6 and 7). A bare column can't drive formatting."""
    fld = ctx.field(text)
    if "Column" in fld:
        raise BuildError(f"{what}: {text!r} is a column; formatting needs a measure or an aggregation such as "
                         f"First({text}) or Min({text})")
    return fld


def selector_of(ctx, text):
    """Selector shorthand: default / hover / selected / disabled, * (data points), [Field] or Table[Column]
    (metadata), a JSON object for any other selector exactly as Desktop saves it ('@{"metadata": ..., "id": ...}'),
    or any other text as an id."""
    if text is None:
        return None
    if text.lstrip().startswith("{"):
        try:
            sel = json.loads(text)
        except json.JSONDecodeError as e:
            raise BuildError(f"selector {text[:60]!r} is not valid JSON: {e}")
        if not isinstance(sel, dict):
            raise BuildError(f"selector {text[:60]!r} must be a JSON object")
        return sel
    if text in ("default", "hover", "selected", "disabled"):
        return {"id": text}
    if text in ("*", "points"):
        return {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
    if text.startswith("["):
        return {"metadata": qref(ctx.field(text))}
    if "[" in text:
        return {"metadata": qref(ctx.field(text))}
    return {"id": text}


# ---------------------------------------------------------------- per-visual parts
def apply_empty_query(v, d, tpl, existing=False):
    """Visuals without fields: Desktop saves `query: {queryState: {}}` on shapes, text boxes, buttons and navigators,
    but not always (Rep 5's auto title had none). layout `emptyQuery` true/false decides; otherwise a new visual
    follows its template (harvest keeps an empty query), and without a template the visual type."""
    if "bindings" in v:
        return
    if "emptyQuery" in v:
        want = bool(v["emptyQuery"])
    elif tpl is not None:
        want = "query" in tpl.get("visual", {})
    elif existing:
        return                                   # existing visual: leave what is there
    else:
        want = v["type"] in NO_QUERY
    if want:
        d["visual"].setdefault("query", {"queryState": {}})
    elif d["visual"].get("query") == {"queryState": {}}:
        del d["visual"]["query"]


# one field-parameter row: ("Label", NAMEOF('Table'[Field]), order)
FP_ITEM = re.compile(r"""\(\s*"((?:[^"]|"")*)"\s*,\s*NAMEOF\s*\(\s*('(?:[^']|'')+'|[^\[\s(]+)\s*\[([^\]]+)\]\s*\)"""
                     r"""\s*,\s*(-?\d+)""")


def field_parameter(ctx, spec):
    """A field parameter binding -> (projections, fieldParameters entry without index).
    The fields come from the parameter's calculated table in the TMDL ({("Label", NAMEOF('T'[C]), order), ...}),
    in parameter order. project "all" (default): every field, the first active, as the Rep 3 helper did (Desktop
    confirmed); "selected": only the selected field (spec `selected`: its label, default the first), with its label as
    displayName, the form Desktop saved in Rep 5."""
    par = ctx.field(spec["fieldParameter"])
    if "Column" not in par:
        raise BuildError(f"fieldParameter {spec['fieldParameter']!r} must be the parameter's column")
    table = par["Column"]["Expression"]["SourceRef"]["Entity"]
    model = ctx.res.model
    t = model.tables.get(table) if model else None
    src = next((p[1] for p in (t.partitions if t else []) if p[0] == "calculated" and p[1]), None)
    if not src:
        raise BuildError(f"{table}: no calculated-table definition in the TMDL, so its fields are unknown")
    items = re.findall(FP_ITEM, src)
    if not items:
        raise BuildError(f"{table}: no NAMEOF fields found in its definition")
    fields = []
    for label, tbl, name, order in sorted(items, key=lambda x: int(x[3])):
        tbl = tbl.strip("'").replace("''", "'")
        notation = f"'{tbl}'[{name}]"
        fields.append((label.replace('""', '"'), ctx.field(notation)))
    mode = spec.get("project", "all")
    if mode == "selected":
        want = spec.get("selected") or fields[0][0]
        hit = [f for f in fields if f[0] == want]
        if not hit:
            raise BuildError(f"{table}: no field labelled {want!r} ({[f[0] for f in fields]})")
        fields = hit
    elif mode != "all":
        raise BuildError(f"fieldParameter project {mode!r} (all, selected)")
    projs = []
    for k, (label, f) in enumerate(fields):
        p = {"field": f, "queryRef": qref(f), "nativeQueryRef": native_ref(f)}
        if k == 0:
            p["active"] = True
        if mode == "selected":
            p["displayName"] = spec.get("displayName", label)
        projs.append(p)
    return projs, {"parameterExpr": par, "length": len(projs)}


def tmdl_hierarchies(model, table):
    """{hierarchy: [levels]} read from the table's TMDL file (hierarchy <name> / level <name> lines)."""
    t = model.tables.get(table) if model else None
    if t is None or not t.file:
        return {}
    out, cur = {}, None
    f = pathlib.Path(t.file)
    f = f if f.is_absolute() or f.exists() else model.folder.parent / f if (model.folder.parent / f).exists() else model.folder / f
    if not f.exists():
        return {}
    for line in open(f, encoding="utf-8-sig"):
        m = re.match(r"^\t(hierarchy)\s+('(?:[^']|'')+'|\S+)", line) or re.match(r"^\t\t(level)\s+('(?:[^']|'')+'|\S+)", line)
        if not m:
            if re.match(r"^\t\S", line):
                cur = None
            continue
        name = m.group(2).strip("'").replace("''", "'")
        if m.group(1) == "hierarchy":
            cur = name
            out[cur] = []
        elif cur:
            out[cur].append(name)
    return out


def hierarchy_level(ctx, spec):
    """A binding {hierarchy: "Table[Hierarchy]", level: "Year"} -> a HierarchyLevel projection (roadmap gap 8), the
    hierarchy and level checked against the TMDL."""
    _, table, hname = ctx.res.parse(spec["hierarchy"])
    if not table:
        raise BuildError(f"hierarchy {spec['hierarchy']!r}: write Table[Hierarchy]")
    if ctx.res.model:
        hs = tmdl_hierarchies(ctx.res.model, table)
        if hname not in hs:
            raise BuildError(f"{spec['hierarchy']!r}: no hierarchy {hname!r} in {table} ({', '.join(hs) or 'none'})")
        if spec["level"] not in hs[hname]:
            raise BuildError(f"{spec['hierarchy']!r}: no level {spec['level']!r} ({', '.join(hs[hname])})")
    fld = {"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression": {"SourceRef": {"Entity": table}},
                                                            "Hierarchy": hname}}, "Level": spec["level"]}}
    # Desktop marks the first level active and every other level of the hierarchy active: false (pbik-smoke-bulk save,
    # 2026-11-11); apply_query sets them
    return {"field": fld, "queryRef": f"{table}.{hname}.{spec['level']}", "nativeQueryRef": spec["level"]}


def level_active(v, p, projs):
    """A drillable visual (matrix, chart) shows one level: the first is active, as Desktop saves it. A table has no
    drill, so it shows only the active level: none is marked (v1.13.11 Desktop round, a table showed only Year)."""
    if v["type"] != "tableEx":
        p["active"] = not any("HierarchyLevel" in x["field"] for x in projs)
    return p


def date_level(ctx, spec):
    """v1.13.11: a binding {dateLevel: "Table[Date column]", level: "Year"}: a level of the automatic date/time
    hierarchy Power BI gives a date column. On pbik's made-up model, the hidden date table that stands in for it
    (annotation PBIK_AutoDateFor, synthgen.auto_date_tmdl): its Date Hierarchy. Elsewhere (the live model, automatic
    date/time on), the column's own variation, as Desktop writes it."""
    _, table, col = ctx.res.parse(spec["dateLevel"])
    if not table:
        raise BuildError(f"dateLevel {spec['dateLevel']!r}: write Table[Column]")
    lvl = spec["level"]
    if lvl not in ("Year", "Quarter", "Month", "Day"):
        raise BuildError(f"dateLevel {spec['dateLevel']!r}: level {lvl!r} isn't Year, Quarter, Month or Day")
    want = f"{table}[{col}]".casefold()
    stand_in = next((t.name for t in (ctx.res.model.tables.values() if ctx.res.model else [])
                     if str(t.annotations.get("PBIK_AutoDateFor", "")).strip().strip("'").casefold().replace(
                         "'", "") == want.replace("'", "")), None)
    if stand_in:
        src = {"SourceRef": {"Entity": stand_in}}
        ref = f"{stand_in}.Date Hierarchy.{lvl}"
    else:
        src = {"PropertyVariationSource": {"Expression": {"SourceRef": {"Entity": table}}, "Name": "Variation",
                                           "Property": col}}
        ref = f"{table}.{col}.Variation.Date Hierarchy.{lvl}"
        ctx.unverified.add("date-variations")
    fld = {"HierarchyLevel": {"Expression": {"Hierarchy": {"Expression": src, "Hierarchy": "Date Hierarchy"}},
                              "Level": lvl}}
    return {"field": fld, "queryRef": ref, "nativeQueryRef": f"{col} {lvl}"}


VC_TYPES = {"Binary", "Boolean", "Date", "DateTime", "DateTimeZone", "Decimal", "Double", "Duration", "Integer", "Json",
            "None", "Null", "Text", "Time", "Variant"}


def visual_calc(ctx, spec):
    """A binding {calc: "<name>", expression: "<DAX>", dataType} -> a visual calculation projection (roadmap gap 10):
    field {NativeVisualCalculation: {Language: dax, Expression, Name[, DataType]}}, queryRef and nativeQueryRef the
    name. The DAX isn't checked here (it runs on the visual's own matrix)."""
    name, expr = spec["calc"], spec.get("expression")
    if not name or not expr:
        raise BuildError(f"visual calculation {name!r} needs a name (calc) and an expression")
    vc = {"Language": "dax", "Expression": expr, "Name": name}
    if spec.get("dataType"):
        if spec["dataType"] not in VC_TYPES:
            raise BuildError(f"visual calculation {name!r}: dataType {spec['dataType']!r} ({', '.join(sorted(VC_TYPES))})")
        vc["DataType"] = spec["dataType"]
    ctx.unverified.add("visual-calcs")
    return {"field": {"NativeVisualCalculation": vc}, "queryRef": name, "nativeQueryRef": name}


def sparkline(ctx, spec):
    """A binding {sparkline: "[Measure]", by: "T[C]"} (tables and matrices) -> field {SparklineData: {Measure,
    Groupings: [column], PointsPerSparkline: 52}} (roadmap gap 10; 52 is the only value the schema allows)."""
    m = ctx.field(spec["sparkline"])
    if "Measure" not in m:
        raise BuildError(f"sparkline {spec['sparkline']!r} must be a measure")
    by = ctx.field(spec.get("by", ""))
    if "Column" not in by:
        raise BuildError(f"sparkline {spec['sparkline']!r}: `by` must be a column (the x axis, e.g. a month)")
    ctx.unverified.add("visual-calcs")
    return {"field": {"SparklineData": {"Measure": m, "Groupings": [by], "PointsPerSparkline": 52}},
            "queryRef": f"SparklineData({qref(m)}_[{qref(by)}])",
            "nativeQueryRef": f"{m['Measure']['Property']} by {by['Column']['Property']}"}   # Desktop's well label


QUERY_OPTIONS = {"binnedLineSample": "allowBinnedLineSample", "overlappingPointsSample": "allowOverlappingPointsSample"}


def apply_query_options(ctx, vid, v, d):
    """queryOptions (roadmap gap 16): {binnedLineSample, overlappingPointsSample} -> query.options (better sampling
    for line and scatter charts). Owned."""
    qo = v.get("queryOptions")
    if not qo:
        return
    unknown = set(qo) - set(QUERY_OPTIONS)
    if unknown:
        raise BuildError(f"{vid}: queryOptions {sorted(unknown)} ({', '.join(QUERY_OPTIONS)})")
    d["visual"].setdefault("query", {"queryState": {}})["options"] = {QUERY_OPTIONS[k]: bool(x) for k, x in qo.items()}
    ctx.owned_new.setdefault(vid, []).append(["query", "options", None, None])
    tree_gate(ctx, vid, d.get("$schema", ""), ["visual", "query", "options"], d["visual"]["query"]["options"])


def apply_expand(ctx, vid, v, d):
    """expand: "all" (matrix): every Rows level but the last expanded, as expansionStates (roadmap gap 8; schema
    #ExpansionState: roles, levels with queryRefs and isCollapsed, root isToggled). Owned."""
    if not v.get("expand"):
        return
    if v.get("expand") != "all" or v["type"] != "pivotTable":
        raise BuildError(f"{vid}: expand takes \"all\" on a matrix (pivotTable)")
    rows = d["visual"].get("query", {}).get("queryState", {}).get("Rows", {}).get("projections", [])
    if len(rows) < 2:
        raise BuildError(f"{vid}: expand needs two or more Rows fields")
    d["visual"]["expansionStates"] = [{"roles": ["Rows"],
                                        "levels": [{"queryRefs": [p["queryRef"]], "isCollapsed": k == len(rows) - 1,
                                                    "identityKeys": [p["field"]], "isPinned": True} for k, p in enumerate(rows)],
                                        "root": {"isToggled": True}}]
    for p in rows:
        p["active"] = True
    ctx.owned_new.setdefault(vid, []).append(["visual", "expansionStates", None, None])
    ctx.unverified.add("hierarchies")
    tree_gate(ctx, vid, d.get("$schema", ""), ["visual", "expansionStates"], d["visual"]["expansionStates"])


AGG_LABELS = {0: "Sum", 1: "Average", 2: "Count (Distinct)", 3: "Min", 4: "Max", 5: "Count", 6: "Median",
              7: "Standard deviation", 8: "Variance"}


def unique_native_refs(qs):
    """Desktop refuses a query whose select clause has two expressions with one native reference name ("Could not
    resolve the QueryDefinition", pbik-smoke-bulk, 2026-11-11, roadmap gaps 9 and 10). The first keeps its plain name;
    a later aggregation of the same column takes Desktop's field-well label ("Median of Amount",
    "Percentile.Inc(Amount, 0.9)"), anything else a number."""
    seen = set()
    for role in qs.values():
        for p in role.get("projections", []):
            name = p.get("nativeQueryRef")
            if name not in seen:
                seen.add(name)
                continue
            f = p["field"]
            if "Aggregation" in f:
                name = f"{AGG_LABELS.get(f['Aggregation'].get('Function'), 'Value')} of {name}"
            elif "Percentile" in f:
                name = f"Percentile.Inc({name}, {f['Percentile']['K']:g})"
            base, k = name, 2
            while name in seen:
                name, k = f"{base} {k}", k + 1
            p["nativeQueryRef"] = name
            seen.add(name)


def apply_query(ctx, v, d):
    if "bindings" not in v and "sort" not in v:
        return
    vis = d.setdefault("visual", {})
    if "bindings" in v:
        qs = {}
        sums = custom_measure_roles(ctx, v)
        for role, items in v["bindings"].items():
            projs = []
            fparams = []
            for it in (items if isinstance(items, list) else [items]):
                spec = it if isinstance(it, dict) else {"field": it}
                if "calc" in spec:                          # roadmap gap 10
                    projs.append(visual_calc(ctx, spec))
                    continue
                if "sparkline" in spec:
                    if v["type"] not in TABLES:
                        raise BuildError(f"{v['id']}: sparklines are for tables and matrices")
                    projs.append(sparkline(ctx, spec))
                    continue
                if "dateLevel" in spec:                     # v1.13.11: an automatic date/time level
                    projs.append(level_active(v, date_level(ctx, spec), projs))
                    continue
                if "hierarchy" in spec:                     # roadmap gap 8
                    projs.append(level_active(v, hierarchy_level(ctx, spec), projs))
                    continue
                if "fieldParameter" in spec:
                    fp_projs, fp = field_parameter(ctx, spec)
                    fparams.append({**fp, "index": len(projs)})
                    projs.extend(fp_projs)
                    continue
                f = ctx.field(spec["field"])
                if role in sums and "Column" in f:      # a column in a custom visual's value well: Sum of it
                    f = {"Aggregation": {"Expression": f, "Function": 0}}
                if "Percentile" in f or (f.get("Aggregation") or {}).get("Function", 0) >= 6:
                    ctx.unverified.add("aggregations")          # roadmap gap 9
                q = qref(f)
                p = {"field": f, "queryRef": q, "nativeQueryRef": native_ref(f)}   # the field's name, not displayName
                if spec.get("displayName"):
                    p["displayName"] = spec["displayName"]
                if spec.get("hidden"):          # a field the visual needs but doesn't show (UDF card, calc mode)
                    p["hidden"] = True
                if spec.get("active") or (not projs and (role == "Category" or (role == "Values" and v["type"] in (
                        "slicer", "listSlicer")))):     # listSlicer: as Desktop saved it (pbik-smoke-bulk, 2026-11-11)
                    p["active"] = True          # Desktop marks the first category (and classic slicer) field active
                if spec.get("active") is False:  # batch 3 item 11: e.g. a matrix's saved second row level
                    p["active"] = False
                projs.append(p)
            if role == "Rows" and any(p.get("active") is False for p in projs[1:]) and "active" not in projs[0]:
                projs[0]["active"] = True     # batch 4 item 7: Desktop marks the first row field active then
            qs[role] = {"projections": projs}
            if fparams:
                qs[role]["fieldParameters"] = [{"parameterExpr": f["parameterExpr"], "index": f["index"],
                                                "length": f["length"]} for f in fparams]
        unique_native_refs(qs)
        vis.setdefault("query", {})["queryState"] = qs
    if "sort" in v:
        srt = v["sort"] if isinstance(v["sort"], list) else [v["sort"]]
        sd = {"sort": [{"field": ctx.field(x["field"]), "direction": x.get("direction", "Descending")} for x in srt]}
        # Desktop drops isDefaultSort: false on save (Desktop test round 1) and keeps true: "default": true writes it
        if any(x.get("default") for x in srt):
            sd["isDefaultSort"] = True
        vis.setdefault("query", {})["sortDefinition"] = sd


def build_filter(ctx, owner, k, spec):
    name = "pbik_" + stable_name(owner, k, spec.get("field"), length=16)
    fld = ctx.field(spec["field"])
    typ = str(spec.get("type", "Categorical")).lower()
    if "Measure" in fld:
        if owner.startswith("page:") or owner == "report":
            raise BuildError(f"{owner}: {spec['field']} is a measure: Power BI filters on a measure only at visual "
                             "level; move the filter to each visual's `filters`")
        if spec.get("op") not in OPS or "value" not in spec:
            raise BuildError(f"{owner}: measure filter {spec['field']} needs `op` ({', '.join(OPS)}) and `value`")
        f = F.measure_filter(name, fld, OPS[spec["op"]], spec["value"])
    elif "Column" not in fld:
        raise BuildError(f"{owner}: filter field {spec['field']!r} must be a column or a measure")
    elif spec.get("type", "Categorical").lower() == "topn":
        f = F.topn_filter(name, fld, ctx.field(spec["by"]), spec.get("n", 5),
                          bottom=spec.get("direction", "Top").lower() == "bottom")
    elif typ == "categorical":
        f = F.categorical_filter(name, fld, ctx.res.column_type(fld), spec.get("values", []), spec.get("invert", False))
    elif typ == "range":                                         # roadmap gap 4 (UNVERIFIED in Desktop)
        f = F.range_filter(name, fld, ctx.res.column_type(fld), spec.get("min"), spec.get("max"))
    elif typ == "advanced":
        f = F.advanced_filter(name, fld, ctx.res.column_type(fld), spec.get("conditions") or [], spec.get("join", "and"))
    elif typ == "relativedate":
        f = F.relative_date_filter(name, fld, spec.get("last"), spec.get("unit", "days"))
    else:
        raise BuildError(f"{owner}: filter type {spec['type']!r} not supported (Categorical, TopN, Range, Advanced, "
                         "RelativeDate; a measure: op, value)")
    if typ in ("range", "advanced", "relativedate"):
        ctx.unverified.add("filters")
    if spec.get("displayName"):
        f["displayName"] = str(spec["displayName"])
        ctx.unverified.add("filters")
    if spec.get("ordinal") is not None:
        if isinstance(spec["ordinal"], bool) or not isinstance(spec["ordinal"], int):
            raise BuildError(f"{owner}: filter ordinal must be a whole number")
        f["ordinal"] = spec["ordinal"]
        ctx.unverified.add("filters")
    if spec.get("hidden"):
        f["isHiddenInViewMode"] = True
    if spec.get("locked"):
        f["isLockedInViewMode"] = True
    return f


FILTER_ORDER = {"ascending": "Ascending", "descending": "Descending", "custom": "Custom"}


def apply_filters(ctx, owner, d, specs, order=None):
    """Replace pbik's own filters (name pbik_*) in place; keep filters made in Desktop. order: filterSortOrder
    (ascending, descending, custom = by each filter's ordinal; roadmap gap 4)."""
    fc = d.setdefault("filterConfig", {}).setdefault("filters", [])
    try:                                    # v1.13.9: a filter still waiting for a person's value isn't written
        new = [build_filter(ctx, owner, k, sp) for k, sp in enumerate(specs or [])
               if not (sp.get("ask") and not sp.get("values"))]
        for sp in specs or []:
            if sp.get("ask") and not sp.get("values"):
                ctx.res.warnings.append(f"{owner}: the filter on {sp.get('field')} waits for a value (ask the person)")
    except F.FieldError as e:
        raise BuildError(f"{owner}: {e}")
    if order is not None:
        o = FILTER_ORDER.get(str(order).lower())
        if not o:
            raise BuildError(f"{owner}: filterOrder {order!r} ({', '.join(FILTER_ORDER)})")
        d["filterConfig"]["filterSortOrder"] = o
        ctx.unverified.add("filters")
    for f in new:
        tree_gate(ctx, owner, d.get("$schema", ""), ["filterConfig", "filters"], f)
    names = {f["name"] for f in new}
    for f in new:
        pos = next((k for k, x in enumerate(fc) if x.get("name") == f["name"]), None)
        if pos is None:
            fc.append(f)
        else:
            fc[pos] = f
    fc[:] = [x for x in fc if not (x.get("name", "").startswith("pbik_") and not x["name"].startswith("pbik_dt_")
                                   and x["name"] not in names)]
    if not fc:
        del d["filterConfig"]["filters"]
        if not d["filterConfig"]:
            del d["filterConfig"]
    elif order is None and fc and d["filterConfig"].get("filterSortOrder") and owner in ctx.layout_orders:
        d["filterConfig"].pop("filterSortOrder")              # pbik set it on an earlier build; the key went


def apply_reference_lines(ctx, vid, v, d):
    for k, rl in enumerate(v.get("referenceLines", [])):
        axis = str(rl.get("axis", "value"))
        key = AXES.get(axis)
        if not key:
            raise BuildError(f"{vid}: reference line axis {axis!r} (value, value2, category; or x, y1, y2)")
        if axis == "x" and v["type"] in HORIZONTAL:
            raise BuildError(f"{vid}: on a {v['type']} the value axis is y1 even though it runs along the bottom; "
                             "use axis \"value\" (x is the category axis)")
        val = rl["value"]
        props = {"show": b(True),
                 "value": ex(ctx.field(val)) if isinstance(val, str) else n(val),
                 "lineColor": solid(ctx.colour(rl.get("color", "text"))),
                 "transparency": n(rl.get("transparency", 0)),
                 "style": s(rl.get("style", "dashed")),
                 "width": n(rl.get("width", 1)),
                 "position": s(rl.get("position", "front"))}
        if rl.get("label"):
            props["displayName"] = s(rl["label"])
        if rl.get("dataLabel", bool(rl.get("label"))):
            props.update({"dataLabelShow": b(True),
                          "dataLabelColor": solid(ctx.colour(rl.get("labelColor", rl.get("color", "text")))),
                          "dataLabelText": s(rl.get("labelText", "ValueAndName")),
                          "dataLabelHorizontalPosition": s(rl.get("labelHorizontal", "left")),
                          "dataLabelVerticalPosition": s(rl.get("labelVertical", "above"))})
        for prop, val in props.items():
            set_prop(ctx, vid, d, "objects", key, {"id": str(k + 1)}, prop, val)


def shadow_props(ctx, spec):
    pbi = ctx.tokens.get("container", {}).get("pbiShadow", {})
    colour = "#000000"
    m = re.search(r"rgba?\(([^)]+)\)", ctx.tokens.get("container", {}).get("shadow", ""))
    if (ctx.tokens.get("colors") or {}).get("shadow"):        # v1.13.3: the colour scheme's own shadow colour
        colour, m = ctx.colour("shadow"), None
    if m:
        r_, g_, b_ = (int(float(x)) for x in m.group(1).split(",")[:3])
        colour = f"#{r_:02X}{g_:02X}{b_:02X}"
    spec = spec if isinstance(spec, dict) else {}
    return drop_shadow(ctx.colour(spec["color"]) if "color" in spec else colour, spec.get("blur", pbi.get("blur", 10)),
                       spec.get("distance", pbi.get("distance", 3)), spec.get("angle", 90),
                       spec.get("transparency", pbi.get("transparency", 90)))[0]["properties"]


def box_part(x):
    """v1.13.4: a container background or border as layout.json may give it: false / "off" -> False (none),
    true / "on" -> {} (the theme's colour), a colour name or hex -> {"color": it}, a dict as it is. Never a crash."""
    if x is None or x is True:
        return {}
    if x is False:
        return False
    if isinstance(x, (int, float)):
        return {} if x else False
    if isinstance(x, str):
        low = x.strip().lower()
        if low in ("off", "false", "no", "none", "hide", "hidden", ""):
            return False
        if low in ("on", "true", "yes", "show", "default", "theme"):
            return {}
        return {"color": x}
    return x if isinstance(x, dict) else {}


def apply_container(ctx, vid, v, d):
    c = v.get("container")
    if c is None:
        return
    if c == "panel":                               # v1.13.3: the visual draws the panel itself
        c = {"background": {"color": "card"}, "border": {"color": "border", "width": 1, "radius": "container.radius"},
             "shadow": True, "padding": "container.padding"}
    if c == "off" or isinstance(c, dict) and c.get("off"):   # v1.13.23: {"off": true, "keepLayerOrder": true}
        tmp = {"visual": {}}
        chrome_off(tmp)
        for key, entries in tmp["visual"]["visualContainerObjects"].items():
            set_entries(ctx, vid, d, "visualContainerObjects", key, entries)
        if c == "off":
            return

    def put(key, props):
        for prop, val in props.items():
            set_prop(ctx, vid, d, "visualContainerObjects", key, None, prop, val)

    if "background" in c:
        bg = box_part(c["background"])
        put("background", {"show": b(False)} if bg is False else
            {"show": b(True), "color": solid(ctx.colour(bg.get("color", "card"))), "transparency": n(bg.get("transparency", 0))})
    if "border" in c:
        bd = box_part(c["border"])
        props = {"show": b(False)} if bd is False else {"show": b(True), "color": solid(ctx.colour(bd.get("color", "border"))),
                                                        "width": n(bd.get("width", 1))}
        if bd and "radius" in bd:
            props["radius"] = n(ctx.number(bd["radius"], "container"))
        put("border", props)
    if "shadow" in c:
        put("dropShadow", {"show": b(False)} if c["shadow"] is False else shadow_props(ctx, c["shadow"]))
    if "padding" in c:
        p = c["padding"]
        p = [p] * 4 if isinstance(p, (int, float, str)) else p
        t, r, bt, l_ = (ctx.number(x, "container") for x in p)
        put("padding", {"top": n(t), "right": n(r), "bottom": n(bt), "left": n(l_)})
    for key, src in (("title", "title"), ("subTitle", "subtitle")):
        if src in c:
            tv = c[src]
            if tv is False:
                put(key, {"show": b(False)})
                continue
            tv = {"text": tv} if isinstance(tv, str) else tv
            props = {"show": b(True)}
            if "text" in tv:
                props["text"] = s(tv["text"])
            if "measure" in tv:
                props["text"] = ex(ctx.field(tv["measure"]))
            props["fontFamily"] = s(ctx.font(tv.get("font", "semibold" if key == "title" else None)))
            props["fontSize"] = n(ctx.number(tv.get("size", "cardTitle" if key == "title" else "caption")))
            props["fontColor"] = solid(ctx.colour(tv.get("color", "text" if key == "title" else "textMuted")))
            props["alignment"] = s(tv.get("align", "left"))
            put(key, props)
    if "header" in c:
        put("visualHeader", {"show": b(bool(c["header"]))})
    # general: layer order and alt text, selector-less as Desktop saved them in Rep 7
    if "keepLayerOrder" in c:
        put("general", {"keepLayerOrder": b(bool(c["keepLayerOrder"]))})
    if "altText" in c:
        put("general", {"altText": s(c["altText"])})
    if "spacing" in c:
        sp = c["spacing"]
        if sp is False:
            put("spacing", {"customizeSpacing": b(False)})
        else:
            props = {"customizeSpacing": b(True)}
            for key, prop in (("vertical", "verticalSpacing"), ("belowTitle", "spaceBelowTitle"),
                              ("belowSubtitle", "spaceBelowSubTitle"), ("belowTitleArea", "spaceBelowTitleArea")):
                if key in sp:
                    props[prop] = n(ctx.number(sp[key], "container"))
            unknown = set(sp) - {"vertical", "belowTitle", "belowSubtitle", "belowTitleArea"}
            if unknown:
                raise BuildError(f"{vid}: container.spacing keys {sorted(unknown)} (vertical, belowTitle, "
                                 f"belowSubtitle, belowTitleArea)")
            put("spacing", props)


def button_text(v):
    """The plain text of a layout `text` (string, runs or paragraphs), for a button's label."""
    t = v["text"]
    parts = t if isinstance(t, list) else [t]
    out = []
    for p in parts:
        runs = p if isinstance(p, list) else (p.get("runs", []) if isinstance(p, dict) else [p])
        out.append("".join(r if isinstance(r, str) else r.get("text", "") for r in runs))
    return " ".join(x for x in out if x)


ALT_MAX = 250                   # Power BI keeps 250 characters of alt text (Microsoft Learn)
AUTO_ALT_LABEL = {"actionButton": "Button", "image": "Image", "shape": "Shape", "basicShape": "Shape",
                  "slicer": "Filter", "advancedSlicerVisual": "Filter", "listSlicer": "Filter", "textSlicer": "Filter",
                  "pageNavigator": "Page navigator", "bookmarkNavigator": "Bookmark navigator"}


def _plain_text(t):
    """A layout `text` (string, runs or paragraphs) as one line, runs joined as validate reads a text box."""
    parts = t if isinstance(t, list) else [t]
    runs = []
    for p in parts:
        rs = p if isinstance(p, list) else (p.get("runs", []) if isinstance(p, dict) else [p])
        runs += [r if isinstance(r, str) else r.get("text", "") for r in rs]
    return re.sub(r"\s+", " ", " ".join(runs)).strip()


def auto_alt_text(v, d):
    """Alt text for a visual that has none (v1.10): a text box's or button's own text, else its title, else what it
    shows (namenew.alt_for), else its kind and name ("Shape: header band"). Cut to Power BI's 250 characters."""
    from . import namenew as NN
    t = v.get("type")
    text = ""
    if t in ("textbox", "actionButton") and v.get("text"):
        text = _plain_text(v["text"])
    c = v.get("container") if isinstance(v.get("container"), dict) else {}
    title = c.get("title")
    title = title.get("text") if isinstance(title, dict) else title
    if not text and isinstance(title, str) and title.strip():
        text = title.strip()
    if not text and t == "actionButton" and isinstance(v.get("action"), dict):
        a = v["action"]
        target = a.get("page") or a.get("bookmark") or a.get("url") or ""
        text = {"PageNavigation": f"Go to {target}", "Back": "Back", "Bookmark": f"Show {target}",
                "WebUrl": f"Open {target}"}.get(a.get("type"), "") .strip()
    if not text:
        text = NN.alt_for(d) or ""
    if not text and v.get("bindings"):
        names = [str(x.get("field") if isinstance(x, dict) else x).split("[", 1)[-1].rstrip("]")
                 for xs in v["bindings"].values() for x in (xs if isinstance(xs, list) else [xs])]
        text = f"{AUTO_ALT_LABEL.get(t, t)} by {', '.join(dict.fromkeys(names))}" if names else ""
    if not text:
        words = re.sub(r"[-_]+", " ", v.get("name") or "").strip()
        text = f"{AUTO_ALT_LABEL.get(t, t)}: {words}" if words else AUTO_ALT_LABEL.get(t, t)
    if len(text) > ALT_MAX:
        text = text[:ALT_MAX - 1].rsplit(" ", 1)[0] + "…"
    return text


def apply_auto_alt(ctx, vid, v, d, old_owned):
    """v1.10: every visual without alt text gets one (auto_alt_text). Never over alt text a person wrote: layout.json
    `container.altText`, or alt text on the visual that pbik didn't write (typed in Desktop). Decorative visuals are
    skipped by screen readers, so they get none."""
    if v.get("decorative") or v.get("type") == "group":
        return
    c = v.get("container")
    if isinstance(c, dict) and c.get("altText"):
        return
    mine = ["visualContainerObjects", "general", None, "altText"]
    for e in (d.get("visual", {}).get("visualContainerObjects", {}).get("general") or []):
        if (e.get("properties") or {}).get("altText") and "selector" not in e                 and json.dumps(mine) not in {json.dumps(x) for x in old_owned.get(vid, [])}:
            return                          # a person's alt text (Desktop): kept
    set_prop(ctx, vid, d, "visualContainerObjects", "general", None, "altText", s(auto_alt_text(v, d)))


def apply_text(ctx, vid, v, d):
    if "text" not in v:
        return
    if v.get("type") == "actionButton":
        # batch 4 item 7: a button's label is objects.text.text on {id: default}, as Desktop saves it (rep 4 buttons);
        # Desktop dropped the general.paragraphs pbik wrote before (batch 3 smoke roundtrip)
        set_prop(ctx, vid, d, "objects", "text", {"id": "default"}, "text", s(button_text(v)))
        return
    paras = v["text"] if isinstance(v["text"], list) else [v["text"]]
    out = []
    for p in paras:
        p = {"runs": [p]} if isinstance(p, str) else ({"runs": p} if isinstance(p, list) else p)
        runs = []
        for r in p["runs"]:
            r = {"text": r} if isinstance(r, str) else r
            colour = ctx.colour(r.get("color", "text"))
            if not isinstance(colour, str):
                raise BuildError(f"{vid}: text box runs take a hex or token colour, not a theme colour")
            runs.append({"value": r["text"], "textStyle": {
                "fontFamily": ctx.font(r.get("font")), "fontSize": f"{ctx.number(r.get('size', 'body'))}pt",
                "color": colour}})
        para = {"textRuns": runs}
        if p.get("align"):
            para["horizontalTextAlignment"] = p["align"]
        out.append(para)
    set_prop(ctx, vid, d, "objects", "general", None, "paragraphs", out)


def apply_action(ctx, vid, v, d, page_ids):
    a = v.get("action")
    if not a:
        return
    t = a["type"]
    props = {"show": b(True), "type": s(t)}
    if t == "PageNavigation":
        target = a.get("page")
        pid = page_ids.get(target)
        if not pid:          # a display name, or a page that isn't in layout.json
            key = next((k for k, sp in ctx.layout.get("pages", {}).items() if sp.get("displayName") == target), None)
            hit = ctx.report.page_by(target)
            pid = page_ids.get(key) if key else (hit[0] if hit else None)
        if not pid:
            raise BuildError(f"{vid}: navigation target {target!r} is not a page in layout.json or the report")
        props["navigationSection"] = s(pid)
    elif t == "Bookmark":
        bdir = ctx.report.defn / "bookmarks"
        existing = {f.name[:-len(".bookmark.json")] for f in bdir.glob("*.bookmark.json")} if bdir.is_dir() else set()
        bid = BM.resolve(ctx.layout, v["page"], a["bookmark"], existing)
        if not bid:
            raise BuildError(f"{vid}: bookmark {a['bookmark']!r} is not a bookmark on page {v['page']} in layout.json "
                             "('<page key>/<name>' for another page) nor a bookmark in the report")
        props["bookmark"] = s(bid)
    elif t == "WebUrl":
        props["webUrl"] = s(a["url"])
    elif t == "Drillthrough":                       # roadmap gap 7 (UNVERIFIED in Desktop)
        target = a.get("page")
        spec = ctx.layout.get("pages", {}).get(target) or {}
        if target not in page_ids or not spec.get("drillthrough"):
            raise BuildError(f"{vid}: drill-through target {target!r} is not a page with `drillthrough` in layout.json")
        props["drillthroughSection"] = s(page_ids[target])
        ctx.unverified.add("drillthrough")
    elif t not in ("ClearAllSlicers", "Back", "ApplyAllSlicers"):
        raise BuildError(f"{vid}: action {t!r} not supported (PageNavigation, ClearAllSlicers, Back, Bookmark, WebUrl, "
                         "Drillthrough)")
    for prop, val in props.items():
        set_prop(ctx, vid, d, "visualContainerObjects", "visualLink", None, prop, val)


def apply_style(ctx, vid, v, d):
    st = v.get("style")
    if not st or v["type"] != "shape":
        return
    tr = st.get("transparency", 0)
    tr = ctx.number(tr, "glass") if isinstance(tr, str) else tr
    rad = st.get("radius", 0)
    rad = ctx.number(rad, "container") if isinstance(rad, str) else rad
    objs = shape_objects(ctx.colour(st.get("fill", "card")), ctx.colour(st["outline"]) if st.get("outline") else None,
                         st.get("outlineWidth", 1), tr, rad)
    for key, entries in objs.items():
        set_entries(ctx, vid, d, "objects", key, entries)


def apply_cf(ctx, vid, v, d):
    for k, c in enumerate(v.get("cf", [])):
        t = c["type"]
        where = "visualContainerObjects" if c.get("where") == "container" else "objects"
        if t in ("measure", "field"):                 # a measure or an aggregated column
            fld = fmt_field(ctx, c.get("field", c.get("measure")), f"{vid} cf")
            target = c.get("target")
            if c.get("selector"):
                sel = selector_of(ctx, c["selector"])
            elif target and v["type"] in TABLES:
                sel = {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": qref(ctx.field(target))}
            elif target:                       # charts: Desktop saves fx per data point without the column
                sel = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
            elif c.get("perPoint") or c.get("emphasis"):   # emphasis (top / last item): a colour per data point
                sel = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
            else:
                sel = selector_of(ctx, c.get("selector"))
            val = ex(fld) if c.get("kind") == "value" else solid_ex(fld)
            set_prop(ctx, vid, d, where, c["object"], sel, c["property"], val)
        elif t == "rules":
            inp = ctx.field(c["field"])
            cases = []
            for r in c["rules"]:
                if "min" in r or "max" in r:
                    conds = []
                    if "min" in r:
                        conds.append({"Comparison": {"ComparisonKind": 2, "Left": inp, "Right": {"Literal": {"Value": f"{r['min']}D"}}}})
                    if "max" in r:
                        conds.append({"Comparison": {"ComparisonKind": 3, "Left": inp, "Right": {"Literal": {"Value": f"{r['max']}D"}}}})
                    cond = conds[0] if len(conds) == 1 else {"And": {"Left": conds[0], "Right": conds[1]}}
                else:
                    cond = {"Comparison": {"ComparisonKind": OPS[r["op"]], "Left": inp,
                                           "Right": {"Literal": {"Value": f"{r['value']}D"}}}}
                cases.append({"Condition": cond, "Value": colour_expr(ctx.colour(r["color"]))})
            cnd = {"Cases": cases}
            if c.get("else"):
                cnd["DefaultValue"] = colour_expr(ctx.colour(c["else"]))
            sel = cf_selector(ctx, v, c)
            set_prop(ctx, vid, d, where, c.get("object", "values"), sel, c.get("property", "fontColor"),
                     {"solid": {"color": {"expr": {"Conditional": cnd}}}})
        elif t == "dataBars":
            sel = {"metadata": qref(ctx.field(c["field"]))}
            bars = {"positiveColor": solid(ctx.colour(c.get("positive", "primary"))),
                    "negativeColor": solid(ctx.colour(c.get("negative", "bad"))),
                    "axisColor": solid(ctx.colour(c.get("axis", "card"))),
                    "reverseDirection": b(c.get("reverse", False)), "hideText": b(c.get("hideText", False))}
            set_prop(ctx, vid, d, "objects", "columnFormatting", sel, "dataBars", bars)
        elif t == "gradient":
            inp = ctx.field(c["field"])
            stops = {"min": {"color": colour_expr(ctx.colour(c["min"]))}}
            if c.get("mid"):
                stops["mid"] = {"color": colour_expr(ctx.colour(c["mid"]))}
                if c.get("midValue") is not None:       # a diverging scale: the middle colour at this value (0)
                    stops["mid"]["value"] = {"Literal": {"Value": f"{c['midValue']}D"}}
            stops["max"] = {"color": colour_expr(ctx.colour(c["max"]))}
            stops["nullColoringStrategy"] = {"strategy": s(c.get("nulls", "asZero"))["expr"]}
            rule = {"linearGradient3" if c.get("mid") else "linearGradient2": stops}
            sel = cf_selector(ctx, v, c)
            set_prop(ctx, vid, d, where, c.get("object", "values"), sel, c.get("property", "backColor"),
                     {"solid": {"color": {"expr": {"FillRule": {"Input": inp, "FillRule": rule}}}}})
        elif t == "image":
            fld = fmt_field(ctx, c.get("field", c.get("measure")), f"{vid} image cf")
            sel = {"id": "default"}
            set_prop(ctx, vid, d, "objects", "image", sel, "show", b(True))
            set_prop(ctx, vid, d, "objects", "image", sel, "imageType", s("imageUrl"))
            set_prop(ctx, vid, d, "objects", "image", sel, "imageUrl", ex(fld))
        else:
            raise BuildError(f"{vid}: cf type {t!r} not supported (measure, field, rules, dataBars, gradient, image)")


def cf_selector(ctx, v, c):
    """Rules and gradients: a table or matrix colours one column (data wildcard + the column's metadata); a chart
    colours its data points (data wildcard only, as Desktop saves bar fx)."""
    if c.get("selector"):
        return selector_of(ctx, c["selector"])
    wild = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}
    if v["type"] in TABLES:
        return {**wild, "metadata": qref(ctx.field(c.get("target", c["field"])))}
    return wild


def apply_reference_labels(ctx, vid, v, d):
    """referenceLabels (new card): one or more reference labels under the card value, through
    objects.ref_labels with stable ids (the same ids on every build).
    {"field": "[Revenue]" (default: the first Data binding), "titleOff": true, "layout": "sentence" or null,
     "valueColor", "valueSize", "valueFont", "titleColor", "titleSize", "titleFont", "detailSize", "detailFont",
     "displayUnits", "labels": [{"title", "value": "[M]", "detail": "[M]", "detailColor": "[M]",
                                  "detailBackground": "[M]", "blankAs": "-"}]}"""
    spec = v.get("referenceLabels")
    if not spec:
        return
    if v["type"] != "cardVisual":
        raise BuildError(f"{vid}: referenceLabels are for new cards (cardVisual)")
    tile = spec.get("field")
    if not tile:
        data = (v.get("bindings") or {}).get("Data") or []
        if not data:
            raise BuildError(f"{vid}: referenceLabels needs a field (or a Data binding)")
        tile = data[0]["field"] if isinstance(data[0], dict) else data[0]
    tile_ref = qref(ctx.field(tile))
    labels, blanks, backgrounds = [], {}, {}
    for k, lab in enumerate(spec.get("labels", [])):
        title = lab.get("title") or f"label {k + 1}"
        labels.append((title, ctx.field(lab["value"]), ctx.field(lab["detail"]) if lab.get("detail") else None,
                       ctx.field(lab["detailColor"]) if lab.get("detailColor") else None))
        if "blankAs" in lab:
            blanks[title] = lab["blankAs"]
        if lab.get("detailBackground"):
            backgrounds[title] = ctx.field(lab["detailBackground"])
    fonts = {"regular": ctx.font(spec["titleFont"]) if spec.get("titleFont") else None,
             "semibold": ctx.font(spec["valueFont"]) if spec.get("valueFont") else None}
    colors = {"title": ctx.colour(spec["titleColor"]) if spec.get("titleColor") else None,
              "value": ctx.colour(spec["valueColor"]) if spec.get("valueColor") else None}
    size = lambda key: ctx.number(spec[key]) if key in spec else None   # noqa: E731
    tmp = {}
    ref_labels(tmp, vid, tile_ref, labels, fonts, colors, size("titleSize"), size("valueSize"), blanks,
               layout=spec.get("layout"), title_off=spec.get("titleOff", False), detail_size=size("detailSize"),
               backgrounds=backgrounds, display_units=spec.get("displayUnits", 1))   # v1.13.4: whole numbers
    for key, entries in tmp.items():
        set_entries(ctx, vid, d, "objects", key, entries)


def _lit_num(entries, prop):
    for e in entries or []:
        if "selector" not in e and prop in e.get("properties", {}):
            x = e["properties"][prop].get("expr", {}).get("Literal", {}).get("Value", "")
            try:
                return float(str(x).rstrip("DLM"))
            except ValueError:
                return None
    return None


def fit_widths(ctx, vid, v, d, spec):
    """columnWidths "fit" (or "fit" values): widths from the box (pbikit/tablefit.py)."""
    from . import tablefit as TF
    if v["type"] not in TABLES:
        raise BuildError(f"{vid}: columnWidths fit is for tables and matrices")
    roles = v.get("bindings") or {}
    if v["type"] == "pivotTable" and roles.get("Columns"):
        raise BuildError(f"{vid}: columnWidths fit can't size a matrix with fields on Columns (one set of value "
                         "columns per member); set the widths")
    if v["type"] == "pivotTable":               # Rows fields share one stepped column: the first Rows field
        items = (roles.get("Rows") or [])[:1] + list(roles.get("Values") or [])
    else:
        items = list(roles.get("Values") or [])
    if spec == "fit":
        spec = {(it["field"] if isinstance(it, dict) else it): "fit" for it in items}
    cols = []
    for it in items:
        it = it if isinstance(it, dict) else {"field": it}
        if "field" not in it:
            raise BuildError(f"{vid}: columnWidths fit doesn't size field parameters; set the widths")
        want = spec.get(it["field"])
        if want is None:
            continue
        f = ctx.field(it["field"])
        label = it.get("displayName") or f.get("Measure", f.get("Column", {})).get("Property", it["field"])
        if not hasattr(ctx, "text_measures"):
            from .daxtype import text_measures
            ctx.text_measures = text_measures(ctx.res.model) if ctx.res.model else set()
        kind = TF.kind_of(ctx.res.model, f, ctx.report.extensions(),
                          text_measure=lambda mm: (mm.table, mm.name) in ctx.text_measures)
        cols.append((it["field"], label, kind, None if want == "fit" else ctx.number(want, "container")))
    unknown = set(spec) - {c[0] for c in cols}
    if unknown:
        raise BuildError(f"{vid}: columnWidths names fields that aren't bound: {sorted(unknown)}")
    vco = d.get("visual", {}).get("visualContainerObjects", {})
    pl, pr = _lit_num(vco.get("padding"), "left") or 0, _lit_num(vco.get("padding"), "right") or 0
    tbl = ctx.tokens.get("table", {})
    hdr = _lit_num(d.get("visual", {}).get("objects", {}).get("columnHeaders"), "fontSize")
    if hdr is None:
        hs = tbl.get("headerSize", 10)
        hdr = ctx.number(hs) if isinstance(hs, str) else hs
    try:
        return TF.widths(cols, v["w"], pl, pr, hdr, tbl.get("scrollbarReserve", 16))
    except TF.FitError as e:
        raise BuildError(f"{vid}: columnWidths fit {e}")


YEAR_KEY = re.compile(r"^(?:FY|CY)?\s*'?(19|20)\d{2}(?:[-/](?:\d{2}|\d{4}))?$|^(?:FY|CY)\s*\d{2}$", re.I)


def default_fit(ctx, v):
    """v1.13.3: tables and matrices fill their width by default (tokens table.fitColumns, on for new projects),
    unless the layout sets widths, a matrix has fields on Columns, or a field parameter is bound."""
    if v["type"] not in TABLES or not (ctx.tokens.get("table") or {}).get("fitColumns"):
        return False
    roles = v.get("bindings") or {}
    if v["type"] == "pivotTable" and roles.get("Columns"):
        return False
    items = (roles.get("Rows") or [])[:1] + list(roles.get("Values") or [])
    return bool(items) and all(isinstance(x, str) or "field" in x for x in items)


def apply_table(ctx, vid, v, d):
    """columnWidths: {field: px} -> objects.columnWidth on each column's metadata selector (as Desktop saves);
    "fit" (all columns) or "fit" values: computed from the box. v1.13.3: "fit" by default (tokens table.fitColumns);
    a matrix width never names a year (year windows change): only fixed columns (YoY, CAGR, Historical)."""
    spec = v.get("columnWidths")
    if not spec and default_fit(ctx, v):
        try:
            spec = fit_widths(ctx, vid, v, d, "fit")
        except BuildError:
            spec = None
    if isinstance(spec, dict):
        years = [k for k in spec if YEAR_KEY.match(str(k).split("[")[-1].rstrip("]").strip("'\""))]
        if years:
            raise BuildError(f"columnWidths names year columns ({', '.join(years)}): year windows change, so size the "
                             "year columns together (\"fit\") and give widths only to fixed columns (YoY, CAGR, "
                             "Historical)")
    if not spec:
        return
    if spec == "fit" or (isinstance(spec, dict) and "fit" in spec.values()):
        spec = fit_widths(ctx, vid, v, d, spec)
    elif not isinstance(spec, dict):
        raise BuildError(f"{vid}: columnWidths is {{field: px or \"fit\"}} or \"fit\"")
    for fld, px in spec.items():
        set_prop(ctx, vid, d, "objects", "columnWidth", {"metadata": qref(ctx.field(fld))}, "value",
                 n(ctx.number(px, "container")))


NUMERIC_TYPES = {"int64", "double", "decimal", "currency"}


def _text_measure(ctx, f):
    m = f["Measure"]
    ref = m["Expression"]["SourceRef"]
    name = m["Property"]
    if ref.get("Schema") == "extension":
        x = next((e for (t, nm), e in ctx.report.extensions().items() if nm == name), {})
        return (x.get("dataType") or "").lower() == "text" or (x.get("dataCategory") or "").lower() == "imageurl"
    model = ctx.report.model()
    t = model.tables.get(ref.get("Entity")) if model else None
    mm = t.measures.get(name) if t else None
    return bool(mm and mm.is_text())


def apply_number_headers(ctx, vid, v, d):
    """Tables and matrices: each number column's header is right-aligned over its numbers (walkthrough fix 8), as
    Desktop saves it: columnFormatting on the field's metadata selector, `alignment` 'Right' and `styleHeader` true
    (Rep 7). On when tokens.json `table.alignNumberHeaders` is true (the kit's tokens, so new projects) or the visual
    says `alignNumbers: true`; a column whose alignment layout.json sets itself (props
    columnFormatting.alignment@<field>), a picture or text measure, or `alignNumbers: false` is left alone."""
    if v["type"] not in ("tableEx", "pivotTable") or v.get("alignNumbers") is False:
        return
    if not v.get("alignNumbers") and not (ctx.tokens.get("table") or {}).get("alignNumberHeaders"):
        return                        # the kit's tokens turn it on for new projects; older reps build as before
    own = {k.split("@", 1)[1] for k in (v.get("props") or {}) if k.startswith("columnFormatting.alignment@")}
    for role in ("Values",):
        for it in (v.get("bindings") or {}).get(role, []):
            text = it.get("field") if isinstance(it, dict) else it
            if not isinstance(text, str) or text in own:
                continue
            f = ctx.field(text)
            kind = next(iter(f))
            numeric = kind in ("Measure", "Aggregation") or (kind == "Column" and
                                                               ctx.res.column_type(f) in NUMERIC_TYPES)
            if kind == "Measure" and _text_measure(ctx, f):
                numeric = False       # an SVG picture or a text measure: no number to line up
            if not numeric:
                continue
            sel = {"metadata": qref(f)}
            set_prop(ctx, vid, d, "objects", "columnFormatting", sel, "alignment", s("Right"))
            set_prop(ctx, vid, d, "objects", "columnFormatting", sel, "styleHeader", b(True))


def apply_sync(ctx, vid, v, d):
    """sync: {group, fieldChanges, filterChanges} -> visual.syncGroup (sync slicers: slicers on several pages with the
    same group name share their selection; one group per field)."""
    s_ = v.get("sync")
    if not s_:
        return
    if v["type"] not in ("slicer", "advancedSlicerVisual", "listSlicer", "textSlicer"):
        raise BuildError(f"{vid}: sync is for slicers")
    if isinstance(s_, str):
        s_ = {"group": s_}
    d["visual"]["syncGroup"] = {"groupName": s_["group"], "fieldChanges": bool(s_.get("fieldChanges", True)),
                                "filterChanges": bool(s_.get("filterChanges", True))}
    ctx.owned_new.setdefault(vid, []).append(["visual", "syncGroup", None, None])


def apply_slicer_mode(ctx, vid, v, d):
    """slicerMode: list (Basic), dropdown, between, before, after -> objects.data.mode (overrides the theme)."""
    mode = v.get("slicerMode")
    if mode is None:
        return
    m = SLICER_MODES.get(str(mode).lower())
    if not m:
        raise BuildError(f"{vid}: slicerMode {mode!r} ({', '.join(SLICER_MODES)})")
    set_prop(ctx, vid, d, "objects", "data", None, "mode", s(m))


NAV_STATES = ("default", "hover", "selected")


def apply_bookmark_group(ctx, vid, v, d):
    """v1.13.3: `bookmarkGroup` (a page's bookmarkGroups name) -> the bookmark navigator shows that group only.
    Confirm in Desktop (design/known-gaps.md)."""
    g = v.get("bookmarkGroup")
    if not g:
        return
    if v["type"] != "bookmarkNavigator":
        raise BuildError(f"{vid}: bookmarkGroup is for bookmark navigators")
    from . import bookmarks as BMK
    set_prop(ctx, vid, d, "objects", "bookmarks", None, "bookmarkGroup", s(BMK.group_id(g)))


DROPPED_BY_DESKTOP = {"advancedSlicerVisual": [("outline", "lineColor")]}


def drop_what_desktop_drops(ctx, vid, v, d):
    """v1.13.3: settings Desktop drops on save are never written: the outline colour on button-slicer pills."""
    for obj, prop in DROPPED_BY_DESKTOP.get(v["type"], []):
        lst = ((d.get("visual") or {}).get("objects") or {}).get(obj)
        if not lst:
            continue
        for e in lst:
            (e.get("properties") or {}).pop(prop, None)
        lst[:] = [e for e in lst if e.get("properties")]
        if not lst:
            d["visual"]["objects"].pop(obj, None)


def apply_navigator(ctx, vid, v, d):
    """navigator (page / bookmark navigators): tile states as Desktop saved them in Rep 5 and Rep 8 (ids default /
    hover / selected; fill and outline `show` selector-less), through objects.navigator_states.
    {"fill": colour, "outline": colour (selected tile), "radius": px or token, "font": regular / semibold / family,
     "size": pt or fontPt token, "colors": {state: text colour}, "transparency": {state: 0-100 fill transparency}}"""
    nv = v.get("navigator")
    if not nv:
        return
    if v["type"] not in ("pageNavigator", "bookmarkNavigator"):
        raise BuildError(f"{vid}: navigator is for pageNavigator / bookmarkNavigator visuals")
    unknown = set(nv) - {"fill", "outline", "radius", "font", "size", "colors", "transparency"}
    if unknown:
        raise BuildError(f"{vid}: navigator keys {sorted(unknown)} (fill, outline, radius, font, size, colors, "
                         "transparency)")
    cols, trs = nv.get("colors", {}), nv.get("transparency", {})
    for st in NAV_STATES:
        if st not in cols or st not in trs:
            raise BuildError(f"{vid}: navigator colors and transparency need {', '.join(NAV_STATES)}")
    tmp = {}
    navigator_states(tmp, fill=ctx.colour(nv.get("fill", "card")), outline=ctx.colour(nv.get("outline", "border")),
                     radius=ctx.number(nv.get("radius", "control.radius"), "container"), text_family=ctx.font(nv.get("font")),
                     text_size=ctx.number(nv.get("size", "body")),
                     colours={st: ctx.colour(cols[st]) for st in NAV_STATES},
                     transparency={st: ctx.number(trs[st], "glass") for st in NAV_STATES})
    for key, entries in tmp.items():
        set_entries(ctx, vid, d, "objects", key, entries)


def member_selector(ctx, fld, value):
    """A per-member selector as Desktop saved it on the Rep 5 donut (mix-chart-gender): data [{scopeId: Comparison
    (=) of the column, Entity in SourceRef, no From alias) and the member as a literal typed like the column]."""
    return {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": fld,
                                                 "Right": F.typed_literal(value, ctx.res.column_type(fld))}}}]}


def apply_members(ctx, vid, v, d):
    """members (roadmap gap 2): one formatting value per category member, e.g. a colour per slice or series.
    [{field: "T[C]", object: "dataPoint", property: "fill", values: {member: value}}] (or one such dict)."""
    spec = v.get("members")
    if not spec:
        return
    for m in spec if isinstance(spec, list) else [spec]:
        fld = ctx.field(m["field"])
        if "Column" not in fld:
            raise BuildError(f"{vid}: members field {m['field']!r} must be a column (the members are its values)")
        obj, prop = m.get("object", "dataPoint"), m.get("property", "fill")
        vals = m.get("values") or {}
        if not isinstance(vals, dict) or not vals:
            raise BuildError(f"{vid}: members needs values {{member: value}}")
        try:
            for member, val in vals.items():
                set_prop(ctx, vid, d, "objects", obj, member_selector(ctx, fld, member), prop, prop_value(ctx, prop, val))
        except F.FieldError as e:
            raise BuildError(f"{vid}: members {m['field']}: {e}")
        if (obj, prop) != ("dataPoint", "fill"):
            ctx.unverified.add("members")


def custom_caps(ctx, v):
    """A kit custom visual's capabilities.json ({} for a native visual or when it can't be read)."""
    if not v.get("custom"):                       # (the type is the guid by now; `custom` names the kit visual)
        return {}
    try:
        from . import appvisual as AV
        return json.loads((AV.src_dir(v["custom"], getattr(ctx, "project", None) or ".") / "capabilities.json")
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError, AttributeError):
        return {}


def custom_measure_roles(ctx, v):
    """The roles a kit custom visual declares as Measure: a bare column there must be summed, as Desktop binds it when
    a column is dragged to a value well, or the visual gets no values (v1.12, test 3: the court showed "No data yet")."""
    return {r["name"] for r in (custom_caps(ctx, v).get("dataRoles") or []) if r.get("kind") == "Measure"}


def custom_fill_props(ctx, v):
    """{(object, property)} a kit custom visual types as a colour (capabilities.json `fill`): a token name there is a
    colour, never text (v1.12: 'cold' written as text broke Desktop's render, "reading 'color' of undefined")."""
    caps = custom_caps(ctx, v)
    if not caps:
        return set()
    return {(o, p) for o, od in (caps.get("objects") or {}).items() for p, pd in (od.get("properties") or {}).items()
            if isinstance(pd, dict) and "fill" in (pd.get("type") or {})}


def apply_props(ctx, vid, v, d):
    from . import units as UN
    fills = custom_fill_props(ctx, v)
    for key, val in UN.card_props(v).items():       # v1.13.4: a new card's value in whole numbers unless asked
        where = "objects"
        if key.startswith("container:actionButtonSection") and not ctx.filter_button:
            continue                                 # v1.13.23: an older Desktop has no such button (nor the setting)
        if key.startswith("container:"):
            where, key = "visualContainerObjects", key[len("container:"):]
        path, has_sel, sel = key.partition("@")     # first @ only: a JSON selector may contain @ itself
        obj, _, prop = path.partition(".")
        if not prop:
            if val in ({}, {"raw": {}}):              # an entry with no properties, kept as Desktop saved it
                selector = selector_of(ctx, sel) if sel and sel != "none" else None
                ensure_entry(ctx, vid, d, where, obj, selector)
                continue
            raise BuildError(f"{vid}: prop {key!r} must be object.property[@selector] (or object@selector: {{}})")
        selector = selector_of(ctx, sel or None)
        objs, show_too = STATEFUL.get(v["type"], (set(), False))
        if not has_sel and where == "objects" and obj in objs and (prop != "show" or show_too):
            selector = {"id": "default"}      # where Desktop keeps it; "@none" forces no selector
        if sel == "none":
            selector = None
        if (obj, prop) in fills and isinstance(val, str):    # a custom visual's colour: resolve the token
            set_prop(ctx, vid, d, where, obj, selector, prop, solid(ctx.colour(val)))
            continue
        set_prop(ctx, vid, d, where, obj, selector, prop, prop_value(ctx, prop, val))


PICKERS = ("slicer", "advancedSlicerVisual", "listSlicer")


def clean_button_slicer(tpl, clean=None):
    """v1.13.9: a button slicer's template as the clean button-slicer template (a Desktop-made one with no saved
    state) plus the named template's formatting only: its saved selection (objects.general filter), its filters
    (filterConfig, "show items when the value is 1" among them) and sync group are dropped. Returns (template,
    [what was dropped])."""
    t = copy.deepcopy(tpl)
    dropped = []
    vis = t.setdefault("visual", {})
    gen = (vis.get("objects") or {}).get("general") or []
    kept = []
    for e in gen:
        props = dict(e.get("properties") or {})
        if "filter" in props:
            props.pop("filter")
            dropped.append("saved selection")
        if props:
            kept.append(dict(e, properties=props))
    if gen:
        if kept:
            vis["objects"]["general"] = kept
        else:
            vis["objects"].pop("general", None)
    if (t.get("filterConfig") or {}).get("filters"):
        dropped.append("filters")
    t.pop("filterConfig", None)
    vis.pop("syncGroup", None)
    if clean is not None:
        base = (clean.get("visual") or {})
        if "query" in base and "query" not in vis:
            vis["query"] = copy.deepcopy(base["query"])
        t.setdefault("$schema", clean.get("$schema"))
    return t, list(dict.fromkeys(dropped))


def apply_selection(ctx, vid, v, d):
    """`selection: {field, values}` (or `value`): the picker's saved default selection, so the page never opens empty
    (rail + panel study M-3). Written as Desktop saves a clicked value, `objects.general.filter` with the values typed
    like the column, on the slicer, the list slicer and the button slicer (new slicers). On the new slicers it is
    VERIFY IN DESKTOP (study Desktop check 5): the old slicer's form, not yet round-tripped on a new slicer."""
    sel = v.get("selection")
    if not sel:
        return
    if v["type"] not in PICKERS:
        raise BuildError(f"{vid}: selection is a slicer's saved default ({', '.join(PICKERS)}), not {v['type']}")
    if not sel.get("field"):
        raise BuildError(f"{vid}: selection needs a field (the slicer's own field)")
    fld = ctx.field(sel["field"])
    vals = sel["values"] if isinstance(sel.get("values"), list) else [sel.get("value")]
    if not vals or any(x is None for x in vals):
        raise BuildError(f"{vid}: selection needs values (a list) or value")
    bound = [it if isinstance(it, str) else it.get("field") for b in (v.get("bindings") or {}).values()
             for it in (b if isinstance(b, list) else [b])]
    if bound and sel["field"] not in bound:
        if v["type"] == "advancedSlicerVisual":        # v1.13.9: it stops a button slicer's clicks working
            raise BuildError(f"{vid}: selection field {sel['field']} isn't the button slicer's own field "
                             f"({', '.join(map(str, bound))}); a saved selection on another field is never written")
        ctx.res.warnings.append(f"{vid}: selection field {sel['field']} isn't the slicer's field ({', '.join(map(str, bound))}); "
                                "Desktop ignores a saved selection on another field")
    single = (v.get("props") or {}).get("selection.singleSelect")
    if single is True and len(vals) > 1:
        ctx.res.warnings.append(f"{vid}: single-select slicer with {len(vals)} saved values; Desktop keeps one")
    if v["type"] != "slicer":
        ctx.unverified.add("picker-selection")
    set_prop(ctx, vid, d, "objects", "general", None, "filter",
             {"filter": F.selection_filter(fld, ctx.res.column_type(fld), vals)})


# ---------------------------------------------------------------- pages
def page_background(ctx, spec):
    """Page `background`: a colour, {color, transparency}, and (roadmap gap 3) {image, scaling}: the image as Desktop
    saved a canvas background image (pbik-smoke-bulk, 2026-11-11): background.image.image {name, url:
    ResourcePackageItem, scaling}. build() registers the file first."""
    bg = spec.get("background")
    if bg is None:
        return None
    part = box_part(bg) if not isinstance(bg, dict) else bg       # v1.13.4: "on" / true is the scheme's background
    if part is False:
        return None
    if part == {}:
        bg = "background"
    if isinstance(bg, dict) and "theme" not in bg:
        colour, tr = bg.get("color"), bg.get("transparency", 0)
    else:
        colour, tr = bg, spec.get("backgroundTransparency", 0)
    props = {}
    if colour is not None:
        props["color"] = solid(ctx.colour(colour))
    props["transparency"] = n(tr)
    if isinstance(bg, dict) and bg.get("image"):
        sc = IMAGE_SCALING.get(str(bg.get("scaling", "fit")).lower())
        if not sc:
            raise BuildError(f"page background scaling {bg.get('scaling')!r} ({', '.join(IMAGE_SCALING)})")
        item = ctx.images[f"page:{spec['_key']}"]
        props["image"] = {"image": {"name": s(pathlib.Path(bg["image"]).name),
                                    "url": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources",
                                                                             "PackageType": 1, "ItemName": item}}},
                                    "scaling": s(sc)}}
    return [{"properties": props}]


PANE_CARDS = {"applied": "Applied", "available": "Available"}


def pane_value(ctx, prop, v):
    """A filter pane / filter card value: fonts as Desktop's quoted text, the rest as for `props`."""
    if prop == "fontFamily" and isinstance(v, str):
        return s(ctx.font(v))
    return prop_value(ctx, prop, v)


def apply_page_pane(ctx, key, spec, d, page_url):
    """Page `filterPane` (page objects.outspacePane, no selector) and `filterCards` (objects.filterCard on selector
    {id: Applied} / {id: Available}, the `$id`s Desktop's base theme uses). Schema-checked; not Desktop-tested
    (roadmap batch 1, gap 1)."""
    owner = f"page:{key}"
    for prop, val in (spec.get("filterPane") or {}).items():
        schema_gate(ctx, owner, *SP.page_prop(page_url, "outspacePane", prop))
        set_prop(ctx, owner, d, "page", "outspacePane", None, prop, pane_value(ctx, prop, val))
    for card, props in (spec.get("filterCards") or {}).items():
        sel_id = PANE_CARDS.get(str(card).lower())
        if not sel_id:
            raise BuildError(f"{owner}: filterCards key {card!r} must be applied or available")
        for prop, val in (props or {}).items():
            schema_gate(ctx, owner, *SP.page_prop(page_url, "filterCard", prop))
            set_prop(ctx, owner, d, "page", "filterCard", {"id": sel_id}, prop, pane_value(ctx, prop, val))


def tree_gate(ctx, owner, url, path, node):
    """A whole JSON fragment pbik writes for an unverified feature, checked against the cached schema: a warning, or
    (strict) an error (roadmap batch 2)."""
    for status, msg in SP.tree_issues(url, path, node):
        schema_gate(ctx, owner, status, msg)


def set_annotations(lst, wanted, owner):
    for name, value in wanted.items():
        if not isinstance(value, str):
            raise BuildError(f"{owner}: annotation {name!r} must be text (the schema's #Annotation value is a string)")
        e = next((a for a in lst if a.get("name") == name), None)
        if e is None:
            lst.append({"name": name, "value": value})
        else:
            e["value"] = value


def apply_annotations(ctx, owner, d, wanted):
    """annotations [{name, value}] in place (roadmap gap 13): the names layout.json sets are owned, the rest stay."""
    if not wanted:
        return
    lst = d.setdefault("annotations", [])
    set_annotations(lst, wanted, owner)
    for name in wanted:
        ctx.owned_new.setdefault(owner, []).append(["annotations", name, None, None])
    ctx.unverified.add("annotations")
    tree_gate(ctx, owner, d.get("$schema", ""), ["annotations"], lst)


def visual_annotations(layout, v):
    ann = dict(v.get("annotations") or {})
    if layout.get("annotate"):
        ann.setdefault("pbik.id", v["id"])
        ann.setdefault("pbik.layout", layout_hash(v))
    return ann


def layout_hash(v):
    """12 hex of the visual's layout.json entry: tells whether a visual still matches the layout it was built from."""
    import hashlib
    return hashlib.sha1(json.dumps(v, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]


PAGE_PROP_OBJECTS = {"pageInformation", "pageSize", "displayArea", "outspace", "pageRefresh", "personalizeVisual",
                     "background"}


def apply_page_props(ctx, key, spec, d):
    """Page `props` (roadmap gap 12): {"object.property[@selector]": value} on page.json objects, as visual `props`;
    each checked against the cached page schema (#PageFormattingObjects, closed per object). The page's own keys
    (background, filterPane, filterCards) stay the way to set those."""
    owner = f"page:{key}"
    props = dict(spec.get("props") or {})
    if not any(k.split("@")[0] == "displayArea.verticalAlignment" for k in props):
        props["displayArea.verticalAlignment"] = "Top"   # batch 4 item 4: content starts at the top by default
    for k, val in props.items():
        path, _, sel = k.partition("@")
        obj, _, prop = path.partition(".")
        if not prop:
            raise BuildError(f"{owner}: page prop {k!r} must be object.property[@selector]")
        if obj in ("outspacePane", "filterCard"):
            raise BuildError(f"{owner}: use the page's filterPane / filterCards keys for {obj}")
        schema_gate(ctx, owner, *SP.page_prop(d.get("$schema", ""), obj, prop))
        set_prop(ctx, owner, d, "page", obj, selector_of(ctx, sel or None), prop, prop_value(ctx, prop, val))
        if obj in PAGE_PROP_OBJECTS - {"background"}:
            ctx.unverified.add("page-props")


def apply_page_binding(ctx, key, spec, d):
    """Page `tooltip: true` (roadmap gap 6): page `type: Tooltip` and `pageBinding {name, type: Tooltip}`, the binding
    name unique across the report (Learn, Common PBIR errors). Owned: they go when the key leaves layout.json. The
    drill-through binding (gap 7) is written by apply_drillthrough."""
    owner = f"page:{key}"
    if spec.get("tooltip") and spec.get("drillthrough"):
        raise BuildError(f"{owner}: a page is a tooltip page or a drill-through page, not both")
    if spec.get("drillthrough"):             # written later by apply_drillthrough (after page filters); owned here,
        for k_ in ("type", "pageBinding"):     # before old ownership is released, so they stay in place
            ctx.owned_new.setdefault(owner, []).append(["top", k_, None, None])
    if not spec.get("tooltip"):
        return
    d["type"] = "Tooltip"
    d["pageBinding"] = {"name": stable_name("tooltip", key), "type": "Tooltip", "parameters": []}  # as Desktop saves it
    for k_ in ("type", "pageBinding"):
        ctx.owned_new.setdefault(owner, []).append(["top", k_, None, None])
    ctx.unverified.add("tooltip-pages")
    tree_gate(ctx, owner, d.get("$schema", ""), ["pageBinding"], d["pageBinding"])


def apply_drillthrough(ctx, key, spec, d):
    """Page `drillthrough: {fields: [...], keepFilters, crossReport}` (roadmap gap 7): page `type: Drillthrough`,
    `pageBinding {name, type: Drillthrough, parameters [{name, boundFilter, fieldExpr}], acceptsFilterContext}` and, per
    field, a page filter `howCreated: Drillthrough` (no condition: the drill sets it) that the parameter's boundFilter
    names. Filters are named pbik_dt_* (owned with pbik's other filters); type and pageBinding are owned."""
    owner = f"page:{key}"
    dt = spec.get("drillthrough")
    fc = d.get("filterConfig", {}).get("filters", [])
    fc[:] = [f_ for f_ in fc if not f_.get("name", "").startswith("pbik_dt_")]
    if not dt:
        if "filterConfig" in d and not fc:
            d["filterConfig"].pop("filters", None)
            if not d["filterConfig"]:
                d.pop("filterConfig")
        return
    dt = {"fields": dt} if isinstance(dt, list) else dt
    fields = dt.get("fields") or []
    if not fields:
        raise BuildError(f"{owner}: drillthrough needs fields (the columns the drill passes)")
    params, flts = [], []
    for k, text in enumerate(fields):
        fld = ctx.field(text)
        if "Column" not in fld:
            raise BuildError(f"{owner}: drill-through field {text!r} must be a column")
        fname = "pbik_dt_" + stable_name(owner, "drillthrough", text, length=13)
        flts.append({"name": fname, "field": fld, "type": "Categorical", "howCreated": "Drillthrough"})
        params.append({"name": stable_name("dtparam", key, text), "boundFilter": fname, "fieldExpr": fld})
    binding = {"name": stable_name("drillthrough", key), "type": "Drillthrough", "parameters": params}
    if dt.get("crossReport"):                       # roadmap gap 29 (UNVERIFIED in Desktop)
        binding["referenceScope"] = "CrossReport"
        ctx.unverified.add("cross-report")
        setting = (ctx.layout.get("report") or {}).get("settings", {}).get("useCrossReportDrillthrough")
        if setting is not True and load(ctx.report.defn / "report.json").get("settings", {}).get(
                "useCrossReportDrillthrough") is not True:
            ctx.res.warnings.append(f"{owner}: crossReport drill-through needs the report setting "
                                    "useCrossReportDrillthrough: set `report.settings.useCrossReportDrillthrough: true`")
    if not dt.get("keepFilters", True):      # Desktop drops the Default (pbik-smoke-bulk save, 2026-11-11)
        binding["acceptsFilterContext"] = "None"
    d["type"] = "Drillthrough"
    d["pageBinding"] = binding
    d.setdefault("filterConfig", {}).setdefault("filters", []).extend(flts)
    ctx.unverified.add("drillthrough")
    tree_gate(ctx, owner, d.get("$schema", ""), ["pageBinding"], binding)
    for f_ in flts:
        tree_gate(ctx, owner, d.get("$schema", ""), ["filterConfig", "filters"], f_)


def apply_group_objects(ctx, vid, v, d):
    """Group formatting (roadmap gap 27): `background` ({color, transparency} or false), `altText` (announced for the
    group as one item) and `lockAspect` -> visualGroup.objects, selector-less, each property owned."""
    props = {}
    bg = v.get("background")
    if bg is not None:
        props["background"] = {"show": b(False)} if bg is False else {
            "show": b(True), "color": solid(ctx.colour(bg.get("color", "card") if isinstance(bg, dict) else bg)),
            "transparency": n(bg.get("transparency", 0) if isinstance(bg, dict) else 0)}
    if v.get("altText"):
        props["general"] = {"altText": s(v["altText"])}
    if v.get("lockAspect") is not None:
        props["lockAspect"] = {"show": b(bool(v["lockAspect"]))}
    if not props:
        return
    objs = d["visualGroup"].setdefault("objects", {})
    for key, pp in props.items():
        lst = objs.setdefault(key, [])
        e = next((x for x in lst if not x.get("selector")), None)
        if e is None:
            e = {"properties": {}}
            lst.append(e)
        for prop, val in pp.items():
            e["properties"][prop] = val
            ctx.owned_new.setdefault(vid, []).append(["group", key, None, prop])
    ctx.unverified.add("group-objects")
    tree_gate(ctx, vid, d.get("$schema", ""), ["visualGroup", "objects"], objs)


def apply_tooltip(ctx, vid, v, d, page_ids):
    """Visual `tooltipPage: <page key>` (roadmap gap 6): visualContainerObjects.visualTooltip `show` and `section`
    (the tooltip page's name). The schema leaves visualTooltip `type` open (no values listed) and no Desktop-saved file
    in the kit has one, so pbik doesn't write `type` until a Desktop save shows its value (batch 2 checklist)."""
    tp = v.get("tooltipPage")
    if not tp:
        return
    pid = page_ids.get(tp)
    spec = ctx.layout.get("pages", {}).get(tp) or {}
    if not pid or not spec.get("tooltip"):
        raise BuildError(f"{vid}: tooltipPage {tp!r} is not a page with `tooltip: true` in layout.json")
    set_prop(ctx, vid, d, "visualContainerObjects", "visualTooltip", None, "show", b(True))
    set_prop(ctx, vid, d, "visualContainerObjects", "visualTooltip", None, "section", s(pid))
    ctx.unverified.add("tooltip-pages")


def schema_gate(ctx, owner, status, msg):
    """A property Microsoft's schema doesn't have: a warning, or (strict) an error."""
    if status not in (SP.UNKNOWN, SP.NEAREST):
        return
    if ctx.strict and status == SP.UNKNOWN:
        raise BuildError(f"{msg} (--strict)")
    if "actionButtonSection.show" in msg:            # v1.13.23: in Desktop 2.160's own base theme, seen working there
        return
    ctx.res.warnings.append(f"{owner}: {msg}; Desktop may refuse the file (schema error) or ignore it")


def check_props_schema(ctx, vid, v, container_url):
    """Every `props` key against the cached schema (container objects are listed per object; a visual's objects are
    open in the schema for every visual type, so those pass here and the settings catalog checks them)."""
    for key in (v.get("props") or {}):
        where, k = ("visualContainerObjects", key[len("container:"):]) if key.startswith("container:") else ("objects", key)
        path = k.partition("@")[0]
        obj, _, prop = path.partition(".")
        schema_gate(ctx, vid, *SP.visual_prop(container_url, where, obj, prop or None))


REPORT_PANE = {"expanded", "visible"}


DROPPED_SETTINGS = ("isPersistentUserStateDisabled",)


def apply_report(ctx, rep, layout, old_map):
    """Top-level `report`: `filterPane: {expanded, visible}` -> report.json objects.outspacePane, `settings: {...}`
    -> report.json settings (#ExplorationSettings). In place: everything else in report.json stays as Desktop wrote
    it (filterConfig, section, themes, resources). Each key pbik sets remembers the value Desktop had before, and goes
    back to it when the key leaves layout.json. Returns (report.json dict or None, owned dict for visual-map.json)."""
    spec = layout.get("report") or {}
    old = (old_map.get("reportOwned") or {})
    ctx.layout_orders = set(old_map.get("filterOrders") or [])
    if not spec and not old and not any(f_.get("name", "").startswith("pbik_") for f_ in (load(
            rep.defn / "report.json").get("filterConfig") or {}).get("filters", [])):
        return None, {}
    rf = rep.defn / "report.json"
    d = load(rf)
    url = d.get("$schema", "")
    owned = {"settings": {}, "objects": {}, "annotations": []}
    pane = spec.get("filterPane") or {}
    for prop in pane:
        if prop not in REPORT_PANE:
            raise BuildError(f"report.filterPane.{prop}: only expanded and visible are report-level (page "
                             "`filterPane` formats the pane)")
    for prop, val in pane.items():
        if not isinstance(val, bool):
            raise BuildError(f"report.filterPane.{prop} must be true or false")
        schema_gate(ctx, "report", *SP.report_prop(url, "outspacePane", prop))
        entries = d.setdefault("objects", {}).setdefault("outspacePane", [])
        e = next((x for x in entries if not x.get("selector")), None)
        if e is None:
            e = {"properties": {}}
            entries.append(e)
        was = (old.get("objects") or {}).get(f"outspacePane.{prop}", {"was": e["properties"].get(prop)})
        owned["objects"][f"outspacePane.{prop}"] = was
        e["properties"][prop] = b(val)
    if spec.get("filters") or spec.get("filterOrder") or any(
            f_.get("name", "").startswith("pbik_") for f_ in (d.get("filterConfig") or {}).get("filters", [])):
        apply_filters(ctx, "report", d, spec.get("filters", []), spec.get("filterOrder"))      # roadmap gap 4
        if spec.get("filters"):
            ctx.unverified.add("filters")
    ann = spec.get("annotations") or {}
    lst = d.setdefault("annotations", [])
    set_annotations(lst, ann, "report")
    for name in (old.get("annotations") or []):
        if name not in ann:
            lst[:] = [a for a in lst if a.get("name") != name]
    if not lst:
        d.pop("annotations", None)
    if ann:
        owned["annotations"] = sorted(ann)
        ctx.unverified.add("annotations")
        tree_gate(ctx, "report", url, ["annotations"], lst)
    for key in DROPPED_SETTINGS:              # v1.13.3: Desktop drops it on save: never written, an old one removed
        if key in (spec.get("settings") or {}):
            ctx.res.warnings.append(f"report.settings.{key}: Desktop drops this setting when it saves, so pbik "
                                    "doesn't write it")
        if key in (d.get("settings") or {}) and key in (old.get("settings") or {}):
            d["settings"].pop(key, None)
    for key, val in (spec.get("settings") or {}).items():
        if key in DROPPED_SETTINGS:
            continue
        schema_gate(ctx, "report", *SP.report_setting(url, key, val))
        st = d.setdefault("settings", {})
        owned["settings"][key] = (old.get("settings") or {}).get(key, {"was": st.get(key)})
        st[key] = val
    # keys pbik set before and no longer in layout.json go back to Desktop's value (or away)
    for path, rec in (old.get("objects") or {}).items():
        if path in owned["objects"]:
            continue
        obj, prop = path.split(".", 1)
        for e in d.get("objects", {}).get(obj, []):
            if e.get("selector"):
                continue
            if rec.get("was") is None:
                e.get("properties", {}).pop(prop, None)
            else:
                e.setdefault("properties", {})[prop] = rec["was"]
        lst = d.get("objects", {}).get(obj)
        if lst is not None:
            lst[:] = [e for e in lst if e.get("properties") or e.get("selector")]
            if not lst:
                del d["objects"][obj]
        if "objects" in d and not d["objects"]:
            del d["objects"]
    for key, rec in (old.get("settings") or {}).items():
        if key in owned["settings"]:
            continue
        if rec.get("was") is None:
            d.get("settings", {}).pop(key, None)
        else:
            d.setdefault("settings", {})[key] = rec["was"]
    if d.get("settings"):          # Desktop writes settings in the schema's property order (pbik-smoke-013 save)
        order = SP.property_order(url, ["settings"])
        if order:
            rank = {k: n_ for n_, k in enumerate(order)}
            d["settings"] = dict(sorted(d["settings"].items(), key=lambda kv: rank.get(kv[0], len(rank))))
    owned = {k: v for k, v in owned.items() if v}
    if pane.get("visible") is False:
        ctx.res.warnings.append("report: filterPane.visible false hides the filter pane in view mode: a filter that "
                                "isn't hidden can't be changed there (pbik validate lists them)")
    return d, owned


def keep_desktop_filters(old, d):
    """--reset / a Deneb swap rebuilds a visual from its template: keep the filters Desktop saved (automatic filters,
    and filters made in the pane, any name not pbik_ / tpl_), so a rebuild never loses them (roadmap gap 24)."""
    mine = [f_ for f_ in (old.get("filterConfig") or {}).get("filters", [])
            if not f_.get("name", "").startswith(("pbik_", "tpl_"))]
    if not mine:
        return
    fc = d.setdefault("filterConfig", {}).setdefault("filters", [])
    have = {f_.get("name") for f_ in fc}
    fc.extend(f_ for f_ in mine if f_.get("name") not in have)


IMAGE_SCALING = {"fit": "Fit", "fill": "Fill", "normal": "Normal"}


def image_spec(v):
    """layout `image`: "<file>" or {file, scaling} -> (file, scaling)."""
    im = v["image"]
    im = {"file": im} if isinstance(im, str) else dict(im)
    if not im.get("file"):
        raise BuildError(f"{v['id']}: image needs a file (a PNG path from the project root)")
    sc = IMAGE_SCALING.get(str(im.get("scaling", "fit")).lower())
    if not sc:
        raise BuildError(f"{v['id']}: image scaling {im.get('scaling')!r} ({', '.join(IMAGE_SCALING)})")
    return im["file"], sc


def apply_image(ctx, vid, v, d):
    """image (roadmap gap 3): an image visual bound to a registered resource, in the form Desktop saved on the
    Patterns page (design/templates/image.json): general.imageUrl = ResourcePackageItem (RegisteredResources,
    PackageType 1), imageScaling.imageScalingType. The file is registered by build() first (`pbik resource add`)."""
    if "image" not in v:
        return
    if v["type"] != "image":
        raise BuildError(f"{vid}: image is for image visuals (type image); a card image is cf type image")
    _, sc = image_spec(v)
    item = ctx.images[vid]
    set_prop(ctx, vid, d, "objects", "general", None, "imageUrl", {"expr": {"ResourcePackageItem": {
        "PackageName": "RegisteredResources", "PackageType": 1, "ItemName": item}}})
    set_prop(ctx, vid, d, "objects", "imageScaling", None, "imageScalingType", s(sc))


def apply_shape_map(ctx, vid, v, d):
    """shapeMap (roadmap gap 14): {file, projection} on a shape map visual -> objects.shape as Desktop saved an uploaded
    map (pbik-smoke-bulk, 2026-11-11): datasourceType 'file_upload', map.geoJson {type 'packaged', name, content:
    ResourcePackageItem of the ShapeMap item}, projectionEnum. build() registers the file first."""
    sm = v.get("shapeMap")
    if not sm:
        return
    if v["type"] != "shapeMap":
        raise BuildError(f"{vid}: shapeMap is for shape map visuals (type shapeMap)")
    sm = {"file": sm} if isinstance(sm, str) else sm
    item = ctx.images[vid]
    set_prop(ctx, vid, d, "objects", "shape", None, "datasourceType", s("file_upload"))
    set_prop(ctx, vid, d, "objects", "shape", None, "map", {"geoJson": {
        "type": s("packaged"), "name": s(pathlib.Path(sm["file"]).name),
        "content": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1,
                                                    "ItemName": item}}}}})
    set_prop(ctx, vid, d, "objects", "shape", None, "projectionEnum", s(sm.get("projection", "albersUsa")))


def apply_html_content(ctx, vid, v, d):
    """HTML Content visuals render with legacy rendering on (pbikit/htmlcontent.py); warn under 43px tall."""
    if not HC.is_html_content(v["type"]):
        return
    set_prop(ctx, vid, d, "objects", "compatibility", None, "legacyRendering", b(True))
    issue = HC.height_issue(v.get("h"))
    if issue:
        ctx.res.warnings.append(f"{vid}: {issue}")


def apply_deneb(ctx, vid, v, d):
    """A Deneb visual's spec and state, as Desktop saved them (pbikit/deneb.py)."""
    spec = v.get("_deneb")
    if spec is None:
        return
    projs = d.get("visual", {}).get("query", {}).get("queryState", {}).get("dataset", {}).get("projections", [])
    set_prop(ctx, vid, d, "objects", "vega", None, "jsonSpec", s(DN.spec_text(spec)))
    for prop, val in (("supportFieldConfiguration", s(DN.field_config(projs))), ("denebMetaVersion", s("2")),
                      ("consolidateFieldParameters", b(False)), ("viewportHeight", n(round(v["h"]))),
                      ("viewportWidth", n(round(v["w"])))):
        set_prop(ctx, vid, d, "objects", "stateManagement", None, prop, val)
    for prop, val in DN.interactivity_props(v.get("deneb")):
        set_prop(ctx, vid, d, "objects", "vega", None, prop, b(val) if isinstance(val, bool) else
                 (s(val) if isinstance(val, str) else n(val)))


def register_custom_visual(rep, name):
    """List an AppSource visual in report.json `publicCustomVisuals` (as Desktop did on adding Deneb)."""
    rf = rep.defn / "report.json"
    d = load(rf)
    lst = d.get("publicCustomVisuals", [])
    if name not in lst:
        new = {}
        for k, x in d.items():                   # Desktop put it just before resourcePackages
            if k == "resourcePackages" and "publicCustomVisuals" not in d:
                new["publicCustomVisuals"] = lst + [name]
            new[k] = x
        new["publicCustomVisuals"] = lst + [name]
        rep.write(rf, new)


THEME_FILE = "design/themes/pbip-polish.json"


def with_layout_tokens(tokens, layout):
    """v1.13.23: layout.json `tokens` (a wireframe's own colours and font, by name) over the project's tokens."""
    own = layout.get("tokens") if isinstance(layout.get("tokens"), dict) else {}
    out = dict(tokens or {})
    for k, v in own.items():
        out[k] = {**(out.get(k) or {}), **v} if isinstance(v, dict) and isinstance(out.get(k) or {}, dict) else v
    return out


def default_theme(design):
    """The project's theme (gen_theme.py writes it from tokens.json) when layout.json names none, else None."""
    f = pathlib.Path(design).parent / THEME_FILE
    return THEME_FILE if f.exists() else None


def build(report_path, layout_path, prune=False, reset=False, map_path=None, reset_ids=None, tokens_path=None, templates=None,
          quiet=False, no_custom_visuals=False, project=None, strict=False, root=None):
    """`root` (v1.13.21, `synth run`): the project folder, whose design folder is used; default, the folder two up
    from the layout (design/specs/layout.json)."""
    layout_path = pathlib.Path(layout_path).resolve()
    if root and project is None and (pathlib.Path(root) / "design" / "specs" / "project.json").exists():
        project = pathlib.Path(root) / "design" / "specs" / "project.json"
    from . import newreport as NR               # a new project: a clean, empty report folder (walkthrough fix 1)
    if project is None and (layout_path.parent / "project.json").exists():
        project = layout_path.parent / "project.json"        # design/specs/project.json, next to layout.json
    target_ = versions.build_target(pathlib.Path(report_path).resolve().parent, project)[0]
    try:
        report_path, _made = NR.ensure(report_path, quiet=quiet, target=target_)
    except BT.BaseThemeError as e:
        raise BuildError(str(e))
    from . import layers as LY                  # v1.12.6: the active layer's project defaults (project.json wins)
    proj_doc = LY.with_defaults(load(pathlib.Path(project)) if project and pathlib.Path(project).exists() else {})
    if not no_custom_visuals and proj_doc.get("customVisuals") is False:
        no_custom_visuals = True                # custom visuals blocked on this laptop: build every fallback
        if not quiet:
            print("project.json customVisuals false: building each Deneb visual's fallback (as --no-custom-visuals)")
    # v1.11 route switches (docs/design/app-visuals.md section 2): a tenant that blocks a route turns it off and pbik
    # builds each visual's recorded fallback instead; customVisuals false still turns off Deneb and kit visuals both
    routes = proj_doc.get("routes") or {}
    no_deneb = no_custom_visuals or routes.get("deneb") is False
    no_kit = no_custom_visuals or routes.get("customVisual") is False
    if not no_kit and routes.get("customVisual") == "auto":     # v1.13.2: on by itself when the tools are ready
        from . import apptools as AT_
        ok_, why_ = AT_.ready()
        no_kit = not ok_
        if not quiet:
            print(why_ + ("" if ok_ else ": building each kit visual's fallback"))
    if not quiet and not no_custom_visuals and (no_deneb or no_kit):
        print("project.json routes: " + ", ".join(n for n, off in (("Deneb", no_deneb), ("kit visuals", no_kit)) if off)
              + " off: building their fallbacks")
    layout = load(layout_path)
    design = pathlib.Path(root).resolve() / "design" if root else layout_path.parent.parent
    from . import houserules as HR, wirelayout as WL    # v1.13.23: house rules and safe names, in every build
    layout, ruled = HR.apply(layout, design.parent)
    named = WL.safe_names(layout)
    if not quiet:
        for line in ruled:
            print(line)
        if named:
            print(f"names: {len(named)} visual(s) got a safe internal name ({', '.join(named[:8])}); the words on the page are as written")
    from . import gridsnap as GS                # v1.10: every visual on the grid with equal gaps, before the score
    snapped, off_grid = GS.snap(layout)
    if snapped and not ruled:
        layout_path.write_text(json.dumps(layout, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not quiet:
        for line in snapped:
            print(f"grid: {line} (snapped; layout.json updated)")
        for line in off_grid:
            print(f"grid: {line}")
    udf_measures = {}
    if any("udfCard" in v for v in layout.get("visuals", [])):        # UDF study 7.4: a whole UDF card in one step
        from . import udf as U
        try:
            tokens_for_udf = U.load_tokens(design.parent)
            udf_warnings = []
            layout["visuals"], udf_measures, udf_errors = U.expand_layout(
                layout, U.load(design.parent), tokens_for_udf, udf_warnings,
                date_default=U.date_table(design.parent))
            for w_ in udf_warnings:
                print(f"warning: UDF card {w_}")
        except U.UdfError as e:
            udf_errors = [str(e)]
        if udf_errors:
            fail("UDF cards: " + "; ".join(udf_errors))
    if any("cardStyle" in v for v in layout.get("visuals", [])):      # v1.12.3: the card style library
        from . import cardstyles as CS, udf as U
        cs_notes = []
        layout["visuals"], cs_measures, cs_errors = CS.expand_layout(layout, with_layout_tokens(U.load_tokens(design.parent), layout),
                                                                     U.CARD_IMAGE_PROPS, cs_notes)
        if not quiet:
            for n_ in cs_notes:
                print(f"card styles: {n_}")
        if cs_errors:
            fail("card styles: " + "; ".join(cs_errors))
        udf_measures.update(cs_measures)
    tokens_path = pathlib.Path(tokens_path) if tokens_path else design / "tokens.json"
    if not tokens_path.exists() and (design.parent / ".pbik" / "kit.json").exists() and             (KIT_ROOT / "design" / "tokens.json").exists():
        tokens_path = KIT_ROOT / "design" / "tokens.json"       # v1.13.2: a linked project without its own yet
    tokens = with_layout_tokens(load(tokens_path) if tokens_path.exists() else {}, layout)
    layer_templates = not templates             # an explicit --templates folder is used as given
    templates = pathlib.Path(templates) if templates else design / "templates"
    if not templates.is_dir() and (design.parent / ".pbik" / "kit.json").exists():
        templates = KIT_ROOT / "design" / "templates"          # v1.13.2: a linked project uses the kit's
    map_path = pathlib.Path(map_path) if map_path else layout_path.parent / "visual-map.json"
    old_map = load(map_path) if map_path.exists() else {}
    theme_changed = []
    theme_ref = layout.get("theme") or default_theme(design)    # the theme is always applied (v1.7 live fix 6)
    if theme_ref and not layout.get("theme") and not quiet:
        print("theme: the project's theme (design/themes/pbip-polish.json) applied; layout.json didn't name one")
    if theme_ref:                               # the theme file (gen_theme.py writes it from tokens), registered first
        tf = pathlib.Path(theme_ref)
        tf = tf if tf.is_absolute() else design.parent / tf
        if not tf.exists():
            fail(f"theme {tf} not found (run design/scripts/gen_theme.py first)")
        from .theme import apply as apply_theme
        theme_changed = apply_theme(report_path, tf, quiet=True, project=project)
    images, image_changed = {}, []
    for key, sp in (layout.get("pages") or {}).items():       # roadmap gap 3: page background images
        bg = sp.get("background")
        if isinstance(bg, dict) and bg.get("image"):
            src = pathlib.Path(bg["image"])
            src = src if src.is_absolute() else design.parent / src
            from .theme import register_image
            images[f"page:{key}"], ch = register_image(report_path, src, project)
            image_changed += [c for c in ch if c not in image_changed]
    for v in layout.get("visuals", []):        # roadmap gap 14: shape map files
        sm = v.get("shapeMap")
        if sm:
            src = pathlib.Path(sm if isinstance(sm, str) else sm.get("file", ""))
            src = src if src.is_absolute() else design.parent / src
            from .theme import register_map
            images[v["id"]], ch = register_map(report_path, src, project)
            image_changed += [c for c in ch if c not in image_changed]
    for v in layout.get("visuals", []):        # roadmap gap 3: register each image visual's file first
        if "image" not in v:
            continue
        try:
            file, _ = image_spec(v)
        except BuildError as e:
            fail(str(e))
        src = pathlib.Path(file)
        src = src if src.is_absolute() else design.parent / src
        from .theme import register_image
        images[v["id"]], ch = register_image(report_path, src, project)
        image_changed += [c for c in ch if c not in image_changed]
    rep = Report(report_path)
    rep.project = project
    name_, _ = BT.report_theme(rep.defn)        # v1.12.2: a base theme newer than the target -> the target's own
    if BT.issue(name_, rep.target):
        try:
            if BT.apply(rep.path, BT.target_release(rep.target), quiet=quiet):
                rep.changed.append(str(rep.defn / "report.json"))
        except BT.BaseThemeError as e:
            raise BuildError(str(e))
    if udf_measures or any("udf" in v for v in layout.get("visuals", [])):
        from . import udf as U
        try:
            if any("udf" in v for v in layout.get("visuals", [])):
                U.check_installed(rep, layout)
            image_changed += U.write_measures(rep, udf_measures, layout.get("measureTable"))
        except U.UdfError as e:
            fail(f"UDF cards: {e}")
    rep.changed.extend(theme_changed + [c for c in image_changed if c not in theme_changed])
    ctx = Ctx(rep, layout, tokens)
    from . import leftovers as LO
    rec_ = LO.Record(map_path, rep.path)
    ctx.filter_button = any("actionButtonSection" in f.read_text(encoding="utf-8", errors="ignore") for f in
                            (rep.path / "StaticResources" / "SharedResources" / "BaseThemes").glob("*.json"))
    ctx.images = images
    ctx.strict = strict
    errors, log = [], []
    try:
        report_doc, report_owned = apply_report(ctx, rep, layout, old_map)
    except BuildError as e:
        errors.append(f"report: {e}")
        report_doc, report_owned = None, {}

    pages_spec = layout.get("pages", {})
    visuals = [v for v in layout.get("visuals", []) if (v.get("build") or {}).get("method") != "page-background"]
    visuals, dn_errors = DN.resolve(visuals, no_deneb, design.parent)
    from . import preview as PV                    # v1.12.3: preview visuals only when allowed and supported
    visuals, pv_errors, pv_notes = PV.resolve(visuals, rep.target, project)
    dn_errors = dn_errors + pv_errors
    if not quiet:
        for n_ in pv_notes:
            print(f"preview: {n_}")
    from . import appvisual as AV                  # v1.11 kit custom visuals: layout `type: "custom"`
    exported = {k for k, sp in (pages_spec or {}).items() if isinstance(sp, dict) and sp.get("exported")}
    visuals, cv_errors, cv_names = AV.resolve(visuals, no_kit, design.parent, exported, log)
    if routes.get("html") is False:             # HTML Content has no fallback slot: the plan picks another route
        cv_errors += [f"{v['id']}: project.json routes.html is false (HTML Content blocked here); give it a native, SVG "
                      "or Deneb visual" for v in visuals if HC.is_html_content(v.get("type")) or
                      (v.get("build") or {}).get("method") in ("html", "html-measure")]
    dn_errors = dn_errors + cv_errors
    if dn_errors:
        for e in dn_errors:
            print(f"error: {e}")
        fail(f"{len(dn_errors)} Deneb error(s) in layout.json; nothing written", 1)
    ids = [v["id"] for v in visuals]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        fail(f"duplicate visual IDs in layout.json: {dup}")
    for v in visuals:
        if not re.fullmatch(r"P\d+-V\d{2,}", v.get("id", "")):
            fail(f"bad visual ID {v.get('id')!r}: use P<page>-V<nn>")
        if v.get("page") not in pages_spec:
            fail(f"{v['id']}: page {v.get('page')!r} is not in layout.json pages")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", v.get("name", "")):
            fail(f"{v['id']}: name {v.get('name')!r} must be letters, digits, - or _ (kebab-case): it is the folder name, "
                 "and Desktop silently skipped visuals named with spaces, commas, # or % (v0.4.1)")
        if v.get("decorative") and (v.get("container") or {}) != "off" and isinstance(v.get("container"), dict)                 and v["container"].get("altText"):
            fail(f"{v['id']}: decorative and altText both set: a decorative visual is skipped by screen readers "
                 "(drop one)")
        if len(f"{v['id']}_{v['name']}") > 50:
            fail(f"{v['id']}: '<ID>_<name>' is longer than 50 characters (PBIR visual name limit)")

    bm_errors = BM.check(layout)
    if bm_errors:
        for e in bm_errors:
            print(f"error: {e}")
        fail(f"{len(bm_errors)} bookmark error(s) in layout.json; nothing written", 1)

    # pages
    meta = rep.pages_meta()
    order = meta.setdefault("pageOrder", [])
    existing = {name: (d, folder) for name, d, folder in rep.pages()}
    page_ids = {}
    page_docs = {}
    for key, spec in pages_spec.items():
        known = (old_map.get("pages") or {}).get(key, {}).get("name")
        name = spec.get("name") or (known if known in existing else None)
        if not name:
            name = next((nm for nm, (d, _) in existing.items() if d.get("displayName") == spec["displayName"]), None)
        if not name:
            name = stable_name("page", key, spec["displayName"])
        folder = existing.get(name, (None, rep.defn / "pages" / name))[1]
        d = existing.get(name, ({"$schema": rep.schema_version("page"), "name": name}, None))[0]
        d["displayName"] = spec["displayName"]
        d["displayOption"] = spec.get("displayOption", d.get("displayOption", "FitToPage"))
        canvas = tokens.get("canvas", {})
        d["height"] = spec.get("height", d.get("height", canvas.get("height", 1080)))
        d["width"] = spec.get("width", d.get("width", canvas.get("width", 1920)))
        dep = DEP.display_issue(d["displayOption"], SP.deprecated(d["$schema"], ["displayOption"]))
        if dep:
            ctx.res.warnings.append(f"page {key}: {dep}")
        spec["_key"] = key
        try:
            bg = page_background(ctx, spec)
        except (BuildError, KeyError) as e:
            errors.append(f"page {key}: {e}")
            bg = None
        if bg:
            d.setdefault("objects", {})["background"] = bg
        try:
            apply_page_pane(ctx, key, spec, d, d["$schema"])
            apply_page_props(ctx, key, spec, d)
            apply_page_binding(ctx, key, spec, d)
            ann = dict(spec.get("annotations") or {})
            if layout.get("annotate"):
                ann.setdefault("pbik.page", key)
            apply_annotations(ctx, f"page:{key}", d, ann)
        except BuildError as e:
            errors.append(f"page {key}: {e}")
        new_p = {json.dumps(x) for x in ctx.owned_new.get(f"page:{key}", [])}
        for item in (old_map.get("owned") or {}).get(f"page:{key}", []):
            if json.dumps(item) not in new_p:
                release(d, *item)
        if "objects" in d and not d["objects"]:
            del d["objects"]
        if spec.get("hidden") is not None:
            if spec["hidden"]:
                d["visibility"] = "HiddenInViewMode"
            else:
                d.pop("visibility", None)
        if name not in order:
            order.append(name)
        page_ids[key] = name
        page_docs[key] = (d, folder)
    active = [k for k, sp in pages_spec.items() if sp.get("active")]
    if len(active) > 1:
        fail(f"pages {active} are all marked active: one page opens first")
    landing = [k for k, sp in pages_spec.items() if sp.get("landing")]      # roadmap gap 12
    if len(landing) > 1:
        fail(f"pages {landing} are all marked landing: one page is the landing page")
    old_landing = old_map.get("landing")
    if landing:
        st, msg = SP.check(meta.get("$schema", rep.schema_version("pagesMetadata")), ["landingPageName"],
                           "pages.json landingPageName")
        schema_gate(ctx, "pages.json", st, msg or "")
        meta["landingPageName"] = page_ids[landing[0]]
        ctx.unverified.add("landing")
    elif old_landing and meta.get("landingPageName") == old_landing:
        meta.pop("landingPageName", None)
    if active:
        meta["activePageName"] = page_ids[active[0]]
    elif order and meta.get("activePageName") not in order:
        meta["activePageName"] = order[0]

    # page filters (after page ids exist)
    for key, spec in pages_spec.items():
        d, _ = page_docs[key]
        try:
            dts = [f for f in d.get("filterConfig", {}).get("filters", []) if f.get("name", "").startswith("pbik_dt_")]
            if spec.get("filters") or spec.get("filterOrder") or any(
                    f.get("name", "").startswith("pbik_") and not f["name"].startswith("pbik_dt_")
                    for f in d.get("filterConfig", {}).get("filters", [])):
                apply_filters(ctx, f"page:{key}", d, spec.get("filters", []), spec.get("filterOrder"))
            if spec.get("drillthrough") or dts:
                apply_drillthrough(ctx, key, spec, d)
        except BuildError as e:
            errors.append(f"page {key}: {e}")

    # groups: members by ID, each in at most one group, on the group's page, no cycles
    by_id = {v["id"]: v for v in visuals}
    parent = {}
    for g in (v for v in visuals if v["type"] == "group"):
        if not g.get("members"):
            fail(f"{g['id']}: a group needs members (visual or group IDs)")
        for m in g["members"]:
            if m not in by_id:
                fail(f"{g['id']}: member {m} is not in layout.json")
            if by_id[m]["page"] != g["page"]:
                fail(f"{g['id']}: member {m} is on page {by_id[m]['page']}, the group on {g['page']}")
            if m in parent:
                fail(f"{m} is in two groups ({parent[m]}, {g['id']})")
            parent[m] = g["id"]
    for vid in parent:
        seen, cur = {vid}, vid
        while cur in parent:
            cur = parent[cur]
            if cur in seen:
                fail(f"{vid}: groups contain each other")
            seen.add(cur)
    boxes = {}

    def box(vid):
        """(x, y, w, h) on the page: layout.json's box, a text box with its headroom, a group's own box or its
        members' bounding box."""
        if vid in boxes:
            return boxes[vid]
        v = by_id[vid]
        if v["type"] == "group" and not all(k in v for k in ("x", "y", "w", "h")):
            bs = [box(m) for m in v["members"]]
            x0, y0 = min(b_[0] for b_ in bs), min(b_[1] for b_ in bs)
            r = (x0, y0, max(b_[0] + b_[2] for b_ in bs) - x0, max(b_[1] + b_[3] for b_ in bs) - y0)
        else:
            x, y, w, h = v["x"], v["y"], v["w"], v["h"]
            if v["type"] in TEXT_FIT and v.get("textFit", True):
                y, h = y + TEXT_FIT[v["type"]][0], h + TEXT_FIT[v["type"]][1]
            r = (x, y, w, h)
        boxes[vid] = r
        return r

    # visuals
    old_owned = old_map.get("owned", {})
    vnames = {v["id"]: f"{v['id']}_{v['name']}" for v in visuals}
    vfiles, moves = {}, []
    for v in visuals:
        vid = v["id"]
        d_page, pfolder = page_docs[v["page"]]
        folder = pfolder / "visuals" / vnames[vid]
        found = [f.parent for f in rep.visual_by_id(vid)]
        if len(found) > 1:
            errors.append(f"{vid}: {len(found)} folders on disk {[str(x.name) for x in found]}; remove the extra one")
            continue
        f = folder / "visual.json"
        src = f
        if found and found[0] != folder:              # renamed, or moved to another page: keep its content
            moves.append((found[0], folder))
            src = found[0] / "visual.json"
        tpl = None
        if v["type"] == "group":
            try:
                d = load(src) if src.exists() else {"$schema": rep.schema_version("visualContainer"),
                                                    "name": vnames[vid], "position": {}}
                if "visual" in d:
                    errors.append(f"{vid}: on disk it is {d['visual'].get('visualType')}, layout says group: "
                                  "a new type takes a new ID (layout-schema.md)")
                    continue
                d["name"] = vnames[vid]
                set_position(d, vid, v, box(vid), parent, box, vnames, ctx)
                kept = (d.get("visualGroup") or {}).get("objects")     # Desktop's group formatting stays
                d["visualGroup"] = {"displayName": v.get("displayName", v["name"]),
                                    "groupMode": v.get("mode", "ScaleMode")}
                if kept:
                    d["visualGroup"]["objects"] = kept
                apply_group_objects(ctx, vid, v, d)
                apply_annotations(ctx, vid, d, visual_annotations(layout, v))
                for item in old_owned.get(vid, []):
                    if json.dumps(item) not in {json.dumps(x) for x in ctx.owned_new.get(vid, [])}:
                        release(d, *item)
                vfiles[vid] = (f, d)
            except BuildError as e:
                errors.append(f"{vid}: {e}")
            continue
        # --reset-ids: only these visuals start again from their template (a template fixed after they were built)
        reset_v = reset or bool(reset_ids and vid in reset_ids)
        swap = False                    # a Deneb visual and its fallback replace each other in the same folder
        if src.exists() and not reset_v and v.get("_swapFrom"):
            swap = load(src).get("visual", {}).get("visualType") == v["_swapFrom"]
            if swap:
                log.append(f"{vid}: {v['_swapFrom']} -> {v['type']} (Deneb visual / fallback)")
        if not src.exists() or reset_v or swap:
            tname = v.get("template") or v["type"]
            tf = templates / f"{tname}.json"
            if layer_templates:                 # v1.12.6: a template the active layer ships wins by name
                tf = LY.template_file(tname) or tf
            tpl = load(tf) if tf.exists() else None
            if v.get("template") and tpl is None:
                errors.append(f"{vid}: template {tf} not found")
                continue
            if tpl is not None and v["type"] == "advancedSlicerVisual":   # v1.13.9: the clean button-slicer base
                clean_tf = templates / "advancedSlicerVisual.json"
                tpl, dropped = clean_button_slicer(tpl, load(clean_tf) if clean_tf.exists() else None)
                if dropped:
                    log.append(f"{vid}: from the clean button-slicer template; the template's {' and '.join(dropped)} "
                               "dropped (they kept year buttons from changing the page)")
            if tpl is None and templates.is_dir() and v["type"] != "group" and not v.get("_custom"):   # gap 26
                ctx.res.warnings.append(
                    f"{vid}: no template for {v['type']} in {templates.name}/: built bare (Desktop's defaults, no kit "
                    f"formatting). Add it to the Patterns page, save in Desktop and run `pbik templates harvest` "
                    f"(docs/UPDATE-ROUTINE.md step 4); still missing: {NEW_VISUALS}")
        try:
            if src.exists() and not reset_v and not swap:
                d = load(src)
                if d.get("visual", {}).get("visualType") != v["type"]:
                    on_disk = d.get("visual", {}).get("visualType") or ("group" if "visualGroup" in d else "?")
                    errors.append(f"{vid}: on disk it is {on_disk}, layout says {v['type']}: "
                                  "a new type takes a new ID (layout-schema.md)")
                    continue
            else:
                d = {"$schema": (tpl or {}).get("$schema") or rep.schema_version("visualContainer"), "name": vnames[vid],
                     "position": {}, "visual": {"visualType": v["type"], **copy.deepcopy((tpl or {}).get("visual", {})),
                                               }}
                d["visual"]["visualType"] = v["type"]
                d["visual"].setdefault("drillFilterOtherVisuals", True)
                if tpl and tpl.get("filterConfig"):
                    d["filterConfig"] = copy.deepcopy(tpl["filterConfig"])
                    for f_ in d["filterConfig"].get("filters", []):     # template filters belong to the template,
                        if f_.get("name", "").startswith("pbik_"):     # not to this visual's layout `filters`
                            f_["name"] = "tpl_" + f_["name"][5:]
                if tpl:                         # a template carries formatting only: its content (text, titles,
                    if d["visual"].pop("syncGroup", None):      # its report's sync group ties every slicer made
                        log.append(f"{vid}: template sync group dropped (layout `sync` sets one)")  # from it together
                    gone = FR.formatting_only(d, rep.model(), rep.extensions())     # field-bound settings) goes
                    if ctx.tokens.get("theme", {}).get("recolourTemplates"):     # a gen_tokens.py palette: the
                        from . import recolour                                    # template's colours follow it
                        rc = recolour.apply(d, recolour.load_palette(templates), ctx.colour)
                        if rc:
                            log.append(f"{vid}: template colours -> tokens ({len(rc)}: "
                                       + ", ".join(sorted({f'{o}->{n}' for _, o, n in rc})) + ")")
                    sel_fill = ctx.tokens.get("colors", {}).get("selected")
                    if sel_fill:                # one selected colour on every selected state from a template
                        from . import a11y
                        cols = ctx.tokens.get("colors", {})
                        done, warns = a11y.apply_selected_fill(
                            d, ctx.colour(sel_fill),
                            ctx.colour(cols["onSelected"]) if cols.get("onSelected") else None,
                            ctx.colour(cols.get("primary", "#12343B")))
                        for state, old_c, new_c, txt in done:
                            log.append(f"{vid}: template {state} fill {old_c} -> colors.selected {new_c}, text {txt}")
                        for w_ in warns:
                            ctx.res.warnings.append(f"{vid}: {w_}")
                    if gone:
                        ctx.res.warnings.append(f"{vid}: template {v.get('template') or v['type']} filters on fields "
                                                f"this model doesn't have; dropped {', '.join(gone)}")
                if src.exists() and (reset_v or swap):
                    old = load(src)
                    d["position"] = old.get("position", {})
                    keep_desktop_filters(old, d)
            apply_empty_query(v, d, tpl, existing=src.exists() and not reset_v)
            d["name"] = vnames[vid]
            set_position(d, vid, v, box(vid), parent, box, vnames, ctx)
            apply_query(ctx, v, d)
            apply_expand(ctx, vid, v, d)
            apply_query_options(ctx, vid, v, d)
            if v.get("filters") or v.get("filterOrder") or any(
                    x.get("name", "").startswith("pbik_") for x in d.get("filterConfig", {}).get("filters", [])):
                apply_filters(ctx, vid, d, v.get("filters", []), v.get("filterOrder"))
            apply_style(ctx, vid, v, d)
            apply_container(ctx, vid, v, d)
            apply_text(ctx, vid, v, d)
            apply_action(ctx, vid, v, d, page_ids)
            apply_tooltip(ctx, vid, v, d, page_ids)
            apply_reference_lines(ctx, vid, v, d)
            apply_selection(ctx, vid, v, d)
            apply_cf(ctx, vid, v, d)
            apply_reference_labels(ctx, vid, v, d)
            apply_table(ctx, vid, v, d)
            apply_number_headers(ctx, vid, v, d)
            apply_slicer_mode(ctx, vid, v, d)
            apply_sync(ctx, vid, v, d)
            apply_navigator(ctx, vid, v, d)
            apply_bookmark_group(ctx, vid, v, d)
            apply_image(ctx, vid, v, d)
            apply_shape_map(ctx, vid, v, d)
            apply_members(ctx, vid, v, d)
            apply_props(ctx, vid, v, d)
            drop_what_desktop_drops(ctx, vid, v, d)
            apply_auto_alt(ctx, vid, v, d, old_owned)
            check_props_schema(ctx, vid, v, d["$schema"])
            retiring = DEP.visual_issue(v["type"], in_build=True) or DEP.link_issue(
                d["visual"].get("visualContainerObjects", {}).get("visualLink"))
            if retiring:
                ctx.res.warnings.append(f"{vid}: {retiring}")
            apply_annotations(ctx, vid, d, visual_annotations(layout, v))
            apply_deneb(ctx, vid, v, d)
            apply_html_content(ctx, vid, v, d)
            new = {json.dumps(x) for x in ctx.owned_new.get(vid, [])}
            for item in old_owned.get(vid, []):
                if json.dumps(item) not in new:
                    release(d, *item)
            vfiles[vid] = (f, d)
        except (BuildError, F.FieldError, KeyError) as e:
            errors.append(f"{vid}: {e}")

    if errors:
        for e in errors:
            print(f"error: {e}")
        fail(f"{len(errors)} error(s); nothing written", 1)

    # interactions (page-level, by visual name), in place; pairs pbik wrote before but no longer listed are removed
    old_inter = old_map.get("interactions", {})
    new_inter = {}
    SLICERS = ("slicer", "advancedSlicerVisual", "listSlicer", "textSlicer")
    for key, spec in pages_spec.items():
        d, _ = page_docs[key]
        pairs = []
        listed = {(it.get("source"), t) for it in spec.get("interactions", [])
                  for t in (it.get("targets", it.get("target")) if isinstance(it.get("targets", it.get("target")), list)
                            else [it.get("targets", it.get("target"))])}
        # a kit visual's click filter never filters the slicers on its page (Desktop review 2026-11-17: the pills
        # shrank to the clicked region and stayed that way); layout `interactions` can still say otherwise
        for kv in [v for v in visuals if v.get("_custom") and v.get("page") == key]:
            for sv in [v for v in visuals if v.get("type") in SLICERS and v.get("page") == key]:
                if (kv["id"], sv["id"]) not in listed and kv["id"] in vnames and sv["id"] in vnames:
                    pairs.append([vnames[kv["id"]], vnames[sv["id"]], "NoFilter"])
        for it in spec.get("interactions", []):
            targets = it.get("targets", it.get("target"))
            targets = [x for x in vnames if x != it["source"] and pages_of(layout, x) == key] if targets == "*" else \
                (targets if isinstance(targets, list) else [targets])
            for t in targets:
                if it["source"] not in vnames or t not in vnames:
                    fail(f"page {key}: interaction {it['source']} -> {t}: unknown visual ID")
                pairs.append([vnames[it["source"]], vnames[t], it.get("type", "NoFilter")])
        lst = d.setdefault("visualInteractions", [])
        for src, tgt, typ in pairs:
            e = next((x for x in lst if x.get("source") == src and x.get("target") == tgt), None)
            if e is None:
                lst.append({"source": src, "target": tgt, "type": typ})
            else:
                e["type"] = typ
        keep = {(a, b_) for a, b_, _ in pairs}
        for a, b_, _ in old_inter.get(key, []):
            if (a, b_) not in keep:
                lst[:] = [x for x in lst if not (x.get("source") == a and x.get("target") == b_)]
        if not lst:
            d.pop("visualInteractions", None)
        if pairs:
            new_inter[key] = pairs

    # write
    pages_kept = {}
    mobile_owned, mobile_docs = [], []
    for a_, b2 in moves:
        b2.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(a_), str(b2))
        log.append(f"moved {a_.name} -> {b2.relative_to(rep.defn)}")
    for key, (d, folder) in page_docs.items():
        rep.write(folder / "page.json", d)
    rep.write(rep.defn / "pages" / "pages.json", meta)
    for vid, v in ((v["id"], v) for v in visuals):             # roadmap gap 11: mobile layout (mobile.json)
        if vid not in vfiles:
            continue
        mf = vfiles[vid][0].parent / "mobile.json"
        mob = v.get("mobile")
        if not mob:
            if mf.exists() and vid in (old_map.get("mobile") or []):
                mf.unlink()
                rep.changed.append(str(mf.relative_to(rep.path.parent)).replace("\\", "/") + " (removed)")
            continue
        try:
            md = load(mf) if mf.exists() else {"$schema": MOBILE_SCHEMA}
            md["position"] = {"x": round(mob["x"]), "y": round(mob["y"]), "z": int(mob.get("z", 0)),
                              "width": round(mob["w"]), "height": round(mob["h"]), "tabOrder": 0}   # as Desktop saves it
        except (KeyError, TypeError) as e:
            fail(f"{vid}: mobile needs x, y, w, h ({e})")
        tree_gate(ctx, vid, md["$schema"], [], md)
        ctx.unverified.add("mobile")
        mobile_owned.append(vid)
        mobile_docs.append((mf, md))
    for mf, md in mobile_docs:
        rep.write(mf, md)
    for vid, (f, d) in vfiles.items():
        rep.write(f, d)
        if len(str(pathlib.Path(f).resolve())) >= versions.PATH_LIMIT:   # roadmap gap 23
            ctx.res.warnings.append(f"{vid}: {pathlib.Path(f).resolve()} is {len(str(pathlib.Path(f).resolve()))} "
                                    f"characters; Desktop needs every project path under {versions.PATH_LIMIT}")
    report_json_changed = report_doc is not None and rep.write(rep.defn / "report.json", report_doc)
    if any(v.get("_deneb") is not None for v in visuals):
        register_custom_visual(rep, DN.TYPE)
    for cv in dict.fromkeys(cv_names):
        _, cv_changed = AV.register(rep.path, cv, design.parent)   # the package as Desktop stores an imported .pbiviz
        rep.changed.extend(str(c) for c in cv_changed if str(c) not in rep.changed)   # a rebuilt visual is a change
    for hc in sorted({v["type"] for v in visuals if HC.is_html_content(v["type"])}):
        register_custom_visual(rep, hc)
    for key, sp in pages_spec.items():          # roadmap gap 5: the state data bookmarks save, resolved here
        for b in sp.get("bookmarks", []):
            try:
                b["_select"] = {vid: F.selection_filter(ctx.field(s_["field"]), ctx.res.column_type(ctx.field(s_["field"])),
                                                        s_["values"] if isinstance(s_.get("values"), list) else [s_.get("value")])
                                for vid, s_ in (b.get("select") or {}).items()}
                b["_sort"] = {vid: [{"Direction": 1 if str(x.get("direction", "Descending")).lower().startswith("asc") else 2,
                                     "Expression": ctx.field(x["field"])} for x in (s_ if isinstance(s_, list) else [s_])]
                              for vid, s_ in (b.get("sort") or {}).items()}
            except (F.FieldError, BuildError, KeyError) as e:
                fail(f"page {key}: bookmark {b.get('name')!r}: {e}")
            if b["_select"] or b["_sort"]:
                ctx.unverified.add("data-bookmarks")
    bm_owned = BM.write(rep, layout, page_ids, vnames, {v["id"]: v["type"] for v in visuals}, old_map, prune, log, rec_.mine)

    # prune (v1.13.23: a leftover that is exactly what the kit wrote goes without --prune)
    removed = []
    for key, rec in (old_map.get("pages") or {}).items():       # pages pbik made that left layout.json (gap 12)
        if key in pages_spec:
            continue
        folder = rep.defn / "pages" / rec.get("name", "")
        if not rec.get("name") or not folder.is_dir():
            continue
        if not prune and not rec_.mine(folder):
            log.append(f"page {key} ({rec.get('displayName')}) is not in layout.json (kept; --prune removes it)")
            pages_kept[key] = rec
            continue
        shutil.rmtree(folder)
        removed.append(f"page {rec.get('displayName')} ({rec['name']})")
        meta["pageOrder"] = [x for x in meta.get("pageOrder", []) if x != rec["name"]]
        for k_ in ("activePageName", "landingPageName"):
            if meta.get(k_) == rec["name"]:
                meta.pop(k_)
        if meta.get("pageOrder") and "activePageName" not in meta:
            meta["activePageName"] = meta["pageOrder"][0]
        rep.write(rep.defn / "pages" / "pages.json", meta)
    keep_ids = set(vnames)
    for key, (d, folder) in page_docs.items():
        for vf in sorted((folder / "visuals").glob("*")):
            m = ID_RE.match(vf.name)
            if m and m.group(1) not in keep_ids:
                if prune or rec_.mine(vf):
                    shutil.rmtree(vf)
                    removed.append(vf.name)
                else:
                    log.append(f"not in layout.json (kept; --prune removes it): {vf.name}")
            elif not m and vf.is_dir():
                log.append(f"not managed by pbik (no visual ID): {key}/{vf.name}")

    gone_refs, ref_lines = LO.dangling(rep, ID_RE)
    removed += gone_refs
    log += ref_lines + LO.bookmark_lines(rep, set(bm_owned["bookmarks"]))

    # ID map
    vis_map = {}
    for v in layout.get("visuals", []):
        f = vfiles.get(v["id"], (None,))[0]
        vis_map[v["id"]] = {"page": v.get("page"), "name": v["name"], "type": v["type"],
                            "method": (v.get("build") or {}).get("method", "native"),
                            "folder": str(f.parent.relative_to(rep.path.parent)).replace("\\", "/") if f else None}
        if v.get("decorative"):                 # roadmap gap 21: validate skips its alt text and tab order
            vis_map[v["id"]]["decorative"] = True
        if DN.is_deneb(v):                      # which of the two is in the report now
            vis_map[v["id"]]["built"] = "fallback" if no_custom_visuals else "deneb"
    out_map = {"_note": "Generated by pbik build. Don't edit.", "report": rep.path.name,
               "retired": layout.get("retired", []),
               "pages": {**pages_kept,
                         **{k: {"name": page_ids[k], "displayName": pages_spec[k]["displayName"]} for k in pages_spec}},
               "visuals": vis_map,
               "owned": {k: v for k, v in sorted(ctx.owned_new.items())},
               "interactions": new_inter,
               "bookmarks": bm_owned}
    if landing:
        out_map["landing"] = page_ids[landing[0]]
    if mobile_owned:
        out_map["mobile"] = mobile_owned
    orders = sorted(([f"page:{k}" for k, sp in pages_spec.items() if sp.get("filterOrder")] +
                     [v["id"] for v in visuals if v.get("filterOrder")] +
                     (["report"] if (layout.get("report") or {}).get("filterOrder") else [])))
    if orders:
        out_map["filterOrders"] = orders
    if report_owned:                    # report.json keys pbik set, with the value Desktop had before
        out_map["reportOwned"] = report_owned
    if rep.target.pinned:              # files Desktop owns: only their $schema goes down to the target's version
        for f in (rep.defn / "report.json", rep.defn / "version.json"):
            d = load(f) if f.exists() else {}
            if d.get("$schema") and versions.capped_url(d["$schema"], rep.target) != d["$schema"]:
                rep.write(f, d)
    rec_.save([p for p in [rep.defn / "bookmarks" / f"{x}.bookmark.json" for x in bm_owned["bookmarks"]]] +
              [p for k in pages_spec for p in (rep.defn / "pages" / page_ids[k]).rglob("*.json")
               if p.parent.parent.name != "visuals" or (ID_RE.match(p.parent.name) and ID_RE.match(p.parent.name).group(1) in keep_ids)])
    if save(map_path, out_map):
        rep.changed.append(str(map_path))

    if not quiet:
        if rep.target.pinned:
            print(f"target Desktop {rep.target.desktop}: $schema versions capped to {rep.target.note}")
        if mobile_owned:
            print("note: mobile.json written: the mobile layout of a page appears in Desktop only once the page has a "
                  "mobile layout (View > Mobile layout)")
        for key in sorted((k for k in ctx.unverified if k in UV.FEATURES), key=lambda k: UV.FEATURES[k][0]):
            print(f"warning: {UV.message(key)}")
        for w in ctx.res.warnings:
            print(f"warning: {w}")
        for line in log:
            print(line)
        for r in removed:
            print(f"removed {r}")
        if report_json_changed:
            print("note: report.json changed (report settings or filter pane). Desktop's reload doesn't apply "
                  "report.json during the preview (Microsoft Learn, external editing): close Desktop without saving "
                  "and reopen instead of `pbik desktop reload`")
        if rep.changed:
            print(f"{len(rep.changed)} file(s) written:")
            for c in rep.changed:
                print(f"  {c}")
        else:
            print("No changes: the report already matches layout.json.")
    return rep.changed, removed


def set_position(d, vid, v, bx, parent, box, vnames, ctx):
    """position from the page box; inside a group it is relative to the group (as Desktop saves members), and
    parentGroupName (owned, so it goes when the visual leaves the group) names the group's folder."""
    x, y, w, h = bx
    if vid in parent:
        gx, gy = box(parent[vid])[:2]
        x, y = x - gx, y - gy
        d["parentGroupName"] = vnames[parent[vid]]
        ctx.owned_new.setdefault(vid, []).append(["top", "parentGroupName", None, None])
    idx = int(vid.rsplit("V", 1)[1])
    tab = v.get("tabOrder", idx * 100)      # default: visual number x 100 (number IDs in reading order, CLAUDE.md)
    if v.get("decorative") and "tabOrder" not in v:
        tab = HIDDEN_TAB                    # roadmap gap 21: hidden from the tab order, as Desktop saves it
    if isinstance(tab, bool) or not isinstance(tab, int) or (tab < 0 and tab != HIDDEN_TAB):
        raise BuildError(f"{vid}: tabOrder {tab!r} must be a whole number (the default is the visual number x 100)")
    pos = {"x": round(x), "y": round(y), "z": v.get("z", 1) * 1000 + idx, "height": round(h), "width": round(w),
           "tabOrder": tab}
    dp = v.get("desktopPosition")
    if dp:                       # batch 3 item 11: Desktop's exact position (fractions, z-order, tab order) as saved
        bad = {k: x_ for k, x_ in dp.items() if k not in ("x", "y", "z", "width", "height", "tabOrder")
               or isinstance(x_, bool) or not isinstance(x_, (int, float))}
        if bad:
            raise BuildError(f"{vid}: desktopPosition takes numbers for x, y, z, width, height, tabOrder (got {bad})")
        pos.update(dp)
    d.setdefault("position", {}).update(pos)
    if v.get("angle") is not None:                   # roadmap gap 16
        raise BuildError(f"{vid}: angle isn't supported: Desktop kept position.angle but neither drew nor selected the "
                         "visual (pbik-smoke-bulk, 2026-11-11). Shapes rotate through their own Rotation format "
                         "settings (`props`)")
    d["position"].pop("angle", None)
    if v.get("hidden") is not None:
        if v["hidden"]:
            d["isHidden"] = True
        else:
            d.pop("isHidden", None)


def pages_of(layout, vid):
    return next((v["page"] for v in layout.get("visuals", []) if v["id"] == vid), None)
