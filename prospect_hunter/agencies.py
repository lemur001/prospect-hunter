"""Stage 6 (free): who builds or markets each prospect's website.

Links websites that credit the same agency in the footer (credited domain or credit name), share a
tracking/verification ID, or run on the same marketing platform. Site builders are not agencies.
Returns {website: {agency, agency_domain, agency_group_size, agency_identified_by}} and a group list.
"""
import re
from collections import Counter, defaultdict

from .util import host

MARKETING_PLATFORMS = {"Scorpion", "Hibu", "Thryv", "Yodle / Web.com", "UENI", "Blue Corona", "Hook Agency",
                       "Footbridge Media", "Contractor Commerce", "Boostability", "ReachLocal / LocaliQ",
                       "Townsquare Interactive", "Roofing/Contractor Webs (ProDBX)"}
BAD_IDS = {"G-XXXXXXXXXX", "GOOGLE-SITE-VERIFICATION", "UA-XXXXX-X", "GTM-XXXXXXX", "UA-52447-2"}
MAX_ID_SITES = 40
NOT_AGENCY_DOMAINS = {
    "bbb.org", "angi.com", "homeadvisor.com", "thumbtack.com", "houzz.com", "porch.com", "buildzoom.com", "wix.com",
    "squarespace.com", "godaddy.com", "wordpress.com", "wordpress.org", "weebly.com", "webflow.com", "duda.co",
    "shopify.com", "elementor.com", "wpengine.com", "siteground.com", "bluehost.com", "hostgator.com", "google.com",
    "apple.com", "microsoft.com", "adobe.com", "nahb.org", "nari.org", "guildquality.com", "yelp.com", "facebook.com",
    "instagram.com", "cdn-website.com", "leadconnectorhq.com", "sherwin-williams.com", "behr.com", "lowes.com",
    "homedepot.com", "chamberofcommerce.com", "usps.com", "irs.gov", "ada.gov", "accessibe.com", "userway.org",
    "termly.io", "iubenda.com", "cookieyes.com", "privacypolicies.com", "share.google", "aboutads.info",
    "certainteed.com", "debutify.com", "statcounter.com", "flickr.com", "waze.com", "acornfinance.com",
    "synchrony.com", "trustindex.io", "wp.me", "elegantthemes.com", "themeisle.com", "wpastra.com", "astra.com",
    "generatepress.com", "kadencewp.com", "divi.com", "hearthfinancing.com", "greensky.com", "enhancify.com",
    "servicefinance.com", "wisetack.com", "gaf.com", "owenscorning.com", "jameshardie.com", "pella.com",
    "andersenwindows.com", "neighborly.com", "tripadvisor.com", "mapquest.com", "bing.com", "yahoo.com",
    "nextdoor.com", "angieslist.com", "manta.com", "expertise.com", "threebestrated.com", "bestpickreports.com",
    "homeyou.com", "networx.com", "modernize.com", "birdeye.com", "podium.com", "nicejob.com", "reviews.io",
    "trustpilot.com", "g.co", "goo.gl", "adobe.ly", "canva.com", "homestead.com", "webador.com", "lovable.dev",
    "strikingly.com", "jimdo.com", "site123.com", "carrd.co", "hostinger.com", "namecheap.com", "ionos.com",
    "dreamhost.com", "a2hosting.com", "whatsapp.com", "allaboutcookies.org", "mylicense.com",
    "qualitybusinessawards.com", "yellowpages.com", "cookieadmin.net", "opera.com", "myshopify.com", "tilda.cc",
    "neighborlybrands.com", "mybudgetquote.com", "montarev.com", "superpath.com", "cookiebot.com", "onetrust.com",
    "cookiedatabase.org", "gethearth.com", "hfsfinancial.net", "lyonfinancial.net", "indeed.com", "calendly.com",
    "tumblr.com", "pin.it", "jobtread.com", "networkadvertising.org", "youradchoices.com", "optout.aboutads.info",
    # analytics, tools, CDNs and hosting: credited or linked in footers, but not anyone's marketing agency
    "clicky.com", "hotjar.com", "tawk.to", "jsdelivr.net", "googleapis.com", "gstatic.com", "cloudflare.com",
    "secureserver.net", "wpengine.com", "kinsta.com", "netlify.com", "vercel.app", "github.io", "yext.com",
    # field-service and contractor software
    "getjobber.com", "jobber.com", "jobbersites.com", "housecallpro.com", "servicetitan.com", "buildertrend.com",
    "companycam.com", "callrail.com", "gohighlevel.com", "broadly.com", "markate.com", "workiz.com", "joist.com",
    # internet providers
    "enter.net", "comcast.net", "verizon.net", "att.net", "frontier.com", "spectrum.net", "rr.com", "sbcglobal.net",
    "earthlink.net", "cox.net", "charter.net", "centurylink.net", "windstream.net", "mediacombb.net"}
