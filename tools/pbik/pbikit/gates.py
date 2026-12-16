"""Person-only gates: an approval window the agent opens itself (docs/design/phase1-usability.md, A8 and B2).

    pbik gate prepare <gate> [--report R] [--pack P] [--from F | --workspace W --model M --id I] [--to-class C]
        the agent: writes .pbik/gates/<gate>.json (plain summary, args, a hash of what is approved)
    pbik gate open <gate>     the agent: opens the approval window in its own process and returns at once
    pbik gate wait <gate>     the agent: waits (up to 30 minutes) for the person's answer
    pbik gate run <gate>      shows the window and waits (the optional VS Code tasks use this; never told to a person)

The window shows the summary and a plain Yes / No (v1.7 walkthrough: the typed code was the most disliked step). It
opens in front of every other window. Only when screen control is active (computer use in a Claude Code chat in the
last few minutes: the hook tools/hooks/guard_gates.py leaves a marker) does it also show a 4-character code drawn as a
picture (made inside the window's own process, never written to a file, stdout or the log) and a box to type it: Yes
then needs the code, and three wrong tries close it with nothing changed. PBIK_GATE_CODE=1 asks for the code always;
nothing turns it off while screen control is on or the layer asks for it always (v1.13.2).
On Yes the step is applied, logged in design/reviews/approvals.md, and the answer written to
.pbik/gates/<gate>.result.json. Refusals: what is approved changed after it was prepared (hash); another approval
window is open. Honest limit: without screen control an agent can't click the window (the hook also blocks key and
window drivers while it is open); the code covers the case where it could. Neither is proof against a person who
scripts around it.
"""
import datetime, getpass, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, time

from . import dataclass_ as DC, deskgate as DG, summary as SM
from .synth import ContractError, content_hash, read_json, specs, write_json

GATES = list(SM.GATES)


class GateError(Exception):
    pass


def gate_dir(root):
    return pathlib.Path(root) / ".pbik" / "gates"


