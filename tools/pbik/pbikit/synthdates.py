"""The whole-number and text columns of a made-up date table: filled from the date only by the script's evidence or by
the person's pick in the approval window; never by a column's name or its position (v1.13.18).

A table the script marks as a date table (dataCategory Time) and that the kit makes up (query-loaded) gets its days
from the date range. Each of its other whole-number or text columns (not a key, not joined, not computed by a formula)
gets one row in `contract["dateChoices"]["columns"]`:

  decided by the script's evidence (shown in the window with the reason; nothing asked)
    - the table's query computes the column from a date column: Table.AddColumn(..., "<col>", each Date.Year([d]))
      (Date.Year, Date.Month, Date.QuarterOfYear, Date.Day), or a text label: Date.MonthName([d]) or
      Date.ToText([d], "MMM");
    - a label computed from the date (DAX FORMAT ( [d], "mmm" ) or the query's label) is sorted by the column: a
      sort-by column follows its label, so it holds that part;
    - a text column sorted by another column of the table ("follows"): it gets that column's label (month names for
      month numbers, the year as text, Q1-Q4, the day as text) when that column is filled, else plain labels, one per
      sort value.
  open (the person picks; default "leave": plain made-up values)
    - every other column: leave as is, year, month number, month name (text columns only: a whole-number column can't
      hold words), quarter, day of month.

The picks are recorded in the contract before the approval (so the approval covers them) and carried to the next
contract made from the same script, so a second run asks nothing.
"""
import re

LEAVE, FOLLOWS = "leave", "follows"
INT_OPTIONS = [LEAVE, "year", "month", "quarter", "day"]
TEXT_OPTIONS = [LEAVE, "year", "month", "monthName", "quarter", "day"]
PART_WORDS = {LEAVE: "leave as is", "year": "year", "month": "month number", "monthName": "month name",
              "quarter": "quarter", "day": "day of month"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]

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


def _label_evidence(tb, m_text):
    """{text column: (part, date column, format)} for the text labels the table's query makes from the date."""
    cols = tb.get("columns") or {}
    dates = {x for x, v in cols.items() if v.get("type") == "dateTime"}
    out = {}
    for m in M_LABEL.finditer(m_text or ""):
        x, fn, d, fmt = _unq(m.group(1)), m.group(2).lower(), _unq(m.group(3)), m.group(4)
        p = "month" if fn == "monthname" else format_part(fmt, dax=False)
        if x in cols and d in dates and p and cols[x].get("type") == "string" and not cols[x].get("expression"):
            out[x] = ("monthName" if p == "month" else p, d, fmt or "MMMM")
    return out


def _row(t, x, typ, d, **k):
    return dict({"table": t, "column": x, "field": f"{t}[{x}]", "type": typ, "from": d,
                 "options": list(INT_OPTIONS if typ == "int64" else TEXT_OPTIONS), "choice": LEAVE,
                 "decided": False}, **k)


def annotate(c, m_texts):
    """Adds `dateParts` (the evidence) to each marked, made-up date table and `dateChoices` (one row per column) to the
    contract, from the script only. `m_texts`: {table: its query text}."""
    from . import names as N, synthpipe as SP
    ones, many = SP.one_sides(c), SP.many_sides(c)
    rows = []
    for t, tb in c["tables"].items():
        if str(tb.get("dataCategory") or "").lower() != "time" or tb.get("source") != "m":
            continue
        try:
            dkey = SP.date_key(c, t, ones.get(t, []))
        except SP.Stop:
            continue                                     # said by the build, by kind
        if not dkey:
            continue
        cols = tb.get("columns") or {}
        ev = evidence(tb, m_texts.get(t, ""))
        if ev:
            tb["dateParts"] = ev
        labels = _label_evidence(tb, m_texts.get(t, ""))
        joined = set(ones.get(t, [])) | set(many.get(t, {}))
        mine = {}
        for x, v in cols.items():                        # the script's order; the name decides nothing
            typ = v.get("type")
            if x == dkey or typ not in ("int64", "string") or v.get("expression") or v.get("isKey") or x in joined:
                continue
            if x in ev:
                mine[x] = _row(t, x, typ, ev[x]["from"], choice=ev[x]["part"], decided=True,
                               reason=ev[x]["evidence"])
            elif x in labels:
                p, d, fmt = labels[x]
                mine[x] = _row(t, x, typ, d, choice=p, decided=True, format=fmt,
                               reason="the table's query makes it from the date")
            else:
                mine[x] = _row(t, x, typ, dkey)
        for x, r in list(mine.items()):                  # a text column sorted by another column follows it
            sb = N.find(cols, (cols.get(x) or {}).get("sortBy") or "")
            if r["type"] != "string" or r["decided"] or not sb or sb == x:
                continue
            if sb in mine:
                r.update(choice=FOLLOWS, decided=True, follows=sb,
                         reason=f"it is sorted by {t}[{sb}], so it gets that column's label when that column is "
                                "filled from the date, else plain labels")
            else:                                        # sorted by a key or a formula: its labels follow that
                del mine[x]                              # column (one per sort value), nothing to pick
        rows += list(mine.values())
    if rows:
        c["dateChoices"] = {"columns": rows}


