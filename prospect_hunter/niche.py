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
# Keywords shown to people are always real words or phrases ("lawyer", "real estate"). Matching endings
# (lawyers, roofing, roofer) is done internally by term_regex(); a stem is never shown.
# Curated keywords for the verticals agencies sell to most. Key = a category id, or a prefix ending in "*".
KEYWORDS = {
    "lawyer": ["lawyer", "attorney", "law firm"], "*_lawyer": ["lawyer", "attorney", "law firm"],
    "*_attorney": ["attorney", "lawyer", "law firm"], "law_firm": ["law firm", "lawyer", "attorney"],
    "dentist": ["dentist", "dental"], "*_dentist": ["dentist", "dental"], "dental_clinic": ["dental", "dentist"],
    "emergency_dental_service": ["dental", "dentist"], "orthodontist": ["orthodontist", "orthodontic"],
    "chiropractor": ["chiropractor", "chiropractic"],
    "medical_spa": ["med spa", "medspa", "aesthetics"],
    "pest_control_service": ["pest", "exterminator"],
    "real_estate_agency": ["real estate", "realtor"], "real_estate_agents": ["real estate", "realtor"],
    "real_estate_agent": ["real estate", "realtor"],
    "insurance_agency": ["insurance"], "*_insurance_agency": ["insurance"], "insurance_broker": ["insurance"],
    "auto_repair_shop": ["auto repair", "mechanic", "car repair"], "car_repair": ["car repair", "auto repair", "mechanic"],
    "mechanic": ["mechanic", "auto repair"],
    "hvac_contractor": ["hvac", "heating", "air conditioning"], "plumber": ["plumber", "plumbing"],
    "electrician": ["electrician", "electrical"], "roofing_contractor": ["roofing", "roofer"],
    "house_cleaning_service": ["cleaning", "maid"], "cleaning_service": ["cleaning", "maid"],
    "gutter_cleaning_service": ["gutter"], "gutter_service": ["gutter"], "landscaper": ["landscaping", "landscaper"],
    "fence_contractor": ["fence", "fencing"], "concrete_contractor": ["concrete"], "deck_builder": ["deck"],
    "swimming_pool_contractor": ["pool"], "painter": ["painting", "painter"],
    "bathroom_remodeler": ["bathroom", "bath"], "kitchen_remodeler": ["kitchen"], "window_installation_service": ["window"],
    "garage_door_supplier": ["garage door"], "garage_door_repair_service": ["garage door"],
}
# Related categories people in a trade often file under, curated for common verticals: (pre-checked, offered unticked).
# These bypass the keyword-in-the-category-name match (Kitchen remodeler is where many bathroom remodelers are filed).
RELATED = {
    "bathroom_remodeler": (["kitchen_remodeler"], ["plumber", "tile_contractor", "flooring_contractor"]),
    "kitchen_remodeler": (["bathroom_remodeler"], ["cabinet_maker", "countertop_contractor", "plumber", "flooring_contractor"]),
    "roofing_contractor": ([], ["gutter_service", "siding_contractor"]),
    "deck_builder": ([], ["fence_contractor", "carport_and_pergola_builder", "landscaper", "patio_enclosure_supplier"]),
    "fence_contractor": ([], ["deck_builder", "landscaper"]),
    "hvac_contractor": ([], ["plumber", "electrician"]),
    "plumber": ([], ["hvac_contractor"]),
    "landscaper": ([], ["landscape_designer", "lawn_care_service", "tree_service"]),
    "painter": ([], ["dry_wall_contractor", "deck_builder"]),
}

# Verticals, so a related category from another vertical isn't pre-checked (real_estate_attorney for a realtor search).
VERTICALS = [("insurance", r"insurance"), ("legal", r"lawyer|attorney|law_firm|legal"),
             ("dental", r"dent|orthodont|periodont"), ("real_estate", r"real_estate|realtor"), ("auto", r"auto_|car_|mechanic"),
             ("medical", r"medical|clinic|doctor|physician|chiropract|spa")]
