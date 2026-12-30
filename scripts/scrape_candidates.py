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
           "stateless-peoples": "stateless-peoples", "sister-republics": "historical",
           "bantustans": "historical", "post-wwi": "historical", "extras": "historical",
           "pride": "pride"}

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


# Hand-picked lists (Wikipedia articles), staged for review like the scraped sets.
# (name, article, years, continent, proposed natural home)
BANTUSTANS = [(n, t, y, "Africa", "20th c. Former unrecognized states") for n, t, y in [
    ("KwaZulu", "KwaZulu", "1970–1994"), ("Lebowa", "Lebowa", "1972–1994"),
    ("Gazankulu", "Gazankulu", "1971–1994"), ("QwaQwa", "QwaQwa", "1974–1994"),
    ("KaNgwane", "KaNgwane", "1981–1994"), ("KwaNdebele", "KwaNdebele", "1981–1994"),
    ("Ovamboland", "Ovamboland", "1968–1989"), ("Kavangoland", "Kavangoland", "1970–1989"),
    ("East Caprivi", "East Caprivi", "1972–1989"), ("Rehoboth", "Rehoboth Gebiet", "1979–1989"),
    ("Damaraland", "Damaraland", "1980–1989"), ("Hereroland", "Hereroland", "1970–1989"),
    ("Namaland", "Namaland", "1980–1989"), ("Kaokoland", "Kaokoland", "1970–1989"),
    ("Bushmanland", "Bushmanland", "1976–1989"), ("Tswanaland", "Tswanaland", "1979–1989"),
]]
POST_WWI = [(n, t, y, c, h) for n, t, y, c, h in [
    ("Ukrainian People's Republic", "Ukrainian People's Republic", "1917–1921", "Europe", "?"),
    ("Ukrainian State", "Ukrainian State", "1918", "Europe", "?"),
    ("West Ukrainian People's Republic", "West Ukrainian People's Republic", "1918–1919", "Europe", "?"),
    ("Belarusian Democratic Republic", "Belarusian Democratic Republic", "1918–1919", "Europe", "?"),
    ("Democratic Republic of Georgia", "Democratic Republic of Georgia", "1918–1921", "Asia", "?"),
    ("First Republic of Armenia", "First Republic of Armenia", "1918–1920", "Asia", "?"),
    ("Azerbaijan Democratic Republic", "Azerbaijan Democratic Republic", "1918–1920", "Asia", "?"),
    ("Mountainous Armenia", "Republic of Mountainous Armenia", "1921", "Asia", "?"),
    ("South-West Caucasian Republic", "South-West Caucasian Republic", "1918–1919", "Asia", "?"),
    ("Aras Republic", "Aras Republic", "1918–1919", "Asia", "?"),
    ("Centrocaspian Dictatorship", "Centrocaspian Dictatorship", "1918", "Asia", "?"),
    ("Bukharan People's Soviet Republic", "Bukharan People's Soviet Republic", "1920–1924", "Asia", "?"),
    ("Khorezm People's Soviet Republic", "Khorezm People's Soviet Republic", "1920–1924", "Asia", "?"),
    ("Terek Soviet Republic", "Terek Soviet Republic", "1918", "Europe", "?"),
    ("Odessa Soviet Republic", "Odessa Soviet Republic", "1918", "Europe", "?"),
    ("Donetsk–Krivoy Rog Soviet Republic", "Donetsk–Krivoy Rog Soviet Republic", "1918", "Europe", "?"),
    ("Russian State", "Russian State (1918–1920)", "1918–1920", "Europe", "?"),
    ("South Russia", "South Russia (1919–1920)", "1919–1920", "Europe", "?"),
    ("Northern Region", "Northern Region (1918–1920)", "1918–1920", "Europe", "?"),
    ("Komuch", "Komuch", "1918", "Europe", "?"),
    ("Provisional Siberian Government", "Provisional Siberian Government (Omsk)", "1918", "Asia", "?"),
    ("Finnish Socialist Workers' Republic", "Finnish Socialist Workers' Republic", "1918", "Europe", "?"),
    ("Kingdom of Finland", "Kingdom of Finland (1918)", "1918", "Europe", "?"),
    ("United Baltic Duchy", "United Baltic Duchy", "1918", "Europe", "?"),
    ("Kingdom of Lithuania", "Kingdom of Lithuania (1918)", "1918", "Europe", "?"),
    ("Regency Kingdom of Poland", "Kingdom of Poland (1917–1918)", "1916–1918", "Europe", "?"),
    ("Commune of the Working People of Estonia", "Commune of the Working People of Estonia", "1918–1919", "Europe", "?"),
    ("Latvian Socialist Soviet Republic", "Latvian Socialist Soviet Republic", "1918–1920", "Europe", "?"),
    ("Lithuanian–Byelorussian SSR", "Lithuanian–Byelorussian Soviet Socialist Republic", "1919", "Europe", "?"),
    ("Republic of Central Lithuania", "Republic of Central Lithuania", "1920–1922", "Europe", "?"),
    ("Bavarian Soviet Republic", "Bavarian Soviet Republic", "1919", "Europe", "?"),
    ("Free State of Bottleneck", "Free State of Bottleneck", "1919–1923", "Europe", "?"),
    ("Rhenish Republic", "Rhenish Republic", "1923–1924", "Europe", "?"),
    ("Memel Territory", "Klaipėda Region", "1920–1923", "Europe", "?"),
    ("Territory of the Saar Basin", "Territory of the Saar Basin", "1920–1935", "Europe", "?"),
    ("Italian Regency of Carnaro", "Italian Regency of Carnaro", "1919–1920", "Europe", "?"),
    ("Banat Republic", "Banat Republic", "1918", "Europe", "?"),
    ("Slovak Soviet Republic", "Slovak Soviet Republic", "1919", "Europe", "?"),
    ("Republic of Prekmurje", "Republic of Prekmurje", "1919", "Europe", "?"),
    ("Baranya-Baja Republic", "Serbian–Hungarian Baranya–Baja Republic", "1921", "Europe", "?"),
    ("Lajtabánság", "Lajtabánság", "1921", "Europe", "?"),
    ("Hutsul Republic", "Hutsul Republic", "1918–1919", "Europe", "?"),
    ("Lemko-Rusyn Republic", "Lemko-Rusyn Republic", "1918–1920", "Europe", "?"),
    ("Komancza Republic", "Komancza Republic", "1918–1919", "Europe", "?"),
    ("Republic of Labin", "Republic of Labin", "1921", "Europe", "?"),
    ("Irish Republic", "Irish Republic", "1919–1922", "Europe", "?"),
    ("Tripolitanian Republic", "Tripolitanian Republic", "1918–1922", "Africa", "?"),
]]
EXTRAS = [
    ("Neutral Moresnet", "Neutral Moresnet", "1816–1920", "Europe", "20th c. Former dependent territories"),
    ("Republic of West Florida", "Republic of West Florida", "1810", "North America",
     "pre-1900 Former unrecognized states"),
]


