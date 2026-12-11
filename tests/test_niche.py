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
    "painter": ["painting", "painter"], "tree_service": ["tree"], "carpet_cleaning_service": ["carpet"],
    "bathroom_remodeler": ["bathroom", "bath"], "kitchen_remodeler": ["kitchen"], "window_installation_service": ["window"],
    "garage_door_repair_service": ["garage door"], "water_damage_restoration_service": ["water damage"],
    "orthodontist": ["orthodontist"], "veterinarian": ["veterinarian"], "accountant": ["accountant"],
    "deck_builder": ["deck"], "swimming_pool_contractor": ["pool"],
}
STEMS = {"lawy", "plumb", "fenc", "landscap", "insuranc", "concret", "hous", "gutt", "pressur", "estat"}  # what stem() makes


class Keywords(unittest.TestCase):
    def setUp(self):
        try:  # Google's category list comes from DataForSEO (free) and is cached in cache/categories.json
            niche.listings.categories(os.path.join(niche.ROOT, "cache", "categories.json"))
        except RuntimeError:
            self.skipTest("needs the DataForSEO key (Settings page) to fetch Google's category list once")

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

    def test_generic_heads_never_suggested(self):
        """The kind-of-business word is never the keyword: remodeler, contractor, installer, builder, repair..."""
        generic = {"remodeler", "contractor", "installer", "builder", "repair", "service", "company", "specialist", "cleaner",
                   "installation", "cleaning", "restoration"}
        cats = niche.listings.categories(os.path.join(niche.ROOT, "cache", "categories.json"))
        for cid in [c["category_name"] for c in cats[:600]] + list(EXPECTED):
            for kw in niche.suggest_roots(cid):
                if len(cid.split("_")) > 1 and not niche.curated(cid) and not set(cid.split("_")) <= niche.DROP_TAIL:
                    self.assertNotIn(kw, generic, cid)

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

    def test_curated_related(self):
        rel = {r["category_id"]: r["suggested"] for r in niche.suggest_related("bathroom_remodeler", niche.suggest_roots("bathroom_remodeler"))}
        self.assertTrue(rel["kitchen_remodeler"])
        for c in ("plumber", "tile_contractor", "flooring_contractor"):
            self.assertFalse(rel[c], c)
        self.assertNotIn("bathroom_supply_store", rel)
        rel = {r["category_id"]: r["suggested"] for r in niche.suggest_related("kitchen_remodeler", niche.suggest_roots("kitchen_remodeler"))}
        self.assertTrue(rel["bathroom_remodeler"])

    def test_other_activities_not_prechecked(self):
        rel = {r["category_id"]: r for r in niche.suggest_related("window_installation_service", ["window"])}
        self.assertFalse(rel["window_cleaning_service"]["suggested"])
        self.assertTrue(rel["general_contractor"]["suggested"])

    def test_saved_profiles_unchanged(self):
        """Hand-built profiles keep their own pattern; this change must not alter them."""
        deck = niche.get("deck-builder")
        self.assertEqual(deck["term_regex"], r"\bdeck(s|ing)?\b")


if __name__ == "__main__":
    unittest.main()
