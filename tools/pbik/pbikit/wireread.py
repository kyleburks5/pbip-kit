"""v1.13.23 (A1): an HTML wireframe read as an exact design spec.

    pbik wireframe read Reference/mockup.html        design/specs/wireframe/<name>.spec.json and <name>.reference.png

The wireframe is opened in Edge or Chrome on this computer (headless, in a frame of exactly the page's size), its own
scripts run, and every element's place, text, colours, font, border, corner radius and visibility are read from the
page as drawn. Hidden panels are opened with the page's own button and read too. Without a browser the HTML and CSS
are read as text instead (wirestatic.py): rougher places, nothing a script draws, and the spec says so.

What an element is comes from what is drawn (wiretree.py), never from a class name or label alone: a chart is a column
chart because its bars stand on one line and differ in height. Names only break a tie.

The spec: {"page": {"width", "height", "background", "font", ...}, "mode": "rendered" | "static", "precision": text,
"elements": [{"key": "E01", "kind", "x", "y", "w", "h", "in": key of the card that holds it, "state": key of the hidden
panel it is in, "style": {...}, ...}], "removed": [what a house rule took away], "notes": [...]}, in the wireframe's
own pixels.
"""
import json, math, os, pathlib, re, sys

from .wiretree import (DELTA, NUMBER, aligned, canvas_chart, css_bars, distinct, far, font_of, hexof,  # noqa: F401
                       looks_table, over, read_table, rgba, spread, style_of, svg_chart, textual, tree, union)

KIT = pathlib.Path(__file__).resolve().parents[3]
VIEW_W, VIEW_H = 1920, 1080
BENCH = re.compile(r"\b(benchmark|target|goal|plan|budget|avg|average|median|vs\.?|versus|prior|previous|last|py|ly|peer|"
                   r"national|norm)\b", re.I)
ACTIONS = re.compile(r"^\s*(clear|apply|reset|close|cancel|save|export|download|print|share|refresh|help|info|more|less|"
                     r"open|show|hide|back|next|done|ok|go|search|submit|edit|view|all filters|filters?)\b", re.I)
CHEVRON = re.compile(r"[▾▼⌄˅∨🞃⏷🔽﹀]\s*$")
CHIP_LEAD = re.compile(r"\b(filter(?:ed|s)?(?: by)?|showing|applied|selected|active)\b", re.I)
PRECISE = "read from the page as a browser draws it: places to the pixel, colours and fonts exact"
WORDS = {"kpi": "number card", "table": "table", "matrix": "table with row groups", "dropdown": "dropdown",
         "pills": "button row", "range": "range slider", "chips": "chip strip", "button": "button", "panel": "card",
         "rail": "side bar", "hidden": "hidden panel", "title": "title", "subtitle": "subtitle", "heading": "heading",
         "text": "text", "image": "picture", "band": "band", "tabs": "tab bar", "search": "search box",
         "date": "date box", "shape": "shape"}


class WireError(Exception):
    pass


def part(n, box=None):
    return {"text": n.words(), "box": [round(v, 1) for v in (box or n.tr or n.box)], "font": font_of(n)}