def manual(rows):
    def fn():
        out = []
        for name, title, date, continent, home in rows:
            e = {"name": name, "title": title, "date": date, "continent": continent, "proposed_home": home}
            try:
                e["file"] = infobox_only_flag(title)
            except LookupError:
                e["file"] = None
            print(f"  {'✓' if e['file'] else '·'} {name}", file=sys.stderr)
            out.append(e)
        return out
    return fn


# Pride flags (Wikipedia "List of pride flags" + "Pride flag"). Threshold: documented real-world use,
# User's bar (2026-12-30): one real-world sighting, OR on the Human Rights Campaign's list, OR adopted
# by an institution/organisation. "<country> + gay" mash-ups are cut unless a real body adopted them.
# (name, file, year, section, verdict, evidence)
PRIDE = [
    ("Gilbert Baker", "Gay flag 8.svg", "1978", "Umbrella", "keep", "flown at San Francisco Gay Freedom Day 1978"),
    ("Rainbow", "Gay Pride Flag.svg", "1979", "Umbrella", "keep", "worldwide use"),
    ("Philadelphia", "Philadelphia Pride Flag.svg", "2017", "Umbrella", "keep", "adopted by the City of Philadelphia"),
    ("Progress", 'LGBTQ+ rainbow flag Quasar "Progress" variant.svg', "2018", "Umbrella", "keep", "worldwide use"),
    ("Intersex-Inclusive Progress", "Intersex-inclusive pride flag.svg", "2021", "Umbrella", "keep", "NYC Pride March 2023"),
    ("Queer", "Queer Flag.svg", "2015", "Umbrella", "keep", "Amsterdam Pride 2022; HRC list"),
    ("Lesbian", "Lesbian Pride Flag 2019.svg", "2018", "Orientation", "keep", "most used lesbian flag"),
    ("Labrys Lesbian", "Labrys Lesbian Flag.svg", "1999", "Orientation", "keep", "Berlin Dyke March 2019, Rouen 2019"),
    ("Double Venus", "Lesbian Pride double-Venus canton rainbow flag.svg", "", "Orientation", "keep", "London 2011; Oldenburg and Berlin Dyke Marches"),
    ("Gay Men", "Gay Men Pride Flag.svg", "2019", "Orientation", "keep", "CSD Berlin 2025; HRC list"),
    ("Bisexual", "Bisexual Pride Flag.svg", "1998", "Orientation", "keep", "worldwide use"),
    ("Pansexual", "Pansexuality Pride Flag.svg", "2010", "Orientation", "keep", "CSD Berlin 2019; HRC list"),
    ("Polysexual", "Polysexuality Pride Flag.svg", "2012", "Orientation", "keep", "Chicago 2017, Manchester 2019, Berlin 2019"),
    ("Asexual", "Asexual Pride Flag.svg", "2010", "Orientation", "keep", "Stockholm 2011 and many since"),
    ("Demisexual", "Demisexual Pride Flag.svg", "", "Orientation", "keep", "San Francisco 2017, Cologne 2019"),
    ("Graysexual", "Grey asexuality flag.svg", "2013", "Orientation", "keep", "San Francisco 2017, NYC 2019"),
    ("Aromantic", "Aromantic Pride Flag.svg", "2014", "Orientation", "keep", "San Francisco 2017, NYC 2019"),
    ("Aroace", "Aroace flag.svg", "2018", "Orientation", "keep", "Kansas City 2024"),
    ("Transgender", "Transgender Pride flag.svg", "1999", "Gender", "keep", "worldwide use"),
    ("Black Trans", "Black trans flag.svg", "2015", "Gender", "keep", "Black Trans Liberation Tuesday 2015"),
    ("Nonbinary", "Nonbinary flag.svg", "2014", "Gender", "keep", "Paris 2016, Cologne 2019"),
    ("Genderfluid", "Genderfluidity Pride-Flag.svg", "2012", "Gender", "keep", "Pride Cymru 2018"),
    ("Genderqueer", "Genderqueer Pride Flag.svg", "2011", "Gender", "keep", "Moscow 2012, Madurai 2012 and many since"),
    ("Agender", "Agender pride flag.svg", "2014", "Gender", "keep", "Tel Aviv 2018, Sydney 2019"),
    ("Two-Spirit", "Two-Spirit Flag.svg", "2016", "Gender", "keep", "HRC list; Two-Spirit flags raised by Canadian cities"),
    ("Intersex", "Intersex flag.svg", "2013", "Gender", "keep", "New Zealand parliament 2018"),
    ("Leather", "Leather, Latex, and BDSM pride - Light.svg", "1989", "Community", "keep", "Leather Archives & Museum; flown over Eagle Plaza"),
    ("Bear", "Bear Brotherhood flag.svg", "1995", "Community", "keep", "Helsinki Pride 2022"),
    ("Rubber", "Rubber Fetish Pride Flag.svg", "1995", "Community", "keep", "flown at pride events"),
    ("Drag", "Drag Pride Flag.svg", "2016", "Community", "keep", "Austin International Drag Festival"),
    ("Polyamory (1995)", "Polyamory Pride Flag.svg", "1995", "Community", "keep", "in use since the 1990s; Katowice"),
    ("Polyamory (2022)", "Tricolor Polyamory Pride Flag.svg", "2022", "Community", "keep", "chosen by about 30,800 votes; HRC list"),
    ("Straight Ally", "Straight Ally flag.svg", "", "Community", "keep", "HRC list"),
    ("South Africa", "Gay Flag of South Africa.svg", "2010", "National & local", "keep", "registered at the Bureau of Heraldry 2012"),
    ("Pride of Africa", "Pride-of-Africa-Flag.png", "2019", "National & local", "keep", "Johannesburg 2019; HRC list"),
    ("Poland", "Gay Pride Flag of Poland.svg", "2018", "National & local", "cut", "no sighting of this design"),
    ("United States", "United States Gay Pride flag.svg", "", "National & local", "cut", "Seattle 2010, 2014, Dallas 2008"),
    ("Pink Union Jack", "Gay Pride flag of the United Kingdom (1-2).svg", "2006", "National & local", "cut", "London, Leeds, Brighton 2006-2014"),
    ("Sego Belonging", "Flag of Salt Lake City - Belonging flag.svg", "2025", "National & local", "keep", "official Salt Lake City flag"),
    ("Sego Visibility", "Flag of Salt Lake City - Visibility flag.svg", "2025", "National & local", "keep", "official Salt Lake City flag"),
    ("Femboy", "Femboy flag.svg", "", "Gender", "keep", "carried at Budapest and Leicester 2026"),
    ("Rainbow Gadsden", "Rainbow Gadsden flag.svg", "", "National & local", "keep", "Columbus, Ohio 2013"),
    ("Sapporo Pride", "Rainbow Flag with white triangle.svg", "", "National & local", "cut", "Osaka 2006; Sapporo 2008, 2018, 2019"),
    # Drawn here from the published design (stripes 3:1:1:1:3); Commons only has a JPG of it.
    ("Multisexual", "Multisexual flag.svg", "2015", "Orientation", "keep", "Tel Aviv 2018"),
    ("Omnisexual", "Omnisexuality flag.svg", "2015", "Orientation", "keep", "hung in Leadenhall Market, London 2021"),
    ("Sapphic", "Sapphic Flag alternate with violet.svg", "2017", "Orientation", "keep", "carried at Leicester Pride 2026"),
    ("Demiromantic", "Demiromantic Pride Flag.svg", "2015", "Orientation", "keep", "NYC 2019"),
    ("Grayromantic", "Gray-aromantic Pride Flag.png", "2015", "Orientation", "keep", "NYC 2019"),
    ("Bigender", "Bigender Flag.svg", "2014", "Gender", "keep", "HRC list"),
    ("Demigender", "Deminonbinary flag.svg", "", "Gender", "keep", "HRC list"),
    ("Demiboy", "Demiboy Flag.svg", "2015", "Gender", "keep", "hung in Leadenhall Market, London"),
    ("Demigirl", "Demigirl Flag.svg", "2015", "Gender", "keep", "carried at CSD Berlin 2025"),
    ("Neutrois", "Neutrois Flag.svg", "", "Gender", "keep", "Taipei 2017"),
    ("Queer People of Color", "LGBT Gay Trans Pride BLM Fist Flag.png", "2019", "Umbrella", "keep", "San Francisco 2019; HRC list"),
    ("Victory over AIDS", "Victory over AIDS Flag.svg", "", "Umbrella", "keep", "Portland 2009"),
    ("Pony", "Pony Pride Flag.svg", "2007", "Community", "keep", "Florida contest 2007"),
    ("Canada", "Canada Pride flag.svg", "", "National & local", "cut", "Montreal and Toronto, by 2004"),
    ("Brazil", "Brazil Gay flag.svg", "", "National & local", "cut", "Brasilia 2013, NYC 2025"),
    ("Israel", "Rainbow Israel.svg", "", "National & local", "keep", "San Francisco Pride 2009 and 2010 (merged into Jewish)"),
    ("Jewish", "Jewish Gay Pride Flag.svg", "", "National & local", "keep", "Jerusalem 2009, NYC Pride 2010"),
]


def pride():
    return [{"name": n, "file": f, "date": y, "region": sec, "proposal": f"{v}: {why}",
             **({"decided": "cut"} if v == "cut" else {})}
            for n, f, y, sec, v, why in PRIDE]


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
            ("stateless-peoples", stateless), ("sister-republics", sister_republics),
            ("bantustans", manual(BANTUSTANS)), ("post-wwi", manual(POST_WWI)),
            ("extras", manual(EXTRAS)), ("pride", pride))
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
        else:  # keep showing images that were downloaded earlier
            for e in [e for e in entries if e.get("file")]:
                path = f"images/{FOLDERS[set_id]}/" + e["file"].replace(" ", "_").replace('"', "")
                if (ROOT / path).exists():
                    e["image"], e["bytes"] = path, (ROOT / path).stat().st_size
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
