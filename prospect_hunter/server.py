"""Prospect Hunter web app: new searches (campaigns), their progress, and the results viewer. One local process.

    python3 -m prospect_hunter.server

Binds to config.json -> server.bind / server.port (never 0.0.0.0). Basic Auth on every route: user from config,
password read once at startup from server.login_file (a "password: ..." line), never printed or logged.
Campaigns run one at a time in a background thread; the rest wait in a queue. Each campaign is a normal run
directory under runs/<id>/ plus campaign.json, so a restart loses nothing: an interrupted campaign can be resumed and
re-uses everything it already paid for.
"""
import base64
import hashlib
import hmac
import json
import os
import queue
import re
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import app_export, estimate, location, niche, run as run_mod
from .util import ROOT, config, dump, load, slug

WEB = os.path.join(ROOT, "web")
RUNS = os.path.join(ROOT, "runs")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}$")
FILES = {"businesses.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "all.csv": "text/csv; charset=utf-8"}
STATIC = {"index.html": "text/html; charset=utf-8", "app.js": "application/javascript; charset=utf-8",
          "viewer.js": "application/javascript; charset=utf-8", "style.css": "text/css; charset=utf-8"}
STAGES = 8


class Cancelled(Exception):
    pass


# ---------- campaigns ----------
LOCK = threading.Lock()
JOBS = queue.Queue()
STATE = {"running": None, "cancel": set()}


def cdir(cid):
    return os.path.join(RUNS, cid)


def cpath(cid):
    return os.path.join(cdir(cid), "campaign.json")


def get_campaign(cid):
    if not ID_RE.match(cid or ""):
        return None
    c = load(cpath(cid))
    if c:
        return c
    s = load(os.path.join(cdir(cid), "summary.json"))
    if s and s.get("status") == "done" and os.path.exists(os.path.join(cdir(cid), "all_rows.json")):
        return imported(cid, s)
    return None


def imported(cid, s):
    """A run made before the web app (from the command line): shown as a finished campaign."""
    prof = load(os.path.join(cdir(cid), "niche.json"), {})
    return {"id": cid, "title": f"{prof.get('label', s.get('niche'))} · {s.get('location_label') or (s.get('location') or {}).get('label')}",
            "trade": prof.get("label"), "trade_noun": prof.get("trade_noun"), "location_label": s.get("location_label") or (s.get("location") or {}).get("label"),
            "criteria": s.get("criteria"), "budget_usd": s.get("budget_usd"), "status": "done", "stage": "Done",
            "stage_n": STAGES, "created": s.get("generated"), "finished": s.get("generated"), "imported": True}


def save_campaign(c):
    with LOCK:
        dump(cpath(c["id"]), c)


def spent(cid):
    sp = load(os.path.join(cdir(cid), "spend.json"), {"entries": []})
    return round(sum(e["usd"] for e in sp["entries"]), 4)


def list_campaigns():
    out = []
    if os.path.isdir(RUNS):
        for cid in os.listdir(RUNS):
            c = get_campaign(cid)
            if c:
                s = load(os.path.join(cdir(cid), "summary.json"), {}) if c["status"] in ("done", "stopped_at_budget") else {}
                out.append({**c, "spent_usd": spent(cid), "pulled": s.get("pulled"), "with_agency": s.get("with_agency"),
                            "queued_position": queue_position(cid)})
    out.sort(key=lambda c: c.get("created") or "", reverse=True)
    return out


def queue_position(cid):
    with JOBS.mutex:
        q = list(JOBS.queue)
    return q.index(cid) + 1 if cid in q else None


def worker():
    while True:
        cid = JOBS.get()
        c = get_campaign(cid)
        if not c or c["status"] not in ("queued",):
            continue
        STATE["running"] = cid
        c.update(status="running", started=datetime.now().isoformat(timespec="seconds"), error="")
        save_campaign(c)
        logf = open(os.path.join(cdir(cid), "log.txt"), "a")

        def log(msg):
            line = str(msg)
            logf.write(f"{datetime.now():%H:%M:%S} {line}\n")
            logf.flush()
            m = re.match(r"^(\d)/8 (.+)", line)
            if m:
                c.update(stage_n=int(m.group(1)), stage=m.group(2).strip())
                save_campaign(c)
            if cid in STATE["cancel"]:
                raise Cancelled()

        try:
            params = {**c["params"], "run_name": cid}
            if c.pop("offline_once", False):
                params.update(offline=True, budget_usd=0)
            res = run_mod.run(params, log=log)
            c["status"] = res.get("status", "done")
            if c["status"] == "done":
                c.update(stage="Done", stage_n=STAGES)
            elif c["status"] == "stopped_at_budget":
                e = c.get("estimate") or {}
                c["status"] = "paused"
                c["error"] = (f"Paused: needs your OK. Spent ${spent(cid):.2f}; the estimate was ${e.get('low', 0):.2f}–"
                              f"${e.get('high', 0):.2f}. Continue allows up to ${c['params']['budget_usd'] + 0.5 * e.get('high', 0):.2f}.")
            c["result"] = {k: res.get(k) for k in ("pulled", "in_trade", "with_agency", "lead_gen",
                                                    "agencies_found", "spent_usd") if k in res}
        except Cancelled:
            c.update(status="stopped", error="Stopped by you. Resume re-uses everything already paid for.")
        except Exception as ex:  # noqa: BLE001 - shown to the person, with the log
            c.update(status="failed", error=f"{type(ex).__name__}: {ex}")
            logf.write(traceback.format_exc())
        finally:
            logf.close()
            STATE["cancel"].discard(cid)
            STATE["running"] = None
            c["finished"] = datetime.now().isoformat(timespec="seconds")
            c["spent_usd"] = spent(cid)
            save_campaign(c)
            try:
                os.remove(os.path.join(cdir(cid), "app.json"))
            except FileNotFoundError:
                pass


def recover():
    """At startup: a campaign that was running when the server stopped is marked interrupted; queued ones re-queue."""
    for c in list_campaigns():
        if c.get("imported"):
            continue
        if c["status"] == "running":
            c.update(status="interrupted", error="The app stopped while this was running. Resume re-uses everything already paid for.")
            save_campaign({k: v for k, v in c.items() if k not in ("spent_usd", "prospects", "pulled", "queued_position")})
        elif c["status"] == "queued":
            JOBS.put(c["id"])


# ---------- trades ----------
def categories():
    cats = load(os.path.join(ROOT, "cache", "categories.json"), [])
    return [{"id": c["category_name"], "name": niche.display_name(c["category_name"]), "n": c.get("business_count") or 0}
            for c in cats]


def saved_trades():
    out = []
    for f in sorted(os.listdir(niche.NICHES_DIR)):
        p = load(os.path.join(niche.NICHES_DIR, f))
        if p and p.get("confirmed"):
            out.append({"slug": p["slug"], "label": p["label"], "category_id": p.get("category_id"),
                        "keywords": p.get("keywords") or [p.get("trade_noun") or p.get("listing_text_like")],
                        "trade_noun": p.get("trade_noun"),
                        "related": p.get("related_category_ids") or []})
    return out


def trade_profile(t, save=False):
    """t = {"niche": slug} for a saved trade, or {"category_id", "roots", "related_ids"} for a new one."""
    if t.get("niche"):
        p = niche.get(t["niche"])
        if not p or not p.get("confirmed"):
            raise ValueError(f"no saved trade {t['niche']!r}")
        return p
    cid = t.get("category_id") or ""
    if cid not in {c["id"] for c in categories()}:
        raise ValueError("pick a Google category from the list")
    roots = [r for r in re.split(r"[,\n]+", t.get("roots") if isinstance(t.get("roots"), str) else ",".join(t.get("roots") or [])) if r.strip()]
    p = niche.from_category(cid, roots, [r for r in t.get("related_ids") or []])
    existing = niche.get(p["slug"])
    if existing and (existing.get("term_regex"), existing.get("related_category_ids")) != (p["term_regex"], p["related_category_ids"]):
        p["slug"] = f"{p['slug']}-{hashlib.sha1(json.dumps([p['term_regex'], p['related_category_ids']]).encode()).hexdigest()[:6]}"
    if save:
        niche.save(p)
    return p


def params_from(body):
    loc = body.get("location") or {}
    if loc.get("type") == "radius":
        if not (loc.get("place") or "").strip():
            raise ValueError("enter a city or address for the radius")
        loc = {"type": "radius", "place": loc["place"].strip(), "miles": float(loc.get("miles") or 0)}
        if not 0 < loc["miles"] <= 500:
            raise ValueError("radius must be between 1 and 500 miles")
    crit = {k: v for k, v in (body.get("criteria") or {}).items() if k in run_mod.CRITERIA_KEYS}
    crit.pop("service_area", None)   # a results filter, not a search setting
    crit["exclude_lead_gen"] = False   # lead gen is tagged, never left out at search time
    # paid facts are always bought and filtered in the results: review dates for everyone, state records for unclear
    # lead-gen listings
    crit.update(min_rating=None, max_days_since_last_review=None, registry_check="check")
    params = {"location": loc, "criteria": crit}
    if body.get("max_pages"):
        params["max_pages"] = int(body["max_pages"])
    return params


def do_estimate(body):
    prof = trade_profile(body.get("trade") or {})
    params = params_from(body)
    crit = run_mod.resolve_criteria(params)
    loc = location.resolve(params["location"])
    return {**estimate.estimate(prof, loc, crit), "location_label": loc["label"], "criteria": crit,
            "trade": prof["label"], "keywords": prof.get("keywords") or [prof.get("trade_noun")]}


def create_campaign(body):
    if not body.get("confirmed"):
        raise ValueError("confirm the estimate and budget first")
    seed = body.get("rerun_from")
    if seed:
        return rerun(seed, body)
    prof = trade_profile(body.get("trade") or {}, save=True)
    params = params_from(body)
    crit = run_mod.resolve_criteria(params)
    loc = location.resolve(params["location"])
    # The estimate is recomputed here, not taken from the browser. Spending pauses at 50% over its high end.
    est = estimate.estimate(prof, loc, crit)
    budget = est["pause_at"]
    cid = slug(f"{prof['slug']}-{loc['label']}-{datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(cdir(cid), exist_ok=True)
    c = {"id": cid, "title": f"{prof['label']} · {loc['label']}", "trade": prof["label"], "trade_noun": prof.get("trade_noun"),
         "location_label": loc["label"], "criteria": crit, "budget_usd": budget,
         "estimate": {k: est[k] for k in ("usd", "low", "high", "rows", "pause_at")},
         "params": {**params, "niche": prof["slug"], "budget_usd": budget}, "status": "queued", "stage": "Waiting to start",
         "stage_n": 0, "created": datetime.now().isoformat(timespec="seconds")}
    save_campaign(c)
    JOBS.put(cid)
    return c


def rerun(seed, body=None):
    """Re-run a finished campaign in place on the data it already paid for: offline, so no paid calls at all.
    Picks up engine improvements and changed settings; replaces the old results."""
    c = get_campaign(seed)
    if not c or c["status"] != "done":
        raise ValueError("re-run needs a finished campaign")
    if c.get("imported"):  # a command-line run: give it campaign.json so it can be queued
        sp = load(os.path.join(cdir(seed), "params.json"), {})
        c = {k: v for k, v in c.items() if k != "imported"}
        c["params"] = {k: sp[k] for k in ("niche", "location", "preset", "criteria", "max_pages") if k in sp}
        c["params"]["budget_usd"] = 0
    c.update(status="queued", stage="Waiting to start", stage_n=0, error="", offline_once=True)
    save_campaign(c)
    JOBS.put(seed)
    return c


def resume(cid):
    """Continue a stopped, failed, interrupted or paused search. Nothing already paid for is paid again. For a paused
    one, this click is the OK to spend up to another half of the high estimate."""
    c = get_campaign(cid)
    if not c or c.get("imported") or c["status"] not in ("stopped", "failed", "interrupted", "stopped_at_budget", "paused"):
        raise ValueError("only a stopped, failed, interrupted or paused search can be continued")
    if c["status"] in ("paused", "stopped_at_budget"):
        high = float((c.get("estimate") or {}).get("high") or c["params"].get("budget_usd") or 0)
        c["params"]["budget_usd"] = round(float(c["params"].get("budget_usd") or 0) + max(0.10, 0.5 * high), 2)
        c["budget_usd"] = c["params"]["budget_usd"]
    c.update(status="queued", stage="Waiting to start", error="")
    save_campaign(c)
    JOBS.put(cid)
    return c


def stop(cid):
    c = get_campaign(cid)
    if not c:
        raise ValueError("no such campaign")
    if c["status"] == "queued":
        c.update(status="stopped", error="Removed from the queue.")
        save_campaign(c)
    elif c["status"] == "running":
        STATE["cancel"].add(cid)
    elif c["status"] in ("paused", "stopped_at_budget"):
        c.update(status="stopped", error="Stopped by you. Continue picks up where it left off; nothing paid for is paid again.")
        save_campaign(c)
    return c


def campaign_data(cid):
    """The viewer's data: every row of the run, compact. Cached in runs/<id>/app.json."""
    d = cdir(cid)
    src = os.path.join(d, "all_rows.json")
    out = os.path.join(d, "app.json")
    if not os.path.exists(src):
        return None
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        rows = [app_export.row(r) for r in load(src)]
        s = load(os.path.join(d, "summary.json"), {})
        prof = load(os.path.join(d, "niche.json"), {})
        cols = list(rows[0].keys()) if rows else []
        meta = {"run": cid, "trade": prof.get("label"), "trade_noun": prof.get("trade_noun"),
                "primary_category": prof.get("primary_category"),
                "location": s.get("location_label") or (s.get("location") or {}).get("label"),
                "criteria": s.get("criteria"), "generated": s.get("generated"), "spent_usd": s.get("spent_usd"),
                "pulled": len(rows), "downloads": [f for f in FILES if os.path.exists(os.path.join(d, f))]}
        with open(out, "w") as f:
            json.dump({"meta": meta, "cols": cols, "rows": [[r[c] for c in cols] for r in rows]}, f,
                      separators=(",", ":"), ensure_ascii=False)
    return out


# ---------- HTTP ----------
def read_password(path):
    for line in open(os.path.expanduser(path)):
        if line.startswith("password:"):
            return line.split(":", 1)[1].strip()
    raise SystemExit(f"no 'password:' line in {path}")


class App(BaseHTTPRequestHandler):
    server_version = "ProspectHunter"
    user = password = ""

    def log_message(self, fmt, *args):  # never log headers; the path is enough
        pass

    def authed(self):
        h = self.headers.get("Authorization") or ""
        if not h.startswith("Basic "):
            return False
        try:
            u, _, p = base64.b64decode(h[6:]).decode("utf-8", "replace").partition(":")
        except ValueError:
            return False
        ok_u = hmac.compare_digest(u.encode(), self.user.encode())
        ok_p = hmac.compare_digest(p.encode(), self.password.encode())
        return ok_u and ok_p

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_file(self, path, ctype, extra=None):
        with open(path, "rb") as f:
            self.send(200, f.read(), ctype, extra)

    def deny(self):
        self.send(401, b"Password required.", "text/plain; charset=utf-8",
                  {"WWW-Authenticate": 'Basic realm="Prospect Hunter", charset="UTF-8"'})

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            raise ValueError("request too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.authed():
            return self.deny()
        path = unquote(urlparse(self.path).path)
        try:
            if path in ("/", "/index.html"):
                return self.send_file(os.path.join(WEB, "index.html"), STATIC["index.html"])
            if path.lstrip("/") in STATIC:
                return self.send_file(os.path.join(WEB, path.lstrip("/")), STATIC[path.lstrip("/")])
            if path == "/api/state":
                return self.send(200, {"campaigns": list_campaigns(), "running": STATE["running"]})
            if path == "/api/categories":
                return self.send(200, categories())
            if path == "/api/trades":
                return self.send(200, saved_trades())
            if path == "/api/presets":
                return self.send(200, {k: v for k, v in load(os.path.join(ROOT, "presets", "criteria.json"), {}).items()
                                       if not k.startswith("_")})
            m = re.match(r"^/api/campaigns/([a-z0-9-]+)(?:/(data|log|files/([a-z.]+)))?$", path)
            if m:
                cid, what, fname = m.groups()
                c = get_campaign(cid)
                if not c:
                    return self.send(404, {"error": "no such campaign"})
                if not what:
                    return self.send(200, {**c, "spent_usd": spent(cid)})
                if what == "log":
                    p = os.path.join(cdir(cid), "log.txt")
                    tail = open(p).read()[-6000:] if os.path.exists(p) else ""
                    return self.send(200, tail.encode(), "text/plain; charset=utf-8")
                if what == "data":
                    p = campaign_data(cid)
                    return self.send_file(p, "application/json; charset=utf-8") if p else self.send(404, {"error": "no results yet"})
                if fname in FILES and os.path.exists(os.path.join(cdir(cid), fname)):
                    return self.send_file(os.path.join(cdir(cid), fname), FILES[fname],
                                          {"Content-Disposition": f'attachment; filename="{cid}-{fname}"'})
            return self.send(404, {"error": "not found"})
        except Exception as ex:  # noqa: BLE001
            return self.send(500, {"error": f"{type(ex).__name__}: {ex}"})

    def do_POST(self):
        if not self.authed():
            return self.deny()
        path = urlparse(self.path).path
        try:
            b = self.body()
            if path == "/api/trade/suggest":
                cid = b.get("category_id") or ""
                if cid not in {c["id"] for c in categories()}:
                    return self.send(400, {"error": "pick a Google category from the list"})
                roots = niche.suggest_roots(cid)
                saved = [t for t in saved_trades() if t["category_id"] == cid]
                return self.send(200, {"roots": roots, "related": niche.suggest_related(cid, roots), "saved": saved,
                                       "name": niche.display_name(cid)})
            if path == "/api/trade/related":
                roots = [r.strip().lower() for r in re.split(r"[,\n]+", b.get("roots") or "") if r.strip()]
                return self.send(200, {"related": niche.suggest_related(b.get("category_id") or "", roots)})
            if path == "/api/estimate":
                return self.send(200, do_estimate(b))
            if path == "/api/campaigns":
                return self.send(200, create_campaign(b))
            m = re.match(r"^/api/campaigns/([a-z0-9-]+)/(stop|resume|rerun)$", path)
            if m:
                return self.send(200, {"stop": stop, "resume": resume, "rerun": rerun}[m.group(2)](m.group(1)))
            return self.send(404, {"error": "not found"})
        except ValueError as ex:
            return self.send(400, {"error": str(ex)})
        except Exception as ex:  # noqa: BLE001
            return self.send(500, {"error": f"{type(ex).__name__}: {ex}"})


def main():
    cfg = config().get("server", {})
    bind, port = cfg.get("bind", "127.0.0.1"), int(cfg.get("port", 8787))
    if bind in ("0.0.0.0", "::", ""):
        raise SystemExit("refusing to bind to every interface; set server.bind to 127.0.0.1 or a LAN address")
    App.user = cfg.get("user", "ryan")
    App.password = read_password(cfg.get("login_file", "~/.config/prospect-hunter/app-login"))
    if not App.password:
        raise SystemExit("empty password")
    recover()
    threading.Thread(target=worker, daemon=True).start()
    ThreadingHTTPServer.request_queue_size = 64
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer((bind, port), App)
    print(f"Prospect Hunter on http://{bind}:{port}/ (Basic Auth user {App.user})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
