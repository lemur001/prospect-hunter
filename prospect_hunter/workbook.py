"""Stage 8 (free): build prospects.xlsx from the scored working list. Same sheet set as the deck project:
Read Me, Agencies, two poach sheets, Priority, Agency clients, and one sheet per signal.

Run as a script (needs openpyxl):  uv run --with openpyxl python -m prospect_hunter.workbook <run_dir>
"""
import os
import sys
from collections import Counter, defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .util import load

HEAD_FILL = PatternFill("solid", fgColor="1F3A2E")
HEAD_FONT = Font(bold=True, color="FFFFFF")
WIDTHS = {"why_them": 60, "name": 34, "best_email": 30, "website": 34, "google_maps_url": 22, "category_status": 32,
          "primary_category": 24, "trade_page_url": 36, "other_categories": 40, "phone": 17, "city": 16}
LINK_COLS = ("website", "google_maps_url", "trade_page_url")


def sheets(trade, noun):
    t = trade
    tl = noun
    return [
        (f"{noun.capitalize()} on site, not on Google"[:31], lambda f: f["trade_strong"] and not f["primary"],
         ["trade_page_url", "trade_in_title", "trade_mentions_on_site", "other_categories"],
         f"Their website clearly sells {tl} work (a page for it, '{tl}' in the page title, or 3+ mentions) but {t} isn't their primary Google category.",
         f"Clear optimization gap: they want {tl} jobs but Google doesn't rank them for it. Show them who ranks instead."),
        (f"Primary {t}"[:31], lambda f: f["primary"], ["google_ads_tag", "meta_pixel", "google_analytics", "site_builder"],
         f"{t} is already their primary Google category.",
         "Already focused on the trade. Pitch scaling: more leads, ads, a stronger site."),
        ("Has marketing (poach)", lambda f: f["has_marketing"], ["agency", "google_ads_tag", "meta_pixel", "google_analytics", "site_builder"],
         "A Google Ads tag or Meta pixel on the site, or tracking tags on their Google website link. Someone is already marketing them.",
         "They already pay for marketing. Offer a second opinion or audit of what they're getting for the money."),
        ("No ad tracking", lambda f: f["no_ads"], ["google_analytics", "facebook_link", "instagram_link"],
         "No Google Ads tag and no Meta pixel on the homepage. Tags loaded through Tag Manager can be missed.",
         "Probably not running paid ads, or can't measure them."),
        ("No analytics", lambda f: f["no_analytics"], ["google_ads_tag", "meta_pixel", "site_builder"],
         "No Google Analytics found on the homepage.", "Nobody is measuring what their website brings in."),
        ("No website", lambda f: f["no_site"], ["other_categories"], "No website on their Google profile.",
         "Easiest opener: they're getting reviews and work with no site at all."),
        ("Site down or blocked", lambda f: f["site_down"], ["website_fetch_error", "bot_wall"],
         "Their website wouldn't load for us (error, timeout, dead domain, or blocking visitors). A 403 often loads fine in a browser.",
         "If it's really down, they're losing leads right now."),
        ("Slow site (3s+)", lambda f: f["slow"], ["homepage_seconds", "site_builder"],
         "Server took more than 3 seconds to send the homepage.", "Slow sites lose visitors and rank lower."),
        ("Not secure (no HTTPS)", lambda f: f["insecure"], ["site_builder", "copyright_year"],
         "Website has no HTTPS, so browsers label it 'Not secure'.", "Concrete, visible problem to point out on the first call."),
        ("DIY site builder", lambda f: f["diy"], ["site_builder", "homepage_seconds", "copyright_year"],
         "Built on Wix, Squarespace, GoDaddy, Duda, Weebly, Hibu or similar.", "Usually owner-built or template sites: a redesign opportunity."),
        ("Outdated site", lambda f: f["outdated"], ["copyright_year", "site_builder"],
         "Footer copyright is 2023 or older.", "Nobody's touched the site in years."),
        ("No social links", lambda f: f["no_social"], ["site_builder"], "Homepage doesn't link to Facebook or Instagram.",
         "Social posting opportunity."),
        ("Franchise locations", lambda f: f["franchise"], ["franchise_flag", "website"],
         "Shares a corporate website with 3+ other listings or is a known franchise brand.",
         "Real businesses, but corporate usually controls the marketing."),
        ("Lead-gen - check by hand", lambda f: f["lg_check"], ["lead_gen_evidence"],
         "Possible lead-gen listings (weaker evidence). Not removed.", "Look them up before calling. Many are real."),
        ("Owner's personal email", lambda f: f["owner_email"], ["best_email_source"],
         "Best email is a Gmail/Yahoo/etc. address shown on their own site. Usually the owner's inbox.",
         "Owner-run with no marketing staff; your email likely reaches the decision maker."),
    ]