NOT_A_CLIENT = re.compile(r"association|school|college|university|academy|lessons|training|supplier|supply|store|"
                          r"wholesaler|manufacturer|factory|government|museum|club|society|union|organization|"
                          r"library|salon|_court|hall$|park$|^public_|_public_|thermal|^foot_|^outdoor_bath|^super_public|soup_kitchen|"
                          r"shared_use|commercial_kitchen")
# Trailing words that say nothing about the trade, and head words too generic to search on their own.
# Words that say what kind of business, not what trade: dropped so the distinctive word is left
# ('bathroom_remodeler' -> bathroom, 'garage_door_repair_service' -> garage door, 'window_installation_service' -> window).
DROP_TAIL = {"service", "services", "company", "shop", "center", "contractor", "contractors", "builder", "builders",
             "agency", "firm", "provider", "studio", "office", "business", "specialist", "remodeler", "installer",
             "installers", "installation", "repair", "cleaner", "cleaners", "cleaning", "supplier", "maintenance",
             "restoration", "removal", "consultant", "designer", "care", "control", "agent", "agents", "technician"}
GENERIC_HEAD = set()
# Activities: a related category doing a different one isn't the same client (window cleaning for a window installer).
ACTIVITY = {"cleaning", "cleaner", "cleaners", "tinting", "repair", "installation", "installer", "supply", "supplier",
            "store", "rental", "inspection", "inspector", "removal", "restoration", "painting", "wholesaler"}
GENERIC = DROP_TAIL | GENERIC_HEAD | {"and", "the", "of", "or"}
DISPLAY_NAMES = {"handyman": "Handyman/Handywoman/Handyperson", "hvac_contractor": "HVAC contractor",
                 "moving_company": "Mover", "waterproofing_company": "Waterproofing service",
                 "construction_company": "Construction company", "scaffolder": "Scaffolding service"}
CONTRACTOR_HINT = re.compile(r"contractor|builder|remodel|roof|construction|install|repair|mason|carpent|paint|plumb|"
                             r"electric|hvac|landscap|paving|fenc|deck|pool|gutter|siding|window|floor|concrete|handyman")
TRADEY = re.compile(r"(contractor|builder|installer|service|company|designer|repair|remodeler|cleaner|mason|carpenter|"
                    r"electrician|plumber|painter|roofer|landscaper|architect|consultant|agency|agents|firm|accountant|"
                    r"lawyer|attorney|dentist|doctor|clinic|specialist|inspector|technician|broker|shop|spa)$")
SUFFIXES = "(e|es|ed|s|ing|ings|er|ers)?"


def display_name(category_id):
    return DISPLAY_NAMES.get(category_id) or display(category_id)


