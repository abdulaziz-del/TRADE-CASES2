import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from bs4 import BeautifulSoup

from app import app, WTO_DISPUTES
from wto_members import MEMBERS, ROLES, member_ids
from wto_party_audit import CASE, join_requests, parse_names, party_codes, synchronize

class PartyAuditTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def ids(self, **filters):
        query = [("per_page", 999)]
        for key, value in filters.items():
            query.extend((key, term) for term in (value if isinstance(value, list) else [value]))
        response = self.client.get("/api/disputes", query_string=query)
        self.assertEqual(response.status_code, 200)
        return {case["ds_number"] for case in response.json["disputes"]}

    def detail(self, case):
        return self.client.get(f"/api/disputes/{case}").json

    def test_parser_preserves_names_with_commas(self):
        parties = parse_names("European Union; India; Korea, Republic of; Russian Federation; Saudi Arabia, Kingdom of; Turkey; United States")
        self.assertEqual([p["member_id"] for p in parties], ["EU", "IND", "KOR", "RUS", "SAU", "TUR", "USA"])
        self.assertEqual(parties[2]["source_name"], "Korea, Republic of")
        self.assertEqual(parties[4]["source_name"], "Saudi Arabia, Kingdom of")
        self.assertIsNone(parse_names("Saudi Arabiaish"))
        self.assertEqual(party_codes("AUS#EEC#USA_RW|AUS#EEC#KOR_RW2", compliance=True),
                         ["AUS", "EEC", "USA", "AUS", "EEC", "KOR"])

    def test_only_explicit_case_scoped_consultation_participants(self):
        page = BeautifulSoup("""
            <h2 id="summary">Summary</h2><h3>Consultations</h3>
            <p>In dispute WT/DS111, Japan requested to join the consultations.
            In dispute WT/DS112, Saudi Arabia, Kingdom of requested to join the consultations.
            China accepted the request of Saudi Arabia, Kingdom of to join the consultations.</p>
            <h3>Panel and Appellate Body proceedings</h3>
            <p>The United States requested to join the consultations.</p>
            """, "html.parser")
        parties, errors = join_requests(page, 112)
        self.assertEqual(errors, [])
        self.assertEqual([p["member_id"] for p in parties], ["SAU"])
        self.assertEqual(parties[0]["role"], "consultation_join_request")
        self.assertIn("accepted", parties[0]["acceptance_evidence"])

    def test_all_cases_have_valid_roles_and_provenance(self):
        self.assertEqual({c["ds_number"] for c in WTO_DISPUTES},
                         {f"DS{number}" for number in range(1, len(WTO_DISPUTES) + 1)})
        for case in WTO_DISPUTES:
            with self.subTest(case=case["ds_number"]):
                self.assertEqual(case["wto_url"], CASE.format(case["ds_number"][2:]))
                provenance = case["party_verification"]
                self.assertEqual(case["wto_url"], provenance["source_url"])
                self.assertRegex(provenance["verified_on"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertEqual(set(case["parties"]), set(ROLES))
                for entries in case["parties"].values():
                    ids = [p["member_id"] for p in entries or ()]
                    self.assertTrue(set(ids) <= MEMBERS.keys())
                    self.assertEqual(len(ids), len(set(ids)))
        for member in MEMBERS.values():
            self.assertRegex(member["arabic_name"], r"[\u0600-\u06ff]")
        for member in ["EU", "EC", "CHT", "HKG", "MAC", "FRO-WTO"]:
            self.assertIsNone(MEMBERS[member]["iso_code"])

    def test_ds454_source_and_role_search(self):
        case = self.detail("DS454")
        self.assertEqual([p["member_id"] for p in case["parties"]["complainants"]], ["JPN"])
        self.assertEqual([p["member_id"] for p in case["parties"]["respondents"]], ["CHN"])
        original = case["parties"]["original_third_parties"]
        self.assertEqual(len(original), 7)
        self.assertEqual({p["member_id"] for p in original}, {"EU", "IND", "KOR", "RUS", "SAU", "TUR", "USA"})
        self.assertIn("DS454", self.ids(third_party_id="SAU"))
        self.assertEqual(self.ids(third_party_id="SAU"), self.ids(third_party="Saudi Arabia, Kingdom of"))
        self.assertNotIn("DS454", self.ids(complainant_id="SAU"))
        self.assertNotIn("DS454", self.ids(respondent_id="SAU"))
        self.assertIn("DS454", self.ids(participant_id="SAU"))
        self.assertEqual([], case["parties"]["compliance_third_parties"])

    def test_multiple_and_or_and_exact_filters(self):
        self.assertIn("DS454", self.ids(complainant_id=["BRA", "JPN"], respondent_id="CHN",
                                       third_party_id="SAU", logic="AND"))
        self.assertNotIn("DS454", self.ids(complainant_id="BRA", third_party_id="SAU", logic="AND"))
        self.assertIn("DS454", self.ids(complainant_id="BRA", third_party_id="SAU", logic="OR"))
        self.assertEqual(set(), self.ids(third_party="Saudi"))
        self.assertEqual(set(), self.ids(respondent="Kore"))
        self.assertNotEqual(member_ids("China"), member_ids("Hong Kong, China"))
        self.assertIn("DS316", self.ids(respondent_id="FRA"))
        self.assertIn("DS484", self.ids(third_party_id="SAU"))
        self.assertNotIn("DS454", self.ids(third_party_id="EC"))
        self.assertEqual(self.ids(third_party_id="EU-EC"),
                         self.ids(third_party_id="EU") | self.ids(third_party_id="EC")
                         | self.ids(third_party_id="EU-MEMBERS"))

    def test_source_conflicts_and_null(self):
        self.assertEqual(self.detail("DS455")["complainant_list"], ["United States"])
        self.assertEqual(self.detail("DS645")["complainant_list"], ["Kazakhstan"])
        self.assertIsNone(self.detail("DS95")["parties"]["original_third_parties"])
        self.assertNotIn("DS95", self.ids(third_party_id="JPN"))
        self.assertNotIn("DS547", self.ids(third_party_id="IND"))
        self.assertIn("Chile", self.detail("DS490")["third_parties"])
        self.assertIn("Cameroon", [p["name"] for p in self.detail("DS27")["parties"]["compliance_third_parties"]])
        self.assertIn("Viet Nam", [p["name"] for p in self.detail("DS430")["parties"]["compliance_third_parties"]])

    def test_country_watch_and_export_use_the_same_roles(self):
        profile = self.client.get("/api/country/Saudi%20Arabia,%20Kingdom%20of").json
        self.assertIn("DS454", {case["ds_number"] for case in profile["as_third_party"]["cases"]})
        watch = self.client.get("/api/saudi-watch").json["disputes"]
        self.assertEqual(next(case for case in watch if case["ds_number"] == "DS454")["_sa_role"], "third_party")
        exported = json.loads(self.client.get("/api/export/json?third_party_id=SAU&per_page=999").data)
        self.assertEqual({case["ds_number"] for case in exported}, self.ids(third_party_id="SAU"))
        csv = self.client.get("/api/export/csv?third_party_id=SAU&per_page=999").get_data(as_text=True)
        self.assertIn("Compliance Third Parties", csv)
        self.assertIn("DS454", csv)

    def test_failed_sync_retains_previous_dataset(self):
        with TemporaryDirectory() as directory:
            dataset = Path(directory) / "dataset.json"
            report = Path(directory) / "report.json"
            dataset.write_bytes(b'{"cases":[{}]}')
            before = dataset.read_bytes()
            with patch("wto_party_audit.audit", return_value=(
                {"cases": []}, {"unresolved_records": {"DS454": ["HTTP 503"]}},
            )):
                with self.assertRaisesRegex(ValueError, "Dataset preserved"):
                    synchronize(dataset, report)
            self.assertEqual(dataset.read_bytes(), before)
            self.assertIn("DS454", report.read_text())
