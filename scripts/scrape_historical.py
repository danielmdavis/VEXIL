#!/usr/bin/env python3
"""Scrape the Historical group into data/historical.js.

Two eras under Historical in the quiz/gallery tree:

- Twentieth century: polities that still existed after 1900 (Commons extinct-states gallery
  plus Wikipedia historical unrecognized states).
- Prior to twentieth century: polities that ended before 1900.

Within each era, categories are:

- Former states: independent sovereigns.
- Former dependent territories: protectorates, free cities, dominions, etc.
- Former subnational units: e.g. German Empire member states (20th century only also has
  Soviet republics as their own category).
- Soviet republics live in Former subnational units (their natural home) and are also
  listed in the "Soviet Republics" Special Topical Grouping.
- Former unrecognized states: recognised by few or no states.
- Proto-American Variants (prior to twentieth century only): Revolutionary War-era
  Stars and Stripes variants. Flags rather than polities, so they have no `home`.

Each flag records:
- `existed`: [start, end] year periods, kept for filtering by decade later.
- `home`: where it joins when "Mix in Historical" is on.
  - sovereign-states: Countries.
  - dependent-territories, with `sovereign`.
  - limited-recognition: recognised by at least one established state.
  - unrecognized-states: otherwise.
  - subnational, with `country` (e.g. Soviet republics → Subnational Units).
- For polities with several flags, `files` lists them newest first with the years each was used.
- Moved flags keep `formerIds` pointing at former-states/… so progress migrates.

Left out on purpose: polities whose flag matches one already in the app (Czechoslovakia, the
West Ukrainian People's Republic, the Empire of Japan) and micronations (Tavolara).

Run scripts/censor_flags.py first so the quiz versions with the polity's name hidden exist.

Usage: python3 scripts/scrape_historical.py   (requires beautifulsoup4)
"""
import sys

from flaglib import download_images, infobox_flag, quiz_image, slug, write_data_file

COUNTRY, DEPENDENCY = "sovereign-states", "dependent-territories"
LIMITED, UNRECOGNIZED = "limited-recognition", "unrecognized-states"
SUBNATIONAL = "subnational"

ERA_20 = "twentieth-century"
ERA_PRE = "prior-to-twentieth-century"


def p(name, continent, existed, home, file=None, aliases=(), sovereign=None, files=None, title=None,
      country=None):
    return {"name": name, "continent": continent, "existed": existed, "home": home, "file": file,
            "aliases": list(aliases), "sovereign": sovereign, "files": files, "title": title,
            "country": country}


FORMER_STATES = [
    # Africa
    p("Orange Free State", "Africa", [[1854, 1902]], COUNTRY, "Flag of the Orange Free State.svg"),
    p("South African Republic", "Africa", [[1852, 1877], [1881, 1902]], COUNTRY,
      "Flag of Transvaal.svg", ["Transvaal", "Transvaal Republic", "ZAR"]),
    p("Tanganyika", "Africa", [[1961, 1964]], COUNTRY, "Flag of Tanganyika (1961–1964).svg"),
    p("People's Republic of Zanzibar", "Africa", [[1964, 1964]], COUNTRY,
      "Flag of Zanzibar (January-April 1964).svg", ["Zanzibar"]),
    # Americas
    p("Dominion of Newfoundland", "North America", [[1907, 1949]], COUNTRY,
      "Flag of Newfoundland (1904–1949).svg", ["Newfoundland"]),
    # Asia
    p("Emirate of Jabal Shammar", "Asia", [[1836, 1921]], COUNTRY, "Flag of the Emirate of Ha'il.svg",
      ["Jabal Shammar", "Emirate of Ha'il", "Ha'il"]),
    p("Kingdom of Hejaz", "Asia", [[1916, 1925]], COUNTRY, aliases=["Hejaz", "Hijaz"],
      files=[("Flag of Hejaz (1920).svg", "1920–1925"), ("Flag of Hejaz (1917).svg", "1917–1920")]),
    p("Sultanate of Nejd", "Asia", [[1921, 1926]], COUNTRY, "Flag of Nejd (1921).svg",
      ["Nejd", "Najd"]),
    p("Qing dynasty", "Asia", [[1644, 1912]], COUNTRY, "Flag of China (1889–1912).svg",
      ["Qing", "Qing China", "Qing Empire", "Great Qing"]),
    p("South Vietnam", "Asia", [[1955, 1975]], COUNTRY, "Flag of South Vietnam.svg",
      ["Republic of Vietnam"]),
    p("South Yemen", "Asia", [[1967, 1990]], COUNTRY, "Flag of South Yemen.svg",
      ["People's Democratic Republic of Yemen"]),
    p("United Arab Republic", "Asia", [[1958, 1971]], COUNTRY,
      "Flag of the United Arab Republic (1958–1971), Flag of Syria (1980–2024).svg", ["UAR"]),
    # Europe
    p("East Germany", "Europe", [[1949, 1990]], COUNTRY, "Flag of East Germany.svg",
      ["German Democratic Republic", "GDR", "DDR"]),
    p("Free State of Fiume", "Europe", [[1920, 1924]], COUNTRY, "Flag of the Free State of Fiume.svg",
      ["Fiume"]),
    p("Second Spanish Republic", "Europe", [[1931, 1939]], COUNTRY, "Flag of Spain (1931–1939).svg",
      ["Spanish Republic"]),
    # The union had no single flag: each kingdom flew its own with the union mark.
    p("Sweden-Norway", "Europe", [[1814, 1905]], COUNTRY,
      aliases=["United Kingdoms of Sweden and Norway"],
      files=[("Swedish civil ensign (1844–1905).svg", "Sweden, 1844–1905"),
             ("Norge-Unionsflagg-1844.svg", "Norway, 1844–1899")]),
    p("Soviet Union", "Europe", [[1922, 1991]], COUNTRY, "Flag of the Soviet Union.svg",
      ["USSR", "U.S.S.R.", "Union of Soviet Socialist Republics"]),
    p("Kingdom of Yugoslavia", "Europe", [[1918, 1941]], COUNTRY,
      "Flag of Yugoslavia (1918–1941).svg", ["Yugoslavia"]),
    p("Socialist Federal Republic of Yugoslavia", "Europe", [[1945, 1992]], COUNTRY,
      "Flag of Yugoslavia (1946-1992).svg", ["SFR Yugoslavia", "SFRY", "Yugoslavia"]),
]

