#!/usr/bin/env python3
"""Scrape Territorial Miscellanea into data/miscellanea.js:

- Dependent territories, from Wikipedia's gallery of flags of dependent territories, grouped by
  sovereign state.
- States with limited recognition and unrecognized states, from the de facto states table on the
  list of national flags of sovereign states. A state goes to "unrecognized" if Wikipedia's list
  of states with limited recognition says it is recognised only by other non-UN member states.
- Also under "unrecognized": the de facto independent regions and rebel-declared states that list
  names as examples of what it excludes (EXTRA_UNRECOGNIZED), flags from their infoboxes.

Run scripts/censor_flags.py first so the quiz versions with the polity's name hidden exist.

Usage: python3 scripts/scrape_miscellanea.py   (requires beautifulsoup4)
"""
import re

from flaglib import (article_title, download_images, file_name_from_href, infobox_flag, parse_page,
                     quiz_image, resolve_continents, slug, strip_disambiguation, write_data_file)
from scrape_sovereign_states import scrape_flags as scrape_sovereign_flags

GALLERY_PAGE = "Gallery_of_flags_of_dependent_territories"
LIMITED_PAGE = "List_of_states_with_limited_recognition"

# Territories whose listed flag is just another polity's flag.
SKIP = {"Cocos (Keeling) Islands"}

NAME_OVERRIDES = {"Bailiwick of Guernsey": "Guernsey"}

CONTINENT_OVERRIDES = {
    "British Antarctic Territory": "Antarctica",
    "British Indian Ocean Territory": "Asia",
    "French Southern and Antarctic Lands": "Antarctica",
    "South Georgia and the South Sandwich Islands": "Antarctica",
    "Christmas Island": "Oceania",
    "Saint Helena": "Africa",
    "Ascension Island": "Africa",
    "Tristan da Cunha": "Africa",
    "Bonaire": "North America",
    "Sint Eustatius": "North America",
    "Saba": "North America",
    "Orkney": "Europe",
    "Shetland": "Europe",
    "Northern Cyprus": "Europe",
    "Abkhazia": "Asia",
    "South Ossetia": "Asia",
}

# Not on Wikipedia's gallery of dependent-territory flags (BIOT omitted; Orkney/Shetland are
# Scottish island counties, not dependencies — included here as UK territorial miscellanea).
EXTRA_DEPENDENCIES = [
    {"title": "British Indian Ocean Territory", "name": "British Indian Ocean Territory",
     "aliases": ["BIOT", "Chagos Archipelago"], "sovereign": "United Kingdom"},
    {"title": "Orkney", "name": "Orkney",
     "aliases": ["Orkney Islands"], "sovereign": "United Kingdom"},
    {"title": "Shetland", "name": "Shetland",
     "aliases": ["Shetland Islands"], "sovereign": "United Kingdom"},
]

EXTRA_UNRECOGNIZED = [
    {"title": "Kurdistan Region", "name": "Kurdistan Region",
     "aliases": ["Iraqi Kurdistan", "Kurdistan"], "continent": "Asia"},
    {"title": "Puntland", "name": "Puntland", "aliases": [], "continent": "Africa"},
    {"title": "Wa State", "name": "Wa State", "aliases": ["Wa"], "continent": "Asia"},
    {"title": "Ambazonia", "name": "Ambazonia", "aliases": [], "continent": "Africa"},
]

# These used to be a single "de-facto-states" category; keep their quiz history.
FORMER_CATEGORY = "de-facto-states"


def scrape_dependencies():
    soup = parse_page(GALLERY_PAGE)
    out = []
    for box in soup.select("li.gallerybox"):
        links = [a for a in box.select(".gallerytext a[href^='/wiki/']")
                 if not a.get_text().startswith("Flag")]
        if not links:
            continue
        a = links[0]
        title = article_title(a["href"])
        name = strip_disambiguation(title)
        display = strip_disambiguation(a.get_text(strip=True))
        if name in NAME_OVERRIDES:
            name, display = NAME_OVERRIDES[name], name
        if name in SKIP:
            continue
        out.append({
            "title": title,
            "name": name,
            "aliases": [display] if display.lower() != name.lower() else [],
            "sovereign": box.find_previous("h2").get_text(strip=True),
            "file": file_name_from_href(box.select_one("a.mw-file-description")["href"]),
        })
    for f in EXTRA_DEPENDENCIES:
        out.append({**f, "file": infobox_flag(f["title"])})
    return out


def only_non_un_recognised():
    soup = parse_page(LIMITED_PAGE)
    names = set()
    for table in soup.select("table.wikitable"):
        caption = table.caption.get_text(" ", strip=True) if table.caption else ""
        if "recognised only by other non-UN" not in caption:
            continue
        for tr in table.select("tr")[1:]:
            cell = tr.find(["td", "th"])
            a = cell and cell.find("a", href=re.compile(r"^/wiki/(?!File:)"))
            if a:
                names.add(strip_disambiguation(article_title(a["href"])))
    return names


def category(cat_id, name, flags, extra_keys=()):
    images = download_images([f["file"] for f in flags], cat_id)
    return {
        "id": cat_id, "name": name, "group": "miscellanea",
        "flags": [
            {"name": f["name"],
             **({"aliases": f["aliases"]} if f["aliases"] else {}),
             "image": images[f["file"]],
             **({"quizImage": q} if (q := quiz_image(images[f["file"]])) else {}),
             "continent": f["continent"],
             **{k: f[k] for k in extra_keys if f.get(k)}}
            for f in flags
        ],
    }


def main():
    dependencies = scrape_dependencies()
    dependency_names = {f["name"] for f in dependencies}
    unrecognized_names = only_non_un_recognised()

    de_facto = [f for f in scrape_sovereign_flags(1) if f["name"] not in dependency_names]
    for f in de_facto:
        f["formerIds"] = [f"{FORMER_CATEGORY}/{slug(f['name'])}"]
    for f in dependencies:
        if f["name"] in {"Cook Islands", "Niue"}:
            f["formerIds"] = [f"{FORMER_CATEGORY}/{slug(f['name'])}"]

    resolve_continents(dependencies + de_facto, CONTINENT_OVERRIDES)
    extra = [{**f, "file": infobox_flag(f["title"])} for f in EXTRA_UNRECOGNIZED]

    write_data_file("miscellanea.js", "scripts/scrape_miscellanea.py", [
        category("dependent-territories", "Dependent territories", dependencies,
                 ("sovereign", "formerIds")),
        category("limited-recognition", "States with limited recognition",
                 [f for f in de_facto if f["name"] not in unrecognized_names], ("formerIds",)),
        category("unrecognized-states", "Unrecognized states",
                 [f for f in de_facto if f["name"] in unrecognized_names] + extra, ("formerIds",)),
    ])


if __name__ == "__main__":
    main()
