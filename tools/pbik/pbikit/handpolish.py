"""What a report polished by hand in Desktop taught the kit (v1.13.3, Group 7), as polish rules and checks.

Polish rules (`pbik layout polish`, pbikit/polish.py runs them):
- view switchers (37): two or more buttons in one row whose actions apply bookmarks become one bookmark navigator
  (template bookmarkNavigator.tabs-underline) over a bookmark group of those bookmarks; the buttons' IDs retire.
- own-container panels (38): a shape that sits behind exactly one visual (not a shared panel) goes; the visual takes
  the shape's box and draws the panel itself: its own background, border and radius, the shadow from the colour
  scheme (tokens colors.shadow, else the container shadow's colour), the shape's inset as its padding.
- "Filtered by" (42): an applied-filter pills slicer (`pattern: "filter-pills"`) gets a text box "Filtered by" in
  front of it, in the label style, sharing its row.

Checks (`pbik validate`, warnings): the same three on the built report, and matrix column widths that name a year
(45: year windows change; only fixed columns such as YoY, CAGR or Historical have their own width).
`contrast_lines` (43) is the AA contrast check run right after Desktop's changes are read back (`pbik roundtrip`).
"""
import json, re

YEAR = re.compile(r"^(?:FY|CY)?\s*'?(19|20)\d{2}(?:[-/](?:\d{2}|\d{4}))?$|^(?:FY|CY)\s*\d{2}$", re.I)
FIXED_COLUMNS = ("yoy", "cagr", "historical", "change", "variance", "growth", "total", "trend")
SHAPES = ("shape", "basicShape")
PANEL_PATTERNS = ("panel", "panel-style", "panel-style-layout")
TOL = 24


def is_year_label(name):
    s = str(name or "").strip().split("[")[-1].rstrip("]").strip("'\"")
    return bool(YEAR.match(s))


def _next_id(layout, page):
    used = {v["id"] for v in layout.get("visuals", [])} | set(layout.get("retired", []))
    n = 1
    while f"{page}-V{n:02d}" in used:
        n += 1
    return f"{page}-V{n:02d}"


def _num(vid):
    m = re.search(r"V(\d+)$", vid or "")
    return int(m.group(1)) if m else 0


def _retire(layout, vids):
    ret = layout.setdefault("retired", [])
    for vid in vids:
        if vid not in ret:
            ret.append(vid)
    layout["visuals"] = [v for v in layout.get("visuals", []) if v.get("id") not in vids]


# ---------------------------------------------------------------- 37: bookmark navigators for switching views
def _bookmark_of(v):
    a = v.get("action") or {}
    return a.get("bookmark") if a.get("type") == "Bookmark" else None


ACTION_WORDS = re.compile(r"(?i)clear|close|reset|open|back|apply|filter|pane|menu|help|info|export|more")


def _is_view_button(v):
    words = " ".join(str(v.get(k, "")) for k in ("id", "name", "text", "alt")) + " " + str(_bookmark_of(v) or "")
    return not ACTION_WORDS.search(words)


def switcher_rows(visuals):
    """[[button, ...]]: rows of 2+ same-size bookmark buttons on one page, side by side (same y within 4px, gaps under
    48px), that switch views (not clear, close, reset, open ... buttons)."""
    btns = sorted((v for v in visuals if v.get("type") == "actionButton" and _bookmark_of(v) and _is_view_button(v)),
                  key=lambda v: (v.get("page"), v.get("y", 0), v.get("x", 0)))
    rows, cur = [], []
    for b in btns:
        if cur and b.get("page") == cur[-1].get("page") and abs(b.get("y", 0) - cur[-1].get("y", 0)) <= 4 and \
                b.get("x", 0) - (cur[-1].get("x", 0) + cur[-1].get("w", 0)) < 48 and \
                abs(b.get("w", 0) - cur[-1].get("w", 0)) <= 2 and abs(b.get("h", 0) - cur[-1].get("h", 0)) <= 2:
            cur.append(b)
        else:
            if len(cur) >= 2:
                rows.append(cur)
            cur = [b]
    if len(cur) >= 2:
        rows.append(cur)
    return rows


