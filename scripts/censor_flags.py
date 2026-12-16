#!/usr/bin/env python3
"""Write copies of flags with black bars over the polity's name, for quizzing.

Bars are defined in scripts/censor.json, keyed by image folder, then by image file name:
  ["rect", x, y, w, h]                           axis-aligned box
  ["arc", cx, cy, rx, ry, start, end, thickness] curved bar along an ellipse (seal rings, arches)
x, w, cx, rx and thickness are fractions of the flag's width; y, h, cy and ry of its height.
Arc angles are degrees clockwise from 12 o'clock; a bar runs clockwise from start to end.

Output goes to images/<folder>-censored/; the scrapers point `quizImage` at it via
flaglib.quiz_image, so rerun the scraper for a folder after changing its bars.

Supports SVG (vector overlay) and raster PNG/GIF/JPEG (PIL draw).

Usage: python3 scripts/censor_flags.py
"""
import io
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).resolve().parent / "censor.json"
RASTER_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

# SVG sources whose text rings don't survive stroke overlays well — rasterize then PIL-stamp.
FORCE_RASTER = {
    "cities": {"houston.svg", "dallas.svg"},
}
RASTER_WIDTH = 2400


def view_box(svg):
    root = re.search(r"<svg\b[^>]*>", svg, re.S).group(0)
    vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', root)
    if vb:
        return [float(v) for v in re.split(r"[\s,]+", vb.group(1).strip())]
    num = lambda attr: float(re.match(r"[\d.]+(?:e[+-]?\d+)?", re.search(
        rf'\b{attr}\s*=\s*["\']([^"\']+)["\']', root).group(1)).group(0))
    return [0, 0, num("width"), num("height")]


def shape_svg(shape, vx, vy, vw, vh):
    kind, *v = shape
    if kind == "rect":
        x, y, w, h = v
        return (f'<rect x="{vx + x * vw:.3f}" y="{vy + y * vh:.3f}" '
                f'width="{w * vw:.3f}" height="{h * vh:.3f}" fill="#000"/>')
    if kind == "arc":
        cx, cy, rx, ry, start, end, thickness = v
        cx, cy, rx, ry = vx + cx * vw, vy + cy * vh, rx * vw, ry * vh
        point = lambda deg: (cx + rx * math.sin(math.radians(deg)), cy - ry * math.cos(math.radians(deg)))
        (x1, y1), (x2, y2) = point(start), point(end)
        large = 1 if (end - start) % 360 > 180 else 0
        return (f'<path d="M{x1:.3f},{y1:.3f} A{rx:.3f},{ry:.3f} 0 {large} 1 {x2:.3f},{y2:.3f}" '
                f'fill="none" stroke="#000" stroke-width="{thickness * vw:.3f}"/>')
    raise ValueError(f"unknown shape {kind}")


def censor_svg(src: Path, dest: Path, shapes):
    svg = src.read_text()
    vx, vy, vw, vh = view_box(svg)
    bars = "".join(shape_svg(s, vx, vy, vw, vh) for s in shapes)
    end = svg.rindex("</svg>")
    dest.write_text(f'{svg[:end]}<g id="name-censor">{bars}</g>{svg[end:]}')


def censor_raster(src: Path, dest: Path, shapes):
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGBA")
    W, H = im.size
    draw = ImageDraw.Draw(im)
    for shape in shapes:
        kind, *v = shape
        if kind == "rect":
            x, y, w, h = v
            draw.rectangle(
                [x * W, y * H, (x + w) * W, (y + h) * H],
                fill=(0, 0, 0, 255),
            )
        elif kind == "arc":
            cx, cy, rx, ry, start, end, thickness = v
            cx_px, cy_px = cx * W, cy * H
            rx_px, ry_px = rx * W, ry * H
            span = (end - start) % 360
            # Stamp filled circles along the arc for a clean thick stroke (no PIL line fringing).
            rad_px = max(1.0, thickness * W / 2)
            steps = max(48, int(span * 2))
            for i in range(steps + 1):
                deg = start + span * i / steps
                rad = math.radians(deg)
                x = cx_px + rx_px * math.sin(rad)
                y = cy_px - ry_px * math.cos(rad)
                draw.ellipse(
                    [x - rad_px, y - rad_px, x + rad_px, y + rad_px],
                    fill=(0, 0, 0, 255),
                )
        else:
            raise ValueError(f"unknown shape {kind}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Always write PNG for raster quiz images (GIF sources become PNG).
    out = dest if dest.suffix.lower() == ".png" else dest.with_suffix(".png")
    im.convert("RGB").save(out, format="PNG")
    if out != dest and dest.exists():
        dest.unlink()


def rasterize_svg(source: Path, dest: Path, width=RASTER_WIDTH):
    import subprocess
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["rsvg-convert", "-w", str(width), str(source), "-o", str(dest)],
        check=True,
    )


def main():
    import tempfile

    config = json.loads(CONFIG.read_text())
    for folder, flags in config.items():
        src, out = ROOT / "images" / folder, ROOT / "images" / f"{folder}-censored"
        out.mkdir(exist_ok=True)
        force = FORCE_RASTER.get(folder, set())
        keep = set()
        for name in flags:
            if name in force or name.lower().endswith(tuple(RASTER_EXTS)):
                keep.add(Path(name).with_suffix(".png").name)
            else:
                keep.add(name)
        for old in out.iterdir():
            if old.is_file() and old.name not in keep:
                old.unlink()
        for name, shapes in flags.items():
            source = src / name
            if not source.exists():
                print(f"  miss {folder}/{name}", flush=True)
                continue
            dest = out / name
            if name in force:
                dest = dest.with_suffix(".png")
                with tempfile.TemporaryDirectory() as td:
                    tmp = Path(td) / "flag.png"
                    rasterize_svg(source, tmp)
                    censor_raster(tmp, dest, shapes)
            elif source.suffix.lower() in RASTER_EXTS or name.lower().endswith(tuple(RASTER_EXTS)):
                # Normalize raster quiz copies to .png
                if dest.suffix.lower() != ".png":
                    dest = dest.with_suffix(".png")
                censor_raster(source, dest, shapes)
            else:
                censor_svg(source, dest, shapes)
        print(f"{folder}: censored {len(flags)} flags")


if __name__ == "__main__":
    main()