def _h(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def approver(root=None):
    """v1.13: who approved, from the Windows sign-in (never a typed name): the work account (whoami /upn) when there
    is one, else DOMAIN\\user, else the login name."""
    if os.environ.get("PBIK_APPROVER"):                     # tests
        return os.environ["PBIK_APPROVER"]
    if os.name == "nt":
        try:
            r = subprocess.run(["whoami", "/upn"], capture_output=True, text=True, timeout=10)
            upn = (r.stdout or "").strip()
            if r.returncode == 0 and "@" in upn:
                return upn
        except (OSError, subprocess.SubprocessError):
            pass
        dom, user = os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")
        if user:
            return f"{dom}\\{user}" if dom else user
    try:
        return getpass.getuser()
    except Exception:                                       # noqa: BLE001
        return "this computer's user"


# v1.13: every approval window in plain words: what happens, what's safe, and only the details that need a look
SAFE = {"synth-approve": "Nothing real is copied: the kit makes up rows in the same shape. You can change this later.",
        "map-approve": "Only names are matched; no data is read or copied.",
        "model-approve": "Your report is kept as it is; the made-up model is remade to match the changes.",
        "bind-live": "A backup is kept, and 'Back to the made-up model' undoes it. No real data is copied into the "
                     "project.",
        "bind-local": "Files you didn't change while live come back exactly as they were.",
        "class-lower": "Nothing in the report changes; only what the kit may do with it.",
        "pack-register": "Only the model's description and made-up rows are shared, never real data.",
        "model-notes": "Only this note is added; nothing else changes."}


def next_line(doc):
    """The line after a prepared summary. v1.13.14: a model that won't load gets a window with no Yes."""
    if doc.get("blocked"):
        return (f"next: the made-up model needs fixing first: I can open the window ({doc['task']}) to show why; it "
                "has no Yes, only Close")
    return f"next: I'll open the approval window ({doc['task']}): check it, then click Yes or No"


def opened_line(doc):
    """What the agent says once the window is open. v1.13.14: a blocked model's window has only Close."""
    if doc.get("blocked"):
        return (f"A window has opened in front of your other windows: {doc['task']}. It shows why the made-up model "
                "can't be approved yet and has no Yes: read it, then click Close. I'll carry on as soon as you do.")
    return (f"A window has opened in front of your other windows: {doc['task']}. Check it, then click Yes or No"
            + (" (it also asks for the code in its picture)." if needs_code() else ".")
            + " I'll carry on as soon as you answer.")


def window_text(gate, doc, extra=""):
    lines = ["What happens", doc["summary"].strip(), "", "What's safe", SAFE.get(gate, "Saying No changes nothing.")]
    att = [x for x in (doc.get("details") or "").splitlines() if x.strip()]
    if att:
        lines += ["", "Check these"] + [f"- {x}" for x in att[:3]] + \
            ([f"- and {len(att) - 3} more (Show details)"] if len(att) > 3 else [])
    if extra:
        lines += ["", extra.strip()]
    lines += ["", "No (cancel) changes nothing."]
    return "\n".join(lines)


# ---------------------------------------------------------------- what each gate approves
def _contract_summary(root):
    from . import rules as R
    c = read_json(specs(root) / "contract.json")
    if not c:
        raise GateError("there is no model to approve yet: drop the model first")
    g = R.groups(c)
    if g["you"]:
        raise GateError(f"{len(g['you'])} item(s) still need a decision before approval: "
                        + "; ".join(R.plain(f) for f in g["you"][:5]))
    return c, "\n".join(model_summary(c, root)), content_hash(c)


REASONS = {("m-code", "synthesize"): "tables loaded by a query get made-up rows",
           ("m-code", "drop"): "tables loaded by a query are left out",
           ("connection", "synthesize"): "links to data sources aren't copied",
           ("connection", "drop"): "links to data sources aren't copied",
           ("refresh-policy", "not copied"): "refresh policy not copied",   # v1.13.19
           ("rls", "not reproduced"): "security roles aren't copied",
           ("entity", "synthesize"): "tables about people or accounts get made-up values only",
           ("entity", "drop"): "tables about people or accounts are left out",
           ("enter-data", "synthesize"): "typed-in tables get made-up values",
           ("enter-data", "drop"): "typed-in tables are left out",
           ("enter-data", "copy as written"): "typed-in tables are copied as written (their rows are part of the "
                                              "model's design; their size is fixed by the script)"}


def _handled(k, n):
    """One kind of flag handled automatically, with its count (v1.13.19: every kind listed, none cut)."""
    if k == REASONS[("refresh-policy", "not copied")]:
        return f"{k}: {n} table" + ("" if n == 1 else "s")
    return f"{n} {k}" if n > 1 else f"1: {k}"


def _labels(rows):
    """The words a person reads in an option table's rows: the first text value of each row."""
    out = []
    for r in rows:
        txt = next((str(v) for v in r if isinstance(v, str) and v.strip()), None)
        out.append(txt if txt is not None else " | ".join(map(str, r)))
    return out


def _first(xs, n=3):
    return ", ".join(xs[:n]) + (f" +{len(xs) - n} more" if len(xs) > n else "")


def model_summary(c, root, examples=False):
    """The approval window's first screen (v1.7 live walkthrough fix 8): the model and its counts, what was handled
    automatically with short reasons, the option tables that keep their labels with 1-2 examples, what needs the
    person, and that no real data is copied. The rows themselves go behind "Show details". `examples`: the option
    labels are read at run time, inside the window's own process only (the agent's prepared file never holds them)."""
    from . import rules as R, synth as S
    g = R.groups(c)
    pl = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")         # v1.13.1: "1 relationship", not "1 relationships"
    lines = [f"Model {c['model']}: {pl(len(c['tables']), 'table')}, "
             f"{pl(sum(len(t['measures']) for t in c['tables'].values()), 'measure')}, "
             f"{pl(len(c['relationships']), 'relationship')}.", ""]
    try:                                         # v1.13.9: a new contract from the same script says what changed
        ch, was = S.changes_since_approval(root, c)
    except Exception:                            # noqa: BLE001  never stops the window
        ch, was = [], False
    if was and ch:
        lines[1:1] = [f"Changed since you last approved it ({len(ch)}): " + "; ".join(ch[:5])
                      + (f"; +{len(ch) - 5} more" if len(ch) > 5 else "") + "."]
    why = {}
    for f in g["rules"]:
        k = REASONS.get((f["kind"], f.get("resolution")), f"{R.PLAIN.get(f['kind'], f['kind'])}: {f.get('resolution')}")
        why[k] = why.get(k, 0) + 1
    lines.append(f"{len(g['rules'])} handled automatically" + (": " + "; ".join(
        _handled(k, n) for k, n in sorted(why.items(), key=lambda x: -x[1])) if why else "")
        + ".")
    if g["keep"]:
        ex = []
        for f in g["keep"][:2]:
            try:
                labs = _labels(S.kept_rows(c, root, f["table"])["rows"]) if examples else None
                ex.append(f"{f['table']} ({_first(labs)})" if labs else f["table"])
            except (S.ContractError, OSError, KeyError):
                ex.append(f["table"])
        lines.append(f"{len(g['keep'])} option table(s) keep their labels, e.g. " + "; ".join(ex) + ".")
    try:                                         # v1.13.14: a model that won't load needs fixing, never approving
        from . import synthcheck as SC
        block = SC.blocked_lines(SC.load_errors(root, c))
    except Exception:                            # noqa: BLE001  the approve step still refuses in code
        block = []
    if block:
        lines += block
    else:
        lines.append(f"{len(g['you'])} need you." if g["you"] else "Nothing needs you.")   # v1.13.1: no "0 ..."
    try:                                         # v1.13.15: the one-run build's checks, said in the window
        from . import synthrun as SR
        run_ = SR.blocking(root, c)
        if run_ is not None:
            lines += run_["lines"]
    except Exception:                            # noqa: BLE001  never stops the window
        run_ = None
    try:                                         # v1.13.5: the measures were checked on the made-up rows first
        from . import synthcheck as SC
        said = SC.summary_line(root, c) if run_ is None else None
        if said:
            lines.append(said)
            lines += SC.problem_lines(read_json(SC.check_file(root)) or {})    # v1.13.6: never silent
    except Exception:                            # noqa: BLE001  a missing check never stops the window
        pass
    lines += ["", "No real data is copied: the made-up model has the same tables, columns and measures"
              + (", and the option tables' labels." if g["keep"] else ".")]
    return lines


def _desktop_open():
    from .desktop import desktop_open
    return desktop_open()


def prepare(gate, root=".", report=None, pack=None, from_=None, workspace=None, model=None, mid=None, to_class=None,
            to=None, desktop_open=None, note=None, use_approved=False):
    """Write .pbik/gates/<gate>.json; returns it. `use_approved` (bind-live, v1.13.22): no fresh copy of the production
    model's definition; the window says the production model may have changed."""
    root = pathlib.Path(root).resolve()
    if gate not in SM.GATES:
        raise GateError(f"unknown gate {gate!r}")
    from . import projects as PJ                # v1.13: route A has no windows; unknown never goes live
    if PJ.privacy_mode(root) and gate in ("synth-approve", "map-approve", "model-approve", "bind-live", "bind-local"):
        raise GateError("no approval window is needed: this report is built on your own Power BI project and data")
    # v1.13.2: restricted data designs on made-up data only, but a person may connect the finished report to the real
    # published model through the name-map and go-live windows; while live, queries, audits and screenshots stop
    # (dataclass_.guard) until a person switches back. A project whose class isn't known never goes live.
    if gate == "bind-live" and DC.read_project(root).get("classSource") == "unknown":
        raise GateError("this report's data class isn't known yet, so I won't connect it to the real model: say "
                        "whether its data is public, internal or restricted first")
    args = {k: v for k, v in dict(report=report, pack=pack, from_=from_, workspace=workspace, model=model, mid=mid,
                                  to_class=to_class, to=to).items() if v}
    details, blocked = "", False
    if gate == "synth-approve":
        from . import synthrun as SR             # v1.13.15: a one-run build already checked this contract
        c_run = read_json(specs(root) / "contract.json")
        run_ = SR.blocking(root, c_run) if c_run else None
        try:                                     # v1.13.5: check (and fix) the measures before the window opens
            if run_ is None:
                from . import synthcheck as SC
                lay = specs(root) / "layout.json"
                SC.run(root, lay if lay.exists() else None)
            else:
                details = "\n".join(run_["lines"])
        except Exception as e:                   # noqa: BLE001  said in the window's details, never a stop
            details = f"The measure check didn't run: {plain_failure(e)}"
        c_, text, h = _contract_summary(root)
        try:                                     # v1.13.14: the window opens to say why, with no Yes
            from . import synthcheck as SC
            blocked = bool(SC.load_errors(root, c_)["errors"])
        except Exception:                        # noqa: BLE001  the approve step still refuses in code
            blocked = False
    elif gate == "map-approve":
        from . import bind as BD
        m = read_json(BD.map_file(root))
        if not m:
            raise GateError("there is no name map to approve")
        pairs = list(m.get("tables", {}).items()) + list(m.get("fields", {}).items())
        text = (f"{len(m.get('tables', {}))} table name(s) and {len(m.get('fields', {}))} field name(s) map to the "
                "live model, e.g. " + "; ".join(f"{k} is {v}" for k, v in pairs[:2]) + ".")
        details = "\n".join(f"{k} is {v}" for k, v in pairs)
        h = BD.map_hash(m)
    elif gate == "model-approve":
        pack = pack or (DC.read_project(root).get("pack") or {}).get("path")
        df = specs(root) / "drift.json"
        df = df if df.exists() else (pathlib.Path(pack) / "drift.json" if pack else None)
        args.update(pack=pack, drift=str(df) if df else None)
        d = read_json(df) if df else None
        if not d:
            raise GateError("no model changes are waiting for approval")
        text = (f"{len(d['changes'])} change(s) to {d['contract']['model']} since the last approval, e.g. "
                + "; ".join(f"{x['change']} {x['kind']} {x['what']}" for x in d["changes"][:2]) + ".")
        details = "\n".join(f"{x['change']} {x['kind']} {x['what']}" for x in d["changes"])
        h = _h(d["contract"].get("model"), d["changes"], content_hash(d["contract"]))
    elif gate == "bind-live":
        from . import bind as BD
        if from_ == "picked":                              # the Desktop model picker (pbikit/picker.py)
            from . import picker as PK_
            try:
                ws, mdl, mi, rep_folder = PK_.picked(root)
                args["from_"] = from_ = str(rep_folder)
            except PK_.PickError:                          # v1.13.4: nothing picked: the saved address, else ask
                args.pop("from_", None)
                from_ = None
        try:
            if from_:
                ws, mdl, mi, _ = BD.from_report(from_)
            else:
                ws, mdl, mi = workspace, model, BD.model_id(mid) if mid else None
        except BD.BindError as e:
            raise GateError(f"the model you picked can't be read: {e}") from e
        saved = False
        if not (ws and mdl):                              # v1.13.4: the address saved at the first go-live
            from . import packs as PKS
            pk = PKS.project_pack(root)
            pub = PKS.published(pk) if pk else None
            if pub:
                ws, mdl, mi = pub["workspace"], pub["model"], mi or pub.get("id")
                saved = True
        if not (ws and mdl):
            raise GateError(BD.ASK_ADDRESS)       # asked in plain words, never "save a blank live report"
        rep = report or (str(BD.default_report(root)) if BD.default_report(root) else None)
        if not rep:
            raise GateError("there is no built report to switch yet")
        args.update(workspace=ws, model=mdl, mid=mi, report=rep)
        # prepared first (v1.7 live walkthrough fix 1): report-only measures moved, the bind check passes
        probs = BD.ready(rep, root, desktop_open=desktop_open, use_approved=use_approved)
        if probs:
            raise GateError("I can't switch to live yet, so I didn't open the window: " + "; ".join(probs))
        text = ((f"The published model {mdl} in workspace {ws} (saved after the first switch to live)." if saved else
                 f"You picked {mdl} in workspace {ws}." if from_ else f"The model {mdl} in workspace {ws}.") +
                "\n\nConnect the report to it. A backup is kept, and "
                "'Back to the synthetic model' undoes it. No real data is copied into the project.")
        fresh = BD.recorded_production(root)
        if use_approved and not fresh:                    # v1.13.22: said first, in the window itself
            args["use_approved"] = True
            text = BD.APPROVED_WARNING + "\n\n" + text
        h = _h(ws, mdl, mi, read_json(specs(root) / "bind-map.json", {}), *(["approved description"]
                                                                            if args.get("use_approved") else []))
    elif gate == "bind-local":
        from . import bind as BD
        st = DC.bind_state(root)
        if not st or st.get("mode") != "live":
            raise GateError("the report isn't connected to a live model")
        rep = report or str(root / st.get("report", "")) if st.get("report") else report
        if not rep or not pathlib.Path(rep).exists():
            raise GateError("the report that was switched to live isn't in this project any more")
        if not (BD.state_dir(root) / "backup" / "definition.pbir").exists():
            raise GateError("the backup from the switch to live is missing, so I can't switch back safely")
        if (desktop_open or _desktop_open)():
            raise GateError("I can't switch back yet, so I didn't open the window: Power BI Desktop has the report "
                            "open and must be closed first")
        args["report"] = rep
        text = (f"Point the report back at the synthetic model (it is connected to {st.get('model')} now). Files you "
                "didn't change while live come back exactly as they were.")
        h = _h({k: v for k, v in st.items() if k != "files"})
    elif gate == "model-notes":                           # v1.13: a repeated correction, approved by the model's owner
        from . import asks as AS
        model = model or (AS.model_names(root) or [None])[0]
        if not (model and note):
            raise GateError("say which model and what to add to its notes")
        args.update(model=model, note=note)
        text = (f"Add this to the notes for {model}, so every new report on it starts with it:\n\n\"{note}\"\n\n"
                "Only the model's owner should approve this.")
        h = _h(model, note)
    elif gate == "class-lower":
        old = DC.data_class(root)
        if not to_class or DC.CLASSES.index(to_class) >= DC.CLASSES.index(old):
            raise GateError(f"the data class is {old}; give a lower one to loosen it to")
        from . import projects as PJ
        unknown = DC.read_project(root).get("classSource") == "unknown"
        head = (f"Set this project's data class to {to_class}. It wasn't known, so the kit has kept it on made-up "
                "data until now." if unknown else f"Loosen this project's data class from {old} to {to_class}.")
        if PJ.own_pbip(root) and to_class in PJ.real_data_classes():    # v1.13.10: the screenshot policy allows it
            then = (" Then I work on your own project as it is, and may take screenshots of it and check its "
                    f"numbers ({to_class} data).")
        elif PJ.own_pbip(root):                       # v1.13.1: route A after this: privacy mode, said plainly
            then = (" Then I work on your own project as it is, in privacy mode: still no screenshots, no data values "
                    "and no queries.")
        elif old == "restricted":
            then = " Then live queries and screenshots are allowed again."
        else:
            then = " Then fewer limits apply."
        text = head + then
        h = _h(old, to_class)
    else:                                                   # pack-register
        from . import packs as PK
        c = read_json(specs(root) / "contract.json")
        to = to or next((str(p) for p, team in PK.pack_folders(root) if team), None)
        if not c or not to:
            raise GateError("there is no approved model to share, or no team folder")
        args["to"] = to
        if not PK.may_register(to, DC.data_class(root), approver(root)):
            raise GateError(f"only people approved for {DC.data_class(root)} data may share packs in the team folder")
        text = (f"Share the approved setup of {c['model']} (data class {DC.data_class(root)}) in the team folder. "
                "Only people approved for this data class may do this.")
        h = _h(content_hash(c), str(to))
    warn = warning_check(gate, root, args)            # v1.13.2: the layer's warning names, classed internal
    if warn:
        text = text.rstrip() + "\n\n" + warn[0]
        details = "\n".join([*warn[1], *([details] if details else [])])
    doc = {"gate": gate, "task": SM.GATES[gate][0], "summary": text, "details": details, "hash": h, "args": args,
           "prepared": datetime.datetime.now().isoformat(timespec="seconds")}
    if blocked:
        doc["blocked"] = True
    write_json(gate_dir(root) / f"{gate}.json", doc)
    (gate_dir(root).parent / ".gitignore").write_text("*\n", encoding="utf-8")
    return doc


WARN_LINE = ("{n} name(s) here may hold personal data (the company's warning list), e.g. {ex}. Yes also confirms "
             "that none of them holds personal data; if one does, say No and ask for the data class to be raised.")


def warning_check(gate, root, args):
    """(line, [names]) when the model is (or is about to be) classed internal and has names on the layer's warning
    list (layer.json policy.warningNames), else None. Names only, never values."""
    from . import layers as LY
    cls = args.get("to_class") if gate == "class-lower" else DC.data_class(root)
    if gate not in ("synth-approve", "model-approve", "class-lower", "bind-live", "pack-register") or cls != "internal":
        return None
    c = read_json(specs(root) / "contract.json")
    hits = LY.warning_matches(root, c)
    if not hits:
        return None
    return WARN_LINE.format(n=len(hits), ex=_first(hits)), [f"Warning name: {x}" for x in hits]


def current_hash(gate, root, args):
    """The hash prepare would compute now (to refuse a gate whose content changed)."""
    tmp_root = pathlib.Path(root)
    saved = read_json(gate_dir(tmp_root) / f"{gate}.json")
    doc = prepare(gate, tmp_root, **{k: v for k, v in args.items() if k in (
        "report", "pack", "from_", "workspace", "model", "mid", "to_class", "to", "note", "use_approved")})
    write_json(gate_dir(tmp_root) / f"{gate}.json", saved)       # prepare again must not move the prepared file
    return doc["hash"]


# ---------------------------------------------------------------- the window
DIALOG_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$text = [IO.File]::ReadAllText($args[1])
$withCode = ($args[2] -eq 'code')
$blocked = ($args[2] -eq 'blocked')
$details = if ($args.Count -gt 3 -and $args[3]) { [IO.File]::ReadAllText($args[3]) } else { '' }
$rowsFile = if ($args.Count -gt 4 -and $args[4]) { $args[4] } else { '' }
$picksFile = if ($args.Count -gt 5 -and $args[5]) { $args[5] } else { '' }
Add-Type -Namespace PbikWin -Name Native -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
[DllImport("user32.dll")] public static extern bool FlashWindow(IntPtr h, bool invert);
'@
$letters = 'ACDEFHJKMNPRTUVWXY34679'
$rng = New-Object Security.Cryptography.RNGCryptoServiceProvider
$bytes = New-Object byte[] 4; $rng.GetBytes($bytes)
$code = -join ($bytes | ForEach-Object { $letters[$_ % $letters.Length] })
$f = New-Object Windows.Forms.Form
$f.Text = $args[0]; $f.Width = 780; $f.Height = 640; $f.StartPosition = 'CenterScreen'; $f.TopMost = $true
$f.AutoScroll = $false
$f.FormBorderStyle = 'FixedDialog'; $f.MaximizeBox = $false; $f.MinimizeBox = $false
$t = New-Object Windows.Forms.TextBox
$t.Multiline = $true; $t.ReadOnly = $true; $t.ScrollBars = 'Vertical'; $t.Text = $text; $t.TabStop = $false
$t.SetBounds(16, 16, 732, 250); $t.Font = New-Object Drawing.Font('Segoe UI', 10)
# summary first, one screen; the full list behind "Show details" (v1.7 live walkthrough fix 8)
$dt = New-Object Windows.Forms.TextBox
$dt.Multiline = $true; $dt.ReadOnly = $true; $dt.ScrollBars = 'Both'; $dt.WordWrap = $false; $dt.Text = $details
$dt.TabStop = $false; $dt.Visible = $false; $dt.Font = New-Object Drawing.Font('Segoe UI', 9)
$sd = New-Object Windows.Forms.Button; $sd.Text = 'Show details'; $sd.SetBounds(16, 274, 140, 30)
$sd.Visible = [bool]$details
$sd.Add_Click({
  if ($dt.Visible) { $dt.Visible = $false; $sd.Text = 'Show details'; $f.Height -= 260
    foreach ($c in @($l, $pic, $box, $msg, $y, $n)) { $c.Top -= 260 } }
  else { $dt.SetBounds(16, 312 + $script:ph, 732, 250); $dt.Visible = $true; $sd.Text = 'Hide details'; $f.Height += 260
    foreach ($c in @($l, $pic, $box, $msg, $y, $n)) { $c.Top += 260 } }
})
$l = New-Object Windows.Forms.Label
$l.Text = if ($withCode) { 'Type the code in the picture, then click Yes. (Screen control is on, or your company asks for the code.)' } else { 'Click Yes to go ahead, or No: No changes nothing.' }
$l.SetBounds(16, 314, 732, 22); $l.Font = New-Object Drawing.Font('Segoe UI', 10)
$bmp = New-Object Drawing.Bitmap 220, 64
$g = [Drawing.Graphics]::FromImage($bmp); $g.SmoothingMode = 'AntiAlias'; $g.Clear([Drawing.Color]::White)
$r = New-Object Random
for ($i = 0; $i -lt 6; $i++) {
  $pen = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(70, 120, 120, 120)), 2
  $g.DrawLine($pen, $r.Next(0, 220), $r.Next(0, 64), $r.Next(0, 220), $r.Next(0, 64))
}
$font = New-Object Drawing.Font('Consolas', 30, [Drawing.FontStyle]::Bold)
for ($i = 0; $i -lt 4; $i++) {
  $g.TranslateTransform(18 + 50 * $i, 8); $g.RotateTransform($r.Next(-12, 12))
  $g.DrawString([string]$code[$i], $font, [Drawing.Brushes]::Black, 0, 0); $g.ResetTransform()
}
$g.Dispose()
$pic = New-Object Windows.Forms.PictureBox; $pic.Image = $bmp; $pic.SetBounds(16, 344, 220, 64)
$pic.AccessibleName = 'approval code picture'
$box = New-Object Windows.Forms.TextBox; $box.SetBounds(256, 360, 120, 32); $box.MaxLength = 4
$box.Font = New-Object Drawing.Font('Consolas', 16); $box.CharacterCasing = 'Upper'
$msg = New-Object Windows.Forms.Label; $msg.SetBounds(392, 366, 356, 22); $msg.ForeColor = [Drawing.Color]::DarkRed
$y = New-Object Windows.Forms.Button; $y.Text = 'Yes'; $y.SetBounds(476, 430, 132, 34)
$n = New-Object Windows.Forms.Button; $n.Text = 'No (cancel)'; $n.SetBounds(620, 430, 128, 34)
# v1.13.18: one row per date-table column: a list for each open column (default: leave as is), the reason for each
# column the script decides; nothing is filled unless the person picks it
$script:ph = 0; $combos = @()
$panel = New-Object Windows.Forms.Panel; $panel.AutoScroll = $true; $panel.BorderStyle = 'FixedSingle'
if ($rowsFile -and -not $blocked) {
  $i = 0
  foreach ($ln in [IO.File]::ReadAllLines($rowsFile)) {
    if (-not $ln) { continue }
    $p = $ln -split "`t"
    $lab = New-Object Windows.Forms.Label; $lab.Font = New-Object Drawing.Font('Segoe UI', 9)
    if ($p[0] -eq 'open') {
      $lab.Text = $p[2]; $lab.SetBounds(6, 6 + 30 * $i, 330, 24)
      $cb = New-Object Windows.Forms.ComboBox; $cb.DropDownStyle = 'DropDownList'; $cb.SetBounds(340, 4 + 30 * $i, 360, 24)
      $cb.AccessibleName = $p[2]; $vals = @()
      foreach ($o in ($p[3] -split ';')) { $kv = $o -split '=', 2; $vals += $kv[0]; [void]$cb.Items.Add($kv[1]) }
      # v1.13.19: the mouse wheel never changes a pick (scrolling the rows with the pointer over a list did);
      # v1.13.20: the type is Windows.Forms' own (the v1.13.19 name didn't exist, so every turn still changed it)
      $cb.Add_MouseWheel({ param($s, $e) ([Windows.Forms.HandledMouseEventArgs]$e).Handled = $true
        $panel.AutoScrollPosition = New-Object Drawing.Point(0, [Math]::Max(0, -$panel.AutoScrollPosition.Y - [Math]::Sign($e.Delta) * 30)) })
      $cb.SelectedIndex = 0; $combos += ,@($p[1], $cb, $vals); $panel.Controls.AddRange(@($lab, $cb))
    } else {
      $lab.Text = $p[2]; $lab.SetBounds(6, 6 + 30 * $i, 700, 24); $panel.Controls.Add($lab)
    }
    $i++
  }
  $script:ph = [Math]::Min(30 * $i + 10, 220) + 8
  $panel.SetBounds(16, 312, 732, $script:ph - 8)
}
function Save-Picks {
  if (-not $picksFile) { return }
  $out = @()
  # v1.13.20: option 0 is always "leave as is" (v1.13.19 sends option numbers, so the word never matched)
  foreach ($c in $combos) { $v = $c[2][$c[1].SelectedIndex]; if ($c[1].SelectedIndex -gt 0) { $out += "$($c[0])`t$v" } }
  [IO.File]::WriteAllLines($picksFile, [string[]]$out, (New-Object Text.UTF8Encoding $false))
}
$script:result = 1; $script:tries = 0
$y.Add_Click({
  if ($blocked) { $script:result = 1; $f.Close(); return }
  $ok = 0
  if (-not $withCode) { Save-Picks; $script:result = $ok; $f.Close(); return }
  if ($box.Text.Trim().ToUpper() -eq $code) { Save-Picks; $script:result = $ok; $f.Close() }
  else {
    $script:tries++
    if ($script:tries -ge 3) { $script:result = 2; $f.Close() }
    else { $msg.Text = "That code doesn't match ($(3 - $script:tries) tries left)."; $box.Text = '' }
  }
})
$n.Add_Click({ $script:result = 1; $f.Close() })
if ($blocked) { $l.Text = "This can't be approved yet: fix what's listed above first. Close changes nothing."
  $l.ForeColor = [Drawing.Color]::DarkRed; $n.Text = 'Close'; $y.Visible = $false; $y.Enabled = $false
  $f.Controls.AddRange(@($t, $sd, $dt, $l, $n)); $f.Height = 430; $n.Top = 344; $f.ActiveControl = $n }
