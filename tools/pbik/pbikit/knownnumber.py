"""The known-number check at go-live (v1.13): one number the person already knows, compared on this machine.

    pbik live known <number> [--measure "[Revenue]"] [--port N]    compare after going live
    pbik live known skip                                           no number to compare with

The kit reads the live value of the report's main number (the first key choice's measure, else the first KPI card's)
through the open Desktop model, compares it with the person's number, and prints only the verdict: "matches" or
"about X% off". The real value is shown only in a window on the person's screen (never in the chat, a log or a file):
design/live-check.json keeps the measure's plain name, the verdict and the time. The person's own number is never
saved either.
"""
import datetime, json, pathlib, re, subprocess, tempfile

MATCH = 0.005                       # within 0.5% is a match


class KnownError(Exception):
    pass


def parse_number(text):
    t = str(text).strip().lower().replace(",", "").replace(" ", "")
    t = re.sub(r"^[^\d\-.]+|[^\d.km%bn]+$", "", t)
    mult = 1
    for suf, m in (("bn", 1e9), ("b", 1e9), ("m", 1e6), ("k", 1e3)):
        if t.endswith(suf):
            t, mult = t[:-len(suf)], m
            break
    pct = t.endswith("%")
    t = t.rstrip("%")
    try:
        v = float(t) * mult
    except ValueError:
        raise KnownError(f"I couldn't read {text!r} as a number")
    return v / 100 if pct else v


def verdict(actual, known):
    if known == 0:
        return "matches" if abs(actual) < 1e-9 else "doesn't match (you said 0)"
    off = abs(actual - known) / abs(known)
    if off <= MATCH:
        return "matches"
    pct = round(off * 100) if off >= 0.1 else round(off * 100, 1)
    return f"about {pct:g}% off"


def main_measure(root="."):
    root = pathlib.Path(root)
    try:
        plan = json.loads((root / "design" / "specs" / "plan.json").read_text(encoding="utf-8"))
        kc = plan.get("keyChoices") or []
        if kc and kc[0].get("measure"):
            return kc[0]["measure"]
    except (OSError, ValueError):
        pass
    try:
        layout = json.loads((root / "design" / "specs" / "layout.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        layout = {}
    for v in layout.get("visuals", []):
        if v.get("type") in ("cardVisual", "card", "kpi"):
            for f in (v.get("bindings") or {}).get("Data", []) + (v.get("bindings") or {}).get("Values", []):
                if f.startswith("[") or "[" in f:
                    return f
    raise KnownError("I can't tell which number is the report's main one: name the measure")


def _window(text):
    """The real value, on the person's screen only."""
    ps = ("Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show("
          "[IO.File]::ReadAllText($args[0]), 'Check the number', 'OK', 'Information')")
    f = pathlib.Path(tempfile.mkstemp(suffix=".txt")[1])
    try:
        f.write_text(text, encoding="utf-8")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps, str(f)], capture_output=True, timeout=1800)
    finally:
        f.unlink(missing_ok=True)


def _query(root, port):
    from . import slicerfit as SF, bind as BD

    def q(dax):
        rep = BD.default_report(root)
        script = SF.find_run_dax(rep if rep else pathlib.Path(root))
        if not script:
            raise KnownError("the query script isn't in this kit")
        from .slicerfit import kit_temp
        f = kit_temp() / "pbik_known.dax"
        f.write_text(dax, encoding="utf-8")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-File",
                            str(f), "-Port", str(SF.require_port(port))], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        f.unlink(missing_ok=True)
        line = (r.stdout or "").strip().splitlines()[:1]
        if not line or line[0].startswith("ERROR"):
            raise KnownError("I couldn't read the number from the live model (is the report open in Desktop?)")
        return line[0].split(SF.SEP)[0]
    return q