class Reader:
    """One state of the page (the page itself, or a hidden panel opened) -> its elements."""

    def __init__(self, root, width, height, area=None, panel=False):
        self.root, self.W, self.H, self.panel = root, width, height, panel
        self.used, self.out = set(), []
        self.area = area or width * height

    def take(self, n):
        self.used.update(m.i for m in n.walk())

    def free(self, n):
        return n.i not in self.used and n.drawn

    def add(self, kind, box, node=None, **more):
        e = {"kind": kind, "x": round(box[0], 1), "y": round(box[1], 1), "w": round(box[2], 1), "h": round(box[3], 1)}
        if node is not None:
            e["_n"] = node
            st = style_of(node)
            if st:
                e["style"] = st
        e.update({k: v for k, v in more.items() if v is not None})
        self.out.append(e)
        return e

    def all(self):
        return list(self.root.walk())

    def read(self):
        for step in (self.tables, self.charts, self.sliders, self.dropdowns, self.chips, self.button_rows, self.kpis,
                     self.cards, self.images, self.texts, self.headings):
            step()
        return self.out

    # -- tables, charts
    def tables(self):
        for n in self.all():
            if not self.free(n) or n.w < 60 or n.h < 24:
                continue
            real = n.tag == "table" or n.role() in ("grid", "table", "treegrid")
            if not real and not (n.tag in ("div", "section", "ul", "ol") and looks_table(n) and not css_bars(n)):
                continue
            info = read_table(n)
            if info:
                self.add(info.pop("kind"), n.box, n, **info)
                self.take(n)

    def charts(self):
        for n in self.all():
            if not self.free(n):
                continue
            info = None
            if n.tag == "svg" and n.w >= 80 and n.h >= 40:
                info = svg_chart(n)
                if info is None:
                    self.add("image", n.box, n)
                    self.take(n)
            elif n.tag == "canvas" and n.w >= 80 and n.h >= 40:
                info = canvas_chart(n)
            elif n.tag in ("div", "ul", "section", "figure", "ol"):
                info = css_bars(n)
            if info:
                self.add("chart", n.box, n, **info)
                self.take(n)

    # -- controls
    def sliders(self):
        for n in self.all():
            if not self.free(n):
                continue
            track = n
            if n.tag == "input" and n.a.get("type") == "range":
                knobs = [n]
            elif 2 <= n.h <= 14 and n.w >= 80 and n.fill():
                near = list(n.below()) + [k for k in (n.up.kids if n.up else []) if k is not n]
                knobs = [m for m in near if m.drawn and 8 <= m.w <= 36 and abs(m.w - m.h) <= 4 and not m.words()
                         and (max(m.s.get("ra") or [0]) >= 4 or m.s.get("rp")) and abs((m.y + m.h / 2) - (n.y + n.h / 2)) <= 8]
                if not knobs:
                    continue
            elif n.role() == "slider":
                knobs, track = [n], (n.up or n)
            else:
                continue
            host = track
            for u in track.ups():
                if u.h > 110 or u.w > max(track.w * 1.5, track.w + 160) or u is self.root or \
                        any(m.tag in ("button", "select", "table", "svg", "canvas") for m in u.below()):
                    break
                host = u
            if n.tag == "input":
                knobs = [m for m in host.walk() if m.tag == "input" and m.a.get("type") == "range"]
            at = []
            for k in knobs:
                try:
                    lo, hi = float(k.a.get("min") or 0), float(k.a.get("max") or 100)
                    at.append(round((float(k.val or lo) - lo) / ((hi - lo) or 1), 2) if k.tag == "input" else
                              round(max(0, min(1, (k.x + k.w / 2 - track.x) / max(track.w, 1))), 2))
                except ValueError:
                    pass
            vivid = [m for m in host.walk() if m.drawn and not m.text and m.fill() and m not in knobs]
            vivid = max(vivid, key=lambda m: max(m.fill()[:3]) - min(m.fill()[:3]), default=None)
            words = [m for m in host.walk() if m.text and m.drawn]
            self.add("range", host.box, host, captions=[m.text for m in words], handles=len(knobs), at=sorted(at),
                     accent=hexof(vivid.fill()) if vivid else None, font=font_of(words[0]) if words else None)
            self.take(host)

    def chevron(self, n):
        for m in n.walk():
            if not m.drawn:
                continue
            if CHEVRON.search(m.text) and len(m.text) <= 40:
                return True
            for p in (m.pa, m.pb):
                if p and (CHEVRON.search(p.get("c") or "") or (
                        p.get("c") == "" and p.get("w", 99) <= 14 and float(re.sub(r"[^\d.]", "", p.get("bt") or "") or 0) >= 1)):
                    return True
            if m.tag in ("svg", "i", "img") and m is not n and m.w <= 26 and m.h <= 26 and m.x >= n.x + n.w * 0.6 and not m.words():
                return True
        return False

    def dropdowns(self):
        for n in self.all():
            if not self.free(n) or n.tag in ("table", "svg", "canvas", "tr", "td", "th"):
                continue
            typed = n.tag == "input" and (n.a.get("type") or "text") in ("text", "search", "date", "month", "number")
            if n.tag != "select" and not typed:
                boxy = n.edge() or (n.fill() and far(n.fill(), n.back) > 2)
                if not (22 <= n.h <= 64 and 70 <= n.w <= 520 and (n.role() == "combobox" or n.a.get("aria-haspopup") == "listbox"
                                                                 or (boxy and self.chevron(n)))):
                    continue
                if sum(1 for m in n.walk() if m.text) > 4 or ACTIONS.match(n.words()):
                    continue
            words = [m for m in n.walk() if m.text and m.drawn and not CHEVRON.fullmatch(m.text.strip())]
            value = n.val or CHEVRON.sub("", " ".join(m.text for m in words)).strip()
            label = self.label_of(n)
            box, lab = n.box, n.a.get("aria-label")
            if label is not None:
                lab = label.words().rstrip(":").strip()
                box = union([label.tr or label.box, n.box])
            elif ":" in value:
                lab, value = [x.strip() for x in value.split(":", 1)]
            kind = "dropdown" if not typed else ("date" if n.a.get("type") in ("date", "month") else "search")
            self.add(kind, box, n, label=lab or n.a.get("placeholder") or value, value=value, options=n.opt or None,
                     field=[round(v, 1) for v in n.box], font=font_of(words[0] if words else n),
                     labelFont=font_of(textual(label)) if label is not None else None)
            self.take(n)
            if label is not None:
                self.take(label)

    def label_of(self, n):
        """The words naming a control: a label above it or at its left, in the same small block."""
        up = n.up
        for _ in range(2):
            if up is None or up is self.root:
                return None
            best = None
            for k in up.kids:
                if not self.free(k) or any(m is n for m in k.walk()) or not k.words() or len(k.words()) > 48 or \
                        any(m.tag in ("button", "select", "input", "table", "svg") for m in k.walk()):
                    continue
                r = textual(k).tr or k.box
                above = -2 <= n.y - (r[1] + r[3]) <= 26 and r[0] < n.x + n.w and r[0] + r[2] > n.x - 4
                left = -2 <= n.x - (r[0] + r[2]) <= 24 and abs((r[1] + r[3] / 2) - (n.y + n.h / 2)) < n.h / 2
                if above or left:
                    d = n.y - (r[1] + r[3]) if above else n.x - (r[0] + r[2])
                    if best is None or d < best[0]:
                        best = (d, k)
            if best:
                return best[1]
            up = up.up
        return None

    def small(self, n):
        """A chip or button shape: a few words in a small filled, bordered or clickable box."""
        if not self.free(n) or not 16 <= n.h <= 64 or not 20 <= n.w <= 360:
            return False
        t = n.words()
        if not t or len(t) > 40 or any(m.tag in ("input", "select", "table") for m in n.below()):
            return False
        f = n.fill()
        return bool((f and far(f, n.back) > 4) or n.edge()) or n.tag == "button" or n.role() in ("button", "tab", "radio")

    def clicky(self, n):
        return n.tag in ("button", "a", "label") or n.role() in ("button", "tab", "radio", "option", "switch") or \
            n.s.get("cu") == "pointer" or "onclick" in n.a

    def lead(self, k):
        return k is not None and self.free(k) and len(k.words()) < 40 and bool(CHIP_LEAD.search(k.words()))

    def chips(self):
        for n in self.all():
            if not self.free(n):
                continue
            small = [k for k in n.kids if self.small(k) and k.tag != "button"]
            if not small:
                continue
            lead = next((k for k in n.kids if k not in small and self.lead(k)), None)
            if lead is None and n.text and CHIP_LEAD.search(n.text):
                lead = n
            if lead is None and n.up is not None and n.up.kids.index(n) and self.lead(n.up.kids[n.up.kids.index(n) - 1]):
                lead = n.up.kids[n.up.kids.index(n) - 1]
            tagged = sum(1 for k in small if re.search(r"[×✕✖]|\S:\s*\S", k.words()))
            led = lead is not None and (tagged or not all(self.clicky(k) for k in small))
            if not led and (len(small) < 2 or tagged < max(2, len(small) * 0.7)):
                continue
            lbox = None if lead is None else (lead.tr if lead is n or not lead.kids else lead.box)
            one = small[0]
            self.add("chips", union([lbox] + [k.box for k in small]), None,
                     lead=None if lead is None else (lead.text if lead is n else lead.words()),
                     items=[re.sub(r"\s*[×✕✖]\s*$", "", k.words()) for k in small],
                     closable=any(re.search(r"[×✕✖]", k.words()) for k in small),
                     chip={**style_of(one), "font": font_of(textual(one)), "h": round(one.h, 1), "w": [round(k.w, 1) for k in small],
                           "x": [round(k.x, 1) for k in small]},
                     font=font_of(lead) if lead is not None else None)
            for k in small:
                self.take(k)
            if lead is n:
                self.used.add(n.i)
            elif lead is not None:
                self.take(lead)

    def button_rows(self):
        for n in self.all():
            if not self.free(n):
                continue
            btn = [k for k in n.kids if self.free(k) and self.clicky(k) and (self.small(k) or (
                k.words() and len(k.words()) <= 40 and 16 <= k.h <= 64 and k.w <= 360 and not k.kids))]
            for k in [k for k in btn if ACTIONS.match(k.words()) or (
                    len(btn) == 1 and (k.tag == "button" or k.role() == "button" or self.small(k)))]:
                self.button(k)
                btn.remove(k)
            if len(btn) < 2 or (len(distinct([k.y for k in btn], 6)) > 2 and spread([k.h for k in btn]) > 0.2):
                continue
            looks = [(hexof(k.fill()) if k.fill() else None, k.ink()) for k in btn]
            common = max(set(looks), key=looks.count)
            on = [i for i, (k, v) in enumerate(zip(btn, looks)) if k.a.get("aria-pressed") == "true" or
                  k.a.get("aria-selected") == "true" or (v != common and looks.count(common) > 1)]
            if not on:
                on = [i for i, k in enumerate(btn) if re.search(r"\b(on|active|selected|current|is-active)\b", k.cls)]
            rest = [k for i, k in enumerate(btn) if i not in on] or btn
            tabs = n.tag == "nav" or n.role() == "tablist" or (n.up is not None and n.up.tag == "nav")
            self.add("tabs" if tabs else "pills", union([k.box for k in btn]), None, items=[k.words() for k in btn], selected=on,
                     off={**style_of(rest[0]), "font": font_of(textual(rest[0]))},
                     on={**style_of(btn[on[0]]), "font": font_of(textual(btn[on[0]]))} if on else None,
                     size=[round(sum(k.w for k in btn) / len(btn), 1), round(btn[0].h, 1)],
                     gap=round(max(0, btn[1].x - btn[0].x - btn[0].w), 1), columns=len(distinct([k.x for k in btn], 6)))
            for k in btn:
                self.take(k)

    def button(self, k):
        t = k.words()
        does = next((d for d, r in (("close", r"\s*(close|cancel|done|hide|[×✕✖])"), ("clear", r"\s*(clear|reset)"),
                                    ("apply", r"\s*apply")) if re.match(r, t, re.I)), None)
        self.add("button", k.box, k, text=t, font=font_of(textual(k)), does=does)
        self.take(k)

    # -- numbers
    def kpis(self):
        bigs = [n for n in self.all() if self.free(n) and n.text and (n.s.get("fs") or 0) >= 22 and len(n.words()) <= 16
                and NUMBER.match(n.words()) and not DELTA.match(n.words())]
        for n in bigs:
            host = n
            for u in n.ups():
                if u is self.root or u.w * u.h > self.area * 0.2 or any(m.i in self.used for m in u.walk()) or \
                        sum(1 for b in bigs if any(m is b for m in u.walk())) > 1:
                    break
                host = u
            ts = [m for m in host.walk() if m.text and m.drawn and m is not n and not any(u is n for u in m.ups())]
            delta = next((m for m in ts if DELTA.match(m.words()) and m.s["fs"] < n.s["fs"]), None)
            rest = [m for m in ts if m is not delta and (delta is None or not any(u is delta for u in m.ups()))]
            bench = next((m for m in rest if BENCH.search(m.text) and re.search(r"\d", m.words())), None)
            rest = [m for m in rest if m is not bench and not NUMBER.match(m.text)]
            label = next((m for m in rest if m.y + m.h <= n.y + n.h * 0.6), None) or (rest[0] if rest else None)
            look = style_of(host)
            framed = bool(look.get("fill") or look.get("border"))
            box = host.box if framed or host is not n else n.tr or n.box
            if not framed and ts:
                box = union([n.tr or n.box] + [(m.box if m is delta else (m.tr or m.box)) for m in ts] + [host.box])
            up = None if delta is None else not re.search(r"[▼▽↓⬇↘]|^[\s(]*[-−–]", delta.words())
            e = self.add("kpi", box, host if framed else None, value=part(n), label=part(label) if label is not None else None,
                         delta=None if delta is None else {**part(delta, delta.box), "up": up, **{
                             k: v for k, v in style_of(delta).items() if k in ("fill", "radius", "border")}},
                         benchmark=part(bench) if bench is not None else None,
                         extra=[m.text for m in rest if m is not label] or None)
            e["_host"] = host
            self.take(host)

    # -- cards, pictures, words
    def is_card(self, n):
        if n.tag in ("svg", "tr", "td", "th", "button", "a", "select", "input", "span", "b", "i", "label", "thead", "tbody", "li") \
                or n is self.root or n.w * n.h < self.area * 0.004 or n.w * n.h > self.area * 0.8 or min(n.w, n.h) < 24:
            return False
        f = n.fill()
        return bool((f and far(f, n.back) > 4) or sum(1 for w in n.s["bw"] if w >= 1) >= 3 or n.s.get("sh"))

    def accent(self, n):
        """A coloured edge on a card: a thick border side, or a thin strip inside its edge."""
        bw = n.s["bw"]
        for side, w, c in zip(("top", "right", "bottom", "left"), bw, n.s["bc"]):
            if w >= 2.5 and w > sorted(bw)[1] + 1.5 and rgba(c):
                return {"side": side, "size": round(w, 1), "color": hexof(over(rgba(c), n.back))}
        for k in n.kids:
            f = k.fill()
            if k.drawn and not k.words() and f and far(f, k.back) > 20:
                if k.h <= 10 and k.w >= n.w * 0.9 and k.y - n.y <= 4:
                    return {"side": "top", "size": round(k.h, 1), "color": hexof(f), "_n": k}
                if k.w <= 10 and k.h >= n.h * 0.8 and k.x - n.x <= 4:
                    return {"side": "left", "size": round(k.w, 1), "color": hexof(f), "_n": k}
        for p in (n.pb, n.pa):
            c = rgba(p.get("bg")) if p and p.get("c") == "" else None
            if c and c[3] > 0.1:
                if 1 < p["h"] <= 10 and p["w"] >= n.w * 0.8:
                    return {"side": "top", "size": round(p["h"], 1), "color": hexof(over(c, n.back))}
                if 1 < p["w"] <= 10 and p["h"] >= n.h * 0.7:
                    return {"side": "left", "size": round(p["w"], 1), "color": hexof(over(c, n.back))}
        return None

    def cards(self):
        for n in self.all():
            if not n.drawn or not self.is_card(n):
                continue
            mine = next((e for e in self.out if e.get("_n") is n or e.get("_host") is n), None)
            ac = self.accent(n)
            if ac and ac.get("_n") is not None:
                self.take(ac.pop("_n"))
            if mine is not None:
                if ac:
                    mine["accent"] = ac
                continue
            if n.i in self.used:
                continue
            if not n.words() and not any(m.i in self.used for m in n.below()):
                if n.w >= 40 and n.fill():
                    self.add("shape", n.box, n)
                continue
            self.add("band" if n.w >= self.W * 0.97 and n.h < self.H * 0.35 else "panel", n.box, n, accent=ac)

    def images(self):
        for n in self.all():
            if self.free(n) and n.tag in ("img", "svg", "picture", "video") and n.w >= 24 and n.h >= 24:
                self.add("image", n.box, n, alt=n.a.get("alt") or n.a.get("aria-label"))
                self.take(n)

    def texts(self):
        for n in self.all():
            if not self.free(n) or not n.words() or n.tag == "svg":
                continue
            flow = all(k.s["d"] in ("inline", "inline-block", "contents") for k in n.below())
            if not n.text and not (n.kids and flow and not any(k.i in self.used for k in n.below())):
                continue
            box = union([m.tr for m in n.walk() if m.tr]) if flow else n.tr
            lead = n if n.text else textual(n)
            self.add("text", box or n.box, None, text=n.words() if flow else n.text, font=font_of(lead), tag=n.tag,
                     align={"end": "right"}.get(n.s.get("ta"), n.s.get("ta")) if n.s.get("ta") in ("center", "right", "end") else None,
                     lines=max(1, round((box or n.box)[3] / max(lead.s.get("lh") or lead.s["fs"] * 1.35, 1))))
            if flow:
                self.take(n)
            else:
                self.used.add(n.i)

    def headings(self):
        """Titles, subtitles and headings among the words; a heading right above a chart or table is that visual's."""
        ts = [e for e in self.out if e["kind"] == "text"]
        top = [e for e in ts if e["y"] < self.H * 0.3] if not self.panel else []
        big = max(top, key=lambda e: (e["tag"] == "h1", e["font"]["size"]), default=None)
        if big is not None and (big["tag"] == "h1" or big["font"]["size"] >= 20):
            big["kind"] = "title"
            sub = [e for e in ts if e is not big and -4 <= e["y"] - (big["y"] + big["h"]) <= 20 and abs(e["x"] - big["x"]) <= 8
                   and e["font"]["size"] < big["font"]["size"]]
            if sub:
                min(sub, key=lambda e: e["y"])["kind"] = "subtitle"
        for e in ts:
            if e["kind"] == "text" and (re.fullmatch(r"h[1-6]", e["tag"]) or e["font"]["weight"] >= 600):
                e["kind"] = "heading"
        boxes = [e for e in self.out if e["kind"] in ("panel", "band")]

        def holder(e):
            hs = [p for p in boxes if inside(e, p)]
            return min(hs, key=lambda p: p["w"] * p["h"]) if hs else None
        for v in [e for e in self.out if e["kind"] in ("chart", "table", "matrix")]:
            got, y = [], v["y"]
            for _ in range(2):
                near = [e for e in ts if e["kind"] in ("heading", "text") and e not in got and holder(e) is holder(v) and
                        -2 <= y - (e["y"] + e["h"]) <= 26 and v["x"] - 12 <= e["x"] <= v["x"] + v["w"] * 0.6]
                if not near:
                    break
                e = max(near, key=lambda e: e["y"])
                got.insert(0, e)
                y = e["y"]
                if e["kind"] == "heading":
                    break
            if not got or got[0]["kind"] != "heading":
                continue
            say = lambda e: {"text": e["text"], "font": e["font"], "box": [e["x"], e["y"], e["w"], e["h"]]}      # noqa: E731
            v["title"], v["body"] = say(got[0]), [v["x"], v["y"], v["w"], v["h"]]
            if len(got) > 1:
                v["subtitle"] = say(got[1])
            low = v["y"] + v["h"]
            v["y"] = min(g["y"] for g in got)
            v["h"] = round(low - v["y"], 1)
            for g in got:
                self.out.remove(g)
                ts.remove(g)