elseif ($withCode) { $f.Controls.AddRange(@($t, $sd, $dt, $l, $pic, $box, $msg, $y, $n)); $f.Height = 520
  $f.ActiveControl = $box }
else { $f.Controls.AddRange(@($t, $sd, $dt, $l, $y, $n)); $f.Height = 430; $y.Top = 344; $n.Top = 344
  $f.ActiveControl = $n }
if ($script:ph -gt 0) {
  foreach ($c in @($l, $pic, $box, $msg, $y, $n)) { $c.Top += $script:ph }
  $f.Height += $script:ph; $f.Controls.Add($panel)
}
$f.CancelButton = $n
# in front of every other window, even when opened from a background process (walkthrough fix 14)
$f.Add_Shown({ $f.TopMost = $true; $f.Activate(); $f.BringToFront()
  [void][PbikWin.Native]::ShowWindow($f.Handle, 9); [void][PbikWin.Native]::SetForegroundWindow($f.Handle)
  [void][PbikWin.Native]::FlashWindow($f.Handle, $true) })
[void]$f.ShowDialog()
exit $script:result
"""
ANSWERS = {0: "yes", 1: "no", 2: "code"}
YES = ("yes",)


def rows_text(choices):
    """The date rows as the window script reads them: one tab-separated line each (open: field, label, value=words
    options; decided: field, the label with its reason)."""
    out = []
    for r in choices or []:
        clean = lambda s: str(s).replace("\t", " ").replace("\n", " ")       # noqa: E731
        if r["decided"]:
            out.append("\t".join(["decided", clean(r["field"]), clean(f"{r['label']} - {r['reason']}")]))
        else:
            out.append("\t".join(["open", clean(r["field"]), clean(r["label"]),   # v1.13.19: the option's
                                  ";".join(f"{k}={clean(w).replace(';', ',')}"    # number, so a column name with
                                           for k, (v, w) in enumerate(r["options"]))]))   # ; or = can't break it
            if r.get("hint"):                            # v1.13.19: the formula's hint on its own line (full width)
                out.append("\t".join(["note", clean(r["field"]), "    " + clean(r["hint"]["words"])]))
    return "\n".join(out)


def windows_dialog(title, text, code=False, details="", blocked=False, choices=None):  # noqa: C901
    """The approval window: a plain Yes / No; with `code` (screen control active) "yes" only when the person typed
    the code shown in the picture and clicked Yes. "no" (No, or closed) or "code" (three wrong tries). `blocked`
    (v1.13.14): no Yes at all, only Close; the answer is always "no". `choices` (v1.13.18): the date-table rows; on
    Yes the answer is ("yes", {"Table[Column]": part}) with the person's picks (nothing for a column left as is)."""
    with tempfile.TemporaryDirectory() as d:
        script, body = pathlib.Path(d) / "gate.ps1", pathlib.Path(d) / "text.txt"
        more = pathlib.Path(d) / "details.txt"
        more.write_text((details or "").replace("\n", "\r\n"), encoding="utf-8-sig")
        rows, got = pathlib.Path(d) / "rows.txt", pathlib.Path(d) / "picks.txt"
        rows.write_text(rows_text(choices), encoding="utf-8")
        script.write_text(DIALOG_PS, encoding="utf-8-sig")
        body.write_text(text.replace("\n", "\r\n"), encoding="utf-8-sig")
        use = bool(choices) and not blocked
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(script),
                            title, str(body), "blocked" if blocked else "code" if code else "plain",
                            str(more) if details else "", str(rows) if use else "", str(got) if use else ""])
        ans = "no" if blocked else ANSWERS.get(r.returncode, "no")
        if ans == "yes" and use:
            picked = {}
            for ln in (got.read_text(encoding="utf-8").splitlines() if got.exists() else []):
                if "\t" in ln:
                    f, v = ln.split("\t", 1)
                    picked[f] = _option_value(choices, f, v.strip())
            return ans, picked
    return ans


