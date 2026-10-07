"""Stage 1 (paid): pull listings for the trade and location from the business-listings provider.

Two queries: everyone with the trade's category (primary or secondary), and businesses in related categories that
name the trade in their listing. Pages are cached under runs/<run>/raw/, so a re-run never pays twice.
"""
import glob
import hashlib
import json
import os

from . import location
from .providers import listings_dataforseo as listings


MAX_CONDITIONS = 8  # provider limit per query (error 40501 above it)


def _conditions(f):
    return sum(_conditions(x) for x in f) if isinstance(f, list) and f and isinstance(f[0], list) \
        else (1 if isinstance(f, list) and len(f) == 3 and isinstance(f[0], str) else
              sum(_conditions(x) for x in f if isinstance(x, list)))


def jobs(prof, loc, criteria):
    base = location.filters(loc) + ["and", ["rating.votes_count", ">=", int(criteria.get("min_reviews") or 0)]]
    like = prof.get("listing_text_like")
    out = []
    if prof.get("category_id"):
        # one query for everyone with the trade's category, primary or secondary (matching by id, not by display
        # name, which differs for some categories, e.g. handyman -> "Handyman/Handywoman/Handyperson")
        out.append(("category", {"categories": [prof["category_id"]], "filters": base}))
    elif prof.get("primary_category"):
        out.append(("primary", {"filters": [["category", "=", prof["primary_category"]], "and"] + base}))
    likes = prof.get("listing_text_likes") or ([like] if like else [])
    if likes and prof.get("related_category_ids"):
        # one query per keyword (the provider allows 8 conditions, so a query has room for one keyword's two)
        for n, lk in enumerate(likes[:3]):
            out.append(("related" if n == 0 else f"related{n + 1}", {
                "categories": prof["related_category_ids"],
                "filters": [[["title", "ilike", f"%{lk}%"], "or", ["description", "ilike", f"%{lk}%"]],
                            "and", ["category", "<>", prof.get("primary_category", "")], "and"] + base}))
    for name, q in out:
        n = _conditions(q["filters"])
        if n > MAX_CONDITIONS:
            raise ValueError(f"query {name!r} has {n} filter conditions; the provider allows {MAX_CONDITIONS}")
    return out


def run(run_dir, prof, loc, criteria, budget, log=print, max_pages=None):
    raw = os.path.join(run_dir, "raw")
    total_cost = 0.0
    for name, query in jobs(prof, loc, criteria):
        offset, total = 0, None
        while total is None or offset < total:
            if max_pages is not None and offset // 1000 >= max_pages:
                break
            # cache key includes the exact query, so a changed filter never reuses stale pages
            qkey = hashlib.sha1(json.dumps(query, sort_keys=True).encode()).hexdigest()[:10]
            res, spent = listings.search_page(query, offset, os.path.join(raw, f"{name}-{qkey}-{offset:05d}.json"),
                                              budget, "listings")
            total_cost += spent
            total = res.get("total_count") or 0
            log(f"  {name}: offset {offset}, {len(res.get('items') or [])} of {total:,}")
            offset += res.get("_limit") or 1000
    return total_cost


def items(run_dir, loc):
    """Unique listings from the cached pages, trimmed to the exact location."""
    out = {}
    for f in sorted(glob.glob(os.path.join(run_dir, "raw", "*.json"))):
        for i in json.load(open(f)).get("items") or []:
            if location.contains(loc, i):
                out.setdefault(i["place_id"], i)
    return out
