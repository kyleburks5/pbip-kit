"""v1.13.23 (B4): does the built report look like its wireframe? Region by region.

Every part the reader found in the wireframe (its spec, wireread.py) is compared with what was really built (the
report's own files, never the layout's word) and, when there is a picture of the report, with what Desktop draws:

    place    position and size, within TOLERANCE px (text may be wider than drawn: Power BI needs the room)
    kind     the right kind of visual
    words    the wireframe's headings and labels, and no raw field or measure name
    sizes    font sizes, within a point
    style    corner radius
    colours  the wireframe's colours are there (in the picture; without one, in the files)
    filled   it draws something (picture only)
    whole    no scroll bar the wireframe doesn't have: nothing cut off (picture only)

A part's score is the weighted share of its checks that held; a missing part is 0 and a visual the wireframe doesn't
have counts as a part that is 0. The report's score is the parts' average, weighted by kind (WEIGHT). A check that
couldn't run is left out of the sum and said, never counted as held. Known limits of Power BI's own visuals (LIMITS) are
still counted as differences; they only get their reason.

The picture work (colours, filled, whole, the side-by-side) runs in the headless Edge or Chrome of edge_page.py.
"""
import base64, html as H, json, pathlib, re, sys

TOLERANCE = 8                    # px on the 1920 page
NEAR = 24                        # px: up to here half the place points
WEIGHT = {"kpi": 3, "chart": 3, "table": 3, "matrix": 3, "panel": 2, "band": 2, "pills": 2, "chips": 2, "dropdown": 2,
          "range": 2, "hidden": 2}
CHECKS = {"place": 3, "kind": 3, "words": 2, "sizes": 2, "style": 1, "colours": 2, "filled": 3, "whole": 2}
PICTURE_CHECKS = ("filled", "whole")
TEXTS = ("title", "subtitle", "heading", "text")
TARGET = 90
KINDS = {**{k: {"textbox"} for k in TEXTS}, "button": {"actionButton"}, "kpi": {"cardVisual", "card", "kpi"},
         "table": {"tableEx"}, "matrix": {"pivotTable"}, "dropdown": {"slicer"}, "search": {"slicer"}, "date": {"slicer"},
         "range": {"slicer"}, "chips": {"cardVisual", "textbox", "tableEx"}, "pills": {"advancedSlicerVisual", "bookmarkNavigator", "pageNavigator", "actionButton"},
         "tabs": {"pageNavigator", "bookmarkNavigator", "actionButton"}, "rail": {"shape", "basicShape", "pageNavigator", "actionButton"},
         "panel": {"shape", "basicShape"}, "band": {"shape", "basicShape"}, "shape": {"shape", "basicShape"}, "hidden": {"shape", "basicShape"},
         "image": {"image"}}
CHARTS = {"column": {"clusteredColumnChart", "columnChart"}, "bar": {"clusteredBarChart", "barChart"}, "line": {"lineChart"},
          "area": {"areaChart", "stackedAreaChart"}, "donut": {"donutChart"}, "pie": {"pieChart"}, "scatter": {"scatterChart"},
          "combo": {"lineClusteredColumnComboChart", "lineStackedColumnComboChart"}}
SLICER_MODE = {"dropdown": "Dropdown", "range": "Between"}
# what Power BI's own visuals can't do: (kind, check) -> the reason said beside the difference
LIMITS = {("dropdown", "style"): "Power BI's dropdown draws its own box: its corners can't be rounded",
          ("dropdown", "colours"): "Power BI's dropdown draws its own box and border colour",
          ("range", "place"): "Power BI's range slider needs room for its two number boxes, so it is taller than drawn",
          ("range", "sizes"): "Power BI sets the size of the slider's own number boxes",
          ("chart", "style"): "Power BI's own bars can't be rounded",
          ("apply", "colours"): "Power BI draws the Apply button grey until a filter is waiting to be applied"}
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")


def edge():
    d = pathlib.Path(__file__).resolve().parents[3] / "design" / "scripts"
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
    import edge_page
    return edge_page