def _option_value(choices, field, v):
    """The window returns an option's number (v1.13.19): its value ("year", "year@Month End")."""
    row = next((r for r in choices or [] if r["field"] == field and not r["decided"]), None)
    if row and v.isdigit() and int(v) < len(row["options"]):
        return row["options"][int(v)][0]
    return v


def _answer(x):
    """A window's answer: "yes", "no" or "code" (test stubs may return True / False)."""
    return ("yes" if x else "no") if isinstance(x, bool) or x is None else str(x)


# ---------------------------------------------------------------- refusals checked before a window opens
SCREEN_CONTROL_MINUTES = 10
WINDOW_MINUTES = 35


def user_dir():
    """Per-person pbik state outside every project (PBIK_HOME in tests): screen-control marker, window lock, history."""
    return pathlib.Path(os.environ.get("PBIK_HOME") or pathlib.Path.home() / ".pbik")


def _age_minutes(f):
    try:
        at = datetime.datetime.fromisoformat(json.loads(f.read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (datetime.datetime.now() - at).total_seconds() / 60


def screen_control_active():
    """True when a screen-control tool was used in the last SCREEN_CONTROL_MINUTES (the Claude Code hook's marker).
    Other screen-control apps can't be detected: the window's typed code is then the only protection."""
    age = _age_minutes(user_dir() / "screen-control.json")
    return age is not None and age < SCREEN_CONTROL_MINUTES


def needs_code():
    """The typed code when screen control is active (an agent could click Yes itself) or the active layer asks for it
    always; otherwise a plain Yes / No (VS Code with Claude Code or Copilot, the Claude desktop app with computer use
    off). v1.13.2: nothing can switch the code off in those two cases: no environment variable (PBIK_GATE_CODE or
    any other), no setting. PBIK_GATE_CODE=1 only adds it, for a person who wants the code always."""
    from .layers import gate_code_policy        # v1.12.6: a layer may ask for the code always
    if screen_control_active() or gate_code_policy() == "always":
        return True
    return os.environ.get("PBIK_GATE_CODE") == "1"


def window_open():
    age = _age_minutes(user_dir() / "gate-window.json")
    return age is not None and age < WINDOW_MINUTES


def _lock(gate, on):
    f = user_dir() / "gate-window.json"
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"gate": gate, "at": datetime.datetime.now().isoformat(timespec="seconds")}),
                     encoding="utf-8")
    else:
        try:
            f.unlink()
        except OSError:
            pass