# Protectorates, free cities, dominions, and other non-sovereign historical polities.
FORMER_DEPENDENT_TERRITORIES = [
    # Africa
    p("Ashanti Empire", "Africa", [[1701, 1901]], DEPENDENCY, "Flag of Ashanti.svg",
      ["Ashanti", "Asante", "Asante Empire"], "United Kingdom"),
    p("Union of South Africa", "Africa", [[1910, 1961]], DEPENDENCY,
      "Flag of South Africa (1928–1994, dark colors).svg", sovereign="United Kingdom"),
    p("Sultanate of Zanzibar", "Africa", [[1856, 1964]], DEPENDENCY,
      "Flag of the Sultanate of Zanzibar (1963).svg", ["Zanzibar"], "United Kingdom"),
    # Americas
    p("Saint Christopher-Nevis-Anguilla", "North America", [[1882, 1983]], DEPENDENCY,
      "Flag of Saint Christopher-Nevis-Anguilla.svg",
      ["Saint Kitts-Nevis-Anguilla", "St Kitts-Nevis-Anguilla"], "United Kingdom"),
    p("West Indies Federation", "North America", [[1958, 1962]], DEPENDENCY,
      "Flag of the West Indies Federation (1958–1962).svg",
      ["West Indies", "Federation of the West Indies"], "United Kingdom"),
    # Asia
    p("Aceh Sultanate", "Asia", [[1496, 1903]], DEPENDENCY, "Flag of the Aceh Sultanate.png",
      ["Aceh"], "Netherlands"),
    p("Kingdom of Champasak", "Asia", [[1713, 1904]], DEPENDENCY,
      "Flag of the Kingdom of Champasak.svg", ["Champasak"], "France"),
    p("Hyderabad State", "Asia", [[1724, 1948]], DEPENDENCY, "Asafia flag of Hyderabad State.svg",
      ["Hyderabad"], "United Kingdom"),
    p("Kingdom of Luang Prabang", "Asia", [[1707, 1947]], DEPENDENCY,
      "Flag of the Kingdom of Luang Phrabang (1707-1893).svg", ["Luang Prabang"], "France"),
    p("Kingdom of Sikkim", "Asia", [[1642, 1975]], DEPENDENCY, "Flag of Sikkim (1967-1975).svg",
      ["Sikkim"], "India"),
    p("Federation of South Arabia", "Asia", [[1962, 1967]], DEPENDENCY,
      "Flag of the Federation of South Arabia.svg", ["South Arabia"], "United Kingdom"),
    p("Sultanate of Sulu", "Asia", [[1405, 1915]], DEPENDENCY, "Late 19th Century Flag of Sulu.svg",
      ["Sulu"], "United States"),
    # Europe
    p("Cretan State", "Europe", [[1898, 1913]], DEPENDENCY, "Flag of Cretan State.svg", ["Crete"],
      "Ottoman Empire"),
    p("Free City of Danzig", "Europe", [[1920, 1939]], DEPENDENCY, "POL Gdańsk flag.svg", ["Danzig"],
      "League of Nations"),
    p("Saar Protectorate", "Europe", [[1947, 1956]], DEPENDENCY, "Flag of Saar (1947–1956).svg",
      ["Saar"], "France"),
    p("Free Territory of Trieste", "Europe", [[1947, 1954]], DEPENDENCY,
      "Free Territory Trieste Flag.svg", ["Trieste"], "United Nations"),
    # Oceania
    p("Kingdom of Rimatara", "Oceania", [[1821, 1901]], DEPENDENCY,
      "Flag of the Kingdom of Rimatara 1856-1891.svg", ["Rimatara"], "France"),
    p("Kingdom of Rurutu", "Oceania", [[1821, 1900]], DEPENDENCY, "Flag of Rurutu.svg",
      ["Rurutu"], "France"),
]