def load(f, dflt=None):
    try:
        return json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dflt


# ---------------------------------------------------------------- what was built
def _lit(props, *names):
    for n in names:
        v = ((props.get(n) or {}).get("expr") or {}).get("Literal", {}).get("Value") if isinstance(props.get(n), dict) else None
        if v is not None:
            return str(v).strip("'")
    return None


def built(report, page=None):
    """({visual id or folder: what is in its file}, page name): place, type, hidden, words, sizes, colours, radius."""
    rep = pathlib.Path(report)
    measures = {}
    for e in (load(rep / "definition" / "reportExtensions.json") or {}).get("entities") or []:
        for m in e.get("measures") or []:
            measures[m.get("name")] = str(m.get("expression") or "")
    out, size = {}, None
    for pf in sorted((rep / "definition" / "pages").glob("*/page.json")):
        pd = load(pf) or {}
        docs = {f.parent.name: load(f) or {} for f in sorted(pf.parent.glob("visuals/*/visual.json"))}
        if page and pd.get("displayName") != page:
            continue
        size = size or {"width": pd.get("width", 1920), "height": pd.get("height", 1080), "name": pd.get("name"), "displayName": pd.get("displayName"),
                        "view": pd.get("displayOption"), "file": pf}
        groups = {d.get("name"): d for d in docs.values() if "visualGroup" in d}
        for folder, d in docs.items():
            if "visualGroup" in d:
                continue
            p, hidden, g = dict(d.get("position") or {}), bool(d.get("isHidden")), d.get("parentGroupName")
            while g in groups:
                gp = groups[g].get("position") or {}
                p["x"], p["y"] = p.get("x", 0) + gp.get("x", 0), p.get("y", 0) + gp.get("y", 0)
                hidden, g = hidden or bool(groups[g].get("isHidden")), groups[g].get("parentGroupName")
            vis = d.get("visual") or {}
            text = json.dumps(vis, ensure_ascii=False)
            for n in re.findall(r'"Schema": "extension".{0,200}?"Property": "([^"]+)"', text):
                text += "\n" + measures.get(n, "")
            names = []
            for role, st in ((vis.get("query") or {}).get("queryState") or {}).items():
                for pr in st.get("projections") or []:
                    if not pr.get("hidden"):
                        names.append((role, pr.get("displayName"), pr.get("nativeQueryRef") or str(pr.get("queryRef") or "").split(".")[-1]))
            pts = [float(x) for x in re.findall(r'(?:ontSize|extSize)": \{"expr": \{"Literal": \{"Value": "\'?([\d.]+)', text)]
            pts += [float(x) for x in re.findall(r'"fontSize": "([\d.]+)pt"', text)]
            pts += [float(x) * 0.75 for x in re.findall(r"font-size='([\d.]+)'", text)]
            mode = re.search(r'"mode": \{"expr": \{"Literal": \{"Value": "\'(\w+)\'', text)
            m = re.match(r"(P\d+-V\d+)_", folder)
            out[m.group(1) if m else folder] = {
                "box": [p.get("x", 0), p.get("y", 0), p.get("width", 0), p.get("height", 0)], "type": vis.get("visualType"), "hidden": hidden,
                "text": text, "pts": sorted(set(pts)), "colours": {c.upper() for c in HEX.findall(text.replace("%23", "#"))}, "names": names,
                "radius": [float(x) for x in re.findall(r'(?:rectangleRoundedCurve|"radius)"?: \{"expr": \{"Literal": \{"Value": "([\d.]+)', text)]
                + [float(x) for x in re.findall(r"rx='([\d.]+)'", text)],
                "mode": mode.group(1) if mode else None, "folder": folder}
        if page or size:
            break
    return out, size


def union(boxes):
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return [x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y]


def overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0
    return w * h / max(a[2] * a[3] + b[2] * b[3] - w * h, 1)


def kinds_of(e):
    return CHARTS.get(e.get("chart"), set()) if e["kind"] == "chart" else KINDS.get(e["kind"], set())


