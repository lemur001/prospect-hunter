"""Stage 3 (free): fetch each prospect website ONCE and record everything later stages need.

From the homepage: emails, trade content (mentions, a trade page link, trade word in <title>/<h1>), growth
signals (Google Ads / Analytics / Tag Manager / Meta pixel, social links, site builder, footer year, viewport,
speed, HTTPS), agency evidence (footer credits, credit links, comments, meta tags, marketing platforms) and
network fingerprints (tracking/verification IDs, phones on the page, a text sketch). Up to two contact/about
pages are fetched for more emails. Bot walls (Cloudflare challenge) are recorded on 403/429/503.

Run as a script (needs httpx):  uv run --with httpx python -m prospect_hunter.crawl <run_dir>
Results append to <run_dir>/crawl.jsonl, one line per website, so a stopped run resumes where it left off.
"""
import asyncio
import html
import json
import os
import re
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

from . import niche as niche_mod
from .util import config, jsonl_by, load

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
MAX_BYTES = 3_000_000
SKETCH_K = 128

# ---------- shared parsing ----------
SCRIPTS = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.I | re.S)
TAGS = re.compile(r"<[^>]+>")
LINK = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)


def clean_url(u):
    p = urlparse(u if "://" in u else "http://" + u)
    return urlunparse((p.scheme or "http", p.netloc, p.path or "/", "", "", ""))


def site_host(u):
    h = urlparse(u).netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


def reg_domain(u):
    h = site_host(u)
    parts = h.split(".")
    return ".".join(parts[-3:]) if len(parts) >= 3 and parts[-2] in ("co", "com") and len(parts[-1]) == 2 \
        else ".".join(parts[-2:])


# ---------- emails ----------
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
OBFUSCATED = re.compile(r"([A-Za-z0-9._%+-]+)\s*[\[\(\{]\s*at\s*[\]\)\}]\s*([A-Za-z0-9-]+(?:\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*[A-Za-z0-9-]+)+)", re.I)
CFEMAIL = re.compile(r'data-cfemail="([0-9a-fA-F]+)"')
CONTACTISH = re.compile(r"contact|about|reach|get-in-touch|estimate|quote", re.I)
JUNK_DOMAINS = ("example.", "domain.com", "yourdomain", "email.com", "sentry", "wixpress", "wix.com", "godaddy",
                "squarespace", "wordpress", "schema.org", "mysite.com", "yoursite", "company.com", "website.com",
                "sentry.io", "cloudflare", "googleusercontent", "gravatar", "latofonts", "jquery", "bootstrap")
JUNK_LOCAL = ("your", "name@", "email@", "user@", "example", "noreply", "no-reply", "donotreply", "@sentry")
JUNK_TLDS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".ico", ".mp4", ".pdf")


def decode_cf(hexstr):
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))
    except ValueError:
        return ""


LONG_RUN = re.compile(r"[A-Za-z0-9._%+-]{200,}")  # base64 blobs etc.: no email is this long, and they make the email patterns crawl


def emails_in(page):
    text = LONG_RUN.sub(" ", html.unescape(page))
    found = set(EMAIL.findall(text)) | {decode_cf(h) for h in CFEMAIL.findall(page)}
    for local, dom in OBFUSCATED.findall(text):
        found.add(f"{local}@{re.sub(r'\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*', '.', dom, flags=re.I)}")
    out = set()
    for e in found:
        e = e.strip(".").lower()
        if not EMAIL.fullmatch(e) or e.endswith(JUNK_TLDS):
            continue
        if any(j in e.split("@")[1] for j in JUNK_DOMAINS) or any(j in e for j in JUNK_LOCAL):
            continue
        out.add(e)
    return out