# ---------------------------------------------------------------- the side bar
def find_rails(root, W, H):
    """Side bars: tall, narrow blocks on the page's left or right edge that hold links, or nothing at all. One that
    holds filters is marked, so the rule keeps its filters. [(node, side, what it holds)]"""
    out = []
    for n in root.walk():
        if not n.drawn or n is root or any(r[0] in n.ups() for r in out) or not 4 <= n.w <= W * 0.24 or n.h < min(H * 0.6, 640):
            continue
        left, right = n.x <= 12, n.x + n.w >= W - 12
        if left == right:
            continue
        shown = (n.fill() and far(n.fill(), n.back) > 4) or n.edge() or n.tag in ("nav", "aside") or n.s.get("p") == "fixed"
        kids = list(n.walk())
        links = [m for m in kids if m.tag in ("a", "button", "li") or m.role() in ("link", "menuitem", "tab", "button")]
        if any(m.tag in ("table", "canvas") or (m.tag == "svg" and m.w >= 80) for m in kids):
            continue
        side = "left" if left else "right"
        if shown and any(m.tag in ("select", "input") or m.role() in ("combobox", "slider", "listbox") for m in kids):
            out.append((n, side, "filters"))
        elif len(links) >= 2 and (shown or any(m.tag == "nav" for m in kids)):
            out.append((n, side, "links"))
        elif shown and not n.words():
            out.append((n, side, "nothing"))
    return out


