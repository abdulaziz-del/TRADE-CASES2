"""Refresh Saudi Watch milestone evidence after a successful WTO party audit."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from wto_party_audit import ASSETS, DEFAULT_DATA, HOST, atomic_json, fetch, source_rows

from . import HISTORY, ROOT

MILESTONES = {
    "panel_est": "إنشاء الفريق", "panel_circ": "تعميم تقرير الفريق", "app_not": "إخطار بالاستئناف",
    "ab_circ": "تعميم تقرير الاستئناف", "rpt_adopt": "اعتماد تقرير",
    "a21_5_pan_est": "إنشاء فريق امتثال", "a21_5_panel_circ": "تعميم تقرير فريق الامتثال",
    "a21_5_rpt_adopt": "اعتماد تقرير امتثال", "a22_6_circ": "تعميم قرار تحكيم المادة 22.6",
    "a25_circ": "تعميم حكم تحكيم المادة 25", "mas": "حل متفق عليه",
}


def verified_date(value, fmt):
    try:
        return datetime.strptime(value, fmt).date().isoformat()
    except (TypeError, ValueError):
        return None


def milestone_inventory(cases, dates):
    if cases.keys() != dates.keys() or not cases:
        raise ValueError("WTO milestone and case inventories differ")
    result = {}
    for number, case in sorted(cases.items()):
        ds = f"DS{number}"
        if case["code"] != ds:
            raise ValueError(f"WTO milestone identity mismatch: {ds}")
        start = verified_date(case["start_date"], "%Y/%m/%d")
        events = [dict(date=start, kind="initiation", code="start_date", text="طلب المشاورات", source="case")] if start else []
        for code, label in MILESTONES.items():
            raw = dates[number].get(code)
            if raw is None:
                raise ValueError(f"WTO milestone field missing: {ds}/{code}")
            day = verified_date(raw, "%d.%m.%Y")
            if day:
                events.append(dict(date=day, kind="development", code=code, text=label, source="case"))
        result[ds] = events
    return result


def changes(previous, current, history, observed_on):
    recorded = {entry["id"] for entry in history}
    for ds, events in current.items():
        previous_set = {(entry["code"], entry["date"]) for entry in previous.get(ds, [])}
        for event in events:
            if (event["code"], event["date"]) in previous_set:
                continue
            fingerprint = sha256(f"{ds}/{event['code']}/{event['date']}".encode()).hexdigest()[:16]
            if fingerprint not in recorded:
                history.append({**event, "id": fingerprint, "ds_number": ds, "observed_on": observed_on})
                recorded.add(fingerprint)
    return history


def case_changes(old, current, history, observed_on):
    previous = {case["ds_number"]: case for case in old}
    keys = ("parties", "stage", "subject", "measure_type", "agreement_codes")
    seen = {entry["id"] for entry in history}
    for case in current:
        ds = case["ds_number"]
        prior = previous.get(ds)
        changed = [key for key in keys if prior and prior.get(key) != case.get(key)]
        if not changed:
            continue
        material = {key: case.get(key) for key in changed}
        fingerprint = sha256((ds + json.dumps(material, sort_keys=True)).encode()).hexdigest()[:16]
        if fingerprint not in seen:
            history.append(dict(id=fingerprint, ds_number=ds, date=observed_on, observed_on=observed_on,
                                kind="source-update", code="verified-record-change", fields=changed,
                                source="case", text="تغيرت البيانات المصدرية؛ تاريخ الرصد لا يمثل موعد إجراء رسمي."))
            seen.add(fingerprint)
    return history


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    rows = source_rows(fetch(HOST + ASSETS["cases"]), "ds_array")
    dates = source_rows(fetch(HOST + ASSETS["dates"]), "ds_dates_array")
    if rows.get(455, {}).get("title") == rows.get(645, {}).get("title"):
        direct = fetch("https://www.wto.org/english/tratop_e/dispu_e/cases_e/ds455_e.htm")
        if "24 April 2013" not in direct or "On 10 January 2013" not in direct:
            raise ValueError("DS455 date correction requires renewed case-page verification")
        rows[455] = {**rows[455], "start_date": "2013/01/10"}
        dates[455] = {**dates[455], "panel_est": "24.04.2013"}

    current = milestone_inventory(rows, dates)
    baseline = json.loads(DEFAULT_DATA.read_text(encoding="utf-8"))
    if set(current) != {case["ds_number"] for case in baseline["cases"]}:
        raise ValueError("WTO milestone inventory does not match the verified dispute dataset")
    target = ROOT / "milestones.json"
    observed_on = datetime.now(timezone.utc).date().isoformat()
    # The first complete snapshot is the baseline rather than hundreds of
    # newly observed historical events.
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        history = json.loads(HISTORY.read_text(encoding="utf-8"))
        history = changes(previous["records"], current, history, observed_on)
        if args.previous:
            old_cases = json.loads(args.previous.read_text(encoding="utf-8"))["cases"]
            history = case_changes(old_cases, baseline["cases"], history, observed_on)
        atomic_json(HISTORY, history)
    atomic_json(target, {"verified_on": observed_on, "records": current})


if __name__ == "__main__":
    main()