def _machine_verdict(root, port, measure, want, name):
    """v1.13.3: run-dax.ps1 -Known: the measure is read and compared on this machine, the real value goes only to a
    window on the person's screen, and only the verdict comes back ("matches" or "about X% off")."""
    from . import slicerfit as SF, bind as BD
    rep = BD.default_report(root)
    script = SF.find_run_dax(rep if rep else pathlib.Path(root))
    if not script:
        raise KnownError("the query script isn't in this kit")
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Measure", measure,
            "-Known", repr(float(want)), "-Name", str(name), "-Root", str(pathlib.Path(root).resolve())]
    if port:
        args += ["-Port", str(SF.require_port(port))]
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1900)
    line = next((ln for ln in (r.stdout or "").splitlines() if ln.startswith(("VERDICT:", "ERROR"))), "")
    if not line.startswith("VERDICT:"):
        raise KnownError("I couldn't read the number from the live model (is the report open in Desktop?)"
                         + (f": {line[6:].strip()}" if line.startswith("ERROR") else ""))
    return line[len("VERDICT:"):].strip()


def check(root, known, measure=None, port=None, query=None, window=None, now=None):
    """Returns the plain verdict line (the only thing the agent sees)."""
    from . import dataclass_ as DC, plan as PL
    root = pathlib.Path(root)
    log = root / "design" / "live-check.json"
    when = now or datetime.datetime.now().isoformat(timespec="seconds")
    if str(known).strip().lower() == "skip":
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"verdict": "skipped", "when": when}, indent=2) + "\n", encoding="utf-8")
        return "Skipped the number check: you can ask for it any time."
    st = DC.bind_state(root)
    if not st or st.get("mode") != "live":
        raise KnownError("the report isn't live yet: the number check comes right after going live")
    want = parse_number(known)
    m = measure or main_measure(root)
    why = DC.guard(root, "known-number", measure=m)       # v1.13.3: the one thing the live lock allows
    if why:
        raise KnownError(why)
    name = PL.plain_name(m) if hasattr(PL, "plain_name") else m
    if query is None:                          # the real path: compared inside run-dax.ps1, only the verdict back
        v = _machine_verdict(root, port, m, want, name)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"measure": name, "verdict": v, "when": when}, indent=2) + "\n", encoding="utf-8")
        return f"The number check for {name}: {v}." + ("" if v == "matches" else
                                                         " Worth a look before you share the report.")
    raw = query(f"EVALUATE ROW ( \"v\", {m} )")
    try:
        actual = float(str(raw).replace(",", ""))
    except ValueError:
        raise KnownError("the live model didn't give a number for it")
    v = verdict(actual, want)
    (window or _window)(f"{name}\n\nThe live report shows: {actual:,.2f}\nYou said: {want:,.2f}\n\nResult: {v}.\n\n"
                        "Only you see these numbers: the chat is told only the result.")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps({"measure": name, "verdict": v, "when": when}, indent=2) + "\n", encoding="utf-8")
    return f"The number check for {name}: {v}." + ("" if v == "matches" else
                                                     " Worth a look before you share the report.")


# ---------------------------------------------------------------- v1.13.22: key visuals against a trusted source
from . import dataclass_ as DC_  # noqa: E402

SOURCE = "the original report's values on the same filters, entered by a person"
KEY_TYPES = ("cardVisual", "card", "kpi", "multiRowCard", "gauge")
ROLES = ("Data", "Values", "Indicator", "Y", "Fields")
ONE_MEASURE = re.compile(r"^\s*(?:'(?:[^']|'')+'|[A-Za-z_][\w ]*)?\[[^\[\]]+\]\s*$")


