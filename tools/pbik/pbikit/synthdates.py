"""The whole-number and text columns beside a made-up table's dates: filled from a date only by the script's
evidence or by the person's pick in the approval window; never by a column's name or its position (v1.13.18; v1.13.19:
any table with a date column, read columns only, and the date column picked too).

Every table the kit makes up (query-loaded) that has at least one date column, marked as a date table or not. A
marked date table gets its days from the date range; any other table its own made-up dates. Each of its other
whole-number or text columns (not a key, not joined, not computed by a formula) is one of:

  decided by the script's evidence (shown in the window with the reason; nothing asked)
    - the table's query computes the column from a date column: Table.AddColumn(..., "<col>", each Date.Year([d]))
      (Date.Year, Date.Month, Date.QuarterOfYear, Date.Day), or a text label: Date.MonthName([d]) or
      Date.ToText([d], "MMM");
    - a label computed from the date (DAX FORMAT ( [d], "mmm" ) or the query's label) is sorted by the column: a
      sort-by column follows its label, so it holds that part;
    - a text column sorted by another column of the table ("follows"): it gets that column's label (month names for
      month numbers, the year as text, Q1-Q4, the day as text) when that column is filled, else plain labels, one per
      sort value.
  open, when something reads it (a measure, a formula-built table or column, a sort-by, a relationship or a visual):
    the person picks; default "leave" (plain made-up values). The choices: leave as is, year, month number, month name
    (text columns only: a whole-number column can't hold words), quarter, day of month, year-month number (yyyymm),
    date as number (yyyymmdd), each "of" one of the table's date columns (the person picks which). A calculated
    column that combines it with a part of one of the table's dates (it x 100 + the month of a date) is shown as a
    hint; the pick stays the person's.
  read by nothing: left as is, never asked, counted in the window ("n columns read by nothing").

The picks are recorded in the contract before the approval (so the approval covers them) and carried to the next
contract made from the same script, so a second run asks nothing.
"""
import re

LEAVE, FOLLOWS = "leave", "follows"
INT_OPTIONS = [LEAVE, "year", "month", "quarter", "day", "yyyymm", "yyyymmdd"]
TEXT_OPTIONS = [LEAVE, "year", "month", "monthName", "quarter", "day", "yyyymm", "yyyymmdd"]
PART_WORDS = {LEAVE: "leave as is", "year": "year", "month": "month number", "monthName": "month name",
              "quarter": "quarter", "day": "day of month", "yyyymm": "year-month number yyyymm",
              "yyyymmdd": "date as number yyyymmdd"}
AT = "@"                                                 # "year@Month End": a part of one of the table's dates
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


def _row(t, x, typ, d, dates=None, **k):
    return dict({"table": t, "column": x, "field": f"{t}[{x}]", "type": typ, "from": d, "dates": list(dates or [d]),
                 "options": list(INT_OPTIONS if typ == "int64" else TEXT_OPTIONS), "choice": LEAVE,
                 "decided": False}, **k)


_REF = re.compile(r"('(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[((?:[^\]]|\]\])+)\]")


def reads(c, used=()):
    """{(table, column)} something reads: a measure, a formula (DAX table, calculated column, calculation item), a
    sort-by, a relationship, or a visual (`used`: [(table, column)] from the layout). Name-free: references only."""
    from . import names as N, synthpipe as SP, tmdl
    tables = c["tables"]
    out = set()

    def add(t, x):
        tt = N.find(tables, t or "")
        if tt and N.find(tables[tt]["columns"], x):
            out.add((tt, N.find(tables[tt]["columns"], x)))

    def scan(expr, home=None, reads_=()):
        code = tmdl.strip_dax(expr or "")[0]
        for m in _REF.finditer(code):
            t = tmdl.unquote(m.group(1)) if m.group(1) else None
            x = m.group(2).replace("]]", "]")
            if t:
                add(t, x)
            else:
                for h in ([home] if home else []) + list(reads_):
                    add(h, x)

    for t, tb in tables.items():
        for mm in (tb.get("measures") or {}).values():
            scan(mm.get("expression"))
        for x, col in tb["columns"].items():
            if col.get("expression"):
                scan(col["expression"], home=t)
            sb = N.find(tb["columns"], col.get("sortBy") or "")
            if sb:
                out.add((t, sb))
        if tb.get("expression"):
            scan(tb["expression"], reads_=SP.tables_read(c, tb["expression"]))
        for it in ((tb.get("calculationGroup") or {}).get("items") or []):
            scan(it.get("expression"))
    for ft, fc, tt, tc, r in SP.relations(c):
        out.add((ft, fc))
        out.add((tt, tc))
    for t, x in used or ():
        if t:
            add(t, x)
    return out


