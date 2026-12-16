#!/usr/bin/env python3
"""Scrape Wikipedia's list of national flags of sovereign states into data/sovereign-states.js.

Only UN members and observers are written here; the page's de facto states table is used by
scrape_miscellanea.py. States listed on more than one continent are resolved by PRIMARY_CONTINENT.
Each state's "Flag of X" article supplies its variants (state, civil, war flags); see flag_variants.

Usage: python3 scripts/scrape_sovereign_states.py   (requires beautifulsoup4)
"""
import re
import sys

from flaglib import (article_title, download_images, file_name_from_href, parse_page, quiz_image,
                     resolve_continents, strip_disambiguation, write_data_file)

FLAGS_PAGE = "List_of_national_flags_of_sovereign_states"

PRIMARY_CONTINENT = {
    "Russia": "Europe",
    "Turkey": "Asia",
    "Kazakhstan": "Asia",
    "Azerbaijan": "Asia",
    "Georgia": "Asia",
    "Armenia": "Asia",
    "Cyprus": "Europe",
    "Egypt": "Africa",
    "Indonesia": "Asia",
    "Timor-Leste": "Asia",
    "East Timor": "Asia",
    "Panama": "North America",
    "Trinidad and Tobago": "North America",
    "Denmark": "Europe",
    "Netherlands": "Europe",
}

# The list links these to articles about a wider realm; the state's own name is canonical.
NAME_OVERRIDES = {
    "Danish Realm": "Denmark",
    "Kingdom of the Netherlands": "Netherlands",
}
IGNORED_ALIASES = {"Naoero"}

# Their flag article's infobox shows other flags (e.g. the UK's shows the Flag of Scotland).
LIST_FLAG_ONLY = {"United Kingdom"}

# Infobox flags that aren't versions of the national flag, even when coded for use on land:
# heads of state, police and air forces, and historical flags.
NOT_A_VARIANT = re.compile(r"president|police|\bair\b|\(\d{4}[–-]\d{4}\)", re.I)
SKIPPED_VARIANTS = {
    "War Flag of the Czech Republic.svg",
    "Military flag of Finland.svg",
    "Civil Ensign of Hungary.svg",
    "War Flag of Hungary.svg",
    "War flag of Italy.svg",
}

# Countries whose default (first) flag is picked by hand rather than by flag_variants' ranking.
DEFAULT_VARIANT = {
    "Austria": "Flag of Austria.svg",
    "Denmark": "Flag of Denmark.svg",
    "Finland": "Flag of Finland.svg",
    "Gabon": "Flag of Gabon.svg",
    "Germany": "Flag of Germany.svg",
    "Iceland": "Flag of Iceland.svg",
    "Liechtenstein": "Flag of Liechtenstein.svg",
    "Monaco": "Flag of Monaco.svg",
    "Nigeria": "Flag of Nigeria.svg",
    "Norway": "Flag of Norway.svg",
    "Peru": "Flag of Peru.svg",
    "Poland": "Flag of Poland.svg",
    "Venezuela": "Flag of Venezuela.svg",
}


def scrape_flags(table_index):
    """Rows of the UN members table (0) or the de facto states table (1)."""
    table = parse_page(FLAGS_PAGE).select("table.wikitable")[table_index]
    out = []
    for tr in table.select("tr"):
        th = tr.find("th", scope="row")
        if not th:
            continue
        a = th.find("a", href=re.compile(r"^/wiki/"))
        img = tr.find("img")
        if not a or not img:
            continue
        title = article_title(a["href"])
        name = strip_disambiguation(title)
        display = strip_disambiguation(a.get_text(strip=True))
        if name in NAME_OVERRIDES:
            name, display = NAME_OVERRIDES[name], name
        aliases = [display] if display.lower() != name.lower() and display not in IGNORED_ALIASES else []
        flag_page = next((h for h in (x["href"] for x in tr.select("a[href^='/wiki/Flag_of']"))), None)
        out.append({
            "title": title,
            "name": name,
            "aliases": aliases,
            "file": file_name_from_href(img.find_parent("a")["href"]),
            "flag_page": article_title(flag_page) if flag_page else f"Flag of {name}",
        })
    return out


