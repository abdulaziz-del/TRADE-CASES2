"""Verify and stage public WTO legal instruments in an atomic SQLite snapshot."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests

from wto_party_audit import fetch, session
from . import DB, ROOT
from wto_members import MEMBERS

HOST = "https://www.wto.org"
INDEX = HOST + "/english/docs_e/legal_e/legal_e.htm"
ACCESSION = HOST + "/english/thewto_e/acc_e/a1_arabie_saoudite_e.htm"
OTHER_SOURCES = {
    "wto-rta": "https://rtais.wto.org/",
    "unctad-iia": "https://investmentpolicy.unctad.org/international-investment-agreements",
    "wto-data": "https://data.wto.org/",
    "wto-documents": "https://docs.wto.org/",
    "icsid": "https://icsid.worldbank.org/",
    "wipo-lex": "https://www.wipo.int/wipolex/",
    "oecd": "https://www.oecd.org/",
    "eur-lex": "https://eur-lex.europa.eu/",
    "gcc": "https://www.gcc-sg.org/",
    "boe": "https://laws.boe.gov.sa/",
    "official-gazette": "https://uqn.gov.sa/",
    "gaft": "https://gaft.gov.sa/",
}
ARTICLE = re.compile(r"^Article\s+([IVXLCDM]+|\d+(?:\.\d+)*)(?:\s+(bis|ter))?\b", re.I)
NUMBER = re.compile(r"^([0-9]+(?:\.[0-9]+)*)(?:[.)])?\s+")


def clean(node):
    return " ".join(node.get_text(" ", strip=True).split())


def official_page(url):
    if urlsplit(url).hostname != "www.wto.org":
        raise ValueError("Unexpected WTO hostname")
    response = session().get(url, timeout=(10, 30), allow_redirects=False)
    if response.status_code != 200 or len(response.content) > 5_000_000:
        raise ValueError(f"HTTP {response.status_code} or oversized response")
    soup = BeautifulSoup(response.content, "lxml")
    if not soup.title or "cannot be found" in clean(soup.title).lower():
        raise ValueError("Official page is missing")
    return soup, sha256(response.content).hexdigest()


def extract_articles(soup, agreement, document, url):
    provisions = []
    part = None
    for heading in soup.select(".centerCol h1, .centerCol h2, .centerCol h3, .centerCol h4"):
        title = clean(heading)
        if re.match(r"^(PART|SECTION|CHAPTER|ANNEX|APPENDIX)\s", title, re.I):
            part = title
        match = ARTICLE.match(title)
        if not match:
            continue
        article = " ".join(filter(None, match.groups()))
        anchor = heading.get("id")
        if not anchor:
            own = heading.find("a", id=True) or heading.find("a", attrs={"name":True})
            previous = heading.find_previous_sibling()
            tag = own or (previous if previous and previous.name == "a" else None)
            if tag:
                anchor = tag.get("id") or tag.get("name")
        article_url = url + ("#" + anchor if anchor else "")
        blocks = []
        for sibling in heading.next_siblings:
            if sibling.name in {"h1", "h2", "h3", "h4", "h5", "h6", "script", "style", "hr"}:
                break
            if sibling.name in {"p","table","ol","ul","blockquote","div"}:
                text = clean(sibling)
                if text:
                    number = NUMBER.match(text)
                    blocks.append({"paragraph": number[1] if number else None, "text": text})
        if blocks:
            provisions.append(dict(id=f"{document}:{len(provisions)+1}", agreement_id=agreement, document_id=document,
                                   article=article, title=title, part=part, url=article_url,
                                   blocks=blocks, text="\n".join(block["text"] for block in blocks)))
    return provisions


def load_instrument(spec, checked):
    url = HOST + spec["index_link"]
    soup, digest = official_page(url)
    heading = next((clean(item) for item in soup.find_all("h1") if spec["identity"] in clean(item).lower()), None)
    if not heading:
        raise ValueError(f"{spec['id']}: official title did not match")
    document = dict(id=spec["id"] + ":official-en", title=heading, url=url, sha256=digest,
                    kind="official legal text", language="en", format="html", access="public")
    documents = [document]
    provisions = extract_articles(soup, spec["id"], document["id"], url)
    if spec["id"] == "GATT":
        legacy = HOST + "/english/docs_e/legal_e/gatt47_01_e.htm"
        legacy_soup, legacy_hash = official_page(legacy)
        legacy_heading = next((clean(h) for h in legacy_soup.find_all("h1")
                               if "general agreement" in clean(h).lower()), None)
        if not legacy_heading or "provisions in the General Agreement on Tariffs and Trade" not in clean(soup):
            raise ValueError("Could not verify incorporated GATT text")
        for number, filename in enumerate(("gatt47_01_e.htm","gatt47_02_e.htm","gatt47_03_e.htm"), 1):
            part_url = HOST + "/english/docs_e/legal_e/" + filename
            if number > 1 and not legacy_soup.select_one(f'a[href="{filename}"], a[href^="{filename}#"]'):
                raise ValueError("GATT continuation is not linked by the official document")
            part, part_hash = (legacy_soup,legacy_hash) if number == 1 else official_page(part_url)
            part_doc = dict(id=f"GATT:incorporated-en-{number}", title=f"{legacy_heading} – part {number}",
                            url=part_url, sha256=part_hash, kind="incorporated GATT 1947 text",
                            language="en", format="html", access="public")
            documents.append(part_doc)
            provisions.extend(extract_articles(part, "GATT", part_doc["id"], part_url))
    if spec["id"] == "TRIPS":
        full_path = "/english/docs_e/legal_e/trips_e.htm"
        if not soup.select_one(f'a[href^="{full_path}#"]'):
            raise ValueError("Amended TRIPS index no longer links the treaty text")
        trips, trips_hash = official_page(HOST + full_path)
        trips_heading = next((clean(h) for h in trips.find_all("h1")
                              if spec["identity"] in clean(h).lower()),None)
        if not trips_heading:
            raise ValueError("TRIPS continuation title mismatch")
        full_doc = dict(id="TRIPS:text-en", title=trips_heading, url=HOST+full_path, sha256=trips_hash,
                        kind="official legal text", language="en", format="html", access="public")
        documents.append(full_doc)
        provisions.extend(extract_articles(trips, "TRIPS", full_doc["id"], HOST+full_path))
    status = "not-verified"
    commencement = None
    text = clean(soup)
    if spec["id"] == "FISH" and "15 September 2025, upon entry into force" in text:
        status, commencement = "in-force", "2025-09-15"
    if spec["id"] == "TFA" and "22 February 2017" in text and "entry into force" in text.lower():
        status, commencement = "in-force", "2017-02-22"
    return dict(id=spec["id"], title=heading, title_ar=spec["arabic"], arabic_title_kind="editorial label",
                types=spec["types"], legal_nature="treaty instrument", legal_status=status, entry_into_force=commencement,
                source=url, source_id=spec["id"], verified_on=checked, verification="partial",
                verification_note="Official title and text location verified. Party-specific application and consolidated version coverage have not been audited.",
                parties=[], signatories=[], documents=documents, provisions=provisions,
                text_coverage="indexed-excerpts; use official document for complete text", region="multilateral",
                provenance={field:url for field in ("title","documents","types","provisions", *(
                    ("legal_status","entry_into_force") if commencement else ()
                ))})


def saudi_accession(checked):
    soup, digest = official_page(ACCESSION)
    text = clean(soup)
    references = ("WT/L/627","WT/ACC/SAU/61","WT/ACC/SAU/61/Add.1","WT/ACC/SAU/61/Add.2")
    if not all(reference in text for reference in references) or "11 December 2005" not in text:
        raise ValueError("Saudi accession package did not match official WTO index")
    return dict(id="WTO-SAU-ACCESSION", source_id=references[0], title="Protocol of Accession of Saudi Arabia to the WTO",
                title_ar="بروتوكول انضمام السعودية إلى منظمة التجارة العالمية", arabic_title_kind="editorial label",
                types=["accession","protocol"], legal_nature="accession protocol", legal_status="in-force",
                entry_into_force="2005-12-11", source=ACCESSION, verified_on=checked, verification="partial",
                verification_note="Member date and protocol identifiers checked against the accession package. Document Online payloads are unverified.",
                parties=[dict(id="SAU",role="acceding member",source_name="Saudi Arabia")],
                signatories=[], documents=[dict(id="WTO-SAU-ACCESSION:index", title="WTO accession package – Saudi Arabia",
                    url=ACCESSION, sha256=digest, language="en", kind="official document index", format="html", access="public")],
                provisions=[], region="Western Asia", text_coverage="official inventory only",
                references=[dict(symbol=symbol, url=ACCESSION) for symbol in references],
                provenance={key:ACCESSION for key in ("title","parties","entry_into_force","source_id","references")})


def probe(item):
    name, url = item
    try:
        with session().get(url, timeout=(5, 10), stream=True, allow_redirects=False) as response:
            return name, dict(url=url, status=f"HTTP {response.status_code}; connector not verified",
                              inventory=None, imported=0)
    except requests.RequestException as exc:
        return name, dict(url=url,status=f"Unavailable from this environment ({type(exc).__name__})",
                          inventory=None, imported=0)


def collect(checked, *, probe_alternatives=True):
    index = BeautifulSoup(fetch(INDEX), "lxml")
    available = {link["href"] for link in index.select("a[href]")}
    catalog = json.loads((ROOT / "catalog.json").read_text())
    missing = [item["id"] for item in catalog if item["index_link"] not in available]
    if missing:
        raise ValueError(f"Official index links changed: {missing}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        records = list(pool.map(lambda item: load_instrument(item, checked), catalog))
        records.append(saudi_accession(checked))
        sources = dict(pool.map(probe, OTHER_SOURCES.items())) if probe_alternatives else {}
    attach_rta_export(records, sources)
    attach_unctad_export(records, sources)
    sources["wto-legal"] = dict(url=INDEX, inventory=None, selected=len(catalog), imported=len(catalog),
                                status="Selected instrument scope; index also includes ancillary instruments")
    sources["wto-saudi-accession"] = dict(url=ACCESSION, inventory=1, imported=1, status="verified package index")
    return records, dict(verified_on=checked, sources=sources, failed_imports=0)


def attach_rta_export(records, sources):
    path = ROOT / "rta-export.json"
    if not path.exists():
        return
    from .rta_export import CARD, WTO_OVERVIEW

    imported = json.loads(path.read_text(encoding="utf-8"))
    if not imported or any(not r["id"].startswith("RTA-") or not r["source_evidence"] or
                           r["source_catalog"] != WTO_OVERVIEW or (r["source"] and
                           (not CARD.fullmatch(r["source"]) or CARD.fullmatch(r["source"])[1] != r["source_id"]
                            or not r["source_evidence"].get("verified_card")))
                           for r in imported):
        raise ValueError("Invalid normalized WTO export")
    # User-supplied WTO card URL and matching screenshot (title, signature and entry dates).
    efta_gcc = next((row for row in imported if row["id"] == "RTA-ff4e7c9e2eeec2b6"), None)
    if (efta_gcc and not efta_gcc["source"] and efta_gcc["title"] == "EFTA - GCC"
            and efta_gcc["source_dates"]["signature"] == "22-Jun-2009"
            and efta_gcc["entry_into_force"] == "2014-07-01"):
        efta_gcc.update(
            source="https://rtais.wto.org/UI/PublicShowRTAIDCard.aspx?rtaid=462",
            source_id="462",
            document_catalog="https://www.efta.int/free-trade/free-trade-agreements/gcc",
            verification_note="WTO card URL and EFTA agreement page supplied by the user. Title, signature and entry dates matched against the supplied WTO card screenshot. Live links and treaty text were not independently checked.",
        )
        efta_gcc["source_evidence"]["card_screenshot"] = {
            "agreement_name": "EFTA - GCC", "signature": "22-Jun-2009", "entry_into_force": "01-Jul-2014",
        }
    records.extend(imported)
    previous = sources.get("wto-rta", {})
    sources["wto-rta"] = {**previous, "url":WTO_OVERVIEW, "inventory":len(imported),
                          "inventory_scope":"supplied WTO results including accessions",
                          "imported":len(imported), "card_links":sum(bool(r["source"]) for r in imported),
                          "status":"Saved WTO results reconciled with Excel signatories; record links are backed by card evidence"}


def attach_unctad_export(records, sources):
    path = ROOT / "unctad-export.json"
    if not path.exists():
        return
    from .unctad_export import TREATY

    imported = json.loads(path.read_text(encoding="utf-8"))
    if not imported or any(not TREATY.fullmatch(row["source"]) or
                           row["id"] != "UNCTAD-" + row["source_id"] for row in imported):
        raise ValueError("Invalid normalized UNCTAD export")
    records.extend(imported)
    sources["unctad-iia"] = {
        "url": OTHER_SOURCES["unctad-iia"], "inventory":len(imported), "imported":len(imported),
        "status":"Supplied UNCTAD Navigator results; inventory is limited to the attached page",
    }


def publish(target, records, report, disputes=()):
    known = {row["id"] for row in records}
    docs = [doc["id"] for row in records for doc in row["documents"]]
    if not records or len(known) != len(records) or len(docs) != len(set(docs)):
        raise ValueError("Empty or duplicate WTO agreement snapshot")
    if any(party["id"] not in MEMBERS and not (
        row["id"].startswith("UNCTAD-") and re.fullmatch(r"IIA-(countries|groupings)-[0-9]+",party["id"])
    ) for row in records for party in row["parties"]):
        raise ValueError("Unrecognized WTO party ID")
    with TemporaryDirectory(dir=target.parent) as work:
        staged = Path(work) / "db.sqlite3"
        if target.exists():
            shutil.copyfile(target, staged)
        with closing(sqlite3.connect(staged)) as db:
            db.executescript((ROOT / "schema.sql").read_text())
            previous = {key: json.loads(metadata) for key, metadata in db.execute("SELECT id,metadata FROM agreements")}
            if not previous.keys() <= known:
                raise ValueError("New snapshot omits previously published instruments")
            with db:
                for row in sorted(records, key=lambda item: item["id"]):
                    id = row["id"]
                    old = previous.get(id)
                    if old and (
                        not {doc["id"] for doc in old["documents"]} <= {doc["id"] for doc in row["documents"]}
                        or len(old["provisions"]) > len(row["provisions"])
                    ):
                        raise ValueError(f"New snapshot loses previously indexed legal material for {id}")
                    document = json.dumps(row, ensure_ascii=False, sort_keys=True)
                    db.execute("INSERT INTO agreements VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                               "title=excluded.title,title_ar=excluded.title_ar,status=excluded.status,"
                               "verification=excluded.verification,metadata=excluded.metadata",
                               (id,row["title"],row["title_ar"],row["legal_status"],row["verification"],document))
                    version = sha256(json.dumps({k:v for k,v in row.items() if k != "verified_on"},sort_keys=True).encode()).hexdigest()
                    db.execute("INSERT OR IGNORE INTO agreement_versions VALUES (?,?,?,?)",
                               (id,version,row["verified_on"],document))
                    for table in ("agreement_types","agreement_parties","legal_provisions",
                                  "agreement_documents","field_provenance","agreement_dispute_links","agreement_signatories"):
                        db.execute(f"DELETE FROM {table} WHERE agreement_id = ?", (id,))
                    db.executemany("INSERT INTO agreement_types VALUES (?,?)", [(id,x) for x in row["types"]])
                    db.executemany("INSERT INTO agreement_parties VALUES (?,?,?,?)",
                                   [(id,p["id"],p["role"],p["source_name"]) for p in row["parties"]])
                    db.executemany("INSERT INTO agreement_signatories VALUES (?,?,?,?)",
                                   [(id,p["id"],p["role"],p["source_name"]) for p in row["signatories"]])
                    db.executemany("INSERT INTO agreement_documents VALUES (?,?,?,?,?,?,?)",
                                   [(d["id"],id,d["title"],d["url"],d["sha256"],d["language"],d["kind"]) for d in row["documents"]])
                    db.executemany("INSERT INTO legal_provisions VALUES (?,?,?,?,?,?,?,?)",
                                   [(p["id"],id,p["document_id"],p["part"],p["article"],None,p["text"],p["url"]) for p in row["provisions"]])
                    db.executemany("INSERT INTO field_provenance VALUES (?,?,?,?)",
                                   [(id,k,v,row["verified_on"]) for k,v in row["provenance"].items()])
                    code = {"AG":"AA","SG":"SA","ROO":"ROA","ILP":"ILA"}.get(id,id)
                    db.executemany("INSERT INTO agreement_dispute_links VALUES (?,?,?)",
                                   [(id,c["ds_number"],"existing-agreement-tag") for c in disputes if code in c["agreement_codes"]]
                                   if not id.startswith(("UNCTAD-","RTA-")) else [])
                db.execute("INSERT INTO synchronization_logs(checked_on,report) VALUES (?,?)",
                           (report["verified_on"],json.dumps(report,ensure_ascii=False,sort_keys=True)))
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Staged agreement snapshot failed SQLite integrity check")
        staged.chmod(0o644)
        staged.replace(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, default=DB)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    checked = datetime.now(timezone.utc).date().isoformat()
    try:
        records, report = collect(checked)
        disputes = json.loads((ROOT.parent / "data/wto_disputes_official.json").read_text())["cases"]
        publish(args.destination, records, report, disputes)
    except (ValueError, OSError, requests.RequestException, sqlite3.Error) as exc:
        args.report.write_text(json.dumps({"status":"failed","verified_on":checked,"error":str(exc)}))
        raise
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(f"Published staged SQLite snapshot of {len(records)} verified-source instrument records")


if __name__ == "__main__":
    main()
