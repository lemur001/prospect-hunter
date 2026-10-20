"""Paid checks on chosen businesses, DataForSEO adapters (standard queue: post tasks, then collect them).

- posts: business_data/google/my_business_updates, keyword "place_id:<id>", newest 10 posts -> latest post date.
- ads:   serp/google/ads_search by the website's domain (Google's ads library: Search, display, YouTube, Maps ads;
         not Local Services Ads) -> when an ad was last and first shown.
Task ids are saved as they are posted, so a restart collects them instead of paying again."""
import time
from concurrent.futures import ThreadPoolExecutor

from ..util import config
from .reviews_dataforseo import _call

POSTS = "https://api.dataforseo.com/v3/business_data/google/my_business_updates/"
ADS = "https://api.dataforseo.com/v3/serp/google/ads_search/"
PENDING = (40601, 40602, None)   # handed / in queue / no answer yet
NO_RESULTS = 40102


def rates():
    r = config().get("rates_usd", {})
    return {"posts": r.get("posts_per_business", 0.00225), "ads": r.get("ads_per_domain", 0.0006)}


def _day(ts):
    return (ts or "")[:10]


def parse_posts(t):
    res = (t.get("result") or [{}])[0] or {}
    dates = sorted(_day(i.get("timestamp")) for i in res.get("items") or [] if i.get("timestamp"))
    return {"last": dates[-1] if dates else "", "n": res.get("items_count") or len(dates)}


def parse_ads(t):
    res = (t.get("result") or [{}])[0] or {}
    items = [i for i in res.get("items") or [] if i.get("type") == "ads_search"]
    last = sorted(_day(i.get("last_shown")) for i in items if i.get("last_shown"))
    first = sorted(_day(i.get("first_shown")) for i in items if i.get("first_shown"))
    return {"last": last[-1] if last else "", "first": first[0] if first else "", "n": len(items),
            "advertiser": next((i.get("title") for i in items if i.get("title")), "")}


KINDS = {
    "posts": (POSTS, "task_get/", parse_posts,
              lambda key: {"keyword": f"place_id:{key}", "location_code": 2840, "language_code": "en", "depth": 10}),
    "ads": (ADS, "task_get/advanced/", parse_ads,
            lambda key: {"target": key, "location_code": 2840, "platform": "all", "depth": 40}),
}


def run(kind, keys, pending, budget, save, log, stopped, max_wait_s=3 * 3600):
    """keys: what to look up (place IDs for posts, domains for ads). pending: {task_id: key}, kept by the caller so a
    restart resumes. save(results {key: {...}}) is called as answers arrive. Returns the keys still unanswered."""
    base, get_path, parse, body = KINDS[kind]
    rate = rates()[kind]
    waiting = set(pending.values())
    todo = [k for k in keys if k not in waiting]
    for i in range(0, len(todo), 100):
        if stopped():
            return list(pending.values())
        batch = todo[i:i + 100]
        budget.check(kind, len(batch) * rate)
        res = _call(base + "task_post", [{**body(k), "tag": k[:255]} for k in batch])
        spent = 0.0
        for t in res.get("tasks") or []:
            if t.get("status_code") == 20100:
                pending[t["id"]] = t["data"]["tag"]
                spent += t.get("cost") or 0
        budget.charge(kind, spent, f"posted {len(batch)}")
        save({}, pending)
    log(f"{kind}: waiting on {len(pending):,} answers")

    def collect(tid):
        t = (_call(base + get_path + tid).get("tasks") or [{}])[0]
        code = t.get("status_code")
        if code == 20000:
            return tid, parse(t)
        if code == NO_RESULTS:
            return tid, parse({})
        if code in PENDING:
            return tid, None
        return tid, {"error": f"{code} {t.get('status_message') or ''}".strip()}

    start = time.time()
    while pending and time.time() - start < max_wait_s and not stopped():
        time.sleep(30)
        got = {}
        with ThreadPoolExecutor(16) as ex:
            for tid, rec in ex.map(collect, list(pending)):
                if rec is not None:
                    got[pending.pop(tid)] = rec
        save(got, pending)
        if got:
            log(f"{kind}: {len(pending):,} still waiting")
    return list(pending.values())
