"""Company layers on top of the core (v1.12.6, docs/architecture/core-and-layers.md).

    pbik layer list                     the layers in layers/ and which one is active
    pbik layer show                     the active layer: what it adds, the policies in effect, open bring-home items
    pbik layer use <name> | none        make a layer active on this machine (kit.local.json), then sync it
    pbik layer sync                     write the files Claude Code and Copilot read from the active layer
    pbik layer check [<name>]           the layer's layer.json, files and command names
    pbik layer new <name>               a new, empty layer from the example's shape

The core is the kit as released; a layer is a folder layers/<name>/ that adds to it and never edits a core file.
Only one layer is active at a time: kit.local.json `layer` (this machine; git-ignored), or PBIK_LAYER in tests.
No active layer means the core alone, exactly as before layers existed.

Plug-in points (each one off unless the active layer provides it):
- layer.json `projectDefaults`: project.json keys a project doesn't set itself (honestData, routes, customVisuals,
  catalog, dataClass). project.json always wins.
- layer.json `policy`: approvalWindow.code ("screen-control" default, or "always"), dataClassification
  (defaultClass, screenshotGuard: the classes whose screenshots and live DAX run on the made-up model only),
  restrictedData (column or table name globs; a model holding one is guarded as restricted), harnessBrowser
  (chromium default, msedge, chrome), orgChartLayout (flextree default, or d3tree), houseRules (v1.13.23: the rules in
  design/rules/house-rules.json to turn on, e.g. {"no-side-nav": true}; they override the wireframe and the agent).
- folders: lessons/ (read after the core lessons), rules/ and commands/ (Claude Code and Copilot, through
  `pbik layer sync`), packs/ (model packs, as team pack folders), docs/, themes/presets/ (presets; a name the core
  also has is the layer's), templates/ (visual templates; the layer's wins by name), wireframe/extra.css and
  extra.html (drawn into every high-fidelity wireframe), tests/test_*.py (run by tools/run_tests.py while active),
  bring-home.md (general improvements to take back to the core, as descriptions).

kit.local.json (the kit folder; git-ignored; PBIK_LOCAL, or PBIK_HOME/kit.local.json in tests) holds this machine's
choices: layer, targetDesktop, allowPreviewVisuals, harnessBrowser. A key it doesn't hold falls back to the per-person
file (~/.pbik/settings.json, where v1.12.3 kept the machine settings), then to the default.
"""
import fnmatch, json, os, pathlib, re, shutil

KIT = pathlib.Path(__file__).resolve().parents[3]
LAYERS = "layers"
EXAMPLE = "example"
LOCAL_NAME = "kit.local.json"
LOCAL_KEYS = {"layer": None, "targetDesktop": "latest", "allowPreviewVisuals": False, "harnessBrowser": "chromium",
              "reportsFolder": None, "coreSource": None,       # v1.13: where reports are saved, where updates come from
              "node": None, "noDownloads": False,             # v1.13.2: "installed" = IT-managed Node; no downloads
              "internalRemotes": None}                        # v1.13.2: git remotes company layers may go to
HARNESS_BROWSERS = ("chromium", "msedge", "chrome")
ORG_LAYOUTS = ("flextree", "d3tree")
GATE_CODES = ("screen-control", "always")
DEFAULT_KEYS = ("honestData", "routes", "customVisuals", "catalog", "dataClass")
POLICY_KEYS = ("approvalWindow", "dataClassification", "restrictedData", "harnessBrowser", "orgChartLayout",
               "updateSource",                       # v1.13: where a company kit's core updates come from
               "warningNames",                       # v1.13.2: names to confirm when a model is classed internal
               "internalRemotes",                    # v1.13.2: git remotes a company layer may be pushed to
               "houseRules")                         # v1.13.23: rules that override the wireframe and the agent
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
# files `pbik layer sync` writes (git-ignored; never core files, never edited by hand)
GEN_RULES = pathlib.Path(".claude") / "rules" / "layer"
GEN_COMMANDS = pathlib.Path(".claude") / "commands" / "layer"
GEN_PROMPTS = pathlib.Path(".github") / "prompts"            # layer-<command>.prompt.md only
GEN_INSTRUCTIONS = pathlib.Path(".github") / "instructions"  # layer.instructions.md only
GENERATED = (".claude/rules/layer/*", ".claude/commands/layer/*", ".github/prompts/layer-*.prompt.md",
             ".github/instructions/layer*.instructions.md")


