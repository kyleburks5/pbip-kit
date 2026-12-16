"""`pbik setup`: the setup framework (v1.13). One command checks everything, installs what it may, and prints a
green / yellow / red checklist with one plain next step per item that isn't green (docs/guides/setup-guide.md).

    pbik setup                         check, install what's missing, build test, checklist ("set me up", "fix my setup")
    pbik setup --check-only            check and checklist only, nothing installed ("check my setup")
    pbik setup --reports-folder <P>    the answer to the one setup question: where reports are saved

The agent only runs it and explains the checklist. Checks: Power BI Desktop (version against the target, the base
theme, project and enhanced report format), the Desktop Bridge, Python, Git, Node.js, VS Code and Copilot, the kit's
tools, the harness browser, the active layer, the kit and reports folders outside OneDrive, and the rest of
tools/doctor.ps1. It installs only what needs no administrator rights (Python packages with --user, the kit tools into
the person's own tools folder, kit.local.json), never works around a block: a blocked item says what to ask for and
writes the request text (.pbik/it-request.md, with the layer's ticket text when it has one). It asks one question at
most, where to save reports, with a default outside OneDrive. The build test makes a tiny throwaway report on made-up
data, checks it builds and validates, opens it through the Desktop Bridge when the bridge is on, and deletes it. The
checklist is saved as .pbik/setup-report.md (and .json) for support. Safe to run again: each step does only what is
still missing.
"""
import datetime, json, os, pathlib, re, shutil, subprocess, sys, tempfile

from . import layers as LY

KIT = pathlib.Path(__file__).resolve().parents[3]
GREEN, YELLOW, RED = "green", "yellow", "red"
MARK = {GREEN: "[green] ", YELLOW: "[yellow]", RED: "[red]   "}
REPORT = pathlib.Path(".pbik") / "setup-report.md"
REQUEST = pathlib.Path(".pbik") / "it-request.md"
BLOCKED = re.compile(r"(?i)\b(blocked|access is denied|denied|403|407|proxy|forbidden|policy|not allowed|"
                     r"administrator|admin rights|elevat|certificate|ssl|timed? ?out|unreachable)\b")

# doctor's item -> (the checklist's plain name, the group it belongs to)
DOCTOR = {"Power BI Desktop": ("Power BI Desktop", "desktop"), "Target Desktop": ("Desktop version to build for", "desktop"),
          "Base theme": ("Desktop's base theme", "desktop"), "Desktop Bridge": ("Desktop Bridge", "desktop"),
          "Python": ("Python", "software"), "pip": ("Python packages", "software"),
          "pip --user location": ("Python packages", "software"), "jsonschema": ("Report file checker", "software"),
          "pbik": ("Kit tool", "software"), "Execution policy": ("PowerShell scripts", "software"),
          "Git": ("Git (saves versions)", "software"), "Node.js": ("Node.js", "software"),
          "npx": ("Node.js", "software"), "App-visual tools": ("Kit visual tools", "software"),
          "Modeling MCP": ("Model editing tool", "software"), "Modeling MCP pin": ("Model editing tool", "software"),
          "DAX Lib (daxlib-mcp)": ("Chart helper library", "software"), "Deneb": ("Deneb visual", "software"),
          "Compatibility level 1702": ("Model features", "desktop"), "Copilot files": ("Copilot prompts", "editor"),
          "Kit folder": ("Kit folder", "folders"), "Layer": ("Company layer", "kit"), "Layer files": ("Company layer", "kit"),
          "Core": ("Kit files", "kit"), "Safety hook": ("Safety hook", "kit"), "Bring-home items": ("Kit improvements to share", "kit"),
          "Proxy": ("Network", "network"), "pip index access": ("Network: Python packages", "network"),
          "npm registry access": ("Network: Node packages", "network"),
          "pip offline install": ("Python packages", "software"), "pbik schema cache": ("Report file checker", "software"),
          "settings catalog": ("Desktop settings list", "desktop"), "Preview visuals": ("Preview visuals", "desktop"),
          "Preview in use": ("Preview visuals", "desktop")}