def _part_node(node, t, cols):
    """(part, date column) when a parsed formula is YEAR / MONTH / DAY / QUARTER of one of table t's date columns,
    directly or through another calculated column of t that is one."""
    from . import daxeval as DE
    if not isinstance(node, tuple) or not node:
        return None
    if node[0] == "call" and node[1] in ("YEAR", "MONTH", "DAY", "QUARTER") and len(node[2]) == 1:
        a = node[2][0]
        if a[0] == "col" and (a[1] in (None, t)) and (cols.get(a[2]) or {}).get("type") == "dateTime":
            return {"YEAR": "year", "MONTH": "month", "DAY": "day", "QUARTER": "quarter"}[node[1]], a[2]
    if node[0] == "col" and node[1] in (None, t) and (cols.get(node[2]) or {}).get("expression"):
        try:
            return _part_node(DE.parse(cols[node[2]]["expression"]), t, cols)
        except Exception:                                # noqa: BLE001  not read: no hint
            return None
    return None


def _terms(node, coef=1):
    """A sum as [(coefficient, atom)]: a + b, a - b, a * 100, 100 * a."""
    if isinstance(node, tuple) and node and node[0] == "bin" and node[1] in ("+", "-"):
        return _terms(node[2], coef) + _terms(node[3], coef if node[1] == "+" else -coef)
    if isinstance(node, tuple) and node and node[0] == "bin" and node[1] == "*":
        a, b = node[2], node[3]
        if b[0] == "num":
            return _terms(a, coef * b[1])
        if a[0] == "num":
            return _terms(b, coef * a[1])
    return [(coef, node)]


def hints(c, t):
    """{column: {"part", "from", "why"}}: a calculated column of t combines the column with a part of one of t's dates
    (the column x 100 + the month of a date: the column looks like that date's year). A hint only: never decided."""
    from . import daxeval as DE
    cols = c["tables"][t]["columns"]
    out = {}
    for y, col in cols.items():
        if not col.get("expression"):
            continue
        try:
            node = DE.parse(col["expression"])
        except Exception:                                # noqa: BLE001  not read: no hint
            continue
        terms = _terms(node)
        if len(terms) < 2:
            continue
        parts = {k: _part_node(a, t, cols) for k, (_, a) in enumerate(terms)}
        plain = {k: a[2] for k, (_, a) in enumerate(terms) if a[0] == "col" and a[1] in (None, t)
                 and not (cols.get(a[2]) or {}).get("expression") and (cols.get(a[2]) or {}).get("type") in
                 ("int64", "string")}
        coef = {k: cf for k, (cf, _) in enumerate(terms)}
        for k, x in plain.items():
            others = {coef[j]: parts[j] for j in parts if j != k and parts[j]}
            if coef[k] == 100 and others.get(1, (None,))[0] == "month":
                d = others[1][1]
                out[x] = {"part": "year", "from": d, "why": f"{t}[{y}] multiplies it by 100 and adds the month of {d}"}
            elif coef[k] == 10000 and others.get(100, (None,))[0] == "month":
                d = others[100][1]
                out[x] = {"part": "year", "from": d,
                          "why": f"{t}[{y}] multiplies it by 10000 and adds the month of {d} x 100"}
            elif coef[k] == 1 and others.get(100, (None,))[0] == "year":
                d = others[100][1]
                out[x] = {"part": "month", "from": d, "why": f"{t}[{y}] adds it to the year of {d} x 100"}
    return out