def check_ready(gate, root):
    """Every refusal, checked before a window opens; returns the prepared doc."""
    doc = read_json(gate_dir(root) / f"{gate}.json")
    if not doc:
        raise GateError("nothing is waiting for this approval: ask the agent to prepare it")
    if window_open():
        raise GateError("another approval window is open: answer it first")
    if current_hash(gate, root, doc["args"]) != doc["hash"]:
        raise GateError("what you'd approve changed after it was prepared: ask the agent to prepare it again")
    return doc


# ---------------------------------------------------------------- run, open, wait
def confirm_from_dialog(prompt):
    """The typed confirmations the step asks for: the code and Yes in the window stand for them."""
    m = re.search(r"Type (.+) to confirm: $", prompt)
    return m.group(1) if m else ""


PLAIN_DONE = {"synth-approve": "The model is approved.", "map-approve": "The name map is approved.",
              "model-approve": "The model changes are approved.",
              "bind-live": "The report is on the live model now (checked). Next: tell me one number you already "
                           "know from it (or say skip), and I'll check the report shows the same.",
              "bind-local": "The report is back on the synthetic model (checked).",
              "class-lower": "The data class is loosened.", "pack-register": "The model pack is shared.",
              "model-notes": "The note is in the model's notes."}


def _result(root, gate, doc):
    write_json(gate_dir(root) / f"{gate}.result.json", dict(doc, gate=gate,
                                                            at=datetime.datetime.now().isoformat(timespec="seconds")))


