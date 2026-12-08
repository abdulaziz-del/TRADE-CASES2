"""Evidence-backed Saudi Watch overlay. The WTO records are read-only inputs."""
from pathlib import Path
import json
import re

from wto_members import MEMBERS

ROOT = Path(__file__).parent
EVIDENCE = json.loads((ROOT / "evidence.json").read_text(encoding="utf-8"))
METHODOLOGY = "SARI 0.1 (proposed, not validated)"
WEIGHTS = dict(participation=25, obligations=20, exposure=20, legislation=15, jurisprudence=10, regional=5, urgency=5)
GCC = {"ARE", "BHR", "KWT", "OMN", "QAT", "SAU"}
ROLE_MAP = dict(complainants="complainant", respondents="respondent",
                original_third_parties="original-third", compliance_third_parties="compliance-third",
                other_participants="procedural")
LABELS = {
    "roles": {"complainant":"طرف شاكٍ","respondent":"طرف مدعى عليه","original-third":"طرف ثالث أصلي",
              "compliance-third":"طرف ثالث في الامتثال","procedural":"مشارك إجرائي","none":"لا مشاركة مثبتة"},
    "categories": {"complainant":"السعودية طرف شاكٍ","respondent":"السعودية طرف مدعى عليه","third":"السعودية طرف ثالث",
                   "gcc":"صلة خليجية","partner":"شريك تجاري","direct":"صلة مباشرة موثقة","indirect":"صلة محتملة غير مباشرة",
                   "legal-reference":"مرجع قانوني","emerging":"مخاطر ناشئة","no-identified":"لا صلة محددة",
                   "pending":"تقييم معلّق","mandatory":"متابعة إلزامية"},
    "criteria": {"participation":"المشاركة السعودية","obligations":"الالتزامات الدولية","exposure":"الانكشاف التجاري",
                 "legislation":"التشريعات السعودية","jurisprudence":"القيمة التفسيرية","regional":"الخليج والشركاء",
                 "urgency":"التطورات الإجرائية"},
    "priority": {"critical":"حرجة","high":"عالية","medium":"متوسطة","low":"منخفضة","limited":"محدودة","pending":"تقييم معلّق"},
    "impact": {"legal":"قانوني","regulatory":"تنظيمي","export":"الصادرات","import":"الواردات","economic":"اقتصادي",
               "investment":"الاستثمار","negotiation":"المفاوضات","gcc":"خليجي","risk":"مخاطر النزاع","opportunity":"فرصة قانونية"},
    "level": {"critical":"حرج","high":"عالٍ","medium":"متوسط","low":"منخفض","none":"لا أثر محدد","insufficient":"معلومات غير كافية"},
    "direction": {"adverse":"سلبي","beneficial":"إيجابي","mixed":"مختلط","undetermined":"غير محدد"},
    "confidence": {"high":"عالية","medium":"متوسطة","low":"منخفضة","not-assessed":"غير مقيمة"},
    "verification": {"evidence-reviewed":"مراجعة بمصادر رسمية","party-record":"الأطراف موثقة؛ التحليل قيد المراجعة","source-gap":"فجوة في بيانات المصدر"},
    "authority": {"adopted-panel":"تقرير فريق معتمد","adopted-appellate":"تقرير استئناف معتمد","unadopted-panel":"تقرير فريق غير معتمد",
                  "unresolved-appeal":"استئناف غير محسوم","article25":"تحكيم المادة 25","compliance":"امتثال المادة 21.5",
                  "article22":"تحكيم المادة 22.6","settlement":"حل متفق عليه","consultations":"مشاورات",
                  "pending":"إجراءات معلقة","no-findings":"دون نتائج موضوعية","unverified":"القيمة غير متحققة"},
    "sectors": {
        "energy":"الطاقة والنفط والغاز","petrochemicals":"البتروكيماويات والكيماويات","metals":"الصلب والألمنيوم",
        "mining":"التعدين والمعادن","agriculture":"الزراعة والأمن الغذائي","health":"الأدوية والأجهزة الطبية",
        "digital":"التجارة الرقمية والبيانات","finance":"الخدمات المالية","telecom":"الاتصالات والتقنية",
        "logistics":"النقل والخدمات اللوجستية","manufacturing":"السيارات والتصنيع","renewables":"الطاقة المتجددة",
        "climate":"البيئة وتدابير المناخ","tourism":"السياحة","professional":"الخدمات المهنية",
    },
}
SECTOR_TERMS = {
    "energy": r"\b(oil|natural gas|petroleum|energy)\b", "petrochemicals": r"\b(petrochemical|ethylene|glycol|chemical)s?\b",
    "metals": r"\b(steel|alumini?um|aluminum)\b", "mining": r"\b(mining|minerals?|ores?)\b",
    "agriculture": r"\b(agricultur\w*|foods?|rice|wheat|poultry|potato\w*)\b",
    "health": r"\b(pharmaceutical\w*|medicines?|medical devices?)\b",
    "digital": r"\b(digital trade|data transfer|electronic commerce|e-commerce)\b",
    "finance": r"\b(financial services|banking|insurance services)\b",
    "telecom": r"\b(telecom\w*|information technology)\b",
    "logistics": r"\b(transit|transport\w*|logistics|shipping)\b",
    "manufacturing": r"\b(automotive|automobiles?|motor vehicles?|manufactur\w*)\b",
    "renewables": r"\b(renewable|solar|wind power|biofuels?)\b",
    "climate": r"\b(carbon|climate|environment\w*)\b", "tourism": r"\b(tourism|hotels?)\b",
    "professional": r"\b(professional services|legal services|accounting services)\b",
}
RISK_TERMS = {
    "تدابير المعالجات التجارية": r"anti.dumping|countervailing|safeguard",
    "الكربون والتدابير البيئية": r"carbon border|carbon adjustment|environmental measures",
    "الطاقة والبتروكيماويات": r"petrochemical|petroleum|renewable energy|natural gas",
    "الدعم والمحتوى المحلي": r"subsidies|local content|domestic content",
    "الأمن والمؤسسات الحكومية": r"national security|security exception|state.owned",
    "التجارة الرقمية والاستثمار": r"digital trade|data transfer|e.commerce|investment measures",
    "الجمارك والتزامات الانضمام": r"customs union|accession protocol|accession commitments",
}
# Filters use the existing classifications and the separately recorded evidence.
FACETS = {
    "roles":"دور السعودية","categories":"فئة الصلة","gcc":"عضو مجلس التعاون","partners":"الشريك التجاري",
    "agreements":"الاتفاقية (تصنيف القضية)","provisions":"النص أو المادة","principles":"المبدأ القانوني",
    "sectors":"القطاع","measures":"التدبير التجاري","laws":"التشريع السعودي","entities":"الجهة المقترحة",
    "impact":"نوع الأثر","level":"مستوى الأثر","priority":"الأولوية","stage":"المرحلة الإجرائية (السجل الأساسي)",
    "authority":"القيمة القانونية","confidence":"الثقة في التقييم","verification":"التحقق",
}
HISTORY = ROOT / "updates.json"


