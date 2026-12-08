"""Features pbik writes that no Desktop save has confirmed yet: "UNVERIFIED in Desktop" (roadmap batch 2).

Each feature here was built from Microsoft's PBIR schema only (design/reviews/pbik-roadmap-batch2.md). So that a wrong
form can't break a report silently:
- `pbik build` prints one warning per unverified feature the layout uses, and checks the JSON it writes for it against
  the cached schema (schemaprops.tree_issues: a warning; `--strict` an error, nothing written);
- `pbik validate` lists every unverified feature it finds in the report files (warnings), next to its schema pass.
When a Desktop save and `pbik roundtrip` confirm a feature, remove it from FEATURES (and say so in the batch notes).
"""
import json

FEATURES = {}      # key -> (gap, label, detect(kind, doc) -> bool); kind: report, page, visual, bookmark, mobile, pages


def feature(key, gap, label, detect):
    FEATURES[key] = (gap, label, detect)


def message(key):
    gap, label, _ = FEATURES[key]
    return (f"UNVERIFIED in Desktop (roadmap gap {gap}): {label}. Built from Microsoft's schema only: open and save the "
            "report in Desktop, then run `pbik roundtrip` (design/reviews/pbik-roadmap-batch2.md, Desktop checklist)")


def _has(doc, *path):
    cur = doc
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return False
        cur = cur[p]
    return bool(cur) or cur is False or cur == 0


def scan(rep):
    """{key: [where]} for every unverified feature found in the report's files."""
    from .objects import load
    docs = []
    rf = rep.defn / "report.json"
    if rf.exists():
        docs.append(("report", "report.json", load(rf)))
    pm = rep.defn / "pages" / "pages.json"
    if pm.exists():
        docs.append(("pages", "pages.json", load(pm)))
    for name, pd, folder in rep.pages():
        docs.append(("page", f"page {pd.get('displayName')}", pd))
        for d, f in rep.visuals(folder):
            docs.append(("visual", f.parent.name, d))
            mf = f.parent / "mobile.json"
            if mf.exists():
                docs.append(("mobile", f.parent.name, load(mf)))
    bdir = rep.defn / "bookmarks"
    for f in sorted(bdir.glob("*.bookmark.json")) if bdir.is_dir() else []:
        try:
            docs.append(("bookmark", f"bookmark {f.name}", load(f)))
        except json.JSONDecodeError:
            continue
    out = {}
    for kind, where, doc in docs:
        for key, (_, _, detect) in FEATURES.items():
            try:
                hit = detect(kind, doc)
            except (AttributeError, TypeError, KeyError):
                hit = False
            if hit:
                out.setdefault(key, []).append(where)
    return out


def check(fd, rep):
    for key, wheres in sorted(scan(rep).items(), key=lambda kv: (str(FEATURES[kv[0]][0]).zfill(8), kv[0])):   # gaps are numbers or 'v1.11'
        fd.warn("unverified", f"{message(key)}; in {len(wheres)} file(s): {', '.join(wheres[:5])}"
                              f"{' ...' if len(wheres) > 5 else ''}")


# ---------------------------------------------------------------- the features (one block per gap)
def _pbik_annotations(kind, doc):
    return kind in ("report", "page", "visual") and any(
        isinstance(a, dict) for a in (doc.get("annotations") or []))


feature("landing", 12, "the landing page (pages.json landingPageName, layout page `landing`)",
        lambda kind, doc: kind == "pages" and bool(doc.get("landingPageName")))
feature("page-props", 12, "page settings through page `props` (pageSize, displayArea, pageInformation, outspace, "
        "pageRefresh, personalizeVisual)",
        lambda kind, doc: kind == "page" and bool(set(doc.get("objects") or {}) & {
            "pageSize", "displayArea", "pageInformation", "outspace", "pageRefresh", "personalizeVisual"}))
def _members_other(kind, doc):
    if kind != "visual":
        return False
    for obj, entries in ((doc.get("visual") or {}).get("objects") or {}).items():
        for e in entries:
            if "scopeId" in json.dumps(e.get("selector") or {}) and (obj, set(e.get("properties") or {})) != (
                    "dataPoint", {"fill"}):
                return True
    return False


feature("members", 2, "per-member formatting on objects other than dataPoint.fill (layout `members`)", _members_other)


def _data_bookmark(kind, doc):
    if kind != "bookmark":
        return False
    for sec in ((doc.get("explorationState") or {}).get("sections") or {}).values():
        for vc in (sec.get("visualContainers") or {}).values():
            sv = vc.get("singleVisual") or {}
            if (sv.get("objects") or {}).get("merge") or sv.get("orderBy"):
                return True
    return False


feature("data-bookmarks", 5, "data bookmarks that save a slicer selection or a sort (bookmark `select`, `sort`)",
        _data_bookmark)


def _picker_selection(kind, doc):
    v = (doc.get("visual") or {}) if kind == "visual" else {}
    return v.get("visualType") in ("advancedSlicerVisual", "listSlicer") and any(
        "filter" in (e.get("properties") or {}) for e in (v.get("objects") or {}).get("general") or [])


feature("picker-selection", 30, "a saved default selection on a new slicer (layout `selection` on a button or list "
        "slicer: objects.general.filter, rail + panel study Desktop check 5)", _picker_selection)


feature("tooltip-pages", 6, "report-page tooltips (page `tooltip`: type Tooltip and pageBinding; visual `tooltipPage`: "
        "visualTooltip section, without `type`)",
        lambda kind, doc: (kind == "page" and doc.get("type") == "Tooltip") or (kind == "visual" and any(
            "section" in (e.get("properties") or {}) for e in ((doc.get("visual") or {}).get("visualContainerObjects")
                                                              or {}).get("visualTooltip", []))))