# plain next steps for the items people meet most (doctor's own text is for the maintainer)
NEXT = {"Power BI Desktop": "Install Power BI Desktop from the Microsoft Store or your company portal, then say "
                            "'check my setup'.",
        "Desktop version to build for": "Say 'fix my setup': I set the Desktop version from the one on this laptop.",
        "Desktop's base theme": "Say 'fix my setup', or send the setup report: this Desktop version isn't known to "
                                "the kit yet.",
        "Desktop Bridge": "In Power BI Desktop: File > Options and settings > Options > Preview features, tick the "
                          "Desktop Bridge (if your Desktop has it), restart Desktop, open any report, then say "
                          "'check my setup'. Without it I give you click steps instead.",
        "Python": "Install Python 3.10 or newer (Microsoft Store, or ask IT: the request text is ready).",
        "Python packages": "Say 'fix my setup'; if it stays yellow, the request text for IT is ready.",
        "Report file checker": "Say 'fix my setup' (it installs a small Python package for your user only).",
        "Git (saves versions)": "Install Git for Windows (ask IT if you can't: the request text is ready).",
        "Node.js": "Say 'fix my setup': the kit installs its own Node.js in your user folder.",
        "Kit visual tools": "Say 'fix my setup' (about 10 minutes the first time; nothing needs admin rights).",
        "Copilot prompts": "Say 'fix my setup'.", "Kit folder": "Move the kit folder out of OneDrive (for example to "
                                                                  "C:\\Users\\<you>\\pbip-kit) and open it from there.",
        "Company layer": "Say 'fix my setup' to turn on your company's layer.",
        "PowerShell scripts": "Ask IT to allow PowerShell scripts for your user (the request text is ready).",
        "Network": "Nothing to do unless something else is red.",
        "Safety hook": "Say 'refresh project' (it writes the safety hook again from the installed kit), then start a new chat.",
        "Kit files": "Send the setup report to the person who looks after the kit."}


class Item:
    def __init__(self, status, name, detail, next_step="", group="kit", blocked=False):
        self.status, self.name, self.detail, self.next, self.group, self.blocked = (
            status, name, detail, next_step, group, blocked)

    def as_dict(self):
        return {"status": self.status, "item": self.name, "detail": self.detail, "next": self.next,
                "group": self.group, "blocked": self.blocked}


def _env():
    e = dict(os.environ)
    e.setdefault("PYTHONIOENCODING", "utf-8")
    return e


def run_doctor(root=KIT, offline=False, timeout=600):
    """doctor.ps1's lines: [(PASS|WARN|FAIL, item, detail, next)]."""
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return [("FAIL", "PowerShell", "PowerShell isn't available", "")]
    cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(pathlib.Path(root) / "tools" / "doctor.ps1")]
    if offline:
        cmd.append("-Offline")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           env=_env())
    except subprocess.TimeoutExpired:
        return [("WARN", "Setup check", "the full check took too long", "")]
    return parse_doctor(r.stdout)


def parse_doctor(text):
    out, lines = [], text.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"^(PASS|WARN|FAIL)\s+(.+?)\s{2,}(.*)$", ln) or re.match(r"^(PASS|WARN|FAIL)\s+(\S+)\s*(.*)$", ln)
        if not m:
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        nxt = re.sub(r"^(fallback|ask IT):\s*", "", nxt) if re.match(r"^(fallback|ask IT):", nxt) else ""
        out.append((m.group(1), m.group(2).strip(), m.group(3).strip(), nxt))
    return out


