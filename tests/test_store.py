import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pipeline_crm.store import STAGES, Store, ValidationError, clean


class CleanTests(unittest.TestCase):
    def test_defaults_and_trimming(self):
        d = clean({"name": "  Ana  ", "value": "12.345"})
        self.assertEqual((d["name"], d["stage"], d["value"], d["email"]), ("Ana", "new", 12.35, ""))

    def test_rejects_bad_input(self):
        bad = [{}, {"name": "x", "email": "nope"}, {"name": "x", "stage": "dream"}, {"name": "x", "value": "abc"},
               {"name": "x", "value": -1}, {"name": "x", "next_follow_up": "31/01/2027"}, {"name": "x" * 201}, "text"]
        for payload in bad:
            with self.assertRaises(ValidationError, msg=str(payload)):
                clean(payload)

    def test_partial_updates_only_check_given_keys(self):
        self.assertEqual(clean({"stage": "won"}, partial=True), {"stage": "won"})
        with self.assertRaises(ValidationError):
            clean({"name": ""}, partial=True)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.s = Store()

    def test_crud(self):
        lead = self.s.create({"name": "Ana", "company": "Acme", "value": 500})
        self.assertEqual(lead["id"], 1)
        self.assertEqual(self.s.update(1, {"stage": "contacted", "notes": "called"})["stage"], "contacted")
        self.assertIsNone(self.s.update(99, {"stage": "won"}))
        self.assertTrue(self.s.delete(1))
        self.assertFalse(self.s.delete(1))
        self.assertIsNone(self.s.get(1))

    def test_search_and_stage_filter_treat_wildcards_literally(self):
        self.s.create({"name": "Ana", "company": "100% Organic"})
        self.s.create({"name": "Bob", "company": "Acme", "stage": "won"})
        self.assertEqual([l["name"] for l in self.s.list(q="100%")], ["Ana"])
        self.assertEqual([l["name"] for l in self.s.list(q="%")], ["Ana"])
        self.assertEqual([l["name"] for l in self.s.list(stage="won")], ["Bob"])
        self.assertEqual(self.s.list(q="x'; DROP TABLE leads;--"), [])
        self.assertEqual(len(self.s.list()), 2)

    def test_due_follow_ups_exclude_closed_leads(self):
        self.s.create({"name": "Late", "next_follow_up": "2027-01-01"})
        self.s.create({"name": "Today", "next_follow_up": "2027-01-10"})
        self.s.create({"name": "Future", "next_follow_up": "2027-02-01"})
        self.s.create({"name": "Closed", "next_follow_up": "2027-01-01", "stage": "won"})
        self.s.create({"name": "None"})
        self.assertEqual([l["name"] for l in self.s.due("2027-01-10")], ["Late", "Today"])

    def test_stats(self):
        self.s.create({"name": "A", "value": 100})
        self.s.create({"name": "B", "value": 50, "stage": "proposal"})
        self.s.create({"name": "C", "value": 300, "stage": "won"})
        st = self.s.stats()
        self.assertEqual((st["open_value"], st["won_value"]), (150.0, 300.0))
        self.assertEqual(st["stages"]["proposal"]["count"], 1)
        self.assertEqual(set(st["stages"]), set(STAGES))

    def test_csv_import_reports_bad_rows_and_ignores_unknown_columns(self):
        text = "Name,Email,Stage,Value,Mystery\nAna,ana@x.io,qualified,10,?\n,none@x.io,,,\nBob,not-an-email,,,\nCy,,,,\n"
        created, errors = self.s.import_csv(text)
        self.assertEqual(created, 2)
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith("line 3"))
        self.assertEqual({l["name"] for l in self.s.list()}, {"Ana", "Cy"})

    def test_csv_export_neutralises_formulas_and_round_trips(self):
        self.s.create({"name": "=HYPERLINK(\"http://evil\")", "notes": "line1\nline2, with comma"})
        out = self.s.export_csv()
        self.assertIn("\"'=HYPERLINK", out)
        other = Store()
        created, errors = other.import_csv(out)
        self.assertEqual((created, errors), (1, []))
        self.assertEqual(other.list()[0]["notes"], "line1\nline2, with comma")


if __name__ == "__main__":
    unittest.main()
