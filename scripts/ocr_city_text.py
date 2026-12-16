#!/usr/bin/env python3
"""Rasterize city flags and OCR for city/parent name boxes.

Writes /tmp/city-ocr/inventory.json with hit boxes as width/height fractions.
SVG quiz copies stay vector; these rasters are measurement-only.
"""
from __future__ import annotations

import json
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps
import pytesseract

ROOT = Path(__file__).resolve().parent.parent
OUT = Path("/tmp/city-ocr")
RAW = OUT / "raw"
LIST = Path("/tmp/city-list.json")
WIDTH = 2400  # high-res for sharp letter boxes; not shipped


def norm(s: str) -> str:
    s = s.upper()
    repl = str.maketrans({
        "É": "E", "Á": "A", "Í": "I", "Ó": "O", "Ú": "U", "Ñ": "N",
        "Ä": "A", "Ö": "O", "Ü": "U", "ß": "SS",
        "Č": "C", "Š": "S", "Ž": "Z", "Ć": "C", "Đ": "D",
        "Ł": "L", "Ń": "N", "Ą": "A", "Ę": "E", "Ś": "S", "Ź": "Z", "Ż": "Z",
        "Å": "A", "Ø": "O", "Æ": "AE", "Œ": "OE",
    })
    s = s.translate(repl)
    return re.sub(r"[^A-Z0-9]+", "", s)


def variants(name: str) -> set[str]:
    vs = {name, name.replace("-", " "), name.replace(".", "")}
    low = name.lower()
    if low.startswith("st "):
        vs.update({f"Saint {name[3:]}", f"St. {name[3:]}"})
    if low.startswith("st. "):
        vs.update({f"Saint {name[4:]}", f"St {name[4:]}"})
    return vs


def rasterize(src: Path, dest: Path) -> None:
    if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".svg":
        subprocess.run(
            ["rsvg-convert", "-w", str(WIDTH), str(src), "-o", str(dest)],
            check=True,
        )
    else:
        im = Image.open(src).convert("RGB")
        if im.width < WIDTH:
            h = int(im.height * WIDTH / im.width)
            im = im.resize((WIDTH, h), Image.Resampling.LANCZOS)
        im.save(dest)


def ocr_boxes(im: Image.Image):
    results = []
    g = ImageOps.grayscale(im)
    imgs = [
        im,
        ImageEnhance.Contrast(g).enhance(2.2),
        ImageOps.invert(g),
        ImageEnhance.Contrast(ImageOps.invert(g)).enhance(2.2),
        g.filter(ImageFilter.SHARPEN),
    ]
    for img in imgs:
        for psm in (6, 11, 3):
            data = pytesseract.image_to_data(
                img, config=f"--psm {psm}", output_type=pytesseract.Output.DICT
            )
            for i, t in enumerate(data["text"]):
                t = (t or "").strip()
                if not t:
                    continue
                try:
                    conf = float(data["conf"][i])
                except Exception:
                    conf = -1.0
                if conf < 15 and len(norm(t)) < 5:
                    continue
                results.append(
                    (t, conf, data["left"][i], data["top"][i], data["width"][i], data["height"][i])
                )
    return results


def match_score(ocr_n: str, target: str) -> float:
    if not ocr_n or not target:
        return 0.0
    if ocr_n == target:
        return 1.0
    if target in ocr_n or ocr_n in target:
        return 0.88
    if len(target) >= 5 and len(ocr_n) >= 4:
        return SequenceMatcher(None, ocr_n, target).ratio()
    return 0.0