# ---------- growth signals ----------
COPYRIGHT = re.compile(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d{2}|19\d{2})", re.I)
BUILDERS = [("Wix", r"wix\.com|wixstatic"), ("Squarespace", r"squarespace"), ("GoDaddy", r"godaddy|img1\.wsimg|websites\.godaddy"),
            ("Duda", r"irp\.cdn-website|dudamobile|duda\.co"), ("Weebly", r"weebly"), ("Webflow", r"webflow"),
            ("Shopify", r"cdn\.shopify"), ("HubSpot", r"hs-scripts|hubspot"), ("WordPress", r"wp-content|wp-includes"),
            ("Google Sites", r"sites\.google\.com"), ("Hibu", r"hibu"), ("Thryv", r"thryv"), ("Yodle/Web.com", r"yodle|web\.com")]

# ---------- agency evidence ----------
CREDIT_WORDS = r"(?:web\s*site|site|web\s*design(?:ed)?|designed|developed|built|created|crafted|powered|marketing|seo|managed|hosted|made)"
CREDIT = re.compile(CREDIT_WORDS + r"(?:\s+(?:and|&)\s+\w+)?\s+(?:by|with)\s*:?\s*([^<>|\n\r•·©]{2,60})", re.I)
COMMENT = re.compile(r"<!--(.*?)-->", re.S)
META = re.compile(r'<meta[^>]+name=["\'](generator|author|designer|web_author|copyright)["\'][^>]+content=["\']([^"\']{2,120})', re.I)
SKIP_LINK_DOMAINS = ("facebook.", "instagram.", "twitter.", "x.com", "linkedin.", "youtube.", "pinterest.", "google.",
                     "yelp.", "bbb.org", "houzz.", "angi.", "homeadvisor.", "nextdoor.", "tiktok.", "apple.com",
                     "wordpress.org", "w3.org", "schema.org", "gstatic", "googleapis", "cloudflare", "jquery",
                     "bootstrapcdn", "fontawesome", "adobe.", "mailto:", "tel:", "g.page", "wa.me",
                     "goo.gl", "maps.app", "bit.ly", "leadconnectorhq")
PLATFORMS = [
    ("Scorpion", r"scorpion\.co|scorpioncms|scorpion\s+internet"), ("Hibu", r"hibu"), ("Thryv", r"thryv"),
    ("Yodle / Web.com", r"yodle|web\.com/|netsol|networksolutions"), ("UENI", r"ueni"), ("Jobber", r"jobbersites|getjobber"),
    ("Housecall Pro", r"housecallpro"), ("ServiceTitan", r"servicetitan"), ("Duda", r"irp\.cdn-website|dudamobile"),
    ("Blue Corona", r"bluecorona"), ("Hook Agency", r"hookagency"), ("Footbridge Media", r"footbridgemedia"),
    ("Contractor Commerce", r"contractorcommerce"), ("Roofing/Contractor Webs (ProDBX)", r"prodbx"),
    ("Boostability", r"boostability"), ("ReachLocal / LocaliQ", r"reachlocal|localiq|rlets\.com"),
    ("Townsquare Interactive", r"townsquareinteractive|tsi-"), ("Birdeye", r"birdeye"), ("Podium", r"podium\.com|podium-"),
    ("Broadly", r"broadly\.com"), ("NiceJob", r"nicejob"), ("GoDaddy", r"img1\.wsimg|godaddy"), ("Wix", r"wixstatic|wix\.com"),
    ("Squarespace", r"squarespace"), ("Weebly", r"weebly"), ("Webflow", r"webflow"), ("brand.page", r"brand\.page"),
    ("Homebuilder Digital / BuilderTrend", r"buildertrend"), ("CallRail", r"callrail"),
    ("Angi badge/link (lead-gen member)", r"angi\.com|homeadvisor\.com"), ("Thumbtack badge/link", r"thumbtack\.com"),
    ("GoHighLevel", r"leadconnectorhq|msgsndr|highlevel"),
]

