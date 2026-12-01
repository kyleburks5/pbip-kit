"""Clean-export check: run it before every push (README "Before you push").

    python tools/export_check.py              tracked files, unpushed commits and their messages, unpushed tags
    python tools/export_check.py --names "A B" extra names to look for (git user.name and the login are always used)
    python tools/export_check.py --root <repo>  the same rules on another repository (the examples), as a public one
    python tools/export_check.py --public      this repository as if it were going public (v1.12.6)
    python tools/export_check.py --hook pre-push --remote-url URL   the push check by destination (v1.13.2)
    python tools/export_check.py --hook <pre-commit|commit-msg|tag|pre-push|release> [--message-file F]
                                               the hard gate (v1.13.1): git's hooks (tools/hooks/git, switched on with
                                               core.hooksPath) and `pbik core release` run it; any finding stops the
                                               commit, tag, push or release with a plain message (exit 1)

Looks for personal paths (C:\\Users\\<name>, /Users/<name>, /home/<name>), user names, email addresses, secrets
(keys, tokens, passwords, connection secrets), report project files (projects/, each its own repository), real
data files (csv, xlsx, xls, pbix, abf, parquet, cache), tool files (node_modules, .pbiviz builds, downloads,
certificates, caches: v1.11) and smoke,
scratch or sample folders. A path or folder that belongs in the kit (a made-up test sample, an address meant to be
public) is listed in tools/export_allow.txt with its reason. Prints a pass/fail table; exit 1 on any finding.

Public checks (--public, and --root, v1.12.6): the private UDF library (design/udf/library/, used with the author's
permission, PRIVATE.md there) never goes public: any file under that folder, any file with the same content as one of
its files, and any of its function names (Park.SVG.*, Park.Icons.*) is a finding no allow-list entry can pass; so is
a company layer (layers/<name>/ other than the example).

Push check by destination (v1.13.2): a push to any remote that isn't listed as internal is checked for company layers
too, whatever the mode: kit.local.json `internalRemotes` (this machine) and each company layer's
layer.json `policy.internalRemotes` (its own company's git hosts) list them, as globs on the remote's URL.

Layer allow-lists (v1.13.2): a company layer may add allow-list entries in layers/<name>/export_allow.txt (same format,
each with its reason) without editing the core's file. They are read with the core's list, shown in every gate output,
and every change to them is listed like a change to tools/export_allow.txt.
"""
import argparse, fnmatch, getpass, os, pathlib, re, subprocess, sys

KIT = pathlib.Path(__file__).resolve().parents[1]
ALLOW = KIT / "tools" / "export_allow.txt"
LAYER_ALLOW = "layers/*/export_allow.txt"                      # v1.13.2: a company layer's own entries
# v1.12.6: the private UDF library, read from this kit before --root points KIT elsewhere
PRIVATE_DIR = "design/udf/library/"
PRIVATE_NAMES = re.compile(r"\bPark\.(?:SVG|Icons)\.[A-Za-z]")
PUBLIC_CHECKS = ["private library", "company layers"]


def _digest(data):
    if b"\0" not in data[:8192]:
        data = data.replace(b"\r\n", b"\n")
    import hashlib
    return hashlib.sha256(data).hexdigest()


def private_fingerprints(kit=KIT):
    d = pathlib.Path(kit) / PRIVATE_DIR
    return {_digest(f.read_bytes()) for f in d.rglob("*") if f.is_file() and f.name != "PRIVATE.md"} if d.is_dir() else set()


PRIVATE_HASHES = private_fingerprints()
DATA_EXT = {".csv", ".xlsx", ".xls", ".pbix", ".abf", ".parquet", ".cache"}
FOLDERS = re.compile(r"(^|/)(pbik-smoke[^/]*|_snapshots|_pbik-built[^/]*|scratch[^/]*|\.pbik|[^/]*sample[^/]*|"
                     r"[^/]*smoke[^/]*)(/|$)", re.I)
