"""Read-only comparison for a future full I-TIP download. Does not update the repo.

Use: python -m services.audit_itip_update path/to/new-GATS.csv path/to/new-MFN.csv
Review differing source rows and the official schedules before changing the pinned snapshot.
"""
import argparse
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path

from .build_itip import SOURCE, GATS, MFN, GATS_FIELDS, MFN_FIELDS, member_index, get_member, sector_code, mfn_code


def read(path, fields, names, kind):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != fields:
            raise ValueError(f"Unexpected headers: {path}")
        rows = []
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Malformed CSV: {path}")
            member = get_member(names, row["Member"])
            if kind == "commitments":
                if row["RegimeType"] != "GATS Commitment":
                    raise ValueError("Non-GATS regime")
                code = sector_code(row["SectorCode"])
            else:
                code = mfn_code(row["Sector"])
            # Include exact wording and duplicate multiplicity, do not depend on row order.
            rows.append((member, code, *[row[f] for f in fields]))
        return Counter(rows)


def report(before_path, after_path, fields, kind):
    names = member_index()
    before = read(before_path, fields, names, kind)
    after = read(after_path, fields, names, kind)
    removed = before - after
    added = after - before
    economies = sorted({r[0] for r in removed} | {r[0] for r in added})
    return {
        "before_sha256": hashlib.sha256(before_path.read_bytes()).hexdigest(),
        "candidate_sha256": hashlib.sha256(after_path.read_bytes()).hexdigest(),
        "before_rows": sum(before.values()), "candidate_rows": sum(after.values()),
        "removed_rows": sum(removed.values()), "added_rows": sum(added.values()),
        "changed_economies": {
            m: {"removed": sum(n for r,n in removed.items() if r[0] == m),
                "added": sum(n for r,n in added.items() if r[0] == m)} for m in economies
        },
        "saudi_changed_scopes": sorted({r[1] for r in (*removed.keys(), *added.keys()) if r[0] == "SAU"}),
        "warning": "Differences in an informational export are not proof of a legal amendment. Verify source documents."
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commitments", type=Path)
    parser.add_argument("mfn", type=Path)
    args = parser.parse_args()
    result = {
        "commitments": report(SOURCE / GATS, args.commitments, GATS_FIELDS, "commitments"),
        "mfn": report(SOURCE / MFN, args.mfn, MFN_FIELDS, "mfn"),
        "writes_performed": False,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
