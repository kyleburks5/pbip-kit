"""v1.13.23 (B1 to B5): the review and polish loop inside every build (`pbik build`, `pbik synth run`), never a step an agent
or a prompt can leave out.

    build -> check -> show it in Desktop -> picture -> compare with the wireframe -> polish score -> fix the top issues

up to ROUNDS times, until the comparison reaches 90% and the score 7, or nothing is left the kit can fix by itself: what
remains is then listed with a reason each. Every step says whether it ran, or was skipped and why (`Steps`): the summary
can't leave one out, because the loop starts with all of them marked "not reached".

A fix is kept only when it helps: likeness and polish both hold, and one of them gains more than noise (`better`).
Anything else, a build that refuses it and a check that breaks down after it included, is taken back, and said.

Desktop: every write of the report and everything done to a window goes through the one gate (deskgate.check): with
unsaved changes there, or no clear answer, the steps stop with its words. A Desktop that marks a report unsaved by itself on
opening gets one look per run; the person saves there, and the next step goes on from that (`note_saved`).

A fix on trial is on record (`TRIAL`) until it is kept or taken back, and so is a page shown fitted for a picture (`VIEW`),
so a build stopped in the middle of one, by the gate or from outside, is noticed by the next step, which puts it back
(`recover`).
The bridge is used while the report is on made-up data; on a guarded project that went live, dataclass_.guard refuses it
(the bridge is then off).
Tests never start Desktop: they pass a stand-in (`desk`), or get "a test run never opens Desktop".
"""
import contextlib, copy, hashlib, io, json, pathlib, re, time

from . import desktop as DK, deskgate as DG, fidelity as FD, score as SC

ROUNDS = 5
GAIN = {"likeness": 0.5, "polish": 1}                    # less than this is noise, not a better report
CLOSE = DK.UNSAVED
STEPS = (("wireframe", "Read the wireframe"), ("build", "Build"), ("check", "Check the files"), ("desktop", "Show it in Desktop"),
         ("picture", "Take a picture of the page"), ("compare", "Compare with the wireframe"), ("score", "Polish score"), ("fix", "Fix the top issues"))
REVIEW = "design/reviews"
STATE = ".pbik/review.json"
SHOWN = ".pbik/desktop-shown.json"                       # the files the window shows
TRIAL, TRIAL_COPY = ".pbik/fix-trial.json", ".pbik/fix-trial.layout.json"
VIEW = ".pbik/page-view.json"                            # a page's own view while it is shown fitted for a picture


class DeskStop(Exception):
    """Desktop can't be used now: the plain reason. `close`: the person has to do something there first (`say`).
    `marked`: Desktop marked the report unsaved by itself on opening; a picture taken in it still counts."""
    marked = False

    def __init__(self, why, close=False, say=None):
        super().__init__(why)
        self.why, self.close, self.say = why, close, (say or CLOSE) if close else None


class Steps:
    def __init__(self):
        self.state = {k: ("skipped", "not reached") for k, _ in STEPS}

    def ran(self, k, what="done"):
        self.state[k] = ("ran", what)

    def skip(self, k, why):
        self.state[k] = ("skipped", why)

    def lines(self):
        out = []
        for k, name in STEPS:
            how, what = self.state[k]
            out.append(f"  {name}: " + (what if how == "ran" else f"skipped ({what})"))
        return out


