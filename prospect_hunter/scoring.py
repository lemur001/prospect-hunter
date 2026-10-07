"""Signal flags, priority tier/score and agency type, generalized from the deck project.

Tier 1: sells the trade on its website but the trade isn't its primary Google category.
Tier 2: other businesses without the trade as their primary category.
Tier 3: the trade is already the primary Google category.
The score adds growth gaps (no ads, no analytics, no/slow/insecure site, DIY builder, outdated, no social) and
fit (review count, rating, reachable). Weights live in WEIGHTS so an install can tune them.
"""
import re
from collections import Counter

DIY = {"Wix", "Squarespace", "GoDaddy", "Duda", "Weebly", "Hibu", "Google Sites", "Thryv", "Yodle/Web.com"}
WEIGHTS = {"no_site": 3, "site_down": 3, "slow": 2, "insecure": 2, "no_ads": 3, "no_analytics": 2, "franchise": -3,
           "diy": 1, "outdated": 1, "no_social": 1, "reviews_sweet_spot": 2, "reviews_ok": 1, "rating_45": 1,
           "has_email": 1, "has_phone": 1}
OUTDATED_YEAR = 2023
PLATFORMS = {"Hibu", "Thryv", "UENI", "Yodle / Web.com", "ReachLocal / LocaliQ", "Townsquare Interactive", "ProPhone",
             "Scorpion", "Marketing 360 (marketing360.com)", "Jobber"}
NOT_AGENCY = re.compile(r"site builder|platform, not an agency|squirrly|shopify|plugin|wpconsent|cookie|"
                        r"^[^a-z0-9]*$|^[\W_]{3,}|elementor|yoast|rankmath|jetpack", re.I)
CONTRACTOR_NICHE = re.compile(r"contractor|builder|remodel|roof|home ?service|handyman|kitchen|bath|construction|trades|"
                              r"hvac|plumb|serviceline|sites4contractors|map ?pack|local ?service|home ?pro", re.I)


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def flags(r):
    checked = r.get("trade_mentions_on_site", "") != ""
    mentions = int(num(r.get("trade_mentions_on_site")))
    no_site = not r["website"]
    return {
        "checked": checked,
        "primary": r["_status"] == "primary",
        "secondary": r["_status"] == "secondary",
        "trade_strong": checked and (bool(r.get("trade_page_url")) or r.get("trade_in_title") == "yes" or mentions >= 3),
        "no_site": no_site,
        "site_down": bool(r["website"]) and bool(r.get("website_fetch_error")) and not checked,
        "slow": num(r.get("homepage_seconds")) > 3,
        "insecure": r.get("https") == "no",
        "no_ads": checked and r.get("google_ads_tag") == "no" and r.get("meta_pixel") == "no",
        "no_analytics": checked and r.get("google_analytics") == "no",
        "ad_tags": checked and (r.get("google_ads_tag") == "yes" or r.get("meta_pixel") == "yes"),
        "utm_link": "utm_" in r["website"],
        "has_marketing": (checked and (r.get("google_ads_tag") == "yes" or r.get("meta_pixel") == "yes")) or "utm_" in r["website"],
        "diy": r.get("site_builder") in DIY,
        "outdated": bool(r.get("copyright_year")) and int(num(r.get("copyright_year"))) <= OUTDATED_YEAR,
        "no_social": checked and r.get("facebook_link") == "no" and r.get("instagram_link") == "no",
        "owner_email": r.get("best_email_source") == "website, personal email",
        "franchise": r.get("franchise_flag") == "yes",
        "lg_check": r.get("lead_gen_flag") == "Check by hand",
        "reviews": int(num(r.get("reviews"))),
        "rating": num(r.get("rating")),
    }


def score_and_why(r, f, trade, noun):
    w, score, why = WEIGHTS, 0, []
    if f["trade_strong"] and not f["primary"]:
        why.append(f"Sells {noun} work on website, " +
                   (f"{trade} only secondary on Google" if f["secondary"] else f"not a {trade} on Google"))
    elif not f["primary"]:
        why.append(f"{trade} only secondary on Google" if f["secondary"] else f"Does {noun} work, no {trade} category on Google")
    if f["no_site"]:
        score += w["no_site"]; why.append("No website")
    elif f["site_down"]:
        score += w["site_down"]; why.append("Website down or blocking visitors")
    if f["slow"]:
        score += w["slow"]; why.append(f"Homepage {num(r.get('homepage_seconds')):.1f}s")
    if f["insecure"]:
        score += w["insecure"]; why.append("Not secure (no HTTPS)")
    if f["no_ads"]:
        score += w["no_ads"]; why.append("No ad tracking")
    if f["no_analytics"]:
        score += w["no_analytics"]; why.append("No analytics")
    if f["ad_tags"]:
        why.append("Has ad tracking installed, someone runs their marketing (poach)")
    elif f["utm_link"]:
        why.append("Google profile link has tracking tags, someone set up their marketing (poach)")
    if f["franchise"]:
        score += w["franchise"]; why.append("Franchise location")
    if f["lg_check"]:
        why.append("Possible lead-gen listing, check first")
    if f["diy"]:
        score += w["diy"]; why.append(f"{r.get('site_builder')} site")
    if f["outdated"]:
        score += w["outdated"]; why.append(f"Footer says {r.get('copyright_year')}")
    if f["no_social"]:
        score += w["no_social"]; why.append("No social links")
    score += w["reviews_sweet_spot"] if 15 <= f["reviews"] <= 150 else w["reviews_ok"] if f["reviews"] < 250 else 0
    score += w["rating_45"] if f["rating"] >= 4.5 else 0
    score += w["has_email"] if r.get("best_email") else 0
    score += w["has_phone"] if r.get("phone") else 0
    return score, " · ".join(why)


