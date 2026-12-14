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
  open, when its values are shown, grouped, sorted by or joined on (a visual, a sort-by, a hierarchy, a relationship,
  a formula that groups by it; v1.13.21, synthreads.grouped): the person picks; default "leave" (plain made-up values). The choices: leave as is, year, month number, month name
    (text columns only: a whole-number column can't hold words), quarter, day of month, year-month number (yyyymm),
    date as number (yyyymmdd), each "of" one of the table's date columns (the person picks which). A calculated
    column that combines it with a part of one of the table's dates (it x 100 + the month of a date) is shown as a
    hint; the pick stays the person's.
  only added up, counted or compared with a value, or read by nothing: left as is, never asked, counted in the window.

The picks are recorded in the contract before the approval (so the approval covers them) and carried to the next
contract made from the same script, so a second run asks nothing.
"""
import re

from . import tmdl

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


# ---------------------------------------------------------------- the table's query (v1.13.20: only when exact)
M_PARTS = {"year": "year", "month": "month", "quarterofyear": "quarter", "day": "day"}
M_NUMBER_TEXT = {"yyyymm": "yyyymm", "yyyymmdd": "yyyymmdd"}
BENIGN_STEPS = {"transformcolumntypes", "selectcolumns", "reordercolumns", "sort", "buffer", "removecolumns",
                "addindexcolumn", "first", "firstn", "lastn", "selectrows", "distinct", "addcolumn"}


def m_code(text):
    """M with its comments taken out (strings kept)."""
    out, k, n = [], 0, len(text or "")
    while k < n:
        ch = text[k]
        if ch == '"':
            j = k + 1
            while j < n and not (text[j] == '"' and (j + 1 >= n or text[j + 1] != '"')):
                j += 2 if text[j] == '"' else 1
            out.append(text[k:j + 1])
            k = j + 1
        elif text.startswith("//", k):
            j = text.find("\n", k)
            k = n if j < 0 else j
        elif text.startswith("/*", k):
            j = text.find("*/", k + 2)
            k = n if j < 0 else j + 2
        else:
            out.append(ch)
            k += 1
    return "".join(out)


def _m_args(code, k):
    """The top-level arguments of the call whose "(" is at code[k], and the index after its ")"."""
    out, depth, cur, j, n = [], 0, "", k + 1, len(code)
    while j < n:
        ch = code[j]
        if ch == '"':
            e = j + 1
            while e < n and not (code[e] == '"' and (e + 1 >= n or code[e + 1] != '"')):
                e += 2 if code[e] == '"' else 1
            cur += code[j:e + 1]
            j = e + 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                out.append(cur.strip())
                return out, j + 1
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
            j += 1
            continue
        cur += ch
        j += 1
    return None, n


def m_steps(text):
    """[(function, [arguments], position)] for every Table.<function>( ... ) call in the query, in order."""
    code = m_code(text)
    out = []
    for m in re.finditer(r"\bTable\.(\w+)\s*\(", code):
        args, _ = _m_args(code, m.end() - 1)
        if args is not None:
            out.append((m.group(1).lower(), args, m.start()))
    return code, out


def _lit(s):
    s = (s or "").strip()
    return s[1:-1].replace('""', '"') if len(s) >= 2 and s[0] == '"' and s[-1] == '"' else None


def _bare(e):
    """e without parentheses around the whole of it."""
    e = e.strip()
    while e.startswith("(") and e.endswith(")"):
        depth, k = 0, 0
        for k, ch in enumerate(e):
            depth += 1 if ch == "(" else -1 if ch == ")" else 0
            if depth == 0:
                break
        if k != len(e) - 1:
            break
        e = e[1:-1].strip()
    return e


_COLREF = r"\s*_?\[((?:[^\]]|\]\])+)\]\s*"


def _m_part(e):
    """(part, date column) when e is exactly one date part of a column, else None."""
    e = _bare(e)
    m = re.fullmatch(r"Date\.(Year|Month|QuarterOfYear|Day)\s*\(" + _COLREF + r"\)", e, re.I)
    if m:
        return M_PARTS[m.group(1).lower()], _unq(m.group(2))
    m = re.fullmatch(r"(?:Number\.From|Int64\.From|Number\.FromText)\s*\(\s*Date\.ToText\s*\(" + _COLREF +
                     r',\s*"(yyyyMM|yyyyMMdd)"\s*\)\s*\)', e)
    if m:
        return M_NUMBER_TEXT[m.group(2).lower()], _unq(m.group(1))
    return None


def _m_exact(e):
    """(part, date column) when a query step's expression is exactly a date part of one date column (year, month,
    quarter, day, yyyymm as year x 100 + month, yyyymmdd as year x 10000 + month x 100 + day), else None."""
    e = _bare(e)
    one = _m_part(e)
    if one:
        return one
    terms = _split_top(e, "+")
    if len(terms) < 2:
        return None
    got = {}
    for term in terms:
        fs = _split_top(term, "*")
        nums = [f for f in fs if re.fullmatch(r"\s*\d+\s*", f)]
        parts = [_m_part(f) for f in fs if not re.fullmatch(r"\s*\d+\s*", f)]
        if len(parts) != 1 or parts[0] is None or len(nums) > 1 or len(fs) != len(nums) + 1:
            return None
        p, d = parts[0]
        got[p] = (int(nums[0]) if nums else 1, d)
    days = {d for _, d in got.values()}
    if len(days) != 1:
        return None
    shape = {p: k for p, (k, _) in got.items()}
    if shape == {"year": 100, "month": 1}:
        return "yyyymm", days.pop()
    if shape == {"year": 10000, "month": 100, "day": 1}:
        return "yyyymmdd", days.pop()
    return None


def _split_top(e, op):
    out, depth, cur, k = [], 0, "", 0
    while k < len(e):
        ch = e[k]
        if ch == '"':
            j = e.find('"', k + 1)
            j = len(e) - 1 if j < 0 else j
            cur += e[k:j + 1]
            k = j + 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == op and depth == 0:
            out.append(cur)
            cur = ""
        elif ch in "+-*/&<>=" and depth == 0 and ch != op and not (ch == "-" and not cur.strip()) \
                and not (op == "+" and ch == "*"):
            return [e]                                   # another operator at the top: not a plain sum or product
        else:
            cur += ch
        k += 1
    out.append(cur)
    if any(re.search(r"\b(if|then|else|and|or|not)\b", term) for term in out):
        return [e]
    return out


def _m_hint(e):
    """(part, date column) of the first date part an expression starts from (a hint only), else None."""
    m = re.search(r"Date\.(Year|Month|QuarterOfYear|Day)\s*\(" + _COLREF + r"\)", e, re.I)
    if m:
        return M_PARTS[m.group(1).lower()], _unq(m.group(2))
    m = re.search(r"Date\.(Year|Month|QuarterOfYear|Day)\s*\([^\[\]]*?_?\[((?:[^\]]|\]\])+)\]", e, re.I)
    if m:                                             # a part of something made from the column (an offset)
        return M_PARTS[m.group(1).lower()], _unq(m.group(2))
    m = re.search(r"Date\.MonthName\s*\(" + _COLREF, e)
    if m:
        return "monthName", _unq(m.group(1))
    m = re.search(r"Date\.ToText\s*\(" + _COLREF + r',\s*"([^"]*)"', e)
    if m:
        f = m.group(2)
        p = M_NUMBER_TEXT.get(f.lower()) or format_part(f, dax=False)
        if p:
            return p, _unq(m.group(1))
    return None


def _m_label(e):
    """(part, date column, format) when e is exactly a month name or a one-part date text of a column."""
    e = _bare(e)
    m = re.fullmatch(r"Date\.MonthName\s*\(" + _COLREF + r'(?:,\s*"[^"]*")?\s*\)', e)
    if m:
        return "month", _unq(m.group(1)), None
    m = re.fullmatch(r"Date\.ToText\s*\(" + _COLREF + r',\s*"([^"]*)"(?:\s*,\s*"[^"]*")?\s*\)', e)
    if m and format_part(m.group(2), dax=False):
        return format_part(m.group(2), dax=False), _unq(m.group(1)), m.group(2)
    return None


def _source_names(tb):
    """{the query's column name: the model's column}: each column by its sourceColumn, never by its own name."""
    out = {}
    for x, v in (tb.get("columns") or {}).items():
        if v.get("expression"):
            continue
        src = next((ln.split(":", 1)[1].strip() for p in v.get("props") or [] if p.get("key") == "sourceColumn"
                    for ln in p.get("lines", [])[:1] if ":" in ln), None)
        out[tmdl.unquote_value(src) if src else x] = x
    return out


def query_facts(tb, m_text):
    """{column: (kind, part, date column, format, why)} from the table's query, kind "exact" or "hint"."""
    cols = tb.get("columns") or {}
    by_src = _source_names(tb)
    code, steps = m_steps(m_text or "")
    out = {}
    for k, (fn, args, pos) in enumerate(steps):
        if fn != "addcolumn" or len(args) < 3:
            continue
        name, expr = _lit(args[1]), args[2].strip()
        x = by_src.get(name) if name is not None else None
        if not x:
            continue
        each = re.match(r"each\b", expr)
        body = expr[each.end():] if each else None
        exact = _m_exact(body) if body is not None else None
        label = _m_label(body) if body is not None else None
        hint = _m_hint(expr)
        ex = exact or label
        if ex:
            d = by_src.get(ex[1])
            later = [s for s in steps[k + 1:] if s[0] not in BENIGN_STEPS and any(
                _lit(a) in (name, ex[1]) or re.search(r'"' + re.escape(name) + r'"|"' + re.escape(ex[1]) + r'"', a)
                for a in s[1])]
            again = [s for s in steps[k + 1:] if s[0] == "addcolumn" and len(s[1]) > 1 and _lit(s[1][1]) == name]
            if d and cols.get(d, {}).get("type") == "dateTime" and not later and not again and x not in out:
                out[x] = ("exact", ex[0], d, label[2] if label else None, "the table's query computes it exactly")
                continue
            if d and cols.get(d, {}).get("type") == "dateTime":
                out[x] = ("hint", ex[0], d, None, f"the table's query makes it from the {PART_WORDS.get(ex[0], ex[0])} "
                          f"of {d}, then a later step changes it")
                continue
        if hint:
            d = by_src.get(hint[1])
            if d and cols.get(d, {}).get("type") == "dateTime":
                out[x] = ("hint", hint[0], d, None, f"the table's query starts from the "
                          f"{PART_WORDS.get(hint[0], hint[0])} of {d} but doesn't keep it as it is")
    return out