def rail_css(root, rails, paths):
    """The style rules that take the side bars away, so the page lays itself out on the full width with its own CSS:
    the bar hidden, the track it had in a grid closed, the room kept for it taken back."""
    css, at = [], lambda n: paths.get(str(n.i)) or paths.get(n.i)
    for n, side, holds in rails:
        p, up = at(n), n.up
        if not p:
            continue
        keep = holds == "filters"
        css.append(p + (" { position: static !important; width: auto !important; height: auto !important; min-height: 0 !important; "
                        "display: flex !important; flex-wrap: wrap !important; gap: 24px !important; background: transparent !important; "
                        "border: 0 !important; float: none !important; }" if keep else " { display: none !important; --pbik-gone: 1; }"))
        pu = at(up) if up is not None else None
        tracks = re.findall(r"[\d.]+px", up.s.get("gt") or "") if up is not None and up.s["d"] == "grid" else []
        if pu and keep and up.s["d"] in ("grid", "flex"):
            css.append(f"{pu} {{ display: block !important; }}")
        elif pu and len(tracks) >= 2:
            left = tracks[1:] if side == "left" else tracks[:-1]
            css.append(f"{pu} {{ grid-template-columns: {' '.join('minmax(0, ' + t[:-2] + 'fr)' for t in left)} !important; "
                       "grid-template-areas: none !important; }")
            css += [f"{at(k)} {{ grid-area: auto !important; grid-column: auto !important; }}" for k in up.kids if k is not n and at(k)]
        for m in [root] + [m for m in root.below() if m.w > root.w * 0.4 and m is not n]:      # room kept for a fixed bar
            mp = "body" if m is root else at(m)
            pad = m.s["pa"][3] if side == "left" else m.s["pa"][1]
            if mp and n.w > 24 and abs(pad - n.w) <= n.w * 0.35:
                css.append(f"{mp} {{ padding-{side}: 32px !important; }}")
            if mp and n.w > 24 and side == "left" and abs(m.s.get("ml", 0) - n.w) <= n.w * 0.35:
                css.append(f"{mp} {{ margin-left: 0 !important; width: auto !important; max-width: none !important; }}")
    return "\n".join(css)


