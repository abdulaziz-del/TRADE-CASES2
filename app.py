"""
WTO Dispute Intelligence Platform — Professional Edition
=========================================================
Backend: Flask + Anthropic AI
Dataset: 210 cases — WTO One-Page Case Summaries 1995-2022 (2023 Edition)
34 fields per case | Full search, country profiles, export, AI
"""
import os, json, csv, io, re, sqlite3
from datetime import datetime
from flask import Flask, jsonify, request, Response, send_file
from flask_cors import CORS
from werkzeug.datastructures import MultiDict
from werkzeug.exceptions import RequestEntityTooLarge

from ai_quota import reserve_request
from wto_members import ALIASES, GROUPS, MEMBERS, REGISTRY, ROLE_FILTERS, member_ids, member_selection, party_ids

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

app = Flask(__name__)
AI_ORIGIN = os.environ.get("AI_ALLOWED_ORIGIN", "https://abdulaziz-del.github.io")
PAID_AI_ROUTES = {"analyze", "compare", "memo", "risk", "chat", "legal-research"}
CORS(app, resources={
    r"/api/ai/(analyze|compare|memo|risk|chat|legal-research)$": {"origins": [AI_ORIGIN]},
    r"/*": {"origins": "*"},
})
AI_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
AI_QUOTA_DB = os.environ.get("AI_QUOTA_DB", "/tmp/trade-cases2-ai.sqlite3")
AI_PER_MINUTE = int(os.environ.get("AI_PER_MINUTE", "5"))
AI_PER_DAY = int(os.environ.get("AI_PER_DAY", "50"))
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ══════════════════════════════════════════════════════════════════
# WTO AGREEMENTS
WTO_AGREEMENTS = {
    "GATT": "General Agreement on Tariffs and Trade 1994",
    "GATS": "General Agreement on Trade in Services",
    "TRIPS": "Agreement on Trade-Related Aspects of Intellectual Property Rights",
    "SPS": "Agreement on Sanitary and Phytosanitary Measures",
    "TBT": "Agreement on Technical Barriers to Trade",
    "SCM": "Agreement on Subsidies and Countervailing Measures",
    "ASCM": "Agreement on Subsidies and Countervailing Measures",
    "ADA": "Anti-Dumping Agreement (Art. VI GATT)",
    "SA": "Agreement on Safeguards",
    "AA": "Agreement on Agriculture",
    "DSU": "Dispute Settlement Understanding",
    "TRIMs": "Agreement on Trade-Related Investment Measures",
    "ATC": "Agreement on Textiles and Clothing",
    "ROA": "Agreement on Rules of Origin",
    "CVA": "Customs Valuation Agreement",
    "GPA": "Government Procurement Agreement",
    "ILA": "Import Licensing Agreement",
}


# ══════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════

# ── OFFICIAL WTO DATA OVERRIDE ──────────────────────────────────
# This replaces the old embedded/static summary dataset with official WTO
# dispute case pages. If official data cannot be loaded, the app raises an
# error instead of silently showing old/inaccurate data.
from official_data_layer import load_official_disputes, official_metadata
WTO_DISPUTES = load_official_disputes()

def find_dispute(ds):
    ds = ds.upper().strip()
    for d in WTO_DISPUTES:
        if d["ds_number"].upper() == ds:
            return d
    return None

def search_logic(params):
    if not hasattr(params, "getlist"):
        params = MultiDict(params)
    q = params.get("q","").lower()
    year = params.get("year","")
    years = params.get("years","")  # comma-separated
    agreement = params.get("agreement","")
    agreements = params.get("agreements","")
    sector = params.get("sector","")
    sectors = params.get("sectors","")
    member_filters = [
        (roles, selected)
        for role, roles in ROLE_FILTERS.items()
        if (selected := member_selection(params, role))
    ]
    status = params.get("status","")
    measure_type = params.get("measure_type","")
    saudi = params.get("saudi_relevance","")
    has_ab = params.get("has_ab","")
    has_compliance = params.get("has_compliance","")
    year_from = params.get("year_from","")
    year_to = params.get("year_to","")
    logic = params.get("logic","AND").upper()
    page = int(params.get("page",1))
    per_page = int(params.get("per_page",30))
    sort_by = params.get("sort_by","year_desc")

    # Multi-value filters
    year_list = [y.strip() for y in years.split(",") if y.strip()] if years else []
    ag_list = [a.strip().upper() for a in agreements.split(",") if a.strip()] if agreements else []
    sec_list = [s.strip().lower() for s in sectors.split(",") if s.strip()] if sectors else []

    results = []
    for d in WTO_DISPUTES:
        filters = []

        # Full text search
        if q:
            txt = " ".join([
                d.get("title",""), d.get("short_title",""), d.get("subject",""),
                d.get("product",""), d.get("sector",""), d.get("summary_en",""),
                d.get("complainant",""), d.get("respondent",""),
                d.get("measure_type",""), " ".join(d.get("agreements",[])),
                " ".join(d.get("keywords",[])), d.get("ds_number","")
            ]).lower()
            filters.append(q in txt)

        # Year filters
        if year: filters.append(str(d.get("year",""))==year)
        if year_list: filters.append(str(d.get("year","")) in year_list)
        if year_from:
            try: filters.append((d.get("year") or 0) >= int(year_from))
            except: pass
        if year_to:
            try: filters.append((d.get("year") or 9999) <= int(year_to))
            except: pass

        # Agreement filters
        if agreement:
            ags = [a.split()[0].upper() for a in d.get("agreements",[])]
            filters.append(agreement.upper() in ags or any(agreement.upper() in a.upper() for a in d.get("agreements",[])))
        if ag_list:
            d_ags = [a.split()[0].upper() for a in d.get("agreements",[])]
            filters.append(any(ag in d_ags for ag in ag_list))

        # Sector
        if sector: filters.append(sector.lower() in d.get("sector","").lower())
        if sec_list: filters.append(any(s in d.get("sector","").lower() for s in sec_list))

        for roles, selected in member_filters:
            participant_ids = party_ids(d, roles)
            filters.append(any(participant_ids & ids for ids in selected))

        # Status/Stage
        if status: filters.append(status.lower() in d.get("stage",d.get("status","")).lower())

        # Measure type
        if measure_type: filters.append(measure_type.lower() in d.get("measure_type","").lower())

        # Saudi
        if saudi: filters.append(d.get("saudi_relevance","") == saudi.upper())

        # Boolean filters
        if has_ab == "true": filters.append(d.get("has_ab") == True)
        if has_compliance == "true": filters.append(d.get("has_compliance") == True)

        # Apply logic
        if not filters:
            results.append(d)
        elif logic == "OR":
            if any(filters): results.append(d)
        else:  # AND
            if all(filters): results.append(d)

    # Sort
    def sort_key(x):
        if sort_by == "year_asc": return (x.get("year") or 0, x["ds_number"])
        if sort_by == "year_desc": return (-(x.get("year") or 0), x["ds_number"])
        if sort_by == "ds": return int(x["ds_number"].replace("DS","") or 0)
        if sort_by == "saudi": return {"HIGH":0,"MEDIUM":1,"LOW":2}.get(x.get("saudi_relevance","LOW"),3)
        if sort_by == "title": return x.get("title","")
        return (-(x.get("year") or 0), x["ds_number"])

    results.sort(key=sort_key)
    total = len(results)
    start = (page-1)*per_page
    return {
        "total": total, "page": page, "per_page": per_page,
        "pages": (total+per_page-1)//per_page,
        "disputes": results[start:start+per_page]
    }

def build_stats():
    s = {
        "total": len(WTO_DISPUTES),
        "by_year": {}, "by_sector": {}, "by_status": {},
        "by_agreement": {}, "by_complainant": {}, "by_respondent": {},
        "by_measure_type": {},
        "saudi": {"direct":0,"third_party":0,"high":0,"medium":0,"low":0},
        "has_ab": sum(1 for d in WTO_DISPUTES if d.get("has_ab")),
        "has_compliance": sum(1 for d in WTO_DISPUTES if d.get("has_compliance")),
        "multi_complainant": sum(1 for d in WTO_DISPUTES if d.get("multi_complainant")),
        "year_range": {"min": 9999, "max": 0},
        "latest": [],
    }
    for d in WTO_DISPUTES:
        y = d.get("year") or 0
        if y: s["by_year"][str(y)] = s["by_year"].get(str(y),0)+1
        if y < s["year_range"]["min"]: s["year_range"]["min"] = y
        if y > s["year_range"]["max"]: s["year_range"]["max"] = y

        sec = d.get("sector","Other")
        s["by_sector"][sec] = s["by_sector"].get(sec,0)+1

        st = d.get("stage",d.get("status",""))
        if st: s["by_status"][st] = s["by_status"].get(st,0)+1

        for code in d.get("agreement_codes",[]):
            s["by_agreement"][code] = s["by_agreement"].get(code,0)+1

        mt = d.get("measure_type","")
        if mt: s["by_measure_type"][mt] = s["by_measure_type"].get(mt,0)+1

        for role, key in (("complainants", "by_complainant"), ("respondents", "by_respondent")):
            for party in d["parties"][role]:
                name = party["name"]
                s[key][name] = s[key].get(name, 0) + 1

        if "SAU" in party_ids(d, ("complainants", "respondents")):
            s["saudi"]["direct"] += 1
        if "SAU" in party_ids(d, ROLE_FILTERS["third_party"]):
            s["saudi"]["third_party"] += 1
        rel = d.get("saudi_relevance","LOW")
        s["saudi"][rel.lower()] = s["saudi"].get(rel.lower(),0)+1

    s["latest"] = sorted(WTO_DISPUTES, key=lambda x:-(x.get("year") or 0))[:10]
    return s

def build_country_profile(country_name):
    ids = member_ids(country_name)
    matches = {
        role: [d for d in WTO_DISPUTES if party_ids(d, roles) & ids]
        for role, roles in {**ROLE_FILTERS, "other_participant": ("other_participants",)}.items()
    }
    as_complainant = matches["complainant"]
    as_respondent = matches["respondent"]
    as_third_party = matches["third_party"]
    other_participants = matches["other_participant"]

    # Opponents
    opponents_vs = {}
    for d in as_complainant:
        for party in d["parties"]["respondents"]:
            r = party["name"]
            opponents_vs[r] = opponents_vs.get(r, 0) + 1

    opponents_against = {}
    for d in as_respondent:
        for c in d.get("complainant_list",[]):
            if c: opponents_against[c] = opponents_against.get(c,0)+1

    # Sector analysis
    sectors_c = {}
    for d in as_complainant + as_respondent:
        sec = d.get("sector","Other")
        sectors_c[sec] = sectors_c.get(sec,0)+1

    # Agreement analysis
    ags_c = {}
    for d in as_complainant + as_respondent:
        for code in d.get("agreement_codes",[]):
            ags_c[code] = ags_c.get(code,0)+1

    # Measure types
    mts = {}
    for d in as_complainant + as_respondent:
        mt = d.get("measure_type","")
        if mt: mts[mt] = mts.get(mt,0)+1

    # By year
    by_year = {}
    for d in matches["participant"]:
        y = str(d.get("year",""))
        if y: by_year[y] = by_year.get(y,0)+1

    return {
        "country": MEMBERS.get(next(iter(ids)), {}).get("english_name", country_name) if len(ids) == 1 else country_name,
        "as_complainant": {"total":len(as_complainant),"cases":as_complainant},
        "as_respondent":  {"total":len(as_respondent), "cases":as_respondent},
        "as_third_party": {"total":len(as_third_party),"cases":as_third_party},
        "as_other_participant": {"total": len(other_participants), "cases": other_participants},
        "total_involvement": len(matches["participant"]),
        "active_cases": len([d for d in as_complainant+as_respondent if d.get("stage","") not in ["Completed",""]]),
        "opponents_vs": dict(sorted(opponents_vs.items(),key=lambda x:-x[1])[:10]),
        "opponents_against": dict(sorted(opponents_against.items(),key=lambda x:-x[1])[:10]),
        "by_sector": dict(sorted(sectors_c.items(),key=lambda x:-x[1])),
        "by_agreement": dict(sorted(ags_c.items(),key=lambda x:-x[1])),
        "by_measure_type": dict(sorted(mts.items(),key=lambda x:-x[1])),
        "by_year": dict(sorted(by_year.items())),
        "win_rate": None,
    }

