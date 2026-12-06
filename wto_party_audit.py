"""Audit the per-case WTO Key facts records without executing remote JavaScript."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import threading

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from wto_members import ALIASES, MEMBERS, ROLES, name_key

HOST = "https://www.wto.org"
INDEX = HOST + "/english/tratop_e/dispu_e/find_dispu_cases_e.htm"
CASE = HOST + "/english/tratop_e/dispu_e/cases_e/ds{}_e.htm"
ASSETS = {
    "cases": "/library/disputes/dispute_case_arrays_e.js",
    "dates": "/library/disputes/ds_dates_array.js",
    "arrays": "/library/disputes/dispute_arrays_e.js",
    "countries": "/library/news/news_vars_e.js",
    "renderer": "/library/disputes/dispute_code.js",
}
DEFAULT_DATA = Path(__file__).parent / "data/wto_disputes_official.json"
LOCAL = threading.local()
LABEL = r'(?:"(?:[^"\\]|\\.)*")'
# A consultation request is identifiable by its own dated or explicitly scoped
# clause. A period in "St." is part of a member name.
JOIN = re.compile(
    r"(?:^|(?<=[!?])\s+|(?<!St)\.\s+)(?P<clause>(?:[^.!?]|(?<=St)\.){1,400}?)"
    r"\s+(?:also )?requested to join (?:the |these )?(?:(?:further|supplemental) )?consultations\b", re.I
)
NAMED_CASE = re.compile(r"^In (?:the )?dispute (?:WT/)?DS(\d+),\s*", re.I)
JOIN_ACCEPTED = re.compile(
    r"accepted the requests? of (?P<names>[^.!?]{1,350}?) to join (?:the )?"
    r"(?:(?:further|supplemental) )?consultations\b", re.I
)
DATE_PREFIX = re.compile(
    r"^On (?:(?:\d{1,2}(?:\s+[A-Za-z]+)?(?:\s+and)?\s+){1,2}[A-Za-z]+"
    r"|[A-Za-z]+\s+\d{1,2})(?:\s+\d{4})?(?:\s+respectively)?[,]?\s+", re.I
)
NARRATIVE_NAMES = {**ALIASES, "china": "CHN", "korea": "KOR", "viet nam": "VNM"}
NAME_PATTERN = re.compile(
    "|".join(re.escape(name) for name in sorted(NARRATIVE_NAMES, key=len, reverse=True)), re.I
)
LIST_SEPARATOR = re.compile(r"\s*(?:,\s*(?:and\s+)?|;\s*|\band\s+)", re.I)


def session():
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
        )))
    return LOCAL.session


def fetch(url):
    result = session().get(url, timeout=(10, 30), allow_redirects=False)
    if result.status_code != 200:
        raise ValueError(f"{url} returned HTTP {result.status_code}")
    # Legacy English pages are sometimes served as ISO-8859-1 but contain
    # Windows-1252 punctuation in names such as Côte d’Ivoire.
    return re.sub(r"[\x80-\x9f]", lambda match: match[0].encode("latin-1").decode("cp1252", "replace"),
                  result.text)


def js_fields(body):
    return {key: unescape(json.loads(value)) for key, value in re.findall(
        rf"^\s*(\w+)\s*:\s*({LABEL})\s*,?\s*$", body, re.M
    )}


def js_records(text, key, indexing=r"(\d+)"):
    pattern = rf"^{key}\[{indexing}\]\s*=\s*\{{(.*?)^\}};"
    return [match.groups() for match in re.finditer(pattern, text, re.M | re.S)]


def source_rows(text, key):
    rows = js_records(text, key)
    result = {int(number): js_fields(body) for number, body in rows}
    if len(rows) != len(result) or not result:
        raise ValueError(f"Empty or duplicate official {key} records")
    return result


def source_array(text, name):
    match = re.search(rf"^{name}\s*=\s*(\[[^\n]+\]);", text, re.M)
    if not match:
        raise ValueError(f"Official naming rule missing: {name}")
    return set(json.loads(match[1]))


def named_party(member_id, source_name=None, **details):
    member = MEMBERS[member_id]
    return {"member_id": member_id, "source_name": source_name or member["source_name"],
            "name": member["english_name"], **details}


def parse_names(text):
    """Recognize whole registered names before consuming list punctuation."""
    result = []
    rest = text.strip()
    while rest:
        rest = re.sub(r"^the\s+", "", rest, flags=re.I)
        match = NAME_PATTERN.match(rest)
        if not match:
            return None
        result.append(named_party(NARRATIVE_NAMES[name_key(match[0])], match[0]))
        rest = rest[match.end():]
        if not rest.strip():
            return result
        separator = LIST_SEPARATOR.match(rest)
        if not separator:
            return None
        rest = rest[separator.end():]
    return result


def join_requests(soup, number):
    # An explicit request to join consultations is a separate role. It does not
    # imply acceptance or third-party status.
    summary = soup.find(id="summary")
    if not summary:
        return None, []
    stage = None
    found = {}
    unparsed = []
    accepted = {}
    for node in summary.find_all_next(["h2", "h3", "p"]):
        if node.name == "h2":
            break
        if node.name == "h3":
            stage = "consultations" if node.get_text(" ", strip=True).lower() == "consultations" else None
        if node.name != "p" or stage != "consultations":
            continue
        paragraph = " ".join(node.stripped_strings)
        paragraph = " ".join(paragraph.split())
        for match in JOIN.finditer(paragraph):
            clause = match["clause"].strip()
            named_case = NAMED_CASE.match(clause)
            if named_case:
                if int(named_case[1]) != number:
                    continue
                clause = clause[named_case.end():]
            clause = re.sub(r"^Subsequently,? ", "", clause, flags=re.I)
            clause = DATE_PREFIX.sub("", clause)
            clause = re.sub(r",? respectively,?$", "", clause).strip()
            parsed = parse_names(clause)
            if not parsed:
                unparsed.append(match[0].strip(" ."))
                continue
            for party in parsed:
                found.setdefault(party["member_id"], {
                    **party, "role": "consultation_join_request", "evidence": match[0].strip(" ."),
                })
        for match in JOIN_ACCEPTED.finditer(paragraph):
            for party in parse_names(match["names"]) or ():
                accepted[party["member_id"]] = match[0]
    for member_id, evidence in accepted.items():
        if member_id in found:
            found[member_id]["acceptance_evidence"] = evidence
    return list(found.values()) if found else None, unparsed


def party_codes(raw, *, compliance=False):
    if not raw:
        return []
    if compliance:
        # WTO encodes separate recourse rounds after pipes, with report suffixes
        # such as _RW2 or _RW_COL. Suffixes do not identify additional parties.
        return [code for round_value in raw.split("|")
                for code in round_value.split("_", 1)[0].split("#")]
    return raw.split("#")


def roles_for_case(number, html, row, dates, countries, ec_cases, turkey_cases, alternate=None):
    ds = f"DS{number}"
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    scripts = [script.get("src") for script in soup.find_all("script", src=True)]
    if (not re.search(rf"\b{ds}\b", title)
            or re.findall(r'\bvar\s+dsNumber\s*=\s*"(\d+)"', html) != [str(number)]
            or any(ASSETS[key] not in scripts for key in ("arrays", "dates", "renderer"))
            or not (soup.find(id="keyFactsTbl") or "showComplainant(dsNumber)" in html)):
        raise ValueError("Case URL did not return the matching WTO case page and Key facts source")
    if row["code"] != ds:
        raise ValueError("Official case array contains a mismatched case number")

    fields = {role: row[key] for role, key in zip(ROLES, ("origin", "destination", "third_party"))}
    fields["compliance_third_parties"] = dates["a21_5_3rd_parties"]
    corrections = {}
    if alternate is not None:
        if number != 455 or alternate["code"] != ds or alternate["origin"] != "USA" or alternate["destination"] != "IDN":
            raise ValueError("Unexpected alternate WTO structured data")
        corrections["alternate_structured_source"] = {
            "case_page": HOST + "/french/tratop_f/dispu_f/cases_f/ds455_f.htm",
            "discarded_english_fields": fields.copy(),
            "asset": HOST + "/library/disputes/dispute_case_arrays_f.js",
            "reason": "The English index row duplicates DS645. The French Key facts record agrees with the English case-specific complaint and panel sections.",
        }
        if "the United States requested consultations with Indonesia" not in " ".join(soup.get_text(" ", strip=True).split()):
            raise ValueError("The English DS455 consultation evidence changed")
        fields.update(complainants=alternate["origin"], respondents=alternate["destination"],
                      original_third_parties=alternate["third_party"])
        row = alternate
    paragraphs = [" ".join(node.get_text(" ", strip=True).split()) for node in soup.find_all("p")]
    if number == 490 and "OR" in party_codes(fields["original_third_parties"]):
        # OR is not a WTO member code. The panel-establishment paragraph names
        # the complete original list, including Chile (absent from the array).
        evidence = next((p for p in paragraphs if "28 September 2015" in p and
                         "Australia, Chile, China" in p and "reserved their third-party rights" in p), "")
        if not evidence:
            raise ValueError("DS490 malformed original-party entry requires review")
        corrections["original_third_parties"] = evidence
    if number == 430 and "SGPVNM" in party_codes(fields["compliance_third_parties"], compliance=True):
        evidence = next((p for p in paragraphs if "22 May 2017" in p and
                         "Singapore and Viet Nam reserved their third-party rights" in p), "")
        if not evidence:
            raise ValueError("DS430 malformed compliance-party entry requires review")
        corrections["compliance_third_parties"] = evidence

    if number == 27 and "CAM" in party_codes(fields["compliance_third_parties"], compliance=True):
        evidence = next((p for p in paragraphs if "Cameroon" in p and
                         ("compliance panel" in p or "Article 21.5" in p)), "")
        if not evidence:
            raise ValueError("DS27 malformed compliance-party entry requires review")
        corrections["compliance_third_parties"] = evidence

    parties = {}
    duplicates = 0
    for role, raw in fields.items():
        codes = party_codes(raw, compliance=role == "compliance_third_parties")
        if role in corrections:
            if number == 490:
                continue
            replacements = {"SGPVNM": ["SGP", "VNM"]} if number == 430 else {"CAM": ["CMR"]}
            codes = [code for value in codes for code in replacements.get(value, [value])]
        participants = []
        for code in codes:
            historical = (row["start_date"] < "2009/12/01" if role in ROLES[:2] else ds in ec_cases)
            old_turkey = (row["start_date"] < "2022/06/01" if role in ROLES[:2] else ds in turkey_cases)
            if code == "EEC":
                member_id = "EC" if historical else "EU"
                source_name = MEMBERS[member_id]["source_name"]
            elif code == "TUR":
                member_id, source_name = "TUR", "Turkey" if old_turkey else "Türkiye"
            elif code == "DNK" and number == 469 and role == "complainants":
                member_id, source_name = "FRO-WTO", MEMBERS["FRO-WTO"]["source_name"]
            else:
                member_id, source_name = code, countries[code]
            participants.append(named_party(member_id, source_name))
        unique = {party["member_id"]: party for party in participants}
        duplicates += len(participants) - len(unique)
        parties[role] = list(unique.values())
    if number == 490 and "original_third_parties" in corrections:
        original = re.search(r"Australia, Chile, China.*?(?= have reserved)", corrections["original_third_parties"])
        parties["original_third_parties"] = parse_names(original[0]) if original else None
        if not parties["original_third_parties"]:
            raise ValueError("DS490 original third-party paragraph changed")

    # Reconcile case-specific formal reservations that the shared Key facts
    # array misses. Never transfer reservations from another consolidated case.
    original_additions = {
        22: ("Malaysia, Sri Lanka", ("MYS",)),
        174: ("New Zealand, Norway, Chinese Taipei", ("NOR",)),
        190: ("The EC, Pakistan, Paraguay", ("EC",)),
        193: ("Australia, Canada, Ecuador, India, New Zealand, Norway, Iceland", ("AUS", "CAN", "ECU", "IND", "NZL", "NOR", "ISL", "USA")),
        199: ("Cuba, the Dominican Republic", ("CUB",)),
        269: ("Chile, China, Thailand", ("CHL",)),
        286: ("The Members which had reserved their third party rights", ("CHL",)),
        290: ("New Zealand, Norway, Chinese Taipei", ("NOR",)),
        357: ("Chile, China, the European Communities", ("CHN",)),
        358: ("Japan, Chinese Taipei and Turkey", ("TUR",)),
        359: ("Japan, Chinese Taipei and Turkey", ("TUR",)),
        365: ("Chile, China, the European Communities", ("CHN",)),
        381: ("New Zealand, Chinese Taipei and Turkey", ("CHT", "TUR")),
        504: ("Brazil, Canada, China, Ecuador", ("CAN",)),
    }
    original_ec = {221, 327, 357, 358, 359, 365, 381, 382, 384, 386}
    current = {party["member_id"]: party for party in parties["original_third_parties"]}
    if number in original_additions:
        fragment, additional_ids = original_additions[number]
        missing = set(additional_ids) - current.keys()
        if missing:
            evidence = next((p for p in paragraphs if fragment in p and "reserved" in p), None)
            if not evidence:
                raise ValueError(f"{ds}: original-panel reservation evidence changed")
            for member_id in additional_ids:
                if member_id in missing:
                    current[member_id] = named_party(member_id, "Turkey" if member_id == "TUR" else None)
            corrections["original_panel_reservation"] = evidence
    if number in original_ec and "EU" in current:
        evidence = next((p for p in paragraphs if "reserved" in p and
                         re.search(r"\b(?:EC|European Communities)\b", p)), None)
        if not evidence:
            raise ValueError(f"{ds}: original-panel historical naming evidence changed")
        del current["EU"]
        current["EC"] = named_party("EC")
        corrections["original_panel_historical_name"] = evidence
    if number == 547 and "IND" in current:
        evidence = next((p for p in paragraphs if "4 December 2018" in p and
                         "and Venezuela reserved their third-party rights" in p), None)
        if not evidence:
            raise ValueError("DS547 original-panel reservation evidence changed")
        del current["IND"]
        corrections["original_panel_role_conflict"] = evidence
    parties["original_third_parties"] = list(current.values())
    if number == 95 and set(current) == {"JPN"}:
        evidence = next((p for p in paragraphs if "Japan requested the establishment of a panel" in p
                         and "together with DS88" in p), None)
        if not evidence:
            raise ValueError("DS95 joint-panel evidence changed")
        parties["original_third_parties"] = None
        corrections["unresolved_original_third_parties"] = {
            "reason": "Key facts lists Japan, the DS95 complainant. WTO's DS88 summary identifies Japan as a third party in DS88. No independent DS95 original-panel list is identified on the DS95 page.",
            "related_source": CASE.format(88), "evidence": evidence,
        }
    if number == 639:
        # Preserve the site's collective display wording alongside the explicit
        # member codes in the underlying destination field.
        corrections["respondent_display"] = "European Union and its Member States"
    if not parties["complainants"] or not parties["respondents"]:
        raise ValueError("A required party field is empty")
    parties["other_participants"], unresolved = join_requests(soup, number)
    return parties, fields, corrections, duplicates, unresolved


def update_case(previous, number, parties, fields, corrections, verified_on):
    case = previous.copy()
    names = {role: [party["name"] for party in (parties[role] or [])] for role in ROLES}
    third = list(dict.fromkeys(names["original_third_parties"] + names["compliance_third_parties"]))
    all_parties = {party["member_id"] for role in ROLES for party in (parties[role] or [])}
    saudi = "SAU" in all_parties
    case.update(
        ds_number=f"DS{number}", wto_url=CASE.format(number), parties=parties,
        complainant="; ".join(names["complainants"]), complainant_list=names["complainants"],
        respondent="; ".join(names["respondents"]), respondent_list=names["respondents"],
        third_parties=third, parties_count=len(all_parties),
        multi_complainant=len(names["complainants"]) > 1, has_third_parties=bool(third),
        saudi_relevance="HIGH" if saudi else "LOW",
        saudi_impact="Saudi Arabia is involved in this dispute." if saudi else "",
        party_verification={"source_url": CASE.format(number), "verified_on": verified_on,
                            "structured_fields": fields, "source_notes": corrections},
    )
    return case


def atomic_json(path, payload):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        temporary = Path(stream.name)
    temporary.replace(path)


def audit(baseline, *, cache=None):
    from wto_official_importer import parse_case

    def read(url, filename):
        return (cache / filename).read_bytes().decode("cp1252", errors="replace") if cache else fetch(url)

    index = read(INDEX, "find_dispu_cases_e.html")
    assets = {name: read(HOST + path, {"countries": "news", "renderer": "code"}.get(name, name) + ".js")
              for name, path in ASSETS.items()}
    if ASSETS["arrays"] not in index or ASSETS["cases"] not in assets["arrays"]:
        raise ValueError("The official WTO search index no longer links the expected structured records")
    for marker in ("getComplainant(dsNumber)", "getRespondent(dsNumber)", "getThirdParty(dsNumber)",
                   "getA21_5ThirdParty(dsNumber)"):
        if marker not in assets["renderer"]:
            raise ValueError(f"The WTO Key facts renderer no longer contains {marker}")

    rows = source_rows(assets["cases"], "ds_array")
    dates = source_rows(assets["dates"], "ds_dates_array")
    countries = {}
    official_member_codes = set()
    for (body,) in js_records(assets["countries"], "country", r"country\.length"):
        entry = js_fields(body)
        if entry.get("code") and entry.get("name"):
            if entry.get("joindate"):
                official_member_codes.add(entry["code"])
            source = entry["name"]
            countries[entry["code"]] = source[0].upper() + source[1:]
    if official_member_codes != {m["wto_code"] for m in MEMBERS.values() if m["kind"] == "member"}:
        raise ValueError("The official WTO membership list changed; update the member registry before publishing")
    old_cases = {case["ds_number"]: case for case in baseline["cases"]}
    expected = {f"DS{number}" for number in rows}
    if (len(rows) < 500 or set(rows) != set(dates) or len(old_cases) != len(baseline["cases"])
            or not old_cases.keys() <= expected or set(rows) != set(range(1, max(rows) + 1))):
        raise ValueError("WTO index is incomplete or disagrees with the last verified dataset")
    ec_cases = source_array(assets["arrays"], "eec_exceptions")
    turkey_cases = source_array(assets["arrays"], "tur_exceptions")
    verified_on = datetime.now(timezone.utc).date().isoformat()

    french_row = None
    if rows.get(455, {}).get("title") == rows.get(645, {}).get("title"):
        french_page = read(HOST + "/french/tratop_f/dispu_f/cases_f/ds455_f.htm", "ds455_f.html")
        french_link = "/library/disputes/dispute_arrays_f.js"
        french_asset = "/library/disputes/dispute_case_arrays_f.js"
        french_index = read(HOST + french_link, "arrays-f.js")
        if french_link not in french_page or french_asset not in french_index or not re.search(
            r'\bvar\s+dsNumber\s*=\s*"455"', french_page
        ):
            raise ValueError("Could not verify the alternate WTO DS455 structured source")
        french_row = source_rows(read(HOST + french_asset, "cases-f.js"), "ds_array")[455]

    def inspect(number):
        try:
            url = CASE.format(number)
            html = read(url, f"pages/{number}.html")
            parties, fields, corrections, duplicates, unresolved = roles_for_case(
                number, html, rows[number], dates[number], countries, ec_cases, turkey_cases,
                alternate=french_row if number == 455 else None
            )
            old = old_cases.get(f"DS{number}")
            case = update_case(old or parse_case(number, html, url), number, parties, fields, corrections, verified_on)
            return number, case, duplicates, unresolved
        except (ValueError, KeyError, requests.RequestException, OSError) as exc:
            return number, None, 0, [str(exc)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(inspect, sorted(rows)))
    cases = [case for _, case, _, _ in outcomes if case]
    report = {
        "verified_on": verified_on, "official_index": INDEX, "structured_sources": ASSETS,
        "audited": len(outcomes), "verified_structured_roles": len(cases),
        "corrected_complainants": 0, "corrected_respondents": 0, "corrected_third_parties": 0,
        "corrected_source_links": 0, "duplicates_removed": sum(item[2] for item in outcomes),
        "unresolved_records": {f"DS{n}": errors for n, _, _, errors in outcomes if errors},
        "failed_case_pages": [f"DS{n}" for n, case, _, _ in outcomes if case is None],
    }
    report["source_gaps"] = {
        case["ds_number"]: case["party_verification"]["source_notes"]["unresolved_original_third_parties"]
        for case in cases if "unresolved_original_third_parties" in case["party_verification"]["source_notes"]
    }
    report["fully_verified"] = sum(
        case["ds_number"] not in report["unresolved_records"] and case["ds_number"] not in report["source_gaps"]
        for case in cases
    )
    report["unresolved_count"] = len(report["unresolved_records"].keys() | report["source_gaps"].keys())
    for case in cases:
        old = old_cases.get(case["ds_number"])
        if not old:
            continue
        for field, counter in (
            ("complainant_list", "corrected_complainants"), ("respondent", "corrected_respondents"),
            ("third_parties", "corrected_third_parties"), ("wto_url", "corrected_source_links"),
        ):
            if old.get(field) != case[field]:
                report[counter] += 1
    return {**baseline, "metadata": {**baseline["metadata"], "case_count": len(cases),
                                    "parties_verified_on": verified_on}, "cases": cases}, report


def synchronize(dataset, report_path, *, baseline=None, cache=None):
    updated, report = audit(
        json.loads((baseline or dataset).read_text(encoding="utf-8")), cache=cache
    )
    atomic_json(report_path, report)
    if report["unresolved_records"] or not updated["cases"]:
        raise ValueError(f"Dataset preserved. Unresolved WTO records: {list(report['unresolved_records'])}")
    atomic_json(dataset, updated)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="Read a separate last verified dataset")
    parser.add_argument("--cache", type=Path, help="Replay captured official sources for local diagnosis only")
    args = parser.parse_args()
    try:
        report = synchronize(args.dataset, args.report, baseline=args.baseline, cache=args.cache)
    except (ValueError, OSError, requests.RequestException) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({key: value for key, value in report.items() if isinstance(value, int)}, indent=2))
