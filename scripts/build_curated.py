#!/usr/bin/env python3
"""Build data/curated.js from the reviewed candidate sets in data/candidates/*.json.

scrape_candidates.py scrapes and stages; this script holds the decisions the user approved
after review (drops, merges, renames, shared records) and writes the categories the app loads:

- pre20-former-unrecognized (extends the category of the same id in historical.js)
- boer-republics (and the other Special Topical Groupings): every entry is a *shared record* (`ref`)
  pointing at the flag's own category, so it has one id and one score.
- micronations, stateless-peoples: the Non-Territorial Miscellanea group. Peoples whose flag is
  already in the app are shared records too, with the people's name added as an alias.

It also writes data/candidates/armed-groups-parties.json (staged only, not loaded by the app).

Usage: python3 scripts/build_curated.py
"""
import json
import re
from pathlib import Path

from flaglib import DATA_DIR, ROOT, quiz_image, write_data_file

CAND = DATA_DIR / "candidates"


def slug(s):
    import unicodedata
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def load(set_id):
    return json.loads((CAND / f"{set_id}.json").read_text())


def img(folder, file):
    path = f"images/{folder}/{file.replace(' ', '_')}"
    if not (ROOT / path).exists():
        raise SystemExit(f"missing image: {path}")
    return path


def years(date):
    ys = [int(y) for y in re.findall(r"\b(1[0-9]{3})\b", date or "")]
    return [[min(ys), max(ys)]] if ys else None


def flag(name, files, *, aliases=(), **extra):
    """files: list of (image path, variant label). First one is the main flag."""
    variants = [{"label": label, "image": path,
                 **({"quizImage": q} if (q := quiz_image(path)) else {})} for path, label in files]
    return {
        "name": name,
        **({"aliases": list(aliases)} if aliases else {}),
        "image": variants[0]["image"],
        **({"quizImage": variants[0]["quizImage"]} if "quizImage" in variants[0] else {}),
        **({"variants": variants} if len(variants) > 1 else {}),
        **{k: v for k, v in extra.items() if v is not None},
    }


# ---------------------------------------------------------------- pre-1900 unrecognized

PRE20_DROP = {
    "Griqualand West",             # showed Griqualand East's flag
    "Republic of Texas|1819",      # showed Spain's flag
    "Republic of Lijdensrust",     # showed Imperial Germany's flag; real flag unknown
    "United Provinces of Central Italy",  # flew the plain Italian tricolour (already in app)
    "Republic of Pirates",         # no state flag; Jolly Roger never adopted as one
    "Eastern Hungarian Kingdom",   # John I's personal banner
    "Peruvian Republic",           # just Peru's national flag of the time
    "Klein Vrystaat",              # same flag as the South African Republic (Vierkleur)
    # merged into other entries below
    "South Carolina", "Free State of Mariquita", "Second Republic of Venezuela",
    "Third Republic of Venezuela",
}
PRE20_RENAME = {
    "Islands of Refreshment (Tristan da Cunha)": "Islands of Refreshment",
    "Republic of Stellaland": "Stellaland",
    "Roman Republic|1798–1799": "Roman Republic of 1798",
    "Roman Republic|1849–1850": "Roman Republic of 1849",
    "American Confederation of Venezuela": "Venezuelan Republic",
}
PRE20_ALIASES = {
    "Republic of Baja California": ["Republic of Sonora"],
    "Nieuwe Republiek": ["New Republic"],
}
# Extra flag versions for merged entities: name -> [(folder file, label), ...] (main first).
PRE20_VARIANTS = {
    "Stellaland": [("First flag of Stellaland.svg", "1882–1883"), ("Flag of Stellaland.svg", "1883–1885")],
    "Venezuelan Republic": [("Flag of Venezuela (1811).svg", "First Republic, 1811–1812"),
                            ("Flag of Venezuela (1811–1836, no coat of arms).svg", "Second Republic, 1813–1814"),
                            ("Bandera de la Tercera República de Venezuela, 1817-1819.svg", "Third Republic, 1817–1819")],
    "United Provinces of New Granada": [("Flag of New Granada (1811-1814).svg", "1811–1814"),
                                        ("Flag of New Granada (1814-1816).svg", "1814–1816")],
    "Kingdom of Bora Bora": [("Flag of Bora Bora.svg", "1847–1888"),
                             ("Flag of the Kingdom of Bora Bora (1837-1842).svg", "1837–1842")],
}
PRE20_DATES = {"Venezuelan Republic": "1811–1819", "Palmetto Republic": "1860–1861"}
# Additions not on the scraped list (Boer republics).
PRE20_EXTRA = [
    {"name": "Natalia Republic", "file": "Flag of Natalia Republic.svg", "date": "1839–1843",
     "region": "Africa"},
    {"name": "Republic of Goshen", "file": "Flag of the Republic of Goshen.svg", "date": "1882–1883",
     "region": "Africa"},
    {"name": "Republic of West Florida", "file": "West Florida Flag.svg", "date": "1810",
     "region": "North America"},
]
AMERICAS_SOUTH = {"Venezuelan Republic", "United Provinces of New Granada", "Free Province of Guayaquil",
                  "Protectorate of Peru", "State of Buenos Aires", "Republic of Independent Guyana"}