def stem(word):
    """Internal only: roofing -> roof, plumber -> plumb, fence -> fenc, so one pattern matches every ending."""
    w = word.lower()
    for suf in ("ings", "ing", "ers", "er", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[: -len(suf)]
            break
    return w[:-1] if w.endswith("e") and len(w) >= 5 else w


def curated(category_id):
    if category_id in KEYWORDS:
        return KEYWORDS[category_id]
    for k, v in KEYWORDS.items():
        if k.startswith("*") and category_id.endswith(k[1:]):
            return v
    return None


def suggest_roots(category_id):
    """Real words for the trade, shortest and broadest first: 'lawyer' -> lawyer, attorney, law firm;
    'real_estate_agent' -> real estate; 'window_installation_service' -> window installation; 'deck_builder' -> deck."""
    c = curated(category_id)
    if c:
        return list(c)
    alias = ALIASES.get(category_id.replace("_", " "))
    words = [w for w in re.split(r"[^a-z]+", (alias or category_id).lower()) if w]
    while len(words) > 1 and words[-1] in DROP_TAIL:
        words.pop()
    if not words:
        return []
    # two distinctive words left ('garage door', 'water damage'): keep the phrase, one alone is too broad
    return [" ".join(words[-2:])] if len(words) >= 2 else [words[-1]]


def _word_pattern(root):
    parts = root.strip().lower().split()
    if not parts:
        return ""
    *lead, last = parts
    return r"\s+".join([re.escape(w) for w in lead] + [re.escape(stem(last)) + SUFFIXES])


def _id_pattern(root):
    """Category ids: the words as written (plus plural), or the stem when it's long enough not to collide
    ('heating' must not match 'metal_heat_treating'; 'landscaping' should match 'landscape_designer')."""
    parts = root.strip().lower().split()
    *lead, last = parts
    st = stem(last)
    tail = (re.escape(st) + "[a-z]*") if len(st) >= 5 else (re.escape(last) + "s?")
    return "_".join([re.escape(w) for w in lead] + [tail])


def term_regex(roots):
    alts = "|".join(p for p in (_word_pattern(r) for r in roots) if p)
    return rf"\b(?:{alts})\b"


def text_likes(roots):
    """Provider-side 'contains' strings: the phrase with its last word stemmed, so %roof% finds roofer and roofing."""
    out = []
    for r in roots:
        parts = r.strip().lower().split()
        if parts:
            out.append(" ".join(parts[:-1] + [stem(parts[-1])]))
    return out


def vertical(category_id):
    return next((v for v, rx in VERTICALS if re.search(rx, category_id)), None)


def suggest_related(category_id, roots, cats=None):
    """Categories to also search (only where the listing uses a keyword). Pre-checked: trade-like categories in the
    same vertical. Shown unchecked: everything else that matched. Associations, schools, suppliers, stores and the
    like aren't clients and are left out."""
    cats = cats if cats is not None else listings.categories(os.path.join(ROOT, "cache", "categories.json"))
    counts = {c["category_name"]: c.get("business_count") or 0 for c in cats}
    pats = [re.compile(r"(?:^|_)" + _id_pattern(r) + r"(?:$|_)") for r in roots if r.strip()]
    mine = vertical(category_id)
    out = [cid for cid in counts if cid != category_id and any(p.search(cid) for p in pats) and not NOT_A_CLIENT.search(cid)
           and counts[cid] >= 500]  # tiny categories are mostly mislabels
    out = sorted(out, key=lambda c: (not TRADEY.search(c), -counts[c]))[:20]
    general = [c for c in GENERAL_CONTRACTOR_IDS if c not in out and c != category_id] \
        if CONTRACTOR_HINT.search(category_id) and mine is None else []
    mine_acts = set(category_id.split("_")) & ACTIVITY
    rows = [{"category_id": c, "category_name": display_name(c), "businesses": counts.get(c, 0),
             "suggested": c in general or (bool(TRADEY.search(c)) and vertical(c) in (None, mine)
                                           and not (set(c.split("_")) & ACTIVITY) - mine_acts)}
            for c in out + general]
    on, off = RELATED.get(category_id, ([], []))
    curated_rows = [{"category_id": c, "category_name": display_name(c), "businesses": counts.get(c, 0), "suggested": c in on}
                    for c in on + off if c in counts and c != category_id]
    have = {r["category_id"] for r in curated_rows}
    rows = curated_rows + [r for r in rows if r["category_id"] not in have]
    # pre-checked first; a few unticked options after them
    return [r for r in rows if r["suggested"]] + [r for r in rows if not r["suggested"]][:8]


def from_category(category_id, roots, related_ids, label=None):
    """A confirmed trade profile from the new-search form. The person picked the category, the keywords and the
    related categories, which is the confirmation step."""
    roots = [" ".join(r.strip().lower().split()) for r in roots if r.strip()]
    if not roots:
        raise ValueError("a keyword is required")
    name = display_name(category_id)
    likes = text_likes(roots)
    return {
        "slug": slug(category_id), "label": label or name, "confirmed": True,
        "primary_category": name, "category_id": category_id,
        "related_category_ids": list(related_ids),
        "related_primary_categories": [display_name(c) for c in related_ids],
        "keywords": roots, "listing_text_like": likes[0], "listing_text_likes": likes[:3],
        "trade_noun": roots[0], "term_regex": term_regex(roots),
        "exclude_before_regex": "", "exclude_after_regex": "", "exclude_names_regex": "",
        "specialist_agency_regex": "|".join(re.escape(r) for r in likes),
        "franchise_names": [], "not_agency_domains": [], "lead_gen_industry_words": " ".join(roots),
        "confirmed_note": "Built from the web app's new-search form.",
    }
