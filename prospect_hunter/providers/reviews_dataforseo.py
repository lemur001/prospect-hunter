"""Reviews provider, DataForSEO adapter (business_data/google/reviews, standard queue).
Fetches the newest 10 reviews per business to date its most recent review. Results append to a jsonl
cache per run, so a re-run only pays for businesses not already saved."""
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..util import config, jsonl_by
from .listings_dataforseo import _auth

API = "https://api.dataforseo.com/v3/business_data/google/reviews/"


def rate():
    return config().get("rates_usd", {}).get("reviews_per_business", 0.00075)


def _call(url, data=None):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                         headers={"Authorization": _auth(), "Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=120))
        except Exception:
            time.sleep(5 * (attempt + 1))
    return {}


def newest(cids, out_path, tasks_path, budget, stage, max_wait_s=3 * 3600, log=print):
    done = set(jsonl_by(out_path, "cid"))
    pending = json.load(open(tasks_path)) if os.path.exists(tasks_path) else {}
    todo = [c for c in sorted(set(cids)) if c not in done and c not in set(pending.values())]
    if todo:
        budget.check(stage, len(todo) * rate())
    for i in range(0, len(todo), 100):
        batch = todo[i:i + 100]
        res = _call(API + "task_post", [{"cid": c, "language_code": "en", "location_code": 2840, "depth": 10,
                                          "sort_by": "newest", "tag": c} for c in batch])
        spent = 0.0
        for t in res.get("tasks") or []:
            if t.get("status_code") == 20100:
                pending[t["id"]] = t["data"]["tag"]
                spent += t.get("cost") or 0
        budget.charge(stage, spent, f"posted {len(batch)}")
        json.dump(pending, open(tasks_path, "w"))
    log(f"  reviews: {len(done):,} cached, {len(todo):,} posted, waiting on {len(pending):,}")
    out = open(out_path, "a")

    def collect(tid):
        t = (_call(API + "task_get/" + tid).get("tasks") or [{}])[0]
        code = t.get("status_code")
        if code == 20000:
            res = (t.get("result") or [{}])[0] or {}
            return tid, {"cid": pending[tid], "status": "ok", "reviews_count": res.get("reviews_count"),
                         "newest": [i.get("timestamp") for i in (res.get("items") or []) if i.get("timestamp")]}
        if code in (40601, 40602, None):
            return tid, None
        return tid, {"cid": pending[tid], "status": f"error {code}", "newest": []}

    start = time.time()
    while pending and time.time() - start < max_wait_s:
        time.sleep(30)
        with ThreadPoolExecutor(16) as ex:
            for tid, rec in ex.map(collect, list(pending)):
                if rec is not None:
                    out.write(json.dumps(rec) + "\n")
                    out.flush()
                    del pending[tid]
        json.dump(pending, open(tasks_path, "w"))
        log(f"  reviews: {len(pending):,} still pending")
    out.close()
    return len(pending)
