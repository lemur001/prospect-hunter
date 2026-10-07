"""Stage 2 (free): normalize every pulled listing into a row and tag how it fits the trade. Nothing is dropped:
each row carries its evidence, and filters decide later what shows. Paid stages only run on rows that pass."""
import re
from collections import Counter

from . import location, niche
from .merge import clean_email
from .util import host, us_phone

STATUS_PRIMARY = "primary"      # trade is the primary Google category
STATUS_SECONDARY = "secondary"  # trade is only a secondary category
STATUS_NONE = "none"            # names the trade in the listing, no trade category

FIT_LABELS = {
    "primary": "Trade is the primary category",
    "secondary": "Trade is a secondary category",
    "related": "Related trade (no trade category)",
    "other": "Other trade (no trade category)",
}


def status_label(prof, s):
    cat = prof["primary_category"]
    return {STATUS_PRIMARY: f"{cat} is the primary category", STATUS_SECONDARY: f"{cat} is only a secondary category",
            STATUS_NONE: f"No {cat} category"}[s]


def raw_hits(prof, text):
    """Every mention of the trade word, including false contexts (pool deck, deck staining)."""
    return len(re.findall(prof["term_regex"], text or "", re.I))


def services_text(i, limit=None):
    """Google services as one line. With limit, whole items only, then '+N more'."""
    items = [s.get("title") or "" for s in i.get("services") or [] if isinstance(s, dict) and s.get("title")]
    if limit is None:
        return " | ".join(items)
    out, n = [], 0
    for t in items:
        if n + len(t) > limit and out:
            break
        out.append(t)
        n += len(t) + 3
    rest = len(items) - len(out)
    return " | ".join(out) + (f" +{rest} more" if rest else "")


def city_of(i):
    """address_info.city, else parsed from the address ('123 Main St, Minooka, IL 60447')."""
    a = i.get("address_info") or {}
    if a.get("city"):
        return a["city"]
    m = re.search(r"([^,]+),\s*[A-Z]{2}\s+\d{5}", i.get("address") or "")
    return m.group(1).strip() if m else ""


def topic_hits(prof, i):
    """Review topics are {word: count}; count the ones that are the trade word."""
    word = re.compile(prof["term_regex"], re.I)
    return sum(int(n or 0) for k, n in (i.get("place_topics") or {}).items() if word.fullmatch(k or ""))


def run(items, prof):
    related = set(prof.get("related_primary_categories") or [])
    names_re = re.compile(prof["exclude_names_regex"], re.I) if prof.get("exclude_names_regex") else None
    tags, rows = Counter(), []
    for i in items.values():
        ids = i.get("category_ids") or []
        primary = i.get("category") == prof["primary_category"] or (bool(ids) and ids[0] == prof.get("category_id"))
        secondary = not primary and prof.get("category_id") in ids
        fit = "primary" if primary else "secondary" if secondary else \
            "related" if i.get("category") in related else "other"
        in_name = niche.term_hits(prof, i.get("title"))
        in_desc = niche.term_hits(prof, i.get("description"))
        svc = services_text(i)
        in_svc = niche.term_hits(prof, svc)
        any_raw = raw_hits(prof, i.get("title")) + raw_hits(prof, i.get("description")) + raw_hits(prof, svc)
        found_in = "name" if in_name else "description" if in_desc else "Google services" if in_svc else \
            "wrong sense only" if any_raw else "not on profile"
        a = i.get("address_info") or {}
        site = host(i.get("url"))
        emails = sorted({e for e in (clean_email(c.get("value")) for c in i.get("contact_info") or []
                                     if c.get("type") == "mail") if e})
        matched = [e for e in emails if site and e.split("@")[-1] in (site, "www." + site)]
        rating = i.get("rating") or {}
        st = STATUS_PRIMARY if primary else STATUS_SECONDARY if secondary else STATUS_NONE
        excluded_name = bool(names_re and names_re.search(i.get("title") or ""))
        topics = topic_hits(prof, i)
        # The provider's keyword filter is a substring match ("%deck%" finds "Cudeck"). A business outside the trade's
        # categories with no whole-word keyword anywhere on its profile was pulled by that alone: it never enters.
        drop = "" if fit in ("primary", "secondary") or any_raw or topics else \
            "keyword only inside another word on the profile (provider substring match)"
        tags[fit] += 1
        rows.append({
            "category_status": status_label(prof, st), "_status": st,
            "category_fit": FIT_LABELS[fit],
            "name": i.get("title"), "primary_category": i.get("category"),
            "other_categories": "; ".join(i.get("additional_categories") or []),
            "phone": us_phone(i.get("phone")), "website": i.get("url") or "",
            "email_on_website_domain": "; ".join(matched),
            "other_emails_unverified": "; ".join(e for e in emails if e not in matched),
            "address": i.get("address") or "", "city": city_of(i),
            "state": location.state_of(i.get("address")), "zip": a.get("zip") or "",
            "service_area": "yes" if not a.get("address") else "no",
            "rating": rating.get("value") or "", "reviews": rating.get("votes_count") or 0,
            "claimed": "yes" if i.get("is_claimed") else "no",
            "photos": int(i.get("total_photos") or 0),
            "has_description": "yes" if (i.get("description") or "").strip() else "no",
            "has_hours": "yes" if ((i.get("work_time") or {}).get("work_hours") or {}).get("timetable") else "no",
            "trade_found_in": found_in,
            "trade_in_google_services": in_svc,
            "trade_in_review_topics": topics, "_drop": drop,
            "trade_word_in_name": "yes" if raw_hits(prof, i.get("title")) else "",
            "google_services": services_text(i, 450),
            "excluded_by_name_rule": "yes" if excluded_name else "",
            "google_maps_url": i.get("check_url") or "", "place_id": i.get("place_id"), "cid": i.get("cid"),
            "latitude": i.get("latitude"), "longitude": i.get("longitude"),
        })
    order = [STATUS_PRIMARY, STATUS_SECONDARY, STATUS_NONE]
    rows.sort(key=lambda r: (order.index(r["_status"]), r["state"], r["city"], -int(r["reviews"] or 0)))
    return rows, tags
