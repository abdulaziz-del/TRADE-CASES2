"""Deterministic conversion of the official WTO/World Bank I-TIP GATS CSV exports.
No network fetching or legal interpretation. Each record keeps the original field values."""
import csv
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/services-itip"
GATS = "GATS_commitments.csv"
MFN = "GATS_mfn.csv"
SCHEMA = 1
RETRIEVED = "2026-12-17"
PORTAL = "https://itip-services-worldbank.wto.org/Search.aspx"
CATALOG = "https://data.wto.org/dataset/gats"
DOCUMENTS = "https://itip-services-worldbank.wto.org/SearchResultsDOL.aspx"
GUIDE = "https://www.wto.org/english/tratop_e/serv_e/itip_user_guide_e.htm"
GATS_FIELDS = ["Member", "RegimeType", "SectorCode", "SectorName", "Headnote", "SectorText"] + [f"{o}{i}" for o in ("MA","NT") for i in range(1,5)] + ["AdditionalCommitment", "Footnotes"]
MFN_FIELDS = ["Member","Sector","SectorText","MFNExemption","Countries","IntendedDuration","Conditions"]


def norm(x):
    return unicodedata.normalize("NFKC",x).replace("’","'").casefold().strip()


def member_index():
    registry = json.loads((ROOT/"data/wto_members.json").read_text())
    names = {}
    for m in registry:
        for name in [m["source_name"],m["english_name"],*m["alternative_names"],*m["historical_names"]]:
            names.setdefault(norm(name),set()).add(m["id"])
    names[norm("The Gambia")] = {"GMB"}
    # The source's EU-25 is a distinct scheduling scope, not the current EU or UK.
    names[norm("European Union 25")] = {"ITIP-EU25"}
    return names


def get_member(names,name):
    result=names.get(norm(name),set())
    if len(result)!=1:
        raise ValueError(f"Unmapped or ambiguous economy: {name!r}: {result}")
    return next(iter(result))


def sector_code(raw):
    raw = raw.strip()
    if raw == "Horizontal commitments": return "HORIZONTAL"
    # Spreadsheet export wraps bare numeric sector codes as ="7"; unwrap only exact pattern.
    m = re.fullmatch(r'="(1[0-2]|[1-9])"',raw)
    if m: return m.group(1)
    if re.fullmatch(r'(?:1[0-2]|[1-9])(?:\.[A-Za-z0-9]+)*',raw): return raw
    if not raw: return "UNCLASSIFIED"
    raise ValueError(f"Unexpected W/120 code: {raw!r}")


def mfn_code(raw):
    if raw == "Cross-sectoral MFN exemptions": return "HORIZONTAL"
    return sector_code(raw.strip().split(" ",1)[0])


def read_csv(name,fields):
    p=SOURCE/name
    with p.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if reader.fieldnames != fields: raise ValueError(f"Unexpected CSV schema: {name}: {reader.fieldnames}")
        rows=list(reader)
    if any(None in r or any(v is None for v in r.values()) for r in rows):
        raise ValueError(f"Malformed row in {name}")
    return rows,{"file":name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"rows":len(rows),"retrieved_on":RETRIEVED}


def build():
    names=member_index()
    raw,gm=read_csv(GATS,GATS_FIELDS)
    mfn,mm=read_csv(MFN,MFN_FIELDS)
    if len(raw)!=9103 or len(mfn)!=1165:
        raise ValueError("Snapshot row counts changed; review new export and update expected counts before importing.")
    if any(r["RegimeType"]!="GATS Commitment" for r in raw):
        raise ValueError("Non-GATS regime in commitments export; do not mix LDC waiver or applied measures.")
    commitments=[]; exemptions=[]
    # Keep exact CSV cells, including scope, headnotes and footnotes. Record row is one-based, excluding header,
    # not a PDF page or physical line (a quoted CSV field may span many lines).
    for i,r in enumerate(raw,1):
        commitments.append([get_member(names,r["Member"]),sector_code(r["SectorCode"]),i,*[r[k] for k in GATS_FIELDS]])
    for i,r in enumerate(mfn,1):
        exemptions.append([get_member(names,r["Member"]),mfn_code(r["Sector"]),i,*[r[k] for k in MFN_FIELDS]])
    g_counts=Counter(r[0] for r in commitments); m_counts=Counter(r[0] for r in exemptions)
    return {"schema_version":SCHEMA,"source":{"title":"WTO / World Bank I-TIP Services — GATS export","url":PORTAL,
           "catalog_url":CATALOG,"documents_url":DOCUMENTS,"guide_url":GUIDE,
           "retrieved_on":RETRIEVED,"selection":"All Economies, All Sectors, csv",
           "verification":"official_database_export_not_individually_checked_against_legal_schedules",
           "commitments":gm,"mfn":mm},
           "coverage":{"commitment_economies":len(g_counts),"mfn_economies":len(m_counts),
           "unclassified_commitment_rows":sum(r[1]=="UNCLASSIFIED" for r in commitments),
           "counts":{k:{"commitments":g_counts[k],"mfn":m_counts[k]} for k in sorted(set(g_counts)|set(m_counts))}},
           "commitment_fields":["member_id","w120_code","source_row",*GATS_FIELDS],
           "mfn_fields":["member_id","w120_code","source_row",*MFN_FIELDS],
           "commitments":commitments,"mfn":exemptions}


def payload():
    return json.dumps(build(),ensure_ascii=False,separators=(",",":")).encode("utf-8")


if __name__=="__main__":
    result=build()
    print(json.dumps({"source":result["source"],"coverage":{k:v for k,v in result["coverage"].items() if k!="counts"},"Saudi":result["coverage"]["counts"]["SAU"]},indent=2))
