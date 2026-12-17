"""Flag candidate images that look identical to a flag already in the app.

  python3 scripts/find_lookalikes.py data/candidates/post-wwi.json [...]

Renders every image small (SVG via rsvg-convert) and compares mean colour difference
after stretching to the same size, so aspect-ratio differences don't hide a copy.
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SIZE = (48, 32)


def thumb(path, cache={}):
    if path in cache:
        return cache[path]
    p = ROOT / path
    try:
        if p.suffix == ".svg":
            with tempfile.NamedTemporaryFile(suffix=".png") as t:
                subprocess.run(["rsvg-convert", "-w", "96", str(p), "-o", t.name], check=True,
                               capture_output=True, timeout=30)
                im = Image.open(t.name).convert("RGBA")
                im.load()
        else:
            im = Image.open(p).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im).convert("RGB").resize(SIZE, Image.BILINEAR)
        cache[path] = list(im.getdata())
    except Exception:
        cache[path] = None
    return cache[path]


def diff(a, b):
    return sum(abs(x - y) for pa, pb in zip(a, b) for x, y in zip(pa, pb)) / (len(a) * 3)


def app_images():
    out = {}
    for js in (ROOT / "data").glob("*.js"):
        s = js.read_text()
        for m in re.finditer(r'"name": "([^"]+)",(?:(?!"name").)*?"image": "([^"]+)"', s, re.S):
            out.setdefault(m.group(2), m.group(1))
    return out


def main():
    app = app_images()
    app_thumbs = {p: t for p in app if (t := thumb(p))}
    for f in sys.argv[1:]:
        for e in json.loads(Path(f).read_text()):
            if not e.get("image"):
                continue
            t = thumb(e["image"])
            if not t:
                continue
            best = min(((diff(t, at), p) for p, at in app_thumbs.items() if p != e["image"]), default=None)
            if best and best[0] < 12:
                print(f"{e['name']:<45} ~ {app[best[1]]}  (diff {best[0]:.1f})")


if __name__ == "__main__":
    main()
