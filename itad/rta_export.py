"""Normalize the WTO RTA AgreementsList HTML-for-Excel export as inert data."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

from bs4 import BeautifulSoup

from wto_members import member_ids, name_key

ORIGIN = "https://rtais.wto.org/"
HEADERS = ("RTA Name","Coverage","Type","Date of signature","Date of notification","Notification",
           "Date of entry into force","Status","Signatories","Remarks")
ALIASES = {"lao people's democratic republic":"LAO","lebanese republic":"LBN",
           "the gambia":"GMB","sao tomé and principe":"STP"}
TYPES = {"FTA":"fta","EIA":"economic-integration","CU":"customs-union","PSA":"partial-scope"}
STATUS = {"In Force":"in-force","In force for at least one Party":"partially-in-force"}


def signatory(value):
    name = name_key(value)
    ids = member_ids(value)
    identifier = next(iter(ids)) if len(ids) == 1 else ALIASES.get(name)
    return {"id":identifier or ("RTA-P-" + sha256(name.encode()).hexdigest()[:12]),
            "role":"listed signatory","source_name":value}


def parse(content):
    if len(content) > 8_000_000:
        raise ValueError("Export exceeds size limit")
    soup = BeautifulSoup(content,"lxml",from_encoding="utf-8")
    table = soup.find("table",id="grdRTAList")
    if table is None:
        raise ValueError("WTO export grid not found")
    header,*rows = table.find_all("tr")
    if tuple(cell.get_text(" ",strip=True) for cell in header.find_all("th")) != HEADERS:
        raise ValueError("Unexpected WTO RTA export headings")
    numbers = set()
    records = []
    source_hash = sha256(content).hexdigest()
    for index, row in enumerate(rows,2):
        cells = [cell.get_text(" ",strip=True) for cell in row.find_all("td",recursive=False)]
        if len(cells) != len(HEADERS):
            raise ValueError(f"Malformed RTA row {index}")
        title, coverage, kind, signed, notified, basis, force, status, names, remarks = cells
        identifier = "RTA-" + sha256(f"{name_key(title)}\n{signed}".encode()).hexdigest()[:16]
        parties = {}
        for name in names.split(";"):
            if name.strip():
                item = signatory(name.strip())
                parties.setdefault(item["id"],item)
        if not title or identifier in numbers or not parties:
            raise ValueError(f"Blank, duplicate, or party-less RTA row {index}")
        numbers.add(identifier)
        try:
            date = datetime.strptime(force,"%d-%b-%Y").date().isoformat()
        except ValueError:
            date = None
        records.append(dict(
            id=identifier,title=title,title_ar=None,types=["rta",*(TYPES[k.strip()] for k in kind.split("&"))],
            legal_nature="not independently verified",legal_status=STATUS[status],entry_into_force=date,
            source=None,source_id=None,source_catalog=ORIGIN,verified_on="2026-12-08",verification="partial",
            verification_note="Metadata transcribed from the supplied WTO RTA export. Status and signatories are as reported; treaty text and direct record link not supplied.",
            parties=[],signatories=list(parties.values()),documents=[],provisions=[],region="not-verified",
            text_coverage="metadata only",provenance={},source_evidence={"filename":"AgreementsList (2).xls",
                "sha256":source_hash,"row":index,"format":"WTO RTA HTML-for-Excel export"},
            notification_basis=basis,coverage=coverage,source_type=kind,source_status=status,
            source_dates={"signature":signed,"notification":notified,"entry_into_force":force},remarks=remarks,
        ))
    if not records:
        raise ValueError("Empty WTO RTA export")
    return records


if __name__ == "__main__":
    source,target = map(Path,sys.argv[1:])
    target.write_text(json.dumps(parse(source.read_bytes()),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
