"""v1.13.16 (independent review 4): the whole-number columns of a made-up date table, decided by the script's
evidence or by one choice in the approval window; never by a column's name.

A table the script marks as a date table (dataCategory Time) and that the kit makes up (query-loaded) gets its days
from the date range. Its other whole-number columns are filled from the date only when the script says so:

  evidence (always filled, nothing asked)
    - the table's query computes the column from a date column: Table.AddColumn(..., "<col>", each Date.Year([d]))
      (Date.Year, Date.Month, Date.QuarterOfYear, Date.Day);
    - a label column the script computes from the date is sorted by the column: the label's format string says the
      part (DAX FORMAT ( [d], "mmm" ) or Power Query Date.MonthName / Date.ToText ( [d], "MMM" )), and a sort-by
      column must follow its label, so it holds that part.
  no evidence (one grouped choice, default no)
    - the rest (not a key, not joined, not computed by a formula): "fill these whole-number columns from the date
      column's year and month numbers?". The columns are offered in the order the script lists them: the first gets
      the year, the next the month number (fewer if the evidence already gave one of those parts); the window shows
      which column gets which, so the person decides, not the kit. Unticked (the default) they stay plain numbers.
      The answer is recorded in the contract (`datePlaceholders.choice`: "fill" or "leave"), so the approval covers
      it and a second run of the same model keeps it.
"""
import re

PARTS = ("year", "month", "quarter", "day")
PART_WORDS = {"year": "year", "month": "month number", "quarter": "quarter number", "day": "day of the month"}
OFFERED = ("year", "month")
CHOICE_FILL, CHOICE_LEAVE = "fill", "leave"

_Q = r'"((?:[^"]|"")+)"'
_COL = r'\[((?:[^\]]|\]\])+)\]'
M_PART = re.compile(r'Table\.AddColumn\s*\(\s*[^,]+?,\s*' + _Q + r'\s*,\s*each\s+Date\.(Year|Month|QuarterOfYear|Day)'
                    r'\s*\(\s*' + _COL + r'\s*\)', re.I)
M_LABEL = re.compile(r'Table\.AddColumn\s*\(\s*[^,]+?,\s*' + _Q + r'\s*,\s*each\s+Date\.(MonthName|ToText)\s*\(\s*'
                     + _COL + r'\s*(?:,\s*"([^"]*)")?', re.I)
M_FN = {"year": "year", "month": "month", "quarterofyear": "quarter", "day": "day"}
DAX_FORMAT = re.compile(r'^\s*FORMAT\s*\(\s*(?:\'(?:[^\']|\'\')+\'|[\w ]+)?\s*' + _COL + r'\s*,\s*"([^"]*)"\s*\)\s*$',
                        re.I)


def format_part(fmt, dax=True):
    """The one date part a format string writes, or None (a format of two parts says nothing about one column)."""
    f = (fmt or "").strip()
    if dax:
        f = f.lower()
        if re.fullmatch(r"m{1,4}", f):
            return "month"
        if re.fullmatch(r"y{2,4}", f):
            return "year"
        if f == "q":
            return "quarter"
        return None
    if re.fullmatch(r"M{1,4}", f):                       # Power Query (.NET) formats: M is the month, m the minute
        return "month"
    if re.fullmatch(r"y{2,4}", f):
        return "year"
    return None


def _unq(s):
    return s.replace('""', '"').replace("]]", "]")


def evidence(tb, m_text):
    """{column: {"part", "from", "evidence"}} for the whole-number columns the script ties to a date column."""
    cols = tb.get("columns") or {}
    dates = {x for x, v in cols.items() if v.get("type") == "dateTime"}
    found, labels = {}, {}
    for m in M_PART.finditer(m_text or ""):
        x, fn, d = _unq(m.group(1)), m.group(2).lower(), _unq(m.group(3))
        if x in cols and d in dates and cols[x].get("type") == "int64" and not cols[x].get("expression"):
            found[x] = {"part": M_FN[fn], "from": d, "evidence": "the table's query computes it from the date"}
    for m in M_LABEL.finditer(m_text or ""):
        x, fn, d, fmt = _unq(m.group(1)), m.group(2).lower(), _unq(m.group(3)), m.group(4)
        p = "month" if fn == "monthname" else format_part(fmt, dax=False)
        if x in cols and d in dates and p:
            labels[x] = (p, d)
    for x, v in cols.items():                            # a DAX label: FORMAT ( [Date], "mmm" )
        fm = DAX_FORMAT.match(v.get("expression") or "")
        if fm and _unq(fm.group(1)) in dates and format_part(fm.group(2)):
            labels[x] = (format_part(fm.group(2)), _unq(fm.group(1)))
    for x, (p, d) in labels.items():                     # a sort-by column follows its label
        sb = (cols.get(x) or {}).get("sortBy")
        if sb in cols and cols[sb].get("type") == "int64" and not cols[sb].get("expression") and sb not in found:
            found[sb] = {"part": p, "from": d, "evidence": "a label computed from the date is sorted by it"}
    return found