def overlap(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    return inter / min(aw * ah, bw * bh)


def load_flags():
    if LIST.exists():
        return json.loads(LIST.read_text())
    text = (ROOT / "data/cities.js").read_text()
    flags = []
    for m in re.finditer(
        r'\{\s*"name":\s*"([^"]+)"\s*,\s*"image":\s*"([^"]+)"([^}]*)\}', text
    ):
        name, image, rest = m.group(1), m.group(2), m.group(3)
        state = re.search(r'"state":\s*"([^"]+)"', rest)
        country = re.search(r'"country":\s*"([^"]+)"', rest)
        flags.append({
            "name": name,
            "image": image,
            "file": Path(image).name,
            "state": state.group(1) if state else None,
            "country": country.group(1) if country else None,
        })
    LIST.write_text(json.dumps(flags, indent=2))
    return flags


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    flags = load_flags()
    inventory = []

    for i, flag in enumerate(flags):
        src = ROOT / flag["image"]
        if not src.exists():
            inventory.append({**flag, "status": "missing"})
            print(f"[{i+1}/{len(flags)}] MISSING {flag['file']}", flush=True)
            continue
        dest = RAW / (flag["file"].rsplit(".", 1)[0] + ".png")
        try:
            rasterize(src, dest)
        except Exception as e:
            inventory.append({**flag, "status": f"raster-fail: {e}"})
            print(f"[{i+1}/{len(flags)}] FAIL {flag['file']}: {e}", flush=True)
            continue

        im = Image.open(dest)
        W, H = im.size
        boxes = ocr_boxes(im)
        parent = flag["state"] or flag["country"] or ""
        city_norms = {norm(v) for v in variants(flag["name"])}
        parent_norms = {norm(v) for v in variants(parent)} if parent else set()
        if parent:
            for part in parent.replace("-", " ").split():
                if len(part) >= 4:
                    parent_norms.add(norm(part))

        hits = []
        for t, conf, x, y, w, h in boxes:
            tn = norm(t)
            if len(tn) < 3:
                continue
            best_city = max((match_score(tn, c) for c in city_norms), default=0)
            best_par = max((match_score(tn, p) for p in parent_norms), default=0)
            kind, score = None, 0.0
            if best_city >= 0.72 and best_city >= best_par:
                kind, score = "city", best_city
            elif best_par >= 0.72:
                kind, score = "parent", best_par
            if kind:
                hits.append({
                    "kind": kind,
                    "text": t,
                    "score": round(score, 3),
                    "conf": conf,
                    "box": [round(x / W, 4), round(y / H, 4), round(w / W, 4), round(h / H, 4)],
                })

        hits.sort(key=lambda h: (-h["score"], -h["conf"]))
        kept = []
        for h in hits:
            if any(h["kind"] == k["kind"] and overlap(h["box"], k["box"]) > 0.4 for k in kept):
                continue
            kept.append(h)

        sample = sorted(
            {t for t, *_ in boxes if len(norm(t)) >= 3},
            key=len,
            reverse=True,
        )[:12]
        row = {
            **flag,
            "status": "ok",
            "size": [W, H],
            "hits": kept,
            "has_city": any(h["kind"] == "city" for h in kept),
            "has_parent": any(h["kind"] == "parent" for h in kept),
            "raw_ocr_sample": sample,
        }
        inventory.append(row)
        print(
            f"[{i+1}/{len(flags)}] {flag['file']}: "
            f"city={row['has_city']} parent={row['has_parent']} "
            f"hits={len(kept)} ocr={sample[:5]}",
            flush=True,
        )

    (OUT / "inventory.json").write_text(json.dumps(inventory, indent=2))
    with_text = [x for x in inventory if x.get("has_city") or x.get("has_parent")]
    neither = [
        x for x in inventory
        if x.get("status") == "ok" and not x.get("has_city") and not x.get("has_parent")
    ]
    print("\n=== SUMMARY ===")
    print(f"total {len(inventory)}, with name hits {len(with_text)}, no hits {len(neither)}")
    print("WITH HITS:")
    for x in with_text:
        kinds = ",".join(f"{h['kind']}:{h['text']}" for h in x["hits"])
        print(f"  {x['file']}: {kinds}")
    print("NO HITS:")
    for x in neither:
        print(f"  {x['file']}: ocr={x['raw_ocr_sample']}")


if __name__ == "__main__":
    main()
