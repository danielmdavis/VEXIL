/** Shared account helpers for auth.html / account.html / app.js */
(function (global) {
  const AUTH_ME = "/api/auth/me";
  const AUTH_LOGIN = "/api/auth/login";
  const AUTH_SIGNUP = "/api/auth/signup";
  const AUTH_LOGOUT = "/api/auth/logout";
  const ACCOUNT_RESET = "/api/account/reset";

  async function parseJson(res) {
    try {
      return await res.json();
    } catch {
      return null;
    }
  }

  async function fetchMe() {
    try {
      const res = await fetch(AUTH_ME, { credentials: "include", cache: "no-store" });
      if (!res.ok) return null;
      return await parseJson(res);
    } catch {
      return null;
    }
  }

  async function login(username, password) {
    const res = await fetch(AUTH_LOGIN, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await parseJson(res);
    if (!res.ok) throw new Error((data && data.error) || "Sign in failed");
    return data;
  }

  async function signup(username, password, email) {
    const res = await fetch(AUTH_SIGNUP, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password, email: email || "" }),
    });
    const data = await parseJson(res);
    if (!res.ok) throw new Error((data && data.error) || "Sign up failed");
    return data;
  }

  async function logout() {
    try {
      await fetch(AUTH_LOGOUT, { method: "POST", credentials: "include" });
    } catch {}
  }

  async function resetStats() {
    const res = await fetch(ACCOUNT_RESET, {
      method: "POST",
      credentials: "include",
    });
    const data = await parseJson(res);
    if (!res.ok) throw new Error((data && data.error) || "Reset failed");
    return data;
  }

  function formatJoined(ts) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(undefined, {
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  }

  const THEME_NAMES = {
    acid: "Acid",
    dream: "Dream",
    bolshevik: "Bolshevik",
    midnight: "Midnight",
  };

  function applyThemeFromSession() {
    let t = "";
    try {
      t = sessionStorage.getItem("vexil-theme") || "";
    } catch {}
    if (t === "brutal" || t === "glitch") t = "bolshevik";
    if (t === "chrome") t = "dream";
    if (t && /^[a-z-]+$/.test(t)) document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
    const label = document.getElementById("theme-label");
    if (!label) return t;
    if (t && THEME_NAMES[t]) {
      label.textContent = THEME_NAMES[t];
      label.hidden = false;
    } else {
      label.textContent = "";
      label.hidden = true;
    }
    return t;
  }

  function bindThemeMenu() {
    const root = document.documentElement;
    const brand = document.querySelector(".brand");
    const btn = document.getElementById("logo-btn");
    const menu = document.getElementById("theme-menu");
    const label = document.getElementById("theme-label");
    if (!brand || !btn || !menu) return;
    const opts = Array.prototype.slice.call(menu.querySelectorAll(".logo-opt"));
    if (root.dataset.theme === "brutal" || root.dataset.theme === "glitch") {
      root.dataset.theme = "bolshevik";
    }
    if (root.dataset.theme === "chrome") root.dataset.theme = "dream";

    function mark() {
      const cur = root.dataset.theme || "";
      opts.forEach((o) => {
        o.setAttribute("aria-checked", String(o.dataset.themeOption === cur));
      });
      if (!label) return;
      if (cur && THEME_NAMES[cur]) {
        label.textContent = THEME_NAMES[cur];
        label.hidden = false;
      } else {
        label.textContent = "";
        label.hidden = true;
      }
    }

    function isOpen() {
      return menu.classList.contains("open");
    }

    function open(focusOption) {
      mark();
      menu.classList.add("open");
      btn.setAttribute("aria-expanded", "true");
      if (focusOption) {
        const active = opts.filter((o) => o.getAttribute("aria-checked") === "true")[0];
        (active || opts[0]).focus();
      }
    }

    function close(focusBtn) {
      menu.classList.remove("open");
      btn.setAttribute("aria-expanded", "false");
      if (focusBtn) btn.focus();
    }

    function persistTheme() {
      try {
        const t = root.dataset.theme || "";
        if (t) sessionStorage.setItem("vexil-theme", t);
        else sessionStorage.removeItem("vexil-theme");
      } catch {}
    }

    btn.addEventListener("click", (e) => {
      if (isOpen()) close(false);
      else open(e.detail === 0);
    });
    opts.forEach((o) => {
      o.addEventListener("click", () => {
        const t = o.dataset.themeOption;
        if (t) root.dataset.theme = t;
        else delete root.dataset.theme;
        persistTheme();
        mark();
        close(true);
        window.dispatchEvent(new CustomEvent("themechange"));
      });
    });
    document.addEventListener("pointerdown", (e) => {
      if (isOpen() && !brand.contains(e.target)) close(false);
    });
    document.addEventListener(
      "keydown",
      (e) => {
        if (!isOpen()) return;
        if (e.key === "Escape") {
          e.preventDefault();
          close(true);
          return;
        }
        const i = opts.indexOf(document.activeElement);
        if (i < 0) return;
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault();
          e.stopImmediatePropagation();
          opts[(i + (e.key === "ArrowRight" ? 1 : opts.length - 1)) % opts.length].focus();
        }
      },
      true
    );
    menu.addEventListener("focusout", (e) => {
      if (isOpen() && !brand.contains(e.relatedTarget)) close(false);
    });
    mark();
  }

  global.VexilAuth = {
    fetchMe,
    login,
    signup,
    logout,
    resetStats,
    formatJoined,
    applyThemeFromSession,
    bindThemeMenu,
    THEME_NAMES,
  };
})(typeof window !== "undefined" ? window : globalThis);