class LayerError(Exception):
    pass


def _read(f):
    try:
        return json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(f, d):
    f = pathlib.Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- kit.local.json (this machine's choices)
def _core_test():
    """v1.13.2: a core test run on its own (not through tools/run_tests.py, which sets PBIK_HOME and PBIK_LAYER): this
    machine's kit.local.json and layer never change its result."""
    from .dataclass_ import under_test
    return under_test() and not os.environ.get("PBIK_HOME") and not os.environ.get("PBIK_LOCAL")


def local_file(root=None):
    if _core_test():
        import tempfile
        return pathlib.Path(tempfile.gettempdir()) / "pbik-core-test-no-local" / LOCAL_NAME
    if os.environ.get("PBIK_LOCAL"):
        return pathlib.Path(os.environ["PBIK_LOCAL"])
    if os.environ.get("PBIK_HOME"):
        return pathlib.Path(os.environ["PBIK_HOME"]) / LOCAL_NAME
    return pathlib.Path(root or KIT) / LOCAL_NAME


def person_file():
    """The per-person settings file (v1.12.3 machine settings, pack folders): the fallback for kit.local.json."""
    from .packs import user_settings_file
    return user_settings_file()


def local_settings(root=None, with_source=False):
    """{key: value} for LOCAL_KEYS: kit.local.json, else the per-person file, else the default."""
    loc = _read(local_file(root)) or {}
    per = _read(person_file()) or {}
    out, src = {}, {}
    for k, dflt in LOCAL_KEYS.items():
        if k in loc:
            out[k], src[k] = loc[k], "kit.local.json"
        elif k in per and k != "layer":
            out[k], src[k] = per[k], "per-person settings"
        else:
            out[k], src[k] = dflt, "default"
    return (out, src) if with_source else out


def set_person(key, value):
    """v1.13.1: a per-person setting (the fallback every project and kit copy on this laptop reads)."""
    if os.environ.get("PBIK_LOCAL") and not os.environ.get("PBIK_HOME"):
        return value                              # tests with only a local file: never the real per-person file
    f = person_file()
    d = _read(f) or {}
    d[key] = value
    _write(f, d)
    return value


def set_local(key, value, root=None):
    if key not in LOCAL_KEYS:
        raise ValueError(f"{key}: use one of {', '.join(LOCAL_KEYS)}")
    f = local_file(root)
    d = _read(f) or {}
    if value is None:
        d.pop(key, None)
    else:
        d[key] = value
    _write(f, d)
    return value


def move_person_settings(root=None):
    """Copy the machine keys still in the per-person file into kit.local.json (kit.local.json keeps its own)."""
    per = _read(person_file()) or {}
    f = local_file(root)
    d = _read(f) or {}
    moved = [k for k in LOCAL_KEYS if k != "layer" and k in per and k not in d]
    for k in moved:
        d[k] = per[k]
    if moved:
        _write(f, d)
    return moved


# ---------------------------------------------------------------- the active layer
def layers_dir(root=None):
    return pathlib.Path(root or KIT) / LAYERS


def available(root=None):
    d = layers_dir(root)
    return sorted(p.name for p in d.iterdir() if p.is_dir() and (p / "layer.json").exists()) if d.is_dir() else []


def active(root=None):
    """The active layer's name, or None (the core alone)."""
    env = os.environ.get("PBIK_LAYER")
    if env is None and _core_test():
        return None                               # v1.13.2: core tests run as if no layer is active
    name = env if env is not None else local_settings(root).get("layer")
    if not name or str(name).lower() == "none":
        return None
    return str(name)


def layer_dir(name=None, root=None):
    name = name or active(root)
    return layers_dir(root) / name if name else None


def manifest(name=None, root=None):
    d = layer_dir(name, root)
    if not d:
        return {}
    m = _read(d / "layer.json")
    if m is None:
        raise LayerError(f"layer {d.name!r}: no layers/{d.name}/layer.json (or it isn't valid JSON)")
    return m


def _active_manifest(root=None):
    """The active layer's layer.json, or {} with no layer (a missing or broken layer reads as no layer here; `pbik
    layer check` and doctor say why)."""
    try:
        return manifest(None, root) if active(root) else {}
    except LayerError:
        return {}


# ---------------------------------------------------------------- plug-in point: project.json defaults
def project_defaults(root=None):
    d = _active_manifest(root).get("projectDefaults") or {}
    return {k: v for k, v in d.items() if k in DEFAULT_KEYS}


def with_defaults(doc, root=None):
    """project.json with the active layer's defaults under it (project.json wins key by key)."""
    dflt = project_defaults(root)
    if not dflt:
        return doc
    return {**dflt, **(doc or {})}


# ---------------------------------------------------------------- plug-in point: policy hooks
def policy(key, default=None, root=None):
    return (_active_manifest(root).get("policy") or {}).get(key, default)


def gate_code_policy(root=None):
    """"screen-control" (the core: the typed code only while screen control is on) or "always"."""
    v = (policy("approvalWindow", {}, root) or {}).get("code", "screen-control")
    return v if v in GATE_CODES else "screen-control"


def default_class(root=None):
    return (policy("dataClassification", {}, root) or {}).get("defaultClass")


def guarded_classes(root=None):
    """Data classes whose screenshots and live DAX run on the made-up model only (core: restricted)."""
    v = (policy("dataClassification", {}, root) or {}).get("screenshotGuard")
    extra = [c for c in v if c != "restricted"] if isinstance(v, list) else []
    return ("restricted", *extra)                # a layer adds classes; it never lifts the core's guard


def restricted_patterns(root=None):
    v = policy("restrictedData", [], root)
    return [str(x) for x in v] if isinstance(v, list) else []


COLUMN_RE = re.compile(r"^\s*(?:column|table|measure)\s+('?)(.+?)\1\s*(?:=.*)?$", re.M)


def restricted_matches(project_root, root=None):
    """Table, column or measure names in the project's models that match the layer's restricted-data list."""
    pats = [p.lower() for p in restricted_patterns(root)]
    if not pats:
        return []
    found = []
    for t in sorted(pathlib.Path(project_root).glob("*.SemanticModel/definition/tables/*.tmdl")):
        try:
            text = t.read_text(encoding="utf-8")
        except OSError:
            continue
        for m in COLUMN_RE.finditer(text):
            name = m.group(2).strip()
            if any(fnmatch.fnmatch(name.lower(), p) for p in pats) and name not in found:
                found.append(name)
    return found


def warning_patterns(root=None):
    """v1.13.2: the layer's warning names (globs such as *Member*, *PMPM*): field names that may hold personal data."""
    v = policy("warningNames", [], root)
    return [str(x) for x in v] if isinstance(v, list) else []


def warning_matches(project_root=None, contract=None, root=None):
    """v1.13.2: field, table and measure names (no values) matching the layer's warning names, from the contract
    (when given) and the project's models."""
    pats = [p.lower() for p in warning_patterns(root)]
    if not pats:
        return []
    names = []
    for t, tv in ((contract or {}).get("tables") or {}).items():
        names += [t] + [f"{t}[{c}]" for c in (tv.get("columns") or {})] + [f"[{m}]" for m in (tv.get("measures") or {})]
    if project_root:
        for f in sorted(pathlib.Path(project_root).glob("*.SemanticModel/definition/tables/*.tmdl")):
            try:
                text = f.read_text(encoding="utf-8")
            except OSError:
                continue
            names += [m.group(2).strip() for m in COLUMN_RE.finditer(text)]
    found = []
    for n in names:
        bare = n.split("[")[-1].rstrip("]") if "[" in n else n
        if any(fnmatch.fnmatch(bare.lower(), p) for p in pats) and n not in found:
            found.append(n)
    return found


def harness_browser(root=None):
    """kit.local.json (this machine) wins, then the layer's policy, then Playwright's own Chromium."""
    loc, src = local_settings(root, with_source=True)
    v = loc["harnessBrowser"] if src["harnessBrowser"] != "default" else policy("harnessBrowser", "chromium", root)
    return v if v in HARNESS_BROWSERS else "chromium"


def org_chart_layout(root=None):
    """The layer's org-chart layout, or None (the visual's own default: flextree)."""
    v = policy("orgChartLayout", None, root)
    return v if v in ORG_LAYOUTS else None


def kit_visual_props(v, src_dir, root=None):
    """Props the layer's policy adds to a kit custom visual: the org-chart layout on a visual that declares
    objects.tree.properties.layout, unless the layout.json visual sets it."""
    lay = org_chart_layout(root)
    if not lay:
        return {}
    if any(str(k).startswith("tree.layout") for k in (v.get("props") or {})):
        return {}
    caps = _read(pathlib.Path(src_dir) / "capabilities.json") or {}
    if "layout" not in ((caps.get("objects") or {}).get("tree") or {}).get("properties", {}):
        return {}
    return {"tree.layout@none": lay}


# ---------------------------------------------------------------- plug-in point: folders
def folder(sub, root=None):
    d = layer_dir(None, root)
    p = d / sub if d else None
    return p if p and p.exists() else None


def preset_file(name, root=None):
    d = folder("themes/presets", root)
    f = d / f"{name}.json" if d else None
    return f if f and f.exists() else None


def presets(root=None):
    d = folder("themes/presets", root)
    return sorted(d.glob("*.json")) if d else []


def template_file(tname, root=None):
    d = folder("templates", root)
    f = d / f"{tname}.json" if d else None
    return f if f and f.exists() else None


def pack_folder(root=None):
    return folder("packs", root)


def wireframe_extras(root=None):
    """{"css": text, "html": text} from layers/<name>/wireframe/extra.css and extra.html (empty without a layer)."""
    d = folder("wireframe", root)
    out = {}
    for k in ("css", "html"):
        f = d / f"extra.{k}" if d else None
        if f and f.exists():
            out[k] = f.read_text(encoding="utf-8")
    return out


def slot(name, root=None):
    """v1.13: a layer's text for a named slot in the core's guides and messages (layers/<name>/docs/slots/<slot>.md:
    setup-screenshots, it-ticket, build-screenshots, screenshot-policy, model-notes ...), or None."""
    d = folder("docs/slots", root)
    f = d / f"{name}.md" if d else None
    return f.read_text(encoding="utf-8").replace("\r\n", "\n").strip() if f and f.exists() else None


def lesson_files(name=None, root=None):
    d = layer_dir(name, root)
    return sorted(p for p in (d / "lessons").glob("*.md") if p.name.lower() != "readme.md") \
        if d and (d / "lessons").is_dir() else []


def test_files(name=None, root=None):
    d = layer_dir(name, root)
    return sorted((d / "tests").glob("test_*.py")) if d and (d / "tests").is_dir() else []


def bring_home(name=None, root=None):
    """Open items (`- [ ]` lines) in layers/<name>/bring-home.md."""
    d = layer_dir(name, root)
    f = d / "bring-home.md" if d else None
    if not f or not f.exists():
        return []
    return [ln.strip()[6:].strip() for ln in f.read_text(encoding="utf-8").splitlines()
            if ln.strip().startswith("- [ ]") and ln.strip()[6:].strip()]


# ---------------------------------------------------------------- check
def check(name=None, root=None):
    """Problems with a layer (an empty list when it is fine)."""
    root = pathlib.Path(root or KIT)
    name = name or active(root)
    if not name:
        return []
    d = layers_dir(root) / name
    if not d.is_dir():
        return [f"layer {name!r}: there is no layers/{name} folder"]
    if not NAME_RE.match(name):
        return [f"layer {name!r}: use lower-case letters, digits and -"]
    try:
        m = manifest(name, root)
    except LayerError as e:
        return [str(e)]
    out = []
    if m.get("name") != name:
        out.append(f"layers/{name}/layer.json: name is {m.get('name')!r}, the folder is {name!r}")
    for k in m.get("projectDefaults") or {}:
        if k not in DEFAULT_KEYS:
            out.append(f"layers/{name}/layer.json projectDefaults.{k}: a layer may default only {', '.join(DEFAULT_KEYS)}")
    pol = m.get("policy") or {}
    for k in pol:
        if k not in POLICY_KEYS:
            out.append(f"layers/{name}/layer.json policy.{k}: not a plug-in point ({', '.join(POLICY_KEYS)})")
    if (pol.get("approvalWindow") or {}).get("code", "screen-control") not in GATE_CODES:
        out.append(f"policy.approvalWindow.code: {' or '.join(GATE_CODES)}")
    for k in ("warningNames", "internalRemotes", "restrictedData"):
        if k in pol and not (isinstance(pol[k], list) and all(isinstance(x, str) and x for x in pol[k])):
            out.append(f"policy.{k}: a list of names or globs")
    if pol.get("harnessBrowser", "chromium") not in HARNESS_BROWSERS:
        out.append(f"policy.harnessBrowser: one of {', '.join(HARNESS_BROWSERS)}")
    if pol.get("orgChartLayout", "flextree") not in ORG_LAYOUTS:
        out.append(f"policy.orgChartLayout: one of {', '.join(ORG_LAYOUTS)}")
    if "houseRules" in pol:
        from . import houserules as HR
        hr = pol["houseRules"] if isinstance(pol["houseRules"], dict) else {"?": None}
        for k, v in hr.items():
            if k not in HR.known() or not isinstance(v, bool):
                out.append(f"policy.houseRules.{k}: true or false for one of {', '.join(HR.known())}")
    dc = pol.get("dataClassification") or {}
    from .dataclass_ import CLASSES
    if dc.get("defaultClass", "internal") not in CLASSES:
        out.append(f"policy.dataClassification.defaultClass: one of {', '.join(CLASSES)}")
    for c in dc.get("screenshotGuard") or []:
        if c not in CLASSES:
            out.append(f"policy.dataClassification.screenshotGuard: {c!r} is not a data class")
    if "restricted" not in (dc.get("screenshotGuard") or ["restricted"]):
        out.append("policy.dataClassification.screenshotGuard must keep restricted (a layer may add classes, not "
                   "lift the core's guard)")
    core_cmds = {p.stem for p in (root / ".claude" / "commands").glob("*.md")}
    for c in sorted((d / "commands").glob("*.md")) if (d / "commands").is_dir() else []:
        if c.stem in core_cmds:
            out.append(f"layers/{name}/commands/{c.name}: the core has /{c.stem}; a layer adds commands under its "
                       f"own names (e.g. {name}-{c.stem}) and extends core ones in its rules/")
    lp = m.get("lessonPrefix")
    if lesson_files(name, root) and not (isinstance(lp, str) and re.fullmatch(r"[A-Z]{1,2}", lp)):
        out.append(f"layers/{name}/layer.json lessonPrefix: one or two capital letters for the layer's lesson IDs")
    return out


# ---------------------------------------------------------------- sync (Claude Code and Copilot)
def _generated(root):
    root = pathlib.Path(root)
    out = []
    for g in GENERATED:
        out += [p for p in root.glob(g) if p.is_file()]
    return out


def _rules_text(name, d, m, root):
    lines = [f"Generated by `pbik layer sync` from layers/{name}/ (the {name} layer); edit the layer, never this file.",
             "", f"# Layer: {name}", "", m.get("description", "").strip(), "",
             "This layer sits on top of the core and never edits a core file (docs/architecture/core-and-layers.md). "
             "Where it adds to a core step, do the core step first, then the layer's addition."]
    for f in sorted((d / "rules").glob("*.md")) if (d / "rules").is_dir() else []:
        lines += ["", f"## {f.stem}", "", f.read_text(encoding="utf-8").replace("\r\n", "\n").strip()]
    ls = lesson_files(name, root)
    if ls:
        lines += ["", "## Layer lessons", "",
                  "Read these after the core lessons (docs/lessons/); a layer lesson adds to a core one, never replaces "
                  "it: " + ", ".join(f"layers/{name}/lessons/{f.name}" for f in ls) + "."]
    cmds = sorted((d / "commands").glob("*.md")) if (d / "commands").is_dir() else []
    if cmds:
        lines += ["", "## Layer commands", "", ", ".join(f"/{c.stem}" for c in cmds)
                  + f" (Copilot: /layer-{cmds[0].stem}, ...)."]
    docs = sorted((d / "docs").rglob("*.md")) if (d / "docs").is_dir() else []
    if docs:
        lines += ["", "## Layer docs", "", ", ".join(str(p.relative_to(root)).replace("\\", "/") for p in docs) + "."]
    return "\n".join(lines).rstrip() + "\n"


_ACTIVE = object()


def sync(root=None, out=print, name=_ACTIVE):
    """Write (or, with no active layer, remove) the generated layer files. Returns the paths written."""
    root = pathlib.Path(root or KIT)
    name = active(root) if name is _ACTIVE else name
    want = {}
    if name:
        probs = check(name, root)
        if probs:
            raise LayerError("; ".join(probs))
        d = layers_dir(root) / name
        m = manifest(name, root)
        want[root / GEN_RULES / f"{name}.md"] = _rules_text(name, d, m, root)
        want[root / GEN_INSTRUCTIONS / "layer.instructions.md"] = (
            '---\napplyTo: "**"\n---\n' + _rules_text(name, d, m, root))
        for c in sorted((d / "commands").glob("*.md")) if (d / "commands").is_dir() else []:
            text = c.read_text(encoding="utf-8").replace("\r\n", "\n")
            want[root / GEN_COMMANDS / c.name] = text
            first = text.strip().splitlines()[0] if text.strip() else c.stem
            desc = re.sub(r"\$ARGUMENTS", "...", first).strip().replace('"', "'")[:160]
            body = text.replace("$ARGUMENTS", f"the text after /layer-{c.stem} in my message")
            want[root / GEN_PROMPTS / f"layer-{c.stem}.prompt.md"] = (
                f'---\nname: layer-{c.stem}\nagent: agent\ndescription: "{desc}"\nargument-hint: "optional notes"\n'
                f'---\n<!-- Generated by pbik layer sync from layers/{name}/commands/{c.name}; edit the source. -->\n\n'
                + body)
    written = []
    for p, t in want.items():
        if not p.exists() or p.read_text(encoding="utf-8").replace("\r\n", "\n") != t:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, encoding="utf-8")
            written.append(p)
    removed = [p for p in _generated(root) if p not in want]
    for p in removed:
        p.unlink()
    for g in (GEN_RULES, GEN_COMMANDS):
        if (root / g).is_dir() and not any((root / g).iterdir()):
            (root / g).rmdir()
    if out:
        if name:
            out(f"layer {name}: {len(want)} generated file(s) in step ({len(written)} written"
                + (f", {len(removed)} removed" if removed else "") + ")")
        else:
            out("no active layer: the core alone" + (f" ({len(removed)} generated file(s) removed)" if removed else ""))
    return written


