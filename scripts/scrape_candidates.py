#!/usr/bin/env python3
"""Scrape CANDIDATE flag sets for review. Not wired into the app (index.html doesn't load these).

Sets, each written to data/candidates/<set>.json and viewable at /review/candidates.html:

- micronations: Wikipedia "List of micronations" (current + former tables, flag column).
- pre20-unrecognized: Wikipedia "List of historical unrecognized states", entries that ended
  before 1900, flag taken ONLY from the article's infobox (no infobox flag -> left out, since
  plenty of these never had one). Plus manual additions (e.g. Republic of Madawaska).
- stateless-peoples: Wikipedia "Stateless nation" list table (flag column).

Entries whose image is already used elsewhere in the app are marked `duplicate`.
Each entry also gets automatic `concerns` (suspicious file names, organisation flags, shared
files, date mismatches, oversized files). Anything with concerns gets a deeper manual check
before it goes into the app; approved entries are curated in scripts/build_curated.py.

Usage:
  python3 scripts/scrape_candidates.py list       # parse sources, write JSON, no downloads
  python3 scripts/scrape_candidates.py download   # also download images (slow: rate-limited)
"""
import json
from urllib.parse import unquote
import re
import sys
from pathlib import Path

from flaglib import (DATA_DIR, ROOT, download_images, file_name_from_href, parse_page)

OUT_DIR = DATA_DIR / "candidates"
FOLDERS = {"micronations": "micronations", "pre20-unrecognized": "historical",
           "stateless-peoples": "stateless-peoples", "sister-republics": "historical"}

# Infobox flags the generic picker misses (file names without "flag").
SISTER_FILES = {
    "Batavian Republic": "Bataafse Republiek nationale vlag.svg",
    "Republic of Liège": "LuikVlag.svg",
    "Roman Republic (1798–1799)": "Flag of the Repubblica Romana (1798).svg",
    "Bolognese Republic": "Repubblica Bolognese 1796.svg",
}

# Entries the source lists miss.
PRE20_MANUAL = [
    {"name": "Republic of Madawaska", "title": "Republic of Madawaska", "date": "1827–1842?",
     "region": "Americas"},
]


def heading(div):
    h = div.find(["h2", "h3"])
    return h.get_text(strip=True) if h else ""


def text(el):
    for sup in el.select("sup"):
        sup.decompose()
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()


def first_file(el):
    a = el.select_one("a[href*='/wiki/File:']") if el else None
    return file_name_from_href(a["href"]) if a else None


def first_article(el):
    for a in el.select("a[href^='/wiki/']"):
        href = a["href"]
        if ":" not in href.split("/wiki/")[1]:
            return href.split("/wiki/")[1].split("#")[0].replace("_", " ")
    return None


def table_rows(table):
    rows = table.select("tr")
    header = [text(c).lower() for c in rows[0].find_all(["th", "td"])]
    for tr in rows[1:]:
        cells = tr.find_all(["th", "td"])
        if len(cells) == len(header):
            yield dict(zip(header, cells))


def micronations():
    soup = parse_page("List of micronations")
    out = []
    for h in soup.select("div.mw-heading2"):
        section = heading(h)
        if section not in ("Current", "Former"):
            continue
        table = h.find_next("table", class_="wikitable")
        for row in table_rows(table):
            name_cell = row.get("name")
            if not name_cell:
                continue
            file = first_file(row.get("flag"))
            out.append({
                "name": text(name_cell), "file": file, "status": section.lower(),
                "date": text(row.get("year founded") or row.get("timespan") or name_cell.parent)[:40]
                if (row.get("year founded") or row.get("timespan")) else "",
                "location": text(row["location"]) if row.get("location") else "",
            })
    return out


def end_year(date):
    years = [int(y) for y in re.findall(r"\b(1\d{3}|[5-9]\d{2})\b", date)]
    return max(years) if years else None


def infobox_only_flag(title):
    soup = parse_page(title)
    box = soup.select_one("table.infobox")
    if not box:
        return None
    for a in box.select("a[href*='/wiki/File:']"):
        f = file_name_from_href(a["href"])
        low = f.lower()
        if ("flag" in low or "bandera" in low or "flagge" in low or "drapeau" in low) \
                and "map" not in low and "locator" not in low:
            return f
    return None


def pre20_unrecognized():
    soup = parse_page("List of historical unrecognized states")
    out, seen = [], set()
    for h in soup.select("div.mw-heading2"):
        region = heading(h)
        if region not in ("Africa", "Americas", "Asia", "Europe", "Oceania"):
            continue
        table = h.find_next("table", class_="wikitable")
        for row in table_rows(table):
            date = text(row["date"]) if row.get("date") else ""
            end = end_year(date)
            if end is None or end >= 1900:
                continue
            title = first_article(row["name"])
            if not title or title in seen:
                continue
            seen.add(title)
            out.append({"name": text(row["name"]), "title": title, "date": date, "region": region,
                        "now": text(row["now part of"]) if row.get("now part of") else ""})
    for m in PRE20_MANUAL:
        if m["title"] not in seen:
            out.append({**m, "manual": True})
    for e in out:
        try:
            e["file"] = infobox_only_flag(e["title"])
        except LookupError:
            e["file"] = None
        print(f"  {'✓' if e['file'] else '·'} {e['name']}", file=sys.stderr)
    return out


