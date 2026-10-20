"""Paid checks on businesses you pick in the results (or on every business a search finds, when ticked on the search
form): last Google profile post, Google ads, email check. Each result is saved on the business record, so a business is
never paid for twice and every search shows it.

A job is records/checks/<id>/job.json plus spend.json. It runs in a background thread; the three kinds run in parallel
under one Budget. Spending pauses at 50% over the planned cost (at least $0.10) until you click Continue.
DataForSEO task ids are saved as they're posted, so a restart collects them instead of paying again.
"""
import os
import queue
import secrets as pysecrets
import threading
import traceback
from datetime import datetime

from . import records
from .budget import Budget, BudgetExceeded
from .providers import checks_dataforseo as dfs, email_millionverifier as mv
from .util import dump, host, load

KINDS = ["posts", "ads", "email"]
LABELS = {"posts": "Last Google profile post", "ads": "Google ads", "email": "Email check"}
DIR = os.path.join(records.DIR, "checks")
JOBS = queue.Queue()
LOCK = threading.RLock()
CANCEL = set()


def _jpath(jid):
    return os.path.join(DIR, jid, "job.json")


def get(jid):
    return load(_jpath(jid)) if jid and all(c.isalnum() or c == "-" for c in jid) else None


def _save(job):
    # the kinds run in parallel and each adds to its own pending dict while another may be saving: retry on that race
    with LOCK:
        for _ in range(5):
            try:
                tmp = _jpath(job["id"]) + ".tmp"
                dump(tmp, job)
                os.replace(tmp, _jpath(job["id"]))
                return
            except RuntimeError:
                continue


def _domain(website):
    return host(website) if website else ""


def plan(items, kinds):
    """What each check would cost for these businesses: only the ones not already checked are counted.
    items: [{id, website, email}]."""
    have = records.checks_for([i["id"] for i in items])
    out = {}
    if "posts" in kinds:
        todo = [i["id"] for i in items if "last" not in (have[i["id"]].get("posts") or {})]
        out["posts"] = {"eligible": len(items), "todo": len(todo), "usd": round(len(todo) * dfs.rates()["posts"], 4)}
    if "ads" in kinds:
        with_site = [i for i in items if _domain(i.get("website"))]
        todo = sorted({_domain(i["website"]) for i in with_site if "last" not in (have[i["id"]].get("ads") or {})})
        out["ads"] = {"eligible": len(with_site), "todo": len(todo), "usd": round(len(todo) * dfs.rates()["ads"], 4)}
    if "email" in kinds:
        with_email = [i for i in items if i.get("email")]
        todo = sorted({i["email"] for i in with_email if (have[i["id"]].get("email") or {}).get("email") != i["email"]})
        out["email"] = {"eligible": len(with_email), "todo": len(todo), "usd": round(len(todo) * mv.rate(), 4),
                        "ready": mv.ready()}
    return {"kinds": out, "usd": round(sum(k["usd"] for k in out.values()), 4), "businesses": len(items)}


def start(items, kinds, label):
    kinds = [k for k in KINDS if k in kinds]
    if not kinds:
        raise ValueError("pick at least one check")
    if "email" in kinds and not mv.ready():
        raise ValueError("add your MillionVerifier key in Settings to run the email check")
    p = plan(items, kinds)
    if not any(p["kinds"][k]["todo"] for k in kinds):
        raise ValueError("every business here already has these checks")
    jid = datetime.now().strftime("%Y%m%d-%H%M%S-") + pysecrets.token_hex(2)
    job = {"id": jid, "label": label, "kinds": kinds, "created": datetime.now().isoformat(timespec="seconds"),
           "planned_usd": p["usd"], "approved_usd": round(max(0.10, 1.5 * p["usd"]), 2), "status": "queued",
           "progress": {k: {"total": p["kinds"][k]["todo"], "left": p["kinds"][k]["todo"]} for k in kinds},
           "pending": {k: {} for k in kinds}, "error": "",
           "items": [{"id": i["id"], "website": i.get("website") or "", "email": i.get("email") or ""} for i in items]}
    _save(job)
    JOBS.put(jid)
    return summary(job)


def summary(job):
    sp = load(os.path.join(DIR, job["id"], "spend.json"), {"entries": []})
    return {k: v for k, v in job.items() if k not in ("items", "pending")} | \
        {"spent_usd": round(sum(e["usd"] for e in sp["entries"]), 4), "businesses": len(job.get("items") or [])}


def jobs(limit=20):
    if not os.path.isdir(DIR):
        return []
    out = [summary(j) for j in (get(d) for d in sorted(os.listdir(DIR), reverse=True)[:limit]) if j]
    return out


