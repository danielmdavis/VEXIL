const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const ROOT = path.join(__dirname, "..", "..");
// Local dev keeps accounts in files; on Vercel they live in Upstash Redis.
const USERS_FILE = path.join(ROOT, "data", "users.json");
const PROGRESS_DIR = path.join(ROOT, "data", "user-progress");
const STATE_DIR = path.join(ROOT, "data", "local-state");

const COOKIE_NAME = "vexil_session";
const SESSION_DAYS = 30;

const REDIS_URL = process.env.KV_REST_API_URL || process.env.UPSTASH_REDIS_REST_URL;
const REDIS_TOKEN = process.env.KV_REST_API_TOKEN || process.env.UPSTASH_REDIS_REST_TOKEN;
const useRedis = !!(REDIS_URL && REDIS_TOKEN);

async function redis(...command) {
  const r = await fetch(REDIS_URL, {
    method: "POST",
    headers: { Authorization: `Bearer ${REDIS_TOKEN}`, "Content-Type": "application/json" },
    body: JSON.stringify(command),
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok || body.error) throw new Error(`redis ${command[0]}: ${body.error || r.status}`);
  return body.result;
}

function requireStore() {
  // Without Redis, Vercel would write to a temp folder that is wiped on restart.
  if (process.env.VERCEL && !useRedis) throw new Error("account store is not configured");
}

const userKey = (name) => `vexil:user:${String(name).toLowerCase()}`;
const stateKey = (name) => `vexil:state:${String(name).toLowerCase()}`;
const progressKey = (name) => `vexil:progress:${String(name).toLowerCase()}`;

let cachedSecret = null;
async function sessionSecret() {
  if (cachedSecret) return cachedSecret;
  let secret = process.env.VEXIL_SESSION_SECRET;
  if (!secret && useRedis) {
    // Generated once and kept in the store, so no secret lives in the code.
    await redis("SET", "vexil:session-secret", crypto.randomBytes(32).toString("hex"), "NX");
    secret = await redis("GET", "vexil:session-secret");
  }
  requireStore();
  cachedSecret = Buffer.from(secret || "vexil-local-dev-secret", "utf8");
  return cachedSecret;
}

function now() {
  return Math.floor(Date.now() / 1000);
}

function emptyStore() {
  return {
    aliases: {},
    history: {},
    removedAliases: {},
    status: {},
    categoryStatus: {},
    statusAt: {},
    categoryStatusAt: {},
    categoryRuns: {},
  };
}

function flagsCorrectUnique(store) {
  const history = store.history || {};
  let n = 0;
  for (const attempts of Object.values(history)) {
    if (!Array.isArray(attempts)) continue;
    if (attempts.some((a) => a && a.ok)) n += 1;
  }
  return n;
}

function flagsCorrectTotal(store) {
  const history = store.history || {};
  let n = 0;
  for (const attempts of Object.values(history)) {
    if (!Array.isArray(attempts)) continue;
    n += attempts.filter((a) => a && a.ok).length;
  }
  return n;
}

function titleFromId(cid) {
  return String(cid || "")
    .split(/[-_]/)
    .filter(Boolean)
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(" ");
}

function favoriteCategory(store) {
  const runs = store.categoryRuns || {};
  let scores = {};
  let names = {};
  let hasRuns = false;
  for (const [cid, val] of Object.entries(runs)) {
    if (!cid) continue;
    let count = 0;
    let name = titleFromId(cid);
    if (val && typeof val === "object") {
      count = Number(val.count) || 0;
      name = val.name || name;
    } else {
      count = Number(val) || 0;
    }
    if (count > 0) hasRuns = true;
    scores[cid] = count;
    names[cid] = name;
  }
  if (!hasRuns) {
    scores = {};
    names = {};
    for (const [fid, attempts] of Object.entries(store.history || {})) {
      if (!Array.isArray(attempts) || !attempts.length) continue;
      const cid = String(fid).split("/")[0];
      if (!cid) continue;
      scores[cid] = (scores[cid] || 0) + attempts.length;
      names[cid] = titleFromId(cid);
    }
  }
  const ranked = Object.entries(scores)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1] || names[a[0]].localeCompare(names[b[0]]));
  if (!ranked.length) return null;
  const [id, count] = ranked[0];
  return { id, name: names[id] || titleFromId(id), count };
}

function accountStats(store) {
  const unique = flagsCorrectUnique(store);
  const fav = favoriteCategory(store);
  return {
    flagsCorrect: unique,
    flagsCorrectUnique: unique,
    flagsCorrectTotal: flagsCorrectTotal(store),
    favoriteCategory: fav,
    favoriteCategories: fav ? [fav] : [],
  };
}

function hashPassword(password, salt) {
  const s = salt || crypto.randomBytes(16).toString("hex");
  const digest = crypto
    .pbkdf2Sync(password, s, 120000, 32, "sha256")
    .toString("hex");
  return { salt: s, digest };
}

function verifyPassword(password, salt, digest) {
  const check = hashPassword(password, salt).digest;
  try {
    return crypto.timingSafeEqual(Buffer.from(check, "hex"), Buffer.from(digest, "hex"));
  } catch {
    return false;
  }
}

function b64url(buf) {
  return Buffer.from(buf)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/g, "");
}

function b64urlDecode(s) {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  return Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/") + pad, "base64");
}

function readJson(file) {
  try {
    if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {}
  return null;
}

function writeJson(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(data, null, 2) + "\n", "utf8");
}

