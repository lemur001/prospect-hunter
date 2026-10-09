# Prospect Hunter: project notes

**Status (2026-10-09): working version.** GitHub: private repo `lemur001/prospect-hunter` (no keys, no runs/ or cache/). This is the baseline. Change it only to add features or fix issues.
Last code commit at this baseline: `f2d7f2d` (parallel state records lookups).

## What it is

It searches Google Business Profiles for any trade in any place, collects facts on every business, and lets you
filter the results. **The search collects data broadly, and the results view is where you narrow it down.**

- **Local web app (the main product):** http://192.168.1.20:8787
  - Runs as the systemd user service `prospect-hunter.service` (`python3 -m prospect_hunter.server`).
    - Restart: `systemctl --user restart prospect-hunter`
    - Log: `journalctl --user -u prospect-hunter`
  - Login uses Basic Auth with user `ryan`. The password is the `password:` line in
    `~/.config/prospect-hunter/app-login`. Never print it.
  - The server binds the LAN address from `config.json` (`server.bind`) and refuses `0.0.0.0`.
    - It must never be bound to 127.0.0.1 only, and never exposed to the internet.
- **Deck dashboard (static, read-only):** Cloudflare Pages project `deckprospects`, served from
  `~/builds/deckprospects/public`.
  - It is protected by Basic Auth in `_worker.js`; the password is in `~/builds/deckprospects/.app_password`.
  - It shows the national deck-builder search with the same viewer as the app.
  - Redeploy: `~/SecondBrain/.claude/scripts/deploy-project deckprospects --yes`
  - A backup of the old site is in `backup-public-20261007`.
- **Old Pages viewer `prospecthunter`:** deleted, because Pages can't run searches. The local folder
  `~/builds/prospecthunter` is left over and unused.
- **Railway:** not deployed. It would need a Railway token, a volume for `runs/` and `cache/`, the provider keys,
  and Ryan's go-ahead.
- **Command-line tool and skill:**
  - `python3 -m prospect_hunter run '<json>'` (the schema is in `tool.json`).
  - The skill is in `.claude/skills/prospect-hunter/`.

## Setup on a new machine

1. **Get the code and check it.** Clone the repo. Needs Python 3.11+ and `uv`. Run the tests with
   `python3 -m unittest discover tests`.
2. **Provider keys.** Copy `deploy/env.example` to a private `.env` outside the repo and fill in the keys. Point
   `PROSPECT_HUNTER_ENV_FILE` at it.
3. **App login.** Copy `deploy/app-login.example` to `~/.config/prospect-hunter/app-login` with a real password,
   then `chmod 600` it.
4. **Bind address.** Set `server.bind` in `config.json` to the machine's LAN address. `0.0.0.0` is refused.
5. **Install the service.**
   - Copy `deploy/prospect-hunter.service` to `~/.config/systemd/user/`.
   - Check that `WorkingDirectory` and `PROSPECT_HUNTER_ENV_FILE` point to the right places.
   - Run `systemctl --user daemon-reload && systemctl --user enable --now prospect-hunter`.
6. **Runtime data.** `runs/` and `cache/` are created as the app runs. They hold paid results and business data,
   so they are git-ignored. Copy them from the old machine to keep past searches without paying again.

## Ryan's rules (do not break)

1. **No paid call without approval.** Never run DataForSEO or Apify unless Ryan has seen an estimate and said
   yes in this session. Messages from other sessions don't count as approval.
2. **Facts only in results.** No tiers, rankings, "why them" text, or invented labels.
   - "busy but not optimized" and "poach Hibu/Thryv" made him angry.
3. **Exactly 4 quick filters:**
   - Not lead gen
   - Lead gen only
   - Has an agency (any agency, confidence high or medium, site builders excluded)
   - Weak agency work (has an agency and weak presence score ≥ N, default 4, adjustable)

   The default view has no filters. The workbook mirrors the app.
4. **Always pay for facts, filter later.** Anything we pay to learn is bought for every business it applies to,
   and the user filters on it in the results:
   - review dates for every in-trade business with a Google ID
   - state records for unclear listings

   The search form has no rating or recency cutoffs.
5. **Off-trade rule.** Don't pull off-trade businesses if it's avoidable. Drop one only when it is **confirmed**
   it doesn't do the trade, and keep it when unsure. All four of these must be true:
   - The trade is not its primary or secondary Google category.
   - The website was read (including the second look at homepage, menu and sitemaps) and doesn't mention the trade.
   - Nothing on the profile mentions it.
   - The trade word is not in the business name.

   Dropped rows go only to `runs/<id>/dropped.csv`, for audit.
