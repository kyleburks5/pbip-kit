"""v1.13.23 (A5): house rules that override the wireframe and the agent.

The rules the kit knows are in design/rules/house-rules.json, all off in the core. A layer turns one on in its
layer.json (`policy.houseRules: {"no-side-nav": true}`); a project can too (design/specs/project.json `houseRules`),
and can only add: a rule the layer turned on stays on. Every build applies the rules in force to the layout it builds,
whoever wrote it, and its summary names each rule and what it removed.

"no-side-nav": no left or right navigation rail, side bar or decorative side strip; the content uses the full width.
From a wireframe the bar is taken away before the page is measured, so the page's own layout closes the room; in a
layout written by hand the bar's visuals are left out, its filters move to a row at the top and the rest is stretched.
"""
import copy, json, pathlib

KIT = pathlib.Path(__file__).resolve().parents[3]
FILE = pathlib.Path("design") / "rules" / "house-rules.json"
PICKERS = ("slicer", "advancedSlicerVisual", "listSlicer", "textSlicer")
NAV = ("actionButton", "pageNavigator", "bookmarkNavigator", "textbox", "shape", "basicShape", "image")
MARGIN, GAP = 32, 24


def known():
    """{id: {"name", "says"}}: the rules in the core's file."""
    try:
        d = json.loads((KIT / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {r["id"]: r for r in d.get("rules") or []}


def on(root="."):
    """The rules in force: the core's own, the active layer's, the project's."""
    from . import layers as LY
    rules = known()
    want = {k: bool(r.get("on")) for k, r in rules.items()}
    for src in (LY.policy("houseRules") or {}, _project(root)):
        for k, v in src.items():
            if k in rules and v:
                want[k] = True
    return {k for k, v in want.items() if v}


def _project(root):
    try:
        d = json.loads((pathlib.Path(root) / "design" / "specs" / "project.json").read_text(encoding="utf-8"))
        return d.get("houseRules") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def record(layout, rule_on, removed):
    """What the wireframe reading already took away, kept in layout.json so every later build still says it."""
    if rule_on:
        layout.setdefault("houseRules", {})["no-side-nav"] = [
            f"the wireframe's {r['side']} side bar ({r['width']} px wide" + (f": {', '.join(r['items'])}" if r.get("items") else "") + ")"
            for r in removed or []]


def width_of(layout, page):
    return ((layout.get("pages") or {}).get(page) or {}).get("width") or ((layout.get("grid") or {}).get("canvas") or [1920])[0]


def _box(v):
    return all(isinstance(v.get(k), (int, float)) for k in ("x", "y", "w", "h"))


def side_bars(layout, page):
    """[(the bar's shape, side)]: a tall, narrow shape on the page's left or right edge."""
    W = width_of(layout, page)
    H = ((layout.get("pages") or {}).get(page) or {}).get("height") or 1080
    out = []
    for v in layout.get("visuals") or []:
        if v.get("page") != page or v.get("type") not in ("shape", "basicShape") or not _box(v) or v.get("hidden"):
            continue
        tall = v["h"] >= min(H * 0.6, 640) and v["w"] <= W * 0.24
        if tall and (v["x"] <= 12 or v["x"] + v["w"] >= W - 12):
            out.append((v, "left" if v["x"] <= 12 else "right"))
    for v in layout.get("visuals") or []:                # a page list down the side with no shape behind it
        if v.get("page") == page and v.get("type") in ("pageNavigator", "bookmarkNavigator") and _box(v) and v["h"] > v["w"] * 1.5 and \
                (v["x"] <= 48 or v["x"] + v["w"] >= W - 48) and not any(_in(v, b) for b, _ in out):
            out.append((v, "left" if v["x"] <= 48 else "right"))
    return out


def _in(v, b, tol=4):
    return v is not b and _box(v) and b["x"] - tol <= v["x"] and v["x"] + v["w"] <= b["x"] + b["w"] + tol and \
        b["y"] - tol <= v["y"] and v["y"] + v["h"] <= b["y"] + b["h"] + tol


def no_side_nav(layout):
    """(layout, what was removed): the side bars of every page left out, their filters in a row, the rest stretched."""
    said = []
    for page in list((layout.get("pages") or {})):
        bars = side_bars(layout, page)
        if not bars:
            continue
        W = width_of(layout, page)
        vis = [v for v in layout["visuals"] if v.get("page") == page]
        gone, pickers, lo, hi = set(), [], 0, W
        for b, side in bars:
            kids = [v for v in vis if _in(v, b)]
            mine = [v for v in kids if v.get("type") in NAV or v.get("type") == "group"]
            pickers += [v for v in kids if v.get("type") in PICKERS]
            kept = [v for v in kids if v not in mine and v not in pickers]
            if kept:                                     # a number or a chart sits in it: that part isn't navigation
                said.append(f"{page}: the {side} bar holds {len(kept)} visual(s) that aren't navigation ({', '.join(v['id'] for v in kept)}): "
                            "the bar is gone, they stay")
            gone |= {b["id"]} | {v["id"] for v in mine}
            lo, hi = (max(lo, b["x"] + b["w"]), hi) if side == "left" else (lo, min(hi, b["x"]))
            said.append(f"{page}: the {side} side bar ({round(b['w'])} px wide)" + (f" with {len(mine)} item(s)" if mine else "")
                        + (f"; its {len(pickers)} filter(s) are in a row at the top" if pickers else ""))
        rest = [v for v in vis if v["id"] not in gone and v not in pickers and _box(v)]
        k = (W - 2 * MARGIN) / max((hi - lo) - 2 * MARGIN, 1)
        for v in rest:
            if v["x"] + v["w"] <= lo or v["x"] >= hi or v["w"] >= W * 0.97:
                continue
            x0 = v["x"]
            v["x"] = round(MARGIN + (x0 - lo - MARGIN) * k)
            v["w"] = round(v["w"] * k)
            v["snap"] = False
        if pickers:
            top = min([v["y"] for v in rest if v.get("type") not in ("shape", "basicShape", "textbox") or v["y"] > 64] or [104])
            n = min(len(pickers), 6)
            w = round((W - 2 * MARGIN - (n - 1) * GAP) / n)
            rows = -(-len(pickers) // n)
            down = rows * (76 + 16) + 8
            for v in rest:
                if v["y"] >= top:
                    v["y"] += down
            for i, v in enumerate(sorted(pickers, key=lambda v: (v["y"], v["x"]))):
                if v.get("type") == "slicer":
                    v["slicerMode"] = v.get("slicerMode") or "dropdown"
                v.update({"x": MARGIN + (i % n) * (w + GAP), "y": top + (i // n) * 92, "w": w, "h": 76, "snap": False})
            sp = layout["pages"][page]
            sp["height"] = max(sp.get("height") or 1080, max(v["y"] + v["h"] for v in rest + pickers) + MARGIN)
        layout["visuals"] = [v for v in layout["visuals"] if v["id"] not in gone]
        drop(layout, gone)
    return layout, said


def drop(layout, gone):
    """Every reference to the visuals left out, gone too (interactions, bookmarks, groups)."""
    for sp in (layout.get("pages") or {}).values():
        if sp.get("interactions"):
            keep = []
            for it in sp["interactions"]:
                ts = it.get("targets", it.get("target"))
                ts = ts if ts == "*" else [t for t in (ts if isinstance(ts, list) else [ts]) if t not in gone]
                if it.get("source") not in gone and ts:
                    keep.append({**{k: x for k, x in it.items() if k != "target"}, "targets": ts})
            sp["interactions"] = keep
        for b in sp.get("bookmarks") or []:
            for k in ("show", "hide", "targets", "spotlight"):
                if isinstance(b.get(k), list):
                    b[k] = [x for x in b[k] if x not in gone]
            for k in ("select", "sort"):
                if isinstance(b.get(k), dict):
                    b[k] = {i: x for i, x in b[k].items() if i not in gone}
    for v in layout.get("visuals") or []:
        if isinstance(v.get("members"), list):
            v["members"] = [m for m in v["members"] if m not in gone]
    layout["visuals"] = [v for v in layout["visuals"] if v.get("type") != "group" or v.get("members")]


def apply(layout, root="."):
    """(the layout as built, the lines for the summary). The layout given is never changed."""
    rules, names = on(root), known()
    if not rules:
        return layout, []
    lay, out = copy.deepcopy(layout), []
    for r in sorted(rules):
        said = list((layout.get("houseRules") or {}).get(r) or [])
        if r == "no-side-nav":
            lay, more = no_side_nav(lay)
            said += more
        out.append(f"House rule '{names[r]['name']}': " + ("removed " + "; ".join(said) if said else "nothing to remove") + ".")
    return lay, out