PLATFORM_SITES = {"Hibu": "hibu.com", "Thryv": "thryv.com", "ReachLocal / LocaliQ": "localiq.com", "ProPhone": "prophone.com",
                  "UENI": "ueni.com", "Townsquare Interactive": "townsquareinteractive.com", "Yodle / Web.com": "web.com",
                  "Scorpion": "scorpion.co", "Blue Corona": "bluecorona.com", "Hook Agency": "hookagency.com",
                  "Footbridge Media": "footbridgemedia.com", "Contractor Commerce": "contractorcommerce.com",
                  "Boostability": "boostability.com", "Roofing/Contractor Webs (ProDBX)": "prodbx.com"}
BUILDER_OR_THEME = re.compile(r"cookie|gdpr|theme|wordpress|elementor|divi|astra|created with|powered by|backed by|"
                              r"a division of|all rights|privacy|google|website builder|squarespace|wix|godaddy|"
                              r"shopify|weebly|webflow|duda|hostinger|webador|homestead|lovable|jimdo", re.I)
AGENCYISH = re.compile(r"market|digital|media|web|design|seo|creative|studio|agency|interactive|growth|leads|brand|"
                       r"pixel|click|rank|search|social|advertis|promo|online|site|dev|tech|solutions|strateg", re.I)
ALIAS = {"ueni.com": "UENI", "scorpion.co": "Scorpion", "thryv.com": "Thryv", "hibu.com": "Hibu", "prophone.com": "ProPhone",
         "townsquareinteractive.com": "Townsquare Interactive", "localiq.com": "ReachLocal / LocaliQ",
         "reachlocal.com": "ReachLocal / LocaliQ", "web.com": "Yodle / Web.com", "yodle.com": "Yodle / Web.com"}
BUILDER_SITES = {"godaddy.com": "GoDaddy site builder", "webador.com": "Webador site builder", "wix.com": "Wix",
                 "squarespace.com": "Squarespace", "weebly.com": "Weebly", "homestead.com": "Homestead site builder"}


GENERIC_CREDIT = {"vision", "intention", "design", "designs", "media", "marketing", "digital", "web", "creative", "studio",
                  "solutions", "graphics", "concepts", "innovations", "elevate", "ignite", "spark", "pulse", "impact"}
ORIG_CASE = {}


def nice_name(n):
    """Display casing for a credited name: keep the site's own casing when it had any; domains stay lowercase;
    short vowel-less words are acronyms (mtc -> MTC); otherwise capitalize words without breaking apostrophes."""
    n = ORIG_CASE.get(n.lower(), n)
    if "." in n and " " not in n:
        return n.lower()
    if n != n.lower() and n != n.upper():
        return n
    out = []
    for w in n.split():
        if len(w) <= 4 and not re.search(r"[aeiou]", w, re.I):
            out.append(w.upper())
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


# Not a company name: taglines (commas), bracketed text, page labels and site chrome.
NOT_A_NAME = re.compile(r"[\[\]{}<>|,;]|\b(page|pages|code|changes|technology|comfort|employee|employees|login|portal|"
                        r"policy|sitemap|menu|careers|contact|home|click here|learn more|read more|drone|ai|paypal|enter site|"
                        r"get in touch|total cache|knowledge center|convenience)\b", re.I)


def prefer_domain(label, d):
    """The label to show for an agency credited with domain d. A one-word label that is just the start of the domain
    ('Halstead' for halsteadmedia.com), or no real word at all ('BY'), says less than the domain."""
    words = re.findall(r"[a-z]{3,}", (label or "").lower())
    if not words or words == ["by"] or words == ["with"]:
        return d
    base = d.split(".")[0]
    if len(label.split()) == 1 and base.startswith(words[0]) and len(base) > len(words[0]) + 2:
        return d
    return label


