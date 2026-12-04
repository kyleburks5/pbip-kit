"""`pbik tools`: the app-visual toolchain (docs/design/app-visuals.md), installed without admin rights into the kit
tools folder outside the repo (%USERPROFILE%\\.pbik-tools, or the PBIK_TOOLS folder), pinned by tools/appvisuals/.

    pbik tools check            every item: installed / missing / wrong version, with the one-line fix
    pbik tools install [--only node,npm,sources,deneb,playwright]
    pbik tools run <tool> ...   run pbiviz / eslint / tsc / node / npm / playwright with the kit's Node

Downloads are checked against the sha256 in lock.json (Node's from nodejs.org's SHASUMS256.txt); an empty sha256 is
filled on the first download (`--record`) and checked from then on. Nothing is written into the repo except the lock
files, and only with `--record`.

v1.13.2, the installed Node: where Node.js is already installed (IT-managed, e.g. C:/Program Files/nodejs, or the
person's own) and the kit's portable Node isn't there, the whole route uses the installed Node and the npm packages
already on this laptop, and nothing is ever downloaded: Node comes from PATH (or PBIK_NODE), the packages from the kit
tools folder, PBIK_NODE_MODULES, the global npm folder or the npm cache (`npm ci --offline`), and the harness uses the
installed Edge or Chrome when Playwright's own Chromium isn't there. `ready()` says "App visuals: ready (installed
Node X)" or the exact reason they're off; the custom-visual route set to "auto" turns on by itself when it is ready.
"""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, urllib.request, zipfile

KIT = pathlib.Path(__file__).resolve().parents[3]
PIN = KIT / "tools" / "appvisuals"
ITEMS = ["node", "npm", "sources", "deneb", "playwright"]


def lock():
    return json.loads((PIN / "lock.json").read_text(encoding="utf-8"))


def tools_dir():
    # Not %LOCALAPPDATA%: apps installed from the Store (the Claude app among them) see a private redirected copy of
    # AppData\Local, so tools installed there from the chat are invisible to Desktop and a normal terminal (v1.11).
    base = os.environ.get("PBIK_TOOLS") or os.path.join(os.path.expanduser("~"), ".pbik-tools")
    p = pathlib.Path(base)
    if KIT in [p, *p.parents]:
        raise SystemExit("pbik: the tools folder must be outside the kit folder (nothing installed goes in the repo)")
    return p


def kit_node_home():
    v = lock()["node"]["version"]
    return tools_dir() / f"node-v{v}-win-x64"


def kit_node_exe():
    return kit_node_home() / ("node.exe" if os.name == "nt" else "bin/node")


# ---------------------------------------------------------------- v1.13.2: the installed Node (IT-managed or own)
MANAGED_ROOTS = ("program files", "programdata", "program files (x86)")


def installed_node():
    """The Node.js installed on this laptop outside the kit tools folder: PBIK_NODE (a node.exe), else `node` on PATH.
    None when there is none."""
    import shutil as sh
    p = os.environ.get("PBIK_NODE") or sh.which("node")
    if not p:
        return None
    p = pathlib.Path(p)
    if p.is_dir():
        p = p / ("node.exe" if os.name == "nt" else "node")
    if not p.exists():
        return None
    try:
        if tools_dir() in p.resolve().parents:
            return None                                 # the kit's own portable Node is not "installed"
    except (OSError, SystemExit):
        pass
    return p


def _machine(key):
    try:
        from .layers import local_settings
        return local_settings().get(key)
    except Exception:                                   # noqa: BLE001
        return None


def it_managed(exe=None):
    """True when the installed Node is IT-managed: the machine says so (kit.local.json node "installed"), or
    PBIK_NODE_MANAGED=1. A Node under Program Files is only shown as "installed for everyone"."""
    if os.environ.get("PBIK_NODE_MANAGED") == "1" or _machine("node") == "installed":
        return bool(exe or installed_node())
    return False


def node_source():
    """"kit" (the kit's pinned portable Node), "installed" (the laptop's own), or None. The installed Node is used when
    the machine says so (IT-managed) or the kit's own Node isn't there: Node is never downloaded while one is
    installed."""
    if it_managed() or not kit_node_exe().exists():
        return "installed" if installed_node() else None
    return "kit"