def placeholders(c, t, date_col, joined, parts_found):
    """The whole-number columns with no evidence, in script order, with the part each would get (year, then month,
    minus the parts the evidence already gave)."""
    tb = c["tables"][t]
    want = [p for p in OFFERED if p not in parts_found]
    out = []
    for x, v in (tb.get("columns") or {}).items():
        if not want:
            break
        if (v.get("type") != "int64" or v.get("expression") or v.get("isKey") or x in joined
                or x in (tb.get("dateParts") or {})):
            continue
        out.append({"table": t, "column": x, "part": want.pop(0), "from": date_col})
    return out


def annotate(c, m_texts):
    """Adds `dateParts` to each marked, made-up date table and `datePlaceholders` to the contract (both from the
    script only). `m_texts`: {table: its query text}."""
    from . import synthpipe as SP
    ones, many = SP.one_sides(c), SP.many_sides(c)
    offered = []
    for t, tb in c["tables"].items():
        if str(tb.get("dataCategory") or "").lower() != "time" or tb.get("source") != "m":
            continue
        try:
            dkey = SP.date_key(c, t, ones.get(t, []))
        except SP.Stop:
            continue                                     # said by the build, by kind
        if not dkey:
            continue
        ev = evidence(tb, m_texts.get(t, ""))
        if ev:
            tb["dateParts"] = ev
        joined = set(ones.get(t, [])) | set(many.get(t, {}))
        offered += placeholders(c, t, dkey, joined, {v["part"] for v in ev.values()})
    if offered:
        c["datePlaceholders"] = {"columns": offered, "choice": None}


def carry_choice(old, new):
    """The person's answer holds for the same columns (a new contract from the same script)."""
    o, n = (old or {}).get("datePlaceholders"), new.get("datePlaceholders")
    if o and n and o.get("columns") == n.get("columns") and o.get("choice"):
        n["choice"] = o["choice"]


def chosen(c):
    dp = c.get("datePlaceholders") or {}
    return dp.get("choice")


def record(c, fill):
    """The answer, recorded in the contract (before the approval, which then covers it)."""
    if c.get("datePlaceholders"):
        c["datePlaceholders"]["choice"] = CHOICE_FILL if fill else CHOICE_LEAVE
    return c


def question(c):
    """The one grouped question the window shows (None when there is nothing to ask)."""
    dp = c.get("datePlaceholders") or {}
    cols = dp.get("columns") or []
    if not cols:
        return None
    each = "; ".join(f"{x['table']}[{x['column']}] gets each date's {PART_WORDS[x['part']]}" for x in cols)
    return ("Fill these whole-number columns from the date column's year and month numbers? " + each
            + ". The script doesn't say what they hold; unticked, they stay plain numbers.")


def fills(c, t):
    """{column: (part, date column)} to fill in table t: the evidence, and the placeholders when the answer is fill."""
    tb = c["tables"].get(t) or {}
    out = {x: (v["part"], v["from"]) for x, v in (tb.get("dateParts") or {}).items()}
    if chosen(c) == CHOICE_FILL:
        for x in (c.get("datePlaceholders") or {}).get("columns") or []:
            if x["table"] == t:
                out[x["column"]] = (x["part"], x["from"])
    return out


def part_of(d, part):
    if d is None:
        return None
    return {"year": d.year, "month": d.month, "quarter": (d.month - 1) // 3 + 1, "day": d.day}[part]