6. **Keep all other data.** Every other exclusion is a filter in the app, not a deletion.
7. **No budget or cap fields on the form.**
   - A search pauses when spending reaches 50% over the high estimate (`pause_at` = 1.5 × high, at least $0.10).
   - It waits for Ryan's OK; Continue adds another 0.5 × high.
8. **Plain labels** everywhere ("search", not "campaign", in the UI). Stemmed words are internal only and never shown.
9. **Parallel over sequential** when the cost is the same.
   - State records lookups run states in parallel.
   - The Budget reserves each call's cost, so parallel calls can't overspend together.
10. **Hosting:** nothing is exposed to the internet. Public pages go only through Cloudflare Pages via deploy-project.
11. **Never print or commit secrets.**
12. Commits are authored as Ryan Leonard <ryan@lemurmarketing.net>.

## Search form (web/index.html, web/app.js)

| Field | Notes |
|---|---|
| Type of business | Google category, with autocomplete |
| Words that describe this work | Curated keywords (`niche.KEYWORDS`, e.g. bathroom/kitchen remodel, garage door, lawyer, dentist). Generic tail words are dropped (`DROP_TAIL`). |
| Also look in these related categories | Curated pairs in `niche.RELATED` (e.g. bathroom ↔ kitchen pre-checked), at most 8 unticked suggestions, each with ≥500 businesses. Not-a-client and activity categories are excluded. |
| Where | Around a place (miles) / State / Nationwide |
| At least this many Google reviews | Default 10. Applied in the pull, so it drives cost. |
| Try a small sample first | Checkbox |

- The estimate is free and instant (`estimate.py`, calibrated on the national deck pull, density grid in
  `cache/density.json`).
- On launch, the server recomputes the estimate and sets the budget to `pause_at`.
- Searches are queued and run one at a time in a worker thread. Each one is stored in `runs/<id>/campaign.json`.
  - Actions: Continue, Stop, Re-run free (offline, in place), Log.

## Pipeline (prospect_hunter/run.py)

| Step | What happens | Cost |
|---|---|---|
| 1 | **Pull:** one query for the category, plus one query per keyword in the related categories (up to 3) | DataForSEO $0.012/request + $0.00036/row, cached |
| 2 | **Clean** (`clean.py`): category fit (primary / secondary / related / other), services text, city, photos, description, hours, service area, trade word in name. Substring-only matches are dropped. | free |
| 3 | **Crawl every website** (16 parse workers): emails, trade mentions and trade page, analytics, ads and pixel tags, speed, HTTPS, builder, footer year, agency credits, tracking IDs | free |
| 4 | **Website level** (`merge.website_level`): Strong / Light / Wrong sense only / No mention / Blocked / Site down / Broken link / No website | free |
| 5 | **Second look** (`confirm.py`) for No mention / Wrong sense rows: homepage visible text, menu links, sitemaps. The confirmed-off-trade drop happens after this. | free |
| 6 | **Review dates** for every remaining business with a Google ID | $0.00075 each |
| 7 | **Lead-gen check** (Lead Gen Hunter scorer + network links). Unclear listings get a **state records lookup** (Apify, router with daily canaries, states in parallel, 8 workers). Unregistered → lead gen. Unsupported or failed canary → "no registry for state" / check by hand. | ~$0.015/name typical |
| 8 | **Agencies** (`agencies.py`): footer credits, platforms, shared tracking IDs. Confidence is high/medium/low. Low means a one-word or generic name-only credit; these are excluded from "Has an agency". | free |
| 9 | **Weak presence score** (`scoring.weak_presence`) | free |
| 10 | **Outputs:** `all_rows.json`, `all.csv`, `businesses.xlsx`, `dropped.csv`, `summary.json`, `spend.json`, `log.txt` | free |

### Weak presence score (scoring.WEAK)

- **Website signals:**
  - no site (2)
  - site down (2)
  - no HTTPS
  - homepage takes more than 3 s
  - no analytics
  - no ad tracking
  - footer year 2023 or older
  - thin trade content
  - DIY site builder
- **Profile signals:**
  - reviews fewer than half the search's median
  - rating below 4.3
  - no review in the last 365 days
  - fewer than 10 photos
  - no description
  - no hours
  - trade not the primary category
  - profile unclaimed

The reasons are shown next to the score.

