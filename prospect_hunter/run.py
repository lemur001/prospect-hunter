"""One entry point for the whole hunt: run(params) -> summary dict. This is what AgencyBrain wraps as a tool.

params (see tool.json): niche, location, criteria and/or preset, budget_usd, dry_run, run_name.
Idempotent: a run directory is keyed by trade + location + min_reviews, every paid and network result is
cached there, and re-running only fetches what's missing. Spending is capped by budget_usd in code.
"""
import csv
import datetime as dt
import glob
import os
import shutil
import subprocess
import sys

from . import agencies, clean, confirm, leadgen, location, merge, niche, pull, scoring
from .budget import Budget, BudgetExceeded
from .providers import listings_dataforseo as listings
from .providers import registry_apify as registry
from .providers import registry_shelvick as registry2
from .providers import registry as registry_router
from .providers import reviews_dataforseo as reviews_provider
from .util import ROOT, config, dump, jsonl_by, load, slug

CRITERIA_KEYS = ("min_reviews", "min_rating", "max_days_since_last_review", "exclude_lead_gen", "exclude_franchises",
                 "include_primary_category", "registry_check", "service_area")
EXCEL_UNSAFE = ("+", "=", "-", "@")


def resolve_criteria(params):
    presets = load(os.path.join(ROOT, "presets", "criteria.json"), {})
    out = {}
    if params.get("preset"):
        if params["preset"] not in presets:
            raise ValueError(f"unknown criteria preset {params['preset']!r}; have {[k for k in presets if not k.startswith('_')]}")
        out.update({k: v for k, v in presets[params["preset"]].items() if k in CRITERIA_KEYS})
    out.update({k: v for k, v in (params.get("criteria") or {}).items() if k in CRITERIA_KEYS})
    if out.get("min_reviews") is None:
        raise ValueError("criteria.min_reviews is required: it is applied in the paid pull and drives its cost")
    return out


def _uv(module, run_dir, log, extra_with=()):
    cmd = ["uv", "run", "-q"] + [a for w in extra_with for a in ("--with", w)] + ["python", "-W", "ignore", "-m", module, run_dir]
    env = {**os.environ, "PYTHONPATH": ROOT}
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    for line in (p.stdout + p.stderr).splitlines()[-12:]:
        log(line)
    if p.returncode:
        raise RuntimeError(f"{module} failed (exit {p.returncode})")


def _write_csv(path, rows, fields):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows({k: (v.lstrip("".join(EXCEL_UNSAFE) + " ") if isinstance(v, str) else v) for k, v in r.items()}
                    for r in rows)


def _sync_dir(src, dst):
    """Mirror src into dst in place (never delete and recreate a shared folder: Windows SMB clients keep stale handles)."""
    os.makedirs(dst, exist_ok=True)
    want = set(os.listdir(src))
    for name in os.listdir(dst):
        if name not in want:
            p = os.path.join(dst, name)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    for name in want:
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if os.path.isdir(s):
            _sync_dir(s, d)
        else:
            shutil.copy2(s, d)


def publish(run_dir, files):
    shared = os.path.expanduser(config().get("shared_dir") or "")
    if not shared:
        return None
    stage = os.path.join(run_dir, "deliverables")
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)
    for f in files:
        if os.path.exists(os.path.join(run_dir, f)):
            shutil.copy2(os.path.join(run_dir, f), stage)
    dest = os.path.join(shared, os.path.basename(run_dir))
    _sync_dir(stage, dest)
    return dest


