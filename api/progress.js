const { currentUser, loadProgress, saveProgress, readBody, sendJson } = require("./_lib/store");

module.exports = async (req, res) => {
  const username = await currentUser(req);
  if (!username) {
    sendJson(res, 401, { error: "not signed in" });
    return;
  }
  if (req.method === "GET") {
    sendJson(res, 200, await loadProgress(username));
    return;
  }
  if (req.method === "PUT") {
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
    await saveProgress(username, data);
    sendJson(res, 204, null);
    return;
  }
  sendJson(res, 405, { error: "method not allowed" });
};
