"""References always work (v1.13.2): protect by cleaning, never by refusing.

    pbik references [--root .]     clean the Reference folder into .pbik/references/ and say what was done

A person must never be blocked for giving the kit a normal design input. Everything in the Reference folder is read
by this module (never by the agent directly) and written, cleaned, to .pbik/references/ (git-ignored), which is what
the agent reads:

- HTML wireframes and mockups: design only (layout, sizes, colours, fonts, labels, row and column order). Every data
  value is replaced with a placeholder before the agent sees it: digits become 0 (so widths stay), table body cells
  become placeholders of the same length, scripts (where mockups keep their data) are dropped, and anything that
  looks personal is blanked.
- Screenshots and images: copied as layout references.
- BRDs and notes (.md, .txt, .docx, .rtf): read as text; anything that looks personal (ID or SSN patterns, emails,
  phone numbers, hard-lock field names with a value) is blanked, with a one-line note of what was replaced.
- Earlier reports (.Report folders): their definition (pages, visuals, fields, measures in reportExtensions.json) is
  copied; data, cache and Desktop settings folders are skipped automatically (.pbi, cache files, localSettings). A
  .SemanticModel beside it keeps its TMDL (tables, columns, measures) without typed-in rows or data caches.
- Real data files (CSV, Excel, PBIX, data caches, record lists): set aside, never read, left where they are, with a
  plain message and the next step; the rest of the request carries on.

The person's files are never moved, changed or deleted (rule 32): only read, and copied cleaned.
"""
import html as H, json, pathlib, re, shutil, zipfile

from . import personal as P

OUT = pathlib.Path(".pbik") / "references"
HTML = {".html", ".htm"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
TEXT = {".md", ".txt", ".rtf"}
DOCX = {".docx"}
DATA = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".parquet", ".pbix", ".pbit", ".abf", ".cache", ".db", ".sqlite",
        ".accdb", ".mdb", ".bak"}
SKIP_DIRS = {".pbi", "cache", "data", "localsettings", ".tmp", "node_modules"}
SKIP_FILES = {"localsettings.json", "cache.abf", "unappliedchanges.json", "editorsettings.json", "desktop.ini",
              "thumbs.db", ".gitignore", ".gitkeep"}
NUM = re.compile(r"(?<![A-Za-z#])[-+]?\d[\d,.]*")
DATA_NEXT = ("I set it aside and never read it: it can hold real data. For the model, use the model pack or the "
             "model's definition in the Model folder instead; nothing else needs to change.")


def _zero(m):
    return re.sub(r"\d", "0", m.group(0))


def _shape(text):
    """A placeholder of the same shape: letters -> 'x'/'X', digits -> 0 (widths and row lengths survive)."""
    return re.sub(r"[A-Z]", "X", re.sub(r"[a-z]", "x", re.sub(r"\d", "0", text)))


def clean_html(text, extra_names=()):
    """(clean html, {kind: count}): the design without data values."""
    counts = {}

    def bump(k, n=1):
        counts[k] = counts.get(k, 0) + n
    t, scripts = re.subn(r"(?is)<script\b[^>]*>.*?</script>", "<!-- script removed: design only -->", text)
    if scripts:
        bump("script (where mockups keep their data)", scripts)

    def body(m):
        open_, inner, close = m.group(1), m.group(2), m.group(3)
        plain = re.sub(r"<[^>]+>", "", inner)
        if not plain.strip():
            return m.group(0)
        bump("table cell value")
        return open_ + re.sub(r">([^<]+)<", lambda x: ">" + _shape(x.group(1)) + "<", ">" + inner + "<")[1:-1] + close
    t = re.sub(r"(?is)(<td\b[^>]*>)(.*?)(</td>)", body, t)
    t, pc = P.blank(t)
    for k, n in pc.items():
        bump(k, n)

    def text_node(m):                       # numbers in visible text only, never in tags, styles or attributes
        s = m.group(1)
        new, n = NUM.subn(_zero, s)
        if n and new != s:
            bump("number", n)
        return ">" + new + "<"
    parts = re.split(r"(?is)(<style\b[^>]*>.*?</style>)", t)
    t = "".join(p if p.lower().startswith("<style") else re.sub(r">([^<]+)<", text_node, p) for p in parts)
    return t, counts


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    return H.unescape(re.sub(r"<[^>]+>", "", xml))


def _report_file_ok(rel):
    parts = [p.lower() for p in rel.parts]
    if any(p in SKIP_DIRS for p in parts[:-1]) or parts[-1] in SKIP_FILES:
        return False
    return rel.suffix.lower() in (".json", ".tmdl", ".pbir", ".pbism", ".platform", ".md", ".txt") or \
        rel.suffix.lower() in IMAGES


def clean_tmdl(text):
    """A model definition without typed-in rows (Enter data partitions keep their shape, not their values)."""
    out, n = [], 0
    for ln in text.splitlines():
        if "Binary.FromText(" in ln or "Json.Document(Binary.Decompress" in ln:
            out.append(re.sub(r'Binary\.FromText\("[^"]*"', 'Binary.FromText("[removed: typed-in rows]"', ln))
            n += 1
        else:
            out.append(ln)
    return "\n".join(out) + "\n", n