def sync_needed(root=None):
    """Generated files out of step with the active layer (doctor and the kit test)."""
    root = pathlib.Path(root or KIT)
    tmp = pathlib.Path(os.environ.get("TEMP", "/tmp"))
    import tempfile
    t = pathlib.Path(tempfile.mkdtemp(dir=tmp if tmp.is_dir() else None))
    try:
        for sub in ("layers", ".claude/commands"):
            if (root / sub).is_dir():
                shutil.copytree(root / sub, t / sub, ignore=shutil.ignore_patterns("layer"))
        try:
            sync(t, out=None, name=active(root))
        except LayerError as e:
            return [str(e)]
        a = {p.relative_to(t).as_posix(): p.read_text(encoding="utf-8") for p in _generated(t)}
        b = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n") for p in _generated(root)}
        return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    finally:
        shutil.rmtree(t, ignore_errors=True)


# ---------------------------------------------------------------- use, new, show
def company_layers(root=None):
    """The layers in layers/ other than the example (a company kit has one)."""
    return [n for n in available(root) if n != EXAMPLE]


def layer_warnings(root=None):
    """Plain warnings about which layer is on: the example in a company kit, or a company layer left off."""
    root = pathlib.Path(root or KIT)
    act, comp = active(root), company_layers(root)
    if act == EXAMPLE and comp:
        return [f"warning: the made-up example layer is on in a kit that has a company layer ({', '.join(comp)}): "
                f"switch to it with pbik layer use {comp[0]}, or turn layers off with pbik layer use none"]
    if act and act not in available(root):
        return [f"warning: the active layer {act!r} has no folder in layers/: pbik layer use none, or put it back"]
    if not act and len(comp) == 1:
        return [f"warning: no layer is on, but this kit has the {comp[0]} layer: pbik layer use {comp[0]}"]
    return []


