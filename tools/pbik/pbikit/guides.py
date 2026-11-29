"""The guides with the company's own parts filled in (v1.13, docs/guides/).

    pbik guide setup | build      write the guide, with the active layer's slots filled, to <reports folder>/Guides/

The core guides (docs/guides/setup-guide.md, build-guide.md) are general. Where a company adds its own screenshots,
ticket text, model notes or screenshot policy, the guide has a slot: `<!-- slot: <name> -->`. The active layer fills
it from layers/<name>/docs/slots/<slot>.md (pictures it names, relative to its docs folder, are copied beside the
guide); without a layer, or a slot the layer doesn't fill, the marker is simply left out.
"""
import pathlib, re, shutil

from . import layers as LY

KIT = pathlib.Path(__file__).resolve().parents[3]
GUIDES = {"setup": "setup-guide.md", "build": "build-guide.md"}
SLOT = re.compile(r"^<!-- slot: ([a-z0-9-]+) -->\s*$", re.M)
IMG = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def render(name, root=KIT):
    """(text, [picture files the text names])."""
    src = pathlib.Path(root) / "docs" / "guides" / GUIDES[name]
    text = src.read_text(encoding="utf-8")
    pics = []
    d = LY.folder("docs", root)

    def fill(m):
        body = LY.slot(m.group(1), root)
        if not body:
            return ""
        for ref in IMG.findall(body):
            f = (d / "slots" / ref).resolve() if d else None
            if f and f.exists():
                pics.append(f)
        return body.replace("../screenshots/", "images/") + "\n"
    out = SLOT.sub(fill, text)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out, pics


def write(name, root=KIT, dest=None):
    from . import setup as SU
    base = dest or ((SU.reports_folder(root) / "Guides") if SU.reports_folder(root) else pathlib.Path(root) / ".pbik" / "guides")
    base.mkdir(parents=True, exist_ok=True)
    text, pics = render(name, root)
    for p in pics:
        (base / "images").mkdir(exist_ok=True)
        shutil.copy2(p, base / "images" / p.name)
    f = base / GUIDES[name]
    f.write_text(text, encoding="utf-8")
    return f
