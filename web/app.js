// Prospect Hunter: home = a new search plus the campaign list; #/c/<id> = that campaign's results.
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = n => (n ?? 0).toLocaleString("en-US");
  const usd = n => "$" + Number(n || 0).toFixed(2);
  const tip = t => `<i class="info" tabindex="0" data-tip="${esc(t)}">i</i>`;
  const api = (path, body) => fetch(path, body === undefined ? { credentials: "same-origin" } : {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }).then(async r => { const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || r.status); return d; });

  const STATES = ["AL", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"];
  const STATUS = { queued: "Queued", running: "Running", done: "Done", failed: "Failed", stopped: "Stopped", interrupted: "Interrupted", stopped_at_budget: "Stopped at budget", needs_niche_confirmation: "Needs trade setup" };

  let CATS = null, TRADES = [], PRESETS = {}, APPSTATE = { campaigns: [], cap_usd: 25 };
  let pollTimer = null;

  // ---------- info tooltips: one shared element, fixed, flipped above when it doesn't fit, clamped 8px inside ----------
  const tipBox = document.createElement("div");
  tipBox.className = "tipbox"; tipBox.setAttribute("role", "tooltip");
  document.body.appendChild(tipBox);
  let tipFor = null;
  function showTip(el) {
    tipFor = el;
    tipBox.textContent = el.dataset.tip || "";
    tipBox.classList.add("show");
    // clamp to the part of the page actually on screen (the visual viewport; on phones it can be smaller than the layout one)
    const vv = window.visualViewport, ox = vv ? vv.offsetLeft : 0, oy = vv ? vv.offsetTop : 0;
    const vw = vv ? vv.width : document.documentElement.clientWidth, vh = vv ? vv.height : document.documentElement.clientHeight;
    const r = el.getBoundingClientRect(), b = tipBox.getBoundingClientRect(), M = 8;
    let left = r.left + r.width / 2 - b.width / 2;
    left = Math.max(ox + M, Math.min(left, ox + vw - b.width - M));
    let top = r.bottom + 6;
    if (top + b.height > oy + vh - M) top = r.top - 6 - b.height;   // flip above
    top = Math.max(oy + M, Math.min(top, oy + vh - b.height - M));
    tipBox.style.left = left + "px"; tipBox.style.top = top + "px";
  }
  function hideTip() { tipFor = null; tipBox.classList.remove("show"); }
  const TIP = ".info, [data-tip]";
  document.addEventListener("mouseover", e => { const el = e.target.closest && e.target.closest(TIP); if (el) showTip(el); });
  document.addEventListener("mouseout", e => { const el = e.target.closest && e.target.closest(TIP); if (el && el === tipFor && !el.contains(e.relatedTarget)) hideTip(); });
  document.addEventListener("focusin", e => { const el = e.target.closest && e.target.closest(TIP); if (el) showTip(el); });
  document.addEventListener("focusout", e => { if (e.target.closest && e.target.closest(TIP)) hideTip(); });
  // touch: a long press on anything with a tip shows it and swallows the click that follows
  let pressTimer = null, longPressed = false;
  document.addEventListener("touchstart", e => {
    const el = e.target.closest && e.target.closest("[data-tip]:not(.info)");
    longPressed = false; clearTimeout(pressTimer);
    if (el) pressTimer = setTimeout(() => { longPressed = true; showTip(el); }, 450);
  }, { passive: true });
  document.addEventListener("touchend", () => clearTimeout(pressTimer), { passive: true });
  document.addEventListener("touchmove", () => clearTimeout(pressTimer), { passive: true });
  document.addEventListener("contextmenu", e => { if (e.target.closest && e.target.closest("[data-tip]")) e.preventDefault(); });
  document.addEventListener("click", e => {
    if (longPressed) { longPressed = false; e.preventDefault(); e.stopPropagation(); return; }
    const el = e.target.closest && e.target.closest(".info");   // tap on an info icon; inside a <summary> it mustn't toggle
    if (el) { e.preventDefault(); e.stopPropagation(); tipFor === el && tipBox.classList.contains("show") ? hideTip() : showTip(el); }
    else hideTip();
  }, true);
  document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip(); });
  document.addEventListener("scroll", hideTip, true);
  window.addEventListener("resize", hideTip);

  // ---------- header: brand, campaign picker (top right), new search ----------
  function header(current) {
    const done = APPSTATE.campaigns.filter(c => c.status === "done");
    $("#hdr").innerHTML = `<div class="hdr"><a class="brand" href="#/" style="text-decoration:none;color:inherit">Prospect Hunter</a><span class="grow"></span>
      ${done.length ? `<select id="pick" aria-label="Open a campaign"><option value="">Open a campaign…</option>${done.map(c => `<option value="${esc(c.id)}" ${c.id === current ? "selected" : ""}>${esc(c.title)}${c.pulled ? ` (${fmt(c.pulled)})` : ""}</option>`).join("")}</select>` : ""}
      <a class="btn ${current ? "" : "primary"}" href="#/">New search</a></div>`;
    const p = $("#pick"); if (p) p.onchange = e => { if (e.target.value) location.hash = `#/c/${e.target.value}/`; };
  }

  // ---------- home ----------
  const form = { mode: "", trade: null, catId: "", catName: "", roots: "", related: [], relChecked: new Set(),
    locType: "radius", place: "", miles: 25, state: "IL", preset: "growth-default", criteria: {}, budget: "", testPage: false };

  function presetCriteria(name) {
    const p = PRESETS[name] || {};
    return { min_reviews: p.min_reviews ?? 10, min_rating: p.min_rating ?? null, max_days_since_last_review: p.max_days_since_last_review ?? null,
      exclude_lead_gen: !!p.exclude_lead_gen, exclude_franchises: !!p.exclude_franchises, registry_check: p.registry_check || "off", service_area: "" };
  }

  function tradeBody() {
    if (form.mode === "saved") return { niche: form.trade.slug };
    if (form.mode === "category") return { category_id: form.catId, roots: form.roots, related_ids: [...form.relChecked] };
    return null;
  }
  function searchBody() {
    const c = form.criteria, crit = {};
    crit.min_reviews = Number(c.min_reviews || 0);
    crit.min_rating = c.min_rating === null || c.min_rating === "" ? null : Number(c.min_rating);
    crit.max_days_since_last_review = c.max_days_since_last_review === null || c.max_days_since_last_review === "" ? null : Number(c.max_days_since_last_review);
    crit.exclude_lead_gen = !!c.exclude_lead_gen; crit.exclude_franchises = !!c.exclude_franchises;
    crit.registry_check = c.registry_check || "off";
    if (c.service_area) crit.service_area = c.service_area;
    const loc = form.locType === "radius" ? { type: "radius", place: form.place, miles: Number(form.miles) } : form.locType === "state" ? { type: "state", state: form.state } : { type: "national" };
    return { trade: tradeBody(), location: loc, criteria: crit, max_pages: form.testPage ? 1 : undefined };
  }

  function home() {
    header("");
    $("#root").className = "";
    $("#root").innerHTML = `<div class="page">
      <div class="card"><h2>New search</h2>
        <div class="grid2">
          <div class="field" style="grid-column:1/-1"><label for="trade">Trade ${tip("Any Google Business Profile category. Saved trades keep the keyword and related categories you set before.")}</label>
            <div class="ac" id="ac"><input type="text" id="trade" autocomplete="off" placeholder="Start typing: pool, roofing, plumber, accountant…" value="${esc(form.catName || (form.trade && form.trade.label) || "")}"><div class="menu-list" id="acList"></div></div></div>
          <div id="tradeBox" style="grid-column:1/-1"></div>
          <div class="field"><span class="flabel">Location</span>
            <div class="seg" id="locType">${[["radius", "Radius"], ["state", "State"], ["national", "Nationwide"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${form.locType === v ? "on" : ""}">${l}</button>`).join("")}</div>
            <div id="locBox" class="row" style="margin-top:6px"></div></div>
          <div class="field"><label for="preset">Criteria ${tip("A preset fills the fields below. Every other filter can be changed for free after the run.")}</label>
            <select id="preset">${Object.entries(PRESETS).map(([k, p]) => `<option value="${esc(k)}" ${form.preset === k ? "selected" : ""}>${esc(p.label || k)}</option>`).join("")}</select></div>
          <div class="field"><label for="minrev">Minimum reviews ${tip("Applied in the paid pull, so it drives the cost. Businesses below it are never pulled.")}</label><input type="number" id="minrev" min="0" step="1"></div>
          <div class="field"><label for="minrating">Minimum rating ${tip("Review dates are only bought for businesses at or above this rating.")}</label>
            <select id="minrating"><option value="">Any</option><option>3.5</option><option>4.0</option><option>4.5</option></select></div>
          <div class="field"><label for="recency">Last review within ${tip("Needs review dates, a paid lookup per business. Off = no review dates bought.")}</label>
            <select id="recency"><option value="">Don't check</option><option value="365">1 year</option><option value="730">2 years</option><option value="1095">3 years</option></select></div>
          <div class="field"><label for="sab">Service area ${tip("Service-area businesses hide their street address on Google.")}</label>
            <select id="sab"><option value="">Any</option><option value="exclude">Storefronts only</option><option value="only">Service-area only</option></select></div>
          <div class="field"><label for="registry">Business registry check ${tip("Checks the state's business registry for listings the lead-gen screen can't decide. A small paid lookup each.")}</label>
            <select id="registry"><option value="off">Off</option><option value="check">Check undecided listings</option></select></div>
          <div class="field"><label for="budget">Budget (USD) ${tip(`The most this search can spend. It stops before going over. Cap: ${usd(APPSTATE.cap_usd)} per search.`)}</label>
            <input type="number" id="budget" min="0" step="0.5" placeholder="e.g. 2" value="${esc(form.budget)}"></div>
          <div class="field"><span class="flabel">Test run ${tip("Pull only the first page (up to 1,000 businesses) of each query.")}</span>
            <label class="row" style="font-weight:400"><input type="checkbox" id="testPage" ${form.testPage ? "checked" : ""}> First page only</label></div>
        </div>
        <div id="estBox" style="margin-top:16px"></div>
        <div class="actions"><button class="btn primary" id="launch">Launch search</button><span id="formErr" class="err"></span></div>
      </div>
      <div class="card clist"><h2>Campaigns</h2><div id="clist"></div></div>
    </div>`;
    bindForm(); renderTradeBox(); renderLoc(); fillCriteria(); campaignsList(); estimateSoon();
  }

  function fillCriteria() {
    const c = form.criteria;
    $("#minrev").value = c.min_reviews ?? 10;
    $("#minrating").value = c.min_rating === null || c.min_rating === undefined ? "" : Number(c.min_rating).toFixed(1);
    $("#recency").value = c.max_days_since_last_review ?? "";
    $("#sab").value = c.service_area || "";
    $("#registry").value = c.registry_check || "off";
  }

  function bindForm() {
    const input = $("#trade"), list = $("#acList"), ac = $("#ac");
    let hi = 0, items = [];
    const show = () => {
      const q = input.value.trim().toLowerCase();
      if (!q) { ac.classList.remove("open"); return; }
      const saved = TRADES.filter(t => t.label.toLowerCase().includes(q)).map(t => ({ kind: "saved", t, label: t.label, sub: "saved trade" }));
      const cats = (CATS || []).filter(c => c.name.toLowerCase().includes(q)).slice(0, 14).map(c => ({ kind: "cat", c, label: c.name, sub: fmt(c.n) + " on Google" }));
      items = saved.concat(cats); hi = 0;
      list.innerHTML = items.length ? items.map((x, i) => `<div data-i="${i}" class="${i === hi ? "hi" : ""}"><span>${esc(x.label)} ${x.kind === "saved" ? '<span class="tag">saved</span>' : ""}</span><small>${esc(x.sub)}</small></div>`).join("") : `<div><small>No Google category matches.</small></div>`;
      ac.classList.add("open");
    };
    const choose = x => {
      ac.classList.remove("open");
      if (!x) return;
      if (x.kind === "saved") { Object.assign(form, { mode: "saved", trade: x.t, catId: x.t.category_id, catName: "" }); input.value = x.t.label; renderTradeBox(); estimateSoon(); return; }
      Object.assign(form, { mode: "category", trade: null, catId: x.c.id, catName: x.c.name });
      input.value = x.c.name;
      api("/api/trade/suggest", { category_id: x.c.id }).then(d => {
        form.roots = d.roots.join(", "); form.related = d.related; form.relChecked = new Set(d.related.filter(r => r.suggested).map(r => r.category_id));
        form.savedForCat = d.saved; renderTradeBox(); estimateSoon();
      }).catch(e => { $("#formErr").textContent = e.message; });
    };
    input.addEventListener("input", () => { form.mode = ""; show(); });
    input.addEventListener("focus", show);
    input.addEventListener("keydown", e => {
      if (!ac.classList.contains("open")) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); hi = Math.max(0, Math.min(items.length - 1, hi + (e.key === "ArrowDown" ? 1 : -1))); list.querySelectorAll("div[data-i]").forEach((d, i) => d.classList.toggle("hi", i === hi)); }
      if (e.key === "Enter") { e.preventDefault(); choose(items[hi]); }
      if (e.key === "Escape") ac.classList.remove("open");
    });
    list.addEventListener("mousedown", e => { const d = e.target.closest("div[data-i]"); if (d) { e.preventDefault(); choose(items[+d.dataset.i]); } });
    document.addEventListener("click", e => { if (!e.target.closest("#ac")) ac.classList.remove("open"); });

    $("#locType").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; form.locType = b.dataset.v; $("#locType").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); renderLoc(); estimateSoon(); });
    $("#preset").onchange = e => { form.preset = e.target.value; form.criteria = presetCriteria(form.preset); fillCriteria(); estimateSoon(); };
    const crit = () => {
      form.criteria = { min_reviews: $("#minrev").value, min_rating: $("#minrating").value, max_days_since_last_review: $("#recency").value,
        exclude_lead_gen: !!form.criteria.exclude_lead_gen, exclude_franchises: false, registry_check: $("#registry").value, service_area: $("#sab").value };
      estimateSoon();
    };
    ["#minrev", "#minrating", "#recency", "#sab", "#registry"].forEach(s => $(s).addEventListener("change", crit));
    $("#minrev").addEventListener("input", crit);
    $("#budget").addEventListener("input", e => { form.budget = e.target.value; renderEstimate(); });
    $("#testPage").onchange = e => { form.testPage = e.target.checked; estimateSoon(); };
    $("#launch").onclick = launch;
  }


  function renderTradeBox() {
    const box = $("#tradeBox"); if (!box) return;
    if (form.mode === "saved") {
      const t = form.trade;
      box.innerHTML = `<div class="muted">Saved trade. Keywords: ${esc(t.keywords.join(", "))} · also searches ${t.related.length} related categories when their listing uses a keyword. <a href="#" id="customize">Change the keywords or categories</a></div>`;
      $("#customize").onclick = e => { e.preventDefault(); api("/api/trade/suggest", { category_id: t.category_id }).then(d => {
        Object.assign(form, { mode: "category", catId: t.category_id, catName: d.name, roots: d.roots.join(", "), related: d.related, relChecked: new Set(t.related) });
        $("#trade").value = d.name; renderTradeBox(); estimateSoon(); }); };
      return;
    }
    if (form.mode !== "category") { box.innerHTML = ""; return; }
    const saved = form.savedForCat || [];
    box.innerHTML = `<div class="grid2">
      <div class="field"><label for="roots">Keywords ${tip("Words people use for this trade, separated by commas. Plurals and endings match too: roofing also matches roof, roofs and roofer; lawyer matches lawyers.")}</label>
        <input type="text" id="roots" value="${esc(form.roots)}">
        ${saved.length ? `<span class="muted">There's a saved trade for this category: <a href="#" id="useSaved">use ${esc(saved[0].label)}</a></span>` : ""}</div>
      <div class="field"><span class="flabel">Also search ${tip("Businesses in these categories are pulled only when their name or description uses the keyword. Their website then decides whether they do the work.")}</span>
        <div class="rel" id="rel">${form.related.length ? form.related.map(r => `<label><input type="checkbox" value="${esc(r.category_id)}" ${form.relChecked.has(r.category_id) ? "checked" : ""}> ${esc(r.category_name)} <small>${fmt(r.businesses)}</small></label>`).join("") : '<span class="muted">No related categories.</span>'}</div></div>
    </div>`;
    const us = $("#useSaved"); if (us) us.onclick = e => { e.preventDefault(); Object.assign(form, { mode: "saved", trade: saved[0] }); $("#trade").value = saved[0].label; renderTradeBox(); estimateSoon(); };
    let t; $("#roots").addEventListener("input", e => { form.roots = e.target.value; clearTimeout(t); t = setTimeout(() => {
      api("/api/trade/related", { category_id: form.catId, roots: form.roots }).then(d => {
        const keep = new Set([...form.relChecked].filter(id => !form.related.some(r => r.category_id === id) || d.related.some(r => r.category_id === id)));
        form.related = d.related; d.related.forEach(r => { if (r.suggested && !form.related.some(x => x.category_id === r.category_id && !x.suggested)) keep.add(r.category_id); });
        form.relChecked = new Set([...keep].filter(id => d.related.some(r => r.category_id === id)));
        $("#rel").innerHTML = form.related.map(r => `<label><input type="checkbox" value="${esc(r.category_id)}" ${form.relChecked.has(r.category_id) ? "checked" : ""}> ${esc(r.category_name)} <small>${fmt(r.businesses)}</small></label>`).join("") || '<span class="muted">No related categories.</span>';
        estimateSoon();
      }).catch(() => {}); }, 300); });
    $("#rel").addEventListener("change", e => { if (e.target.type !== "checkbox") return; e.target.checked ? form.relChecked.add(e.target.value) : form.relChecked.delete(e.target.value); estimateSoon(); });
  }

  function renderLoc() {
    const box = $("#locBox");
    if (form.locType === "radius") {
      box.innerHTML = `<input type="text" id="place" placeholder="City or address, e.g. Naperville, IL" value="${esc(form.place)}" style="flex:1;min-width:180px;padding:8px 10px;border:1px solid var(--line);border-radius:8px">
        <input type="number" id="miles" min="1" max="500" value="${esc(form.miles)}" style="width:80px;padding:8px 10px;border:1px solid var(--line);border-radius:8px" aria-label="Miles"> miles`;
      $("#place").addEventListener("input", e => { form.place = e.target.value; estimateSoon(800); });
      $("#miles").addEventListener("input", e => { form.miles = e.target.value; estimateSoon(); });
    } else if (form.locType === "state") {
      box.innerHTML = `<select id="state" style="padding:8px 10px;border:1px solid var(--line);border-radius:8px">${STATES.map(s => `<option ${s === form.state ? "selected" : ""}>${s}</option>`).join("")}</select>`;
      $("#state").onchange = e => { form.state = e.target.value; estimateSoon(); };
    } else box.innerHTML = `<span class="muted">US lower 48 + DC</span>`;
  }

  let estTimer = null, lastEst = null, estSeq = 0;
  function estimateSoon(ms = 400) { clearTimeout(estTimer); estTimer = setTimeout(runEstimate, ms); }
  function runEstimate() {
    const b = searchBody();
    lastEst = null;
    if (!b.trade) { $("#estBox").innerHTML = `<div class="est muted">Pick a trade to see the cost.</div>`; return; }
    if (b.location.type === "radius" && !b.location.place.trim()) { $("#estBox").innerHTML = `<div class="est muted">Enter a location to see the cost.</div>`; return; }
    const seq = ++estSeq;
    $("#estBox").innerHTML = `<div class="est muted">Estimating…</div>`;
    api("/api/estimate", b).then(d => { if (seq !== estSeq) return; lastEst = d; renderEstimate(); })
      .catch(e => { if (seq === estSeq) $("#estBox").innerHTML = `<div class="est err">${esc(e.message)}</div>`; });
  }
  function renderEstimate() {
    const d = lastEst; if (!d) return;
    const budget = Number(form.budget || 0);
    const warn = budget && budget < d.high ? `<div class="err">The budget is below the high end of the estimate, so the search may stop early. You can raise it and resume later; nothing paid for is lost.</div>` : "";
    const over = budget > d.cap_usd ? `<div class="err">Over the ${usd(d.cap_usd)} per-search cap.</div>` : "";
    $("#estBox").innerHTML = `<div class="est"><div class="row" style="justify-content:space-between"><div><div class="muted">${esc(d.trade)} · ${esc(d.location_label)}</div>
      <div class="total">${usd(d.low)} – ${usd(d.high)} <span class="muted" style="font-size:13px;font-weight:400">likely about ${usd(d.usd)} · about ${fmt(d.rows)} businesses</span></div></div></div>
      <div class="elines">${d.lines.map(l => `<div class="eline"><div class="row" style="justify-content:space-between"><b>${esc(l.stage)}</b><span class="num">${l.usd ? `${usd(l.low)} – ${usd(l.high)}` : "free"}</span></div>${l.usd ? `<div class="muted">${esc(l.detail)}</div>` : ""}</div>`).join("")}</div>
      <div class="muted" style="margin-top:6px">${esc(d.note)}</div>${warn}${over}</div>`;
  }

  function launch() {
    $("#formErr").textContent = "";
    const b = searchBody(), budget = Number(form.budget || 0);
    if (!b.trade) return void ($("#formErr").textContent = "Pick a trade.");
    if (form.mode === "category" && !form.roots.trim()) return void ($("#formErr").textContent = "Enter a keyword.");
    if (!lastEst) return void ($("#formErr").textContent = "Wait for the estimate.");
    if (!(budget > 0)) return void ($("#formErr").textContent = "Set a budget.");
    if (budget > APPSTATE.cap_usd) return void ($("#formErr").textContent = `The cap is ${usd(APPSTATE.cap_usd)} per search.`);
    const m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = `<div class="box"><h3>Launch this search?</h3>
      <p><b>${esc(lastEst.trade)} · ${esc(lastEst.location_label)}</b></p>
      <p>Estimated ${usd(lastEst.low)} – ${usd(lastEst.high)} (likely about ${usd(lastEst.usd)}).<br>It can spend <b>at most ${usd(budget)}</b> and stops before going over.</p>
      <div class="actions"><button class="btn primary" id="go">Spend up to ${usd(budget)}</button><button class="btn" id="cancel">Cancel</button></div></div>`;
    document.body.appendChild(m);
    $("#cancel", m).onclick = () => m.remove();
    $("#go", m).onclick = () => {
      $("#go", m).disabled = true;
      api("/api/campaigns", { ...b, budget_usd: budget, confirmed: true, estimate: { usd: lastEst.usd, low: lastEst.low, high: lastEst.high, rows: lastEst.rows } })
        .then(() => { m.remove(); refresh(); })
        .catch(e => { m.remove(); $("#formErr").textContent = e.message; });
    };
  }

  // ---------- campaign list ----------
  const openLogs = new Set();
  function campaignsList() {
    const box = $("#clist"); if (!box) return;
    const cs = APPSTATE.campaigns;
    if (!cs.length) { box.innerHTML = `<div class="muted">No campaigns yet.</div>`; return; }
    box.innerHTML = `<table><thead><tr><th>Search</th><th>Status</th><th>Spent / budget</th><th>Businesses</th><th></th></tr></thead><tbody>${cs.map(c => {
      const pct = c.status === "done" ? 100 : Math.round((c.stage_n || 0) / 8 * 100);
      const prog = ["running", "queued"].includes(c.status) ? `<div class="bar"><i style="width:${pct}%"></i></div><div class="muted">${esc(c.status === "queued" ? (c.queued_position ? `Waiting (#${c.queued_position} in line)` : "Waiting") : `${c.stage_n || 0}/8 ${c.stage || ""}`)}</div>` : "";
      const acts = [];
      if (c.status === "done") acts.push(`<a class="btn primary" href="#/c/${esc(c.id)}/">Open results</a>`, `<button class="btn" data-rerun="${esc(c.id)}" data-tip="Runs the analysis again on the data this campaign already paid for, with the latest improvements. Free: no paid calls. Replaces the current results.">Re-run free</button>`);
      if (["running", "queued"].includes(c.status)) acts.push(`<button class="btn" data-stop="${esc(c.id)}">Stop</button>`);
      if (["stopped", "failed", "interrupted", "stopped_at_budget"].includes(c.status) && !c.imported) acts.push(`<button class="btn" data-resume="${esc(c.id)}">Resume</button>`);
      if (!c.imported) acts.push(`<button class="btn" data-log="${esc(c.id)}">${openLogs.has(c.id) ? "Hide log" : "Log"}</button>`);
      return `<tr><td><b>${esc(c.title)}</b><div class="muted">${esc((c.created || "").replace("T", " "))}</div></td>
        <td><span class="status ${esc(c.status)}">${esc(STATUS[c.status] || c.status)}</span>${prog}${c.error ? `<div class="err" style="max-width:320px">${esc(c.error)}</div>` : ""}</td>
        <td class="num">${usd(c.spent_usd)}${c.budget_usd ? ` / ${usd(c.budget_usd)}` : ""}</td>
        <td class="num">${c.pulled != null ? `${fmt(c.pulled)} businesses${c.with_agency != null ? `<div class="muted">${fmt(c.with_agency)} with an agency</div>` : ""}` : ""}</td>
        <td><div class="row">${acts.join("")}</div>${openLogs.has(c.id) ? `<div class="logbox" id="log-${esc(c.id)}">Loading…</div>` : ""}</td></tr>`;
    }).join("")}</tbody></table>`;
    box.querySelectorAll("[data-stop]").forEach(b => b.onclick = () => api(`/api/campaigns/${b.dataset.stop}/stop`, {}).then(refresh).catch(e => alert(e.message)));
    box.querySelectorAll("[data-resume]").forEach(b => b.onclick = () => api(`/api/campaigns/${b.dataset.resume}/resume`, {}).then(refresh).catch(e => alert(e.message)));
    box.querySelectorAll("[data-rerun]").forEach(b => b.onclick = () => api(`/api/campaigns/${b.dataset.rerun}/rerun`, {}).then(refresh).catch(e => alert(e.message)));
    box.querySelectorAll("[data-log]").forEach(b => b.onclick = () => { const id = b.dataset.log; openLogs.has(id) ? openLogs.delete(id) : openLogs.add(id); campaignsList(); });
    openLogs.forEach(id => fetch(`/api/campaigns/${id}/log`, { credentials: "same-origin" }).then(r => r.text()).then(t => { const el = document.getElementById("log-" + id); if (el) { el.textContent = t || "(empty)"; el.scrollTop = el.scrollHeight; } }));
  }

  function refresh() {
    return api("/api/state").then(s => {
      APPSTATE = s;
      if (route().view === "home") { campaignsList(); header(""); }
      const busy = s.campaigns.some(c => ["running", "queued"].includes(c.status));
      clearTimeout(pollTimer); pollTimer = setTimeout(refresh, busy ? 2000 : 15000);
    }).catch(() => { clearTimeout(pollTimer); pollTimer = setTimeout(refresh, 5000); });
  }

  // ---------- routing ----------
  function route() {
    const m = location.hash.match(/^#\/c\/([a-z0-9-]+)\/?(.*)$/);
    return m ? { view: "campaign", id: m[1], enc: m[2] } : { view: "home" };
  }
  let lastRoute = "";
  function go() {
    const r = route();
    const key = r.view === "campaign" ? "c:" + r.id : "home";
    if (key === lastRoute) return;  // the viewer rewrites its own state into the hash
    lastRoute = key;
    if (r.view === "campaign") { header(r.id); PHViewer.open(r.id, r.enc); }
    else home();
  }
  window.addEventListener("hashchange", go);

  Promise.all([api("/api/categories"), api("/api/trades"), api("/api/presets"), api("/api/state")]).then(([c, t, p, s]) => {
    CATS = c.sort((a, b) => b.n - a.n); TRADES = t; PRESETS = p; APPSTATE = s;
    form.criteria = presetCriteria(form.preset);
    go(); refresh();
  }).catch(e => { $("#root").textContent = "Couldn't load: " + e.message; });
})();
