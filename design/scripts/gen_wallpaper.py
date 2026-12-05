"""Draw the page wallpaper PNG from tokens.json `canvasGradient` (the light glass preset, v1.13.10).

A linear gradient from `from` (top-left) to `to` (bottom-right) at `angle` degrees, the canvas size from tokens.json,
rendered at 1x with headless Edge (svg_to_png.py). Use it as the page background image in layout.json:
    "background": {"color": "background", "image": "design/images/wallpaper.png", "scaling": "fill"}
Usage: python design/scripts/gen_wallpaper.py [--tokens design/tokens.json] [--out design/images/wallpaper.png]
"""
import argparse, json, math, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import svg_to_png  # noqa: E402

ROOT = svg_to_png.ROOT


def svg(tokens):
    g = tokens.get("canvasGradient") or {}
    if not g.get("from") or not g.get("to"):
        raise SystemExit("tokens.json has no canvasGradient (from, to): pick a preset that has one (light-glass)")
    cv = tokens.get("canvas") or {}
    w, h = int(cv.get("width", 1920)), int(cv.get("height", 1080))
    a = math.radians(float(g.get("angle", 135)) - 90)
    x, y = math.cos(a) / 2, math.sin(a) / 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<defs><linearGradient id="g" x1="{0.5 - x:.4f}" y1="{0.5 - y:.4f}" x2="{0.5 + x:.4f}" y2="{0.5 + y:.4f}">'
            f'<stop offset="0" stop-color="{g["from"]}"/><stop offset="1" stop-color="{g["to"]}"/></linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/></svg>')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tokens", default="design/tokens.json")
    ap.add_argument("--out", default="design/images/wallpaper.png")
    a = ap.parse_args(argv)
    tokens = json.loads((ROOT / a.tokens).read_text(encoding="utf-8"))
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    svg_to_png.render(svg(tokens), out, scale=1)
    print(out)


if __name__ == "__main__":
    main()
