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
# Legal endings are dropped on both sides: Google asks profiles not to use them, so a profile may or may not
# carry "LLC" while the registry record always does. Their presence or absence is never a mismatch.
LEGAL = re.compile(r"[,\s]+(l\.?l\.?c|p\.?l\.?l\.?c|inc|incorporated|corp|corporation|co|company|ltd|limited|l\.?l\.?p|l\.?p|p\.?c)\.?\s*$",
                   re.I)


def strip_legal(name):
    s = (name or "").strip()
    while True:
        t = LEGAL.sub("", s).strip(" ,.")
        t = re.sub(r"[\s,]+(&|and)$", "", t, flags=re.I).strip(" ,.")  # "McCormick & Company" -> "McCormick"
        if t == s:
            return t
        s = t


def match_key(name):
    """Comparison form: no legal ending, case-folded, '&' == 'and', punctuation and extra spaces removed."""
    s = strip_legal(name).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def queries(name):
    """At most two searches: the name as written minus its legal ending, and, only if it has punctuation other
    than '&', the same without that punctuation. '&' is kept, but also searched with spaces around it."""
    base = re.sub(r"\s+", " ", strip_legal(name)).strip()
    qs = [base]
    if re.search(r"\S&|&\S", base):  # registries write 'D & J MASONRY'; 'D&J Masonry' alone finds nothing
        qs.append(re.sub(r"\s*&\s*", " & ", base))
    if re.search(r"[^\w\s&]", base):
        qs.append(re.sub(r"\s+", " ", re.sub(r"[^\w\s&]", "", base)).strip())
    return [q[:30] for q in dict.fromkeys(q for q in qs if q)]


def settings():
    c = config()
    r = c.get("rates_usd", {})
    g = c.get("registry", {})
    return {"search": r.get("registry_search", 0.002), "result": r.get("registry_result", 0.002),
            "max_results": int(g.get("max_results", 5)), "states": set(g.get("states", []))}


def supported(state):
    return state in settings()["states"]


def worst_case_for(name):
    s = settings()
    return len(queries(name)) * (s["search"] + s["result"] * s["max_results"])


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
    target = match_key(name)
    out = {"result": "not_found", "state": state, "queries": [], "match": None, "checked": str(date.today())}
    capped = False
    for q in queries(name):
        out["queries"].append(q)
        items = _search(q, state, budget, stage)
        capped = capped or len(items) >= settings()["max_results"]
        for it in items:
            if match_key(it.get("entityName")) == target:
                rec = {k: it.get(k) for k in ("entityName", "entityType", "status", "registrationDate", "filingId")}
                st = str(rec["status"] or "").lower()
                active = ("good" in st or st.startswith("active")) and "inactive" not in st
                prev = str((out["match"] or {}).get("status") or "").lower()
                if not out["match"] or (active and ("inactive" in prev or not ("good" in prev or prev.startswith("active")))):
                    out["match"] = rec
        if out["match"]:
            out["result"] = "registered"
            break
    if not out["match"] and capped:  # the exact record may be past the cap ('WESBANCO, INC.' after 10 'WESBANCO BANK ...')
        out["result"] = "inconclusive"
    return out
