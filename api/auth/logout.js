const { sessionCookie, sendJson } = require("../_lib/store");

module.exports = (req, res) => {
  if (req.method !== "POST") {
    sendJson(res, 405, { error: "method not allowed" });
    return;
  }
  sendJson(res, 204, null, sessionCookie(null));
};