# Member states of the German Empire (and similar historical federal units).
FORMER_SUBNATIONAL_UNITS = [
    p("Grand Duchy of Baden", "Europe", [[1806, 1918]], SUBNATIONAL,
      "Flagge Großherzogtum Baden (1891–1918).svg", ["Baden"], country="German Empire"),
    p("Kingdom of Bavaria", "Europe", [[1806, 1918]], SUBNATIONAL, "Flag of Bavaria (striped).svg",
      ["Bavaria"], country="German Empire"),
    p("Grand Duchy of Hesse", "Europe", [[1806, 1918]], SUBNATIONAL,
      "Flagge Großherzogtum Hessen ohne Wappen.svg", ["Hesse"], country="German Empire"),
    p("Kingdom of Prussia", "Europe", [[1701, 1918]], SUBNATIONAL,
      "Flag of Prussia (1892-1918).svg", ["Prussia"], country="German Empire"),
    p("Kingdom of Saxony", "Europe", [[1806, 1918]], SUBNATIONAL, "Flag of Saxony.svg", ["Saxony"],
      country="German Empire"),
    p("Kingdom of Württemberg", "Europe", [[1806, 1918]], SUBNATIONAL,
      "Flagge Königreich Württemberg.svg", ["Württemberg"], country="German Empire"),
]

# Union republics of the USSR (and short-lived ones). Subnational under the Soviet Union
# when "Mix in Historical" is on.
USSR = "Soviet Union"


def ssr(name, continent, existed, file=None, aliases=(), files=None):
    return p(name, continent, existed, SUBNATIONAL, file=file, aliases=aliases, files=files, country=USSR)


FORMER_SOVIET_REPUBLICS = [
    ssr("Russian SFSR", "Europe", [[1917, 1991]],
        "Flag of the Russian Soviet Federative Socialist Republic (1954–1991).svg",
        ["Russian Soviet Federative Socialist Republic", "RSFSR"]),
    ssr("Ukrainian SSR", "Europe", [[1919, 1991]],
        aliases=["Ukrainian Soviet Socialist Republic", "UkrSSR"],
        files=[("Flag of the Ukrainian Soviet Socialist Republic (1949–1991).svg", "1949–1991"),
               ("Flag of the Ukrainian Soviet Socialist Republic (1937–1949).svg", "1937–1949")]),
    ssr("Byelorussian SSR", "Europe", [[1919, 1991]],
        aliases=["Byelorussian Soviet Socialist Republic", "Belarusian SSR", "BSSR", "Byelorussia"],
        files=[("Flag of the Byelorussian Soviet Socialist Republic (1951–1991).svg", "1951–1991"),
               ("Flag of the Byelorussian Soviet Socialist Republic (1919–1927).svg", "1919–1927")]),
    ssr("Uzbek SSR", "Asia", [[1924, 1991]],
        "Flag of the Uzbek Soviet Socialist Republic (1952–1991).svg",
        ["Uzbek Soviet Socialist Republic", "Uzbekistan SSR"]),
    ssr("Kazakh SSR", "Asia", [[1936, 1991]],
        "Flag of the Kazakh Soviet Socialist Republic.svg",
        ["Kazakh Soviet Socialist Republic", "Kazakhstan SSR"]),
    ssr("Georgian SSR", "Asia", [[1921, 1991]],
        "Flag of the Georgian Soviet Socialist Republic (1951–1990).svg",
        ["Georgian Soviet Socialist Republic"]),
    ssr("Azerbaijan SSR", "Asia", [[1920, 1991]],
        "Flag of the Azerbaijan Soviet Socialist Republic (1952–1991).svg",
        ["Azerbaijan Soviet Socialist Republic", "Azerbaijani SSR"]),
    ssr("Lithuanian SSR", "Europe", [[1940, 1990]],
        "Flag of the Lithuanian Soviet Socialist Republic (1953–1988).svg",
        ["Lithuanian Soviet Socialist Republic"]),
    ssr("Moldavian SSR", "Europe", [[1940, 1991]],
        "Flag of the Moldavian Soviet Socialist Republic (1952–1990).svg",
        ["Moldavian Soviet Socialist Republic", "Moldovan SSR"]),
    ssr("Latvian SSR", "Europe", [[1940, 1990]],
        "Flag of the Latvian Soviet Socialist Republic (1953–1990).svg",
        ["Latvian Soviet Socialist Republic"]),
    ssr("Kirghiz SSR", "Asia", [[1936, 1991]],
        "Flag of the Kirghiz Soviet Socialist Republic.svg",
        ["Kirghiz Soviet Socialist Republic", "Kyrgyz SSR", "Kirgiz SSR"]),
    ssr("Tajik SSR", "Asia", [[1929, 1991]],
        "Flag of the Tajik Soviet Socialist Republic.svg",
        ["Tajik Soviet Socialist Republic", "Tajikistan SSR"]),
    ssr("Armenian SSR", "Asia", [[1920, 1991]],
        "Flag of the Armenian Soviet Socialist Republic (1952–1990).svg",
        ["Armenian Soviet Socialist Republic"]),
    ssr("Turkmen SSR", "Asia", [[1925, 1991]],
        "Flag of the Turkmen Soviet Socialist Republic.svg",
        ["Turkmen Soviet Socialist Republic", "Turkmenistan SSR"]),
    ssr("Estonian SSR", "Europe", [[1940, 1990]],
        "Flag of the Estonian Soviet Socialist Republic (1953–1990).svg",
        ["Estonian Soviet Socialist Republic"]),
    ssr("Karelo-Finnish SSR", "Europe", [[1940, 1956]],
        "Flag of the Karelo-Finnish SSR.svg",
        ["Karelo-Finnish Soviet Socialist Republic", "Finnish SSR"]),
    ssr("Transcaucasian SFSR", "Asia", [[1922, 1936]],
        "Flag of the Transcaucasian SFSR.svg",
        ["Transcaucasian Soviet Federative Socialist Republic", "TSFSR"]),
]