# ---------- network fingerprints ----------
ID_PATTERNS = {
    "ga4": r"\bG-[A-Z0-9]{8,12}\b", "ua": r"\bUA-\d{4,10}-\d{1,3}\b", "gtm": r"\bGTM-[A-Z0-9]{5,8}\b",
    "google_ads": r"\bAW-\d{8,12}\b", "meta_pixel": r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{12,17})['\"]",
    "callrail": r"cdn\.callrail\.com/companies/(\d+)", "clarity": r"clarity\.ms/tag/([a-z0-9]{8,12})",
    "hotjar": r"hjid\s*:\s*(\d{5,9})", "hubspot": r"js\.hs-scripts\.com/(\d{5,10})", "tawk": r"embed\.tawk\.to/([a-f0-9]{24})",
    "google_verify": r"name=[\"']google-site-verification[\"']\s+content=[\"']([\w-]{20,})",
    "bing_verify": r"name=[\"']msvalidate\.01[\"']\s+content=[\"']([A-F0-9]{20,})",
}
TEL = re.compile(r"(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?([2-9]\d{2})[\s.-]?(\d{4})\b")
WORD = re.compile(r"[a-z]+")
STOP_EXTRA = {"llc", "inc", "co", "company"}


def url_words(u):
    """'/services/deck-cleaning/' -> 'services deck cleaning', so URL words get the same false-context check as text."""
    return re.sub(r"[-_/.?=&]+", " ", urlparse(u).path if "://" in u else u.split("?")[0]).strip()


def analyze(content, encoding, page_url, prof, name, city):
    """Everything from one homepage. Runs in a worker process."""
    raw = content[:MAX_BYTES].decode(encoding or "utf-8", errors="replace")
    low = raw.lower()
    visible = re.sub(r"\s+", " ", html.unescape(TAGS.sub(" ", SCRIPTS.sub(" ", raw))))
    host = site_host(page_url)
    word = re.compile(prof["term_regex"], re.I)

    # emails + contact links
    emails = emails_in(raw)
    contact_links, trade_page = [], ""
    for href, label in LINK.findall(raw):
        if href.lower().startswith("mailto:"):
            emails |= emails_in(href[7:].split("?")[0].strip())
            continue
        try:
            u = urljoin(page_url, href)
        except ValueError:  # malformed href, e.g. a bracketed host
            continue
        if site_host(u) != host:
            continue
        lab = TAGS.sub(" ", label)
        if CONTACTISH.search(href + " " + lab[:200]) and u not in contact_links and u != page_url:
            contact_links.append(u)
        if not trade_page and (niche_mod.term_hits(prof, url_words(href)) or niche_mod.term_hits(prof, lab)):
            trade_page = u
    title = html.unescape(TAGS.sub(" ", TITLE.search(raw).group(1))).strip() if TITLE.search(raw) else ""
    h1m = H1.search(raw)
    h1 = html.unescape(TAGS.sub(" ", h1m.group(1))).strip() if h1m else ""
    years = [int(y) for y in COPYRIGHT.findall(raw) if 1990 <= int(y) <= 2030]

    # agency evidence (footer)
    fstart = low.rfind("<footer")
    footer = raw[fstart:] if fstart >= 0 else raw[-20000:]
    credits, credit_links = [], []
    ftext = html.unescape(TAGS.sub(" ", SCRIPTS.sub(" ", footer)))
    for m in CREDIT.finditer(ftext):
        c = re.sub(r"\s+", " ", m.group(1)).strip(" .,:-")
        if c and not re.match(r"^(the|our|us|you|your|a|an)\b", c, re.I):
            credits.append(m.group(0)[:90].strip())
    for href, label in LINK.findall(footer):
        try:
            u = urljoin(page_url, href)
        except ValueError:
            continue
        d = reg_domain(u)
        if not d or site_host(u) == host or any(s in u.lower() for s in SKIP_LINK_DOMAINS):
            continue
        at = footer.find(href)
        near = html.unescape(TAGS.sub(" ", footer[max(0, at - 300):at + 300]))
        credit_links.append({"domain": d, "text": re.sub(r"\s+", " ", TAGS.sub(" ", label)).strip()[:60],
                             "credited": bool(re.search(CREDIT_WORDS + r"\s+(?:by|with)", near, re.I))})

    # network fingerprints
    ids = {}
    for k, pat in ID_PATTERNS.items():
        found = sorted(set(m if isinstance(m, str) else m[0]
                           for m in re.findall(pat, raw, re.I if k in ("callrail", "clarity", "google_verify") else 0)))
        if found:
            ids[k] = found[:10]
    lowtext = visible.lower()
    drop = set(WORD.findall((name or "").lower())) | set(WORD.findall((city or "").lower())) | STOP_EXTRA
    words = [w for w in WORD.findall(lowtext) if w not in drop]
    shingles = {" ".join(words[i:i + 5]) for i in range(max(0, len(words) - 4))}

    return {
        "emails": sorted(emails), "contact_links": contact_links[:2],
        "trade_mentions": niche_mod.term_hits(prof, visible), "trade_page": trade_page,
        "trade_mentions_raw": len(re.findall(prof["term_regex"], visible, re.I)),
        "trade_in_title": bool(niche_mod.term_hits(prof, title)), "trade_in_h1": bool(niche_mod.term_hits(prof, h1)),
        "title": title[:150],
        "google_ads_tag": bool(re.search(r"\bAW-\d{6,}", raw)),
        "google_analytics": bool(re.search(r"\bG-[A-Z0-9]{6,}|\bUA-\d{4,}-\d+|google-analytics\.com|gtag\(", raw)),
        "google_tag_manager": "googletagmanager.com/gtm.js" in low or bool(re.search(r"\bGTM-[A-Z0-9]{4,}", raw)),
        "meta_pixel": "connect.facebook.net" in low and "fbq(" in low,
        "facebook_link": bool(re.search(r'href=["\'][^"\']*facebook\.com/(?!sharer|share|dialog|tr\b|plugins)', raw, re.I)),
        "instagram_link": bool(re.search(r'href=["\'][^"\']*instagram\.com/', raw, re.I)),
        "builder": next((n for n, pat in BUILDERS if re.search(pat, low)), ""),
        "copyright_year": max(years) if years else "",
        "mobile_viewport": bool(re.search(r'<meta[^>]+name=["\']viewport', raw, re.I)),
        "credits": credits[:5], "credit_links": credit_links[:12],
        "comments": [re.sub(r"\s+", " ", c).strip()[:120] for c in COMMENT.findall(raw)
                     if re.search(r"(designed|developed|built|website|site)\s+by|agency|seo by|marketing by", c, re.I)][:5],
        "metas": [f"{k.lower()}: {v}" for k, v in META.findall(raw)][:6],
        "platforms": [n for n, pat in PLATFORMS if re.search(pat, low)],
        "ids": ids,
        "site_phones": sorted({"".join(m) for m in TEL.findall(visible)})[:20],
        "sketch": sorted(zlib.crc32(s.encode()) for s in shingles)[:SKETCH_K], "words": len(words),
    }