def plain_failure(e):
    """A failure in words a person reads: never a traceback or a command."""
    text = str(e).strip() or type(e).__name__
    text = re.sub(r"[,;:]?\s*\(?(?:then\s+)?(?:a person\s+)?(?:run|runs|rerun)\s+`[^`]*`[^.;)]*\)?", "", text)
    text = re.sub(r"`[^`]*`", "the step for it", text)
    return text.splitlines()[0][:300]


def run(gate, root=".", dialog=None, out=print, person=None):
    """Show the approval window; on Yes apply the step and verify it. Returns "approved", "declined" or "failed".
    Never silent (v1.7 live walkthrough fix 3): the result file says "applying" the moment Yes is clicked, then
    "approved" (done and checked) or "failed" (with the plain reason; a switch is rolled back first). `person` is
    ignored (kept for older callers)."""
    from . import status as ST, steps as STP
    root = pathlib.Path(root).resolve()
    doc = check_ready(gate, root)
    extra = run_time_details(gate, root)
    if gate == "synth-approve":                          # the option labels, read here in the window's process
        doc = dict(doc, summary="\n".join(model_summary(read_json(specs(root) / "contract.json"), root, True)))
    code = needs_code()
    blocked = False
    if gate == "synth-approve":                          # v1.13.14: checked again here, never only when prepared
        try:
            from . import synthcheck as SC
            blocked = bool(SC.load_errors(root, read_json(specs(root) / "contract.json"))["errors"])
        except Exception:                                # noqa: BLE001  the approve step still refuses in code
            blocked = bool(doc.get("blocked"))
    if blocked:
        _lock(gate, True)
        try:
            d = dialog or windows_dialog
            try:
                d(doc["task"], doc["summary"], code=False, details=extra, blocked=True)
            except TypeError:                            # an older stub: shown, its answer never counts
                pass
        finally:
            _lock(gate, False)
        why = "the made-up model would not load in Desktop, so the window offered no Yes"
        _result(root, gate, {"result": "declined", "why": why})
        out(f"Not approved: {why}. Nothing changed.")
        return "declined"
    choices, picked = None, {}
    if gate == "synth-approve":                          # v1.13.18: one row per date-table column, each picked alone
        from . import synthdates as SD
        cc_ = read_json(specs(root) / "contract.json") or {}
        choices = SD.window_rows(cc_) or None
        if choices or SD.unread(cc_):
            doc = dict(doc, summary=doc["summary"] + "\n\nColumns beside dates (left as is unless you pick):\n"
                       + "\n".join("  " + x for x in SD.lines(cc_)))
        from . import kitmeasures as KM                  # v1.13.22: what the wireframe asks for that the model
        try:                                             # lacks: near matches asked, kit-written ones listed
            km_rows, km_lines = KM.window_rows(root), KM.window_lines(root)
        except Exception:                                # noqa: BLE001  the window still opens
            km_rows, km_lines = [], []
        if km_rows:
            choices = (choices or []) + km_rows
            doc = dict(doc, summary=doc["summary"] + "\n\nMeasures the wireframe asks for (the model has a close "
                       "one; it is used unless you pick):\n" + "\n".join("  " + r["label"] for r in km_rows))
        if km_lines:
            doc = dict(doc, summary=doc["summary"] + "\n\n" + "\n".join(km_lines))
    _lock(gate, True)
    try:
        d = dialog or windows_dialog
        whole = window_text(gate, doc, extra)
        try:
            raw = d(doc["task"], doc["summary"], code=code, details=extra, **({"choices": choices}
                                                                              if choices else {}))
            if isinstance(raw, tuple):                   # (answer, {"Table[Column]": part}) from the date rows
                raw, picked = raw[0], dict(raw[1] or {})
            ans = _answer(raw)
        except TypeError:                                       # an older stub: no date rows (v1.13.19: the
            try:                                                # details still go), or (title, text[, code])
                ans = _answer(d(doc["task"], doc["summary"], code=code, details=extra))
            except TypeError:
                try:
                    ans = _answer(d(doc["task"], whole, code=code))
                except TypeError:
                    ans = _answer(d(doc["task"], whole))
    finally:
        _lock(gate, False)
    STP.interaction(root, f"window: {doc['task']}", source="window")       # every window answer counts (fix 17)
    if ans not in YES:
        why = "the code didn't match three times" if ans == "code" else "no"
        _result(root, gate, {"result": "declined", "why": why})
        out("Not approved: nothing changed." + (" (The code didn't match three times.)" if ans == "code" else ""))
        return "declined"
    if choices and picked:                               # recorded in the contract first: the approval covers them
        from . import kitmeasures as KM
        mine = {k: v for k, v in picked.items() if k.startswith("measure:")}
        if mine:                                         # v1.13.22: the answers about wireframe measures
            KM.record(root, mine)
        picked = {k: v for k, v in picked.items() if k not in mine}
        cf = specs(root) / "contract.json"
        if picked:
            write_json(cf, SD.record_picks(read_json(cf), picked))
    by = approver(root)
    _result(root, gate, {"result": "applying", "by": by})
    try:
        apply(gate, root, doc["args"], by)
    except (Exception, DG.Stop) as e:                            # noqa: BLE001  reported, never silent
        why = e.said if isinstance(e, DG.Stop) else plain_failure(e)
        _result(root, gate, {"result": "failed", "by": by, "why": why})
        ST.update(root, lastApproval={"gate": gate, "task": doc["task"], "result": "failed", "why": why})
        out(f"Approved, but it didn't work: {why}")
        return "failed"
    log(root, gate, doc, by)
    _result(root, gate, {"result": "approved", "by": by, "said": PLAIN_DONE.get(gate, "Done.")})
    try:                                                     # v1.13: a version after every approval (projects only)
        from . import versioning as VS
        VS.save(root, f"after approval: {doc['task']}")
    except Exception:                                        # noqa: BLE001  saving never undoes an approval
        pass
    fields = {"lastApproval": {"gate": gate, "task": doc["task"], "result": "approved"}}
    if gate == "bind-live":
        ST.update(root, done="live", connection=f"live ({doc['args'].get('model')})", **fields)
    elif gate == "bind-local":
        ST.update(root, connection="synthetic", **fields)
    elif gate == "synth-approve":
        ST.update(root, done="model", **fields)
    else:
        ST.update(root, **fields)
    out(f"Approved by {by}. {PLAIN_DONE.get(gate, '')}".strip())
    return "approved"


