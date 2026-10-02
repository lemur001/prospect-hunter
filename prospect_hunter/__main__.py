"""CLI:  python3 -m prospect_hunter run '<json params>'   |   python3 -m prospect_hunter niche "<trade>"

Examples:
  python3 -m prospect_hunter run '{"niche":"deck-builder","location":{"type":"radius","place":"Palatine, IL","miles":25},
                                   "preset":"growth-default","budget_usd":0,"dry_run":true}'
  python3 -m prospect_hunter niche "pool builder"     # draft a trade profile (free)
"""
import json
import sys

from . import niche, run


def main(argv):
    if len(argv) < 2 or argv[0] not in ("run", "niche"):
        print(__doc__)
        return 2
    if argv[0] == "niche":
        prof = niche.get(argv[1])
        if prof:
            print(json.dumps({"status": "exists", "file": niche.path(prof["slug"]), "profile": prof}, indent=1))
            return 0
        draft, cands = niche.suggest(argv[1])
        print(json.dumps({"status": "draft_saved", "file": niche.save(draft), "draft": draft,
                          "category_candidates": cands}, indent=1))
        return 0
    params = json.loads(argv[1])
    print(json.dumps(run.run(params, log=lambda m: print(m, file=sys.stderr, flush=True)), indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
