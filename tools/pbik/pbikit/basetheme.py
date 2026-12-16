"""The base theme follows the target Desktop (v1.12.2).

A report got a base theme from a newer Desktop release than the one it targeted, and every card drew blank in the
older Desktop (the work kit's v1.18 Desktop checks). pbik already capped `$schema` versions to the target, but not the
base theme name. Now:

- tools/pbik/desktop-observed.json lists what each Desktop release wrote, read from a report that Desktop made and
  saved (never from memory): its base theme, `reportVersionAtImport` and the `$schema` versions it used. The base
  theme files themselves are in tools/pbik/skeleton/.
  `pbik desktop observe <Report> --desktop <version>` records a new release from such a report.
- A new report gets the base theme of the newest recorded release at or below the target; an existing report whose
  base theme is newer than the target gets the target's one at `pbik build` (report.json and the theme file; Desktop
  owns them, so pbik changes nothing else in them).
- `pbik validate` errors and `tools/doctor.ps1` fails when a report's base theme is newer than the target.

A base theme is "newer" when the first recorded release that wrote it is newer than the target, or, for a name no
release in the record wrote, when the month in its name (Fluent2-CY26SU11: calendar year 2026, update 11) is after the
target's release month.
"""
import json, os, pathlib, re, shutil

from .objects import load, save
from . import versions as V

HERE = pathlib.Path(__file__).resolve().parent
OBSERVED = HERE.parent / "desktop-observed.json"
SKELETON = HERE.parent / "skeleton"
NAME_RE = re.compile(r"CY(\d{2})SU(\d{2})", re.I)
FIRST_SAVE = ("linguisticSchemaSyncVersion",)     # v1.13.23: report.json properties a new report needs to open "saved"
KINDS = ("report", "page", "pagesMetadata", "visualContainer", "bookmark", "bookmarksMetadata", "reportExtension",
         "versionMetadata")


class BaseThemeError(Exception):
    pass


def observed_path():
    """tools/pbik/desktop-observed.json, or PBIK_DESKTOP_OBSERVED (tests: a made-up record of older releases)."""
    return pathlib.Path(os.environ.get("PBIK_DESKTOP_OBSERVED") or OBSERVED)


def load_observed(path=None):
    p = pathlib.Path(path) if path else observed_path()
    return load(p) if p.exists() else {"releases": []}


def releases(observed=None):
    """Recorded releases, oldest first."""
    obs = observed if observed is not None else load_observed()
    return sorted(obs.get("releases", []), key=lambda r: V.vtuple(r["desktop"]))


def name_month(name):
    """'Fluent2-CY26SU11' -> '2026-11'; None when the name has no CYyySUmm part."""
    m = NAME_RE.search(name or "")
    return f"20{m.group(1)}-{m.group(2)}" if m else None


def _minor(v):
    return V.vtuple(v)[:2]


def target_release(target, observed=None):
    """The recorded release a target Desktop gets its base theme from: the newest at or below the target's minor
    version ("latest": the newest recorded). Raises BaseThemeError when none is recorded at or below it."""
    rel = releases(observed)
    if not rel:
        raise BaseThemeError("no Desktop release recorded in tools/pbik/desktop-observed.json")
    want = str(getattr(target, "desktop", target) or "latest")
    if want.lower() == "latest":
        return rel[-1]
    at = [r for r in rel if _minor(r["desktop"]) <= _minor(want)]
    if not at:
        raise BaseThemeError(
            f"no base theme recorded for Desktop {want} or older (recorded: {', '.join(r['desktop'] for r in rel)}). "
            "In that Desktop, save an empty report as a PBIP, then run "
            f"`pbik desktop observe <that report>.Report --desktop {want}` (never a theme from memory)")
    return at[-1]


def target_month(target, observed=None):
    """The target's release month: the schema-support release month, else the recorded release's month."""
    if getattr(target, "month", None):
        return target.month
    try:
        return target_release(target, observed).get("released")
    except BaseThemeError:
        return None