def match(spec, layout, have, k):
    """{wireframe part: [built visuals]}: by the layout's own `wire` link; a page drawn by hand, by kind and place."""
    link, used = {}, set()
    for v in layout.get("visuals") or []:
        if v.get("wire") and v["id"] in have:
            link.setdefault(v["wire"], []).append(v["id"])
            used.add(v["id"])
    for right_kind in (True, False):
        pairs = []
        for e in spec["elements"]:
            if e["key"] in link:
                continue
            for i, b in have.items():
                if i in used or (b["type"] in kinds_of(e)) != right_kind:
                    continue
                o = overlap([e["x"] * k, e["y"] * k, e["w"] * k, e["h"] * k], b["box"])
                if o >= (0.15 if right_kind else 0.5):
                    pairs.append((o, e["key"], i))
        for _, key, i in sorted(pairs, reverse=True):
            if key not in link and i not in used:
                link[key] = [i]
                used.add(i)
    return link, [i for i in have if i not in used]


# ---------------------------------------------------------------- what the wireframe asks for
def fonts(e, path=""):
    """[(what, size px)] of every font in a wireframe part."""
    out = []
    if isinstance(e, dict):
        if "size" in e and "color" in e and isinstance(e["size"], (int, float)):
            return [(path or "text", e["size"])]
        for key, v in e.items():
            if key not in ("points", "captions"):
                out += fonts(v, key if key not in ("font",) else path)
    elif isinstance(e, list):
        for v in e:
            out += fonts(v, path)
    return out


def colours(e, skip=("sample",)):
    out = []
    if isinstance(e, dict):
        for key, v in e.items():
            if key not in skip:
                out += colours(v)
    elif isinstance(e, list):
        for v in e:
            out += colours(v)
    elif isinstance(e, str) and HEX.fullmatch(e):
        out.append(e.upper())
    return list(dict.fromkeys(out))


def words(e):
    """The words the built part must show (never the numbers, which are the wireframe's own samples)."""
    out = []
    if e["kind"] in TEXTS + ("button",):
        out.append(e.get("text"))
    for key in ("title", "label"):
        t = e.get(key)
        out.append(t.get("text") if isinstance(t, dict) else t if isinstance(t, str) and e["kind"] != "hidden" else None)
    for c in e.get("columns") or [] if isinstance(e.get("columns"), list) else []:
        if not re.fullmatch(r"(19|20)\d\d", c.get("heading") or ""):      # a year heading is a value
            out.append(c.get("heading"))
    if e["kind"] == "chips":
        out += [e.get("lead")] + [str(x).split(":")[0] for x in e.get("items") or []]
    return [t for t in dict.fromkeys(out) if t and t.strip()]


def raw_names(e, vs):
    """Field or measure names shown as they are in the model instead of the wireframe's words."""
    said = {re.sub(r"\W+", "", w).lower() for w in words(e)}
    out = []
    for v in vs:
        if v["type"] not in ("tableEx", "pivotTable") and not (e["kind"] == "chart" and "xisTitle" in v["text"] and 'showAxisTitle": {"expr": {"Literal": {"Value": "true' in v["text"]):
            continue
        for role, shown, raw in v["names"]:
            if not shown and re.sub(r"\W+", "", raw or "").lower() not in said:
                out.append(raw)
            elif shown and (re.search(r"\w_\w|\[|\]", shown) or re.search(r"[a-z][A-Z]", shown)) and re.sub(r"\W+", "", shown).lower() not in said:
                out.append(shown)
    return out