def evidence(tb, m_text):
    """{column: {"part", "from", "evidence"}} for the whole-number columns the table's query computes exactly as a
    date part of a date column (v1.13.20: only exactly; anything else is a hint, never decided)."""
    cols = tb.get("columns") or {}
    out = {}
    for x, (kind, p, d, fmt, why) in query_facts(tb, m_text).items():
        if kind == "exact" and cols[x].get("type") == "int64" and p in INT_OPTIONS:
            out[x] = {"part": p, "from": d, "evidence": "the table's query computes it from the date (exactly one date part)"}
    return out


def _label_evidence(tb, m_text):
    """{text column: (part, date column, format)} for the labels the table's query makes exactly from the date."""
    cols = tb.get("columns") or {}
    out = {}
    for x, (kind, p, d, fmt, why) in query_facts(tb, m_text).items():
        if kind == "exact" and cols[x].get("type") == "string" and p in ("month", "year", "quarter") and \
                (fmt is not None or p == "month"):
            out[x] = ("monthName" if p == "month" else p, d, fmt or "MMMM")
    return out


def label_sources(tb, m_text):
    """{label column: (part, date column, format)}: the labels made exactly from a date (the query's, and a DAX
    FORMAT ( [Date], "mmm" ) column), for the number columns that sort them (a hint, and one sort value per label)."""
    cols = tb.get("columns") or {}
    out = dict(_label_evidence(tb, m_text))
    for x, v in cols.items():
        fm = DAX_FORMAT.match(v.get("expression") or "")
        if fm and _unq(fm.group(1)) in cols and cols[_unq(fm.group(1))].get("type") == "dateTime" \
                and format_part(fm.group(2)):
            p = format_part(fm.group(2))
            out[x] = ("monthName" if p == "month" else p, _unq(fm.group(1)), fm.group(2))
    return out


