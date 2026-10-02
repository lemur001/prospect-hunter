"""Stage 1 (paid): pull listings for the trade and location from the business-listings provider.

Three queries, like the deck project: businesses whose primary category is the trade; businesses in related
categories that name the trade in their listing; and (via the category filter) businesses with the trade as
a secondary category. Pages are cached under runs/<run>/raw/, so a re-run never pays twice.
"""
import glob
import json
import os

from . import location
from .providers import listings_dataforseo as listings


def jobs(prof, loc, criteria):
    base = location.filters(loc) + ["and", ["rating.votes_count", ">=", int(criteria.get("min_reviews") or 0)]]
    like = prof.get("listing_text_like")
    out = []
    if prof.get("primary_category"):
        out.append(("primary", {"filters": [["category", "=", prof["primary_category"]], "and"] + base}))
    if prof.get("category_id"):
        out.append(("category", {"categories": [prof["category_id"]],
                                 "filters": [["category", "<>", prof.get("primary_category", "")], "and"] + base}))
    if like and prof.get("related_category_ids"):
        out.append(("related", {"categories": prof["related_category_ids"],
                                "filters": [[["title", "ilike", f"%{like}%"], "or", ["description", "ilike", f"%{like}%"]],
                                            "and", ["category", "<>", prof.get("primary_category", "")], "and"] + base}))
    return out


def run(run_dir, prof, loc, criteria, budget, log=print, max_pages=None):
    raw = os.path.join(run_dir, "raw")
    total_cost = 0.0
    for name, query in jobs(prof, loc, criteria):
        offset, total = 0, None
        while total is None or offset < total:
            if max_pages is not None and offset // 1000 >= max_pages:
                break
            res, spent = listings.search_page(query, offset, os.path.join(raw, f"{name}-{offset:05d}.json"),
                                              budget, "listings")
            total_cost += spent
            total = res.get("total_count") or 0
            log(f"  {name}: offset {offset}, {len(res.get('items') or [])} of {total:,}")
            offset += 1000
    return total_cost


def items(run_dir, loc):
    """Unique listings from the cached pages, trimmed to the exact location."""
    out = {}
    for f in sorted(glob.glob(os.path.join(run_dir, "raw", "*.json"))):
        for i in json.load(open(f)).get("items") or []:
            if location.contains(loc, i):
                out.setdefault(i["place_id"], i)
    return out
