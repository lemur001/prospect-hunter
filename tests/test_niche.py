"""Keyword suggestions for the new-search form: real words only, the right words, and matching every ending.
Run: python3 -m unittest discover -s tests"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prospect_hunter import niche  # noqa: E402

EXPECTED = {  # category id -> keywords that must be suggested (first one first)
    "lawyer": ["lawyer", "attorney", "law firm"], "plumber": ["plumber", "plumbing"], "fence_contractor": ["fence", "fencing"],
    "landscaper": ["landscaping", "landscaper"], "insurance_agency": ["insurance"], "concrete_contractor": ["concrete"],
    "house_cleaning_service": ["cleaning", "maid"], "gutter_cleaning_service": ["gutter"],
    "real_estate_agent": ["real estate", "realtor"], "real_estate_agency": ["real estate", "realtor"],
    "pest_control_service": ["pest", "exterminator"], "auto_repair_shop": ["auto repair", "mechanic"],
    "medical_spa": ["med spa", "medspa"], "dentist": ["dentist", "dental"], "chiropractor": ["chiropractor"],
    "hvac_contractor": ["hvac"], "roofing_contractor": ["roofing", "roofer"], "electrician": ["electrician"],
    "painter": ["painting", "painter"], "tree_service": ["tree"], "carpet_cleaning_service": ["carpet cleaning"],
    "orthodontist": ["orthodontist"], "veterinarian": ["veterinarian"], "accountant": ["accountant"],
    "deck_builder": ["deck"], "swimming_pool_contractor": ["pool"],
}
STEMS = {"lawy", "plumb", "fenc", "landscap", "insuranc", "concret", "hous", "gutt", "pressur", "estat"}  # what stem() makes


class Keywords(unittest.TestCase):
    def test_suggestions(self):
        for cid, want in EXPECTED.items():
            got = niche.suggest_roots(cid)
            self.assertEqual(got[:len(want)], want, cid)

    def test_real_words_only(self):
        """Every suggested keyword is a word or phrase as people write it, never a stem."""
        cats = niche.listings.categories(os.path.join(niche.ROOT, "cache", "categories.json"))
        for cid in list(EXPECTED) + [c["category_name"] for c in cats[:400]]:
            for kw in niche.suggest_roots(cid):
                for w in kw.split():
                    self.assertNotIn(w, STEMS, (cid, kw))
                    self.assertTrue(re.fullmatch(r"[a-z]+", w), (cid, kw))

    def test_generic_heads_stay_phrases(self):
        for cid, bad in [("real_estate_agent", "agent"), ("pest_control_service", "control"), ("house_cleaning_service", "house"),
                         ("auto_repair_shop", "auto"), ("medical_spa", "spa")]:
            self.assertNotIn(bad, niche.suggest_roots(cid), cid)

    def test_endings_match(self):
        cases = {("lawyer", "attorney", "law firm"): ["lawyer", "lawyers", "attorneys", "law firm", "law firms"],
                 ("roofing", "roofer"): ["roof", "roofs", "roofing", "roofer"], ("fence", "fencing"): ["fence", "fences", "fencing"],
                 ("landscaping",): ["landscape", "landscaper", "landscaping"], ("real estate", "realtor"): ["real estate", "realtors"]}
        for roots, words in cases.items():
            rx = niche.term_regex(roots)
            for w in words:
                self.assertRegex(w, rx, roots)
        self.assertNotRegex("defence", niche.term_regex(["fence"]))

    def test_related_categories(self):
        rel = {r["category_id"]: r for r in niche.suggest_related("lawyer", niche.suggest_roots("lawyer"))}
        self.assertNotIn("lawyers_association", rel)
        self.assertTrue(rel["personal_injury_lawyer"]["suggested"])
        rel = {r["category_id"]: r for r in niche.suggest_related("dentist", niche.suggest_roots("dentist"))}
        self.assertFalse(rel.get("dental_insurance_agency", {"suggested": False})["suggested"])
        self.assertNotIn("dental_supply_store", rel)
        rel = {r["category_id"] for r in niche.suggest_related("hvac_contractor", niche.suggest_roots("hvac_contractor"))}
        self.assertNotIn("metal_heat_treating_service", rel)

    def test_saved_profiles_unchanged(self):
        """Hand-built profiles keep their own pattern; this change must not alter them."""
        deck = niche.get("deck-builder")
        self.assertEqual(deck["term_regex"], r"\bdeck(s|ing)?\b")


if __name__ == "__main__":
    unittest.main()
