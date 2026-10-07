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


# ---------- profiles built from any Google category (the web app's new-search form) ----------
GENERIC = {"builder", "builders", "contractor", "contractors", "company", "companies", "service", "services", "repair",
           "installer", "installers", "installation", "and", "the", "near", "me", "pro", "pros", "local", "shop",
           "store", "supplier", "agency", "firm", "consultant", "specialist", "designer", "maintenance", "of", "or"}
# Google display names that aren't the id with underscores turned into spaces
DISPLAY_NAMES = {"handyman": "Handyman/Handywoman/Handyperson", "hvac_contractor": "HVAC contractor",
                 "moving_company": "Mover", "waterproofing_company": "Waterproofing service",
                 "construction_company": "Construction company", "scaffolder": "Scaffolding service"}
CONTRACTOR_HINT = re.compile(r"contractor|builder|remodel|roof|construction|install|repair|mason|carpent|paint|plumb|"
                             r"electric|hvac|landscap|paving|fenc|deck|pool|gutter|siding|window|floor|concrete|handyman")
SUFFIXES = "(e|es|ed|s|ing|ings|er|ers)?"
TRADEY = re.compile(r"(contractor|builder|installer|service|company|designer|repair|remodeler|cleaner|mason|carpenter|"
                    r"electrician|plumber|painter|roofer|landscaper|architect|consultant|agency|firm|accountant|lawyer|"
                    r"attorney|dentist|doctor|clinic|specialist|inspector|technician)$")


def display_name(category_id):
    return DISPLAY_NAMES.get(category_id) or display(category_id)


def stem(word):
    """roofing -> roof, plumber -> plumb, painting -> paint; short words are left alone."""
    w = word.lower()
    for suf in ("ings", "ing", "ers", "er", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[: -len(suf)]
            break
    return w[:-1] if w.endswith("e") and len(w) >= 5 else w  # fence -> fenc (fences, fencing), landscape -> landscap


def suggest_roots(category_id):
    """The shortest broad word(s) for the trade: the head noun of the category, generic words dropped.
    'swimming_pool_contractor' -> ['pool'], 'roofing_contractor' -> ['roof'], 'deck_builder' -> ['deck']."""
    trade = ALIASES.get(category_id.replace("_", " "), category_id.replace("_", " "))
    words = [w for w in re.split(r"[^a-z]+", trade.lower()) if len(w) >= 3 and w not in GENERIC]
    if not words:
        words = [w for w in re.split(r"[^a-z]+", trade.lower()) if len(w) >= 3]
    if not words:
        return []
    head = words[-1]
    if head.endswith("ing") and len(words) > 1:  # 'gutter cleaning service' -> gutter, not clean
        head = words[-2]
    return [stem(head)]


def term_regex(roots):
    alts = "|".join(re.escape(r.strip().lower()) for r in roots if r.strip())
    return rf"\b(?:{alts}){SUFFIXES}\b"


def suggest_related(category_id, roots, cats=None):
    """Categories worth also searching (only when their listing mentions the keyword): categories whose id contains a
    root, plus the general-contractor set for building trades. Sorted by how many businesses Google has in them."""
    cats = cats if cats is not None else listings.categories(os.path.join(ROOT, "cache", "categories.json"))
    counts = {c["category_name"]: c.get("business_count") or 0 for c in cats}
    word = re.compile(term_regex(roots).replace(r"\b", "(?:^|_)", 1).replace(r"\b", "(?:$|_)"))
    out = [cid for cid in counts if cid != category_id and word.search(cid)]
    out = sorted(out, key=lambda c: (not TRADEY.search(c), -counts[c]))[:15]
    general = [c for c in GENERAL_CONTRACTOR_IDS if c not in out and c != category_id] \
        if CONTRACTOR_HINT.search(category_id) else []
    return [{"category_id": c, "category_name": display_name(c), "businesses": counts.get(c, 0),
             "suggested": bool(TRADEY.search(c)) or c in general} for c in out + general]


def from_category(category_id, roots, related_ids, label=None):
    """A confirmed trade profile from the new-search form. The person picked the category, the keyword and the
    related categories, which is the confirmation step."""
    roots = [r.strip().lower() for r in roots if r.strip()]
    if not roots:
        raise ValueError("a keyword is required")
    name = display_name(category_id)
    return {
        "slug": slug(category_id), "label": label or name, "confirmed": True,
        "primary_category": name, "category_id": category_id,
        "related_category_ids": list(related_ids),
        "related_primary_categories": [display_name(c) for c in related_ids],
        "listing_text_like": roots[0], "trade_noun": roots[0], "term_regex": term_regex(roots),
        "exclude_before_regex": "", "exclude_after_regex": "", "exclude_names_regex": "",
        "specialist_agency_regex": "|".join(re.escape(r) for r in roots),
        "franchise_names": [], "not_agency_domains": [], "lead_gen_industry_words": " ".join(roots),
        "confirmed_note": "Built from the web app's new-search form.",
    }
