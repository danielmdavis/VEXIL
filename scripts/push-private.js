#!/usr/bin/env node
// Uploads private/ to the live site's store. Live within a minute; no deploy needed.
//   node scripts/push-private.js          upload
//   node scripts/push-private.js --pull   restore private/ from the store
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { execFileSync } = require("child_process");

const ROOT = path.join(__dirname, "..");
const DIR = path.join(ROOT, "private");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "vexil-"));
try {
  const envFile = path.join(tmp, "env");
  execFileSync("npx", ["-y", "vercel", "env", "pull", envFile, "--environment=production", "-y"],
    { cwd: ROOT, stdio: "ignore" });
  for (const line of fs.readFileSync(envFile, "utf8").split("\n")) {
    const m = /^(KV_REST_API_(?:URL|TOKEN))="?(.*?)"?$/.exec(line);
    if (m) process.env[m[1]] = m[2];
  }
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}

const { redis, useRedis } = require("../api/_lib/store");
const { readDir } = require("../api/_lib/extras");

(async () => {
  if (!useRedis) throw new Error("no store settings came back from Vercel");
  if (process.argv.includes("--pull")) {
    if (fs.existsSync(DIR)) throw new Error("private/ already exists; move it aside first");
    const files = JSON.parse(await redis("GET", "vexil:private:bundle"));
    for (const [name, data] of Object.entries(files)) {
      const p = path.join(DIR, name);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(p, Buffer.from(data, "base64"));
    }
    console.log(`Restored ${Object.keys(files).length} files.`);
    return;
  }
  const bundle = JSON.stringify(readDir());
  const version = crypto.createHash("sha256").update(bundle).digest("hex");
  await redis("SET", "vexil:private:bundle", bundle);
  await redis("SET", "vexil:private:version", version);
  console.log(`Uploaded ${(bundle.length / 1024).toFixed(0)} KB, version ${version.slice(0, 8)}.`);
})().catch((e) => { console.error(e.message); process.exit(1); });
