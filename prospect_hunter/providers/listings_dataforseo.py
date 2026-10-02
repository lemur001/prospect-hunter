"""Business-listings provider, DataForSEO adapter (business_data/business_listings/search/live).
Pricing (config rates_usd): per request + per returned row; 1,000 rows max per request."""
import base64
import json
import os
import urllib.request

from .. import secrets
from ..util import config

URL = "https://api.dataforseo.com/v3/business_data/business_listings/search/live"
CATEGORIES_URL = "https://api.dataforseo.com/v3/business_data/business_listings/categories"


def _auth():
    names = config().get("secret_names", {})
    tok = f"{secrets.get(names.get('dataforseo_login', 'DATAFORSEO_LOGIN'))}:" \
          f"{secrets.get(names.get('dataforseo_password', 'DATAFORSEO_PASSWORD'))}"
    return "Basic " + base64.b64encode(tok.encode()).decode()


def _post(url, body, timeout=300):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Authorization": _auth(), "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def rates():
    r = config().get("rates_usd", {})
    return r.get("listings_request", 0.012), r.get("listings_row", 0.00036)


def cost(requests, rows):
    per_req, per_row = rates()
    return requests * per_req + rows * per_row


def search_page(query, offset, cache_path, budget, stage):
    """One page of results. The row limit is sized to what the remaining budget can pay for (at most 1,000),
    so a request can never cost more than what's left. Cached: a re-run never pays twice."""
    if os.path.exists(cache_path):
        return json.load(open(cache_path)), 0.0
    per_req, per_row = rates()
    limit = min(1000, int((budget.remaining - per_req) / per_row)) if per_row else 1000
    if limit < 1:
        budget.check(stage, cost(1, 1))  # raises with the shortfall
    budget.check(stage, cost(1, limit))
    task = {**query, "limit": limit, "offset": offset, "order_by": ["rating.votes_count,desc"]}
    t = _post(URL, [task])["tasks"][0]
    if t["status_code"] != 20000:
        raise RuntimeError(f"listings provider error {t['status_code']}: {t['status_message']}")
    res = t["result"][0] or {"items": [], "total_count": 0}
    res["_limit"] = limit
    spent = t.get("cost") or 0
    budget.charge(stage, spent, f"offset {offset}, {len(res.get('items') or [])} rows")
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    json.dump(res, open(cache_path, "w"))
    return res, spent


def categories(cache_path):
    """Every Google category id with its display name. Free endpoint, cached."""
    if os.path.exists(cache_path):
        return json.load(open(cache_path))
    req = urllib.request.Request(CATEGORIES_URL, headers={"Authorization": _auth()})
    t = json.load(urllib.request.urlopen(req, timeout=120))["tasks"][0]
    if (t.get("cost") or 0) > 0:
        raise RuntimeError("categories endpoint is no longer free; stopping")
    res = t["result"] or []
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    json.dump(res, open(cache_path, "w"))
    return res
