"""v1.13.23 (A2 to A8): a wireframe's spec (wireread.py) -> layout.json, at 1920 wide, with the wireframe's own places,
colours, fonts, spacing, corners and words.

    pbik wireframe layout Reference/mockup.html        design/specs/layout.json, with every part of the wireframe

Places are the wireframe's own (`snap: false`), not the kit's grid. Colours go into layout.json's own `tokens.colors`
by name (wf_0F766E), so no colour is typed into a visual. Every heading, label and title is the wireframe's words; a
field's own name is never shown.

Fields: a heading is bound to a field only when the model has one column or measure of exactly that name (case, spaces
and punctuation aside; a heading inside a named card also as "<card> <heading>"), or when design/specs/
wireframe-fields.json says so: {"fields": {"Plan Type": "Plan[Plan Type]", "Renewal rate > Change": "[...]"}}.
Anything else is listed in layout.json `needs` and said; it is never guessed.
"""
import json, math, pathlib, re, sys

from . import wirecards as WC
from . import wireread as WR
from .wiretree import far, rgba

WIDE = 1920
SAFE_FONTS = {"segoe ui", "arial", "calibri", "verdana", "tahoma", "trebuchet ms", "georgia", "times new roman", "cambria",
              "candara", "consolas", "constantia", "corbel", "courier new", "lucida sans unicode", "din", "segoe ui light",
              "segoe ui semibold", "segoe ui bold"}
DROPDOWN_MIN_H = 76                     # A7: a label line and the box, whatever the wireframe drew
RANGE_MIN_H = 108
PT = 0.75
FIELDS_FILE = "wireframe-fields.json"
CHART_TYPE = {"column": "clusteredColumnChart", "bar": "clusteredBarChart", "line": "lineChart", "area": "areaChart",
              "donut": "donutChart", "pie": "pieChart", "scatter": "scatterChart", "combo": "lineClusteredColumnComboChart"}
YEAR = re.compile(r"(19|20)\d\d")


def norm(t):
    return re.sub(r"[^a-z0-9]+", "", str(t or "").lower())


def slug(text, most=36):
    """A safe internal name from any title (A8): letters, digits and dashes, never empty, cut at a word."""
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    if len(s) > most:
        s = s[:most + 1].rsplit("-", 1)[0][:most].strip("-")
    return s or "part"


def safe_names(layout):
    """A8: every visual gets a name the report folder can hold, whatever layout.json said; its old name becomes the
    title it shows in the Selection pane's place (`label`). Returns the IDs changed.

    Kept as written: letters a to z, digits, `-` and `_`, up to 50 characters with the ID. Anything else (spaces, accents,
    quotes, `/ \\ : * ? " < > |`, dots, line breaks and other control characters) is made safe by `slug`, so no name can
    reach outside its folder. An ID is never repaired: one that isn't P<page>-V<nn> stops the build."""
    done = []
    for v in layout.get("visuals") or []:
        if not isinstance(v, dict) or not v.get("id"):
            continue
        n = v.get("name")
        room = 50 - len(str(v["id"])) - 1
        if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", n) or len(n) > room:
            if n:
                v.setdefault("label", re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(n)).strip())
            v["name"] = slug(n or v.get("type") or "part", min(36, room))
            done.append(v["id"])
    return done


# ---------------------------------------------------------------- fields
class Fields:
    """Headings -> fields: the project's own map first, then one exact name in the model. Never a guess."""

    def __init__(self, contract=None, given=None):
        self.given = {self.key(k): v for k, v in ((given or {}).get("fields") or given or {}).items()}
        self.cols, self.meas, self.text = {}, {}, set()
        for t, tb in ((contract or {}).get("tables") or {}).items():
            for c, cd in (tb.get("columns") or {}).items():
                self.cols.setdefault(norm(c), []).append(f"{t}[{c}]")
            for m in tb.get("measures") or {}:
                self.meas.setdefault(norm(m), []).append(f"[{m}]")
        self.formats = {m: (md or {}).get("formatString") or "" for tb in ((contract or {}).get("tables") or {}).values()
                        for m, md in (tb.get("measures") or {}).items() if isinstance(md, dict)}
        self.needs = []

    @staticmethod
    def key(k):
        return " > ".join(norm(p) for p in str(k).split(">"))

    def find(self, heading, scope=None, want=None):
        """The field for a heading, or None. `want`: "column" or "measure" when only that makes sense."""
        names = [f"{scope} > {heading}"] if scope else []
        for k in names + [heading]:
            if self.key(k) in self.given:
                return self.given[self.key(k)]
        for n in ([norm(f"{scope} {heading}")] if scope else []) + [norm(heading)]:
            ms, cs = self.meas.get(n) or [], self.cols.get(n) or []
            got = cs if want == "column" else ms if want == "measure" else ms or cs
            if len(got) == 1:
                return got[0]
        return None

    def need(self, heading, scope=None, want=None, what="field", **kw):
        f = self.find(heading, scope, want)
        if f is None:
            line = f"{what}: " + (f"{scope} > {heading}" if scope else str(heading))
            if line not in self.needs:
                self.needs.append(line)
        return f


def contract_of(root, source=None):
    """The names the project knows: its contract, else the model beside the report."""
    from . import synth as S
    c = S.read_json(S.specs(root) / "contract.json")
    if c is None and source:
        c = S.build_contract(str(source), str(root))
    if c is None:
        for m in sorted(pathlib.Path(root).glob("*.SemanticModel")):
            try:
                c = S.build_contract(str(m), str(root))
                break
            except (S.ContractError, OSError, ValueError):
                continue
    return c


