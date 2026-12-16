const {
  ensureSeedUser,
  currentUser,
  loadProgress,
  saveProgress,
  readBody,
  sendJson,
} = require("./_lib/store");

module.exports = async (req, res) => {
  ensureSeedUser();
  const username = currentUser(req);
  if (!username) {
    sendJson(res, 401, { error: "not signed in" });
    return;
  }
  if (req.method === "GET") {
    sendJson(res, 200, loadProgress(username));
    return;
  }
  if (req.method === "PUT") {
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
    saveProgress(username, data);
    sendJson(res, 204, null);
    return;
  }
  sendJson(res, 405, { error: "method not allowed" });
};