def plain_summary(name, root=None):
    """v1.13.1: what a layer changes, in plain words (for the person; `layer show` keeps the details)."""
    root = pathlib.Path(root or KIT)
    j = _read(layers_dir(root) / name / "layer.json") or {}
    pol = j.get("policy") or {}
    out = []
    aw = pol.get("approvalWindow")
    if (aw.get("code") if isinstance(aw, dict) else aw) == "always":
        out.append("approval windows also ask for a short code")
    dc = pol.get("dataClassification") or {}
    if dc.get("defaultClass"):
        out.append(f"new projects start as {dc['defaultClass']} data")
    if dc.get("screenshotGuard"):
        out.append(" and ".join(dc["screenshotGuard"]) + " data stays on the made-up model for screenshots and checks")
    if pol.get("restrictedData"):
        out.append("columns named like " + ", ".join(pol["restrictedData"][:3]) + " are treated as restricted")
    if (layers_dir(root) / name / "docs" / "slots").is_dir():
        out.append("the guides show the company's own steps")
    return out


def use(name, root=None, out=print, example_on_purpose=False):
    """Make a layer active (kit.local.json). Nothing ever turns a layer on by itself: a new or imported kit runs as
    the core alone. The example layer is refused in a kit that has a company layer, unless asked for on purpose."""
    root = pathlib.Path(root or KIT)
    if name and name.lower() != "none":
        if name not in available(root):
            raise LayerError(f"no layer {name!r} in layers/ ({', '.join(available(root)) or 'none yet'})")
        if name == EXAMPLE and company_layers(root) and not example_on_purpose:
            raise LayerError(f"this kit has a company layer ({', '.join(company_layers(root))}): the made-up example "
                             "layer isn't for it. Use the company layer, or pass --example to try the example on purpose")
        probs = check(name, root)
        if probs:
            raise LayerError("; ".join(probs))
        set_local("layer", name, root)
    else:
        set_local("layer", None, root)
    return sync(root, out=out)


