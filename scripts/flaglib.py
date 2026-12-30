"""Shared helpers for scraping flag lists from Wikipedia and downloading images from Commons."""
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
UA = "flag-practice/0.1 (personal study app)"
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
IMAGE_DIR = ROOT / "images"
CACHE_DIR = ROOT / ".cache" / "wikipedia"
CACHE_SECONDS = 24 * 3600


def fetch(url, retries=6):
    delay = 5
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == retries - 1:
                raise
            retry_after = e.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else delay
            print(f"  rate limited, waiting {wait}s", file=sys.stderr)
            time.sleep(wait)
            delay = min(delay * 2, 120)


def api_get(base, **params):
    params.update(format="json", formatversion=2)
    return json.loads(fetch(f"{base}?{urllib.parse.urlencode(params)}"))


def parse_page(page):
    """Rendered HTML of a Wikipedia page, cached for a day so reruns don't hit rate limits."""
    cached = CACHE_DIR / f"{urllib.parse.quote(page, safe='')}.html"
    if cached.exists() and time.time() - cached.stat().st_mtime < CACHE_SECONDS:
        return BeautifulSoup(cached.read_text(), "html.parser")
    data = api_get(API, action="parse", page=page, prop="text", redirects=1)
    if "parse" not in data:
        raise LookupError(f"{page}: {data.get('error', {}).get('info', data)}")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached.write_text(data["parse"]["text"])
    return BeautifulSoup(data["parse"]["text"], "html.parser")


def article_title(href):
    return urllib.parse.unquote(href.split("/wiki/")[1].split("#")[0]).replace("_", " ")


def strip_disambiguation(title):
    return re.sub(r"\s*\([^)]*\)$", "", title).strip()


def slug(s):
    """Matches slug() in app.js; flag ids are `${categoryId}/${slug(name)}`."""
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


CONTINENT_PAGE = "List_of_sovereign_states_and_dependent_territories_by_continent"
CONTINENTS = ["Africa", "Asia", "Europe", "North America", "Oceania", "South America", "Antarctica"]


def continent_map():
    """Map article title -> list of continents it's listed under (states and dependencies)."""
    soup = parse_page(CONTINENT_PAGE)
    result = {}
    for table in soup.select("table.wikitable"):
        heading = table.find_previous("h2").get_text(strip=True)
        # The Antarctica section lists states owning sub-Antarctic islands; use overrides instead.
        if heading not in CONTINENTS or heading == "Antarctica":
            continue
        for b in table.select("tr td:first-child b"):
            a = b.find("a", href=re.compile(r"^/wiki/"))
            if a:
                result.setdefault(article_title(a["href"]), []).append(heading)
    return {k: sorted(set(v)) for k, v in result.items()}


def resolve_continents(flags, overrides):
    """Set f['continent'] from f['title'] using Wikipedia, with overrides keyed by name."""
    continents = continent_map()
    problems = []
    for f in flags:
        options = continents.get(f["title"], [])
        if f["name"] in overrides:
            f["continent"] = overrides[f["name"]]
        elif len(options) == 1:
            f["continent"] = options[0]
        else:
            problems.append((f["name"], options))
    if problems:
        for name, options in problems:
            print(f"Needs a continent override: {name} {options}", file=sys.stderr)
        sys.exit(1)


def file_name_from_href(href):
    """'/wiki/File:Flag_of_X.svg' -> 'Flag of X.svg'"""
    return urllib.parse.unquote(href.split("File:")[1]).replace("_", " ")


def infobox_flag(page):
    """File name of the first flag image in an article's infobox, or anywhere on it if it has none."""
    soup = parse_page(page)
    box = soup.select_one("table.infobox") or soup
    files = [file_name_from_href(a["href"]) for a in box.select("a[href*='/wiki/File:']")]
    flags = [f for f in files if "flag" in f.lower()]
    if not flags:
        raise LookupError(f"{page}: no flag image")
    return flags[0]


