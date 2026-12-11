"""Stage 5 (free): screen out lead-generation listings.

Two independent checks, ported from the deck project:
1. Lead Gen Hunter's scorer on the listing data (offline signals only: name templates, keyword domains,
   phone blocks and addresses tied to its known networks...). Optional: needs a Lead Gen Hunter checkout at config lead_gen_hunter_path; skipped when unset.
2. Network clustering across this pull: two differently branded listings are linked when they share a
   tracking/verification ID, one's phone is printed on the other's website, they share a personal or own-domain
   email (strong); or have near-identical website text, near-sequential phones, the same street address, or
   keyword+city domains registered the same day (medium). Same-company links are ignored.

Decision per listing (overridable per run in leadgen_overrides.json: {place_id: "remove"|"check"|"keep"}):
  remove = Lead Gen Hunter "high" tier, or tied to its known networks, or in a high-confidence cluster
  check  = Lead Gen Hunter "review" tier, or in a medium/low-confidence cluster
"""
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from .util import config, digits, host, load

FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "comcast.net", "live.com",
            "msn.com", "me.com", "att.net", "verizon.net", "sbcglobal.net", "bellsouth.net", "ymail.com"}
NOT_OWN_SITE = {"facebook.com", "instagram.com", "sites.google.com", "business.site", "yelp.com", "houzz.com",
                "linktr.ee", "justplainbusiness.com", "nextdoor.com", "angi.com", "homeadvisor.com", "google.com"}
MAX_ID_SITES = 25   # an ID on more sites than this is a vendor/theme, not one operator
TEXT_MATCH = 0.70   # estimated Jaccard of page-text sketches
MIN_WORDS = 150


def _lgh():
    path = os.path.expanduser(config().get("lead_gen_hunter_path") or "")
    if not path or not os.path.isdir(os.path.join(path, "lgh")):
        return None
    if path not in sys.path:
        sys.path.insert(0, path)
    from lgh import classify, dataforseo, enrich, profile  # noqa: E402
    return {"classify": classify, "dataforseo": dataforseo, "enrich": enrich, "profile": profile, "path": path}


def lgh_scores(items, prof, log=print):
    L = _lgh()
    if not L:
        log("  lead-gen: Lead Gen Hunter not found, skipping its scorer")
        return {}
    recs = {}
    for pid, it in items.items():
        raw = L["dataforseo"].to_raw(it)
        rec = L["profile"].normalize(raw, "listings")
        rec["web"] = {"domain": host(it.get("url"))} if it.get("url") else {}
        recs[pid] = rec
    known = load(os.path.join(L["path"], "data", "known_enriched.json"), [])
    ctx = L["classify"].Context(known, towns=(), industry=prof.get("lead_gen_industry_words") or prof["label"])
    ctx.index_run(list(recs.values()))
    out = {}
    for pid, r in recs.items():
        s = L["classify"].score(r, ctx)
        out[pid] = {"tier": s["tier"], "score": s["score"], "network_linked": s["network_linked"],
                    "signals": [f"{f['key']}: {f['detail']}" for f in s["features"]
                                if f["kind"] != "fingerprint"]}
    return out