function loadUsersFile() {
  const data = readJson(USERS_FILE);
  return data && typeof data === "object" && data.users ? data : { users: {} };
}

// Looks a user up case-insensitively; returns the stored record or null.
async function getUser(name) {
  requireStore();
  if (!name) return null;
  if (useRedis) {
    const raw = await redis("GET", userKey(name));
    return raw ? JSON.parse(raw) : null;
  }
  const users = loadUsersFile().users;
  const key = Object.keys(users).find((k) => k.toLowerCase() === String(name).toLowerCase());
  return key ? { ...users[key], username: users[key].username || key } : null;
}

// Saves a user record. With onlyIfNew, returns false if the name is taken.
async function putUser(user, { onlyIfNew = false } = {}) {
  requireStore();
  if (useRedis) {
    const args = ["SET", userKey(user.username), JSON.stringify(user)];
    if (onlyIfNew) args.push("NX");
    return (await redis(...args)) === "OK";
  }
  const data = loadUsersFile();
  const taken = Object.keys(data.users).find(
    (k) => k.toLowerCase() === user.username.toLowerCase()
  );
  if (taken && onlyIfNew) return false;
  data.users[taken || user.username] = user;
  writeJson(USERS_FILE, data);
  return true;
}

function progressPath(username) {
  const safe = String(username).replace(/[^a-zA-Z0-9_-]/g, "");
  return path.join(PROGRESS_DIR, `${safe}.json`);
}

function parseProgress(data) {
  if (!data || typeof data !== "object") return emptyStore();
  const out = emptyStore();
  for (const k of Object.keys(out)) {
    if (data[k] && typeof data[k] === "object") out[k] = data[k];
  }
  return out;
}

async function loadProgress(username) {
  requireStore();
  if (useRedis) {
    const raw = await redis("GET", progressKey(username));
    return parseProgress(raw ? JSON.parse(raw) : null);
  }
  return parseProgress(readJson(progressPath(username)));
}

async function saveProgress(username, data) {
  requireStore();
  const out = parseProgress(data);
  if (useRedis) {
    await redis("SET", progressKey(username), JSON.stringify(out));
    return;
  }
  writeJson(progressPath(username), out);
}

// Per-account state for api/live. Only the server writes it.
async function loadState(username) {
  requireStore();
  if (useRedis) {
    const raw = await redis("GET", stateKey(username));
    return raw ? JSON.parse(raw) : null;
  }
  return readJson(path.join(STATE_DIR, path.basename(progressPath(username))));
}

async function saveState(username, state) {
  requireStore();
  if (useRedis) await redis("SET", stateKey(username), JSON.stringify(state));
  else writeJson(path.join(STATE_DIR, path.basename(progressPath(username))), state);
}

async function signSession(username) {
  const payload = Buffer.from(
    JSON.stringify({ u: username, e: now() + SESSION_DAYS * 86400 }),
    "utf8"
  );
  const sig = crypto.createHmac("sha256", await sessionSecret()).update(payload).digest();
  return `${b64url(payload)}.${b64url(sig)}`;
}

async function verifySession(token) {
  if (!token || !token.includes(".")) return null;
  try {
    const [payloadB64, sigB64] = token.split(".");
    const payload = b64urlDecode(payloadB64);
    const sig = b64urlDecode(sigB64);
    const expect = crypto.createHmac("sha256", await sessionSecret()).update(payload).digest();
    if (!crypto.timingSafeEqual(sig, expect)) return null;
    const data = JSON.parse(payload.toString("utf8"));
    if (!data || data.e < now()) return null;
    const user = await getUser(data.u);
    return user ? user.username : null;
  } catch {
    return null;
  }
}

function parseCookies(header) {
  const out = {};
  if (!header) return out;
  for (const part of header.split(";")) {
    const i = part.indexOf("=");
    if (i < 0) continue;
    const k = part.slice(0, i).trim();
    const v = part.slice(i + 1).trim();
    out[k] = decodeURIComponent(v);
  }
  return out;
}

function sessionCookie(token) {
  if (!token) {
    return `${COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0`;
  }
  const maxAge = SESSION_DAYS * 86400;
  const secure = process.env.VERCEL ? "; Secure" : "";
  return `${COOKIE_NAME}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

async function currentUser(req) {
  const cookies = parseCookies(req.headers.cookie || req.headers.Cookie);
  return verifySession(cookies[COOKIE_NAME]);
}

function validUsername(username) {
  if (username.length < 2 || username.length > 32) return false;
  return /^[a-zA-Z0-9._-]+$/.test(username);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      try {
        const raw = Buffer.concat(chunks).toString("utf8") || "{}";
        const data = JSON.parse(raw);
        resolve(data && typeof data === "object" ? data : null);
      } catch (e) {
        reject(e);
      }
    });
    req.on("error", reject);
  });
}

function sendJson(res, status, obj, setCookie) {
  const headers = {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  };
  if (setCookie) headers["Set-Cookie"] = setCookie;
  res.writeHead(status, headers);
  res.end(obj == null ? "" : JSON.stringify(obj));
}

module.exports = {
  emptyStore,
  flagsCorrectUnique,
  flagsCorrectTotal,
  favoriteCategory,
  accountStats,
  hashPassword,
  verifyPassword,
  getUser,
  putUser,
  loadProgress,
  saveProgress,
  loadState,
  saveState,
  sessionSecret,
  parseCookies,
  redis,
  useRedis,
  signSession,
  currentUser,
  sessionCookie,
  validUsername,
  readBody,
  sendJson,
  now,
};