def annotate(c, m_texts, used=None):
    """Adds `dateParts` (the evidence) to each made-up table with a date column and `dateChoices` (one row per column
    that is decided or read; a count of those nothing reads) to the contract, from the script only. `m_texts`:
    {table: its query text}; `used`: [(table, column)] the layout's visuals name (None: none known)."""
    from . import names as N, synthpipe as SP
    ones, many = SP.one_sides(c), SP.many_sides(c)
    read = reads(c, used or ())
    rows, unread = [], 0
    for t, tb in c["tables"].items():
        if tb.get("source") != "m":
            continue
        cols = tb.get("columns") or {}
        dates = [x for x, v in cols.items() if v.get("type") == "dateTime" and not v.get("expression")]
        if not dates:
            continue
        dkey = None
        if str(tb.get("dataCategory") or "").lower() == "time":
            try:
                dkey = SP.date_key(c, t, ones.get(t, []))
            except SP.Stop:
                continue                                 # said by the build, by kind
        first = dkey or dates[0]
        order = [first] + [d for d in dates if d != first]
        ev = evidence(tb, m_texts.get(t, ""))
        if ev:
            tb["dateParts"] = ev
        labels = _label_evidence(tb, m_texts.get(t, ""))
        hint = hints(c, t)
        joined = set(ones.get(t, [])) | set(many.get(t, {}))
        mine = {}
        for x, v in cols.items():                        # the script's order; the name decides nothing
            typ = v.get("type")
            if x == dkey or typ not in ("int64", "string") or v.get("expression") or v.get("isKey") or x in joined:
                continue
            if x in ev:
                mine[x] = _row(t, x, typ, ev[x]["from"], order, choice=ev[x]["part"], decided=True,
                               reason=ev[x]["evidence"])
            elif x in labels:
                p, d, fmt = labels[x]
                mine[x] = _row(t, x, typ, d, order, choice=p, decided=True, format=fmt,
                               reason="the table's query makes it from the date")
            else:
                mine[x] = _row(t, x, typ, (hint.get(x) or {}).get("from") or first, order)
                if x in hint:
                    mine[x]["hint"] = hint[x]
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
        for x, r in list(mine.items()):                  # v1.13.19: only what something reads is asked
            if not r["decided"] and (t, x) not in read:
                del mine[x]
                unread += 1
        rows += list(mine.values())
    if rows or unread:
        c["dateChoices"] = {"columns": rows}
        if unread:
            c["dateChoices"]["unread"] = unread


def rows_of(c):
    return list((c.get("dateChoices") or {}).get("columns") or [])


def find(c, t, x):
    for r in rows_of(c):
        if r["table"] == t and r["column"] == x:
            return r
    return None


def split_pick(value):
    """"year@Month End" -> ("year", "Month End"); "year" -> ("year", None)."""
    part, _, d = str(value).partition(AT)
    return part, (d or None)


def pick(c, t, x, part):
    """The person's pick for one column, recorded in the contract (before the approval, which then covers it).
    `part`: a part ("year") of the row's date column, or a part of one of the table's dates ("year@Month End")."""
    from .synth import ContractError
    r = find(c, t, x)
    if r is None:
        raise ContractError(f"{t}[{x}] isn't a column beside a date the window offers")
    if r["decided"]:
        raise ContractError(f"{t}[{x}] is decided by the script ({r['reason']})")
    part, d = split_pick(part)
    if part not in r["options"]:
        raise ContractError(f"{t}[{x}] can't hold the {PART_WORDS.get(part, part)} (a "
                            f"{'whole-number' if r['type'] == 'int64' else 'text'} column): "
                            + ", ".join(PART_WORDS[o] for o in r["options"]))
    dates = r.get("dates") or [r["from"]]
    if d is not None and d not in dates:
        raise ContractError(f"{t}[{x}]: {d} isn't one of the table's date columns (" + ", ".join(dates) + ")")
    r["choice"] = part
    if d is not None:
        r["from"] = d
    return c


