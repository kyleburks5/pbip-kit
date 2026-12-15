"""v1.13.23 (A9): what an earlier build left behind in a report folder.

Every build records what it wrote (design/specs/built-files.json: path -> hash, beside visual-map.json). When a visual, a
page or a bookmark the kit wrote leaves the layout, the next build removes it, as long as the file is still exactly what
the kit wrote. A file changed since (in Desktop, or by hand) may hold someone's work: it stays and is listed. Nothing
the kit didn't write is ever removed.
"""
import hashlib, json, pathlib

from .objects import load

FILE = "built-files.json"


def digest(f):
    try:
        return hashlib.sha1(pathlib.Path(f).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
    except OSError:
        return None


class Record:
    def __init__(self, map_path, rep_path):
        self.file, self.rep = pathlib.Path(map_path).with_name(FILE), pathlib.Path(rep_path)
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.old = d.get("files") or {} if d.get("report") == self.rep.name else {}
        there = {self.key(x): digest(x) for x in (self.rep / "definition").rglob("*.json")}
        self.unsure = {k for k, h in there.items() if self.old.get(k) != h}   # not as the kit left it

    def key(self, f):
        return pathlib.Path(f).relative_to(self.rep).as_posix()

    def mine(self, f):
        """True when the file, or every file in the folder, is exactly what the kit wrote."""
        f = pathlib.Path(f)
        files = [x for x in f.rglob("*") if x.is_file()] if f.is_dir() else [f]
        return bool(files) and all(self.old.get(self.key(x)) == digest(x) for x in files)

    def save(self, written):
        """After a build: the hash of every file that is the kit's alone. One that was changed by someone else before
        the build keeps their change inside (builds edit in place), so it never counts as the kit's again."""
        files = {self.key(f): digest(f) for f in sorted(map(str, written)) if pathlib.Path(f).is_file() and self.key(f) not in self.unsure}
        text = json.dumps({"_note": "Written by pbik build: what it wrote, so a later build can clear its own leftovers. Don't edit.",
                           "report": self.rep.name, "files": files}, indent=1) + "\n"
        if not self.file.exists() or self.file.read_text(encoding="utf-8") != text:
            self.file.write_text(text, encoding="utf-8", newline="\n")


def dangling(rep, id_re):
    """(kit references removed, [lines about the ones left alone]): references to visuals that aren't there any more, in
    the pages' interactions and the bookmarks made in Desktop."""
    removed, said = [], []
    for pf in sorted((rep.defn / "pages").glob("*/page.json")):
        have = {v.name for v in (pf.parent / "visuals").glob("*") if v.is_dir()}
        names = {load(v / "visual.json").get("name") for v in (pf.parent / "visuals").glob("*") if (v / "visual.json").exists()} | have
        d = load(pf)
        its = d.get("visualInteractions") or []
        bad = [i for i in its if i.get("source") not in names or i.get("target") not in names]
        kit = [i for i in bad if all(x in names or id_re.match(str(x)) for x in (i.get("source"), i.get("target")))]
        if kit:
            d["visualInteractions"] = [i for i in its if i not in kit]
            if not d["visualInteractions"]:
                d.pop("visualInteractions")
            rep.write(pf, d)
            removed.append(f"{len(kit)} interaction(s) on page {d.get('displayName')} with visuals that are gone")
        if len(bad) > len(kit):
            said.append(f"page {d.get('displayName')}: {len(bad) - len(kit)} interaction(s) made in Desktop name visuals that are gone: left alone")
    return removed, said


def bookmark_lines(rep, mine):
    """Bookmarks made in Desktop that name visuals that are gone: listed, never changed."""
    names = {v.name for v in (rep.defn / "pages").glob("*/visuals/*")}
    names |= {load(f).get("name") for f in (rep.defn / "pages").glob("*/visuals/*/visual.json")}
    out = []
    for f in sorted((rep.defn / "bookmarks").glob("*.bookmark.json")):
        d = load(f)
        if d.get("name") in mine:
            continue
        gone = [x for x in (d.get("options") or {}).get("targetVisualNames") or [] if x not in names]
        if gone:
            out.append(f"bookmark {d.get('displayName')!r} (made in Desktop) names {len(gone)} visual(s) that are gone: left alone")
    return out
