const {
  SEED_USER,
  putUser,
  saveProgress,
  emptyStore,
  accountStats,
  hashPassword,
  signSession,
  sessionCookie,
  validUsername,
  readBody,
  sendJson,
  now,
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
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  if (!data) {
    sendJson(res, 400, { error: "invalid json" });
    return;
  }
  const username = String(data.username || "").trim();
  const password = String(data.password || "");
  const email = String(data.email || "").trim();
  if (!validUsername(username)) {
    sendJson(res, 400, { error: "username must be 2–32 letters, numbers, ._-" });
    return;
  }
  if (password.length < 6) {
    sendJson(res, 400, { error: "password must be at least 6 characters" });
    return;
  }
  const { salt, digest } = hashPassword(password);
  const user = {
    username,
    salt,
    passwordHash: digest,
    email,
    createdAt: now(),
    admin: username.toLowerCase() === SEED_USER.toLowerCase(),
  };
  if (!(await putUser(user, { onlyIfNew: true }))) {
    sendJson(res, 409, { error: "username taken" });
    return;
  }
  await saveProgress(username, emptyStore());
  sendJson(
    res,
    201,
    {
      username,
      createdAt: user.createdAt,
      admin: !!user.admin,
      ...accountStats(emptyStore()),
    },
    sessionCookie(await signSession(username))
  );
};