def flag_variants(flag_page):
    """Land-use flags from the infobox of a "Flag of X" article, default first.

    Each infobox flag has a FIAV usage code: civil/state/war on land, then civil/state/war at sea.
    Sea-only flags (ensigns, jacks), presidential standards and uncoded alternates are skipped, as are
    repeats of an earlier flag's code (e.g. a "digital" rendering). The default is a dedicated state
    flag if there is one, otherwise the first flag used by the state on land.
    """
    try:
        box = parse_page(flag_page.replace(" ", "_")).select_one("table.infobox")
    except LookupError as e:
        print(f"  note: no flag article ({e}); using the list's flag only", file=sys.stderr)
        return []
    found = []
    for row in box.select("tr") if box else []:
        a, th, td = row.select_one("a.mw-file-description"), row.find("th"), row.find("td")
        if a and not (th and td) and not re.search(r"FIAV|IFIS", a["href"]):
            found.append({"file": file_name_from_href(a["href"]), "use": "", "fiav": ""})
        elif th and td and th.get_text(strip=True) == "Use" and found:
            codes = [m.group(1) for x in td.select("a.mw-file-description")
                     if (m := re.search(r"FIAV[ _](\d{6})", x["href"]))]
            found[-1]["use"] = td.get_text(" ", strip=True)
            found[-1]["fiav"] = codes[0] if codes else ""

    variants, seen = [], set()
    for v in found:
        if ("1" not in v["fiav"][:3] or v["fiav"] in seen or v["file"] in SKIPPED_VARIANTS
                or NOT_A_VARIANT.search(v["file"] + " " + v["use"])):
            continue
        seen.add(v["fiav"])
        variants.append({"file": v["file"], "label": variant_label(v["use"]), "fiav": v["fiav"]})

    def rank(v):
        civil, state = v["fiav"][0] == "1", v["fiav"][1] == "1"
        if "unofficial" in v["label"].lower():
            return 3
        return 0 if state and not civil else 1 if state else 2
    return sorted(variants, key=rank)


def variant_label(use):
    """The infobox's use, cut to its land-flag part: "State and war flag, state and naval ensign"
    becomes "State and war flag"."""
    use = re.sub(r"\s*\[[^\]]*\]", "", use).split(",")[0].strip()
    if m := re.match(r"(.*?\bflag)\b", use, re.I):
        use = m.group(1)
    return use[:1].upper() + use[1:]


def main():
    flags = scrape_flags(0)
    resolve_continents(flags, PRIMARY_CONTINENT)
    for f in flags:
        f["variants"] = [] if f["name"] in LIST_FLAG_ONLY else flag_variants(f["flag_page"])
        files = [v["file"] for v in f["variants"]]
        if f["name"] in DEFAULT_VARIANT:
            preferred = DEFAULT_VARIANT[f["name"]]
            if preferred not in files:
                sys.exit(f"{f['name']}: default {preferred} isn't among {files}")
            f["variants"].sort(key=lambda v: v["file"] != preferred)
        if f["variants"] and f["file"] not in files:
            print(f"  note: {f['name']}: list image {f['file']} isn't among {files}", file=sys.stderr)
        if not f["variants"]:
            f["variants"] = [{"file": f["file"], "label": ""}]

    cat_id = "sovereign-states"
    images = download_images([v["file"] for f in flags for v in f["variants"]], cat_id)

    def image_fields(file):
        return {"image": images[file], **({"quizImage": q} if (q := quiz_image(images[file])) else {})}

    write_data_file("sovereign-states.js", "scripts/scrape_sovereign_states.py", [{
        "id": cat_id, "name": "Sovereign states", "group": "countries",
        "source": f"https://en.wikipedia.org/wiki/{FLAGS_PAGE}",
        "flags": [
            {"name": f["name"], **({"aliases": f["aliases"]} if f["aliases"] else {}),
             **image_fields(f["variants"][0]["file"]),
             **({"variants": [{"label": v["label"], **image_fields(v["file"])} for v in f["variants"]]}
                if len(f["variants"]) > 1 else {}),
             "continent": f["continent"]}
            for f in flags
        ],
    }])


if __name__ == "__main__":
    main()
