"""Load the published WTO inventory of completed accessions."""
import json

from wto_members import MEMBERS

from . import ROOT


def attach_accessions(records, sources):
    inventory = json.loads((ROOT / "wto-accessions.json").read_text(encoding="utf-8"))
    saudi = next(row for row in records if row["id"] == "WTO-SAU-ACCESSION")
    rows = inventory["records"]
    members = {item["member"] for item in rows}
    if len(members) != len(rows) or "SAU" not in members or not members <= MEMBERS.keys():
        raise ValueError("Invalid WTO accession inventory")

    for item in rows:
        member = item["member"]
        identifier = f"WTO-{member}-ACCESSION"
        url = item["url"]
        checked = inventory["checked_on"]
        if member == "SAU":
            if saudi["source"] != url or saudi["entry_into_force"] != item["date"]:
                raise ValueError("Saudi accession differs from the WTO inventory")
            row = saudi
        else:
            name = item["name"]
            title = f"WTO accession package – {name}"
            row = dict(
                id=identifier, source_id=next(link["title"] for link in item["links"] if link["kind"] == "protocol"),
                title=title, title_ar=f"ملف انضمام {MEMBERS[member]['arabic_name']} إلى منظمة التجارة العالمية",
                arabic_title_kind="editorial label", types=["accession", "protocol"],
                legal_nature="accession package", legal_status="in-force", entry_into_force=item["date"],
                source=url, verified_on=checked, verification="partial",
                parties=[dict(id=member, role="acceding member", source_name=name)], signatories=[],
                documents=[dict(id=f"{identifier}:index", title=title, url=url, sha256=item["sha256"],
                                language="en", kind="official document index", format="html", access="public")],
                provisions=[], region="not-verified", text_coverage="official inventory only", provenance={},
            )
            records.append(row)
        row["verification_note"] = "Membership date and documents are listed in the WTO completed accessions inventory."
        row["document_links"] = item["links"]
        row["accession_inventory"] = item["index_url"]
        row["provenance"].update(
            title=url, parties=item["index_url"], entry_into_force=item["index_url"],
            source_id=item["index_url"], document_links=item["index_url"],
        )

    sources["wto-accessions"] = dict(
        url=inventory["index"], inventory=len(rows), imported=len(rows), verified_on=inventory["checked_on"],
        status="Completed WTO accessions listed in the official inventory",
    )