def pre20():
    out = []
    for e in load("pre20-unrecognized") + PRE20_EXTRA:
        if not e.get("file") or e.get("duplicate"):
            continue
        key = f"{e['name']}|{e.get('date')}"
        if e["name"] in PRE20_DROP or key in PRE20_DROP:
            continue
        name = PRE20_RENAME.get(key) or PRE20_RENAME.get(e["name"]) or e["name"]
        region = e.get("region")
        continent = region if region != "Americas" else (
            "South America" if name in AMERICAS_SOUTH else "North America")
        files = [(img("historical", f), label) for f, label in PRE20_VARIANTS.get(name, [])] \
            or [(img("historical", e["file"]), "")]
        out.append(flag(name, files, aliases=PRE20_ALIASES.get(name, ()), continent=continent,
                        existed=years(PRE20_DATES.get(name) or e.get("date")),
                        home="unrecognized-states"))
    return sorted(out, key=lambda f: f["name"])


BOER = [
    "former-states/orange-free-state", "former-states/south-african-republic",
    "pre20-former-unrecognized/natalia-republic", "pre20-former-unrecognized/stellaland",
    "pre20-former-unrecognized/republic-of-goshen", "pre20-former-unrecognized/nieuwe-republiek",
    "pre20-former-unrecognized/griqualand-east",  # Griqua, honorary Boer republic
]

# ---------------------------------------------------------------- micronations

MICRO_DROP = {
    "Islands of Refreshment",       # lives in pre-1900 unrecognized states
    "Principality of Marlborough",  # just flew Australia's flag
    # No thing in a place: online, paper or purely conceptual claims (cut 2026-12-16).
    "Federated States of Gapla", "Nova Roma", "Holy Empire of Reunion",
    "Grand Duchy of Flandrensis", "Grand Duchy of Westarctica", "Kingdom of EnenKio",
    "Nation of Celestial Space", "Republic of Morac-Songhrati-Meads",
    "Principality of Freedonia", "Aerican Empire", "Sunda Democratic Empire",
    "Kingdom of Talossa", "Elgaland-Vargaland", "Ambulatory Free States of Obsidia",
    "Nutopia", "Space Kingdom of Asgardia", "Principality of Trinidad", "Glacier Republic",
    "Sovereign Humanitarian Mission State of Aeterna Lucia",  # real land, never marked as its own
    "Sovereign State of Forvik",    # no usable flag image: only a 432px GIF exists anywhere
}
HOST_FIX = {"Tanganyika": "Tanzania", "Other": None, "Antarctica": None}
# The list says "Other" for these; place them where they're based or claim.
MICRO_CONTINENT = {
    "Aerican Empire": "North America", "Empire of Austenasia": "Europe",
    "Elgaland-Vargaland": "Europe", "Free Republic of Liberland": "Europe",
    "Kingdom of Talossa": "North America", "Nutopia": "North America",
    "Nation of Celestial Space": "North America", "Republic of Morac-Songhrati-Meads": "Asia",
}


