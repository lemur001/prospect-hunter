# How Prospect Hunter works

It searches Google Business Profiles for any trade in any place, collects facts on every business, and lets you filter
the results. **The search collects data broadly; the results view is where you narrow it down.**

## Design rules

1. **No paid call without approval.** Every search and paid check shows its cost; nothing runs until you click Run.
2. **Facts only in results.** No tiers, rankings or invented labels: you filter on the facts.
3. **Pay for facts once, filter later.** Anything worth paying to learn is bought for every business it applies to
   (review dates for every in-trade business, state records for unclear listings), then filtered in the app.
4. **Off-trade drops only when confirmed.** A business is dropped only when all four are true: the trade is not its
   primary or secondary Google category, its website was read (homepage, menu, sitemaps) and doesn't mention the trade,
   nothing on the profile mentions it, and the trade word isn't in its name. Dropped rows go to `runs/<id>/dropped.csv`.
5. **Every other exclusion is a filter,** not a deletion.
6. **No budget fields.** A search pauses when spending reaches 50% over the high estimate (at least $0.10);
   Continue allows another 0.5 × the high estimate.
7. **Secrets are never printed, logged or committed.**

## Search form (web/index.html, web/app.js)

| Field | Notes |
|---|---|
| Type of business | Google category, with autocomplete |
| Words that describe this work | Curated keywords (`niche.KEYWORDS`). Generic tail words are dropped (`DROP_TAIL`). |
| Also look in these related categories | Curated pairs in `niche.RELATED`, plus up to 8 suggestions with 500+ businesses; any Google category can be added by hand. |
| Where | Around a place (miles) / State / Nationwide |
| At least this many Google reviews | Default 10. Applied in the pull, so it drives cost. |
| Try a small sample first | Checkbox |
| Paid checks | Optional: last profile post, Google ads, email check (off by default) |

- The estimate is free and instant (`estimate.py`, density grid in `cache/density.json`).
- Searches queue and run one at a time in a worker thread, each stored in `runs/<id>/campaign.json`.
  Actions: Continue, Stop, Re-run free (offline, reuses everything already paid for), Log.

## Pipeline (prospect_hunter/run.py)

| Step | What happens | Cost |
|---|---|---|
| 1 | **Pull:** one query for the category, plus one per keyword in the related categories (up to 3) | DataForSEO $0.012/request + $0.00036/row, cached |
| 2 | **Clean** (`clean.py`): category fit, services, city, photos, description, hours, service area, trade word in name | free |
| 3 | **Crawl every website:** emails, trade mentions, analytics, ad pixels, speed, HTTPS, site builder, footer year, agency credits, tracking IDs | free |
| 4 | **Website level** (`merge.website_level`): Strong / Light / Wrong sense only / No mention / Blocked / Site down / Broken link / No website | free |
| 5 | **Second look** (`confirm.py`) for No mention / Wrong sense rows: homepage text, menu links, sitemaps; then the confirmed off-trade drop | free |
| 6 | **Review dates** for every remaining business with a Google ID | $0.00075 each |
| 7 | **Lead-gen check:** network links (and the Lead Gen Hunter scorer, if installed). Unclear listings get a **state records lookup** (Apify, states in parallel). Not registered → lead gen. | ~$0.015/name |
| 8 | **Agencies** (`agencies.py`): footer credits, platforms, shared tracking IDs; confidence high/medium/low | free |
| 9 | **Weak presence score** (`scoring.weak_presence`) | free |
| 10 | **Outputs:** `all_rows.json`, `all.csv`, `businesses.xlsx`, `dropped.csv`, `summary.json`, `spend.json`, `log.txt` | free |

### Weak presence score (scoring.WEAK)

- **Website:** no site (2), site down (2), no HTTPS, homepage over 3 s, no analytics, no ad tracking, footer year 2023
  or older, thin trade content, DIY site builder.
- **Profile:** reviews under half the search's median, rating below 4.3, no review in 365 days, fewer than 10 photos,
  no description, no hours, trade not the primary category, profile unclaimed.

The reasons are shown next to the score.

## Results

- **Quick filters:** Not lead gen · Lead gen only · Has an agency · Weak agency work (agency + weak score ≥ N, default 4).
- **Facets:** agency, weak score, state records, last review, category fit, website level, service area, contact status,
  paid-check results, and more. Saved filters live in the browser.
- **Drawer:** outreach, paid checks, weak reasons, trade fit, lead-gen check, state records.
- **Downloads:** `businesses.xlsx` (one sheet per quick filter, plus Agencies) and `all.csv`.

## All businesses, outreach and paid checks

**All businesses** (`#/all`) merges every finished search, one row per Google place ID (the newest search wins).
What you know and do about a business lives on its record (`records/businesses.json`), so every view shows it.

- **Outreach:** status (Not contacted → Won / Not interested / Do not contact), method, last contacted, dated notes and
  history.
- **Paid checks** (`checks.py`), run on whatever is showing; businesses already checked are skipped:
  - Last Google profile post: DataForSEO, ~$0.00225/business
  - Google ads: DataForSEO ads search by domain, ~$0.0006/domain
  - Email check: MillionVerifier, best email only, ~$0.004
  - Jobs pause at 1.5× the plan; a restart collects pending answers instead of buying them again.
- **Settings** (`#/settings`): API keys, saved to `~/.config/prospect-hunter/keys.json` (mode 600), shown masked.
  A key set there wins over environment variables or `PROSPECT_HUNTER_ENV_FILE`.

## Files

```
prospect_hunter/
  server.py        web app, API, search queue
  run.py           pipeline;  clean.py, merge.py, confirm.py, agencies.py, scoring.py, workbook.py
  records.py       business records: outreach + paid-check results (records/)
  checks.py        paid checks jobs
  niche.py         keywords, related categories, stemming
  estimate.py      free estimate;  budget.py  thread-safe spend reservation
  location.py      geocoding (Nominatim, cached)
  secrets.py       API keys by name: Settings page, then environment, then .env file
  providers/       DataForSEO, Apify and MillionVerifier adapters
web/               index.html, app.js, viewer.js
niches/            trade profiles
presets/           criteria presets for the command line
config.json        providers, rates, crawl, registry coverage, server; config.local.json overrides it (git-ignored)
runs/ records/ cache/   your data (git-ignored)
tests/             python3 -m unittest discover tests
```

## Known limits

- **State records:** no lookup provider for AZ, IN, KS, NE, SD or WY. When a state's daily test lookup fails, its
  lookups show "couldn't verify".
- **Agency matching:** one-word agency names are treated as low confidence and left out of "Has an agency".
