---
name: prospect-hunter
version: 1
description: Prospect Hunter. Finds and scores local service-business prospects for one trade in one place (a radius around a city, a whole state, or nationwide) from Google Business Profiles, their websites and their reviews; screens out lead-generation listings; identifies each prospect's marketing agency; and writes a prospect workbook. Use when someone asks to find, pull, build or refresh prospects or a lead list for a trade, e.g. "prospect hunter pool builders within 25 miles of Naperville", "find deck builder prospects in Texas", "roofing prospects nationwide".
allowed-tools: hunt_prospects
department: sales
produces: prospect-list
---

# Prospect Hunter

One query, a trade plus a place plus criteria, produces the same prospect list and workbook the national deck-builder
project produced. Spending is capped in code by the run's budget. The tool refuses any paid stage that would
go over it.

Local use: run from `~/prospect-hunter` with `python3 -m prospect_hunter run '<json>'` (the `hunt_prospects` tool's
input, see `tool.json`). Set `PROSPECT_HUNTER_ENV_FILE` to the file holding the provider credentials.

## 1. Read the request

Get four things. Ask for anything missing in one question.

- **Trade**, e.g. "pool builders", "tuckpointing", "roofing".
- **Location**, in one of three shapes:
  - `{"type": "radius", "place": "Naperville, IL", "miles": 25}`: "within 25 miles of Naperville"
  - `{"type": "state", "state": "TX"}`: "in Texas"
  - `{"type": "national"}`: "nationwide" (US lower 48 + DC)
- **Criteria.** Nothing is fixed. Offer the presets in `presets/criteria.json` (`growth-default` = 10+ reviews,
  4.0+ stars, a review in the last 2 years, lead-gen removed; `wide-net` = 5+ reviews, no rating/recency cutoff)
  or take explicit values. `min_reviews` is required because it's applied in the paid pull and drives the cost.
  The rest (`min_rating`, `max_days_since_last_review`, `exclude_lead_gen`, `exclude_franchises`,
  `include_primary_category`, `registry_check`: off | check | flagged) only apply when set.
- **Budget** in dollars. Never assume one. Get it from the person after showing the estimate (step 3).

## 2. Make sure the trade has a confirmed profile

A trade profile (`niches/<slug>.json`) says what counts as being in the trade: the Google primary category, related
categories whose businesses also do the work, the words that mean the trade on a website, and false contexts to
ignore (for decks: "roof deck", "deck staining"). Profiles are data, not code.

- Existing profiles: `ls niches/`. `deck-builder` is confirmed.
- New trade: run `python3 -m prospect_hunter niche "<trade>"`. It's free: it reads the listings provider's
  category list and saves a **draft**. Show the person the suggested primary category, the related categories and
  the trade words, adjust them with them, then set `"confirmed": true`. The tool refuses to spend anything on an
  unconfirmed profile.
- Trades Google files under another name are aliased (tuckpointing → Masonry contractor).

## 3. Estimate, then get approval

Run with `"dry_run": true` first. It spends nothing and returns the plan and the cost structure:
- listings: per request plus per row, 1,000 rows a page, 3 queries per run. Radius searches are usually 1 page
  per query; a state or nationwide trade can be many pages.
- review dates: per business, only when `max_days_since_last_review` is set, and only for listings that pass
  `min_rating`.
- business registry (when `registry_check` is `check` or `flagged`): only for listings the lead-gen screen can't
  decide. The price is the same in every state: a small charge per search plus one per result returned, with
  results capped. An unregistered name costs only the search charge. Three registry providers are routed by state (`providers/registry.py`, `config.json` → `registry`):
  provider 2 (44 states + DC; misses free) goes first, except in its higher-priced states, where
  provider 1 goes first; provider 3 covers Wyoming. **Every provider must find that state's canary**, a
  business known to be registered there and checked once a day, before its "not registered" answers count.
  A live test on 2026-10-03 found provider 1 silently returning nothing in MT, NJ, UT and WI, and provider 2
  failing in SC, so this check is essential. Failed, inconclusive (result cap hit) or unsupported lookups never
  count as "not registered"; those listings stay "check by hand". No registry: AZ, IN, KS, NE, SD (their own
  sites require a captcha). The dry run shows the worst case. If the budget can't cover it, the stage is skipped, not
  half-run.