# ---------------------------------------------------------------- the pictures
LOOK_JS = r"""<!DOCTYPE html><html><body><script>
const Q = __ASK__;
function img(u) { return new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(u); i.src = u; }); }
function data(i, w, h, c) { const v = document.createElement('canvas'); v.width = w; v.height = h;
  const x = v.getContext('2d', {willReadFrequently: true}); x.imageSmoothingQuality = 'high';
  if (c) x.drawImage(i, c[0], c[1], c[2], c[3], 0, 0, w, h); else x.drawImage(i, 0, 0, w, h);
  return x.getImageData(0, 0, w, h); }
const far = (d, p, r, g, b) => Math.max(Math.abs(d[p] - r), Math.abs(d[p + 1] - g), Math.abs(d[p + 2] - b));
const med = a => a.sort((p, q) => p - q)[a.length >> 1];
// the page inside a picture of Desktop's visible canvas: what the grey around it leaves, checked against the page's shape
function findPage(d, W, H, want) { for (const tol of [10, 6, 4, 2]) { const c = findAt(d, W, H, want, tol); if (c) return c; } return null; }
function findAt(d, W, H, want, tol) {
  const at = (x, y) => (y * W + x) * 4, out = d.data, m = at(3, H >> 1), o = [out[m], out[m + 1], out[m + 2]];
  const isO = (x, y) => far(out, at(x, y), o[0], o[1], o[2]) <= tol;
  const L = [], R = [], T = [], B = [];
  for (let s = 1; s < 24; s++) { const y = Math.round(H * s / 24); let x = 0; while (x < W && isO(x, y)) x++;
    if (x < W * 0.9) { let e = x + 40, run = 0; for (; e < W && run < 5; e++) run = isO(e, y) ? run + 1 : 0; if (run >= 5) { L.push(x); R.push(e - 5); } } }
  if (L.length > 8) { const l = med(L), r = med(R);
    for (let s = 1; s < 24; s++) { const x = Math.round(l + (r - l) * s / 24); let y = 0; while (y < H && isO(x, y)) y++; let e = H - 1; while (e > y && isO(x, e)) e--; T.push(y); B.push(e + 1); }
    const t = med(T), b = med(B), w = r - l, h = b - t;
    if (Math.abs(w / h - want) / want <= 0.03) { const ww = h * want; return [l + (w - ww) / 2, t, ww, h]; } }
  return null; }
(async () => { const out = {}; try {
  const ref = await img('/ref.png'), shot = Q.shot ? await img('/shot.png') : null;
  const W = 1920, H = Math.round(1920 * Q.height / Q.width), r = data(ref, W, H); let crop = null, s = null;
  out.size = [W, H]; out.shot = shot ? [shot.naturalWidth, shot.naturalHeight] : null;
  if (shot) { const a = shot.naturalWidth / shot.naturalHeight, want = Q.width / Q.height;
    if (Q.canvas) { crop = findPage(data(shot, shot.naturalWidth, shot.naturalHeight), shot.naturalWidth, shot.naturalHeight, want); out.crop = crop; }
    if (!Q.canvas || crop) s = data(shot, W, H, crop); else out.lost = true; }
  const bins = (im, b) => { const x0 = Math.max(0, Math.round(b[0])), y0 = Math.max(0, Math.round(b[1])), x1 = Math.min(W, Math.round(b[0] + b[2])), y1 = Math.min(H, Math.round(b[1] + b[3]));
    const n = new Map(), d = im.data; for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const p = (y * W + x) * 4, k = (d[p] >> 4) << 8 | (d[p + 1] >> 4) << 4 | d[p + 2] >> 4; n.set(k, (n.get(k) || 0) + 1); }
    let top = 0, best = 0; for (const [k, c] of n) if (c > best) { best = c; top = k; } const bg = [(top >> 8) * 16 + 8, (top >> 4 & 15) * 16 + 8, (top & 15) * 16 + 8];
    let ink = 0, all = 0; for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { all++; if (far(d, (y * W + x) * 4, bg[0], bg[1], bg[2]) > 40) ink++; }
    return {ink: all ? ink / all : 0, n: ink, box: [x0, y0, x1, y1]}; };
  const count = (im, b, cs) => cs.map(c => { const R = parseInt(c.slice(1, 3), 16), G = parseInt(c.slice(3, 5), 16), B = parseInt(c.slice(5, 7), 16), d = im.data; let n = 0;
    for (let y = b[1]; y < b[3]; y++) for (let x = b[0]; x < b[2]; x++) if (far(d, (y * W + x) * 4, R, G, B) <= Q.near) n++; return n; });
  const bar = (im, b) => { const d = im.data, grey = (x, y) => { const p = (y * W + x) * 4, a = d[p], g = d[p + 1], c = d[p + 2]; return Math.abs(a - g) < 8 && Math.abs(g - c) < 8 && a > 130 && a < 205; };
    let v = 0, h = 0; const solid = (x, y, dx, dy) => grey(x, y) && grey(x + dx, y + dy) && grey(x + 2 * dx, y + 2 * dy);
    for (let x = Math.max(b[0], b[2] - 16); x < b[2] - 3; x++) { let run = 0; for (let y = b[1]; y < b[3]; y++) { run = solid(x, y, 1, 0) ? run + 1 : 0; v = Math.max(v, run); } }
    for (let y = Math.max(b[1], b[3] - 16); y < b[3] - 3; y++) { let run = 0; for (let x = b[0]; x < b[2]; x++) { run = solid(x, y, 0, 1) ? run + 1 : 0; h = Math.max(h, run); } }
    return [v, h]; };
  out.parts = {};
  for (const q of Q.parts) { const a = bins(r, q.ref), o = {refInk: a.ink, refN: a.n, refColours: count(r, a.box, q.colours), refBar: bar(r, a.box)};
    if (s) { const b = bins(s, q.built); o.ink = b.ink; o.n = b.n; o.colours = count(s, b.box, q.colours); o.bar = bar(s, b.box); } out.parts[q.key] = o; }
  } catch (e) { out.error = String(e); }
  fetch('/dump', {method: 'POST', body: JSON.stringify(out)}); })();
</script></body></html>"""