# ---------------------------------------------------------------- reading a file
def edge():
    d = str(KIT / "design" / "scripts")
    if d not in sys.path:
        sys.path.insert(0, d)
    import edge_page
    return edge_page


def can_render():
    """(True, None) when a browser on this computer can draw the wireframe, else (False, why)."""
    if os.environ.get("PBIK_NO_BROWSER"):
        return False, "the browser is turned off (PBIK_NO_BROWSER)"
    try:
        ok = edge().available()
    except ImportError as x:
        return False, f"the kit's browser helper is missing ({x})"
    return (True, None) if ok else (False, "Edge and Chrome weren't found on this computer")


def inject(html, extra_css=""):
    """The page with the reader's hook before its own scripts, and the house rules' styles after its own."""
    from . import wirejs as J
    m = re.search(r"<head[^>]*>", html, re.I) or re.search(r"<html[^>]*>", html, re.I) or re.match(r"\s*<!doctype[^>]*>", html, re.I)
    html = html[:m.end()] + J.HOOK + html[m.end():] if m else J.HOOK + html
    if extra_css:
        style = f"<style id='pbik-rules'>{extra_css}</style>"
        k = html.lower().rfind("</head>")
        html = html[:k] + style + html[k:] if k >= 0 else html + style
    return html


def ask(page, w, h, base=None, offline=False, states=True):
    from . import wirejs as J
    s = J.snap(states=states)
    i = page.lower().rfind("</body>")
    raw = json.loads(edge().ask(page[:i] + s + page[i:] if i >= 0 else page + s, w, h, base=base, offline=offline))
    if raw.get("error"):
        raise WireError("the wireframe's own script stopped the reading: " + raw["error"].splitlines()[0])
    return raw


