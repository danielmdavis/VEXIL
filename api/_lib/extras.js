// Loads the private bundle: from private/ in local dev, from Redis when deployed.
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const store = require("./store");

const DIR = path.join(__dirname, "..", "..", "private");
const RECHECK_MS = 60 * 1000;
let cached = null; // { version, engine, checkedAt }

function readDir(dir = DIR, base = "") {
  const files = {};
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name.startsWith(".")) continue;
    const p = path.join(dir, e.name), key = base + e.name;
    if (e.isDirectory()) Object.assign(files, readDir(p, `${key}/`));
    else files[key] = fs.readFileSync(p).toString("base64");
  }
  return files;
}

function build(files) {
  const mod = { exports: {} };
  new Function("module", Buffer.from(files["engine.js"], "base64").toString("utf8"))(mod);
  return mod.exports(files);
}

async function loadEngine() {
  if (!store.useRedis) return fs.existsSync(path.join(DIR, "engine.js")) ? build(readDir()) : null;
  if (cached && Date.now() - cached.checkedAt < RECHECK_MS) return cached.engine;
  const version = await store.redis("GET", "vexil:private:version");
  if (!version) return null;
  if (cached?.version !== version) {
    cached = { version, engine: build(JSON.parse(await store.redis("GET", "vexil:private:bundle"))) };
  }
  cached.checkedAt = Date.now();
  return cached.engine;
}

// Guests carry their own state in an encrypted cookie; accounts keep it in the store.
const COOKIE = "vexil_guest";
const guestKey = async () =>
  crypto.createHmac("sha256", await store.sessionSecret()).update("guest-state").digest();

async function sealGuest(state) {
  const iv = crypto.randomBytes(12);
  const c = crypto.createCipheriv("aes-256-gcm", await guestKey(), iv);
  const body = Buffer.concat([c.update(JSON.stringify(state), "utf8"), c.final()]);
  return Buffer.concat([iv, c.getAuthTag(), body]).toString("base64url");
}

async function openGuest(req) {
  try {
    const raw = Buffer.from(store.parseCookies(req.headers.cookie)[COOKIE], "base64url");
    const d = crypto.createDecipheriv("aes-256-gcm", await guestKey(), raw.subarray(0, 12));
    d.setAuthTag(raw.subarray(12, 28));
    return JSON.parse(Buffer.concat([d.update(raw.subarray(28)), d.final()]).toString("utf8"));
  } catch {
    return null;
  }
}

const guestCookie = (value) =>
  `${COOKIE}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${value ? 31536000 : 0}`
  + (process.env.VERCEL ? "; Secure" : "");

// → { username, admin, state, adopted }. A new account takes over its guest state.
async function loadPlayer(req) {
  const username = await store.currentUser(req);
  const guest = await openGuest(req);
  if (!username) return { username: null, admin: false, state: guest, adopted: false };
  const [user, saved] = await Promise.all([store.getUser(username), store.loadState(username)]);
  return { username, admin: !!user?.admin, state: saved || guest, adopted: !!guest };
}

module.exports = { readDir, loadEngine, loadPlayer, sealGuest, guestCookie };