def rows_of(c):
    return list((c.get("dateChoices") or {}).get("columns") or [])


def find(c, t, x):
    for r in rows_of(c):
        if r["table"] == t and r["column"] == x:
            return r
    return None


def pick(c, t, x, part):
    """The person's pick for one column, recorded in the contract (before the approval, which then covers it)."""
    from .synth import ContractError
    r = find(c, t, x)
    if r is None:
        raise ContractError(f"{t}[{x}] isn't a date-table column the window offers")
    if r["decided"]:
        raise ContractError(f"{t}[{x}] is decided by the script ({r['reason']})")
    if part not in r["options"]:
        raise ContractError(f"{t}[{x}] can't hold the {PART_WORDS.get(part, part)} (a "
                            f"{'whole-number' if r['type'] == 'int64' else 'text'} column): "
                            + ", ".join(PART_WORDS[o] for o in r["options"]))
    r["choice"] = part
    return c


def record_picks(c, picks):
    """picks: {"Table[Column]": part}; every column not named stays as it is (default leave)."""
    for f, part in (picks or {}).items():
        r = next((r for r in rows_of(c) if r["field"] == f), None)
        if r is None:
            from .synth import ContractError
            raise ContractError(f"{f} isn't a date-table column the window offers")
        pick(c, r["table"], r["column"], part)
    return c


def picks(c):
    return {r["field"]: r["choice"] for r in rows_of(c) if not r["decided"] and r["choice"] != LEAVE}


def without_picks(c):
    """A copy of contract c with every open row left: what the checks before the window ran on."""
    import copy
    cc = copy.deepcopy(c)
    for r in rows_of(cc):
        if not r["decided"]:
            r["choice"] = LEAVE
    return cc


def carry_choice(old, new):
    """The person's picks hold for the same columns (a new contract from the same script)."""
    was = {(r["table"], r["column"], r["type"]): r for r in rows_of(old or {}) if not r.get("decided")}
    for r in rows_of(new):
        o = was.get((r["table"], r["column"], r["type"]))
        if o and not r["decided"] and o.get("choice") in r["options"]:
            r["choice"] = o["choice"]


def open_rows(c):
    return [r for r in rows_of(c) if not r["decided"]]


def window_rows(c):
    """The rows the approval window shows: an open row has a list to pick from (default leave), a decided one its
    reason. [] when the model has no made-up date table."""
    out = []
    for r in rows_of(c):
        kind = "whole number" if r["type"] == "int64" else "text"
        if r["decided"]:
            what = (f"follows {r['table']}[{r['follows']}]" if r["choice"] == FOLLOWS
                    else PART_WORDS.get(r["choice"], r["choice"]))
            out.append({"field": r["field"], "decided": True, "label": f"{r['field']} ({kind}): {what}",
                        "reason": r["reason"]})
        else:
            out.append({"field": r["field"], "decided": False, "label": f"{r['field']} ({kind})",
                        "options": [(o, PART_WORDS[o]) for o in r["options"]], "default": LEAVE})
    return out


def lines(c):
    """Plain lines for the window's text and the run's summary."""
    out = []
    for r in rows_of(c):
        if r["decided"]:
            what = (f"follows {r['table']}[{r['follows']}]" if r["choice"] == FOLLOWS
                    else PART_WORDS.get(r["choice"], r["choice"]))
            out.append(f"{r['field']}: {what} (decided by the script: {r['reason']})")
        else:
            out.append(f"{r['field']}: {PART_WORDS[r['choice']]}" + (" (your pick)" if r["choice"] != LEAVE else ""))
    return out


def fills(c, t):
    """{column: (part, date column, format)} to fill in table t: the decided rows and the person's picks; a text
    column that follows a filled column gets that column's part as its label."""
    rows = {r["column"]: r for r in rows_of(c) if r["table"] == t}
    out = {}
    for x, r in rows.items():
        if r["choice"] not in (LEAVE, FOLLOWS):
            out[x] = (r["choice"], r["from"], r.get("format"))
    for x, r in rows.items():
        if r["choice"] == FOLLOWS and r["follows"] in out:
            p = out[r["follows"]][0]
            out[x] = ("monthName" if p in ("month", "monthName") else p, out[r["follows"]][1], None)
    return out


def value_of(d, part, typ, fmt=None):
    """The value a row's date gives for a part, as the column's type holds it."""
    if d is None:
        return None
    if part == "monthName":
        name = MONTHS[d.month - 1]
        return name[:3] if (fmt or "").strip() == "MMM" else name
    n = {"year": d.year, "month": d.month, "quarter": (d.month - 1) // 3 + 1, "day": d.day}[part]
    if typ == "string":
        return f"Q{n}" if part == "quarter" else str(n)
    return n
