#!/usr/bin/env python3
"""
WTO official dispute case importer.
Extracts non-party metadata for newly indexed disputes. The party audit owns synchronization.
Source pattern: https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds{N}_e.htm

Design rule: do not invent legal findings or document URLs. If a field cannot be
extracted from the official page, leave it blank or generic and keep the official page URL.
"""
from __future__ import annotations
import re
from typing import Dict, List, Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_RE = re.compile(rf"\b(\d{{1,2}} (?:{MONTHS}) \d{{4}})\b")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def title_from_soup(soup: BeautifulSoup, ds: str) -> str:
    candidates = []
    for tag in ["h1", "h2", "title"]:
        for x in soup.find_all(tag):
            t = clean(x.get_text(" "))
            if t:
                candidates.append(t)
    for t in candidates:
        t = re.sub(r"^WTO\s*\|\s*", "", t, flags=re.I)
        t = re.sub(r"^Dispute settlement\s*[-–:]\s*", "", t, flags=re.I)
        t = re.sub(rf"^{ds}\s*[:\-–]\s*", "", t, flags=re.I)
        if len(t) > 8 and "dispute settlement" not in t.lower():
            return t
    return ds


def extract_doc_links(soup: BeautifulSoup, base_url: str) -> Dict[str, str]:
    links = {"wto_url": base_url, "docs_url": "", "consultations_url": "", "panel_report_url": "", "ab_report_url": ""}
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        text = clean(a.get_text(" ")).lower()
        hlow = href.lower()
        if "docs.wto.org" in hlow or "/dol2fe/" in hlow:
            if not links["docs_url"]:
                links["docs_url"] = href
            if "consult" in text or "request for consultations" in text:
                links["consultations_url"] = href
            elif "appellate" in text or "ab report" in text:
                links["ab_report_url"] = href
            elif "panel" in text and "report" in text:
                links["panel_report_url"] = href
    return links


def extract_agreements(text: str) -> List[str]:
    found = []
    up = text.upper()
    for code in AGREEMENT_CODES:
        token = code.upper()
        if token in up and code not in found:
            found.append(code)
    # Normalize SCM/ASCM
    if "SCM" in found and "ASCM" not in found:
        found.append("ASCM")
    return found


def infer_sector(text: str, agreements: List[str]) -> str:
    low = text.lower()
    if "services" in low or "gats" in [a.lower() for a in agreements]:
        return "Services"
    if "patent" in low or "copyright" in low or "trademark" in low or "trips" in [a.lower() for a in agreements]:
        return "Intellectual Property"
    if "steel" in low or "aluminium" in low or "aluminum" in low or "iron" in low:
        return "Metals & Mining"
    if "agricultur" in low or "sps" in [a.lower() for a in agreements] or "food" in low or "meat" in low:
        return "Agriculture & Food Safety"
    if "anti-dumping" in low or "dumping" in low:
        return "Anti-Dumping"
    if "subsid" in low or "countervailing" in low:
        return "Subsidies & Countervailing"
    if "safeguard" in low:
        return "Safeguards"
    if "tbt" in [a.lower() for a in agreements] or "technical regulation" in low or "standard" in low:
        return "Standards & TBT"
    return "Other"


def infer_measure_type(text: str) -> str:
    low = text.lower()
    if "anti-dumping" in low or "dumping" in low:
        return "Anti-Dumping Measure"
    if "countervailing" in low:
        return "Countervailing Duty"
    if "safeguard" in low:
        return "Safeguard Measure"
    if "subsid" in low:
        return "Subsidy Measure"
    if "technical regulation" in low or "standard" in low:
        return "TBT Measure"
    if "sanitary" in low or "phytosanitary" in low:
        return "SPS Measure"
    if "tariff" in low or "customs" in low or "duty" in low:
        return "Tariff/Customs Measure"
    if "patent" in low or "copyright" in low or "trademark" in low:
        return "IP Measure"
    return "Trade Measure"


def parse_case(n: int, html: str, url: str) -> Dict[str, Any]:
    ds = f"DS{n}"
    soup = BeautifulSoup(html, "html.parser")
    for x in soup(["script", "style", "noscript"]):
        x.decompose()
    text = clean(soup.get_text(" "))
    title = title_from_soup(soup, ds)

    dates = DATE_RE.findall(text)
    consultation_date = dates[0] if dates else ""
    year_m = YEAR_RE.search(consultation_date or text)
    year = int(year_m.group(1)) if year_m else None

    agreements = extract_agreements(text)
    codes = []
    for a in agreements:
        code = {"Anti-Dumping":"ADA", "Safeguards":"SA", "Agriculture":"AA"}.get(a, a)
        if code not in codes:
            codes.append(code)

    status = "Unknown"
    low = text.lower()
    if "mutually agreed solution" in low:
        status = "Mutually agreed solution"
    elif "panel report" in low and "adopted" in low:
        status = "Panel/Appellate report adopted"
    elif "panel established" in low:
        status = "Panel established"
    elif "requested consultations" in low:
        status = "Consultations requested"

    links = extract_doc_links(soup, url)
    subject = ""
    # Use first paragraph that has concerning/regarding and is not too long
    for p in soup.find_all(["p", "li"]):
        pt = clean(p.get_text(" "))
        if 40 < len(pt) < 600 and ("concerning" in pt.lower() or "regarding" in pt.lower() or "measures" in pt.lower()):
            subject = pt
            break

    case = {
        "ds_number": ds,
        "title": title,
        "short_title": title,
        "agreements": agreements,
        "agreement_codes": codes,
        "agreement_names": {},
        "subject": subject,
        "product": "",
        "sector": infer_sector(text + " " + title, agreements),
        "year": year,
        "stage": status,
        "status": status,
        "timeline": {"consultations": consultation_date} if consultation_date else {},
        "summary_en": subject,
        "summary_ar": "",
        "request_date": consultation_date or (str(year) if year else ""),
        "keywords": [x.lower() for x in codes] + [ds.lower()],
        "source": "WTO Official DS case page",
        "measure_type": infer_measure_type(text + " " + title),
        "article_codes": [],
        "hs_range": "",
        **links,
        "has_compliance": "21.5" in text or "compliance" in low,
        "has_ab": "appellate body" in low,
    }
    return case


if __name__ == "__main__":
    raise SystemExit(
        "Use python wto_party_audit.py --report data/wto_party_audit.json "
        "to verify every official case and atomically update the dataset."
    )