def look(ref, shot, page, parts, canvas=False):
    """What the two pictures hold per part, measured in the browser. `canvas`: the shot is Desktop's visible canvas, not
    the exact page: the page is found in it first. Raises RuntimeError."""
    q = {"shot": bool(shot), "width": page["width"], "height": page["height"], "parts": parts, "near": 30, "canvas": canvas}
    pages = {"/ref.png": pathlib.Path(ref).read_bytes()}
    if shot:
        pages["/shot.png"] = pathlib.Path(shot).read_bytes()
    got = json.loads(edge().ask(LOOK_JS.replace("__ASK__", json.dumps(q)), 800, 600, pages=pages, offline=True))
    if got.get("error"):
        raise RuntimeError(got["error"])
    return got


# ---------------------------------------------------------------- the comparison
def compare(spec, layout, report, ref=None, shot=None, canvas=False):
    """{"percent", "parts": [...], "extra": [...], "pictures": True or why not, "differences": [...], ...}."""
    lw = (layout.get("wireframe") or {}) if isinstance(layout.get("wireframe"), dict) else {}
    pages = layout.get("pages") or {}
    pkey = lw.get("page") or next((v.get("page") for v in layout.get("visuals") or [] if v.get("wire")), None) or next(iter(pages), None)
    have, page = built(report, (pages.get(pkey) or {}).get("displayName"))
    if page is None:
        have, page = built(report)
    k = 1920 / spec["page"]["width"]
    link, extra = match(spec, layout, have, k)
    per_page = {v["id"]: v for v in layout.get("visuals") or []}
    ask, part = [], {}
    for e in spec["elements"]:
        ids = link.get(e["key"]) or []
        box = [round(x * k, 1) for x in (e["x"], e["y"], e["w"], e["h"])]
        part[e["key"]] = {"key": e["key"], "kind": e["kind"], "name": name_of(e), "ids": ids, "want": box, "checks": {}, "why": {}, "limit": "apply" if e.get("does") == "apply" else e["kind"]}
        if ids:
            b = union([have[i]["box"] for i in ids])
            part[e["key"]]["built"] = b
            part[e["key"]]["pts"] = sorted({x for i in ids for x in have[i]["pts"]})
            if not e.get("state") and e["kind"] != "hidden":
                ask.append({"key": e["key"], "ref": box, "built": b, "colours": colours(e)})
    seen, why = None, None
    if not ref or not pathlib.Path(ref).is_file():
        why = "there is no picture of the wireframe (no browser could draw it)"
    elif not shot or not pathlib.Path(shot).is_file():
        why = "there is no picture of the report"
    else:
        try:
            seen = look(ref, shot, {"width": spec["page"]["width"], "height": page["height"] / k}, ask, canvas)
        except (RuntimeError, OSError, ValueError, SystemExit) as e:
            why = f"the pictures couldn't be read ({str(e)[:120]})"
        else:
            if seen.get("lost"):
                seen, why = None, "the page couldn't be found in Desktop's picture of its window"
    for e in spec["elements"]:
        p = part[e["key"]]
        if not p["ids"]:
            p["score"], p["why"]["missing"] = 0.0, "not in the report"
            continue
        _checks(e, p, [have[i] for i in p["ids"]], k, (seen or {}).get("parts", {}).get(e["key"]))
        w = {c: CHECKS[c] for c in p["checks"]}
        p["score"] = round(sum(p["checks"][c] * w[c] for c in w) / max(sum(w.values()), 1), 3)
    total = sum(WEIGHT.get(p["kind"], 1) for p in part.values()) + len(extra)
    pct = 100 * sum(WEIGHT.get(p["kind"], 1) * p["score"] for p in part.values()) / max(total, 1)
    out = {"percent": int(pct * 10) / 10, "parts": list(part.values()), "page": {x: page[x] for x in ("width", "height", "displayName")},
           "extra": [{"id": i, "type": have[i]["type"], "box": have[i]["box"], "name": (per_page.get(i) or {}).get("name") or have[i]["folder"]} for i in extra],
           "pictures": True if seen else why, "crop": (seen or {}).get("crop"), "canvas": canvas, "scale": k}
    out["differences"] = differences(out)
    return out