FORMER_UNRECOGNIZED = [
    # From Wikipedia's list of historical unrecognized states.
    p("Artsakh", "Asia", [[1991, 2023]], UNRECOGNIZED, aliases=["Republic of Artsakh", "Nagorno-Karabakh"],
      title="Republic of Artsakh"),
    p("Donetsk People's Republic", "Europe", [[2014, 2022]], LIMITED, aliases=["Donetsk", "DPR"],
      title="Donetsk People's Republic"),
    p("Luhansk People's Republic", "Europe", [[2014, 2022]], LIMITED, aliases=["Luhansk", "Lugansk", "LPR"],
      title="Luhansk People's Republic"),
    p("Chechen Republic of Ichkeria", "Europe", [[1991, 2000]], UNRECOGNIZED,
      aliases=["Ichkeria", "Chechnya"], title="Chechen Republic of Ichkeria"),
    p("Republic of Serbian Krajina", "Europe", [[1991, 1995]], UNRECOGNIZED,
      aliases=["Serbian Krajina", "Krajina"], title="Republic of Serbian Krajina"),
    p("Azawad", "Africa", [[2012, 2013]], UNRECOGNIZED, title="Azawad"),
    p("Tamil Eelam", "Asia", [[1984, 2009]], UNRECOGNIZED, aliases=["Eelam"], title="Tamil Eelam"),
    p("Rojava", "Asia", [[2012, 2026]], UNRECOGNIZED,
      aliases=["North and East Syria", "Autonomous Administration of North and East Syria", "AANES"],
      title="Autonomous Administration of North and East Syria"),
    p("Transkei", "Africa", [[1976, 1994]], LIMITED, title="Transkei"),
    p("Bophuthatswana", "Africa", [[1977, 1994]], LIMITED, title="Bophuthatswana"),
    p("Venda", "Africa", [[1979, 1994]], LIMITED, title="Venda (Bantustan)"),
    p("Ciskei", "Africa", [[1981, 1994]], LIMITED, title="Ciskei"),
    # From Commons' flags of extinct states.
    # Africa
    p("Anjouan", "Africa", [[1997, 2002]], UNRECOGNIZED, "Flag of Anjouan (1997-2012).svg",
      ["State of Anjouan"]),
    p("Biafra", "Africa", [[1967, 1970]], LIMITED, "Flag of Biafra.svg", ["Republic of Biafra"]),
    p("Republic of Benin (1967)", "Africa", [[1967, 1967]], UNRECOGNIZED,
      "Flag of the Republic of Benin.png",
      ["Benin (1967)", "Mid-Western Benin"]),
    p("Cabinda", "Africa", [[1975, 1976]], UNRECOGNIZED, "Flag of Cabinda (FLEC propose).svg",
      ["Republic of Cabinda"]),
    p("Emirate of Cyrenaica", "Africa", [[1949, 1951]], LIMITED, "Flag of Cyrenaica.svg",
      ["Cyrenaica"]),
    p("State of Katanga", "Africa", [[1960, 1963]], UNRECOGNIZED, "Flag of Katanga.svg", ["Katanga"]),
    p("Mohéli", "Africa", [[1997, 1998]], UNRECOGNIZED, "Flag of Mohéli.svg", ["Mwali"]),
    p("Rhodesia", "Africa", [[1965, 1979]], UNRECOGNIZED,
      files=[("Flag of Rhodesia (1968–1979).svg", "1968–1979"),
             ("Flag of Rhodesia (1964–1968).svg", "1965–1968")]),
    p("Republic of the Rif", "Africa", [[1921, 1926]], UNRECOGNIZED, "Flag of the Republic of the Rif.svg",
      ["Rif", "Rif Republic"]),
    p("South Kasai", "Africa", [[1960, 1962]], UNRECOGNIZED, "Flag of South Kasai.svg"),
    p("Zimbabwe Rhodesia", "Africa", [[1979, 1979]], UNRECOGNIZED, "Flag of Zimbabwe Rhodesia (1979).svg"),
    # Americas
    p("Republic of Acre", "South America", [[1899, 1900], [1903, 1903]], UNRECOGNIZED, aliases=["Acre"],
      files=[("Bandeira da Terceira República do Acre.svg", "1903"),
             ("Bandeira do Estado Independente do Acre.svg", "1899–1900")]),
    p("Republic of Anguilla", "North America", [[1967, 1969]], UNRECOGNIZED,
      "Flag of Anguilla (1967–1969).svg", ["Anguilla"]),
    # Asia
    p("State of Burma", "Asia", [[1943, 1945]], LIMITED, "Flag of Burma 1943.svg", ["Burma"]),
    p("Alash Autonomy", "Asia", [[1917, 1920]], UNRECOGNIZED, "Flag of Alash Autonomy.svg",
      ["Alash Orda", "Alash"]),
    p("Azerbaijan People's Government", "Asia", [[1945, 1946]], UNRECOGNIZED,
      "Flag of the Azerbaijan People's Government.svg",
      ["Azerbaijan People's Republic", "Democratic Republic of Azerbaijan (1945)"]),
    p("Chinese Soviet Republic", "Asia", [[1931, 1937]], UNRECOGNIZED,
      "National Flag of Chinese Soviet Republic.svg",
      ["Jiangxi Soviet", "Chinese Soviet"]),
    p("East Turkestan", "Asia", [[1933, 1934], [1944, 1949]], UNRECOGNIZED, "Kokbayraq flag.svg",
      ["East Turkestan Republic", "East Turkistan"]),
    p("Far Eastern Republic", "Asia", [[1920, 1922]], LIMITED, "Flag of Far Eastern Republic.svg"),
    p("Green Ukraine", "Asia", [[1918, 1922]], UNRECOGNIZED, "Flag of Green Ukraine.svg",
      ["Green Wedge", "Zeleny Klyn"]),
    p("Kingdom of Kurdistan", "Asia", [[1922, 1924]], UNRECOGNIZED,
      "Flag of Kingdom of Kurdistan (1922-1924).svg"),
    p("Manchukuo", "Asia", [[1932, 1945]], LIMITED, "Flag of Manchukuo.svg", ["Manchoukuo"]),
    p("Republic of Mahabad", "Asia", [[1946, 1946]], UNRECOGNIZED, "Flag of the Republic of Mahabad.svg",
      ["Mahabad"]),
    p("Mengjiang", "Asia", [[1936, 1945]], LIMITED, "Flag of the Mengjiang.svg", ["Mengkiang"]),
    p("Republic of Negros", "Asia", [[1898, 1901]], UNRECOGNIZED, "Flag of the Negros Republic.svg",
      ["Negros", "Cantonal Republic of Negros"]),
    p("Persian Socialist Soviet Republic", "Asia", [[1920, 1921]], UNRECOGNIZED,
      "Flag of Persian Socialist Soviet Republic.svg",
      ["Soviet Republic of Gilan", "Gilan Republic", "Gilan"]),
    p("Siberian Republic", "Asia", [[1918, 1918]], UNRECOGNIZED, "Flag of Siberia.svg", ["Siberia"]),
    p("Republic of South Maluku", "Asia", [[1950, 1950]], UNRECOGNIZED, "Flag of South Moluccas.svg",
      ["South Maluku", "South Moluccas", "RMS"]),
    p("Tibet", "Asia", [[1912, 1951]], UNRECOGNIZED, "Flag of Tibet (1916-1951).svg"),
    p("Transcaucasian Democratic Federative Republic", "Asia", [[1918, 1918]], LIMITED,
      "Flag of the Transcaucasian Federation.svg", ["Transcaucasian Federation", "Transcaucasia"]),
    p("Turkestan Autonomy", "Asia", [[1917, 1918]], UNRECOGNIZED,
      "Flag of the Turkestan (Kokand) Autonomy.svg",
      ["Kokand Autonomy", "Turkestan (Kokand) Autonomy", "Kokand"]),
    p("Tuvan People's Republic", "Asia", [[1921, 1944]], LIMITED,
      "Flag of the Tuvan People's Republic (1930).svg", ["Tannu Tuva", "Tuva"]),
    p("United Suvadive Republic", "Asia", [[1959, 1963]], UNRECOGNIZED,
      "Flag of the United Suvadive Republic.svg", ["Suvadive Republic", "Suvadives"]),
    p("Empire of Vietnam", "Asia", [[1945, 1945]], LIMITED, "Flag of the Empire of Vietnam (1945).svg"),
    # Europe
    p("Republic of Alsace-Lorraine", "Europe", [[1918, 1918]], UNRECOGNIZED,
      "Flag of the Republic of Alsace-Lorraine.svg", ["Alsace-Lorraine"]),
    p("Catalan Republic", "Europe", [[1931, 1931], [1934, 1934]], UNRECOGNIZED, "Flag of Catalonia.svg",
      ["Catalan State", "Catalonia"]),
    p("Crimean People's Republic", "Europe", [[1917, 1918]], UNRECOGNIZED,
      "Flag of Crimean People's Republic 1917.svg",
      ["Crimean Tatar Republic"]),
    p("Republic of Crimea", "Europe", [[2014, 2014]], LIMITED, "Flag of Crimea.svg", ["Crimea"]),
    p("Independent State of Croatia", "Europe", [[1941, 1945]], LIMITED, "Flag of Croatia (1941–1945).svg",
      ["NDH"]),
    p("Don Republic", "Europe", [[1918, 1920]], LIMITED, "Flag of Don Cossacks.svg",
      ["All-Great Don Host", "Don Host", "Don Cossack Republic"]),
    p("Free Territory", "Europe", [[1918, 1921]], UNRECOGNIZED, "Black flag.svg",
      ["Makhnovshchina", "Makhnovia", "Free Territory of Ukraine"]),
    p("Gagauz Republic", "Europe", [[1990, 1994]], UNRECOGNIZED, "Flag of the Gagauz people.svg",
      ["Gagauzia"]),
    p("Galician Soviet Socialist Republic", "Europe", [[1920, 1920]], UNRECOGNIZED,
      "Flag of the Galician SSR.svg", ["Galician SSR"]),
    p("Hungarian Soviet Republic", "Europe", [[1919, 1919]], LIMITED, "Flag of Hungary (1919).svg",
      ["Hungarian Republic of Councils", "Soviet Hungary"]),
    p("Idel-Ural State", "Europe", [[1918, 1918]], UNRECOGNIZED, "Flag of Idel-Ural State.svg",
      ["Idel-Ural"]),
    p("Kuban People's Republic", "Europe", [[1918, 1920]], LIMITED, "Flag of Kuban People's Republic.svg",
      ["Kuban"]),
    p("Kruševo Republic", "Europe", [[1903, 1903]], UNRECOGNIZED, "Flag of the Kruševo Republic.svg"),
    p("Moldavian Democratic Republic", "Europe", [[1917, 1918]], LIMITED,
      "Flag of the Moldavian Democratic Republic.svg"),
    p("Soviet Republic of Naissaar", "Europe", [[1917, 1918]], UNRECOGNIZED,
      "Petropavlovsk-Krondstadt flag.svg", ["Naissaar"]),
    p("North Caucasian Emirate", "Europe", [[1919, 1920]], UNRECOGNIZED,
      "Flag of North Caucasian Emirate.svg",
      ["Emirate of the North Caucasus"]),
    p("Republic of North Ingria", "Europe", [[1919, 1920]], UNRECOGNIZED,
      "Flag of Ingermanland.svg",
      ["North Ingria", "Kirjasalo", "Republic of Kirjasalo"]),
    p("Mountainous Republic of the Northern Caucasus", "Europe", [[1917, 1920]], LIMITED,
      "Flag of the Mountain Republic.svg", ["Mountain Republic", "Mountainous Republic"]),
    p("Republic of Uhtua", "Europe", [[1919, 1920]], UNRECOGNIZED,
      "State flag of East Karelia (1920-1922).svg",
      ["Uhtua", "East Karelia", "Republic of East Karelia"]),
]

