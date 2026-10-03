"""Business-registry provider (Secretary of State entity search), Apify actor adapter
(whetstonetools/secretary-of-state-business-search).

Pricing is the same in every state: a fixed charge per search plus a charge per result returned (config
rates_usd.registry_search / registry_result). A name with no match costs only the search charge, so results are
capped (registry.max_results) and only the listing's own name is searched (plus '&' spellings). The actor covers a
fixed set of states (registry.states); other states return "unsupported" without spending anything.
Results are cached across runs in cache/registry/.
"""
import hashlib
import json
import os
import re
import urllib.request
from datetime import date

from .. import secrets
from ..util import ROOT, config

ACTOR = "whetstonetools~secretary-of-state-business-search"
API = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
SUFFIX = re.compile(r"\b(llc|l\.l\.c|inc|incorporated|corp|corporation|co|company|ltd|pc|p\.c)\b\.?", re.I)


def settings():
    c = config()
    r = c.get("rates_usd", {})
    g = c.get("registry", {})
    return {"search": r.get("registry_search", 0.002), "result": r.get("registry_result", 0.002),
            "max_results": int(g.get("max_results", 5)), "states": set(g.get("states", []))}


def supported(state):
    return state in settings()["states"]


def clean(name):
    s = SUFFIX.sub(" ", (name or "").lower().replace("&", " and "))
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).replace(" and ", " ").strip()


def queries(name):
    raw = re.sub(r"\s+", " ", SUFFIX.sub(" ", name or "")).strip(" ,.-").lower()
    qs = [clean(name)]
    if "&" in raw:  # registries store 'J & P MASONRY'
        qs += [re.sub(r"\s*&\s*", " & ", raw), re.sub(r"\s*&\s*", "&", raw)]
    return [q[:30] for q in dict.fromkeys(q for q in qs if q)]


def worst_case(n_listings_with_amp=0, n_listings=0):
    s = settings()
    per_search = s["search"] + s["result"] * s["max_results"]
    return per_search * (n_listings + 2 * n_listings_with_amp)


def _cache_path(state, q):
    return os.path.join(ROOT, "cache", "registry", hashlib.sha1(f"{state}:{q}".encode()).hexdigest()[:20] + ".json")


def _search(q, state, budget, stage):
    p = _cache_path(state, q)
    if os.path.exists(p):
        return json.load(open(p))
    s = settings()
    budget.check(stage, s["search"] + s["result"] * s["max_results"])
    token = secrets.get(config().get("secret_names", {}).get("apify_token", "APIFY_TOKEN"))
    body = json.dumps({"companyName": q, "states": [state], "exactMatch": False,
                       "maxResultsPerState": s["max_results"]}).encode()
    req = urllib.request.Request(API, data=body, headers={"Authorization": f"Bearer {token}",
                                                          "Content-Type": "application/json"})
    items = json.load(urllib.request.urlopen(req, timeout=300))
    budget.charge(stage, s["search"] + s["result"] * len(items), f"{state} '{q}': {len(items)} results")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(items, open(p, "w"))
    return items


def lookup(name, state, budget, stage="registry"):
    """Binary: an entity registered under the exact listed name exists ('registered') or not ('not_found')."""
    if not supported(state):
        return {"result": "unsupported", "state": state}
    target = clean(name)
    out = {"result": "not_found", "state": state, "queries": [], "match": None, "checked": str(date.today())}
    for q in queries(name):
        out["queries"].append(q)
        for it in _search(q, state, budget, stage):
            if clean(it.get("entityName")) == target:
                rec = {k: it.get(k) for k in ("entityName", "entityType", "status", "registrationDate", "filingId")}
                if not out["match"] or "good" in str(rec["status"]).lower() or "active" in str(rec["status"]).lower():
                    out["match"] = rec
        if out["match"]:
            out["result"] = "registered"
            break
    return out
