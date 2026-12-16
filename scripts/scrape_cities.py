#!/usr/bin/env python3
"""Scrape municipal flags into data/cities.js.

One municipal category per continent (national capitals + other cities mixed):
African / Asian / European / North American / South American / Oceanian municipalities.
Europe capitals come from the hand list; other continents from world_capitals_seed.json
plus any non-capital cities (U.S./Canadian cities, Magnitogorsk, …).

Sources (no Wikimedia upload rate limits for hayleox/niemela; Commons for world caps):
1. Local hayleox/flags clone (/tmp/hayleox-flags or HAYLEOX_FLAGS).
2. jsDelivr mirror of hayleox/flags.
3. raw.githubusercontent.com/niemela/flags (large municipal SVG mirror).
4. images/cities/*.svg already downloaded from Commons for world_capitals_seed.json.

Usage: python3 scripts/scrape_cities.py
"""
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from flaglib import ROOT, quiz_image, write_data_file

UA = "flag-practice/0.1 (personal study app)"
OUT = ROOT / "images" / "cities"
HAYLEOX = Path(os.environ.get("HAYLEOX_FLAGS", "/tmp/hayleox-flags"))
JSDELIVR = "https://cdn.jsdelivr.net/gh/hayleox/flags@master/svg"
NIEMELA = "https://raw.githubusercontent.com/niemela/flags/master/data"
# Extra mirrors: list of (basename -> absolute URL), tried after hayleox/niemela.
EXTRA_URLS = {
    "athens.svg": "https://cdn.jsdelivr.net/gh/ciscoriordan/svg-flags@main/full-size/cities/grath.svg",
    # Odd Commons filenames / not in niemela — via Wikipedia FilePath (same bytes as Commons).
    "harrisburg.svg": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Harrisburg,_Pennsylvania.svg",
    "charlottetown.svg": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Charlottetown.svg",
    # No public SVG; massive Commons PNGs that stay sharp in the lightbox (~2–4k px).
    "nashville.png": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Nashville.png",
    "santa_fe.png": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Santa_Fe,_New_Mexico.png",
    "tokyo.svg": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Tokyo_Metropolis.svg",
    "washington_dc.svg":
        "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Washington,_D.C.svg",
    "ottawa.svg": "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Ottawa,_Ontario.svg",
    "magnitogorsk.svg":
        "https://en.wikipedia.org/wiki/Special:FilePath/Flag_of_Magnitogorsk_(Chelyabinsk_oblast).svg",
    # Soft ~1k FOTW GIFs are intentionally NOT wired — they fail the scale bar.
}

# (name, aliases, local_basename, hayleox_rel|None, niemela_id|None[, country[, state]])

US_ABBR = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}
CA_ABBR = {
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "NT": "Northwest Territories",
    "NU": "Nunavut", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec",
    "SK": "Saskatchewan", "YT": "Yukon",
}


def state_from_niemela(niemela_id, fallback=None):
    if not niemela_id:
        return fallback
    parts = niemela_id.split("-")
    if len(parts) >= 2 and parts[0] == "US" and parts[1] in US_ABBR:
        return US_ABBR[parts[1]]
    if len(parts) >= 2 and parts[0] == "CA" and parts[1] in CA_ABBR:
        return CA_ABBR[parts[1]]
    return fallback


