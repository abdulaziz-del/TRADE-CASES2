"""Normalize the WTO RTA AgreementsList HTML-for-Excel export as inert data."""
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from wto_members import member_ids, name_key

ORIGIN = "https://rtais.wto.org/"
CATALOG = ORIGIN + "UI/PublicAllRTAListAccession.aspx"
MAP_SOURCE = "https://www.wto.org/library/rta/participation_data.js"
CARD = re.compile(r"https://rtais\.wto\.org/UI/PublicShowRTAIDCard\.aspx\?rtaid=([0-9]+)")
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


def iso_date(value):
    try:
        return datetime.strptime(value, "%d-%b-%Y").date().isoformat()
    except ValueError:
        return None


def date_tokens(value):
    return tuple(re.findall(r"\d{2}-[A-Za-z]{3}-\d{4}(?:\([GS]\))?", value))


def map_cards(content):
    """Read data literals only. The legacy map is evidence for links, not current status."""
    cards = defaultdict(dict)
    for line in content.decode("utf-8-sig").splitlines():
        fields = dict(re.findall(r'\b(\w+):"([^"]*)"', line))
        url = fields.get("id_card", "").strip().replace("http://", "https://", 1)
        match = CARD.fullmatch(url)
        if not match or fields.get("code", "").strip() != match[1] or not fields.get("title"):
            continue
        dates = {fields.get(key, "").replace("/", "-") for key in ("start_date", "start_date_g", "start_date_s")}
        cards[name_key(fields["title"])][url] = dates - {""}
    if not cards:
        raise ValueError("No WTO map card entries found")
    return cards


def reconcile(previous, pages, map_content, checked):
    cards = map_cards(map_content)
    map_digest = sha256(map_content).hexdigest()
    existing = {}
    for row in previous:
        key = (name_key(row["title"]), date_tokens(row["source_dates"]["signature"]))
        if key in existing:
            raise ValueError(f"Ambiguous existing WTO agreement: {row['title']}")
        existing[key] = row
    published = []
    seen = set()
    totals = set()
    for filename, content in pages:
        soup = BeautifulSoup(content, "lxml", from_encoding="utf-8")
        grid = soup.find("table", id="ContentPlaceHolder1_UCNested_grdRTAList")
        count = soup.find(id="ContentPlaceHolder1_UCNested_lblCount")
        form = grid.find_parent("form") if grid else None
        declared = re.fullmatch(r"Result\(s\) found \((\d+)\)", count.get_text(strip=True)) if count else None
        if form is None or form.get("action") != CATALOG or not declared:
            raise ValueError(f"Invalid saved WTO list: {filename}")
        totals.add(int(declared[1]))
        rows = grid.find_all("tr", recursive=False) or grid.tbody.find_all("tr", recursive=False)
        if tuple(cell.get_text(" ", strip=True) for cell in rows[0].find_all("th")) != HEADERS[:8]:
            raise ValueError(f"Unexpected saved WTO list headings: {filename}")
        digest = sha256(content).hexdigest()
        for index, row in enumerate(rows[1:-1], 1):
            cells = row.find_all("td", recursive=False)
            if len(cells) != 8:
                raise ValueError(f"Malformed WTO list row {index}: {filename}")
            title, coverage, kind, signed, notified, basis, force, status = [
                cell.get_text(" / " if column in (3, 4, 6) else " ", strip=True)
                for column, cell in enumerate(cells)
            ]
            key = (name_key(title), date_tokens(signed))
            if not title or key in seen:
                raise ValueError(f"Blank or duplicate saved WTO agreement: {title}")
            seen.add(key)
            old = existing.get(key, {})
            is_accession = " - Accession of " in title or title.endswith(" Enlargement")
            types = ["rta", *(TYPES[value.strip()] for value in kind.split("&"))]
            dates = {iso_date(token.split("(")[0]) for token in date_tokens(force)} - {None}
            eligible = [url for url, start_dates in cards.get(key[0], {}).items() if dates & start_dates]
            source, source_id = (eligible[0], CARD.fullmatch(eligible[0])[1]) if len(eligible) == 1 else (None, None)
            evidence = {"filename": filename, "sha256": digest, "row": index, "format": "WTO RTA saved results"}
            if old:
                evidence["signatories_export"] = old["source_evidence"]
            if source:
                evidence["card_index"] = {"url": MAP_SOURCE, "sha256": map_digest}
            published.append(dict(
                id=old.get("id") or "RTA-" + sha256(f"{key[0]}\n{signed}".encode()).hexdigest()[:16],
                title=title, title_ar=old.get("title_ar"), source=source, source_id=source_id, source_catalog=CATALOG,
                types=types + (["accession"] if is_accession else []),
                legal_nature="not independently verified", legal_status=STATUS[status], entry_into_force=iso_date(force),
                verified_on=checked, verification="partial",
                verification_note="Metadata checked against supplied WTO RTA results. Existing signatories come from the Excel export. Card links, where present, are matched to the WTO map by title and entry date; live card and treaty text not checked.",
                parties=[], signatories=old.get("signatories", []), documents=[], provisions=[], region="not-verified",
                text_coverage="metadata only", provenance={"source": MAP_SOURCE} if source else {},
                source_evidence=evidence, notification_basis=basis, coverage=coverage, source_type=kind,
                source_status=status, source_dates={"signature": signed, "notification": notified, "entry_into_force": force},
                remarks=old.get("remarks", ""),
            ))
    if totals != {len(published)} or not set(existing) <= seen or not published:
        raise ValueError("Saved WTO pages are incomplete or omit previous agreements")
    return sorted(published, key=lambda row: row["id"])


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="Original Excel export")
    parser.add_argument("target", type=Path)
    parser.add_argument("--pages", nargs="+", type=Path)
    parser.add_argument("--map", type=Path)
    parser.add_argument("--checked")
    args = parser.parse_args()
    records = parse(args.source.read_bytes())
    if args.pages:
        if not args.map or not args.checked:
            parser.error("--pages requires --map and --checked")
        records = reconcile(records, [(p.name, p.read_bytes()) for p in args.pages], args.map.read_bytes(), args.checked)
    args.target.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
