"""v1.13.7: the exact dependencies of a model's measures, calculated columns and calculated tables, from the Power BI
engine itself, with no data.

The model's definition (from the contract: names, types, DAX, relationships; never a source, a partition query or a
row) is copied into a separate, temporary database on the open Desktop's engine with every table empty (an empty DAX
table in place of each data table: nothing can refresh or connect), recalculated (Calculate only) and asked for
INFO.CALCDEPENDENCY (or the DISCOVER_CALC_DEPENDENCY view on an engine without it). The temporary database is deleted
at once. The person's own open model is never touched.

When Desktop isn't open (or the engine can't answer), the slice falls back to reading the DAX text (synth.slice_contract
without `deps`), and the result says which was used. The map is cached by the definition's fingerprint
(<kit temp>/../cache/deps/<fingerprint>.json), so an unchanged model is asked once.
"""
import hashlib, json, os, pathlib, shutil, subprocess, uuid

from . import synth as S

ENGINE_PS1 = pathlib.Path(__file__).with_name("enginedeps.ps1")
TEXT = "text"                    # the dependency method names said in results
ENGINE = "engine"
EMPTY = {"int64": "0", "double": "0.5", "decimal": "CURRENCY ( 0 )", "string": '""', "dateTime": "DATE ( 2000, 1, 1 )",
         "boolean": "FALSE ( )", "binary": '""', "variant": '""'}
TMSL_TYPE = {"int64": "int64", "double": "double", "decimal": "decimal", "string": "string", "dateTime": "dateTime",
             "boolean": "boolean"}


def _s(x):
    return '"' + str(x).replace('"', '""') + '"'


def empty_table(cols):
    """A DAX table with these columns (name, type) and no rows."""
    parts = ", ".join(f"{_s(n)}, {EMPTY.get(t, EMPTY['string'])}" for n, t in cols) or '"PBIK_Empty", 0'
    return f"FILTER ( ROW ( {parts} ), FALSE ( ) )"


def tmsl(c, name, planned=None):
    """The TMSL createOrReplace for the temporary, empty database. Only names, types, DAX and relationships."""
    tables = []
    planned = planned or {}
    for t, tb in c["tables"].items():
        cols, made = [], []
        calc = tb.get("source") == "calculated" and tb.get("expression")
        for cn, col in tb["columns"].items():
            typ = TMSL_TYPE.get(col.get("type"), "string")
            if col.get("expression"):
                cols.append({"name": cn, "type": "calculated", "dataType": typ, "expression": col["expression"]})
            elif calc:
                cols.append({"name": cn, "type": "calculatedTableColumn", "dataType": typ, "isNameInferred": False,
                             "isDataTypeInferred": True, "sourceColumn": col.get("sourceColumn") or f"[{cn}]"})
            else:
                made.append((cn, col.get("type")))
                cols.append({"name": cn, "type": "calculatedTableColumn", "dataType": typ, "isNameInferred": False,
                             "isDataTypeInferred": False, "sourceColumn": f"[{cn}]"})
        if not cols:
            made.append(("PBIK_Empty", "int64"))
            cols.append({"name": "PBIK_Empty", "type": "calculatedTableColumn", "dataType": "int64",
                         "sourceColumn": "[PBIK_Empty]", "isHidden": True})
        ms = [{"name": m, "expression": e["expression"]} for m, e in tb.get("measures", {}).items()]
        ms += [{"name": m, "expression": p["expression"]} for m, p in planned.items()
               if (p.get("table") or "_Measures") == t and p.get("expression") and m not in tb.get("measures", {})]
        entry = {"name": t, "columns": cols, "measures": ms,
                 "partitions": [{"name": t, "source": {"type": "calculated",
                                                       "expression": tb["expression"] if calc else empty_table(made)}}]}
        if tb.get("calculationGroup"):           # copied as is (v1.13.7 item 2)
            cg = tb["calculationGroup"]
            entry["calculationGroup"] = {"precedence": cg.get("precedence", 0), "calculationItems": [
                {"name": i["name"], "expression": i["expression"], **({"ordinal": i["ordinal"]} if "ordinal" in i else {})}
                for i in cg.get("items", [])]}
            entry["partitions"] = [{"name": t, "source": {"type": "calculationGroup"}}]
            entry["columns"] = [{"name": cn, "dataType": TMSL_TYPE.get(col.get("type"), "string"),
                                 "sourceColumn": (col.get("sourceColumn") or cn).strip("[]")}
                                for cn, col in tb["columns"].items()]
            entry["measures"] = []
        tables.append(entry)
    homes = {(p.get("table") or "_Measures") for p in planned.values()}
    for h in sorted(homes - set(c["tables"])):
        tables.append({"name": h, "columns": [{"name": "PBIK_Empty", "type": "calculatedTableColumn",
                                               "dataType": "int64", "sourceColumn": "[PBIK_Empty]"}],
                       "measures": [{"name": m, "expression": p["expression"]} for m, p in planned.items()
                                    if (p.get("table") or "_Measures") == h and p.get("expression")],
                       "partitions": [{"name": h, "source": {"type": "calculated",
                                                             "expression": empty_table([("PBIK_Empty", "int64")])}}]})
    rels = []
    for i, r in enumerate(c["relationships"]):
        (ft, fc), (tt, tc) = S.split_field(r["from"]), S.split_field(r["to"])
        if not (ft in c["tables"] and tt in c["tables"]):
            continue
        e = {"name": f"r{i}", "fromTable": ft, "fromColumn": fc, "toTable": tt, "toColumn": tc}
        if r.get("active") is False:
            e["isActive"] = False
        if r.get("crossFilter") == "both":
            e["crossFilteringBehavior"] = "bothDirections"
        if r.get("fromCardinality"):
            e["fromCardinality"] = r["fromCardinality"]
        if r.get("toCardinality"):
            e["toCardinality"] = r["toCardinality"]
        rels.append(e)
    model = {"culture": "en-US", "tables": tables, "relationships": rels}
    if any(tb.get("calculationGroup") for tb in c["tables"].values()):
        model["discourageImplicitMeasures"] = True
    return {"createOrReplace": {"object": {"database": name},
                                "database": {"name": name, "compatibilityLevel": 1604, "model": model}}}


