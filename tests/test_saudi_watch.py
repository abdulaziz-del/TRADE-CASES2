import copy
import unittest
from datetime import date
from urllib.parse import urlsplit

from app import WTO_DISPUTES, app
from saudi_watch import EVIDENCE, WEIGHTS, assess_case, assess_score, build_intelligence
from saudi_watch.sync import case_changes, changes, milestone_inventory


class SaudiWatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = copy.deepcopy(WTO_DISPUTES)
        cls.payload = build_intelligence(WTO_DISPUTES)
        cls.rows = {row["ds_number"]: row for row in cls.payload["records"]}

    def test_original_verified_data_remains_unchanged(self):
        self.assertEqual(WTO_DISPUTES, self.before)
        self.assertEqual(set(self.rows), {case["ds_number"] for case in WTO_DISPUTES})
        self.assertEqual(self.payload["metrics"]["total"], len(WTO_DISPUTES))
        checked = date.fromisoformat(self.payload["milestones_verified_on"])
        for row in self.rows.values():
            self.assertTrue(row["case_source"].endswith(f'ds{row["ds_number"][2:]}_e.htm'))
            self.assertTrue(all(date.fromisoformat(item["date"]) <= checked for item in row["developments"]))

    def test_saudi_role_original_compliance_and_non_participant(self):
        self.assertEqual(self.rows["DS606"]["roles"], ["complainant"])
        self.assertEqual(self.rows["DS567"]["roles"], ["respondent"])
        self.assertIn("original-third", self.rows["DS454"]["roles"])
        self.assertNotIn("complainant", self.rows["DS454"]["roles"])
        self.assertNotIn("respondent", self.rows["DS454"]["roles"])
        self.assertIn("compliance-third", self.rows["DS484"]["roles"])
        self.assertFalse(self.rows["DS591"]["roles"])
        for number in ("DS606", "DS567"):
            self.assertIn("mandatory", self.rows[number]["facets"]["categories"])
            self.assertIsNone(self.rows[number]["sari"]["score"])

    def test_trading_partner_is_not_direct_relevance(self):
        self.assertIn("partner", self.rows["DS454"]["facets"]["categories"])
        self.assertNotIn("direct", self.rows["DS454"]["facets"]["categories"])
        self.assertIn("direct", self.rows["DS606"]["facets"]["categories"])
        self.assertIn("emerging", self.rows["DS639"]["facets"]["categories"])
        self.assertEqual(self.rows["DS95"]["facets"]["verification"], ["source-gap"])
        self.assertIn("participation", self.rows["DS95"]["sari"]["missing"])

    def test_legal_findings_are_separate_from_claims_and_awards(self):
        self.assertEqual(self.rows["DS606"]["findings"][0]["status"], "invoked")
        self.assertEqual(self.rows["DS544"]["findings"][0]["status"], "examined")
        self.assertEqual(self.rows["DS544"]["authority"][0]["kind"], "unresolved-appeal")
        self.assertEqual(self.rows["DS567"]["authority"][0]["kind"], "unadopted-panel")
        self.assertEqual(self.rows["DS591"]["authority"][0]["kind"], "article25")
        self.assertEqual(self.rows["DS591"]["authority"][0]["symbol"], "WT/DS591/ARB25")
        self.assertEqual(self.rows["DS606"]["trade"][0]["status"], "confirmed_scope")
        self.assertNotIn("value", self.rows["DS606"]["trade"][0])

    def test_sari_missing_and_full_weighting(self):
        partial = assess_score({"participation":{"value":5,"reason":"Recorded role","source":"case"}})
        self.assertIsNone(partial["score"])
        self.assertEqual(partial["bounds"], [25, 100])
        self.assertEqual(partial["completeness"], 25)
        self.assertEqual(partial["priority"], "pending")
        scores = {key: {"value": 3, "reason": "Test evidence", "source": "case"} for key in WEIGHTS}
        self.assertEqual(assess_score(scores)["score"], 60)
        self.assertEqual(assess_score(scores)["priority"], "high")
        self.assertEqual(assess_score({**scores, "participation":{**scores["participation"],"value":0}})["score"],45)
        with self.assertRaises(ValueError):
            assess_score(scores, {**WEIGHTS, "regional": 7})
        with self.assertRaises(ValueError):
            assess_score({**scores, "participation": {"value": 3, "reason": "", "source": "case"}})

    def test_sources_and_alert_deduplication(self):
        known = {"case", *EVIDENCE["sources"]}
        for ref in EVIDENCE["sources"].values():
            self.assertEqual(urlsplit(ref["url"]).hostname, "www.wto.org")
            self.assertEqual(ref["status"], "verified")
            self.assertTrue(ref["reference"])
        for row in self.rows.values():
            for category in row["category_evidence"].values():
                self.assertIn(category["source"], known)
            for key in ("alerts", "findings", "impacts", "authority", "trade", "developments"):
                for item in row[key]:
                    self.assertIn(item["source"], known)
            ids = [(item["date"],item["risk"],item["kind"]) for item in row["alerts"]]
            self.assertEqual(len(ids), len(set(ids)))

    def test_synchronization_audit_tracks_material_changes_once(self):
        first = {"DS1":[{"date":"2025-01-01","kind":"initiation","code":"start_date"}]}
        last = {"DS1":first["DS1"]+[{"date":"2025-02-01","kind":"development","code":"panel_est"}]}
        history = changes(first,last,[],"2025-02-02")
        changes(first,last,history,"2025-02-03")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["kind"], "development")
        self.assertEqual(history[0]["date"], "2025-02-01")
        old_record = {"ds_number":"DS1","stage":"Consultations"}
        new_record = {**old_record,"stage":"Panel"}
        case_changes([old_record],[new_record],history,"2025-02-03")
        case_changes([old_record],[new_record],history,"2025-02-04")
        self.assertEqual(len(history), 2)
        self.assertEqual(history[1]["kind"], "source-update")
        with self.assertRaises(ValueError):
            milestone_inventory({1:{"code":"DS1"}},{})

    def test_flask_and_existing_routes(self):
        with app.test_client() as client:
            self.assertEqual(client.get("/api/saudi-intelligence").get_json(), self.payload)
            with client.get("/saudi-watch.js") as response:
                self.assertEqual(response.status_code, 200)
            self.assertEqual(client.get("/api/saudi-watch").status_code,200)

    def test_unavailable_source_fields_do_not_invent_participants(self):
        base = next(case for case in self.before if case["ds_number"]=="DS95")
        result = assess_case(base,{})
        self.assertEqual(result["roles"],[])
        self.assertIn("source-gap",result["facets"]["verification"])
        self.assertIsNone(result["sari"]["score"])