feature("drillthrough", 7, "drill-through pages (page `drillthrough`: type Drillthrough, pageBinding parameters, "
        "Drillthrough page filters) and Drillthrough button actions",
        lambda kind, doc: (kind == "page" and doc.get("type") == "Drillthrough") or (kind == "visual" and any(
            "drillthroughSection" in (e.get("properties") or {}) for e in ((doc.get("visual") or {}).get(
                "visualContainerObjects") or {}).get("visualLink", []))))


feature("hierarchies", 8, "hierarchy-level fields (binding `hierarchy`, `level`) and expanded matrix rows (`expand`)",
        lambda kind, doc: kind == "visual" and ('"HierarchyLevel"' in json.dumps((doc.get("visual") or {}).get("query"))
                                                 or bool((doc.get("visual") or {}).get("expansionStates"))))


feature("date-variations", 39, "automatic date/time levels on a live model (binding `dateLevel`, `level`: a "
        "HierarchyLevel over a PropertyVariationSource); on the made-up model the same binding reads the hidden date "
        "table pbik writes, which is confirmed (v1.13.11)",
        lambda kind, doc: kind == "visual" and '"PropertyVariationSource"' in json.dumps((doc.get("visual") or {})
                                                                                        .get("query")))


feature("group-objects", 27, "visual group formatting (group `background`, `altText`, `lockAspect`): Desktop kept "
        "all three on save (2026-11-11) but drew no group background in edit view",
        lambda kind, doc: kind == "visual" and bool((doc.get("visualGroup") or {}).get("objects")))


def _new_aggregations(kind, doc):
    txt = json.dumps((doc.get("visual") or {}).get("query") or {}) if kind == "visual" else ""
    return '"Percentile"' in txt or any(f'"Function": {n}' in txt for n in (6, 7, 8))


feature("aggregations", 9, "Median, StandardDeviation, Variance and Percentile fields", _new_aggregations)


feature("visual-calcs", 10, "visual calculations (binding `calc`) and sparklines (binding `sparkline`)",
        lambda kind, doc: kind == "visual" and any(k in json.dumps((doc.get("visual") or {}).get("query") or {})
                                                   for k in ('"NativeVisualCalculation"', '"SparklineData"')))


feature("mobile", 11, "the mobile layout (visual `mobile`: mobile.json position)", lambda kind, doc: kind == "mobile")




feature("visual-options", 16, "visual rotation (`angle`: position.angle) and query sampling options (`queryOptions`)",
        lambda kind, doc: kind == "visual" and ("angle" in (doc.get("position") or {}) or
                                                "options" in ((doc.get("visual") or {}).get("query") or {})))


def _display_modes(kind, doc):
    if kind != "bookmark":
        return False
    return any(((vc.get("singleVisual") or {}).get("display") or {}).get("mode") in ("spotlight", "maximize", "elevation")
               for sec in ((doc.get("explorationState") or {}).get("sections") or {}).values()
               for vc in (sec.get("visualContainers") or {}).values())


feature("display-modes", 28, "bookmark display modes spotlight, elevation and focus (maximize, with the accessible "
        "data table)", _display_modes)


feature("cross-report", 29, "cross-report drill-through (drillthrough `crossReport`: pageBinding referenceScope "
        "CrossReport)", lambda kind, doc: kind == "page" and (doc.get("pageBinding") or {}).get(
            "referenceScope") == "CrossReport")


def _new_filters(kind, doc):
    fc = doc.get("filterConfig") or {}
    mine = [f for f in fc.get("filters", []) if str(f.get("name", "")).startswith("pbik_")]
    # Advanced text conditions, RelativeDate, displayName, ordinal, filterSortOrder and report filters were confirmed in
    # Desktop (2026-11-11); only the range (Advanced with two comparisons, rewritten after that check) is listed
    return any(f.get("type") == "Advanced" and '"ComparisonKind": 2' in json.dumps(f.get("filter", {})) and
               '"ComparisonKind": 4' in json.dumps(f.get("filter", {})) for f in mine)


feature("filters", 4, "range filters (`type: Range`, written as Advanced with two comparisons)", _new_filters)
feature("annotations", 13, "annotations on report.json, pages and visuals (layout `annotate`, `annotations`)",
        _pbik_annotations)


def _deneb_interactivity(kind, doc):
    if kind != "visual" or doc.get("visual", {}).get("visualType") != "deneb7E15AEF80B9E4D4F8E12924291ECE89A":
        return False
    props = ((doc["visual"].get("objects") or {}).get("vega") or [{}])[0].get("properties", {})
    return any(k in props for k in ("enableSelection", "selectionMode", "selectionMaxDataPoints", "enableTooltips",
                                    "enableContextMenu", "enableHighlight"))


feature("deneb-interactivity", "v1.11", "Deneb cross-filter, tooltip, context-menu and highlight switches (layout "
        "`deneb.interactivity`), from Deneb 2.0.1.0's capabilities and deneb.guide", _deneb_interactivity)


# ---------------------------------------------------------------- confirmed in Desktop, no longer listed
# Desktop 2.159.883.0 rendered these and kept them on save (pbik-smoke-bulk, 2026-11-11; pbik-roadmap-batch2.md,
# "Desktop check results").
CONFIRMED = ("tooltip-pages", "drillthrough", "cross-report", "hierarchies", "mobile", "landing", "page-props", "annotations", "data-bookmarks", "visual-options", "display-modes", "filters", "aggregations", "visual-calcs")
for _k in CONFIRMED:
    FEATURES.pop(_k, None)