def assess_score(scores, weights=WEIGHTS):
    if set(weights) != set(WEIGHTS) or sum(weights.values()) != 100 or any(weight < 0 for weight in weights.values()):
        raise ValueError("SARI weights must cover all criteria and total 100")
    missing = [key for key, weight in weights.items() if weight and key not in scores]
    if any(key not in weights or not 0 <= value["value"] <= 5 or not value["reason"] or not value["source"]
           for key, value in scores.items()):
        raise ValueError("SARI criterion must carry a score, a reason and evidence")
    known = sum(entry["value"] / 5 * weights[key] for key, entry in scores.items())
    score = None if missing else round(known, 2)
    priority = next((level for threshold, level in ((80,"critical"),(60,"high"),(40,"medium"),(20,"low"),(0,"limited"))
                     if score is not None and score >= threshold), "pending")
    return dict(score=score, priority=priority, bounds=[round(known, 2), round(known + sum(weights[k] for k in missing), 2)],
                completeness=100 - sum(weights[k] for k in missing), missing=missing, breakdown=scores)


def participation(case):
    return {label: sorted({p["member_id"] for p in case["parties"].get(field) or []})
            for field, label in ROLE_MAP.items()}


def assess_case(case, reviewed, milestones=(), observed_updates=()):
    ds = case["ds_number"]
    members = participation(case)
    roles = [role for role, ids in members.items() if "SAU" in ids]
    primary = set(members["complainant"] + members["respondent"])
    formal = primary | set(members["original-third"] + members["compliance-third"])
    gcc, partners = sorted(formal & GCC), sorted(primary & set(EVIDENCE["partners"]))
    missing_role = case["parties"].get("original_third_parties") is None
    categories = {}
    def category(key, text, source="case"):
        categories[key] = dict(explanation=text, source=source)

    if "complainant" in roles:
        category("complainant","سجل WTO يحدد السعودية طرفًا شاكيًا.")
    if "respondent" in roles:
        category("respondent","سجل WTO يحدد السعودية طرفًا مدعى عليه.")
    if {"complainant","respondent"}.intersection(roles):
        category("mandatory","تُتابع القضايا التي تكون المملكة طرفًا أصليًا فيها.")
    if {"original-third","compliance-third"}.intersection(roles):
        category("third","سجل WTO يحدد مشاركة السعودية طرفًا ثالثًا؛ نوع الإجراء ظاهر في سجل الأدوار.")
    if gcc:
        category("gcc","يتضمن سجل الأطراف عضوًا أو أكثر من مجلس التعاون.")
    if partners:
        category("partner","أحد أطراف النزاع الرئيسيين ضمن أبرز مصادر أو وجهات تجارة المملكة في ملف WTO لعام 2021. هذا مؤشر سياقي.", "trade")
    for key, explanation, source in reviewed.get("relevance", []):
        category(key, explanation, source)
    if not categories and not missing_role:
        category("no-identified","لم تظهر صلة سعودية محددة في أطراف القضية أو الأدلة التحليلية المدرجة.")

    sectors = set(reviewed.get("sectors", []))
    title = case["title"]
    sectors.update(key for key, pattern in SECTOR_TERMS.items() if re.search(pattern, title, re.I))
    if case["sector"] == "Agriculture & Food Safety":
        sectors.add("agriculture")

    scores = dict(reviewed.get("scores", {}))
    if roles or not missing_role:
        value = 5 if "mandatory" in categories else 3 if "third" in categories else 1 if roles else 0
        scores["participation"] = dict(value=value, reason="تقدير أولي حسب الدور المسجل في حقول الأطراف المعتمدة.", source="case")
    other_gcc = set(gcc) - {"SAU"}
    # Independent trade profile evidence. Saudi participation is only scored above.
    if partners:
        scores["regional"] = dict(value=2, reason="أحد الأطراف الرئيسيين ضمن الشركاء المدرجين في ملف التجارة لعام 2021.", source="trade")
    elif other_gcc:
        scores["regional"] = dict(value=2, reason="مشاركة عضو خليجي آخر كما توضح حقول الأطراف.", source="case")
    sari = assess_score(scores)
    if sari["missing"]:
        category("pending","أدلة تقييم الأثر والالتزامات أو غيرها من معايير المؤشر غير مكتملة.")

    events = {(event["date"], event["kind"], event.get("code")): event for event in milestones}
    for event in reviewed.get("events", []):
        # Prefer the case-page account when both sources report the same day.
        for key in list(events):
            if key[:2] == (event["date"], event["kind"]):
                del events[key]
        events[(event["date"], event["kind"], None)] = event
    events = sorted(events.values(), key=lambda event: event["date"], reverse=True)
    initiated = next((event["date"] for event in events if event["kind"] == "initiation"), None)
    findings = reviewed.get("principles", [])
    impacts = reviewed.get("impacts", [])
    authority = reviewed.get("authority", [])
    exposure = reviewed.get("trade", [])
    mappings = reviewed.get("legal_mappings", [])
    entity_ids = []
    if roles or reviewed:
        entity_ids.append("GAFT")
    if case["sector"] == "Intellectual Property" and entity_ids:
        entity_ids.append("SAIP")
    if "agriculture" in sectors and roles:
        entity_ids.append("SFDA")
    if case["sector"] == "Standards & TBT" and entity_ids:
        entity_ids.append("SASO")
    if exposure or ds == "DS639":
        entity_ids.append("EXPORTS")

    # Candidate alerts use only the measure's stated subject and a verification
    # date; they make no claim about actual Saudi exposure.
    alerts = [{"date": day, "risk": risk, "reason": reason, "action": action, "source": source,
               "kind": next((e["kind"] for e in events if e["date"] == day), "development")}
              for day, risk, reason, action, source in reviewed.get("alerts", [])]
    risk_topics = [key for key, pattern in RISK_TERMS.items() if re.search(pattern, title, re.I)]
    if not alerts and initiated and (roles or partners and risk_topics):
        risk = "؛ ".join(risk_topics) or case["measure_type"]
        alerts.append(dict(date=initiated, risk=risk,
                           reason=("مشاركة سعودية موثقة في سجل الأطراف." if roles else
                                   "موضوع ظاهر في عنوان القضية وأحد الأطراف شريك مدرج في ملف التجارة؛ الانكشاف غير متحقق."),
                           action="تحقق من تطور القضية ونطاق التدبير قبل تقدير الأثر.", source="case", kind="initiation"))
    for update in observed_updates:
        if (roles or "emerging" in categories) and update["kind"] == "development" and not any(
            alert["date"] == update["date"] for alert in alerts
        ):
            alerts.append(dict(date=update["date"], risk=case["measure_type"], reason=update["text"],
                               action="راجع سجل القضية لتحديد الحاجة إلى المتابعة.", source="case", kind="development"))
    return dict(
        ds_number=ds, title=title, summary=reviewed.get("summary"), primary=sorted(primary), roles=roles,
        parties=members, category_evidence=categories, case_source=case["wto_url"],
        verified_on=case["party_verification"]["verified_on"],
        assessment_date=max((EVIDENCE["sources"][note[2]]["verified_on"] for note in reviewed.get("relevance", [])),
                            default=case["party_verification"]["verified_on"]),
        initial_date=initiated, developments=events,
        latest_date=max((event["date"] for event in events), default=None),
        findings=findings, impacts=impacts, legal_mappings=mappings, authority=authority,
        trade=exposure, alerts=alerts, actions=reviewed.get("actions", []), sari=sari,
        facets=dict(roles=roles or ["none"], categories=list(categories), gcc=gcc, partners=partners,
                    agreements=case["agreement_codes"],
                    provisions=sorted({*case.get("article_codes", []), *(item["provision"] for item in findings)}),
                    principles=sorted({item["principle"] for item in findings}), sectors=sorted({*sectors, case["sector"]}),
                    measures=[case["measure_type"]], laws=[item["instrument"] for item in mappings], entities=entity_ids,
                    impact=sorted({item["category"] for item in impacts}), level=sorted({item["level"] for item in impacts}),
                    priority=[sari["priority"]], stage=[case["stage"]],
                    authority=[item["kind"] for item in authority] or ["unverified"],
                    confidence=["medium" if reviewed else "not-assessed"],
                    verification=["source-gap" if missing_role else "evidence-reviewed" if reviewed else "party-record"]),
    )