def stateless():
    soup = parse_page("Stateless nation")
    table = soup.select_one("table.wikitable")
    out = []
    for row in table_rows(table):
        out.append({
            "name": text(row["people"]), "file": first_file(row.get("flag")),
            "continent": text(row["continent"]) if row.get("continent") else "",
            "states": text(row["states"]) if row.get("states") else "",
        })
    return out


def sister_republics():
    soup = parse_page("Sister republic")
    out = []
    for table in soup.select("table.wikitable"):
        for tr in table.select("tr")[1:]:
            tds = tr.select("td,th")
            if len(tds) < 5:
                continue
            a = tds[1].select_one("a[href^='/wiki/']")
            title = unquote(a["href"][6:]).replace("_", " ") if a else None
            e = {"name": re.sub(r"\s*\[.*?\]", "", text(tds[1])), "title": title,
                 "date": text(tds[2]), "region": text(tds[3]), "fate": text(tds[4])}
            try:
                e["file"] = SISTER_FILES.get(title) or (infobox_only_flag(title) if title else None)
            except LookupError:
                e["file"] = None
            print(f"  {'✓' if e['file'] else '·'} {e['name']}", file=sys.stderr)
            out.append(e)
    return out


def existing_images():
    used = set()
    for js in DATA_DIR.glob("*.js"):
        used.update(re.findall(r'"image": "images/[^/]+/([^"]+)"', js.read_text()))
    return used


# Words in a file name that mean "look harder before trusting this flag".
SUSPECT_WORDS = ["proposed", "proposal", "fictional", "conjectural", "concept", "unofficial",
                 "reconstruction", "fantasy", "hypothetical", "alternate"]
# Words that usually mean an armed group's or party's flag rather than a people's or state's.
ORG_WORDS = ["movement", "front", "army", "party", "union", "organisation", "organization",
             "liberation", "council", "congress", "league", "national guard"]
YEARS = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def years(s):
    return [int(y) for y in YEARS.findall(s or "")]


def concerns(e, set_id, file_users, modern_country_files, modern_country_names=frozenset()):
    """Automatic red flags for one entry (see the VEXIL category workflow). Empty list = none."""
    f = e.get("file")
    if not f:
        return []
    low, out = f.lower(), []
    out += [f"file name says '{w}'" for w in SUSPECT_WORDS if w in low]
    out += [f"looks like an organisation's flag ('{w}')" for w in ORG_WORDS if re.search(rf"\b{w}\b", low)]
    if len(file_users[f]) > 1:
        others = [n for n in file_users[f] if n != e["name"]]
        out.append(f"same file as {', '.join(others)}")
    if f.replace(" ", "_") in modern_country_files or \
            re.sub(r"\.\w+$", "", f).removeprefix("Flag of ").removeprefix("the ") in modern_country_names:
        out.append("file is a present-day country's flag")
    fy, ey = years(f), years(e.get("date"))
    if fy and ey and (max(fy) < min(ey) - 1 or min(fy) > max(ey) + 1):
        out.append(f"file dates {min(fy)}–{max(fy)} don't overlap entry dates {e.get('date')}")
    if not re.search(r"flag|vlag|flagge|bandera|bandiera|drapeau|ensign|banner|standard", low):
        out.append("file name doesn't say flag (could be a map, seal or arms): look at it")
    if not low.endswith(".svg"):
        out.append("not an SVG")
    if (e.get("bytes") or 0) > 1_000_000:
        out.append("over 1 MB")
    return out


def modern_country_images():
    js = (DATA_DIR / "sovereign-states.js").read_text()
    return set(re.findall(r'"image": "images/[^/]+/([^"]+)"', js))


def modern_country_names():
    js = (DATA_DIR / "sovereign-states.js").read_text()
    return set(re.findall(r'"name": "([^"]+)"', js))


def main():
    download = len(sys.argv) > 1 and sys.argv[1] == "download"
    used = existing_images()
    modern = modern_country_images()
    names = modern_country_names()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sets = (("micronations", micronations), ("pre20-unrecognized", pre20_unrecognized),
            ("stateless-peoples", stateless), ("sister-republics", sister_republics))
    only = sys.argv[2:]  # e.g. `download sister-republics` re-scrapes just that set
    for set_id, fn in sets:
        if only and set_id not in only:
            continue
        print(f"{set_id}…", file=sys.stderr)
        entries = fn()
        for e in entries:
            e["duplicate"] = bool(e.get("file")) and e["file"].replace(" ", "_") in used
        with_flag = [e for e in entries if e.get("file") and not e["duplicate"]]
        if download:
            images = download_images([e["file"] for e in with_flag], FOLDERS[set_id])
            for e in entries:
                if e.get("file") in images:
                    e["image"] = images[e["file"]]
                    e["bytes"] = (ROOT / images[e["file"]]).stat().st_size
        file_users = {}
        for e in entries:
            if e.get("file"):
                file_users.setdefault(e["file"], []).append(e["name"])
        for e in entries:
            e["concerns"] = concerns(e, set_id, file_users, modern, names)
        (OUT_DIR / f"{set_id}.json").write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n")
        print(f"  {set_id}: {len(entries)} entries, {len(with_flag)} new with a flag, "
              f"{sum(e['duplicate'] for e in entries)} already in app, "
              f"{sum(not e.get('file') for e in entries)} no flag", file=sys.stderr)


if __name__ == "__main__":
    main()
