"""Export a finished run for the Prospect Hunter web app: one compact JSON per run (column names + row arrays) plus
an index of runs. The app does all filtering in the browser, so every row is exported, not just the prospect list.

    python3 -m prospect_hunter.app_export <out_dir> <run_name> [<run_name> ...]
"""
import json
import os
import shutil
import sys

from .util import ROOT, load


def _num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def _r12(v):
    if v in ("", None):
        return None
    return 10 if str(v).endswith("+") else _num(v, int)


def _yn(v):
    return {"yes": "Yes", "no": "No"}.get(v, "Not checked")


def row(r):
    fb, ig = r.get("facebook_link"), r.get("instagram_link")
    social = "Not checked" if fb in ("", None) else \
        "Facebook + Instagram" if fb == "yes" and ig == "yes" else "Facebook only" if fb == "yes" else \
        "Instagram only" if ig == "yes" else "Neither"
    lg = r.get("lead_gen_flag") or ""
    return {
        "id": r.get("place_id"), "name": r.get("name") or "", "city": r.get("city") or "", "state": r.get("state") or "",
        "zip": r.get("zip") or "", "phone": r.get("phone") or "", "website": r.get("website") or "",
        "maps": r.get("google_maps_url") or "", "cat": r.get("primary_category") or "",
        "other_cats": r.get("other_categories") or "",
        "fit": r.get("category_fit") or "", "found": r.get("trade_found_in") or "",
        "web": r.get("website_level") or "", "mentions": _num(r.get("trade_mentions_on_site"), int),
        "trade_page": r.get("trade_page_url") or "", "svc": int(r.get("trade_in_google_services") or 0),
        "topics": int(r.get("trade_in_review_topics") or 0), "services": r.get("google_services") or "",
        "evidence": r.get("trade_evidence") or "", "sab": "Service-area (no street address)"
        if r.get("service_area") == "yes" else "Storefront (street address)",
        "rating": _num(r.get("rating")), "reviews": _num(r.get("reviews"), int) or 0,
        "days": _num(r.get("days_since_last_review"), int), "last_review": r.get("last_review_date") or "",
        "r12": _r12(r.get("reviews_last_12_months")), "activity": r.get("review_activity") or "",
        "lg": "Lead gen" if lg.startswith("Lead-gen") else "Check by hand" if lg == "Check by hand" else "Not flagged",
        "lg_ev": r.get("lead_gen_evidence") or "",
        "franchise": "Yes" if r.get("franchise_flag") == "yes" else "No",
        "name_rule": "Yes" if r.get("excluded_by_name_rule") == "yes" else "No",
        "agency": r.get("agency") or "",
        "agency_clients": _num(r.get("agency_trade_clients_on_list"), int) or 0,
        "agency_site": r.get("agency_website") or "",
        "email": r.get("best_email") or "", "email_src": r.get("best_email_source") or "",
        "other_emails": r.get("website_emails") or "",
        "ads": _yn(r.get("google_ads_tag")), "pixel": _yn(r.get("meta_pixel")), "analytics": _yn(r.get("google_analytics")),
        "social": social, "builder": r.get("site_builder") or "", "speed": _num(r.get("homepage_seconds")),
        "https": _yn(r.get("https")), "copyright": r.get("copyright_year") or "", "claimed": _yn(r.get("claimed")),
        "fetch_err": r.get("website_fetch_error") or "",
        "weak": int(r.get("weak_score") or 0), "weak_why": r.get("weak_reasons") or "",
        "photos": r.get("photos"),
        "registry": {"registered": "Registered", "not registered": "Not registered",
                     "no registry for state": "Couldn't verify"}.get(r.get("registry_result") or "", ""),
        "registry_entity": r.get("registry_entity") or "",
        "has_agency": "Yes" if r.get("agency") and r.get("agency_confidence") in ("high", "medium")
                      and not (r.get("agency_type") or "").startswith("Site builder") else "No",
        "agency_conf": r.get("agency_confidence") or "", "agency_how": r.get("agency_identified_by") or "",
    }


def export(out_dir, names):
    data_dir, files_dir = os.path.join(out_dir, "data"), os.path.join(out_dir, "files")
    os.makedirs(data_dir, exist_ok=True)
    index = []
    for name in names:
        run_dir = os.path.join(ROOT, "runs", name)
        rows = load(os.path.join(run_dir, "all_rows.json"))
        if not rows:
            raise SystemExit(f"{name}: no all_rows.json; finish the run first")
        summary = load(os.path.join(run_dir, "summary.json"), {})
        prof = load(os.path.join(run_dir, "niche.json"), {})
        out = [row(r) for r in rows]
        cols = list(out[0].keys())
        meta = {"run": name, "trade": prof.get("label"), "trade_noun": prof.get("trade_noun"),
                "primary_category": prof.get("primary_category"),
                "location": (summary.get("location") or {}).get("label") or summary.get("location_label"),
                "criteria": summary.get("criteria"), "generated": summary.get("generated"),
                "spent_usd": summary.get("spent_usd"), "pulled": len(out)}
        with open(os.path.join(data_dir, f"{name}.json"), "w") as f:
            json.dump({"meta": meta, "cols": cols, "rows": [[x[c] for c in cols] for x in out]}, f,
                      separators=(",", ":"), ensure_ascii=False)
        os.makedirs(os.path.join(files_dir, name), exist_ok=True)
        downloads = []
        for fn in ("prospects.xlsx", "prospects.csv", "all.csv"):
            src = os.path.join(run_dir, fn)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(files_dir, name, fn))
                downloads.append(f"files/{name}/{fn}")
        index.append({**meta, "data": f"data/{name}.json", "downloads": downloads})
    with open(os.path.join(data_dir, "runs.json"), "w") as f:
        json.dump({"runs": index}, f, indent=1)
    return index


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    for x in export(sys.argv[1], sys.argv[2:]):
        print(f"{x['run']}: {x['pulled']:,} rows, downloads {x['downloads']}")