def query_hints(tb, m_text):
    """{column: {"part", "from", "why"}}: what the query (not exactly) and the labels sorting by a column suggest."""
    cols = tb.get("columns") or {}
    out = {}
    for x, (kind, p, d, fmt, why) in query_facts(tb, m_text).items():
        typ = cols[x].get("type")
        if kind == "hint" and (p in INT_OPTIONS if typ == "int64" else p in TEXT_OPTIONS):
            out[x] = {"part": p, "from": d, "why": why}
    for x, (p, d, fmt) in label_sources(tb, m_text).items():
        sb = cols[x].get("sortBy")
        if sb in cols and cols[sb].get("type") == "int64" and not cols[sb].get("expression") and sb not in out:
            part = "month" if p == "monthName" else p
            out[sb] = {"part": part, "from": d, "why": f"{x} (made from the {PART_WORDS.get(part, part)} of {d}) "
                       "is sorted by it"}
    return out


def _row(t, x, typ, d, dates=None, **k):
    return dict({"table": t, "column": x, "field": f"{t}[{x}]", "type": typ, "from": d, "dates": list(dates or [d]),
                 "options": list(INT_OPTIONS if typ == "int64" else TEXT_OPTIONS), "choice": LEAVE,
                 "decided": False}, **k)


_REF = re.compile(r"('(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[((?:[^\]]|\]\])+)\]")