def page_emails(content, encoding):
    return sorted(emails_in(content[:MAX_BYTES].decode(encoding or "utf-8", errors="replace")))


async def fetch(client, url):
    try:
        r = await client.get(url)
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
            return None, str(r.status_code), r
        return r, None, r
    except Exception as ex:  # timeouts, TLS, DNS
        return None, type(ex).__name__, None


async def crawl_site(client, pool, website, prof, name, city):
    loop = asyncio.get_running_loop()
    start = clean_url(website)
    t0 = time.monotonic()
    r, err, resp = await fetch(client, start)
    if r is None and start.startswith("https://"):
        t0 = time.monotonic()
        r, err, resp = await fetch(client, "http://" + start[8:])
    root = urlunparse((urlparse(start).scheme, urlparse(start).netloc, "/", "", "", ""))
    retried_root = False
    if r is None and root != start and err not in ("403", "429", "503"):
        # Google profiles often link a deep page or a tracking URL that's broken while the homepage works
        t0 = time.monotonic()
        r, err2, resp2 = await fetch(client, root)
        retried_root = True
        if r is None:
            err, resp = err2 or err, resp2 if resp2 is not None else resp
    secs = round(time.monotonic() - t0, 2)
    if r is None:
        out = {"website": website, "error": err, "homepage_seconds": secs, "retried_root": retried_root}
        if resp is not None and err in ("403", "429", "503"):
            body = resp.text[:20000] if resp.content else ""
            out["server"] = resp.headers.get("server", "")
            out["cf_challenge"] = resp.headers.get("cf-mitigated") == "challenge" or "challenge-platform" in body \
                or "Just a moment" in body[:5000]
        return out
    home = str(r.url)
    a = await loop.run_in_executor(pool, analyze, r.content, r.encoding, home, prof, name, city)
    emails = {e: home for e in a.pop("emails")}
    for u in a.pop("contact_links"):
        pr, _, _ = await fetch(client, u)
        if pr is not None:
            for e in await loop.run_in_executor(pool, page_emails, pr.content, pr.encoding):
                emails.setdefault(e, str(pr.url))
    return {"website": website, "error": None, "final_url": home, "homepage_seconds": secs, "retried_root": retried_root,
            "homepage_status": r.status_code, "homepage_kb": round(len(r.content) / 1024),
            "https": home.startswith("https://"), "emails": emails, **a}


