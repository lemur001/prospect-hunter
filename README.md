# Prospect Hunter

Find and score local service-business prospects for any trade in any place, the way the national deck-builder
project did it (`~/builds/deck-prospects`), from one query:

```
prospect hunter pool builders within 25 miles of Naperville IL
```

The skill is `.claude/skills/prospect-hunter/SKILL.md` (linked from `~/.claude/skills/prospect-hunter`). The tool is
`python3 -m prospect_hunter run '<json>'`; its input schema is `tool.json` (the AgencyBrain tool definition).
Design notes: `docs/DESIGN.md`.

## Pipeline (one run)

| Stage | Cost |
|---|---|
| 1. Pull listings for the trade and location (3 queries) | paid, budget-capped, cached |
| 2. Keep listings in the trade (trade profile rules) | free |
| 3. Crawl each website once: emails, trade content, ads/analytics, speed, HTTPS, builder, footer year, social, agency credits, tracking IDs, page sketch, bot walls | free |
| 4. Review dates (only if a recency criterion is set, only for listings passing min_rating) | paid, budget-capped, cached |
| 5. Lead-gen screen (Lead Gen Hunter scorer + network links + its confirmed list) | free |
| 6. Agencies (footer credits, platforms, shared tracking IDs) | free |
| 7. Apply the run's criteria, score, tier | free |
| 8. Workbook + CSVs, copied to `~/shared/prospect-hunter/<run>/` | free |

## Data, not code

- `niches/<trade>.json`: trade profiles (primary category, related categories, trade words, false contexts,
  franchise names). New trades get a draft from the provider's free category list; a person confirms it.
- `presets/criteria.json`: named criteria presets. A run can pass any criteria; nothing is hard-coded.
- `config.json`: providers, secret names, rates, crawl settings, shared folder.

## Requirements

Python 3.11+, `uv` (the crawl and workbook stages run with httpx/openpyxl via `uv run --with`), the listings/reviews
provider credentials (named in `config.json`, read through `prospect_hunter/secrets.py`), and optionally
`~/lead-gen-hunter` for its lead-gen scorer and confirmed list.