def credit_name(line):
    m = re.search(r"\b(?:by|with)\s*:?\s*(.+)$", line, re.I)
    n = (m.group(1) if m else "").strip(" .,:-")
    n = re.sub(r"\\u00[0-9a-f]{2}.*$|<.*$|\s*(?:→|->|https?://)\S*.*$", "", n, flags=re.I)   # html, arrows, urls
    n = re.sub(r"[\s.(-]*\d{3}[.\s)-]*\d{3}[.\s-]*\d{4}.*$", "", n)                       # phone numbers
    n = re.sub(r"[®™©❤\ufe0f]", "", n).strip(" .,:-")
    n = re.sub(r"^(?:by|with)\s+", "", n, flags=re.I)
    n = re.split(r"\s{2,}|\s[-|]\s|©|all rights|privacy|terms|\.\s", n, flags=re.I)[0]
    n = re.sub(r"\b(llc|inc|co|ltd|corp)\b\.?", "", n, flags=re.I).strip(" .,&-")
    if BUILDER_OR_THEME.search(n) or NOT_A_NAME.search(n) or len(n.split()) > 5:
        return ""
    return n if 2 < len(n) <= 40 and not re.match(r"^(the|our|us|you|a|an)\b", n, re.I) else ""


def run(rows, crawl, prof):
    not_agency = NOT_AGENCY_DOMAINS | set(prof.get("not_agency_domains") or [])
    site_rows = defaultdict(list)
    for r in rows:
        if r["website"]:
            site_rows[r["website"]].append(r)
    sites = [s for s in site_rows if crawl.get(s) and not crawl[s].get("error")]
    own = {s: host(s) for s in sites}

    ev = {s: {"credit_domains": set(), "credit_names": set(), "ids": set(), "platforms": set(), "footer_links": set()}
          for s in sites}
    for s in sites:
        a = crawl[s]
        for l in a.get("credit_links") or []:
            d = l["domain"]
            if d and d != own[s] and d not in not_agency:
                (ev[s]["credit_domains"] if l.get("credited") else ev[s]["footer_links"]).add(d)
        first = (site_rows[s][0]["name"] or "").lower().split()[:1] or ["~"]
        for c in (a.get("credits") or []) + (a.get("comments") or []):
            n = credit_name(c)
            if n and not any(w in n.lower() for w in first):
                ev[s]["credit_names"].add(n.lower())
                if n.lower() not in ORIG_CASE or (ORIG_CASE[n.lower()] == n.lower() and n != n.lower()):
                    ORIG_CASE[n.lower()] = n
        for p in a.get("platforms") or []:
            if p in MARKETING_PLATFORMS:
                ev[s]["platforms"].add(p)
        for kind, vals in (a.get("ids") or {}).items():
            for v in vals:
                if v.upper() not in BAD_IDS:
                    ev[s]["ids"].add(f"{kind}:{v.upper()}")

    fl_count = Counter(d for s in sites for d in ev[s]["footer_links"])
    for s in sites:  # footer links shared by 3+ sites are probably agency credits without the "by" wording
        for d in ev[s]["footer_links"]:
            if fl_count[d] >= 3 and AGENCYISH.search(d.split(".")[0]) and not d.endswith((".gov", ".us", ".edu")):
                ev[s]["credit_domains"].add(d)

    # 1. direct identification
    cd_count = Counter(d for s in sites for d in ev[s]["credit_domains"])
    cn_count = Counter(n for s in sites for n in ev[s]["credit_names"])
    direct = {}
    for s in sites:
        e = ev[s]
        if e["credit_domains"]:
            d = max(sorted(e["credit_domains"]), key=lambda d: cd_count[d])  # sorted: ties break the same way every run
            label = next((nice_name(n) for n in sorted(e["credit_names"])), "")
            direct[s] = (d, prefer_domain(label, d), "footer credit on their website")
        elif e["credit_names"]:
            n = max(sorted(e["credit_names"]), key=lambda n: cn_count[n])
            direct[s] = (n, nice_name(n), "footer credit on their website")
        elif e["platforms"]:
            p = sorted(e["platforms"])[0]
            direct[s] = (p, p, "marketing platform found in site code")
    name_to_dom = defaultdict(Counter)
    for s in sites:
        for n in ev[s]["credit_names"]:
            for d in ev[s]["credit_domains"]:
                name_to_dom[n][d] += 1
    for s, (k, lab, how) in list(direct.items()):
        if k in name_to_dom:
            d = max(sorted(name_to_dom[k]), key=lambda x: name_to_dom[k][x])
            direct[s] = (d, prefer_domain(lab, d), how)
    for s, (k, lab, how) in list(direct.items()):
        if k in ALIAS:
            direct[s] = (ALIAS[k], ALIAS[k], how)
        elif "(" in lab and lab.count(f"({k})") > 1:
            direct[s] = (k, lab.replace(f" ({k})", "", 1), how)
    labels = defaultdict(Counter)
    for s, (k, lab, _) in direct.items():
        labels[k][lab] += 1
    display = {k: max(sorted(c), key=lambda x: c[x]) for k, c in labels.items()}

    # 2. tracking-ID groups
    parent = {s: s for s in sites}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    id_members = defaultdict(set)
    for s in sites:
        for i in ev[s]["ids"]:
            id_members[i].add(s)
    for i, members in id_members.items():
        if 2 <= len(members) <= MAX_ID_SITES:
            m = list(members)
            for x in m[1:]:
                parent[find(x)] = find(m[0])
    id_groups = defaultdict(set)
    for s in sites:
        id_groups[find(s)].add(s)

    assign = {s: {"key": k, "agency": display[k], "how": how} for s, (k, lab, how) in direct.items()}
    unnamed = 0
    for members in sorted(id_groups.values(), key=len, reverse=True):
        if len(members) < 2 or len({own[s] for s in members}) < 2:
            continue
        brands = {(site_rows[s][0]["name"] or "").lower().split()[0] for s in members if site_rows[s] and site_rows[s][0]["name"]}
        if len(brands) < 2:
            continue
        credited = Counter(direct[s][0] for s in members if s in direct)
        shared = sorted({i for s in members for i in ev[s]["ids"] if len(id_members[i] & members) >= 2})
        top_c = max(sorted(credited.items()), key=lambda x: x[1]) if credited else ("", 0)  # sorted: stable ties
        if credited and top_c[1] >= max(2, 0.5 * sum(credited.values())):
            k = top_c[0]
            name, how = display[k], f"likely: shares tracking/verification IDs with sites crediting {display[k]}"
        else:
            fl = Counter(l["domain"] for s_ in members
                         for l in {x["domain"]: x for x in (crawl[s_].get("credit_links") or [])}.values()
                         if l["domain"] not in not_agency or l["domain"] in BUILDER_SITES)
            top = max(sorted(fl.items()), key=lambda x: x[1]) if fl else ("", 0)
            if top[1] >= max(2, 0.6 * len(members)):
                k = ALIAS.get(top[0], top[0])
                if top[0] in BUILDER_SITES:
                    name, how = f"{BUILDER_SITES[top[0]]} (platform, not an agency)", "sites share the builder's built-in tracking IDs"
                else:
                    name = display.get(k) or ALIAS.get(top[0]) or top[0]
                    how = f"{top[1]} of {len(members)} sites link to {top[0]} in the footer and they share tracking IDs"
                display.setdefault(k, name)
                name = display[k]
            else:
                unnamed += 1
                k = f"unidentified-{unnamed}"
                name, how = f"Unidentified agency #{unnamed}", "shares tracking/verification IDs with other contractors' sites"
                display[k] = name
        for s in members:
            if s not in assign:
                assign[s] = {"key": k, "agency": name, "how": how + f" ({', '.join(shared[:2])})"}

    # 3. roll up
    by_key = defaultdict(set)
    for s, a in assign.items():
        by_key[a["key"]].add(s)
    agency_map, groups = {}, []
    for k, members in sorted(by_key.items(), key=lambda x: -len(x[1])):
        biz = [r for s in members for r in site_rows[s]]
        distinct = len({((r["name"] or "").lower(), own[r["website"]]) for r in biz})
        direct_n = sum(1 for s in members if s in direct and direct[s][0] == k)
        dom = k if "." in k and " " not in k else PLATFORM_SITES.get(display.get(k, k), PLATFORM_SITES.get(k, ""))
        groups.append({"agency": display.get(k, k), "agency_domain": dom, "websites": len(members),
                       "businesses": distinct, "direct_credit_sites": direct_n,
                       "states": sorted({r["state"] for r in biz if r["state"]}),
                       "sample_clients": sorted({r["name"] for r in biz})[:8]})
        name = assign[next(iter(sorted(members)))]["agency"]
        # Confidence: a credited domain, a known marketing platform, or tracking IDs shared across different brands
        # are firm. A credit that is only a name is firm only if it's more than one generic word.
        name_only = not dom and not name.startswith("Unidentified agency") and name not in MARKETING_PLATFORMS \
            and not any(name == v for v in ALIAS.values())
        words = re.findall(r"[a-z]+", name.lower())
        junk = re.search(r"scroll|back to top|\bbbb\b|compromise|\bstock\b|copyright|reserved|cookie|^out\b|^in\b|^with\b", name.lower())
        conf = "low" if name_only and (len(words) <= 1 or all(w in GENERIC_CREDIT for w in words) or junk
                                       or not AGENCYISH.search(name)) else \
            ("medium" if name_only else "high")
        for s in members:
            agency_map[s] = {"agency": assign[s]["agency"], "agency_domain": dom, "agency_group_size": distinct,
                             "agency_identified_by": assign[s]["how"], "agency_confidence": conf}
    return agency_map, groups
