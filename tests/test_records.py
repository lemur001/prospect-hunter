"""Business records: outreach tracking and paid-check results live on the business, across every search.
Run: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from prospect_hunter import checks, records  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old, records.DIR = records.DIR, self.tmp.name

    def tearDown(self):
        records.DIR = self.old
        self.tmp.cleanup()


class Outreach(Base):
    def test_status_change_is_dated_and_logged(self):
        r = records.update("p1", {"status": "Contacted"})
        self.assertTrue(r["date"])  # contacted with no date -> today
        r = records.update("p1", {"method": "Email"})  # picked right after: same history line
        self.assertEqual([h["kind"] for h in r["history"]], ["status"])
        self.assertEqual(r["history"][0]["text"], "Contacted by email")
        r = records.update("p1", {"note": "Owner is Dave, call back Friday"})
        self.assertEqual([h["kind"] for h in r["history"]], ["status", "note"])
        r = records.update("p1", {"status": "Contacted"})  # no change -> no new line
        self.assertEqual(len(r["history"]), 2)

    def test_rejects_unknown_values(self):
        with self.assertRaises(ValueError):
            records.update("p1", {"status": "Hot lead"})
        with self.assertRaises(ValueError):
            records.update("p1", {"date": "next week"})

    def test_tracking_keeps_status_and_checks_together(self):
        records.update("p1", {"status": "Replied"})
        records.save_checks("posts", {"p1": {"last": "2026-09-01", "n": 4}})
        t = records.tracking()["records"]["p1"]
        self.assertEqual(t["status"], "Replied")
        self.assertEqual(t["checks"]["posts"]["last"], "2026-09-01")


class Plan(Base):
    ITEMS = [{"id": "a", "website": "https://www.acme.com/", "email": "jo@acme.com"},
             {"id": "b", "website": "http://acme.com/decks", "email": ""},
             {"id": "c", "website": "", "email": "c@gmail.com"}]

    def test_only_unchecked_are_counted(self):
        p = checks.plan(self.ITEMS, checks.KINDS)["kinds"]
        self.assertEqual((p["posts"]["todo"], p["ads"]["todo"], p["email"]["todo"]), (3, 1, 2))  # one domain for a+b
        records.save_checks("posts", {"a": {"last": "", "n": 0}})
        records.save_checks("ads", {"a": {"last": "", "n": 0, "domain": "acme.com"},
                                    "b": {"last": "", "n": 0, "domain": "acme.com"}})
        records.save_checks("email", {"a": {"email": "jo@acme.com", "result": "Deliverable"}})
        p = checks.plan(self.ITEMS, checks.KINDS)["kinds"]
        self.assertEqual((p["posts"]["todo"], p["ads"]["todo"], p["email"]["todo"]), (2, 0, 1))

    def test_failed_check_and_changed_email_are_checked_again(self):
        records.save_checks("posts", {"a": {"error": "40501 bad"}})
        records.save_checks("email", {"a": {"email": "old@acme.com", "result": "Undeliverable"}})
        p = checks.plan(self.ITEMS[:1], ["posts", "email"])["kinds"]
        self.assertEqual((p["posts"]["todo"], p["email"]["todo"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
