const {
  ensureSeedUser,
  currentUser,
  loadProgress,
  saveProgress,
  emptyStore,
  accountStats,
  sendJson,
} = require("../_lib/store");

module.exports = (req, res) => {
  if (req.method !== "POST") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  ensureSeedUser();
  const username = currentUser(req);
  if (!username) {
    sendJson(res, 401, { error: "not signed in" });
    return;
  }
  const cur = loadProgress(username);
  const reset = emptyStore();
  reset.aliases = cur.aliases || {};
  reset.removedAliases = cur.removedAliases || {};
  if (cur.omnia && typeof cur.omnia === "object") reset.omnia = cur.omnia;
  saveProgress(username, reset);
  sendJson(res, 200, { ok: true, ...accountStats(reset) });
};