def _copy_folder(src, dst, counts, skipped):
    for f in sorted(src.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        if not _report_file_ok(rel):
            if any(p.lower() in SKIP_DIRS for p in rel.parts[:-1]) or rel.name.lower() in SKIP_FILES:
                skipped.add(f"{src.name}/{rel.parts[0] if len(rel.parts) > 1 else rel.name}")
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if rel.suffix.lower() == ".tmdl":
            text, n = clean_tmdl(f.read_text(encoding="utf-8", errors="replace"))
            if n:
                counts["typed-in rows"] = counts.get("typed-in rows", 0) + n
            out.write_text(text, encoding="utf-8")
        elif rel.suffix.lower() in IMAGES:
            shutil.copy2(f, out)
        else:
            text, pc = P.blank(f.read_text(encoding="utf-8", errors="replace"))
            for k, v in pc.items():
                counts[k] = counts.get(k, 0) + v
            out.write_text(text, encoding="utf-8")


def looks_like_records(path):
    """A JSON or XML file that is a list of records (data), not a design file."""
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")[:200_000]
    except OSError:
        return False
    try:
        doc = json.loads(text)
    except ValueError:
        return text.lower().count("<row") >= 15 or text.lower().count("<record") >= 15
    rows = doc if isinstance(doc, list) else next((v for v in doc.values() if isinstance(v, list)), []) \
        if isinstance(doc, dict) else []
    return len(rows) >= 15 and all(isinstance(r, dict) for r in rows[:15])


def prepare(root="."):
    """Clean every reference into .pbik/references/. Returns {"used": [(kind, name)], "set_aside": [names],
    "replaced": {kind: n}, "skipped": [names], "lines": [plain lines]}. Never raises for a reference."""
    from . import drops
    root = pathlib.Path(root).resolve()
    ref = drops.reference_dir(root)
    out = root / OUT
    if out.exists():
        shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    (root / ".pbik" / ".gitignore").parent.mkdir(parents=True, exist_ok=True)
    if not (root / ".pbik" / ".gitignore").exists():
        (root / ".pbik" / ".gitignore").write_text("*\n", encoding="utf-8")
    used, aside, skipped, counts = [], [], set(), {}

    def add_counts(c):
        for k, v in c.items():
            counts[k] = counts.get(k, 0) + v
    folders = []
    for p in sorted(ref.rglob("*")) if ref.is_dir() else []:
        rel = p.relative_to(ref)
        if any(rel.parts[:len(f.parts)] == f.parts for f in folders):
            continue                                        # inside a report or model folder copied whole
        if drops.LIVE_PICK in rel.parts:
            continue
        name = rel.as_posix()
        if p.is_dir() and p.suffix.lower() in (".report", ".semanticmodel", ".dataset"):
            folders.append(rel)
            _copy_folder(p, out / rel, counts, skipped)
            used.append(("earlier report" if p.suffix.lower() == ".report" else "model definition", name))
            continue
        if p.is_dir() and p.name.lower() in SKIP_DIRS:
            folders.append(rel)
            skipped.add(name)
            continue
        if not p.is_file() or p.name.lower() in SKIP_FILES or p.name.lower() == "readme.txt":
            continue
        ext = p.suffix.lower()
        try:
            if ext in DATA or (ext in (".json", ".xml") and looks_like_records(p)):
                aside.append(name)
            elif ext in HTML:
                text, c = clean_html(p.read_text(encoding="utf-8", errors="replace"))
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                (out / rel).write_text(text, encoding="utf-8")
                add_counts(c)
                used.append(("wireframe", name))
            elif ext in IMAGES:
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, out / rel)
                used.append(("picture", name))
            elif ext in TEXT or ext in DOCX or ext in (".json", ".xml"):
                text = docx_text(p) if ext in DOCX else p.read_text(encoding="utf-8", errors="replace")
                text, c = P.blank(text)
                dst = (out / rel).with_suffix(".txt") if ext in DOCX else out / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(text, encoding="utf-8")
                add_counts(c)
                used.append(("requirements" if ext not in (".json", ".xml") else "design file", name))
            else:
                aside.append(name)                          # an unknown kind: never read
        except (OSError, zipfile.BadZipFile, KeyError, UnicodeError):
            aside.append(name)
    lines = []
    if used:
        lines.append(f"Read {len(used)} reference(s) as design only: " +
                     "; ".join(f"{n} ({k})" for k, n in used) + ".")
    note = P.note({k: v for k, v in counts.items() if k not in ("number", "table cell value", "typed-in rows",
                                                                 "script (where mockups keep their data)")})
    shown = {k: v for k, v in counts.items() if k in ("number", "table cell value", "typed-in rows",
                                                       "script (where mockups keep their data)")}
    if shown:
        lines.append("Data values became placeholders before I looked: " +
                     ", ".join(f"{v} {k}{'s' if v > 1 and not k.endswith(')') else ''}" for k, v in shown.items()) + ".")
    if note:
        lines.append(note)
    if skipped:
        lines.append(f"Skipped {len(skipped)} data or settings folder(s) inside earlier reports (never read).")
    for n in aside:
        lines.append(f"{n}: {DATA_NEXT}")
    manifest = {"used": used, "setAside": aside, "replaced": counts, "skipped": sorted(skipped)}
    (out / "_references.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return {"used": used, "set_aside": aside, "replaced": counts, "skipped": sorted(skipped), "lines": lines,
            "folder": out}