US_STATE_CAPITALS = [
    ("Montgomery", [], "montgomery.svg", "us/al/montgomery.svg", "US-AL-montgomery"),
    ("Juneau", [], "juneau.svg", "us/ak/juneau.svg", "US-AK-juneau"),
    ("Phoenix", [], "phoenix.svg", None, "US-AZ-phoenix"),
    ("Little Rock", [], "little_rock.svg", "us/ar/little_rock.svg", "US-AR-little-rock"),
    ("Sacramento", [], "sacramento.svg", "us/ca/sacramento.svg", "US-CA-sacramento"),
    ("Denver", [], "denver.svg", "us/co/denver.svg", "US-CO-denver"),
    ("Hartford", [], "hartford.svg", None, "US-CT-hartford"),
    # Dover omitted: only soft ~1k FOTW art available
    ("Tallahassee", [], "tallahassee.svg", None, "US-FL-tallahassee"),
    ("Atlanta", [], "atlanta.svg", "us/ga/atlanta.svg", "US-GA-atlanta"),
    ("Honolulu", [], "honolulu.svg", "us/hi/honolulu.svg", "US-HI-honolulu"),
    ("Boise", [], "boise.svg", None, "US-ID-boise"),
    ("Springfield", ["Springfield, Illinois"], "springfield.svg", "us/il/springfield.svg",
     "US-IL-springfield"),
    ("Indianapolis", [], "indianapolis.svg", "us/in/indianapolis.svg", "US-IN-indianapolis"),
    ("Des Moines", [], "des_moines.svg", "us/ia/des_moines.svg", "US-IA-des-moines"),
    ("Topeka", [], "topeka.svg", None, "US-KS-topeka"),
    ("Frankfort", ["Frankfort, Kentucky"], "frankfort.svg", None, "US-KY-frankfort"),
    ("Baton Rouge", [], "baton_rouge.svg", "us/la/baton_rouge.svg", "US-LA-baton-rouge"),
    # Augusta / Lansing / Helena / Carson City / Concord omitted: soft ~1k FOTW only
    ("Annapolis", [], "annapolis.svg", None, "US-MD-annapolis"),
    ("Boston", [], "boston.svg", "us/ma/boston.svg", "US-MA-boston"),
    ("Saint Paul", ["St. Paul"], "saint_paul.svg", "us/mn/st_paul.svg", "US-MN-saint-paul"),
    ("Jackson", ["Jackson, Mississippi"], "jackson.svg", "us/ms/jackson.svg", "US-MS-jackson"),
    ("Jefferson City", [], "jefferson_city.svg", "us/mo/jefferson_city.svg",
     "US-MO-jefferson-city"),
    ("Lincoln", ["Lincoln, Nebraska"], "lincoln.svg", None, "US-NE-lincoln_2022"),
    ("Trenton", [], "trenton.svg", "us/nj/trenton.svg", "US-NJ-trenton"),
    ("Santa Fe", [], "santa_fe.png", None, None, None, "New Mexico"),
    ("Albany", ["Albany, New York"], "albany.svg", "us/ny/albany.svg", "US-NY-albany"),
    ("Raleigh", [], "raleigh.svg", "us/nc/raleigh.svg", "US-NC-raleigh"),
    ("Bismarck", [], "bismarck.svg", None, "US-ND-bismarck"),
    ("Columbus", ["Columbus, Ohio"], "columbus.svg", "us/oh/columbus.svg", "US-OH-columbus"),
    # Oklahoma City / Providence / Pierre / Olympia omitted: soft ~1k rasters only
    ("Salem", ["Salem, Oregon"], "salem.svg", None, "US-OR-salem"),
    ("Harrisburg", [], "harrisburg.svg", None, None, None, "Pennsylvania"),
    ("Columbia", ["Columbia, South Carolina"], "columbia.svg", None, "US-SC-columbia"),
    ("Nashville", [], "nashville.png", None, None, None, "Tennessee"),
    ("Austin", [], "austin.svg", None, "US-TX-austin"),
    ("Salt Lake City", [], "salt_lake_city.svg", None, "US-UT-salt-lake-city"),
    ("Montpelier", ["Montpelier, Vermont"], "montpelier.svg", None, "US-VT-montpelier"),
    ("Richmond", ["Richmond, Virginia"], "richmond.svg", "us/va/richmond.svg", "US-VA-richmond"),
    ("Charleston", ["Charleston, West Virginia"], "charleston.svg", None, "US-WV-charleston"),
    ("Madison", [], "madison.svg", "us/wi/madison.svg", "US-WI-madison"),
    ("Cheyenne", [], "cheyenne.svg", None, "US-WY-cheyenne"),
]

# Non-capital U.S. / Canadian cities → North American municipalities.
# Washington, D.C. and Ottawa live under North American capitals (world_capitals_seed).
US_MUNICIPALITIES = [
    ("New York City", ["New York", "NYC"], "new_york_city.svg", "us/ny/new_york.svg",
     "US-NY-new-york", "United States"),
    ("Los Angeles", ["LA"], "los_angeles.svg", "us/ca/los_angeles.svg", "US-CA-los-angeles",
     "United States"),
    ("Chicago", [], "chicago.svg", "us/il/chicago.svg", "US-IL-chicago", "United States"),
    ("Houston", [], "houston.svg", "us/tx/houston.svg", "US-TX-houston", "United States"),
    ("Philadelphia", ["Philly"], "philadelphia.svg", "us/pa/philadelphia.svg",
     "US-PA-philadelphia", "United States"),
    ("San Antonio", [], "san_antonio.svg", None, "US-TX-san-antonio", "United States"),
    ("San Diego", [], "san_diego.svg", "us/ca/san_diego.svg", "US-CA-san-diego",
     "United States"),
    ("Dallas", [], "dallas.svg", "us/tx/dallas.svg", "US-TX-dallas", "United States"),
    ("Jacksonville", [], "jacksonville.svg", "us/fl/jacksonville.svg", "US-FL-jacksonville",
     "United States"),
]

