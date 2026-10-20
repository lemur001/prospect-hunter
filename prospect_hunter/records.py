"""Business records: what we know and have done about a business across every search. Keyed by Google place ID.

A record holds the outreach status (Not contacted ... Do not contact), how and when it was last contacted, a dated
history of status changes and notes, and the results of paid checks run on it (last profile post, Google ads, email
check). Searches are only views: every search that finds the business, and the All businesses view, show the same record.

Stored in records/businesses.json (git-ignored), written atomically under one lock.
"""
import json
import os
import threading
from datetime import date, datetime

from .util import ROOT, load

DIR = os.path.join(ROOT, "records")
STATUSES = ["Not contacted", "Contacted", "Replied", "Meeting", "Won", "Not interested", "Do not contact"]
METHODS = ["Email", "Phone", "Contact form", "In person", "LinkedIn", "Other"]
CONTACTED = {"Contacted", "Replied", "Meeting", "Won", "Not interested"}  # statuses that mean we reached out
NOTE_MAX = 4000
MERGE_S = 600
LOCK = threading.RLock()


def _path(name):
    return os.path.join(DIR, name)


def _read(name):
    return load(_path(name), {})


def _write(name, obj):
    os.makedirs(DIR, exist_ok=True)
    tmp = _path(name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, _path(name))


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _check_date(d):
    if not d:
        return ""
    try:
        return date.fromisoformat(d).isoformat()
    except ValueError:
        raise ValueError("date must be YYYY-MM-DD")


def tracking():
    """Every business with a record, compact, for the viewer: {place_id: {...}}."""
    with LOCK:
        recs = _read("businesses.json")
    return {"records": {pid: {"status": r.get("status") or "Not contacted", "method": r.get("method") or "",
                              "date": r.get("date") or "", "history": r.get("history") or [],
                              "checks": r.get("checks") or {}} for pid, r in recs.items()},
            "statuses": STATUSES, "methods": METHODS}


def checks_for(pids):
    with LOCK:
        recs = _read("businesses.json")
    return {p: (recs.get(p) or {}).get("checks") or {} for p in pids}


def save_checks(kind, results):
    """results: {place_id: {...}} for one kind of check ("posts", "ads", "email"); each stamped with when."""
    if not results:
        return
    with LOCK:
        recs = _read("businesses.json")
        for pid, res in results.items():
            r = recs.setdefault(pid, {"history": []})
            r.setdefault("checks", {})[kind] = {**res, "at": _now()}
        _write("businesses.json", recs)


def update(pid, body):
    """Change status / method / date and/or add a note. Status changes are written into the history too."""
    if not pid:
        raise ValueError("no business id")
    status, method = body.get("status"), body.get("method")
    if status is not None and status not in STATUSES:
        raise ValueError("unknown status")
    if method not in (None, "") and method not in METHODS:
        raise ValueError("unknown method")
    note = (body.get("note") or "").strip()[:NOTE_MAX]
    with LOCK:
        recs = _read("businesses.json")
        r = recs.setdefault(pid, {"history": []})
        r.setdefault("history", [])
        before = (r.get("status") or "Not contacted", r.get("method") or "", r.get("date") or "")
        if status is not None:
            r["status"] = status
        if method is not None:
            r["method"] = method
        if "date" in body:
            r["date"] = _check_date(body.get("date"))
        if r.get("status") in CONTACTED and not r.get("date"):
            r["date"] = date.today().isoformat()
        after = (r.get("status") or "Not contacted", r.get("method") or "", r.get("date") or "")
        if after != before:
            st, m, d = after
            text = st + (f" by {m.lower() if m != 'LinkedIn' else m}" if m and st in CONTACTED else "") + \
                (f" on {d}" if d and st in CONTACTED and d != date.today().isoformat() else "")
            h = r["history"]
            # status, method and date are picked one at a time: changes within a few minutes are one history line
            if h and h[-1]["kind"] == "status" and \
                    (datetime.now() - datetime.fromisoformat(h[-1]["at"])).total_seconds() < MERGE_S:
                h[-1].update(at=_now(), text=text)
            else:
                h.append({"at": _now(), "kind": "status", "text": text})
        if note:
            r["history"].append({"at": _now(), "kind": "note", "text": note})
        if body.get("name") and not r.get("name"):
            r["name"] = str(body["name"])[:200]
        r["updated"] = _now()
        _write("businesses.json", recs)
        return r
