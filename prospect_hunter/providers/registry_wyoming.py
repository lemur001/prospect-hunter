"""Business-registry provider #3: Wyoming only (Apify actor parseforge/wyoming-business-scraper).
Wyoming's own site blocks scripts (bot defense), the two other providers don't cover it, and this actor does.
'starts with' search on the name without its legal ending; matched with the same rule as the other providers.
Budgeted at the listed per-result price (config rates_usd.registry3_result); a miss returns an explicit
"No filings found" row, which is the only thing counted as not registered. Any other error stays an error."""
import hashlib
import json
import os
import time
import urllib.request

from .. import secrets
from ..util import ROOT, config
from .registry_apify import match_key, strip_legal

ACTOR = "parseforge~wyoming-business-scraper"
MAX_ITEMS = 10


def supported(state):
    return state == "WY"


def worst_case(n_names, state=None):
    return n_names * MAX_ITEMS * config().get("rates_usd", {}).get("registry3_result", 0.0085)


def _call(q):
    token = secrets.get(config().get("secret_names", {}).get("apify_token", "APIFY_TOKEN"))
    H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"filingName": q, "searchMode": "startsWith", "maxItems": MAX_ITEMS, "fetchDetails": False}
    run = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://api.apify.com/v2/acts/{ACTOR}/runs?waitForFinish=240", data=json.dumps(body).encode(), headers=H), timeout=300))["data"]
    for _ in range(60):
        if run["status"] in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"):
            break
        time.sleep(8)
        run = json.load(urllib.request.urlopen(urllib.request.Request(
            f"https://api.apify.com/v2/actor-runs/{run['id']}", headers=H), timeout=60))["data"]
    items = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://api.apify.com/v2/datasets/{run['defaultDatasetId']}/items", headers=H), timeout=120))
    run = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://api.apify.com/v2/actor-runs/{run['id']}", headers=H), timeout=60))["data"]
    return items, float(run.get("usageTotalUsd") or 0), run["status"]


def lookup_many(names, state, budget, stage="registry"):
    out = {}
    for n in names:
        p = os.path.join(ROOT, "cache", "registry3", hashlib.sha1(f"WY:{match_key(n)}".encode()).hexdigest()[:20] + ".json")
        if os.path.exists(p):
            out[n] = json.load(open(p))
            continue
        budget.check(stage, worst_case(1))
        q = strip_legal(n)
        items, cost, status = _call(q)
        budget.charge(stage, cost, f"WY '{q}': {len(items)} rows, run {status}")
        errors = [it.get("error") for it in items if it.get("error")]
        hits = [it for it in items if not it.get("error") and match_key(it.get("name")) == match_key(n)]
        if hits:
            h = sorted(hits, key=lambda it: str(it.get("status", "")).lower() != "active")[0]
            res = {"result": "registered", "match": {"entityName": h.get("name"), "status": h.get("status"),
                                                     "registrationDate": h.get("filingDate") or h.get("formationDate"),
                                                     "entityType": h.get("entityType"), "filingId": h.get("filingId")}}
        elif status == "SUCCEEDED" and (any("no filings found" in str(e).lower() for e in errors)
                                        or (items and not errors and len(items) < MAX_ITEMS)):
            res = {"result": "not_found", "match": None}
        elif status == "SUCCEEDED" and len(items) >= MAX_ITEMS:
            res = {"result": "inconclusive", "match": None}
        else:
            res = {"result": "error", "detail": status if status != "SUCCEEDED" else "; ".join(map(str, errors))[:120]}
        res.update({"state": "WY", "provider": "registry3", "queries": [q], "checked": time.strftime("%Y-%m-%d")})
        if res["result"] in ("registered", "not_found", "inconclusive"):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            json.dump(res, open(p, "w"))
        out[n] = res
    return out
