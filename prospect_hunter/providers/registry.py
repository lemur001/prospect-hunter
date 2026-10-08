"""Registry routing with per-state canaries.

A registry source can fail silently: it returns zero rows for everyone, which looks exactly like "not
registered" and would wrongly remove real businesses. Before a provider's answers count in a state, it must
find that state's canary (a business known to be registered there, config registry.canaries), checked once per
day and cached. A provider that misses its canary is treated as broken for that state today: its "not_found"
answers are not used, and the other provider is tried. Errors, "inconclusive" and "unsupported" never count as
"not registered"; those listings stay "check by hand".
"""
import json
import os
from datetime import date

from . import registry_apify as p1
from . import registry_shelvick as p2
from . import registry_wyoming as p3
from ..util import ROOT, config

PROVIDERS = {"registry1": p1, "registry2": p2, "registry3": p3}


def _canary_path(prov, state):
    return os.path.join(ROOT, "cache", "registry_canary", f"{prov}-{state}-{date.today()}.json")


def canary_ok(prov, state, budget):
    """True if the provider finds this state's known-registered business today (cached per day)."""
    name = (config().get("registry", {}).get("canaries") or {}).get(state)
    if not name:
        return False  # no canary configured: don't trust silent zeros
    p = _canary_path(prov, state)
    if os.path.exists(p):
        return json.load(open(p))["ok"]
    if prov == "registry1":
        res = p1.lookup(name, state, budget, stage="registry-canary")
    else:
        res = PROVIDERS[prov].lookup_many([name], state, budget, stage="registry-canary")[name]
    ok = res.get("result") == "registered"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"ok": ok, "canary": name, "result": res.get("result")}, open(p, "w"))
    return ok


def order(state):
    """Providers to try for a state, cheapest reliable first (config registry.routing overrides)."""
    routing = config().get("registry", {}).get("routing", {})
    if state in routing:
        return [x for x in routing[state] if PROVIDERS[x].supported(state)]
    # provider 2: misses free, so it goes first; in its higher-priced (extended) states, provider 1 goes first.
    # Whichever is tried first must pass that state's canary, otherwise the other one is used.
    pref = ("registry1", "registry2") if state in p2.settings()["extended"] else ("registry2", "registry1")
    return [x for x in pref + ("registry3",) if PROVIDERS[x].supported(state)]


def typical(names_by_state):
    """What a lookup round usually costs: most names resolve on the first search and misses are free (measured about
    1.4 cents a name in the 2026-10-03 coverage test), plus one daily canary per state. Used to decide whether to start;
    every paid call still checks the remaining budget for its own worst case before it spends."""
    per = float(config().get("rates_usd", {}).get("registry_typical_per_name", 0.015))
    return sum(len(n) for n in names_by_state.values()) * per + 0.01 * len(names_by_state)


def worst_case(names_by_state):
    """Upper bound across both providers (canaries included)."""
    total = 0.0
    for st, names in names_by_state.items():
        for prov in order(st):
            mod = PROVIDERS[prov]
            if prov == "registry1":
                total += sum(mod.worst_case_for(n) for n in names) + mod.worst_case_for("canary name")
            else:
                total += mod.worst_case(len(names) + 1, st)
    return total


def decide(names_by_state, budget, log=print, workers=8):
    """{(state, name): result}. Uses the first provider in order() whose canary passes. States run in parallel (each is
    its own lookup job, so it's no cheaper one at a time); the shared Budget reserves each call's cost before it runs."""
    from concurrent.futures import ThreadPoolExecutor
    out = {}
    with ThreadPoolExecutor(max(1, min(workers, len(names_by_state)))) as ex:
        for part in ex.map(lambda item: _decide_state(item[0], item[1], budget, log), list(names_by_state.items())):
            out.update(part)
    return out


def _decide_state(st, names, budget, log):
    out = {}
    if True:
        res = {n: {"result": "unsupported", "state": st} for n in names}
        for prov in order(st):
            if not canary_ok(prov, st, budget):
                log(f"  registry: {prov} failed its {st} canary today; not trusting its answers there")
                for n in names:
                    res[n] = {"result": "error", "state": st, "detail": f"{prov} failed canary"}
                continue
            if prov == "registry1":
                got = {n: p1.lookup(n, st, budget) for n in names}
            else:
                got = PROVIDERS[prov].lookup_many(names, st, budget)
            res = {n: {**got[n], "provider": prov} for n in names}
            break
        for n in names:
            out[(st, n)] = res[n]
    return out