# Ended before 1900 — Prior to twentieth century.
PRE20_FORMER_STATES = [
    # Africa
    p("Kingdom of Dahomey", "Africa", [[1600, 1894]], COUNTRY, "Dahomey flag 1889.svg",
      ["Dahomey"]),
    p("Merina Kingdom", "Africa", [[1540, 1897]], COUNTRY,
      "Flag of the Merina Kingdom.svg",
      ["Kingdom of Madagascar", "Imerina"]),
    # Americas (skip Texas / California / Hawaii — same flags as current US states)
    p("Empire of Brazil", "South America", [[1822, 1889]], COUNTRY,
      "Flag of Empire of Brazil (1822-1870).svg", ["Brazilian Empire"]),
    p("Gran Colombia", "South America", [[1819, 1831]], COUNTRY, "Flag of the Gran Colombia.svg",
      ["Greater Colombia", "Republic of Colombia (Gran Colombia)"]),
    p("Federal Republic of Central America", "North America", [[1823, 1841]], COUNTRY,
      "Flag of the Federal Republic of Central America.svg",
      ["United Provinces of Central America", "Central American Federation"]),
    p("First Mexican Empire", "North America", [[1821, 1823]], COUNTRY,
      "Flag of Mexico (1821-1823).svg", ["Mexican Empire"]),
    p("Confederate States of America", "North America", [[1861, 1865]], COUNTRY,
      "Flag of the Confederate States of America (1865).svg",
      ["CSA", "Confederacy", "Confederate States"]),
    # Asia / Oceania
    p("Ryukyu Kingdom", "Asia", [[1429, 1879]], COUNTRY, "Flag of Ryukyu.svg",
      ["Liuqiu"]),
    p("Kingdom of Tahiti", "Oceania", [[1788, 1880]], COUNTRY, "Flag of the Kingdom of Tahiti.svg",
      ["Tahiti"]),
    # Europe
    p("Papal States", "Europe", [[756, 1870]], COUNTRY, "Flag of the Papal States (1825-1870).svg",
      ["States of the Church", "Pontifical States"]),
    p("Kingdom of the Two Sicilies", "Europe", [[1816, 1861]], COUNTRY,
      "Flag of the Kingdom of the Two Sicilies (1816).svg",
      ["Two Sicilies", "Naples and Sicily"]),
    p("Republic of Venice", "Europe", [[697, 1797]], COUNTRY,
      "Flag of Republic of Venice (1659-1675).svg",
      ["Venetian Republic", "Serenissima", "Venice"]),
    p("Republic of Genoa", "Europe", [[1005, 1797]], COUNTRY, "Flag of Genoa.svg",
      ["Genoese Republic", "Genoa"]),
    p("Duchy of Warsaw", "Europe", [[1807, 1815]], COUNTRY, "Flag of the Duchy of Warsaw.svg",
      ["Warsaw Duchy"]),
    p("Kingdom of Lombardy–Venetia", "Europe", [[1815, 1866]], COUNTRY,
      "Flag of the Kingdom of Lombardy–Venetia (1815–1866).svg",
      ["Lombardy-Venetia", "Lombardo-Venetian Kingdom"]),
]

