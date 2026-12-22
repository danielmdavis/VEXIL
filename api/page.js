// Any path that isn't a file lands here (see vercel.json); unknown pages are a plain 404.
const { loadEngine, loadPlayer } = require("./_lib/extras");

module.exports = async (req, res) => {
  const url = new URL(req.url, "http://x");
  const name = url.searchParams.get("p") || url.pathname.slice(1);
  const engine = await loadEngine();
  const html = engine && engine.page(name, (await loadPlayer(req)).state);
  res.writeHead(html ? 200 : 404, {
    "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
  });
  res.end(html || "<!doctype html><title>404</title><p>404: page not found. <a href=\"/\">VEXIL</a></p>");
};