def original_urls(file_names):
    """Map requested Commons file names -> original upload URLs, 50 per API request.

    Follows normalization and redirects so a request for ``Flag of Chicago.svg`` still
    resolves when the real file is ``Flag of Chicago, Illinois.svg``. Keys in the
    returned dict are the *requested* names (not the post-redirect titles).
    """
    urls = {}
    names = list(dict.fromkeys(file_names))
    for i in range(0, len(names), 50):
        batch = names[i:i + 50]
        data = api_get(COMMONS_API, action="query", prop="imageinfo", iiprop="url",
                       redirects=1, titles="|".join(f"File:{n}" for n in batch))
        # Build final-title -> url, then walk request -> normalized -> redirect -> final.
        by_final = {}
        for page in data["query"]["pages"]:
            if "imageinfo" not in page:
                continue
            by_final[page["title"]] = page["imageinfo"][0]["url"]
        to_final = {}
        for n in data["query"].get("normalized", []):
            to_final[n["from"]] = n["to"]
        for r in data["query"].get("redirects", []):
            src = to_final.get(r["from"], r["from"])
            to_final[r["from"]] = r["to"]
            to_final[src] = r["to"]
        for n in batch:
            req = f"File:{n}"
            final = req
            # Follow at most a couple of hops (normalize then redirect).
            for _ in range(3):
                nxt = to_final.get(final)
                if not nxt or nxt == final:
                    break
                final = nxt
            # Also try normalized form of the request title itself.
            if final not in by_final and req in to_final:
                final = to_final[req]
            if final in by_final:
                urls[n] = by_final[final]
            else:
                print(f"  missing on Commons: {req}", file=sys.stderr)
    return urls


def fetch_file(url, dest, retries=10):
    """Download one file with curl and a hard time limit.

    urllib sometimes hangs forever on upload.wikimedia.org (socket stuck in
    CLOSE_WAIT despite its timeout), so image downloads go through curl.
    """
    tmp = dest.with_name(dest.name + ".part")
    delay = 5
    for attempt in range(retries):
        r = subprocess.run(
            ["curl", "-s", "-m", "60", "-A", UA, "-o", str(tmp), "-w", "%{http_code}", url],
            capture_output=True, text=True)
        code = r.stdout.strip()
        if r.returncode == 0 and code == "200":
            tmp.replace(dest)
            return
        tmp.unlink(missing_ok=True)
        if attempt == retries - 1 or code not in ("429", "503", "000", ""):
            raise RuntimeError(f"download failed ({code or 'curl ' + str(r.returncode)}): {url}")
        print(f"  {'rate limited' if code == '429' else 'retrying'}, waiting {delay}s", file=sys.stderr)
        time.sleep(delay)
        delay = min(delay * 2, 120)


def download_images(file_names, subdir):
    """Download Commons files into images/<subdir>/, skipping existing ones.

    Returns a map of file name -> path relative to the repo root (for use in index.html).
    """
    dest = IMAGE_DIR / subdir
    dest.mkdir(parents=True, exist_ok=True)
    local = {n: dest / n.replace(" ", "_").replace('"', "") for n in file_names}
    missing = [n for n, p in local.items() if not p.exists()]
    if missing:
        urls = original_urls(missing)
        for n, i in zip(missing, range(len(missing))):
            if n not in urls:
                continue
            print(f"  [{i + 1}/{len(missing)}] {n}", file=sys.stderr)
            fetch_file(urls[n], local[n])
            time.sleep(6)
    return {n: str(p.relative_to(ROOT)) for n, p in local.items() if p.exists()}


def quiz_image(image):
    """Path of the copy of `image` with the polity's name blacked out, if censor_flags.py made one."""
    p = Path(image)
    folder = Path("images") / f"{p.parent.name}-censored"
    candidates = [folder / p.name]
    # FORCE_RASTER SVG sources land as PNG (houston/dallas, etc.)
    if p.suffix.lower() == ".svg":
        candidates.append(folder / f"{p.stem}.png")
    for censored in candidates:
        if (ROOT / censored).exists():
            return str(censored)
    return None


def write_data_file(filename, generator, categories):
    out = DATA_DIR / filename
    out.write_text(
        f"// Generated by {generator}. Do not edit by hand.\n"
        "(window.FLAG_CATEGORIES ||= []).push(\n"
        + ",\n".join(json.dumps(c, ensure_ascii=False, indent=2) for c in categories)
        + "\n);\n"
    )
    for c in categories:
        print(f"{c['name']}: {len(c['flags'])} flags")