RETRY_ERRORS = {"ReadTimeout", "ConnectTimeout", "PoolTimeout", "WriteTimeout", "TimeoutError", "ConnectError",
                "RemoteProtocolError", "ReadError", "500", "502", "503", "504", "429"}


async def crawl_pass(sites, meta, prof, out_path, conc, timeout_s, log, label, extra=None):
    pool = ProcessPoolExecutor(max_workers=int(config().get("crawl", {}).get("parse_workers", 4)))
    sem = asyncio.Semaphore(conc)
    n = 0
    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, verify=False,
                                 timeout=httpx.Timeout(float(timeout_s), connect=min(15.0, float(timeout_s))),
                                 limits=httpx.Limits(max_connections=conc * 2)) as client:
        out = open(out_path, "a")

        async def one(site):
            nonlocal n
            async with sem:
                try:
                    res = await asyncio.wait_for(crawl_site(client, pool, site, prof, *meta[site]), timeout_s * 4)
                except Exception as ex:
                    res = {"website": site, "error": type(ex).__name__}
            res.update(extra or {})
            out.write(json.dumps(res) + "\n")
            out.flush()
            n += 1
            if n % 250 == 0:
                log(f"  {label}: {n:,}/{len(sites):,}")

        await asyncio.gather(*(one(s) for s in sites))
        out.close()
    # a parse that was timed out above may still be running in a worker; don't wait for it
    procs = list((getattr(pool, "_processes", None) or {}).values())
    pool.shutdown(wait=False, cancel_futures=True)
    for p in procs:
        if p.is_alive():
            p.terminate()


async def main(run_dir, log=print):
    prof = load(os.path.join(run_dir, "niche.json"))
    rows = load(os.path.join(run_dir, "rows.json"), [])
    meta = {}
    for r in rows:
        if r["website"]:
            meta.setdefault(r["website"], (r["name"], r["city"]))
    out_path = os.path.join(run_dir, "crawl.jsonl")
    done = jsonl_by(out_path)
    todo = [s for s in sorted(meta) if s not in done]
    cfg = config().get("crawl", {})
    conc = int(cfg.get("concurrency", 50))
    timeout_s = float(cfg.get("timeout_s", 30))
    log(f"  crawl: {len(meta):,} websites, {len(done):,} cached, {len(todo):,} to fetch")
    if todo:
        await crawl_pass(todo, meta, prof, out_path, conc, timeout_s, log, "crawl")
    # Second pass for slow or flaky hosts: fewer at once, longer timeout. Once per site.
    done = jsonl_by(out_path)
    retry = [s for s in sorted(meta) if s in done and done[s].get("error") in RETRY_ERRORS and not done[s].get("slow_retry")]
    if retry:
        log(f"  crawl: retrying {len(retry):,} slow or flaky sites with a longer timeout")
        await crawl_pass(retry, meta, prof, out_path, max(5, conc // 5), float(cfg.get("retry_timeout_s", 60)), log,
                         "retry", {"slow_retry": True})
    log("  crawl: finished")


if __name__ == "__main__":
    import resource
    import warnings
    warnings.filterwarnings("ignore")
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(8192, hard), hard))
    asyncio.run(main(sys.argv[1]))
