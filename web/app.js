// Prospect Hunter: home = a new search plus the campaign list; #/c/<id> = that campaign's results;
// #/all = every search merged into one list of businesses (same viewer); #/settings = API keys.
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
  const STATUS = { queued: "Queued", running: "Running", done: "Done", failed: "Failed", stopped: "Stopped", interrupted: "Interrupted", stopped_at_budget: "Paused: needs your OK", paused: "Paused: needs your OK", needs_niche_confirmation: "Needs trade setup" };

  let CATS = null, TRADES = [], APPSTATE = { campaigns: [] };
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
      ${done.length ? `<select id="pick" aria-label="Open a search"><option value="">Open a search…</option>${done.map(c => `<option value="${esc(c.id)}" ${c.id === current ? "selected" : ""}>${esc(c.title)}${c.pulled ? ` (${fmt(c.pulled)})` : ""}</option>`).join("")}</select>` : ""}
      <a class="btn ${current === "all" ? "primary" : ""}" href="#/all/">All businesses</a>
      <a class="btn ${current ? "" : "primary"}" href="#/">New search</a>
      <a class="btn icon ${current === "settings" ? "primary" : ""}" href="#/settings" title="Settings" aria-label="Settings">⚙</a></div>`;
    const p = $("#pick"); if (p) p.onchange = e => { if (e.target.value) location.hash = `#/c/${e.target.value}/`; };
  }

  // ---------- home ----------
  // relAdded: categories the person added by hand; they stay listed when the suggestions refresh
  const form = { mode: "", trade: null, catId: "", catName: "", roots: "", related: [], relChecked: new Set(), relAdded: [],
    locType: "radius", place: "", miles: 25, state: "IL", testPage: false, checks: new Set(),
    criteria: { min_reviews: 10 } };

  function tradeBody() {
    if (form.mode === "saved") return { niche: form.trade.slug };
    if (form.mode === "category") return { category_id: form.catId, roots: form.roots, related_ids: [...form.relChecked] };
    return null;
  }
  function searchBody() {
    // review dates and state records checks are always bought; they're filtered in the results
    const crit = { min_reviews: Number(form.criteria.min_reviews || 0) };
    const loc = form.locType === "radius" ? { type: "radius", place: form.place, miles: Number(form.miles) } : form.locType === "state" ? { type: "state", state: form.state } : { type: "national" };
    return { trade: tradeBody(), location: loc, criteria: crit, max_pages: form.testPage ? 1 : undefined, checks: [...form.checks] };
  }

  function home() {
    header("");
    $("#root").className = "";
    $("#root").innerHTML = `<div class="page">
      <div class="card"><h2>New search</h2>
        <p class="muted" style="margin:-6px 0 14px;font-size:13px">This search gathers a broad set of businesses, including their latest review dates and, where it's unclear, a state business-records check. All the detailed filtering happens afterwards in the results, for free.</p>
        <div class="grid2">
          <div class="field" style="grid-column:1/-1"><label for="trade">Type of business ${tip("The Google Business Profile category to search, such as Roofing contractor, Dentist or Lawyer. Start typing and pick one from the list. Trades you've searched before show as saved.")}</label>
            <div class="ac" id="ac"><input type="text" id="trade" autocomplete="off" placeholder="Start typing: pool, roofing, plumber, accountant…" value="${esc(form.catName || (form.trade && form.trade.label) || "")}"><div class="menu-list" id="acList"></div></div></div>
          <div id="tradeBox" style="grid-column:1/-1"></div>
          <div class="field"><span class="flabel">Where ${tip("A distance around a city or address, a whole state, or the whole country (lower 48 states and DC).")}</span>
            <div class="seg" id="locType">${[["radius", "Around a place"], ["state", "State"], ["national", "Nationwide"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${form.locType === v ? "on" : ""}">${l}</button>`).join("")}</div>
            <div id="locBox" class="row" style="margin-top:6px"></div></div>
          <div class="field"><label for="minrev">At least this many Google reviews ${tip("Businesses with fewer Google reviews than this are not collected at all. A lower number finds more businesses and costs more.")}</label><input type="number" id="minrev" min="0" step="1"></div>
          <div class="field"><span class="flabel">Try a small sample first ${tip("Collects only the first 1,000 businesses from each Google search the tool makes. Good for trying a new type of business cheaply before running the full search.")}</span>
            <label class="row" style="font-weight:400"><input type="checkbox" id="testPage" ${form.testPage ? "checked" : ""}> First 1,000 businesses per search only</label></div>
          <div class="field" style="grid-column:1/-1"><span class="flabel">Also run paid checks on every business found ${tip("Optional and off by default. Cheaper: run the search, filter the results down, then use Run paid checks on just those. When ticked here, they run after the search on every business that isn't lead gen, and anything already checked is skipped.")}</span>
            <div class="row" id="checks">${[["posts", "Last Google profile post"], ["ads", "Google ads"], ["email", "Email check"]].map(([k, l]) => `<label class="row" style="font-weight:400;margin-right:12px"><input type="checkbox" value="${k}" ${form.checks.has(k) ? "checked" : ""}> ${l}</label>`).join("")}</div></div>
        </div>
        <div id="estBox" style="margin-top:16px"></div>
        <div class="actions"><button class="btn primary" id="launch">Start search</button><span id="formErr" class="err"></span></div>
      </div>
      <div class="card clist"><h2>Searches</h2><div id="clist"></div></div>
    </div>`;
    bindForm(); renderTradeBox(); renderLoc(); fillCriteria(); campaignsList(); estimateSoon();
  }

  function fillCriteria() {
    const c = form.criteria;
    $("#minrev").value = c.min_reviews ?? 10;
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
      Object.assign(form, { mode: "category", trade: null, catId: x.c.id, catName: x.c.name, relAdded: [] });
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
    const crit = () => { form.criteria = { min_reviews: $("#minrev").value }; estimateSoon(); };
    $("#minrev").addEventListener("change", crit);
    $("#minrev").addEventListener("input", crit);
    $("#testPage").onchange = e => { form.testPage = e.target.checked; estimateSoon(); };
    $("#checks").addEventListener("change", e => { e.target.checked ? form.checks.add(e.target.value) : form.checks.delete(e.target.value); estimateSoon(); });
    $("#launch").onclick = launch;
  }


  function renderTradeBox() {
    const box = $("#tradeBox"); if (!box) return;
    if (form.mode === "saved") {
      const t = form.trade;
      box.innerHTML = `<div class="muted">Searched before with the words ${esc(t.keywords.join(", "))}, also looking in ${t.related.length} related categories. <a href="#" id="customize">Change the words or categories</a></div>`;
      $("#customize").onclick = e => { e.preventDefault(); api("/api/trade/suggest", { category_id: t.category_id }).then(d => {
        // the saved trade's categories that aren't suggested today still have to show, or they'd be ticked but hidden
        const added = t.related.filter(id => !d.related.some(r => r.category_id === id)).map(catRow).filter(Boolean);
        Object.assign(form, { mode: "category", catId: t.category_id, catName: d.name, roots: d.roots.join(", "), related: d.related, relChecked: new Set(t.related), relAdded: added });
        $("#trade").value = d.name; renderTradeBox(); estimateSoon(); }); };
      return;
    }
    if (form.mode !== "category") { box.innerHTML = ""; return; }
    const saved = form.savedForCat || [];
    box.innerHTML = `<div class="grid2">
      <div class="field"><label for="roots">Words that describe this work ${tip("Short words people use for this kind of business, separated by commas. A business filed under a different Google category is only included if its Google profile uses one of these words, and its website is checked to confirm. Plurals and endings count too: roofing also matches roof, roofs and roofer.")}</label>
        <input type="text" id="roots" value="${esc(form.roots)}">
        <span class="muted">Separate words with commas. Example for roofers: roofing, roofer. Keep them short and specific; a broad word like "remodeler" would pull in businesses that don't do this work.</span>
        ${saved.length ? `<span class="muted">There's a saved trade for this category: <a href="#" id="useSaved">use ${esc(saved[0].label)}</a></span>` : ""}</div>
      <div class="field"><span class="flabel">Also look in these related categories ${tip("Many businesses that do this work are filed under a broader Google category, such as General contractor. Businesses in the ticked categories are included only if their Google name, description or services use one of your words. The number is how many businesses Google has in that category worldwide; most won't match your words. To search a category that isn't listed, type it in the box under the list.")}</span>
        <div class="rel" id="rel">${relHtml()}</div>
        <div class="ac" id="relAc"><input type="text" id="relAdd" autocomplete="off" placeholder="Add another category…" aria-label="Add a related category"><div class="menu-list" id="relList"></div></div></div>
    </div>`;
    const us = $("#useSaved"); if (us) us.onclick = e => { e.preventDefault(); Object.assign(form, { mode: "saved", trade: saved[0] }); $("#trade").value = saved[0].label; renderTradeBox(); estimateSoon(); };
    let t; $("#roots").addEventListener("input", e => { form.roots = e.target.value; clearTimeout(t); t = setTimeout(() => {
      api("/api/trade/related", { category_id: form.catId, roots: form.roots }).then(d => {
        const keep = new Set([...form.relChecked].filter(id => !form.related.some(r => r.category_id === id) || d.related.some(r => r.category_id === id)));
        form.related = d.related; d.related.forEach(r => { if (r.suggested && !form.related.some(x => x.category_id === r.category_id && !x.suggested)) keep.add(r.category_id); });
        form.relChecked = new Set([...keep].filter(id => relRows().some(r => r.category_id === id)));
        $("#rel").innerHTML = relHtml();
        estimateSoon();
      }).catch(() => {}); }, 300); });
    $("#rel").addEventListener("change", e => { if (e.target.type !== "checkbox") return; e.target.checked ? form.relChecked.add(e.target.value) : form.relChecked.delete(e.target.value); estimateSoon(); });

    const ac = $("#relAc"), input = $("#relAdd"), list = $("#relList");
    let items = [], hi = 0;
    const show = () => {
      const q = input.value.trim().toLowerCase();
      if (!q) { ac.classList.remove("open"); return; }
      const listed = new Set(relRows().map(r => r.category_id).concat(form.catId));
      const hits = (CATS || []).filter(c => c.name.toLowerCase().includes(q));
      items = hits.filter(c => !listed.has(c.id)).slice(0, 14); hi = 0;
      list.innerHTML = items.length ? items.map((c, i) => `<div data-i="${i}" class="${i === hi ? "hi" : ""}"><span>${esc(c.name)}</span><small>${fmt(c.n)} on Google</small></div>`).join("")
        : `<div><small>${hits.length ? "Already in the list." : "No Google category matches."}</small></div>`;
      ac.classList.add("open");
    };
    const add = c => {
      ac.classList.remove("open");
      if (!c) return;
      form.relAdded.push(catRow(c.id)); form.relChecked.add(c.id);
      input.value = ""; $("#rel").innerHTML = relHtml(); $("#rel").scrollTop = $("#rel").scrollHeight; estimateSoon();
    };
    input.addEventListener("input", show);
    input.addEventListener("blur", () => ac.classList.remove("open"));
    input.addEventListener("keydown", e => {
      if (!ac.classList.contains("open")) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); hi = Math.max(0, Math.min(items.length - 1, hi + (e.key === "ArrowDown" ? 1 : -1))); list.querySelectorAll("div[data-i]").forEach((d, i) => d.classList.toggle("hi", i === hi)); }
      if (e.key === "Enter") { e.preventDefault(); add(items[hi]); }
      if (e.key === "Escape") ac.classList.remove("open");
    });
    list.addEventListener("mousedown", e => { const d = e.target.closest("div[data-i]"); if (d) { e.preventDefault(); add(items[+d.dataset.i]); } });
  }

  function catRow(id) {
    const c = (CATS || []).find(x => x.id === id);
    return c ? { category_id: c.id, category_name: c.name, businesses: c.n, added: true } : null;
  }
  function relRows() {
    return form.related.concat(form.relAdded.filter(a => !form.related.some(r => r.category_id === a.category_id)));
  }
  function relHtml() {
    const rows = relRows();
    return rows.length ? rows.map(r => `<label><input type="checkbox" value="${esc(r.category_id)}" ${form.relChecked.has(r.category_id) ? "checked" : ""}> ${esc(r.category_name)} ${r.added ? '<span class="tag">added</span>' : ""} <small>${fmt(r.businesses)}</small></label>`).join("") : '<span class="muted">No related categories. Add one below.</span>';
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
    $("#estBox").innerHTML = `<div class="est"><div class="row" style="justify-content:space-between"><div><div class="muted">Estimated cost · ${esc(d.trade)} · ${esc(d.location_label)}</div>
      <div class="total">${usd(d.low)} – ${usd(d.high)} <span class="muted" style="font-size:13px;font-weight:400">most likely about ${usd(d.usd)} · about ${fmt(d.rows)} businesses</span></div></div></div>
      <div class="elines">${d.lines.map(l => `<div class="eline"><div class="row" style="justify-content:space-between"><b>${esc(l.stage)}</b><span class="num">${l.usd ? `${usd(l.low)} – ${usd(l.high)}` : "free"}</span></div>${l.usd ? `<div class="muted">${esc(l.detail)}</div>` : ""}</div>`).join("")}
        ${d.checks ? `<div class="eline"><div class="row" style="justify-content:space-between"><b>Paid checks, after the search</b><span class="num">about ${usd(d.checks.usd)}</span></div><div class="muted">${d.checks.lines.map(l => `${esc(l.label)}: ~${fmt(l.n)} for ${usd(l.usd)}`).join(" · ")}. Exact cost depends on how many are found; they stop at 50% over it until you OK more.</div></div>` : ""}</div>
      <div class="muted" style="margin-top:6px">${esc(d.note)}</div></div>`;
  }

  function launch() {
    $("#formErr").textContent = "";
    const b = searchBody();
    if (!b.trade) return void ($("#formErr").textContent = "Pick a type of business.");
    if (form.mode === "category" && !form.roots.trim()) return void ($("#formErr").textContent = "Enter at least one word that describes this work.");
    if (!lastEst) return void ($("#formErr").textContent = "Wait for the cost estimate.");
    const m = document.createElement("div");
    m.className = "modal";
    m.innerHTML = `<div class="box"><h3>Start this search?</h3>
      <p><b>${esc(lastEst.trade)} · ${esc(lastEst.location_label)}</b></p>
      <p>Estimated cost ${usd(lastEst.low)} – ${usd(lastEst.high)} (most likely about ${usd(lastEst.usd)}).</p>
      ${lastEst.checks ? `<p>Then paid checks on every business found that isn't lead gen: about ${usd(lastEst.checks.usd)} more (${esc(lastEst.checks.lines.map(l => l.label).join(", "))}).</p>` : ""}
      <p>If spending reaches ${usd(lastEst.pause_at)} (50% over the high end), the search pauses and nothing more is spent until you click Continue.</p>
      <div class="actions"><button class="btn primary" id="go">Start search</button><button class="btn" id="cancel">Cancel</button></div></div>`;
    document.body.appendChild(m);
    $("#cancel", m).onclick = () => m.remove();
    $("#go", m).onclick = () => {
      $("#go", m).disabled = true;
      api("/api/campaigns", { ...b, confirmed: true })
        .then(() => { m.remove(); refresh(); })
        .catch(e => { m.remove(); $("#formErr").textContent = e.message; });
    };
  }

  // ---------- campaign list ----------
  const openLogs = new Set();
  function campaignsList() {
    const box = $("#clist"); if (!box) return;
    const cs = APPSTATE.campaigns;
    if (!cs.length) { box.innerHTML = `<div class="muted">No searches yet.</div>`; return; }
    box.innerHTML = `<table><thead><tr><th>Search</th><th>Status</th><th>Spent</th><th>Businesses</th><th></th></tr></thead><tbody>${cs.map(c => {
      const pct = c.status === "done" ? 100 : Math.round((c.stage_n || 0) / 8 * 100);
      const prog = ["running", "queued"].includes(c.status) ? `<div class="bar"><i style="width:${pct}%"></i></div><div class="muted">${esc(c.status === "queued" ? (c.queued_position ? `Waiting (#${c.queued_position} in line)` : "Waiting") : `${c.stage_n || 0}/8 ${c.stage || ""}`)}</div>` : "";
      const acts = [];
      if (c.status === "done") acts.push(`<a class="btn primary" href="#/c/${esc(c.id)}/">Open results</a>`, `<button class="btn" data-rerun="${esc(c.id)}" data-tip="Runs the analysis again on the data this search already paid for, with the latest improvements. Free: no paid calls. Replaces the current results.">Re-run free</button>`);
      if (["running", "queued"].includes(c.status)) acts.push(`<button class="btn" data-stop="${esc(c.id)}">Stop</button>`);
      if (["paused", "stopped_at_budget"].includes(c.status)) acts.push(`<button class="btn primary" data-resume="${esc(c.id)}">Continue</button>`, `<button class="btn" data-stop="${esc(c.id)}">Stop</button>`);
      else if (["stopped", "failed", "interrupted"].includes(c.status) && !c.imported) acts.push(`<button class="btn" data-resume="${esc(c.id)}">Continue</button>`);
      if (!c.imported) acts.push(`<button class="btn" data-log="${esc(c.id)}">${openLogs.has(c.id) ? "Hide log" : "Log"}</button>`);
      return `<tr><td><b>${esc(c.title)}</b><div class="muted">${esc((c.created || "").replace("T", " "))}</div></td>
        <td><span class="status ${esc(c.status)}">${esc(STATUS[c.status] || c.status)}</span>${prog}${c.error ? `<div class="err" style="max-width:320px">${esc(c.error)}</div>` : ""}</td>
        <td class="num">${usd(c.spent_usd)}${c.estimate ? `<div class="muted">estimate ${usd(c.estimate.low)}–${usd(c.estimate.high)}</div>` : ""}</td>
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

  // ---------- settings: API keys (stored on the server, never shown back) ----------
  function settingsPage() {
    header("settings");
    $("#root").className = "";
    $("#root").innerHTML = `<div class="page"><div class="card"><h2>Settings</h2>
      <p class="muted" style="margin:-6px 0 14px;font-size:13px">API keys for the paid services. They're saved on this server and never shown again, only their last 4 characters. A key entered here replaces one in the server's env file.</p>
      <div id="keys">Loading…</div></div></div>`;
    const paint = ks => {
      $("#keys").innerHTML = ks.map(k => `<div class="keyrow"><div><b>${esc(k.label)}</b>${k.help ? `<div class="muted">${esc(k.help)}</div>` : ""}
          <div class="muted">${k.set ? `Set${k.hint ? ` (ends in ${esc(k.hint)})` : ""}${k.source === "server" ? ", from the server's env file" : ""}` : `<span class="err">Not set</span>`}</div></div>
        <div class="row"><input type="password" autocomplete="off" data-k="${esc(k.name)}" placeholder="${k.set ? "Replace" : "Paste"} ${esc(k.label.toLowerCase())}">
          <button class="btn primary" data-save="${esc(k.name)}">Save</button>${k.source === "app" ? `<button class="btn" data-clear="${esc(k.name)}">Remove</button>` : ""}</div></div>`).join("");
      const post = (name, value) => api("/api/settings", { name, value }).then(paint).catch(e => alert(e.message));
      $("#keys").querySelectorAll("[data-save]").forEach(b => b.onclick = () => { const v = $(`input[data-k="${b.dataset.save}"]`).value.trim(); if (v) post(b.dataset.save, v); });
      $("#keys").querySelectorAll("[data-clear]").forEach(b => b.onclick = () => { if (confirm("Remove this key from the app?")) post(b.dataset.clear, ""); });
    };
    api("/api/settings").then(paint).catch(e => { $("#keys").innerHTML = `<div class="err">${esc(e.message)}</div>`; });
  }

  // ---------- routing ----------
  function route() {
    const m = location.hash.match(/^#\/c\/([a-z0-9-]+)\/?(.*)$/);
    if (m) return { view: "campaign", id: m[1], enc: m[2] };
    const a = location.hash.match(/^#\/all\/?(.*)$/);
    if (a) return { view: "all", enc: a[1] };
    return { view: /^#\/settings\/?$/.test(location.hash) ? "settings" : "home" };
  }
  let lastRoute = "";
  function go() {
    const r = route();
    const key = r.view === "campaign" ? "c:" + r.id : r.view;
    if (key === lastRoute) return;  // the viewer rewrites its own state into the hash
    lastRoute = key;
    if (r.view === "campaign") { header(r.id); PHViewer.open(r.id, r.enc); }
    else if (r.view === "all") { header("all"); PHViewer.openAll(r.enc); }
    else if (r.view === "settings") settingsPage();
    else home();
  }
  window.addEventListener("hashchange", go);

  Promise.all([api("/api/categories"), api("/api/trades"), api("/api/state")]).then(([c, t, s]) => {
    CATS = c.sort((a, b) => b.n - a.n); TRADES = t; APPSTATE = s;
    go(); refresh();
  }).catch(e => { $("#root").textContent = "Couldn't load: " + e.message; });
})();
