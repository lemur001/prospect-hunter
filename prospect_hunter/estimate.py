"""Instant, free cost estimate for a search, before anything is paid for.

How it works:
- Google's free category list says how many businesses each category has (worldwide).
- The national deck-builder pull (9,307 real US listings with 10+ reviews) calibrates two ratios: rows per category
  business for the trade's own category, and rows per related-category business for the keyword query.
- The same pull's map of where home-service businesses are says what share of them a radius or a state holds.
- Review counts: the share of businesses at or above min_reviews, from the same pull.
This is a rough range (about half to double). The exact count is a paid query (about a cent per query), and the run
itself can never spend more than its budget.
"""
import json
import math
import os

from . import location
from .providers import listings_dataforseo as listings
from .providers import reviews_dataforseo as reviews_provider
from .util import ROOT, load

CALIBRATION = {"k_category": 0.0851, "k_related": 0.00112, "in_trade": 0.94, "pass_rating_4": 0.93,
               "registry_share": 0.03, "registry_usd_each": 0.006, "source": "deck-builder national pull, 2026-09-27"}
DENSITY = os.path.join(ROOT, "cache", "density.json")
DENSITY_RUN = os.path.join(ROOT, "runs", "deck-builder-national-10rev", "all_rows.json")


def _density():
    """Business locations from the national calibration pull, rounded to 0.1 degree cells, with counts per state."""
    d = load(DENSITY)
    if d:
        return d
    rows = load(DENSITY_RUN, [])
    cells, states = {}, {}
    for r in rows:
        if r.get("latitude") is None:
            continue
        k = f"{round(r['latitude'], 1)},{round(r['longitude'], 1)}"
        cells[k] = cells.get(k, 0) + 1
        if r.get("state"):
            states[r["state"]] = states.get(r["state"], 0) + 1
    d = {"total": sum(cells.values()), "cells": cells, "states": states}
    if d["total"]:
        json.dump(d, open(DENSITY, "w"))
    return d


def location_share(loc):
    d = _density()
    if not d.get("total"):
        return 1.0
    if loc["type"] == "national":
        return 1.0
    if loc["type"] == "state":
        return max(d["states"].get(loc["state"], 0), 1) / d["total"]
    n = 0
    for k, c in d["cells"].items():
        lat, lng = map(float, k.split(","))
        if location.haversine_mi(loc["lat"], loc["lng"], lat, lng) <= loc["miles"] + 4:
            n += c
    return max(n, 0.5) / d["total"]


def reviews_factor(min_reviews):
    """Share of businesses with at least min_reviews, relative to 10+ (what the calibration pull used)."""
    m = max(int(min_reviews or 0), 0)
    if m >= 10:
        return min(1.0, (10 / m) ** 0.7)
    return min(3.0, (10 / max(m, 1)) ** 0.5)


def estimate(prof, loc, criteria):
    cats = {c["category_name"]: c.get("business_count") or 0
            for c in listings.categories(os.path.join(ROOT, "cache", "categories.json"))}
    share = location_share(loc)
    rf = reviews_factor(criteria.get("min_reviews"))
    k = CALIBRATION
    cat_rows = k["k_category"] * cats.get(prof.get("category_id"), 0) * share * rf
    rel_bc = sum(cats.get(c, 0) for c in prof.get("related_category_ids") or [])
    n_kw = len((prof.get("listing_text_likes") or [prof.get("listing_text_like")])[:3]) if prof.get("related_category_ids") else 0
    # extra keywords mostly find the same businesses again; count each extra one as a third more
    # How often the keyword shows up in related categories' listings scales with how common the trade is: calibrated on
    # deck builders, so a trade whose own category is twice as big is assumed to be mentioned about twice as often.
    kw_factor = min(5.0, max(0.2, cats.get(prof.get("category_id"), 0) / max(1, cats.get("deck_builder", 54206))))
    rel_rows = k["k_related"] * rel_bc * share * rf * kw_factor * (1 + 0.33 * max(0, n_kw - 1))
    per_req, per_row = listings.rates()

    queries = (1 if prof.get("category_id") else 0) + n_kw

    def listing_cost(rows_a, rows_b):
        pages = max(1, math.ceil(rows_a / 1000)) + (max(n_kw, math.ceil(rows_b / 1000)) if n_kw else 0)
        return pages * per_req + (rows_a + rows_b) * per_row

    rows = cat_rows + (rel_rows if prof.get("related_category_ids") else 0)
    out = {"rows": round(rows), "rows_low": round(rows * 0.5), "rows_high": round(rows * 2), "queries": queries,
           "location_share": round(share, 5), "lines": []}
    lc = listing_cost(cat_rows, rel_rows if prof.get("related_category_ids") else 0)
    lines = [{"stage": "Business listings from Google", "usd": lc, "low": lc * 0.5, "high": lc * 2,
              "detail": f"About {rows:,.0f} businesses. ${per_req} per search request ({queries} requests) plus ${per_row} per business found."}]
    if criteria.get("max_days_since_last_review") is not None:
        n = rows * k["in_trade"] * (k["pass_rating_4"] if criteria.get("min_rating") else 1)
        u = n * reviews_provider.rate()
        rated = f" rated {criteria['min_rating']:.1f}+" if criteria.get("min_rating") else ""
        lines.append({"stage": "Date of each business's latest review", "usd": u, "low": u * 0.5, "high": u * 2,
                      "detail": f"About {n:,.0f} businesses{rated} that do this work, ${reviews_provider.rate()} each. "
                                "Same price whatever time window you pick."})
    if criteria.get("registry_check") in ("check", "flagged"):
        u = rows * k["registry_share"] * k["registry_usd_each"]
        lines.append({"stage": "State business records lookups", "usd": u, "low": u * 0.5, "high": u * 3,
                      "detail": "Only for the few listings we can't tell are real businesses."})
    lines.append({"stage": "Website checks, lead-gen check, agency detection", "usd": 0, "low": 0, "high": 0, "detail": "Free."})
    out["lines"] = [{**x, "usd": round(x["usd"], 2), "low": round(x["low"], 2), "high": round(x["high"], 2)} for x in lines]
    out["usd"] = round(sum(x["usd"] for x in lines), 2)
    out["low"] = round(sum(x["low"] for x in lines), 2)
    out["high"] = round(sum(x["high"] for x in lines), 2)
    out["note"] = ("A rough range, based on how many businesses Google lists in these categories and where they are. "
                   "If spending reaches 50% over the high end, the search pauses and asks you before spending more.")
    out["pause_at"] = round(max(0.10, out["high"] * 1.5), 2)
    return out
