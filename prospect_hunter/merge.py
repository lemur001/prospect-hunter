"""Stage 7 (free): merge crawl, review recency, lead-gen decisions and agencies into each row, then apply the
run's criteria. Returns (all_rows, prospect_rows, cut_counts). Nothing here is a fixed cutoff: every filter
comes from the run's criteria and is skipped when the criterion is unset."""
import datetime as dt
from collections import Counter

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
        found = c.get("emails") or {}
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
            "trade_mentions_on_site": c.get("trade_mentions", "") if ok else "",
            "trade_page_url": c.get("trade_page", "") if ok else "", "trade_in_title": yn("trade_in_title"),
            "google_ads_tag": yn("google_ads_tag"), "google_analytics": yn("google_analytics"),
            "meta_pixel": yn("meta_pixel"), "facebook_link": yn("facebook_link"), "instagram_link": yn("instagram_link"),
            "site_builder": c.get("builder", "") if ok else "", "copyright_year": c.get("copyright_year", "") if ok else "",
            "mobile_viewport": yn("mobile_viewport"), "bot_wall": "yes" if c.get("cf_challenge") else "",
            "lead_gen_flag": {"remove": "Lead-gen (removed)", "check": "Check by hand"}.get(lg.get("decision"), ""),
            "lead_gen_evidence": lg.get("evidence", ""),
            "agency": am.get("agency", ""), "agency_website": am.get("agency_domain", ""),
            "agency_client_count": am.get("agency_group_size", ""), "agency_identified_by": am.get("agency_identified_by", ""),
            **review_recency(reviews.get(str(r["cid"]))),
            "franchise_flag": "yes" if (len(dom_names.get(host(r["website"]), ())) >= 3
                                        or any(f in (r["name"] or "").lower() for f in franchise_names)) else "",
        })
    return rows


def passes_rating(r, criteria):
    mr = criteria.get("min_rating")
    return mr is None or (r["rating"] not in ("", None) and float(r["rating"]) >= float(mr))


def apply(rows, criteria):
    """The working list. Each cut is applied only when its criterion is set."""
    cuts, keep = Counter(), []
    for r in rows:
        if not passes_rating(r, criteria):
            cuts[f"rating under {criteria['min_rating']}"] += 1
            continue
        days = criteria.get("max_days_since_last_review")
        if days is not None and r["days_since_last_review"] != "" and int(r["days_since_last_review"]) > int(days):
            cuts[f"no review in {days} days"] += 1
            continue
        if criteria.get("exclude_lead_gen") and r["lead_gen_flag"] == "Lead-gen (removed)":
            cuts["lead-gen listing"] += 1
            continue
        if criteria.get("exclude_franchises") and r["franchise_flag"] == "yes":
            cuts["franchise location"] += 1
            continue
        if criteria.get("include_primary_category") is False and r["_status"] == "primary":
            cuts["trade already primary category"] += 1
            continue
        keep.append(r)
    return keep, cuts