def no_downloads():
    """Nothing may be downloaded: the route uses the installed Node (its packages come from this laptop), the machine
    says so (kit.local.json noDownloads), or PBIK_NO_DOWNLOADS=1 (tests)."""
    if os.environ.get("PBIK_NO_DOWNLOADS") == "1" or _machine("noDownloads"):
        return True
    return node_source() == "installed"


def node_exe():
    src = node_source()
    if src == "installed":
        return installed_node()
    return kit_node_exe()


def node_home():
    return node_exe().parent


def node_version(exe=None):
    exe = exe or node_exe()
    try:
        r = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30)
        return (r.stdout or "").strip().lstrip("v") or None
    except (OSError, subprocess.SubprocessError):
        return None


def npm_cli():
    """npm's own script beside the Node in use (Windows layout: <node dir>/node_modules/npm/bin/npm-cli.js)."""
    for d in (node_home() / "node_modules" / "npm", node_home().parent / "lib" / "node_modules" / "npm"):
        f = d / "bin" / "npm-cli.js"
        if f.exists():
            return f
    return node_home() / "node_modules" / "npm" / "bin" / "npm-cli.js"


REQUIRED = "powerbi-visuals-tools"


def module_dirs():
    """Where the route's npm packages may already be: the kit tools folder, PBIK_NODE_MODULES, the global npm folder
    (%APPDATA%\\npm\\node_modules) and the installed Node's own folder."""
    out = [tools_dir() / "node_modules"]
    if os.environ.get("PBIK_NODE_MODULES"):
        out.insert(0, pathlib.Path(os.environ["PBIK_NODE_MODULES"]))
    if node_source() == "installed":
        appdata = os.environ.get("APPDATA")
        if appdata:
            out.append(pathlib.Path(appdata) / "npm" / "node_modules")
        out.append(node_home() / "node_modules")
    return out


def modules_dir():
    """The node_modules folder that holds the route's packages (the first with powerbi-visuals-tools), else the kit
    tools folder's."""
    for d in module_dirs():
        if (d / REQUIRED / "package.json").exists():
            return d
    return tools_dir() / "node_modules"