def clusters(rows, items, crawl, log=print):
    L = _lgh()
    service = (L["classify"].SERVICE_WORDS - L["classify"].GENERIC_WORDS) if L else set()
    generic = L["classify"].GENERIC_WORDS if L else set()
    squash = (lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower()))
    city_tokens = set()
    for r in rows:
        if L:
            city_tokens |= {c for c in L["classify"].city_variants(r["city"]) if len(c) >= 5}

    def brand_word(name):
        for t in [t for t in re.split(r"[^a-z0-9]+", (name or "").lower()) if t]:
            if t not in service and t not in generic and len(t) >= 3 and t not in city_tokens:
                return t
        return ""

    X = {}
    for r in rows:
        pid = r["place_id"]
        dom = host(r["website"])
        X[pid] = {"name": r["name"], "city": r["city"], "state": r["state"], "phone": digits(r["phone"]),
                  "domain": dom if dom not in NOT_OWN_SITE else "", "website": r["website"],
                  "brand": brand_word(r["name"]), "franchise": r.get("franchise_flag") == "yes",
                  "address": (items.get(pid, {}).get("address") or ""),
                  "addr_key": squash((items.get(pid, {}).get("address") or "").split(",")[0]),
                  "fp": crawl.get(r["website"]) or {},
                  "emails": list(((crawl.get(r["website"]) or {}).get("emails") or {}))}

    def same_company(a, b):
        A, B = X[a], X[b]
        return (A["domain"] and A["domain"] == B["domain"]) or (A["franchise"] and B["franchise"]) \
            or (bool(A["brand"]) and A["brand"] == B["brand"])

    edges = defaultdict(list)

    def link(a, b, strength, kind, detail):
        if a == b or same_company(a, b):
            return
        key = tuple(sorted((a, b)))
        if not any(k == kind for _, k, _ in edges[key]):
            edges[key].append((strength, kind, detail))

    def link_group(pids, strength, kind, detail):
        pids = sorted(set(pids))
        for i in range(len(pids)):
            for j in range(i + 1, len(pids)):
                link(pids[i], pids[j], strength, kind, detail)

    by_site = defaultdict(list)
    for pid, x in X.items():
        if x["website"]:
            by_site[x["website"]].append(pid)
    id_sites = defaultdict(set)
    for site, x in crawl.items():
        for kind, vals in (x.get("ids") or {}).items():
            for v in vals:
                id_sites[(kind, v.upper())].add(site)
    for (kind, v), sites in id_sites.items():
        if 2 <= len(sites) <= MAX_ID_SITES:
            link_group([p for s in sites for p in by_site[s]], "strong", f"shared {kind} ID", f"{kind} {v}")
    phone_owner = defaultdict(set)
    for pid, x in X.items():
        if x["phone"]:
            phone_owner[x["phone"]].add(pid)
    for pid, x in X.items():
        for ph in (x["fp"].get("site_phones") or []):
            owners = phone_owner.get(ph, set()) - {pid}
            if 1 <= len(owners) <= 10:
                for o in owners:
                    link(pid, o, "strong", "phone on other's website",
                         f"({ph[:3]}) {ph[3:6]}-{ph[6:]} is {X[o]['name']}'s Google phone and appears on {x['domain'] or x['website']}")
    email_sites = defaultdict(set)
    for pid, x in X.items():
        for e in x["emails"]:
            d = e.split("@")[-1]
            if d in FREEMAIL or d == x["domain"]:
                email_sites[e].add(pid)
    for e, pids in email_sites.items():
        if 2 <= len(pids) <= 10:
            link_group(pids, "strong", "shared email", e)
    inv, sk = defaultdict(list), {}
    for site, x in crawl.items():
        if x.get("sketch") and x.get("words", 0) >= MIN_WORDS:
            sk[site] = set(x["sketch"])
            for h in x["sketch"]:
                inv[h].append(site)
    pair_hits = defaultdict(int)
    for h, sites in inv.items():
        if 2 <= len(sites) <= 40:
            for i in range(len(sites)):
                for j in range(i + 1, len(sites)):
                    pair_hits[(sites[i], sites[j])] += 1
    for (s1, s2), n in pair_hits.items():
        if n < 30:
            continue
        a, b = sk[s1], sk[s2]
        union = sorted(a | b)[:128]
        jac = len(set(union) & a & b) / len(union)
        if jac >= TEXT_MATCH:
            link_group(by_site[s1] + by_site[s2], "medium", "near-identical website text",
                       f"{host(s1)} and {host(s2)} ~{jac:.0%} identical after removing names/cities/phones")
    by_ex = defaultdict(list)
    for pid, x in X.items():
        if x["phone"] and not x["phone"].startswith(("800", "833", "844", "855", "866", "877", "888")):
            by_ex[x["phone"][:6]].append((int(x["phone"][6:]), pid))
    for ex, lst in by_ex.items():
        lst.sort()
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                if lst[j][0] - lst[i][0] > 25:
                    break
                if lst[j][0] != lst[i][0]:
                    link(lst[i][1], lst[j][1], "medium", "near-sequential phones",
                         f"{ex[:3]}-{ex[3:]}-{lst[i][0]:04d} and -{lst[j][0]:04d}")
    by_addr = defaultdict(set)
    for pid, x in X.items():
        if x["addr_key"] and re.match(r"^\d", x["addr_key"]):
            by_addr[(x["addr_key"], x["state"])].add(pid)
    for (a, st), pids in by_addr.items():
        if 2 <= len(pids) <= 10:
            link_group(pids, "medium", "same street address", f"{X[next(iter(pids))]['address'].split(',')[0]}, {st}")
    def is_kw(d):
        lab = squash(d.split(".")[0])
        return any(w in lab for w in service if len(w) >= 4) and any(c in lab for c in city_tokens)
    is_kw_domain_fn = is_kw
    if L:  # keyword+city domains registered the same day / same Cloudflare account (free RDAP + DNS, cached)
        kw = sorted({x["domain"] for x in X.values() if x["domain"] and is_kw(x["domain"])})
        log(f"  lead-gen: {len(kw):,} keyword+city domains to check (free RDAP/DNS, cached)")
        with ThreadPoolExecutor(8) as ex:
            reg = dict(zip(kw, ex.map(lambda d: L["enrich"].rdap(d) or {}, kw)))
            ns = dict(zip(kw, ex.map(lambda d: L["enrich"].dns(d, "NS") or [], kw)))
        dom_pids = defaultdict(list)
        for pid, x in X.items():
            if x["domain"] in reg:
                dom_pids[x["domain"]].append(pid)
        by_day, by_ns = defaultdict(list), defaultdict(list)
        for d in kw:
            if reg[d].get("registered"):
                by_day[reg[d]["registered"]].append(d)
            if ns[d] and all(n.endswith("ns.cloudflare.com") for n in ns[d]):
                by_ns[",".join(ns[d])].append(d)
        for day, doms in by_day.items():
            if 2 <= len(doms) <= 30:
                link_group([p for d in doms for p in dom_pids[d]], "medium", "keyword domains registered same day",
                           f"{', '.join(doms[:4])} all registered {day}")
        for pair, doms in by_ns.items():
            if 2 <= len(doms) <= 30:
                link_group([p for d in doms for p in dom_pids[d]], "weak", "same Cloudflare account",
                           f"{', '.join(doms[:4])} share {pair}")

    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for (a, b), ev in edges.items():
        if any(s in ("strong", "medium") for s, _, _ in ev):
            parent[find(a)] = find(b)
    groups = defaultdict(set)
    for a in list(parent):
        groups[find(a)].add(a)
    out = []
    for members in groups.values():
        ev = [(s, k, d) for (a, b), e in edges.items() if a in members and b in members for s, k, d in e]
        strong = {k for s, k, _ in ev if s == "strong"}
        medium = {k for s, k, _ in ev if s == "medium"}
        if not (strong or len(medium) >= 2 or (medium and len(members) >= 3)):
            continue
        conf = "high" if strong and (medium or len(strong) >= 2 or len(members) >= 3) \
            else "medium" if strong or len(medium) >= 2 else "low"
        out.append({"size": len(members), "confidence": conf, "states": sorted({X[m]["state"] for m in members}),
                    "evidence_types": sorted(strong | medium),
                    "evidence": sorted({f"[{s}] {k}: {d}" for s, k, d in ev})[:25],
                    "bot_walled_sites": sum(1 for m in members if X[m]["fp"].get("cf_challenge")),
                    "members": [{"place_id": m, "name": X[m]["name"], "city": X[m]["city"], "state": X[m]["state"],
                                 "website": X[m]["domain"] or X[m]["website"]} for m in sorted(members, key=lambda m: X[m]["name"] or "")]})
    out.sort(key=lambda c: ({"high": 0, "medium": 1, "low": 2}[c["confidence"]], -c["size"]))
    log(f"  lead-gen: {len(edges):,} linked pairs, {len(out)} clusters "
        f"{dict(Counter(c['confidence'] for c in out))}")
    per = defaultdict(lambda: defaultdict(list))  # place_id -> link kind -> [detail]
    for (a, b), ev in edges.items():
        for _, kind, detail in ev:
            per[a][kind].append(detail)
            per[b][kind].append(detail)
    walls = {pid for pid, x in X.items() if x["fp"].get("cf_challenge")}
    return out, {"links": per, "bot_walls": walls, "kw_domain": {pid for pid, x in X.items()
                                                               if x["domain"] and L and is_kw_domain_fn(x["domain"])}}