def fingerprint(c, planned=None):
    """The definition's fingerprint: what the dependency map depends on (names, types, DAX, relationships)."""
    body = tmsl(c, "x", planned)
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


def cache_dir():
    """<PBIK_HOME or ~/.pbik>/cache/deps: outside every project; maps only (names), never values."""
    p = pathlib.Path(os.environ.get("PBIK_HOME") or pathlib.Path.home() / ".pbik") / "cache" / "deps"
    p.mkdir(parents=True, exist_ok=True)
    return p


def parse(rows, c):
    """{(kind, table, name): [(kind, table, name)]} from the engine's rows; kind is measure / column / table, and a
    relationship the engine names comes back as both its columns."""
    rel = {f"r{i}": r for i, r in enumerate(c["relationships"])}
    kinds = {"MEASURE": "measure", "CALC_COLUMN": "column", "COLUMN": "column", "CALC_TABLE": "table",
             "TABLE": "table", "CALCULATION_ITEM": "item"}
    out = {}
    for x in rows:
        k = kinds.get(str(x.get("OBJECT_TYPE", "")).upper())
        if not k:
            continue
        t, o = x.get("TABLE") or "", x.get("OBJECT") or ""
        src = (k, t, t if k == "table" else o)
        refs = out.setdefault(src, [])
        rk = str(x.get("REFERENCED_OBJECT_TYPE", "")).upper()
        rt, ro = x.get("REFERENCED_TABLE") or "", x.get("REFERENCED_OBJECT") or ""
        if rk in ("RELATIONSHIP", "ACTIVE_RELATIONSHIP") and ro in rel:
            for f in (rel[ro]["from"], rel[ro]["to"]):
                ft, fc = S.split_field(f)
                refs.append(("column", ft, fc))
        elif kinds.get(rk) in ("measure", "column", "table"):
            refs.append((kinds[rk], rt, rt if kinds[rk] == "table" else ro))
    return out


def to_json(deps):
    return [[list(k), [list(r) for r in v]] for k, v in deps.items()]