def plain(text):
    """Doctor's maintainer text, without commands, paths or file names (people see the checklist)."""
    t = re.sub(r"`[^`]*`", "", text or "")
    t = re.sub(r"\s*\([^()]*(?:[A-Za-z]:\\|\.pbip|\.ps1|\.py|\.json|rerun|pbik|python)[^()]*\)", "", t)
    t = re.sub(r"(?i)\bthe agent runs:?\s*[^.;]*", "say 'fix my setup'", t)
    t = re.sub(r"(?i)(?:\b[A-Za-z]:\\|\\\\)[^,;()]*", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ;,.:")
    return t + "." if t else ""


def from_doctor(rows):
    items = {}
    for st, item, detail, nxt in rows:
        name, group = DOCTOR.get(item, (item, "more"))
        status = {"PASS": GREEN, "WARN": YELLOW, "FAIL": RED}[st]
        step = "" if status == GREEN else (NEXT.get(name) or plain(nxt) or "Send the setup report for help.")
        blocked = status == RED and bool(BLOCKED.search(detail + " " + nxt))
        shown = plain(detail)
        if name == "Kit folder" and status == GREEN:
            shown = "outside OneDrive"
        if name == "Desktop version to build for":        # v1.13.1: no kit setting names in the checklist
            m = re.search(r"targetDesktop\s+(\S+)", shown)
            if m:
                shown = f"reports are built for Desktop {m.group(1)}" + (" (set on this laptop)"
                                                                         if "this machine" in shown else "")
        it = Item(status, name, shown or ("fine" if status == GREEN else "needs a look"), step, group, blocked)
        old = items.get(name)
        if not old or [GREEN, YELLOW, RED].index(status) > [GREEN, YELLOW, RED].index(old.status):
            items[name] = it                      # the worst of doctor's lines for one plain item
    return list(items.values())


# ---------------------------------------------------------------- the setup's own checks
def onedrive(path):
    p = str(pathlib.Path(path).resolve()).lower()
    roots = [os.environ.get(k, "") for k in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")]
    return "onedrive" in p or any(r and p.startswith(r.lower()) for r in roots)


def default_reports_folder():
    return pathlib.Path(os.path.expanduser("~")) / "Power BI reports"


def reports_folder(root=KIT):
    """Where reports are saved: kit.local.json, else the per-person settings (so a project sees the kit's answer)."""
    v = LY.local_settings(root).get("reportsFolder")
    return pathlib.Path(v) if v else None


def check_reports_folder(root=KIT):
    f = reports_folder(root)
    if not f:
        return Item(YELLOW, "Where reports are saved", "not chosen yet",
                    f"Tell me where to save your reports (I suggest {default_reports_folder()}).", "folders")
    if onedrive(f):
        return Item(YELLOW, "Where reports are saved", f"{f} is inside OneDrive",
                    "Choose a folder outside OneDrive: OneDrive can lock files while Desktop saves.", "folders")
    if not f.is_dir():
        return Item(YELLOW, "Where reports are saved", f"{f} doesn't exist yet", "Say 'fix my setup' to make it.",
                    "folders")
    return Item(GREEN, "Where reports are saved", str(f), group="folders")


def check_harness_browser(root=KIT):
    """v1.13.2: auto: the configured browser, else Playwright's Chromium, else the installed Edge or Chrome."""
    from . import apptools as AT
    ch, label = AT.harness_channel()
    want = LY.harness_browser(root)
    if not label:
        return Item(YELLOW, "Test browser", "no browser for the visual screenshots",
                    "Screenshot tests are skipped until one is there: Edge or Chrome is enough.", "software")
    name = {"chromium": "the kit's own Chromium", "msedge": "the installed Edge", "chrome": "the installed Chrome"}[label]
    return Item(GREEN, "Test browser", name + ("" if label == want else f" ({want} isn't here)"), group="software")


def check_app_visuals():
    """v1.13.2: "App visuals: ready (installed Node X)" or the exact reason they're off."""
    from . import apptools as AT
    try:
        ok, line = AT.ready()
    except Exception as e:                       # noqa: BLE001
        ok, line = False, f"App visuals: off: they can't be checked here ({e})"
    detail = line.split(": ", 1)[1]
    return Item(GREEN if ok else YELLOW, "App visuals", detail,
                "" if ok else ("Ask IT for Node.js 20 or newer (the kit then uses it; nothing is downloaded)."
                               if "no Node.js" in line else "Say 'fix my setup'."), "software")


def check_safety_hook(root=KIT):
    """v1.13.4: "Safety hook: active / not active (reason)", run the way VS Code runs it (agenthook.status)."""
    from . import agenthook as AH
    ok, why = AH.status(root)
    return Item(GREEN if ok else YELLOW, "Safety hook", "active" if ok else f"not active ({why})",
                "" if ok else NEXT["Safety hook"], "kit")


def check_layer(root=KIT):
    act, comp = LY.active(root), LY.company_layers(root)
    warn = LY.layer_warnings(root)
    if warn:
        return Item(YELLOW, "Company layer", warn[0].replace("warning: ", ""),
                    "Say 'fix my setup' to turn on your company's layer." if comp else "Say 'fix my setup'.", "kit")
    probs = LY.check(act, root) if act else []
    if probs:
        return Item(RED, "Company layer", probs[0], "Send the setup report to the person who looks after the kit.", "kit")
    return Item(GREEN, "Company layer", act or "none (this kit has no company layer)", group="kit")


def _builtin_copilot(code):
    """VS Code's own extensions folder holds Copilot (VS Code 1.10x and later): <install>/<build>/resources/app/
    extensions/copilot, beside bin/code."""
    try:
        base = pathlib.Path(code).resolve().parent.parent
        return any((d / "resources" / "app" / "extensions" / "copilot").is_dir()
                   for d in [base, *base.iterdir()] if d.is_dir())
    except OSError:
        return False


def check_vscode():
    code = shutil.which("code") or shutil.which("code.cmd")
    if not code:
        return Item(GREEN, "VS Code and Copilot", "VS Code not found (not needed with Claude Code)", group="editor")
    try:
        r = subprocess.run([code, "--list-extensions"], capture_output=True, text=True, timeout=60, shell=False)
        ext = r.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        ext = ""
    if "github.copilot-chat" not in ext and _builtin_copilot(code):
        ext += " github.copilot-chat"              # v1.13.1: newer VS Code ships Copilot Chat built in (not listed)
    missing = [n for n, i in (("GitHub Copilot Chat", "github.copilot-chat"),
                              ("Power BI modeling tool", "analysis-services.powerbi-modeling-mcp")) if i not in ext]
    if missing:
        return Item(YELLOW, "VS Code and Copilot", "missing: " + ", ".join(missing),
                    "In VS Code, open Extensions (Ctrl+Shift+X) and install: " + ", ".join(missing) + ".", "editor")
    return Item(GREEN, "VS Code and Copilot", "extensions installed", group="editor")


def check_project_format(bridge_ok):
    if bridge_ok:
        return Item(GREEN, "Desktop project format", "the test report opened in Desktop", group="desktop")
    return Item(YELLOW, "Desktop project format", "can't check without the Desktop Bridge",
                "In Desktop: File > Options and settings > Options > Preview features: make sure 'Power BI Project "
                "(.pbip) save option' and 'Store reports using enhanced metadata format (PBIR)' are ticked (newer "
                "Desktop versions have them on already).", "desktop")


# ---------------------------------------------------------------- installs (no admin rights, never around a block)
def _run(cmd, timeout=1800, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           cwd=cwd, env=_env())
        return r.returncode, (r.stdout + r.stderr)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def install(items, root=KIT, out=print, runner=None):
    """Fix what may be fixed here; returns [(what, ok, text)]."""
    runner = runner or _run
    done, names = [], {i.name: i for i in items if i.status != GREEN}
    if "Report file checker" in names or "Python packages" in names:
        code, text = runner([sys.executable, "-m", "pip", "install", "--user", "--disable-pip-version-check", "jsonschema"])
        done.append(("Report file checker" if "Report file checker" in names else "Python packages", code == 0, text))
    if any(n in names for n in ("Kit visual tools", "Node.js", "Test browser")):
        out("Installing the kit visual tools (this can take about 10 minutes the first time) ...")
        code, text = runner([sys.executable, str(pathlib.Path(root) / "tools" / "pbik" / "pbik.py"), "tools", "install"],
                            timeout=3600)
        done.append(("Kit visual tools", code == 0, text))
    if "Desktop version to build for" in names:
        from . import versions as V
        v = V.detect_desktop()
        if v and V.machine_settings().get("targetDesktop", "latest") == "latest":
            V.set_machine("targetDesktop", v)
            done.append(("Desktop version to build for", True, f"set to {v}"))
    if "VS Code and Copilot" in names:                # v1.13.1: a VS Code extension needs no admin rights
        code_ = shutil.which("code") or shutil.which("code.cmd")
        for n, ext in (("GitHub Copilot Chat", "github.copilot-chat"),
                       ("Power BI modeling tool", "analysis-services.powerbi-modeling-mcp")):
            if code_ and n in names["VS Code and Copilot"].detail:
                code, text = runner([code_, "--install-extension", ext])
                done.append(("VS Code and Copilot", code == 0, text))
    if "Copilot prompts" in names:
        code, text = runner([sys.executable, str(pathlib.Path(root) / "tools" / "copilot" / "sync.py")])
        done.append(("Copilot prompts", code == 0, text))
    if "Company layer" in names:
        comp = LY.company_layers(root)
        if len(comp) == 1:
            LY.use(comp[0], root, out=None)
            done.append(("Company layer", True, f"turned on: {comp[0]}"))
        elif LY.active(root) == LY.EXAMPLE and not comp:
            pass
    f = reports_folder(root)
    if f and not f.exists() and not onedrive(f):
        f.mkdir(parents=True, exist_ok=True)
        done.append(("Where reports are saved", True, f"made {f}"))
    return done


# ---------------------------------------------------------------- the invisible build test
TEST_MODEL = {
    "definition.pbism": '{\n  "version": "4.2",\n  "settings": {}\n}\n',
    "definition/database.tmdl": "database\n\tcompatibilityLevel: 1600\n",
    "definition/model.tmdl": "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\n"
                             "annotation PBIK_Synthetic = 1\n",
    "definition/tables/Sales.tmdl": (
        "table Sales\n\n\tmeasure Total = SUM ( Sales[Amount] )\n\t\tformatString: #,0\n\n"
        "\tcolumn Region\n\t\tdataType: string\n\t\tsourceColumn: [Region]\n\n"
        "\tcolumn Amount\n\t\tdataType: int64\n\t\tsourceColumn: [Amount]\n\n"
        "\tpartition Sales = calculated\n\t\tmode: import\n\t\tsource = DATATABLE ( \"Region\", STRING, \"Amount\", "
        "INTEGER, { { \"North\", 10 }, { \"South\", 20 } } )\n"),
}


def build_test(root=KIT, desktop=True, keep=False):
    """Build a throwaway report on made-up data; (ok, detail, opened_in_desktop or None)."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pbik-setup-test-"))
    try:
        sm = tmp / "Setup test.SemanticModel"
        for rel, text in TEST_MODEL.items():
            (sm / rel).parent.mkdir(parents=True, exist_ok=True)
            (sm / rel).write_text(text, encoding="utf-8")
        (tmp / "Setup test.pbip").write_text(json.dumps({"version": "1.0", "artifacts": [
            {"report": {"path": "Setup test.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2),
            encoding="utf-8")
        layout = {"pages": {"P1": {"displayName": "Setup test"}}, "retired": [], "visuals": [
            {"id": "P1-V01", "name": "total", "page": "P1", "type": "cardVisual", "x": 32, "y": 32, "w": 438, "h": 160,
             "z": 1, "bindings": {"Data": ["[Total]"]}, "build": {"method": "native"},
             "container": {"altText": "Total amount, made-up data"}}]}
        (tmp / "design" / "specs").mkdir(parents=True)
        (tmp / "design" / "specs" / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        pbik = [sys.executable, str(pathlib.Path(root) / "tools" / "pbik" / "pbik.py")]
        code, text = _run(pbik + ["build", "Setup test.Report", "design/specs/layout.json"], timeout=600, cwd=tmp)
        if code:
            return False, "the test report didn't build: " + (text.strip().splitlines() or ["no message"])[-1], None
        code, text = _run(pbik + ["validate", "Setup test.Report", "--layout", "design/specs/layout.json"], timeout=600,
                          cwd=tmp)
        if code:
            return False, "the test report built but didn't pass the checks", None
        opened = None
        if desktop:
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                opened = desktop_test(tmp)       # its bridge lines are the kit's own, not the person's (v1.13.1)
            from . import desktop as DK_
            if opened is not None and DK_.desktop_pids():
                return True, ("a tiny made-up report built and passed the checks (its window, Setup test, is still open in "
                              "Power BI Desktop: close it without saving)"), opened
        return True, "a tiny made-up report built and passed the checks", opened
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def desktop_test(tmp, D=None, stop=None):
    """v1.13.1: open the test report, wait until Desktop answers through the Bridge, and always close the window the
    kit opened (never another one). True: Desktop opened it and answered; False: it didn't answer; None: not tried
    (another Desktop window is open, or there's no bridge script)."""
    if D is None:
        from . import desktop as D
    from .desktop import UNSAVED
    from .synth import read_json
    tmp = pathlib.Path(tmp)
    if not D.find_bridge() or D.desktop_pids():
        return None
    ok, pid = False, None
    try:
        code, _ = D.open_report(str(tmp), tmp / "Setup test.pbip")
        pid = (read_json(D.record_file(tmp)) or {}).get("pid")
        ok = code == 0 and bool((read_json(D.record_file(tmp)) or {}).get("state"))
    except (Exception, SystemExit):              # noqa: BLE001  Desktop is a bonus here: the checklist says so
        ok = False
    finally:
        try:
            why = D.close(str(tmp), report=str(tmp / "Setup test.Report"))
        except (Exception, SystemExit):          # noqa: BLE001
            why = "couldn't check"
        pid = pid or (read_json(D.record_file(tmp)) or {}).get("pid")
        # the window the kit opened on a throwaway report is closed anyway, unless someone changed something in it
        if why and why != UNSAVED and pid and pid in D.desktop_pids():
            (stop or (lambda p: subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {p}"],
                                              capture_output=True)))(pid)
    return ok


def _from_last(items, root, names=("Desktop Bridge", "Desktop project format")):
    """'check my setup' doesn't open Desktop: these items come from the last full check, said as such."""
    last = last_report(root) or {}
    when = (last.get("when") or "").replace("T", " ")
    old = {i.get("item"): i for i in last.get("items", [])}
    for n, i in enumerate(items):
        o = old.get(i.name)
        if i.name in names and o and o.get("status") == GREEN:
            items[n] = Item(GREEN, i.name, f"{o.get('detail')} (at the last full check, {when})", group=i.group)
    return items


# ---------------------------------------------------------------- the checklist
def request_text(items, root=KIT):
    """The text to send to IT for the blocked items (the layer's ticket text first, when it has one)."""
    blocked = [i for i in items if i.status == RED]
    if not blocked:
        return ""
    lines = ["Hello,", "", "I'm setting up the Power BI report kit on my laptop. These need your help (I can't "
             "change them myself, and I won't work around them):", ""]
    lines += [f"- {i.name}: {i.detail}" for i in blocked]
    lines += ["", "Everything else installs for my user only; no administrator rights are needed.", "", "Thank you."]
    slot = LY.slot("it-ticket")                    # the kit's active layer (not a project folder)
    if slot:
        lines = [slot.replace("{items}", "\n".join(f"- {i.name}: {i.detail}" for i in blocked))]
    return "\n".join(lines) + "\n"


def summary_line(items):
    n = {s: sum(1 for i in items if i.status == s) for s in (GREEN, YELLOW, RED)}
    if n[RED]:
        return f"Not ready yet: {n[RED]} red, {n[YELLOW]} yellow, {n[GREEN]} green."
    if n[YELLOW]:
        return f"Ready to build, with {n[YELLOW]} thing(s) to look at: {n[GREEN]} green, {n[YELLOW]} yellow."
    return f"All set: {n[GREEN]} green."


def write_report(items, root=KIT, extra=None, today=None):
    root = pathlib.Path(root)
    (root / REPORT).parent.mkdir(parents=True, exist_ok=True)
    when = today or datetime.datetime.now().isoformat(timespec="minutes")
    from . import __version__
    md = [f"# Setup report ({when})", "", f"Kit: pbik {__version__}; core {(_core_version(root) or 'not recorded')}; "
          f"layer: {LY.active(root) or 'none'}.", "", summary_line(items), ""]
    for i in items:
        md.append(f"- {MARK[i.status].strip()} {i.name}: {i.detail}" + (f" Next: {i.next}" if i.next else ""))
    for k, v in (extra or {}).items():
        md += ["", f"## {k}", "", str(v)]
    (root / REPORT).write_text("\n".join(md) + "\n", encoding="utf-8")
    body = json.dumps({"when": when, "summary": summary_line(items), "items": [i.as_dict() for i in items]},
                      indent=1) + "\n"
    (root / REPORT.with_suffix(".json")).write_text(body, encoding="utf-8")
    if os.environ.get("PBIK_HOME") or root.resolve() == KIT.resolve():   # the kit's own setup (tests: their home)
        try:                                      # v1.13.1: the per-person copy every project reads
            person_report().parent.mkdir(parents=True, exist_ok=True)
            person_report().write_text(body, encoding="utf-8")
        except OSError:
            pass
    req = request_text(items, root)
    if req:
        (root / REQUEST).write_text(req, encoding="utf-8")
    return root / REPORT


def _core_version(root):
    from . import core as CO
    try:
        return (CO.read_manifest(root) or {}).get("version")
    except CO.CoreError:
        return None


def last_report(root=KIT):
    f = pathlib.Path(root) / REPORT.with_suffix(".json")
    return LY._read(f) or None


def person_report():
    """v1.13.1: the last setup report, kept per person too, so every project on this laptop sees the kit's setup."""
    return LY.person_file().parent / "setup-report.json"


def last_report_anywhere():
    return LY._read(person_report()) or None


ORDER = ["desktop", "software", "editor", "kit", "folders", "network", "more"]
MAIN = {"Power BI Desktop", "Desktop version to build for", "Desktop's base theme", "Desktop project format",
        "Desktop Bridge", "Python", "Git (saves versions)", "Node.js", "VS Code and Copilot", "Kit visual tools",
        "Test browser", "Safety hook", "Company layer", "Kit folder", "Where reports are saved", "Build test", "Kit update"}


def run(root=KIT, check_only=False, reports=None, offline=False, desktop=True, build=True, out=print, doctor=None,
        runner=None, update=None):
    """The whole setup. Returns (exit code, items, question or None)."""
    root = pathlib.Path(root)
    question = None
    try:                                          # v1.13.4: where the installed kit is ('refresh project' finds it)
        from . import projectsetup as PS
        if PS.is_kit(root) and not PS.is_project(root) and not check_only:
            LY.set_person("kit", str(root.resolve()))
    except Exception:                             # noqa: BLE001  a nicety, never a setup failure
        pass
    if reports:
        p = pathlib.Path(os.path.expandvars(os.path.expanduser(reports)))
        if onedrive(p):
            out(f"{p} is inside OneDrive: choose a folder outside it (I suggest {default_reports_folder()}).")
            return 2, [], None
        LY.set_local("reportsFolder", str(p.resolve()), root)
        LY.set_person("reportsFolder", str(p.resolve()))      # v1.13.1: projects see it too
    items = [i for i in from_doctor(doctor() if doctor else run_doctor(root, offline)) if i.name != "Safety hook"]
    items += [check_reports_folder(root), check_harness_browser(root), check_app_visuals(), check_layer(root),
                  check_vscode(), check_safety_hook(root)]
    if not check_only:
        done = install(items, root, out, runner)
        for what, ok, text in done:
            out(f"{'Done' if ok else 'Could not finish'}: {what}" + ("" if ok else " (see the checklist)"))
        if not done:
            out("Nothing here needed fixing that I can fix myself; the yellow items below each say what to do.")
        if done:                                  # re-check what was installed: green only if the check says so
            items = [i for i in from_doctor(doctor() if doctor else run_doctor(root, offline))
                     if i.name != "Safety hook"]
            items += [check_reports_folder(root), check_harness_browser(root), check_app_visuals(), check_layer(root),
                  check_vscode(), check_safety_hook(root)]
        for what, ok, text in done:
            if not ok and BLOCKED.search(text or ""):
                for i in items:
                    if i.name == what and i.status != GREEN:
                        i.status, i.blocked = RED, True
                        i.next = "This is blocked on this laptop (I won't work around it): send the request text to IT."
    bridge_ok = None
    if build:
        ok, detail, opened = build_test(root, desktop=desktop and not check_only)   # a check stays quiet: no Desktop
        items.append(Item(GREEN if ok else RED, "Build test", detail,
                          "" if ok else "Send the setup report to the person who looks after the kit.", "kit"))
        bridge_ok = bool(opened)
        if opened:                                # Desktop answered through the Bridge: that is the Bridge check
            items = [Item(GREEN, "Desktop Bridge", "Desktop answered while the test report was open", group="desktop")
                     if i.name == "Desktop Bridge" else i for i in items]
    items.append(check_project_format(bridge_ok))
    if check_only:
        items = _from_last(items, root)
    if (root / ".pbik" / "core-source").exists():  # where the kit is made: changes since the release are expected
        items = [Item(GREEN, "Kit files", "this is where the kit is made: " + i.detail.split(": ", 1)[-1].rstrip(".") +
                      " (expected until the next release)", group=i.group)
                 if i.name == "Kit files" and i.status == YELLOW else i for i in items]
    if update is not None:
        items.append(update)
    if not reports_folder(root):
        question = f"Where should I save your reports? (I suggest {default_reports_folder()}, outside OneDrive.)"
    # Lay the checklist out: the main items first, in groups; the rest under "More"
    seen, main, more = set(), [], []
    for g in ORDER:
        for i in items:
            if i.group == g and i.name not in seen:
                seen.add(i.name)
                (main if i.name in MAIN or i.status != GREEN else more).append(i)
    items = main + more
    write_report(items, root)
    if reports_folder(root) and reports_folder(root).is_dir():   # the guides, with the company's parts, beside reports
        try:
            from . import guides as GU
            for g in ("setup", "build"):
                GU.write(g, root)
        except Exception:                        # noqa: BLE001  the guides never fail the setup
            pass
    out(summary_line(items))
    for i in main:
        out(f"{MARK[i.status]} {i.name}: {i.detail}" + (f"\n          Next: {i.next}" if i.next else ""))
    if more:
        out(f"(and {len(more)} more check(s), all green, in the setup report)")
    if any(i.status == RED for i in items) and (root / REQUEST).exists():
        out("The request text for IT is ready (I can show it to you).")
    if question:
        out(f"QUESTION: {question}")
    return (1 if any(i.status == RED for i in items) else 0), items, question