def page_width(raw, root):
    """The width the wireframe was drawn for: its own fixed width when it has one, else the whole window."""
    if raw["scrollWidth"] > raw["width"] + 8:
        return int(math.ceil(raw["scrollWidth"]))
    u = union([m.box for m in root.below() if m.drawn and m.w > 2 and m.h > 2 and m.w < raw["width"] * 0.995 and (
        (m.fill() and far(m.fill(), m.back) > 2) or m.edge() or m.text or m.tag in ("svg", "canvas", "table", "img"))])
    if not u or u[2] >= raw["width"] * 0.9 or any(
            m.drawn and m.w >= raw["width"] * 0.95 and m.fill() and far(m.fill(), root.fill() or (255, 255, 255, 1)) > 4 and m.h < raw["height"] * 0.8
            for m in root.below()):
        return raw["width"]
    side = min(u[0], raw["width"] - u[0] - u[2])
    return int(round(max(u[2] + 2 * min(max(side, 0), 48), 640)))


def rendered(path, side_nav, offline, html):
    """Read the page as drawn -> (the final reading, the page shown, width, height, side bars taken away, the window its
    content sits in when a bar's room could not be closed)."""
    base, page = path.parent, inject(html)
    raw = ask(page, VIEW_W, VIEW_H, base, offline, states=False)
    root, _ = tree(raw["nodes"])
    W = page_width(raw, root)
    if W != VIEW_W:
        raw = ask(page, W, VIEW_H, base, offline, states=False)
        root, _ = tree(raw["nodes"])
    removed = []
    rails = [] if side_nav else find_rails(root, W, VIEW_H)
    if rails:
        removed = [{"side": s, "holds": h, "width": round(n.w), "items": [m.words() for m in n.walk() if m.tag == "a" and m.words()][:12]}
                   for n, s, h in rails]
        page = inject(html, rail_css(root, rails, raw["paths"]))
        raw = ask(page, W, VIEW_H, base, offline, states=False)
    H = int(max(math.ceil(raw["scrollHeight"]), 400))
    for _ in range(2):                               # a part sized from the window may grow with it: once more
        raw = ask(page, W, H, base, offline)
        if raw["scrollHeight"] <= H + 4:
            break
        H = int(math.ceil(raw["scrollHeight"]))
    root, _ = tree(raw["nodes"])
    low = max([m.y + m.h for m in root.below() if m.drawn and m.h > 0 and m.h < H * 0.9 and (
        m.text or m.tag in ("svg", "canvas", "table", "img") or m.edge() or (m.fill() and far(m.fill(), m.back) > 4))] or [H])
    if low < H - 48:
        H = int(math.ceil(low + 32))
    return raw, page, W, H, removed, leftover(root, W, removed) if removed else None


def leftover(root, W, removed):
    """When the room a side bar left could not be closed by the page's own layout: the window (x0, x1) its content sits
    in. None when the content already fills the page."""
    u = union([m.box for m in root.below() if m.drawn and m.w > 2 and m.h > 2 and (m.text or m.tag in ("svg", "canvas", "table") or
                                                                                  (m.edge() and m.w < W * 0.95))])
    if not u:
        return None
    l_, r_ = u[0], W - u[0] - u[2]
    edge_ = max(min(l_, r_), 0)
    for x in removed:
        gap = l_ - r_ if x["side"] == "left" else r_ - l_
        if gap > max(40, x["width"] * 0.5):
            return [u[0] - edge_, u[0] + u[2] + edge_]
    return None


