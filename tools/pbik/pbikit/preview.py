"""Preview visuals (v1.12.3): card trend charts and the native Gantt chart are Desktop preview features.

pbik builds one only when this machine's `allowPreviewVisuals` is on (`pbik machine set allowPreviewVisuals on`;
default off) AND the target Desktop is the release the feature was read from, or later (tools/pbik/preview-features.json).
Otherwise the visual's `fallback` (layout.json: a native or SVG visual) is built in the same folder; a preview visual
without one stops the build with the reason. A project can also turn them off for itself (project.json
`allowPreviewVisuals: false`). `pbik machine show` and tools/doctor.ps1 list the preview features a layout uses.
"""
import json, pathlib

from .objects import load
from . import versions as V

HERE = pathlib.Path(__file__).resolve().parent
REGISTRY = HERE.parent / "preview-features.json"
KEEP = ("id", "name", "page", "x", "y", "w", "h", "z", "tabOrder", "altText", "build")


def features():
    return load(REGISTRY).get("features", {}) if REGISTRY.exists() else {}


def feature_of(v):
    """The preview feature a layout visual uses, or None."""
    if not isinstance(v, dict):
        return None
    if v.get("type") == "ganttChart":
        return "ganttChart"
    if v.get("type") == "cardVisual" and v.get("trend"):
        return "cardTrend"
    cs = v.get("cardStyle") or {}
    if cs:
        from .cardstyles import STYLES
        if (STYLES.get(cs.get("style")) or (None, None))[1] == "native":
            return "cardTrend"
    return None


def supported(feature, target):
    """True when the target Desktop is the feature's release or later ("latest": the newest recorded release)."""
    f = features().get(feature)
    if not f:
        return False
    want = str(getattr(target, "desktop", target) or "latest")
    if want.lower() == "latest":
        from . import basetheme as BT
        rel = BT.releases()
        want = rel[-1]["desktop"] if rel else "0.0"
    return V.vtuple(want)[:2] >= V.vtuple(f["since"])[:2]


def allowed(feature, target, project=None):
    """(ok, why not)."""
    proj = {}
    if project and pathlib.Path(project).exists():
        try:
            proj = load(pathlib.Path(project))
        except (json.JSONDecodeError, OSError):
            proj = {}
    name = (features().get(feature) or {}).get("name", feature)
    if not V.machine_settings().get("allowPreviewVisuals"):
        return False, f"{name} are a preview feature and this machine's allowPreviewVisuals is off"
    if proj.get("allowPreviewVisuals") is False:
        return False, f"{name}: project.json allowPreviewVisuals is false"
    if not supported(feature, target):
        since = (features().get(feature) or {}).get("since")
        return False, f"{name} need Desktop {since} or later; the target is {getattr(target, 'desktop', target)}"
    return True, None


CHARTS = ("line", "column", "bar", "map")
MAP_ZOOM = ("mapAutoZoom", "mapManualZoom", "mapSelectionZoom")


def expand_trend(v):
    """A card's `trend: {chart, axis}` as Desktop saved it in NovReference (Desktop 2.160.1151.0): the axis on the
    TrendVisualCategory role; on the card's measure (metadata selector) trendVisualLibrary includePrimaryMeasure true
    and chartType; a map card has chartType 'map' only, plus shapeMapTrendVisual's three zoom switches off. Nothing
    else is written: no other trend setting has been seen in a Desktop-made file yet (never invent property names)."""
    t = v.get("trend") or {}
    chart = t.get("chart", "line")
    if chart not in CHARTS:
        raise ValueError(f"{v.get('id')}: trend.chart {chart!r}: use one of {', '.join(CHARTS)}")
    if not t.get("axis"):
        raise ValueError(f"{v.get('id')}: trend needs an axis (a date, category or state column)")
    data = ((v.get("bindings") or {}).get("Data") or [None])[0]
    data = data.get("field") if isinstance(data, dict) else data
    if isinstance(v.get("container"), dict) and (v["container"].get("title") or v["container"].get("subtitle")):
        raise ValueError(f"{v.get('id')}: a card chart has no room under a container title or subtitle (Desktop "
                         "collapses the chart to a line): give the title as the field's displayName instead")
    if not data:
        raise ValueError(f"{v.get('id')}: a trend card needs its measure in bindings.Data")
    b = dict(v.get("bindings") or {})
    b["TrendVisualCategory"] = [t["axis"]]
    props = dict(v.get("props") or {})
    if chart != "map":
        props.setdefault(f"trendVisualLibrary.includePrimaryMeasure@{data}", True)
    props.setdefault(f"trendVisualLibrary.chartType@{data}", chart)
    if chart == "map":
        for k in MAP_ZOOM:
            props.setdefault(f"shapeMapTrendVisual.{k}@{data}", bool(t.get(k, False)))
    w = {k: x for k, x in v.items() if k not in ("trend", "fallback")}
    w.update(bindings=b, props=props)
    w.setdefault("template", f"cardVisual.trend-{chart}")
    return w


def resolve(visuals, target, project=None):
    """Layout visuals for the build: a preview visual stays when allowed, else its fallback takes its place (same ID
    and folder, `_swapFrom` the preview type). Returns (visuals, errors, notes)."""
    out, errors, notes = [], [], []
    for v in visuals:
        feat = feature_of(v)
        if not feat:
            out.append(v)
            continue
        ok, why = allowed(feat, target, project)
        if ok:
            try:
                w = expand_trend(v) if feat == "cardTrend" else {k: x for k, x in v.items() if k != "fallback"}
            except ValueError as e:
                errors.append(str(e))
                continue
            if (v.get("fallback") or {}).get("type") not in (None, v.get("type")):
                w["_swapFrom"] = v["fallback"]["type"]
            out.append(w)
            continue
        fb = v.get("fallback")
        if not isinstance(fb, dict) or not fb.get("type") or feature_of(fb):
            errors.append(f"{v['id']}: {why}; give it a `fallback` (a native or SVG visual) or turn preview visuals on")
            continue
        w = {k: v[k] for k in KEEP if k in v}
        w.update(fb)
        if fb["type"] != v.get("type"):
            w["_swapFrom"] = v["type"]
        out.append(w)
        notes.append(f"{v['id']}: built its fallback ({fb['type']}): {why}")
    return out, errors, notes


def used(layout):
    """{feature: [visual ids]} a layout uses."""
    out = {}
    for v in (layout or {}).get("visuals", []):
        f = feature_of(v)
        if f:
            out.setdefault(f, []).append(v.get("id"))
    return out


def lines(root=".", target=None):
    """What doctor and `pbik machine show` print about preview features in this folder's layout."""
    root = pathlib.Path(root)
    lay = root / "design" / "specs" / "layout.json"
    target = target or V.target_for(root)[0]
    try:
        u = used(load(lay)) if lay.exists() else {}
    except (json.JSONDecodeError, OSError):
        u = {}
    if not u:
        return ["preview features   none in use (no layout, or no card trend chart or Gantt in it)"]
    out = []
    for f, ids in sorted(u.items()):
        ok, why = allowed(f, target, root / "design" / "specs" / "project.json")
        name = features().get(f, {}).get("name", f)
        out.append(f"preview feature    {name}: {len(ids)} visual(s) ({', '.join(ids[:6])}"
                   + (", ..." if len(ids) > 6 else "") + ") -> " + ("built natively" if ok else f"fallback ({why})"))
    return out
