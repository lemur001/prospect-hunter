// Prospect Hunter results viewer: every business a campaign pulled, filtered in the browser. Nothing is deleted at pull time; each
// filter is a view, the funnel shows what each one removes and why, and saved lists are named filter sets.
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

  const FACETS = [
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
    { key: "last_review", label: "Last review", open: true, help: () => "\"Not checked\" = no review dates were bought for this business yet.",
      get: r => bucket(r.days, [91, 366, 731, 1096], ["Last 90 days", "3 to 12 months ago", "1 to 2 years ago", "2 to 3 years ago", "Over 3 years ago"], "Not checked"),
      order: ["Last 90 days", "3 to 12 months ago", "1 to 2 years ago", "2 to 3 years ago", "Over 3 years ago", "Not checked"] },
    { key: "reviews", label: "Total Google reviews", get: r => bucket(r.reviews, [10, 25, 50, 100, 250], ["Under 10", "10 to 24", "25 to 49", "50 to 99", "100 to 249", "250+"], "Under 10"),
      order: ["Under 10", "10 to 24", "25 to 49", "50 to 99", "100 to 249", "250+"] },
    { key: "r12", label: "Reviews in the last 12 months", help: () => "Counted from the 10 newest reviews, so 10+ means at least 10.",
      get: r => r.r12 === null ? "Not checked" : r.r12 >= 10 ? "10+" : r.r12 >= 5 ? "5 to 9" : r.r12 >= 2 ? "2 to 4" : r.r12 === 1 ? "1" : "0",
      order: ["10+", "5 to 9", "2 to 4", "1", "0", "Not checked"] },
    { key: "lg", label: "Lead-gen screen", open: true, help: () => "Pick only \"Lead-gen (removed)\" to see the lead-gen listings themselves.",
      get: r => r.lg, order: ["Not flagged", "Check by hand", "Lead-gen (removed)"] },
    { key: "sab", label: "Service area", help: () => "Service-area businesses hide their street address on Google.", get: r => short(r.sab), order: ["Storefront", "Service-area"] },
    { key: "franchise", label: "Franchise location", get: r => r.franchise, order: ["No", "Yes"] },
    { key: "state", label: "State", get: r => r.state || "Unknown", searchable: true, alpha: true },
    { key: "cat", label: "Primary Google category", get: r => r.cat, searchable: true, sortByCount: true },
    { key: "claimed", label: "Profile claimed", get: r => r.claimed, order: ["Yes", "No", "Not checked"] },
    { key: "email_kind", label: "Email found", get: r => r.email_src.startsWith("website, own") || r.email_src.startsWith("listing, own") ? "Own domain"
      : r.email_src.includes("personal") ? "Personal (Gmail etc.)" : r.email ? "Other domain (check)" : "No email",
      order: ["Own domain", "Personal (Gmail etc.)", "Other domain (check)", "No email"] },
    { key: "phone", label: "Phone", get: r => r.phone ? "Has phone" : "No phone", order: ["Has phone", "No phone"] },
    { key: "tier", label: "Priority tier", help: () => `1 = the website sells it but it isn't their primary Google category. 2 = other businesses without it as primary. 3 = already primary.`,
      get: r => "Tier " + r.tier, order: ["Tier 1", "Tier 2", "Tier 3"] },
    { key: "has_agency", label: "Agency found", help: () => "From a footer credit, an agency platform's code, or tracking IDs shared with the agency's other clients.",
      get: r => r.has_agency, order: ["Yes", "No"] },
    { key: "weak", label: "Weak presence score", help: () => "Points for a weak website (down, no HTTPS, slow, no analytics, no ad tracking, old footer, thin trade content, DIY builder) and a weak Google profile (few reviews for this campaign, under 4.3 stars, no review in a year, under 10 photos, no description, no hours, trade not primary, unclaimed).",
      get: r => r.weak >= 8 ? "8+" : String(r.weak), order: ["8+", "7", "6", "5", "4", "3", "2", "1", "0"] },
    { key: "agency_type", label: "Agency type", get: r => r.agency_type, sortByCount: true },
    { key: "agency_size", label: "Agency's clients in this campaign", get: r => !r.agency ? "No agency identified" : r.agency_clients <= 2 ? "1 to 2" : r.agency_clients <= 9 ? "3 to 9" : "10+",
      order: ["1 to 2", "3 to 9", "10+", "No agency identified"] },
    { key: "agency", label: "Agency", get: r => r.agency || "(none identified)", searchable: true, sortByCount: true },
    { key: "ads", label: "Google Ads tag on site", get: r => r.ads, order: ["Yes", "No", "Not checked"] },
    { key: "pixel", label: "Meta pixel on site", get: r => r.pixel, order: ["Yes", "No", "Not checked"] },
    { key: "analytics", label: "Google Analytics on site", get: r => r.analytics, order: ["Yes", "No", "Not checked"] },
    { key: "social", label: "Social links on site", get: r => r.social, order: ["Facebook + Instagram", "Facebook only", "Instagram only", "Neither", "Not checked"] },
    { key: "speed", label: "Homepage speed", get: r => bucket(r.speed, [1, 3], ["Under 1s", "1 to 3s", "Over 3s"], "Not measured"), order: ["Under 1s", "1 to 3s", "Over 3s", "Not measured"] },
    { key: "https", label: "Secure (HTTPS)", get: r => r.https === "Yes" ? "Yes" : r.https === "No" ? "No (Not secure)" : "Not checked", order: ["Yes", "No (Not secure)", "Not checked"] },
    { key: "builder", label: "Site builder", get: r => r.builder || "Not detected / not checked", sortByCount: true },
  ];
  const F = FACETS.filter(f => f.key);

  // Quick filters: toggle chips that write ordinary facet filters, so the funnel and saved lists see them.
  const LG_REAL = ["Not flagged"], LG_ONLY = ["Lead-gen (removed)"];
  const weakOpts = min => F.find(f => f.key === "weak").order.filter(o => parseInt(o, 10) >= min);
  const same = (a, b) => !!a && a.length === b.length && b.every(x => a.includes(x));
  const CHIPS = [
    { key: "real", label: "Not lead gen", tip: "Real businesses only: hides lead-gen listings and the ones marked check by hand.",
      on: f => same(f.lg, LG_REAL), set: (f, on) => { on ? f.lg = LG_REAL.slice() : delete f.lg; } },
    { key: "lgonly", label: "Lead gen only", tip: "Only the listings the lead-gen screen flagged as lead generation.",
      on: f => same(f.lg, LG_ONLY), set: (f, on) => { on ? f.lg = LG_ONLY.slice() : delete f.lg; } },
    { key: "agency", label: "Has an agency", tip: "An agency was identified from a footer credit, an agency platform's code, or tracking IDs shared with its other clients.",
      on: f => same(f.has_agency, ["Yes"]), set: (f, on) => { on ? f.has_agency = ["Yes"] : delete f.has_agency; } },
    { key: "weak", label: "Weak agency work", tip: () => `Has an agency, and a weak presence score of ${state.weakMin} or more. One point each: no HTTPS, homepage over 3s, no analytics, no ad tracking, footer year 2023 or older, thin trade content, DIY site builder, under half this campaign's median reviews, under 4.3 stars, no review in a year, under 10 photos, no profile description, no hours, trade not the primary category, unclaimed profile. Two points: no website, or site down or a broken link.`,
      on: f => same(f.has_agency, ["Yes"]) && same(f.weak, weakOpts(state.weakMin)),
      set: (f, on) => { if (on) { f.has_agency = ["Yes"]; f.weak = weakOpts(state.weakMin); } else delete f.weak; } },
  ];

  const COLUMNS = [
    { key: "tier", label: "Tier", sort: r => r.tier * 1000 - r.score },
    { key: "name", label: "Business", sort: r => r.name.toLowerCase(), cls: "name-c" },
    { key: "agency", label: "Agency", sort: r => (r.has_agency === "Yes" ? r.agency : "~").toLowerCase(), cls: "hide-sm agency-c" },
    { key: "weak", label: "Weak presence", sort: r => -r.weak, cls: "hide-sm weak-c" },
    { key: "rating", label: "Rating", sort: r => -(r.rating || 0) * 100000 - r.reviews },
    { key: "last", label: "Last review", sort: r => r.days === null ? 1e9 : r.days, cls: "hide-sm" },
    { key: "trade", label: "Website", sort: r => LEVELS.indexOf(r.web), cls: "hide-sm" },
    { key: "contact", label: "Contact", sort: r => (r.email ? 0 : 1), cls: "contact-c hide-sm" },
  ];

  const PAGE = 200;
  const SAVED_KEY = "prospect-hunter:saved-lists";
  let RUNS = [], ROWS = [], VALUES = [], DOWNLOADS = [];
  let state = { run: "", filters: {}, q: "", sort: "tier", limit: PAGE, inspect: null, list: null, weakMin: 4 };
  const $ = (sel, el = document) => el.querySelector(sel);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = n => n.toLocaleString("en-US");
  const clone = o => JSON.parse(JSON.stringify(o));

  // ---------- saved lists (this browser) ----------
  function loadSaved() { try { return JSON.parse(localStorage.getItem(SAVED_KEY) || "{}"); } catch (e) { return {}; } }
  function storeSaved(all) { try { localStorage.setItem(SAVED_KEY, JSON.stringify(all)); return true; } catch (e) { return false; } }
  function savedForRun() { return (loadSaved()[state.run] || []); }

  // ---------- link state ----------
  function readHash(enc) {
    try {
      if (enc) { const s = JSON.parse(decodeURIComponent(enc)); Object.assign(state, { filters: s.filters || {}, q: s.q || "", sort: s.sort || "tier", list: s.list || null, weakMin: s.weakMin || 4 }); return true; }
    } catch (e) { /* ignore a malformed link */ }
    return false;
  }
  function writeHash() {
    const s = JSON.stringify({ filters: state.filters, q: state.q, sort: state.sort, list: state.list, weakMin: state.weakMin });
    history.replaceState(null, "", `#/c/${state.run}/` + encodeURIComponent(s));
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
      if (!searchHit(r, q)) continue;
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
      if (!searchHit(ROWS[i], q)) continue;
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
    box.innerHTML = FACETS.map(f => {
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
          ${f.searchable ? `<input class="opt-search" data-key="${f.key}" placeholder="Search ${esc(f.label.toLowerCase())}" value="${esc(searches[f.key] || "")}">` : ""}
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
    if (state.q) parts.push(`<span class="chip">Search: <b>${esc(state.q)}</b><button data-q="1" title="Remove">×</button></span>`);
    $("#chips").innerHTML = parts.length ? parts.join("") : `<span class="hint">No filters: everything this campaign pulled. Lead-gen listings are tagged.</span>`;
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
        <span class="lbl"><b>${esc(s.f.label)}</b>: keeping ${esc(s.sel.join(", "))}<span class="sub">${s.removed.length ? "Removed: " + top : "Removes nothing after the filters above it."}</span></span>
        <span class="n">${fmt(left)} left</span>
        <span class="acts">${s.removed.length ? `<button data-inspect="${s.f.key}">Show these</button>` : ""}<button data-reset="${s.f.key}">Reset</button></span>`;
    }).join("");
    box.innerHTML = `<details class="funnel" ${wasOpen ? "open" : ""}><summary><span class="caret">▸</span> What's filtered out and why
      <span class="sub">${steps.length ? `${fmt(start)} businesses → ${steps.length} filter${steps.length > 1 ? "s" : ""} → ${fmt(left)}` : "no filters on"}</span></summary>
      ${steps.length ? `<div class="steps"><span class="n">${fmt(start)}</span><span class="lbl"><b>Pulled by this run</b>${state.q ? " (matching the search)" : ""}</span><span></span><span></span>${lines}
      <span class="n total">${fmt(left)}</span><span class="lbl total">On the list</span><span class="total"></span><span class="total"></span></div>` : ""}
    </details>`;
    box.querySelector("details").addEventListener("toggle", e => { box.dataset.open = e.target.open ? "1" : "0"; });
    return steps;
  }

  function lvlTag(w) {
    const i = LEVELS.indexOf(w);
    const cls = i === 0 ? "s" : i === 1 ? "l" : i === 2 ? "w" : i === 3 ? "n" : "u";
    return `<span class="lvl ${cls}">${esc(short(w || "No website"))}</span>`;
  }

  const ago = d => d < 31 ? `${d} days ago` : d < 365 ? `${Math.round(d / 30.4)} months ago` : `${(d / 365).toFixed(1).replace(/\.0$/, "")} years ago`;

  function cell(r, c) {
    switch (c.key) {
      case "tier": return `<span class="tier t${r.tier}">${r.tier}</span><div class="sub num">${r.score}</div>`;
      case "score": return `<span class="num">${r.score}</span>`;
      case "name": return `<div class="nm">${esc(r.name)}</div><div class="sub">${esc([[r.city, r.state].filter(Boolean).join(", "), r.cat].filter(Boolean).join(" · "))}</div>`
        + (r.lg !== "Not flagged" ? `<span class="lgtag ${r.lg === "Check by hand" ? "c" : ""}">${esc(r.lg)}</span>` : "")
        + `<div class="sub mob-only">${r.has_agency === "Yes" ? esc(r.agency) + " · " : ""}weak ${r.weak}${r.weak_why ? ": " + esc(r.weak_why.split(" · ").slice(0, 2).join(" · ")) : ""}</div>`;
      case "rating": return `<span class="num">${r.rating ? r.rating.toFixed(1) + " ★" : ""}</span><div class="sub num">${fmt(r.reviews)} reviews</div>`;
      case "reviews": return `<span class="num">${fmt(r.reviews)}</span>`;
      case "last": return r.days === null ? `<span class="sub">Not checked</span>` : `<span class="num">${ago(r.days)}</span><div class="sub num">${r.r12 >= 10 ? "10+" : r.r12} in 12 mo</div>`;
      case "trade": return lvlTag(r.web);
      case "agency": return r.has_agency === "Yes" ? `<div class="ell" title="${esc(r.agency + " · " + r.agency_type)}">${esc(r.agency)}</div><div class="sub">${r.agency_clients} in this campaign</div>` : r.agency ? `<div class="ell sub" title="${esc(r.agency_how)}">${esc(r.agency)} (unsure)</div>` : `<span class="sub">None found</span>`;
      case "contact": return `<div class="num">${esc(r.phone)}</div><div class="sub ell" title="${esc(r.email)}">${esc(r.email)}</div>`;
      case "weak": return r.weak ? `<b class="num">${r.weak}</b> <span class="sub wrap">${esc(r.weak_why.split(" · ").slice(0, 3).join(" · "))}</span>` : `<span class="sub">0</span>`;
    }
    return "";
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
    const dir = state.sort.startsWith("-") ? -1 : 1;
    rows.sort((a, b) => {
      const x = col.sort(a), y = col.sort(b);
      if (x < y) return -dir; if (x > y) return dir;
      return (a.tier - b.tier) || (b.score - a.score) || (b.reviews - a.reviews);
    });
    lastShown = rows;
    $("#count").innerHTML = `${fmt(matched.length)}<small>of ${fmt(ROWS.length)} businesses</small>`;
    renderFacets(counts);
    renderChips();
    renderQuick();
    renderSaved();
    const head = COLUMNS.map(c => `<th class="${c.sort ? "sortable" : ""} ${c.cls || ""}" data-sort="${c.key}">${esc(c.label)} ${state.sort.replace(/^-/, "") === c.key ? `<span class="dir">${dir > 0 ? "▲" : "▼"}</span>` : ""}</th>`).join("");
    const body = rows.slice(0, state.limit).map((r, i) => `<tr data-i="${i}">${COLUMNS.map(c => `<td class="${c.cls || ""}">${cell(r, c)}</td>`).join("")}</tr>`).join("");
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
    $("#saved").innerHTML = lists.length ? lists.map((l, i) => `<div class="item"><button class="open ${state.list === l.name ? "cur" : ""}" data-open="${i}" title="${esc(l.name)}">${esc(l.name)}</button><button class="del" data-del="${i}" title="Delete this list">×</button></div>`).join("")
      : `<div class="none">None yet. Set filters, then "Save list".</div>`;
  }

  function detail(r) {
    const row = (k, v) => v === "" || v === null || v === undefined ? "" : `<dt>${esc(k)}</dt><dd>${v}</dd>`;
    const link = (u, t) => u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t || u)}</a>` : "";
    $("#drawer").innerHTML = `<header><div><h2>${esc(r.name)}</h2><div class="sub">${esc([[r.city, r.state].filter(Boolean).join(", "), "Tier " + r.tier, "score " + r.score].filter(Boolean).join(" · "))}</div></div><button class="btn" id="close">Close</button></header>
      <div class="body">
        <div class="whybox">${esc(r.why || "No growth gaps found.")}</div>
        <div class="section-t">Agency and weak presence</div><dl class="kv">
          ${row("Agency", r.agency ? esc(r.agency) + ` <span class="sub">(${esc(r.agency_type)}, ${r.agency_clients} in this campaign${r.has_agency === "Yes" ? "" : ", unsure"})</span>` : "None found")}
          ${row("How we know", esc(r.agency_how))}${row("Agency site", r.agency_site ? link("https://" + r.agency_site, r.agency_site) : "")}
          ${row("Weak presence", `<b>${r.weak}</b>${r.weak_why ? " · " + esc(r.weak_why) : ""}`)}${row("Photos on profile", r.photos)}</dl>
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
        <div class="section-t">Website</div><dl class="kv">
          ${row("Homepage speed", r.speed !== null ? r.speed.toFixed(2) + "s" : "")}
          ${row("HTTPS", esc(r.https))}${row("Builder", esc(r.builder))}${row("Footer year", esc(r.copyright))}
          ${row("Google Ads tag", esc(r.ads))}${row("Meta pixel", esc(r.pixel))}${row("Analytics", esc(r.analytics))}${row("Social", esc(r.social))}</dl>
        ${r.franchise === "Yes" ? `<dl class="kv">${row("Franchise", "Yes")}</dl>` : ""}
        ${r.lg !== "Not flagged" ? `<div class="section-t">Lead-gen screen</div><dl class="kv">${row("Flag", esc(r.lg))}${row("Evidence", esc(r.lg_ev))}</dl>` : ""}
      </div>`;
    $("#drawer").classList.add("open"); $("#scrim").classList.add("show");
    $("#close").onclick = closeDrawer;
  }
  function closeDrawer() { $("#drawer").classList.remove("open"); $("#scrim").classList.remove("show"); $("aside").classList.remove("open"); $(".menu") && $(".menu").classList.remove("open"); }

  function exportCsv() {
    const cols = ["tier", "score", "why", "agency", "weak", "weak_why", "name", "phone", "email", "email_src", "other_emails", "website", "maps", "city", "state", "zip",
      "rating", "reviews", "last_review", "r12", "activity", "fit", "found", "web", "mentions", "trade_page", "services", "cat", "other_cats",
      "sab", "agency_type", "agency_clients", "agency_site", "speed", "https", "builder", "copyright",
      "ads", "pixel", "analytics", "social", "franchise", "lg", "lg_ev", "claimed", "has_agency", "agency_conf", "agency_how", "photos", "id"];
    const q = v => { const s = String(v ?? "").replace(/^[+=\-@]+/, ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const csv = [cols.join(",")].concat(lastShown.map(r => cols.map(c => q(c === "r12" && r.r12 >= 10 ? "10+" : r[c])).join(","))).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `${(state.list || state.run).replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-${lastShown.length}.csv`;
    a.click();
  }

  function saveList() {
    const name = (prompt("Name this list (it saves these filters for this run, in this browser):", state.list || "") || "").trim();
    if (!name) return;
    const all = loadSaved();
    const lists = (all[state.run] || []).filter(l => l.name !== name);
    lists.push({ name, filters: clone(state.filters), q: state.q, sort: state.sort, saved: new Date().toISOString() });
    lists.sort((a, b) => a.name.localeCompare(b.name));
    all[state.run] = lists;
    if (!storeSaved(all)) { alert("This browser blocked saving. Use Copy link instead."); return; }
    state.list = name; render();
  }

  function setFilters(f) { state.filters = f; state.inspect = null; state.list = null; state.limit = PAGE; render(); }

  function shell() {
    $("#root").className = "";
    $("#root").innerHTML = `<div class="app">
      <aside><div class="side-head"><div class="brand">${esc(META.trade || "")} <small>${esc(META.location || "")}</small></div>
        <div class="presets quick" id="quick"></div></div>
        <div class="side-sec"><h3>Saved lists</h3><div class="saved" id="saved"></div></div>
        <div class="facets" id="facets"></div></aside>
      <main>
        <div class="top"><button class="btn filters-btn" id="openFilters">Filters</button><div class="count" id="count"></div>
          <input class="search" id="q" placeholder="Search name, city, zip, agency, email">
          <button class="btn more-btn" id="moreBtn" aria-label="More actions">⋯</button>
          <div class="secondary" id="secondary">
            <button class="btn" id="clear" title="Remove every filter and show everything the run pulled">Clear all filters</button>
            <button class="btn" id="save">Save list</button><button class="btn" id="copy">Copy link</button>
            <span class="menu" id="dl"><button class="btn" id="dlbtn">Downloads ▾</button><span class="list">
              ${(META.downloads || []).map(f => `<a href="/api/campaigns/${esc(state.run)}/files/${esc(f)}" download>${esc(f === "prospects.xlsx" ? "Workbook (prospects.xlsx)" : f === "all.csv" ? "Everything (all.csv)" : "Filtered by the search settings (prospects.csv)")}</a>`).join("")}
            </span></span>
            <button class="btn primary" id="csv">Export this view</button></div></div>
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
      else if (b.dataset.resetKey) delete state.filters[b.dataset.resetKey];
      else if (b.dataset.chipOff) { const f = { ...state.filters }; const c = CHIPS.find(x => x.key === b.dataset.chipOff); c.set(f, false); if (c.key === "weak") delete f.has_agency; if (state.sort === "weak") state.sort = "tier"; state.filters = f; }
      else { state.filters[b.dataset.key] = (state.filters[b.dataset.key] || []).filter(v => v !== b.dataset.val); if (!state.filters[b.dataset.key].length) delete state.filters[b.dataset.key]; }
      state.limit = PAGE; render();
    });
    let t; $("#q").addEventListener("input", e => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value; state.limit = PAGE; render(); }, 150); });
    $("#clear").onclick = () => { state.q = ""; $("#q").value = ""; setFilters({}); };
    $("#save").onclick = saveList;
    $("#copy").onclick = () => { navigator.clipboard.writeText(location.href); $("#copy").textContent = "Copied"; setTimeout(() => $("#copy").textContent = "Copy link", 1200); };
    $("#csv").onclick = exportCsv;
    $("#dlbtn").onclick = e => { e.stopPropagation(); $("#dl").classList.toggle("open"); };
    document.addEventListener("click", e => { if (!e.target.closest("#dl")) $("#dl").classList.remove("open"); });
    $("#openFilters").onclick = () => { $("aside").classList.add("open"); $("#scrim").classList.add("show"); };
    $("#scrim").onclick = closeDrawer;
    $("#saved").addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      const lists = savedForRun();
      if (b.dataset.open !== undefined) { const l = lists[+b.dataset.open]; state.filters = clone(l.filters); state.q = l.q || ""; $("#q").value = state.q; state.sort = l.sort || "tier"; state.inspect = null; state.list = l.name; state.limit = PAGE; render(); }
      if (b.dataset.del !== undefined) {
        const l = lists[+b.dataset.del];
        if (!confirm(`Delete the saved list "${l.name}"?`)) return;
        const all = loadSaved(); all[state.run] = lists.filter((x, i) => i !== +b.dataset.del); storeSaved(all);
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
      if (c.key === "weak") state.sort = on ? "weak" : (state.sort === "weak" ? "tier" : state.sort);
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
      const tr = e.target.closest("tr[data-i]"); if (tr) detail(lastShown[+tr.dataset.i]);
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape") closeDrawer(); });
  }

  function open(id, enc) {
    $("#root").className = "loading"; $("#root").textContent = "Loading results…";
    return fetch(`/api/campaigns/${encodeURIComponent(id)}/data`, { credentials: "same-origin" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => {
      META = d.meta;
      ROWS = d.rows.map(a => { const o = {}; d.cols.forEach((c, i) => { o[c] = a[i]; }); return o; });
      VALUES = ROWS.map(r => F.map(f => f.get(r)));
      Object.assign(state, { filters: {}, q: "", sort: "tier", list: null, weakMin: 4 });
      readHash(enc);
      state.run = id; state.inspect = null; state.limit = PAGE;
      shell(); render();
    }).catch(() => { $("#root").className = ""; $("#root").innerHTML = `<div class="page"><div class="card">This campaign has no results yet. <a href="#/">Back to campaigns</a></div></div>`; });
  }

  return { open, meta: () => META };
})();