CANADIAN_MUNICIPALITIES = [
    # Victoria / Edmonton / Fredericton / St. John's / Whitehorse / Yellowknife / Iqaluit
    # omitted: soft ~1k FOTW / photo-only assets fail the scale bar.
    ("Regina", [], "regina.svg", None, "CA-SK-regina", "Canada"),
    ("Winnipeg", [], "winnipeg.svg", None, "CA-MB-winnipeg", "Canada"),
    ("Toronto", [], "toronto.svg", None, "CA-ON-toronto", "Canada"),
    ("Quebec City", ["Quebec"], "quebec_city.svg", None, "CA-QC-quebec-city",
     "Canada"),
    # Halifax omitted: no free sharp SVG/PNG; hand-drawn recreation rejected
    ("Charlottetown", [], "charlottetown.svg", None, None, "Canada", "Prince Edward Island"),
    ("Montreal", [], "montreal.svg", None, "CA-QC-montreal", "Canada"),
]

EUROPEAN_CAPITALS = [
    ("Tirana", [], "tirana.svg", None, "AL-11-tirana", "Albania"),
    ("Andorra la Vella", [], "andorra_la_vella.svg", None, "AD", "Andorra"),  # city-state
    ("Vienna", [], "vienna.svg", None, "AT-9", "Austria"),
    ("Minsk", [], "minsk.svg", None, "BY-MI", "Belarus"),
    ("Brussels", [], "brussels.svg", None, "BE-BRU-brussels", "Belgium"),
    ("Sarajevo", [], "sarajevo.svg", None, "BA-09-sarajevo", "Bosnia and Herzegovina"),
    ("Sofia", [], "sofia.svg", None, "BG-22", "Bulgaria"),
    ("Zagreb", [], "zagreb.svg", None, "HR-21", "Croatia"),
    ("Nicosia", [], "nicosia.svg", None, "CY-01-nicosia", "Cyprus"),
    ("Prague", [], "prague.svg", None, "CZ-PR", "Czech Republic"),
    ("Copenhagen", [], "copenhagen.svg", None, "DK-copenhagen", "Denmark"),
    ("Tallinn", [], "tallinn.svg", None, "EE-784", "Estonia"),
    ("Helsinki", [], "helsinki.svg", None, "FI-helsinki", "Finland"),
    ("Paris", [], "paris.svg", None, "FR-75C", "France"),
    ("Berlin", [], "berlin.svg", None, "DE-BE", "Germany"),
    ("Athens", [], "athens.svg", None, None, "Greece"),  # via EXTRA_URLS / ciscoriordan
    ("Budapest", [], "budapest.svg", None, "HU-budapest", "Hungary"),
    ("Reykjavík", [], "reykjavik.svg", None, "IS-RKV", "Iceland"),
    ("Dublin", [], "dublin.svg", None, "IE-D-dublin", "Republic of Ireland"),
    ("Rome", [], "rome.svg", None, "IT-RM-rome", "Italy"),
    ("Riga", [], "riga.svg", None, "LV-RIX", "Latvia"),
    ("Vaduz", [], "vaduz.svg", None, "LI-11", "Liechtenstein"),
    ("Vilnius", [], "vilnius.svg", None, "LT-VL-vilnius", "Lithuania"),
    ("Luxembourg City", ["Luxembourg"], "luxembourg_city.svg", None, "LU-LU-luxembourg",
     "Luxembourg"),
    ("Valletta", [], "valletta.svg", None, "MT", "Malta"),  # city-state / national
    ("Chișinău", [], "chisinau.svg", None, "MD-CU", "Moldova"),
    ("Monaco", [], "monaco.svg", None, "MC-monaco", "Monaco"),
    ("Podgorica", [], "podgorica.svg", None, "ME-16", "Montenegro"),
    ("Amsterdam", [], "amsterdam.svg", None, "NL-NH-amsterdam", "Netherlands"),
    ("Skopje", [], "skopje.svg", None, "MK-85", "North Macedonia"),
    ("Oslo", [], "oslo.svg", None, "NO-03", "Norway"),
    ("Warsaw", [], "warsaw.svg", None, "PL-14-warsaw", "Poland"),
    ("Lisbon", [], "lisbon.svg", None, "PT-lisbon", "Portugal"),
    ("Bucharest", [], "bucharest.svg", None, "RO-B", "Romania"),
    ("Moscow", [], "moscow.svg", None, "RU-MOW", "Russia"),
    ("San Marino", ["City of San Marino"], "san_marino.svg", None, "SM", "San Marino"),
    ("Belgrade", [], "belgrade.svg", None, "RS-00", "Serbia"),
    ("Bratislava", [], "bratislava.svg", None, "SK-BL-bratislava", "Slovakia"),
    ("Ljubljana", [], "ljubljana.svg", None, "SI-061", "Slovenia"),
    ("Madrid", [], "madrid.svg", None, "ES-MD-madrid", "Spain"),
    ("Stockholm", [], "stockholm.svg", None, "SE-AB-stockholm", "Sweden"),
    ("Bern", [], "bern.svg", None, "CH-BE-bern", "Switzerland"),
    ("Kyiv", ["Kiev"], "kyiv.svg", None, "UA-30", "Ukraine"),
    ("London", [], "london.svg", None, "GB-ENG-london", "United Kingdom"),
    ("Vatican City", [], "vatican_city.svg", None, "VA", "Vatican City"),
]