def record_picks(c, picks):
    """picks: {"Table[Column]": part}; every column not named stays as it is (default leave)."""
    for f, part in (picks or {}).items():
        r = next((r for r in rows_of(c) if r["field"] == f), None)
        if r is None:
            from .synth import ContractError
            raise ContractError(f"{f} isn't a column beside a date the window offers")
        pick(c, r["table"], r["column"], part)
    return c


def picks(c):
    return {r["field"]: (r["choice"] if len(r.get("dates") or [r["from"]]) == 1 else f"{r['choice']}{AT}{r['from']}")
            for r in rows_of(c) if not r["decided"] and r["choice"] != LEAVE}


def pick_words(r):
    """"year of Month End" (the date column said when the table has more than one)."""
    w = PART_WORDS.get(r["choice"], r["choice"])
    return w if r["choice"] in (LEAVE, FOLLOWS) or len(r.get("dates") or [r["from"]]) == 1 else f"{w} of {r['from']}"


def words_of(value):
    part, d = split_pick(value)
    return PART_WORDS.get(part, part) + (f" of {d}" if d else "")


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
        if o and not r["decided"] and o.get("choice") in r["options"] and \
                o.get("from") in (r.get("dates") or [r["from"]]):
            r["choice"], r["from"] = o["choice"], o["from"]


def open_rows(c):
    return [r for r in rows_of(c) if not r["decided"]]


def unread(c):
    return int((c.get("dateChoices") or {}).get("unread") or 0)


def unread_line(c):
    n = unread(c)
    if not n:
        return None
    return (f"{n} whole-number or text column{'s' if n != 1 else ''} beside dates read by nothing (no measure, formula, "
            "sort-by, relationship or visual): left as is, not asked.")


def _options(r):
    dates = r.get("dates") or [r["from"]]
    out = [(LEAVE, PART_WORDS[LEAVE])]
    for o in r["options"]:
        if o == LEAVE:
            continue
        if len(dates) == 1:
            out.append((o, PART_WORDS[o]))
        else:
            out += [(f"{o}{AT}{d}", f"{PART_WORDS[o]} of {d}") for d in dates]
    return out


def _hint_words(r):
    h = r.get("hint")
    if not h:
        return ""
    return f" (hint: {PART_WORDS[h['part']]} of {h['from']}: {h['why']})"


def window_rows(c):
    """The rows the approval window shows: an open row has a list to pick from (default leave; a part of each of the
    table's dates), with its hint; a decided one its reason. [] when nothing is decided or read."""
    out = []
    for r in rows_of(c):
        kind = "whole number" if r["type"] == "int64" else "text"
        if r["decided"]:
            what = (f"follows {r['table']}[{r['follows']}]" if r["choice"] == FOLLOWS
                    else PART_WORDS.get(r["choice"], r["choice"]))
            out.append({"field": r["field"], "decided": True, "label": f"{r['field']} ({kind}): {what}",
                        "reason": r["reason"]})
        else:
            row = {"field": r["field"], "decided": False, "label": f"{r['field']} ({kind})",
                   "options": _options(r), "default": LEAVE}
            if r.get("hint"):
                row["hint"] = dict(r["hint"], words=_hint_words(r).strip()[1:-1])
            out.append(row)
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
            out.append(f"{r['field']}: {pick_words(r)}" + (" (your pick)" if r["choice"] != LEAVE else "")
                       + (_hint_words(r) if r["choice"] == LEAVE else ""))
    ul = unread_line(c)
    if ul:
        out.append(ul)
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
    n = {"year": d.year, "month": d.month, "quarter": (d.month - 1) // 3 + 1, "day": d.day,
         "yyyymm": d.year * 100 + d.month, "yyyymmdd": d.year * 10000 + d.month * 100 + d.day}[part]
    if typ == "string":
        return f"Q{n}" if part == "quarter" else str(n)
    return n