def env():
    e = dict(os.environ)
    e["PATH"] = str(node_home()) + os.pathsep + str(modules_dir() / ".bin") + os.pathsep + e.get("PATH", "")
    e["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_dir())
    e["NPM_CONFIG_UPDATE_NOTIFIER"] = "false"
    e["NPM_CONFIG_FUND"] = "false"
    e["PBIK_NODE_MODULES"] = str(modules_dir())
    if no_downloads():
        e["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
        e["NPM_CONFIG_OFFLINE"] = "true"
    ch, _ = harness_channel()
    if ch:
        e["PBIK_HARNESS_CHANNEL"] = ch
    else:
        e.pop("PBIK_HARNESS_CHANNEL", None)
    exe = browser_path(ch) if ch else None           # v1.13.9: found by path (Chrome under Program Files (x86))
    if exe:
        e["PBIK_HARNESS_EXE"] = exe
    else:
        e.pop("PBIK_HARNESS_EXE", None)
    return e


BROWSER_EXES = {"msedge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                           r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
                "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                           # v1.13.4: a 32-bit or older Chrome install (work laptops) before falling back to Edge
                           r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                           r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                           r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                           r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"]}


def browser_path(name):
    """v1.13.9: the installed browser's own path (the first that exists), else None. Tests: PBIK_FAKE_BROWSERS names
    the browsers there are, and PBIK_FAKE_BROWSER_DIR (a temp folder) stands in for the drive."""
    if os.environ.get("PBIK_FAKE_BROWSERS") is not None:
        if name not in os.environ["PBIK_FAKE_BROWSERS"].split(","):
            return None
        base = os.environ.get("PBIK_FAKE_BROWSER_DIR")
        return str(pathlib.Path(base) / f"{name}.exe") if base else None
    for x in BROWSER_EXES.get(name, []):
        p = pathlib.Path(os.path.expandvars(x))
        if p.exists():
            return str(p)
    return None


def browser_installed(name):
    if os.environ.get("PBIK_FAKE_BROWSERS") is not None:          # tests: a comma list, or empty for none
        return name in os.environ["PBIK_FAKE_BROWSERS"].split(",")
    return any(pathlib.Path(os.path.expandvars(x)).exists() for x in BROWSER_EXES.get(name, []))


def harness_channel():
    """(channel, label) for the harness browser, v1.13.2 "auto": the configured one (kit.local.json or the layer) when
    it is there, else Playwright's own Chromium, else the installed Edge, else Chrome. (None, None) when this laptop
    has no browser the harness can use (screenshot tests are then skipped, never failed)."""
    from .layers import harness_browser
    want = harness_browser()
    order = [want] + [b for b in ("chromium", "msedge", "chrome") if b != want]
    for b in order:
        if b == "chromium":
            if os.environ.get("PBIK_FAKE_BROWSERS") is not None:
                if "chromium" in os.environ["PBIK_FAKE_BROWSERS"].split(","):
                    return None, "chromium"
                continue
            if chromium_path():
                return None, "chromium"
        elif browser_installed(b):
            return b, b
    return None, None


BINS = {"pbiviz": "powerbi-visuals-tools/bin/pbiviz.js", "eslint": "eslint/bin/eslint.js",
        "tsc": "typescript/bin/tsc", "playwright": "playwright/cli.js"}


def command(tool, *args):
    """argv for a kit tool run with the Node in use (the kit's, or the installed one: v1.13.2), no .cmd shims."""
    node = str(node_exe())
    if tool == "node":
        return [node, *args]
    if tool == "npm":
        return [node, str(npm_cli()), *args]
    if tool in BINS:
        return [node, str(modules_dir() / BINS[tool]), *args]
    raise SystemExit(f"pbik: no kit tool called {tool!r} (node, npm, {', '.join(BINS)})")


def run(tool, *args, cwd=None, capture=True, timeout=900):
    r = subprocess.run(command(tool, *args), cwd=cwd or tools_dir(), env=env(), capture_output=capture, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


# ------------------------------------------------------------------------------------------------ downloads
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class NoDownloads(SystemExit):
    pass


def download(url, name):
    if no_downloads():                           # v1.13.2: an IT-managed Node: never a download
        raise NoDownloads(f"pbik: nothing is downloaded on this laptop (Node is managed by IT, or downloads are off), "
                          f"so {name} wasn't fetched; the installed Node and packages are used instead")
    d = tools_dir() / "downloads"
    d.mkdir(parents=True, exist_ok=True)
    out = d / name
    if not out.exists():
        tmp = out.with_suffix(out.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "pbik-tools"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(out)
    return out


def verified(path, want, label, record, setter):
    got = sha256(path)
    if want and got != want:
        path.unlink()
        raise SystemExit(f"pbik: {label}: the download's checksum doesn't match the pinned one; removed it, nothing "
                         "installed")
    if not want:
        if not record:
            raise SystemExit(f"pbik: {label}: no pinned checksum yet (the maintainer pins it with --record)")
        setter(got)
    return got


def save_lock(data):
    (PIN / "lock.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def extract(zpath, dest, strip_top=True):
    """Unzip into dest (replaced), dropping the single top folder GitHub and nodejs.org put in their zips."""
    tmp = pathlib.Path(tempfile.mkdtemp(dir=tools_dir()))
    try:
        with zipfile.ZipFile(zpath) as z:
            for m in z.infolist():
                target = (tmp / m.filename).resolve()
                if tmp.resolve() not in target.parents and target != tmp.resolve():
                    raise SystemExit(f"pbik: {zpath.name} has a path outside its folder; not extracted")
            z.extractall(tmp)
        kids = list(tmp.iterdir())
        src = kids[0] if strip_top and len(kids) == 1 and kids[0].is_dir() else tmp
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(src), str(dest))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ install
def install_node(L, record):
    n = L["node"]
    if node_source() == "installed":             # v1.13.2: the installed Node is used, never a download
        return f"Node.js: using the installed Node {node_version() or '?'} ({node_exe()}); nothing downloaded"
    if kit_node_exe().exists() and run("node", "--version")[1].strip() == "v" + n["version"]:
        return f"Node.js {n['version']}: already installed"
    z = download(n["url"], pathlib.Path(n["url"]).name)
    verified(z, n["sha256"], "Node.js", record, lambda s: n.__setitem__("sha256", s))
    extract(z, node_home())
    return f"Node.js {n['version']}: installed (checksum matches nodejs.org)"


def install_npm(L, record):
    t = tools_dir()
    if (modules_dir() / REQUIRED / "package.json").exists() and modules_dir() != t / "node_modules":
        return f"npm packages: using the ones already installed in {modules_dir()} (nothing downloaded)"
    if no_downloads():                           # v1.13.2: only npm's own cache on this laptop, never the registry
        t.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PIN / "package.json", t / "package.json")
        shutil.copy2(PIN / "package-lock.json", t / "package-lock.json")
        code, out = run("npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund", timeout=1800)
        if code != 0:
            raise SystemExit("pbik: the npm packages aren't on this laptop yet and nothing may be downloaded: ask IT "
                             "to install the packages in tools/appvisuals/package.json (or put them in npm's cache), "
                             "or set PBIK_NODE_MODULES to a folder that already has them")
        return "npm packages: installed from this laptop's npm cache (offline, nothing downloaded)"
    shutil.copy2(PIN / "package.json", t / "package.json")
    have_lock = (PIN / "package-lock.json").exists()
    if have_lock and not record:
        shutil.copy2(PIN / "package-lock.json", t / "package-lock.json")
        code, out = run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", timeout=1800)
    elif record:                                  # the maintainer changed package.json: update the lock from it
        if have_lock:
            shutil.copy2(PIN / "package-lock.json", t / "package-lock.json")
        code, out = run("npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", "--save-exact",
                        timeout=1800)
        if code == 0:
            shutil.copy2(t / "package-lock.json", PIN / "package-lock.json")
    else:
        raise SystemExit("pbik: tools/appvisuals/package-lock.json is missing (the maintainer makes it with --record)")
    if code != 0:
        raise SystemExit("pbik: the npm install failed:\n" + out[-2000:])
    return "npm packages: installed from the lockfile" if have_lock and not record else "npm packages: installed, lockfile recorded"


def install_sources(L, record):
    if no_downloads():
        return "Microsoft visuals: not needed (reference copies only; nothing downloaded on this laptop)"
    done = []
    for key, s in L["sources"].items():
        dest = tools_dir() / "sources" / f"{key}-{s['commit'][:7]}"
        if (dest / "LICENSE").exists():
            done.append(f"{key}: already there")
            continue
        url = f"https://codeload.github.com/{s['repo']}/zip/{s['commit']}"
        z = download(url, f"{key}-{s['commit'][:7]}.zip")
        verified(z, s["sha256"], key, record, lambda v, s=s: s.__setitem__("sha256", v))
        dest.parent.mkdir(parents=True, exist_ok=True)
        extract(z, dest)
        lic = (dest / "LICENSE").read_text(encoding="utf-8", errors="replace") if (dest / "LICENSE").exists() else ""
        if "MIT License" not in lic:
            shutil.rmtree(dest)
            raise SystemExit(f"pbik: {key}: no MIT licence in the download; removed it")
        done.append(f"{key}: installed (MIT)")
    return "Microsoft visuals: " + ", ".join(done)


def install_deneb(L, record):
    if no_downloads():
        return "Deneb .pbiviz: not needed (reports use the certified Deneb from AppSource; nothing downloaded)"
    d = L["deneb"]
    z = download(d["url"], pathlib.Path(d["url"]).name)
    verified(z, d["sha256"], "Deneb", record, lambda s: d.__setitem__("sha256", s))
    dest = tools_dir() / "deneb"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(z, dest / z.name)
    return f"Deneb {d['version']}: downloaded (checksum checked)"


def install_playwright(L, record):
    if chromium_path():
        return f"Playwright Chromium {L['playwright']['chromium']}: reused (already installed)"
    ch, label = harness_channel()
    if no_downloads() or ch:                     # v1.13.2: the installed Edge or Chrome, never a download
        return (f"Test browser: using the installed {label} (nothing downloaded)" if label else
                "Test browser: none installed and nothing may be downloaded; screenshot tests are skipped")
    code, out = run("playwright", "install", "chromium", timeout=1800)
    if code != 0:
        raise SystemExit("pbik: the Chromium download failed:\n" + out[-1500:])
    return f"Playwright Chromium {L['playwright']['chromium']}: installed"


def install(only=None, record=False):
    L = lock()
    tools_dir().mkdir(parents=True, exist_ok=True)
    steps = {"node": install_node, "npm": install_npm, "sources": install_sources, "deneb": install_deneb,
             "playwright": install_playwright}
    for k in (only or ITEMS):
        if k not in steps:
            raise SystemExit(f"pbik: no install step called {k!r} ({', '.join(ITEMS)})")
        if k != "node" and not node_exe().exists():
            print(install_node(L, record))
        if no_downloads() and k == "node" and node_source() != "installed":
            raise SystemExit("pbik: there is no Node.js on this laptop and nothing may be downloaded: ask IT for "
                             "Node.js 20 or newer")
        print(steps[k](L, record))
        if record:
            save_lock(L)
    return 0


# ------------------------------------------------------------------------------------------------ check
def _chromium_in(base):
    rev = lock()["playwright"]["chromium"]
    for sub in ("chrome-win64", "chrome-win"):
        exe = pathlib.Path(base) / f"chromium-{rev}" / sub / "chrome.exe"
        if exe.exists():
            return exe
    return None


def browsers_dir():
    """Playwright's browsers: reuse the shared folder when it already has the pinned Chromium, else the tools folder."""
    shared = pathlib.Path(os.environ.get("LOCALAPPDATA", ""), "ms-playwright")
    return shared if _chromium_in(shared) and not _chromium_in(tools_dir() / "ms-playwright") else         tools_dir() / "ms-playwright"


def chromium_path():
    return _chromium_in(browsers_dir())


def size(p):
    p = pathlib.Path(p)
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def mb(n):
    return f"{n / 1048576:.0f} MB" if n >= 1048576 else f"{n / 1024:.0f} KB"


def pkg_version(name):
    f = modules_dir() / name / "package.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return None


def wanted(name):
    return json.loads((PIN / "package.json").read_text(encoding="utf-8"))["devDependencies"][name]


def rows(probe=True):
    """One row per checklist item: item, purpose, want, have, licence, where, size, works, status, fix. probe=False
    skips running the tools and the folder sizes (fast, for `pbik status`)."""
    L = lock()
    t = tools_dir()
    out = []
    deep = probe
    sz_ = size if deep else (lambda p: 0)

    def add(item, purpose, want, have, lic, where, sz, works, fix):
        status = "installed" if have and have == want and works else ("missing" if not have else "wrong version"
                                                                         if have != want else "not working")
        out.append(dict(item=item, purpose=purpose, want=want, have=have or "", licence=lic, where=str(where),
                        size=mb(sz) if sz else "", works=works, status=status, fix="" if status == "installed" else fix))

    nv = L["node"]["version"]
    have = None
    installed = node_source() == "installed"
    if installed:                                 # v1.13.2: the installed Node is what runs the route
        have = node_version() or "?"
        major = int(have.split(".")[0]) if have.split(".")[0].isdigit() else 0
        add(f"Node.js (installed{', managed by IT' if it_managed() else ''})", "runs the visual build tools", have,
            have, "MIT", node_home(), 0, major >= 20, "ask IT for Node.js 20 or newer")
    else:
        if node_exe().exists():
            code, o = run("node", "--version") if probe else (0, nv)
            have = o.strip().lstrip("v") if code == 0 else "?"
        add("Node.js LTS (portable zip)", "runs the visual build tools", nv, have, "MIT", node_home(),
            sz_(node_home()), have == nv, "pbik tools install --only node")
    mods = modules_dir()
    npm_ok = node_exe().exists() and mods.exists()

    def npm_item(item, purpose, pkgs, lic, test=None):
        hv = [pkg_version(p) for p in pkgs]
        have_s = "/".join(v or "-" for v in hv) if any(hv) else None
        want_s = "/".join(wanted(p) for p in pkgs)
        if installed and all(hv):
            want_s = have_s                       # the installed packages are what the route uses
        works = False
        if npm_ok and all(hv):
            works = True if (test is None or not deep) else test()
        add(item, purpose, want_s, have_s, lic, mods / pkgs[0],
            sum(sz_(mods / p) for p in pkgs), works, "pbik tools install --only npm")

    def ok(tool, *a, expect=""):
        try:
            code, o = run(tool, *a, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return code == 0 and expect in o

    npm_item("powerbi-visuals-tools (pbiviz)", "builds .pbiviz custom visuals", ["powerbi-visuals-tools"], "MIT",
             lambda: ok("pbiviz", "--version", expect=wanted("powerbi-visuals-tools")))
    npm_item("TypeScript, visuals API, eslint + Power BI lint plugin", "code and certification-style checks",
             ["typescript", "powerbi-visuals-api", "eslint", "eslint-plugin-powerbi-visuals", "typescript-eslint"],
             "Apache-2.0 / MIT", lambda: ok("tsc", "--version", expect="5.9") and ok("eslint", "--version"))
    npm_item("D3", "animation, physics (d3-force) and drawing", ["d3"], "ISC",
             lambda: ok("node", "-e", "const d=require('d3');process.exit(d.forceSimulation&&d.transition?0:1)"))
    npm_item("Power BI visuals utils", "formatting pane, tooltips, colours, data view",
             ["powerbi-visuals-utils-formattingmodel", "powerbi-visuals-utils-tooltiputils",
              "powerbi-visuals-utils-colorutils", "powerbi-visuals-utils-dataviewutils"], "MIT")
    npm_item("Vega / Vega-Lite (harness)", "renders Deneb specs offline (Deneb 2.0.1.0's own versions)",
             ["vega", "vega-lite", "vega-embed"], "BSD-3-Clause",
             lambda: ok("node", "--input-type=module", "-e",
                        "import * as vl from 'vega-lite';import * as vg from 'vega';"
                        "const s=vl.compile({data:{values:[{a:1}]},mark:'bar',encoding:{x:{field:'a'}}}).spec;"
                        "new vg.View(vg.parse(s),{renderer:'none'}).runAsync().then(()=>console.log('ok'))",
                        expect="ok"))
    npm_item("Bundled assets: Inter font, world/US maps", "fonts and GeoJSON inside visuals (no network)",
             ["@fontsource/inter", "world-atlas", "us-atlas", "topojson-client"], "OFL-1.1 / ISC")
    npm_item("Shape morph and tree layouts (flubber, d3-flextree)", "morph shapes; tidy trees and org charts",
             ["flubber", "d3-flextree"], "MIT / WTFPL")
    npm_item("Three.js", "3D scenes (WebGL), orbit camera, picking", ["three", "@types/three"], "MIT",
             lambda: ok("node", "--input-type=module", "-e", "import * as T from 'three';console.log(T.REVISION)", expect="187"))

    offline = no_downloads()
    for key, s in L["sources"].items():
        d = t / "sources" / f"{key}-{s['commit'][:7]}"
        if offline and not d.exists():          # reference copies only: not needed on a no-download laptop
            out.append(dict(item=f"Microsoft visual: {s['repo'].split('/')[1]}", purpose=s["use"], want="",
                            have="", licence="MIT", where="", size="", works=True, status="not needed", fix=""))
            continue
        lic = (d / "LICENSE").read_text(encoding="utf-8", errors="replace") if (d / "LICENSE").exists() else ""
        add(f"Microsoft visual: {s['repo'].split('/')[1]}", s["use"], s["commit"][:7],
            s["commit"][:7] if d.exists() else None, "MIT", d, sz_(d), "MIT License" in lic,
            "pbik tools install --only sources")

    dn = L["deneb"]
    f = t / "deneb" / pathlib.Path(dn["url"]).name
    if offline and not f.exists():
        out.append(dict(item="Deneb .pbiviz", purpose="Vega-Lite route (offline copy)", want="", have="",
                        licence="MIT", where="", size="", works=True, status="not needed", fix=""))
        dn = None
    if dn:
        good = f.exists() and (not deep or not dn["sha256"] or sha256(f) == dn["sha256"])
        add("Deneb .pbiviz", "Vega-Lite route (offline copy)", dn["version"], dn["version"] if f.exists() else None,
            "MIT", f, sz_(f), good, "pbik tools install --only deneb")

    pv = pkg_version("playwright")
    cp = chromium_path()
    ch, label = harness_channel()
    if not cp and ch:                             # v1.13.2: the installed browser (auto)
        want_ = f"{pv or wanted('playwright')} / {label}"
        add("Playwright + installed browser", "harness screenshots and recordings", want_,
            want_ if pv else None, "Apache-2.0", label, 0, bool(pv), "pbik tools install --only npm")
    else:
        want_pw = pv if installed and pv else wanted("playwright")
        add("Playwright + Chromium", "harness screenshots and recordings", f"{want_pw} / chromium "
            f"{L['playwright']['chromium']}", f"{pv} / chromium {L['playwright']['chromium']}" if pv and cp else
            (f"{pv} / no chromium" if pv else None), "Apache-2.0", cp.parent if cp else env()["PLAYWRIGHT_BROWSERS_PATH"],
            sz_(cp.parent) if cp else 0, bool(pv and cp), "pbik tools install --only npm,playwright")
    return out


READY_STATUSES = ("installed", "recorded", "not needed")


def ready(probe=False):
    """v1.13.2: (True, "App visuals: ready (installed Node X)") or (False, "App visuals: off: <the exact reason>")."""
    try:
        src = node_source()
        if not src:
            return False, ("App visuals: off: there is no Node.js on this laptop"
                           + (" and nothing may be downloaded (ask IT for Node.js 20 or newer)" if no_downloads()
                              else " (say 'fix my setup': the kit installs its own, or ask IT for Node.js 20+)"))
        bad = [x for x in rows(probe=probe) if x["status"] not in READY_STATUSES and
               not x["item"].startswith(("Playwright",))]
    except (OSError, SystemExit, ValueError) as e:
        return False, f"App visuals: off: the tools can't be checked here ({e})"
    if bad:
        x = bad[0]
        why = f"{x['item']} is {x['status']}" + (f" (wanted {x['want']}, found {x['have']})" if x["have"] else "")
        return False, f"App visuals: off: {why}" + (f"; and {len(bad) - 1} more" if len(bad) > 1 else "")
    v = node_version() if src == "installed" else lock()["node"]["version"]
    return True, (f"App visuals: ready (installed Node {v})" if src == "installed" else
                  f"App visuals: ready (the kit's Node {v})")


def check(as_json=False):
    r = rows()
    if as_json:
        print(json.dumps(r, indent=1))
    else:
        for x in r:
            if x["status"] in READY_STATUSES:
                print(f"{x['item']}: {x['status']}" + (f" ({x['have'] or x['want']})" if x['have'] or x['want'] else ""))
            else:
                print(f"warning: {x['item']}: {x['status']}; fix: `{x['fix']}`")
        bad = [x for x in r if x["status"] not in READY_STATUSES]
        print(f"App-visual tools: {len(r) - len(bad)} of {len(r)} ready" + ("" if not bad else
              f", {len(bad)} to install"))
        print(ready()[1])
    return 0 if all(x["status"] in READY_STATUSES for x in r) else 1


def summary_line():
    """For `pbik status`: one plain line, or None when every item is ready."""
    try:
        bad = [x["item"] for x in rows(probe=False) if x["status"] not in READY_STATUSES]
    except (OSError, SystemExit, ValueError):
        return "The app-visual tools can't be checked here."
    return None if not bad else f"App-visual tools not ready: {', '.join(bad)} (I can install them)."
