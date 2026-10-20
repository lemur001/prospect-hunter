// Prospect Hunter results viewer: every business a campaign pulled, filtered in the browser. Nothing is deleted at pull time; each
// filter is a view, the funnel shows what each one removes and why, and saved filters are named filter sets.
// It also shows All businesses (#/all): every search merged, one row per business. Outreach tracking (status, method,
// date, notes) and paid checks live on the business record on the server, so every view that has the business shows them.
// Within a filter group, checked options are OR'd; across groups they are AND'd.
// Each option's count = businesses that would match if that option were added, given every other group.
window.PHViewer = (function () {
  "use strict";

  const bucket = (v, edges, labels, none) => {
    if (v === null || v === undefined || v === "") return none;
    for (let i = 0; i < edges.length; i++) if (v < edges[i]) return labels[i];
    return labels[labels.length - 1];
  };
  const LEVELS = ["Strong (trade page, title or 3+ mentions)", "Light (1-2 mentions)", "Wrong sense only",
    "No mention on homepage", "Couldn't check: blocked", "Couldn't check: site down", "Couldn't check: broken link", "No website"];

  // Short display labels for long data values; the facet tooltips explain them.
  const SHORT = {
    "Strong (trade page, title or 3+ mentions)": "Strong", "Light (1-2 mentions)": "Light", "Wrong sense only": "Wrong sense only",
    "No mention on homepage": "No mention", "Couldn't check: blocked": "Blocked", "Couldn't check: site down": "Site down",
    "Couldn't check: broken link": "Broken link", "No website": "No website",
    "Trade is the primary category": "Primary category", "Trade is a secondary category": "Secondary category",
    "Related trade (no trade category)": "Related trade", "Other trade (no trade category)": "Other trade",
    "Storefront (street address)": "Storefront", "Service-area (no street address)": "Service-area",
  };
  const short = v => SHORT[v] || v;
  let META = {};
  const noun = () => META.trade_noun || "trade";
  const STATUSES = ["Not contacted", "Contacted", "Replied", "Meeting", "Won", "Not interested", "Do not contact"];
  const METHODS = ["Email", "Phone", "Contact form", "In person", "LinkedIn", "Other"];
  let TRACK = null;  // {records} from /api/records; null when the server has no records (e.g. a static copy)

  const FACETS = [
    { key: "outreach", label: "Contact status", open: true, help: () => "Where outreach stands with this business. It's kept on the business, so every search and prospect list that has it shows the same status.",
      get: r => r.status, order: STATUSES },
    { key: "search", label: "Found by search", ph: "Filter searches", only: "all", help: () => "The search that found the business. One found by several searches is listed under the newest.",
      get: r => r.search || "", searchable: true, sortByCount: true },
    { key: "post", label: "Last Google profile post", help: () => "The newest post on the business's Google profile. Not checked = run the paid check on it (Run paid checks).",
      get: r => r.post_last === null ? (r.chk_posts ? "Couldn't check" : "Not checked") : r.post_last === "" ? "No posts" : bucket(daysSince(r.post_last), [31, 91, 366], ["Within 30 days", "31 to 90 days ago", "91 days to 1 year ago", "Over 1 year ago"]),
      order: ["Within 30 days", "31 to 90 days ago", "91 days to 1 year ago", "Over 1 year ago", "No posts", "Couldn't check", "Not checked"] },
    { key: "gads", label: "Google ads", help: () => "From Google's ads library, by the website's domain: Search, display, YouTube and Maps ads. Local Services Ads aren't in it. Not checked = run the paid check on it.",
      get: r => !r.website ? "No website" : r.ads_last === null ? (r.chk_ads ? "Couldn't check" : "Not checked") : r.ads_last === "" ? "No ads found" : bucket(daysSince(r.ads_last), [31, 366], ["Ad shown in the last 30 days", "Last ad 31 days to 1 year ago", "Last ad over 1 year ago"]),
      order: ["Ad shown in the last 30 days", "Last ad 31 days to 1 year ago", "Last ad over 1 year ago", "No ads found", "No website", "Couldn't check", "Not checked"] },
    { key: "echeck", label: "Email check", help: () => "Whether the best email can receive mail. Catch-all = the mail server accepts every address, so it can't be confirmed. Not checked = run the paid check on it.",
      get: r => !r.email ? "No email" : r.email_check || "Not checked", order: ["Deliverable", "Catch-all", "Unknown", "Undeliverable", "No email", "Not checked"] },
    { key: "evidence", label: "Sells the trade", open: true,
      help: () => `Yes = the trade's Google category, "${noun()}" in its Google services, or a strong or light mention on its website. A business in another trade counts only when its website mentions it, or its site couldn't be checked and its profile does.`,
      get: r => r.evidence === "yes" ? "Yes" : "No", order: ["Yes", "No"] },
    { key: "fit", label: "Google category", open: true, help: () => "Primary or secondary = the trade's own category is on the profile. Related trade = a category from the related list. Other trade = anything else; these were found by the keyword.",
      get: r => short(r.fit), order: ["Primary category", "Secondary category", "Related trade", "Other trade"] },
    { key: "web", label: "Website", open: true, help: () => `How the homepage talks about "${noun()}". Strong = a page for it, the word in the page title, or 3+ mentions. Light = 1 or 2 mentions. Wrong sense only = only in contexts the trade excludes. Blocked, Site down and Broken link = the site couldn't be read.`,
      get: r => short(r.web || "No website"), order: LEVELS.map(short) },
    { key: "found", label: "Google profile mentions it", help: () => `Where "${noun()}" appears on the Google profile.`, get: r => r.found,
      order: ["name", "description", "Google services", "wrong sense only", "not on profile"] },
    { key: "topics", label: "Customers mention it in reviews", get: r => r.topics > 0 ? "Yes" : "No", order: ["Yes", "No"] },
    { key: "name_rule", label: "Excluded by name rule", help: () => "Names the trade profile excludes, such as national chains.",
      get: r => r.name_rule, order: ["No", "Yes"] },
    { key: "rating", label: "Star rating", open: true, help: () => "Pick the ratings to keep.", get: r => bucket(r.rating, [4, 4.5, 4.8, 5], ["Under 4.0", "4.0 to 4.4", "4.5 to 4.7", "4.8 to 4.9", "5.0"], "No rating"),
      order: ["5.0", "4.8 to 4.9", "4.5 to 4.7", "4.0 to 4.4", "Under 4.0", "No rating"] },
    { key: "last_review", label: "Last review", open: true, help: () => "Pick the windows to keep, e.g. Within 30 days plus 31 to 90 days for anyone reviewed in the last 90 days. Not checked = the latest review date wasn't looked up for this business.",
      get: r => bucket(r.days, [31, 91, 366, 731, 1096], ["Within 30 days", "31 to 90 days ago", "91 days to 1 year ago", "1 to 2 years ago", "2 to 3 years ago", "Over 3 years ago"], "Not checked"),
      order: ["Within 30 days", "31 to 90 days ago", "91 days to 1 year ago", "1 to 2 years ago", "2 to 3 years ago", "Over 3 years ago", "Not checked"] },
    { key: "reviews", label: "Total Google reviews", get: r => bucket(r.reviews, [10, 25, 50, 100, 250], ["Under 10", "10 to 24", "25 to 49", "50 to 99", "100 to 249", "250+"], "Under 10"),
      order: ["Under 10", "10 to 24", "25 to 49", "50 to 99", "100 to 249", "250+"] },
    { key: "r12", label: "Reviews in the last 12 months", help: () => "Counted from the 10 newest reviews, so 10+ means at least 10.",
      get: r => r.r12 === null ? "Not checked" : r.r12 >= 10 ? "10+" : r.r12 >= 5 ? "5 to 9" : r.r12 >= 2 ? "2 to 4" : r.r12 === 1 ? "1" : "0",
      order: ["10+", "5 to 9", "2 to 4", "1", "0", "Not checked"] },
    { key: "lg", label: "Lead-gen screen", open: true, help: () => "Lead gen = listings the lead-gen screen flagged. Check by hand = some signs, not enough to say.",
      get: r => r.lg, order: ["Not flagged", "Check by hand", "Lead gen"] },
    { key: "registry", label: "State records check", help: () => "Only for listings we couldn't tell are real businesses or lead-gen fakes: their name looked up in the state's business registry. Couldn't verify = no searchable registry for that state, or the lookup failed.",
      get: r => r.registry || (r.lg === "Check by hand" ? "Not checked yet" : "Not needed"), order: ["Registered", "Not registered", "Couldn't verify", "Not checked yet", "Not needed"] },
    { key: "sab", label: "Service area", help: () => "Service-area businesses hide their street address on Google.", get: r => short(r.sab), order: ["Storefront", "Service-area"] },
    { key: "franchise", label: "Franchise location", get: r => r.franchise, order: ["No", "Yes"] },
    { key: "state", label: "State", get: r => r.state || "Unknown", searchable: true, alpha: true },
    { key: "cat", label: "Primary Google category", get: r => r.cat, searchable: true, sortByCount: true },
    { key: "claimed", label: "Profile claimed", get: r => r.claimed, order: ["Yes", "No", "Not checked"] },
    { key: "email_kind", label: "Email found", get: r => r.email_src.startsWith("website, own") || r.email_src.startsWith("listing, own") ? "Own domain"
      : r.email_src.includes("personal") ? "Personal (Gmail etc.)" : r.email ? "Other domain (check)" : "No email",
      order: ["Own domain", "Personal (Gmail etc.)", "Other domain (check)", "No email"] },
    { key: "phone", label: "Phone", get: r => r.phone ? "Has phone" : "No phone", order: ["Has phone", "No phone"] },
    { key: "has_agency", label: "Agency found", help: () => "From a footer credit, an agency platform's code, or tracking IDs shared with the agency's other clients.",
      get: r => r.has_agency, order: ["Yes", "No"] },
    { key: "weak", label: "Weak presence score", help: () => "Points for a weak website (down, no HTTPS, slow, no analytics, no ad tracking, old footer, thin trade content, DIY builder) and a weak Google profile (few reviews for this search, under 4.3 stars, no review in a year, under 10 photos, no description, no hours, trade not primary, unclaimed).",
      get: r => r.weak >= 8 ? "8+" : String(r.weak), order: ["8+", "7", "6", "5", "4", "3", "2", "1", "0"] },
    { key: "agency_size", label: "Agency's clients in this search", get: r => !r.agency ? "No agency identified" : r.agency_clients <= 2 ? "1 to 2" : r.agency_clients <= 9 ? "3 to 9" : "10+",
      order: ["1 to 2", "3 to 9", "10+", "No agency identified"] },
    { key: "agency", label: "Agency", get: r => r.agency || "(none identified)", searchable: true, sortByCount: true },
    { key: "ads", label: "Google Ads tag on site", get: r => r.ads, order: ["Yes", "No", "Not checked"] },
    { key: "pixel", label: "Meta pixel on site", get: r => r.pixel, order: ["Yes", "No", "Not checked"] },
    { key: "analytics", label: "Google Analytics on site", get: r => r.analytics, order: ["Yes", "No", "Not checked"] },
    { key: "social", label: "Social links on site", get: r => r.social, order: ["Facebook + Instagram", "Facebook only", "Instagram only", "Neither", "Not checked"] },
    { key: "speed", label: "Homepage speed", get: r => bucket(r.speed, [1, 3], ["Under 1s", "1 to 3s", "Over 3s"], "Not measured"), order: ["Under 1s", "1 to 3s", "Over 3s", "Not measured"] },
    { key: "https", label: "Secure (HTTPS)", get: r => r.https === "Yes" ? "Yes" : r.https === "No" ? "No" : "Not checked", order: ["Yes", "No", "Not checked"] },
    { key: "builder", label: "Site builder", get: r => r.builder || "Not detected / not checked", sortByCount: true },
  ];
  let F = FACETS.filter(f => f.key && !f.only);

  // Quick filters: toggle chips that write ordinary facet filters, so the funnel and saved lists see them.
  const LG_REAL = ["Not flagged"], LG_ONLY = ["Lead gen"];
  const weakOpts = min => F.find(f => f.key === "weak").order.filter(o => parseInt(o, 10) >= min);
  const same = (a, b) => !!a && a.length === b.length && b.every(x => a.includes(x));
  const CHIPS = [
    { key: "real", label: "Not lead gen", tip: "Real businesses only: hides lead-gen listings and the ones marked check by hand.",
      on: f => same(f.lg, LG_REAL), set: (f, on) => { on ? f.lg = LG_REAL.slice() : delete f.lg; } },
    { key: "lgonly", label: "Lead gen only", tip: "Only the listings the lead-gen screen flagged as lead generation.",
      on: f => same(f.lg, LG_ONLY), set: (f, on) => { on ? f.lg = LG_ONLY.slice() : delete f.lg; } },
    { key: "agency", label: "Has an agency", tip: "An agency was identified from a footer credit, an agency platform's code, or tracking IDs shared with its other clients.",
      on: f => same(f.has_agency, ["Yes"]), set: (f, on) => { on ? f.has_agency = ["Yes"] : delete f.has_agency; } },
    { key: "weak", label: "Weak agency work", tip: () => `Has an agency, and a weak presence score of ${state.weakMin} or more. One point each: no HTTPS, homepage over 3s, no analytics, no ad tracking, footer year 2023 or older, thin trade content, DIY site builder, under half the median review count in this search, under 4.3 stars, no review in a year, under 10 photos, no profile description, no hours, trade not the primary category, unclaimed profile. Two points: no website, or site down or a broken link.`,
      on: f => same(f.has_agency, ["Yes"]) && same(f.weak, weakOpts(state.weakMin)),
      set: (f, on) => { if (on) { f.has_agency = ["Yes"]; f.weak = weakOpts(state.weakMin); } else delete f.weak; } },
  ];

  // Every column a person can show. def = shown until they pick their own (Columns menu, saved in this browser).
  // A column with txt is plain text; the rest are drawn in cell(). Paid-check columns also show by default once a
  // business in view has that check.
  const yn = v => v === "Yes" ? "Yes" : v === "No" ? "No" : "";
  const COLUMNS = [
    { key: "name", label: "Business", group: "", fixed: true, sort: r => r.name.toLowerCase(), cls: "name-c" },
    { key: "outreach", label: "Status", group: "Outreach", def: true, sort: r => STATUSES.indexOf(r.status) * 1e6 - (r.cdate ? Date.parse(r.cdate) / 864e5 : 0), cls: "hide-sm st-c" },
    { key: "notes", label: "Latest note", group: "Outreach", sort: r => r.notes ? 0 : 1, cls: "hide-sm note-c" },
    { key: "agency", label: "Agency", group: "Agency", def: true, sort: r => (r.has_agency === "Yes" ? r.agency : "~").toLowerCase(), cls: "hide-sm agency-c" },
    { key: "agency_clients", label: "Agency's clients", group: "Agency", txt: r => r.agency ? String(r.agency_clients) : "", sort: r => -(r.agency_clients || 0), cls: "hide-sm" },
    { key: "weak", label: "Weak presence", group: "Agency", def: true, sort: r => -r.weak, desc: true, cls: "hide-sm weak-c" },
    { key: "post", label: "Last profile post", group: "Paid checks", check: "posts", sort: r => r.post_last ? daysSince(r.post_last) : r.post_last === "" ? 1e8 : 1e9, cls: "hide-sm" },
    { key: "gads", label: "Google ads", group: "Paid checks", check: "ads", sort: r => r.ads_last ? daysSince(r.ads_last) : r.ads_last === "" ? 1e8 : 1e9, cls: "hide-sm" },
    { key: "echeck", label: "Email check", group: "Paid checks", check: "email", txt: r => !r.email ? "" : r.email_check || "Not checked", cls: "hide-sm" },
    { key: "rating", label: "Rating", group: "Google profile", def: true, sort: r => -(r.rating || 0) * 100000 - r.reviews, desc: true },
    { key: "last", label: "Last review", group: "Google profile", def: true, sort: r => r.days === null ? 1e9 : r.days, cls: "hide-sm" },
    { key: "r12", label: "Reviews in 12 months", group: "Google profile", txt: r => r.r12 === null ? "" : r.r12 >= 10 ? "10+" : String(r.r12), sort: r => -(r.r12 || 0), cls: "hide-sm num" },
    { key: "cat", label: "Primary category", group: "Google profile", txt: r => r.cat, cls: "hide-sm" },
    { key: "claimed", label: "Claimed", group: "Google profile", txt: r => r.claimed, cls: "hide-sm" },
    { key: "photos", label: "Photos", group: "Google profile", txt: r => r.photos == null ? "" : String(r.photos), sort: r => -(r.photos || 0), cls: "hide-sm num" },
    { key: "lg", label: "Lead-gen screen", group: "Google profile", txt: r => r.lg, cls: "hide-sm" },
    { key: "sab", label: "Service area", group: "Google profile", txt: r => short(r.sab), cls: "hide-sm" },
    { key: "trade", label: "Website", group: "Website", def: true, sort: r => LEVELS.indexOf(r.web), cls: "hide-sm" },
    { key: "url", label: "Website address", group: "Website", txt: r => (r.website || "").replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""), cls: "hide-sm ell-c" },
    { key: "builder", label: "Site builder", group: "Website", txt: r => r.builder, cls: "hide-sm" },
    { key: "speed", label: "Homepage speed", group: "Website", txt: r => r.speed == null ? "" : r.speed.toFixed(1) + "s", sort: r => r.speed == null ? 1e9 : r.speed, cls: "hide-sm num" },
    { key: "https", label: "HTTPS", group: "Website", txt: r => yn(r.https), cls: "hide-sm" },
    { key: "analytics", label: "Analytics on site", group: "Website", txt: r => yn(r.analytics), cls: "hide-sm" },
    { key: "adstag", label: "Google Ads tag on site", group: "Website", txt: r => yn(r.ads), cls: "hide-sm" },
    { key: "pixel", label: "Meta pixel", group: "Website", txt: r => yn(r.pixel), cls: "hide-sm" },
    { key: "social", label: "Social links", group: "Website", txt: r => r.social === "Not checked" ? "" : r.social, cls: "hide-sm" },
    { key: "copyright", label: "Footer year", group: "Website", txt: r => String(r.copyright || ""), cls: "hide-sm num" },
    { key: "contact", label: "Contact", group: "Contact", def: true, sort: r => (r.email ? 0 : 1), cls: "contact-c hide-sm" },
    { key: "phone", label: "Phone", group: "Contact", txt: r => r.phone, cls: "hide-sm num" },
    { key: "email", label: "Email", group: "Contact", txt: r => r.email, cls: "hide-sm ell-c" },
    { key: "loc", label: "City", group: "Contact", txt: r => [r.city, r.state].filter(Boolean).join(", "), cls: "hide-sm" },
    { key: "search", label: "Found by search", group: "Contact", only: "all", txt: r => r.search, cls: "hide-sm" },
  ];
  const COLS_KEY = "prospect-hunter:columns";
  function savedCols() { try { const v = JSON.parse(localStorage.getItem(COLS_KEY) || "null"); return Array.isArray(v) ? v : null; } catch (e) { return null; } }
  function storeCols(v) { try { v ? localStorage.setItem(COLS_KEY, JSON.stringify(v)) : localStorage.removeItem(COLS_KEY); } catch (e) { /* this browser won't save; still works for now */ } }
  const usable = c => !c.only || (c.only === "all") === state.all;
  function cols() {
    const mine = savedCols();
    const on = mine ? new Set(mine) : new Set(COLUMNS.filter(c => c.def || (c.check && ROWS.some(r => r["chk_" + c.check]))).map(c => c.key));
    return COLUMNS.filter(c => usable(c) && (c.fixed || on.has(c.key)));
  }
  function showCols(keys) {  // add columns (e.g. a check that just started), keeping the person's own choice otherwise
    storeCols([...new Set((savedCols() || cols().map(c => c.key)).concat(keys))]);
  }

  const PAGE = 200;
  const SAVED_KEY = "prospect-hunter:saved-lists";
  let RUNS = [], ROWS = [], VALUES = [], DOWNLOADS = [];
  // run = the search shown; all = every search merged instead (then rows carry their own search in _run)
  let state = { run: "", all: false, job: null, filters: {}, q: "", sort: "weak", limit: PAGE, inspect: null, list: null, weakMin: 4 };
  const $ = (sel, el = document) => el.querySelector(sel);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = n => n.toLocaleString("en-US");
  const clone = o => JSON.parse(JSON.stringify(o));

  // ---------- saved lists (this browser) ----------
  function loadSaved() { try { return JSON.parse(localStorage.getItem(SAVED_KEY) || "{}"); } catch (e) { return {}; } }
  function storeSaved(all) { try { localStorage.setItem(SAVED_KEY, JSON.stringify(all)); return true; } catch (e) { return false; } }
  const savedKey = () => state.all ? "all" : state.run;
  function savedForRun() { return (loadSaved()[savedKey()] || []); }

  // ---------- link state ----------
  function readHash(enc) {
    try {
      if (enc) { const s = JSON.parse(decodeURIComponent(enc)); Object.assign(state, { filters: s.filters || {}, q: s.q || "", sort: s.sort || "weak", list: s.list || null, weakMin: s.weakMin || 4 }); return true; }
    } catch (e) { /* ignore a malformed link */ }
    return false;
  }
  function writeHash() {
    const s = JSON.stringify({ filters: state.filters, q: state.q, sort: state.sort, list: state.list, weakMin: state.weakMin });
    history.replaceState(null, "", (state.all ? "#/all/" : `#/c/${state.run}/`) + encodeURIComponent(s));
  }

  function searchHit(r, q) {
    return !q || (r._s || (r._s = [r.name, r.city, r.state, r.zip, r.agency, r.email, r.phone, r.cat, r.website].join(" ").toLowerCase())).includes(q);
  }

  // One pass: for each row, find how many facets it fails. 0 fails -> counts toward every facet;
  // exactly 1 fail at facet j -> counts only toward facet j (that's the "if you added this option" count).
  function compute() {
    const active = F.map(f => { const v = state.filters[f.key]; return v && v.length ? new Set(v) : null; });
    const counts = F.map(() => new Map());
    const matched = [];
    const q = state.q.trim().toLowerCase();
    let searched = 0;
    for (let i = 0; i < ROWS.length; i++) {
      const r = ROWS[i];
      if (!searchHit(r, q) || (state.job && !state.job.ids.has(r.id))) continue;
      searched++;
      const vals = VALUES[i];
      let fails = 0, failAt = -1;
      for (let j = 0; j < F.length; j++) {
        if (active[j] && !active[j].has(vals[j])) { fails++; failAt = j; if (fails > 1) break; }
      }
      if (fails === 0) {
        matched.push(r);
        for (let j = 0; j < F.length; j++) counts[j].set(vals[j], (counts[j].get(vals[j]) || 0) + 1);
      } else if (fails === 1) {
        counts[failAt].set(vals[failAt], (counts[failAt].get(vals[failAt]) || 0) + 1);
      }
    }
    return { matched, counts, searched };
  }

  // The funnel: apply the active filters in the order they appear in the sidebar and count what each one removes.
  function funnel() {
    const q = state.q.trim().toLowerCase();
    const steps = F.map((f, j) => ({ f, j, sel: state.filters[f.key] })).filter(s => s.sel && s.sel.length)
      .map(s => ({ ...s, set: new Set(s.sel), removed: [], reasons: new Map() }));
    let start = 0;
    for (let i = 0; i < ROWS.length; i++) {
      if (!searchHit(ROWS[i], q) || (state.job && !state.job.ids.has(ROWS[i].id))) continue;
      start++;
      for (const s of steps) {
        const v = VALUES[i][s.j];
        if (!s.set.has(v)) { s.removed.push(ROWS[i]); s.reasons.set(v, (s.reasons.get(v) || 0) + 1); break; }
      }
    }
    return { start, steps };
  }

  function optionList(f, j) {
    if (f.order) return f.order;
    const all = new Map();
    for (const v of VALUES) all.set(v[j], (all.get(v[j]) || 0) + 1);
    const keys = [...all.keys()];
    return f.alpha ? keys.sort() : keys.sort((a, b) => all.get(b) - all.get(a));
  }

  function renderFacets(counts) {
    const box = $("#facets");
    const openState = {};
    box.querySelectorAll("details.facet").forEach(d => { openState[d.dataset.key] = d.open; });
    const searches = {};
    box.querySelectorAll(".opt-search").forEach(i => { searches[i.dataset.key] = i.value; });
    box.innerHTML = F.map(f => {
      if (f.group) return `<div class="group-h">${esc(f.group)}</div>`;
      const j = F.indexOf(f);
      const sel = new Set(state.filters[f.key] || []);
      let opts = optionList(f, j);
      const term = (searches[f.key] || "").toLowerCase();
      if (f.sortByCount) opts = [...opts].sort((a, b) => (sel.has(b) - sel.has(a)) || ((counts[j].get(b) || 0) - (counts[j].get(a) || 0)));
      let shown = opts.filter(o => !term || String(o).toLowerCase().includes(term));
      if (f.searchable && !term && shown.length > 25) shown = shown.filter((o, i) => i < 25 || sel.has(o));
      const isOpen = f.key in openState ? openState[f.key] : !!f.open || sel.size > 0;
      const help = f.help ? f.help() : "";
      return `<details class="facet" data-key="${f.key}" ${isOpen ? "open" : ""}>
        <summary><span class="row" style="gap:6px">${esc(f.label)}${help ? `<i class="info" tabindex="0" data-tip="${esc(help)}">i</i>` : ""}</span><span>${sel.size ? `<button class="reset" data-reset="${f.key}" title="Reset this filter">reset</button> <span class="on">${sel.size}</span>` : ""} <span class="caret">▸</span></span></summary>
        <div class="opts">
          ${f.searchable ? `<input class="opt-search" data-key="${f.key}" placeholder="${esc(f.ph || "Search " + f.label.toLowerCase())}" value="${esc(searches[f.key] || "")}">` : ""}
          ${shown.map(o => {
            const n = counts[j].get(o) || 0;
            return `<label class="opt ${n ? "" : "zero"} ${sel.has(o) ? "sel" : ""}"><input type="checkbox" data-key="${f.key}" value="${esc(o)}" ${sel.has(o) ? "checked" : ""}><span class="lab" title="${esc(o)}">${esc(o)}</span><span class="n">${fmt(n)}</span></label>`;
          }).join("")}
          ${f.searchable && !term && optionList(f, j).length > 25 ? `<div class="facet-help">Showing the top 25. Search to find others.</div>` : ""}
        </div></details>`;
    }).join("");
    const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : null;
    box.querySelectorAll(".opt-search").forEach(i => {
      i.addEventListener("input", () => { renderFacets(lastCounts); const el = box.querySelector(`.opt-search[data-key="${i.dataset.key}"]`); el.focus(); el.setSelectionRange(el.value.length, el.value.length); });
    });
    if (focus) { const el = box.querySelector(`.opt-search[data-key="${focus}"]`); if (el) el.focus(); }
  }

  function renderChips() {
    const parts = [], used = new Set();
    const weakOn = CHIPS[3].on(state.filters);
    for (const c of CHIPS) {
      if (!c.on(state.filters) || (c.key === "agency" && weakOn)) continue;
      const label = c.key === "weak" ? `Weak agency work (score ≥ ${state.weakMin})` : c.label;
      parts.push(`<span class="chip"><b>${esc(label)}</b><button data-chip-off="${c.key}" title="Remove">×</button></span>`);
      (c.key === "weak" ? ["has_agency", "weak"] : c.key === "agency" ? ["has_agency"] : ["lg"]).forEach(k => used.add(k));
    }
    for (const f of F) {
      if (used.has(f.key)) continue;
      const vals = state.filters[f.key] || [];
      if (f.key === "weak" && vals.length) {
        const min = Math.min(...vals.map(v => parseInt(v, 10)));
        if (same(vals, weakOpts(min))) { parts.push(`<span class="chip">${esc(f.label)}: <b>${min}+</b><button data-reset-key="weak" title="Remove">×</button></span>`); continue; }
      }
      for (const v of vals) parts.push(`<span class="chip">${esc(f.label)}: <b>${esc(v)}</b><button data-key="${f.key}" data-val="${esc(v)}" title="Remove">×</button></span>`);
    }
    if (state.job) parts.push(`<span class="chip">Checked together: <b>${fmt(state.job.ids.size)} businesses</b><button data-job="1" title="Remove">×</button></span>`);
    if (state.q) parts.push(`<span class="chip">Search: <b>${esc(state.q)}</b><button data-q="1" title="Remove">×</button></span>`);
    $("#chips").innerHTML = parts.length ? parts.join("") : `<span class="hint">No filters: everything ${state.all ? "every search found" : "this search found"}. Click a business for its details, notes and checks; set its status right in the table.</span>`;
  }

  function renderFunnel() {
    const { start, steps } = funnel();
    const box = $("#funnel");
    const wasOpen = box.dataset.open === "1";
    let left = start;
    const lines = steps.map(s => {
      const top = [...s.reasons.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4).map(([v, n]) => `${esc(v)} ${fmt(n)}`).join(" · ");
      left -= s.removed.length;
      return `<span class="n minus">−${fmt(s.removed.length)}</span>
        <span class="lbl"><b>${esc(s.f.label)}</b>: keeping ${esc(s.sel.join(", "))}<span class="sub">${s.removed.length ? "Hidden: " + top : "Hides nothing after the filters above it."}</span></span>
        <span class="n">${fmt(left)} left</span>
        <span class="acts">${s.removed.length ? `<button data-inspect="${s.f.key}">Show these</button>` : ""}<button data-reset="${s.f.key}">Reset</button></span>`;
    }).join("");
    box.innerHTML = `<details class="funnel" ${wasOpen ? "open" : ""}><summary><span class="caret">▸</span> What's filtered out and why
      <span class="sub">${steps.length ? `${fmt(start)} businesses → ${steps.length} filter${steps.length > 1 ? "s" : ""} → ${fmt(left)}` : "no filters on"}</span></summary>
      ${steps.length ? `<div class="steps"><span class="n">${fmt(start)}</span><span class="lbl"><b>${state.all ? "Found by all searches" : "Pulled by this run"}</b>${state.q ? " (matching the search)" : ""}</span><span></span><span></span>${lines}
      <span class="n total">${fmt(left)}</span><span class="lbl total">Showing</span><span class="total"></span><span class="total"></span></div>` : ""}
    </details>`;
    box.querySelector("details").addEventListener("toggle", e => { box.dataset.open = e.target.open ? "1" : "0"; });
    return steps;
  }

  function lvlTag(w) {
    const i = LEVELS.indexOf(w);
    const cls = i === 0 ? "s" : i === 1 ? "l" : i === 2 ? "w" : i === 3 ? "n" : "u";
    return `<span class="lvl ${cls}">${esc(short(w || "No website"))}</span>`;
  }

  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"} ago`;
  const ago = d => d < 1 ? "today" : d < 31 ? plural(d, "day") : d < 365 ? plural(Math.max(1, Math.round(d / 30.4)), "month")
    : (y => `${y} year${y === "1" ? "" : "s"} ago`)((d / 365).toFixed(1).replace(/\.0$/, ""));

  function cell(r, c) {
    if (c.txt) { const v = c.txt(r); return v ? `<span class="${/ell-c/.test(c.cls) ? "ell" : ""}" title="${esc(v)}">${esc(v)}</span>` : `<span class="sub">—</span>`; }
    switch (c.key) {
      case "name": return `<div class="nm">${esc(r.name)}</div><div class="sub">${esc([[r.city, r.state].filter(Boolean).join(", "), r.cat].filter(Boolean).join(" · "))}</div>`
        + (r.lg !== "Not flagged" ? `<span class="lgtag ${r.lg === "Check by hand" ? "c" : ""}">${esc(r.lg)}</span>` : "")
        + `<div class="sub mob-only">${r.has_agency === "Yes" ? esc(r.agency) + " · " : ""}weak ${r.weak}${r.weak_why ? ": " + esc(r.weak_why.split(" · ").slice(0, 2).join(" · ")) : ""}</div>`
        + (r.status !== "Not contacted" ? `<div class="mob-only">${statusTag(r)}</div>` : "");
      case "rating": return `<span class="num">${r.rating ? r.rating.toFixed(1) + " ★" : ""}</span><div class="sub num">${fmt(r.reviews)} reviews</div>`;
      case "reviews": return `<span class="num">${fmt(r.reviews)}</span>`;
      case "last": return r.days === null ? `<span class="sub">Not checked</span>` : `<span class="num">${ago(r.days)}</span><div class="sub num">${r.r12 >= 10 ? "10+" : r.r12} in 12 mo</div>`;
      case "trade": return lvlTag(r.web);
      case "agency": return r.has_agency === "Yes" ? `<div class="ell" title="${esc(r.agency)}">${esc(r.agency)}</div><div class="sub">${r.agency_clients} in ${state.all ? "its" : "this"} search</div>` : r.agency ? `<div class="ell sub" title="${esc(r.agency_how)}">${esc(r.agency)} (unsure)</div>` : `<span class="sub">None found</span>`;
      case "contact": return `<div class="num">${esc(r.phone)}</div><div class="sub ell" title="${esc(r.email)}">${esc(r.email)}</div>${r.email_check ? `<div class="sub">${esc(r.email_check === "Deliverable" ? "✓ deliverable" : r.email_check.toLowerCase())}</div>` : ""}`;
      case "outreach": {
        const cls = { "Contacted": "c", "Replied": "r", "Meeting": "m", "Won": "w", "Not interested": "x", "Do not contact": "x" }[r.status] || "";
        const sub = [r.method, shortDate(r.cdate)].filter(Boolean).join(" · ");
        return `<select class="st-sel st ${cls}" data-id="${esc(r.id)}" aria-label="Status">${STATUSES.map(x => `<option ${x === r.status ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>${sub ? `<div class="sub num">${esc(sub)}</div>` : ""}`;
      }
      case "notes": { const n = r.history.filter(h => h.kind === "note").pop(); return n ? `<div class="clamp2" title="${esc(n.text)}">${esc(n.text)}</div><div class="sub">${esc(shortDate(n.at.slice(0, 10)))}</div>` : `<span class="sub">—</span>`; }
      case "post": return !r.chk_posts ? `<span class="sub">Not checked</span>` : r.chk_posts.error ? `<span class="sub">Couldn't check</span>`
        : r.post_last ? `<span class="num">${ago(daysSince(r.post_last))}</span><div class="sub">${fmt(r.chk_posts.n)} recent post${r.chk_posts.n === 1 ? "" : "s"}</div>` : `No posts`;
      case "gads": return !r.website ? `<span class="sub">No website</span>` : !r.chk_ads ? `<span class="sub">Not checked</span>` : r.chk_ads.error ? `<span class="sub">Couldn't check</span>`
        : r.ads_last ? `<span class="num">${daysSince(r.ads_last) <= 30 ? "<b>Running</b>" : "Last " + ago(daysSince(r.ads_last))}</span><div class="sub">${fmt(r.chk_ads.n)} ad${r.chk_ads.n === 1 ? "" : "s"}${r.chk_ads.n >= 40 ? "+" : ""} since ${esc(r.chk_ads.first.slice(0, 4))}</div>` : `None found`;
      case "weak": return r.weak ? `<b class="num">${r.weak}</b> <span class="sub wrap">${esc(r.weak_why.split(" · ").slice(0, 3).join(" · "))}</span>` : `<span class="sub">0</span>`;
    }
    return "";
  }

  const shortDate = d => d ? new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: d.slice(0, 4) === String(new Date().getFullYear()) ? undefined : "numeric" }) : "";
  function statusTag(r) {
    const cls = { "Contacted": "c", "Replied": "r", "Meeting": "m", "Won": "w", "Not interested": "x", "Do not contact": "x" }[r.status] || "";
    const sub = [r.method, shortDate(r.cdate)].filter(Boolean).join(" · ");
    return `<span class="st ${cls}">${esc(r.status)}</span>${sub ? `<div class="sub num">${esc(sub)}</div>` : ""}`;
  }

  let lastCounts = null, lastShown = [];
  function render() {
    const { matched, counts } = compute();
    lastCounts = counts;
    const steps = renderFunnel();
    let rows = matched, banner = "";
    if (state.inspect) {
      const s = steps.find(x => x.f.key === state.inspect);
      if (s) {
        rows = s.removed.slice();
        banner = `<div class="inspect">Showing the ${fmt(rows.length)} businesses removed by <b>${esc(s.f.label)}</b> (they passed every filter above it). <button class="btn" id="backList">Back to the list</button></div>`;
      } else state.inspect = null;
    }
    const col = COLUMNS.find(c => c.key === state.sort.replace(/^-/, "")) || COLUMNS[0];
    if (!col.sort) col.sort = r => (col.txt(r) || "~").toLowerCase();
    const dir = state.sort.startsWith("-") ? -1 : 1;
    rows.sort((a, b) => {
      const x = col.sort(a), y = col.sort(b);
      if (x < y) return -dir; if (x > y) return dir;
      return (b.weak - a.weak) || (b.reviews - a.reviews);
    });
    lastShown = rows;
    $("#count").innerHTML = `${fmt(matched.length)}<small>of ${fmt(ROWS.length)} businesses</small>`;
    renderFacets(counts);
    renderChips();
    renderQuick();
    renderSaved();
    const shown = cols();
    const head = shown.map(c => `<th class="sortable ${c.cls || ""}" data-sort="${c.key}">${esc(c.label)} ${state.sort.replace(/^-/, "") === c.key ? `<span class="dir">${(dir > 0) !== !!c.desc ? "▲" : "▼"}</span>` : ""}</th>`).join("");
    const body = rows.slice(0, state.limit).map((r, i) => `<tr data-i="${i}" title="Open for details, notes and checks">${shown.map(c => `<td class="${c.cls || ""}">${cell(r, c)}</td>`).join("")}</tr>`).join("");
    $("#inspect").innerHTML = banner;
    $("#table").innerHTML = rows.length
      ? `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>${rows.length > state.limit ? `<div class="more"><button class="btn" id="more">Show more (${fmt(rows.length - state.limit)} left)</button></div>` : ""}`
      : `<div class="empty">No businesses match every filter. Remove one, or open "What's filtered out" to see which filter is doing it.</div>`;
    const b = $("#backList"); if (b) b.onclick = () => { state.inspect = null; state.limit = PAGE; render(); };
    writeHash();
  }

  function renderQuick() {
    const box = $("#quick"); if (!box) return;
    const weakOn = CHIPS[3].on(state.filters);
    box.innerHTML = CHIPS.map(c => `<button type="button" data-chip="${c.key}" class="${c.on(state.filters) ? "on" : ""}" aria-pressed="${c.on(state.filters)}" data-tip="${esc(typeof c.tip === "function" ? c.tip() : c.tip)}">${esc(c.label)}</button>`).join("")
      + (weakOn ? `<label class="wmin">Score ≥ <input type="number" id="weakMin" min="1" max="8" value="${state.weakMin}"></label>` : "");
  }

  function renderSaved() {
    const lists = savedForRun();
    $("#saved").innerHTML = lists.length ? lists.map((l, i) => `<div class="item"><button class="open ${state.list === l.name ? "cur" : ""}" data-open="${i}" title="${esc(l.name)}">${esc(l.name)}</button><button class="del" data-del="${i}" title="Delete these saved filters">×</button></div>`).join("")
      : `<div class="none">None yet. Set filters, then "Save filters".</div>`;
  }

  let openRow = null;
  function detail(r) {
    openRow = r;
    const row = (k, v) => v === "" || v === null || v === undefined ? "" : `<dt>${esc(k)}</dt><dd>${v}</dd>`;
    const link = (u, t) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t || u)}</a>` : "";
    $("#drawer").innerHTML = `<header><div><h2>${esc(r.name)}</h2><div class="sub">${esc([r.city, r.state].filter(Boolean).join(", "))}${state.all && r.search ? ` · found by ${esc(r.search)}${r.searches > 1 ? ` and ${r.searches - 1} other search${r.searches > 2 ? "es" : ""}` : ""}` : ""}</div></div><button class="btn" id="close">Close</button></header>
      <div class="body">
        ${TRACK ? `<div id="outreach"></div>` : ""}
        <div class="whybox"><b>Weak presence ${r.weak}</b>${r.weak_why ? ": " + esc(r.weak_why) : ": nothing weak found"}</div>
        <div class="section-t">Agency and weak presence</div><dl class="kv">
          ${row("Agency", r.agency ? esc(r.agency) + ` <span class="sub">(${r.agency_clients} in ${state.all ? "its" : "this"} search${r.has_agency === "Yes" ? "" : ", unsure"})</span>` : "None found")}
          ${row("How we know", esc(r.agency_how))}${row("Agency site", r.agency_site ? link("https://" + r.agency_site, r.agency_site) : "")}
          ${row("Photos on profile", r.photos)}</dl>
        <div class="section-t">Contact</div><dl class="kv">
          ${row("Phone", esc(r.phone))}${row("Best email", esc(r.email) + (r.email ? ` <span class="sub">(${esc(r.email_src)})</span>` : ""))}
          ${row("Other emails", esc(r.other_emails))}${row("Website", link(r.website))}${row("Google profile", link(r.maps, "Open in Google Maps"))}
          ${row("Address", esc([r.city, r.state, r.zip].filter(Boolean).join(", ")))}${row("Service area", esc(short(r.sab)))}</dl>
        <div class="section-t">Trade fit</div><dl class="kv">
          ${row("Google category", esc(short(r.fit)))}${row("On the profile", esc(r.found))}${row("Website", esc(short(r.web || "No website")))}${row("Mentions on homepage", r.mentions === null ? "" : r.mentions)}
          ${row("Trade page", link(r.trade_page))}${row("Google services", esc(r.services))}${row("Review topics", r.topics ? r.topics + " mentions" : "")}
          ${row("Website error", esc(r.fetch_err))}${row("Name rule", r.name_rule === "Yes" ? "Excluded by the trade's name rule" : "")}</dl>
        <div class="section-t">Google profile</div><dl class="kv">
          ${row("Rating", r.rating ? r.rating.toFixed(1) + " ★ from " + fmt(r.reviews) + " reviews" : fmt(r.reviews) + " reviews")}
          ${row("Last review", r.days === null ? "Not checked" : `${esc(r.last_review)} · ${ago(r.days)}`)}${row("Reviews last 12 mo", r.r12 === null ? "" : r.r12 >= 10 ? "10+" : r.r12)}
          ${row("Primary category", esc(r.cat))}${row("Other categories", esc(r.other_cats))}${row("Claimed", esc(r.claimed))}</dl>
        ${checksSection(r)}
        <div class="section-t">Website</div><dl class="kv">
          ${row("Homepage speed", r.speed !== null ? r.speed.toFixed(2) + "s" : "")}
          ${row("HTTPS", esc(r.https))}${row("Builder", esc(r.builder))}${row("Footer year", esc(r.copyright))}
          ${row("Google Ads tag", esc(r.ads))}${row("Meta pixel", esc(r.pixel))}${row("Analytics", esc(r.analytics))}${row("Social", esc(r.social))}</dl>
        ${r.franchise === "Yes" ? `<dl class="kv">${row("Franchise", "Yes")}</dl>` : ""}
        ${r.lg !== "Not flagged" || r.registry ? `<div class="section-t">Lead-gen check</div><dl class="kv">${row("Flag", esc(r.lg))}${row("State records", r.registry ? esc(r.registry) + (r.registry_entity ? ` <span class="sub">(${esc(r.registry_entity)})</span>` : "") : "")}${row("Evidence", esc(r.lg_ev))}</dl>` : ""}
      </div>`;
    $("#drawer").classList.add("open"); $("#scrim").classList.add("show");
    $("#close").onclick = closeDrawer;
    if (TRACK) outreach(r);
  }

  // ---------- business record: outreach and paid checks ----------
  const daysSince = d => d ? Math.max(0, Math.floor((Date.now() - Date.parse(d + "T12:00:00")) / 864e5)) : null;
  function trackRow(r) {
    const t = (TRACK && TRACK.records[r.id]) || {};
    r.status = t.status || "Not contacted"; r.method = t.method || ""; r.cdate = t.date || "";
    r.history = t.history || [];
    const notes = r.history.filter(h => h.kind === "note");
    r.notes = notes.slice().reverse().map(h => `${h.at.slice(0, 10)}: ${h.text}`).join(" | ");
    const c = t.checks || {};
    r.chk_posts = c.posts || null; r.chk_ads = c.ads || null;
    r.chk_email = c.email && c.email.email === r.email ? c.email : null;   // a check of an older address doesn't count
    r.post_last = r.chk_posts && !r.chk_posts.error ? r.chk_posts.last || "" : null;
    r.ads_last = r.chk_ads && !r.chk_ads.error ? r.chk_ads.last || "" : null;
    r.email_check = r.chk_email ? r.chk_email.result : "";
  }
  function refreshRow(r) { trackRow(r); const i = ROWS.indexOf(r); if (i >= 0) VALUES[i] = F.map(f => f.get(r)); }
  const api = (path, body) => fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(async x => { const d = await x.json().catch(() => ({})); if (!x.ok) throw new Error(d.error || x.status); return d; });
  const getJson = path => fetch(path, { credentials: "same-origin" }).then(x => x.ok ? x.json() : null).catch(() => null);
  const loadTracking = () => getJson("/api/records");

  function outreach(r) {
    const box = $("#outreach"); if (!box) return;
    const when = at => new Date(at).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
    box.innerHTML = `<div class="section-t" style="margin-top:0">Outreach</div>
      <div class="oform">
        <label>Status<select id="o-status">${STATUSES.map(x => `<option ${x === r.status ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
        <label>How<select id="o-method"><option value="">—</option>${METHODS.map(x => `<option ${x === r.method ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
        <label>Last contacted<input type="date" id="o-date" value="${esc(r.cdate)}"></label>
        <span class="o-saved" id="o-saved"></span>
      </div>
      <div class="onote"><textarea id="o-note" rows="2" placeholder="Add a note: who you spoke to, what they said, when to follow up"></textarea><button class="btn" id="o-add">Add note</button></div>
      ${r.history.length ? `<ul class="hist">${r.history.slice().reverse().map(h => `<li class="h-${h.kind}"><span class="sub">${esc(when(h.at))}</span> ${esc(h.text)}</li>`).join("")}</ul>` : ""}`;
    const save = body => {
      $("#o-saved").textContent = "Saving…";
      return api(`/api/records/${encodeURIComponent(r.id)}`, { ...body, name: r.name }).then(rec => {
        TRACK.records[r.id] = { ...(TRACK.records[r.id] || {}), status: rec.status || "Not contacted", method: rec.method || "", date: rec.date || "", history: rec.history || [] };
        refreshRow(r); outreach(r); render(); $("#o-saved").textContent = "Saved";
      }).catch(e => { $("#o-saved").textContent = "Not saved: " + e.message; });
    };
    $("#o-status").onchange = e => save({ status: e.target.value });
    $("#o-method").onchange = e => save({ method: e.target.value });
    $("#o-date").onchange = e => save({ date: e.target.value });
    $("#o-add").onclick = () => { const t = $("#o-note").value.trim(); if (t) save({ note: t }); };
  }

  function checksSection(r) {
    if (!TRACK) return "";
    const row = (k, v) => `<dt>${esc(k)}</dt><dd>${v}</dd>`;
    const on = c => c && c.at ? ` <span class="sub">(checked ${esc(shortDate(c.at.slice(0, 10)))})</span>` : "";
    const posts = !r.chk_posts ? `<span class="sub">Not checked</span>` : r.chk_posts.error ? `Couldn't check${on(r.chk_posts)}`
      : r.post_last ? `${esc(shortDate(r.post_last))} · ${ago(daysSince(r.post_last))}${on(r.chk_posts)}` : `No posts${on(r.chk_posts)}`;
    const ads = !r.website ? `<span class="sub">No website</span>` : !r.chk_ads ? `<span class="sub">Not checked</span>` : r.chk_ads.error ? `Couldn't check${on(r.chk_ads)}`
      : r.ads_last ? `Last seen ${esc(shortDate(r.ads_last))} · ${ago(daysSince(r.ads_last))}; ${fmt(r.chk_ads.n)} ad${r.chk_ads.n === 1 ? "" : "s"} since ${esc(shortDate(r.chk_ads.first))}${r.chk_ads.advertiser ? ` as ${esc(r.chk_ads.advertiser)}` : ""}${on(r.chk_ads)}`
      : `No ads found for ${esc(r.chk_ads.domain || "")}${on(r.chk_ads)}`;
    const email = !r.email ? `<span class="sub">No email</span>` : !r.chk_email ? `<span class="sub">Not checked</span>` : `${esc(r.chk_email.result)} · ${esc(r.email)}${on(r.chk_email)}`;
    return `<div class="section-t">Paid checks</div><dl class="kv">${row("Last profile post", posts)}${row("Google ads", ads)}${row("Email check", email)}</dl>`;
  }

  function reloadTracking() {
    return loadTracking().then(t => { if (t) { TRACK = t; ROWS.forEach(trackRow); VALUES = ROWS.map(x => F.map(f => f.get(x))); } });
  }

  // ---------- paid checks on the businesses showing ----------
  const usd = n => "$" + Number(n || 0).toFixed(2);
  const CHECKS = [
    { k: "posts", label: "Last Google profile post", tip: "The date of the newest post on each business's Google profile (DataForSEO). Answers can take up to 45 minutes." },
    { k: "ads", label: "Google ads", tip: "Whether the website's domain has run Google ads, and when one was last shown (Google's ads library: Search, display, YouTube and Maps ads; not Local Services Ads). One lookup per website." },
    { k: "email", label: "Email check", tip: "Whether each best email can receive mail (MillionVerifier). Needs your MillionVerifier key in Settings." },
  ];
  function runChecks(rows) {
    if (!rows.length) return;
    const items = rows.map(r => ({ run: r._run || state.run, id: r.id }));
    const m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = `<div class="box"><h3>Run paid checks</h3><p>On the <b>${fmt(rows.length)}</b> businesses showing. Businesses already checked are skipped and not charged again.</p>
      <div id="ck-lines" class="cklines muted">Working out the cost…</div>
      <div class="actions"><button class="btn primary" id="ck-go" disabled>Run checks</button><button class="btn" id="ck-cancel">Cancel</button><span class="err" id="ck-err"></span></div></div>`;
    document.body.appendChild(m);
    $("#ck-cancel", m).onclick = () => m.remove();
    let plan = null;
    const picked = () => [...m.querySelectorAll("input[data-k]:checked")].map(i => i.dataset.k);
    const total = () => picked().reduce((s, k) => s + plan.kinds[k].usd, 0);
    const paint = () => {
      const t = total();
      $("#ck-total", m).innerHTML = picked().length ? `Total <b>${usd(t)}</b>. If spending reaches ${usd(Math.max(0.10, 1.5 * t))} it pauses until you click Continue.` : "Pick at least one check.";
      $("#ck-go", m).disabled = !picked().length || !picked().some(k => plan.kinds[k].todo);
    };
    api("/api/checks/plan", { items }).then(p => {
      plan = p;
      $("#ck-lines", m).className = "cklines";
      $("#ck-lines", m).innerHTML = CHECKS.map(c => {
        const x = p.kinds[c.k], off = c.k === "email" && !x.ready;
        const what = c.k === "posts" ? `${fmt(x.todo)} of ${fmt(x.eligible)} not checked yet`
          : c.k === "ads" ? `${fmt(x.todo)} website${x.todo === 1 ? "" : "s"} to look up (${fmt(x.eligible)} businesses have one)`
          : `${fmt(x.todo)} email${x.todo === 1 ? "" : "s"} to check (${fmt(x.eligible)} businesses have one)`;
        return `<label class="ckline ${off ? "off" : ""}"><input type="checkbox" data-k="${c.k}" ${off || !x.todo ? "disabled" : ""}>
          <span><b>${esc(c.label)}</b> <i class="info" tabindex="0" data-tip="${esc(c.tip)}">i</i><br><span class="muted">${off ? `Add your MillionVerifier key in <a href="#/settings">Settings</a> first.` : what}</span></span>
          <span class="num">${off ? "—" : usd(x.usd)}</span></label>`;
      }).join("") + `<div id="ck-total" class="muted" style="margin-top:8px"></div>`;
      m.querySelectorAll("input[data-k]").forEach(i => i.onchange = paint);
      paint();
    }).catch(e => { $("#ck-lines", m).innerHTML = `<span class="err">${esc(e.message)}</span>`; });
    $("#ck-go", m).onclick = () => {
      $("#ck-go", m).disabled = true;
      const label = `${fmt(rows.length)} from ${state.all ? "All businesses" : META.trade + " · " + (META.location || "")}`;
      const kinds = picked();
      api("/api/checks", { items, kinds, label, confirmed: true })
        .then(() => { m.remove(); showCols(kinds.map(k => COLUMNS.find(c => c.check === k).key)); render(); pollJobs(); })
        .catch(e => { $("#ck-go", m).disabled = false; $("#ck-err", m).textContent = e.message; });
    };
  }

  // The check report under the toolbar: progress while it runs, then what it found, with "Show these" to filter the
  // table to the businesses checked together. Results land in the table as they arrive (the check columns turn on).
  const DISMISSED = "prospect-hunter:dismissed-checks";
  const dismissed = () => { try { return JSON.parse(localStorage.getItem(DISMISSED) || "[]"); } catch (e) { return []; } };
  const JOB_IDS = {};
  const jobIds = id => JOB_IDS[id] ? Promise.resolve(JOB_IDS[id]) : getJson(`/api/checks/${id}/ids`).then(d => (JOB_IDS[id] = new Set(d || [])));
  const FACET_OF = { posts: "post", ads: "gads", email: "echeck" };
  let jobTimer = null, jobsWas = {};
  function jobCard(j, ids) {
    const word = { queued: "Waiting to start", running: "Running", paused: "Paused: needs your OK", stopped: "Stopped", failed: "Failed", interrupted: "Not finished", done: "Done" }[j.status] || j.status;
    const live = ["queued", "running"].includes(j.status);
    const rows = ids ? ROWS.filter(r => ids.has(r.id)) : [];
    const lines = j.kinds.map(k => {
      const p = j.progress[k], done = p.total - p.left, label = CHECKS.find(c => c.k === k).label;
      let found = "";
      if (rows.length && done) {
        const f = F.find(x => x.key === FACET_OF[k]), n = new Map();
        rows.forEach(r => { const v = f.get(r); if (v !== "Not checked" && v !== "No website" && v !== "No email") n.set(v, (n.get(v) || 0) + 1); });
        found = f.order.filter(v => n.get(v)).map(v => `${esc(v)} <b>${fmt(n.get(v))}</b>`).join(" · ");
      }
      const wait = live && p.left && k !== "email" && done ? ` · ${fmt(p.left)} waiting on DataForSEO (its normal queue can take up to 45 minutes; already paid for)` : "";
      return `<div class="jline"><span class="jl">${esc(label)}</span><span class="jbar"><i style="width:${p.total ? Math.round(done / p.total * 100) : 100}%"></i></span><span class="muted num">${fmt(done)} of ${fmt(p.total)}${wait}</span>${found ? `<div class="jfound">${found}</div>` : ""}</div>`;
    }).join("");
    const acts = [`<button class="btn" data-jshow="${esc(j.id)}">Show these ${fmt(j.businesses)}</button>`];
    if (live) acts.push(`<button class="btn" data-jstop="${esc(j.id)}">Stop</button>`);
    else if (j.status !== "done") acts.push(`<button class="btn ${j.status === "paused" ? "primary" : ""}" data-jgo="${esc(j.id)}">Continue</button>`);
    if (!live) acts.push(`<button class="btn" data-jhide="${esc(j.id)}" title="Hide this report">×</button>`);
    const when = new Date(j.created).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    return `<div class="job"><div class="jhead"><span class="status ${esc(j.status)}">${esc(word)}</span> <b>Paid checks on ${fmt(j.businesses)} businesses</b>
      <span class="muted">${esc(when)} · ${usd(j.spent_usd)} spent</span><span class="grow"></span>${acts.join("")}</div>${lines}${j.error ? `<div class="err">${esc(j.error)}</div>` : ""}</div>`;
  }
  function pollJobs() {
    clearTimeout(jobTimer);
    if (!TRACK || !$("#jobs")) return;
    getJson("/api/checks").then(js => {
      if (!js || !$("#jobs")) return;
      const hide = new Set(dismissed());
      const show = js.filter(j => !hide.has(j.id) && Date.now() - Date.parse(j.created) < 7 * 864e5).slice(0, 3);
      const changed = js.some(j => jobsWas[j.id] && (jobsWas[j.id].status !== j.status || JSON.stringify(jobsWas[j.id].progress) !== JSON.stringify(j.progress)));
      js.forEach(j => { jobsWas[j.id] = j; });
      Promise.all(show.map(j => jobIds(j.id))).then(idss => {
        const box = $("#jobs"); if (!box) return;
        box.innerHTML = show.map((j, i) => jobCard(j, idss[i])).join("");
        box.querySelectorAll("[data-jstop]").forEach(b => b.onclick = () => api(`/api/checks/${b.dataset.jstop}/stop`, {}).then(pollJobs));
        box.querySelectorAll("[data-jgo]").forEach(b => b.onclick = () => api(`/api/checks/${b.dataset.jgo}/resume`, {}).then(pollJobs).catch(e => alert(e.message)));
        box.querySelectorAll("[data-jhide]").forEach(b => b.onclick = () => { try { localStorage.setItem(DISMISSED, JSON.stringify(dismissed().concat(b.dataset.jhide).slice(-50))); } catch (e) { /* not saved */ } pollJobs(); });
        box.querySelectorAll("[data-jshow]").forEach(b => b.onclick = () => jobIds(b.dataset.jshow).then(ids => {
          state.job = { id: b.dataset.jshow, ids }; state.filters = {}; state.q = ""; $("#q").value = ""; state.inspect = null; state.limit = PAGE; render();
        }));
      });
      const running = js.some(j => ["queued", "running"].includes(j.status));
      if (changed) reloadTracking().then(() => { render(); const d = $("#drawer"); if (d && d.classList.contains("open") && openRow) detail(openRow); });
      jobTimer = setTimeout(pollJobs, running ? 10000 : 60000);
    });
  }

  function closeDrawer() {  // also runs from document listeners after leaving the results, so every element may be gone
    ["#drawer", "aside", ".menu"].forEach(sel => { const el = $(sel); if (el) el.classList.remove("open"); });
    const sc = $("#scrim"); if (sc) sc.classList.remove("show");
  }

  function exportCsv() {
    const cols = ["name", "status", "method", "cdate", "notes", "lg", "agency", "weak", "weak_why", "phone", "email", "email_src", "other_emails", "website", "maps", "city", "state", "zip",
      "rating", "reviews", "last_review", "r12", "activity", "fit", "found", "web", "mentions", "trade_page", "services", "cat", "other_cats",
      "sab", "agency_clients", "agency_site", "speed", "https", "builder", "copyright",
      "ads", "pixel", "analytics", "social", "franchise", "lg", "lg_ev", "claimed", "has_agency", "agency_conf", "agency_how", "photos", "id"].filter(c => TRACK || !["status", "method", "cdate", "notes"].includes(c));
    const q = v => { const s = String(v ?? "").replace(/^[+=\-@]+/, ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const csv = [cols.join(",")].concat(lastShown.map(r => cols.map(c => q(c === "r12" && r.r12 >= 10 ? "10+" : r[c])).join(","))).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `${(state.list || (state.all ? "all-businesses" : state.run)).replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-${lastShown.length}.csv`;
    a.click();
  }

  function saveList() {
    const name = (prompt("Name these filters (saved for this view, in this browser):", state.list || "") || "").trim();
    if (!name) return;
    const all = loadSaved();
    const lists = (all[savedKey()] || []).filter(l => l.name !== name);
    lists.push({ name, filters: clone(state.filters), q: state.q, sort: state.sort, saved: new Date().toISOString() });
    lists.sort((a, b) => a.name.localeCompare(b.name));
    all[savedKey()] = lists;
    if (!storeSaved(all)) { alert("This browser blocked saving. Use Copy link instead."); return; }
    state.list = name; render();
  }

  function setFilters(f) { state.filters = f; state.inspect = null; state.list = null; state.limit = PAGE; render(); }

  function shell() {
    $("#root").className = "";
    $("#root").innerHTML = `<div class="app">
      <aside><div class="side-head"><div class="brand">${esc(META.trade || "")} <small>${esc(META.location || "")}</small></div>
        <div class="presets quick" id="quick"></div></div>
        <div class="side-sec"><h3>Saved filters</h3><div class="saved" id="saved"></div></div>
        <div class="facets" id="facets"></div></aside>
      <main>
        <div class="top"><button class="btn filters-btn" id="openFilters">Filters</button><div class="count" id="count"></div>
          <input class="search" id="q" placeholder="Search name, city, zip, agency, email">
          <button class="btn more-btn" id="moreBtn" aria-label="More actions">⋯</button>
          <div class="secondary" id="secondary">
            <button class="btn" id="clear" title="Remove every filter and show everything the run pulled">Clear all filters</button>
            <button class="btn" id="save">Save filters</button><button class="btn" id="copy">Copy link</button>
            <span class="menu" id="dl"><button class="btn" id="dlbtn">Downloads ▾</button><span class="list">
              ${(META.downloads || []).map(f => `<a href="/api/campaigns/${esc(state.run)}/files/${esc(f)}" download>${esc(f === "businesses.xlsx" ? "Workbook (businesses.xlsx)" : "Everything (all.csv)")}</a>`).join("")}
            </span></span>
            <span class="menu hide-sm" id="colsMenu"><button class="btn" id="colsBtn">Columns ▾</button><div class="list cols" id="colsList"></div></span>
            <button class="btn" id="csv">Export this view</button>
            ${TRACK ? `<button class="btn primary" id="runChecks" data-tip="Paid checks on every business showing (after your filters): last Google profile post, Google ads, email check. You see the cost first; ones already checked are skipped.">Run paid checks</button>` : ""}</div></div>
        <div id="jobs" class="jobs"></div>
        <div class="chips" id="chips"></div>
        <div id="funnel"></div>
        <div id="inspect"></div>
        <div class="table-wrap" id="table"></div>
      </main></div>
      <div class="scrim" id="scrim"></div><div class="drawer" id="drawer"></div>`;
    $("#q").value = state.q;
    $("#moreBtn").onclick = e => { e.stopPropagation(); $(".top").classList.toggle("open-more"); };
    document.addEventListener("click", e => { if (!e.target.closest("#secondary") && !e.target.closest("#moreBtn")) { const t = $(".top"); if (t) t.classList.remove("open-more"); } });
    $("#facets").addEventListener("change", e => {
      const t = e.target; if (t.type !== "checkbox") return;
      const cur = new Set(state.filters[t.dataset.key] || []);
      t.checked ? cur.add(t.value) : cur.delete(t.value);
      state.filters[t.dataset.key] = [...cur];
      if (!cur.size) delete state.filters[t.dataset.key];
      state.limit = PAGE; render();
    });
    const resetFilter = k => { delete state.filters[k]; if (state.inspect === k) state.inspect = null; state.limit = PAGE; render(); };
    $("#facets").addEventListener("click", e => { const b = e.target.closest("button[data-reset]"); if (b) { e.preventDefault(); resetFilter(b.dataset.reset); } });
    $("#funnel").addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.reset) resetFilter(b.dataset.reset);
      if (b.dataset.inspect) { state.inspect = b.dataset.inspect; state.limit = PAGE; render(); $("#table").scrollTop = 0; }
    });
    $("#chips").addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.q) { state.q = ""; $("#q").value = ""; }
      else if (b.dataset.job) state.job = null;
      else if (b.dataset.resetKey) delete state.filters[b.dataset.resetKey];
      else if (b.dataset.chipOff) { const f = { ...state.filters }; const c = CHIPS.find(x => x.key === b.dataset.chipOff); c.set(f, false); if (c.key === "weak") delete f.has_agency;  state.filters = f; }
      else { state.filters[b.dataset.key] = (state.filters[b.dataset.key] || []).filter(v => v !== b.dataset.val); if (!state.filters[b.dataset.key].length) delete state.filters[b.dataset.key]; }
      state.limit = PAGE; render();
    });
    let t; $("#q").addEventListener("input", e => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value; state.limit = PAGE; render(); }, 150); });
    $("#clear").onclick = () => { state.q = ""; $("#q").value = ""; setFilters({}); };
    $("#save").onclick = saveList;
    $("#copy").onclick = () => { navigator.clipboard.writeText(location.href); $("#copy").textContent = "Copied"; setTimeout(() => $("#copy").textContent = "Copy link", 1200); };
    $("#csv").onclick = exportCsv;
    const paintCols = () => {
      const on = new Set(cols().map(c => c.key)), groups = [...new Set(COLUMNS.filter(c => !c.fixed && usable(c)).map(c => c.group))];
      $("#colsList").innerHTML = groups.map(g => `<div class="cg"><div class="cgh">${esc(g)}</div>${COLUMNS.filter(c => c.group === g && usable(c)).map(c =>
        `<label><input type="checkbox" value="${c.key}" ${on.has(c.key) ? "checked" : ""}> ${esc(c.label)}</label>`).join("")}</div>`).join("")
        + `<div class="cfoot"><button class="btn" id="colsReset">Back to the default columns</button></div>`;
    };
    $("#colsBtn").onclick = e => { e.stopPropagation(); paintCols(); $("#colsMenu").classList.toggle("open"); };
    $("#colsList").addEventListener("click", e => e.stopPropagation());
    $("#colsList").addEventListener("change", e => {
      const keys = [...$("#colsList").querySelectorAll("input:checked")].map(i => i.value);
      const hidden = COLUMNS.filter(c => !usable(c) && (savedCols() || []).includes(c.key)).map(c => c.key);  // keep picks for the other view
      storeCols(keys.concat(hidden)); render();
    });
    $("#colsList").addEventListener("click", e => { if (e.target.id === "colsReset") { storeCols(null); paintCols(); render(); } });
    document.addEventListener("click", e => { const m = $("#colsMenu"); if (m && !e.target.closest("#colsMenu")) m.classList.remove("open"); });
    const rc = $("#runChecks"); if (rc) rc.onclick = () => runChecks(lastShown.slice());
    $("#dlbtn").onclick = e => { e.stopPropagation(); $("#dl").classList.toggle("open"); };
    document.addEventListener("click", e => { const dl = $("#dl"); if (dl && !e.target.closest("#dl")) dl.classList.remove("open"); });
    $("#openFilters").onclick = () => { $("aside").classList.add("open"); $("#scrim").classList.add("show"); };
    $("#scrim").onclick = closeDrawer;
    $("#saved").addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      const lists = savedForRun();
      if (b.dataset.open !== undefined) { const l = lists[+b.dataset.open]; state.filters = clone(l.filters); state.q = l.q || ""; $("#q").value = state.q; state.sort = l.sort || "weak"; state.inspect = null; state.list = l.name; state.limit = PAGE; render(); }
      if (b.dataset.del !== undefined) {
        const l = lists[+b.dataset.del];
        if (!confirm(`Delete the saved filters "${l.name}"?`)) return;
        const all = loadSaved(); all[savedKey()] = lists.filter((x, i) => i !== +b.dataset.del); storeSaved(all);
        if (state.list === l.name) state.list = null;
        render();
      }
    });
    $("#quick").addEventListener("click", e => {
      if (e.target.closest("input")) return;
      const b = e.target.closest("button[data-chip]"); if (!b) return;
      const c = CHIPS.find(x => x.key === b.dataset.chip), f = { ...state.filters }, on = !c.on(f);
      if (on && c.key === "real") CHIPS[1].set(f, false);
      if (on && c.key === "lgonly") CHIPS[0].set(f, false);
      if (!on && c.key === "agency") CHIPS[3].set(f, false);
      c.set(f, on);
      if (c.key === "weak") state.sort = on ? "weak" : (state.sort === "weak" ? "weak" : state.sort);
      setFilters(f);
    });
    $("#quick").addEventListener("change", e => {
      if (e.target.id !== "weakMin") return;
      state.weakMin = Math.max(1, Math.min(8, parseInt(e.target.value, 10) || 4));
      if (state.filters.weak) state.filters.weak = weakOpts(state.weakMin);
      state.limit = PAGE; render();
    });
    $("#table").addEventListener("click", e => {
      if (e.target.id === "more") { state.limit += PAGE; render(); return; }
      const th = e.target.closest("th.sortable");
      if (th) { const k = th.dataset.sort; state.sort = state.sort === k ? "-" + k : k; render(); return; }
      if (e.target.closest("select, a")) return;
      const tr = e.target.closest("tr[data-i]"); if (tr) detail(lastShown[+tr.dataset.i]);
    });
    $("#table").addEventListener("change", e => {
      const sel = e.target.closest("select.st-sel"); if (!sel) return;
      const r = ROWS.find(x => x.id === sel.dataset.id); if (!r) return;
      sel.disabled = true;
      api(`/api/records/${encodeURIComponent(r.id)}`, { status: sel.value, name: r.name }).then(rec => {
        TRACK.records[r.id] = { ...(TRACK.records[r.id] || {}), status: rec.status || "Not contacted", method: rec.method || "", date: rec.date || "", history: rec.history || [] };
        refreshRow(r); render();
      }).catch(err => { alert("Not saved: " + err.message); render(); });
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape") closeDrawer(); });
  }

  function load(url, kind, id, enc) {
    $("#root").className = "loading"; $("#root").textContent = "Loading results…";
    const data = fetch(url, { credentials: "same-origin" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    return Promise.all([data, loadTracking()]).then(([d, t]) => {
      META = d.meta; TRACK = t;
      F = FACETS.filter(f => f.key && (!f.only || f.only === kind));
      ROWS = d.rows.map(a => { const o = {}; d.cols.forEach((c, i) => { o[c] = a[i]; }); return o; });
      ROWS.forEach(trackRow);
      VALUES = ROWS.map(r => F.map(f => f.get(r)));
      Object.assign(state, { filters: {}, q: "", sort: "weak", list: null, weakMin: 4 });
      readHash(enc);
      Object.assign(state, kind === "all" ? { run: "", all: true } : { run: id, all: false });
      state.inspect = null; state.limit = PAGE; state.job = null;
      shell(); render(); pollJobs();
    }).catch(() => { $("#root").className = ""; $("#root").innerHTML = `<div class="page"><div class="card">${kind === "all" ? "No finished searches yet." : "This search has no results yet."} <a href="#/">Back to searches</a></div></div>`; });
  }
  const open = (id, enc) => load(`/api/campaigns/${encodeURIComponent(id)}/data`, "run", id, enc);
  const openAll = enc => load("/api/all/data", "all", "", enc);

  return { open, openAll, meta: () => META };
})();