PRE20_FORMER_DEPENDENT = [
    p("Ionian Islands", "Europe", [[1815, 1864]], DEPENDENCY,
      "Flag of the United States of the Ionian Islands.svg",
      ["United States of the Ionian Islands"], "United Kingdom"),
    p("Free City of Kraków", "Europe", [[1815, 1846]], DEPENDENCY,
      "Flag of Kraków(2-3).svg", ["Free City of Cracow", "Republic of Kraków"],
      "Austria"),
    p("Heligoland", "Europe", [[1814, 1890]], DEPENDENCY, "Flag of Helgoland.svg",
      ["Helgoland"], "United Kingdom"),
]

PRE20_FORMER_UNRECOGNIZED = [
    p("Vermont Republic", "North America", [[1777, 1791]], UNRECOGNIZED,
      "Flag of the Vermont Republic.svg", ["Green Mountain Republic", "Vermont"]),
    p("Republic of Yucatán", "North America", [[1841, 1848]], UNRECOGNIZED,
      "Flag of the Republic of Yucatan.svg", ["Yucatán"]),
    p("Kingdom of Araucanía and Patagonia", "South America", [[1860, 1862]], UNRECOGNIZED,
      "Flag of the Kingdom of Araucanía and Patagonia.svg",
      ["Araucanía and Patagonia", "New France of the South"]),
    p("Juliana Republic", "South America", [[1839, 1839]], UNRECOGNIZED,
      "Flag of República Juliana (1839).svg"),
    p("Riograndense Republic", "South America", [[1836, 1845]], UNRECOGNIZED,
      "Flag of Piratini Republic.svg", ["Piratini Republic", "Republic of Rio Grande"]),
    # Bonifacio's Tagalog Republic (1896–1897); Sakay's later republic (1902–1906) uses a different flag.
    p("Tagalog Republic", "Asia", [[1896, 1897]], UNRECOGNIZED,
      "Flag of the Sovereign Tagalog Nation.svg"),
]