def from_json(x):
    return {tuple(k): [tuple(r) for r in v] for k, v in x}


LOCAL_ONLY = ("the temporary model is made only on the engine of a model open in Power BI Desktop on this machine; "
              "a live-connected report has none")


def local_desktop_ports():
    """v1.13.7: the ports of the Analysis Services engines that Power BI Desktop itself started on this machine:
    msmdsrv.exe processes whose parent is a running PBIDesktop.exe, listening on 127.0.0.1 / ::1. Never a port file
    (a closed Desktop leaves one), never a port a caller names, never another Analysis Services install, never a
    published or live-connected model (those are reached by a URL, which this route never uses)."""
    from . import slicerfit as SF
    if os.name != "nt":
        return []
    desk = set(SF._pids("PBIDesktop.exe"))
    servers = SF._pids("msmdsrv.exe")
    if not desk or not servers:
        return []
    ports = SF.listening_ports(servers)
    parents = SF._parent_of(list(ports))
    return [pt for child, ps_ in ports.items() if parents.get(child) in desk for pt in ps_]


class TimedOut(RuntimeError):
    """v1.13.9: the engine didn't finish within the limit; the temporary model was cleaned up."""


def _ps():
    ps = shutil.which("powershell") or shutil.which("powershell.exe") or shutil.which("pwsh")
    if not ps:
        raise RuntimeError("PowerShell isn't available")
    return ps


def drop_temp(port, name, runner=None):
    """v1.13.9: delete the temporary PBIK_Deps_ database a stopped call left on the engine (never anything else).
    Returns True when the script ran."""
    if not str(name).startswith("PBIK_Deps_"):
        return False
    try:
        cmd = [_ps(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ENGINE_PS1),
               "-Port", str(port), "-Name", name, "-DropOnly"]
        (runner or (lambda c_: subprocess.run(c_, capture_output=True, text=True, timeout=60)))(cmd)
        return True
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return False


def _run_ps(port, tmsl_file, name, out_file, timeout):
    ps = _ps()
    per = max(10, int(timeout) - 5)                  # each engine command stops before the whole call does
    try:
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ENGINE_PS1),
                            "-Port", str(port), "-Tmsl", str(tmsl_file), "-Name", name, "-Out", str(out_file),
                            "-Timeout", str(per)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        drop_temp(port, name)                        # v1.13.9: never leave the temporary model behind
        raise TimedOut(f"timed out after {int(timeout)} s")
    except BaseException:                            # stopped (Ctrl+C, the agent stopped): clean up, then stop
        drop_temp(port, name)
        raise
    said = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    if r.returncode == 4:                            # the engine holds no local model (a live-connected report)
        raise Refused(said[-1] if said else LOCAL_ONLY)
    if r.returncode != 0 or not pathlib.Path(out_file).exists():
        raise RuntimeError(said[-1] if said else "the engine didn't answer")
    return json.loads(pathlib.Path(out_file).read_text(encoding="utf-8-sig"))


OPENING_QUIET_S = 180      # v1.13.9: no engine call in the first 3 minutes after the kit opened Desktop


class Refused(RuntimeError):
    """The engine route refused: the open Desktop holds no local model (a live-connected report)."""


BASE_TIMEOUT_S = 120


def timeout_for(c, base=None):
    """v1.13.9: the engine step's limit in seconds, scaled with the model's size (120 s, plus 2 s a table and 0.25 s a
    measure or calculated column), or PBIK_ENGINE_TIMEOUT when set."""
    env = os.environ.get("PBIK_ENGINE_TIMEOUT")
    if env:
        try:
            return max(10, int(float(env)))
        except ValueError:
            pass
    tabs = c.get("tables") or {}
    n_m = sum(len(t.get("measures") or {}) for t in tabs.values())
    n_c = sum(1 for t in tabs.values() for x in (t.get("columns") or {}).values() if x.get("expression"))
    return int(max(base or BASE_TIMEOUT_S, BASE_TIMEOUT_S + 2 * len(tabs) + 0.25 * (n_m + n_c)))