def new(name, root=None, description=""):
    """layers/<name>/ with the plug-in folders and an empty layer.json (no example content)."""
    root = pathlib.Path(root or KIT)
    if not NAME_RE.match(name or "") or name == EXAMPLE:
        raise LayerError("a layer name: lower-case letters, digits and -, 2 to 31 characters, not 'example'")
    d = layers_dir(root) / name
    if d.exists():
        raise LayerError(f"layers/{name} already exists")
    for sub in ("lessons", "rules", "commands", "packs", "docs", "themes/presets", "templates", "wireframe", "tests"):
        (d / sub).mkdir(parents=True)
        (d / sub / ".gitkeep").write_text("", encoding="utf-8")
    _write(d / "layer.json", {"name": name, "description": description or f"The {name} layer.",
                              "lessonPrefix": "", "projectDefaults": {}, "policy": {}})
    ex = layers_dir(root) / EXAMPLE / "bring-home.md"
    head = ex.read_text(encoding="utf-8").split("## Items", 1)[0] if ex.exists() else "# Bring-home list\n\n"
    (d / "bring-home.md").write_text(head.replace("example layer", f"{name} layer") + "## Items\n\n", encoding="utf-8")
    (d / "README.md").write_text(f"# The {name} layer\n\nWhat this layer adds to the core: see layer.json and the "
                                 "folders here (docs/architecture/core-and-layers.md lists every plug-in point).\n",
                                 encoding="utf-8")
    return d