def sovereign_continents():
    js = (DATA_DIR / "sovereign-states.js").read_text()
    body = js[js.index("push(") + 5: js.rindex(");")]
    cats = json.loads(f"[{body}]")
    return {f["name"]: f["continent"] for c in cats for f in c["flags"]}


# Sharp replacements for blurry rasters (traced with scripts/trace_flag.py, hand-drawn,
# or the proper SVG from Commons).
MICRO_IMAGE = {f: f"images/micronations/{new}" for f, new in {
    "Flag_of_Kugelmugel_in_Austria.png": "Flag_of_Kugelmugel.svg",
    "L'Anse-Saint-Jean_bayrağı.png": "Flag_of_L'Anse-Saint-Jean.svg",
    "Islandia-2.png": "Flag_of_Islandia.svg",
    "Flag_of_Montmartre_(Micronation).png": "Flag_of_the_Republic_of_Montmartre.svg",
    "Rfw_neu.png": "Flag_of_the_Republik_Freies_Wendland.svg",
    "Zaqistan_flag.png": "Flag_of_Zaqistan.svg",
}.items()}


def micronations():
    cont = sovereign_continents()
    out = []
    for e in load("micronations"):
        if not e.get("image") or e.get("duplicate") or e["name"] in MICRO_DROP:
            continue
        loc = e.get("location")
        host = HOST_FIX.get(loc, loc)
        image = e["image"]
        if image.endswith("Flag_of_Liberland.svg"):  # rasterized: the SVG embedded 178 PNGs (1 MB)
            image = image[:-4] + ".png"
        image = MICRO_IMAGE.get(image.rsplit("/", 1)[1], image)
        out.append(flag(e["name"], [(image, "")], country=host,
                        continent=MICRO_CONTINENT.get(e["name"]) or cont.get(host)
                        or ("Antarctica" if loc == "Antarctica" else None),
                        status=e.get("status")))
    return sorted(out, key=lambda f: f["name"])


# ---------------------------------------------------------------- stateless peoples

STATELESS_DROP = {
    # fake, conjectural or proposal flags
    "Ryukyuans (Okinawans)", "Shanghainese", "Cantonese", "Zulu people",
    # colonial government flags
    "Macanese people",
    # wrong subject
    "Lombard people", "Camba", "Oron",
}
ARMED_OR_PARTY = {
    "Oromo people", "Assamese people", "Kashmiri people", "Karen (Kayin)", "Jumma people",
    "Palaung (Ta'ang)", "Pa-O", "Iraqi Turkmen people", "Chams", "Sikhs",
}
# People already flown by a record in the app: shared record + the people's name as alias.
STATELESS_SHARED = {
    "Tamils": ("former-unrecognized/tamil-eelam", "Tamils"),
    "Kurds": ("unrecognized-states/kurdistan-region", "Kurds"),
    "Igbo people": ("former-unrecognized/biafra", "Igbo"),
    "Uyghur people": ("former-unrecognized/east-turkestan", "Uyghurs"),
    "Catalans": ("former-unrecognized/catalan-republic", "Catalans"),
    "Riffian people": ("former-unrecognized/republic-of-the-rif", "Riffians"),
    "Chechens": ("former-unrecognized/chechen-republic-of-ichkeria", "Chechens"),
    "Tuareg people": ("former-unrecognized/azawad", "Tuareg"),
    "Sahrawi people": ("limited-recognition/sahrawi-arab-democratic-republic", "Sahrawis"),
    "Faroese people": ("dependent-territories/faroe-islands", "Faroese"),
    "Tibetan people": ("former-unrecognized/tibet", "Tibetans"),
    "Hongkongers": ("dependent-territories/hong-kong", "Hongkongers"),
}
STATELESS_NAME = {
    "Oromo people": "Oromo", "Yoruba people": "Yoruba", "Romani people": "Romani",
    "Kongo people": "Kongo", "Maya peoples": "Maya", "Baloch people": "Baloch",
    "Kashmiri people": "Kashmiris", "Moro people": "Moro", "Hmong people": "Hmong",
    "Arakanese (Rakhine)": "Arakanese", "Scottish people": "Scots", "Karen (Kayin)": "Karen",
    "Kabyle people": "Kabyles", "Naga peoples": "Naga", "Welsh people": "Welsh",
    "Kachin people": "Kachin", "Meitei people": "Meitei", "Aragonese people": "Aragonese",
    "Sardinian people": "Sardinians", "Palaung (Ta'ang)": "Palaung", "Karenni (Kayah)": "Karenni",
    "Māori people": "Māori", "Ogoni people": "Ogoni", "Hawaiian people": "Native Hawaiians",
    "Corsican people": "Corsicans", "Cornish people": "Cornish", "Sami people": "Sámi",
    "Ladin people": "Ladins", "Savoyard people": "Savoyards", "Venetian people": "Venetians",
    "Assamese people": "Assamese", "Iraqi Turkmen people": "Iraqi Turkmen",
    "Jumma people": "Jumma",
}
STATELESS_FILE_FIX = {"Sardinian people": "Flag of Sardinia, Italy.svg"}  # current flag, not 1950–99