def stop(jid):
    job = get(jid)
    if not job:
        raise ValueError("no such check")
    if job["status"] == "running":
        CANCEL.add(jid)
    elif job["status"] in ("queued", "paused"):
        job.update(status="stopped", error="Stopped by you. Continue picks up where it left off.")
        _save(job)
    return summary(job)


def resume(jid):
    """Continue a stopped or paused check. For a paused one, this click is the OK to spend another half of the plan."""
    job = get(jid)
    if not job or job["status"] not in ("stopped", "paused", "failed", "interrupted"):
        raise ValueError("only a stopped, paused or failed check can be continued")
    if job["status"] == "paused":
        job["approved_usd"] = round(job["approved_usd"] + max(0.10, 0.5 * job["planned_usd"]), 2)
    job.update(status="queued", error="")
    _save(job)
    JOBS.put(jid)
    return summary(job)


def _run_kind(job, kind, budget, log):
    items = job["items"]
    pending = job["pending"][kind]
    have = records.checks_for([i["id"] for i in items])
    prog = job["progress"][kind]

    def left(n):
        with LOCK:
            prog["left"] = n
            _save(job)

    if kind == "posts":
        keys = [i["id"] for i in items if "last" not in (have[i["id"]].get("posts") or {})]
        done = set()

        def save(got, pend):
            records.save_checks("posts", got)
            done.update(got)
            left(len(keys) - len(done))
        dfs.run("posts", keys, pending, budget, save, log, lambda: job["id"] in CANCEL)
    elif kind == "ads":
        by_domain = {}
        for i in items:
            d = _domain(i["website"])
            if d and "last" not in (have[i["id"]].get("ads") or {}):
                by_domain.setdefault(d, []).append(i["id"])
        keys = sorted(by_domain)
        done = set()

        def save(got, pend):
            records.save_checks("ads", {pid: {**rec, "domain": d} for d, rec in got.items() for pid in by_domain.get(d, [])})
            done.update(got)
            left(len(keys) - len(done))
        dfs.run("ads", keys, pending, budget, save, log, lambda: job["id"] in CANCEL)
    else:
        by_email = {}
        for i in items:
            if i["email"] and (have[i["id"]].get("email") or {}).get("email") != i["email"]:
                by_email.setdefault(i["email"], []).append(i["id"])
        todo = sorted(by_email)
        n = len(todo)
        from concurrent.futures import ThreadPoolExecutor

        def one(e):
            if job["id"] in CANCEL:
                return
            budget.check("email", mv.rate())
            res = mv.check(e)
            budget.charge("email", mv.rate() if res["raw"] != "no answer" else 0, e.split("@")[-1])
            records.save_checks("email", {pid: res for pid in by_email[e]})
            nonlocal n
            with LOCK:
                n -= 1
            left(n)
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(one, todo))


def _run(job, log):
    budget = Budget(os.path.join(DIR, job["id"]), job["approved_usd"])
    errors = []

    def go(kind):
        try:
            _run_kind(job, kind, budget, log)
        except BudgetExceeded as ex:
            errors.append(("paused", str(ex)))
        except Exception as ex:  # noqa: BLE001
            errors.append(("failed", f"{LABELS[kind]}: {ex}"))
            log(traceback.format_exc())
    threads = [threading.Thread(target=go, args=(k,)) for k in job["kinds"]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def worker(log=print):
    while True:
        jid = JOBS.get()
        job = get(jid)
        if not job or job["status"] != "queued":
            continue
        CANCEL.discard(jid)
        job.update(status="running", error="")
        _save(job)
        try:
            errors = _run(job, log)
        except Exception as ex:  # noqa: BLE001
            errors = [("failed", str(ex))]
        if jid in CANCEL:
            job.update(status="stopped", error="Stopped by you. Continue picks up where it left off.")
        elif any(s == "paused" for s, _ in errors):
            job.update(status="paused", error="Spending reached the approved amount. Continue to allow more.")
        elif errors:
            job.update(status="failed", error="; ".join(e for _, e in errors)[:500])
        elif any(p["left"] for p in job["progress"].values()):
            job.update(status="interrupted", error="Some answers didn't arrive in time. Continue collects them (no new charge).")
        else:
            job.update(status="done", finished=datetime.now().isoformat(timespec="seconds"))
        CANCEL.discard(jid)
        _save(job)


def recover():
    """After a restart: anything that was running or waiting goes back in the queue (paid tasks are collected, not re-bought)."""
    for j in jobs(limit=200):
        if j["status"] in ("running", "queued"):
            job = get(j["id"])
            job["status"] = "queued"
            _save(job)
            JOBS.put(job["id"])
