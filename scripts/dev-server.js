#!/usr/bin/env node
// Local dev server: static files + api/ handlers, no Vercel CLI needed.
// `vercel dev` 404s on non-ASCII file names (é, –, etc.), which breaks ~50 flags.
// Usage: node scripts/dev-server.js [port]   (default 5317)

const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const PORT = Number(process.argv[2]) || 5317;

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
  ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon",
  ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf",
  ".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg", ".txt": "text/plain; charset=utf-8",
};

// Never serve these, mirroring what a deploy wouldn't expose.
const BLOCKED = /(^|\/)(\.[^/]*|api|node_modules|private|scripts|data\/local-state|data\/users\.json|data\/user-progress)(\/|$)/;

function inside(p) {
  const rel = path.relative(ROOT, p);
  return rel && !rel.startsWith("..") && !path.isAbsolute(rel);
}

function fileFor(urlPath) {
  const base = path.resolve(ROOT, `.${urlPath}`);
  if (!inside(base) && base !== ROOT) return null;
  // cleanUrls: /about -> about.html, / -> index.html
  const candidates = [base, `${base}.html`, path.join(base, "index.html")];
  for (const c of candidates) {
    try {
      const nfc = c.normalize("NFC");
      for (const p of nfc === c ? [c] : [c, nfc]) {
        if (fs.statSync(p).isFile()) return p;
      }
    } catch {}
  }
  return null;
}

async function handleApi(req, res, urlPath) {
  const mod = path.join(ROOT, `${urlPath}.js`);
  if (!inside(mod) || urlPath.includes("/_") || !fs.existsSync(mod)) {
    res.writeHead(404, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "not found" }));
    return;
  }
  try {
    delete require.cache[require.resolve(mod)]; // pick up edits without restarting
    await require(mod)(req, res);
  } catch (e) {
    console.error(`[api] ${urlPath}:`, e);
    if (!res.headersSent) res.writeHead(500, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "server error" }));
  }
}

http.createServer(async (req, res) => {
  let urlPath;
  try {
    urlPath = decodeURIComponent(new URL(req.url, "http://x").pathname);
  } catch {
    res.writeHead(400).end();
    return;
  }
  if (urlPath.startsWith("/api/")) return handleApi(req, res, urlPath.replace(/\/$/, ""));

  // cleanUrls: /about.html -> /about
  if (urlPath.endsWith(".html")) {
    const clean = urlPath === "/index.html" ? "/" : urlPath.slice(0, -5);
    res.writeHead(308, { Location: clean }).end();
    return;
  }

  const file = !BLOCKED.test(urlPath.slice(1)) && fileFor(urlPath);
  if (!file) {
    // Same as the rewrite in vercel.json.
    const page = /^\/([a-z0-9-]+)$/.exec(urlPath);
    if (page) {
      req.url = `/api/page?p=${page[1]}`;
      return handleApi(req, res, "/api/page");
    }
    const notFound = path.join(ROOT, "404.html");
    res.writeHead(404, { "Content-Type": TYPES[".html"] });
    res.end(fs.existsSync(notFound) ? fs.readFileSync(notFound) : "Not found");
    return;
  }
  res.writeHead(200, {
    "Content-Type": TYPES[path.extname(file).toLowerCase()] || "application/octet-stream",
    "Cache-Control": "no-cache",
  });
  fs.createReadStream(file).pipe(res);
}).listen(PORT, "127.0.0.1", () => {
  console.log(`VEXIL dev server ready at http://localhost:${PORT}`);
});