def agency_type(name, domain, specialist_re):
    txt = f"{name} {domain}"
    if not name:
        return ""
    if NOT_AGENCY.search(txt) or not re.search(r"[a-z]{3}", txt, re.I):
        return "Site builder / software (not an agency)"
    if name.replace("Likely ", "") in PLATFORMS:
        return "Mass-market platform"
    if specialist_re and re.search(specialist_re, txt, re.I):
        return "Trade-specialist agency"
    if CONTRACTOR_NICHE.search(txt):
        return "Contractor-focused agency"
    if name.startswith("Unidentified"):
        return "Unidentified agency"
    return "Generalist agency"


def annotate(rows, prof, count_rows=None):
    trade = prof["primary_category"]
    noun = prof.get("trade_noun") or prof.get("listing_text_like") or trade.lower()
    for r in rows:
        f = flags(r)
        r["_f"] = f
        r["priority_tier"] = 1 if (f["trade_strong"] and not f["primary"]) else 3 if f["primary"] else 2
        r["priority_score"], r["why_them"] = score_and_why(r, f, trade, noun)
    clients = Counter(r["agency"] for r in (count_rows if count_rows is not None else rows) if r.get("agency"))
    for r in rows:
        r["agency_type"] = agency_type(r.get("agency", ""), r.get("agency_website", ""), prof.get("specialist_agency_regex"))
        r["agency_trade_clients_on_list"] = clients[r["agency"]] if r.get("agency") else ""
    return rows


# ---------- weak presence: how poorly the website and Google profile are done (for poaching agency clients) ----------
# Each signal adds its weight; the reasons are listed heaviest first. Only signals the data actually has are used.
WEAK = {
    "site_down": 2, "no_site": 2, "no_https": 1, "slow": 1, "no_analytics": 1, "no_ad_tracking": 1, "old_footer": 1,
    "thin_trade": 1, "diy_builder": 1,
    "few_reviews": 1, "low_rating": 1, "no_recent_review": 1, "few_photos": 1, "no_description": 1, "no_hours": 1,
    "not_primary": 1, "unclaimed": 1,
}


def weak_presence(rows):
    """Adds weak_score and weak_reasons to every row. 'Few reviews' is relative to this campaign's median."""
    revs = sorted(int(num(r.get("reviews"))) for r in rows)
    median = revs[len(revs) // 2] if revs else 0
    for r in rows:
        why = []
        lvl = r.get("website_level") or ""
        checked = r.get("trade_mentions_on_site", "") != ""
        if not r.get("website"):
            why.append(("no_site", "no website"))
        elif lvl.startswith("Couldn't check: site down") or lvl.startswith("Couldn't check: broken"):
            why.append(("site_down", "website down or broken link"))
        if checked:
            if r.get("https") == "no":
                why.append(("no_https", "no HTTPS"))
            if num(r.get("homepage_seconds")) > 3:
                why.append(("slow", f"homepage {num(r.get('homepage_seconds')):.1f}s"))
            if r.get("google_analytics") == "no":
                why.append(("no_analytics", "no analytics"))
            if r.get("google_ads_tag") == "no" and r.get("meta_pixel") == "no":
                why.append(("no_ad_tracking", "no ad tracking"))
            if r.get("copyright_year") and int(num(r.get("copyright_year"))) <= OUTDATED_YEAR:
                why.append(("old_footer", f"footer {r.get('copyright_year')}"))
            if lvl.startswith(("Light", "No mention", "Wrong sense")):
                why.append(("thin_trade", "thin trade content"))
            if r.get("site_builder") in DIY:
                why.append(("diy_builder", f"{r.get('site_builder')} site"))
        n = int(num(r.get("reviews")))
        if median and n < median / 2:
            why.append(("few_reviews", f"{n} reviews"))
        if r.get("rating") not in ("", None) and num(r.get("rating")) < 4.3:
            why.append(("low_rating", f"{num(r.get('rating')):.1f} stars"))
        d = r.get("days_since_last_review")
        if d not in ("", None) and int(num(d)) > 365:
            why.append(("no_recent_review", f"last review {int(num(d)) // 30} mo"))
        if "photos" in r and int(num(r.get("photos"))) < 10:
            why.append(("few_photos", f"{int(num(r.get('photos')))} photos"))
        if r.get("has_description") == "no":
            why.append(("no_description", "no profile description"))
        if r.get("has_hours") == "no":
            why.append(("no_hours", "no hours"))
        if r.get("_status") != "primary":
            why.append(("not_primary", "trade not primary category"))
        if r.get("claimed") == "no":
            why.append(("unclaimed", "profile unclaimed"))
        why.sort(key=lambda x: -WEAK[x[0]])
        r["weak_score"] = sum(WEAK[k] for k, _ in why)
        r["weak_reasons"] = " · ".join(t for _, t in why)
    return rows
