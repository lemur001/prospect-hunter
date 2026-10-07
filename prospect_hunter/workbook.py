"""Stage 8 (free): build businesses.xlsx, mirroring the web app. Facts only; no ranking of ours.

Sheets: All businesses; one per quick filter (Not lead gen, Lead gen only, Has an agency, Weak agency work);
Agencies (every agency by client count). Rows sort by weak presence score, then reviews.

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
WEAK_MIN = 4  # the app's default threshold for "Weak agency work"

# (field, header, width)
COLUMNS = [
    ("name", "Business", 34), ("lead_gen", "Lead gen", 18), ("agency", "Agency", 28), ("agency_website", "Agency website", 24),
    ("agency_trade_clients_on_list", "Agency's clients in this search", 14),
    ("weak_score", "Weak presence score", 12), ("weak_reasons", "Weak reasons", 60),
    ("phone", "Phone", 17), ("best_email", "Email", 30), ("best_email_source", "Email found on", 22),
    ("website", "Website", 34), ("google_maps_url", "Google profile", 22),
    ("city", "City", 16), ("state", "State", 7), ("zip", "ZIP", 8), ("service_area", "Service-area business", 10),
    ("rating", "Rating", 8), ("reviews", "Reviews", 9), ("last_review_date", "Last review", 12),
    ("reviews_last_12_months", "Reviews in last 12 months", 12),
    ("primary_category", "Primary Google category", 24), ("other_categories", "Other Google categories", 40),
    ("category_fit", "Google category fit", 22), ("website_level", "Website mentions the trade", 22),
    ("trade_mentions_on_site", "Mentions on homepage", 10), ("trade_page_url", "Trade page", 34),
    ("https", "HTTPS", 8), ("homepage_seconds", "Homepage seconds", 10), ("google_analytics", "Analytics", 10),
    ("google_ads_tag", "Google Ads tag", 10), ("meta_pixel", "Meta pixel", 10), ("site_builder", "Site builder", 14),
    ("copyright_year", "Footer year", 9), ("photos", "Profile photos", 9), ("has_description", "Profile description", 10),
    ("has_hours", "Hours listed", 9), ("claimed", "Profile claimed", 9), ("franchise_flag", "Franchise", 9),
    ("lead_gen_evidence", "Lead-gen evidence", 60), ("agency_identified_by", "How the agency was identified", 50),
    ("website_fetch_error", "Website error", 14), ("place_id", "Place ID", 28),
]
LINK_COLS = ("website", "google_maps_url", "trade_page_url")


def lead_gen(r):
    f = r.get("lead_gen_flag") or ""
    return "Lead gen" if f.startswith("Lead-gen") else "Check by hand" if f == "Check by hand" else "Not lead gen"


def has_agency(r):
    return bool(r.get("agency")) and r.get("agency_confidence") in ("high", "medium") \
        and not (r.get("agency_type") or "").startswith("Site builder")


def add_sheet(wb, title, rows, cols=COLUMNS):
    ws = wb.create_sheet(title)
    ws.append([h for _, h, _ in cols])
    for c in ws[1]:
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([r.get(k, "") if k != "lead_gen" else lead_gen(r) for k, _, _ in cols])
    for idx, (k, _, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(idx)].width = w
        if k in LINK_COLS:
            for cell in next(ws.iter_cols(min_col=idx, max_col=idx, min_row=2)):
                if cell.value:
                    cell.hyperlink, cell.style = cell.value, "Hyperlink"
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def build(run_dir):
    rows = load(os.path.join(run_dir, "all_rows.json"), [])
    num = lambda v: float(v) if str(v).replace(".", "", 1).isdigit() else 0
    rows = sorted(rows, key=lambda r: (-int(r.get("weak_score") or 0), -int(num(r.get("reviews")))))
    wb = Workbook()
    wb.remove(wb.active)
    add_sheet(wb, "All businesses", rows)
    add_sheet(wb, "Not lead gen", [r for r in rows if lead_gen(r) == "Not lead gen"])
    add_sheet(wb, "Lead gen only", [r for r in rows if lead_gen(r) == "Lead gen"])
    agency_rows = [r for r in rows if has_agency(r)]
    add_sheet(wb, "Has an agency", agency_rows)
    add_sheet(wb, f"Weak agency work ({WEAK_MIN}+)", [r for r in agency_rows if int(r.get("weak_score") or 0) >= WEAK_MIN])

    by = defaultdict(list)
    for r in agency_rows:
        by[r["agency"]].append(r)
    ag = []
    for name, rs in by.items():
        how = Counter(r.get("agency_identified_by") or "" for r in rs).most_common(1)[0][0]
        ag.append({"agency": name, "agency_website": next((r["agency_website"] for r in rs if r.get("agency_website")), ""),
                   "clients": len(rs), "weak": sum(1 for r in rs if int(r.get("weak_score") or 0) >= WEAK_MIN),
                   "states": ", ".join(sorted({r["state"] for r in rs if r.get("state")})), "how": how})
    ag.sort(key=lambda a: (-a["clients"], a["agency"].lower()))
    add_sheet(wb, "Agencies", ag, [("agency", "Agency", 34), ("agency_website", "Agency website", 28),
                                   ("clients", "Clients in this search", 12),
                                   ("weak", f"Clients with weak presence ({WEAK_MIN}+)", 14),
                                   ("states", "States", 30), ("how", "How it was identified", 60)])
    out = os.path.join(run_dir, "businesses.xlsx")
    wb.save(out)
    print(out)


if __name__ == "__main__":
    build(sys.argv[1])
