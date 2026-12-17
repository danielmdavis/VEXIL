"""Vectorize a raster flag with potrace, one layer per colour.

  python3 scripts/trace_flag.py in.png out.svg "#rrggbb,#rrggbb,..." [--scale N] [--grow PX]

Pixels are classified to the nearest listed colour; the first colour fills the whole
flag and the rest are traced and stacked in the order given. Needs `potrace` (brew).
"""
import subprocess, sys, tempfile, re
from pathlib import Path
from PIL import Image, ImageFilter


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def main():
    src, out, colours = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 1
    grow = int(sys.argv[sys.argv.index("--grow") + 1]) if "--grow" in sys.argv else 0
    im = Image.open(src).convert("RGB")
    if scale != 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    w, h = im.size
    pal = [hexrgb(c) for c in colours]
    import numpy as np
    a = np.asarray(im, dtype=np.int32)
    d = np.stack([((a - np.array(c)) ** 2).sum(axis=2) for c in pal])
    idx = Image.fromarray(d.argmin(axis=0).astype(np.uint8))
    idx = idx.filter(ImageFilter.ModeFilter(5))
    layers = [f'<rect width="{w}" height="{h}" fill="{colours[0]}"/>']
    with tempfile.TemporaryDirectory() as tmp:
        for i, c in enumerate(colours[1:], 1):
            mask = idx.point(lambda v, i=i: 0 if v == i else 255)
            if grow and i < len(colours) - 1:  # overlap lower layers so no seams show
                mask = mask.filter(ImageFilter.MinFilter(2 * grow + 1))
            mask = mask.convert("1")
            pbm, svg = Path(tmp, "m.pbm"), Path(tmp, "m.svg")
            mask.save(pbm)
            subprocess.run(["potrace", str(pbm), "-s", "-o", str(svg), "-t", "8", "-a", "1.1",
                            "-O", "0.5", "--flat", "-C", c], check=True)
            body = svg.read_text()
            g = re.search(r"(<g transform.*?</g>)", body, re.S).group(1)
            layers.append(g)
    Path(out).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
                         f'width="{w}" height="{h}">\n' + "\n".join(layers) + "\n</svg>\n")
    print(out, Path(out).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
