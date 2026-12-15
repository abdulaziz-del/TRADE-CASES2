/* International Agreements is a module of the existing ITAD application. */
const ITAD = (() => {
  let snapshot, fetching, request, showCase, root;
  let language = "ar", view = "explorer", requestedView = null, page = 1;
  const filter = {q:"", parties:[], types:[], status:"", topic:"", article:"", logic:"AND", region:"", source:"", verification:""};
  const statusNames = {
    "not-verified":["الحالة غير متحققة","Status not verified"], "in-force":["نافذ بحسب المصدر","In force per source"],
    "under-negotiation":["قيد التفاوض","Under negotiation"], "negotiations-concluded":["اختتم التفاوض","Negotiations concluded"],
    "signed":["موقّع","Signed"], "pending-ratification":["بانتظار التصديق","Pending ratification"],
    "provisional":["يطبق مؤقتًا","Provisionally applied"], "partially-in-force":["نافذ جزئيًا","Partially in force"],
    "suspended":["معلّق","Suspended"], "terminated":["منتهٍ","Terminated"], "expired":["منقضٍ","Expired"],
    "superseded":["مستبدل","Superseded"],
  };
  const typeNames = {
    "wto-multilateral":["متعدد الأطراف في WTO","WTO multilateral"], "wto-plurilateral":["متعدد الأطراف محدود العضوية","WTO plurilateral"],
    bit:["اتفاقية استثمار ثنائية","Bilateral investment treaty"],
    "international-investment-agreement":["اتفاقية استثمار دولية","International investment agreement"], rta:["اتفاق إقليمي","Regional trade agreement"], fta:["تجارة حرة","Free trade agreement"],
    "economic-integration":["تكامل اقتصادي","Economic integration"], "customs-union":["اتحاد جمركي","Customs union"],
    "partial-scope":["نطاق جزئي","Partial scope agreement"], "protocol":["بروتوكول","Protocol"], accession:["انضمام","Accession"], "amendment-protocol":["بروتوكول تعديل","Amendment protocol"],
    services:["الخدمات","Services"], "investment-provisions":["أحكام استثمارية","Investment provisions"], ip:["الملكية الفكرية","Intellectual property"],
    procurement:["مشتريات حكومية","Procurement"], "dispute-settlement":["تسوية المنازعات","Dispute settlement"],
  };
  const views = {
    explorer:["استكشاف الاتفاقيات","Agreement explorer"], saudi:["السعودية والخليج","Saudi Arabia and GCC"],
    compare:["مقارنة المواد","Compare provisions"], research:["البحث القانوني","Legal research"],
    sources:["المصادر وجودة البيانات","Sources and data quality"],
  };
  const modes = {
    research:["مساعد البحث","Research assistant"], comparison:["مقارنة بالذكاء الاصطناعي","AI comparison"],
    "wto-consistency":["اتساق مع WTO","WTO consistency"], investment:["تحليل الاستثمار","Investment analysis"],
    negotiation:["مساعد التفاوض","Negotiation assistant"], translation:["مراجعة الترجمة","Translation review"],
    obligations:["استخراج الالتزامات","Obligation extraction"],
  };
  const gcc = new Set(["SAU","BHR","KWT","OMN","QAT","ARE","IIA-groupings-37"]);
  const t = (ar,en) => language === "ar" ? ar : en;
  const title = record => t(record.title_ar || record.title,record.title);
  const regionalSource = "https://rtais.wto.org/";
  const regional = record => record.id.startsWith("RTA-");
  const unctad = record => record.id.startsWith("UNCTAD-");
  const shortTitle = (record,members = snapshot?.members) => {
    const original = record.short_title || record.title;
    if (language !== "ar") return original;
    if (record.title_ar) return record.title_ar;
    const year = original.match(/ BIT \((\d{4})\)$/)?.[1];
    if (unctad(record) && record.types.includes("bit") && record.parties.length === 2 && year) {
      return "اتفاقية الاستثمار الثنائية بين " +
        record.parties.map(p => memberName(p.id,members)).join(" و") + " (" + year + ")";
    }
    return original;
  };
  const status = value => statusNames[value] ? t(...statusNames[value]) : value;
  const agreementStatus = record => unctad(record) && record.source_status === "Signed (not in force)" ?
    t("موقّعة ولم تدخل حيز النفاذ", "Signed (not in force)") : status(record.legal_status);
  const signature = record => record.source_dates?.signature;
  const entryDate = record => record.source_dates?.entry_into_force || record.entry_into_force;
  const noData = () => t("غير متاح", "Unavailable");
  const missing = () => t("غير متحقق","Not verified");
  function el(tag,text,classes) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (classes) node.className = classes;
    return node;
  }
  function btn(text,action) {
    const button = el("button",text,"btn btn-ghost btn-sm");
    button.type = "button";
    button.onclick = action;
    return button;
  }
  function official(url,text) {
    const link = el("a",text);
    if (typeof url === "string" && url.startsWith("https://")) {
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
    return link;
  }
  function agreementLinkLabel(item,languageNames = new Intl.DisplayNames([language],{type:"language"})) {
    const labels = {
      text:t("النص","Text"),
      annex:t("الملاحق","Annexes"),
      catalog:t("صفحة الوثائق","Documents page"),
      "official document index":t("صفحة ملف الانضمام","Accession package page"),
      "working-party-report":t("تقرير فريق العمل","Working party report"),
      "goods-schedule":t("جدول السلع","Goods schedule"),
      "services-schedule":t("جدول الخدمات","Services schedule"),
      protocol:t("بروتوكول الانضمام","Accession protocol"),
      decision:t("قرار الانضمام","Accession decision"),
    };
    const code = item.label || item.language;
    const languageLabel = /^[a-z]{2,3}$/i.test(code || "") ? languageNames.of(code) : code;
    const label = labels[item.kind] || labels.text;
    return languageLabel ? label+" ("+languageLabel+")" : label;
  }
  function card(parent,label) {
    const box = el("section",null,"card itad-card");
    box.append(el("h3",label,"card-title"));
    parent.append(box);
    return box;
  }
  function field(parent,label,value) {
    const line = el("p");
    line.append(el("strong",label+" · "), value instanceof Node ? value : el("span",value || missing()));
    parent.append(line);
  }
  function select(entries, value, multiple = false) {
    const list = el("select",null,"select");
    list.multiple = multiple;
    if (multiple) list.size = 5;
    for (const [id,text] of entries) {
      const option = el("option",text);
      option.value = id;
      option.selected = multiple ? value.includes(id) : id === value;
      list.append(option);
    }
    return list;
  }
  function labeled(parent,name,input) {
    const label = el("label",null,"form-group");
    label.append(el("span",name,"form-label"),input);
    parent.append(label);
  }
  function multiDropdown(parent,label,entries,values,onChange) {
    const group=el("details",null,"form-group ms-container itad-multi");
    const trigger=el("summary",null,"ms-display");
    const preview=el("span");
    trigger.append(el("span",label),preview,el("span","▾"));
    const panel=el("div",null,"itad-multi-panel");
    const search=el("input",null,"ms-search");
    search.type="search";
    search.placeholder=t("ابحث في الخيارات","Search options");
    search.setAttribute("aria-label",t("ابحث في","Search")+" "+label);
    const list=el("div");
    const noResults=el("p",t("لا توجد خيارات مطابقة","No matching options"),"ms-option");
    const selected=new Set(values);
    const updatePreview=()=>{
      preview.textContent=selected.size ? t("المحدد: ","Selected: ")+selected.size : t("الكل","All");
    };
    const searchKey=value=>norm(value).normalize("NFKD").replace(/\p{M}/gu,"").replace(/[أإآ]/g,"ا");
    const options=entries.map(([key,name,aliases=[]])=>{
      const row=el("label",null,"ms-option");
      const checkbox=el("input");
      checkbox.type="checkbox";
      checkbox.value=key;
      checkbox.checked=selected.has(key);
      checkbox.onchange=()=>{
        if (checkbox.checked) selected.add(key);
        else selected.delete(key);
        updatePreview();
        onChange([...selected]);
      };
      row.append(checkbox,el("span",name));
      list.append(row);
      return {row, searchable:searchKey([name,...aliases].join(" "))};
    });
    search.oninput=()=>{
      const term=searchKey(search.value);
      let matches=0;
      for (const {row,searchable} of options) {
        row.hidden=!searchable.includes(term);
        if (!row.hidden) matches++;
      }
      noResults.hidden=matches>0;
    };
    group.ontoggle=()=>{
      if (!group.open) return;
      for (const other of parent.querySelectorAll(".itad-multi[open]")) {
        if (other!==group) other.open=false;
      }
      search.focus();
    };
    group.onkeydown=event=>{
      if (event.key==="Escape" && group.open) {
        event.preventDefault();
        group.open=false;
        trigger.focus();
      }
    };
    group.onfocusout=event=>{
      if (event.relatedTarget && !group.contains(event.relatedTarget)) group.open=false;
    };
    panel.append(search,list,noResults);
    group.append(trigger,panel);
    updatePreview();
    search.oninput();
    parent.append(group);
  }
  async function loadData(fetcher) {
    if (snapshot) return snapshot;
    if (!fetching) fetching = fetcher("/api/itad").then(async response=>{
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (!Array.isArray(payload.records)) throw new Error("Missing agreement records");
      snapshot = payload;
      return payload;
    }).finally(()=>{fetching=null;});
    return fetching;
  }
  function norm(text) {
    return String(text || "").toLowerCase().replace(/[–‑]/g,"-").replace(/\s+/g," ").trim();
  }
  const recordedParties = record => [...record.parties,...(record.signatories || [])];
  function results(records,state,topics,members) {
    const match = (value,parts) => !parts.length || parts.includes(value);
    const terms = [...state.q.matchAll(/(-?)"([^"]+)"|(-?)([^\s"]+)/g)]
      .map(m=>({exclude:!!(m[1]||m[3]),word:norm(m[2]||m[4])})).filter(x=>x.word);
    return records.filter(record=>{
      if (!match(record.legal_status,state.status?[state.status]:[]) ||
          !match(record.region,state.region?[state.region]:[]) ||
          !match(record.verification,state.verification?[state.verification]:[]) ||
          (state.source && (state.source===regionalSource ? !regional(record) :
            !(record.source||record.source_catalog||"").startsWith(state.source)))) return false;
      if (state.types.length && !state.types.some(type=>record.types.includes(type))) return false;
      if (state.parties.length && !state.parties[state.logic === "AND" ? "every" : "some"](
          id=>recordedParties(record).some(party=>party.id===id))) return false;
      const indexed = record.provisions.filter(p=>(!state.article || norm(p.article) === norm(state.article)) &&
         (!state.topic || p.topics.includes(state.topic)));
      if ((state.topic || state.article) && !indexed.length) return false;
      const searchable = norm([record.id,record.title,record.title_ar,record.short_title,members ? shortTitle(record,members) : null,
        ...indexed.flatMap(p=>[p.title,p.text,...p.topics.flatMap(topic=>topics[topic]||[])])].join(" "));
      if (terms.some(term=>term.exclude && searchable.includes(term.word))) return false;
      const include = terms.filter(term=>!term.exclude);
      return !include.length || include[state.logic === "OR" ? "some" : "every"](term=>searchable.includes(term.word));
    });
  }
  function memberName(id,members = snapshot?.members) {
    const member=members?.[id];
    if (!member) return id;
    return t(member.arabic_name,member.english_name);
  }
  function download(rows,format) {
    const exportRows = rows.map(r=>({id:r.id,title:r.title,title_ar:r.title_ar,
      parties:r.parties.map(p=>p.id).join("; "), signatories:r.signatories.map(p=>p.source_name).join("; "), status:r.legal_status, verification:r.verification,
      source:r.source, verified_on:r.verified_on, version:r.documents[0]?.sha256||""}));
    const keys = ["id","title","title_ar","parties","signatories","status","verification","source","verified_on","version"];
    const quote = value => {
      const safe = /^[\s]*[=+@-]/.test(String(value || "")) ? "'" + value : String(value || "");
      return '"' + safe.replaceAll('"','""') + '"';
    };
    const content = format==="csv" ? "\uFEFF"+[keys.join(","),...exportRows.map(row=>keys.map(key=>quote(row[key])).join(","))].join("\r\n") :
      JSON.stringify({platform:"International Trade Agreements & Disputes Platform", records:rows},null,2);
    const url = URL.createObjectURL(new Blob([content],{type:format==="csv"?"text/csv":"application/json"}));
    const link = el("a");
    link.href=url;
    link.download="ITAD-agreements."+format;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function reportPanel(record) {
    const dialog = el("dialog",null,"itad-overlay");
    dialog.dir=language==="ar"?"rtl":"ltr";
    dialog.append(btn(t("إغلاق","Close"),()=>dialog.close()),el("h2",unctad(record)?shortTitle(record):title(record)));
    field(dialog,t("المعرّف","Identifier"),record.source_id);
    field(dialog,t("الحالة","Status"),agreementStatus(record));
    field(dialog,t("تاريخ التوقيع","Date of signature"),signature(record) || noData());
    field(dialog,t("بدء النفاذ","Entry into force"),entryDate(record) || noData());
    field(dialog,t("الأطراف كما وردت في المصدر","Parties as listed by the source"),
      record.parties.map(p=>memberName(p.id)+" — "+p.role).join("؛ "));
    const verificationNote = record.source_evidence?.card_screenshot ? t(
      "طوبق اسم الاتفاقية وتاريخا التوقيع والنفاذ مع صورة بطاقة WTO. رابطا البطاقة وصفحة EFTA وردا من المستخدم، ولم يُختبرا مباشرةً.",
      record.verification_note) : regional(record) ? t(
      "البيانات من قائمة منظمة التجارة العالمية المحفوظة. أسماء الموقّعين من ملف التصدير عند توفرها. تُعرض روابط البطاقات والنصوص عند التحقق منها.",
      record.verification_note) : record.verification_note;
    field(dialog,t("التحقق","Verification"),record.verification+" · "+record.verified_on+" · "+verificationNote);
    if (unctad(record)) field(dialog,t("العنوان المختصر كما ورد في المصدر","Reported short title"),record.short_title);
    if (record.source) field(dialog,t("السجل الرسمي","Official record"),official(record.source,record.title));
    if (record.source_evidence) {
      if (record.source_catalog) field(dialog,t("المصدر","Source"),official(record.source_catalog,t("صفحة WTO العامة للاتفاقيات الإقليمية","WTO regional trade agreements overview")));
      if (!record.source) field(dialog,t("الرابط الخاص بالسجل","Record-specific link"),t("لم يُتحقق من رابط بطاقة الاتفاقية","Agreement card link has not been verified"));
      field(dialog,t("صف التصدير","Export row"),record.source_evidence.row ? String(record.source_evidence.row) : record.source_id);
      if (regional(record)) {
        const coverageLabels = {Goods:t("السلع","Goods"),Services:t("الخدمات","Services"),
          "Goods & Services":t("السلع والخدمات","Goods & Services")};
        field(dialog,t("الموقّعون المدرجون","Listed signatories"),record.signatories.map(p=>memberName(p.id)).join("؛ ") || noData());
        field(dialog,t("النطاق","Coverage"),coverageLabels[record.coverage] || record.coverage);
        field(dialog,t("نوع الاتفاقية","Agreement type"),record.types.map(key=>t(...typeNames[key])).join("، "));
      }
      field(dialog,t("أساس الإخطار","Notification basis"),record.notification_basis);
      field(dialog,t("الحالة كما وردت","Reported status"),record.source_status);
      const dateLabels = {termination:t("تاريخ الانتهاء","Termination date"),
        notification:t("تاريخ الإخطار","Notification date")};
      for (const [key,value] of Object.entries(record.source_dates || {})) {
        if (value && !["signature","entry_into_force"].includes(key)) field(dialog,dateLabels[key] || key,value);
      }
      if(record.remarks) field(dialog,t("ملاحظات المصدر","Source remarks"),record.remarks);
    }
    field(dialog,t("نطاق الفهرسة","Index coverage"),record.text_coverage);
    if (record.document_catalog) field(dialog,t("صفحة وثائق الاتفاقية","Agreement documents page"),
      official(record.document_catalog,t("صفحة الوثائق","Documents page")));
    if (record.accession_inventory) field(dialog,t("فهرس الانضمامات المكتملة","Completed accessions index"),
      official(record.accession_inventory,t("الفهرس الرسمي","Official index")));
    for (const item of record.document_links || []) {
      const label = agreementLinkLabel(item);
      field(dialog,label,official(item.url,item.title || label));
    }
    for (const d of record.documents) {
      field(dialog,t("عرض الوثيقة الرسمية","Open official document"),official(d.url,d.title));
      field(dialog,t("بصمة الوثيقة SHA-256","Document SHA-256"),d.sha256);
    }
    for (const ref of record.references||[]) field(dialog,ref.symbol,official(ref.url,t("فهرس الانضمام","Accession inventory")));
    const provisions = card(dialog,t("المواد المفهرسة","Indexed provisions"));
    if (!record.provisions.length) provisions.append(el("p",missing()));
    for (const provision of record.provisions) {
      const fold = el("details");
      fold.append(el("summary",provision.title),el("p",provision.text,"itad-excerpt"),
                  official(provision.url,t("النص الرسمي وسياقه","Official text and context")));
      provisions.append(fold);
    }
    const relations = card(dialog,t("قضايا WTO ذات الصلة","Related WTO disputes"));
    for (const relation of record.reviewed_dispute_links) {
      relations.append(btn(relation.dispute,()=>{dialog.close();showCase(relation.dispute);}));
      field(relations, relation.reference, relation.status+" · "+relation.text+" "+(relation.paragraph||""));
      field(relations,t("المصدر","Source"),official(relation.source.url,relation.source.title));
      for (const authority of relation.authority || []) {
        field(relations,t("حجية التقرير","Report authority"),
              [authority.kind,authority.symbol,authority.adoption,authority.appeal,authority.limitation].filter(Boolean).join(" · "));
      }
    }
    const tags = el("details");
    tags.append(el("summary",t("قضايا مصنفة بالاتفاقية فقط","Disputes with agreement tags only")+" ("+record.disputes.length+")"));
    for (const item of record.disputes) tags.append(btn(item.id,()=>{dialog.close();showCase(item.id);}));
    relations.append(tags);
    dialog.addEventListener("close",()=>dialog.remove(),{once:true});
    document.body.append(dialog);
    dialog.showModal();
  }
  function dateKey(value) {
    if (!value) return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
    const numeric = value.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    if (numeric) return [numeric[3],numeric[2],numeric[1]].join("-");
    const named = value.match(/^(\d{2})-([A-Za-z]{3})-(\d{4})$/);
    if (named) {
      const month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ").indexOf(named[2]) + 1;
      if (month) return [named[3],String(month).padStart(2,"0"),named[1]].join("-");
    }
    return "";
  }
  const partiesText = record => [...new Set(recordedParties(record).map(p=>memberName(p.id)))].join(t("، ",", "));
  const columns = [
    {label:["الرقم","No."]},
    {label:["العنوان المختصر","Short title"], key:"title", value:shortTitle},
    {label:["الحالة","Status"], key:"status", value:agreementStatus},
    {label:["الأطراف","Parties"], key:"parties", value:partiesText},
    {label:["تاريخ التوقيع","Date of signature"], key:"signature", value:r=>dateKey(signature(r)), descending:true},
    {label:["تاريخ بدء النفاذ","Date of entry into force"], key:"date", value:r=>dateKey(entryDate(r)), descending:true},
    {label:["النص","Text"]},
  ];
  function table(parent,items,offset,sort,changeSort) {
    const wrapper=el("div",null,"tbl-wrapper itad-table-wrap"), table=el("table",null,"itad-table");
    wrapper.tabIndex=0;
    wrapper.setAttribute("role","region");
    wrapper.setAttribute("aria-label",t("نتائج الاتفاقيات","Agreement results"));
    const head=el("thead"), headers=el("tr"), body=el("tbody");
    const languageNames=new Intl.DisplayNames([language],{type:"language"});
    for (const {label,key} of columns) {
      const th=el("th");
      th.scope="col";
      const labelText=t(...label);
      if (key) {
        const active = key === sort.key;
        if (active) th.setAttribute("aria-sort",sort.descending?"descending":"ascending");
        th.append(btn(labelText + (active ? (sort.descending?" ↓":" ↑") : ""),()=>changeSort(key)));
      } else th.textContent=labelText;
      headers.append(th);
    }
    head.append(headers);
    for (const [index,record] of items.entries()) {
      const row=el("tr"), name=el("td"), links=el("td"), dates=[signature(record),entryDate(record)];
      const short=shortTitle(record);
      const details=btn(record.source?t("تفاصيل الاتفاقية","Agreement details"):short,()=>reportPanel(record));
      if (record.source) {
        const sourceTitle=official(record.source,short);
        sourceTitle.dir="auto";
        name.append(sourceTitle);
      }
      details.dir="auto";
      name.append(details);
      if (!record.source && record.source_catalog) {
        name.append(official(record.source_catalog,t("صفحة WTO العامة","WTO overview")));
      }
      const documents = new Map([...record.documents,...(record.document_links || [])]
        .filter(item=>item.url?.startsWith("https://")).map(item=>[record.accession_inventory ? item.kind+" "+item.url : item.url,item]));
      for (const item of documents.values()) {
        links.append(official(item.url,agreementLinkLabel(item,languageNames)));
      }
      if (record.document_catalog && !documents.has(record.document_catalog)) {
        links.append(official(record.document_catalog,t("صفحة الوثائق","Documents page")));
      }
      const hasText = [...documents.values()].some(item=>!["catalog","annex"].includes(item.kind));
      if (regional(record) ? !hasText : !documents.size) links.append(el("span",regional(record)?
        t("رابط النص المباشر غير متحقق","Direct text link unverified"):noData()));
      row.append(el("td",String(offset+index+1)),name,el("td",agreementStatus(record)),el("td",partiesText(record)||noData()),
        ...dates.map(date=>{
          const cell=el("td",date||noData(),"itad-date");
          cell.dir=date?"ltr":"auto";
          return cell;
        }),links);
      body.append(row);
    }
    table.append(head,body);
    wrapper.append(table);
    parent.append(wrapper);
  }
  function explorer(parent,saudi) {
    let sort={key:"title",descending:false};
    const data = saudi ? snapshot.records.filter(r=>recordedParties(r).some(p=>gcc.has(p.id))) : snapshot.records;
    if (saudi) {
      const box=card(parent,t("الارتباط الرسمي بالسعودية والخليج","Recorded Saudi and GCC relationships"));
      box.append(el("p",t("يعرض هذا القسم الأطراف والموقّعين كما وردوا في المصادر. تطبيق اتفاق خليجي على السعودية أو ارتباطه بنظام سعودي يتطلب تحققًا مستقلًا.",
        "This view uses recorded parties and listed signatories. GCC-wide applicability and domestic legal mappings require separate verification.")));
    }
    const controls=el("div",null,"filter-grid itad-card"), output=el("div"), toolbar=el("div",null,"itad-toolbar");
    parent.append(controls,toolbar,output);
    const text=(label,key,placeholder="")=>{
      const input=el("input",null,"input");
      input.value=filter[key];
      input.placeholder=placeholder;
      input.oninput=()=>{filter[key]=input.value;page=1;refresh();};
      labeled(controls,label,input);
    };
    const setFilter=(key,value)=>{filter[key]=value;page=1;refresh();};
    const choose=(label,key,entries)=>{
      const selector=select(entries,filter[key]);
      selector.dataset.filter=key;
      selector.onchange=()=>setFilter(key,selector.value);
      labeled(controls,label,selector);
    };
    text(t("النص أو عنوان الاتفاقية","Treaty title or text"),"q",t('عبارة "مطابقة" أو -استبعاد','"exact phrase" or -exclude'));
    text(t("رقم المادة","Article number"),"article","II");
    const parties=[...new Set(data.flatMap(r=>recordedParties(r).map(p=>p.id)))];
    const sortLabels=(a,b)=>a[1].localeCompare(b[1],language);
    multiDropdown(controls,t("الأطراف","Parties"),parties.map(id=>{
      const member=snapshot.members[id];
      return [id,memberName(id),[member.english_name,member.arabic_name,...(member.recorded_names || []),
        ...(member.alternative_names || []),...(member.historical_names || [])]];
    }).sort(sortLabels),filter.parties,values=>setFilter("parties",values));
    const types=[...new Set(data.flatMap(r=>r.types))]
      .map(key=>[key,typeNames[key]?t(...typeNames[key]):key]).sort(sortLabels);
    multiDropdown(controls,t("نوع الاتفاقية","Agreement type"),types,filter.types,values=>setFilter("types",values));
    const any=["",t("الكل","All")];
    choose(t("الحالة القانونية","Legal status"),"status",[any,...Object.entries(statusNames).map(([k,v])=>[k,t(...v)])]);
    choose(t("الموضوع القانوني","Legal topic"),"topic",[any,...Object.entries(snapshot.topics).map(([k,v])=>[k,language==="ar"?(v.find(x=>/[\u0600-\u06ff]/.test(x))||v[0]):v[0]])]);
    choose(t("النطاق الجغرافي","Region"),"region",[any,...[...new Set(data.map(r=>r.region))].sort().map(v=>[v,v])]);
    choose(t("حالة التحقق","Verification"),"verification",[any,["partial",t("متحقق جزئيًا","Partially verified")]]);
    choose(t("المصدر","Source"),"source",[any,["https://www.wto.org/english/docs_e/legal_e/",t("نصوص WTO القانونية","WTO legal texts")],["https://www.wto.org/english/thewto_e/acc_e/",t("ملفات الانضمام","Accession files")],[regionalSource,t("اتفاقيات التجارة الإقليمية – WTO","WTO regional trade agreements")],["https://investmentpolicy.unctad.org/",t("سجل UNCTAD","UNCTAD Navigator")]]);
    choose(t("منطق البحث والأطراف","Text and party logic"),"logic",[["AND","AND"],["OR","OR"]]);
    let selected=[];
    toolbar.append(btn(t("مسح المرشحات","Clear filters"),()=>reset(view)),btn("CSV",()=>download(selected,"csv")),btn("JSON",()=>download(selected,"json")));
    function refresh() {
      const column = columns.find(c=>c.key===sort.key);
      selected=results(data,filter,snapshot.topics,snapshot.members)
        .map(record=>({record,key:column.value(record)}))
        .sort((a,b)=>{
          if (!a.key || !b.key) return Number(!a.key)-Number(!b.key) || a.record.id.localeCompare(b.record.id);
          return a.key.localeCompare(b.key,language)*(sort.descending?-1:1) || a.record.id.localeCompare(b.record.id);
        }).map(row=>row.record);
      output.replaceChildren(el("p",selected.length+" "+t("اتفاقية أو صك","instruments")));
      if (!selected.length) {
        output.append(el("p",t("لا توجد نتيجة في السجلات المتحققة المتاحة.","No matching relationship in the available records.")));
        return;
      }
      if (filter.parties.length) {
        const block=card(output,t("ملف الأطراف المحددة","Selected party profile"));
        field(block,t("الأطراف","Parties"),filter.parties.map(memberName).join("، "));
        field(block,t("النافذة ضمن النتائج","In force within results"),String(selected.filter(r=>r.legal_status==="in-force").length));
        field(block,t("الشركاء المثبتون","Verified partners"),[...new Set(selected.flatMap(r=>recordedParties(r).map(p=>p.id)))].filter(id=>!filter.parties.includes(id)).map(memberName).join("، "));
      }
      const offset=(page-1)*12;
      table(output,selected.slice(offset,page*12),offset,sort,key=>{
        const descending = key===sort.key ? !sort.descending : Boolean(columns.find(c=>c.key===key).descending);
        sort={key,descending};
        page=1;
        refresh();
        output.querySelector("[aria-sort] button")?.focus();
      });
      if (page>1) output.append(btn(t("السابق","Previous"),()=>{page--;refresh();}));
      if (page*12<selected.length) output.append(btn(t("التالي","Next"),()=>{page++;refresh();}));
    }
    refresh();
  }
  function comparison(parent) {
    const box=card(parent,t("مقارنة النصوص الأصلية","Compare original legal texts")), row=el("div",null,"filter-grid"), output=el("div");
    const entries=[["",t("اختر اتفاقية","Select an instrument")],...snapshot.records.filter(r=>r.provisions.length).map(r=>[r.id,title(r)])];
    const left=select(entries,""), right=select(entries,""), criterion=el("input",null,"input");
    criterion.placeholder=t("رقم المادة أو عبارة في النص","Article number or phrase");
    labeled(row,t("الاتفاقية الأولى","First instrument"),left);
    labeled(row,t("الاتفاقية الثانية","Second instrument"),right);
    labeled(row,t("المادة أو العبارة","Article or phrase"),criterion);
    box.append(row,btn(t("عرض المقارنة","Show comparison"),()=>{
      output.replaceChildren();
      const query=norm(criterion.value);
      if (!left.value || !right.value || left.value===right.value || !query) {
        output.append(el("p",t("اختر اتفاقيتين مختلفتين وحدد مادة أو عبارة.","Select two different instruments and enter an article or phrase.")));
        return;
      }
      const grid=el("div",null,"grid-2");
      output.append(el("p",t("الأرقام المتطابقة لا تثبت تكافؤ الأحكام. النصوص المعروضة مقتطفات مرتبطة بمصادرها.",
        "Matching article numbers do not establish equivalent obligations. Excerpts link to their official sources.")),grid);
      for (const id of [left.value,right.value]) {
        const record=snapshot.records.find(r=>r.id===id), column=card(grid,title(record));
        const exact = /^(?:\d+(?:\.\d+)*|[ivxlcdm]+)(?: (?:bis|ter))?$/.test(query);
        const hits=record.provisions.filter(p=>exact ? norm(p.article)===query : norm(p.title+" "+p.text).includes(query));
        if (!hits.length) column.append(el("p",t("لم يعثر الفهرس على النص؛ يلزم الرجوع للوثيقة.","No indexed match; consult the official document.")));
        for (const provision of hits.slice(0,10)) {
          const document=record.documents.find(d=>d.id===provision.document_id);
          field(column,provision.title,official(provision.url,document.title));
          column.append(el("p",provision.text,"itad-excerpt"));
          field(column,t("نسخة المصدر","Source version"),document.sha256);
        }
      }
    }),output);
  }
  function research(parent) {
    const box=card(parent,t("الأدوات القانونية المستندة إلى النصوص","Evidence-based legal tools"));
    const mode=select(Object.entries(modes).map(([k,v])=>[k,t(...v)]),"research");
    const agreements=select(snapshot.records.filter(r=>r.provisions.length).map(r=>[r.id,title(r)]),[],true);
    const question=el("textarea",null,"input");
    question.maxLength=1800;
    question.rows=4;
    const output=el("div");
    labeled(box,t("الأداة","Tool"),mode);
    labeled(box,t("حصر البحث في اتفاقيات","Limit research to agreements"),agreements);
    labeled(box,t("سؤال أو ترجمة عامة للمراجعة","Question or public translation for review"),question);
    box.append(el("p",t("تعمل المقارنة النصية دون خدمة AI. يتطلب التحليل المولّد تفعيل الخادم، ويعرض فقط إحالات موجودة في الفهرس. أرسل نصوصًا عامة فقط.",
      "Text comparison works offline. Generated analysis requires a configured backend, checks retrieved citation IDs and accepts public text only.")));
    const submit=btn(t("بحث وتحليل","Research and analyze"),async()=>{
      if (question.value.trim().length<2) return;
      submit.disabled=true;
      output.replaceChildren(el("p",t("جارٍ البحث…","Searching…")));
      try {
        const response=await request("/api/ai/legal-research", {
          method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({question:question.value.trim(),mode:mode.value,language,
            agreements:[...agreements.selectedOptions].map(option=>option.value)}),
        });
        const data=await response.json();
        output.replaceChildren();
        if (!response.ok || !data.items?.length) {
          output.append(el("p", data.error || t("الأدلة المفهرسة لا تكفي للإجابة.","Insufficient indexed evidence.")));
          return;
        }
        for (const item of data.items) {
          const result=card(output,t("تحليل مولّد للمراجعة","Generated analysis for review"));
          result.append(el("p",item.analysis,"itad-excerpt"));
          for (const citation of item.citations) {
            field(result,citation.agreement+" · "+citation.title,official(citation.url,t("المصدر الرسمي","Official source")));
            field(result,t("الحالة ونسخة المصدر","Status and source version"),status(citation.legal_status)+" · "+citation.version);
            result.append(el("p",citation.text,"itad-excerpt"));
          }
        }
      } catch {
        output.replaceChildren(el("p",t("تعذّر الاتصال بخدمة التحليل.","Analysis service unavailable.")));
      } finally { submit.disabled=false; }
    });
    box.append(submit,output);
  }
  function coverage(parent) {
    const box=card(parent,t("تغطية المصادر والتحقق","Source coverage and verification"));
    field(box,t("تاريخ الفحص","Checked"),snapshot.coverage.verified_on);
    for (const [id,source] of Object.entries(snapshot.coverage.sources)) {
      field(box,id,official(source.url,source.url));
      field(box,t("نتيجة التحقق","Outcome"),
            source.status+" · "+t("المستورد","Imported")+" "+source.imported+
            " · "+t("حجم المصدر","Source inventory")+" "+(source.inventory??missing()));
    }
    const template = el("a",t("تنزيل قالب Excel للمراجعة","Download Excel intake template"),"btn btn-ghost btn-sm");
    template.href="./itad-intake.xlsx";
    template.download="itad-intake.xlsx";
    box.append(template);
    box.append(el("p",t("النصوص المفهرسة مقتطفات. الملفات الخاصة تراجع محليًا خارج الموقع العام.",
      "Indexed text consists of excerpts. Private drafts are reviewed locally outside the public site.")));
  }
  function reset(name) {
    view=name;
    Object.assign(filter,{q:"",parties:[],types:[],status:"",topic:"",article:"",logic:"AND",region:"",source:"",verification:""});
    page=1;
    render();
  }
  function render() {
    if (!root || !snapshot) return;
    root.dir=language==="ar"?"rtl":"ltr";
    root.lang=language;
    root.replaceChildren(el("h1",t("الاتفاقيات الدولية","International Agreements"),"sec-title"));
    const nav=el("nav",null,"itad-toolbar");
    for (const [key,name] of Object.entries(views)) {
      const option=btn(t(...name),()=>reset(key));
      if (key===view) option.setAttribute("aria-current","page");
      nav.append(option);
    }
    nav.append(btn(t("English","العربية"),()=>{language=t("en","ar");render();}));
    root.append(nav);
    if (view==="compare") comparison(root);
    else if (view==="research") research(root);
    else if (view==="sources") coverage(root);
    else explorer(root,view==="saudi");
  }
  async function load(fetcher,opener) {
    request=fetcher;
    showCase=opener;
    root=document.getElementById("itad-explorer");
    try {
      await loadData(fetcher);
      reset(requestedView||view);
      requestedView=null;
    } catch {
      root.replaceChildren(el("p",t("بيانات الاتفاقيات غير متاحة.","Agreement data unavailable.")),btn(t("إعادة المحاولة","Retry"),()=>load(fetcher,opener)));
    }
  }
  function open(destination) {
    if (!snapshot || !root) requestedView=destination;
    else reset(destination);
  }
  async function dashboard(fetcher,navigate) {
    const target=document.getElementById("itad-dashboard");
    try {
      const {records}=await loadData(fetcher);
      const box=card(target,"الاتفاقيات الدولية · International Agreements"), toolbar=el("div",null,"itad-toolbar");
      target.replaceChildren(box);
      for (const [count,label,destination] of [
        [records.length,"الاتفاقيات والصكوك","explorer"],
        [records.filter(r=>recordedParties(r).some(p=>gcc.has(p.id))).length,"السعودية والخليج","saudi"],
        [records.reduce((sum,row)=>sum+row.documents.length,0),"وثائق ومصادر رسمية","sources"],
        [records.filter(r=>r.verification==="partial").length,"تحقق جزئي","sources"],
      ]) toolbar.append(btn(count+" · "+label,()=>navigate(destination)));
      box.append(toolbar);
    } catch {
      target.replaceChildren();
    }
  }
  return {load,open,dashboard,results};
})();
