#!/usr/bin/env python3
"""Local static server with per-user auth + progress sync.

  python3 scripts/serve.py          # http://127.0.0.1:8765
  python3 scripts/serve.py 8765

API:
  POST /api/auth/signup   {username, password, email?}
  POST /api/auth/login    {username, password}
  POST /api/auth/logout
  GET  /api/auth/me
  GET  /api/progress      (auth)  → store fields + optional omnia
  PUT  /api/progress      (auth)
  POST /api/account/reset (auth)  → clear quiz stats
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sys
import time
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
USERS_FILE = ROOT / "data" / "users.json"
PROGRESS_DIR = ROOT / "data" / "user-progress"
LEGACY_PROGRESS = ROOT / "data" / "progress.json"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765

# Dev default; override with VEXIL_SESSION_SECRET in the environment.
SESSION_SECRET = (
    __import__("os").environ.get("VEXIL_SESSION_SECRET")
    or "vexil-local-dev-secret-change-me"
).encode("utf-8")
SESSION_DAYS = 30
COOKIE_NAME = "vexil_session"

SEED_USER = "ddavis"
# Set VEXIL_SEED_PASS to create the ddavis account; without it the account is not seeded.
SEED_PASS = __import__("os").environ.get("VEXIL_SEED_PASS", "")


def _now() -> int:
    return int(time.time())


def _hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return salt, digest


def _verify_password(password: str, salt: str, digest: str) -> bool:
    _, check = _hash_password(password, salt)
    return hmac.compare_digest(check, digest)


def _empty_store() -> dict:
    return {
        "aliases": {},
        "history": {},
        "removedAliases": {},
        "status": {},
        "categoryStatus": {},
        "statusAt": {},
        "categoryStatusAt": {},
        "categoryRuns": {},
    }


def _flags_correct_unique(store: dict) -> int:
    history = store.get("history") or {}
    n = 0
    for attempts in history.values():
        if not isinstance(attempts, list):
            continue
        if any(isinstance(a, dict) and a.get("ok") for a in attempts):
            n += 1
    return n


def _flags_correct_total(store: dict) -> int:
    history = store.get("history") or {}
    n = 0
    for attempts in history.values():
        if not isinstance(attempts, list):
            continue
        n += sum(1 for a in attempts if isinstance(a, dict) and a.get("ok"))
    return n


def _title_from_id(cid: str) -> str:
    return " ".join(part.capitalize() for part in cid.replace("_", "-").split("-") if part)


_CONTINENT_STATES = {
    "Europe": "European states",
    "Asia": "Asian states",
    "Africa": "African states",
    "North America": "North American states",
    "South America": "South American states",
    "Oceania": "Oceanian states",
    "Antarctica": "Antarctic states",
}
_CONTINENTS = set(_CONTINENT_STATES)

_FOCUS_INDEX: dict[str, dict] | None = None


def _slug(s: str) -> str:
    import re
    import unicodedata

    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def _load_focus_index() -> dict[str, dict]:
    """Map flag id → specific practice focus {id, name} from data/*.js."""
    global _FOCUS_INDEX
    if _FOCUS_INDEX is not None:
        return _FOCUS_INDEX
    import re

    index: dict[str, dict] = {}
    # Support both JSON-style ("id":) and bare JS (id:) category objects.
    cat_re = re.compile(
        r"\{\s*['\"]?id['\"]?\s*:\s*['\"](?P<id>[^'\"]+)['\"]\s*,\s*"
        r"['\"]?name['\"]?\s*:\s*['\"](?P<name>[^'\"]+)['\"]\s*,\s*"
        r"['\"]?group['\"]?\s*:\s*['\"](?P<group>[^'\"]+)['\"]",
        re.M,
    )
    flag_name_re = re.compile(r"\{\s*['\"]?name['\"]?\s*:\s*['\"]([^'\"]+)['\"]")
    for path in sorted((ROOT / "data").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        if "FLAG_CATEGORIES" not in text:
            continue
        matches = list(cat_re.finditer(text))
        for i, m in enumerate(matches):
            cat_id = m.group("id")
            cat_name = m.group("name")
            group = m.group("group")
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            block = text[start:end]
            for fm in flag_name_re.finditer(block):
                flag_name = fm.group(1)
                rest = block[fm.end() : fm.end() + 1200]
                nxt = flag_name_re.search(rest)
                chunk = rest[: nxt.start()] if nxt else rest
                continent = re.search(r"['\"]continent['\"]\s*:\s*['\"]([^'\"]+)['\"]", chunk)
                country = re.search(r"['\"]country['\"]\s*:\s*['\"]([^'\"]+)['\"]", chunk)
                sovereign = re.search(r"['\"]sovereign['\"]\s*:\s*['\"]([^'\"]+)['\"]", chunk)
                fid = f"{cat_id}/{_slug(flag_name)}"
                if group == "countries" and continent:
                    c = continent.group(1)
                    index[fid] = {
                        "id": f"countries/{c}",
                        "name": _CONTINENT_STATES.get(c, f"{c} states"),
                    }
                elif group == "municipal":
                    nation = country.group(1) if country else ""
                    if nation and nation not in _CONTINENTS:
                        index[fid] = {
                            "id": f"municipal/{nation}",
                            "name": f"{nation} municipalities",
                        }
                    else:
                        index[fid] = {"id": cat_id, "name": cat_name}
                elif group == "miscellanea" and sovereign:
                    index[fid] = {
                        "id": f"miscellanea/{cat_name}/{sovereign.group(1)}",
                        "name": f"{cat_name} of {sovereign.group(1)}",
                    }
                else:
                    index[fid] = {"id": cat_id, "name": cat_name}
    _FOCUS_INDEX = index
    return index


def _favorite_from_history(store: dict) -> dict | None:
    index = _load_focus_index()
    scores: dict[str, int] = {}
    names: dict[str, str] = {}
    history = store.get("history") or {}
    for fid, attempts in history.items():
        if not isinstance(fid, str) or not isinstance(attempts, list) or not attempts:
            continue
        focus = index.get(fid)
        if not focus:
            cid = fid.split("/", 1)[0]
            if not cid or cid == "arg":
                continue
            focus = {"id": cid, "name": _title_from_id(cid)}
        scores[focus["id"]] = scores.get(focus["id"], 0) + len(attempts)
        names[focus["id"]] = focus["name"]
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], names.get(kv[0], kv[0]).lower()))
    for fid, count in ranked:
        if count <= 0:
            continue
        return {"id": fid, "name": names.get(fid, _title_from_id(fid)), "count": count}
    return None


def _favorite_category(store: dict) -> dict | None:
    # Prefer client-synced specific focuses (keys usually contain '/').
    runs = store.get("categoryRuns") or {}
    specific = False
    scores: dict[str, int] = {}
    names: dict[str, str] = {}
    if isinstance(runs, dict):
        for cid, val in runs.items():
            if not isinstance(cid, str) or not cid:
                continue
            if "/" in cid:
                specific = True
            if isinstance(val, dict):
                count = int(val.get("count") or 0)
                name = str(val.get("name") or "") or _title_from_id(cid)
            else:
                count = int(val or 0)
                name = _title_from_id(cid)
            if count <= 0:
                continue
            scores[cid] = count
            names[cid] = name
    if specific and scores:
        ranked = sorted(
            scores.items(),
            key=lambda kv: (-kv[1], names.get(kv[0], kv[0]).lower()),
        )
        cid, count = ranked[0]
        return {"id": cid, "name": names.get(cid, _title_from_id(cid)), "count": count}
    return _favorite_from_history(store)


def _account_stats(store: dict) -> dict:
    unique = _flags_correct_unique(store)
    fav = _favorite_category(store)
    return {
        "flagsCorrect": unique,
        "flagsCorrectUnique": unique,
        "flagsCorrectTotal": _flags_correct_total(store),
        "favoriteCategory": fav,
        "favoriteCategories": [fav] if fav else [],
    }


def _load_users() -> dict:
    if USERS_FILE.exists():
        try:
            data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("users"), dict):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {"users": {}}


def _save_users(data: dict) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _ensure_seed_user() -> None:
    data = _load_users()
    users = data["users"]
    if SEED_USER in users:
        users[SEED_USER]["admin"] = True
        _save_users(data)
        return
    if not SEED_PASS:
        return
    salt, digest = _hash_password(SEED_PASS)
    users[SEED_USER] = {
        "username": SEED_USER,
        "salt": salt,
        "passwordHash": digest,
        "email": "",
        "createdAt": _now(),
        "admin": True,
    }
    _save_users(data)
    # Seed progress from legacy shared file if present.
    progress_path = PROGRESS_DIR / f"{SEED_USER}.json"
    if not progress_path.exists() and LEGACY_PROGRESS.exists():
        try:
            legacy = json.loads(LEGACY_PROGRESS.read_text(encoding="utf-8"))
            if isinstance(legacy, dict):
                PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
                progress_path.write_text(
                    json.dumps(legacy, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
        except (json.JSONDecodeError, OSError):
            pass


def _progress_path(username: str) -> Path:
    safe = "".join(c for c in username if c.isalnum() or c in "-_")
    return PROGRESS_DIR / f"{safe}.json"


def _load_progress(username: str) -> dict:
    path = _progress_path(username)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out = _empty_store()
                for k in out:
                    if isinstance(data.get(k), dict):
                        out[k] = data[k]
                if isinstance(data.get("omnia"), dict):
                    out["omnia"] = data["omnia"]
                return out
        except (json.JSONDecodeError, OSError):
            pass
    return _empty_store()


def _save_progress(username: str, data: dict) -> None:
    path = _progress_path(username)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = _empty_store()
    for k in out:
        if isinstance(data.get(k), dict):
            out[k] = data[k]
    if isinstance(data.get("omnia"), dict):
        out["omnia"] = data["omnia"]
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _b64url(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    import base64

    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def _sign_session(username: str) -> str:
    exp = _now() + SESSION_DAYS * 86400
    payload = json.dumps({"u": username, "e": exp}, separators=(",", ":")).encode()
    sig = hmac.new(SESSION_SECRET, payload, hashlib.sha256).digest()
    return f"{_b64url(payload)}.{_b64url(sig)}"


def _verify_session(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        payload = _b64url_decode(payload_b64)
        sig = _b64url_decode(sig_b64)
        expect = hmac.new(SESSION_SECRET, payload, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expect):
            return None
        data = json.loads(payload.decode("utf-8"))
        if not isinstance(data, dict) or data.get("e", 0) < _now():
            return None
        username = data.get("u")
        if not isinstance(username, str) or not username:
            return None
        users = _load_users()["users"]
        if username not in users:
            return None
        return username
    except (ValueError, json.JSONDecodeError, OSError):
        return None


def _normalize_username(raw: str) -> str:
    return (raw or "").strip()


def _valid_username(username: str) -> bool:
    if len(username) < 2 or len(username) > 32:
        return False
    return all(c.isalnum() or c in "._-" for c in username)


_ensure_seed_user()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _cors(self):
        origin = self.headers.get("Origin") or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header(
            "Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS"
        )
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")

    def _json(self, status: int, obj: dict | list | None = None, set_cookie: str | None = None):
        body = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if obj is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
        else:
            self.send_header("Content-Length", "0")
        if set_cookie is not None:
            self.send_header("Set-Cookie", set_cookie)
        self._cors()
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _read_json(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def _session_cookie(self, token: str | None) -> str:
        if token is None:
            return (
                f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            )
        max_age = SESSION_DAYS * 86400
        return (
            f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"
        )

    def _current_user(self) -> str | None:
        cookie = SimpleCookie()
        raw = self.headers.get("Cookie")
        if raw:
            cookie.load(raw)
        morsel = cookie.get(COOKIE_NAME)
        token = morsel.value if morsel else None
        return _verify_session(unquote(token) if token else None)

    def do_OPTIONS(self):
        if self.path.startswith("/api/"):
            self.send_response(204)
            self._cors()
            self.end_headers()
            return
        self.send_error(404)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/auth/me":
            username = self._current_user()
            if not username:
                self._json(401, {"error": "not signed in"})
                return
            user = _load_users()["users"][username]
            store = _load_progress(username)
            self._json(
                200,
                {
                    "username": username,
                    "email": user.get("email") or "",
                    "createdAt": user.get("createdAt") or 0,
                    "admin": bool(user.get("admin")),
                    **_account_stats(store),
                },
            )
            return
        if path == "/api/progress":
            username = self._current_user()
            if not username:
                self._json(401, {"error": "not signed in"})
                return
            self._json(200, _load_progress(username))
            return
        super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/auth/signup":
            data = self._read_json()
            if data is None:
                self._json(400, {"error": "invalid json"})
                return
            username = _normalize_username(str(data.get("username") or ""))
            password = str(data.get("password") or "")
            email = str(data.get("email") or "").strip()
            if not _valid_username(username):
                self._json(400, {"error": "username must be 2–32 letters, numbers, ._-"})
                return
            if len(password) < 6:
                self._json(400, {"error": "password must be at least 6 characters"})
                return
            users_data = _load_users()
            if username.lower() in {u.lower() for u in users_data["users"]}:
                self._json(409, {"error": "username taken"})
                return
            salt, digest = _hash_password(password)
            users_data["users"][username] = {
                "username": username,
                "salt": salt,
                "passwordHash": digest,
                "email": email,
                "createdAt": _now(),
                "admin": username.lower() == SEED_USER.lower(),
            }
            _save_users(users_data)
            _save_progress(username, _empty_store())
            token = _sign_session(username)
            self._json(
                201,
                {
                    "username": username,
                    "createdAt": users_data["users"][username]["createdAt"],
                    "admin": bool(users_data["users"][username]["admin"]),
                    **_account_stats(_empty_store()),
                },
                set_cookie=self._session_cookie(token),
            )
            return

        if path == "/api/auth/login":
            data = self._read_json()
            if data is None:
                self._json(400, {"error": "invalid json"})
                return
            username = _normalize_username(str(data.get("username") or ""))
            password = str(data.get("password") or "")
            users = _load_users()["users"]
            user = users.get(username)
            if not user:
                # Case-insensitive lookup.
                for key, val in users.items():
                    if key.lower() == username.lower():
                        user = val
                        username = key
                        break
            if not user or not _verify_password(
                password, user["salt"], user["passwordHash"]
            ):
                self._json(401, {"error": "invalid username or password"})
                return
            if username.lower() == SEED_USER.lower():
                user["admin"] = True
                all_users = _load_users()
                all_users["users"][username] = user
                _save_users(all_users)
            token = _sign_session(username)
            store = _load_progress(username)
            self._json(
                200,
                {
                    "username": username,
                    "email": user.get("email") or "",
                    "createdAt": user.get("createdAt") or 0,
                    "admin": bool(user.get("admin")),
                    **_account_stats(store),
                },
                set_cookie=self._session_cookie(token),
            )
            return

        if path == "/api/auth/logout":
            self._json(204, None, set_cookie=self._session_cookie(None))
            return

        if path == "/api/account/reset":
            username = self._current_user()
            if not username:
                self._json(401, {"error": "not signed in"})
                return
            cur = _load_progress(username)
            reset = _empty_store()
            # Keep aliases / secret ARG state; clear quiz competency stats.
            reset["aliases"] = cur.get("aliases") or {}
            reset["removedAliases"] = cur.get("removedAliases") or {}
            if isinstance(cur.get("omnia"), dict):
                reset["omnia"] = cur["omnia"]
            _save_progress(username, reset)
            self._json(200, {"ok": True, **_account_stats(reset)})
            return

        self.send_error(404)

    def do_PUT(self):
        path = self.path.split("?", 1)[0]
        if path != "/api/progress":
            self.send_error(404)
            return
        username = self._current_user()
        if not username:
            self._json(401, {"error": "not signed in"})
            return
        data = self._read_json()
        if data is None:
            self._json(400, {"error": "invalid json"})
            return
        _save_progress(username, data)
        self._json(204, None)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(
        f"Serving {ROOT} at http://127.0.0.1:{PORT} "
        f"(users → {USERS_FILE}, progress → {PROGRESS_DIR}/)",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye", flush=True)