def describe(root=None):
    """Plain lines about the active layer for `pbik layer show`."""
    root = pathlib.Path(root or KIT)
    name = active(root)
    if not name:
        return ["No company layer is active: the kit runs as the core alone. Layers here: "
                + (", ".join(available(root)) or "none")] + layer_warnings(root)
    d = layers_dir(root) / name
    lines = [f"Active layer: {name}" + ("" if d.is_dir() else " (missing: there is no such folder)")]
    lines += layer_warnings(root)
    probs = check(name, root)
    lines += [f"problem: {p}" for p in probs]
    if probs or not d.is_dir():
        return lines
    m = manifest(name, root)
    if m.get("description"):
        lines.append(m["description"])
    dflt = project_defaults(root)
    lines.append("project defaults: " + (", ".join(f"{k} {json.dumps(v)}" for k, v in dflt.items()) or "none"))
    lines.append(f"approval window code: {gate_code_policy(root)}")
    lines.append(f"data class default: {default_class(root) or 'core default (internal)'}; made-up model only for "
                 f"screenshots and DAX: {', '.join(guarded_classes(root))}")
    lines.append("restricted data names: " + (", ".join(restricted_patterns(root)) or "none"))
    lines.append(f"harness browser: {harness_browser(root)}; org chart layout: {org_chart_layout(root) or 'core default (flextree)'}")
    counts = [("lessons", len(lesson_files(name, root))),
              ("rules", len(list((d / "rules").glob("*.md"))) if (d / "rules").is_dir() else 0),
              ("commands", len(list((d / "commands").glob("*.md"))) if (d / "commands").is_dir() else 0),
              ("model packs", len(list((d / "packs").glob("*/pack.json"))) if (d / "packs").is_dir() else 0),
              ("docs", len(list((d / "docs").rglob("*.md"))) if (d / "docs").is_dir() else 0),
              ("theme presets", len(presets(root))),
              ("templates", len(list((d / "templates").glob("*.json"))) if (d / "templates").is_dir() else 0),
              ("wireframe extras", len(wireframe_extras(root))), ("tests", len(test_files(name, root)))]
    lines.append("adds: " + ", ".join(f"{n} {k}" for k, n in counts))
    lines.append(f"bring-home items open: {len(bring_home(name, root))}")
    stale = sync_needed(root)
    lines.append("generated Claude Code / Copilot files: " + ("in step" if not stale else
                 f"{len(stale)} out of step (pbik layer sync)"))
    return lines
