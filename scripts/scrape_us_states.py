#!/usr/bin/env python3
"""Scrape the current U.S. state flags into data/us-states.js.

Run scripts/censor_flags.py first so the quiz versions with the state name hidden exist.

Usage: python3 scripts/scrape_us_states.py   (requires beautifulsoup4)
"""
import re

from flaglib import download_images, file_name_from_href, parse_page, quiz_image, write_data_file

PAGE = "Flags_of_the_U.S._states_and_territories"


def main():
    soup = parse_page(PAGE)
    flags, seen = [], set()
    for box in soup.select("li.gallerybox"):
        if box.find_previous("h2").get("id") != "Current_state_flags":
            continue
        caption = box.select_one(".gallerytext").get_text(" ", strip=True)
        caption = re.sub(r"\[\s*\w+\s*\]", "", caption).strip()
        name = re.sub(r"^Flag of (the )?", "", re.sub(r"\s*\(.*$", "", caption)).strip()
        if name in seen:
            continue
        seen.add(name)
        flags.append({"name": name,
                      "file": file_name_from_href(box.select_one("a.mw-file-description")["href"])})

    cat_id = "us-states"
    images = download_images([f["file"] for f in flags], cat_id)
    write_data_file("us-states.js", "scripts/scrape_us_states.py", [{
        "id": cat_id, "name": "U.S. states", "group": "subnational", "country": "United States",
        "source": f"https://en.wikipedia.org/wiki/{PAGE}",
        "flags": [{"name": f["name"], "image": images[f["file"]],
                   **({"quizImage": q} if (q := quiz_image(images[f["file"]])) else {})}
                  for f in flags],
    }])


if __name__ == "__main__":
    main()
