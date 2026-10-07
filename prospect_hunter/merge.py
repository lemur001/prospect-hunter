"""Stage 7 (free): merge crawl, review recency, lead-gen decisions and agencies into each row, then apply the
run's criteria. Returns (all_rows, prospect_rows, cut_counts). Nothing here is a fixed cutoff: every filter
comes from the run's criteria and is skipped when the criterion is unset."""
import datetime as dt
import re
from collections import Counter
from urllib.parse import urlparse

from .niche import term_hits

from .util import host

FREEMAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "icloud.com", "comcast.net",
            "live.com", "msn.com", "me.com", "att.net", "verizon.net", "sbcglobal.net", "bellsouth.net", "ymail.com",
            "protonmail.com", "proton.me", "charter.net", "cox.net", "earthlink.net", "frontier.com"}
NOT_OWN_SITE = {"facebook.com", "instagram.com", "sites.google.com", "business.site", "yelp.com", "houzz.com",
                "linktr.ee", "justplainbusiness.com", "nextdoor.com", "angi.com", "homeadvisor.com"}


def review_recency(x):
    if not x:
        return {"last_review_date": "", "days_since_last_review": "", "reviews_last_12_months": "", "review_activity": ""}
    if x.get("status") != "ok" or not x.get("newest"):
        return {"last_review_date": "", "days_since_last_review": "", "reviews_last_12_months": "",
                "review_activity": "unknown (reviews not returned)"}
    stamps = [dt.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc) for t in x["newest"]]
    now = dt.datetime.now(dt.timezone.utc)
    days = (now - max(stamps)).days
    last12 = sum(1 for t in stamps if (now - t).days <= 365)
    activity = ("No review in 2+ years" if days > 730 else "Slowing (last review 1-2 years ago)" if days > 365
                else "Active (review in last 90 days)" if days <= 90 else "Some activity (last review 3-12 months ago)")
    return {"last_review_date": max(stamps).strftime("%Y-%m-%d"), "days_since_last_review": days,
            "reviews_last_12_months": f"{last12}+" if last12 == len(stamps) == 10 else last12, "review_activity": activity}


BLOCKED = {"403", "429", "401"}
BROKEN = {"400", "404", "410", "405", "406", "409"}
LEVELS = ["Strong (trade page, title or 3+ mentions)", "Light (1-2 mentions)", "Wrong sense only",
          "No mention on homepage", "Couldn't check: blocked", "Couldn't check: site down",
          "Couldn't check: broken link", "No website"]


def valid_trade_page(c, prof):
    """The crawl's trade page, re-checked with the false contexts (an older crawl matched '/deck-cleaning')."""
    u = (c or {}).get("trade_page") or ""
    if not u or not prof:
        return u
    words = re.sub(r"[-_/.?=&]+", " ", urlparse(u).path).strip()
    return u if term_hits(prof, words) or not re.search(prof["term_regex"], words, re.I) else ""


def website_level(r, c, prof=None):
    """One of LEVELS, from the homepage crawl."""
    if not r["website"]:
        return LEVELS[7]
    if not c:
        return LEVELS[5]
    err = c.get("error")
    if err:
        if err in BLOCKED or c.get("cf_challenge"):
            return LEVELS[4]
        if err in BROKEN:
            return LEVELS[6]
        return LEVELS[5]
    m = int(c.get("trade_mentions") or 0)
    if valid_trade_page(c, prof) or c.get("trade_in_title") or c.get("trade_in_h1") or m >= 3:
        return LEVELS[0]
    if m:
        return LEVELS[1]
    if int(c.get("trade_mentions_raw") or 0):
        return LEVELS[2]
    return LEVELS[3]


def confirmed_off_trade(r):
    """Drop only when it's confirmed the business doesn't offer the trade: not the trade's category, the website was read
    and doesn't mention it (or only in an excluded sense), and the Google name, description, services and review
    topics don't either. If the site couldn't be read, or anything mentions it, the person searching decides."""
    if r["_status"] in ("primary", "secondary"):
        return False
    if r.get("website_level") not in (LEVELS[2], LEVELS[3]):  # Wrong sense only, No mention on homepage
        return False
    if r.get("trade_found_in") in ("name", "description", "Google services") or int(r.get("trade_in_review_topics") or 0):
        return False
    if r.get("trade_word_in_name"):  # 'Top Deck Inc': the word in its own name, even in an excluded sense, is unsure
        return False
    return True


def trade_evidence(r):
    """Does anything say this business sells the trade?
    - the trade's category (primary or secondary), or Google services that list it: yes;
    - a Strong or Light website: yes;
    - other trades (pool, concrete, painting): the website decides. A profile mention only counts when the website
      couldn't be checked (no site, blocked, down, broken link). Related trades: a profile mention counts."""
    site = r["website_level"]
    if r["_status"] in ("primary", "secondary") or r["trade_found_in"] == "Google services" or site in (LEVELS[0], LEVELS[1]):
        return True
    on_profile = r["trade_found_in"] in ("name", "description")
    if r.get("category_fit", "").startswith("Other trade"):
        return on_profile and site in LEVELS[4:]
    return on_profile


EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,24}$")


