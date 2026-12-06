"""Official WTO dataset loader for the Trade Cases Flask app.
Prevents silent fallback to old embedded data and can generate official data at startup.
"""
from __future__ import annotations
import json, os, re, subprocess, sys
from pathlib import Path
from typing import Any, Dict, List

DATA_PATH = Path(os.environ.get("WTO_OFFICIAL_DATA", "data/wto_disputes_official.json"))
AUTO_FETCH = os.environ.get("WTO_AUTO_FETCH", "1") == "1"
MIN_CASES = int(os.environ.get("WTO_MIN_CASES", "500"))

class OfficialDataMissing(RuntimeError):
    pass

def _run_importer() -> None:
    script = Path(__file__).with_name("wto_party_audit.py")
    if not script.exists():
        raise OfficialDataMissing(f"Missing importer script: {script}")
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    baseline = Path(__file__).parent / "data/wto_disputes_official.json"
    if not baseline.exists():
        raise OfficialDataMissing(f"Last verified WTO dataset is missing: {baseline}")
    cmd = [sys.executable, str(script), "--baseline", str(baseline), "--dataset", str(DATA_PATH),
           "--report", str(DATA_PATH.with_suffix(".audit.json"))]
    subprocess.check_call(cmd)

def _read_cases() -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        cases = payload.get("cases", [])
        metadata = payload.get("metadata", {})
    elif isinstance(payload, list):
        cases = payload
        metadata = {}
    else:
        cases, metadata = [], {}
    if not isinstance(cases, list):
        cases = []
    metadata = dict(metadata)
    metadata["official_data_loaded"] = True
    metadata["case_count"] = len(cases)
    metadata["path"] = str(DATA_PATH)
    return cases, metadata

def load_official_disputes(old_data: List[Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    if not DATA_PATH.exists() and AUTO_FETCH:
        _run_importer()
    if not DATA_PATH.exists():
        raise OfficialDataMissing(f"Official WTO data file is missing: {DATA_PATH}")
    cases, _ = _read_cases()
    if len(cases) < MIN_CASES:
        raise OfficialDataMissing(
            f"Official WTO dataset has only {len(cases)} cases; expected at least {MIN_CASES}. "
            "This prevents falling back to incomplete/static data."
        )
    from wto_members import MEMBERS, ROLES
    seen = set()
    case_url = "https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds{}_e.htm"
    for case in cases:
        ds = case.get("ds_number", "")
        parties = case.get("parties", {})
        provenance = case.get("party_verification", {})
        if (not re.fullmatch(r"DS[1-9][0-9]*", ds) or ds in seen or not provenance.get("verified_on")
                or case.get("wto_url") != case_url.format(ds[2:])
                or provenance.get("source_url") != case.get("wto_url")
                or not parties.get("complainants") or not parties.get("respondents")
                or set(parties) != set(ROLES)):
            raise OfficialDataMissing(f"Invalid or unverified WTO party record: {ds}")
        for role in ROLES:
            entries = parties[role]
            if entries is None and (role == "other_participants" or (
                role == "original_third_parties"
                and provenance.get("source_notes", {}).get("unresolved_original_third_parties")
            )):
                continue
            if not isinstance(entries, list):
                raise OfficialDataMissing(f"Invalid role {role}: {ds}")
            ids = [party.get("member_id") for party in entries]
            if any(member_id not in MEMBERS for member_id in ids) or len(ids) != len(set(ids)):
                raise OfficialDataMissing(f"Invalid or duplicate member in {role}: {ds}")
        seen.add(ds)
    if seen != {f"DS{number}" for number in range(1, len(cases) + 1)}:
        raise OfficialDataMissing("The WTO dataset is missing case numbers")
    return cases

def official_metadata() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"official_data_loaded": False, "path": str(DATA_PATH), "error": "file missing"}
    try:
        _, md = _read_cases()
        return md
    except Exception as exc:
        return {"official_data_loaded": False, "path": str(DATA_PATH), "error": str(exc)}