class AIQuotaExceeded(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


@app.errorhandler(AIQuotaExceeded)
def ai_quota_exceeded(error):
    return jsonify({"error": "بلغت المنصة حد استخدام الذكاء الاصطناعي. حاول لاحقًا."}), 429, {
        "Retry-After": str(error.retry_after),
    }


@app.before_request
def validate_ai_request():
    route = request.path.removeprefix("/api/ai/")
    if request.method != "POST" or not request.path.startswith("/api/ai/") or route not in PAID_AI_ROUTES:
        return None
    if request.content_length is None or request.content_length > 24 * 1024:
        return jsonify({"error": "الطلب أكبر من الحد المسموح."}), 413
    try:
        body = request.get_json(silent=True)
    except RequestEntityTooLarge:
        return jsonify({"error": "الطلب أكبر من الحد المسموح."}), 413
    if not isinstance(body, dict):
        return jsonify({"error": "يرجى إرسال طلب JSON صالح."}), 400

    def valid_ds(value):
        return isinstance(value, str) and len(value) <= 12
    if route == "legal-research":
        from itad.research import MODES

        query, ids, mode = body.get("question"), body.get("agreements", []), body.get("mode", "research")
        valid = (
            isinstance(mode, str) and mode in MODES and isinstance(query, str) and 2 <= len(query.strip()) <= 1800
            and isinstance(ids, list) and len(ids) <= 5
            and all(isinstance(item, str) and re.fullmatch(r"[A-Z0-9-]{1,24}", item) for item in ids)
            and (mode != "comparison" or len(set(ids)) >= 2)
        )
    elif route == "compare":
        numbers = body.get("ds_numbers")
        valid = isinstance(numbers, list) and 2 <= len(numbers) <= 5 and all(map(valid_ds, numbers))
    elif route == "chat":
        messages = body.get("messages")
        valid = isinstance(messages, list) and 1 <= len(messages) <= 9 and len(messages) % 2 == 1 and all(
            isinstance(message, dict)
            and message.get("role") == ("assistant" if index % 2 else "user")
            and isinstance(message.get("content"), str)
            and 0 < len(message["content"]) <= (1600 if index % 2 else 1000)
            for index, message in enumerate(messages)
        )
    else:
        question = body.get("question", "")
        valid = valid_ds(body.get("ds_number")) and isinstance(question, str) and len(question) <= 1000
    if not valid:
        return jsonify({"error": "تحقق من بيانات الطلب وطول النص."}), 400
    return None


def ai_call(prompt, max_tokens=2000, system=None, messages=None):
    if not ANTHROPIC_API_KEY or not ANTHROPIC_AVAILABLE:
        return None, "خدمة الذكاء الاصطناعي غير مفعّلة حاليًا."
    if AI_PER_MINUTE <= 0 or AI_PER_DAY <= 0:
        return None, "خدمة الذكاء الاصطناعي غير مفعّلة حاليًا."
    try:
        retry_after = reserve_request(AI_QUOTA_DB, AI_PER_MINUTE, AI_PER_DAY)
        if retry_after:
            raise AIQuotaExceeded(retry_after)
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=22.0, max_retries=0)
        kwargs = {
            "model": AI_MODEL,
            "max_tokens": max_tokens,
            "messages": messages or [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        response = client.messages.create(**kwargs)
        text = "\n".join(block.text for block in response.content if block.type == "text")
        return (text, None) if text else (None, "لم تُرجع الخدمة إجابة نصية.")
    except (anthropic.APIError, sqlite3.Error) as error:
        app.logger.warning("AI request failed: %s", type(error).__name__)
        return None, "تعذّر الاتصال بخدمة الذكاء الاصطناعي. حاول لاحقًا."


# ══════════════════════════════════════════════════════════════════
# INDEX HTML — INJECTED BELOW
# ══════════════════════════════════════════════════════════════════
INDEX_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Trade Intelligence — International Trade Legal Intelligence Platform | منصة الذكاء القانوني للتجارة الدولية</title>
<meta name="description" content="Trade Intelligence: Trade Agreements | Disputes | Services Commitments | Negotiation Intelligence. Saudi Watch.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@300;400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
/* ══ DESIGN SYSTEM ══════════════════════════════════════════════ */
:root{
  --bg0:#040c18;--bg1:#081422;--bg2:#0d1e35;--bg3:#122340;--bg4:#172a4a;
  --b0:rgba(0,162,255,.1);--b1:rgba(0,162,255,.25);--b2:rgba(0,162,255,.45);
  --ab:#00a2ff;--ag:#c9a84c;--ae:#00e5a0;--ar:#ff4b4b;--ao:#ff8c42;--ap:#cc66ff;
  --t0:#e8f0fe;--t1:#8ba4c0;--t2:#445566;--t3:#2a3a50;
  --sg:#006c35;--r:10px;--rl:16px;
  --shadow:0 8px 32px rgba(0,0,0,.4);
  --font-ar:'IBM Plex Sans Arabic',sans-serif;
  --font-la:'Space Grotesk',sans-serif;
  --font-mo:'JetBrains Mono',monospace;
}
*{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
body{font-family:var(--font-ar);background:var(--bg0);color:var(--t0);min-height:100vh;overflow-x:hidden;direction:rtl}
body::before{content:'';position:fixed;inset:0;background:radial-gradient(ellipse 60% 35% at 15% 8%,rgba(0,100,200,.06),transparent 55%),radial-gradient(ellipse 45% 30% at 85% 85%,rgba(0,108,53,.05),transparent 55%);pointer-events:none;z-index:0}
select,select option{background:#0d1e35!important;color:#e8f0fe!important}
::-webkit-scrollbar{width:5px;height:5px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:rgba(0,162,255,.2);border-radius:3px}::-webkit-scrollbar-thumb:hover{background:rgba(0,162,255,.4)}

/* ══ LAYOUT ══ */
.app{display:flex;flex-direction:column;min-height:100vh}
header{position:sticky;top:0;z-index:200;background:rgba(4,12,24,.97);backdrop-filter:blur(20px);border-bottom:1px solid var(--b0)}
.hdr{display:flex;align-items:center;height:56px;padding:0 1.5rem;gap:1rem;max-width:1800px;margin:0 auto;width:100%}
.logo{display:flex;align-items:center;gap:10px;text-decoration:none;flex-shrink:0}
.logo-em{width:34px;height:34px;background:linear-gradient(135deg,var(--sg),var(--ab));border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:700;color:#fff;font-family:var(--font-la)}
.logo-tx{display:flex;flex-direction:column;line-height:1.15}
.logo-main{font-size:13px;font-weight:700;color:var(--t0)}
.logo-sub{font-size:9px;color:var(--ab);letter-spacing:.8px;text-transform:uppercase;font-family:var(--font-la)}
.main-nav{display:flex;gap:2px;flex:1;overflow-x:auto}
.nb{padding:5px 12px;border-radius:7px;border:1px solid transparent;background:transparent;color:var(--t1);font-family:var(--font-ar);font-size:12px;cursor:pointer;transition:all .15s;white-space:nowrap;display:flex;align-items:center;gap:4px}
.nb:hover,.nb.act{background:rgba(0,162,255,.09);border-color:var(--b1);color:var(--ab)}
.nb.sa:hover,.nb.sa.act{background:rgba(201,168,76,.09);border-color:rgba(201,168,76,.3);color:var(--ag)}
.hdr-right{display:flex;align-items:center;gap:8px;margin-right:auto;flex-shrink:0}
.ai-dot{width:6px;height:6px;background:var(--ae);border-radius:50%;animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
.status-badge{background:rgba(0,229,160,.1);border:1px solid rgba(0,229,160,.25);color:var(--ae);padding:2px 8px;border-radius:100px;font-size:10px;font-family:var(--font-la)}

/* ══ MAIN CONTENT ══ */
.content{flex:1;position:relative;z-index:1;max-width:1800px;margin:0 auto;width:100%;padding:1.5rem}
.sec{display:none}.sec.act{display:block}

/* ══ BUTTONS ══ */
.btn{padding:7px 14px;border-radius:var(--r);border:none;font-family:var(--font-ar);font-size:12px;font-weight:600;cursor:pointer;transition:all .15s;display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.btn-primary{background:var(--ab);color:#fff}.btn-primary:hover{background:#0090e0;transform:translateY(-1px)}
.btn-gold{background:var(--ag);color:#0a0a0a}.btn-gold:hover{background:#b89640;transform:translateY(-1px)}
.btn-outline{background:transparent;border:1px solid var(--b1);color:var(--ab)}.btn-outline:hover{background:rgba(0,162,255,.08)}
.btn-ghost{background:rgba(255,255,255,.04);border:1px solid var(--b0);color:var(--t1)}.btn-ghost:hover{border-color:var(--b1);color:var(--t0)}
.btn-green{background:var(--ae);color:#003020}.btn-green:hover{background:#00cc90}
.btn-danger{background:rgba(255,75,75,.1);border:1px solid rgba(255,75,75,.25);color:var(--ar)}
.btn-sm{padding:4px 10px;font-size:11px}
.btn-lg{padding:10px 20px;font-size:14px}
.btn-group{display:flex;gap:4px}
.btn-group .btn{border-radius:0}.btn-group .btn:first-child{border-radius:var(--r) 0 0 var(--r)}.btn-group .btn:last-child{border-radius:0 var(--r) var(--r) 0}
.logic-toggle{display:flex;background:rgba(255,255,255,.04);border:1px solid var(--b0);border-radius:var(--r);overflow:hidden}
.logic-toggle button{padding:5px 12px;border:none;background:transparent;color:var(--t1);font-size:11px;font-weight:700;cursor:pointer;transition:all .15s;font-family:var(--font-la)}
.logic-toggle button.act{background:var(--ab);color:#fff}

/* ══ FORMS ══ */
.input{padding:8px 12px;background:rgba(255,255,255,.04);border:1px solid var(--b0);border-radius:var(--r);color:var(--t0);font-family:var(--font-ar);font-size:13px;outline:none;transition:border-color .2s;width:100%;direction:rtl}
.input:focus{border-color:var(--ab);box-shadow:0 0 0 3px rgba(0,162,255,.08)}
.input::placeholder{color:var(--t2)}
.select{padding:7px 10px;background:#0d1e35;border:1px solid var(--b0);border-radius:var(--r);color:var(--t0);font-family:var(--font-ar);font-size:12px;outline:none;cursor:pointer;width:100%}
.select:focus{border-color:var(--ab)}
.form-label{font-size:10px;color:var(--t2);text-transform:uppercase;letter-spacing:.4px;margin-bottom:4px;display:block;font-family:var(--font-la);font-weight:600}
.form-group{display:flex;flex-direction:column;gap:4px}

/* ══ CARDS ══ */
.card{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--rl);padding:1.25rem;transition:border-color .2s}
.card:hover{border-color:var(--b1)}
.card-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:1rem;gap:8px;flex-wrap:wrap}
.card-title{font-size:13px;font-weight:700;color:var(--t1)}
.stat-card{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--rl);padding:1.25rem;text-align:center}
.stat-val{font-size:2rem;font-weight:700;font-family:var(--font-mo);background:linear-gradient(135deg,var(--ab),var(--ag));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;line-height:1;margin-bottom:6px}
.stat-label{font-size:10px;color:var(--t2);font-weight:600;text-transform:uppercase;letter-spacing:.4px}

/* ══ TAGS / BADGES ══ */
.badge{padding:2px 8px;border-radius:100px;font-size:10px;font-weight:700;font-family:var(--font-la)}
.badge-blue{background:rgba(0,162,255,.1);color:var(--ab);border:1px solid rgba(0,162,255,.25)}
.badge-gold{background:rgba(201,168,76,.12);color:var(--ag);border:1px solid rgba(201,168,76,.3)}
.badge-green{background:rgba(0,229,160,.1);color:var(--ae);border:1px solid rgba(0,229,160,.25)}
.badge-red{background:rgba(255,75,75,.1);color:var(--ar);border:1px solid rgba(255,75,75,.25)}
.badge-gray{background:rgba(255,255,255,.05);color:var(--t2);border:1px solid var(--b0)}
.badge-orange{background:rgba(255,140,66,.1);color:var(--ao);border:1px solid rgba(255,140,66,.25)}
.badge-ds{background:rgba(0,162,255,.1);border:1px solid rgba(0,162,255,.28);color:var(--ab);font-family:var(--font-mo);padding:2px 8px;border-radius:6px;font-size:11px;font-weight:600}
.ag-chip{background:rgba(0,162,255,.06);border:1px solid rgba(0,162,255,.15);color:var(--ab);padding:1px 6px;border-radius:4px;font-size:10px;font-family:var(--font-mo)}

/* ══ DISPUTE CARD ══ */
.dc{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--rl);padding:1.1rem;cursor:pointer;transition:all .2s;position:relative;overflow:hidden}
.dc::before{content:'';position:absolute;top:0;right:0;width:3px;height:100%;background:var(--ab);opacity:0;transition:opacity .2s}
.dc:hover{border-color:var(--b1);transform:translateY(-2px);box-shadow:var(--shadow)}.dc:hover::before{opacity:1}
.dc.saudi-h{border-color:rgba(201,168,76,.2)}.dc.saudi-h::before{background:var(--ag);opacity:.5}
.dc-head{display:flex;align-items:flex-start;justify-content:space-between;gap:6px;margin-bottom:8px;flex-wrap:wrap}
.dc-title{font-size:13px;font-weight:600;color:var(--t0);line-height:1.45;margin-bottom:7px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.dc-parties{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px}
.dc-comp{background:rgba(255,75,75,.1);border:1px solid rgba(255,75,75,.2);color:#ff8080;padding:2px 8px;border-radius:6px;font-size:11px}
.dc-resp{background:rgba(255,140,66,.1);border:1px solid rgba(255,140,66,.2);color:var(--ao);padding:2px 8px;border-radius:6px;font-size:11px}
.dc-ags{display:flex;gap:3px;flex-wrap:wrap;margin-bottom:6px}
.dc-foot{display:flex;align-items:center;justify-content:space-between;padding-top:8px;border-top:1px solid var(--b0);flex-wrap:wrap;gap:4px}
.dc-measure{font-size:10px;color:var(--t2);margin-top:3px;display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}

/* ══ STAGE BADGES ══ */
.stage-completed{background:rgba(255,255,255,.05);color:var(--t2);border:1px solid var(--b0)}
.stage-compliance{background:rgba(255,140,66,.1);color:var(--ao);border:1px solid rgba(255,140,66,.2)}
.stage-retaliation{background:rgba(204,102,255,.1);color:var(--ap);border:1px solid rgba(204,102,255,.2)}

/* ══ TABLE ══ */
.tbl-wrapper{overflow-x:auto;border-radius:var(--rl);border:1px solid var(--b0)}
table{width:100%;border-collapse:collapse;font-size:12px}
thead th{background:rgba(0,162,255,.06);color:var(--t1);font-weight:600;padding:9px 12px;text-align:right;font-family:var(--font-la);font-size:11px;text-transform:uppercase;letter-spacing:.3px;border-bottom:1px solid var(--b0);white-space:nowrap;cursor:pointer;user-select:none}
thead th:hover{color:var(--ab)}
thead th.sort-asc::after{content:' ↑'}
thead th.sort-desc::after{content:' ↓'}
tbody tr{border-bottom:1px solid rgba(0,162,255,.06);transition:background .15s;cursor:pointer}
tbody tr:hover{background:rgba(0,162,255,.05)}
tbody td{padding:9px 12px;color:var(--t1);vertical-align:middle}
tbody td.ds-col{font-family:var(--font-mo);color:var(--ab);font-size:11px;white-space:nowrap}
tbody td.title-col{color:var(--t0);font-weight:500;max-width:300px}
tbody td.title-col div{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
tbody td.year-col{font-family:var(--font-mo);color:var(--t2);text-align:center;white-space:nowrap}
.tbl-footer{padding:10px 16px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;border-top:1px solid var(--b0);background:rgba(0,0,0,.1)}

/* ══ PAGINATION ══ */
.pgn{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.pgn-btn{padding:4px 10px;border-radius:6px;border:1px solid var(--b0);background:transparent;color:var(--t1);font-size:11px;cursor:pointer;transition:all .15s;font-family:var(--font-mo)}
.pgn-btn:hover{border-color:var(--b1);color:var(--ab)}
.pgn-btn.act{background:var(--ab);color:#fff;border-color:var(--ab)}

/* ══ SEARCH BOX ══ */
.search-container{background:var(--bg2);border:1px solid var(--b1);border-radius:var(--rl);padding:1.25rem;margin-bottom:1.25rem;box-shadow:0 0 28px rgba(0,162,255,.1)}
.search-main{display:flex;gap:8px;margin-bottom:1rem;align-items:stretch;flex-wrap:wrap}
.search-input-wrap{flex:1;min-width:250px;position:relative}
.search-input-wrap::after{content:'🔍';position:absolute;left:12px;top:50%;transform:translateY(-50%);font-size:14px;pointer-events:none}
.search-main .input{padding-left:36px}
.filter-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin-bottom:.75rem}
.filter-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.filter-info{font-size:11px;color:var(--t2);display:flex;align-items:center;gap:5px}

/* ══ CHARTS ══ */
.chart-bar{display:flex;flex-direction:column;gap:7px}
.chart-row{display:grid;align-items:center;gap:8px}
.chart-row-3{grid-template-columns:130px 1fr 35px}
.chart-row-2{grid-template-columns:1fr 35px}
.chart-label{font-size:11px;color:var(--t1);direction:ltr;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chart-track{height:7px;background:rgba(255,255,255,.06);border-radius:100px;overflow:hidden}
.chart-fill{height:100%;border-radius:100px;background:linear-gradient(90deg,var(--ab),var(--ag));transition:width 1.2s ease}
.chart-fill-2{background:linear-gradient(90deg,var(--ae),var(--ab))}
.chart-fill-3{background:linear-gradient(90deg,var(--ag),var(--ao))}
.chart-count{font-family:var(--font-mo);font-size:11px;color:var(--t2);text-align:right}

/* ══ DONUT CHART ══ */
.donut-wrap{display:flex;align-items:center;gap:1.5rem;flex-wrap:wrap}
.donut-legend{display:flex;flex-direction:column;gap:6px;flex:1}
.donut-legend-item{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--t1)}
.donut-dot{width:8px;height:8px;border-radius:50%;flex-shrink:0}

/* ══ TIMELINE ══ */
.timeline{display:flex;flex-direction:column;gap:0}
.tl-step{display:flex;gap:12px;position:relative}
.tl-step:not(:last-child)::after{content:'';position:absolute;right:13px;top:28px;bottom:0;width:2px;background:rgba(0,162,255,.15)}
.tl-dot{width:28px;height:28px;border-radius:50%;border:2px solid var(--ab);background:rgba(0,162,255,.1);display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;color:var(--ab);flex-shrink:0;font-family:var(--font-mo)}
.tl-dot.done{background:var(--ab);color:#fff}
.tl-content{padding:4px 0 16px;flex:1}
.tl-event{font-size:13px;font-weight:600;color:var(--t0);margin-bottom:2px}
.tl-date{font-size:11px;color:var(--ae);font-family:var(--font-mo)}
.tl-art{font-size:10px;color:var(--ab);margin-top:2px;font-family:var(--font-mo)}

/* ══ CASE TABLE (PDF style) ══ */
.case-table{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:1rem}
.case-table th{background:rgba(0,162,255,.08);color:var(--ab);font-weight:700;padding:8px 12px;text-align:right;font-family:var(--font-la);font-size:10px;text-transform:uppercase;letter-spacing:.4px;border:1px solid var(--b0)}
.case-table td{padding:8px 12px;border:1px solid var(--b0);color:var(--t0);vertical-align:top;line-height:1.5;font-size:12px}
.case-table td.cell-label{color:var(--t1);font-weight:600;font-size:11px;white-space:nowrap}
.tl-inline{display:flex;flex-direction:column;gap:4px}
.tl-inline-row{display:flex;gap:8px;font-size:11px}
.tl-inline-ev{color:var(--t1);flex:1}
.tl-inline-dt{color:var(--ae);font-family:var(--font-mo);font-size:10px;white-space:nowrap}

/* ══ MODAL ══ */
.mov{display:none;position:fixed;inset:0;background:rgba(0,0,0,.88);backdrop-filter:blur(10px);z-index:1000;overflow-y:auto;padding:1.5rem;align-items:flex-start;justify-content:center}
.mov.open{display:flex}
.modal{background:var(--bg1);border:1px solid var(--b1);border-radius:var(--rl);max-width:1000px;width:100%;margin:auto;animation:mIn .25s ease;overflow:hidden}
@keyframes mIn{from{opacity:0;transform:translateY(20px)}to{opacity:1;transform:translateY(0)}}
.modal-hdr{padding:1.25rem 1.5rem;border-bottom:1px solid var(--b0);background:rgba(0,162,255,.03);display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.modal-ds{font-family:var(--font-mo);font-size:12px;color:var(--ab);margin-bottom:3px}
.modal-title{font-size:15px;font-weight:700;color:var(--t0);line-height:1.4;max-width:820px}
.modal-close{background:rgba(255,255,255,.07);border:1px solid var(--b0);color:var(--t1);width:28px;height:28px;border-radius:7px;cursor:pointer;font-size:14px;flex-shrink:0;transition:all .15s}
.modal-close:hover{background:rgba(255,75,75,.1);color:var(--ar)}
.modal-body{padding:1.5rem}
.modal-tabs{display:flex;gap:2px;border-bottom:1px solid var(--b0);overflow-x:auto;margin-bottom:1.25rem}
.mtab{padding:7px 14px;border:none;background:transparent;color:var(--t1);font-family:var(--font-ar);font-size:12px;cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-1px;transition:all .15s;white-space:nowrap}
.mtab.act{color:var(--ab);border-bottom-color:var(--ab)}
.tc{display:none}.tc.act{display:block}

/* ══ AI PANEL ══ */
.ai-panel{background:rgba(0,0,0,.18);border:1px solid var(--b0);border-radius:var(--r);padding:14px;font-size:13px;line-height:1.8;color:var(--t1);min-height:120px;white-space:pre-wrap;max-height:400px;overflow-y:auto}
.ai-loading{display:flex;align-items:center;gap:10px;color:var(--ab);padding:10px}

/* ══ COUNTRY PROFILE ══ */
.country-hdr{background:linear-gradient(135deg,rgba(0,162,255,.08),rgba(0,162,255,.04));border:1px solid var(--b1);border-radius:var(--rl);padding:1.5rem;margin-bottom:1.5rem;display:flex;align-items:center;gap:1.5rem;flex-wrap:wrap}
.country-flag{font-size:3rem;flex-shrink:0}
.country-stats-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:8px;margin-bottom:1.5rem}
.cstat{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--r);padding:10px;text-align:center;cursor:pointer;transition:all .15s}
.cstat:hover{border-color:var(--b1)}
.cstat-val{font-size:1.8rem;font-weight:700;font-family:var(--font-mo);color:var(--ab);line-height:1;margin-bottom:4px}
.cstat-lbl{font-size:10px;color:var(--t2);font-weight:600;text-transform:uppercase;letter-spacing:.3px}

/* ══ SAUDI HERO ══ */
.saudi-hero{background:linear-gradient(135deg,rgba(0,108,53,.1),rgba(201,168,76,.08));border:1px solid rgba(201,168,76,.2);border-radius:var(--rl);padding:1.5rem;margin-bottom:1.5rem;text-align:center}
.saudi-flag{display:flex;justify-content:center;gap:2px;margin-bottom:8px}
.sf{width:28px;height:5px;border-radius:3px}
.sfG{background:var(--sg)}.sfAu{background:var(--ag)}

/* ══ CHAT ══ */
.chat-box{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--rl);overflow:hidden;display:flex;flex-direction:column;height:520px}
.chat-hdr{padding:10px 14px;background:rgba(0,162,255,.05);border-bottom:1px solid var(--b0);display:flex;align-items:center;gap:10px}
.chat-av{width:30px;height:30px;background:linear-gradient(135deg,var(--ab),var(--sg));border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:14px}
.chat-msgs{flex:1;overflow-y:auto;padding:1rem;display:flex;flex-direction:column;gap:8px}
.msg{max-width:82%;border-radius:10px;padding:10px 13px;font-size:13px;line-height:1.7}
.msg.u{background:rgba(0,162,255,.1);border:1px solid rgba(0,162,255,.2);color:var(--t0);align-self:flex-end;border-bottom-right-radius:3px}
.msg.a{background:rgba(255,255,255,.04);border:1px solid var(--b0);color:var(--t1);align-self:flex-start;border-bottom-left-radius:3px;white-space:pre-wrap}
.chat-inp{padding:10px 14px;border-top:1px solid var(--b0);display:flex;gap:8px;align-items:flex-end}
.chat-input{flex:1;padding:8px 12px;background:rgba(255,255,255,.04);border:1px solid var(--b0);border-radius:var(--r);color:var(--t0);font-family:var(--font-ar);font-size:13px;outline:none;direction:rtl;resize:none}
.chat-input:focus{border-color:var(--ab)}

/* ══ MULTI-SELECT ══ */
.ms-container{position:relative}
.ms-display{padding:7px 10px;background:#0d1e35;border:1px solid var(--b0);border-radius:var(--r);color:var(--t0);font-size:12px;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:4px;min-height:34px}
.ms-display:hover{border-color:var(--b1)}
.ms-display.open{border-color:var(--ab)}
.ms-dropdown,.itad-multi-panel{position:absolute;top:100%;right:0;left:0;background:var(--bg2);border:1px solid var(--b1);border-radius:var(--r);z-index:500;max-height:220px;overflow-y:auto;margin-top:2px;box-shadow:var(--shadow)}
.ms-search{padding:8px 10px;background:rgba(255,255,255,.04);border:none;border-bottom:1px solid var(--b0);color:var(--t0);font-size:12px;width:100%;outline:none;font-family:var(--font-ar)}
.ms-option{padding:7px 10px;cursor:pointer;font-size:12px;color:var(--t1);display:flex;align-items:center;gap:6px;transition:background .15s}
.ms-option:hover{background:rgba(0,162,255,.08);color:var(--t0)}
.ms-option.selected{color:var(--ab)}
.ms-option input[type="checkbox"]{accent-color:var(--ab);width:13px;height:13px}
.ms-tags{display:flex;gap:3px;flex-wrap:wrap;max-width:180px;overflow:hidden}
.ms-tag{background:rgba(0,162,255,.12);border:1px solid rgba(0,162,255,.25);color:var(--ab);padding:1px 6px;border-radius:4px;font-size:10px;display:flex;align-items:center;gap:3px}
.ms-tag-x{cursor:pointer;opacity:.7}.ms-tag-x:hover{opacity:1}

/* ══ RESULTS BAR ══ */
.results-bar{display:flex;align-items:center;justify-content:space-between;margin-bottom:1rem;flex-wrap:wrap;gap:8px}
.results-count{font-size:13px;color:var(--t1)}.results-count strong{color:var(--ab);font-family:var(--font-mo);font-size:16px}
.view-toggle{display:flex;gap:2px}
.view-btn{padding:5px 8px;border-radius:6px;border:1px solid var(--b0);background:transparent;color:var(--t2);cursor:pointer;font-size:12px;transition:all .15s}
.view-btn.act,.view-btn:hover{border-color:var(--b1);color:var(--ab);background:rgba(0,162,255,.08)}

/* ══ GRID ══ */
.cards-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:1rem}
.layout-table .cards-grid{display:none}
.layout-table .tbl-wrapper{display:block}
.layout-cards .tbl-wrapper{display:none}
.layout-cards .cards-grid{display:grid}

/* ══ SECTION HEADERS ══ */
.sec-head{margin-bottom:1.5rem}
.sec-title{font-size:1.1rem;font-weight:700;color:var(--t0);margin-bottom:.3rem;display:flex;align-items:center;gap:8px}
.sec-sub{font-size:12px;color:var(--t2)}
.divider{border:none;border-top:1px solid var(--b0);margin:1.25rem 0}

/* ══ GRIDS ══ */
.grid-4{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.grid-2-3{display:grid;grid-template-columns:2fr 3fr;gap:1rem}

/* ══ SOURCES ══ */
.src-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}
.src-card{background:var(--bg2);border:1px solid var(--b0);border-radius:var(--rl);padding:12px;text-decoration:none;display:block;transition:all .2s}
.src-card:hover{border-color:var(--b1);transform:translateY(-2px)}
.src-name{font-size:13px;font-weight:600;color:var(--ab);margin-bottom:5px}
.src-desc{font-size:11px;color:var(--t1);margin-bottom:6px;line-height:1.45}
.src-use{font-size:10px;color:var(--t2);padding-top:6px;border-top:1px solid var(--b0);line-height:1.4}

/* ══ SPINNER ══ */
.spin{width:16px;height:16px;border:2px solid rgba(0,162,255,.2);border-top-color:var(--ab);border-radius:50%;animation:sp .7s linear infinite;display:inline-block}
@keyframes sp{to{transform:rotate(360deg)}}
.empty-state{text-align:center;padding:3rem 2rem;color:var(--t2)}
.empty-state .ico{font-size:2.5rem;margin-bottom:.8rem}
.empty-state h3{font-size:1rem;color:var(--t1);margin-bottom:.4rem}
.empty-state p{font-size:12px}
.toast{position:fixed;bottom:1.5rem;left:50%;transform:translateX(-50%) translateY(60px);background:var(--bg2);border:1px solid var(--b1);border-radius:var(--r);padding:9px 20px;font-size:13px;color:var(--t0);z-index:9999;transition:transform .25s;box-shadow:var(--shadow)}
.toast.show{transform:translateX(-50%) translateY(0)}

/* ══ RESPONSIVE ══ */
@media(max-width:1024px){.grid-4{grid-template-columns:repeat(2,1fr)}.grid-3{grid-template-columns:repeat(2,1fr)}.grid-2{grid-template-columns:1fr}.grid-2-3{grid-template-columns:1fr}}
@media(max-width:768px){.content{padding:1rem}.cards-grid{grid-template-columns:1fr}.grid-4{grid-template-columns:1fr 1fr}.chart-row-3{grid-template-columns:1fr 35px}.chart-label{display:none}.modal{margin:0;border-radius:0}}

/* Saudi Watch */
.sw-tabs{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}
.sw-metric{font:inherit;color:inherit;text-align:start;cursor:pointer;display:grid;gap:4px}
.sw-metric:hover,.sw-metric:focus-visible{border-color:var(--ag)}
#saudi-intelligence .grid-3{margin-top:1rem}
.sw-block{margin-bottom:1rem}
.sw-line{margin:8px 0;line-height:1.65;color:var(--t1)}
.sw-line a{color:var(--ae);overflow-wrap:anywhere}
.sw-chart-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(55px,1fr) auto;gap:8px;align-items:center;font-size:12px;margin-top:7px}
.sw-chart-row meter{width:100%}
.sw-filters{margin:12px 0}
.sw-filters select[multiple]{min-height:78px;max-width:100%}

.itad-toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0}
.itad-footer{padding:20px;text-align:center;color:var(--t1);font-size:12px}
.itad-card{margin:12px 0;color:var(--t1);line-height:1.65}
.itad-overlay{max-width:min(880px,94vw);max-height:88vh;overflow:auto;margin:auto;color:var(--t0);background:var(--bg2);border:1px solid var(--b1);border-radius:12px;padding:18px}
.itad-overlay::backdrop{background:rgba(0,0,0,.7)}
.itad-excerpt{white-space:pre-wrap;overflow-wrap:anywhere;max-height:300px;overflow:auto}
.main-nav{min-width:0}
.logo-tx{min-width:0}
@media(max-width:768px){
  .hdr{height:auto;min-height:56px;flex-wrap:wrap;padding-block:8px;gap:6px}
  .hdr .logo{flex:1;min-width:0}
  .hdr .logo-em{flex:none}
  .hdr .main-nav{order:3;flex:0 0 100%;max-width:100%}
  .hdr .nb{flex:none}
}
.itad-multi .ms-display{list-style:none}
.itad-multi .ms-display::-webkit-details-marker{display:none}
.itad-multi .ms-option[hidden]{display:none}
.itad-multi .ms-search{position:sticky;top:0;background:var(--bg2)}
.itad-multi-panel{overflow-x:hidden}
.itad-multi .ms-option input{flex:none}
.itad-card a,.itad-overlay a{color:var(--ae);overflow-wrap:anywhere}
#itad-explorer .itad-table-wrap{display:block}
.itad-table{min-width:780px;font-size:13px}
.itad-table th,.itad-table td{text-align:start;border-inline-end:1px solid var(--b0)}
.itad-table th{white-space:normal;font-size:12px;cursor:default}
.itad-table th button,.itad-table td button{font:inherit;padding:0;min-height:0;text-align:start;white-space:normal}
.itad-table td button{color:var(--t0)}
.itad-table td a{display:block;color:var(--ae);margin-block:4px}
.itad-table tr{cursor:default}
.itad-table td.itad-date{white-space:pre-line;text-align:center;font-variant-numeric:tabular-nums}

</style>
<link rel="stylesheet" href="./services.css?v=__SERVICES_VERSION__">
</head>
<body>
<div class="app">

<!-- ══ HEADER ══════════════════════════════════════════════ -->
<header>
  <div class="hdr">
    <a class="logo" href="#" onclick="showSec('dashboard')">
      <div class="logo-em">TI</div>
      <div class="logo-tx">
        <span class="logo-main">منصة الذكاء القانوني للتجارة الدولية</span>
        <span class="logo-sub">Trade Intelligence · الاتفاقيات | المنازعات | الخدمات | المفاوضات</span>
      </div>
    </a>
    <nav class="main-nav">
      <button class="nb" id="nb-dashboard" onclick="showSec('dashboard')">📊 لوحة التحكم</button>
      <button class="nb" id="nb-itad" onclick="showSec('itad')">الاتفاقيات الدولية</button>
      <button class="nb" id="nb-services" onclick="TradeServices.open()">الخدمات ودعم المفاوضات</button>
      <button class="nb act" id="nb-search" onclick="showSec('search')">قضايا منظمة التجارة العالمية</button>
      <button class="nb sa" id="nb-saudi" onclick="showSec('saudi')">🇸🇦 Saudi Watch</button>
      <button class="nb" id="nb-country" onclick="showSec('country')">🌍 ملفات الدول</button>
      <button class="nb" id="nb-chat" onclick="showSec('chat')">🤖 المساعد القانوني <span class="ai-dot"></span></button>
      <button class="nb" id="nb-src" onclick="showSec('src')">📚 المصادر</button>
    </nav>
    <div class="hdr-right">
      <span class="status-badge" id="total-badge">—</span>
    </div>
  </div>
</header>

<div class="content">

<!-- ══════════════════════════════════════════════════════════
     DASHBOARD
═══════════════════════════════════════════════════════════ -->
<div class="sec" id="sec-dashboard">
  <div id="itad-dashboard"></div>
  <div class="card" id="services-dashboard"></div>
  <div class="sec-head">
    <div class="sec-title">📊 لوحة التحكم التحليلية</div>
    <div class="sec-sub">قاعدة بيانات تسوية المنازعات الرسمية لمنظمة التجارة العالمية</div>
  </div>

  <!-- KPIs -->
  <div class="grid-4" style="margin-bottom:1.25rem" id="dash-kpis">
    <div class="stat-card"><div class="stat-val" id="kpi-total">—</div><div class="stat-label">إجمالي القضايا</div></div>
    <div class="stat-card"><div class="stat-val" id="kpi-ab">—</div><div class="stat-label">قضايا وصلت للاستئناف</div></div>
    <div class="stat-card"><div class="stat-val" id="kpi-comp">—</div><div class="stat-label">قضايا المملكة المباشرة</div></div>
    <div class="stat-card"><div class="stat-val" id="kpi-medium">—</div><div class="stat-label">ذات صلة بمصالح المملكة</div></div>
  </div>

  <!-- Charts Row 1 -->
  <div class="grid-2" style="margin-bottom:1rem">
    <div class="card"><div class="card-header"><span class="card-title">📅 القضايا حسب سنة الاعتماد</span></div><div class="chart-bar" id="ch-years"></div></div>
    <div class="card"><div class="card-header"><span class="card-title">⚖️ الاتفاقيات الأكثر استناداً</span></div><div class="chart-bar" id="ch-agreements"></div></div>
  </div>

  <!-- Charts Row 2 -->
  <div class="grid-2" style="margin-bottom:1rem">
    <div class="card"><div class="card-header"><span class="card-title">🏭 توزيع القطاعات</span></div><div class="chart-bar" id="ch-sectors"></div></div>
    <div class="card"><div class="card-header"><span class="card-title">⚔️ نوع التدبير المطعون فيه</span></div><div class="chart-bar" id="ch-measures"></div></div>
  </div>

  <!-- Charts Row 3 -->
  <div class="grid-2" style="margin-bottom:1rem">
    <div class="card"><div class="card-header"><span class="card-title">⚔️ أكثر الدول رفعاً للدعاوى</span></div><div class="chart-bar" id="ch-complainants"></div></div>
    <div class="card"><div class="card-header"><span class="card-title">🛡️ أكثر الدول المدعى عليها</span></div><div class="chart-bar" id="ch-respondents"></div></div>
  </div>

  <!-- Latest cases -->
  <div class="card">
    <div class="card-header"><span class="card-title">🆕 أحدث القضايا في قاعدة البيانات</span></div>
    <div class="tbl-wrapper"><table id="latest-table">
      <thead><tr><th>DS</th><th>عنوان القضية</th><th>الشاكي</th><th>المدعى عليه</th><th>الاتفاقية</th><th>السنة</th><th>المرحلة</th></tr></thead>
      <tbody id="latest-tbody"></tbody>
    </table></div>
  </div>
</div>

<!-- ══════════════════════════════════════════════════════════
     ADVANCED SEARCH
═══════════════════════════════════════════════════════════ -->
<div class="sec act" id="sec-search">
  <div class="sec-head">
    <div class="sec-title">🔍 البحث المتقدم في قضايا WTO</div>
    <div class="sec-sub">بحث في القضايا الرسمية بالأطراف والموضوع • AND / OR</div>
  </div>

  <div class="search-container">
    <!-- Main search row -->
    <div class="search-main">
      <div class="search-input-wrap">
        <input class="input" id="sq" placeholder="ابحث بالعنوان، رقم DS، الدولة، الاتفاقية، المنتج، القطاع..." oninput="debounce()" style="padding-right:14px;padding-left:36px">
      </div>
      <div class="logic-toggle">
        <button class="act" id="la" onclick="setLogic('AND')">AND</button>
        <button id="lo" onclick="setLogic('OR')">OR</button>
      </div>
      <button class="btn btn-primary" onclick="runSearch()">🔍 بحث</button>
      <button class="btn btn-ghost" onclick="clearAll()">✕ مسح</button>
    </div>

    <!-- Filters Grid -->
    <div class="filter-grid">
      <div class="form-group">
        <label class="form-label">الاتفاقية</label>
        <div class="ms-container" id="ms-agreement">
          <div class="ms-display" onclick="toggleMs('ms-agreement')">
            <div class="ms-tags" id="ms-agreement-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-agreement-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-agreement-drop')">
            <div class="ms-options" id="ms-agreement-opts"></div>
          </div>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">القطاع</label>
        <div class="ms-container" id="ms-sector">
          <div class="ms-display" onclick="toggleMs('ms-sector')">
            <div class="ms-tags" id="ms-sector-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-sector-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-sector-drop')">
            <div class="ms-options" id="ms-sector-opts"></div>
          </div>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">الدولة الشاكية</label>
        <div class="ms-container" id="ms-complainant">
          <div class="ms-display" onclick="toggleMs('ms-complainant')">
            <div class="ms-tags" id="ms-complainant-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-complainant-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-complainant-drop')">
            <div class="ms-options" id="ms-complainant-opts"></div>
          </div>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">الدولة المدعى عليها</label>
        <div class="ms-container" id="ms-respondent">
          <div class="ms-display" onclick="toggleMs('ms-respondent')">
            <div class="ms-tags" id="ms-respondent-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-respondent-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-respondent-drop')">
            <div class="ms-options" id="ms-respondent-opts"></div>
          </div>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">نوع التدبير</label>
        <select class="select" id="f-measure" onchange="runSearch()">
          <option value="">الكل</option>
          <option value="Anti-Dumping">Anti-Dumping Measure</option>
          <option value="Countervailing">Countervailing Duty</option>
          <option value="Safeguard">Safeguard Measure</option>
          <option value="SPS Measure">SPS Measure</option>
          <option value="TBT Measure">TBT Measure</option>
          <option value="Subsidy">Subsidy Measure</option>
          <option value="Tax">Tax/Internal Charge</option>
          <option value="Tariff">Tariff/Customs Measure</option>
          <option value="Import Restriction">Import Restriction</option>
          <option value="Quantitative">Quantitative Restriction</option>
          <option value="IP">IP Measure</option>
          <option value="Export">Export Measure</option>
        </select>
      </div>
      <div class="form-group">
        <label class="form-label">المرحلة الإجرائية</label>
        <select class="select" id="f-stage" onchange="runSearch()">
          <option value="">الكل</option>
          <option value="Completed">Completed</option>
          <option value="Compliance">Compliance (Art. 21.5)</option>
          <option value="Retaliation">Retaliation (Art. 22.6)</option>
        </select>
      </div>
      <div class="form-group">
        <label class="form-label">🇸🇦 الصلة بالمملكة</label>
        <select class="select" id="f-saudi" onchange="runSearch()">
          <option value="">الكل</option>
          <option value="HIGH">HIGH — مشاركة موثّقة</option>
          <option value="MEDIUM">MEDIUM — يستحق المتابعة</option>
          <option value="LOW">LOW — تأثير محدود</option>
        </select>
      </div>
      <div class="form-group">
        <label class="form-label">السنة من</label>
        <select class="select" id="f-yr-from" onchange="runSearch()">
          <option value="">—</option>
          <script>for(let y=1996;y<=2023;y++)document.write(`<option value="${y}">${y}</option>`)</script>
        </select>
      </div>
      <div class="form-group">
        <label class="form-label">السنة إلى</label>
        <select class="select" id="f-yr-to" onchange="runSearch()">
          <option value="">—</option>
          <script>for(let y=1996;y<=2023;y++)document.write(`<option value="${y}">${y}</option>`)</script>
        </select>
      </div>
      <div class="form-group">
        <label class="form-label">الطرف الثالث</label>
        <div class="ms-container" id="ms-third-party">
          <div class="ms-display" onclick="toggleMs('ms-third-party')">
            <div class="ms-tags" id="ms-third-party-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-third-party-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-third-party-drop')">
            <div class="ms-options" id="ms-third-party-opts"></div>
          </div>
        </div>
      </div>
    </div>

    <div class="filter-row">
      <div class="filter-info">
        <span style="color:var(--ae)">●</span>
        <span id="filter-info-txt">قضايا منظمة التجارة العالمية</span>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button class="btn btn-ghost btn-sm" onclick="toggleAdvanced()" id="adv-toggle">⚙️ خيارات إضافية</button>
        <button class="btn btn-ghost btn-sm" onclick="exportCSV()">📥 تصدير CSV</button>
        <button class="btn btn-ghost btn-sm" onclick="exportJSON()">📥 تصدير JSON</button>
        <button class="btn btn-ghost btn-sm" onclick="printResults()">🖨️ طباعة</button>
      </div>
    </div>

    <!-- Advanced options (hidden by default) -->
    <div id="adv-opts" style="display:none;margin-top:10px;padding-top:10px;border-top:1px solid var(--b0)">
      <div class="filter-grid">
        <div class="form-group">
          <label class="form-label">هيئة الاستئناف</label>
          <select class="select" id="f-ab" onchange="runSearch()">
            <option value="">الكل</option>
            <option value="true">صدر تقرير AB</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">الامتثال 21.5</label>
          <select class="select" id="f-compliance" onchange="runSearch()">
            <option value="">الكل</option>
            <option value="true">قضايا الامتثال فقط</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">أي مشارك في النزاع</label>
        <div class="ms-container" id="ms-participant">
          <div class="ms-display" onclick="toggleMs('ms-participant')">
            <div class="ms-tags" id="ms-participant-tags"><span style="color:var(--t2);font-size:11px">الكل</span></div>
            <span style="color:var(--t2);font-size:10px">▼</span>
          </div>
          <div class="ms-dropdown" id="ms-participant-drop" style="display:none">
            <input class="ms-search" placeholder="بحث..." oninput="filterMs(this,'ms-participant-drop')">
            <div class="ms-options" id="ms-participant-opts"></div>
          </div>
        </div>
        </div>
      </div>
    </div>
  </div>

  <!-- Results -->
  <div class="results-bar">
    <div class="results-count">نتائج: <strong id="r-count">—</strong></div>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <div class="view-toggle">
        <button class="view-btn act" id="vbtn-cards" onclick="setView('cards')" title="بطاقات">⊞</button>
        <button class="view-btn" id="vbtn-table" onclick="setView('table')" title="جدول">≡</button>
      </div>
      <span style="font-size:11px;color:var(--t2)">ترتيب:</span>
      <select class="select" id="sort-by" onchange="runSearch()" style="width:auto;min-width:140px">
        <option value="year_desc">السنة (أحدث)</option>
        <option value="year_asc">السنة (أقدم)</option>
        <option value="ds">رقم DS</option>
        <option value="saudi">الصلة بالمملكة</option>
        <option value="title">العنوان</option>
      </select>
    </div>
  </div>

  <!-- Results container: both views -->
  <div id="results-wrap" class="layout-cards">
    <div class="cards-grid" id="cards-grid">
      <div class="empty-state" style="grid-column:1/-1"><div class="spin"></div><p style="margin-top:10px">جارٍ التحميل...</p></div>
    </div>
    <div class="tbl-wrapper">
      <table id="results-table">
        <thead>
          <tr>
            <th onclick="sortTable('ds')">DS رقم</th>
            <th onclick="sortTable('title')">عنوان القضية</th>
            <th onclick="sortTable('year')">السنة</th>
            <th>الشاكي</th>
            <th>المدعى عليه</th>
            <th>الاتفاقية</th>
            <th>القطاع</th>
            <th>نوع التدبير</th>
            <th>المرحلة</th>
            <th onclick="sortTable('saudi')">🇸🇦</th>
          </tr>
        </thead>
        <tbody id="table-body"></tbody>
      </table>
      <div class="tbl-footer">
        <div class="filter-info"><strong id="tbl-count">—</strong> نتيجة</div>
        <div id="table-pgn" class="pgn"></div>
      </div>
    </div>
  </div>

  <div id="pgn-cards" class="pgn" style="justify-content:center;margin-top:1rem"></div>
</div>

<!-- ══════════════════════════════════════════════════════════
     SAUDI WATCH
═══════════════════════════════════════════════════════════ -->
<div class="sec" id="sec-itad">
  <div id="itad-explorer"></div>
</div>

<div class="sec" id="sec-services"><div id="trade-services" aria-live="polite"></div></div>

<div class="sec" id="sec-saudi">
  <div class="saudi-hero">
    <div class="saudi-flag"><div class="sf sfG"></div><div class="sf sfAu"></div><div class="sf sfG"></div></div>
    <div style="font-size:1.3rem;font-weight:700;color:var(--ag);margin-bottom:4px">🇸🇦 Saudi WTO Disputes Watch</div>
    <div style="font-size:12px;color:var(--t1)">قضايا WTO ذات الصلة بمصالح المملكة العربية السعودية ودول مجلس التعاون الخليجي</div>
  </div>

  <div class="card" id="itad-saudi">
    <button type="button" class="btn btn-ghost" onclick="openItad('saudi')">اتفاقيات السعودية والخليج</button>
  </div>
  <div class="card" id="services-saudi"></div>
  <div id="saudi-intelligence" aria-live="polite"></div>

</div>

<!-- ══════════════════════════════════════════════════════════
     COUNTRY PROFILES
═══════════════════════════════════════════════════════════ -->
<div class="sec" id="sec-country">
  <div class="sec-head">
    <div class="sec-title">🌍 ملفات الدول الأعضاء في WTO</div>
    <div class="sec-sub">إحصاءات وتحليلات تفصيلية لمشاركة كل دولة في نزاعات WTO</div>
  </div>

  <!-- Country selector -->
  <div class="card" style="margin-bottom:1.25rem">
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <input class="input" id="country-search" placeholder="ابحث عن دولة... United States, China, Saudi Arabia, EU..." oninput="filterCountryList()" style="flex:1;min-width:220px">
      <span style="font-size:12px;color:var(--t2)">أو اختر:</span>
      <div style="display:flex;gap:5px;flex-wrap:wrap" id="quick-countries"></div>
    </div>
    <div id="country-list" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:6px;margin-top:1rem"></div>
  </div>

  <!-- Country profile (hidden until selected) -->
  <div id="country-profile" style="display:none">
    <div class="country-hdr" id="cp-header"></div>
    <div id="services-country" class="ts-toolbar"></div>
    <div class="country-stats-grid" id="cp-stats"></div>
    <div class="grid-2" style="margin-bottom:1rem">
      <div class="card"><div class="card-title" style="margin-bottom:1rem">⚔️ الدول التي رفعت ضدها قضايا</div><div class="chart-bar" id="cp-vs"></div></div>
      <div class="card"><div class="card-title" style="margin-bottom:1rem">🛡️ الدول التي رفعت قضايا ضدها</div><div class="chart-bar" id="cp-against"></div></div>
    </div>
    <div class="grid-2" style="margin-bottom:1rem">
      <div class="card"><div class="card-title" style="margin-bottom:1rem">🏭 القطاعات الأكثر تكراراً</div><div class="chart-bar" id="cp-sectors"></div></div>
      <div class="card"><div class="card-title" style="margin-bottom:1rem">⚖️ الاتفاقيات الأكثر استناداً</div><div class="chart-bar" id="cp-agreements"></div></div>
    </div>
    <div class="card" style="margin-bottom:1rem">
      <div class="card-title" style="margin-bottom:1rem">📋 جميع قضايا الدولة</div>
      <div class="tbl-wrapper"><table id="cp-table">
        <thead><tr><th>DS</th><th>القضية</th><th>دور الدولة</th><th>الطرف الآخر</th><th>الاتفاقية</th><th>السنة</th><th>المرحلة</th></tr></thead>
        <tbody id="cp-tbody"></tbody>
      </table></div>
    </div>
  </div>
</div>

<!-- ══════════════════════════════════════════════════════════
     AI LEGAL ASSISTANT
═══════════════════════════════════════════════════════════ -->
<div class="sec" id="sec-chat">
  <div class="sec-head">
    <div class="sec-title">🤖 المساعد القانوني الذكي — WTO Legal AI</div>
    <div class="sec-sub">مدعوم بـ 210 قضية رسمية من منشور WTO 2023 + Anthropic Claude</div>
  </div>
  <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">
    <button class="btn btn-ghost btn-sm" onclick="preset('ما هي قضايا CBAM وتأثيرها على الصادرات السعودية؟')">CBAM والمملكة</button>
    <button class="btn btn-ghost btn-sm" onclick="preset('اشرح اتفاقية SCM وأثرها على الدعم الصناعي السعودي')">اتفاقية SCM</button>
    <button class="btn btn-ghost btn-sm" onclick="preset('ما موقف المملكة في قضايا DS567 وDS590؟')">قضايا المملكة</button>
    <button class="btn btn-ghost btn-sm" onclick="preset('ما إجراءات تسوية المنازعات وفق DSU وكيف تؤثر على المملكة؟')">إجراءات DSU</button>
    <button class="btn btn-ghost btn-sm" onclick="preset('What are the key precedents in WTO anti-dumping cases on steel?')">Steel AD Precedents</button>
    <button class="btn btn-ghost btn-sm" onclick="preset('قارن بين اتفاقيتي SPS وTBT وكيف تؤثران على صادرات المملكة')">SPS vs TBT</button>
  </div>
  <div class="chat-box">
    <div class="chat-hdr">
      <div class="chat-av">⚖️</div>
      <div>
        <div style="font-size:13px;font-weight:700;color:var(--t0)">WTO Legal Intelligence</div>
        <div style="font-size:11px;color:var(--ae)">● مدعوم بـ 210 قضية • GATT/GATS/TRIPS/SCM/TBT/SPS/ADA</div>
      </div>
      <div style="margin-right:auto;display:flex;gap:5px">
        <button class="btn btn-ghost btn-sm" onclick="setLang('ar')" id="l-ar" style="border-color:rgba(201,168,76,.4);color:var(--ag)">🇸🇦 AR</button>
        <button class="btn btn-ghost btn-sm" onclick="setLang('en')" id="l-en">🇺🇸 EN</button>
      </div>
    </div>
    <div class="chat-msgs" id="chat-msgs">
      <div class="msg a">مرحباً! أنا مستشارك القانوني في قضايا WTO.

أستطيع مساعدتك في:
• تحليل القضايا وفق جميع اتفاقيات WTO (GATT/GATS/TRIPS/SCM/TBT/SPS)
• تقييم تأثير النزاعات على المصالح السعودية ورؤية 2030
• شرح نتائج الفرق وهيئة الاستئناف
• المقارنة بين القضايا واستخراج السوابق القضائية
• إعداد مذكرات للجهات الحكومية والقطاع الخاص

كيف أساعدك؟</div>
    </div>
    <div class="chat-inp">
      <textarea class="chat-input" id="cinp" rows="2" maxlength="1000" placeholder="اسأل عن قضية WTO، اتفاقية، تأثير على المملكة..." onkeydown="chatKey(event)"></textarea>
      <button class="btn btn-primary" onclick="sendChat()">إرسال</button>
    </div>
  </div>
</div>

<!-- ══════════════════════════════════════════════════════════
     SOURCES
═══════════════════════════════════════════════════════════ -->
<div class="sec" id="sec-src">
  <div class="sec-head">
    <div class="sec-title">📚 المصادر الرسمية وأدوات البحث القانوني</div>
  </div>
  <div style="margin-bottom:1.25rem">
    <div class="sec-sub" style="margin-bottom:.75rem;font-size:13px;font-weight:700;color:var(--t1)">🌐 WTO — المصادر الرسمية</div>
    <div class="src-grid" id="src-wto"></div>
  </div>
  <div style="margin-bottom:1.25rem">
    <div class="sec-sub" style="margin-bottom:.75rem;font-size:13px;font-weight:700;color:var(--t1)">📡 منصات الرصد</div>
    <div class="src-grid" id="src-mon"></div>
  </div>
  <div>
    <div class="sec-sub" style="margin-bottom:.75rem;font-size:13px;font-weight:700;color:var(--t1)">🇸🇦 الجهات السعودية</div>
    <div class="src-grid" id="src-sa"></div>
  </div>
</div>

</div><!-- /content -->
</div><!-- /app -->

<!-- ══════════════════════════════════════════════════════════
     MODAL — Case Details
═══════════════════════════════════════════════════════════ -->
<div class="mov" id="mov" onclick="closeMBg(event)">
  <div class="modal">
    <div class="modal-hdr">
      <div>
        <div class="modal-ds" id="m-ds"></div>
        <div class="modal-title" id="m-title"></div>
      </div>
      <button class="modal-close" onclick="closeM()">✕</button>
    </div>
    <div class="modal-body">
      <div class="modal-tabs">
        <button class="mtab act" onclick="showTab('overview')">📋 نظرة عامة</button>
        <button class="mtab" onclick="showTab('legal')">⚖️ الأساس القانوني</button>
        <button class="mtab" onclick="showTab('timeline')">📅 التسلسل الزمني</button>
        <button class="mtab" onclick="showTab('findings')">📝 النتائج</button>
        <button class="mtab" onclick="showTab('ai-analysis')">🤖 تحليل AI</button>
        <button class="mtab" onclick="showTab('memo')">📄 مذكرة تنفيذية</button>
        <button class="mtab" onclick="showTab('risk')">⚠️ المخاطر</button>
        <button class="mtab" onclick="showTab('similar')">🔗 قضايا مشابهة</button>
      </div>

      <!-- OVERVIEW -->
      <div class="tc act" id="tc-overview">
        <table class="case-table" id="m-parties-table">
          <thead><tr><th style="width:30%">PARTIES</th><th style="width:25%">AGREEMENT</th><th style="width:45%">TIMELINE OF THE DISPUTE</th></tr></thead>
          <tbody id="m-parties-body"></tbody>
        </table>
        <div id="m-saudi-intelligence"></div>
        <div id="m-fields-grid" style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:1rem"></div>
        <div id="m-saudi-box" style="background:rgba(201,168,76,.06);border:1px solid rgba(201,168,76,.2);border-radius:var(--r);padding:10px 14px;margin-bottom:1rem">
          <div style="font-size:10px;color:var(--ag);font-weight:700;text-transform:uppercase;letter-spacing:.8px;margin-bottom:5px;font-family:var(--font-la)">🇸🇦 Saudi Arabia Impact Analysis</div>
          <div id="m-saudi-impact" style="font-size:13px;color:var(--t0);line-height:1.55"></div>
        </div>
        <div id="m-measure-box" style="margin-bottom:1rem"></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <a id="m-wto-link" href="#" target="_blank" class="btn btn-outline btn-sm">🔗 WTO Official Page</a>
          <button class="btn btn-gold btn-sm" onclick="showTab('ai-analysis');genAI()">🤖 AI Analysis</button>
          <button class="btn btn-outline btn-sm" onclick="showTab('memo');genMemo()">📄 Legal Memo</button>
          <button class="btn btn-outline btn-sm" onclick="showTab('risk');genRisk()">⚠️ Risk Analysis</button>
          <button class="btn btn-outline btn-sm" onclick="showTab('similar');findSim()">🔗 Similar Cases</button>
        </div>
      </div>

      <!-- LEGAL BASIS -->
      <div class="tc" id="tc-legal">
        <div id="m-legal-content"></div>
      </div>

      <!-- TIMELINE -->
      <div class="tc" id="tc-timeline">
        <div class="timeline" id="m-timeline"></div>
      </div>

      <!-- FINDINGS -->
      <div class="tc" id="tc-findings">
        <div id="m-findings-content"></div>
      </div>

      <!-- AI ANALYSIS -->
      <div class="tc" id="tc-ai-analysis">
        <div style="display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap">
          <button class="btn btn-gold btn-sm" onclick="genAI('ar')">🤖 تحليل عربي</button>
          <button class="btn btn-outline btn-sm" onclick="genAI('en')">🤖 English Analysis</button>
        </div>
        <div class="ai-panel" id="ai-panel-main">اضغط "تحليل" للحصول على تحليل قانوني شامل...</div>
      </div>

      <!-- MEMO -->
      <div class="tc" id="tc-memo">
        <div style="display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap">
          <button class="btn btn-gold btn-sm" onclick="genMemo('ar','government')">🏛️ مذكرة حكومية — AR</button>
          <button class="btn btn-outline btn-sm" onclick="genMemo('en','private')">💼 Private Sector — EN</button>
          <button class="btn btn-green btn-sm" onclick="copyPanel('ai-panel-memo')">📋 نسخ</button>
        </div>
        <div class="ai-panel" id="ai-panel-memo">اضغط لإعداد مذكرة قانونية تنفيذية...</div>
      </div>

      <!-- RISK -->
      <div class="tc" id="tc-risk">
        <div style="display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap">
          <button class="btn btn-gold btn-sm" onclick="genRisk('ar')">⚠️ تحليل المخاطر — AR</button>
          <button class="btn btn-outline btn-sm" onclick="genRisk('en')">⚠️ Risk Analysis — EN</button>
        </div>
        <div class="ai-panel" id="ai-panel-risk">اضغط لاستخراج المخاطر القانونية والتجارية...</div>
      </div>

      <!-- SIMILAR -->
      <div class="tc" id="tc-similar">
        <div id="sim-content"><div class="spin"></div></div>
      </div>

    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script src="./saudi-watch.js"></script>
<script src="./itad.js"></script>
<script src="./services.js?v=__SERVICES_VERSION__"></script>
<script>
// ══════════════════════════════════════════════════════════
// STATE
// ══════════════════════════════════════════════════════════
let logic='AND', chatLang='ar', chatH=[], cur=null, dbt=null;
let curPage=1, PER_PAGE=24, curView='cards', tableSort={col:'year',dir:'desc'};
let msState={};  // multi-select state

// ══════════════════════════════════════════════════════════
// NAVIGATION
// ══════════════════════════════════════════════════════════
function showSec(n){
  document.querySelectorAll('.sec').forEach(s=>s.classList.remove('act'));
  document.querySelectorAll('.nb').forEach(b=>b.classList.remove('act'));
  document.getElementById('sec-'+n).classList.add('act');
  document.getElementById('nb-'+n).classList.add('act');
  if(n==='dashboard'){loadDashboard();ITAD.dashboard(fetch,openItad);}
  if(n==='itad')ITAD.load(fetch,openModal);
  if(n==='services')TradeServices.load(fetch,openModal);
  if(n==='saudi')loadSaudi();
  if(n==='src')loadSources();
  if(n==='country')buildCountryList();
}

// ══════════════════════════════════════════════════════════
function openItad(filter){
  showSec('itad');
  ITAD.open(filter);
}

// SEARCH
// ══════════════════════════════════════════════════════════
function g(id){const e=document.getElementById(id);return e?e.value:'';}
function setLogic(l,search=true){
  logic=l;
  document.getElementById('la').classList.toggle('act',l==='AND');
  document.getElementById('lo').classList.toggle('act',l==='OR');
  if(search)runSearch();
}
function debounce(){clearTimeout(dbt);dbt=setTimeout(runSearch,400);}
function toggleAdvanced(){
  const el=document.getElementById('adv-opts');
  const btn=document.getElementById('adv-toggle');
  const show=el.style.display==='none';
  el.style.display=show?'block':'none';
  btn.textContent=show?'⚙️ إخفاء الخيارات':'⚙️ خيارات إضافية';
}

function getParams(){
  return {
    q: g('sq'),
    agreements: getMsValues('ms-agreement').join(','),
    sectors: getMsValues('ms-sector').join(','),
    complainant_id: getMsValues('ms-complainant'),
    respondent_id: getMsValues('ms-respondent'),
    third_party_id: getMsValues('ms-third-party'),
    participant_id: getMsValues('ms-participant'),
    measure_type: g('f-measure'),
    status: g('f-stage'),
    saudi_relevance: g('f-saudi'),
    year_from: g('f-yr-from'),
    year_to: g('f-yr-to'),
    has_ab: g('f-ab'),
    has_compliance: g('f-compliance'),
    logic: logic,
    sort_by: g('sort-by')||'year_desc',
  };
}

function clearAll(search=true){
  document.getElementById('sq').value='';
  ['f-measure','f-stage','f-saudi','f-yr-from','f-yr-to','f-ab','f-compliance'].forEach(id=>{
    const e=document.getElementById(id);if(e)e.value='';
  });
  clearMs('ms-agreement');clearMs('ms-sector');clearMs('ms-complainant');clearMs('ms-respondent');clearMs('ms-third-party');clearMs('ms-participant');
  if(search)runSearch();
}

let searchRevision=0;
async function runSearch(page=1){
  const revision=++searchRevision;
  curPage=page;
  const params={...getParams(),page,per_page:PER_PAGE};
  const qs=searchParams(params);
  try{
    const r=await fetch('/api/disputes?'+qs);
    if(!r.ok) throw new Error('HTTP '+r.status);
    const data=await r.json();
    if(revision!==searchRevision)return;
    document.getElementById('r-count').textContent=data.total;
    document.getElementById('tbl-count').textContent=data.total;
    renderCards(data.disputes);
    renderTable(data.disputes);
    renderPgnCards(data.total,data.page,data.pages);
    renderPgnTable(data.total,data.page,data.pages);
  }catch(e){
    if(revision===searchRevision)showError('cards-grid',e.message);
  }
}

function stageClass(s){
  const sl=(s||'').toLowerCase();
  if(sl.includes('compli'))return 'stage-compliance';
  if(sl.includes('retaliat'))return 'stage-retaliation';
  return 'stage-completed';
}

function renderCards(arr){
  const g=document.getElementById('cards-grid');
  if(!arr||!arr.length){showEmpty(g);return;}
  g.innerHTML=arr.map(d=>`
    <div class="dc ${d.saudi_relevance==='HIGH'?'saudi-h':''}" onclick="openModal('${d.ds_number}')">
      <div class="dc-head">
        <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap">
          <span class="badge-ds">${d.ds_number}</span>
          ${d.has_compliance?'<span class="badge badge-orange" style="font-size:9px">21.5</span>':''}
          ${d.has_ab?'<span class="badge badge-blue" style="font-size:9px">AB</span>':''}
        </div>
        <span class="badge ${d.saudi_relevance==='HIGH'?'badge-gold':d.saudi_relevance==='MEDIUM'?'badge-green':'badge-gray'}">🇸🇦 ${d.saudi_relevance||'LOW'}</span>
      </div>
      <div class="dc-title">${d.title}</div>
      <div class="dc-parties">
        <span class="dc-comp" title="Complainant">⚔️ ${(d.complainant||'').substring(0,28)}</span>
        <span class="dc-resp" title="Respondent">🛡️ ${(d.respondent||'').substring(0,28)}</span>
      </div>
      <div class="dc-ags">${(d.agreement_codes||[]).slice(0,4).map(a=>`<span class="ag-chip">${a}</span>`).join('')}</div>
      ${d.measure_type?`<div class="dc-measure">${d.measure_type} • ${d.sector||''}</div>`:''}
      <div class="dc-foot">
        <span class="badge ${stageClass(d.stage)} badge-gray">${d.stage||'Completed'}</span>
        <span style="font-family:var(--font-mo);font-size:11px;color:var(--t2)">${d.timeline?.adoption||d.year||'—'}</span>
      </div>
    </div>`).join('');
}

function renderTable(arr){
  const tbody=document.getElementById('table-body');
  if(!arr||!arr.length){tbody.innerHTML=`<tr><td colspan="10" style="text-align:center;padding:2rem;color:var(--t2)">لا توجد نتائج</td></tr>`;return;}
  tbody.innerHTML=arr.map(d=>`
    <tr onclick="openModal('${d.ds_number}')">
      <td class="ds-col">${d.ds_number}</td>
      <td class="title-col"><div>${d.short_title||d.title}</div></td>
      <td class="year-col">${d.year||'—'}</td>
      <td style="font-size:11px">${(d.complainant||'').substring(0,25)}</td>
      <td style="font-size:11px">${(d.respondent||'').substring(0,22)}</td>
      <td><div style="display:flex;gap:3px;flex-wrap:wrap">${(d.agreement_codes||[]).slice(0,3).map(a=>`<span class="ag-chip">${a}</span>`).join('')}</div></td>
      <td style="font-size:11px;color:var(--t2)">${(d.sector||'').substring(0,20)}</td>
      <td style="font-size:10px;color:var(--t2)">${(d.measure_type||'').replace(' Measure','').replace(' Duty','').substring(0,18)}</td>
      <td><span class="badge ${stageClass(d.stage)} badge-gray" style="font-size:10px">${(d.stage||'').substring(0,12)}</span></td>
      <td><span class="badge ${d.saudi_relevance==='HIGH'?'badge-gold':d.saudi_relevance==='MEDIUM'?'badge-green':'badge-gray'}">${d.saudi_relevance||'LOW'}</span></td>
    </tr>`).join('');
}

function renderPgnCards(total,pg,pages){
  const el=document.getElementById('pgn-cards');
  renderPgn(el,total,pg,pages,(p)=>runSearch(p));
}
function renderPgnTable(total,pg,pages){
  const el=document.getElementById('table-pgn');
  renderPgn(el,total,pg,pages,(p)=>runSearch(p));
}
function renderPgn(el,total,pg,pages,fn){
  if(!el||pages<=1){if(el)el.innerHTML='';return;}
  let h='';
  if(pg>1)h+=`<button class="pgn-btn" onclick="(${fn.toString()})(${pg-1})">← السابق</button>`;
  const s=Math.max(1,pg-2),e=Math.min(pages,pg+2);
  if(s>1)h+=`<button class="pgn-btn" onclick="(${fn.toString()})(1)">1</button><span style="color:var(--t2);font-size:11px;padding:0 4px">…</span>`;
  for(let i=s;i<=e;i++)h+=`<button class="pgn-btn ${i===pg?'act':''}" onclick="(${fn.toString()})(${i})">${i}</button>`;
  if(e<pages)h+=`<span style="color:var(--t2);font-size:11px;padding:0 4px">…</span><button class="pgn-btn" onclick="(${fn.toString()})(${pages})">${pages}</button>`;
  if(pg<pages)h+=`<button class="pgn-btn" onclick="(${fn.toString()})(${pg+1})">التالي →</button>`;
  h+=`<span style="font-size:10px;color:var(--t2);padding-right:8px">صفحة ${pg}/${pages}</span>`;
  el.innerHTML=h;
}

function setView(v){
  curView=v;
  const wrap=document.getElementById('results-wrap');
  wrap.className=v==='table'?'layout-table':'layout-cards';
  document.getElementById('vbtn-cards').classList.toggle('act',v==='cards');
  document.getElementById('vbtn-table').classList.toggle('act',v==='table');
}

function sortTable(col){
  if(tableSort.col===col) tableSort.dir=tableSort.dir==='asc'?'desc':'asc';
  else{tableSort.col=col;tableSort.dir='asc';}
  document.getElementById('sort-by').value=col==='year'?(tableSort.dir==='asc'?'year_asc':'year_desc'):col;
  runSearch();
}

// ══════════════════════════════════════════════════════════
// MULTI-SELECT
// ══════════════════════════════════════════════════════════
const msLabels=new Map();
function initMs(id, options){
  if(!msState[id])msState[id]=new Set();
  const optEl=document.getElementById(id+'-opts');
  const entries=options.map(option=>typeof option==='string'?{id:option,english_name:option}:option);
  const labels=new Map();
  msLabels.set(id,labels);
  optEl.replaceChildren();
  for(const member of entries.sort((a,b)=>a.english_name.localeCompare(b.english_name))){
    if(labels.has(member.id))continue;
    const label=[member.english_name,member.arabic_name].filter(Boolean).join(' — ');
    labels.set(member.id,label);
    const row=document.createElement('label');
    row.className='ms-option';
    row.dataset.value=member.id;
    row.dataset.search=[label,member.source_name,...(member.alternative_names||[]),...(member.historical_names||[])].join(' ').toLowerCase();
    const box=document.createElement('input');
    box.type='checkbox';
    box.checked=msState[id].has(member.id);
    row.classList.toggle('selected',box.checked);
    box.addEventListener('change',()=>toggleMsOption(id,member.id));
    row.append(box,document.createTextNode(' '+label));
    optEl.append(row);
  }
}

function toggleMs(id){
  const drop=document.getElementById(id+'-drop');
  const disp=document.querySelector(`#${id} .ms-display`);
  const isOpen=drop.style.display!=='none';
  // Close all
  document.querySelectorAll('.ms-dropdown').forEach(d=>d.style.display='none');
  document.querySelectorAll('.ms-display').forEach(d=>d.classList.remove('open'));
  if(!isOpen){drop.style.display='block';disp.classList.add('open');}
}

function filterMs(input,dropId){
  const q=input.value.toLowerCase();
  document.querySelectorAll(`#${dropId} .ms-option`).forEach(opt=>{
    opt.style.display=opt.dataset.search.includes(q)?'flex':'none';
  });
}

function toggleMsOption(id,value){
  if(!msState[id])msState[id]=new Set();
  if(msState[id].has(value))msState[id].delete(value);
  else msState[id].add(value);
  updateMsTags(id);
  // Update checkbox
  document.querySelectorAll(`#${id}-opts .ms-option`).forEach(opt=>{
    if(opt.dataset.value===value){
      const cb=opt.querySelector('input');
      if(cb)cb.checked=msState[id].has(value);
      opt.classList.toggle('selected',msState[id].has(value));
    }
  });
  runSearch();
}

function updateMsTags(id){
  const tagsEl=document.getElementById(id+'-tags');
  const vals=msState[id]?Array.from(msState[id]):[];
  if(vals.length===0){tagsEl.innerHTML='<span style="color:var(--t2);font-size:11px">الكل</span>';return;}
  tagsEl.replaceChildren();
  for(const value of vals.slice(0,3)){
    const tag=document.createElement('span');
    tag.className='ms-tag';
    const label=msLabels.get(id)?.get(value)||value;
    tag.title=label;
    tag.textContent=label.slice(0,18)+' ';
    const remove=document.createElement('button');
    remove.type='button';
    remove.className='ms-tag-x';
    remove.setAttribute('aria-label','إزالة '+label);
    remove.textContent='×';
    remove.addEventListener('click',event=>{event.stopPropagation();toggleMsOption(id,value);});
    tag.append(remove);
    tagsEl.append(tag);
  }
  if(vals.length>3)tagsEl.append('+'+(vals.length-3));
}

function getMsValues(id){
  return msState[id]?Array.from(msState[id]):[];
}

function clearMs(id){
  if(msState[id])msState[id].clear();
  updateMsTags(id);
  const optEls=document.querySelectorAll(`#${id}-opts .ms-option`);
  optEls.forEach(opt=>{opt.classList.remove('selected');const cb=opt.querySelector('input');if(cb)cb.checked=false;});
}

// Close dropdowns on outside click
document.addEventListener('click',e=>{
  document.querySelectorAll('.itad-multi[open]').forEach(drop=>{
    if(!drop.contains(e.target))drop.open=false;
  });
  if(!e.target.closest('.ms-container')){
    document.querySelectorAll('.ms-dropdown').forEach(d=>d.style.display='none');
    document.querySelectorAll('.ms-display').forEach(d=>d.classList.remove('open'));
  }
});

// ══════════════════════════════════════════════════════════
// LOAD FILTERS FROM API
// ══════════════════════════════════════════════════════════
async function loadFilters(){
  const status=document.getElementById('filter-info-txt');
  status.textContent='جارٍ تحميل خيارات البحث…';
  const sources=[
    ['parties',data=>{
      if(!Array.isArray(data.members)||!data.members.length)throw new Error('Missing WTO member registry');
      const members=[...data.members,{
        id:'EU-EC',english_name:'European Union and European Communities (combined)',
        arabic_name:'الاتحاد الأوروبي والجماعات الأوروبية (بحث مشترك)',
      }];
      for(const id of ['ms-complainant','ms-respondent','ms-third-party','ms-participant'])initMs(id,members);
      document.getElementById('total-badge').textContent=`${data.dispute_count} قضية`;
      buildCountryList(members);
      return `${data.dispute_count} قضية رسمية • ${data.members.filter(m=>m.kind==='member').length} عضو في منظمة التجارة العالمية`;
    }],
    ['agreements',data=>initMs('ms-agreement',Object.keys(data))],
    ['sectors',data=>initMs('ms-sector',data)],
  ];
  const results=await Promise.allSettled(sources.map(async ([route,render])=>{
    const response=await fetch('/api/'+route);
    if(!response.ok)throw new Error(route+': HTTP '+response.status);
    return render(await response.json());
  }));
  if(results.every(result=>result.status==='fulfilled')){
    status.textContent=results[0].value;
  }else{
    const button=document.createElement('button');
    button.type='button';
    button.className='btn btn-ghost btn-sm';
    button.textContent='إعادة تحميل الخيارات';
    button.onclick=async()=>{await loadFilters();runSearch();};
    status.replaceChildren('تعذّر تحميل بعض خيارات البحث. ',button);
  }
}

// ══════════════════════════════════════════════════════════
// MODAL
// ══════════════════════════════════════════════════════════
async function openModal(ds,renderSaudi){
  const saudiDetails=document.getElementById("m-saudi-intelligence");
  saudiDetails.replaceChildren();
  try{
    const r=await fetch('/api/disputes/'+ds);
    cur=await r.json();
    if(cur.error)return;

    document.getElementById('m-ds').textContent=cur.ds_number;
    document.getElementById('m-title').textContent=cur.title;
    if(renderSaudi)renderSaudi(saudiDetails);

    // Parties / Agreement / Timeline table
    const tl=cur.timeline||{};
    const tlRows=[
      ['Establishment of Panel',tl.panel_established],
      ['Circulation of Panel Report',tl.panel_report],
      ['Circulation of AB Report',tl.ab_report],
      ['Adoption',tl.adoption],
    ].filter(([,v])=>v);
    const roleText=role=>{
      const values=cur.parties?.[role];
      return values==null?'غير متاح في المصدر':values.map(party=>party.name).join('؛ ')||'لا يوجد';
    };
    const compList=cur.complainant_list||[cur.complainant||'—'];
    const agHtml=(cur.agreements||[]).map(a=>`<span class="ag-chip" style="display:block;margin-bottom:2px">${a}</span>`).join('');

    document.getElementById('m-parties-body').innerHTML=`
      <tr>
        <td><div class="cell-label">Complainant${compList.length>1?'s':''}</div><div style="margin-top:4px">${compList.map(c=>`<em>${c}</em>`).join('<br>')}</div></td>
        <td rowspan="2" style="vertical-align:middle">${agHtml||'—'}</td>
        <td><div class="tl-inline">${tlRows.length?tlRows.map(([ev,dt])=>`<div class="tl-inline-row"><span class="tl-inline-ev">${ev}</span><span class="tl-inline-dt">${dt}</span></div>`).join(''):`<span style="color:var(--t2);font-size:11px">${cur.year||'—'}</span>`}</div></td>
      </tr>
      <tr>
        <td><div class="cell-label">Respondent</div><div style="margin-top:4px"><em>${cur.respondent||'—'}</em></div></td>
        <td>
          <div class="cell-label">Stage</div><span class="badge ${stageClass(cur.stage)} badge-gray" style="margin-top:4px;display:inline-block">${cur.stage||'Completed'}</span>
          <div class="cell-label" style="margin-top:8px">Sector</div><div style="font-size:11px;color:var(--t0);margin-top:2px">${cur.sector||'—'}</div>
          <div class="cell-label" style="margin-top:8px">Measure Type</div><div style="font-size:11px;color:var(--t0);margin-top:2px">${cur.measure_type||'—'}</div>
          <div class="cell-label" style="margin-top:8px">HS Range</div><div style="font-size:11px;color:var(--t2);margin-top:2px">${cur.hs_range||'—'}</div>
        </td>
      </tr>`;

    // Extra fields grid
    document.getElementById('m-fields-grid').innerHTML=[
      ['الدولة الشاكية',cur.complainant||'—'],
      ['الدولة المدعى عليها',cur.respondent||'—'],
      ['الأطراف الثالثة في الإجراءات الأصلية',roleText('original_third_parties')],
      ['الأطراف الثالثة في إجراءات الامتثال',roleText('compliance_third_parties')],
      ['طلبات الانضمام إلى المشاورات',roleText('other_participants')],
      ['تاريخ التحقق من الأطراف',cur.party_verification?.verified_on||'—'],
      ['سنة الاعتماد',cur.year||'—'],
      ['رمز DS',cur.ds_number],
      ['الاسم المختصر',cur.short_title||cur.title||'—'],
      ['صدر تقرير AB',cur.has_ab?'✅ نعم':'❌ لا'],
      ['امتثال 21.5',cur.has_compliance?'✅ نعم':'❌ لا'],
      ['عدد الشاكين',cur.complainant_list?.length||1],
    ].map(([k,v])=>`<div style="background:rgba(255,255,255,.03);border:1px solid var(--b0);border-radius:var(--r);padding:8px 10px"><div style="font-size:10px;color:var(--t2);margin-bottom:3px;font-family:var(--font-la);text-transform:uppercase;letter-spacing:.3px">${k}</div><div style="font-size:12px;color:var(--t0)">${v}</div></div>`).join('');

    // Saudi
    document.getElementById('m-saudi-impact').textContent=cur.saudi_impact||'—';

    // Measure & product box
    const mb=document.getElementById('m-measure-box');
    if(cur.subject||cur.product){
      mb.innerHTML=`<div style="background:rgba(255,255,255,.03);border:1px solid var(--b0);border-radius:var(--r);padding:10px 14px">
        ${cur.subject?`<div style="margin-bottom:6px"><div style="font-size:10px;color:var(--t2);margin-bottom:3px;font-family:var(--font-la);text-transform:uppercase">Measure at Issue</div><div style="font-size:12px;color:var(--t0);direction:ltr;text-align:left;line-height:1.6">${cur.subject}</div></div>`:''}
        ${cur.product?`<div><div style="font-size:10px;color:var(--t2);margin-bottom:3px;font-family:var(--font-la);text-transform:uppercase">Product at Issue</div><div style="font-size:12px;color:var(--t0);direction:ltr;text-align:left;line-height:1.6">${cur.product}</div></div>`:''}
      </div>`;
    } else {mb.innerHTML='';}

    document.getElementById('m-wto-link').href=cur.wto_url||`https://www.wto.org/english/tratop_e/dispu_e/cases_e/${cur.ds_number.toLowerCase()}_e.htm`;

    // Legal basis tab
    const agDetail=Object.entries(cur.agreement_names||{});
    document.getElementById('m-legal-content').innerHTML=`
      <div style="margin-bottom:1rem"><div style="font-size:11px;font-weight:700;color:var(--ab);text-transform:uppercase;margin-bottom:.6rem;font-family:var(--font-la)">الاتفاقيات والمواد القانونية</div>
        <div style="display:flex;flex-direction:column;gap:8px">
          ${(cur.agreements||[]).map(ag=>`<div style="background:rgba(0,162,255,.04);border:1px solid var(--b0);border-radius:var(--r);padding:8px 12px;direction:ltr;text-align:left"><span class="ag-chip">${ag.split(' ')[0]}</span> <span style="color:var(--t0);font-size:12px">${ag}</span></div>`).join('')||'<p style="color:var(--t2)">—</p>'}
        </div>
      </div>
      ${agDetail.length?`<div><div style="font-size:11px;font-weight:700;color:var(--ab);text-transform:uppercase;margin-bottom:.6rem;font-family:var(--font-la)">أسماء الاتفاقيات الكاملة</div>
        <div style="display:flex;flex-direction:column;gap:6px">${agDetail.map(([code,name])=>`<div style="display:flex;gap:8px;align-items:flex-start"><span class="ag-chip" style="flex-shrink:0;margin-top:2px">${code}</span><span style="font-size:12px;color:var(--t1);direction:ltr;text-align:left">${name}</span></div>`).join('')}</div></div>`:''}`;

    // Timeline tab
    const tlSteps=[
      {n:1,ev:'Request for Consultations',dt:tl.consultations,art:'DSU Art. 4',done:!!tl.consultations},
      {n:2,ev:'Establishment of Panel',dt:tl.panel_established,art:'DSU Art. 6',done:!!tl.panel_established},
      {n:3,ev:'Circulation of Panel Report',dt:tl.panel_report,art:'DSU Art. 12',done:!!tl.panel_report},
      {n:4,ev:'Circulation of AB Report',dt:tl.ab_report,art:'DSU Art. 17',done:!!tl.ab_report},
      {n:5,ev:'Adoption by DSB',dt:tl.adoption,art:'DSU Art. 16',done:!!tl.adoption},
    ].filter(s=>s.dt||s.done);
    document.getElementById('m-timeline').innerHTML=tlSteps.length?tlSteps.map(s=>`
      <div class="tl-step">
        <div class="tl-dot ${s.done?'done':''}">${s.n}</div>
        <div class="tl-content">
          <div class="tl-event">${s.ev}</div>
          ${s.dt?`<div class="tl-date">${s.dt}</div>`:''}
          <div class="tl-art">${s.art}</div>
        </div>
      </div>`).join(''):`<div style="padding:1rem;color:var(--t2);font-size:12px">معلومات التسلسل الزمني غير متوفرة لهذه القضية.</div>`;

    // Findings tab
    document.getElementById('m-findings-content').innerHTML=`
      ${cur.subject||cur.product?`<div style="margin-bottom:1rem"><div style="font-size:11px;font-weight:700;color:var(--ab);text-transform:uppercase;margin-bottom:.6rem;font-family:var(--font-la)">1. MEASURE AND PRODUCT AT ISSUE</div>
        <div style="background:rgba(0,162,255,.04);border:1px solid var(--b0);border-radius:var(--r);padding:12px;direction:ltr;text-align:left;font-size:12px;line-height:1.6;color:var(--t1)">
          ${cur.subject?`<div><strong>Measure at issue:</strong> ${cur.subject}</div>`:''}
          ${cur.product?`<div style="margin-top:6px"><strong>Product at issue:</strong> ${cur.product}</div>`:''}
        </div></div>`:''}
      <div style="margin-bottom:1rem"><div style="font-size:11px;font-weight:700;color:var(--ab);text-transform:uppercase;margin-bottom:.6rem;font-family:var(--font-la)">2. SUMMARY OF KEY PANEL/AB FINDINGS</div>
        <div style="background:rgba(0,162,255,.04);border:1px solid var(--b0);border-radius:var(--r);padding:12px;direction:ltr;text-align:left;font-size:12px;line-height:1.8;color:var(--t1);max-height:350px;overflow-y:auto">${cur.summary_en||'No summary available.'}</div>
      </div>
      ${cur.summary_ar?`<div><div style="font-size:11px;font-weight:700;color:var(--ag);text-transform:uppercase;margin-bottom:.6rem;font-family:var(--font-la)">الملخص بالعربية</div>
        <div style="background:rgba(201,168,76,.03);border:1px solid rgba(201,168,76,.15);border-radius:var(--r);padding:12px;font-size:12px;line-height:1.8;color:var(--t1)">${cur.summary_ar}</div></div>`:
      `<div style="padding:10px;color:var(--t2);font-size:12px">الملخص العربي غير متوفر — استخدم تبويب "تحليل AI" لتوليده.</div>`}`;

    // Reset AI panels
    document.getElementById('ai-panel-main').textContent='اضغط "تحليل" للحصول على تحليل قانوني شامل...';
    document.getElementById('ai-panel-memo').textContent='اضغط لإعداد مذكرة قانونية تنفيذية...';
    document.getElementById('ai-panel-risk').textContent='اضغط لاستخراج المخاطر القانونية...';
    document.getElementById('sim-content').innerHTML='<div class="spin"></div>';

    showTab('overview');
    document.getElementById('mov').classList.add('open');
  }catch(e){console.error('openModal',e);}
}

function closeM(){document.getElementById('mov').classList.remove('open');cur=null;}
function closeMBg(e){if(e.target===document.getElementById('mov'))closeM();}
function showTab(t){
  document.querySelectorAll('.tc').forEach(x=>x.classList.remove('act'));
  document.querySelectorAll('.mtab').forEach(x=>x.classList.remove('act'));
  document.getElementById('tc-'+t).classList.add('act');
  const map={overview:0,legal:1,timeline:2,findings:3,'ai-analysis':4,memo:5,risk:6,similar:7};
  const tabs=document.querySelectorAll('.mtab');
  if(tabs[map[t]])tabs[map[t]].classList.add('act');
  if(t==='similar'&&cur)findSim();
}

// ══════════════════════════════════════════════════════════
// AI FUNCTIONS
// ══════════════════════════════════════════════════════════
async function aiPost(url,body,panelId){
  const p=document.getElementById(panelId);
  p.innerHTML='<div class="ai-loading"><div class="spin"></div> جارٍ التحليل...</div>';
  try{
    const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const d=await r.json();
    const txt=d.analysis||d.comparison||d.memo||d.risk_analysis||d.error||'—';
    p.textContent=txt;
  }catch(e){p.textContent='تعذّر الاتصال بخدمة الذكاء الاصطناعي. حاول لاحقًا.';}
}

function genAI(lang=chatLang){if(!cur)return;aiPost('/api/ai/analyze',{ds_number:cur.ds_number,language:lang},'ai-panel-main');}
function genMemo(lang=chatLang,audience='government'){if(!cur)return;aiPost('/api/ai/memo',{ds_number:cur.ds_number,language:lang,audience},'ai-panel-memo');}
function genRisk(lang=chatLang){if(!cur)return;aiPost('/api/ai/risk',{ds_number:cur.ds_number,language:lang},'ai-panel-risk');}

async function findSim(){
  if(!cur)return;
  const el=document.getElementById('sim-content');
  try{
    const r=await fetch('/api/ai/similar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ds_number:cur.ds_number})});
    const d=await r.json();
    if(!d.similar?.length){el.innerHTML='<p style="font-size:12px;color:var(--t2)">لا توجد قضايا مشابهة كافية في قاعدة البيانات</p>';return;}
    el.innerHTML=`<div class="cards-grid">${d.similar.map(s=>`
      <div class="dc" style="cursor:pointer" onclick="closeM();setTimeout(()=>openModal('${s.ds_number}'),150)">
        <div class="dc-head">
          <span class="badge-ds">${s.ds_number}</span>
          <span style="font-size:10px;color:var(--ae);font-family:var(--font-mo)">تشابه: ${s.similarity_score}</span>
        </div>
        <div class="dc-title">${s.title}</div>
        <div class="dc-parties"><span class="dc-comp">⚔️ ${s.complainant?.substring(0,20)||'—'}</span><span class="dc-resp">🛡️ ${s.respondent?.substring(0,20)||'—'}</span></div>
        <div class="dc-ags">${(s.shared_agreements||[]).map(a=>`<span class="ag-chip">${a}</span>`).join('')}</div>
        <div class="dc-foot"><span style="font-size:11px;color:var(--t2)">${s.measure_type||''}</span><span style="font-family:var(--font-mo);font-size:11px;color:var(--t2)">${s.year||''}</span></div>
      </div>`).join('')}</div>`;
  }catch(e){el.innerHTML='<p style="font-size:12px;color:var(--ar)">خطأ في التحميل</p>';}
}

function copyPanel(id){navigator.clipboard&&navigator.clipboard.writeText(document.getElementById(id).textContent);toast('✅ تم النسخ');}

// ══════════════════════════════════════════════════════════
// DASHBOARD
// ══════════════════════════════════════════════════════════
async function loadDashboard(){
  try{
    const r=await fetch('/api/stats');
    const s=await r.json();
    document.getElementById('kpi-total').textContent=s.total;
    document.getElementById('kpi-ab').textContent=s.has_ab;
    document.getElementById('kpi-comp').textContent=s.saudi.direct;
    document.getElementById('kpi-medium').textContent=(s.saudi.high||0)+(s.saudi.medium||0);
    renderBar('ch-years',s.by_year,10);
    renderBar('ch-agreements',s.by_agreement,8,'chart-fill-2');
    renderBar('ch-sectors',s.by_sector,10,'chart-fill-3');
    renderBar('ch-measures',s.by_measure_type,8);
    renderBar('ch-complainants',s.by_complainant,7,'chart-fill-2');
    renderBar('ch-respondents',s.by_respondent,7,'chart-fill-3');
    // Latest table
    const tbody=document.getElementById('latest-tbody');
    tbody.innerHTML=(s.latest||[]).map(d=>`
      <tr onclick="openModal('${d.ds_number}')" style="cursor:pointer">
        <td class="ds-col">${d.ds_number}</td>
        <td class="title-col"><div>${d.short_title||d.title}</div></td>
        <td style="font-size:11px">${(d.complainant||'').substring(0,22)}</td>
        <td style="font-size:11px">${(d.respondent||'').substring(0,22)}</td>
        <td><span class="ag-chip">${(d.agreement_codes||[])[0]||'—'}</span></td>
        <td class="year-col">${d.year||'—'}</td>
        <td><span class="badge ${stageClass(d.stage)} badge-gray" style="font-size:9px">${d.stage||'Completed'}</span></td>
      </tr>`).join('');
  }catch(e){console.error('loadDashboard',e);}
}

function renderBar(id,data,top=8,fillClass='chart-fill'){
  const el=document.getElementById(id);if(!el)return;
  const entries=Object.entries(data||{}).sort((a,b)=>b[1]-a[1]).slice(0,top);
  const mx=Math.max(...entries.map(e=>e[1]),1);
  el.innerHTML=entries.map(([k,v])=>`
    <div class="chart-row chart-row-3">
      <div class="chart-label">${k}</div>
      <div class="chart-track"><div class="${fillClass}" style="width:${Math.round(v/mx*100)}%"></div></div>
      <div class="chart-count">${v}</div>
    </div>`).join('');
}

// ══════════════════════════════════════════════════════════
// SAUDI WATCH
// ══════════════════════════════════════════════════════════
async function loadSaudi(){
  await SaudiWatch.load(fetch, openModal);
}

// ══════════════════════════════════════════════════════════
// COUNTRY PROFILES
// ══════════════════════════════════════════════════════════
let allCountries=[];
function buildCountryList(members){
  if(members)allCountries=members;
  const quick=['USA','CHN','EU','IND','SAU','BRA','JPN','KOR'];
  const parent=document.getElementById('quick-countries');
  parent.replaceChildren();
  for(const id of quick){
    const member=allCountries.find(item=>item.id===id);
    if(member)parent.append(countryButton(member));
  }
  filterCountryList();
}

function countryButton(member){
  const button=document.createElement('button');
  button.className='btn btn-ghost btn-sm';
  button.textContent=member.english_name;
  button.onclick=()=>loadCountry(member.id);
  return button;
}

function filterCountryList(){
  const q=document.getElementById('country-search').value.toLowerCase();
  const matches=allCountries.filter(member=>[
    member.english_name,member.arabic_name,member.source_name,
    ...(member.alternative_names||[]),...(member.historical_names||[]),
  ].some(label=>label?.toLowerCase().includes(q)));
  document.getElementById('country-list').replaceChildren(...matches.slice(0,60).map(countryButton));
}

async function loadCountry(id){
  TradeServices.country(id);
  const name=allCountries.find(item=>item.id===id)?.english_name||id;
  document.getElementById('country-profile').style.display='block';
  document.getElementById('cp-header').innerHTML=`<div class="spin"></div><div style="font-size:14px;color:var(--t1);margin-right:10px">جارٍ تحميل ملف ${name}...</div>`;
  try{
    const r=await fetch('/api/country/'+encodeURIComponent(id));
    const d=await r.json();
    // Header
    const roles=[];
    if(d.as_complainant.total) roles.push(`شاكية (${d.as_complainant.total})`);
    if(d.as_respondent.total) roles.push(`مدعى عليها (${d.as_respondent.total})`);
    if(d.as_third_party.total) roles.push(`طرف ثالث (${d.as_third_party.total})`);
    if(d.as_other_participant.total) roles.push(`مشارك إجرائي (${d.as_other_participant.total})`);
    document.getElementById('cp-header').innerHTML=`
      <div style="font-size:2rem">🌍</div>
      <div style="flex:1">
        <div style="font-size:1.3rem;font-weight:700;color:var(--t0);margin-bottom:4px">${name}</div>
        <div style="font-size:12px;color:var(--t1)">مجموع المشاركة: <strong style="color:var(--ab)">${d.total_involvement}</strong> قضية • ${roles.join(' • ')}</div>
      </div>`;

    // Stats
    document.getElementById('cp-stats').innerHTML=[
      {v:d.as_complainant.total,l:'كشاكية'},
      {v:d.as_respondent.total,l:'مدعى عليها'},
      {v:d.as_third_party.total,l:'طرف ثالث'},
      {v:d.as_other_participant.total,l:'مشارك إجرائي'},
      {v:d.total_involvement,l:'إجمالي المشاركة'},
      {v:d.active_cases,l:'قضايا نشطة'},
    ].map(({v,l})=>`<div class="cstat" onclick="filterByCountry('${id}')"><div class="cstat-val">${v}</div><div class="cstat-lbl">${l}</div></div>`).join('');

    // Charts
    renderBar('cp-vs',d.opponents_vs,7);
    renderBar('cp-against',d.opponents_against,7,'chart-fill-2');
    renderBar('cp-sectors',d.by_sector,7,'chart-fill-3');
    renderBar('cp-agreements',d.by_agreement,7);

    // Cases table
    const allCases=[
      ...d.as_complainant.cases.map(c=>({...c,role:'شاكية'})),
      ...d.as_respondent.cases.map(c=>({...c,role:'مدعى عليها'})),
      ...d.as_third_party.cases.map(c=>({...c,role:'طرف ثالث'})),
      ...d.as_other_participant.cases.map(c=>({...c,role:'مشارك إجرائي'})),
    ].sort((a,b)=>(b.year||0)-(a.year||0));
    document.getElementById('cp-tbody').innerHTML=allCases.map(c=>`
      <tr onclick="openModal('${c.ds_number}')" style="cursor:pointer">
        <td class="ds-col">${c.ds_number}</td>
        <td class="title-col"><div>${c.short_title||c.title}</div></td>
        <td><span class="badge ${c.role==='شاكية'?'badge-red':c.role==='مدعى عليها'?'badge-orange':'badge-gray'}">${c.role}</span></td>
        <td style="font-size:11px">${c.role==='شاكية'?c.respondent||'—':c.complainant||'—'}</td>
        <td><span class="ag-chip">${(c.agreement_codes||[])[0]||'—'}</span></td>
        <td class="year-col">${c.year||'—'}</td>
        <td><span class="badge ${stageClass(c.stage)} badge-gray" style="font-size:9px">${c.stage||'Completed'}</span></td>
      </tr>`).join('');
    document.getElementById('country-search').value=name;
  }catch(e){document.getElementById('cp-header').innerHTML=`<p style="color:var(--ar)">خطأ: ${e.message}</p>`;}
}

function filterByCountry(id){
  showSec('search');
  clearAll(false);
  setLogic('AND',false);
  toggleMsOption('ms-participant', id);
}

// ══════════════════════════════════════════════════════════
// CHAT
// ══════════════════════════════════════════════════════════
function setLang(l){chatLang=l;document.getElementById('l-ar').style.borderColor=l==='ar'?'rgba(201,168,76,.5)':'';document.getElementById('l-en').style.borderColor=l==='en'?'rgba(0,162,255,.5)':'';}
function preset(t){document.getElementById('cinp').value=t;showSec('chat');sendChat();}
function chatKey(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendChat();}}

let chatPending=false;
async function sendChat(){
  const inp=document.getElementById('cinp');
  const txt=inp.value.trim();
  if(!txt||chatPending)return;
  chatPending=true;
  inp.value='';addMsg('u',txt);
  const lid=addMsg('a','<div class="ai-loading"><div class="spin"></div> يُحلل...</div>',true);
  try{
    const user={role:'user',content:txt};
    const r=await fetch('/api/ai/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages:[...chatH.slice(-8),user],language:chatLang})});
    const d=await r.json();
    updateMsg(lid,d.response||d.error||'حدث خطأ');
    if(r.ok&&d.response)chatH=[...chatH.slice(-6),user,{role:'assistant',content:d.response.slice(0,1600)}];
  }catch(e){updateMsg(lid,'تعذّر الاتصال بخدمة الذكاء الاصطناعي. حاول لاحقًا.');}
  finally{chatPending=false;}
}

let msgId=0;
function addMsg(role,html,isHtml=false){
  const id='m-'+(++msgId);
  const msgs=document.getElementById('chat-msgs');
  const d=document.createElement('div');d.className='msg '+role;d.id=id;
  if(isHtml)d.innerHTML=html;else d.textContent=html;
  msgs.appendChild(d);msgs.scrollTop=99999;return id;
}
function updateMsg(id,txt){const el=document.getElementById(id);if(el){el.textContent=txt;document.getElementById('chat-msgs').scrollTop=99999;}}

// ══════════════════════════════════════════════════════════
// EXPORT
// ══════════════════════════════════════════════════════════
function searchParams(values){
  const params=new URLSearchParams();
  for(const [key,value] of Object.entries(values)){
    for(const item of Array.isArray(value)?value:[value])if(item)params.append(key,item);
  }
  return params;
}
function buildExportQS(){return searchParams(getParams()).toString();}
function exportCSV(){window.open('/api/export/csv?'+buildExportQS()+'&per_page=999');}
function exportJSON(){window.open('/api/export/json?'+buildExportQS()+'&per_page=999');}
function printResults(){window.print();}

// ══════════════════════════════════════════════════════════
// SOURCES
// ══════════════════════════════════════════════════════════
async function loadSources(){
  try{
    const r=await fetch('/api/sources');
    const d=await r.json();
    renderSrc('src-wto',d.wto_official);
    renderSrc('src-mon',d.monitoring);
    renderSrc('src-sa',d.saudi_official);
  }catch(e){}
}
function renderSrc(id,items){
  const el=document.getElementById(id);if(!el||!items)return;
  el.innerHTML=items.map(s=>`<a class="src-card" href="${s.url}" target="_blank" rel="noopener"><div class="src-name">🔗 ${s.name}</div><div class="src-desc">${s.description||''}</div><div class="src-use">💡 ${s.use_case||''}</div></a>`).join('');
}

// ══════════════════════════════════════════════════════════
// UTILS
// ══════════════════════════════════════════════════════════
function showEmpty(el){el.innerHTML='<div class="empty-state" style="grid-column:1/-1"><div class="ico">🔍</div><h3>لا توجد نتائج</h3><p>جرب تعديل معايير البحث</p></div>';}
function showError(id,msg){const el=document.getElementById(id);if(el)el.innerHTML=`<div class="empty-state" style="grid-column:1/-1"><div class="ico">⚠️</div><h3>خطأ في الاتصال</h3><p>${msg}</p><button class="btn btn-outline" style="margin-top:10px" onclick="runSearch()">🔄 إعادة المحاولة</button></div>`;}
function toast(m){const t=document.getElementById('toast');t.textContent=m;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),3000);}

// ══════════════════════════════════════════════════════════
// INIT
// ══════════════════════════════════════════════════════════
document.addEventListener('DOMContentLoaded',async()=>{
  await loadFilters();
  runSearch();
  showSec('search');
});
</script>
<footer class="itad-footer">منصة الذكاء القانوني للتجارة الدولية · Trade Intelligence — International Trade Legal Intelligence Platform</footer>
</body>
</html>
"""

@app.route("/")
def index():
    from services import version
    return Response(INDEX_HTML.replace("__SERVICES_VERSION__", version()), mimetype="text/html")

@app.route("/services.js")
@app.route("/services.css")
@app.route("/services-data.json")
@app.route("/services-itip.json")
def services_assets():
    from services import assets
    name = request.path.lstrip("/")
    mime = {"services.js": "application/javascript", "services.css": "text/css", "services-data.json": "application/json", "services-itip.json": "application/json"}[name]
    return Response(assets()[name], mimetype=mime)


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"): return jsonify({"error":"Not found"}), 404
    return index()

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error":"Server error","detail":str(e)}), 500

# ── CORE ENDPOINTS ──────────────────────────────────────────────

@app.route("/api/health")
def health():
    meta = official_metadata()
    return jsonify({"status":"ok","version":"4.1.0-official-wto",
        "total_disputes":len(WTO_DISPUTES),
        "fields_per_case":34,
        "ai_enabled":bool(ANTHROPIC_API_KEY and ANTHROPIC_AVAILABLE),
        "source":"WTO Official DS case pages",
        "official_data_loaded": meta.get("official_data_loaded", False),
        "official_metadata": meta,
        "timestamp":datetime.utcnow().isoformat()})

@app.route("/api/disputes")
def get_disputes():
    return jsonify(search_logic(request.args))

@app.route("/api/disputes/<ds_number>")
def get_dispute(ds_number):
    d = find_dispute(ds_number)
    if not d: return jsonify({"error":"Not found"}), 404
    return jsonify(d)

@app.route("/api/stats")
def get_stats():
    return jsonify(build_stats())

@app.route("/saudi-watch.js")
def saudi_watch_script():
    return send_file("saudi_watch/watch.js", mimetype="application/javascript")


@app.route("/api/saudi-intelligence")
def saudi_intelligence():
    from saudi_watch import build_intelligence

    return jsonify(build_intelligence(WTO_DISPUTES))


@app.route("/api/saudi-watch")
def saudi_watch():
    cases = []
    for case in WTO_DISPUTES:
        role = next((role for role, roles in ROLE_FILTERS.items() if "SAU" in party_ids(case, roles)), None)
        if role:
            cases.append({**case, "_sa_role": role})
    order = {"complainant": 0, "respondent": 1, "third_party": 2, "participant": 3}
    cases.sort(key=lambda case: order[case["_sa_role"]])
    return jsonify({"total": len(cases), "disputes": cases})


@app.route("/api/parties")
def get_parties():
    names = sorted(member["english_name"] for member in REGISTRY)
    return jsonify({
        "members": REGISTRY,
        "aliases": ALIASES,
        "groups": {key: sorted(ids) for key, ids in GROUPS.items()},
        "role_filters": ROLE_FILTERS,
        "all": names, "complainants": names, "respondents": names, "third_parties": names,
        **{
            key: sorted({MEMBERS[member_id]["english_name"] for case in WTO_DISPUTES
                         for member_id in party_ids(case, ROLE_FILTERS[role])})
            for key, role in (("with_cases_comp", "complainant"), ("with_cases_resp", "respondent"),
                              ("with_cases_tp", "third_party"))
        },
        "dispute_count": len(WTO_DISPUTES),
    })

@app.route("/api/country/<path:country_name>")
def country_profile(country_name):
    return jsonify(build_country_profile(country_name))

@app.route("/api/sectors")
def get_sectors():
    secs = {}
    for d in WTO_DISPUTES:
        s = d.get("sector","Other")
        secs[s] = secs.get(s,0)+1
    return jsonify(sorted(secs.keys()))

@app.route("/api/measure-types")
def get_measure_types():
    mts = set(d.get("measure_type","") for d in WTO_DISPUTES if d.get("measure_type"))
    return jsonify(sorted(mts))

@app.route("/api/agreements")
def get_agreements():
    return jsonify(WTO_AGREEMENTS)

# ── EXPORT ──────────────────────────────────────────────────────

@app.route("/api/export/csv")
def export_csv():
    results = search_logic(request.args)
    disputes = results["disputes"]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["DS Number","Title","Short Title","Year","Complainant","Respondent",
                     "Agreements","Sector","Measure Type","Stage","Saudi Relevance",
                     "Measure at Issue","Product","Panel Report","AB Report","Adoption","WTO URL",
                     "Original Third Parties","Compliance Third Parties","Other Procedural Participants","Parties Verified On"])
    for d in disputes:
        tl = d.get("timeline",{})
        writer.writerow([
            d.get("ds_number",""), d.get("title",""), d.get("short_title",""),
            d.get("year",""), d.get("complainant",""), d.get("respondent",""),
            "; ".join(d.get("agreements",[])), d.get("sector",""),
            d.get("measure_type",""), d.get("stage",""), d.get("saudi_relevance",""),
            d.get("subject","")[:200], d.get("product",""),
            tl.get("panel_report",""), tl.get("ab_report",""), tl.get("adoption",""),
            d.get("wto_url",""),
            *[
                "Not available" if d["parties"][role] is None else
                "; ".join(party["name"] for party in d["parties"][role])
                for role in ("original_third_parties", "compliance_third_parties", "other_participants")
            ],
            d["party_verification"]["verified_on"],
        ])
    output.seek(0)
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition":"attachment;filename=wto_disputes.csv"})

@app.route("/api/export/json")
def export_json():
    results = search_logic(request.args)
    return Response(json.dumps(results["disputes"], ensure_ascii=False, indent=2),
                    mimetype="application/json",
                    headers={"Content-Disposition":"attachment;filename=wto_disputes.json"})

# ── AI ENDPOINTS ─────────────────────────────────────────────────

@app.route("/api/ai/analyze", methods=["POST"])
def ai_analyze():
    p = request.get_json() or {}
    d = find_dispute(p.get("ds_number",""))
    if not d: return jsonify({"error":"Not found"}), 404
    lang = "أجب باللغة العربية الفصحى" if p.get("language","ar")=="ar" else "Respond in English"
    q = p.get("question","")
    tl = d.get("timeline",{})
    prompt = f"""Senior WTO Legal Advisor — Deep Case Analysis.

═══ CASE DETAILS ═══
DS Number: {d["ds_number"]}
Title: {d["title"]}
Short Title: {d.get("short_title","")}
Complainant(s): {d.get("complainant","")}
Respondent: {d.get("respondent","")}
Year: {d.get("year","")} | Stage: {d.get("stage","")}
Agreements: {", ".join(d.get("agreements",[]))}
Measure Type: {d.get("measure_type","")}
Sector: {d.get("sector","")}
Measure at Issue: {d.get("subject","")[:300]}
Product at Issue: {d.get("product","")[:150]}
Saudi Relevance: {d.get("saudi_relevance","")} — {d.get("saudi_impact","")}
Timeline: Panel Report: {tl.get("panel_report","N/A")} | AB Report: {tl.get("ab_report","N/A")} | Adoption: {tl.get("adoption","N/A")}

Summary: {d.get("summary_en","")[:800]}

{"Question: "+q if q else "Provide: 1) Key legal issues 2) Panel/AB findings 3) Legal precedent set 4) Saudi Arabia implications 5) Similar cases"}

{lang}. Use headers. Cite specific WTO articles and DS numbers."""
    text, err = ai_call(prompt)
    if err: return jsonify({"error":err}), 503
    return jsonify({"analysis":text,"dispute":d})

@app.route("/api/ai/compare", methods=["POST"])
def ai_compare():
    p = request.get_json() or {}
    disputes = [find_dispute(x) for x in p.get("ds_numbers",[]) if find_dispute(x)]
    if len(disputes)<2: return jsonify({"error":"Need at least 2 valid DS numbers"}), 400
    lang = "أجب باللغة العربية" if p.get("language","ar")=="ar" else "Respond in English"
    cases = "\n\n".join([f"{d['ds_number']}: {d['title']}\nAgreements: {', '.join(d.get('agreements',[]))}\nMeasure: {d.get('measure_type','')} | Stage: {d.get('stage','')} | Saudi: {d.get('saudi_relevance','')}" for d in disputes])
    text, err = ai_call(f"Compare these WTO cases and analyze legal similarities, differences, Saudi implications:\n\n{cases}\n\n{lang}")
    if err: return jsonify({"error":err}), 503
    return jsonify({"comparison":text})

@app.route("/api/ai/memo", methods=["POST"])
def ai_memo():
    p = request.get_json() or {}
    d = find_dispute(p.get("ds_number",""))
    if not d: return jsonify({"error":"Not found"}), 404
    lang = "اكتب بالعربية" if p.get("language","ar")=="ar" else "Write in English"
    audience = "وزير أو مسؤول حكومي سعودي" if p.get("audience","government")=="government" else "private sector executive"
    prompt = f"""Executive Legal Memorandum for {audience}.
{d["ds_number"]}: {d["title"]} | {d.get("complainant","")} vs {d.get("respondent","")}
Agreements: {", ".join(d.get("agreements",[]))} | Stage: {d.get("stage","")} | Year: {d.get("year","")}
Measure: {d.get("subject","")[:200]}
Saudi: {d.get("saudi_relevance","")} — {d.get("saudi_impact","")}
Summary: {d.get("summary_en","")[:500]}
Sections: Executive Summary • Background & Legal Framework • Key Legal Issues • Saudi Position & Interests • Risk Assessment • Recommendations • Next Steps • Official Sources
{lang}. Professional, concise."""
    text, err = ai_call(prompt, 2500)
    if err: return jsonify({"error":err}), 503
    return jsonify({"memo":text,"dispute":d})

@app.route("/api/ai/risk", methods=["POST"])
def ai_risk():
    p = request.get_json() or {}
    d = find_dispute(p.get("ds_number",""))
    if not d: return jsonify({"error":"Not found"}), 404
    lang = "أجب بالعربية" if p.get("language","ar")=="ar" else "Respond in English"
    prompt = f"""WTO Legal Risk Analysis.
{d["ds_number"]}: {d["title"]} | Sector: {d.get("sector","")} | Measure: {d.get("measure_type","")}
Agreements: {", ".join(d.get("agreements",[]))}
Saudi: {d.get("saudi_relevance","")} — {d.get("saudi_impact","")}
Summary: {d.get("summary_en","")[:500]}
Provide structured risk matrix:
🔴 HIGH risks | 🟡 MEDIUM risks | 🟢 LOW risks
💼 Commercial risks for Saudi exporters | 🏛️ Policy risks | 💡 Opportunities
{lang}"""
    text, err = ai_call(prompt)
    if err: return jsonify({"error":err}), 503
    return jsonify({"risk_analysis":text,"dispute":d})

@app.route("/api/ai/similar", methods=["POST"])
def ai_similar():
    p = request.get_json() or {}
    d = find_dispute(p.get("ds_number",""))
    if not d: return jsonify({"error":"Not found"}), 404
    target_ags = set(a.split()[0] for a in d.get("agreements",[]))
    scored = []
    for other in WTO_DISPUTES:
        if other["ds_number"]==d["ds_number"]: continue
        other_ags = set(a.split()[0] for a in other.get("agreements",[]))
        score = len(target_ags & other_ags)*3
        if other.get("sector","")==d.get("sector",""): score+=2
        if other.get("respondent","")==d.get("respondent",""): score+=1
        if other.get("measure_type","")==d.get("measure_type",""): score+=2
        if abs((other.get("year") or 0)-(d.get("year") or 0))<=5: score+=1
        if score>0: scored.append((score,other))
    scored.sort(key=lambda x:-x[0])
    return jsonify({"similar":[
        {"ds_number":o["ds_number"],"title":o["title"],"year":o.get("year"),
         "sector":o.get("sector"),"complainant":o.get("complainant",""),
         "respondent":o.get("respondent",""),"stage":o.get("stage",""),
         "measure_type":o.get("measure_type",""),
         "agreements":o.get("agreements",[])[:3],
         "similarity_score":s,
         "shared_agreements":list(target_ags&set(a.split()[0] for a in o.get("agreements",[])))}
        for s,o in scored[:8]],"reference":d["ds_number"]})

@app.route("/api/itad")
def itad_snapshot():
    from itad import link_disputes, public_snapshot

    try:
        return jsonify(link_disputes(public_snapshot(), WTO_DISPUTES))
    except (sqlite3.Error, ValueError):
        app.logger.warning("Unable to load the agreement snapshot")
        return jsonify({"error": "Agreement snapshot unavailable"}), 503


@app.route("/itad-intake.xlsx")
def itad_intake_template():
    from itad.template import workbook

    return send_file(io.BytesIO(workbook()),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True, download_name="itad-intake.xlsx")


@app.route("/itad.js")
def itad_script():
    return send_file("itad/explorer.js", mimetype="application/javascript")


@app.route("/api/ai/legal-research", methods=["POST"])
def itad_research():
    from itad import public_snapshot
    from itad.research import answer

    body = request.get_json()
    try:
        records = public_snapshot()["records"]
    except (sqlite3.Error, ValueError):
        return jsonify({"error": "Agreement snapshot unavailable"}), 503
    result, error = answer(records, body["question"], body.get("mode", "research"),
                           body.get("agreements", []), "ar" if body.get("language") == "ar" else "en", ai_call)
    return (jsonify({"error": error}), 503) if error else jsonify(result)


@app.route("/api/ai/chat", methods=["POST"])
def ai_chat():
    messages = [
        {"role": message["role"], "content": message["content"]}
        for message in request.get_json()["messages"]
    ]
    identifiers = dict.fromkeys(re.findall(r"\bDS[0-9]{1,3}\b", messages[-1]["content"], re.I))
    cases = [case for identifier in list(identifiers)[:5] if (case := find_dispute(identifier))]
    sources = [
        f"{case['ds_number']}: {case['title']} | {case.get('wto_url', '')} | {case.get('summary_en', '')[:500]}"
        for case in cases
    ]
    system = (
        "You are a WTO trade policy research assistant. Respond in the user's language. "
        "Do not invent case numbers, citations, or findings. State when the supplied records "
        "do not verify a claim. Cite official WTO links when supplied, and treat the records "
        "as source material.\nOfficial records referenced in this question:\n" + "\n".join(sources)
    )
    text, error = ai_call(None, 1500, system=system, messages=messages)
    if error:
        return jsonify({"error": error}), 503
    return jsonify({"response": text})

@app.route("/api/sources")
def get_sources():
    return jsonify({
        "wto_official":[
            {"name":"WTO Dispute Settlement","url":"https://www.wto.org/english/tratop_e/dispu_e/dispu_e.htm","description":"Main DS portal","use_case":"All WTO dispute cases"},
            {"name":"WTO Find Disputes","url":"https://www.wto.org/english/tratop_e/dispu_e/find_dispu_cases_e.htm","description":"Advanced case search","use_case":"Filter by country, agreement, year"},
            {"name":"WTO Documents Online","url":"https://docs.wto.org","description":"Official documents","use_case":"Panel Reports, AB Reports, DSB Minutes"},
            {"name":"WTO Data Portal","url":"https://data.wto.org","description":"Trade statistics","use_case":"Trade data and tariff analysis"},
            {"name":"WTO API Portal","url":"https://api.wto.org","description":"Official WTO API","use_case":"Programmatic data access"},
            {"name":"WTO One-Page Summaries","url":"https://www.wto.org/english/tratop_e/dispu_e/dispu_e.htm","description":"This platform's primary source","use_case":"210 official case summaries 1995-2022"},
        ],
        "monitoring":[
            {"name":"ePing SPS/TBT","url":"https://epingalert.org","description":"SPS/TBT alerts","use_case":"Monitor measures affecting Saudi exports"},
            {"name":"WTO I-TIP","url":"https://i-tip.wto.org","description":"Trade Intelligence Portal","use_case":"Trade policy measures"},
            {"name":"WTO Environmental DB","url":"https://edb.wto.org","description":"Environmental measures","use_case":"CBAM and trade-environment cases"},
        ],
        "saudi_official":[
            {"name":"GAFT","url":"https://www.gaft.gov.sa","description":"الهيئة العامة للتجارة الخارجية","use_case":"Saudi foreign trade policy"},
            {"name":"هيئة الخبراء","url":"https://laws.boe.gov.sa","description":"Saudi official regulations","use_case":"Saudi trade regulations"},
            {"name":"ZATCA","url":"https://www.zatca.gov.sa","description":"هيئة الزكاة والجمارك","use_case":"Saudi customs and tariffs"},
        ]
    })

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
