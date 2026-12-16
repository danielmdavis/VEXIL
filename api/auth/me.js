const {
  ensureSeedUser,
  currentUser,
  loadUsers,
  loadProgress,
  accountStats,
  sendJson,
} = require("../_lib/store");

module.exports = (req, res) => {
  if (req.method !== "GET") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  ensureSeedUser();
  const username = currentUser(req);
  if (!username) {
    sendJson(res, 401, { error: "not signed in" });
    return;
  }
  const user = loadUsers().users[username];
  const store = loadProgress(username);
  sendJson(res, 200, {
    username,
    email: user.email || "",
    createdAt: user.createdAt || 0,
    admin: !!user.admin,
    ...accountStats(store),
  });
};