# Revolutionary-era Stars and Stripes oddities ("American Revolutionary War" gallery on
# List of flags of the United States). Flags, not polities: no `home`, so they never mix
# into Countries. Names leave off "flag", and no alias is ever just "<name> flag" — that's
# redundant clutter. Years approximate.
def v(name, existed, file, aliases=()):
    return p(name, "North America", existed, None, file, aliases)


PRE20_PROTO_AMERICAN = [
    v("Sons of Liberty", [[1767, 1776]], "US Sons OfLiberty 9Stripes Flag.svg"),
    v("Continental Union", [[1775, 1777]], "Flag of the United States (1776–1777).svg",
      ["Grand Union", "Continental Colors"]),
    v("Cowpens", [[1781, 1781]], "Cowpens Flag.svg"),
    v("Bennington", [[1777, 1777]], "Bennington Flag.svg"),
    v("Betsy Ross", [[1777, 1795]], "Betsy Ross flag.svg"),
    v("Hulbert", [[1775, 1776]], "Hulbert Flag.svg"),
    v("Brandywine", [[1777, 1777]], "Brandywine Flag.svg"),
    v("Easton", [[1776, 1776]], "Flag of Easton, Pennsylvania.svg"),
    v("George Rex", [[1775, 1775]], "New York Union Flag (1775).svg", ["New York Union"]),
    v("George Rogers Clark", [[1778, 1779]], "George Rogers Clark Flag.svg", ["Clark"]),
    v("Serapis", [[1779, 1779]], "Serapis Flag.svg", ["John Paul Jones"]),
    v("Fort Mercer", [[1777, 1777]], "Fort-mercer-flag.svg"),
    v("French Alliance", [[1778, 1783]], "French Alliance Flag (United States).svg"),
]


