# Prospect Hunter

Find and score local service-business prospects for any trade in any place, the way the national deck-builder
project did it (`~/builds/deck-prospects`), from one query:

```
prospect hunter pool builders within 25 miles of Naperville IL
```

The skill is `.claude/skills/prospect-hunter/SKILL.md` (linked from `~/.claude/skills/prospect-hunter`). The tool is
`python3 -m prospect_hunter run '<json>'`; its input schema is `tool.json` (the AgencyBrain tool definition).
Design notes: `docs/DESIGN.md`.

## Current state

**Working version as of 2026-10-09.** Everything about how it works now (the local app at http://192.168.1.20:8787,
the pipeline, Ryan's rules, data on hand, known limits) is in `docs/PROJECT_NOTES.md`. Read that first.
`docs/DESIGN.md` is the original 2026-10-02 design; tiers, scoring and criteria cutoffs described there were removed.

## Data, not code

- `niches/<trade>.json`: trade profiles (primary category, related categories, trade words, false contexts,
  franchise names). New trades get a draft from the provider's free category list; a person confirms it.
- `config.json`: providers, secret names, rates, crawl settings, shared folder.

## Requirements

Python 3.11+, `uv` (the crawl and workbook stages run with httpx/openpyxl via `uv run --with`), the listings/reviews
provider credentials (named in `config.json`, read through `prospect_hunter/secrets.py`), and optionally
`~/lead-gen-hunter` for its lead-gen scorer and confirmed list.
