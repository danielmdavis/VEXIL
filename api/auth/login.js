const {
  SEED_USER,
  getUser,
  putUser,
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
  let data;
  try {
    data = await readBody(req);
  } catch {
    data = null;
  }
  if (!data) {
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  const password = String(data.password || "");
  const user = await getUser(String(data.username || "").trim());
  if (!user || !verifyPassword(password, user.salt, user.passwordHash)) {
    sendJson(res, 401, { error: "invalid username or password" });
    return;
  }
  const username = user.username;
  if (username.toLowerCase() === SEED_USER.toLowerCase() && !user.admin) {
    user.admin = true;
    await putUser(user);
  }
  const store = await loadProgress(username);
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
    sessionCookie(await signSession(username))
  );
};