def _lit(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace('"', '""') + '"'
    return None


def _col_words(field):
    m = re.search(r"\[([^\]]+)\]\s*$", field or "")
    return m.group(1) if m else str(field)


def _filters(layout, v):
    return (list(((layout.get("report") or {}).get("filters")) or []) +
            list(((layout.get("pages") or {}).get(v.get("page")) or {}).get("filters") or []) +
            list(v.get("filters") or []))


def key_visuals(layout, n=3, report_measures=None):
    """The report's key visuals (cards and KPIs showing a number, in layout order, at most n): for each, the DAX that
    reads its number on its own filters (report, page and visual), and what to read off the original report."""
    from . import daxtype as DT, names as N
    rms = report_measures if report_measures is not None else (layout.get("reportMeasures") or {})
    out = []
    for v in layout.get("visuals") or []:
        if v.get("type") not in KEY_TYPES:
            continue
        binds = v.get("bindings") or {}
        ref = next((f for r in ROLES for f in binds.get(r) or [] if isinstance(f, str) and ONE_MEASURE.match(f)),
                   None)
        if not ref:
            continue
        name = re.search(r"\[([^\]]+)\]", ref).group(1)
        rm = N.find(rms, name)
        if rm:
            m = rms[rm]
            if str(m.get("dataType", "")).lower() == "text" or DT.is_text_expression(m.get("expression") or ""):
                continue                                 # a text card: no number to compare
            inner = (m.get("expression") or "").strip()
        else:
            inner = ref.strip()
        parts, words, repeatable = [], [], True
        for f in _filters(layout, v):
            vals = f.get("values")
            lits = [_lit(x) for x in vals or []]
            if str(f.get("type", "Categorical")).lower() != "categorical" or f.get("invert") or not vals \
                    or None in lits:
                repeatable = False
                continue
            parts.append(f"TREATAS ( {{ {', '.join(lits)} }}, {f['field']} )")
            words.append(f"{_col_words(f['field'])} is " + " or ".join(str(x) for x in vals))
        dax = f"CALCULATE ( {inner}" + "".join(", " + p for p in parts) + " )" if (parts or rm) else inner
        title = v.get("title") or name
        ask = (f"On the original report, with {' and '.join(words) if words else 'no filters'}, what number does "
               f"{title} show? (visual {v['id']})")
        if not repeatable:
            ask += " It has a filter the check can't repeat: compare it by hand."
        out.append({"visual": v["id"], "measure": ref.strip(), "name": name, "dax": dax, "filters": words,
                    "repeatable": repeatable, "ask": ask})
        if len(out) >= n:
            break
    return out


def check_visuals(root, values, query=None, window=None, port=None, now=None, n=3):
    """After going live: each key visual's live number against the number the person read off the original report
    on the same filters (`values`: {visual ID: number or "skip"}). Returns the plain lines (verdicts only: the real
    numbers go only to a window on the person's screen); design/live-check.json keeps the source and the verdicts."""
    from . import synthreport as RP
    root = pathlib.Path(root)
    st = DC_.bind_state(root)
    if not st or st.get("mode") != "live":
        raise KnownError("the report isn't live yet: the number check comes right after going live")
    try:
        layout = json.loads((root / "design" / "specs" / "layout.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise KnownError("there is no layout to find the key visuals in") from None
    ks = key_visuals(layout, n=10 ** 6, report_measures=RP.gather(root, layout))
    ks = [k for k in ks if k["visual"] in values] if values else ks[:n]
    lines, rows = [], []
    for k in ks:
        got = str((values or {}).get(k["visual"], "skip")).strip()
        if got.lower() == "skip":
            v = "skipped"
        elif not k["repeatable"]:
            v = "compare it by hand (a filter the check can't repeat)"
        else:
            why = DC_.known_number_guard(root, k["dax"])
            if why:
                v = f"not checked ({why})"
            else:
                want = parse_number(got)
                if query is None:
                    v = _machine_verdict(root, port, k["dax"], want, k["name"])
                else:
                    try:
                        actual = float(str(query(f'EVALUATE ROW ( "v", {k["dax"]} )')).replace(",", ""))
                    except ValueError:
                        raise KnownError(f"the live model didn't give a number for {k['visual']}") from None
                    v = verdict(actual, want)
                    (window or _window)(f"{k['name']} ({k['visual']})\n\nThe live report shows: {actual:,.2f}\nThe "
                                        f"original report: {want:,.2f}\n\nResult: {v}.\n\nOnly you see these numbers: "
                                        "the chat is told only the result.")
        lines.append(f"{k['visual']}: {v}")
        rows.append({"visual": k["visual"], "measure": k["name"], "filters": k["filters"], "verdict": v})
    log = root / "design" / "live-check.json"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps({"source": SOURCE, "when": now or datetime.datetime.now().isoformat(timespec="seconds"),
                               "visuals": rows}, indent=2) + "\n", encoding="utf-8")
    return lines
