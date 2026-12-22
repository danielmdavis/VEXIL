/** Talks to /api/live: reports what happened, applies whatever the server sends back. */
(function (global) {
  let queue = Promise.resolve();
  const listeners = [];

  // One at a time, in order, so replies can't overtake each other.
  function send(event) {
    const theme = document.documentElement.dataset.theme || "";
    const job = queue.then(async () => {
      try {
        const res = await fetch("/api/live", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ theme, ...event }),
        });
        return res.ok ? await res.json() : null;
      } catch {
        return null;
      }
    });
    queue = job;
    return job;
  }

  // A piece is { id, css, js, … }; js runs with `host` (what the page offers) and the piece.
  function run(piece, host) {
    if (piece.css && !document.getElementById(`live-${piece.id}`)) {
      const style = document.createElement("style");
      style.id = `live-${piece.id}`;
      style.textContent = piece.css;
      document.head.appendChild(style);
    }
    return piece.js ? new Function("host", "piece", piece.js)(host, piece) : null;
  }

  // Sends, runs any pieces that came back, then tells listeners.
  async function ask(event, host) {
    const out = await send(event);
    if (!out) return null;
    for (const p of out.run || []) run(p, host);
    listeners.forEach((fn) => fn(out));
    return out;
  }

  global.VexilLive = { ask, run, onReply: (fn) => listeners.push(fn) };
})(window);