def read(path, side_nav=True, offline=False, picture=None, static=False):
    """An HTML wireframe -> its spec. `picture`: where to save the reference image. `side_nav=False`: the "no side
    navigation" rule (the bar is taken away before the page is measured)."""
    path = pathlib.Path(path)
    html = path.read_text(encoding="utf-8", errors="replace")
    ok, why = can_render()
    if ok and not static:
        try:
            raw, page, W, H, removed, window = rendered(path, side_nav, offline, html)
        except (RuntimeError, OSError, ValueError, WireError, SystemExit) as e:
            why = f"the browser couldn't draw it ({str(e).splitlines()[0][:160]})"
        else:
            spec = from_raw(raw, W, H, removed)
            spec.update({"source": path.name, "mode": "rendered", "precision": PRECISE})
            if window:
                stretch(spec, window)
            if picture:
                edge().picture(page, picture, W, H, base=path.parent, offline=offline)
                spec["picture"] = pathlib.Path(picture).name
            return spec
    from . import wirestatic as WS
    return WS.read(path, html, why or "asked for", side_nav=side_nav)


def from_raw(raw, W, H, removed=(), rails_gone=False):
    """The page script's answer (or the plain-file reading in the same form) -> the spec."""
    root, _ = tree(raw["nodes"])
    bg = root.fill() or (255, 255, 255, 1.0)
    for n in root.below():                           # a wrapper that covers the page is the page's own colour
        if n.drawn and n.w >= W * 0.98 and n.h >= H * 0.9 and n.fill():
            bg = n.fill()
    rd = Reader(root, W, H)
    for n, side, holds in [] if removed or rails_gone else find_rails(root, W, H):
        if holds != "filters":
            links = [m for m in n.walk() if m.words() and (m.tag == "a" or m.role() in ("link", "menuitem", "tab"))] or \
                [m for m in n.walk() if m.tag in ("button", "li") and m.words()]
            rd.add("rail", n.box, n, side=side, items=[m.words() for m in links][:14], font=font_of(textual(links[0])) if links else None,
                   on=next((i for i, m in enumerate(links) if m.fill() and far(m.fill(), m.back) > 4), None))
            rd.take(n)
    els = rd.read()
    panels = []
    for st in raw.get("states") or []:
        top, _ = tree(st["nodes"], back=bg)
        if top is None or top.w < 40 or top.h < 30:
            continue
        opener = next((e for e in els if e.get("_n") is not None and any(m.i == st["opener"] for m in e["_n"].walk())), None)
        listy = top.role() in ("listbox", "menu", "tooltip") or top.tag in ("ul", "ol") or \
            (opener is not None and opener["kind"] in ("dropdown", "search", "date"))
        if listy or (st["how"] == "forced" and top.w * top.h < W * H * 0.006) or re.search(r"tooltip|toast|backdrop", top.cls, re.I):
            if opener is not None and opener["kind"] == "dropdown" and not opener.get("options"):
                opener["options"] = [m.words() for m in top.walk() if m.text][:40]
            continue
        kids = Reader(top, W, H, area=top.w * top.h * 6, panel=True).read()
        kids = [k for k in kids if k.get("_n") is not top]
        p = {"kind": "hidden", "x": top.x, "y": top.y, "w": top.w, "h": top.h, "_n": top, "style": {**style_of(top), "fill": hexof(top.fill() or bg)}, "_opener": opener,
             "opened": st["how"], "_closer": st["closer"],
             "title": next((k["text"] for k in kids if k["kind"] == "heading"), None) or top.id or "Panel"}
        panels.append((p, kids))
    return finish(els, panels, W, H, hexof(bg), raw, removed)


def finish(els, panels, W, H, bg, raw, removed):
    sure = [e["chart"] for e in els if e["kind"] == "chart" and not e.get("unsure")]
    for e in els:                                    # a drawing that couldn't be read: most likely like its neighbours
        if e["kind"] == "chart" and e.get("unsure") and sure:
            e["chart"] = max(sorted(set(sure)), key=sure.count)
    """Reading order, keys, and which card or panel holds what; the private parts taken out."""
    out = read_order(els)
    for p, kids in panels:
        out += [p] + read_order(kids)
    for k, e in enumerate(out, 1):
        e["key"] = f"E{k:02d}"
    for group, p in [(els, None)] + [(kids, p) for p, kids in panels]:
        cards = [b for b in group if b["kind"] in ("panel", "band")]
        for e in group:
            if p:
                e["state"] = p["key"]
            hold = [b for b in cards if b is not e and inside(e, b) and b["w"] * b["h"] > e["w"] * e["h"]]
            if hold:
                e["in"] = min(hold, key=lambda b: b["w"] * b["h"])["key"]
        if p:
            if p.get("_opener"):
                p["opener"], p["_opener"]["does"] = p["_opener"]["key"], "open"
            close = next((k for k in group if k.get("_n") is not None and any(m.i == p["_closer"] for m in k["_n"].walk())), None) or \
                next((k for k in group if k.get("does") == "close"), None)
            if close is not None:
                p["closer"], close["does"] = close["key"], close.get("does") or "close"
    fonts = [e["font"]["family"] for e in out if e.get("font")]
    for e in out:
        for k in [k for k in e if k.startswith("_")]:
            del e[k]
    return {"version": 1, "page": {"width": W, "height": H, "background": bg, "title": raw.get("title") or "",
                                   "font": max(set(fonts), key=fonts.count) if fonts else "Segoe UI"},
            "elements": [{"key": e["key"], **e} for e in out], "removed": list(removed),
            "features": [f for f, on in (("hover-only content", raw.get("hover")), ("responsive breakpoints", raw.get("media"))) if on],
            "notes": []}


