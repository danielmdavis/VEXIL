const { saveState, readBody, sendJson } = require("./_lib/store");
const { loadEngine, loadPlayer, sealGuest, guestCookie } = require("./_lib/extras");

module.exports = async (req, res) => {
  if (req.method !== "POST") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  let event = null;
  try {
    event = await readBody(req);
  } catch {}
  if (!event) {
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  const engine = await loadEngine();
  if (!engine) {
    sendJson(res, 200, {});
    return;
  }
  const player = await loadPlayer(req);
  const { state, out } = engine.handle(player.state, event, { now: Date.now(), admin: player.admin });
  const changed = JSON.stringify(state) !== JSON.stringify(player.state || engine.fresh());
  let cookie;
  if (player.username) {
    if (changed || player.adopted) await saveState(player.username, state);
    if (player.adopted) cookie = guestCookie("");
  } else if (changed) {
    cookie = guestCookie(await sealGuest(state));
  }
  sendJson(res, 200, out, cookie);
};