# Points per lead-gen signal. Tracking IDs and shared emails are NOT here: across a pull they mostly mean one
# marketing agency's clients or one owner's businesses (they feed agency grouping instead).
POINTS = {"keyword domains registered same day": 2, "near-sequential phones": 2, "phone on other's website": 2,
          "same street address": 1, "near-identical website text": 1, "same Cloudflare account": 1,
          "bot_wall": 1, "keyword_domain": 1, "lgh_review": 1, "lgh_high": 3, "known_offender": 4}
REMOVE_AT, CHECK_AT = 4, 2


def known_offenders():
    """CIDs and domains on Lead Gen Hunter's confirmed list (its known networks and spam labels)."""
    L = _lgh()
    if not L:
        return set(), set()
    known = load(os.path.join(L["path"], "data", "known_enriched.json"), [])
    labels = load(os.path.join(L["path"], "data", "labels.json"), {})
    cids = {str(k.get("cid")) for k in known} | {c for c, v in labels.items() if v.get("label") == "spam"}
    doms = {(k.get("web") or {}).get("domain") for k in known} - {None, ""}
    return cids, doms


def decide(rows, scores, cl_info, overrides):
    """Per-listing lead-gen decision from that listing's own links (not its whole cluster)."""
    links, walls, kwd = cl_info["links"], cl_info["bot_walls"], cl_info["kw_domain"]
    k_cids, k_doms = known_offenders()
    decisions = {}
    for r in rows:
        pid = r["place_id"]
        s = scores.get(pid) or {}
        pts, ev = 0, []
        if str(r.get("cid")) in k_cids or host(r["website"]) in k_doms:
            pts += POINTS["known_offender"]; ev.append("on Lead Gen Hunter's confirmed lead-gen list")
        if s.get("tier") == "high" or s.get("network_linked"):
            pts += POINTS["lgh_high"]; ev += (s.get("signals") or [])[:2]
        elif s.get("tier") == "review":
            pts += POINTS["lgh_review"]; ev += (s.get("signals") or [])[:1]
        for kind, details in (links.get(pid) or {}).items():
            if kind in POINTS:
                pts += POINTS[kind]; ev.append(f"{kind}: {details[0]}")
        if pid in walls:
            pts += POINTS["bot_wall"]; ev.append("website blocks visitors with a Cloudflare bot challenge")
        if pid in kwd:
            pts += POINTS["keyword_domain"]; ev.append(f"keyword+city domain {host(r['website'])}")
        d = "remove" if pts >= REMOVE_AT else "check" if pts >= CHECK_AT else ""
        if overrides.get(pid) in ("remove", "check", "keep"):
            d = "" if overrides[pid] == "keep" else overrides[pid]
            ev = [f"manual override: {overrides[pid]}"] + ev
        if d:
            decisions[pid] = {"decision": d, "points": pts, "evidence": " | ".join(e[:180] for e in ev[:5])}
    return decisions
