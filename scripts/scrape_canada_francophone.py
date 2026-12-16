#!/usr/bin/env python3
"""Scrape flags of Canada's francophone communities into data/canada-francophone.js.

Images come from the "Francophone peoples" table in Wikipedia's list of Canadian flags.
Names are the Wikipedia article titles for each community, matched by the table's "Use" text.

Usage: python3 scripts/scrape_canada_francophone.py   (requires beautifulsoup4)
"""
import sys

from flaglib import download_images, file_name_from_href, parse_page, write_data_file

PAGE = "List_of_Canadian_flags"

# "Use" text fragment -> (Wikipedia article title, other accepted names)
COMMUNITIES = {
    "Acadian": ("Acadians", ["Acadia", "Acadian"]),
    "Franco-Ontarians": ("Franco-Ontarians", ["Franco-Ontarian"]),
    "Fransaskois": ("Fransaskois", []),
    "Franco-Manitobans": ("Franco-Manitoban", ["Franco-Manitobans"]),
    "Franco-Columbians": ("Franco-Columbian", ["Franco-Columbians"]),
    "Franco-Albertans": ("Franco-Albertans", ["Franco-Albertan"]),
    "Franco-Yukonnais": ("Franco-Yukonnais", []),
    "Terre-Neuve": ("Franco-Newfoundlander", ["Franco-Newfoundlanders", "Franco-Terreneuviens"]),
    "Franco-Ténois": ("Franco-Ténois", []),
    "Franco-Nunavois": ("Franco-Nunavois", []),
}


def main():
    soup = parse_page(PAGE)
    table = soup.find(id="Francophone_peoples").find_next("table")
    flags = []
    for tr in table.select("tr"):
        img = tr.find("img")
        cells = tr.find_all("td")
        if not img or len(cells) < 3:
            continue
        use = cells[2].get_text(" ", strip=True)
        match = next((v for k, v in COMMUNITIES.items() if k in use), None)
        if not match:
            print(f"Unmapped francophone flag: {use}", file=sys.stderr)
            sys.exit(1)
        name, aliases = match
        flags.append({"name": name, "aliases": aliases,
                      "file": file_name_from_href(img.find_parent("a")["href"])})

    cat_id = "canadian-francophone-communities"
    images = download_images([f["file"] for f in flags], cat_id)
    write_data_file("canada-francophone.js", "scripts/scrape_canada_francophone.py", [{
        "id": cat_id, "name": "Francophone communities of Canada", "group": "miscellanea",
        "country": "Canada", "miscGroup": "Francophone Communities of Canada",
        "source": f"https://en.wikipedia.org/wiki/{PAGE}",
        "flags": [{"name": f["name"], **({"aliases": f["aliases"]} if f["aliases"] else {}),
                   "image": images[f["file"]]} for f in flags],
    }])


if __name__ == "__main__":
    main()