def reads(c, used=()):
    """{(table, column)} something reads: a measure, a formula (DAX table, calculated column, calculation item, a
    format or detail-rows formula), a sort-by, a group-by, a hierarchy, a relationship, or a visual (`used`: [(table,
    column)] from the layout). v1.13.20: resolved the way DAX resolves names (synthreads.py): an unqualified column by
    its row context, a DAX table's copies followed to the columns they copy, and what can't be resolved counted as
    read. Name-free: references only."""
    from . import synthreads as RD
    return RD.reads(c, used)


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
    from . import names as N, synthpipe as SP, synthreads as RD
    ones, many = SP.one_sides(c), SP.many_sides(c)
    read = RD.grouped(c, used or ())                     # v1.13.21: shown, grouped, sorted by or joined on
    rows, unread = [], {}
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
        hint = dict(query_hints(tb, m_texts.get(t, "")), **hints(c, t))   # v1.13.20: the query's hints too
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
                               reason="the table's query makes it exactly from the date")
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
        for x, r in list(mine.items()):                  # v1.13.21: a column only added up, counted or compared
            if not r["decided"] and (t, x) not in read:  # (or read by nothing) is never asked
                del mine[x]
                unread.setdefault(t, []).append(x)
        rows += list(mine.values())
    if rows or unread:
        c["dateChoices"] = {"columns": rows}
        if unread:
            c["dateChoices"].update(unread=sum(len(v) for v in unread.values()), unreadIn=unread)


def narrow(c, sl):
    """v1.13.21: keep only the date choices about the report's slice `sl` ({table: {columns, measures}}); None keeps
    them all. What the run doesn't make is never asked about."""
    d = c.get("dateChoices")
    if sl is None or not d:
        return c

    def has(t, x):
        return t in sl and x in sl[t]["columns"]
    rows = [r for r in d.get("columns") or [] if has(r["table"], r["column"])]
    left = {t: [x for x in xs if has(t, x)] for t, xs in (d.get("unreadIn") or {}).items()}
    left = {t: xs for t, xs in left.items() if xs}
    if not rows and not left:
        del c["dateChoices"]
        return c
    c["dateChoices"] = {"columns": rows}
    if left:
        c["dateChoices"].update(unread=sum(len(v) for v in left.values()), unreadIn=left)
    return c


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
    return (f"{n} whole-number or text column{'s' if n != 1 else ''} beside dates only added up, counted or compared, or "
            "read by nothing (no visual, sort-by, group, hierarchy or relationship uses them, and no copy of them): "
            "left as is, not asked.")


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


def label_sorts(c, t):
    """v1.13.20: {number column: (label column, part, date column, format)} for a number column of table t that sorts
    a label made exactly from a date (filled by the script's evidence or a pick, or a DAX FORMAT ( [Date], "mmm" )
    column): unless that number column is filled itself, it gets one plain value per label (Desktop's rule), never
    the date part (that is the person's pick)."""
    cols = c["tables"][t]["columns"]
    fill = fills(c, t)
    out = {}
    for x, v in cols.items():
        sb = v.get("sortBy")
        if not sb or sb not in cols or sb == x or sb in fill or cols[sb].get("expression"):
            continue
        if x in fill:
            p, d, fmt = fill[x]
            out[sb] = (x, p, d, fmt)
            continue
        fm = DAX_FORMAT.match(v.get("expression") or "")
        if fm and _unq(fm.group(1)) in cols and format_part(fm.group(2)):
            p = format_part(fm.group(2))
            out[sb] = (x, "monthName" if p == "month" else p, _unq(fm.group(1)), fm.group(2))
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
