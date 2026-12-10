"""Read-only published agreement repository, separate from the WTO case data."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from wto_members import MEMBERS
from .research import MODES, TOPICS, topics

ROOT = Path(__file__).parent
DB = ROOT.parent / "data/itad-agreements.sqlite3"
PARTY_NAMES = json.loads((ROOT / "party_names.json").read_text(encoding="utf-8"))


def agreement_members(records):
    # Keep the source spelling and ID on each occurrence while filtering by a shared ID.
    members = {key: {field: member[field] for field in
                    ("english_name", "arabic_name", "source_name", "alternative_names", "historical_names")}
               for key, member in MEMBERS.items()}
    for record in records:
        for party in (*record["parties"], *record["signatories"]):
            original = party["id"]
            canonical = PARTY_NAMES["aliases"].get(original, original)
            if canonical != original:
                party["source_party_id"] = original
                party["id"] = canonical
            member = members.setdefault(canonical, {"english_name": party["source_name"],
                                                    "arabic_name": party["source_name"]})
            labels = member.setdefault("recorded_names", [])
            if party["source_name"] not in labels:
                labels.append(party["source_name"])
            if original == canonical and canonical not in MEMBERS:
                member.update(english_name=party["source_name"])
    for identifier, names in PARTY_NAMES["names"].items():
        if identifier in members:
            members[identifier].update(names)
    return members


def public_snapshot():
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        records = [json.loads(item) for item, in db.execute(
            "SELECT metadata FROM agreements ORDER BY id"
        )]
        report = db.execute("SELECT report FROM synchronization_logs ORDER BY id DESC LIMIT 1").fetchone()
    for record in records:
        for provision in record["provisions"]:
            provision["topics"] = topics(provision)
    return {
        "records": records, "topics": TOPICS, "ai_modes": list(MODES),
        "members": agreement_members(records),
        "coverage": json.loads(report[0]) if report else {},
    }


def link_disputes(snapshot, cases):
    # Agreement classification is a discovery link, not a verified legal finding.
    from saudi_watch import EVIDENCE
    mappings = {
        "ADA": [("DS454",0),("DS591",0),("DS606",0)],
        "GATT": [("DS544",0),("DS544",1),("DS528",0),("DS528",1)],
        "TRIPS": [("DS567",0)],
        "TBT": [("DS600",0),("DS600",1),("DS600",2)],
        "DSU": [("DS591",2)],
    }
    inventory = {case["ds_number"]: case for case in cases}
    for agreement in snapshot["records"]:
        identifier = agreement["id"]
        code = {"AG":"AA","SG":"SA","ROO":"ROA","ILP":"ILA","CVA":"CVA"}.get(identifier, identifier)
        citations = []
        for ds, index in mappings.get(identifier, []):
            if ds not in inventory:
                continue
            item = EVIDENCE["cases"][ds]["principles"][index]
            citation = EVIDENCE["sources"][item["source"]]
            citations.append({"dispute":ds, "reference":item["provision"], "status":item["status"],
                              "text":item["text"], "paragraph":item["paragraph"], "source":citation,
                              "authority":EVIDENCE["cases"][ds].get("authority", [])})
        agreement["reviewed_dispute_links"] = citations
        agreement["disputes"] = [] if identifier.startswith(("UNCTAD-","RTA-")) else [
            {"id": case["ds_number"], "url": case["wto_url"], "kind": "existing-agreement-tag"}
            for case in cases if code in case["agreement_codes"]
        ]
    return snapshot