def clean_email(e):
    """Script keys glued onto an address ('content_library.global.email.josephsllc@yahoo.com') -> the real address.
    A local part with 3+ dotted segments where an earlier one has an underscore, or that repeats 'email', keeps only
    its last segment."""
    e = (e or "").strip().lower()
    if "@" not in e:
        return ""
    e = re.sub(r"^(?:%[0-9a-f]{2}|u00[0-9a-f]{2}|mailto:|\\)+", "", e)  # escaped characters glued to the front
    local, dom = e.rsplit("@", 1)
    parts = local.split(".")
    if len(parts) >= 3 and (any("_" in p for p in parts[:-1]) or "email" in parts[:-1] or "mail" in parts[:-1]):
        local = parts[-1]
    e = f"{local}@{dom}"
    return e if EMAIL_RE.match(e) else ""


def enrich(rows, crawl, reviews, decisions, agency_map, prof):
    dom_names = {}
    for r in rows:
        d = host(r["website"])
        if d and d not in NOT_OWN_SITE:
            dom_names.setdefault(d, set()).add((r["name"] or "").strip().lower())
    franchise_names = [f.lower() for f in prof.get("franchise_names") or []]
    for r in rows:
        c = crawl.get(r["website"]) or {}
        ok = bool(c) and not c.get("error")
        found = {}
        for e, page in (c.get("emails") or {}).items():
            ce = clean_email(e)
            if ce:
                found.setdefault(ce, page)
        hosts = {host(r["website"]), host(c.get("final_url"))} - {""}
        own = [e for e in found if e.split("@")[1] in hosts]
        free = [e for e in found if e.split("@")[1] in FREEMAIL]
        other = [e for e in found if e not in own and e not in free]
        if own:
            best, src = own[0], "website, own domain"
        elif r["email_on_website_domain"]:
            best, src = r["email_on_website_domain"].split("; ")[0], "listing, own domain"
        elif free:
            best, src = free[0], "website, personal email"
        elif other:
            best, src = other[0], "website, other domain (check)"
        else:
            best, src = "", ""
        yn = lambda k: ("yes" if c.get(k) else "no") if ok else ""
        lg = decisions.get(r["place_id"]) or {}
        am = agency_map.get(r["website"]) or {}
        r.update({
            "best_email": best, "best_email_source": src, "website_emails": "; ".join(own + free + other),
            "website_email_page": found.get(best, "") if best in found else "",
            "website_fetch_error": c.get("error") or "",
            "homepage_seconds": c.get("homepage_seconds", "") if ok else "",
            "https": ("yes" if c.get("https") else "no") if ok else "", "homepage_kb": c.get("homepage_kb", ""),
            "website_level": website_level(r, c, prof),
            "trade_mentions_on_site": c.get("trade_mentions", "") if ok else "",
            "trade_page_url": valid_trade_page(c, prof) if ok else "", "trade_in_title": yn("trade_in_title"),
            "google_ads_tag": yn("google_ads_tag"), "google_analytics": yn("google_analytics"),
            "meta_pixel": yn("meta_pixel"), "facebook_link": yn("facebook_link"), "instagram_link": yn("instagram_link"),
            "site_builder": c.get("builder", "") if ok else "", "copyright_year": c.get("copyright_year", "") if ok else "",
            "mobile_viewport": yn("mobile_viewport"), "bot_wall": "yes" if c.get("cf_challenge") else "",
            "lead_gen_flag": {"remove": "Lead-gen (removed)", "check": "Check by hand"}.get(lg.get("decision"), ""),
            "lead_gen_evidence": lg.get("evidence", ""),
            "agency": am.get("agency", ""), "agency_website": am.get("agency_domain", ""),
            "agency_client_count": am.get("agency_group_size", ""), "agency_identified_by": am.get("agency_identified_by", ""),
            "agency_confidence": am.get("agency_confidence", ""),
            **review_recency(reviews.get(str(r["cid"]))),
            "franchise_flag": "yes" if (len(dom_names.get(host(r["website"]), ())) >= 3
                                        or any(f in (r["name"] or "").lower() for f in franchise_names)) else "",
        })
        r["trade_evidence"] = "yes" if trade_evidence(r) else "no"
    return rows


def passes_rating(r, criteria):
    mr = criteria.get("min_rating")
    return mr is None or (r["rating"] not in ("", None) and float(r["rating"]) >= float(mr))


def apply(rows, criteria):
    """The prospect list. Nothing is deleted: every row gets `filtered_out_by` (empty = on the list), and each cut is
    applied only when its criterion is set. Rows with no trade evidence and name-rule exclusions are always cut."""
    cuts, keep = Counter(), []
    days = criteria.get("max_days_since_last_review")
    for r in rows:
        why = []
        if r.get("trade_evidence") == "no":
            why.append("no sign they sell the trade")
        if r.get("excluded_by_name_rule") == "yes":
            why.append("excluded by the trade's name rule")
        if not passes_rating(r, criteria):
            why.append(f"rating under {criteria['min_rating']}")
        if days is not None and r["days_since_last_review"] != "" and int(r["days_since_last_review"]) > int(days):
            why.append(f"no review in {days} days")
        if criteria.get("exclude_lead_gen") and r["lead_gen_flag"] == "Lead-gen (removed)":
            why.append("lead-gen listing")
        if criteria.get("exclude_franchises") and r["franchise_flag"] == "yes":
            why.append("franchise location")
        if criteria.get("include_primary_category") is False and r["_status"] == "primary":
            why.append("trade already primary category")
        if criteria.get("service_area") == "only" and r.get("service_area") != "yes":
            why.append("not a service-area business")
        if criteria.get("service_area") == "exclude" and r.get("service_area") == "yes":
            why.append("service-area business")
        r["filtered_out_by"] = "; ".join(why)
        if why:
            cuts[why[0]] += 1
        else:
            keep.append(r)
    return keep, cuts