def issue(name, target, observed=None):
    """A message when base theme `name` is newer than the target Desktop, else None."""
    want = str(getattr(target, "desktop", target) or "latest")
    if want.lower() == "latest" or not name:
        return None
    rel = releases(observed)
    first = next((r for r in rel if r.get("baseTheme") == name), None)
    if first:
        if _minor(first["desktop"]) > _minor(want):
            return (f"base theme {name} comes from Desktop {first['desktop']}, a later release than target Desktop "
                    f"{want}: cards can draw blank there")
        return None
    nm, tm = name_month(name), target_month(target, observed)
    if nm and tm and nm > tm:
        return (f"base theme {name} ({nm}) is from after target Desktop {want} ({tm}): cards can draw blank there")
    return None


def theme_file(name):
    """The base theme file: beside a PBIK_DESKTOP_OBSERVED record first (tests), else tools/pbik/skeleton/."""
    env = os.environ.get("PBIK_DESKTOP_OBSERVED")
    if env and (pathlib.Path(env).parent / f"{name}.json").exists():
        return pathlib.Path(env).parent / f"{name}.json"
    return SKELETON / f"{name}.json"


def content_sha256(path):
    """A checksum of a theme file's JSON content, whatever its line ends and indentation (Desktop re-indents a base
    theme when it saves a report; git may change line ends)."""
    import hashlib
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def file_facts(path):
    """v1.13.2: {name, size, sha256, contentSha256} of a theme file as Desktop ships or saves it."""
    import hashlib
    p = pathlib.Path(path)
    raw = p.read_bytes()
    return {"name": p.name, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "contentSha256": content_sha256(p)}


def check_theme_file(entry, src):
    """The kit's copy of a recorded base theme must be the file Desktop wrote (its content checksum), else stop."""
    want = (entry.get("themeFile") or {}).get("contentSha256")
    if want and content_sha256(src) != want:
        raise BaseThemeError(f"{pathlib.Path(src).name} isn't the file Desktop {entry['desktop']} wrote (its content "
                             "checksum differs): restore it with 'update framework', or record it again with "
                             "`pbik desktop observe`")


# ---------------------------------------------------------------- reports
def report_theme(defn):
    """(name, report.json dict) of a report's base theme."""
    rj = pathlib.Path(defn) / "report.json"
    d = load(rj) if rj.exists() else {}
    return ((d.get("themeCollection") or {}).get("baseTheme") or {}).get("name"), d


def apply(folder, entry, quiet=False):
    """Give the report at `folder` (a .Report path) the base theme of recorded release `entry`: report.json's
    themeCollection.baseTheme and its SharedResources item, and the theme file. Returns True if anything changed."""
    folder = pathlib.Path(folder)
    defn = folder / "definition"
    old, d = report_theme(defn)
    new = entry["baseTheme"]
    src = theme_file(new)
    if not src.exists():
        raise BaseThemeError(f"{src.name} is missing from tools/pbik/skeleton (record it with `pbik desktop observe`)")
    check_theme_file(entry, src)
    if old == new:
        ct = (d.get("themeCollection") or {}).get("customTheme")
        if isinstance(ct, dict) and ct.get("name") and \
                ct.get("reportVersionAtImport") != entry["reportVersionAtImport"]:
            ct["reportVersionAtImport"] = dict(entry["reportVersionAtImport"])   # v1.13.2: an older stamp to match
            save(defn / "report.json", d)
            if not quiet:
                print(f"custom theme stamp set to Desktop {entry['desktop']}'s (as the base theme)")
            return True
        return False
    tc = d.setdefault("themeCollection", {})
    bt = tc.setdefault("baseTheme", {"type": "SharedResources"})
    bt["name"] = new
    bt["reportVersionAtImport"] = dict(entry["reportVersionAtImport"])
    bt.setdefault("type", "SharedResources")
    ct = tc.get("customTheme")                     # v1.13.2: the custom theme's stamp follows the base theme's
    if isinstance(ct, dict) and ct.get("name"):
        ct["reportVersionAtImport"] = dict(entry["reportVersionAtImport"])
    for pk in d.get("resourcePackages", []):
        if pk.get("type") == "SharedResources":
            for it in pk.get("items", []):
                if it.get("type") == "BaseTheme":
                    it["name"], it["path"] = new, f"BaseThemes/{new}.json"
    save(defn / "report.json", d)
    themes = folder / "StaticResources" / "SharedResources" / "BaseThemes"
    themes.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, themes / f"{new}.json")
    if old and old != new and (themes / f"{old}.json").exists():
        (themes / f"{old}.json").unlink()
    if not quiet:
        print(f"base theme {old} -> {new} (target Desktop {entry['desktop']} or newer; Desktop {entry['desktop']} "
              "wrote it)")
    return True


