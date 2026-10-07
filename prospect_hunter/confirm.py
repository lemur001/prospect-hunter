"""Free check before a "confirmed not in the trade" drop: the homepage crawl can miss a trade page that's only in the
sitemap or the menu (Painters Etcetera lists /deck-refinishing-services/ only in its sitemap). For each drop candidate:
fetch the homepage again (visible text and menu links, matched with the trade profile as it is now) and the usual
sitemaps (sitemap.xml, sitemap_index.xml and the sitemaps it lists, page-sitemap.xml, wp-sitemap.xml), and look for the
trade word in page addresses. Any hit means the business stays. Results are cached in <run>/confirm.jsonl.

Visible text only: <script>, <style>, <svg> and every tag (with its class names) are removed first, so a CSS class like
"deck-before" can never count as a mention.
"""
import html
import json
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

from . import niche as niche_mod
from .util import jsonl_by

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
SCRIPTS = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.I | re.S)
TAGS = re.compile(r"<[^>]+>")
LINK = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
SITEMAPS = ("/sitemap.xml", "/sitemap_index.xml", "/page-sitemap.xml", "/wp-sitemap.xml")
MAX_CHILD_SITEMAPS = 6
MAX_BYTES = 3_000_000


def _get(url, timeout=20):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.geturl(), r.read(MAX_BYTES).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Exception:  # noqa: BLE001 - a failed fetch just means no evidence from that URL
        return None, ""


def url_words(u):
    return re.sub(r"[-_/.?=&]+", " ", urlparse(u).path).strip()


def page_evidence(page, base, prof):
    """(mentions in the visible text, menu links whose address or text names the trade)."""
    visible = re.sub(r"\s+", " ", html.unescape(TAGS.sub(" ", SCRIPTS.sub(" ", page))))
    links = []
    for href, label in LINK.findall(page):
        lab = html.unescape(TAGS.sub(" ", label))
        if niche_mod.term_hits(prof, url_words(href)) or niche_mod.term_hits(prof, lab):
            links.append(urljoin(base, href))
            if len(links) >= 5:
                break
    return niche_mod.term_hits(prof, visible), links


def sitemap_hits(xml, prof):
    return [loc for loc in LOC.findall(xml) if not loc.lower().endswith(".xml") and niche_mod.term_hits(prof, url_words(loc))]


def check(website, prof):
    """{'website', 'homepage_mentions', 'menu_hits', 'sitemap_hits', 'fetched'}: evidence the business offers the trade."""
    out = {"website": website, "homepage_mentions": 0, "menu_hits": [], "sitemap_hits": [], "fetched": False}
    final, page = _get(website)
    if page:
        out["fetched"] = True
        out["homepage_mentions"], out["menu_hits"] = page_evidence(page, final or website, prof)
    p = urlparse(final or website)
    root = f"{p.scheme or 'https'}://{p.netloc}"
    seen, queue = set(), [root + s for s in SITEMAPS]
    while queue and len(seen) < len(SITEMAPS) + MAX_CHILD_SITEMAPS:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        _, xml = _get(sm, timeout=15)
        if "<loc>" not in xml.lower():
            continue
        out["fetched"] = True
        for loc in LOC.findall(xml):
            if loc.lower().endswith(".xml"):
                if len(seen) + len(queue) < len(SITEMAPS) + MAX_CHILD_SITEMAPS:
                    queue.append(loc)
            elif niche_mod.term_hits(prof, url_words(loc)):
                out["sitemap_hits"].append(loc)
                if len(out["sitemap_hits"]) >= 5:
                    return out
    return out


def run(rows, prof, run_dir, log=print, workers=16):
    """Checks each row's website once (cached); returns {website: result}."""
    path = os.path.join(run_dir, "confirm.jsonl")
    sig = prof["term_regex"] + "|" + (prof.get("exclude_before_regex") or "") + "|" + (prof.get("exclude_after_regex") or "")
    done = {w: x for w, x in jsonl_by(path).items() if x.get("sig") == sig}  # re-check if the trade profile changed
    todo = sorted({r["website"] for r in rows if r.get("website")} - set(done))
    if todo:
        log(f"  confirm: re-checking {len(todo):,} websites (homepage, menu and sitemaps) before dropping")
        with open(path, "a") as f, ThreadPoolExecutor(workers) as ex:
            for res in ex.map(lambda w: check(w, prof), todo):
                f.write(json.dumps({**res, "sig": sig}) + "\n")
        done = {w: x for w, x in jsonl_by(path).items() if x.get("sig") == sig}
    return done


def offers_trade(res):
    return bool(res and (res["homepage_mentions"] or res["menu_hits"] or res["sitemap_hits"]))