def inside(e, b, tol=3):
    return e is not b and b["x"] - tol <= e["x"] and b["y"] - tol <= e["y"] and b["x"] + b["w"] + tol >= e["x"] + e["w"] and \
        b["y"] + b["h"] + tol >= e["y"] + e["h"]


def read_order(els):
    """Top to bottom in rows, left to right in a row; what a card holds comes right after the card."""
    cards = sorted([e for e in els if e["kind"] == "panel"], key=lambda e: e["w"] * e["h"])
    host = {}
    for e in els:
        h = next((c for c in cards if inside(e, c) and c["w"] * c["h"] > e["w"] * e["h"]), None)
        host.setdefault(id(h) if h is not None else None, []).append(e)

    def lay(items):
        lead = sorted([e for e in items if e["kind"] in ("rail", "band")], key=lambda e: (e["kind"] != "band", e["x"]))
        rows = []
        for e in sorted([e for e in items if e["kind"] not in ("rail", "band")], key=lambda e: (e["y"], e["x"])):
            if rows and e["y"] < rows[-1][0]["y"] + rows[-1][0]["h"] / 2:
                rows[-1].append(e)
            else:
                rows.append([e])
        out = []
        for e in lead + [e for r in rows for e in sorted(r, key=lambda e: (e["x"], e["y"]))]:
            out += [e] + lay(host.get(id(e), []))
        return out
    return lay(host.get(None, []))


def stretch(spec, window):
    """Content that kept a removed bar's empty room: its window (x0, x1) stretched to the whole page width."""
    x0, x1 = window
    k = spec["page"]["width"] / max(x1 - x0, 1)

    def fix(b):
        b[0], b[2] = round((b[0] - x0) * k, 1), round(b[2] * k, 1)
    for e in spec["elements"]:
        b = [e["x"], 0, e["w"], 0]
        fix(b)
        e["x"], e["w"] = b[0], b[2]
        for p in ("body", "field"):
            if e.get(p):
                fix(e[p])
        for p in ("value", "label", "delta", "benchmark", "title", "subtitle"):
            if isinstance(e.get(p), dict) and e[p].get("box"):
                fix(e[p]["box"])
        if e.get("chip"):
            e["chip"]["x"] = [round((x - x0) * k, 1) for x in e["chip"]["x"]]
    spec["page"]["window"] = [round(x0, 1), round(x1, 1)]
    spec["notes"].append("The side bar's room was closed by stretching the content to the full width.")


def blanked(spec):
    """The spec of a guarded project's wireframe: its sample numbers as zeros of the same shape ("84.2%" -> "00.0%"), so
    how a number is written is kept and the number isn't. Years stay (they are headings and choices)."""
    def zero(t):
        return t if re.fullmatch(r"\s*(19|20)\d\d\s*", t) else re.sub(r"\d", "0", t)
    out = json.loads(json.dumps(spec))
    for e in out["elements"]:
        for k in ("value", "delta", "benchmark"):
            if isinstance(e.get(k), dict) and e[k].get("text"):
                e[k]["text"] = zero(e[k]["text"])
            elif isinstance(e.get(k), str):
                e[k] = zero(e[k])
        for c in e.get("columns") or [] if isinstance(e.get("columns"), list) else []:
            if c.get("sample"):
                c["sample"] = zero(c["sample"])
    return out


def save(spec, out):
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def lines(spec):
    """What was read, in plain words."""
    n = {}
    for e in spec["elements"]:
        w = f"{e['chart']} chart" if e["kind"] == "chart" else WORDS.get(e["kind"], e["kind"])
        n[w] = n.get(w, 0) + 1
    p = spec["page"]
    plural = lambda w, c: w if c == 1 else (w + "es" if w.endswith(("x", "s")) else w.replace("table with", "tables with", 1) if  # noqa: E731
                                            w.startswith("table with") else w + "s")
    out = [f"Read the wireframe: {len(spec['elements'])} parts on a page {p['width']} x {p['height']} ("
           + ", ".join(f"{c} {plural(w, c)}" for w, c in n.items()) + ").", f"How: {spec['precision']}."]
    for r in spec.get("removed") or []:
        out.append(f"Rule 'no side navigation': took away the {r['side']} side bar ({r['width']} px wide"
                   + (f", {len(r['items'])} links" if r.get("items") else "") + (", its filters kept in a row" if r["holds"] == "filters" else "")
                   + "); the content uses the full width.")
    return out + spec.get("notes", [])


def files(root, html, out="design/specs/wireframe"):
    """Where a wireframe's spec and reference picture go: (spec file, picture file)."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", pathlib.Path(html).stem).strip("-").lower() or "wireframe"
    d = pathlib.Path(root) / out
    return d / f"{stem}.spec.json", d / f"{stem}.reference.png"


def command(args):
    html = pathlib.Path(args.html)
    if not html.is_file():
        print("pbik: that wireframe isn't there", file=sys.stderr)
        return 2
    sf, pf = files(".", html, args.out)
    spec = read(html, picture=pf, static=args.static)
    save(spec, sf)
    for ln in lines(spec):
        print(ln)
    return 0