def run(params, log=print):
    dry = bool(params.get("dry_run"))
    trade = params["niche"]
    prof = niche.get(trade)
    if not prof:
        draft, candidates = niche.suggest(trade)
        p = niche.save(draft)
        return {"status": "needs_niche_confirmation", "niche_file": p, "draft": draft, "category_candidates": candidates,
                "next": "Review the draft trade profile (primary category, related categories, trade words), set "
                        "\"confirmed\": true, then run again."}
    if not prof.get("confirmed"):
        return {"status": "needs_niche_confirmation", "niche_file": niche.path(prof["slug"]), "draft": prof,
                "next": "This trade profile is a draft. Review it and set \"confirmed\": true before any paid stage runs."}
    criteria = resolve_criteria(params)
    loc = location.resolve(params["location"])
    name = params.get("run_name") or slug(f"{prof['slug']}-{loc['label']}-{criteria['min_reviews']}rev")
    run_dir = os.path.join(ROOT, "runs", name)
    os.makedirs(run_dir, exist_ok=True)
    dump(os.path.join(run_dir, "niche.json"), prof)
    dump(os.path.join(run_dir, "params.json"), {**params, "criteria_resolved": criteria, "location_resolved": loc})
    cap = float(config().get("max_run_budget_usd", 25))
    if float(params.get("budget_usd") or 0) > cap:
        raise ValueError(f"budget ${float(params['budget_usd']):.2f} is over the per-run cap of ${cap:.2f} "
                         "(max_run_budget_usd in config.json)")
    budget = Budget(run_dir, 0 if dry else params.get("budget_usd", 0))
    cached_pages = sorted(glob.glob(os.path.join(run_dir, "raw", "*.json")))
    per_req, per_row = listings.rates()
    estimate = {
        "listings": f"{len(pull.jobs(prof, loc, criteria))} queries; each 1,000-row page costs up to "
                    f"${per_req + 1000 * per_row:.3f} (${per_req} per request + ${per_row} per row). "
                    f"{len(cached_pages)} page(s) already cached (free).",
        "reviews": (f"${reviews_provider.rate()} per business for review dates, only for listings that pass min_rating"
                    if criteria.get("max_days_since_last_review") is not None else "not needed (no recency criterion)"),
        "registry": (f"business-registry lookups only for listings the lead-gen screen can't decide "
                     f"({criteria.get('registry_check')} mode): same price in every state, "
                     f"${registry.settings()['search']} per search + ${registry.settings()['result']} per result "
                     f"(capped at {registry.settings()['max_results']}), 1-2 searches per name; {len(registry.settings()['states'])} states covered, "
                     f"others skipped free" if criteria.get("registry_check") in ("check", "flagged") else "off"),
        "everything else": "free (website crawl, lead-gen screen, agencies, scoring, workbook)",
    }
    base = {"run": name, "run_dir": run_dir, "niche": prof["slug"], "location": loc, "criteria": criteria,
            "estimate": estimate, "budget_usd": params.get("budget_usd", 0)}
    if dry:
        return {**base, "status": "dry_run", "spent_usd": budget.spent}


    # 1. pull (paid, budget-gated per page)
    offline = bool(params.get("offline"))  # use cached provider data only; never call a paid provider
    log("1/8 pulling listings" + (" (offline: cached pages only)" if offline else ""))
    if not offline:
        try:
            pull.run(run_dir, prof, loc, criteria, budget, log, max_pages=params.get("max_pages"))
        except BudgetExceeded as e:
            return {**base, "status": "stopped_at_budget", "stage": "listings", "detail": str(e), "spent_usd": budget.spent}
    items = pull.items(run_dir, loc)

    # 2. clean
    log("2/8 cleaning")
    rows, fits = clean.run(items, prof)
    dropped = [r for r in rows if r.get("_drop")]
    rows = [r for r in rows if not r.get("_drop")]
    if dropped:
        log(f"  dropped {len(dropped):,} pulled only by a substring match (before any paid stage)")
    # service-area listings hide their address; place them by their map pin (free, cached)
    for r in rows:
        if not r["city"] and r.get("latitude") is not None:
            g = location.reverse(r["latitude"], r["longitude"], os.path.join(ROOT, "cache", "reverse_geocode.json"))
            if g and g.get("city"):
                r.update(city=g["city"] + " (approx.)", state=r["state"] or g.get("state", ""))
    dump(os.path.join(run_dir, "rows.json"), rows)
    log(f"  {len(rows):,} listings, all kept and tagged: {dict(fits)}")

    # 3. crawl websites (free)
    log("3/8 crawling websites (free)")
    _uv("prospect_hunter.crawl", run_dir, log, ["httpx"])
    crawl = jsonl_by(os.path.join(run_dir, "crawl.jsonl"))
    # Sites whose homepage showed no mention (or only an excluded sense) get a second, free look: the homepage again with
    # the current trade profile, its menu links and its sitemaps. A hit updates the crawl result for every later stage.
    for r in rows:
        r["website_level"] = merge.website_level(r, crawl.get(r["website"]), prof)
    recheck = [r for r in rows if r["website_level"] in (merge.LEVELS[2], merge.LEVELS[3])]
    if recheck and not params.get("skip_recheck"):
        found = confirm.run(recheck, prof, run_dir, log)
        for r in recheck:
            res, c = found.get(r["website"]), crawl.get(r["website"])
            if c and confirm.offers_trade(res):
                c["trade_mentions"] = max(int(c.get("trade_mentions") or 0), res["homepage_mentions"])
                hit = (res["menu_hits"] + res["sitemap_hits"])[:1]
                if hit and not c.get("trade_page"):
                    c["trade_page"] = hit[0]
                r["website_level"] = merge.website_level(r, c, prof)
    # confirmed not in the trade (site read, no mention anywhere): out before review dates or the registry are bought
    for r in rows:
        if merge.confirmed_off_trade(r):
            r["_drop"] = "website read, no mention of the trade there or on the Google profile, not the trade's category"
    newly = [r for r in rows if r.get("_drop")]
    dropped += newly
    rows = [r for r in rows if not r.get("_drop")]
    if newly:
        log(f"  dropped {len(newly):,} confirmed not in the trade")
    _write_csv(os.path.join(run_dir, "dropped.csv"), dropped,
               ["_drop", "name", "primary_category", "category_fit", "trade_found_in", "website_level", "website",
                "city", "state", "google_maps_url", "place_id"])
    items = {pid: it for pid, it in items.items() if pid in {r["place_id"] for r in rows}}

    # 4. review recency (paid) only when a recency criterion is set, only for rows passing min_rating
    recent = {}
    if criteria.get("max_days_since_last_review") is not None:
        log("4/8 review dates")
        # only rows something says sell the trade, and only if they pass the rating cut: never pay for a row we'd hide
        for r in rows:
            r["website_level"] = merge.website_level(r, crawl.get(r["website"]), prof)
        cids = [str(r["cid"]) for r in rows if r["cid"] and merge.passes_rating(r, criteria) and merge.trade_evidence(r)
                and r.get("excluded_by_name_rule") != "yes"]
        if offline:
            cids = [c for c in cids if c in jsonl_by(os.path.join(run_dir, "reviews.jsonl"), "cid")]
        try:
            pending = reviews_provider.newest(cids, os.path.join(run_dir, "reviews.jsonl"),
                                              os.path.join(run_dir, "reviews_tasks.json"), budget, "reviews", log=log)
        except BudgetExceeded as e:
            return {**base, "status": "stopped_at_budget", "stage": "reviews", "detail": str(e), "spent_usd": budget.spent}
        recent = jsonl_by(os.path.join(run_dir, "reviews.jsonl"), "cid")
        if pending:
            log(f"  {pending} review lookups still pending; re-run later to collect them (no extra charge)")
    else:
        log("4/8 review dates: skipped (no recency criterion)")

    # 5. lead-gen screen (free)
    log("5/8 lead-gen screen")
    by_pid = {r["place_id"]: items[r["place_id"]] for r in rows}
    scores = leadgen.lgh_scores(by_pid, prof, log)
    cls, cl_info = leadgen.clusters(rows, by_pid, crawl, log)
    decisions = leadgen.decide(rows, scores, cl_info, load(os.path.join(run_dir, "leadgen_overrides.json"), {}))
    dump(os.path.join(run_dir, "leadgen_clusters.json"), cls)

    # 5b. business registry as the tie-breaker (paid, budget-gated, cached across runs)
    reg = {}
    mode = criteria.get("registry_check")
    if offline and mode in ("check", "flagged"):
        log("5b registry: skipped (offline: no paid lookups)")
        mode = "off"
    if mode in ("check", "flagged"):
        want = {"check"} if mode == "check" else {"check", "remove"}
        cands = [r for r in rows if (decisions.get(r["place_id"]) or {}).get("decision") in want]
        by_state = {}
        for r in cands:
            if registry_router.order(r["state"]):
                by_state.setdefault(r["state"], []).append(r)
        est = registry_router.worst_case({st: [r["name"] for r in rs] for st, rs in by_state.items()})
        log(f"5b registry: {len(cands)} listings to decide, {sum(len(v) for v in by_state.values())} in covered states, "
            f"worst case ${est:.3f}")
        if est > budget.remaining:
            log(f"  registry: skipped (needs ~${est:.3f}, budget left ${budget.remaining:.3f}); "
                "those listings stay 'check by hand'")
            summary_registry = {"skipped": True, "needed_usd": round(est, 3), "listings": sum(len(v) for v in by_state.values())}
        else:
            decided = registry_router.decide({st: [r["name"] for r in rs] for st, rs in by_state.items()}, budget, log)
            results = {r["place_id"]: decided[(r["state"], r["name"])] for rs in by_state.values() for r in rs}
            for r in cands:
                res = results.get(r["place_id"]) or {"result": "unsupported", "state": r["state"]}
                reg[r["place_id"]] = res
                d = decisions[r["place_id"]]
                if res["result"] == "not_found":
                    d["decision"] = "remove"
                    d["evidence"] = (f"no entity registered under this name with the {r['state']} Secretary of State | "
                                     + d["evidence"])
                elif res["result"] == "registered":
                    m = res["match"]
                    d["decision"] = "cleared"
                    d["evidence"] = f"registered: {m['entityName']} ({m['status']}, since {m['registrationDate']})"
            for pid in [p for p, d in decisions.items() if d["decision"] == "cleared"]:
                decisions.pop(pid)
            from collections import Counter as _C
            summary_registry = dict(_C(v["result"] for v in reg.values()))
        dump(os.path.join(run_dir, "registry.json"), {"mode": mode, "results": reg})
    else:
        summary_registry = "off"

    # 6. agencies (free)
    log("6/8 agencies")
    agency_map, groups = agencies.run(rows, crawl, prof)
    dump(os.path.join(run_dir, "agencies.json"), groups)

    # 7. merge, criteria, score
    log("7/8 merging and scoring")
    merge.enrich(rows, crawl, recent, decisions, agency_map, prof)
    for r in rows:
        x = reg.get(r["place_id"]) or {}
        r["registry_result"] = {"registered": "registered", "not_found": "not registered",
                                "unsupported": "no registry for state"}.get(x.get("result"), "")
        r["registry_entity"] = (x.get("match") or {}).get("entityName", "")
    keep, cuts = merge.apply(rows, criteria)
    scoring.annotate(rows, prof, count_rows=rows)  # agency type and client counts (whole search)
    scoring.weak_presence(rows)
    for r in rows:  # facts only in the outputs: no ranking of ours
        for k in ("priority_tier", "priority_score", "why_them"):
            r.pop(k, None)
    rows.sort(key=lambda r: (-r["weak_score"], -int(r.get("reviews") or 0)))
    hidden = {"agency_type", "filtered_out_by"}  # internal: site-builder detection and the run's own criteria
    fields = [k for k in rows[0].keys() if not k.startswith("_") and k not in hidden] if rows else []
    _write_csv(os.path.join(run_dir, "all.csv"), rows, fields)
    for stale in ("prospects.csv", "prospects.json", "prospects.xlsx"):
        try:
            os.remove(os.path.join(run_dir, stale))
        except FileNotFoundError:
            pass
    dump(os.path.join(run_dir, "all_rows.json"), [{k: v for k, v in r.items() if k != "_f"} for r in rows])
    summary = {**base, "status": "done", "generated": dt.date.today().isoformat(), "location_label": loc["label"],
               "pulled": len(rows), "dropped_not_in_trade": len(dropped), "in_trade": sum(1 for r in rows if r.get("trade_evidence") == "yes"),
               "lead_gen": {"removed": sum(1 for d in decisions.values() if d["decision"] == "remove"),
                            "check_by_hand": sum(1 for d in decisions.values() if d["decision"] == "check"),
                            "clusters": len(cls)},
               "registry": summary_registry, "agencies_found": len(groups), "spent_usd": budget.spent,
               "with_agency": sum(1 for r in rows if r.get("agency") and r.get("agency_confidence") in ("high", "medium")
                                  and not (r.get("agency_type") or "").startswith("Site builder"))}
    dump(os.path.join(run_dir, "summary.json"), summary)

    # 8. workbook + publish
    log("8/8 workbook")
    _uv("prospect_hunter.workbook", run_dir, log, ["openpyxl"])
    shared = publish(run_dir, ["businesses.xlsx", "all.csv", "summary.json", "leadgen_clusters.json"])
    summary["shared_dir"] = shared
    dump(os.path.join(run_dir, "summary.json"), summary)
    return summary