# ---------------------------------------------------------------- Desktop
class Desk:
    """The kit's own Desktop window, through the Desktop Bridge."""

    def ready(self, root):
        """The reason Desktop can't be used at all for this project, or None."""
        from . import dataclass_ as DC, desktop as D, versions as V
        why = DC.guard(root, "screenshot")
        if why:
            return why
        if DC.under_test():
            return "a test run never opens Desktop"
        if D.desktop_pids():
            return None
        if (DC.bind_state(root) or {}).get("mode") == "live":
            return "the report is on the live model and isn't open in Desktop"
        if not V.detect_desktop():
            return "Power BI Desktop isn't on this computer"
        return None

    def _quiet(self, fn, *a, **kw):
        """Run a desktop.py step; its "stop here" (SystemExit) becomes a DeskStop in its own words."""
        from . import desktop as D
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                return fn(*a, **kw)
        except DG.Stop as e:
            raise DeskStop(e.why if e.said == DG.SAVED else "Desktop has unsaved changes, or didn't say" if e.why else "Desktop has unsaved changes",
                           close=True, say=e.said)
        except SystemExit as e:
            said = next((x for x in buf.getvalue().splitlines() if x.strip() and not x.startswith("[raw]")), "Desktop didn't answer")
            if e.code == D.DIRTY:
                raise DeskStop("Desktop has unsaved changes", close=True)
            raise DeskStop(said.strip()[:200])
        except (OSError, ValueError, RuntimeError) as e:
            raise DeskStop(f"Desktop didn't answer ({str(e)[:120]})")

    def _open(self, root, report):
        from . import desktop as D
        pbip = pathlib.Path(report).with_suffix(".pbip")
        code, said = self._quiet(D.open_report, root, pbip)
        if code == 4:
            stop = DG.is_stop(said[-1])
            raise DeskStop("Desktop has unsaved changes" if stop else "Desktop is open with a window I didn't open", close=True,
                           say=said[-1] if stop else D.OTHER)
        if code:
            raise DeskStop(said[-1])
        self.fitted = False
        self._quiet(D.with_numbers, root, pbip, report)

    def _reopen(self, root, report, between=None):
        """The kit's safe close (it refuses any unsaved changes this step didn't make itself), then open again. `between`: a
        change to the files that has to wait until the window is safely closed."""
        from . import desktop as D
        pid = D.own_pid(root)
        why = self._quiet(D.close, root, report)
        if why:
            raise DeskStop("Desktop has unsaved changes" if DG.is_stop(why) else why, close=True, say=why if DG.is_stop(why) else D.OTHER)
        self._quiet(D.gone, pid)
        if between:
            between()
        self._open(root, report)

    fitted = False                                       # the window shows the page fitted, for a canvas picture

    def show(self, root, report):
        """Make Desktop show the files as they are now: opened, reloaded, or (report.json or the theme changed: a reload
        doesn't apply those) closed and opened again. Raises DeskStop: with unsaved changes there, nothing is touched."""
        from . import desktop as D
        from .synth import read_json, write_json
        self.used = True
        root, report = pathlib.Path(root), pathlib.Path(report)
        mark = root / SHOWN
        now = {"files": D.files_hash(report), "fixed": fixed_hash(report)}
        pids, was = D.desktop_pids(), read_json(mark) or {}
        if not pids:
            self._open(root, report)
        else:
            rec, pbip = read_json(D.record_file(root)) or {}, report.with_suffix(".pbip")
            if len(pids) != 1:
                self._quiet(DG.check, report, DG.TOUCH)  # edits in the window that has this report are said first
                raise DeskStop("more than one Desktop window is open", close=True, say=D.OTHER)
            mine, ours = rec.get("pid") == pids[0], pids[0] in D._RUN
            if D.marked_itself(pids[0]) and rec.get("files") == now["files"] and any(D.dirty_flag(s) for _, s in self._quiet(DG.check, report, DG.LOOK)):
                return                                   # it marked itself on opening and shows these files: only looked at
            st = dict(self._quiet(DG.check, report, DG.TOUCH)).get(pids[0])
            if st is None or D.shows(st, pbip) is None and not mine:
                raise DeskStop("Desktop is open with a window I didn't open", close=True, say=D.OTHER)
            if note_saved(root, report, st):
                rec, was = read_json(D.record_file(root)) or {}, read_json(mark) or {}
            if was.get("pid") == pids[0] and was.get("files") == now["files"] or was.get("pid") != pids[0] and rec.get("files") == now["files"]:
                if mine and rec.get("numbers") != pids[0] and D.needs_numbers(pbip):      # it shows these files already; a picture needs the bar gone
                    if ours:
                        self._quiet(D.with_numbers, root, pbip, report)
                    else:                                # its mark could not be told from a person's there
                        self._reopen(root, report)
            elif was.get("fixed") != now["fixed"] or D.needs_numbers(pbip) or mine and not ours:
                if not mine:                             # a window the person opened is theirs to close
                    raise DeskStop("Desktop has to open the report again to show this build, and I didn't open that window", close=True, say=D.OTHER)
                self._reopen(root, report)
            else:
                self._quiet(D.reload, report=report, root=root, tidy=False)
        write_json(mark, {"pid": (D.desktop_pids() or [None])[0], **now})

    def shoot(self, root, report, page, out):
        """A picture of the page -> "page" (exact) or "canvas" (the visible canvas, where this Desktop has no page-exact
        capture: the page then has to fit the window, so its view is set to fit the page for the picture; Desktop takes
        a page's view only when it opens the report, not on a reload: seen in 2.160)."""
        from . import desktop as D
        region = f"0,0,{page['width']:g},{page['height']:g}"
        if self.fitted:                                  # a second look at the same window
            self._quiet(D.capture, page["name"], out, None)
            return "canvas"
        how = self._quiet(D.capture, page["name"], out, region)
        if how == "canvas" and page.get("view") != "FitToPage" and self._record(root).get("opensClean"):
            before = page["file"].read_bytes()
            d = json.loads(before.decode("utf-8"))
            d["displayOption"] = "FitToPage"
            view = pathlib.Path(root) / VIEW
            from .synth import write_json
            write_json(view, {"page": rel(root, page["file"]), "was": before.decode("utf-8")})
            changed = []

            def fit():
                self._quiet(page["file"].write_text, json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
                changed.append(1)
                D.mark_built(root, report)
            try:
                self._reopen(root, report, fit)
                self.fitted = True
                self._quiet(D.capture, page["name"], out, None)
            finally:
                if changed:
                    self._quiet(page["file"].write_bytes, before)  # stopped here: `recover` puts it back
                    D.mark_built(root, report)
                view.unlink(missing_ok=True)
        return how

    used = False                                         # nothing is asked of Desktop before `show`
    closed = False                                       # this run closed its own window: `finish` opens it fresh

    def done(self, root, report):
        """The end of a picture: the kit's own marks are closed away. Any other unsaved mark stops the steps."""
        from . import desktop as D
        pids = D.desktop_pids()
        if not self.used or not pids:
            return
        self.reopens = (self._record(root)).get("opensClean") or False
        pid = D.own_pid(root) or pids[0]
        marked = D.marked_itself(pid)
        if self.fitted:
            self.fitted = False                          # it holds the fitted page, which the files don't
            why = self._quiet(D.close, root, report)
            how = "edited" if why else "closed"
            if not why:
                self._quiet(D.gone, pid)
        else:
            try:
                how, why = self._quiet(D.settle, root, report, reopen=False)
            except DeskStop as e:                        # no answer is never "clean"
                raise DeskStop(e.why, close=True, say=e.say or DG.NO_ANSWER + " " + CLOSE)
        self.closed = self.closed or how == "closed"
        if how == "edited":
            e = DeskStop("Desktop has unsaved changes" if DG.is_stop(why) else why, close=True, say=why if DG.is_stop(why) else D.OTHER)
            e.marked = marked
            raise e

    reopens = False

    def _record(self, root):
        from . import desktop as D
        from .synth import read_json
        return read_json(D.record_file(root)) or {}

    def finish(self, root, report):
        """The end of the run: the report open again with "unsaved: no", where this Desktop opens it clean; else Desktop
        stays closed. Returns the plain line for the summary, or None when Desktop wasn't closed here."""
        from . import desktop as D
        if not self.closed or D.desktop_pids():
            return None
        if self.reopens:
            code, _ = self._quiet(D.open_report, root, pathlib.Path(report).with_suffix(".pbip"))
            if code == 0:
                how, said = self._quiet(D.settle, root, report)
                if how == "edited":
                    raise DeskStop("Desktop has unsaved changes" if DG.is_stop(said) else said, close=True, say=said)
                return said
        return "Desktop is closed. Say \"open my report\" to look at it."

    def wait(self, seconds):
        time.sleep(seconds)


class NoDesk(Desk):
    """No Desktop in this run, and the reason."""

    def __init__(self, why):
        self.why = why

    def ready(self, root):
        return self.why


def note_saved(root, report, st):
    """After a person saved in the kit's window (it was unsaved, now it isn't): what it shows is what the files hold, so
    the next step goes on from there instead of taking the saved files for a change it doesn't know. True when noted."""
    from .synth import read_json, write_json
    root, pids = pathlib.Path(root), DK.desktop_pids()
    if not DK.is_mine(root, pids) or DK.dirty_flag(st) is not False:
        return False
    rec, shown = read_json(DK.record_file(root)) or {}, read_json(root / SHOWN) or {}
    files = DK.files_hash(report)
    known = {rec.get("files"), rec.get("built")} | ({shown.get("files")} if shown.get("pid") == pids[0] else set())
    if files in known:                                   # the files are the kit's: nothing was written by a save
        return False
    write_json(DK.record_file(root), {**rec, "state": DK.normalise(st), "files": files})
    write_json(root / SHOWN, {"pid": pids[0], "files": files, "fixed": fixed_hash(report)})
    return True


def fixed_hash(report):
    """The files a reload in Desktop doesn't apply: report.json and the registered files (the theme, pictures)."""
    h, rep = hashlib.sha1(), pathlib.Path(report)
    for f in [rep / "definition" / "report.json", *sorted((rep / "StaticResources").rglob("*"))]:
        if f.is_file():
            h.update(f.name.encode("utf-8") + f.read_bytes())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- the wireframe
def find_wireframe(root, layout):
    """(html path, None) or (None, why): the one the layout was made from, else the only HTML page in the Reference folder."""
    root, w = pathlib.Path(root), layout.get("wireframe")
    if w is False:                                       # a page of its own beside the report (/smoke's)
        return None, "this page isn't made from a wireframe"
    if isinstance(w, dict) and w.get("source"):
        f = pathlib.Path(w["source"])
        f = f if f.is_absolute() else root / f
        return (f, None) if f.is_file() else (None, f"the wireframe {f.name} isn't there any more")
    found = [f for d in root.iterdir() if d.is_dir() and d.name.lower() in ("reference", "references")
             for f in sorted(d.rglob("*")) if f.suffix.lower() in (".html", ".htm")] if root.is_dir() else []
    if not found:
        return None, "there is no HTML wireframe to compare with"
    if len(found) > 1:
        return None, f"there are {len(found)} HTML pages in the Reference folder and the plan doesn't say which one it follows"
    return found[0], None


def wire_spec(root, layout):
    """(spec, reference picture or None, html, None) or (None, None, None, why). Read again only when the page is newer."""
    from . import dataclass_ as DC, houserules as HR, wireread as WR
    html, why = find_wireframe(root, layout)
    w = layout.get("wireframe") if isinstance(layout.get("wireframe"), dict) else {}
    root = pathlib.Path(root)
    if not html:
        sf = root / w["spec"] if w.get("spec") else None     # the page is gone, what was read from it isn't
        if not (sf and sf.is_file()):
            return None, None, None, why
        pf = sf.with_name(sf.name.replace(".spec.json", ".reference.png"))
        return json.loads(sf.read_text(encoding="utf-8")), pf if pf.is_file() else None, None, None
    sf, pf = WR.files(root, html)
    if not sf.is_file() or sf.stat().st_mtime < html.stat().st_mtime:
        try:
            spec = WR.read(html, side_nav="no-side-nav" not in HR.on(root), picture=pf)
        except Exception as e:                           # noqa: BLE001  a page the reader can't read never stops a build
            return None, None, None, f"the wireframe couldn't be read ({str(e)[:120]})"
        WR.save(WR.blanked(spec) if DC.made_up_only(root) else spec, sf)
    spec = json.loads(sf.read_text(encoding="utf-8"))
    return spec, pf if pf.is_file() else None, html, None


# ---------------------------------------------------------------- fixes
STEP_DOWN = {"grid.rowPadding": 1}
TEXT_PROPS = ("columnHeaders.fontSize", "values.fontSize", "rowHeaders.fontSize", "subTotals.fontSize")
NOT_MINE = ("id", "page", "name", "action", "selection", "filters", "notes", "tabOrder", "interactions")


class NoA11y:
    """The same findings without the accessibility warnings: one check of the files a round, not three."""

    def __init__(self, found):
        self.errors, self.warnings = found.errors, [w for w in found.warnings if "a11y: " not in w]


def new_id(layout, v):
    """A visual whose type changes gets a new ID (layout-schema.md): the old one is retired, what named it follows."""
    old, new = v["id"], next_id(layout, v.get("page") or "P1")

    def walk(x):
        if isinstance(x, dict):
            return {new if k == old else k: walk(y) for k, y in x.items()}
        if isinstance(x, list):
            return [walk(y) for y in x]
        return new if x == old else x
    retired = list(layout.get("retired") or [])
    for k in list(layout):
        if k not in ("retired", "visuals"):
            layout[k] = walk(layout[k])
    for o in layout["visuals"]:
        after = walk(dict(o))
        o.clear()
        o.update(after)
    layout["retired"] = retired + [old]
    return new


def next_id(layout, page):
    n = [int(m.group(1)) for x in [v.get("id") for v in layout.get("visuals") or []] + list(layout.get("retired") or [])
         if (m := re.match(rf"{re.escape(page)}-V(\d+)$", str(x)))]
    return f"{page}-V{max(n, default=0) + 1:02d}"


def fresh_of(root, spec, layout):
    """{wireframe part: [visuals]} the way the wireframe asks for them, with the fields the model has for them."""
    from . import wirelayout as WL
    page = next((v.get("page") for v in layout.get("visuals") or [] if v.get("wire")), None) or next(iter(layout.get("pages") or {}), "P1")
    lay = WL.make(copy.deepcopy(spec), WL.contract_of(pathlib.Path(root), None), WL.given_fields(root), page=page)
    html, _ = find_wireframe(root, layout)
    if html:                                             # what wirelayout.from_file adds: the link and the theme
        from . import wireread as WR
        from .synth import write_json
        sf, _ = WR.files(root, html)
        tf = sf.with_name(sf.name.replace(".spec.json", ".theme.json"))
        if not tf.is_file():
            write_json(tf, WL.theme_of(root, lay))
        lay["theme"] = rel(root, tf)
        lay["wireframe"].update({"source": rel(root, html), "spec": rel(root, sf)})
    by = {}
    for v in lay["visuals"]:
        by.setdefault(v["wire"], []).append(v)
    return by, lay


def fix(root, layout, res, spec, tried, most=None):
    """Change the layout towards the wireframe for the costliest differences that have no known limit. Returns
    [what was done] (empty: nothing left the kit can do by itself)."""
    wired = any(v.get("wire") for v in layout.get("visuals") or [])
    most = most or (8 if wired else 40)                  # a page drawn by hand may need most of it made again
    done, by_id = [], {v["id"]: v for v in layout.get("visuals") or []}
    todo = [d for d in res["differences"] if d["check"] != "extra" and not d["reason"] and (d["key"], d["check"]) not in tried][:most]
    if not todo:
        return done
    try:
        fresh, lay = fresh_of(root, spec, layout)
    except Exception:                                    # noqa: BLE001  no contract, a hand-made spec: nothing to copy from
        fresh, lay = {}, {}
    swapped, ids = set(), {}                             # ids: the fresh layout's ID -> the one in this layout
    for p in res["parts"]:                               # a page drawn by hand: from now on linked to the wireframe
        mine = [by_id[i] for i in p["ids"] if i in by_id]
        for v, n in paired(mine, fresh.get(p["key"]) or []):
            if v is not None:
                v.setdefault("wire", p["key"])
                ids[n["id"]] = v["id"]

    def add(n):
        v = dict(n, id=next_id(layout, n["page"]))
        layout.setdefault("visuals", []).append(v)
        ids[n["id"]] = v["id"]
        return v["id"]
    for d in todo:
        tried.add((d["key"], d["check"]))
        new, mine = fresh.get(d["key"]) or [], [by_id[i] for i in d["ids"] if i in by_id]
        if d["check"] == "whole":
            said = [x for v in mine for _ in range(1 + sum(1 for k in tried if k[0] == "steps")) for x in shrink(v)]
            done += said
            if said:
                tried.discard((d["key"], "whole"))       # one step at a time: the next round may take another
        elif d["check"] == "filled" or not new or d["key"] in swapped:
            continue
        elif d["check"] == "missing":
            done += [f"{add(n)}: added {d['name']}, which was missing" for n in new]
        elif d["check"] == "place" and len(mine) == len(new):
            for v, n in paired(mine, new):
                if v is not None and [v.get(x) for x in "xywh"] != [n[x] for x in "xywh"]:
                    v.update({x: n[x] for x in "xywh"}, snap=False)
                    done.append(f"{v['id']}: moved to the wireframe's place")
        else:
            for v, n in paired(mine, new):
                if v is None:
                    done.append(f"{add(n)}: added a part of {d['name']}, which was missing")
                    continue
                keep = {k: v[k] for k in NOT_MINE if k in v}
                if v.get("type") == n.get("type") and v.get("bindings") and not (d["check"] == "words" and n.get("bindings")) \
                        or not n.get("bindings") and v.get("bindings"):
                    keep["bindings"] = v["bindings"]
                after, was = {**n, **keep}, v.get("type")
                if after != v:
                    v.clear()
                    v.update(after)
                    told = f"{v['id']}: made again from the wireframe ({d['what']})"
                    if was != v.get("type"):
                        old = v["id"]
                        told = f"{new_id(layout, v)}: replaces {old}, made again from the wireframe ({d['what']})"
                        ids[n["id"]] = v["id"]
                    done.append(told)
            swapped.add(d["key"])
    if done and lay:
        done += page_of(layout, lay, ids)
    if done and lay.get("tokens"):
        t = layout.setdefault("tokens", {})
        for k, x in lay["tokens"].items():
            t[k] = {**x, **(t.get(k) or {})} if isinstance(x, dict) else t.get(k, x)
    return list(dict.fromkeys(done))


def paired(mine, new):
    """[(this layout's visual or None, the fresh one)]: the same type first, then in order."""
    left, out = list(mine), []
    for n in new:
        v = next((x for x in left if x.get("type") == n.get("type")), None)
        if v is not None:
            left.remove(v)
        out.append([v, n])
    for pair in out:
        if pair[0] is None and left and len(mine) >= len(new):
            pair[0] = left.pop(0)
    return [tuple(x) for x in out]


def page_of(layout, lay, ids):
    """What the parts need from their page: its size and background, the panel's open and close bookmarks, the visuals a
    slicer leaves alone, the theme. Only what this layout doesn't say itself, except the size, which is the wireframe's."""
    key = next(iter(lay["pages"]))
    want, page, done = lay["pages"][key], layout.setdefault("pages", {}).setdefault(key, {}), []
    if [page.get("width"), page.get("height")] != [want.get("width"), want.get("height")]:
        page.update({k: want[k] for k in ("width", "height") if k in want})
        done.append(f"{key}: the wireframe's page size, {want.get('width')} x {want.get('height')}")
    if want.get("background"):
        page.setdefault("background", want["background"])
    have = {b.get("name") for b in page.get("bookmarks") or []}
    for b in want.get("bookmarks") or []:
        mapped = {k: [ids[i] for i in v if i in ids] if k in ("show", "hide") else v for k, v in b.items()}
        if b["name"] not in have and (mapped.get("show") or mapped.get("hide")):
            page.setdefault("bookmarks", []).append(mapped)
            done.append(f"{key}: the bookmark {b.get('displayName') or b['name']}")
    if not page.get("interactions"):
        its = [{**i, "source": ids[i["source"]], "targets": [ids[t] for t in i["targets"] if t in ids]}
               for i in want.get("interactions") or [] if i.get("source") in ids]
        if its:
            page["interactions"] = its
    for k in ("theme", "wireframe", "houseRules"):
        if lay.get(k):
            layout.setdefault(k, lay[k])
    return done


def shrink(v):
    """A table with a scroll bar: less room round its rows, then smaller text (never under 10 pt), then narrower columns."""
    p = v.get("props") or {}
    if p.get("grid.rowPadding", 0) > 0:
        p["grid.rowPadding"] -= 1
        return [f"{v['id']}: less space between its rows, so nothing is cut off"]
    small = [k for k in TEXT_PROPS if isinstance(p.get(k), (int, float)) and p[k] > 10]
    if small:
        for k in small:
            p[k] = max(10, p[k] - 0.5)
        return [f"{v['id']}: slightly smaller text, so nothing is cut off"]
    if v.get("columnWidths") and not v.get("narrowed"):
        v["columnWidths"] = {k: int(w * 0.96) for k, w in v["columnWidths"].items()}
        v["narrowed"] = True
        return [f"{v['id']}: narrower columns, so nothing is cut off"]
    return []


# ---------------------------------------------------------------- the loop
def slicer_key(layout):
    return hashlib.sha1(json.dumps([[v.get("id"), v.get("bindings"), v.get("type")] for v in layout.get("visuals") or []
                                    if v.get("bindings")], sort_keys=True).encode("utf-8")).hexdigest()[:12]


def tested(root, layout, slicers=None):
    """How the interactions were tested, or None: the slicers' check in the made-up model (synth run), kept for the
    builds that follow as long as no field on the page changed."""
    from .synth import read_json, write_json
    f, key = pathlib.Path(root) / ".pbik" / "slicers.json", slicer_key(layout)
    if slicers is not None:
        moved = slicers["checked"] - sum((slicers.get("why") or {}).values())
        write_json(f, {"key": key, "checked": slicers["checked"], "moved": moved, "flat": len(slicers.get("flat") or [])})
    d = read_json(f) or {}
    if d.get("key") == key and d.get("moved") and not d.get("flat"):
        return f"picked a first and a last value in each of {d['checked']} slicers in the made-up model: {d['moved']} changed a number"
    return None


def agent_checks(root, layout, res, slicers=None):
    """The score's checks 1, 3 and 7, from what the loop itself saw (never a guess: left out when nothing showed it)."""
    out = {}
    if res and res["pictures"] is True:
        out[1] = res["percent"] >= FD.TARGET
        cards = [p for p in res["parts"] if p["kind"] == "kpi"]
        if cards:
            out[3] = all(p["checks"].get("filled") == 1 for p in cards)
    how = tested(root, layout, slicers)
    if how:
        out[7] = how
    return out


class Tries:
    """The fixes of one run: the one being tried, the ones kept, the ones taken back, and the layout before the trial."""

    def __init__(self, lf, rebuild, also=(), root=None):
        self.lf, self.rebuild, self.also, self.root = lf, rebuild, also, pathlib.Path(root or lf.parent).resolve()
        self.trying, self.kept, self.undone, self.good, self.unbuilt = None, [], [], None, False

    def before(self):
        return self.lf.with_name(self.lf.stem + ".before-fixes.json")

    def start(self, done, layout):
        if not self.kept:                                # the layout as it was before the first fix
            self.before().write_text(self.good, encoding="utf-8")
        self.trying, text = done, json.dumps(layout, indent=2, ensure_ascii=False) + "\n"
        from .synth import write_json                    # on record before the layout changes: see `recover`
        (self.root / TRIAL_COPY).parent.mkdir(parents=True, exist_ok=True)
        (self.root / TRIAL_COPY).write_bytes(self.lf.read_bytes())
        write_json(self.root / TRIAL, {"layout": rel(self.root, self.lf), "path": None if self.lf.is_relative_to(self.root) else str(self.lf), "trial": text_hash(text), "done": done,
                                       "first": not self.kept})
        self.lf.write_text(text, encoding="utf-8")
        self.rebuild()

    def park(self, put_back=False):
        """The gate stopped the report from being built again: the layout is as it was before the fix on trial. `put_back`:
        so is the report (the fix never got in). Else the record stays, so the next build, review or run builds the report
        from the layout first."""
        if self.trying:
            self.undone, self.trying = self.undone + self.trying, None
        self.lf.write_text(self.good, encoding="utf-8")
        self.unbuilt = not put_back
        if put_back:
            self.settled()

    def settled(self):
        for f in (TRIAL, TRIAL_COPY):
            (self.root / f).unlink(missing_ok=True)

    def keep(self):
        if self.trying:
            self.kept.append(self.trying)
            self.settled()
        self.trying = None

    def back(self):
        """Take the fix being tried back: the layout as it was, and the report built from it again."""
        self.lf.write_text(self.good, encoding="utf-8")
        self.undone, self.trying, self.unbuilt = self.undone + self.trying, None, True
        self.rebuild()
        self.unbuilt = False
        self.settled()

    def end(self):
        if self.kept:
            for f in self.also:
                carry(f, self.lf)
        elif self.undone:
            self.before().unlink(missing_ok=True)        # the layout is back as it was

    def flat(self):
        return [x for r in self.kept for x in r]


def text_hash(text):
    return hashlib.sha1(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def recover(root):
    """A build that was stopped from outside in the middle of trying a fix (a closed terminal, a time limit) left that fix
    in the layout: put the copy from before it back. Returns the plain lines to say ([]: nothing was left). The report
    then has to be built again. A layout changed by someone since then is left as it is, and said."""
    from .synth import read_json
    root = pathlib.Path(root).resolve()
    f, copy_, view = root / TRIAL, root / TRIAL_COPY, read_json(root / VIEW)
    if view:                                             # a page left fitted to the window for a picture
        pf = root / view.get("page", "")
        if pf.is_file() and view.get("was"):
            pf.write_bytes(view["was"].encode("utf-8"))
        (root / VIEW).unlink(missing_ok=True)
    if not f.is_file():
        return []
    d = read_json(f) or {}
    lf, done = pathlib.Path(d.get("path") or root / d.get("layout", "")), "; ".join(d.get("done") or []) or "a change to the layout"
    said = []
    if copy_.is_file() and d.get("layout"):
        was = copy_.read_text(encoding="utf-8")
        now = lf.read_text(encoding="utf-8", errors="replace") if lf.is_file() else ""
        try:
            whole = bool(json.loads(now))
        except ValueError:
            whole = False                                # stopped while the file was being written
        if text_hash(now) == text_hash(was):
            said = ["The last build was stopped in the middle of taking a fix back. The layout is as it was before that fix; the report is built from it again now."]
        elif not whole or text_hash(now) == d.get("trial"):
            lf.write_bytes(copy_.read_bytes())
            said = [f"The last build was stopped in the middle of trying a fix ({done[:300]}). I put the layout back as it was before that fix."]
        else:                                            # someone's change since then is never overwritten
            kept = lf.with_name(lf.stem + ".before-stopped-fix.json")
            kept.write_bytes(copy_.read_bytes())
            f.unlink(missing_ok=True)
            copy_.unlink(missing_ok=True)
            return [f"The last build was stopped in the middle of trying a fix ({done[:300]}), and the layout was changed after that, so I left it as it is. "
                    f"The copy from before the fix is {rel(root, kept)}."]
        if d.get("first"):
            lf.with_name(lf.stem + ".before-fixes.json").unlink(missing_ok=True)
    f.unlink(missing_ok=True)
    copy_.unlink(missing_ok=True)
    return said


def better(new, old):
    """Did a fix help? (likeness, polish, seen in a picture): neither may drop, and one has to gain more than noise. A
    likeness from the files alone says nothing against one from a picture."""
    if new[2] != old[2] or new[0] < old[0] or new[1] < old[1]:
        return False
    return round(new[0] - old[0], 6) >= GAIN["likeness"] or new[1] - old[1] >= GAIN["polish"]


def run(root, report, layout_path, rebuild, desk=None, slicers=None, also=(), problems=(), rounds=ROUNDS, out=None, warned=False):
    """The loop after a first build. `warned`: the person was told already to leave the window alone. `rebuild()` builds the report again from the layout file. Returns {"steps", "rounds",
    "fidelity", "polish", "differences", "stop", "lines", ...}; never raises: the report is built, so a fault in the
    check itself is said in the summary, with the steps it didn't reach and what became of the fixes."""
    st, tries, desk = Steps(), Tries(pathlib.Path(layout_path).resolve(), rebuild, also, root), desk or Desk()
    try:
        return _run(st, tries, root, report, desk, slicers, problems, rounds, out, warned)
    except (Exception, SystemExit) as e:                 # noqa: BLE001
        why, more = f"the check itself stopped: {type(e).__name__}: {str(e)[:160]}", []
        if tries.trying or tries.unbuilt:
            try:
                if tries.trying:
                    tries.back()
            except (Exception, SystemExit):              # noqa: BLE001
                pass
            if tries.unbuilt:
                more.append("The layout is back as it was, but the report couldn't be built from it again: build it once more.")
        try:
            tries.end()
        except (Exception, SystemExit):                  # noqa: BLE001
            more.append("The plan's other copy doesn't have the kept fixes.")
        for step in (desk.done, desk.finish):
            try:
                step(pathlib.Path(root).resolve(), pathlib.Path(report).resolve())
            except (Exception, SystemExit):              # noqa: BLE001  Desktop stays as it is
                pass
        flat, undone = tries.flat(), tries.undone
        if flat or undone:
            st.ran("fix", f"{len(flat)} change(s) kept; {len(undone)} taken back" + (" (the last ones because the check stopped before it could tell whether they helped)"
                                                                                    if undone else ""))
        lines = ["What this build did:"] + st.lines() + [f"  Fixed: {x}" for x in flat] + [f"  Taken back: {x}" for x in undone] + more
        lines += [DG.reminder()] if DG.reminder() else []
        lines.append(f"The report is built, but not fully checked: {why}.")
        return {"steps": st.state, "rounds": 0, "fidelity": None, "pictures": why, "polish": 0, "differences": [], "fixes": flat, "undone": undone,
                "stop": None, "layout": rel(root, layout_path), "errors": 0, "failed": why, "lines": lines}


def _run(st, tries, root, report, desk, slicers, problems, rounds, out, warned=False):
    from .validate import validate
    root, report, lf = pathlib.Path(root).resolve(), pathlib.Path(report).resolve(), tries.lf
    out = out or (lambda *a: None)
    st.ran("build", "done" + (f", {len(problems)} part(s) left out" if problems else ""))
    layout = json.loads(lf.read_text(encoding="utf-8"))
    rv = root / REVIEW
    keep = {"layout": rel(root, lf), "report": report.name, "waiting": None}
    spec, ref, html, why = wire_spec(root, layout)
    if spec:
        st.ran("wireframe", f"{html.name if html else 'what was read from it earlier'}, {len(spec['elements'])} parts"
               + ("" if spec.get("mode") == "rendered" else " (read from its code, not drawn: less exact)"))
    else:
        st.skip("wireframe", why)
        st.skip("compare", why)
    stop, marked, off = None, False, desk.ready(root) if spec else "nothing to compare a picture with"
    for k in ("desktop", "picture"):
        if off:
            st.skip(k, off)
    shot = None
    if not off and not warned:                           # before Desktop opens: an edit made there meanwhile can't be told
        DG.hands_off(out)                                # from the kit's own marks

    def look():
        """Show it, picture it, compare it -> the comparison, or None without a wireframe. Desktop is left clean."""
        nonlocal stop, off, shot, marked
        if not spec:
            return None
        res, canvas = None, False
        pictured = lambda: st.ran("picture", "done" if not canvas else "done, of Desktop's window (this Desktop has no page-exact picture; "   # noqa: E731
                                  + ("the page was found in it)" if res["pictures"] is True else "the page couldn't be found in it)"))
        if not off:
            try:
                try:
                    desk.show(root, report)
                    st.ran("desktop", "done")
                    shot = rv / "build.png"
                    shot.parent.mkdir(parents=True, exist_ok=True)
                    res, canvas = _seen(desk, root, report, layout, spec, ref, shot)
                finally:
                    desk.done(root, report)
                pictured()
            except DeskStop as e:
                off, stop = e.why, e.say
                if e.marked and res:                     # Desktop's own mark: the picture counts, no second look
                    marked = True
                    pictured()
                    st.ran("compare", f"{res['percent']:g}% the same" + ("" if res["pictures"] is True else f", from the report's files only: {res['pictures']}"))
                    return res
                if st.state["desktop"][0] == "skipped":
                    st.skip("desktop", e.why)
                st.skip("picture", e.why)
                shot = None
        if off:
            res = FD.compare(spec, layout, report)
        st.ran("compare", f"{res['percent']:g}% the same" + ("" if res["pictures"] is True else f", from the report's files only: {res['pictures'] if not off else off}"))
        return res

    def check():
        with contextlib.redirect_stdout(io.StringIO()):
            found = validate(str(report), layout=str(lf))
        st.ran("check", f"{len(found.errors)} error(s), {len(found.warnings)} warning(s)")
        return found
    used, best, tried = 0, None, set()
    while True:
        used += 1
        found = check()
        res = look()
        pol = SC.compute(str(report), layout, agent_checks(root, layout, res, slicers), layout_path=lf, wire=res,
                         validate_fn=lambda r, layout=None, use_a11y=True: found if use_a11y else NoA11y(found))
        t = SC.total(pol)
        st.ran("score", f"{t}/10")
        got = (res["percent"] if res else 100, t, bool(res) and res["pictures"] is True)
        out(f"Round {used}: " + (f"{got[0]:g}% like the wireframe, " if res else "") + f"polish {t}/10")
        stale = bool(best) and not better(got, best[0])
        if stale:
            small = any("so nothing is cut off" in x for x in tries.trying)
            out(f"  {len(tries.trying)} change(s) taken back: no real gain")
            try:
                tries.back()
            except DG.Stop as e:                         # someone edited there meanwhile: the report stays as it is
                tries.park()
                stop = e.said
            layout = json.loads(tries.good)
            got, res, pol, found = best
            st.ran("check", f"{len(found.errors)} error(s), {len(found.warnings)} warning(s)")
            st.ran("score", f"{SC.total(pol)}/10")
            if res:
                st.ran("compare", f"{res['percent']:g}% the same")
            if small:                                    # a table still cut off: next time one step more at once
                tried.add(("steps", len(tried)))
            if stop or used >= rounds or not small:
                break
        else:
            tries.keep()
            tries.good, best = lf.read_text(encoding="utf-8"), (got, res, pol, found)
        if marked and not stale and not wants(root, layout, res, spec, tried, got):
            stop = None                                  # nothing left to do in that window
            break
        if stop or used >= rounds or got[0] >= FD.TARGET and got[1] >= SC.TARGET and not (res and worth(res)):
            break
        done = fix(root, layout, res, spec, tried) if res else []
        if not res or got[1] < SC.TARGET:
            done += polish_fix(layout, bool(res))
        if not done:
            break
        try:
            tries.start(done, layout)
        except DG.Stop as e:
            tries.park(e.put_back)
            layout, stop = json.loads(tries.good), e.said
            break
        except (Exception, SystemExit):                  # a fix the build refuses is taken back like a worse one
            tries.back()
            layout, stale = json.loads(tries.good), True
            break
    if stale and spec and not off:                       # Desktop and the picture show what was taken back
        was, res = res, look()
        if off:
            res = was
    tries.end()
    flat, undone = tries.flat(), tries.undone
    if flat:
        st.ran("fix", f"{len(flat)} change(s) in {len(tries.kept)} round(s)"
               + (f"; {len(undone)} more tried and taken back (no better)" if undone else ""))
    elif undone:
        st.ran("fix", f"{len(undone)} change(s) tried and taken back: the result was no better")
    elif used >= rounds:
        st.ran("fix", f"stopped after {rounds} rounds")
    else:
        st.skip("fix", "nothing left that I can fix by myself" if (res and res["differences"]) or SC.total(pol) < SC.TARGET else "nothing to fix")
    r = {"steps": st.state, "rounds": used, "fidelity": res["percent"] if res else None, "pictures": res["pictures"] if res else None,
         "polish": SC.total(pol), "differences": res["differences"] if res else [], "fixes": flat, "undone": undone, "stop": stop, "layout": rel(root, lf),
         "errors": len(found.errors)}
    _write(root, rv, r, res, ref, shot if marked or not off else None, pol, layout, keep)
    r["lines"] = summary(st, r, res, pol)
    if tries.unbuilt:
        r["lines"].insert(len(r["lines"]) - bool(stop), "The plan is back as it was before the last fix, but the report still has that fix in it: "
                          "the next build takes it out.")
    try:
        end = desk.finish(root, report) if spec else None       # the very last thing, so what it says about Desktop is still so
    except DeskStop as e:                                # someone edited there meanwhile: said, never "no unsaved changes"
        end = None
        if not stop:
            r["stop"] = stop = e.say or DG.NO_ANSWER + " " + CLOSE
            r["lines"].append(stop)
            waiting(root, report, lf, None, stop)
    if marked:
        end = "About the open report window: " + DK.MARKS_ITSELF
    for x in (DG.reminder(), end):
        if x:
            r["lines"].insert(len(r["lines"]) - bool(stop), x)
    return r


def _seen(desk, root, report, layout, spec, ref, shot):
    """The picture and its comparison; a part that looks empty gets a little time (Desktop may still be drawing)."""
    page = FD.built(report, next((p.get("displayName") for k, p in (layout.get("pages") or {}).items()
                                  if any(v.get("wire") and v.get("page") == k for v in layout.get("visuals") or [])), None))[1] or FD.built(report)[1]
    for n in range(4):
        canvas = desk.shoot(root, report, page, shot) == "canvas"
        res = FD.compare(spec, layout, report, ref, shot, canvas=canvas)
        if res["pictures"] is True and not any(d["check"] == "filled" for d in res["differences"]):
            break
        desk.wait(4)
    return res, canvas


def wants(root, layout, res, spec, tried, got):
    """Is there a fix left worth another look? (Tried on a copy: nothing is changed.)"""
    if got[0] >= FD.TARGET and got[1] >= SC.TARGET and not worth(res):
        return False
    trial = copy.deepcopy(layout)
    return bool(fix(root, trial, res, spec, set(tried)) or got[1] < SC.TARGET and polish_fix(trial, True))


def worth(res):
    """Differences still worth a round although the targets are met: something missing, empty, cut off or the wrong kind."""
    return [d for d in res["differences"] if not d["reason"] and d["check"] in ("missing", "kind", "whole", "words")]


def polish_fix(layout, wired):
    """Polish fixes that only arrange: the tab stops in reading order."""
    from . import polish as PO
    return PO.tab_order(layout)


def carry(target, source):
    """The fixes, by visual, into another copy of the layout (synth run builds from a working copy)."""
    a, b = (json.loads(pathlib.Path(f).read_text(encoding="utf-8")) for f in (target, source))
    old = {v["id"]: v for v in a.get("visuals") or []}
    out = []
    for v in b.get("visuals") or []:
        o = old.pop(v["id"], None)
        out.append({**v, **({"bindings": o["bindings"]} if o and o.get("bindings") and o.get("type") == v.get("type") else {})})
    a["visuals"] = out + list(old.values())
    a["tokens"] = b.get("tokens", a.get("tokens"))
    if a["tokens"] is None:
        a.pop("tokens")
    pathlib.Path(target).write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def rel(root, f):
    try:
        return pathlib.Path(f).resolve().relative_to(pathlib.Path(root).resolve()).as_posix()
    except ValueError:
        return pathlib.Path(f).name


def _write(root, rv, r, res, ref, shot, pol, layout, keep):
    from .synth import write_json
    rv.mkdir(parents=True, exist_ok=True)
    if res:
        try:
            if FD.edge().available():
                FD.side_by_side(res, ref, shot, rv / "wireframe-and-build.png")
                r["picture"] = f"{REVIEW}/wireframe-and-build.png"
        except (RuntimeError, OSError, SystemExit):
            pass
        write_json(rv / "fidelity.json", {k: res[k] for k in ("percent", "pictures", "parts", "extra", "differences")} | {"layout": r["layout"]})
    SC.write_review(root, pol, layout=r["layout"])
    write_json(pathlib.Path(root) / STATE, {**keep, "waiting": r["stop"], "rounds": r["rounds"], "fidelity": r["fidelity"], "polish": r["polish"],
                                            "steps": r["steps"]})


def summary(st, r, res, pol):
    """What a person reads at the end of every build: every step, then the numbers, then what is still different."""
    out = ["What this build did:"] + st.lines()
    out.append(f"Rounds used: {r['rounds']} of {ROUNDS}. Scored the layout {r['layout']}.")
    if res:
        out.append(f"Like the wireframe: {r['fidelity']:g}% (target {FD.TARGET}%)" + ("." if res["pictures"] is True else ", from the files only: not yet seen in Desktop."))
    out.append(f"Polish: {r['polish']}/10 (target {SC.TARGET}).")
    for x in r["fixes"]:
        out.append(f"  Fixed: {x}")
    out += [f"  Taken back (it didn't make the report better): {x}" for x in r["undone"][:12]]
    if len(r["undone"]) > 12:
        out.append(f"  and {len(r['undone']) - 12} more taken back")
    if res:
        left, known = [d for d in r["differences"] if not d["reason"]], {}
        for d in r["differences"]:
            if d["reason"]:
                known.setdefault(d["reason"], []).append(d["ids"][0] if d["ids"] else d["name"])
        if left or known:
            out.append("Still different from the wireframe:")
            out += [f"  {FD.line(d)}" + ("" if d["check"] == "extra" else " (I couldn't fix this by myself)") for d in left[:12]]
            if len(left) > 12:
                out.append(f"  and {len(left) - 12} smaller ones, in design/reviews/fidelity.json")
            out += [f"  {', '.join(dict.fromkeys(ids))}: {why}" for why, ids in known.items()]
        else:
            out.append("No differences from the wireframe found.")
    no = [f"{SC.ITEMS[n]}" + (f": {why}" if why else "") for n, (ok, why) in sorted(pol.items()) if ok is False]
    if no:
        out.append("Polish points not met:")
        out += [f"  {x[:220]}" for x in no]
    nc = [SC.ITEMS[n] for n, (ok, _) in sorted(pol.items()) if ok is None]
    if nc:
        out.append("Not checked (counted as not met): " + "; ".join(nc) + ".")
    if r.get("picture"):
        out.append("The wireframe and the build side by side, differences marked: " + r["picture"])
    if r["stop"]:
        out.append(r["stop"])
    return out


def wait_for_person(root, report, layout, step):
    """The gate, before a build, a run or a review changes anything (the layout and the model too, so a person's edits and
    the files never go separate ways): its words when it says no, else None. "continue" then knows the step still has to run.
    A save the person made in the kit's window is noted here (`note_saved`)."""
    try:
        here = DG.check(report, DG.WRITE)
    except DG.Stop as e:
        waiting(root, report, layout, step, e.said)
        return e.said
    for pid, st in here:
        if DK.is_mine(root, [pid]):
            note_saved(root, report, st)
    return None


def waiting(root, report, layout, step, said):
    """On record for "continue": what the person was told, and the step that still has to run (`step` None: the check)."""
    from .synth import read_json, write_json
    f = pathlib.Path(root) / STATE
    if said and step is None:
        write_json(f, {**(read_json(f) or {}), "waiting": said})
    elif said:
        write_json(f, {"layout": rel(root, layout) if layout else None, "report": pathlib.Path(report).name, "waiting": said, "notRun": step})


def stopped(why):
    """The summary of a build that stopped before its report was written: still every step."""
    st = Steps()
    st.ran("build", f"stopped: {why}")
    return ["What this build did:"] + st.lines()