def resolve_files(flags):
    for f in flags:
        if f["title"]:
            f["file"] = infobox_flag(f["title"])
        if not f["files"]:
            f["files"] = [(f["file"], "")]


def category(cat_id, name, flags, images, *, era=None, from_former_states=False, group="historical"):
    def variant(file, label):
        image = images[file]
        return {"label": label, "image": image, **({"quizImage": q} if (q := quiz_image(image)) else {})}

    out = []
    for f in flags:
        variants = [variant(file, label) for file, label in f["files"]]
        out.append({
            "name": f["name"],
            **({"aliases": f["aliases"]} if f["aliases"] else {}),
            "image": variants[0]["image"],
            **({"quizImage": variants[0]["quizImage"]} if "quizImage" in variants[0] else {}),
            **({"variants": variants} if len(variants) > 1 else {}),
            "continent": f["continent"],
            "existed": f["existed"],
            **({"home": f["home"]} if f["home"] else {}),
            **({"sovereign": f["sovereign"]} if f["sovereign"] else {}),
            **({"country": f["country"]} if f["country"] else {}),
            **({"formerIds": ids} if (ids := [
                *([f"former-states/{slug(f['name'])}"] if from_former_states and not f.get("former_ids") else []),
                *f.get("former_ids", [])]) else {}),
        })
    return {"id": cat_id, "name": name, "group": group, **({"era": era} if era else {}), "flags": out}


def main():
    all_flags = (FORMER_STATES + FORMER_DEPENDENT_TERRITORIES + FORMER_SUBNATIONAL_UNITS
                 + FORMER_SOVIET_REPUBLICS + FORMER_UNRECOGNIZED
                 + PRE20_FORMER_STATES + PRE20_FORMER_DEPENDENT + PRE20_FORMER_UNRECOGNIZED
                 + PRE20_PROTO_AMERICAN)
    resolve_files(all_flags)
    images = download_images(
        [file for f in all_flags for file, _ in f["files"]], "historical")

    def complete(flags):
        kept, skipped = [], []
        for f in flags:
            if all(file in images for file, _ in f["files"]):
                kept.append(f)
            else:
                skipped.append(f["name"])
        if skipped:
            print(f"  skipping (no image yet): {', '.join(skipped)}", file=sys.stderr)
        return kept

    soviet = complete(FORMER_SOVIET_REPUBLICS)
    for f in soviet:  # moved here from their own category: keep their progress
        f["former_ids"] = [f"former-soviet-republics/{slug(f['name'])}"]

    write_data_file("historical.js", "scripts/scrape_historical.py", [
        # Twentieth century (existed after 1900)
        category("former-states", "Former states", complete(FORMER_STATES), images, era=ERA_20),
        category("former-dependent-territories", "Former dependent territories",
                 complete(FORMER_DEPENDENT_TERRITORIES), images, era=ERA_20, from_former_states=True),
        # Soviet republics' natural home; they're also listed in the Soviet Republics STG.
        category("former-subnational-units", "Former subnational units",
                 complete(FORMER_SUBNATIONAL_UNITS) + soviet, images, era=ERA_20, from_former_states=True),
        category("former-unrecognized", "Former unrecognized states",
                 complete(FORMER_UNRECOGNIZED), images, era=ERA_20),
        # Prior to twentieth century (ended before 1900)
        category("pre20-former-states", "Former states",
                 complete(PRE20_FORMER_STATES), images, era=ERA_PRE),
        category("pre20-former-dependent-territories", "Former dependent territories",
                 complete(PRE20_FORMER_DEPENDENT), images, era=ERA_PRE),
        category("pre20-former-unrecognized", "Former unrecognized states",
                 complete(PRE20_FORMER_UNRECOGNIZED), images, era=ERA_PRE),
        # Special Topical Groupings. Proto-American Variants have no natural home, so this is
        # their only listing; Soviet Republics are second listings of the records above.
        category("pre20-proto-american-variants", "Proto-American Variants",
                 complete(PRE20_PROTO_AMERICAN), images, group="special"),
        {"id": "former-soviet-republics", "name": "Soviet Republics", "group": "special",
         "flags": [{"ref": f"former-subnational-units/{slug(f['name'])}"} for f in soviet]},
    ])


if __name__ == "__main__":
    main()
