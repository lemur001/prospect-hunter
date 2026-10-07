"""Off-trade rows: dropped only when it's confirmed the business doesn't offer the trade.
Run: python3 -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prospect_hunter import clean, confirm, merge, niche  # noqa: E402

DECK = niche.get("deck-builder")


def item(title, category, ids, description="", services=(), topics=None, url="https://example.com/"):
    return {"place_id": title, "title": title, "category": category, "category_ids": ids, "description": description,
            "services": [{"title": s} for s in services], "place_topics": topics or {}, "url": url,
            "address": "1 Main St, Springfield, IL 62701", "address_info": {"address": "1 Main St", "city": "Springfield"},
            "rating": {"value": 4.8, "votes_count": 20}, "cid": "1", "latitude": 39.8, "longitude": -89.6}


def row(it, crawl):
    r = clean.run({it["place_id"]: it}, DECK)[0][0]
    r["website_level"] = merge.website_level(r, crawl, DECK)
    return r


SITE_NO_MENTION = {"trade_mentions": 0, "trade_mentions_raw": 0, "trade_page": "", "trade_in_title": False}


class OffTrade(unittest.TestCase):
    def test_substring_match_never_enters(self):
        """'Cudeck' matched the provider's %deck% filter; no whole word anywhere -> dropped right after the pull."""
        r = row(item("N A Cudeck Ltd", "Landscaper", ["landscaper"], services=["Hardscape Design", "Snow Removal"]), SITE_NO_MENTION)
        self.assertTrue(r["_drop"])

    def test_services_list_keeps_it(self):
        """A landscaper whose Google services list 'Deck construction': kept, even with no mention on the site."""
        r = row(item("Green Yard Co", "Landscaper", ["landscaper"], services=["Lawn care", "Deck construction"]), SITE_NO_MENTION)
        self.assertFalse(r["_drop"])
        self.assertFalse(merge.confirmed_off_trade(r))

    def test_site_down_is_unsure_so_kept(self):
        """Related category, 'deck' in the description, website down: can't confirm -> kept."""
        r = row(item("Acme Builders", "General contractor", ["general_contractor"], description="We build decks"),
                {"error": "ConnectError"})
        self.assertFalse(r["_drop"])
        self.assertFalse(merge.confirmed_off_trade(r))

    def test_trade_category_always_kept(self):
        """Deck builder as the primary category with no mention on the website: kept."""
        r = row(item("Plain Name LLC", "Deck builder", ["deck_builder"]), SITE_NO_MENTION)
        self.assertFalse(r["_drop"])
        self.assertFalse(merge.confirmed_off_trade(r))

    def test_confirmed_off_trade_is_dropped(self):
        """Only 'pool deck' on the profile and the site: read, no real mention -> confirmed, dropped."""
        r = row(item("Blue Pools", "Swimming pool contractor", ["swimming_pool_contractor"], description="Pool deck resurfacing"),
                {"trade_mentions": 0, "trade_mentions_raw": 4, "trade_page": "", "trade_in_title": False})
        self.assertFalse(r["_drop"])               # a whole word on the profile: it was pulled for a reason
        self.assertTrue(merge.confirmed_off_trade(r))  # ...but every mention is the excluded sense, and the site agrees


class SecondLook(unittest.TestCase):
    def test_deck_services_are_mentions(self):
        """Deck painting, staining, sealing and refinishing are deck services, not a wrong sense."""
        for text in ["fence and deck painting in League City, TX", "deck staining and sealing", "deck refinishing"]:
            self.assertEqual(niche.term_hits(DECK, text), 1, text)
        self.assertEqual(niche.term_hits(DECK, "pool deck resurfacing"), 0)

    def test_css_class_is_never_a_mention(self):
        page = ('<style>.deck-before{left:0}</style><div class="deck-before deck-after">'
                '<script>var deck = 1;</script><p>Pavers and patios</p></div>')
        self.assertEqual(confirm.page_evidence(page, "https://x.com/", DECK), (0, []))

    def test_menu_link_counts(self):
        page = '<nav><a href="/services/deck-refinishing-services/">Refinishing</a></nav><p>Interior painting</p>'
        self.assertEqual(confirm.page_evidence(page, "https://x.com/", DECK)[1], ["https://x.com/services/deck-refinishing-services/"])

    def test_sitemap_page_keeps_it(self):
        """Painters Etcetera: nothing on the homepage, /deck-refinishing-services/ in the sitemap -> offers the trade."""
        xml = "<urlset><url><loc>https://paintersetcetera.com/deck-refinishing-services/</loc></url><url><loc>https://paintersetcetera.com/about/</loc></url></urlset>"
        hits = confirm.sitemap_hits(xml, DECK)
        self.assertEqual(hits, ["https://paintersetcetera.com/deck-refinishing-services/"])
        self.assertTrue(confirm.offers_trade({"homepage_mentions": 0, "menu_hits": [], "sitemap_hits": hits}))
        self.assertEqual(confirm.sitemap_hits("<urlset><url><loc>https://p.com/pool-deck-resurfacing/</loc></url></urlset>", DECK), [])


class NameKeeps(unittest.TestCase):
    def test_keyword_in_name_is_unsure(self):
        """'Top Deck Inc': 'top deck' is an excluded sense, but it's the business's own name -> kept."""
        r = row(item("Top Deck Inc", "Contractor", ["contractor"]), {"trade_mentions": 0, "trade_mentions_raw": 2, "trade_page": "", "trade_in_title": False})
        self.assertFalse(merge.confirmed_off_trade(r))


if __name__ == "__main__":
    unittest.main()