# Extra non-capital cities per continent (merged with national capitals in main()).
CONTINENT_EXTRAS = {
    "Asia": [
        ("Magnitogorsk", [], "magnitogorsk.svg", None, None, "Russia", "Chelyabinsk Oblast"),
    ],
}

# National capitals outside Europe with Commons SVGs (and a few local aliases).
# Generated by probing Commons; re-probe when expanding coverage.
WORLD_CAPITALS_SEED = json.loads(
    (Path(__file__).resolve().parent / "world_capitals_seed.json").read_text()
)
# Niemela municipal IDs for capitals (avoids Wikimedia rate limits).
CAPITAL_NIEMELA = json.loads(
    (Path(__file__).resolve().parent / "capital_niemela_map.json").read_text()
)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        data = r.read()
        ctype = r.headers.get("Content-Type", "")
    # Accept SVG or raster (some cities only exist as huge Commons PNGs).
    is_svg = b"<svg" in data[:4000].lower() or "svg" in ctype.lower()
    is_raster = ctype.startswith("image/") and "svg" not in ctype
    if not is_svg and not is_raster and not data.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF")):
        raise ValueError(f"not an image ({ctype}, {len(data)} bytes)")
    return data


def write_image(dest: Path, data: bytes):
    """Write image bytes; convert GIF/JPEG → PNG when dest is .png."""
    if dest.suffix.lower() == ".png" and data[:6] in (b"GIF87a", b"GIF89a"):
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(data)).convert("RGBA")
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            dest.write_bytes(buf.getvalue())
            return
        except Exception:
            pass  # fall through: store raw (browser still renders .gif-as-.png poorly)
    dest.write_bytes(data)