# ---------------------------------------------------------------- the layout
class Maker:
    def __init__(self, spec, fields, page="P1", name=None):
        self.k = WIDE / spec["page"]["width"]
        self.spec, self.f, self.page = spec, fields, page
        self.colors, self.fonts, self.visuals, self.notes = {}, {}, [], []
        self.by = {e["key"]: e for e in spec["elements"]}
        self.ids = {}                                  # wireframe key -> the visual IDs made from it
        self.title = name

    # -- small helpers
    def px(self, v):
        return round(v * self.k, 1)

    def pt(self, size):
        return round(max(size * self.k * PT, 1) * 4) / 4

    def colour(self, hexv):
        if not hexv:
            return None
        n = "wf_" + hexv.lstrip("#").upper()
        self.colors[n] = "#" + hexv.lstrip("#").upper()
        return n

    def family(self, fam):
        if (fam or "").lower() in SAFE_FONTS:
            return fam
        if fam and fam.lower() not in ("system-ui", "-apple-system", "blinkmacsystemfont", "sans-serif", "ui-sans-serif"):
            line = f"The font {fam} isn't one Power BI has: Segoe UI is used."
            if line not in self.notes:
                self.notes.append(line)
        return "Segoe UI"

    def font(self, f):
        """The font as a name in the layout's own tokens (`font.<name>`), so no font is written into a visual."""
        fam, w = self.family(f.get("family")), f.get("weight", 400)
        if fam.lower() == "segoe ui":
            fam += " Bold" if w >= 700 else " Semibold" if w >= 600 else " Light" if w < 400 else ""
        name = re.sub(r"[^A-Za-z0-9]", "", fam)
        name = name[:1].lower() + name[1:]
        self.fonts[name] = fam
        return "font." + name

    def add(self, e, typ, name, box=None, z=2, **more):
        vid = f"{self.page}-V{len(self.visuals) + 1:02d}"
        x, y, w, h = (self.px(v) for v in (box or (e["x"], e["y"], e["w"], e["h"])))
        v = {"id": vid, "name": slug(name), "page": self.page, "type": typ, "x": round(x), "y": round(y), "w": max(round(w), 1), "h": max(round(h), 1),
             "z": z + (20 if e.get("state") or e["kind"] == "hidden" else 0), "snap": False, "wire": e["key"], **more}
        v.setdefault("build", {"method": "native", "step": 1, "reason": "the wireframe's part, with native settings"})
        if e.get("state") or e["kind"] == "hidden":
            v["hidden"] = True
        self.visuals.append(v)
        self.ids.setdefault(e["key"], []).append(vid)
        return v

    def title_of(self, t, sub=False):
        return {"text": t["text"], "size": self.pt(t["font"]["size"]), "color": self.colour(t["font"]["color"]),
                "font": self.font(t["font"])}

    def scope(self, e):
        """The name of the card a part sits in: its number card's label, else its heading."""
        mates = [x for x in self.spec["elements"] if x.get("in") == e.get("in") and x is not e and e.get("in")]
        for x in mates:
            if x["kind"] == "kpi" and x.get("label"):
                return x["label"]["text"]
        for x in mates:
            if x["kind"] == "heading":
                return x["text"]
        for x in mates:
            if x.get("title"):
                return x["title"]["text"]
        return None

    # -- each kind
    def make(self):
        for e in self.spec["elements"]:
            getattr(self, "do_" + e["kind"], self.do_other)(e)
        self.wire_buttons()
        return self.layout()

    def do_title(self, e, role="textbox"):
        f = e["font"]
        al = {"align": e["align"]} if e.get("align") in ("center", "right") else {}
        self.add(e, "textbox", e["text"], (e["x"], e["y"], min(e["w"] * 1.12 + 24, self.spec["page"]["width"] - e["x"]), e["h"]), z=3,
                 text=[{"runs": [{"text": e["text"], "size": self.pt(f["size"]), "color": self.colour(f["color"]), "font": self.font(f)}], **al}],
                 container="off")

    do_subtitle = do_heading = do_text = do_title

    def shape(self, e, name, box, fill, outline=None, width=1, radius=0, z=1, **more):
        return self.add(e, "shape", name, box, z=z, decorative=True, container={"off": True, "keepLayerOrder": True},
                        style={"fill": self.colour(fill), "outline": self.colour(outline), "outlineWidth": width, "radius": self.px(radius)}, **more)

    def do_panel(self, e):
        st = e.get("style") or {}
        fill = st.get("fill") or self.spec["page"]["background"]
        b = st.get("border") or {}
        a, box = e.get("accent"), (e["x"], e["y"], e["w"], e["h"])
        z = 1 + sum(1 for x in self.spec["elements"] if x is not e and x["kind"] in ("panel", "band") and WR.inside(e, x) and x["w"] * x["h"] > e["w"] * e["h"])
        if a:                                            # the coloured edge: a tile behind, the card moved off its edge
            self.shape(e, "accent " + (self.card_name(e) or a["side"]), box, a["color"], radius=st.get("radius", 0), z=z)
            s = a["size"]
            box = {"top": (box[0], box[1] + s, box[2], box[3] - s), "bottom": (box[0], box[1], box[2], box[3] - s),
                   "left": (box[0] + s, box[1], box[2] - s, box[3]), "right": (box[0], box[1], box[2] - s, box[3])}[a["side"]]
        v = self.shape(e, "card " + (self.card_name(e) or "panel"), box, fill, b.get("color"), b.get("width", 1) if b else 0, st.get("radius", 0), z=z)
        if st.get("shadow"):
            v["container"] = {"background": False, "border": False, "shadow": True, "title": False, "keepLayerOrder": True}

    do_band = do_shape = do_panel

    def card_name(self, e):
        kids = [x for x in self.spec["elements"] if x.get("in") == e["key"]]
        for x in kids:
            t = (x.get("label") or {}).get("text") or (x.get("title") or {}).get("text") or (x["kind"] in ("heading", "title") and x["text"])
            if t:
                return t
        return None

    def do_hidden(self, e):
        st = e.get("style") or {}
        b = st.get("border") or {}
        v = self.shape(e, "panel " + e["title"], None, st.get("fill") or "#FFFFFF", b.get("color"), b.get("width", 1) if b else 0, st.get("radius", 0), z=1)
        if st.get("shadow"):
            v["container"] = {"background": False, "border": False, "shadow": True, "title": False, "keepLayerOrder": True}

    def do_rail(self, e):
        self.shape(e, "side bar", None, (e.get("style") or {}).get("fill") or "#FFFFFF", z=1, pattern="rail-panel")
        f = e.get("font") or {"family": "Segoe UI", "size": 14, "weight": 400, "color": "#333333"}
        for n, t in enumerate(e.get("items") or []):
            self.add(e, "actionButton", "go to " + t, (e["x"] + 16, e["y"] + 80 + n * 52, e["w"] - 32, 44), z=3, text=t, container="off",
                     props=self.button_look(f, {}, "left"), nav=t)

    def do_tabs(self, e):
        n = max(len(e["items"]), 1)
        cols = max(e.get("columns") or n, 1)
        w, h = e["size"]
        for i, t in enumerate(e["items"]):
            look = e.get("on") if i in (e.get("selected") or []) and e.get("on") else e["off"]
            box = (e["x"] + (i % cols) * (w + e.get("gap", 0)) if cols > 1 else e["x"], e["y"] + (i // cols) * (h + 4), w, h)
            self.add(e, "actionButton", "tab " + t, box, z=3, text=t, container="off", props=self.button_look(look["font"], look), nav=t)

    def button_look(self, f, look, align="center"):
        b = look.get("border") or {}
        p = {"text.show": True, "text.fontColor": self.colour(f["color"]), "text.fontSize": self.pt(f["size"]), "text.fontFamily": self.font(f),
             "text.horizontalAlignment": align, "fill.show": bool(look.get("fill")), "outline.show": bool(b),
             "shape.tileShape": "rectangleRoundedByPixel", "shape.rectangleRoundedCurve": {"int": round(self.px(look.get("radius", 0)))}}
        if look.get("fill"):
            p.update({"fill.fillColor": self.colour(look["fill"]), "fill.transparency": 0})
        if b:
            p.update({"outline.lineColor": self.colour(b["color"]), "outline.weight": b.get("width", 1)})
        return p

    def do_button(self, e):
        self.add(e, "actionButton", e["text"] + " button", z=4, text=e["text"], container="off",
                 props=self.button_look(e["font"], e.get("style") or {}))

    def do_kpi(self, e):
        label = (e.get("label") or {}).get("text") or "number"
        m = self.f.need(label, want="measure", what="number card")
        dl = self.f.need("Change", label, "measure", "number card") if e.get("delta") else None
        be = self.f.need("Benchmark", label, "measure", "number card") if e.get("benchmark") else None
        alt = f"{label}" + (", its change" if dl else "") + (" and its benchmark" if be else "")
        st = e.get("style") or {}
        if m and (e.get("delta") or e.get("benchmark")):
            def part(p):
                return None if not p else {"x": round(self.px(p["box"][0] - e["x"]), 1), "y": round(self.px(p["box"][1] - e["y"]), 1),
                                           "w": self.px(p["box"][2]), "h": self.px(p["box"][3]), "size": self.px(p["font"]["size"]),
                                           "weight": p["font"]["weight"], "color": self.colour(p["font"]["color"]), "text": p["text"]}
            d, vp, bp = part(e.get("delta")), part(e["value"]), part(e.get("benchmark"))
            mf = lambda x: self.f.formats.get((x or "").strip("[]"), "")     # noqa: E731
            vp["how"] = WC.how(vp["text"], mf(m))
            if bp:
                bp["how"] = WC.how(bp["text"], mf(be), mf(m))
            if d:
                d["how"] = WC.how(d["text"], mf(dl), mf(m))
                d.update({"radius": self.px(e["delta"].get("radius", 0)), **self.delta_colours()})
            self.add(e, "cardVisual", label, z=3, container={"altText": alt, "background": False, "border": False, "title": False},
                     cardStyle={"style": "delta-benchmark", "measure": m, "change": dl, "benchmark": be, "title": label,
                                "parts": {"value": vp, "label": part(e.get("label")), "delta": d, "benchmark": bp},
                                "fill": self.colour(st.get("fill")), "outline": self.colour((st.get("border") or {}).get("color")),
                                "radius": self.px(st.get("radius", 0))},
                     build={"method": "svg-measure", "step": 2, "nativeTried": "new card with reference labels",
                            "reason": "a native card can't place the change pill beside the number and the benchmark under it as the wireframe draws them"})
            return
        v, lb = e["value"]["font"], (e.get("label") or e["value"])["font"]
        self.add(e, "cardVisual", label, z=3, container={"altText": alt, "background": {"color": self.colour(st["fill"])} if st.get("fill") else False},
                 **({"bindings": {"Data": [{"field": m, "displayName": label}]}} if m else {}),
                 props={"value.fontColor": self.colour(v["color"]), "value.fontSize": self.pt(v["size"]), "value.fontFamily": self.font(v),
                        "label.fontColor": self.colour(lb["color"]), "label.fontSize": self.pt(lb["size"]), "label.fontFamily": self.font(lb)})

    def delta_colours(self):
        """The wireframe's own colours for a rise and a fall, from every change it draws."""
        out = {}
        for e in self.spec["elements"]:
            d = e.get("delta")
            if d:
                k = "good" if d.get("up") else "bad"
                out.setdefault(k, self.colour(d["font"]["color"]))
                out.setdefault(k + "Fill", self.colour(d.get("fill")))
        return out

    def visual_box(self, v, e):
        """The title and subtitle as the visual's own, the room under them as the wireframe's."""
        c = {"background": False, "border": False, "shadow": False, "padding": [0, 0, 0, 0], "header": False, "title": False, "subtitle": False}
        if e.get("title"):
            c["title"] = self.title_of(e["title"])
            if e.get("subtitle"):
                c["subtitle"] = self.title_of(e["subtitle"])
            last = e.get("subtitle") or e["title"]
            below = round(self.px(e["body"][1] - last["box"][1] - last["box"][3]))
            c["spacing"] = {"vertical": 0, "belowTitleArea": max(below, 0)}
        v["container"] = {**c, "altText": v["container"]["altText"]}

    def do_chart(self, e):
        t = (e.get("title") or {}).get("text") or self.scope(e) or f"{e['chart']} chart"
        typ = CHART_TYPE.get(e["chart"])
        if typ is None:
            self.notes.append(f"{e['key']}: a {e['chart']} isn't built from a wireframe yet; it is left out.")
            return
        m = re.match(r"(.+?)\s+(?:by|per|over)\s+(.+)$", t, re.I)
        what, by = (m.group(1), m.group(2)) if m else (t, "category")
        val = self.f.find(t, want="measure") or self.f.need(what, want="measure", what="chart")
        cat = self.f.find("category", t) or self.f.need(by, t, "column", "chart")
        ser = self.f.need("legend", t, "column", "chart") if e.get("series", 1) > 1 else None
        show = {"field": val, "displayName": what[:1].upper() + what[1:]} if val else None
        b = {"Category": [cat] if cat else [], "Y": [show] if show else []}
        if ser:
            b["Series"] = [ser]
        if typ in ("donutChart", "pieChart"):
            b = {"Category": b["Category"], "Y": b["Y"]}
        cols = [self.colour(c) for c in e.get("colors") or []]
        axis = e.get("axisText", 0) > 0
        p = {"legend.show": bool(ser), "labels.show": False}
        if typ not in ("donutChart", "pieChart"):
            p.update({"categoryAxis.show": axis, "valueAxis.show": axis, "categoryAxis.showAxisTitle": False, "valueAxis.showAxisTitle": False,
                      "valueAxis.gridlineShow": bool(e.get("grid"))})
            if e.get("points", 0) > 24:                  # many points: one continuous axis, never a scroll bar
                p["categoryAxis.axisType"] = "Scalar"
            if axis and e.get("axisSize"):
                for a in ("categoryAxis", "valueAxis"):
                    p[f"{a}.fontSize"], p[f"{a}.labelColor"] = max(self.pt(e["axisSize"]), 9), self.colour(e.get("axisColor"))
        if cols and not ser:
            p["dataPoint.fill"] = cols[0]
        v = self.add(e, typ, t, z=3, container={"altText": t}, props={k: x for k, x in p.items() if x is not None},
                     **({"bindings": {k: x for k, x in b.items() if x}} if any(b.values()) else {}))
        if cat and e["chart"] in ("column", "line", "area"):
            v["sort"] = {"field": cat, "direction": "Ascending"}
        self.visual_box(v, e)

    def do_table(self, e):
        matrix = e["kind"] == "matrix"
        scope = (e.get("title") or {}).get("text") or self.scope(e)
        own = self.scope(e) if not e.get("title") else scope
        vals, rows, widths, cf, first = [], [], {}, [], True
        for c in e["columns"]:
            h = c["heading"]
            if first and matrix:
                got = self.f.find(h, scope)
                levels = got if isinstance(got, list) else [got] if got else []
                if not levels:
                    levels = [x for x in (self.f.find(p.strip(), scope, "column") for p in re.split(r"\s+(?:and|>|/)\s+|\s*/\s*", h)) if x]
                if len(levels) < (2 if e.get("rowLevels", 1) > 1 else 1):
                    self.f.needs.append(f"table rows: {h}")
                rows = [{"field": x, "displayName": h} for x in levels]
                if levels:
                    widths[levels[0]] = round(self.px(c["w"]))
                first = False
                continue
            first = False
            f = self.f.find(h, own) or self.f.need(h, scope, what="table column")
            if not f:
                continue
            vals.append({"field": f, "displayName": h or " "})
            widths[f] = round(self.px(c["w"]))
            if c.get("bar"):
                cf.append({"type": "dataBars", "field": f, "positive": self.colour(c["bar"]["color"]), "negative": self.colour(c["bar"]["color"]),
                           "axis": self.colour("#FFFFFF")})
        hf, bf = e.get("headFont") or e.get("font"), e.get("font") or e.get("headFont")
        paper = self.paper(e)
        p = {"columnHeaders.fontSize": self.pt(hf["size"]), "columnHeaders.fontColor": self.colour(hf["color"]), "columnHeaders.fontFamily": self.font(hf),
             "columnHeaders.backColor": self.colour(e.get("headFill") or paper), "columnHeaders.autoSizeColumnWidth": False,
             "grid.outlineColor": self.colour(e.get("headLine") or e.get("rowLine") or paper),
             "values.fontSize": self.pt(bf["size"]), "values.fontFamily": self.font(bf),
             "values.fontColorPrimary": self.colour(bf["color"]), "values.fontColorSecondary": self.colour(bf["color"]),
             "values.backColorPrimary": self.colour((e.get("banded") or [paper])[0]), "values.backColorSecondary": self.colour((e.get("banded") or [paper])[-1]),
             "grid.gridHorizontal": bool(e.get("rowLine")), "grid.gridVertical": False,
             "grid.rowPadding": self.row_padding(e, bf)}
        if e.get("rowLine"):
            p["grid.gridHorizontalColor"] = self.colour(e["rowLine"])
        if matrix:
            p.update({"rowHeaders.fontSize": self.pt(bf["size"]), "rowHeaders.fontFamily": self.font(bf), "rowHeaders.fontColor": self.colour(bf["color"]),
                      "subTotals.rowSubtotals": len(rows) > 1, "subTotals.columnSubtotals": False,
                      "rowHeaders.showExpandCollapseButtons": False})
            if len(rows) > 1:
                gf = e.get("groupFont") or bf
                p.update({"subTotals.fontFamily": self.font(gf), "subTotals.fontColor": self.colour(gf["color"]), "subTotals.fontSize": self.pt(gf["size"]),
                          "subTotals.backColor": self.colour(e.get("groupFill") or paper), "subTotals.applyToHeaders": True,
                          "subTotals.perRowLevel": True, f"subTotals.levelSubtotalEnabled@{rows[0]['field']}": False})
        else:
            p["total.totals"] = False
        c0 = e["columns"][0]
        if not matrix and vals and c0.get("align") != "right":
            p[f"columnFormatting.alignment@{vals[0]['field']}"], p[f"columnFormatting.styleHeader@{vals[0]['field']}"] = "Left", True
        room = round(self.px(e["w"])) - 2                # a column wider than its room brings a scroll bar
        if sum(widths.values()) > room:
            k = room / sum(widths.values())
            widths = {f: math.floor(x * k) for f, x in widths.items()}
        b = {"Rows": rows, "Values": vals} if matrix else {"Values": vals}
        t = (e.get("title") or {}).get("text") or f"{scope or 'Figures'} table"
        v = self.add(e, "pivotTable" if matrix else "tableEx", t if matrix else f"{t}", z=3, container={"altText": t}, columnWidths=widths, alignNumbers=True, props=p,
                     **({"bindings": {k: x for k, x in b.items() if x}} if any(b.values()) else {}), **({"cf": cf} if cf else {}))
        if not widths:
            v.pop("columnWidths")
        if matrix and len(rows) > 1:
            v["expand"] = "all"
        first = rows or vals
        if first:
            v["sort"] = {"field": first[0]["field"], "direction": "Ascending"}
        self.visual_box(v, e)

    do_matrix = do_table

    def row_padding(self, e, f):
        """The wireframe's row height as Power BI's row padding, less when its rows wouldn't fit without a scroll bar (a
        Power BI row is its text line, the padding twice and a 1 px line; the heading row takes a few more)."""
        line = self.px(f["size"]) * 1.36
        want = (self.px(e["rowHeight"]) - line) / 2
        high = self.px((e.get("body") or (0, 0, 0, e["h"]))[3])
        fits = ((high - 10) / (max(e.get("rows", 1), 1) + 1) - 1 - line) / 2
        return max(0, min(20, math.floor(min(want, fits) + 0.2)))

    def paper(self, e):
        p = self.by.get(e.get("in")) or self.by.get(e.get("state"))
        return ((p or {}).get("style") or {}).get("fill") or self.spec["page"]["background"]

    def slicer(self, e, label, f, mode, box, **more):
        fn, lf = e.get("font") or {"family": "Segoe UI", "size": 14, "weight": 400, "color": "#333333"}, e.get("labelFont") or e.get("font")
        p = {"header.show": True, "header.text": label, "header.fontColor": self.colour(lf["color"]), "header.textSize": self.pt(lf["size"]),
             "header.fontFamily": self.font(lf), "items.fontColor": self.colour(fn["color"]), "items.textSize": self.pt(fn["size"]),
             "items.fontFamily": self.font(fn)}
        return self.add(e, "slicer", label, box, z=4, slicerMode=mode, props=p, container={"altText": f"Filter: {label}", "background": False, "border": False, "title": False,
                        "padding": [0, 0, 0, 0]}, **({"bindings": {"Values": [{"field": f, "displayName": label}]}} if f else {}), **more)

    def do_dropdown(self, e):
        lab = e["label"]
        f = self.f.need(lab, want="column", what="filter")
        h = max(e["h"], DROPDOWN_MIN_H / self.k)         # A7
        v = self.slicer(e, lab, f, "dropdown", (e["x"], e["y"], e["w"], h))
        st = e.get("style") or {}
        if st.get("border"):
            v["field"] = {"outline": self.colour(st["border"]["color"]), "radius": st.get("radius", 0)}

    do_search = do_date = do_dropdown

    def do_range(self, e):
        words = e.get("captions") or []
        lab = max(words, key=len) if words else "Range"
        f = self.f.need(lab, want="column", what="range slider")
        h = max(e["h"], RANGE_MIN_H / self.k)
        y = min([x["y"] for x in self.spec["elements"] if x["kind"] == "dropdown" and x["y"] < e["y"] + e["h"] and x["y"] + x["h"] > e["y"]] + [e["y"]])
        v = self.slicer(e, lab, f, "between", (e["x"], y, e["w"], h))
        if e.get("accent"):
            v["props"]["slider.color"] = self.colour(e["accent"])
        v["wireNote"] = "Power BI's range slider shows its two numbers in boxes above the track"

    def do_chips(self, e):
        items, c = [], e["chip"]
        for t, x, w in zip(e["items"], c["x"], c["w"]):
            lab, _, val = t.partition(":")
            f = self.f.find(lab.strip(), "filtered by", "column") or self.f.find(lab.strip(), want="column") or \
                self.f.need(lab.strip() + " Type", want="column", what="filter chip")
            items.append({"label": lab.strip() if val else None, "field": f, "text": t, "x": self.px(x - e["x"]), "w": self.px(w)})
        items = [i for i in items if i["field"]]
        if not items:
            return
        lf = e.get("font") or c["font"]
        self.add(e, "cardVisual", "filters in use", (e["x"], e["y"], min(e["w"] * 2.6, self.spec["page"]["width"] - e["x"] - 32), e["h"]), z=3,
                 container={"altText": "The filters in use: " + ", ".join(i["label"] or i["text"] for i in items), "background": False, "border": False, "title": False},
                 cardStyle={"style": "filter-chips", "lead": e.get("lead"), "items": items, "gap": self.px(c["x"][1] - c["x"][0] - c["w"][0]) if len(c["x"]) > 1 else 10,
                            "fill": self.colour(c.get("fill")), "outline": self.colour((c.get("border") or {}).get("color")), "radius": self.px(c.get("radius", 0)),
                            "size": self.px(c["font"]["size"]), "color": self.colour(c["font"]["color"]), "weight": c["font"]["weight"],
                            "leadSize": self.px(lf["size"]), "leadColor": self.colour(lf["color"]), "leadWeight": lf["weight"]},
                 build={"method": "svg-measure", "step": 2, "nativeTried": "new card with one text value per filter",
                        "reason": "a native card gives every value the same width, so chips can't sit as close as the wireframe draws them"})

    def do_pills(self, e):
        items = e["items"]
        years = all(YEAR.fullmatch(t.strip()) for t in items)
        f = self.f.find(items[0] + " to " + items[-1], want="column") or self.f.need("Year" if years else "buttons " + items[0], want="column", what="button row")
        off, on = e["off"], e.get("on") or e["off"]
        cols = max(e.get("columns") or len(items), 1)
        p = {"layout.columnCount": {"int": cols}, "layout.rowCount": {"int": math.ceil(len(items) / cols)}, "layout.columnPadding": {"int": round(self.px(e.get("gap", 8)))},
             "layout.rowPadding": {"int": 4}, "padding.paddingSelection": "Custom", "label.show": False,
             **{f"padding.{s}Margin": {"int": 0} for s in ("top", "bottom", "left", "right")},
             "shapeCustomRectangle.tileShape": "rectangleRoundedByPixel", "shapeCustomRectangle.rectangleRoundedCurve": {"int": round(self.px(off.get("radius", 0)))},
             "value.fontSize": self.pt(off["font"]["size"]), "value.fontFamily": self.font(off["font"]), "value.horizontalAlignment": "center",
             "value.fontColor": self.colour(off["font"]["color"]), "value.fontColor@selection:selected": self.colour(on["font"]["color"]),
             "fillCustom.show": True, "fillCustom.fillColor": self.colour(off.get("fill") or self.paper(e)), "fillCustom.transparency": 0,
             "fillCustom.fillColor@selection:selected": self.colour(on.get("fill") or off.get("fill") or self.paper(e)),
             "fillCustom.transparency@selection:selected": 0, "outline.show": bool(off.get("border"))}
        sel = [items[i] for i in e.get("selected") or []]
        more = {}
        if f and sel:
            more["selection"] = {"field": f, "values": [int(s) if years else s for s in sel]}
            p.update({"selection.singleSelect": len(sel) == 1, "selection.strictSingleSelect": len(sel) == 1})
        v = self.add(e, "advancedSlicerVisual", ("years " if years else "pick ") + items[0], z=4, props=p, items=items,
                     container={"altText": "Filter: " + ("year" if years else ", ".join(items[:4])), "background": False, "border": False, "title": False},
                     **({"bindings": {"Values": [f]}} if f else {}), **more)
        if years and len(sel) == 1:
            v["yearPick"] = True

    def do_image(self, e):
        self.notes.append(f"{e['key']}: a picture{' (' + e['alt'] + ')' if e.get('alt') else ''} isn't carried over; give me its file to add it.")

    def do_other(self, e):
        self.notes.append(f"{e['key']}: a {WR.WORDS.get(e['kind'], e['kind'])} isn't built from a wireframe yet; it is left out.")

    # -- buttons, bookmarks, interactions
    def wire_buttons(self):
        self.bookmarks, by = [], {v["id"]: v for v in self.visuals}
        for e in self.spec["elements"]:
            if e["kind"] != "hidden":
                continue
            mine = [i for k, ids in self.ids.items() if k == e["key"] or self.by[k].get("state") == e["key"] for i in ids]
            nm = slug(e["title"])
            self.bookmarks += [{"name": "open-" + nm, "displayName": "Open " + e["title"], "show": mine},
                               {"name": "close-" + nm, "displayName": "Close " + e["title"], "hide": mine}]
            opener, closer = e.get("opener"), e.get("closer")
            if opener and self.ids.get(opener):
                by[self.ids[opener][0]]["action"] = {"type": "Bookmark", "bookmark": "open-" + nm}
            else:
                v = self.add({**e, "state": None, "kind": "button"}, "actionButton", "open " + e["title"], (self.spec["page"]["width"] - 184, 16, 152, 40), z=4,
                             text=e["title"], container="off", action={"type": "Bookmark", "bookmark": "open-" + nm})
                self.notes.append(f"{e['key']}: the wireframe has no button that opens '{e['title']}': one was added ({v['id']}).")
                v.pop("hidden", None)
                mine = [i for i in mine if i != v["id"]]
            if not closer or closer == opener:           # A3: always a way to close it
                box = (e["x"] + e["w"] - 84, e["y"] + 8, 76, 32)
                v = self.add({**e, "state": e["key"]}, "actionButton", "close " + e["title"], box, z=4, text="Close", container="off")
                mine.append(v["id"])
                closer_id = v["id"]
            else:
                closer_id = self.ids[closer][0]
            by = {v["id"]: v for v in self.visuals}
            by[closer_id]["action"] = {"type": "Bookmark", "bookmark": "close-" + nm}
            self.bookmarks[-2]["show"] = self.bookmarks[-1]["hide"] = mine
        for e in self.spec["elements"]:
            does = e.get("does")
            if e["kind"] == "button" and does in ("clear", "apply"):
                by[self.ids[e["key"]][0]]["action"] = {"type": "ClearAllSlicers" if does == "clear" else "ApplyAllSlicers"}
        for v in self.visuals:
            v.pop("nav", None)
        self.inter = []
        pick = next((v for v in self.visuals if v.pop("yearPick", None)), None)
        if pick:                                         # drawn with one year picked and more years shown: not filtered
            many = []
            for e in self.spec["elements"]:
                cols = e["columns"] if e["kind"] in ("table", "matrix") else []
                heads = [c["heading"] for c in cols] + [c.get("sample", "") for c in cols[:1]]
                if (e["kind"] == "chart" and e.get("points", 0) > 12) or (e["kind"] in ("table", "matrix") and (
                        sum(1 for h in heads if YEAR.fullmatch(str(h).strip())) > 1 or (YEAR.fullmatch(str(heads[-1]).strip()) and e.get("rows", 0) > 1))):
                    many += self.ids.get(e["key"], [])
            if many:
                self.inter.append({"source": pick["id"], "targets": many, "type": "NoFilter"})
                self.notes.append("The year buttons don't filter the visuals the wireframe draws with more than one year.")

    def months(self):
        """The most months a chart of the wireframe shows (its title says month), so the made-up years cover them."""
        return max([e.get("points", 0) for e in self.spec["elements"] if e["kind"] == "chart" and
                    re.search(r"month", (e.get("title") or {}).get("text") or "", re.I)] or [0])

    def make_room(self):
        """A4: a visual Power BI needs taller than the wireframe drew it pushes what is under it down (its card grows
        with it), so nothing covers anything; the page grows by the same."""
        for v in sorted([v for v in self.visuals if not v.get("hidden")], key=lambda v: v["y"]):
            e = self.by[v["wire"]]
            grew = v["h"] - round(self.px(e["h"])) - max(round(self.px(e["y"])) - v["y"], 0) if v["type"] == "slicer" else 0
            if grew <= 0:
                continue
            low = v["y"] + v["h"]
            under = [w for w in self.visuals if w is not v and not w.get("hidden") and w["type"] != "shape" and
                     w["x"] < v["x"] + v["w"] and w["x"] + w["w"] > v["x"] and v["y"] + v["h"] - grew - 2 <= w["y"] < low + 4] + \
                    [w for w in self.visuals if w["type"] == "shape" and not w.get("hidden") and w["x"] < v["x"] + v["w"] and
                     w["x"] + w["w"] > v["x"] and low - grew - 2 <= w["y"] < low + 4]
            if not under:
                continue
            line = min(w["y"] for w in under)
            by = low + 8 - line
            for w in self.visuals:
                if w is v or w.get("hidden"):
                    continue
                if w["y"] >= line:
                    w["y"] += by
                elif w["type"] == "shape" and w["y"] + w["h"] > line:
                    w["h"] += by
            self.grew = getattr(self, "grew", 0) + by

    def tab_order(self):
        """Tab stops in reading order (A-05): the page first, then what a button opens; words after the controls."""
        from . import a11y as A
        n = 0
        for hidden in (False, True):
            vs = [v for v in self.visuals if not v.get("decorative") and bool(v.get("hidden")) == hidden]
            stops = A.reading_order([(v["id"], v["x"], v["y"], v["w"], v["h"]) for v in vs if v["type"] not in A.DECOR])
            for vid in stops + [v["id"] for v in vs if v["type"] in A.DECOR]:
                n += 1
                next(v for v in vs if v["id"] == vid)["tabOrder"] = n * 100

    def layout(self):
        self.make_room()
        self.tab_order()
        pg = self.spec["page"]
        low = max([v["y"] + v["h"] for v in self.visuals if not v.get("hidden")] or [0])
        h = max(round(pg["height"] * self.k) + getattr(self, "grew", 0), low)       # A4: never cut off; taller only when something needs it
        title = self.title or next((e["text"] for e in self.spec["elements"] if e["kind"] == "title"), None) or pg.get("title") or "Report"
        page = {"displayName": title[:50], "width": WIDE, "height": h, "active": True, "background": self.colour(pg["background"])}
        if self.bookmarks:
            page["bookmarks"] = self.bookmarks
        if self.inter:
            page["interactions"] = self.inter
        return {"_note": "Made by pbik wireframe layout from the wireframe; places are the wireframe's own.",
                "wireframe": {"source": pg.get("sourcePath") or self.spec.get("source"), "mode": self.spec["mode"], "width": pg["width"], "height": pg["height"],
                              **({"months": self.months()} if self.months() else {})},
                "snap": False, "tokens": {"colors": self.colors, "font": {"family": self.family(pg.get("font")), **self.fonts}},
                "pages": {self.page: page}, "retired": [], "visuals": self.visuals,
                **({"needs": self.f.needs} if self.f.needs else {}), **({"wireNotes": self.notes} if self.notes else {})}


def make(spec, contract=None, given=None, page="P1", name=None):
    return Maker(spec, Fields(contract, given), page, name).make()


def lines(layout):
    n, needs = len(layout["visuals"]), layout.get("needs") or []
    p = next(iter(layout["pages"].values()))
    out = [f"Made the page from the wireframe: {n} visuals on {p['width']} x {p['height']}, in the wireframe's own places, colours and fonts."]
    if needs:
        out.append(f"{len(needs)} part(s) need a field I couldn't match by name: " + "; ".join(needs) + ".")
    return out + (layout.get("wireNotes") or [])


def given_fields(root):
    from . import synth as S
    return S.read_json(S.specs(root) / FIELDS_FILE)


def from_file(html, root=".", out=None, source=None, static=False, name=None):
    """The whole way: the wireframe read (with the house rules in force), its picture and spec saved, the layout
    written. Returns (layout, spec, lines)."""
    from . import houserules as HR, synth as S
    root = pathlib.Path(root)
    rules = HR.on(root)
    sf, pf = WR.files(root, html)
    spec = WR.read(html, side_nav="no-side-nav" not in rules, picture=pf, static=static)
    from . import dataclass_ as DC
    WR.save(WR.blanked(spec) if DC.made_up_only(root) else spec, sf)
    try:
        src = pathlib.Path(html).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        src = pathlib.Path(html).resolve().as_posix()
    lay = make(spec, contract_of(root, source), given_fields(root), name=name)
    lay["wireframe"].update({"source": src, "spec": sf.resolve().relative_to(root.resolve()).as_posix()})
    if spec.get("picture"):
        lay["wireframe"]["picture"] = pf.resolve().relative_to(root.resolve()).as_posix()
    HR.record(lay, "no-side-nav" in rules, spec.get("removed"))
    tf = sf.with_name(sf.name.replace(".spec.json", ".theme.json"))
    S.write_json(tf, theme_of(root, lay))
    lay["theme"] = tf.resolve().relative_to(root.resolve()).as_posix()
    out = pathlib.Path(out) if out else S.specs(root) / "layout.json"
    S.write_json(out, lay)
    return lay, spec, WR.lines(spec) + lines(lay)


def same_colour(a, b, most=24):
    return far(rgba(a) if isinstance(a, str) else a, rgba(b) if isinstance(b, str) else b) <= most


def theme_of(root, layout):
    """The project's theme (or the kit's own) with what a wireframe build needs on top: the "Filter (0)" button that
    Desktop's own theme puts on every table turned off (it takes a row; CH-10). Only a theme can hold the setting in
    every Desktop version: Microsoft's visual schema doesn't list it."""
    for f in (pathlib.Path(root) / "design" / "themes" / "pbip-polish.json",
              pathlib.Path(__file__).resolve().parents[3] / "design" / "themes" / "pbip-polish.json"):
        if f.is_file():
            t = json.loads(f.read_text(encoding="utf-8"))
            break
    else:
        t = {"visualStyles": {}}
    t["name"] = "Wireframe"
    for typ in ("tableEx", "pivotTable"):
        t.setdefault("visualStyles", {})[typ] = {"*": {"actionButtonSection": [{"show": False}]}}   # the rest of a table's
    if own_row_totals(root):                             # look is the wireframe's, on the visual
        t["visualStyles"]["pivotTable"]["*"]["subTotals"] = [{"rowSubtotalsPositionV2": "Top"}]
    return t


def own_row_totals(root):
    """Desktop 2.161's base theme moved a group's totals from the group's own row to a "Total" row under it (seen
    2026-12-15: three more rows, a scroll bar). A wireframe draws them on the group's row, so a target whose base theme
    has the new setting gets it back; an older one doesn't know the setting and isn't given it."""
    from . import basetheme as BT, versions as V
    try:
        f = BT.theme_file(BT.target_release(V.target_for(root)[0])["baseTheme"])
        return "rowSubtotalsPositionV2" in f.read_text(encoding="utf-8")
    except (BT.BaseThemeError, OSError, ValueError):
        return False


def command(args):
    if not pathlib.Path(args.html).is_file():
        print("pbik: that wireframe isn't there", file=sys.stderr)
        return 2
    _, _, said = from_file(args.html, args.root, args.out, source=args.model, static=args.static)
    for ln in said:
        print(ln)
    return 0


if __name__ == "__main__":                               # a quick look at a saved spec
    print(json.dumps(make(json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=1)[:4000])
