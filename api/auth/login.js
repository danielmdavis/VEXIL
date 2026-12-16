const {
  SEED_USER,
  ensureSeedUser,
  loadUsers,
  saveUsers,
  loadProgress,
  accountStats,
  verifyPassword,
  signSession,
  sessionCookie,
  readBody,
  sendJson,
} = require("../_lib/store");

module.exports = async (req, res) => {
  if (req.method !== "POST") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  ensureSeedUser();
  let data;
  try {
    data = await readBody(req);
  } catch {
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  if (!data) {
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  let username = String(data.username || "").trim();
  const password = String(data.password || "");
  const usersData = loadUsers();
  let user = usersData.users[username];
  if (!user) {
    for (const [key, val] of Object.entries(usersData.users)) {
      if (key.toLowerCase() === username.toLowerCase()) {
        user = val;
        username = key;
        break;
      }
    }
  }
  if (!user || !verifyPassword(password, user.salt, user.passwordHash)) {
    sendJson(res, 401, { error: "invalid username or password" });
    return;
  }
  if (username.toLowerCase() === SEED_USER.toLowerCase()) {
    user.admin = true;
    usersData.users[username] = user;
    saveUsers(usersData);
  }
  const store = loadProgress(username);
  sendJson(
    res,
    200,
    {
      username,
      email: user.email || "",
      createdAt: user.createdAt || 0,
      admin: !!user.admin,
      ...accountStats(store),
    },
    sessionCookie(signSession(username))
  );
};