def name_of(e):
    for t in (e.get("text"), e.get("title"), e.get("label"), e.get("lead")):
        t = t.get("text") if isinstance(t, dict) else t
        if t:
            return t
    if e["kind"] == "range":
        return next((c for c in e.get("captions") or [] if len(str(c)) > 3), "range slider")
    return {"pills": "the buttons " + ", ".join(map(str, (e.get("items") or [])[:3])), "panel": "card"}.get(e["kind"], e["kind"])


def _checks(e, p, vs, k, seen):
    c, why, want, b = p["checks"], p["why"], p["want"], p["built"]
    # place
    off = {"left": b[0] - want[0], "top": b[1] - want[1], "width": b[2] - want[2], "height": b[3] - want[3]}
    if e["kind"] in TEXTS + ("chips",) and off["width"] > 0:
        off["width"] = 0
    if e["kind"] in TEXTS and 0 < off["height"] <= NEAR:    # the empty room a Power BI text box keeps under its words
        off["height"] = 0
    worst = max(off, key=lambda x: abs(off[x]))
    c["place"] = 1.0 if abs(off[worst]) <= TOLERANCE else 0.5 if abs(off[worst]) <= NEAR else 0.0
    if c["place"] < 1:
        why["place"] = ", ".join(f"{x} {'+' if o > 0 else ''}{o:.0f} px" for x, o in off.items() if abs(o) > TOLERANCE)
    # kind
    ok = any(v["type"] in kinds_of(e) for v in vs)
    if ok and SLICER_MODE.get(e["kind"]) and not any(v["mode"] == SLICER_MODE[e["kind"]] for v in vs):
        ok = False
    if e["kind"] == "hidden" or e.get("state"):
        if not all(v["hidden"] for v in vs):
            ok, why["kind"] = False, "hidden in the wireframe, but shows when the report opens"
    elif all(v["hidden"] for v in vs):
        ok, why["kind"] = False, "shown in the wireframe, hidden in the report"
    c["kind"] = 1.0 if ok else 0.0
    if not ok and "kind" not in why:
        why["kind"] = f"a {e.get('chart') or e['kind']} in the wireframe, {', '.join(sorted({str(v['type']) for v in vs}))} in the report"
    # words
    text = "\n".join(v["text"].replace("&amp;", "&").replace("%25", "%") for v in vs)
    need = words(e)
    gone = [w for w in need if w not in text and w.replace("'", "''") not in text and H.escape(w) not in text]
    raw = raw_names(e, vs)
    if need or raw:
        c["words"] = 0.0 if raw else 1 - len(gone) / len(need)
        if raw:
            why["words"] = "raw names shown: " + ", ".join(raw[:4])
        elif gone:
            why["words"] = "not there: " + ", ".join(gone[:4])
    # sizes
    f = fonts(e)
    if f and e["kind"] not in ("panel", "band", "shape", "image", "hidden"):
        pts = [x for v in vs for x in v["pts"]]
        bad = [(w, s * k * 0.75) for w, s in f if not any(abs(x - s * k * 0.75) <= 1.01 for x in pts)]
        c["sizes"] = 1 - len(bad) / len(f)
        if bad:
            why["sizes"] = "; ".join(f"{w} {s:.0f} pt in the wireframe" for w, s in bad[:3])
    # style: corners
    st = e.get("style") or (e.get("off") if e["kind"] == "pills" else e.get("chip") if e["kind"] == "chips" else None) or {}
    if st.get("radius"):
        r = min(st["radius"] * k, 999)
        h = want[3] / 2
        c["style"] = 1.0 if any(abs(min(x, h) - min(r, h)) <= 3 for v in vs for x in v["radius"]) else 0.0
        if not c["style"]:
            why["style"] = f"corners rounded by {r:.0f} px in the wireframe"
    # colours
    cols = colours(e)
    if cols and seen and "colours" in seen:
        n = [(x, a, z) for x, a, z in zip(cols, seen["refColours"], seen["colours"]) if a >= 30]
        lost = [x for x, a, z in n if z < 0.1 * a]
        if n:
            c["colours"] = 1 - len(lost) / len(n)
            if lost:
                why["colours"] = "not seen: " + ", ".join(lost[:4])
    elif cols:
        there = {x for v in vs for x in v["colours"]}
        lost = [x for x in cols if x not in there]
        c["colours"] = 1 - len(lost) / len(cols)
        if lost:
            why["colours"] = "not in the file: " + ", ".join(lost[:4])
    # filled, whole: only a picture can tell
    if seen and "ink" in seen:
        if e["kind"] not in ("panel", "band", "shape") and seen["refInk"] > 0.003:
            c["filled"] = 1.0 if seen["n"] >= 0.3 * seen["refN"] else 0.0
            if not c["filled"]:
                why["filled"] = "draws nothing, or nearly nothing"
        if e["kind"] in ("table", "matrix", "chart", "kpi", "dropdown", "pills", "chips"):
            bars = [x for x, (a, z, side) in {"right": (seen["refBar"][0], seen["bar"][0], b[3]), "bottom": (seen["refBar"][1], seen["bar"][1], b[2])}.items()
                    if z >= max(40, 0.25 * side) and a < 40]
            c["whole"] = 0.0 if bars else 1.0
            if bars:
                why["whole"] = "a scroll bar at the " + " and the ".join(bars) + ": part of it is cut off"


