const { currentUser, getUser, loadProgress, accountStats, sendJson } = require("../_lib/store");

module.exports = async (req, res) => {
  if (req.method !== "GET") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  const username = await currentUser(req);
  if (!username) {
    sendJson(res, 401, { error: "not signed in" });
    return;
  }
  const user = await getUser(username);
  const store = await loadProgress(username);
  sendJson(res, 200, {
    username,
    email: user.email || "",
    createdAt: user.createdAt || 0,
    admin: !!user.admin,
    ...accountStats(store),
  });
};
