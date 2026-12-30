(() => {
  "use strict";

  // ---------- Data ----------

  const slug = (s) =>
    s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  // Data files may extend a category defined elsewhere (same id): merge their flag lists.
  const RAW_CATEGORIES = [];
  for (const cat of window.FLAG_CATEGORIES || []) {
    const prev = RAW_CATEGORIES.find((c) => c.id === cat.id);
    if (prev) prev.flags = [...prev.flags, ...cat.flags];
    else RAW_CATEGORIES.push({ ...cat, flags: [...cat.flags] });
  }

  // Shared records: a flag listed in several categories is ONE record (one id, one score).
  // Data marks extra listings as { ref: "<category id>/<slug>", aliases?: [...] }; their
  // aliases (e.g. a people's name) join the record everywhere.
  const refAliases = {};
  for (const cat of RAW_CATEGORIES) {
    for (const f of cat.flags) {
      if (f.ref && f.aliases) refAliases[f.ref] = [...(refAliases[f.ref] || []), ...f.aliases];
    }
  }

  const canonical = (cat) => ({
    ...cat,
    flags: cat.flags.filter((f) => !f.ref).map((f) => {
      const { alt, aliases: dataAliases, country: flagCountry, ...rest } = f;
      const id = `${cat.id}/${slug(f.name)}`;
      return {
        ...rest,
        aliases: [...new Set([...(dataAliases || alt || []), ...(refAliases[id] || [])])],
        variants: (f.variants || [{ label: "", image: f.image, quizImage: f.quizImage }])
          .map((v) => ({ ...v, quizImage: v.quizImage || v.image })),
        id,
        categoryId: cat.id,
        categoryName: cat.name,
        group: cat.group,
        // Category country groups the tree (e.g. "Europe"); flag country is the host nation.
        country: cat.country || flagCountry,
        hostCountry: flagCountry || cat.country || null,
        state: f.state || null,
        miscGroup: cat.miscGroup || cat.name,
        formerIds: f.formerIds || [],
        era: cat.era || null,
        tail: !!cat.tail,
        solo: !!cat.solo,
      };
    }),
  });
  const CANONICAL = RAW_CATEGORIES.map(canonical);
  // Every record once, in its own category. Quizzes, stats and counts use this.
  const ALL_FLAGS = CANONICAL.flatMap((c) => c.flags);
  const RECORDS = new Map(ALL_FLAGS.map((f) => [f.id, f]));

  // A shared listing is the record itself, placed in another category for the trees only.
  // `listedIn` keeps the placing category; the record's own data (kind, lineage) is untouched.
  const CATEGORIES = CANONICAL.map((cat) => {
    const raw = RAW_CATEGORIES.find((c) => c.id === cat.id);
    const listings = raw.flags.filter((f) => f.ref).map((f) => {
      const rec = RECORDS.get(f.ref);
      if (!rec) {
        console.warn(`Shared listing in ${cat.id} points at unknown record ${f.ref}`);
        return null;
      }
      return {
        ...rec,
        categoryId: cat.id, categoryName: cat.name, group: cat.group,
        era: cat.era || null, miscGroup: cat.miscGroup || cat.name,
        home: undefined, listedIn: cat.id, record: rec,
        // Where this list files it, when that differs from the record itself.
        ...(f.status ? { status: f.status } : {}),
        ...(f.continent ? { continent: f.continent } : {}),
      };
    }).filter(Boolean);
    return { ...cat, flags: [...cat.flags, ...listings] };
  });
  // Every listing (records + shared listings): only for building category trees.
  const LISTINGS = CATEGORIES.flatMap((c) => c.flags);
  const recordOf = (f) => (f && f.record) || f;

  // Categories the server adds for this player and theme. They come and go as a set.
  let liveIds = new Set();
  const seenLive = new Set();
  function setLiveCategories(cats) {
    const drop = (list, test) => {
      for (let i = list.length - 1; i >= 0; i--) if (test(list[i])) list.splice(i, 1);
    };
    drop(ALL_FLAGS, (f) => liveIds.has(f.categoryId));
    drop(LISTINGS, (f) => liveIds.has(f.categoryId));
    drop(CATEGORIES, (c) => liveIds.has(c.id));
    liveIds = new Set(cats.map((c) => c.id));
    for (const cat of cats.map(canonical)) {
      CATEGORIES.push(cat);
      ALL_FLAGS.push(...cat.flags);
      LISTINGS.push(...cat.flags);
      for (const f of cat.flags) {
        // New arrivals start unselected, like everything outside Countries.
        if (!seenLive.has(f.id)) setup.excluded.add(f.id);
        seenLive.add(f.id);
      }
    }
    rebuildFlagNameKeys();
  }

  // A loose item is shown but never scored, answered or counted.
  const isLoose = (f) => !!(f && f.loose);
  let authUser = null;
  // A gallery item the server placed this session: { key, item }.
  let placed = null;

  // True while the theme label shows something other than the theme's name.
  let labelHeld = false;

  function setThemeLabelText(text) {
    const label = document.getElementById("theme-label");
    if (!label) return;
    if (text) {
      label.textContent = text;
      label.hidden = false;
    } else {
      label.textContent = "";
      label.hidden = true;
    }
  }

  function clearHeldLabel() {
    if (!labelHeld) return;
    labelHeld = false;
    const theme = document.documentElement.dataset.theme || "";
    const names = { acid: "Acid", dream: "Dream", bolshevik: "Bolshevik", midnight: "Midnight" };
    setThemeLabelText(theme && names[theme] ? names[theme] : "");
  }

  // ---------- Taxonomy ----------

  const CONTINENTS = ["Africa", "Asia", "Europe", "North America", "South America", "Oceania", "Antarctica"];
  const isContinentName = (name) =>
    CONTINENTS.some((c) => c.toLowerCase() === String(name || "").trim().toLowerCase());

  const byName = (a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base" });

  // A shared record can sit under two children of one node (e.g. Boer Republics and Former
  // unrecognized states under Historical): count it once.
  const uniqueById = (flags) => {
    const seen = new Set();
    return flags.filter((f) => !seen.has(f.id) && seen.add(f.id));
  };
  const node = (key, label, children, flags) => ({
    key, label, children,
    flags: children ? uniqueById(children.flatMap((c) => c.flags)) : uniqueById(flags).sort(byName),
  });

  const uniqueInOrder = (xs) => [...new Set(xs)];

  function byContinent(prefix, flags) {
    const known = CONTINENTS.map((c) => [c, flags.filter((f) => f.continent === c)]);
    const other = flags.filter((f) => !CONTINENTS.includes(f.continent));
    return [...known, ["Other", other]]
      .filter(([, fs]) => fs.length)
      .map(([c, fs]) => node(`${prefix}/${c}`, c, null, fs));
  }

  function byCountry(prefix, flags) {
    const countries = [...new Set(flags.map((f) => f.country || "Other"))].sort();
    return countries.map((country) => {
      const inCountry = flags.filter((f) => (f.country || "Other") === country);
      const cats = CATEGORIES.filter((c) => inCountry.some((f) => f.categoryId === c.id));
      const key = `${prefix}/${country}`;
      return cats.length > 1
        ? node(key, country, cats.map((c) =>
            node(`${key}/${c.id}`, c.name, null, inCountry.filter((f) => f.categoryId === c.id))))
        : node(key, country, null, inCountry);
    });
  }

  // Unmixed miscellanea are grouped by miscGroup (e.g. "Dependent territories"), then by
  // sovereign state if the flags have one, else by category if the group has several.
  function miscTree(flags) {
    return uniqueInOrder(flags.map((f) => f.miscGroup)).map((group) => {
      const inGroup = flags.filter((f) => f.miscGroup === group);
      const key = `miscellanea/${group}`;
      if (inGroup.some((f) => f.sovereign)) {
        const sovereigns = uniqueInOrder(inGroup.map((f) => f.sovereign || "Other")).sort();
        return node(key, group, sovereigns.map((s) =>
          node(`${key}/${s}`, s, null, inGroup.filter((f) => (f.sovereign || "Other") === s))));
      }
      const cats = uniqueInOrder(inGroup.map((f) => f.categoryId));
      if (cats.length > 1) {
        return node(key, group, cats.map((id) => {
          const fs = inGroup.filter((f) => f.categoryId === id);
          return node(`${key}/${id}`, fs[0].categoryName, null, fs);
        }));
      }
      return node(key, group, null, inGroup);
    });
  }

  // Mixed-in historical flags join their `home` category (a country list, miscellanea, or
  // the subnational group), keeping their id.
  function asHome(f) {
    if (f.home === "subnational") {
      return {
        ...f, group: "subnational",
        country: f.country || f.sovereign,
        historicalName: f.categoryName,
      };
    }
    const home = CATEGORIES.find((c) => c.id === f.home);
    return {
      ...f, group: home.group, miscGroup: home.miscGroup || home.name,
      categoryId: home.id, categoryName: home.name, historicalName: f.categoryName,
      country: home.country || f.country,
    };
  }

  const HISTORICAL_ERAS = [
    ["twentieth-century", "Twentieth century"],
    ["prior-to-twentieth-century", "Prior to twentieth century"],
  ];

  // Special Topical Groupings: themed lists, always flat. Most entries are second listings
  // of records whose natural home is elsewhere (Proto-American Variants live only here).
  const SPECIAL_ORDER = ["pre20-proto-american-variants", "former-soviet-republics", "boer-republics",
    "bantustans", "stg-canadian-francophone-communities", "pre20-sister-republics", "post-wwi-ephemera", "stg-pride"];
  const specialTree = (flags) => {
    const ids = uniqueInOrder(flags.map((f) => f.categoryId))
      .sort((a, b) => (SPECIAL_ORDER.indexOf(a) + 1 || 99) - (SPECIAL_ORDER.indexOf(b) + 1 || 99));
    return node("special", "Special Topical Groupings", ids.map((id) => {
      const fs = flags.filter((f) => f.categoryId === id);
      return node(`special/${id}`, fs[0].categoryName, null, fs);
    }));
  };

  // Non-Territorial Miscellanea: micronations (current / former) and stateless peoples
  // (by continent). Never mixed into other groups.
  const PRIDE_SECTIONS = ["Umbrella", "Orientation", "Gender", "Community", "National & local"];
  const nonTerritorialTree = (flags) => {
    const cats = uniqueInOrder(flags.map((f) => f.categoryId)).map((id) => {
      const fs = flags.filter((f) => f.categoryId === id);
      const key = `non-territorial/${id}`;
      if (id === "micronations") {
        const parts = [["current", "Current"], ["former", "Former"]]
          .map(([s, label]) => [label, fs.filter((f) => (f.status || "current") === s)])
          .filter(([, sub]) => sub.length)
          .map(([label, sub]) => node(`${key}/${label}`, label, byContinent(`${key}/${label}`, sub)));
        return node(key, fs[0].categoryName, parts);
      }
      if (id === "pride") {
        return node(key, fs[0].categoryName, PRIDE_SECTIONS.map((s) =>
          [s, fs.filter((f) => f.section === s)]).filter(([, sub]) => sub.length)
          .map(([s, sub]) => node(`${key}/${s}`, s, null, sub)));
      }
      const continents = byContinent(key, fs);
      // A single-continent category (Francophone communities of Canada) lists its flags directly.
      return continents.length === 1 ? node(key, fs[0].categoryName, null, fs)
        : node(key, fs[0].categoryName, continents);
    });
    return node("non-territorial", "Non-Territorial Miscellanea", cats);
  };

  const historicalTree = (flags) => {
    const eras = HISTORICAL_ERAS.map(([eraId, eraName]) => {
      const eraFlags = flags.filter((f) =>
        !f.tail && (f.era || "twentieth-century") === eraId);
      if (!eraFlags.length) return null;
      const cats = uniqueInOrder(eraFlags.map((f) => f.categoryId)).map((id) => {
        const fs = eraFlags.filter((f) => f.categoryId === id);
        const key = `historical/${eraId}/${id}`;
        return node(key, fs[0].categoryName, byContinent(key, fs));
      });
      return node(`historical/${eraId}`, eraName, cats);
    }).filter(Boolean);
    for (const id of uniqueInOrder(flags.filter((f) => f.tail).map((f) => f.categoryId))) {
      const fs = flags.filter((f) => f.categoryId === id);
      eras.push(node(`historical/${id}`, fs[0].categoryName, null, fs));
    }
    return node("historical", "Historical", eras);
  };

  // When mixed, miscellanea attached to a country join that country's subnational units;
  // the rest join their continent under Countries.
  // `gallery` also lists the flags that can't be quizzed.
  function buildTree({ mixMiscellanea, mixHistorical } = prefs, { gallery = false } = {}) {
    // Trees place every listing, so shared records show in each of their categories.
    const inGroup = (g) => LISTINGS.filter((f) =>
      f.group === g && (!f.noQuiz || gallery));
    const historical = inGroup("historical");
    // Flags with no `home` (Proto-American Variants) have nowhere to mix into.
    const mixableHistorical = historical.filter((f) => !f.tail && f.home);
    const homed = mixHistorical ? mixableHistorical.map(asHome) : [];
    const countries = [...inGroup("countries"), ...homed.filter((f) => f.group === "countries")];
    const miscellanea = [...inGroup("miscellanea"), ...homed.filter((f) => f.group === "miscellanea")];
    const mixed = mixMiscellanea ? miscellanea : [];
    const tree = [
      node("countries", "Countries",
        byContinent("countries", [...countries, ...mixed.filter((f) => !f.country)])),
      node("subnational", "Subnational Units",
        byCountry("subnational", [
          ...inGroup("subnational"),
          ...mixed.filter((f) => f.country),
          ...homed.filter((f) => f.group === "subnational"),
        ])),
      node("municipal", "Municipalities", byCountry("municipal", inGroup("municipal"))),
    ];
    if (!mixMiscellanea) tree.push(node("miscellanea", "Territorial Miscellanea", miscTree(miscellanea)));
    const nonTerritorial = inGroup("non-territorial");
    if (nonTerritorial.length) tree.push(nonTerritorialTree(nonTerritorial));
    if (!mixHistorical && historical.length) tree.push(historicalTree(historical));
    const special = inGroup("special");
    if (special.length) tree.push(specialTree(special));
    return tree;
  }

  // ---------- Preferences ----------

  const PREFS_KEY = "flag-practice-prefs-v1";
  const prefs = (() => {
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_KEY));
      if (raw) {
        const galleryStatus = ["all", "pending", "project", "learned", "learned-due"]
          .includes(raw.galleryStatus) ? raw.galleryStatus : "all";
        // "Territorial Errata" was renamed "Territorial Miscellanea" (Dec 2026): carry over
        // the old mix toggle and the open/closed state of its folders.
        const open = {};
        for (const [k, v] of Object.entries(raw.open || {})) {
          open[k.replace(/^([a-z-]+:)errata(?=\/|$)/, "$1miscellanea")] = v;
        }
        return {
          mixMiscellanea: !!(raw.mixMiscellanea ?? raw.mixErrata),
          mixHistorical: !!raw.mixHistorical,
          answerParent: !!raw.answerParent,
          answerGrandparent: !!raw.answerGrandparent,
          open,
          view: raw.view === "gallery" ? "gallery" : "quiz",
          galleryStatus,
        };
      }
    } catch {}
    return {
      mixMiscellanea: false, mixHistorical: false,
      answerParent: false, answerGrandparent: false,
      open: {}, view: "quiz", galleryStatus: "all",
    };
  })();
  // Grandparent implies parent.
  if (prefs.answerGrandparent) prefs.answerParent = true;
  const savePrefs = () => localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));

  // Quiz setup trees start collapsed; gallery still expands top-level groups by default.
  const isOpen = (scope, key) => {
    const stored = prefs.open[`${scope}:${key}`];
    if (stored != null) return stored;
    if (scope === "setup") return false;
    return !key.includes("/");
  };
  function setOpen(scope, key, open) {
    prefs.open[`${scope}:${key}`] = open;
    savePrefs();
  }

  // ---------- Persistence ----------

  const STORE_KEY = "flag-practice-v1";
  const PROGRESS_API = "/api/progress";
  const emptyStore = () => ({
    aliases: {}, history: {}, removedAliases: {},
    status: {}, categoryStatus: {}, statusAt: {}, categoryStatusAt: {},
    categoryRuns: {},
  });

  function normalizeStore(raw) {
    if (!raw || typeof raw !== "object") return emptyStore();
    const categoryRuns = {};
    const rawRuns = raw.categoryRuns && typeof raw.categoryRuns === "object" ? raw.categoryRuns : {};
    for (const [id, val] of Object.entries(rawRuns)) {
      if (val && typeof val === "object") {
        categoryRuns[id] = {
          name: String(val.name || id),
          count: Math.max(0, Number(val.count) || 0),
        };
      } else {
        categoryRuns[id] = { name: id, count: Math.max(0, Number(val) || 0) };
      }
    }
    return {
      aliases: raw.aliases || {},
      history: raw.history || {},
      removedAliases: raw.removedAliases || raw.removedAlts || {},
      status: raw.status || {},
      categoryStatus: raw.categoryStatus || {},
      statusAt: raw.statusAt || {},
      categoryStatusAt: raw.categoryStatusAt || {},
      categoryRuns,
    };
  }

  function loadStoreLocal() {
    try {
      return normalizeStore(JSON.parse(localStorage.getItem(STORE_KEY)));
    } catch {}
    return emptyStore();
  }

  const store = loadStoreLocal();
  let pushTimer = 0;

  function storeSnapshot() {
    return {
      aliases: store.aliases,
      history: store.history,
      removedAliases: store.removedAliases,
      status: store.status,
      categoryStatus: store.categoryStatus,
      statusAt: store.statusAt,
      categoryStatusAt: store.categoryStatusAt,
      categoryRuns: store.categoryRuns,
    };
  }

  function storeHasData(s) {
    return ["aliases", "history", "removedAliases", "status", "categoryStatus", "categoryRuns"]
      .some((k) => Object.keys(s[k] || {}).length);
  }

  const statusRank = { ignored: -1, pending: 0, project: 1, learned: 2 };

  function preferStatus(localSt, localAt, remoteSt, remoteAt) {
    // Newer write wins so intentional demotions (Pending) aren't overwritten by sync.
    if ((remoteAt || 0) !== (localAt || 0)) return (remoteAt || 0) > (localAt || 0);
    if (!localSt) return true;
    return (statusRank[remoteSt] || 0) > (statusRank[localSt] || 0);
  }

  // Custom aliases / dismissals are account-scoped — never merge across users.
  function replaceAccountAliases(remote) {
    const r = normalizeStore(remote);
    store.aliases = { ...(r.aliases || {}) };
    store.removedAliases = { ...(r.removedAliases || {}) };
  }

  function clearAccountAliasesLocal() {
    store.aliases = {};
    store.removedAliases = {};
  }

  function mergeStore(remote) {
    const r = normalizeStore(remote);
    let changed = false;
    for (const [id, attempts] of Object.entries(r.history)) {
      const cur = store.history[id] || [];
      const seen = new Set(cur.map((a) => a.t));
      const extra = attempts.filter((a) => a && !seen.has(a.t));
      if (extra.length) {
        store.history[id] = [...cur, ...extra].sort((a, b) => a.t - b.t);
        changed = true;
      }
    }
    for (const [id, st] of Object.entries(r.status)) {
      if (!preferStatus(store.status[id], store.statusAt[id], st, r.statusAt[id])) continue;
      store.status[id] = st;
      store.statusAt[id] = Math.max(store.statusAt[id] || 0, r.statusAt[id] || 0);
      changed = true;
    }
    for (const [id, st] of Object.entries(r.categoryStatus)) {
      if (!preferStatus(store.categoryStatus[id], store.categoryStatusAt[id], st, r.categoryStatusAt[id])) {
        continue;
      }
      store.categoryStatus[id] = st;
      store.categoryStatusAt[id] = Math.max(
        store.categoryStatusAt[id] || 0, r.categoryStatusAt[id] || 0);
      changed = true;
    }
    for (const [id, remoteRun] of Object.entries(r.categoryRuns || {})) {
      const cur = store.categoryRuns[id];
      const remoteCount = remoteRun?.count || 0;
      if (!cur || remoteCount > (cur.count || 0)) {
        store.categoryRuns[id] = {
          name: remoteRun.name || cur?.name || id,
          count: remoteCount,
        };
        changed = true;
      } else if (cur && remoteRun.name && cur.name !== remoteRun.name) {
        store.categoryRuns[id] = { ...cur, name: remoteRun.name };
        changed = true;
      }
    }
    return changed;
  }

  function saveStoreLocal() {
    localStorage.setItem(STORE_KEY, JSON.stringify(storeSnapshot()));
  }

  async function pushStoreRemote() {
    if (!authUser) return;
    try {
      const res = await fetch(PROGRESS_API, {
        credentials: "include",
        cache: "no-store",
      });
      if (res.ok) {
        const remote = await res.json();
        mergeStore(normalizeStore(remote));
      }
      await fetch(PROGRESS_API, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(storeSnapshot()),
      });
      saveStoreLocal();
    } catch {}
  }

  function saveStore() {
    refreshFocusStats();
    saveStoreLocal();
    if (!authUser) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => { pushStoreRemote(); }, 200);
  }

  async function syncStoreFromServer() {
    if (!authUser) return false;
    try {
      const res = await fetch(PROGRESS_API, {
        credentials: "include",
        cache: "no-store",
      });
      if (!res.ok) return false;
      const payload = await res.json();
      const remote = normalizeStore(payload);
      // Aliases belong to this account only — replace, don't union with prior local user.
      replaceAccountAliases(payload);
      stripDataAliasesFromStore();
      let changed = true;
      if (storeHasData(remote)) {
        changed = mergeStore(remote) || changed;
      }
      migrateFormerIds();
      saveStoreLocal();
      // Push so server store.aliases drops any built-in names that were seeded earlier.
      if (storeHasData(store)) await pushStoreRemote();
      return changed;
    } catch {}
    return false;
  }

  function updateAuthNav() {
    const nav = document.getElementById("auth-nav");
    if (!nav) return;
    if (authUser) {
      nav.textContent = "Account";
      nav.setAttribute("href", "account.html");
    } else {
      nav.textContent = "Sign in";
      nav.setAttribute("href", "auth.html");
    }
  }

  async function initAuth() {
    if (typeof VexilAuth === "undefined") {
      updateAuthNav();
      return;
    }
    authUser = await VexilAuth.fetchMe();
    updateAuthNav();
    // Logged out: drop account-scoped aliases so the next person on this browser
    // doesn't inherit ddavis (or anyone else's) custom names.
    if (!authUser) {
      clearAccountAliasesLocal();
      saveStoreLocal();
    }
  }

  // Flags that moved category keep their history and aliases. Runs at load and again after
  // every server merge (the server may still hold old ids); attempts already moved are
  // matched by timestamp, so they're never counted twice.
  function migrateFormerIds() {
    let changed = false;
    for (const f of ALL_FLAGS) {
      for (const old of f.formerIds) {
        if (store.history[old]) {
          const cur = store.history[f.id] || [];
          const seen = new Set(cur.map((a) => a.t));
          store.history[f.id] = [...cur, ...store.history[old].filter((a) => !seen.has(a.t))]
            .sort((a, b) => a.t - b.t);
          delete store.history[old];
          changed = true;
        }
        if (store.aliases[old]) {
          store.aliases[f.id] = uniqueInOrder([...(store.aliases[f.id] || []), ...store.aliases[old]]);
          delete store.aliases[old];
          changed = true;
        }
        if (store.removedAliases[old]) {
          store.removedAliases[f.id] = uniqueInOrder([
            ...(store.removedAliases[f.id] || []), ...store.removedAliases[old],
          ]);
          delete store.removedAliases[old];
          changed = true;
        }
        // The old status wins over a default "pending" (set before a server merge brings
        // the old id in on a fresh device).
        if (store.status[old]) {
          if (!store.status[f.id] || store.status[f.id] === "pending") {
            store.status[f.id] = store.status[old];
            if (store.statusAt?.[old]) store.statusAt[f.id] = store.statusAt[old];
          }
          delete store.status[old];
          changed = true;
        }
        if (store.statusAt?.[old]) {
          if (!store.statusAt[f.id]) store.statusAt[f.id] = store.statusAt[old];
          delete store.statusAt[old];
          changed = true;
        }
      }
    }
    return changed;
  }
  if (migrateFormerIds()) saveStore();

  // User-added aliases only — require a signed-in account.
  const userAliasesFor = (id) => (authUser ? (store.aliases[id] || []) : []);
  const historyFor = (id) => store.history[id] || [];
  const STATUS = {
    pending: "pending", project: "project", learned: "learned", ignored: "ignored",
  };
  const statusFor = (id) => store.status[id] || STATUS.pending;
  const categoryStatusFor = (id) => store.categoryStatus[id] || STATUS.pending;
  const isIgnored = (f) => statusFor(f.id) === STATUS.ignored;

  function setFlagStatus(id, status) {
    store.status[id] = status;
    store.statusAt[id] = Date.now();
  }

  function refreshCategoryStatus(catId) {
    const cat = CATEGORIES.find((c) => c.id === catId);
    if (!cat?.flags.length) return;
    // Ignored flags don't count toward a category's competency rollup.
    const statuses = cat.flags.map((f) => statusFor(f.id)).filter((s) => s !== STATUS.ignored);
    const next = !statuses.length ? STATUS.pending
      : statuses.every((s) => s === STATUS.learned) ? STATUS.learned
      : statuses.some((s) => s === STATUS.project || s === STATUS.learned) ? STATUS.project
      : STATUS.pending;
    if (store.categoryStatus[catId] === next) return;
    store.categoryStatus[catId] = next;
    store.categoryStatusAt[catId] = Date.now();
  }

  function syncLearnedStatus(id) {
    if (statusFor(id) === STATUS.pending || statusFor(id) === STATUS.ignored) return;
    const last3 = historyFor(id).slice(-3);
    if (last3.length >= 3 && last3.every((a) => a.ok)) setFlagStatus(id, STATUS.learned);
    else if (statusFor(id) === STATUS.learned) setFlagStatus(id, STATUS.project);
    // A shared record counts toward every category it's listed in.
    for (const c of CATEGORIES) {
      if (c.flags.some((f) => f.id === id)) refreshCategoryStatus(c.id);
    }
  }

  // Existing history → Project/Learned; everything else stays Pending.
  (function migrateStatuses() {
    let changed = false;
    for (const f of ALL_FLAGS) {
      if (store.status[f.id]) continue;
      const hist = historyFor(f.id);
      if (!hist.length) {
        store.status[f.id] = STATUS.pending;
      } else {
        const last3 = hist.slice(-3);
        store.status[f.id] = last3.length >= 3 && last3.every((a) => a.ok)
          ? STATUS.learned : STATUS.project;
      }
      changed = true;
    }
    for (const c of CATEGORIES) {
      if (store.categoryStatus[c.id]) continue;
      const flags = c.flags;
      if (!flags.length) continue;
      const statuses = flags.map((f) => statusFor(f.id)).filter((s) => s !== STATUS.ignored);
      if (!statuses.length) store.categoryStatus[c.id] = STATUS.pending;
      else if (statuses.every((s) => s === STATUS.learned)) store.categoryStatus[c.id] = STATUS.learned;
      else if (statuses.some((s) => s === STATUS.project || s === STATUS.learned)) {
        store.categoryStatus[c.id] = STATUS.project;
      } else store.categoryStatus[c.id] = STATUS.pending;
      changed = true;
    }
    if (changed) saveStore();
  })();

  function addAlias(id, alias) {
    if (!authUser) {
      toast("Sign in to save aliases to your account.");
      return;
    }
    const list = store.aliases[id] || [];
    if (!list.some((a) => normalize(a) === normalize(alias))) {
      store.aliases[id] = [...list, alias];
    }
    const gone = store.removedAliases[id] || [];
    const kept = gone.filter((a) => normalize(a) !== normalize(alias));
    if (kept.length !== gone.length) {
      if (kept.length) store.removedAliases[id] = kept;
      else delete store.removedAliases[id];
    }
    saveStore();
    rebuildFlagNameKeys();
  }
  function removeAlias(id, alias) {
    if (!authUser) return;
    const list = store.aliases[id] || [];
    const next = list.filter((a) => normalize(a) !== normalize(alias));
    if (next.length) store.aliases[id] = next;
    else delete store.aliases[id];
    // Dismissing a built-in data alias is also account-scoped.
    const gone = store.removedAliases[id] || [];
    if (!gone.some((a) => normalize(a) === normalize(alias))) {
      store.removedAliases[id] = [...gone, alias];
    }
    saveStore();
    rebuildFlagNameKeys();
  }
  function logAttempt(id, ok) {
    if (statusFor(id) === STATUS.pending || statusFor(id) === STATUS.ignored) return;
    (store.history[id] ||= []).push({ t: Date.now(), ok });
    state.sessionCounts[id] = (state.sessionCounts[id] || 0) + 1;
    syncLearnedStatus(id);
    saveStore();
  }

  function promotePendingInRound() {
    const pendingIds = state.pendingInRound || [];
    if (!pendingIds.length) return;
    const catIds = new Set();
    for (const id of pendingIds) {
      setFlagStatus(id, STATUS.project);
      const flag = ALL_FLAGS.find((f) => f.id === id);
      if (flag) catIds.add(flag.categoryId);
    }
    for (const catId of catIds) refreshCategoryStatus(catId);
    state.pendingInRound = [];
    saveStore();
  }

  function discardRoundResults() {
    for (const [id, n] of Object.entries(state.sessionCounts)) {
      const arr = store.history[id];
      if (!arr?.length) continue;
      arr.splice(Math.max(0, arr.length - n), n);
      if (!arr.length) delete store.history[id];
    }
    state.sessionCounts = {};
    saveStore();
  }

  // ---------- Answer checking ----------

  // Accents and apostrophes are ignored so "aland" matches Åland, "cote divoire" Côte d'Ivoire.
  const normalize = (s) => String(s || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[''`´ʼ＇’]/g, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();

  // Built-in data aliases are shared; store.aliases holds only per-account custom names.
  function stripDataAliasesFromStore() {
    let changed = false;
    for (const f of ALL_FLAGS) {
      const dataKeys = new Set([
        normalize(f.name),
        ...(f.aliases || []).map(normalize),
      ]);
      const cur = store.aliases[f.id] || [];
      if (!cur.length) continue;
      const userOnly = cur.filter((a) => !dataKeys.has(normalize(a)));
      if (userOnly.length !== cur.length) {
        if (userOnly.length) store.aliases[f.id] = userOnly;
        else delete store.aliases[f.id];
        changed = true;
      }
    }
    return changed;
  }
  if (stripDataAliasesFromStore()) saveStoreLocal();

  function dataAliasesFor(flag) {
    const removed = new Set((authUser ? (store.removedAliases[flag.id] || []) : []).map(normalize));
    const nameKey = normalize(flag.name);
    return (flag.aliases || []).filter((a) => {
      const k = normalize(a);
      return k && k !== nameKey && !removed.has(k);
    });
  }

  function aliasesFor(flagOrId) {
    const flag = typeof flagOrId === "string"
      ? ALL_FLAGS.find((f) => f.id === flagOrId)
      : flagOrId;
    if (!flag) return userAliasesFor(flagOrId);
    return uniqueInOrder([...dataAliasesFor(flag), ...userAliasesFor(flag.id)]);
  }

  const acceptedNames = (flag) => uniqueInOrder([flag.name, ...aliasesFor(flag)]);

  // Normalized flag names + aliases for O(1) “typed another flag” checks on each keypress.
  let FLAG_NAME_KEYS = new Set();
  let suggestionPools = {};
  function rebuildFlagNameKeys() {
    const keys = new Set();
    for (const f of ALL_FLAGS) {
      for (const a of acceptedNames(f)) {
        const k = normalize(a);
        if (k) keys.add(k);
      }
    }
    FLAG_NAME_KEYS = keys;
    suggestionPools = {};
  }
  rebuildFlagNameKeys();

  function isCorrect(flag, guess) {
    if (isLoose(flag)) return false;
    const g = normalize(guess);
    return acceptedNames(flag).some((a) => normalize(a) === g);
  }

  // Typed answers this short (or shorter) are never auto-marked wrong.
  const AUTO_MISS_MIN_LENGTH = 3;

  // Exact name/alias of some flag — used to auto-miss when it isn't the current answer.
  function matchesSomeFlagName(guess) {
    const g = normalize(guess);
    return !!(g && FLAG_NAME_KEYS.has(g));
  }

  // ---------- Suggestions (touch screens only) ----------

  const TOUCH = !!window.vexilTouch;
  const SUGGEST_MIN_LENGTH = 4;
  const SUGGEST_MAX = 6;

  // Every name and alias in the app, not just this quiz's, so the list gives nothing away.
  // Parent questions can also be answered with a continent or a host country.
  function suggestionPool() {
    const { flag, step, steps } = state.cur;
    const parents = steps[step].role !== "self";
    const key = `${parents}/${!!flag.solo}`;
    if (suggestionPools[key]) return suggestionPools[key];
    const names = new Map();
    const add = (name) => {
      const k = normalize(name);
      if (k && !names.has(k)) names.set(k, { name, key: k });
    };
    for (const f of ALL_FLAGS) {
      if (f.noQuiz || (f.solo && !flag.solo)) continue;
      acceptedNames(f).forEach(add);
      if (!parents) continue;
      const L = lineage(f);
      [L.parent, L.grandparent, L.parentOfParent].forEach((p) => p && add(p.name));
    }
    return (suggestionPools[key] = [...names.values()]
      .sort((a, b) => a.key.localeCompare(b.key)));
  }

  const wordStarts = (key) => [...key.matchAll(/[^\p{L}\p{N}]+/gu)].map((m) => m.index + m[0].length);

  // Names that start with the typed text come first, then names with a later word that does.
  function suggestionsFor(typed) {
    const g = normalize(typed);
    if (g.length < SUGGEST_MIN_LENGTH) return { names: [], more: 0 };
    const starts = [], inner = [];
    for (const { name, key } of suggestionPool()) {
      if (key.startsWith(g)) starts.push(name);
      else if (wordStarts(key).some((i) => key.startsWith(g, i))) inner.push(name);
    }
    const all = [...starts, ...inner];
    return { names: all.slice(0, SUGGEST_MAX), more: Math.max(0, all.length - SUGGEST_MAX) };
  }

  // True if guess is a proper prefix of the current step's answer (e.g. "tuva" → Tuvalu).
  // Used so typing through another flag's exact name (Tuva) doesn't auto-miss mid-word.
  function isPrefixOfCurrentAnswer(guess) {
    const g = normalize(guess);
    if (!g || !state.cur) return false;
    const step = currentStep();
    if (!step) return false;
    const candidates = step.role === "self"
      ? acceptedNames(state.cur.flag)
      : (() => {
          const names = [step.name];
          const f = flagNamed(step.name);
          if (f) names.push(...acceptedNames(f));
          return names;
        })();
    return candidates.some((a) => {
      const n = normalize(a);
      return n.length > g.length && n.startsWith(g);
    });
  }

  function flagNamed(name) {
    if (!name) return null;
    const n = normalize(name);
    return ALL_FLAGS.find((f) =>
      normalize(f.name) === n || acceptedNames(f).some((a) => normalize(a) === n)) || null;
  }

  function nameMatches(target, guess) {
    if (!target || !normalize(guess)) return false;
    const g = normalize(guess);
    if (normalize(target) === g) return true;
    const f = flagNamed(target);
    return !!(f && acceptedNames(f).some((a) => normalize(a) === g));
  }

  function continentForCountry(name) {
    if (!name || isContinentName(name)) return null;
    const f = flagNamed(name);
    if (f?.continent) return f.continent;
    const n = normalize(name);
    if (n === "united states" || n === "canada" || n === "mexico") return "North America";
    return null;
  }

  const sameName = (a, b) => !!(a && b && normalize(a) === normalize(b));

  const CA_TERRITORIES = new Set(["Yukon", "Northwest Territories", "Nunavut"]);
  // Capitals that are the state — ladder like a country (parent = continent).
  const CITY_STATE_CAPITALS = new Set([
    "Andorra la Vella", "Monaco", "San Marino", "Vatican City",
  ]);

  function isCityStateCapital(flag) {
    if (flag.group !== "municipal") return false;
    if (CITY_STATE_CAPITALS.has(flag.name)) return true;
    const host = flag.hostCountry || flag.country;
    return !!(host && !isContinentName(host) && sameName(flag.name, host));
  }

  // Revolutionary-era US flag variants: the answer is the flag, its parent the United States.
  const isProtoAmerican = (flag) => flag.categoryId === "pre20-proto-american-variants";

  function selfKind(flag) {
    if (flag.group === "countries") return "country";
    if (flag.group === "subnational") {
      if (flag.country === "United States") return "state";
      if (flag.country === "Canada") {
        return CA_TERRITORIES.has(flag.name) ? "territory" : "province";
      }
      return "polity";
    }
    if (flag.group === "municipal") {
      if (isCityStateCapital(flag)) return "country";
      return "city";
    }
    if (flag.group === "miscellanea") {
      if (flag.categoryId === "dependent-territories") return "dependency";
      if (flag.categoryId === "canadian-francophone-communities") return "community";
      // Limited / unrecognized: label as if recognized.
      if (flag.categoryId === "limited-recognition" || flag.categoryId === "unrecognized-states") {
        return "country";
      }
      return "polity";
    }
    if (flag.group === "special") {
      if (isProtoAmerican(flag)) return "flag";
      // A themed listing is named for what its record is in its natural home.
      return flag.record ? selfKind(flag.record) : "polity";
    }
    if (flag.group === "non-territorial") {
      if (flag.categoryId === "canadian-francophone-communities") return "community";
      if (flag.categoryId === "micronations") return "micronation";
      if (flag.categoryId === "stateless-peoples") return "people";
      if (flag.categoryId === "pride") return "flag";
      return "polity";
    }
    if (flag.group === "historical") {
      if (isProtoAmerican(flag)) return "flag";
      if (flag.sovereign) return "dependency";
      if (flag.continent) return "country";
      return "polity";
    }
    return "polity";
  }

  function subdivisionKind(name, flag) {
    if (CA_TERRITORIES.has(name)) return "territory";
    const host = flag.hostCountry || flag.country;
    if (host === "Canada" || flag.categoryId === "canadian-cities"
        || flag.categoryId === "north-american-municipalities" && host === "Canada") {
      return "province";
    }
    if (host === "United States" || flag.categoryId === "us-cities"
        || flag.categoryId === "north-american-municipalities" && host === "United States") {
      return "state";
    }
    return "state";
  }

  // Nearest parent / grandparent for ladder quizzes. Grandparent is geographic for
  // dependencies (French Guiana → South America), which can differ from the
  // sovereign's continent (France → Europe) — exposed as parentOfParent.
  function lineage(flag) {
    // Themed listings ladder like the record in its natural home.
    if (flag.group === "special" && flag.record) return lineage(flag.record);
    const self = { name: flag.name, kind: selfKind(flag) };
    const countryParent = (name) => name && !isContinentName(name)
      ? { name, kind: "country" } : null;
    const continentParent = (name) => name ? { name, kind: "continent" } : null;
    const asCountry = () => ({
      self: { ...self, kind: "country" },
      parent: continentParent(flag.continent),
      grandparent: null,
      parentOfParent: null,
    });

    if (isProtoAmerican(flag)) {
      return {
        self,
        parent: { name: "United States", kind: "country" },
        grandparent: continentParent(flag.continent),
        parentOfParent: null,
      };
    }

    if (flag.group === "countries" || (flag.group === "historical" && flag.continent && !flag.sovereign && !flag.state && !flag.country)) {
      return asCountry();
    }

    // Limited / unrecognized: country → continent.
    if (flag.categoryId === "limited-recognition" || flag.categoryId === "unrecognized-states") {
      return asCountry();
    }

    if (flag.group === "subnational") {
      const parent = countryParent(flag.country);
      const gp = continentParent(parent && continentForCountry(parent.name));
      return { self, parent, grandparent: gp, parentOfParent: null };
    }

    if (flag.group === "municipal") {
      // City-states ladder like countries (Monaco → Europe, not Monaco → Monaco).
      if (isCityStateCapital(flag)) {
        const cont = flag.continent
          || (isContinentName(flag.country) ? flag.country : null)
          || continentForCountry(flag.hostCountry || flag.country);
        return {
          self: { ...self, kind: "country" },
          parent: continentParent(cont),
          grandparent: null,
          parentOfParent: null,
        };
      }
      // D.C. is the federal district itself — parent is the United States, not a "state".
      const state = flag.state === "District of Columbia" ? null : flag.state;
      if (state) {
        const parent = { name: state, kind: subdivisionKind(state, flag) };
        const nation = flag.hostCountry && !isContinentName(flag.hostCountry)
          ? flag.hostCountry
          : (flag.country && !isContinentName(flag.country) ? flag.country : null);
        const gp = countryParent(nation);
        return { self, parent, grandparent: gp, parentOfParent: null };
      }
      const nation = flag.hostCountry && !isContinentName(flag.hostCountry)
        ? flag.hostCountry
        : (flag.country && !isContinentName(flag.country) ? flag.country : null);
      const parent = countryParent(nation);
      const gpName = flag.continent
        || (isContinentName(flag.country) ? flag.country : null)
        || (parent && continentForCountry(parent.name));
      const grandparent = continentParent(gpName);
      const popName = parent && continentForCountry(parent.name);
      return {
        self, parent, grandparent,
        parentOfParent: popName ? { name: popName, kind: "continent" } : null,
      };
    }

    // Miscellanea / historical dependencies: sovereign then continent.
    if (flag.sovereign) {
      const parent = countryParent(flag.sovereign);
      const grandparent = continentParent(flag.continent);
      const popName = continentForCountry(flag.sovereign);
      return {
        self, parent, grandparent,
        parentOfParent: popName ? { name: popName, kind: "continent" } : null,
      };
    }

    if (flag.country && !isContinentName(flag.country)) {
      const parent = countryParent(flag.country);
      const gp = continentParent(flag.continent || continentForCountry(flag.country));
      return { self, parent, grandparent: gp, parentOfParent: null };
    }

    if (flag.continent) {
      return {
        self,
        parent: continentParent(flag.continent),
        grandparent: null,
        parentOfParent: null,
      };
    }

    return { self, parent: null, grandparent: null, parentOfParent: null };
  }

  function ladderForFlags(flags) {
    const wantP = !!prefs.answerParent;
    const wantG = !!prefs.answerGrandparent;
    if (!wantP && !wantG) return { askParent: false, askGrandparent: false };

    const parents = flags.map((f) => lineage(f).parent?.name || null);
    const gps = flags.map((f) => lineage(f).grandparent?.name || null);
    const allSame = (keys) => {
      const present = keys.filter(Boolean);
      if (!present.length || present.length !== keys.length) return false;
      return present.every((k) => sameName(k, present[0]));
    };
    return {
      askParent: wantP && !allSame(parents),
      askGrandparent: wantG && !allSame(gps),
    };
  }

  function stepsFor(flag, ladder) {
    const L = lineage(flag);
    const steps = [{ role: "self", ...L.self }];
    if (ladder.askParent && L.parent) steps.push({ role: "parent", ...L.parent });
    if (ladder.askGrandparent && L.grandparent) {
      steps.push({
        role: "grandparent",
        ...L.grandparent,
        parentOfParent: L.parentOfParent,
      });
    }
    return steps;
  }

  function promptForStep(step) {
    const kind = step.kind || "polity";
    if (step.role === "self") return `Name this ${kind}…`;
    return `Name this polity's ${kind}…`;
  }

  // ---------- Quiz pools ----------

  const DAY = 24 * 60 * 60 * 1000;
  const WEEK = 7 * DAY;
  const lastAttempt = (id) => historyFor(id).at(-1);
  const isDueForReview = (id) =>
    statusFor(id) === STATUS.learned &&
    lastAttempt(id) &&
    Date.now() - lastAttempt(id).t >= 2 * WEEK;

  const COMPETENCIES = [
    // "All" means everything still in rotation — ignored flags stay out of the way.
    { id: "all", label: "All", filter: (f) => !isIgnored(f) },
    { id: "pending", label: "Pending",
      filter: (f) => statusFor(f.id) === STATUS.pending,
      children: [
        { id: "unseen", label: "Never attempted",
          filter: (f) => statusFor(f.id) === STATUS.pending && historyFor(f.id).length === 0 },
      ] },
    { id: "project", label: "Project",
      filter: (f) => statusFor(f.id) === STATUS.project,
      children: [
        { id: "missed-last", label: "Missed last time I saw them",
          filter: (f) => statusFor(f.id) === STATUS.project && lastAttempt(f.id)?.ok === false },
        { id: "missed-7d", label: "Missed in the last 7 days",
          filter: (f) => statusFor(f.id) === STATUS.project &&
            historyFor(f.id).some((a) => !a.ok && Date.now() - a.t < WEEK) },
      ] },
    { id: "learned", label: "Learned",
      filter: (f) => statusFor(f.id) === STATUS.learned,
      children: [
        { id: "learned-due", label: "Due for Review",
          filter: (f) => isDueForReview(f.id) },
      ] },
    // Ignored stays in progress records only — no competency/gallery entry for now.
  ];
  const flatCompetencies = (list = COMPETENCIES) =>
    list.flatMap((c) => [c, ...(c.children ? flatCompetencies(c.children) : [])]);
  const competencyContains = (c, id) =>
    c.id === id || (c.children || []).some((ch) => competencyContains(ch, id));

  // Excluded (rather than included) flag ids are stored so newly added flags start selected.
  const SETUP_KEY = "flag-practice-setup-v4";
  const LEGACY_SETUP_KEYS = ["flag-practice-setup-v3", "flag-practice-setup-v2"];
  const competencyById = (id) => flatCompetencies().find((c) => c.id === id);

  function normalizeCompetencies(ids) {
    const valid = ids.filter((id) => competencyById(id));
    return new Set(valid.length ? valid : ["all"]);
  }

  const setup = loadSetup();

  function loadSetup() {
    const fromCompetencies = (ids, excluded) =>
      ({ competencies: normalizeCompetencies(ids), excluded: new Set(excluded || []) });
    try {
      const raw = JSON.parse(localStorage.getItem(SETUP_KEY));
      if (raw && Array.isArray(raw.competencies)) {
        return fromCompetencies(raw.competencies, raw.excluded);
      }
      for (const key of LEGACY_SETUP_KEYS) {
        const legacy = JSON.parse(localStorage.getItem(key));
        if (!legacy) continue;
        if (Array.isArray(legacy.competencies)) {
          return fromCompetencies(legacy.competencies, legacy.excluded);
        }
        if (legacy.competency && competencyById(legacy.competency)) {
          let excluded = legacy.excluded || [];
          // v2 excluded "category|continent" atoms instead of flag ids.
          if (key.endsWith("v2")) {
            const atoms = new Set(excluded);
            const atomOf = (catId, f) => (f.continent ? `${catId}|${f.continent}` : catId);
            excluded = ALL_FLAGS.filter((f) =>
              atoms.has(atomOf(f.categoryId, f)) ||
              f.formerIds.some((old) => atoms.has(atomOf(old.split("/")[0], f)))).map((f) => f.id);
          }
          return fromCompetencies([legacy.competency], excluded);
        }
      }
    } catch {}
    return { competencies: new Set(["all"]), excluded: new Set() };
  }
  function saveSetup() {
    localStorage.setItem(SETUP_KEY, JSON.stringify({
      competencies: [...setup.competencies], excluded: [...setup.excluded],
    }));
  }

  const isSelected = (f) => !setup.excluded.has(f.id);

  // `spec` is a competency id, an iterable of ids, or omitted (= current setup selection).
  function matchingFlags(spec = setup.competencies, flags = ALL_FLAGS.filter(isSelected)) {
    flags = flags.filter((f) => !f.noQuiz);
    const ids = typeof spec === "string" ? [spec] : [...spec];
    if (!ids.length || ids.includes("all")) return flags.filter((f) => !isIgnored(f));
    const filters = ids.map((id) => competencyById(id)?.filter).filter(Boolean);
    return flags.filter((f) => filters.some((fn) => fn(f)));
  }

  function toggleCompetency(id, on) {
    if (id === "all") {
      setup.competencies = new Set(["all"]);
      return;
    }
    setup.competencies.delete("all");
    const node = competencyById(id);
    if (on) {
      setup.competencies.add(id);
    } else {
      // Clearing a parent also clears its nested filters so the group can collapse.
      const related = [id, ...flatCompetencies(node?.children || []).map((c) => c.id)];
      for (const i of related) setup.competencies.delete(i);
    }
    if (!setup.competencies.size) setup.competencies.add("all");
  }

  // ---------- DOM ----------

  const $ = (id) => document.getElementById(id);
  const el = {
    newBtn: $("new-btn"), restartBtn: $("restart-btn"), progress: $("progress"),
    setup: $("quiz-setup"), competencyOptions: $("competency-options"),
    categoryOptions: $("category-options"), catAll: $("cat-all"), takeBtn: $("take-btn"),
    catAllCount: $("cat-all-count"), mixToggles: document.querySelectorAll(".mix-toggle"),
    answerParent: $("opt-answer-parent"), answerGrandparent: $("opt-answer-grandparent"),
    card: $("quiz-card"), flag: $("quiz-flag"), flagVariant: $("quiz-flag-variant"),
    guess: $("guess"), feedback: $("feedback"),
    reveal: $("reveal"), revealAnswer: $("reveal-answer"), revealGuess: $("reveal-guess"),
    revealNote: $("reveal-note"),
    revealAliases: $("reveal-aliases"), empty: $("quiz-empty"), done: $("quiz-done"),
    doneScore: $("done-score"), doneMisses: $("done-misses"),
    missesBtn: $("misses-btn"), discardBtn: $("discard-btn"),
    promoteBtn: $("promote-btn"), doneCommitRow: $("done-commit-row"),
    gallery: $("gallery"), search: $("gallery-search"),
    galleryFoldBtn: $("gallery-fold-btn"),
    galleryStatus: $("gallery-status"),
    quizNav: $("quiz-nav"), doneNavSlot: $("done-nav-slot"),
    exportBtn: $("export-btn"), importInput: $("import-input"), toast: $("toast"),
    leaveQuiz: $("leave-quiz"), leaveCommitBtn: $("leave-commit-btn"),
    leaveAbandonBtn: $("leave-abandon-btn"), leaveCancelBtn: $("leave-cancel-btn"),
    showBtn: $("show-btn"), suggestions: $("suggestions"), touchActions: $("touch-actions"),
    nextBtn: $("next-btn"), countBtn: $("count-btn"), aliasBtn: $("alias-btn"),
  };
  const quizControls = document.querySelector("#view-quiz .quiz-controls");

  function placeQuizNav(onDone) {
    if (onDone) el.doneNavSlot.insertBefore(el.quizNav, el.missesBtn);
    else quizControls.insertBefore(el.quizNav, el.progress);
  }

  function setCustomizeChrome(on) {
    el.restartBtn.classList.toggle("hidden", on);
    el.newBtn.textContent = on ? "Reset selections" : "New quiz";
    quizControls.classList.toggle("setup-mode", on);
    el.quizNav.classList.toggle("setup-actions", on);
    if (on) {
      el.quizNav.appendChild(el.takeBtn);
      el.setup.insertBefore(el.quizNav, el.setup.firstChild);
    } else {
      if (el.takeBtn.parentElement === el.quizNav) el.setup.appendChild(el.takeBtn);
      // Nav returns via placeQuizNav; only restore if it's still parked in setup.
      if (el.quizNav.parentElement === el.setup) {
        quizControls.insertBefore(el.quizNav, el.progress);
      }
    }
  }

  // ---------- Views ----------

  let currentView = "quiz";
  document.querySelectorAll(".tab").forEach((btn) =>
    btn.addEventListener("click", () => showView(btn.dataset.view)));

  function galleryStatusFromSetup() {
    const map = {
      all: "all",
      pending: "pending", unseen: "pending",
      project: "project", "missed-last": "project", "missed-7d": "project",
      learned: "learned", "learned-due": "learned-due",
    };
    const statuses = [...new Set([...setup.competencies].map((id) => map[id]).filter(Boolean))];
    const concrete = statuses.filter((s) => s !== "all");
    if (concrete.length === 1) return concrete[0];
    if (statuses.length === 1) return statuses[0];
    return "all";
  }

  // Mirror quiz customize / current round into gallery filters & open trees.
  function syncGalleryFromQuizSelection() {
    prefs.galleryStatus = galleryStatusFromSetup();
    el.galleryStatus.value = prefs.galleryStatus;

    const focusIds = new Set(
      (el.setup.classList.contains("hidden") && state.lastRoundFlags?.length
        ? state.lastRoundFlags
        : ALL_FLAGS.filter(isSelected)
      ).map((f) => f.id)
    );

    const mark = (n) => {
      prefs.open[`review:${n.key}`] = n.flags.some((f) => focusIds.has(f.id));
      (n.children || []).forEach(mark);
    };
    buildTree(prefs, { gallery: true }).forEach(mark);
    savePrefs();
  }

  function showView(view) {
    if (view === "review") view = "gallery";
    if (view === "quiz") clearHeldLabel();
    currentView = view;
    prefs.view = view === "gallery" ? "gallery" : "quiz";
    savePrefs();
    document.querySelectorAll(".tab").forEach((b) =>
      b.classList.toggle("active", b.dataset.view === view));
    $("view-quiz").classList.toggle("hidden", view !== "quiz");
    $("view-gallery").classList.toggle("hidden", view !== "gallery");
    if (view === "gallery") {
      syncGalleryFromQuizSelection();
      renderGallery();
    }
    if (view === "quiz") {
      // Idle quiz view (no setup / card / results) → open the customizer directly.
      const idle = el.setup.classList.contains("hidden")
        && el.card.classList.contains("hidden")
        && el.done.classList.contains("hidden");
      if (idle) showSetup();
      else if (!el.setup.classList.contains("hidden")) renderSetup();
      if (state.cur) el.guess.focus();
    }
  }

  // ---------- Hold to zoom ----------

  const zoom = $("zoom"), zoomImg = zoom.querySelector("img");
  function holdToZoom(img, onRelease = () => {}) {
    let timer, held = false, zoomed = false;
    img.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      held = false;
      clearTimeout(timer);
      timer = setTimeout(() => {
        held = zoomed = true;
        const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
        const s = w && h ? Math.min(innerWidth * 0.9 / w, innerHeight * 0.85 / h) : 0;
        zoomImg.src = img.currentSrc || img.src;
        zoomImg.style.width = s ? `${w * s}px` : "";
        zoomImg.style.height = s ? `${h * s}px` : "";
        zoom.classList.add("show");
      }, 200);
    });
    const end = () => {
      clearTimeout(timer);
      if (!zoomed) return;
      zoomed = false;
      zoom.classList.remove("show");
      onRelease();
    };
    ["pointerup", "pointercancel", "pointerleave"].forEach((t) => img.addEventListener(t, end));
    img.addEventListener("click", (e) => {
      if (held) e.stopImmediatePropagation();
      held = false;
    }, true);
    img.addEventListener("dragstart", (e) => e.preventDefault());
    img.addEventListener("contextmenu", (e) => held && e.preventDefault());
  }

  // ---------- Quiz state ----------

  const state = {
    queue: [],
    index: 0,
    results: [],      // { flag, ok } for this round
    sessionCounts: {}, // flag id → attempts logged this round (for discard)
    pendingInRound: [], // flag ids that were Pending when this round started
    commitInRound: [],  // project/learned ids — Don't Commit only matters for these
    cur: null,        // per-flag state
    lastRoundFlags: [],
    mode: null,       // { flag(i), clear() } while the server has altered this run
    round: 0,         // bumps every start, so late replies can tell they are stale
  };

  function endMode() {
    state.mode?.clear();
    state.mode = null;
  }

  function shuffle(arr) {
    const a = [...arr];
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  function optionRow(type, name, checked, label, count, onChange) {
    const row = document.createElement("label");
    row.className = "option";
    const input = document.createElement("input");
    input.type = type;
    input.name = name;
    input.checked = checked;
    input.addEventListener("change", () => onChange(input.checked));
    const text = document.createElement("span");
    text.textContent = label;
    const n = document.createElement("span");
    n.className = "count";
    n.textContent = count;
    row.append(input, text, n);
    return row;
  }

  // keepSelections: return to the customizer with the last quiz's options intact
  // (New quiz) instead of the fresh "All + Countries" default (first load / Reset).
  function showSetup({ keepSelections = false } = {}) {
    state.cur = null;
    endMode();
    el.card.classList.add("hidden");
    el.done.classList.add("hidden");
    el.empty.classList.add("hidden");
    el.progress.textContent = "";
    placeQuizNav(false);
    setCustomizeChrome(true);
    if (!ALL_FLAGS.length) {
      el.setup.classList.add("hidden");
      el.empty.classList.remove("hidden");
      el.empty.textContent = "No flags loaded yet. Add some under data/.";
      return;
    }
    if (!keepSelections) {
      // Fresh customize: Competency All, Countries selected so Take quiz is ready.
      setup.competencies = new Set(["all"]);
      setup.excluded = new Set(
        ALL_FLAGS.filter((f) => f.group !== "countries").map((f) => f.id)
      );
      saveSetup();
      prefs.mixMiscellanea = false;
      prefs.mixHistorical = false;
      prefs.answerParent = false;
      prefs.answerGrandparent = false;
      for (const key of Object.keys(prefs.open)) {
        if (key.startsWith("setup:") || key.startsWith("competency:")) prefs.open[key] = false;
      }
      savePrefs();
    }
    el.setup.classList.remove("hidden");
    renderSetup();
  }

  function setSelected(flags, selected) {
    for (const f of flags) {
      if (selected) setup.excluded.delete(f.id);
      else setup.excluded.add(f.id);
    }
    saveSetup();
    renderSetup();
  }

  function applyCheckState(input, flags) {
    const n = flags.filter(isSelected).length;
    input.checked = flags.length > 0 && n === flags.length;
    input.indeterminate = n > 0 && n < flags.length;
  }

  function renderSetupNode(n) {
    const wrap = document.createElement("div");
    wrap.className = "tree-node";
    const row = document.createElement("div");
    row.className = "option tree-row";

    const caret = document.createElement("button");
    caret.className = "caret";
    const open = n.children && isOpen("setup", n.key);
    caret.textContent = n.children ? (open ? "▾" : "▸") : "";
    caret.disabled = !n.children;
    caret.addEventListener("click", () => {
      setOpen("setup", n.key, !open);
      renderSetup();
    });

    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.disabled = !n.flags.length;
    applyCheckState(input, n.flags);
    input.addEventListener("change", () => {
      if (n.children && !input.checked) setOpen("setup", n.key, false);
      setSelected(n.flags, input.checked);
    });
    const text = document.createElement("span");
    text.textContent = n.label;
    label.append(input, text);

    const count = document.createElement("span");
    count.className = "count";
    count.textContent = matchingFlags(setup.competencies, n.flags).length;

    row.append(caret, label, count);
    wrap.appendChild(row);

    if (open) {
      const kids = document.createElement("div");
      kids.className = "tree-children";
      if (n.children.length) n.children.forEach((c) => kids.appendChild(renderSetupNode(c)));
      else kids.innerHTML = `<div class="empty-note">No flags yet</div>`;
      wrap.appendChild(kids);
    }
    return wrap;
  }

  function renderCompetencyNode(c) {
    const wrap = document.createElement("div");
    wrap.className = "tree-node";
    const row = document.createElement("div");
    row.className = "option tree-row";

    const hasKids = !!(c.children && c.children.length);
    const childSelected = hasKids &&
      [...setup.competencies].some((id) => id !== c.id && competencyContains(c, id));
    // Competency groups stay collapsed unless opened or a child is selected.
    const open = hasKids && (childSelected || prefs.open[`competency:${c.id}`] === true);
    const caret = document.createElement("button");
    caret.className = "caret";
    caret.textContent = hasKids ? (open ? "▾" : "▸") : "";
    caret.disabled = !hasKids;
    caret.addEventListener("click", () => {
      prefs.open[`competency:${c.id}`] = !open;
      savePrefs();
      renderSetup();
    });

    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = setup.competencies.has(c.id);
    input.indeterminate = !input.checked && childSelected;
    input.addEventListener("change", () => {
      toggleCompetency(c.id, input.checked);
      if (hasKids && !input.checked) {
        prefs.open[`competency:${c.id}`] = false;
        savePrefs();
      }
      saveSetup();
      renderSetup();
    });
    const text = document.createElement("span");
    text.textContent = c.label;
    label.append(input, text);

    const count = document.createElement("span");
    count.className = "count";
    count.textContent = matchingFlags(c.id).length;

    row.append(caret, label, count);
    wrap.appendChild(row);

    if (open) {
      const kids = document.createElement("div");
      kids.className = "tree-children";
      c.children.forEach((ch) => kids.appendChild(renderCompetencyNode(ch)));
      wrap.appendChild(kids);
    }
    return wrap;
  }

  function renderSetup() {
    el.competencyOptions.innerHTML = "";
    for (const c of COMPETENCIES) {
      el.competencyOptions.appendChild(renderCompetencyNode(c));
    }

    el.categoryOptions.innerHTML = "";
    buildTree().forEach((n) => el.categoryOptions.appendChild(renderSetupNode(n)));
    applyCheckState(el.catAll, ALL_FLAGS);
    el.catAllCount.textContent = matchingFlags(setup.competencies, ALL_FLAGS).length;
    syncMixToggles();

    const n = quizFlagsFrom(matchingFlags()).length;
    el.takeBtn.disabled = n === 0;
    el.takeBtn.textContent = n ? `Take quiz (${n} flags)` : "Take quiz (no flags match)";
  }

  el.catAll.addEventListener("change", () => setSelected(ALL_FLAGS, el.catAll.checked));

  function syncMixToggles() {
    el.mixToggles.forEach((t) => (t.checked = prefs[t.dataset.pref]));
    el.answerParent.checked = prefs.answerParent;
    el.answerGrandparent.checked = prefs.answerGrandparent;
  }
  el.mixToggles.forEach((t) => t.addEventListener("change", () => {
    prefs[t.dataset.pref] = t.checked;
    savePrefs();
    if (currentView === "gallery") renderGallery();
    else renderSetup();
  }));
  el.answerParent.addEventListener("change", () => {
    prefs.answerParent = el.answerParent.checked;
    if (!prefs.answerParent) prefs.answerGrandparent = false;
    savePrefs();
    syncMixToggles();
  });
  el.answerGrandparent.addEventListener("change", () => {
    prefs.answerGrandparent = el.answerGrandparent.checked;
    if (prefs.answerGrandparent) prefs.answerParent = true;
    savePrefs();
    syncMixToggles();
  });

  // Solo categories are only quizzed on their own: mixed selections drop them.
  function quizFlagsFrom(flags) {
    flags = flags.filter((f) => !f.noQuiz && !isLoose(f));
    const rest = flags.filter((f) => !f.solo);
    return rest.length ? rest : flags;
  }

  function continentStatesLabel(continent) {
    return ({
      Europe: "European states",
      Asia: "Asian states",
      Africa: "African states",
      "North America": "North American states",
      "South America": "South American states",
      Oceania: "Oceanian states",
      Antarctica: "Antarctic states",
    })[continent] || `${continent} states`;
  }

  function titleCaseId(id) {
    return String(id || "")
      .split(/[-_]/)
      .filter(Boolean)
      .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
      .join(" ");
  }

  // Narrowest practice bucket we can name (continent / host country / sovereign, not the broad leaf).
  function practiceFocusFor(flag, fid) {
    if (flag) {
      if (isLoose(flag) || flag.noQuiz || flag.solo) return null;
      if (flag.group === "countries" && flag.continent) {
        return {
          id: `countries/${flag.continent}`,
          name: continentStatesLabel(flag.continent),
        };
      }
      if (flag.group === "municipal") {
        const nation = flag.hostCountry || null;
        if (nation && !isContinentName(nation)) {
          return {
            id: `municipal/${nation}`,
            name: `${nation} municipalities`,
          };
        }
        return {
          id: flag.categoryId,
          name: flag.categoryName || titleCaseId(flag.categoryId),
        };
      }
      if (flag.group === "subnational") {
        return {
          id: flag.categoryId,
          name: flag.categoryName || titleCaseId(flag.categoryId),
        };
      }
      if (flag.group === "miscellanea") {
        const group = flag.miscGroup || flag.categoryName || flag.categoryId;
        if (flag.sovereign) {
          return {
            id: `miscellanea/${group}/${flag.sovereign}`,
            name: `${group} of ${flag.sovereign}`,
          };
        }
        return {
          id: flag.categoryId || group,
          name: flag.categoryName || group,
        };
      }
      if (flag.categoryId) {
        return {
          id: flag.categoryId,
          name: flag.categoryName || titleCaseId(flag.categoryId),
        };
      }
    }
    // Not a flag we know (any more): only count categories that still exist.
    const cid = String(fid || "").split("/")[0];
    const cat = CATEGORIES.find((c) => c.id === cid);
    return cat && !cat.solo ? { id: cid, name: cat.name } : null;
  }

  function refreshFocusStats() {
    const next = {};
    for (const [fid, attempts] of Object.entries(store.history || {})) {
      if (!Array.isArray(attempts) || !attempts.length) continue;
      const flag = ALL_FLAGS.find((f) => f.id === fid);
      const focus = practiceFocusFor(flag, fid);
      if (!focus) continue;
      const cur = next[focus.id] || { name: focus.name, count: 0 };
      cur.count += attempts.length;
      cur.name = focus.name;
      next[focus.id] = cur;
    }
    const prev = JSON.stringify(store.categoryRuns || {});
    store.categoryRuns = next;
    return JSON.stringify(next) !== prev;
  }

  function startQuiz(flags) {
    flags = quizFlagsFrom(flags);
    if (!flags.length) return;
    const solo = flags.every((f) => f.solo);
    if (state.mode && !solo) endMode();
    const round = ++state.round;
    state.lastRoundFlags = flags;
    state.queue = state.mode ? [...flags] : shuffle(flags);
    ask({ t: "start", solo }).then((out) => {
      if (!out?.item || state.round !== round || !state.cur) return;
      const i = state.index + 1 + Math.floor(Math.random() * (state.queue.length - state.index));
      state.queue.splice(i, 0, out.item);
      updateProgress();
    });
    state.index = 0;
    state.results = [];
    state.sessionCounts = {};
    state.ladder = ladderForFlags(flags);
    state.pendingInRound = flags.filter((f) => statusFor(f.id) === STATUS.pending).map((f) => f.id);
    state.commitInRound = flags.filter((f) => {
      const s = statusFor(f.id);
      return s === STATUS.project || s === STATUS.learned;
    }).map((f) => f.id);
    el.setup.classList.add("hidden");
    el.done.classList.add("hidden");
    el.empty.classList.add("hidden");
    el.card.classList.remove("hidden");
    placeQuizNav(false);
    setCustomizeChrome(false);
    el.restartBtn.disabled = false;
    el.discardBtn.disabled = false;
    el.promoteBtn.classList.add("hidden");
    el.discardBtn.classList.add("hidden");
    el.promoteBtn.disabled = false;
    showFlag();
  }

  function setGuessPrompt() {
    const cur = state.cur;
    if (!cur) return;
    el.guess.placeholder = promptForStep(cur.steps[cur.step]);
  }

  function showFlag() {
    const flag = state.queue[state.index];
    if (isLoose(flag)) ask({ t: "seen" });
    const ladder = isLoose(flag)
      ? { askParent: false, askGrandparent: false }
      : (state.ladder || { askParent: false, askGrandparent: false });
    const steps = isLoose(flag)
      ? [{ role: "self", name: flag.say, kind: "polity" }]
      : stepsFor(flag, ladder);
    state.cur = {
      flag, missed: false, lastGuess: "", revealed: false, solved: false, variant: 0,
      steps, step: 0,
    };
    showVariant(0);
    el.guess.value = "";
    el.guess.readOnly = false;
    el.guess.className = "";
    setGuessPrompt();
    setFeedback("", "");
    el.reveal.classList.add("hidden");
    el.revealAnswer.style.fontSize = "";
    el.revealGuess.style.fontSize = "";
    updateProgress();
    state.mode?.flag(state.index);
    renderTouchControls();
    el.guess.focus();
    const next = state.queue[state.index + 1];
    if (next) next.variants.forEach((v) => (new Image().src = v.quizImage));
  }

  function fitFlagImg() {
    const img = el.flag;
    const slot = img.parentElement;
    if (!slot || !img.naturalWidth) return;
    const ar = img.naturalWidth / img.naturalHeight;
    const sw = slot.clientWidth, sh = slot.clientHeight;
    if (!sw || !sh) return;
    let w = sw, h = w / ar;
    if (h > sh) { h = sh; w = h * ar; }
    img.style.width = `${w}px`;
    img.style.height = `${h}px`;
  }

  function showVariant(i) {
    const { flag } = state.cur;
    const n = flag.variants.length;
    state.cur.variant = (i + n) % n;
    el.flag.classList.toggle("cycles", n > 1);
    el.flagVariant.textContent = variantCaption(flag, state.cur.variant);
    const src = flag.variants[state.cur.variant].quizImage;
    // Drop the previous flag immediately so a slow load can't be answered as the old one.
    el.flag.classList.add("loading");
    el.flag.onload = () => {
      el.flag.classList.remove("loading");
      fitFlagImg();
    };
    el.flag.onerror = () => {
      el.flag.classList.remove("loading");
    };
    el.flag.removeAttribute("src");
    el.flag.src = src;
    if (el.flag.complete && el.flag.naturalWidth) {
      el.flag.classList.remove("loading");
      fitFlagImg();
    }
  }

  window.addEventListener("resize", () => {
    if (state.cur) fitFlagImg();
    if (state.cur?.revealed) fitRevealLines();
  });

  const variantCaption = (flag, i) => flag.variants.length > 1
    ? `${flag.variants[i].label || "Variant"} · ${i + 1}/${flag.variants.length}`
    : "";

  // On touch screens, refocusing after the answer would bring the keyboard back up.
  const refocusGuess = () => {
    if (!(TOUCH && (state.cur?.revealed || state.cur?.solved))) el.guess.focus();
  };
  holdToZoom(el.flag, refocusGuess);
  el.flag.addEventListener("click", () => {
    if (!state.cur) return;
    showVariant(state.cur.variant + 1);
    refocusGuess();
  });

  function updateProgress() {
    const scored = state.queue.filter((f) => !isLoose(f));
    const scoredDone = state.queue.slice(0, state.index).filter((f) => !isLoose(f)).length;
    const onScored = state.cur && !isLoose(state.cur.flag);
    const pos = scoredDone + (onScored ? 1 : 0);
    // While on a loose item, keep the last scored position so it doesn't inflate the counter.
    const shown = Math.max(pos, 1);
    const correct = state.results.filter((r) => r.ok).length;
    el.progress.textContent =
      `${Math.min(shown, scored.length) || 0} / ${scored.length} · ${correct} correct so far`;
  }

  function setFeedback(text, kind) {
    el.feedback.textContent = text;
    el.feedback.className = kind;
  }

  function advance(ok) {
    const { flag } = state.cur;
    if (isLoose(flag)) {
      state.index++;
      if (state.index >= state.queue.length) finishRound();
      else showFlag();
      return;
    }
    logAttempt(flag.id, ok);
    state.results.push({ flag, ok });
    state.index++;
    if (state.index >= state.queue.length) finishRound();
    else showFlag();
  }

  async function finishRound() {
    state.cur = null;
    const { round, results } = state;
    const solo = results.length > 0 && results.every((r) => r.flag.solo);
    const ids = (ok) => results.filter((r) => r.ok === ok).map((r) => r.flag.id);
    const reply = ask({ t: "end", hit: ids(true), miss: ids(false), again: !!state.mode });
    if (solo && results.every((r) => r.ok)) {
      // The server may continue a perfect solo run without a results screen.
      const out = await Promise.race([reply, new Promise((done) => setTimeout(done, 4000))]);
      if (out?.run || state.round !== round) return;
    }
    el.card.classList.add("hidden");
    el.done.classList.remove("hidden");
    const scored = results;
    const correct = scored.filter((r) => r.ok).length;
    const total = scored.length;
    el.doneScore.textContent = total
      ? `${correct} / ${total} correct (${Math.round((100 * correct) / total)}%)`
      : "0 / 0 correct";
    const misses = scored.filter((r) => !r.ok);
    el.doneMisses.innerHTML = "";
    if (misses.length) {
      const h = document.createElement("h3");
      h.textContent = "Missed";
      el.doneMisses.appendChild(h);
    }
    for (const { flag } of misses) {
      const row = document.createElement("div");
      row.className = "miss-row";
      const img = document.createElement("img");
      img.src = flag.image;
      const name = document.createElement("span");
      name.textContent = flag.name;
      row.append(img, name);
      el.doneMisses.appendChild(row);
    }
    el.missesBtn.classList.toggle("hidden", !misses.length);
    el.discardBtn.disabled = false;
    const hadPending = state.pendingInRound.length > 0;
    const hadCommit = state.commitInRound.length > 0;
    el.promoteBtn.classList.toggle("hidden", !hadPending);
    el.discardBtn.classList.toggle("hidden", !hadCommit);
    el.doneCommitRow.classList.toggle("hidden", !hadPending && !hadCommit);
    el.promoteBtn.disabled = false;
    el.progress.textContent = "";
    placeQuizNav(true);
    setCustomizeChrome(false);
  }

  // ---------- Quiz actions ----------

  function currentStep() {
    return state.cur?.steps[state.cur.step];
  }

  function stepMatches(step, guess) {
    if (!step) return false;
    if (step.role === "self") return isCorrect(state.cur.flag, guess);
    return nameMatches(step.name, guess);
  }

  function acceptStep() {
    const cur = state.cur;
    if (!cur || cur.revealed || cur.solved) return;
    if (cur.step < cur.steps.length - 1) {
      cur.step++;
      el.guess.value = "";
      el.guess.className = "";
      setGuessPrompt();
      setFeedback("", "");
      renderTouchControls();
      return;
    }
    if (!cur.missed) {
      advance(true);
      return;
    }
    cur.solved = true;
    el.guess.readOnly = true;
    el.guess.className = "right";
    renderTouchControls();
    setFeedback(TOUCH ? `Correct: ${cur.flag.name}. Still counts as a miss.` :
      `Correct: ${cur.flag.name}. Still counts as a miss. ⌘Enter counts it as correct, Enter goes to the next flag.`,
      "bad");
  }

  // Related-rung miss: typed grandparent on parent step, or parent's continent on grandparent step.
  function ladderNearMissMessage(step, guess) {
    if (!step || !normalize(guess)) return "";
    const L = lineage(state.cur.flag);
    if (step.role === "parent") {
      const gp = L.grandparent;
      if (gp && nameMatches(gp.name, guess) && !sameName(gp.name, step.name)) {
        return "Grandparent named, not parent.";
      }
    }
    if (step.role === "grandparent") {
      const pop = step.parentOfParent || L.parentOfParent;
      if (pop && nameMatches(pop.name, guess) && !sameName(pop.name, step.name)) {
        return "Continent is different from parent's continent!";
      }
    }
    return "";
  }

  function revealAnswer() {
    const cur = state.cur;
    if (cur.revealed || cur.solved) return;
    const typed = el.guess.value.trim();
    if (typed) cur.lastGuess = typed;
    const nearMiss = isLoose(cur.flag) ? "" : ladderNearMissMessage(currentStep(), typed);
    cur.missed = true;
    cur.revealed = true;
    el.guess.readOnly = true;
    el.guess.className = "wrong";
    // Full ladder so earlier correct rungs still show (e.g. name · country · continent).
    el.revealAnswer.textContent = isLoose(cur.flag)
      ? cur.flag.say
      : cur.steps.map((s) => s.name).join(" · ");
    el.revealGuess.replaceChildren();
    const guessParts = isLoose(cur.flag)
      ? [{ text: cur.lastGuess || "(no answer)", ok: false }]
      : [
          ...cur.steps.slice(0, cur.step).map((s) => ({ text: s.name, ok: true })),
          { text: cur.lastGuess || "(no answer)", ok: false },
        ];
    guessParts.forEach((part, i) => {
      if (i) {
        const sep = document.createElement("span");
        sep.className = "reveal-sep";
        sep.textContent = " · ";
        el.revealGuess.appendChild(sep);
      }
      const span = document.createElement("span");
      span.className = part.ok ? "reveal-got" : "reveal-miss";
      span.textContent = part.text;
      el.revealGuess.appendChild(span);
    });
    el.revealNote.textContent = nearMiss;
    el.revealNote.classList.toggle("hidden", !nearMiss);
    const aliases = isLoose(cur.flag) ? [] : aliasesFor(cur.flag.id);
    el.revealAliases.textContent = aliases.length ? `Aliases: ${aliases.join(", ")}` : "";
    el.reveal.classList.remove("hidden");
    fitRevealLines();
    renderTouchControls();
    if (TOUCH) {
      setFeedback("", "");
      return;
    }
    setFeedback(
      isLoose(cur.flag)
        ? "Enter: next flag"
        : "Enter: next flag · " + (window.vexilMac === false ? "Ctrl+" : "⌘")
          + "Enter: count as correct once · " + (window.vexilMac === false ? "Ctrl+Shift+" : "⌘⇧")
          + "Enter: add as alternative correct answer alias",
      "info");
  }

  // Shrink answer / your-answer text together so long ladders stay one line.
  function fitRevealLines() {
    const values = [el.revealAnswer, el.revealGuess];
    const base = 20;
    const min = 11;
    values.forEach((v) => { v.style.fontSize = ""; });
    requestAnimationFrame(() => {
      let size = base;
      const overflows = () => values.some((v) => v.scrollWidth > v.clientWidth + 1);
      while (size > min && overflows()) {
        size -= 0.5;
        values.forEach((v) => { v.style.fontSize = `${size}px`; });
      }
    });
  }

  function overrideAsCorrect(withAlias) {
    const cur = state.cur;
    if (!cur.missed) return;
    if (isLoose(cur.flag)) {
      advance(true);
      return;
    }
    if (withAlias) {
      const alias = cur.lastGuess;
      if (!alias) {
        toast("No answer to save as an alias.");
        return;
      }
      addAlias(cur.flag.id, alias);
      toast(`Added alias “${alias}” for ${cur.flag.name}, counted as correct.`);
    } else {
      toast(`${cur.flag.name} counted as correct.`);
    }
    advance(true);
  }

  // On touch screens, buttons stand in for the keyboard shortcuts.
  function renderSuggestions() {
    if (!TOUCH) return;
    const cur = state.cur;
    const open = cur && !cur.revealed && !cur.solved;
    const { names, more } = open ? suggestionsFor(el.guess.value) : { names: [], more: 0 };
    el.suggestions.replaceChildren(...names.map((name) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "suggestion";
      btn.textContent = name;
      btn.addEventListener("click", () => submitSuggestion(name));
      return btn;
    }));
    if (more) {
      const note = document.createElement("div");
      note.className = "empty-note";
      note.textContent = `${more} more. Keep typing to narrow it down.`;
      el.suggestions.appendChild(note);
    }
    el.suggestions.scrollTop = 0;
  }

  function renderTouchControls() {
    if (!TOUCH) return;
    const cur = state.cur;
    const over = cur.revealed || cur.solved;
    const scored = over && !isLoose(cur.flag);
    el.showBtn.classList.toggle("hidden", over);
    el.suggestions.classList.toggle("hidden", over);
    el.touchActions.classList.toggle("hidden", !over);
    el.countBtn.classList.toggle("hidden", !scored);
    el.aliasBtn.classList.toggle("hidden", !(scored && authUser && cur.lastGuess));
    el.aliasBtn.textContent = `Accept “${cur.lastGuess}” from now on`;
    renderSuggestions();
    // Put the keyboard away so the answer has room.
    if (over) el.guess.blur();
  }

  function submitSuggestion(name) {
    const cur = state.cur;
    if (!cur || cur.revealed || cur.solved) return;
    el.guess.value = name;
    if (!isLoose(cur.flag) && stepMatches(currentStep(), name)) {
      acceptStep();
      if (state.cur) el.guess.focus();
    } else revealAnswer();
  }

  if (TOUCH) {
    // Tapping a button must not take focus from the answer box, or the keyboard flickers.
    for (const box of [el.suggestions, el.showBtn]) {
      box.addEventListener("mousedown", (e) => e.preventDefault());
    }
    el.showBtn.addEventListener("click", () => state.cur && revealAnswer());
    el.nextBtn.addEventListener("click", () => state.cur && advance(false));
    el.countBtn.addEventListener("click", () => state.cur && overrideAsCorrect(false));
    el.aliasBtn.addEventListener("click", () => state.cur && overrideAsCorrect(true));

    // The on-screen keyboard covers the page rather than resizing it, so size the quiz
    // to what is still visible.
    const view = window.visualViewport;
    const fitToKeyboard = () => {
      const root = document.documentElement;
      root.style.setProperty("--visible-height", `${view.height}px`);
      const keyboard = view.scale < 1.05 && window.innerHeight - view.height > 120;
      root.classList.toggle("keyboard-open", keyboard);
      if (!state.cur || currentView !== "quiz") return;
      if (keyboard) window.scrollTo(0, 0);
      fitFlagImg();
    };
    if (view) {
      view.addEventListener("resize", fitToKeyboard);
      fitToKeyboard();
    }
  }

  el.guess.addEventListener("input", () => {
    renderSuggestions();
    const cur = state.cur;
    if (!cur || cur.revealed || cur.solved || isLoose(cur.flag)) return;
    const typed = el.guess.value;
    // Correct for this step (incl. shared aliases like France) → accept as usual.
    if (stepMatches(currentStep(), typed)) {
      acceptStep();
      return;
    }
    // Exact name/alias of another flag → auto-miss, unless it's still a prefix of this answer
    // (e.g. "tuva" while typing Tuvalu must not fire Tuva's exact-name miss).
    // Answers of 3 characters or fewer never auto-miss; Enter still submits them.
    if (normalize(typed).length <= AUTO_MISS_MIN_LENGTH) return;
    if (matchesSomeFlagName(typed) && !isPrefixOfCurrentAnswer(typed)) revealAnswer();
  });

  document.addEventListener("keydown", (e) => {
    if (currentView !== "quiz" || !state.cur) return;
    if (e.target !== el.guess && e.target !== document.body) return;

    if (e.key === "Tab") {
      e.preventDefault();
      showVariant(state.cur.variant + 1);
      return;
    }
    if (e.key !== "Enter") return;
    e.preventDefault();

    if (e.metaKey || e.ctrlKey) {
      overrideAsCorrect(e.shiftKey);
      return;
    }
    const cur = state.cur;
    if (cur.solved) advance(!cur.missed);
    else if (cur.revealed) advance(false);
    else revealAnswer();
  });

  const quizInProgress = () =>
    !el.card.classList.contains("hidden") && !!state.cur;

  let leaveQuizResolve = null;
  function closeLeaveQuiz(choice) {
    el.leaveQuiz.classList.add("hidden");
    const resolve = leaveQuizResolve;
    leaveQuizResolve = null;
    if (resolve) resolve(choice);
  }
  function askLeaveQuiz() {
    if (!quizInProgress()) return Promise.resolve("commit");
    el.leaveQuiz.classList.remove("hidden");
    el.leaveCommitBtn.focus();
    return new Promise((resolve) => { leaveQuizResolve = resolve; });
  }
  async function leaveQuizThen(action, { abandonToast } = {}) {
    const choice = await askLeaveQuiz();
    if (choice === "cancel" || choice == null) return;
    if (choice === "abandon") {
      if (Object.keys(state.sessionCounts).length) discardRoundResults();
      if (abandonToast) toast(abandonToast);
    }
    action();
  }

  el.leaveCommitBtn.addEventListener("click", () => closeLeaveQuiz("commit"));
  el.leaveAbandonBtn.addEventListener("click", () => closeLeaveQuiz("abandon"));
  el.leaveCancelBtn.addEventListener("click", () => closeLeaveQuiz("cancel"));
  el.leaveQuiz.addEventListener("click", (e) => {
    if (e.target === el.leaveQuiz) closeLeaveQuiz("cancel");
  });
  document.addEventListener("keydown", (e) => {
    if (el.leaveQuiz.classList.contains("hidden")) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      closeLeaveQuiz("cancel");
    }
  }, true);

  // Same button reads "Reset selections" while customizing; there it resets.
  el.newBtn.addEventListener("click", () => {
    const keepSelections = el.setup.classList.contains("hidden");
    leaveQuizThen(() => showSetup({ keepSelections }), {
      abandonToast: "Results abandoned — this run won’t count.",
    });
  });
  el.restartBtn.addEventListener("click", () => leaveQuizThen(
    () => startQuiz(state.lastRoundFlags),
    { abandonToast: "Results abandoned — restarting without counting this run." },
  ));
  el.takeBtn.addEventListener("click", () =>
    startQuiz(matchingFlags()));
  el.missesBtn.addEventListener("click", () =>
    startQuiz(state.results.filter((r) => !r.ok).map((r) => r.flag)));
  el.discardBtn.addEventListener("click", () => {
    if (!Object.keys(state.sessionCounts).length) return;
    discardRoundResults();
    el.discardBtn.disabled = true;
    toast("Results discarded — this run won’t count.");
  });
  el.promoteBtn.addEventListener("click", () => {
    if (!state.pendingInRound.length) return;
    const n = state.pendingInRound.length;
    promotePendingInRound();
    el.promoteBtn.disabled = true;
    toast(`Marked ${n} pending flag${n === 1 ? "" : "s"} as Project.`);
    if (currentView === "gallery") renderGallery();
  });

  // ---------- Gallery ----------

  function galleryTreeKeys(nodes = buildTree(prefs, { gallery: true })) {
    const keys = [];
    const walk = (n) => {
      keys.push(n.key);
      (n.children || []).forEach(walk);
    };
    nodes.forEach(walk);
    return keys;
  }

  function anyGallerySectionOpen() {
    return galleryTreeKeys().some((k) => isOpen("review", k));
  }

  function syncGalleryFoldBtn() {
    el.galleryFoldBtn.textContent = anyGallerySectionOpen() ? "Collapse all" : "Expand all";
  }

  function setAllGalleryOpen(open) {
    for (const key of galleryTreeKeys()) prefs.open[`review:${key}`] = open;
    savePrefs();
    renderGallery();
  }

  el.galleryFoldBtn.addEventListener("click", () =>
    setAllGalleryOpen(!anyGallerySectionOpen()));

  const withPlaced = (n, flags) => {
    if (placed?.key !== n.key) return flags;
    const out = flags.slice();
    out.splice(Math.floor(Math.random() * (out.length + 1)), 0, placed.item);
    return out;
  };

  async function openedLeaf(key) {
    if (placed) return;
    const out = await ask({ t: "open" });
    if (!out?.item || placed) return;
    const card = VexilLive.run(out.item.piece, host);
    placed = { key, item: { ...out.item, card } };
    if (currentView === "gallery") renderGallery();
  }

  function renderGalleryNode(n, depth, query, statusFilter) {
    let flags = n.flags.filter((f) => statusFilter(f) &&
      (!query || acceptedNames(f).some((name) => normalize(name).includes(query))));
    flags = withPlaced(n, flags);
    if (!n.children && !flags.length) return null;

    const details = document.createElement("details");
    details.className = `gallery-node depth-${depth}`;
    const startOpen = query ? true : isOpen("review", n.key);
    details.open = startOpen;

    // Only a real user gesture on the summary counts as opening — not toggle events
    // fired when already-open <details> are inserted into the DOM on gallery render.
    let userOpenedLeaf = false;
    details.addEventListener("toggle", () => {
      if (!query) {
        const opening = details.open;
        setOpen("review", n.key, opening);
        syncGalleryFoldBtn();
        const place = opening && userOpenedLeaf && !n.children;
        userOpenedLeaf = false;
        if (place) openedLeaf(n.key);
      }
    });

    const summary = document.createElement("summary");
    summary.addEventListener("click", (e) => {
      // Ignore the Run button; only the disclosure click counts as "opening".
      if (e.target.closest(".run-category")) return;
      if (!details.open && !n.children) userOpenedLeaf = true;
    });
    const runFlags = flags.filter((f) => !isLoose(f));
    summary.innerHTML = `${escapeHtml(n.label)} <span class="count">${runFlags.length}</span>`;
    if (runFlags.length) {
      const run = document.createElement("button");
      run.className = "run-category";
      run.textContent = "Run this category";
      run.addEventListener("click", (e) => {
        e.preventDefault();
        if (flags.some(isLoose)) {
          placed = null;
          ask({ t: "drop" });
        }
        showView("quiz");
        startQuiz(runFlags);
      });
      summary.appendChild(run);
    }
    details.appendChild(summary);

    if (n.children) {
      const kids = n.children.map((c) => renderGalleryNode(c, depth + 1, query, statusFilter))
        .filter(Boolean);
      if (!kids.length && !flags.length) return null;
      if (kids.length) kids.forEach((k) => details.appendChild(k));
      else details.insertAdjacentHTML("beforeend", `<div class="empty-note">No flags yet</div>`);
    } else {
      const grid = document.createElement("div");
      grid.className = "grid";
      flags.forEach((f) => grid.appendChild(renderCard(f)));
      details.appendChild(grid);
    }
    return details;
  }

  function renderGallery() {
    const q = normalize(el.search.value);
    const statusFilter = (competencyById(el.galleryStatus.value) || COMPETENCIES[0]).filter;
    syncMixToggles();
    el.gallery.innerHTML = "";
    for (const n of buildTree(prefs, { gallery: true })) {
      const rendered = renderGalleryNode(n, 0, q, statusFilter);
      if (rendered) el.gallery.appendChild(rendered);
    }
    if (!el.gallery.children.length) {
      el.gallery.textContent = ALL_FLAGS.length ? "No matches." : "No flags loaded yet.";
    }
    syncGalleryFoldBtn();
  }

  function renderCard(f) {
    if (isLoose(f)) return f.card(f);
    const card = document.createElement("div");
    card.className = "card";
    if (lastAttempt(f.id)?.ok === false) card.classList.add("missed");

    const wrap = document.createElement("div");
    wrap.className = "img-wrap";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.src = f.image;
    img.alt = f.name;
    holdToZoom(img);
    wrap.appendChild(img);

    const name = document.createElement("div");
    name.className = "name";
    name.textContent = f.name;

    const variant = document.createElement("div");
    variant.className = "variant";
    if (f.variants.length > 1) {
      let i = 0;
      const show = (next) => {
        i = (next + f.variants.length) % f.variants.length;
        img.src = f.variants[i].image;
        variant.textContent = variantCaption(f, i);
      };
      show(0);
      img.classList.add("cycles");
      img.addEventListener("click", () => show(i + 1));
      card.addEventListener("mouseenter", () => (hoveredCycle = () => show(i + 1)));
      card.addEventListener("mouseleave", () => (hoveredCycle = null));
    }

    const meta = document.createElement("div");
    meta.className = "stats";
    const notes = [];
    if (f.group === "miscellanea" && prefs.mixMiscellanea) {
      notes.push(f.sovereign ? `${f.categoryName} (${f.sovereign})` : f.categoryName);
    }
    if (f.historicalName) notes.push(f.historicalName);
    meta.textContent = notes.join(" · ");

    const hist = historyFor(f.id);
    const st = statusFor(f.id);
    const stats = document.createElement("div");
    stats.className = "stats";
    if (st === STATUS.pending) {
      stats.textContent = "Not started";
    } else {
      stats.textContent = hist.length
        ? `${hist.filter((a) => a.ok).length} / ${hist.length} correct · last: ${hist.at(-1).ok ? "✓" : "✗"}`
        : "Not attempted yet";
      if (st === STATUS.learned) {
        const tag = document.createElement("span");
        tag.className = "learned-tag";
        tag.textContent = "Learned";
        stats.append(" · ", tag);
      }
    }

    const aliases = document.createElement("div");
    aliases.className = "aliases";
    for (const a of aliasesFor(f.id)) {
      const chip = document.createElement("span");
      chip.className = "alias";
      chip.textContent = a;
      const rm = document.createElement("button");
      rm.textContent = "×";
      rm.title = "Remove alias";
      rm.addEventListener("click", () => {
        removeAlias(f.id, a);
        renderGallery();
      });
      chip.appendChild(rm);
      aliases.appendChild(chip);
    }

    card.append(wrap, name, ...(variant.textContent ? [variant] : []),
      ...(notes.length ? [meta] : []), stats, aliases);
    return card;
  }

  function applyTheme(name) {
    const root = document.documentElement;
    if (name) root.dataset.theme = name;
    else delete root.dataset.theme;
    try {
      if (name) sessionStorage.setItem("vexil-theme", name);
      else sessionStorage.removeItem("vexil-theme");
    } catch {}
    if (!labelHeld) {
      const names = { acid: "Acid", dream: "Dream", bolshevik: "Bolshevik", midnight: "Midnight" };
      setThemeLabelText(name && names[name] ? names[name] : "");
    }
    document.querySelectorAll(".logo-opt").forEach((o) => {
      o.setAttribute("aria-checked", String(o.dataset.themeOption === (name || "")));
    });
    window.dispatchEvent(new CustomEvent("themechange"));
  }

  let hoveredCycle = null;
  document.addEventListener("keydown", (e) => {
    if (currentView !== "gallery" || e.key !== "ArrowRight" || !hoveredCycle) return;
    if (e.target.matches("input, textarea")) return;
    e.preventDefault();
    hoveredCycle();
  });

  const escapeHtml = (s) =>
    s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  el.search.addEventListener("input", renderGallery);
  el.galleryStatus.value = prefs.galleryStatus;
  el.galleryStatus.addEventListener("change", () => {
    prefs.galleryStatus = el.galleryStatus.value;
    savePrefs();
    renderGallery();
  });

  // ---------- Import / export ----------

  el.exportBtn.addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(store, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `flag-practice-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  el.importInput.addEventListener("change", async () => {
    const file = el.importInput.files[0];
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      for (const [id, list] of Object.entries(data.aliases || {})) {
        list.forEach((a) => addAlias(id, a));
      }
      for (const [id, list] of Object.entries(data.removedAliases || data.removedAlts || {})) {
        for (const a of list) {
          const gone = store.removedAliases[id] || [];
          if (!gone.some((x) => normalize(x) === normalize(a))) {
            store.removedAliases[id] = [...gone, a];
          }
          removeAlias(id, a);
        }
      }
      for (const [id, attempts] of Object.entries(data.history || {})) {
        const seen = new Set(historyFor(id).map((a) => a.t));
        const merged = [...historyFor(id), ...attempts.filter((a) => !seen.has(a.t))];
        store.history[id] = merged.sort((x, y) => x.t - y.t);
      }
      Object.assign(store.status, data.status || {});
      Object.assign(store.categoryStatus, data.categoryStatus || {});
      saveStore();
      toast("Progress imported.");
      renderGallery();
    } catch {
      toast("Couldn't read that file.");
    }
    el.importInput.value = "";
  });

  // ---------- Toast ----------

  let toastTimer;
  function toast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.add("hidden"), 2500);
  }

  // ---------- Init ----------

  window.addEventListener("themechange", () => {
    clearHeldLabel();
    ask({ t: "theme" });
    refreshView();
  });

  // ---------- Live ----------

  function refreshView() {
    if (currentView === "gallery") renderGallery();
    else if (!el.setup.classList.contains("hidden")) renderSetup();
  }

  // What this page offers to pieces the server sends.
  const host = {
    send: (event) => ask(event),
    onReply: VexilLive.onReply,
    toast,
    showView,
    setTheme: applyTheme,
    render: refreshView,
    clearLabel: clearHeldLabel,
    holdLabel: (text) => { labelHeld = true; setThemeLabelText(text); },
    hover: (fn) => { hoveredCycle = fn; },
    placed: () => !!placed,
    dropCard: () => { placed = null; hoveredCycle = null; },
    clear: () => { endMode(); clearHeldLabel(); },
    hideQuiz: () => {
      endMode();
      for (const x of [el.card, el.done, el.setup]) x.classList.add("hidden");
    },
    // Run the same flags again, in a new order, under `mode`.
    replay: (mode) => {
      const flags = state.lastRoundFlags;
      const key = (list) => list.map((f) => f.id).join("|");
      let next = shuffle(flags);
      for (let i = 0; i < 8 && key(next) === key(state.queue); i++) next = shuffle(flags);
      state.mode = mode;
      startQuiz(next);
    },
  };

  function ask(event) {
    return VexilLive.ask(event, host).then((out) => {
      if (out?.cats) {
        setLiveCategories(out.cats);
        refreshView();
      } else if (!out && event.t === "theme") {
        setLiveCategories([]);
        refreshView();
      }
      return out;
    });
  }

  el.restartBtn.disabled = true;
  let returnToGallery = false;
  try {
    returnToGallery = sessionStorage.getItem("vexil-return-gallery") === "1";
    if (returnToGallery) sessionStorage.removeItem("vexil-return-gallery");
  } catch {}
  if (!returnToGallery && location.hash === "#gallery") returnToGallery = true;
  const visitGate = document.documentElement.classList.contains("visit-gate");
  if (visitGate) {
    showSetup();
  } else if (returnToGallery) {
    prefs.view = "gallery";
    savePrefs();
    showView("gallery");
  } else if (prefs.view === "gallery") showView("gallery");
  else showSetup();

  initAuth().then(() => ask({ t: "hi" })).then(() => syncStoreFromServer()).then((changed) => {
    rebuildFlagNameKeys();
    const focusChanged = refreshFocusStats();
    if (!changed && !focusChanged) {
      if (currentView === "gallery") renderGallery();
      return;
    }
    for (const f of ALL_FLAGS) syncLearnedStatus(f.id);
    saveStoreLocal();
    if (authUser && focusChanged) pushStoreRemote();
    if (currentView === "gallery") renderGallery();
    else if (!el.setup.classList.contains("hidden")) renderSetup();
  });
})();