def view_switchers(layout):
    said = []
    for row in switcher_rows(layout.get("visuals", [])):
        page = row[0]["page"]
        marks = [_bookmark_of(b) for b in row]
        spec = (layout.get("pages") or {}).get(page) or {}
        group = f"{row[0].get('name', 'views')} views"
        groups = spec.setdefault("bookmarkGroups", [])
        if not any(g.get("name") == group for g in groups):
            groups.append({"name": group, "bookmarks": marks})
        x0, y0 = min(b["x"] for b in row), min(b["y"] for b in row)
        x1, y1 = max(b["x"] + b["w"] for b in row), max(b["y"] + b["h"] for b in row)
        nav = {"id": _next_id(layout, page), "name": "view-switcher", "page": page, "type": "bookmarkNavigator",
               "template": "bookmarkNavigator.tabs-underline", "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
               "tabOrder": _num(row[0]["id"]) * 100, "bookmarkGroup": group,
               "alt": f"Switches the view: {', '.join(str(m) for m in marks)}",
               "build": {"method": "native", "step": 1,
                         "reason": "a bookmark navigator switches views (one visual, keyboard-friendly), not a pair "
                                   "of active and inactive buttons"}}
        _retire(layout, {b["id"] for b in row})
        layout["visuals"].append(nav)
        said.append(f"{page}: {len(row)} view buttons became one bookmark navigator ({nav['id']})")
    return said


# ---------------------------------------------------------------- 38: panels through the visual's own container
def _inside(s, v):
    return (s["x"] <= v["x"] + 1 and s["y"] <= v["y"] + 1 and s["x"] + s["w"] >= v["x"] + v["w"] - 1 and
            s["y"] + s["h"] >= v["y"] + v["h"] - 1)


def _fills(s, v, tol=TOL):
    """The visual fills the shape but for an inset (a panel drawn round one visual)."""
    return (v["x"] - s["x"] <= tol and v["y"] - s["y"] <= tol + 40 and
            s["x"] + s["w"] - v["x"] - v["w"] <= tol and s["y"] + s["h"] - v["y"] - v["h"] <= tol)


def lone_panels(visuals):
    """[(shape, visual)]: a shape that is not a shared panel and sits behind exactly one visual."""
    out = []
    for s in visuals:
        if s.get("type") not in SHAPES or s.get("pattern") in PANEL_PATTERNS or "panel" in str(s.get("name", "")) \
                and s.get("pattern") is not None:
            continue
        if not all(k in s for k in ("x", "y", "w", "h")):
            continue
        inside = [v for v in visuals if v is not s and v.get("page") == s.get("page") and v.get("type") not in SHAPES
                  and all(k in v for k in ("x", "y", "w", "h")) and _inside(s, v)]
        if len(inside) == 1 and _fills(s, inside[0]):
            out.append((s, inside[0]))
    return out


def shadow_colour(tokens):
    c = (tokens or {}).get("colors") or {}
    if c.get("shadow"):
        return "shadow"
    m = re.search(r"rgba?\(([^)]+)\)", ((tokens or {}).get("container") or {}).get("shadow", ""))
    if m:
        r, g, b = (int(float(x)) for x in m.group(1).split(",")[:3])
        return f"#{r:02X}{g:02X}{b:02X}"
    return "text"


def own_containers(layout, tokens=None):
    said = []
    for s, v in lone_panels(layout.get("visuals", [])):
        st = s.get("style") or {}
        pad = [max(0, v["y"] - s["y"]), max(0, s["x"] + s["w"] - v["x"] - v["w"]),
               max(0, s["y"] + s["h"] - v["y"] - v["h"]), max(0, v["x"] - s["x"])]
        c = dict(v.get("container") or {}) if isinstance(v.get("container"), dict) else {}
        c.setdefault("background", {"color": st.get("fill", "card")})
        c.setdefault("border", {"color": st.get("outline", "border"), "width": 1,
                                "radius": st.get("radius", "container.radius")})
        c.setdefault("shadow", {"color": shadow_colour(tokens)})
        c.setdefault("padding", pad)
        v["container"] = c
        v.update(x=s["x"], y=s["y"], w=s["w"], h=s["h"])
        _retire(layout, {s["id"]})
        said.append(f"{v['id']}: draws its own panel (background, border, shadow from the colour scheme); shape "
                    f"{s['id']} removed")
    return said


# ---------------------------------------------------------------- 42: "Filtered by" before applied-filter pills
FILTERED_BY = "Filtered by"


