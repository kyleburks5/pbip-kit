"""What looks like personal data (v1.13.2): one place for the patterns the kit refuses or blanks.

Used where real text reaches the kit: option-table labels kept in a made-up model (refused when one looks personal),
and the references a person gives (BRDs, notes, wireframes: blanked before the agent sees them, with a one-line note
of what was replaced). Patterns, never a list of real values. A match is "looks like", not proof: the kit errs on the
side of blanking.
"""
import re

# (kind, pattern): IDs, contact details and numbers that identify a person
PATTERNS = [
    ("SSN-like number", re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")),
    ("email address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone number", re.compile(r"(?<![\w.])(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\w|\.\d)")),
    ("card-like number", re.compile(r"\b(?:\d{4}[ -]){3}\d{4}\b")),
    ("long ID number", re.compile(r"(?<![\w.,])\d{9,}(?![\w,]|\.\d)")),
    ("date of birth", re.compile(r"(?i)\b(?:dob|date of birth|birth ?date)\b\s*[:=]?\s*\S+")),
]
# field names that hold personal data whatever their values (the "hard lock" names); a layer adds its own
HARD_NAMES = re.compile(r"(?i)\b(ssn|social security|national insurance|passport|driver'?s? licen[cs]e|"
                        r"date of birth|dob|birth ?date|medical record|mrn|patient (?:id|name)|member (?:id|name)|"
                        r"home address|street address|tax id|tin|bank account|iban|routing number)\b")
PLACEHOLDER = "[removed: {kind}]"


def find(text):
    """[(kind, matched text)] of what looks personal in `text`."""
    out = []
    for kind, pat in PATTERNS:
        for m in pat.finditer(text or ""):
            out.append((kind, m.group(0)))
    return out


def looks_personal(value):
    """The kind of personal data a single value looks like, or None."""
    s = str(value or "")
    hit = find(s)
    if hit:
        return hit[0][0]
    if HARD_NAMES.search(s):
        return "a personal-data field name"
    return None


def blank(text, extra_names=()):
    """(clean text, {kind: count}): every value that looks personal replaced with a placeholder, and the values next
    to a hard-lock field name (`SSN: 123...`) too. `extra_names`: the layer's warning or restricted names (globs)."""
    counts = {}

    def sub(kind):
        def f(m):
            counts[kind] = counts.get(kind, 0) + 1
            return PLACEHOLDER.format(kind=kind)
        return f
    t = text or ""
    for kind, pat in PATTERNS:
        t = pat.sub(sub(kind), t)
    # "<hard name>: <value>" -> the value blanked (the name stays: it is design information)
    hard = re.compile(r"(?i)(?P<name>" + HARD_NAMES.pattern[4:] + r")(?P<sep>\s*[:=]\s*)"
                      r"(?P<val>[^\s,;<|]{2,})")
    t = hard.sub(lambda m: m.group("name") + m.group("sep") + (
        m.group("val") if m.group("val").startswith("[removed") else sub("value of a personal-data field")(m)), t)
    return t, counts


def note(counts):
    """One plain line of what was replaced, or None."""
    if not counts:
        return None
    parts = [f"{n} {k}{'s' if n > 1 and not k.endswith('s') else ''}" for k, n in sorted(counts.items())]
    return "Replaced what looked like personal data before reading: " + ", ".join(parts) + "."