def differences(res):
    """[{"key", "ids", "name", "check", "what", "reason", "cost"}], the costliest first. `reason` only for a known limit."""
    out = []
    total = sum(WEIGHT.get(p["kind"], 1) for p in res["parts"]) + len(res["extra"])
    for p in res["parts"]:
        w = WEIGHT.get(p["kind"], 1)
        if not p["ids"]:
            out.append({"key": p["key"], "ids": [], "name": p["name"], "kind": p["kind"], "check": "missing", "what": "not in the report", "reason": None, "cost": 100 * w / total})
            continue
        all_ = sum(CHECKS[c] for c in p["checks"])
        for c, v in p["checks"].items():
            if v < 1:
                out.append({"key": p["key"], "ids": p["ids"], "name": p["name"], "kind": p["kind"], "check": c, "what": p["why"].get(c, ""),
                            "reason": LIMITS.get((p["limit"], c)), "cost": 100 * w * CHECKS[c] * (1 - v) / all_ / total})
    for x in res["extra"]:
        out.append({"key": None, "ids": [x["id"]], "name": x["name"], "kind": x["type"], "check": "extra", "what": "in the report, not in the wireframe", "reason": None,
                    "cost": 100 / total})
    for d in out:
        d["cost"] = round(d["cost"], 2)
    return sorted(out, key=lambda d: -d["cost"])


