"""Display units on KPI cards (v1.13.4, from a real build at work: "3K members" on a card).

Default: whole numbers. A new card's value and its reference-label values are written with display units None (1),
so a count such as members reads 3,214, never 3K, whatever the theme or the Desktop version. Thousands or millions
only when the layout asks (`props` "value.labelDisplayUnits@default", `referenceLabels.displayUnits`) for a large
value, and then the card's label or title must say so ("Revenue ($M)", "Claims (thousands)"): validate warns
otherwise, and on a count with any abbreviation.
"""
import re

WHOLE = 1                                # Desktop's "None": the number as its format string writes it
UNIT_KEY = "value.labelDisplayUnits"
COUNT_RE = re.compile(r"(?i)\b(members?|count|counts|number of|#|headcount|patients?|claims?|visits?|customers?|"
                      r"employees?|users?|people|persons?|accounts?|orders?|cases?|tickets?|enrollees?|providers?|"
                      r"admissions?|encounters?|students?|staff|households?|records?|calls?)\b")
SAYS_UNITS = re.compile(r"(?i)(\bthousands?\b|\bmillions?\b|\bbillions?\b|\bbn\b|\b000s\b|\(\s*\$?\s*[kmb]\s*\)|"
                        r"\$\s?[kmb]\b|\bin\s+[kmb]\b)")


def card_props(v):
    """The visual's props with the whole-number default for a new card's value (layout props win)."""
    props = dict(v.get("props") or {})
    if v.get("type") == "cardVisual" and not any(k == UNIT_KEY or k.startswith(UNIT_KEY + "@") for k in props):
        props[UNIT_KEY + "@default"] = WHOLE
    return props


def is_count(name):
    return bool(COUNT_RE.search(name or ""))


def says_units(*texts):
    return any(SAYS_UNITS.search(t or "") for t in texts)


def _lit(x):
    v = ((x or {}).get("expr") or {}).get("Literal", {}).get("Value") if isinstance(x, dict) else None
    if isinstance(v, str):
        v = v.strip("'")
        v = v[:-1] if v[-1:] in ("D", "L") else v
        try:
            return float(v)
        except ValueError:
            return v
    return None


def card_findings(d):
    """[plain line] for one visual.json: a new card abbreviating its value (Auto, thousands, millions) without its
    label or title saying so, or abbreviating a count at all."""
    vis = d.get("visual") or {}
    if vis.get("visualType") != "cardVisual":
        return []
    units = None
    for e in (vis.get("objects") or {}).get("value") or []:
        u = _lit((e.get("properties") or {}).get("labelDisplayUnits"))
        if u is not None:
            units = u
    if units is None or units == WHOLE:
        return []
    names, texts = [], []
    for st in ((vis.get("query") or {}).get("queryState") or {}).values():
        for p in st.get("projections") or []:
            names.append(p.get("nativeQueryRef") or p.get("queryRef") or "")
            texts.append(p.get("displayName") or "")
    for e in (d.get("visualContainerObjects") or {}).get("title") or []:
        t = _lit((e.get("properties") or {}).get("text"))
        texts.append(t if isinstance(t, str) else "")
    what = "Auto (e.g. 3K)" if units == 0 else f"{int(units):,}s" if isinstance(units, float) else str(units)
    if any(is_count(n) for n in names):
        return [f"a count ({', '.join(n for n in names if is_count(n))}) shown in display units {what}: counts read "
                "as whole numbers (display units None)"]
    if not says_units(*texts, *names):
        return [f"the value is shown in display units {what} but its label and title don't say so: use whole "
                "numbers, or name the unit in the label (\"Revenue ($M)\")"]
    return []


# ---------------------------------------------------------------- Desktop 2.155 (v1.13.4, work)
def _has_measure(x):
    if isinstance(x, dict):
        return "Measure" in x or any(_has_measure(v) for v in x.values())
    if isinstance(x, list):
        return any(_has_measure(v) for v in x)
    return False


def label_measure_findings(d, desktop):
    """Desktop 2.155 can't bind a new card's label to a measure (the label shows the field name): put the year in the
    card's subtitle or a text box instead. [] on a newer target, or when the label is plain text."""
    from . import versions
    try:
        old = desktop and versions.vtuple(desktop) < (2, 156)
    except Exception:                              # noqa: BLE001  an unknown version: no claim either way
        old = False
    vis = d.get("visual") or {}
    if not old or vis.get("visualType") != "cardVisual":
        return []
    if any(_has_measure(e.get("properties")) for e in (vis.get("objects") or {}).get("label") or []):
        return [f"Desktop {desktop} can't bind a card's label to a measure (it shows the field name): put the year in "
                "the card's subtitle, or a text box above it"]
    return []