def add_sheet(wb, title, cols, data, index=None):
    ws = wb.create_sheet(title, index) if index is not None else wb.create_sheet(title)
    ws.append(cols)
    for c in ws[1]:
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, Alignment(vertical="center")
    for r in data:
        ws.append([r.get(c, "") for c in cols])
    for idx, col in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(idx)].width = WIDTHS.get(col, max(10, min(22, len(col) + 2)))
        if col in LINK_COLS:
            for cell in next(ws.iter_cols(min_col=idx, max_col=idx, min_row=2)):
                if cell.value:
                    cell.hyperlink, cell.style = cell.value, "Hyperlink"
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def build(run_dir):
    meta = load(os.path.join(run_dir, "summary.json"))
    prof = load(os.path.join(run_dir, "niche.json"))
    rows = load(os.path.join(run_dir, "prospects.json"), [])
    trade = prof["primary_category"]
    core = ["priority_tier", "priority_score", "why_them", "name", "phone", "best_email", "website", "city", "state",
            "rating", "reviews", "category_status", "primary_category", "google_maps_url"]
    allcols = core + [k for k in (rows[0].keys() if rows else []) if k not in core and not k.startswith("_")]

    wb = Workbook()
    readme = wb.active
    readme.title = "Read Me"
    readme.append([f"{prof['label']} prospects: {meta['location_label']}"])
    readme["A1"].font = Font(bold=True, size=14)
    crit = meta["criteria"]
    readme.append([f"{len(rows):,} businesses. Criteria: " + "; ".join(f"{k}={v}" for k, v in crit.items()) +
                   ". Every sheet is sorted by priority tier, then score."])
    readme.append([])
    readme.append(["Sheet", "Businesses", "What it means", "Suggested angle"])
    readme.append(["Agencies", "see sheet", "Who builds or markets each prospect's website: a footer credit, a marketing platform in the site code, or grouped by shared tracking IDs ('Unidentified agency #N').",
                   "Poach: pitch clients of the same agency with the same story."])
    readme.append(["Poach - generalist agencies", "see sheet", f"Prospects whose agency has only 1 or 2 {trade.lower()} clients on this list.",
                   f"Lead with specialization: 'your agency builds sites for everyone; we grow {trade.lower()} businesses.'"])
    readme.append(["Poach - mass-market platforms", "see sheet", "Clients of Hibu, Thryv, UENI, Yodle/Web.com, LocaliQ, Townsquare, ProPhone, Scorpion, Marketing 360, Jobber sites.",
                   "Same 'not specialized' pitch; usually template sites on a monthly contract."])
    readme.append(["Agency clients", "see sheet", "Every prospect with a known or grouped agency, grouped by agency.", "Work one agency's client list at a time."])
    readme.append(["Priority", len(rows), f"Everyone. Tier 1 = sells {trade.lower()} work on their website but {trade} isn't primary on Google. "
                   f"Tier 2 = other non-primary. Tier 3 = primary {trade}. Score adds growth gaps plus fit.", "Work top down. why_them is the opener."])
    sheet_rows = []
    noun = prof.get("trade_noun") or prof.get("listing_text_like") or trade.lower()
    for title, test, extra, meaning, angle in sheets(trade, noun):
        data = [r for r in rows if test(r["_f"])]
        sheet_rows.append((title, data, extra))
        readme.append([title, len(data), meaning, angle])
    for c in readme[4]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for row in readme.iter_rows(min_row=5):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCD", (30, 12, 70, 55)):
        readme.column_dimensions[col].width = w
    n = readme.max_row + 2
    notes = ["Notes",
             "Emails come from each business's own website (free crawl). 'website, other domain (check)' may belong to a web designer.",
             "Ad and analytics checks look at the homepage only; Tag Manager-loaded tags can be missed.",
             "homepage_seconds is the server's time to send the homepage HTML, not the full page load.",
             f"Everyone pulled, including those cut by the criteria and removed lead-gen listings, is in all.csv. Cuts: "
             + "; ".join(f"{k}: {v}" for k, v in meta.get("cuts", {}).items())]
    for i, t in enumerate(notes):
        readme.cell(row=n + i, column=1, value=t).font = Font(bold=(i == 0))

    add_sheet(wb, "Priority", allcols, rows)

    by_agency = defaultdict(list)
    for r in rows:
        if r.get("agency"):
            by_agency[r["agency"]].append(r)
    summary = []
    for name, rs in by_agency.items():
        how = Counter(r["agency_identified_by"].split(" (")[0] for r in rs).most_common(1)[0][0]
        summary.append({"agency": name, "agency_type": rs[0]["agency_type"], "agency_website": rs[0]["agency_website"],
                        "prospects_on_list": len(rs), "states": ", ".join(sorted({r["state"] for r in rs if r["state"]})),
                        "how_identified": how, "tier_1_prospects": sum(1 for r in rs if r["priority_tier"] == 1),
                        "avg_reviews": round(sum(int(float(r["reviews"] or 0)) for r in rs) / len(rs)),
                        "example_clients": "; ".join(sorted({r["name"] for r in rs})[:6])})
    summary.sort(key=lambda x: (-x["prospects_on_list"], x["agency"].startswith("Unidentified")))
    ws = wb.create_sheet("Agencies", 1)
    cols = ["agency", "agency_type", "agency_website", "prospects_on_list", "tier_1_prospects", "avg_reviews", "states",
            "how_identified", "example_clients"]
    ws.append(cols)
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for x in summary:
        ws.append([x[c] for c in cols])
    for idx, w in enumerate([44, 30, 30, 12, 12, 12, 40, 50, 90], 1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    agency_rows = sorted((r for r in rows if r.get("agency")),
                         key=lambda r: (-len(by_agency[r["agency"]]), r["agency"], r["priority_tier"], -r["priority_score"]))
    poach_cols = ["agency", "agency_type", "agency_website", "agency_trade_clients_on_list"] + core
    generalist = sorted((r for r in rows if r.get("agency") and int(r["agency_trade_clients_on_list"] or 0) <= 2
                         and r["agency_type"] in ("Generalist agency", "Contractor-focused agency", "Unidentified agency")),
                        key=lambda r: (r["priority_tier"], -r["priority_score"], -r["_f"]["reviews"]))
    add_sheet(wb, "Poach - generalist agencies", poach_cols, generalist, index=2)
    platform = sorted((r for r in rows if r.get("agency_type") == "Mass-market platform"),
                      key=lambda r: (r["agency"], r["priority_tier"], -r["priority_score"]))
    add_sheet(wb, "Poach - mass-market platforms", poach_cols, platform, index=3)
    add_sheet(wb, "Agency clients", ["agency", "agency_website", "agency_client_count", "agency_identified_by"] + core, agency_rows)
    for title, data, extra in sheet_rows:
        add_sheet(wb, title, core + [c for c in extra if c not in core], data)
    out = os.path.join(run_dir, "prospects.xlsx")
    wb.save(out)
    print(out)


if __name__ == "__main__":
    build(sys.argv[1])
