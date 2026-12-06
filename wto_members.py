"""Shared registry and exact participant matching for WTO disputes."""
import json
from pathlib import Path
import unicodedata

REGISTRY = json.loads((Path(__file__).parent / "data/wto_members.json").read_text(encoding="utf-8"))
MEMBERS = {member["id"]: member for member in REGISTRY}
GROUPS = {"EU-EC": {"EU", "EC", "EU-MEMBERS"}}
ROLES = ("complainants", "respondents", "original_third_parties", "compliance_third_parties", "other_participants")
ROLE_FILTERS = {
    "complainant": ("complainants",),
    "respondent": ("respondents",),
    "third_party": ("original_third_parties", "compliance_third_parties"),
    "participant": ROLES,
}


def name_key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


ALIASES = {}
for member in REGISTRY:
    for label in (member["id"], member["source_name"], member["english_name"], member["arabic_name"],
                  *member["alternative_names"], *member["historical_names"]):
        previous = ALIASES.setdefault(name_key(label), member["id"])
        if previous != member["id"]:
            raise ValueError(f"Ambiguous WTO member alias: {label}")


def member_ids(value):
    if value in GROUPS:
        return GROUPS[value]
    member_id = ALIASES.get(name_key(value))
    return {member_id} if member_id else set()


def party_ids(case, roles):
    return {party["member_id"] for role in roles for party in (case.get("parties", {}).get(role) or [])}


def member_selection(params, role):
    # Repeated ID fields are the canonical search contract. Legacy single names may contain commas.
    ids = params.getlist(role + "_id")
    single = params.get(role, "")
    plural = {"third_party": "third_parties"}.get(role, role + "s")
    multiple = params.get(plural, "")
    if single:
        ids.append(single)
    if multiple:
        ids.extend(multiple.split(";"))
    return [member_ids(value) for value in ids if value.strip()]
