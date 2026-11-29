"""`pbik layout from-report <X.Report> [--out F]`: an existing report as a draft layout.json (v1.7, A2).

Reads the PBIR pages and visuals (position, size, type, fields; never data: a report folder holds none), turns them
into a boxes file in each page's own pixels and runs the same mapping as a wireframe (design/scripts/ref_layout.py):
scaled to 1920 wide, snapped to the 12-column grid and to 8px, visual types chosen, IDs in reading order. Then the
fields come back on each visual as bindings, by role, as layout.json names them ("Table[Column]", "[Measure]").
Visual groups, and visuals hidden in the report, are left out (listed in the result).
"""
import json, pathlib, re, sys

KIT = pathlib.Path(__file__).resolve().parents[3]

KINDS = {"card": ("kpi", None), "cardVisual": ("kpi", None), "multiRowCard": ("kpi", None), "kpi": ("kpi", None),
         "gauge": ("kpi", None), "lineChart": ("chart", "line"), "areaChart": ("chart", "area"),
         "stackedAreaChart": ("chart", "area"), "barChart": ("chart", "bar"), "clusteredBarChart": ("chart", "bar"),
         "hundredPercentStackedBarChart": ("chart", "bar"), "columnChart": ("chart", "column"),
         "clusteredColumnChart": ("chart", "column"), "hundredPercentStackedColumnChart": ("chart", "column"),
         "lineClusteredColumnComboChart": ("chart", "column"), "lineStackedColumnComboChart": ("chart", "column"),
         "donutChart": ("chart", "donut"), "pieChart": ("chart", "pie"), "scatterChart": ("chart", "scatter"),
         "map": ("chart", "map"), "filledMap": ("chart", "map"), "azureMap": ("chart", "map"),
         "tableEx": ("table", None), "pivotTable": ("matrix", None), "slicer": ("slicer", None),
         "advancedSlicerVisual": ("buttons", None), "actionButton": ("button", None), "textbox": ("text", None),
         "image": ("image", None), "pageNavigator": ("tabs", None), "bookmarkNavigator": ("buttons", None),
         "shape": ("panel", None), "basicShape": ("panel", None)}


class FromReportError(Exception):
    pass


def field_name(f):
    """A PBIR field reference -> "Table[Column]" or "[Measure]"; None when it isn't a plain column or measure."""
    for kind in ("Column", "Measure", "Aggregation", "HierarchyLevel"):
        x = f.get(kind)
        if not x:
            continue
        if kind == "Aggregation":
            return field_name(x.get("Expression") or {})
        if kind == "HierarchyLevel":
            lvl = x.get("Level")
            ent = (((x.get("Expression") or {}).get("Hierarchy") or {}).get("Expression") or {}).get("SourceRef", {})
            return f"{ent.get('Entity', '')}[{lvl}]" if lvl else None
        ent = ((x.get("Expression") or {}).get("SourceRef") or {}).get("Entity")
        prop = x.get("Property")
        if kind == "Measure":
            return f"[{prop}]"
        return f"{ent}[{prop}]" if ent and prop else None
    return None


def visual_fields(v):
    """{role: [field names]} from a visual.json's query."""
    qs = (((v.get("visual") or {}).get("query") or {}).get("queryState")) or {}
    out = {}
    for role, spec in qs.items():
        names = [field_name(p.get("field") or {}) for p in (spec or {}).get("projections", [])]
        names = [n for n in names if n]
        if names:
            out[role] = names
    return out


KIT_ID = re.compile(r"^(P\d+-V\d+)_(.+)$")


def _lit(x):
    """A PBIR literal's value ("'text'" -> text, "true" -> True), else None."""
    v = (((x or {}).get("expr") or {}).get("Literal") or {}).get("Value")
    if v is None:
        return None
    if v in ("true", "false"):
        return v == "true"
    return v[1:-1].replace("''", "'") if v.startswith("'") and v.endswith("'") else v