def stateless():
    canon, refs, armed = [], [], []
    for e in load("stateless-peoples"):
        n = e["name"]
        if n in STATELESS_SHARED:
            ref, alias = STATELESS_SHARED[n]
            refs.append({"ref": ref, "aliases": [alias]})
            continue
        if not e.get("image") or e.get("duplicate") or n in STATELESS_DROP:
            continue
        name = STATELESS_NAME.get(n, n)
        continent = e.get("continent") if e.get("continent") in (
            "Africa", "Asia", "Europe", "North America", "South America", "Oceania") else None
        if n in ARMED_OR_PARTY:
            armed.append({**e, "name": name, "people": n})
            continue
        image = img("stateless-peoples", STATELESS_FILE_FIX[n]) if n in STATELESS_FILE_FIX else e["image"]
        canon.append(flag(name, [(image, "")], continent=continent))
    return sorted(canon, key=lambda f: f["name"]) + refs, armed


# ---------------------------------------------------------------- sister republics
# French revolutionary client republics. Cut: Tiberina (flew France's flag), Pescara (used the
# Parthenopean flag), Bolognese (no flag known; the scraped file was a map), Parthenopean (= Romania),
# Cisalpine / Transpadane / Cisrhenian (= Italy). Ligurian kept Genoa's flag -> shared record.

SISTER = [
    ("Subalpine Republic", "Flag_of_the_Subalpine_Republic.svg", [[1798, 1799], [1800, 1802]],
     ["Piedmontese Republic"]),
    ("Republic of Alba", "Flag_of_the_Republic_of_Alba.svg", [[1796, 1796]], []),
    ("Anconine Republic", "Flag_of_the_Repubblica_Anconitana.svg", [[1797, 1798]], []),
    ("Italian Republic", "Flag_of_the_Italian_Republic_(1802).svg", [[1802, 1805]], []),
    ("Cispadane Republic", "Flag_of_the_Cispadane_Republic.svg", [[1796, 1797]], []),
    ("Republic of Crema", "Flag_of_the_Repubblica_Cremasca.svg", [[1797, 1797]], []),
    ("Republic of Liège", "LuikVlag.svg", [[1789, 1791]], []),
    ("Batavian Republic", "Flag_of_the_Batavian_Republic.svg", [[1795, 1806]], []),
    ("Irish Republic of 1798", "Green_harp_flag_of_Ireland.svg", [[1798, 1798]], []),
    ("Helvetic Republic", "Flag_of_the_Helvetic_Republic_(German).svg", [[1798, 1803]], []),
    ("Republic of Valais", "CHE_Valais_1802_Flag.svg", [[1802, 1810]], []),
]
SISTER_REFS = [
    {"ref": "pre20-former-unrecognized/roman-republic-of-1798"},
    {"ref": "pre20-former-unrecognized/state-of-lucca"},
    {"ref": "pre20-former-states/republic-of-genoa", "aliases": ["Ligurian Republic"]},
]