PATHS = re.compile(r"(?i)(?:[a-z]:[\\/]+users[\\/]+(?!public\b|default\b|<)[^\\/\s\"'`<>]+|/users/(?!shared\b|<)"
                   r"[^/\s\"'`<>]+/|/home/(?!<)[^/\s\"'`<>]+/)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_OK = re.compile(r"(?i)(noreply@anthropic\.com|@example\.(com|org|net)$|\.invalid$|@users\.noreply\.github\.com$|"
                      r"^git@github\.com$)")
SECRETS = [("AWS key", r"AKIA[0-9A-Z]{16}"), ("GitHub token", r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
           ("API key", r"\bsk-[A-Za-z0-9]{20,}"), ("Slack token", r"xox[baprs]-[A-Za-z0-9-]{10,}"),
           ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
           ("password", r"(?i)\b(password|passwd|pwd)\s*[=:]\s*['\"][^'\"\s]{4,}['\"]"),
           ("connection secret", r"(?i)(AccountKey|SharedAccessKey|client_secret|SharedAccessSignature)\s*=\s*[^;\s\"']{8,}")]
CHECKS = ["personal paths", "user names", "emails", "secrets", "data files", "smoke/sample/scratch folders",
          "report projects", "tool files"]
# v1.11 app visuals: installed tools, npm packages, downloads, visual builds and caches live in the kit tools folder
# outside the repo (pbik tools); only the pins in tools/appvisuals/ (package.json, package-lock.json, lock.json) ship.
TOOL_FILES = re.compile(r"(^|/)(node_modules|\.pbik-tools|ms-playwright|\.tmp|dist|webpack\.statistics[^/]*|"
                        r"\.npm|\.cache|downloads)(/|$)|\.(pbiviz|tgz|pfx|cer)$|(^|/)node-v[0-9.]+-win-x64", re.I)
PROJECTS = re.compile(r"^(projects|Model|Reference)/", re.I)   # project files and drop folders: never in the kit
# v1.12.4: the kit's own Desktop references (made-up data, Desktop-made definitions, THIRD-PARTY.md) at
# reference/desktop-<month>/ are kit files, not a project's Reference drop folder
KIT_REFERENCE = re.compile(r"^reference/desktop-[a-z]{3}-\d{4}/")


def git(*args):
    r = subprocess.run(["git", *args], cwd=KIT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else ""


def layer_allow_files(kit=None):
    """v1.13.2: the company layers' own allow-lists (layers/<name>/export_allow.txt)."""
    return sorted(pathlib.Path(kit or KIT).glob(LAYER_ALLOW))


def allow_list(path=ALLOW, layers=True):
    """[(check or *, glob)] from export_allow.txt (and, for this kit's own list, the company layers' lists):
    `<check> | <glob> | <reason>` per line."""
    out = []
    files = [pathlib.Path(path)]
    if layers and pathlib.Path(path).resolve() == ALLOW.resolve():
        files += layer_allow_files()
    for f in files:
        if not f.exists():
            continue
        for ln in f.read_text(encoding="utf-8").splitlines():
            parts = [x.strip() for x in ln.split("|")]
            if ln.strip() and not ln.lstrip().startswith("#") and len(parts) >= 3 and parts[2]:
                out.append((parts[0], parts[1]))
    return out


def allowed(allow, check, where, text=""):
    return any((c in (check, "*")) and (fnmatch.fnmatch(where, g) or (text and fnmatch.fnmatch(text, g)))
               for c, g in allow)


def name_words(extra=()):
    names = [git("config", "user.name").strip(), getpass.getuser(), os.environ.get("USERNAME", ""), *extra]
    words = set()
    for n in names:
        words |= {w for w in re.split(r"[\s._-]+", n.lower()) if len(w) >= 3}
        if n.strip():
            words.add(n.strip().lower())
    return sorted(words, key=len, reverse=True)


def scan_text(where, text, words, allow, found):
    for m in PATHS.finditer(text):
        if not allowed(allow, "personal paths", where, m.group(0)):
            found["personal paths"].append(f"{where}: {m.group(0)}")
    low = text.lower()
    for w in words:
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low):
            if not allowed(allow, "user names", where, text[m.start():m.end()]):
                found["user names"].append(f"{where}: {text[m.start():m.end()]!r}")
                break
    for m in EMAIL.finditer(text):
        if not EMAIL_OK.search(m.group(0)) and not allowed(allow, "emails", where, m.group(0)):
            found["emails"].append(f"{where}: {m.group(0)}")
    for label, pat in SECRETS:
        for m in re.finditer(pat, text):
            if not allowed(allow, "secrets", where, m.group(0)):
                found["secrets"].append(f"{where}: {label}")


def scan_path(path, allow, found):
    p = path.replace("\\", "/")
    if pathlib.PurePosixPath(p).suffix.lower() in DATA_EXT and not allowed(allow, "data files", p):
        found["data files"].append(p)
    folder = p.rsplit("/", 1)[0] + "/" if "/" in p else ""     # folder names only, not file names (smoke.md)
    if FOLDERS.search(folder) and not allowed(allow, "smoke/sample/scratch folders", p):
        found["smoke/sample/scratch folders"].append(p)
    if TOOL_FILES.search(p) and not allowed(allow, "tool files", p):
        found["tool files"].append(p)
    if PROJECTS.search(p) and not KIT_REFERENCE.match(p):   # no allow-list entry can let a project file through
        found["report projects"].append(p)


def folder_findings(root):
    """One folder = one project (v1.7): projects never live inside the master kit, tracked or not, and its Model and
    Reference drop folders hold nothing but their README."""
    out = []
    root = pathlib.Path(root)
    pj = root / "projects"
    if pj.is_dir() and any(pj.iterdir()):
        out.append("projects/: a projects folder inside the master kit (move each project to a folder of its own)")
    for name in ("Model", "Reference"):
        d = root / name
        extra = ([p.name for p in d.iterdir() if p.name.lower() not in ("readme.txt", ".gitignore")
                  and not KIT_REFERENCE.match(f"reference/{p.name}/")]
                 if d.is_dir() else [])
        if extra:
            out.append(f"{name}/: holds {len(extra)} item(s) in the master kit (drop folders belong to projects)")
    return out


def upstream():
    u = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").strip()
    return u or ("origin/main" if git("rev-parse", "--verify", "-q", "origin/main").strip() else None)


def public_findings(files, root):
    """The private library and company layers in a repository that is (or will be) public."""
    out = {c: [] for c in PUBLIC_CHECKS}
    for f in files:
        p = f.replace("\\", "/")
        if p.startswith(PRIVATE_DIR):
            out["private library"].append(f"{p}: in the private UDF library folder")
            continue
        if p.startswith("layers/") and not p.startswith("layers/example/"):
            out["company layers"].append(f"{p}: a company layer")
        try:
            data = (pathlib.Path(root) / f).read_bytes()
        except OSError:
            continue
        if _digest(data) in PRIVATE_HASHES:
            out["private library"].append(f"{p}: a copy of a private UDF library file")
        elif b"\0" not in data[:4096]:
            m = PRIVATE_NAMES.search(data.decode("utf-8", errors="replace"))
            if m:
                out["private library"].append(f"{p}: names a private UDF library function ({m.group(0)}...)")
    return out


def run(extra_names=(), allow_path=ALLOW, out=print, public=False):
    allow = allow_list(allow_path)
    words = name_words(extra_names)
    found = {c: [] for c in CHECKS + (PUBLIC_CHECKS if public else [])}
    files = [f for f in git("ls-files", "-z").split("\0") if f]
    for f in files:
        scan_path(f, allow, found)
        fp = KIT / f
        try:
            data = fp.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4096]:
            continue                                     # binary
        scan_text(f, data.decode("utf-8", errors="replace"), words, allow, found)
    up = upstream()
    rng = f"{up}..HEAD" if up else "HEAD"
    for sha in git("rev-list", rng).split():
        msg = git("log", "-1", "--format=%B", sha)
        scan_text(f"commit {sha[:7]} message", msg, words, allow, found)
        for f in git("show", "--name-only", "--format=", sha).split("\n"):
            if f.strip():
                scan_path(f.strip(), allow, found)      # files added then removed in a later commit still ship
    remote_tags = set(re.findall(r"refs/tags/([^\s^]+)", git("ls-remote", "--tags", "origin")))
    for t in git("tag").split():
        if t not in remote_tags:
            scan_text(f"tag {t} message", git("tag", "-l", "--format=%(contents)", t), words, allow, found)
    for x in folder_findings(KIT):
        found["report projects"].append(x)
    if public:                                           # no allow-list entry passes these
        for c, v in public_findings(files, KIT).items():
            found[c] += v
    found = {c: list(dict.fromkeys(v)) for c, v in found.items()}
    checks = CHECKS + (PUBLIC_CHECKS if public else [])
    out(f"{'check':30} result  findings")
    for c in checks:
        out(f"{c:30} {'PASS' if not found[c] else 'FAIL':6}  {len(found[c])}")
    for c in checks:
        for x in found[c][:50]:
            out(f"  {c}: {x}")
    total = sum(len(v) for v in found.values())
    out(f"\n{len(files)} tracked file(s), commits {rng}: {'clean' if not total else f'{total} finding(s)'}")
    return found


ACTIONS = {"pre-commit": ("commit", "committed"), "commit-msg": ("commit", "committed"), "tag": ("tag", "tagged"),
           "pre-push": ("push", "pushed"), "release": ("release", "released")}


def stop_message(found, hook):
    """The plain message when the gate stops something (None when there is nothing to stop)."""
    items = [x for c in found for x in found[c]]
    if not items:
        return None
    what, done = ACTIONS.get(hook, ("step", "done"))
    lines = [f"Stopped: the export check found {len(items)} thing(s) that must not leave this laptop, so nothing was "
             f"{done}."]
    lines += [f"  - {x}" for x in items[:10]] + ([f"  - and {len(items) - 10} more"] if len(items) > 10 else [])
    lines += [f"Fix each one (or, for something made up or meant to be public, list it with its reason in "
              f"tools/export_allow.txt), then {what} again. The gate can't be skipped."]
    return "\n".join(lines)


def extra_findings(hook, message_file=None, tag_objects=(), extra_names=(), allow_path=ALLOW):
    """What the hook itself brings: the commit message being written, or the tag being made."""
    allow = allow_list(allow_path)
    words = name_words(extra_names)
    found = {c: [] for c in CHECKS}
    if message_file:
        try:
            msg = pathlib.Path(message_file).read_text(encoding="utf-8", errors="replace")
        except OSError:
            msg = ""
        msg = "\n".join(ln for ln in msg.splitlines() if not ln.startswith("#"))
        scan_text("the commit message", msg, words, allow, found)
    for oid in tag_objects:
        if git("cat-file", "-t", oid).strip() == "tag":
            scan_text("the tag's message", git("cat-file", "-p", oid).split("\n\n", 1)[-1], words, allow, found)
    return found


ALLOW_REL = "tools/export_allow.txt"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"       # git's empty tree: "nothing pushed yet"


def allow_changes(hook):
    """v1.13.1: the allow-list lines this commit, push, tag or release adds or removes: [("added"|"removed", line)].
    A commit: the staged file against the last commit. A push: the commits not yet pushed. A tag or a release: the
    file as it is now against what was last pushed (all of it when nothing was pushed yet)."""
    paths = (ALLOW_REL, LAYER_ALLOW)                     # v1.13.2: the company layers' lists too
    if hook in ("pre-commit", "commit-msg"):
        diff = git("diff", "--cached", "-U0", "--", *paths)
    else:
        base = upstream()
        if hook == "pre-push":
            diff = git("diff", "-U0", f"{base}..HEAD", "--", *paths) if base else \
                git("diff", "-U0", EMPTY_TREE, "HEAD", "--", *paths)
        else:
            diff = git("diff", "-U0", base, "--", *paths) if base else \
                git("diff", "-U0", EMPTY_TREE, "--", *paths)
    out, where = [], ""
    for ln in diff.splitlines():
        if ln.startswith("+++ ") or ln.startswith("--- "):
            p = ln[4:].strip()
            p = p[2:] if p[:2] in ("a/", "b/") else p
            if p != "/dev/null":
                where = f"layer {p.split('/')[1]}: " if p.startswith("layers/") else ""
            continue
        if not ln[:1] in ("+", "-"):
            continue
        body = ln[1:].strip()
        if body and not body.startswith("#"):
            out.append(("added" if ln[0] == "+" else "removed", where + body))
    return out


def allow_lines(hook):
    what = ACTIONS.get(hook, ("step", ""))[0]
    ch = allow_changes(hook)
    used = []
    for f in layer_allow_files():
        n = sum(1 for ln in f.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#") and len(ln.split("|")) >= 3
                and ln.split("|")[2].strip())
        if n:
            used.append(f"{f.parent.name} ({n})")
    tail = [f"Export check: company layers' own allow-list entries in use: {', '.join(used)}."] if used else []
    if not ch:
        return [f"Export check: the allow-list is unchanged in this {what}."] + tail
    return ([f"Export check: this {what} changes the allow-list ({ALLOW_REL}), {len(ch)} line(s)"
             + (" (a company layer's own list included)" if any(x.startswith("layer ") for _, x in ch) else "") + ":"] + [f"  {kind}: {line}" for kind, line in ch] + tail)


def _local():
    import json
    try:
        return json.loads((KIT / "kit.local.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def internal_remotes(layer=None):
    """v1.13.2: URL globs of the remotes listed as internal: kit.local.json `internalRemotes` (this machine), and the
    company layers' layer.json `policy.internalRemotes` (`layer` given: that layer's own only)."""
    import json
    pats = [str(x) for x in (_local().get("internalRemotes") or []) if x]
    for f in sorted((KIT / "layers").glob("*/layer.json")):
        if f.parent.name == "example" or (layer and f.parent.name != layer):
            continue
        try:
            pol = json.loads(f.read_text(encoding="utf-8")).get("policy") or {}
        except (OSError, ValueError):
            continue
        pats += [str(x) for x in (pol.get("internalRemotes") or []) if x]
    return pats


def _norm_url(u):
    return (u or "").strip().rstrip("/").lower()


def remote_is_internal(url, layer=None):
    u = _norm_url(url)
    return bool(u) and any(fnmatch.fnmatch(u, _norm_url(p)) for p in internal_remotes(layer))


def destination_findings(remote_url, files=None):
    """v1.13.2: company layers in a push to a remote not listed as internal (for that layer), in any mode."""
    files = files if files is not None else [f for f in git("ls-files", "-z").split("\0") if f]
    out, seen = [], set()
    for f in files:
        p = f.replace("\\", "/")
        if p.startswith("layers/") and not p.startswith("layers/example/") and p.count("/") >= 2:
            layer = p.split("/")[1]
            if layer not in seen and not remote_is_internal(remote_url, layer):
                seen.add(layer)
                out.append(f"layers/{layer}/: company layer {layer!r} would go to {remote_url or 'a remote'}, which "
                           "isn't listed as internal (kit.local.json internalRemotes, or the layer's "
                           "policy.internalRemotes)")
    return out


def gate(hook, message_file=None, tag_objects=(), extra_names=(), allow_path=ALLOW, remote_url=None):
    """Run the whole check for a hook; returns (exit code, plain message). The message always lists the allow-list
    changes, so they are visible in every commit, push, tag and release; on a finding it also says what stopped.
    v1.13.2: a push also checks its destination (company layers go only to remotes listed as internal)."""
    found = run(extra_names, allow_path=allow_path, out=lambda *a: None)
    more = extra_findings(hook, message_file, tag_objects, extra_names, allow_path)
    for c, v in more.items():
        found.setdefault(c, []).extend(v)
    if hook == "pre-push":
        dest = destination_findings(remote_url)
        if dest:
            found.setdefault("company layers", []).extend(dest)
    msg = stop_message(found, hook)
    info = "\n".join(allow_lines(hook))
    return (1, msg + "\n" + info) if msg else (0, info)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--names", default="", help="extra names (space- or comma-separated) to look for")
    ap.add_argument("--root", help="another repository to check with the same rules (its export_allow.txt at its root "
                                   "or in tools/; v1.12: the examples repository); checked as public")
    ap.add_argument("--public", action="store_true", help="also the public checks: the private UDF library and "
                                                          "company layers never go public")
    ap.add_argument("--hook", choices=sorted(ACTIONS), help="the hard gate for git's hooks and the release")
    ap.add_argument("--message-file", help="commit-msg: the message being written")
    ap.add_argument("--tag-objects", nargs="*", default=[], help="tag: the tag objects being made")
    ap.add_argument("--remote-url", help="pre-push: the URL being pushed to (git passes it to the hook)")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    allow = ALLOW
    if a.root:
        global KIT
        KIT = pathlib.Path(a.root).resolve()
        allow = next((f for f in (KIT / "export_allow.txt", KIT / "tools" / "export_allow.txt") if f.exists()),
                     KIT / "export_allow.txt")
    names = [x for x in re.split(r"[,\s]+", a.names) if x]
    if a.hook:
        code, msg = gate(a.hook, a.message_file, a.tag_objects, names, allow, a.remote_url)
        if msg:
            print(msg, file=sys.stderr)
        return code
    found = run(names, allow_path=allow, public=a.public or bool(a.root))
    if any(found.values()):
        print("\n" + stop_message(found, "push").replace("nothing was pushed", "nothing should be pushed"))
    return 1 if any(found.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