def _measure(x):
    m = ((x or {}).get("expr") or {}).get("Measure")
    return f"[{m['Property']}]" if m and m.get("Property") else None


def _first(objs, name):
    for e in (objs or {}).get(name) or []:
        if "selector" not in e or (e.get("selector") or {}).get("id") == "default":
            return e.get("properties") or {}
    return {}


def details(v, folder_name):
    """v1.13.1: what a polish keeps, read from a visual.json: the kit's ID and name (a report the kit built), the
    title, the alt text, a text box's words, a card's comparison lines. Never data (a report folder holds none)."""
    out = {}
    m = KIT_ID.match(folder_name or "")
    if m:
        out["id"], out["name"] = m.group(1), m.group(2)
    vis = v.get("visual") or {}
    vco, objs = vis.get("visualContainerObjects") or {}, vis.get("objects") or {}
    title = _first(vco, "title")
    if title.get("show") is not False and _lit(title.get("text")):
        out.setdefault("container", {})["title"] = _lit(title.get("text"))
    alt = _lit(_first(vco, "general").get("altText"))
    if alt:
        out.setdefault("container", {})["altText"] = alt
    paras = _first(objs, "general").get("paragraphs")
    if isinstance(paras, list) and paras:
        def run(r):                                   # the text's look as token names (never typed fonts or colours)
            st, x = r.get("textStyle") or {}, {"text": r.get("value", "")}
            try:
                pt = float(str(st.get("fontSize", "0")).rstrip("pt") or 0)
            except ValueError:
                pt = 0
            if pt >= 18:
                x["size"] = "title"
            if "semibold" in str(st.get("fontFamily", "")).lower() or st.get("fontWeight") in ("bold", "600", "700"):
                x["font"] = "semibold"
            return x
        runs = [run(r) for p in paras for r in p.get("textRuns", []) if r.get("value")]
        if runs:
            out["text"] = [{"runs": runs}]
    labels = []
    for e in objs.get("referenceLabel") or []:
        val = _measure((e.get("properties") or {}).get("value"))
        if val:
            labels.append({"value": val, "_sel": e.get("selector")})
    sid = lambda s: (s or {}).get("id")              # one comparison line's parts share their selector id
    titles = [(sid(e.get("selector")), _lit((e.get("properties") or {}).get("titleText")))
              for e in objs.get("referenceLabelTitle") or []]
    dets = [(sid(e.get("selector")), _measure((e.get("properties") or {}).get("detailValue")),
             _measure(((e.get("properties") or {}).get("detailFontColor") or {}).get("solid", {}).get("color")))
            for e in objs.get("referenceLabelDetail") or []]
    for lab in labels:
        me = sid(lab.pop("_sel"))
        t = next((x for s, x in titles if s == me and x), None)
        d = next(((x, c) for s, x, c in dets if s == me and x), None)
        if t:
            lab["title"] = t
        if d:
            lab["detail"] = d[0]
            if d[1]:
                lab["detailColor"] = d[1]
    if labels:
        out["referenceLabels"] = {"labels": labels}
    return out


