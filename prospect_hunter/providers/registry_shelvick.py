"""Business-registry provider #2, Apify actor adapter (shelvick/business-entity-lien-search), used for states the
first registry provider doesn't cover (config registry.states_secondary).

Exact-match mode ignores punctuation/spacing but treats the legal ending as part of the name, so each listing name
is searched with no ending and with every common ending in ONE batch run per state. Only found records are billed
(rates_usd.registry2_record standard / registry2_record_extended for extended states); a miss costs nothing but the
run's start fee. Liens and due-diligence reports are always off (they bill extra).
"""
import hashlib
import json
import os
import time
import urllib.request

from .. import secrets
from ..util import ROOT, config
from .registry_apify import match_key, strip_legal

ACTOR = "shelvick~business-entity-lien-search"
# The endings contractors use (punctuation is ignored by the registry, so "L.L.C." == "LLC").
ENDINGS = ["", "LLC", "Inc", "Incorporated", "Corp", "Corporation", "Co", "Company", "Ltd", "Limited"]
# Round 1 covers most businesses; round 2 runs only for names round 1 didn't find. Misses are free, so an
# unregistered name costs nothing either way, and a registered one stops after its first round.
ROUNDS = [["", "LLC", "Inc"], ["Incorporated", "Corp", "Corporation", "Co", "Company", "Ltd", "Limited"]]
MAX_NAMES_PER_RUN = 20  # actor input limit


def settings():
    c = config()
    r, g = c.get("rates_usd", {}), c.get("registry", {})
    return {"record": r.get("registry2_record", 0.005), "record_ext": r.get("registry2_record_extended", 0.04),
            "start": r.get("registry2_start", 0.00005), "states": set(g.get("states_secondary", [])),
            "extended": set(g.get("states_secondary_extended", [])), "max_records": 1}


def supported(state):
    return state in settings()["states"]


def is_active(status):
    st = str(status or "").lower()
    return ("good standing" in st or st.startswith("active")) and "inactive" not in st


def worst_case(n_names, state, endings=None):
    """True upper bound for one round: every variant of every name could return one billed record."""
    s = settings()
    endings = endings or max(ROUNDS, key=len)
    per_run = max(1, MAX_NAMES_PER_RUN // len(endings))
    rate = s["record_ext"] if state in s["extended"] else s["record"]
    return -(-n_names // per_run) * s["start"] + n_names * len(endings) * s["max_records"] * rate


def _call(names, state):
    token = secrets.get(config().get("secret_names", {}).get("apify_token", "APIFY_TOKEN"))
    H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"companyNames": names, "states": [state], "matchMode": "exact", "includeLiens": False,
            "maxRecordsPerCompany": settings()["max_records"], "reportType": "standard"}
    req = urllib.request.Request(f"https://api.apify.com/v2/acts/{ACTOR}/runs?waitForFinish=240",
                                 data=json.dumps(body).encode(), headers=H)
    run = json.load(urllib.request.urlopen(req, timeout=300))["data"]
    for _ in range(90):
        if run["status"] in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"):
            break
        time.sleep(10)
        run = json.load(urllib.request.urlopen(urllib.request.Request(
            f"https://api.apify.com/v2/actor-runs/{run['id']}", headers=H), timeout=60))["data"]
    items = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://api.apify.com/v2/datasets/{run['defaultDatasetId']}/items", headers=H), timeout=120))
    run = json.load(urllib.request.urlopen(urllib.request.Request(
        f"https://api.apify.com/v2/actor-runs/{run['id']}", headers=H), timeout=60))["data"]
    return items, float(run.get("usageTotalUsd") or 0), run["status"]


def lookup_many(names, state, budget, stage="registry"):
    """{name: result} for many listing names in one state, one paid run. Cached per (state, name)."""
    out, todo = {}, []
    for n in names:
        p = os.path.join(ROOT, "cache", "registry2", hashlib.sha1(f"{state}:{match_key(n)}".encode()).hexdigest()[:20] + ".json")
        if os.path.exists(p):
            out[n] = json.load(open(p))
        else:
            todo.append((n, p))
    if not todo:
        return out
    found, status, failed = {}, "SUCCEEDED", set()
    for endings in ROUNDS:
        names_left = [t for t in todo if t[0] not in found]
        if not names_left:
            break
        budget.check(stage, worst_case(len(names_left), state, endings))
        per_run = max(1, MAX_NAMES_PER_RUN // len(endings))
        for i in range(0, len(names_left), per_run):
            variants = {}
            for n, _ in names_left[i:i + per_run]:
                base = strip_legal(n)
                for e in endings:
                    variants[f"{base} {e}".strip()] = n
            items, cost, st = _call(list(variants), state)
            budget.charge(stage, cost, f"{state}: {len(variants)} exact variants ({'/'.join(e or 'none' for e in endings)}), run {st}")
            if st != "SUCCEEDED":
                status = st
            for it in items:
                if it.get("status") not in ("completed", "no_match"):  # failed / unavailable / not covered
                    failed.add(variants.get(it.get("query")))
                if it.get("status") == "completed" and it.get("legal_name"):
                    n = variants.get(it.get("query"))
                    if n and match_key(it["legal_name"]) == match_key(n):
                        rec = {"entityName": it["legal_name"], "status": it.get("entity_status"),
                               "registrationDate": it.get("formation_date"), "entityType": it.get("entity_type"),
                               "filingId": it.get("entity_id")}
                        if n not in found or (is_active(rec["status"]) and not is_active(found[n]["status"])):
                            found[n] = rec
    for n, p in todo:
        res = {"result": "registered" if n in found else "not_found", "state": state, "match": found.get(n),
               "queries": [f"{strip_legal(n)} (+ legal endings, exact)"], "provider": "registry2",
               "checked": time.strftime("%Y-%m-%d")}
        if status != "SUCCEEDED" or (n in failed and n not in found):
            res = {"result": "error", "state": state, "provider": "registry2",
                   "detail": status if status != "SUCCEEDED" else "registry lookup failed for this state"}
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            json.dump(res, open(p, "w"))
        out[n] = res
    return out