def check_reports(root, target, observed=None):
    """[(report, message)] for every .Report under root (not the kit's own folders) whose base theme is too new."""
    out = []
    root = pathlib.Path(root)
    skip = {"tools", "examples", "node_modules", ".git", "_snapshots"}
    for defn in root.rglob("definition"):
        rel = defn.relative_to(root).parts
        if not defn.parent.name.endswith(".Report") or (rel and rel[0] in skip):
            continue
        name, _ = report_theme(defn)
        msg = issue(name, target, observed)
        if msg:
            out.append((defn.parent, msg))
    return out


# ---------------------------------------------------------------- recording a release
def observe(report, desktop, released=None, path=None, note=None):
    """Record what Desktop `desktop` wrote, from a report that Desktop made and saved: base theme, reportVersionAtImport
    and the newest $schema version per kind. Copies the base theme file into tools/pbik/skeleton. Returns the entry."""
    folder = pathlib.Path(report)
    if folder.suffix.lower() == ".pbip":
        folder = folder.with_suffix(".Report")
    defn = folder / "definition"
    if not (defn / "report.json").exists():
        raise BaseThemeError(f"{folder}: not a PBIR report folder (no definition/report.json)")
    v = V.desktop_version(desktop)
    if not v:
        raise BaseThemeError(f"{desktop!r} isn't a Desktop version (Help > About: 2.160.1151.0)")
    name, d = report_theme(defn)
    bt = (d.get("themeCollection") or {}).get("baseTheme") or {}
    if not name:
        raise BaseThemeError(f"{folder.name}: report.json has no base theme")
    src = folder / "StaticResources" / "SharedResources" / "BaseThemes" / f"{name}.json"
    if not src.exists():
        raise BaseThemeError(f"{src} is missing: save the report in Desktop first")
    schemas = {}
    for f in sorted(defn.rglob("*.json")):
        try:
            m = V.SCHEMA_RE.search(load(f).get("$schema") or "")
        except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
            continue
        if m and m.group(1) in KINDS:
            k, ver = m.group(1), m.group(2)
            if k not in schemas or V.vtuple(ver) > V.vtuple(schemas[k]):
                schemas[k] = ver
    entry = {"desktop": v, "released": released or name_month(name), "baseTheme": name,
             "reportVersionAtImport": dict(bt.get("reportVersionAtImport") or {}), "schemas": schemas,
             "themeFile": file_facts(src),
             "source": note or f"{folder.name}, made and saved in Desktop {v}"}
    extra = {k: d[k] for k in FIRST_SAVE if k in d}
    if extra:
        entry["reportProperties"] = extra
    obs = load_observed(path)
    obs.setdefault("_note", "What each Power BI Desktop release wrote, read from a report that Desktop made and saved "
                            "(`pbik desktop observe`; pbikit/basetheme.py). Never edited from memory.")
    obs["releases"] = [r for r in obs.get("releases", []) if r["desktop"] != v] + [entry]
    obs["releases"].sort(key=lambda r: V.vtuple(r["desktop"]))
    save(pathlib.Path(path) if path else observed_path(), obs)
    dst = theme_file(name)
    if not dst.exists():
        shutil.copyfile(src, dst)
    return entry