def read_report(report):
    """{"width", "height", "pages": [{"name", "boxes"}]} (each box keeps its fields), plus what was left out."""
    report = pathlib.Path(report)
    pages_dir = report / "definition" / "pages"
    if not pages_dir.is_dir():
        raise FromReportError("that folder isn't a Power BI report in the project format (no pages found)")
    meta = {}
    try:
        meta = json.loads((pages_dir / "pages.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    order = meta.get("pageOrder") or sorted(p.name for p in pages_dir.iterdir() if p.is_dir())
    pages, left_out, width, height = [], [], None, None
    for name in order:
        pf = pages_dir / name / "page.json"
        if not pf.exists():
            continue
        page = json.loads(pf.read_text(encoding="utf-8"))
        if page.get("visibility") == "HiddenInViewMode":
            left_out.append(f"page {page.get('displayName', name)} (hidden)")
            continue
        width, height = width or page.get("width", 1280), height or page.get("height", 720)
        boxes = []
        for vf in sorted((pages_dir / name / "visuals").glob("*/visual.json")):
            v = json.loads(vf.read_text(encoding="utf-8"))
            if "visualGroup" in v or "visual" not in v:
                continue
            if v.get("isHidden"):
                left_out.append(f"a hidden {v['visual'].get('visualType')} on {page.get('displayName', name)}")
                continue
            vt = v["visual"].get("visualType", "")
            kind, chart = KINDS.get(vt, ("chart", "other"))
            pos = v.get("position") or {}
            b = {"kind": kind, "x": pos.get("x", 0), "y": pos.get("y", 0), "w": pos.get("width", 100),
                 "h": pos.get("height", 100), "_fields": visual_fields(v), "_type": vt,
                 "_details": details(v, vf.parent.name)}
            if chart:
                b["chart"] = chart
            if vt not in KINDS:
                b["features"] = [f"{vt} visual (not a core visual)"] if not vt.startswith("deneb") else []
            boxes.append(b)
        pages.append({"name": page.get("displayName", name), "boxes": boxes, "_w": page.get("width", width),
                      "_h": page.get("height", height)})
    if not pages:
        raise FromReportError("the report has no visible pages")
    return {"width": width, "height": height, "pages": pages}, left_out


def from_report(report):
    """(layout, findings, left_out): the report as a draft layout.json with its fields as bindings."""
    sys.path.insert(0, str(KIT / "design" / "scripts"))
    import ref_layout as RL
    ref, left_out = read_report(report)
    layout, findings, _ = RL.map_reference(ref)
    by_box = {}
    for p_i, page in enumerate(ref["pages"], start=1):
        for b in page["boxes"]:
            by_box[(f"P{p_i}", round(b["x"]), round(b["y"]), round(b["w"]), round(b["h"]))] = b
    for v in layout["visuals"]:
        r = v.get("reference") or {}
        b = by_box.get((v["page"], r.get("x"), r.get("y"), r.get("w"), r.get("h")))
        if not b:
            continue
        roles = {"cardVisual": "Data", "tableEx": "Values", "pivotTable": "Rows", "slicer": "Values",
                 "advancedSlicerVisual": "Values"}
        fields = b["_fields"]
        if fields:
            if v["type"] == b["_type"]:
                v["bindings"] = fields
            elif v["type"] in roles:
                v["bindings"] = {roles[v["type"]]: [n for ns in fields.values() for n in ns]}
            else:
                v["bindings"] = fields
        v["reference"]["from"] = b["_type"]
        d = dict(b.get("_details") or {})
        if v["type"] == b["_type"]:                  # v1.13.1: keep what the report already had (polish keeps it)
            for k in ("container", "text", "referenceLabels"):
                if k in d:
                    v[k] = {**(v.get(k) or {}), **d[k]} if isinstance(d[k], dict) and k == "container" else d[k]
            if "Rows" in (v.get("bindings") or {}) and v["type"] in ("lineChart", "areaChart", "columnChart",
                                                                   "barChart", "clusteredColumnChart",
                                                                   "clusteredBarChart"):
                v["pattern"] = "small-multiples-expected"
        if d.get("name") and d.get("name") == "header-band":
            v["name"], v["decorative"] = "header-band", True
        v["_kit"] = (d.get("id"), d.get("name"))
    kit = [v.get("_kit") for v in layout["visuals"]]
    if kit and all(i for i, _ in kit) and len({i for i, _ in kit}) == len(kit):
        for v in layout["visuals"]:                  # a report the kit built: its visual IDs stay (never renumbered)
            v["id"], v["name"] = v["_kit"]
    for v in layout["visuals"]:
        v.pop("_kit", None)
    layout["_note"] = ("Draft from an existing report (pbik layout from-report): positions on the grid, types and "
                       "fields from the report. The plan picture shows it; the person adjusts it in plain words.")
    return layout, findings, left_out