def resolve_one(entry):
    name, aliases, basename, hayleox, niemela = entry[0], entry[1], entry[2], entry[3], entry[4]
    dest = OUT / basename
    if dest.exists() and dest.stat().st_size > 50:
        # SVG (incl. <?xml… prolog) or raster both ok once on disk.
        head = dest.read_bytes()[:4000]
        if (b"<svg" in head.lower()
                or dest.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"}):
            return entry, f"images/cities/{basename}"

    errors = []
    if hayleox:
        local = HAYLEOX / "svg" / hayleox
        if local.exists():
            write_image(dest, local.read_bytes())
            return entry, f"images/cities/{basename}"
        try:
            write_image(dest, fetch(f"{JSDELIVR}/{hayleox}"))
            return entry, f"images/cities/{basename}"
        except Exception as e:
            errors.append(f"hayleox:{e}")

    if niemela:
        try:
            write_image(dest, fetch(f"{NIEMELA}/{niemela}.svg"))
            return entry, f"images/cities/{basename}"
        except Exception as e:
            errors.append(f"niemela:{e}")

    if basename in EXTRA_URLS:
        try:
            write_image(dest, fetch(EXTRA_URLS[basename]))
            return entry, f"images/cities/{basename}"
        except Exception as e:
            errors.append(f"extra:{e}")

    # Keep any existing local asset — a transient fetch failure must not wipe it.
    if dest.exists() and dest.stat().st_size > 50:
        return entry, f"images/cities/{basename}"
    print(f"  miss {name}" + (f": {'; '.join(errors)[:160]}" if errors else ""), file=sys.stderr)
    return entry, None


def with_country(entry, country):
    """Ensure gather tuple has host-nation country at index 5 (preserve state at 6)."""
    name, aliases, basename, hayleox, niemela = entry[:5]
    state = entry[6] if len(entry) > 6 else None
    existing = entry[5] if len(entry) > 5 else None
    return (name, aliases, basename, hayleox, niemela, existing or country, state)


def dedupe_entries(*groups):
    """Merge entry lists; first occurrence of a city name wins."""
    seen, out = set(), []
    for group in groups:
        for e in group:
            if e[0] in seen:
                continue
            seen.add(e[0])
            out.append(e)
    return out


def north_american_extras():
    """U.S. state capitals + large U.S./Canadian cities."""
    us_caps = [with_country(e, "United States") for e in US_STATE_CAPITALS]
    return dedupe_entries(us_caps, US_MUNICIPALITIES, CANADIAN_MUNICIPALITIES)


def gather(entries, workers=12):
    OUT.mkdir(parents=True, exist_ok=True)
    got, missing = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(resolve_one, e) for e in entries]
        for fut in as_completed(futs):
            entry, path = fut.result()
            (got if path else missing).append((entry, path) if path else entry[0])
    if got and isinstance(got[0], tuple):
        got.sort(key=lambda x: x[0][0])
    return got, missing


def category(cat_id, name, country, pairs, *, continent=None):
    flags = []
    for entry, path in pairs:
        f = {"name": entry[0], "image": path}
        if entry[1]:
            f["aliases"] = entry[1]
        if q := quiz_image(path):
            f["quizImage"] = q
        if len(entry) > 5 and entry[5]:
            f["country"] = entry[5]
        state = entry[6] if len(entry) > 6 else None
        if not state:
            state = state_from_niemela(entry[4])
        if state:
            f["state"] = state
        if continent:
            f["continent"] = continent
        flags.append(f)
    return {"id": cat_id, "name": name, "group": "municipal", "country": country, "flags": flags}


def world_capital_entries(continent):
    """Build gather() tuples for one continent from world_capitals_seed.json."""
    out = []
    for row in WORLD_CAPITALS_SEED:
        if row["continent"] != continent:
            continue
        niemela = CAPITAL_NIEMELA.get(row["basename"])
        # (name, aliases, basename, hayleox, niemela[, country[, state]])
        out.append((row["name"], [], row["basename"], None, niemela, row["country"]))
    return out


# (continent, id-slug, category label)
CONTINENT_META = (
    ("Africa", "african", "African municipalities"),
    ("Asia", "asian", "Asian municipalities"),
    ("Europe", "european", "European municipalities"),
    ("North America", "north-american", "North American municipalities"),
    ("South America", "south-american", "South American municipalities"),
    ("Oceania", "oceanian", "Oceanian municipalities"),
)


def continent_entries(continent):
    """National capitals + any extras for one continent (deduped by city name)."""
    if continent == "Europe":
        caps = list(EUROPEAN_CAPITALS)
    else:
        caps = world_capital_entries(continent)
    extras = list(CONTINENT_EXTRAS.get(continent, []))
    if continent == "North America":
        extras = north_american_extras() + extras
    return dedupe_entries(caps, extras)


def main():
    cats = []
    for cont, slug, cat_name in CONTINENT_META:
        print(f"{cat_name}…", file=sys.stderr)
        got, miss = gather(continent_entries(cont))
        if miss:
            print(f"  no flag: {', '.join(miss)}", file=sys.stderr)
        if got:
            cats.append(category(f"{slug}-municipalities", cat_name, cont, got,
                                 continent=cont))
            print(f"  {len(got)} flags", file=sys.stderr)
    write_data_file("cities.js", "scripts/scrape_cities.py", cats)


if __name__ == "__main__":
    main()
