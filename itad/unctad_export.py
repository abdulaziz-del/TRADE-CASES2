"""Read the saved UNCTAD IIA results table as inert data, without network access."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from bs4 import BeautifulSoup
from wto_members import member_ids, name_key

BASE = "https://investmentpolicy.unctad.org/international-investment-agreements/"
TREATY = re.compile(re.escape(BASE) + r"treaties/([a-z-]+)/(\d+)/[a-zA-Z0-9%._~-]+")
PARTY = re.compile(re.escape(BASE) + r"(countries|groupings)/(\d+)/[^/?#]+")
DOCUMENT = re.compile(re.escape(BASE) + r"treaty-files/\d+/download")
STATUS = {"In force":"in-force", "Signed (not in force)":"signed", "Terminated":"terminated",
          "In negotiation":"under-negotiation"}
TYPES = {"BITs":("bilateral-investment-treaties","bit"),
         "TIPs":("treaties-with-investment-provisions","investment-provisions")}
ALIASES = {"eu (european union)":"EU","ec (european communities)":"EC",
           "lao people's democratic republic":"LAO","the gambia":"GMB"}


def parse(content, checked):
    if len(content) > 16_000_000:
        raise ValueError("Saved page exceeds 16 MB")
    soup = BeautifulSoup(content,"lxml")
    digest = sha256(content).hexdigest()
    records = {}
    fields = ("Full title","Short title","Type","Status","Parties","Date of signature",
              "Date of entry into force","Termination date","Text")
    for row in soup.select("tr"):
        if not row.select_one('td[data-label="Short title"]'):
            continue
        cells = {cell.get("data-label"):cell for cell in row.find_all("td",recursive=False)}
        if any(key not in cells for key in fields):
            raise ValueError("Incomplete UNCTAD results row")
        values = {key:cells[key].get_text(" ",strip=True) for key in fields}
        link = cells["Short title"].find("a",href=True)
        url = link["href"] if link else ""
        identifier = TREATY.fullmatch(url)
        kind = TYPES.get(values["Type"])
        if not identifier or not kind or kind[0] != identifier[1] or not values["Short title"]:
            raise ValueError("Missing or inconsistent UNCTAD treaty identity")
        key = "UNCTAD-" + identifier[2]
        if key in records:
            raise ValueError(f"Duplicate treaty ID: {key}")
        parties = {}
        for anchor in cells["Parties"].select("a[href]"):
            source = anchor["href"]
            match = PARTY.fullmatch(source)
            name = anchor.get_text(" ",strip=True)
            if not match or not name:
                raise ValueError(f"Invalid party reference: {key}")
            ids = member_ids(name)
            if name_key(name) in ALIASES:
                party = ALIASES[name_key(name)]
            elif len(ids) == 1:
                party = next(iter(ids))
            else:
                party = f"IIA-{match[1]}-{match[2]}"
            parties.setdefault(party,dict(id=party, role="party as listed by UNCTAD",
                                         source_name=name, source=source))
        if not parties:
            raise ValueError(f"No parties listed: {key}")
        references = []
        for anchor in cells["Text"].select("a[href]"):
            source = anchor["href"]
            if DOCUMENT.fullmatch(source):
                references.append(dict(url=source,label=anchor.get_text(" ",strip=True)))
        force = values["Date of entry into force"]
        try:
            date = datetime.strptime(force,"%d/%m/%Y").date().isoformat()
        except ValueError:
            date = None
        records[key] = dict(
            id=key,title=values["Full title"] or values["Short title"],short_title=values["Short title"],
            title_ar=None,types=["international-investment-agreement",kind[1]],
            legal_nature="not independently verified",
            legal_status=STATUS.get(values["Status"],"not-verified"),source_status=values["Status"],
            entry_into_force=date,source=url,source_id=identifier[2],verified_on=checked,
            verification="partial",
            verification_note="Transcribed from the supplied UNCTAD IIA results page. Live record and document contents not independently checked.",
            parties=list(parties.values()),signatories=[],documents=[],provisions=[],region="not-verified",
            text_coverage="catalogue metadata only",provenance={},
            source_dates=dict(signature=values["Date of signature"],entry_into_force=force,
                              termination=values["Termination date"]),
            source_evidence=dict(format="UNCTAD IIA Navigator saved results",sha256=digest),
            document_links=references,
        )
    if not records:
        raise ValueError("No treaty records found")
    return list(records.values())


if __name__ == "__main__":
    source,target = map(Path,sys.argv[1:])
    target.write_text(json.dumps(parse(source.read_bytes(),"2026-12-10"),ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
