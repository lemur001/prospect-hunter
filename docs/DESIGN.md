# Prospect Hunter: design

Status: original design (2026-10-02), partly superseded. Current behavior and rules: `docs/PROJECT_NOTES.md`.
Origin: generalizes the national deck-builder prospect pipeline (`~/builds/deck-prospects`, Sept 2026)
to any trade and any location.

## What it does

One query, a trade plus a location plus criteria, produces a scored prospect list of local
service businesses with the same evidence and workbook the deck project produced:

1. **Pull** Google Business Profile listings for the trade in the location (business-listings provider).
2. **Clean**: keep listings in the trade (primary category, secondary category, or the trade named in the
   listing), drop national production-builder style noise defined by the trade profile.
3. **Crawl** each website once (free) and collect: emails, trade content on the site, ads/analytics tags,
   speed, HTTPS, site builder, footer year, social links, agency credits, tracking IDs, page text sketch,
   phones on the page, bot walls.
4. **Review recency** (reviews provider), only for listings that pass the rating criteria.
5. **Lead-gen screen** with Lead Gen Hunter's offline scorer plus network clustering (shared tracking IDs,
   phones, emails, near-identical sites, phone blocks, same-day keyword domains).
6. **Agencies**: who builds/markets each site (footer credits, marketing platforms, shared tracking IDs).
7. **Score** with the priority tiers from the deck project, generalized:
   tier 1 = sells the trade on its website but the trade isn't its primary Google category,
   tier 2 = other non-primary, tier 3 = primary-category businesses.
8. **Write** `all.csv` (everyone), `prospects.csv` (passes the criteria), `prospects.xlsx` (Read Me, Priority,
   Agencies, poach sheets, one sheet per signal) and `summary.json`.

## Inputs (tool schema in `tool.json`)

- `niche`: trade profile slug (`deck-builder`) or a plain trade name; a new trade gets a profile built from
  the provider's free category list and confirmed by a person before money is spent.
- `location`: `{type: radius, place, miles}` | `{type: state, state}` | `{type: national}`.
- `criteria`: every cutoff is an input, nothing is hard-coded: `min_reviews` (applied in the pull, so it
  drives cost), `min_rating`, `max_days_since_last_review`, `exclude_lead_gen`, `exclude_franchises`,
  `include_primary_category`. Named presets in `presets/criteria.json` are a convenience, not defaults
  baked into code.
- `budget_usd`: the most the run may spend on paid providers. 0 means "estimate only".
- `dry_run`: plan and estimate, spend nothing, write nothing outside the run's plan.

## Rules carried from AgencyBrain

- **Providers, not vendors.** Stages call `listings`, `reviews`; the adapter (DataForSEO today) is chosen
  in config. Skill text never names a vendor.
- **Secrets by name** through `prospect_hunter.secrets.get(name)`. Local dev reads the environment or a
  `.env`; AgencyBrain replaces this module with its secrets provider.
- **Idempotent.** Every paid and network result is cached per run; re-running a run re-uses everything
  and only fetches what's missing.
- **Spending is enforced in code.** Each paid stage computes its cost, refuses to start if it would exceed
  the remaining budget, and records what it spent in `runs/<run>/spend.json`.
- **No agency-specific data in the code.** Trade profiles and criteria presets are data files.

## Location filtering

- radius: geocode the place (OpenStreetMap), filter the provider by a latitude/longitude bounding box,
  then trim to the exact distance.
- state: provider filter `address` regex `, <ST> \d{5}`.
- national: US, lower 48 + DC (drops AK/HI ZIP prefixes).