def read(c, planned=None, runner=None, use_cache=True, timeout=None, ports=None):
    """{method, deps, version, notes, cached, fingerprint}. method: "engine" (INFO.CALCDEPENDENCY), "engine-dmv" (the
    DISCOVER_CALC_DEPENDENCY view), or "text" with `why` when the engine couldn't be used (deps None). The engine is
    only ever a local Desktop engine (local_desktop_ports; `ports` replaces it in tests); with none, or when the open
    report is live-connected (no local model), the DAX text is read instead and the reason said."""
    fp = fingerprint(c, planned)
    f = cache_dir() / f"{fp}.json"
    if os.environ.get("PBIK_ENGINE_DEPS", "").lower() in ("0", "off", "no") and runner is None:
        return {"method": TEXT, "deps": None, "why": "the engine route is turned off (PBIK_ENGINE_DEPS)",
                "fingerprint": fp}
    if use_cache and f.exists():
        x = json.loads(f.read_text(encoding="utf-8"))
        return dict(x, deps=from_json(x["deps"]), cached=True, fingerprint=fp)
    timeout = timeout or timeout_for(c)
    try:
        from . import desktop as D
        if runner is None and ports is None and D.just_opened(within=OPENING_QUIET_S):
            raise RuntimeError("Power BI Desktop is still opening a model, and the engine isn't asked anything while "
                               "it opens")
        found = (ports or (local_desktop_ports if runner is None else (lambda: [0])))()
        if not found:
            raise RuntimeError("no model is open in Power BI Desktop on this machine")
        port = int(found[0])
        name = "PBIK_Deps_" + uuid.uuid4().hex[:12]
        from .slicerfit import kit_temp
        tf, of = kit_temp() / f"{name}.tmsl.json", kit_temp() / f"{name}.out.json"
        tf.write_text(json.dumps(tmsl(c, name, planned)), encoding="utf-8")
        try:
            got = (runner or _run_ps)(port, tf, name, of, timeout)
        finally:
            for x in (tf, of):
                try:
                    x.unlink()
                except OSError:
                    pass
    except Refused as e:
        return {"method": TEXT, "deps": None, "refused": True, "fingerprint": fp,
                "why": f"the open report has no local model, likely live-connected ({LOCAL_ONLY})" if not str(e)
                or str(e).startswith("REFUSED") else str(e)}
    except TimedOut as e:                        # v1.13.9: said whole, never cut off
        return {"method": TEXT, "deps": None, "timedOut": True, "fingerprint": fp,
                "why": f"Desktop's engine {e} (set PBIK_ENGINE_TIMEOUT to allow longer); the temporary model was "
                       "removed"}
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
        why = " ".join((str(e).strip() or type(e).__name__).split())
        return {"method": TEXT, "deps": None, "why": f"Desktop's engine wasn't available ({why[:300]})",
                "fingerprint": fp}
    if got.get("method") not in ("engine", "engine-dmv") or not got.get("rows"):
        return {"method": TEXT, "deps": None, "fingerprint": fp, "notes": got.get("notes", []),
                "why": "the engine gave no dependency rows" + (f" ({got['notes'][-1]})" if got.get("notes") else "")}
    deps = parse(got["rows"], c)
    bad = {str(x).casefold() for x in got.get("errors") or []}
    for k in [k for k in deps if k[0] in ("measure", "column") and k[2].casefold() in bad]:
        deps.pop(k)                              # the engine couldn't resolve it: its rows may be partial; text instead
    res = {"method": got["method"], "version": got.get("version", ""), "notes": got.get("notes", []),
           "unresolved": sorted(got.get("errors") or []), "deps": deps, "fingerprint": fp}
    f.write_text(json.dumps(dict(res, deps=to_json(deps))), encoding="utf-8")
    return dict(res, cached=False)


def said(r):
    """One plain line: which dependency method the slice used."""
    if r["method"] == TEXT:
        return f"Dependencies read from the DAX text (fallback): {r.get('why', '')}."
    how = "INFO.CALCDEPENDENCY" if r["method"] == ENGINE else "the DISCOVER_CALC_DEPENDENCY view"
    v = f", engine {r['version']}" if r.get("version") else ""
    return f"Dependencies read from the Power BI engine with no data ({how}{v}" + \
        (", cached" if r.get("cached") else "") + ")."