def filtered_by(layout, tokens=None):
    said = []
    for v in list(layout.get("visuals", [])):
        if v.get("pattern") != "filter-pills" or not all(k in v for k in ("x", "y", "w", "h")):
            continue
        has = any(t.get("type") == "textbox" and t.get("page") == v["page"] and FILTERED_BY.lower() in
                  json.dumps(t.get("text", "")).lower() and abs(t.get("y", 0) - v["y"]) <= 8 and t.get("x", 0) < v["x"]
                  for t in layout["visuals"])
        if has:
            continue
        w = 96
        lab = {"id": _next_id(layout, v["page"]), "name": "filtered-by", "page": v["page"], "type": "textbox",
               "x": v["x"], "y": v["y"], "w": w, "h": v["h"], "text": FILTERED_BY, "style": {"text": "textMuted"},
               "tabOrder": _num(v["id"]) * 100 - 1, "decorative": True,
               "build": {"method": "native", "step": 1, "reason": "names the applied filters (filter-pills pattern)"}}
        v["x"], v["w"] = v["x"] + w + 8, v["w"] - w - 8
        layout["visuals"].append(lab)
        said.append(f"{v['id']}: a \"Filtered by\" label in front of the filter pills ({lab['id']})")
    return said


def polish_rules(layout, tokens=None):
    return view_switchers(layout) + own_containers(layout, tokens) + filtered_by(layout, tokens)


# ---------------------------------------------------------------- checks on the built report (pbik validate)
def _box(d):
    p = d.get("position", {})
    return {"x": p.get("x", 0), "y": p.get("y", 0), "w": p.get("width", 0), "h": p.get("height", 0)}


def _action_is_bookmark(d):
    for e in ((d.get("visual") or {}).get("visualContainerObjects") or {}).get("visualLink", []):
        t = (((e.get("properties") or {}).get("type") or {}).get("expr") or {}).get("Literal", {}).get("Value", "")
        if "Bookmark" in str(t):
            return True
    return False


def year_width_selectors(d):
    """Matrix column widths keyed by a year member (a scopeId literal or a metadata name that is a year)."""
    out = []
    for e in ((d.get("visual") or {}).get("objects") or {}).get("columnWidth", []):
        sel = e.get("selector") or {}
        names = [str(sel.get("metadata", "")).split(".")[-1]]
        for m in re.finditer(r'"Value":\s*"\'?([^"\']+)\'?"', json.dumps(sel.get("data") or [])):
            names.append(m.group(1).rstrip("L"))
        hit = next((n for n in names if is_year_label(n)), None)
        if hit:
            out.append(hit)
    return out


def check(fd, rep, pages):
    for name, pd, folder in pages:
        page = pd.get("displayName", name)
        items = []
        for d, f in rep.visuals(folder):
            items.append((f.parent.name, d, (d.get("visual") or {}).get("visualType"), _box(d)))
        btns = [(n, {**b, "type": "actionButton", "page": page, "id": n, "action": {"type": "Bookmark",
                                                                                   "bookmark": n}})
                for n, d, t, b in items if t == "actionButton" and _action_is_bookmark(d)]
        for row in switcher_rows([b for _, b in btns]):
            fd.warn("view switch", f"{page}: {len(row)} bookmark buttons side by side ({', '.join(b['id'] for b in row)}): "
                                   "a bookmark navigator switches views better (one visual, its own selected state)")
        shapes = [{"id": n, "type": t, "page": page, **b} for n, d, t, b in items]
        for s, v in lone_panels(shapes):
            fd.warn("panels", f"{page}/{s['id']}: a shape behind one visual ({v['id']}): draw the panel with the "
                              "visual's own background, border and shadow instead")
        for n, d, t, b in items:
            if t == "pivotTable":
                ys = year_width_selectors(d)
                if ys:
                    fd.warn("matrix widths", f"{page}/{n}: column widths set per year ({', '.join(ys[:4])}): year "
                                             "windows change, so size the year columns together; only fixed columns "
                                             "(YoY, CAGR, Historical) have their own width")


# ---------------------------------------------------------------- 43: contrast right after the read-back
def contrast_lines(report_path, min_pt=10):
    """The WCAG AA contrast findings on the report as Desktop saved it (pbik roundtrip runs it after the read-back)."""
    from . import a11y
    from .report import Report
    from .validate import Findings, page_background
    rep = Report(report_path)
    fd = Findings()
    a11y.check(fd, rep.pages(), rep, page_background, min_pt)
    return [w for w in fd.warnings if "WCAG AA" in w]
