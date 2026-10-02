"""Stage 2 (free): keep listings in the trade and normalize them into rows."""
import re
from collections import Counter

from . import location, niche
from .util import host, us_phone

STATUS_PRIMARY = "primary"      # trade is the primary Google category
STATUS_SECONDARY = "secondary"  # trade is only a secondary category
STATUS_NONE = "none"            # names the trade in the listing, no trade category


def status_label(prof, s):
    cat = prof["primary_category"]
    return {STATUS_PRIMARY: f"{cat} is the primary category", STATUS_SECONDARY: f"{cat} is only a secondary category",
            STATUS_NONE: f"No {cat} category"}[s]


def run(items, prof):
    related = set(prof.get("related_primary_categories") or [])
    names_re = re.compile(prof["exclude_names_regex"], re.I) if prof.get("exclude_names_regex") else None
    drops, rows = Counter(), []
    for i in items.values():
        primary = i.get("category") == prof["primary_category"]
        secondary = not primary and prof.get("category_id") in (i.get("category_ids") or [])
        if not primary and not secondary and i.get("category") not in related:
            drops["primary category not in the trade or a related trade"] += 1
            continue
        if names_re and names_re.search(i.get("title") or ""):
            drops["excluded by the trade profile's name rule"] += 1
            continue
        in_name = niche.term_hits(prof, i.get("title"))
        in_desc = niche.term_hits(prof, i.get("description"))
        if not primary and not secondary and not in_name and not in_desc:
            drops["trade word only in an excluded context"] += 1
            continue
        a = i.get("address_info") or {}
        site = host(i.get("url"))
        emails = sorted({c["value"].lower() for c in i.get("contact_info") or [] if c.get("type") == "mail"})
        matched = [e for e in emails if site and e.split("@")[-1] in (site, "www." + site)]
        rating = i.get("rating") or {}
        st = STATUS_PRIMARY if primary else STATUS_SECONDARY if secondary else STATUS_NONE
        rows.append({
            "category_status": status_label(prof, st), "_status": st,
            "name": i.get("title"), "primary_category": i.get("category"),
            "other_categories": "; ".join(i.get("additional_categories") or []),
            "phone": us_phone(i.get("phone")), "website": i.get("url") or "",
            "email_on_website_domain": "; ".join(matched),
            "other_emails_unverified": "; ".join(e for e in emails if e not in matched),
            "address": i.get("address") or "", "city": a.get("city") or "",
            "state": location.state_of(i.get("address")), "zip": a.get("zip") or "",
            "rating": rating.get("value") or "", "reviews": rating.get("votes_count") or 0,
            "claimed": "yes" if i.get("is_claimed") else "no",
            "trade_found_in": "name" if in_name else "description" if in_desc else "category only",
            "google_maps_url": i.get("check_url") or "", "place_id": i.get("place_id"), "cid": i.get("cid"),
            "latitude": i.get("latitude"), "longitude": i.get("longitude"),
        })
    order = [STATUS_PRIMARY, STATUS_SECONDARY, STATUS_NONE]
    rows.sort(key=lambda r: (order.index(r["_status"]), r["state"], r["city"], -int(r["reviews"] or 0)))
    return rows, drops