def sister_republics():
    """Records for Historical > Prior to 20th century > Former states (their natural home),
    plus the refs for the Sister Republics of the French Revolution STG."""
    records = [flag(name, [(img("historical", f), "")], aliases=aliases, continent="Europe",
                    existed=existed, home="sovereign-states",
                    formerIds=[f"pre20-sister-republics/{slug(name)}"])
               for name, f, existed, aliases in SISTER]
    refs = [{"ref": f"pre20-former-states/{slug(r['name'])}"} for r in records] + SISTER_REFS
    return sorted(records, key=lambda f: f["name"]), refs


# ---------------------------------------------------------------- post-WWI additions
# 20th-century records staged in data/candidates/post-wwi.json and extras.json, reviewed 2026-12.
# (name, image, existed, continent, natural-home category, home, sovereign, aliases)
POSTWWI_NEW = [
    ("Belarusian Democratic Republic", "Flag_of_Belarus_(1918,_1991–1995).svg", [[1918, 1919]],
     "Europe", "former-unrecognized", "unrecognized-states", None, ["Belarusian People's Republic"]),
    ("Democratic Republic of Georgia", "Flag_of_Georgia_(1918–1921,_4-5).svg", [[1918, 1921]],
     "Asia", "former-states", "sovereign-states", None, []),
    ("Azerbaijan Democratic Republic", "Flag_of_the_Democratic_Republic_of_Azerbaijan_(1918).svg",
     [[1918, 1920]], "Asia", "former-states", "sovereign-states", None, []),
    ("Bukharan People's Soviet Republic", "Flag_of_the_Bukharan_People's_Soviet_Republic.svg",
     [[1920, 1924]], "Asia", "former-states", "sovereign-states", None, []),
    ("Khorezm People's Soviet Republic", "Flag_of_Khiva_1920-1923.svg", [[1920, 1924]],
     "Asia", "former-states", "sovereign-states", None, []),
    ("Republic of Central Lithuania", "Flag_of_Central_Lithuania_1920.svg", [[1920, 1922]],
     "Europe", "former-unrecognized", "unrecognized-states", None, ["Central Lithuania"]),
    ("Rhenish Republic", "Flag_of_the_Rhenish_Republic.svg", [[1923, 1924]],
     "Europe", "former-unrecognized", "unrecognized-states", None, []),
    ("Commune of the Working People of Estonia", "Flag_of_the_Estonian_Workers'_Commune_(1918-1919).svg",
     [[1918, 1919]], "Europe", "former-unrecognized", "unrecognized-states", None,
     ["Estonian Workers' Commune"]),
    ("Free State of Bottleneck", "Flag_of_the_Free_State_of_Bottleneck.svg", [[1919, 1923]],
     "Europe", "former-unrecognized", "unrecognized-states", None, []),
    ("Memel Territory", "Flag_of_the_Klaipėda_Region.svg", [[1920, 1923]],
     "Europe", "former-dependent-territories", "dependent-territories", "Allied Powers",
     ["Klaipėda Region", "Memelland"]),
    ("Territory of the Saar Basin", "Flag_of_Saar_1920-1935.svg", [[1920, 1935]],
     "Europe", "former-dependent-territories", "dependent-territories", "League of Nations",
     ["Saar Basin"]),
    ("Neutral Moresnet", "Flag_of_Moresnet.svg", [[1816, 1920]],
     "Europe", "former-dependent-territories", "dependent-territories", "Prussia and Belgium", []),
    ("Italian Regency of Carnaro", [("Labaro_Reggenza_Italiana_del_Carnaro.svg", "Gonfalon"),
                                    ("Ensign_of_the_Regency_of_Carnaro_(1920).svg", "War ensign")],
     [[1920, 1920]], "Europe", "former-unrecognized", "unrecognized-states", None,
     ["Regency of Carnaro"]),
    ("Centrocaspian Dictatorship", "Flag_of_the_Centrocaspian_Dictatorship.svg", [[1918, 1918]],
     "Asia", "former-unrecognized", "unrecognized-states", None, []),
    ("South-West Caucasian Republic", "Flag_of_the_South-West_Caucasian_Republic.svg", [[1918, 1919]],
     "Asia", "former-unrecognized", "unrecognized-states", None, []),
    ("Lemko-Rusyn Republic", "Flag_of_the_Lemko_Republic.svg", [[1918, 1920]],
     "Europe", "former-unrecognized", "unrecognized-states", None, ["Lemko Republic"]),
]