def build_intelligence(cases):
    milestone_snapshot = json.loads((ROOT / "milestones.json").read_text(encoding="utf-8"))
    if set(milestone_snapshot["records"]) != {case["ds_number"] for case in cases}:
        raise ValueError("Saudi Watch milestone snapshot must match the verified dispute inventory")
    updates = json.loads(HISTORY.read_text(encoding="utf-8"))
    by_case = {}
    for update in updates:
        by_case.setdefault(update["ds_number"], []).append(update)
    rows = [
        assess_case(case, EVIDENCE["cases"].get(ds, {}), milestone_snapshot["records"][ds], by_case.get(ds, []))
        for case in sorted(cases, key=lambda value: int(value["ds_number"][2:]))
        for ds in [case["ds_number"]]
    ]
    members = {member_id: member["english_name"] for member_id, member in MEMBERS.items()}
    return dict(records=rows, methodology=METHODOLOGY, weights=WEIGHTS, labels=LABELS, facets=FACETS,
                members=members, evidence=EVIDENCE["sources"], principles=EVIDENCE["principles"],
                accession=EVIDENCE["accession"], law_review=EVIDENCE["law_review"], entities=EVIDENCE["entities"],
                updates=updates, milestones_verified_on=milestone_snapshot["verified_on"],
                metrics=dict(
                    total=len(rows),
                    alerts=sum(len(row["alerts"]) for row in rows),
                    related=sum(bool(set(row["facets"]["categories"]) - {"pending","no-identified"}) for row in rows),
                    direct=sum("direct" in row["facets"]["categories"] for row in rows),
                    saudi_participation=sum(bool(row["roles"]) for row in rows),
                    reviewed=sum(row["ds_number"] in EVIDENCE["cases"] for row in rows),
                    with_law=sum(bool(row["legal_mappings"]) for row in rows),
                    with_impact=sum(bool(row["impacts"]) for row in rows),
                    complete_impact=sum({i["category"] for i in row["impacts"] if i["level"] != "insufficient"}
                                        == LABELS["impact"].keys() for row in rows),
                    complete_sari=sum(row["sari"]["score"] is not None for row in rows),
                    pending=sum(bool(row["sari"]["missing"]) for row in rows),
                    source_gaps=sum("source-gap" in row["facets"]["verification"] for row in rows),
                    checked_evidence=len(EVIDENCE["sources"]),
                ))
