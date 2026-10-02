"""Trade profiles: what counts as being in the trade, on Google and on a website. Data, not code.

A new trade gets a draft profile built from the listings provider's free category list. A person reviews
and sets "confirmed": true before any paid stage runs for it.
"""
import os
import re

from .providers import listings_dataforseo as listings
from .util import ROOT, dump, load, slug

NICHES_DIR = os.path.join(ROOT, "niches")
GENERAL_CONTRACTOR_IDS = ["general_contractor", "contractor", "construction_company", "handyman", "remodeler",
                          "renovation_contractor"]


def path(s):
    return os.path.join(NICHES_DIR, slug(s) + ".json")


def get(name):
    p = path(name)
    if os.path.exists(p):
        return load(p)
    for f in os.listdir(NICHES_DIR):  # match by label or category too
        prof = load(os.path.join(NICHES_DIR, f))
        if name.lower() in (prof["label"].lower(), prof.get("category_id", ""), prof.get("primary_category", "").lower()):
            return prof
    return None


# Trades Google files under a different category name.
ALIASES = {"tuckpointing": "masonry contractor", "tuck pointing": "masonry contractor", "brick repair": "masonry contractor",
           "pavers": "paving contractor", "brick paving": "paving contractor", "hardscaping": "landscaper",
           "gutters": "gutter cleaning service", "decks": "deck builder", "fencing": "fence contractor",
           "plumbing": "plumber", "electrical": "electrician", "ac repair": "hvac contractor"}


def suggest(trade):
    """Draft a profile for a new trade from the free category list. Returns (profile, candidate categories)."""
    cats = listings.categories(os.path.join(ROOT, "cache", "categories.json"))
    original = trade
    trade = ALIASES.get(trade.lower().strip(), trade)
    generic = {"builder", "builders", "contractor", "contractors", "company", "companies", "service", "services",
               "repair", "installer", "installers", "installation", "and", "the", "near", "me", "pro", "pros", "local"}
    words = [w for w in re.split(r"[^a-z]+", trade.lower()) if len(w) >= 3]
    distinct = [w.rstrip("s") for w in words if w not in generic] or [w.rstrip("s") for w in words]
    tradey = re.compile(r"(contractor|builder|installer|service|repair|company|designer|mason|carpenter|cleaning)$")
    scored = []
    for c in cats:  # entries look like {"category_name": "deck_builder", "business_count": 12345}
        cid = (c.get("category_name") or "").lower()
        hits = sum(1 for s in distinct if s in cid)
        if hits:
            scored.append((-hits, 0 if tradey.search(cid) else 1, -(c.get("business_count") or 0), cid,
                           c.get("business_count") or 0))
    scored.sort()
    candidates = [{"category_id": cid, "category_name": display(cid), "listings_in_provider": n}
                  for *_, cid, n in scored[:25]]
    best = candidates[0] if candidates else {"category_id": "", "category_name": trade.title()}
    term = sorted(distinct, key=len, reverse=True)[0]
    prof = {
        "slug": slug(original), "label": original.strip().capitalize(), "confirmed": False,
        "primary_category": best["category_name"], "category_id": best["category_id"],
        "related_category_ids": GENERAL_CONTRACTOR_IDS[:],
        "related_primary_categories": ["General contractor", "Construction company", "Contractor",
                                       "Handyman/Handywoman/Handyperson", "Remodeler", "Renovation contractor"],
        "listing_text_like": term,
        "trade_noun": term,
        "term_regex": rf"\b{re.escape(term)}(s|es|ing)?\b",
        "exclude_before_regex": "", "exclude_after_regex": "", "exclude_names_regex": "",
        "specialist_agency_regex": re.escape(term),
        "franchise_names": [], "not_agency_domains": [],
        "lead_gen_industry_words": " ".join(words),
    }
    return prof, candidates


def display(category_id):
    """'deck_builder' -> 'Deck builder' (Google's display form for most categories)."""
    return category_id.replace("_", " ").capitalize()


def save(prof):
    dump(path(prof["slug"]), prof)
    return path(prof["slug"])


def term_hits(prof, text):
    """Count trade mentions, skipping the profile's false contexts (e.g. 'roof deck', 'deck staining')."""
    if not text:
        return 0
    word = re.compile(prof["term_regex"], re.I)
    before = re.compile(prof["exclude_before_regex"], re.I) if prof.get("exclude_before_regex") else None
    after = re.compile(prof["exclude_after_regex"], re.I) if prof.get("exclude_after_regex") else None
    n = 0
    for m in word.finditer(text):
        if before and before.search(text[max(0, m.start() - 20):m.start()]):
            continue
        if after and after.search(text[m.end():m.end() + 25]):
            continue
        n += 1
    return n