- everything else (website crawl, lead-gen screen, agencies, scoring, workbook) is free.

Tell the person the estimate and ask for a budget. For an untested trade or a big area, suggest
`"max_pages": 1` to see one page first. Only run with `budget_usd` > 0 after an explicit yes.

## 4. Run

```bash
python3 -m prospect_hunter run '{"niche": "...", "location": {...}, "preset": "...", "criteria": {...},
                                 "budget_usd": N}'
```

Stages: pull, tag every listing (nothing is dropped), crawl every website once, review dates, lead-gen screen,
agencies, merge and apply criteria as flags, score, workbook, publish to the shared folder. Every row the pull paid for
is kept in `all.csv` with `filtered_out_by` saying which criteria hide it; `prospects.csv` is the rows with none.
Review dates are only bought for rows that something says sell the trade and that pass `min_rating`. Re-running the same query resumes and only fetches what's
missing, at no extra cost. If it stops at the budget (`"status": "stopped_at_budget"`), report how much was spent
and how much more the next stage needs, and ask before raising the budget.

Website check, one result per business: Strong (trade page, trade in the title/heading, or 3+ mentions), Light
(1-2 mentions), Wrong sense only (e.g. only "pool deck"), No mention on homepage, or Couldn't check (blocked / site
down / broken link / no website). A failed deep link is retried at the homepage, and slow or flaky sites get a second,
slower pass. "Sells the trade" = the trade category, the trade word on the Google profile (name, description, or its
Google services), or a Strong/Light website. Other trades (pool, concrete, painting) are kept and decided by this.
`service_area` criterion: "only" or "exclude" service-area businesses (no street address on the profile).

## 5. Report

From the summary: how many listings were pulled, in the trade, and on the prospect list; the cuts per criterion;
tier counts; lead-gen removed or check-by-hand; agencies found; spend. Point to the workbook in the shared folder
(`prospects.xlsx`, plus `prospects.csv` and `all.csv` with everyone).

- **Tier 1:** sells the trade on its website but the trade isn't its primary Google category. That's the clearest
  optimization gap.
- **Tier 2:** other businesses without the trade as primary.
- **Tier 3:** the trade is already primary.
- The score adds growth gaps (no ads, no analytics, no/slow/insecure site, DIY builder, outdated, no social) and
  fit (review count, rating, reachable).

Web app: `python3 -m prospect_hunter.app_export ~/builds/prospecthunter/public <run> [<run> ...]` exports runs for the
password-protected Prospect Hunter app (filters as views, a funnel of what each filter removes, saved lists), then
`~/SecondBrain/.claude/scripts/deploy-project prospecthunter --yes`. Every exported run must stay in the list
(the export rewrites `data/runs.json`).

Lead-gen screen: a listing is removed when its own evidence reaches 4 points, and marked "check by hand" at 2–3.
With `registry_check`, the business registry decides the check-by-hand listings: no entity registered under the
exact listed name → removed as lead-gen; registered → cleared as a real business. (`flagged` also confirms the
auto-removed ones.)

Registry search rules (in code, `providers/registry_apify.py`):
- Drop the legal ending (LLC, Inc., Corp., Co., Ltd., PLLC, LP) and search the name as written.
- Only if the name has "&" without spaces, also search it spaced ("D&J Masonry" → "D & J Masonry"). The registry
  stores "D & J MASONRY" and won't find the unspaced form.
- Only if it has other punctuation (apostrophes, periods, hyphens), also search it without that punctuation.
- A plain name gets exactly one search. No partial or brand-only searches: they can't change an exact-name result.
- Match = equal after dropping the legal ending on both sides, case and punctuation, with "&" = "and". A profile
  with or without "LLC" is never a mismatch, since Google asks profiles not to use legal endings.
Signals are same-day keyword+city domains, near-sequential phone blocks, its phone on another listing's website,
bot walls, a keyword+city domain, shared street address, near-identical site text, Lead Gen Hunter's scorer, and
its confirmed list. Shared tracking IDs and emails are **not** lead-gen evidence (they mean one agency's clients or
one owner) and feed the agency grouping instead. To correct a listing, add it to `runs/<run>/leadgen_overrides.json`
as `{"<place_id>": "remove" | "check" | "keep"}` and re-run (free).
