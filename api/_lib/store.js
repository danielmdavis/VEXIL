const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const ROOT = path.join(__dirname, "..", "..");
// On Vercel the deploy FS is read-only; keep mutable account data under /tmp.
const DATA_ROOT = process.env.VERCEL
  ? path.join("/tmp", "vexil-data")
  : path.join(ROOT, "data");
const USERS_FILE = path.join(DATA_ROOT, "users.json");
const PROGRESS_DIR = path.join(DATA_ROOT, "user-progress");
const LEGACY_PROGRESS = path.join(ROOT, "data", "progress.json");
// Shipped with the deploy so ddavis progress/aliases survive Vercel cold starts.
const SEED_PROGRESS = path.join(ROOT, "data", "seed", "ddavis-progress.json");

const SEED_USER = "ddavis";
const SEED_PASS = "REDACTED";
const COOKIE_NAME = "vexil_session";
const SESSION_DAYS = 30;

function sessionSecret() {
  return Buffer.from(
    process.env.VEXIL_SESSION_SECRET || "vexil-local-dev-secret-change-me",
    "utf8"
  );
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
      if (!cid || cid === "arg") continue;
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

function loadUsers() {
  try {
    if (fs.existsSync(USERS_FILE)) {
      const data = JSON.parse(fs.readFileSync(USERS_FILE, "utf8"));
      if (data && typeof data === "object" && data.users) return data;
    }
  } catch {}
  return { users: {} };
}

function saveUsers(data) {
  fs.mkdirSync(path.dirname(USERS_FILE), { recursive: true });
  fs.writeFileSync(USERS_FILE, JSON.stringify(data, null, 2) + "\n", "utf8");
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
  if (data.omnia && typeof data.omnia === "object") out.omnia = data.omnia;
  return out;
}

function readProgressFile(file) {
  try {
    if (!fs.existsSync(file)) return null;
    return parseProgress(JSON.parse(fs.readFileSync(file, "utf8")));
  } catch {
    return null;
  }
}

function seedProgressFor(username) {
  if (String(username).toLowerCase() !== SEED_USER.toLowerCase()) return null;
  return readProgressFile(SEED_PROGRESS);
}

function loadProgress(username) {
  const file = progressPath(username);
  const existing = readProgressFile(file);
  if (existing) return existing;
  const seeded = seedProgressFor(username);
  if (seeded) {
    try {
      fs.mkdirSync(PROGRESS_DIR, { recursive: true });
      fs.writeFileSync(file, JSON.stringify(seeded, null, 2) + "\n", "utf8");
    } catch {}
    return seeded;
  }
  return emptyStore();
}

function saveProgress(username, data) {
  const out = emptyStore();
  for (const k of Object.keys(out)) {
    if (data[k] && typeof data[k] === "object") out[k] = data[k];
  }
  if (data.omnia && typeof data.omnia === "object") out.omnia = data.omnia;
  fs.mkdirSync(PROGRESS_DIR, { recursive: true });
  fs.writeFileSync(progressPath(username), JSON.stringify(out, null, 2) + "\n", "utf8");
}

function ensureSeedUser() {
  const data = loadUsers();
  if (data.users[SEED_USER]) {
    data.users[SEED_USER].admin = true;
    saveUsers(data);
    return;
  }
  const { salt, digest } = hashPassword(SEED_PASS);
  data.users[SEED_USER] = {
    username: SEED_USER,
    salt,
    passwordHash: digest,
    email: "",
    createdAt: now(),
    admin: true,
  };
  saveUsers(data);
  const p = progressPath(SEED_USER);
  if (fs.existsSync(p)) return;
  const seeded = seedProgressFor(SEED_USER);
  if (seeded) {
    try {
      fs.mkdirSync(PROGRESS_DIR, { recursive: true });
      fs.writeFileSync(p, JSON.stringify(seeded, null, 2) + "\n", "utf8");
    } catch {}
    return;
  }
  if (fs.existsSync(LEGACY_PROGRESS)) {
    try {
      const legacy = JSON.parse(fs.readFileSync(LEGACY_PROGRESS, "utf8"));
      if (legacy && typeof legacy === "object") {
        fs.mkdirSync(PROGRESS_DIR, { recursive: true });
        fs.writeFileSync(p, JSON.stringify(legacy, null, 2) + "\n", "utf8");
      }
    } catch {}
  }
}

function signSession(username) {
  const payload = Buffer.from(
    JSON.stringify({ u: username, e: now() + SESSION_DAYS * 86400 }),
    "utf8"
  );
  const sig = crypto.createHmac("sha256", sessionSecret()).update(payload).digest();
  return `${b64url(payload)}.${b64url(sig)}`;
}

function verifySession(token) {
  if (!token || !token.includes(".")) return null;
  try {
    const [payloadB64, sigB64] = token.split(".");
    const payload = b64urlDecode(payloadB64);
    const sig = b64urlDecode(sigB64);
    const expect = crypto.createHmac("sha256", sessionSecret()).update(payload).digest();
    if (!crypto.timingSafeEqual(sig, expect)) return null;
    const data = JSON.parse(payload.toString("utf8"));
    if (!data || data.e < now()) return null;
    const users = loadUsers().users;
    if (!users[data.u]) return null;
    return data.u;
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

function currentUser(req) {
  ensureSeedUser();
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
  SEED_USER,
  emptyStore,
  flagsCorrectUnique,
  flagsCorrectTotal,
  favoriteCategory,
  accountStats,
  hashPassword,
  verifyPassword,
  loadUsers,
  saveUsers,
  loadProgress,
  saveProgress,
  ensureSeedUser,
  signSession,
  currentUser,
  sessionCookie,
  validUsername,
  readBody,
  sendJson,
  now,
};