def postwwi_new():
    """{category id: [records]} for the natural homes, plus refs for the Post-WWI STG."""
    by_cat = {}
    for name, f, existed, continent, cat, home, sovereign, aliases in POSTWWI_NEW:
        files = [(img("historical", x), label) for x, label in f] if isinstance(f, list) \
            else [(img("historical", f), "")]
        by_cat.setdefault(cat, []).append(flag(name, files, aliases=aliases,
                                                continent=continent, existed=existed, home=home,
                                                sovereign=sovereign))
    refs = [f"{cat}/{slug(name)}" for name, _, _, _, cat, *_ in POSTWWI_NEW]
    return by_cat, refs


# ---------------------------------------------------------------- other STG lists
# Special Topical Groupings: flat themed lists of records that live in their natural homes.

BANTUSTANS = ["former-unrecognized/transkei", "former-unrecognized/bophuthatswana",
              "former-unrecognized/venda", "former-unrecognized/ciskei"]

POST_WWI = [f"former-unrecognized/{s}" for s in (
    "alash-autonomy", "far-eastern-republic", "green-ukraine", "kingdom-of-kurdistan",
    "persian-socialist-soviet-republic", "siberian-republic",
    "transcaucasian-democratic-federative-republic", "turkestan-autonomy",
    "republic-of-alsace-lorraine", "crimean-people-s-republic", "don-republic", "free-territory",
    "galician-soviet-socialist-republic", "hungarian-soviet-republic", "idel-ural-state",
    "kuban-people-s-republic", "moldavian-democratic-republic", "soviet-republic-of-naissaar",
    "north-caucasian-emirate", "republic-of-north-ingria",
    "mountainous-republic-of-the-northern-caucasus", "republic-of-uhtua")] + [
    "former-states/free-state-of-fiume", "former-dependent-territories/free-city-of-danzig"]

FRANCOPHONE = ["acadians", "franco-ontarians", "fransaskois", "franco-manitoban",
               "franco-columbian", "franco-albertans", "franco-yukonnais", "franco-newfoundlander",
               "franco-tenois", "franco-nunavois"]


# ---------------------------------------------------------------- pride flags
# Staged in data/candidates/pride.json. Only entries marked "keep" go live.
# staged name -> (name in the app, aliases)
PRIDE_NAME = {
    "Gilbert Baker": ("Original Rainbow", ["Gilbert Baker"]),
    "Rainbow": ("Rainbow", ["Gay and Lesbian Kingdom of the Coral Sea Islands", "Gay Pride"]),
    "Labrys Lesbian": ("Labrys Lesbian", ["Labrys"]),
    "Gay Men": ("Gay Men", ["MLM"]),
    "Graysexual": ("Graysexual", ["Gray Asexual"]),
    "Aroace": ("Aroace", ["Aromantic Asexual"]),
    "Transgender": ("Transgender", ["Trans"]),
    "Bear": ("Bear", ["Bear Brotherhood"]),
    "Rubber": ("Rubber", ["Latex"]),
    "Straight Ally": ("Straight Ally", ["Ally"]),
    "South Africa": ("South African Pride", []),
    "United States": ("American Pride", []),
    "Canada": ("Canadian Pride", []),
    "Brazil": ("Brazilian Pride", []),
    "Philadelphia": ("Philadelphia Pride", []),
    "Queer People of Color": ("Queer People of Color", ["QPOC"]),
    "Pink Union Jack": ("Pink Union Jack", ["Pink Jack"]),
}
CORAL_SEA = "gay-and-lesbian-kingdom-of-the-coral-sea-islands"