def line(d):
    """One difference in plain words."""
    words_ = {"place": "place or size", "kind": "kind of visual", "words": "words", "sizes": "text size", "style": "shape", "colours": "colours",
              "filled": "empty", "whole": "cut off", "missing": "missing", "extra": "extra"}
    return f"{d['name']} ({', '.join(d['ids']) or d['kind']}): {words_[d['check']]}: {d['what']}"


# ---------------------------------------------------------------- side by side
def side_by_side(res, ref, shot, out, note=""):
    """wireframe | build in one picture, every difference marked with its number (the list beneath). In the project only."""
    k, show = res["scale"], 0.5
    W, HH = 960, round(max(res["page"]["height"], 10) * show)
    diff = [d for d in res["differences"] if d["cost"] > 0]
    by = {p["key"]: p for p in res["parts"]}
    nums, rows = {}, []
    for d in diff:
        key = d["key"] or d["ids"][0]
        n = nums.setdefault(key, len(nums) + 1)
        rows.append(f"<li><b>{n}</b> {H.escape(line(d))}" + (f" <i>({H.escape(d['reason'])})</i>" if d["reason"] else "") + "</li>")

    def marks(which):
        o = []
        for key, n in nums.items():
            p = by.get(key)
            box = (p["want"] if which == "ref" else p.get("built")) if p else next((x["box"] for x in res["extra"] if x["id"] == key and which != "ref"), None)
            if box:
                o.append(f"<div class='m' style='left:{box[0] * show:.0f}px;top:{box[1] * show:.0f}px;width:{box[2] * show:.0f}px;height:{box[3] * show:.0f}px'><b>{n}</b></div>")
        return "".join(o)
    uri = lambda f: "data:image/png;base64," + base64.b64encode(pathlib.Path(f).read_bytes()).decode("ascii")      # noqa: E731
    left = f"<img src='{uri(ref)}' style='width:{W}px'>" if ref and pathlib.Path(ref).is_file() else "<p>No picture of the wireframe.</p>"
    if shot and pathlib.Path(shot).is_file():
        if res.get("crop"):
            x, y, w, h = res["crop"]
            z = W / w
            right = f"<img src='{uri(shot)}' style='position:absolute;transform-origin:0 0;transform:scale({z:.5f});left:{-x * z:.1f}px;top:{-y * z:.1f}px'>"
        else:
            right = f"<img src='{uri(shot)}' style='width:{W}px'>"
    else:
        right = "<p style='padding:20px'>No picture of the report.</p>"
    page = ("<!DOCTYPE html><meta charset='utf-8'><style>body{margin:0;padding:16px;background:#fff;font:14px 'Segoe UI',sans-serif;color:#1d2733}"
            ".s{position:relative;overflow:hidden;border:1px solid #999}.m{position:absolute;box-sizing:border-box;border:2px solid #d4145a}"
            ".m b{position:absolute;left:-2px;top:-2px;background:#d4145a;color:#fff;font-size:12px;padding:0 4px}table{border-spacing:16px 0}"
            "ol{columns:2;list-style:none;padding:0 16px}li{margin:2px 0}</style>"
            f"<h2 style='margin:0 16px 8px'>Wireframe and build: {res['percent']:g}% the same{H.escape(note)}</h2><table><tr><td>Wireframe<div class='s' style='width:{W}px;height:{HH}px'>{left}{marks('ref')}</div>"
            f"<td>Build<div class='s' style='width:{W}px;height:{HH}px'>{right}{marks('built')}</div></table><ol>{''.join(rows) or '<li>No differences found.</li>'}</ol>")
    edge().picture(page, out, 2016, HH + 110 + 22 * (len(rows) // 2 + 3), offline=True)
    return pathlib.Path(out)