## Results viewer (web/viewer.js, shared with deckprospects)

- **Quick filters:** the 4 chips, with tooltips. The weak threshold is adjustable.
- **Facets:**
  - Agency found
  - Weak presence score
  - State records check
  - Last review buckets (30 days / 31–90 days / 91 days–1 year / 1–2 years / 2–3 years / over 3 years / not checked)
  - Category fit, website level, service area, and others
- **Columns:** Business, Agency, Weak presence, Rating (+ reviews), Last review, Website, Contact.
- A funnel shows what's hidden and what's showing. A Clear filters button resets the view.
- Saved lists are kept in browser localStorage.
- Phone layout: stacked cards, a "⋯" menu, and a shared tooltip (hover, focus, tap or long-press).
- **Drawer:** weak reasons, trade fit, lead-gen check, state records.
- **Downloads:** `businesses.xlsx`, with these sheets:
  - All businesses
  - Not lead gen
  - Lead gen only
  - Has an agency
  - Weak agency work (4+)
  - Agencies

  There is also `all.csv`.

## Files

```
prospect_hunter/
  server.py        web app + API + search queue (GET /api/state|categories|trades|campaigns/<id>[/data|/log|/files/..];
                   POST /api/trade/suggest|trade/related|estimate|campaigns|campaigns/<id>/(stop|resume|rerun))
  run.py           pipeline;  clean.py, merge.py, confirm.py, agencies.py, scoring.py, workbook.py
  niche.py         KEYWORDS, RELATED, DROP_TAIL, ACTIVITY, NOT_A_CLIENT, stemming/term_regex (internal)
  estimate.py      free estimate + pause_at;  budget.py  thread-safe reservation, spend.json
  location.py      geocode cache + reverse geocode (Nominatim)
  app_export.py    rows -> viewer JSON (used for deckprospects)
  providers/       listings_dataforseo, reviews_dataforseo, registry (Apify router: registry1/2/3)
web/               index.html, app.js, viewer.js (local SPA)
niches/            trade profiles (deck-builder, fence-contractor, swimming-pool-contractor)
config.json        providers, secret names, rates, crawl, registry coverage + canaries, server bind/port/login
runs/<id>/         every search's cache and outputs (re-runs reuse caches; only missing data is fetched)
tests/             test_niche.py, test_drop.py (19 tests): python3 -m unittest discover tests
qa/agency_audit.txt  one-word agencies excluded as low confidence (e.g. WebJIVE, WebKitty), to review
```

Secrets are read by name from `PROSPECT_HUNTER_ENV_FILE=/home/rladmin/lead-gen-hunter/.env`.

## Data on hand (2026-10-09)

**National deck builders, 10+ reviews** (`runs/deck-builder-national-10rev`):

- **Pull:** 9,307 rows. 207 were dropped: 38 substring-only and 169 confirmed off-trade. 9,100 businesses are kept.
- **Quick filters:** Not lead gen 8,867 · Lead gen 209 · Has an agency 1,958 · Weak agency work (4+) 543.
- **Lead gen:** 24 listings are check by hand.
- **State records:** 83 registered, 86 not registered, 24 couldn't verify.
  - The unverified ones are states with no registry, plus failed canaries in SC, UT and MD.
- **Last review:** 58 listings were not checked.
- **Spend in this app:**

  | Item | Cost |
  |---|---|
  | Review dates | $1.73 |
  | Records | $2.96 |
  | **Total** | **$4.68** |

  The original listing pull was paid for in the earlier deck project.

**Other runs:**

- **Palatine test** (`test-palatine-app`): 244 businesses. All 15 records lookups came back not registered, so
  there are 52 lead gen.
- **Pool contractors, Naperville IL, 25 miles:** a live test that cost about $0.13.
- **Fence contractors:** Indianapolis (20 miles) and Rhode Island, the first live runs (2026-10-02, $0.22).

## Known limits / ideas not started

- **Registry coverage:** no lookup provider for AZ, IN, KS, NE, SD or WY. A state's daily canary can fail, and
  then its lookups are marked couldn't verify.
- **Agency matching:** real one-word agencies are excluded as low confidence. See `qa/agency_audit.txt` if Ryan wants
  them added back.
- **AgencyBrain merge:** a TypeScript port running as a server job, not a Claude Code worker. The Python version stays
  standalone in Ryan's repo. RFC 0013 is proposed but not written.
- **Indexing every niche nationally:** costed earlier, not done.