def pride():
    out, poly, jewish = [], {}, {}
    for e in load("pride"):
        if not e["proposal"].startswith("keep"):
            continue
        image = e.get("image")
        if e["name"] == "Rainbow":
            image = "images/micronations/Gay_Pride_Flag.svg"
        if not image:
            print(f"  pride: {e['name']} has no image yet, left out")
            continue
        if e["name"].startswith("Polyamory"):
            poly[e["date"]] = image
            continue
        if e["name"] in ("Jewish", "Israel"):  # both flown by Jewish marchers: one entry, two designs
            jewish[e["name"]] = image
            continue
        name, aliases = PRIDE_NAME.get(e["name"], (e["name"], []))
        out.append(flag(name, [(image, "")], aliases=aliases, section=e["region"],
                        formerIds={"Rainbow": [f"micronations/{CORAL_SEA}"],
                                   "Philadelphia Pride": ["pride/philadelphia"]}.get(name)))
    out.append(flag("Polyamory", [(poly["2022"], "2022"), (poly["1995"], "1995")],
                    aliases=["Polyamorous"], section="Community"))
    out.append(flag("Jewish Pride", [(jewish["Jewish"], "Rainbow"), (jewish["Israel"], "White")],
                    aliases=["Israeli Pride"], section="National & local"))
    return sorted(out, key=lambda f: f["name"])


def main():
    stateless_flags, armed = stateless()
    sister_records, sister_refs = sister_republics()
    new20, new20_refs = postwwi_new()
    names20 = {"former-states": "Former states", "former-unrecognized": "Former unrecognized states",
               "former-dependent-territories": "Former dependent territories"}
    write_data_file("curated.js", "scripts/build_curated.py", [
        {"id": "pre20-former-unrecognized", "name": "Former unrecognized states", "group": "historical",
         "era": "prior-to-twentieth-century", "flags": pre20()},
        # Merged into historical.js's category of the same id.
        {"id": "pre20-former-states", "name": "Former states", "group": "historical",
         "era": "prior-to-twentieth-century", "flags": sister_records},
        # Merged into historical.js's 20th-century categories of the same ids.
        *[{"id": cat, "name": names20[cat], "group": "historical", "era": "twentieth-century",
           "flags": sorted(recs, key=lambda f: f["name"])} for cat, recs in new20.items()],
        # Special Topical Groupings (ids kept from before the re-org so run counts carry over).
        {"id": "boer-republics", "name": "Boer Republics", "group": "special",
         "flags": [{"ref": r} for r in BOER]},
        {"id": "bantustans", "name": "Bantustans", "group": "special",
         "flags": [{"ref": r} for r in BANTUSTANS]},
        {"id": "stg-canadian-francophone-communities", "name": "Francophone communities of Canada",
         "group": "special",
         "flags": [{"ref": f"canadian-francophone-communities/{s}"} for s in FRANCOPHONE]},
        {"id": "pre20-sister-republics", "name": "Sister Republics of the French Revolution",
         "group": "special", "flags": sister_refs},
        {"id": "post-wwi-ephemera", "name": "Post-WWI and Russian Revolutionary Ephemera",
         "group": "special", "flags": [{"ref": r} for r in POST_WWI + new20_refs]},
        {"id": "stg-pride", "name": "Pride", "group": "special",
         "flags": [{"ref": f"pride/{slug(f['name'])}"} for f in pride()]},
        {"id": "micronations", "name": "Micronations", "group": "non-territorial",
         "flags": [{"ref": "pride/rainbow", "status": "former", "continent": "Oceania"}
                   if slug(f["name"]) == CORAL_SEA else f for f in micronations()]},
        {"id": "stateless-peoples", "name": "Stateless peoples", "group": "non-territorial",
         "flags": stateless_flags},
        {"id": "pride", "name": "Pride", "group": "non-territorial", "flags": pride()},
    ])
    (CAND / "armed-groups-parties.json").write_text(json.dumps(armed, indent=2, ensure_ascii=False) + "\n")
    print(f"armed groups / parties (staged only): {len(armed)}")


if __name__ == "__main__":
    main()
