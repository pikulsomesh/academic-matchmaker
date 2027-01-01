"""Offline tests for scripts/data_update_pr.py. Run: python -m unittest discover scripts/tests"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_update_pr  # noqa: E402


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "data")
        self.prev = os.path.join(self.tmp, "prev")
        self.updates = os.path.join(self.tmp, "updates")
        write(os.path.join(self.data, "universities.json"),
              [{"id": "mit", "name": "MIT"}, {"id": "ox", "name": "Oxford"}, {"id": "eth", "name": "ETH"}])
        write(os.path.join(self.data, "pipeline_status.json"),
              {"people": 2600, "universities": 3, "size_mb": 12.5, "last_cdc_run": "2027-01-01",
               "per_institution": {"mit": 1100, "ox": 1000, "eth": 500}, "warnings": ["w1"]})
        write(os.path.join(self.prev, "pipeline_status.json"),
              {"people": 2500, "per_institution": {"mit": 1000, "ox": 1000, "eth": 500}})

    def record(self, **kw):
        body = os.path.join(self.tmp, "body.md")
        s = data_update_pr.record(self.data, self.prev, self.updates, kw.get("mode", "cdc"), "https://run/1",
                                  kw.get("staged", False), kw.get("date", "2027-01-01"), body)
        with open(body, encoding="utf-8") as fh:
            return s, fh.read()

    def test_summary_and_body(self):
        s, body = self.record()
        self.assertEqual(s["change"], 100)
        self.assertEqual(s["universities_changed"], 1)
        self.assertEqual(s["largest_changes"][0]["name"], "MIT")
        self.assertIn("2,600 researchers", body)
        self.assertIn("| MIT | 1,000 | 1,100 | +100 |", body)
        self.assertIn("merges itself", body)
        with open(os.path.join(self.updates, "latest.json"), encoding="utf-8") as fh:
            self.assertFalse(json.load(fh)["staged"])

    def test_staged_body_and_changelog_newest_first(self):
        self.record(date="2027-01-01")
        _, body = self.record(date="2027-02-01", staged=True)
        self.assertIn("Merging this PR publishes it", body)
        with open(os.path.join(self.updates, "CHANGELOG.md"), encoding="utf-8") as fh:
            lines = [line for line in fh.read().splitlines() if line.startswith("- ")]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("- 2027-02-01"))

    def test_first_build_without_previous(self):
        os.remove(os.path.join(self.prev, "pipeline_status.json"))
        s, body = self.record()
        self.assertIsNone(s["change"])
        self.assertIn("(n/a since the last build)", body)


if __name__ == "__main__":
    unittest.main()
