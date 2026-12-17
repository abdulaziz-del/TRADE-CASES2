import copy
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

import app
from itad import DB, public_snapshot
from itad.drafts import extract, store
from itad.research import answer, retrieve
from itad.rta_export import CARD, CATALOG, WTO_OVERVIEW, date_tokens, parse, signatory
from itad.sync import extract_articles, publish
from itad.template import HEADERS, workbook


def sample_pdf():
    stream = b"BT /F1 16 Tf 30 100 Td (Article 1 - Test PDF) Tj ET\n"
    entries = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream",
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for i, entry in enumerate(entries, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % i + entry + b"\nendobj\n"
    start = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n"
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    return pdf + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start


class ITADTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = public_snapshot()
        cls.records = {r["id"]:r for r in cls.snapshot["records"]}

    def test_integrity_and_official_sources(self):
        with sqlite3.connect(DB) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(),("ok",))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])
            count = db.execute("SELECT count(*) FROM legal_provisions").fetchone()[0]
            self.assertEqual(count,sum(len(item["provisions"]) for item in self.records.values()))
        self.assertGreater(len(self.records),20)
        self.assertEqual(self.records["WTO-SAU-ACCESSION"]["parties"][0]["id"],"SAU")
        for record in self.records.values():
            if record["id"].startswith("UNCTAD-"):
                self.assertTrue(record["source"].startswith("https://investmentpolicy.unctad.org/"))
                self.assertEqual(record["verification"],"partial")
                self.assertTrue(record["parties"])
                self.assertEqual(record["documents"],[])
                continue
            if "source_evidence" in record:
                if record["source"]:
                    self.assertEqual(CARD.fullmatch(record["source"])[1], record["source_id"])
                    evidence = record["source_evidence"]["verified_card"]
                    self.assertEqual(evidence["url"], record["source"])
                    self.assertEqual(evidence["agreement_name"], record["title"])
                    self.assertRegex(evidence["sha256"], r"^[a-f0-9]{64}$")
                    self.assertTrue(evidence["matched_dates"])
                    for field in evidence["matched_dates"]:
                        card_dates = {token.split("(")[0] for token in date_tokens(evidence[field])}
                        record_dates = {token.split("(")[0] for token in date_tokens(record["source_dates"][field])}
                        self.assertTrue(card_dates & record_dates)
                else:
                    self.assertIsNone(record["source_id"])
                for link in record.get("document_links", []):
                    self.assertTrue(link["url"].startswith("https://"))
                    self.assertIn(link["kind"], {"text", "annex", "catalog"})
                self.assertEqual(record["source_evidence"]["list_url"], CATALOG)
                self.assertEqual(record["parties"],[])
                self.assertEqual(record["documents"],[])
                self.assertEqual(record["source_catalog"], WTO_OVERVIEW)
                continue
            self.assertTrue(record["source"].startswith("https://www.wto.org/"))
            self.assertEqual(record["verification"],"partial")
            self.assertTrue(record["provenance"])
            for document in record["documents"]:
                self.assertRegex(document["sha256"],r"^[a-f0-9]{64}$")

    def test_completed_wto_accession_packages(self):
        rows = [r for r in self.records.values() if r.get("accession_inventory")]
        self.assertEqual(len(rows), 38)
        self.assertEqual(len({r["parties"][0]["id"] for r in rows}), 38)
        self.assertEqual(self.records["WTO-TLS-ACCESSION"]["entry_into_force"], "2024-08-30")
        self.assertEqual(self.records["WTO-COM-ACCESSION"]["entry_into_force"], "2024-08-21")
        for row in rows:
            self.assertEqual({link["kind"] for link in row["document_links"]},
                             {"working-party-report", "goods-schedule", "services-schedule", "protocol", "decision"})
            self.assertTrue(all(link["url"].startswith(("https://docs.wto.org/", "https://www.wto.org/"))
                                for link in row["document_links"]))

    def test_rta_cards_keep_accessions_and_export_evidence(self):
        records = [r for r in self.records.values() if r["id"].startswith("RTA-")]
        by_title = {r["title"]: r for r in records}
        self.assertEqual(len(by_title), 417)
        self.assertEqual(sum(bool(r["signatories"]) for r in records), 391)
        self.assertEqual(sum("card_index" in r["source_evidence"] for r in records), 96)
        efta_gcc = by_title["EFTA - GCC"]
        self.assertEqual(efta_gcc["source_id"], "462")
        self.assertEqual(efta_gcc["document_catalog"], "https://www.efta.int/free-trade/free-trade-agreements/gcc")
        cptpp = by_title["CPTPP - Accession of the United Kingdom"]
        self.assertIn("accession", cptpp["types"])
        self.assertEqual(cptpp["source_dates"]["signature"], "16-Jul-2023")
        self.assertEqual(cptpp["signatories"], [])
        gcc = by_title["Gulf Cooperation Council (GCC)"]
        self.assertEqual(CARD.fullmatch(gcc["source_evidence"]["card_index"]["candidate_url"])[1], "17")
        self.assertIn("SAU", {p["id"] for p in gcc["signatories"]})
        self.assertEqual(by_title["ASEAN - India"]["source_dates"]["entry_into_force"],
                         "01-Jan-2010(G) / 01-Jul-2015(S)")

    def test_extractor_keeps_qualifications_and_real_anchors(self):
        soup = BeautifulSoup('''<div class="centerCol"><h2>Part I</h2><a name="real"></a>
          <h2>Article II</h2><p>1. Each Member shall publish.</p><p>2. Except for qualifying cases.</p>
          <h2>Article III</h2><p>A different provision.</p></div>''',"html.parser")
        records = extract_articles(soup,"TEST","document","https://www.wto.org/treaty")
        self.assertEqual(records[0]["url"],"https://www.wto.org/treaty#real")
        self.assertEqual(records[0]["blocks"][1]["paragraph"],"2")
        self.assertIn("Except",records[0]["text"])
        self.assertNotIn("different",records[0]["text"])
        self.assertEqual(records[1]["url"],"https://www.wto.org/treaty")

    def test_failed_sync_does_not_replace_snapshot(self):
        with TemporaryDirectory() as directory:
            target = Path(directory)/"snapshot.sqlite"
            shutil.copyfile(DB,target)
            before = target.read_bytes()
            for records in ([], [self.records["WTO"]],[self.records["WTO"],self.records["WTO"]]):
                with self.assertRaises(ValueError):
                    publish(target,records,{"verified_on":"2026-12-08"})
                self.assertEqual(target.read_bytes(),before)

    def test_retrieval_and_citation_gate(self):
        records = list(self.records.values())
        evidence = retrieve(records,"Most-favoured-nation Article II",["GATS"])
        self.assertTrue(evidence)
        self.assertEqual(evidence[0]["article"],"II")
        self.assertTrue(all(item["agreement_id"]=="GATS" for item in evidence))
        unavailable,error = answer(records,"Article II","research",["WTO-SAU-ACCESSION"],"en",
                                   lambda *a,**k:self.fail("Should not call provider"))
        self.assertIsNone(error)
        self.assertEqual(unavailable["status"],"insufficient-evidence")
        malicious,error=answer(records,"Article II","research",["GATS"],"en",lambda *a,**k:
                               ('{"items":[{"analysis":"Example","citations":["999"]}]}',None))
        self.assertIsNone(malicious)
        self.assertIsNotNone(error)

    @unittest.skipUnless(shutil.which("pdftotext"),"Optional local Poppler tool unavailable")
    def test_local_pdf_draft_is_deduplicated_and_not_public(self):
        with TemporaryDirectory() as directory:
            private = Path(directory)
            pdf = private/"sample.pdf"
            pdf.write_bytes(sample_pdf())
            row = extract(pdf)
            self.assertIn("Article 1 - Test PDF",row["text"])
            self.assertEqual(row["status"],"pending-review")
            target=private/"draft.sqlite"
            self.assertEqual(store(target,[row,row]),1)
            self.assertEqual(store(target,[row]),0)
            pdf.write_bytes(b"Not a PDF")
            with self.assertRaises(ValueError):
                extract(pdf)
        self.assertNotIn("Test PDF",str(public_snapshot()))

    def test_private_office_extraction_ignores_relationships_and_rejects_entities(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "sample.docx"
            with ZipFile(file,"w") as archive:
                archive.writestr("word/document.xml", '<document><p><r><t>Article 1 – Draft</t></r></p></document>')
                archive.writestr("word/_rels/document.xml.rels", "https://example.invalid/untrusted")
            self.assertEqual(extract(file)["headings"], ["Article 1 – Draft"])
            sheet = Path(directory) / "sample.xlsx"
            with ZipFile(sheet,"w") as archive:
                archive.writestr("xl/sharedStrings.xml", '<sst><si><t>Agreement</t></si></sst>')
                archive.writestr("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row><c t="s"><v>0</v></c><c t="inlineStr"><is><t>Saudi Arabia</t></is></c></row></sheetData></worksheet>')
            self.assertEqual(extract(sheet)["text"], "Agreement\tSaudi Arabia")
            sheet.write_bytes(workbook())
            self.assertEqual(extract(sheet)["text"].split("\t"),list(HEADERS))
            self.assertEqual(workbook(),sheet.read_bytes())
            with ZipFile(file,"w") as archive:
                archive.writestr("word/document.xml", '<!DOCTYPE doc [<!ENTITY bad "value">]><doc/>')
            with self.assertRaisesRegex(ValueError,"entities"):
                extract(file)

    def test_supplied_export_preserves_signatories_and_reported_status(self):
        matches = [r for r in self.records.values() if r["id"].startswith("RTA-") and r["signatories"]]
        self.assertEqual(len(matches),391)
        self.assertEqual(sum(r["legal_status"]=="partially-in-force" for r in matches),7)
        gcc = next(r for r in matches if r["title"]=="Gulf Cooperation Council (GCC)")
        self.assertEqual(next(p["source_name"] for p in gcc["signatories"] if p["id"]=="SAU"),
                         "Saudi Arabia, Kingdom of")
        self.assertEqual(signatory("Hong Kong, China")["id"],"HKG")
        self.assertNotEqual(signatory("Faroe Islands")["id"],"DNK")
        with self.assertRaises(ValueError):
            parse(b"<html>not a structured WTO export</html>")

    def test_unctad_snapshot_preserves_source_identity_and_unknown_dates(self):
        rows = [r for r in self.records.values() if r["id"].startswith("UNCTAD-")]
        self.assertEqual(len(rows),3998)
        self.assertEqual(sum(any(p["id"]=="SAU" for p in r["parties"]) for r in rows),31)
        latest = self.records["UNCTAD-5302"]
        self.assertEqual(latest["source_status"], "Signed (not in force)")
        self.assertIsNone(latest["entry_into_force"])
        self.assertEqual({p["id"] for p in latest["parties"]},{"CAN","QAT"})
        self.assertEqual(latest["source_dates"]["signature"],"24/11/2026")

    def test_new_routes_and_preservation(self):
        baseline=copy.deepcopy(app.WTO_DISPUTES)
        with app.app.test_client() as client:
            result=client.get("/api/itad")
            self.assertEqual(result.status_code,200)
            self.assertTrue(any(x["reviewed_dispute_links"] for x in result.json["records"]))
            self.assertIn(b"Trade Intelligence",client.get("/").data)
            self.assertIn(b'id="sec-itad"',client.get("/").data)
            self.assertEqual(client.post("/api/ai/legal-research",json={"mode":[]}).status_code,400)
            self.assertEqual(client.post("/api/ai/legal-research",json={"question":"Test","mode":"comparison",
                                                                     "agreements":["GATS","GATS"]}).status_code,400)
            with patch.object(app,"ai_call",return_value=('{"items":[{"analysis":"Example","citations":["1"]}]}',None)):
                response=client.post("/api/ai/legal-research",json={"question":"Article II MFN","agreements":["GATS"]})
                self.assertEqual(response.status_code,200)
                citation=response.json["items"][0]["citations"][0]
                self.assertEqual(citation["article"],"II")
                self.assertTrue(citation["url"].startswith("https://www.wto.org/"))
        self.assertEqual(app.WTO_DISPUTES,baseline)