def _alive(pid):
    """True while a process runs (Windows: OpenProcess + GetExitCodeProcess; never a signal)."""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259                   # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def open_window(gate, root=".", launch=None):
    """The agent opens the approval window in its own process and returns at once (A8). The process id is kept, so
    `wait` can tell a closed window from one still open."""
    root = pathlib.Path(root).resolve()
    doc = check_ready(gate, root)
    res = gate_dir(root) / f"{gate}.result.json"
    if res.exists():
        res.unlink()
    cmd = [sys.executable, str(pathlib.Path(__file__).resolve().parents[1] / "pbik.py"), "gate", "run", gate,
           "--root", str(root)]
    if launch:
        pid = launch(cmd)
        write_json(gate_dir(root) / f"{gate}.window.json", {"pid": pid if isinstance(pid, int) else None})
        return doc
    logf = open(gate_dir(root) / f"{gate}.window.log", "w", encoding="utf-8")   # noqa: SIM115  the window keeps it
    flags = (0x00000008 | 0x00000200) if os.name == "nt" else 0              # DETACHED_PROCESS | NEW_PROCESS_GROUP
    p = subprocess.Popen(cmd, cwd=str(root), stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
    write_json(gate_dir(root) / f"{gate}.window.json", {"pid": p.pid})
    return doc


APPLY_LIMIT = 60          # seconds from Yes to "done" or "failed" (v1.7 live walkthrough fix 3)
FINAL = ("approved", "declined", "failed")


def _read_result(f):
    """The window's result file, or None while it is being written (v1.13.19: an empty or half-written file was
    read as the window wrote it and the run stopped with a JSON error); the next look reads it whole."""
    try:
        return read_json(f)
    except (ValueError, OSError):
        return None


def wait(gate, root=".", timeout=30 * 60, poll=1.0, out=None, alive=None, clock=None, sleep=None):
    """Wait for the person's answer and, after a Yes, for the step to finish and be checked. Returns the result doc:
    "approved", "declined", "failed", or "not answered" (timeout). Never silent: a "Still waiting" line every minute
    (`out`), and "failed" when the window closed without finishing or the step ran over a minute after the Yes."""
    root = pathlib.Path(root).resolve()
    res = gate_dir(root) / f"{gate}.result.json"
    clock, sleep, alive = clock or time.monotonic, sleep or time.sleep, alive or _alive
    start = clock()
    end, said, applying_since, gone_since = start + timeout, 0, None, None
    pid = (read_json(gate_dir(root) / f"{gate}.window.json") or {}).get("pid")
    while clock() < end:
        doc = _read_result(res)
        if doc and doc.get("result") in FINAL:
            return doc
        now = clock()
        if doc and doc.get("result") == "applying":
            applying_since = applying_since or now
            if now - applying_since > APPLY_LIMIT:
                return {"gate": gate, "result": "failed", "why": "it didn't finish within a minute of your Yes; I'll "
                        "check the report before going on"}
        if pid and not alive(pid):
            gone_since = gone_since if gone_since is not None else now
            if now - gone_since >= 3:                     # a last look for a result written as the window closed
                doc = _read_result(res)
                if doc and doc.get("result") in FINAL:
                    return doc
                why = window_error(root, gate)
                return {"gate": gate, "result": "failed",
                        "why": why or "the approval window closed without finishing; nothing changed"}
        if out and int((now - start) // 60) > said:
            said = int((now - start) // 60)
            out("Still applying your Yes." if applying_since else
                f"Still waiting for your answer in the approval window ({said} min so far).")
        sleep(poll)
    return {"gate": gate, "result": "not answered"}


def window_error(root, gate):
    """The plain last error line the window's process logged, if any."""
    f = gate_dir(root) / f"{gate}.window.log"
    try:
        lines = [ln.strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return None
    last = next((ln for ln in reversed(lines) if re.match(r"\w*(Error|Exception|pbik):", ln)), None)
    return plain_failure(last.split(":", 1)[1]) if last else None


def run_time_details(gate, root):
    """What only the person sees, read at run time: the option-table rows a synth approval keeps."""
    if gate != "synth-approve":
        return (read_json(gate_dir(root) / f"{gate}.json") or {}).get("details", "")
    from . import synth as S
    c = read_json(specs(root) / "contract.json")
    keep = [f for f in c["flags"] if f.get("resolution") == S.KEEP_ROWS]
    out = []
    for f in keep:                       # one line per table: name, rows, first 3 labels, +N more
        x = S.kept_rows(c, root, f["table"])
        out.append(f"{f['table']}: {len(x['rows'])} row(s): {_first(_labels(x['rows']))}")
    return "\n".join(out)


def apply(gate, root, a, by):
    quiet = lambda *x: None                                 # noqa: E731
    if gate == "synth-approve":
        from . import synth as S
        S.approve(root, by, ask=confirm_from_dialog, out=quiet)
    elif gate == "map-approve":
        from . import bind as BD
        BD.map_approve(a["report"], by, root, ask=confirm_from_dialog, out=quiet)
    elif gate == "model-approve":
        from . import packs as PK
        PK.approve(a["pack"], by, ask=confirm_from_dialog, out=quiet, drift_file=a.get("drift"))
    elif gate == "bind-live":
        from . import bind as BD
        BD.live(a["report"], by, a["workspace"], a["model"], a["mid"], a.get("from_"), root,
                ask=confirm_from_dialog, out=quiet, use_approved=bool(a.get("use_approved")))
    elif gate == "bind-local":
        from . import bind as BD
        BD.local(a["report"], root, out=quiet)
    elif gate == "class-lower":
        DC.set_class(root, a["to_class"], ask=confirm_from_dialog)
        from . import status as ST
        ST.update(root, dataClass=a["to_class"])      # v1.13.1: the status line says it too
    elif gate == "model-notes":
        from . import asks as AS
        AS.add_note(root, a["model"], a["note"], by)
    else:
        from . import packs as PK
        PK.register(root, a["to"], out=quiet, allow_repo=True)


def log(root, gate, doc, by):
    f = pathlib.Path(root) / "design" / "reviews" / "approvals.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    head = "# Approvals\n\nPerson-only steps approved in the approval window (pbikit/gates.py).\n\n" \
           "| When | Gate | Who | Hash | Summary |\n| --- | --- | --- | --- | --- |\n"
    text = f.read_text(encoding="utf-8") if f.exists() else head
    first = doc["summary"].splitlines()[0].replace("|", "/")
    text += (f"| {datetime.datetime.now().isoformat(timespec='minutes')} | {doc['task']} | {by} | {doc['hash']} "
             f"| {first} |\n")
    f.write_text(text, encoding="utf-8")


def tasks_json():
    """.vscode/tasks.json: one Command Palette task per gate."""
    tasks = [{"label": task, "type": "shell", "command": "python",
              "args": ["tools/pbik/pbik.py", "gate", "run", gate],
              "options": {"cwd": "${workspaceFolder}"}, "problemMatcher": [],
              "presentation": {"reveal": "always", "focus": True, "panel": "dedicated", "clear": True},
              "detail": f"pbik person-only step ({gate}): shows a summary, then Yes / No"}
             for gate, (task, _) in SM.GATES.items()]
    return {"version": "2.0.0", "tasks": tasks}
