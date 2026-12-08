/* Saudi Watch uses the same read-only analytical payload on Flask and Pages. */
const SaudiWatch = (() => {
  const TABS = {
    overview: "نظرة عامة", saudi: "قضايا السعودية", relevant: "قضايا ذات صلة", principles: "المبادئ القانونية",
    mapping: "الربط القانوني السعودي", trade: "الأثر التجاري والاقتصادي", alerts: "الإنذار المبكر",
    priority: "قضايا الأولوية", entities: "الجهات السعودية", recent: "أحدث التطورات",
  };
  const pending = "غير متحقق / معلومات غير كافية";
  const PAGE_SIZE = 20;
  const state = {tab:"overview", page:1, filters:{}, query:"", logic:"AND", sort:"latest",
    from:"", to:"", min:"", max:"", recentOnly:false, metric:null};
  let data;
  let opening;
  let inFlight;
  let panel;

  function node(tag, text, classes) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (classes) element.className = classes;
    return element;
  }
  function button(text, action, classes = "btn btn-ghost btn-sm") {
    const element = node("button", text, classes);
    element.type = "button";
    element.onclick = action;
    return element;
  }
  function labeled(text, control) {
    const label = node("label", null, "form-group");
    label.append(node("span", text, "form-label"), control);
    return label;
  }
  function menu(options, value, handler, multiple = false) {
    const element = node("select", null, "select");
    element.multiple = multiple;
    if (multiple) element.size = Math.min(4, Math.max(2, options.length));
    for (const [id, title] of options) {
      const option = node("option", title);
      option.value = id;
      option.selected = multiple ? value.includes(id) : value === id;
      element.append(option);
    }
    element.onchange = () => handler(multiple ? [...element.selectedOptions].map(option => option.value) : element.value);
    return element;
  }
  function link(url, title) {
    if (!url || !/^https:\/\//.test(url)) return node("span", pending);
    const anchor = node("a", title);
    anchor.href = url;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    return anchor;
  }
  function label(key, value) {
    if (key === "gcc" || key === "partners") return data.members[value] || value;
    if (key === "principles") return data.principles[value]?.[0] || value;
    if (key === "entities") return data.entities[value]?.[0] || value;
    return data.labels[key]?.[value] || value;
  }
  function detail(target, title, value) {
    const line = node("p", null, "sw-line");
    line.append(node("strong", title + " "), value instanceof Node ? value : node("span", value || pending));
    target.append(line);
  }
  function source(record, id) {
    if (id === "case") {
      const item = node("span");
      item.append(link(record.case_source, "WTO · " + record.ds_number), " · " + record.verified_on);
      return item;
    }
    const evidence = data.evidence[id];
    if (!evidence) return node("span", pending);
    const item = node("span");
    item.append(link(evidence.url, evidence.title),
                " · " + evidence.reference + (evidence.publication_date ? " · " + evidence.publication_date : ""),
                " · تحقق " + evidence.verified_on);
    return item;
  }
  function section(parent, title) {
    const block = node("section", null, "card sw-block");
    block.append(node("h3", title, "card-title"));
    parent.append(block);
    return block;
  }
  function group(parent, heading, lines) {
    const block = section(parent, heading);
    if (!lines.length) block.append(node("p", pending));
    for (const [title, value] of lines) detail(block, title, value);
    return block;
  }

  function openRecord(record) {
    opening(record.ds_number, target => renderRecord(target, record));
  }
  function renderRecord(target, record) {
    const main = section(target, "صلة القضية بالمملكة · Saudi Arabia relevance");
    detail(main, "الملخص", record.summary || pending);
    detail(main, "الأدوار الرسمية", record.roles.map(role => label("roles", role)).join("، ") || label("roles","none"));
    for (const [category, evidence] of Object.entries(record.category_evidence)) {
      const description = node("span", evidence.explanation + " ");
      description.append(source(record, evidence.source));
      detail(main, label("categories", category), description);
    }
    detail(main, "المصدر الرسمي", source(record, "case"));
    detail(main, "تاريخ التقييم", record.assessment_date);
    detail(main, "ثقة التقييم", label("confidence",record.facets.confidence[0]));
    detail(main, "حالة التحقق", label("verification",record.facets.verification[0]));
    detail(main, "متابعة", record.actions.join(" ") || "تحقق من سجل الإجراءات والنصوص والبيانات التجارية ذات الصلة.");
    const score = section(target, data.methodology);
    detail(score, "درجة مكتملة", record.sari.score?.toString() ?? "غير محسوبة");
    detail(score, "اكتمال الأدلة الموزونة", record.sari.completeness + "%");
    detail(score, "نطاق حسابي محتمل", record.sari.bounds.join("–") + " / 100");
    for (const [key, weight] of Object.entries(data.weights)) {
      const entry = record.sari.breakdown[key];
      const value = node("span", entry ? entry.value + "/5 · " + entry.reason + " " : pending);
      if (entry) value.append(source(record, entry.source));
      detail(score, label("criteria", key) + " (" + weight + "%)", value);
    }

    detail(main, "تصنيف الاتفاقيات في السجل الأساسي", record.facets.agreements.join("، "));
    const law = section(target,"المبادئ القانونية والقيمة التفسيرية");
    if (!record.findings.length && !record.authority.length) law.append(node("p", pending));
    for (const item of record.findings) {
      const value = node("span", (item.status === "invoked" ? "أثارها طرف في النزاع · " : "تناولها المُحكِّم/الفريق · ") +
                               item.provision + " · " + item.text + (item.paragraph ? " · " + item.paragraph : "") + " ");
      value.append(source(record,item.source));
      detail(law,label("principles",item.principle),value);
    }
    for (const item of record.authority) {
      const value = node("span", [item.symbol, item.adoption, item.appeal, item.limitation].filter(Boolean).join(" · ") + " ");
      value.append(source(record,item.source));
      detail(law,label("authority",item.kind),value);
    }
    const impacts = section(target,"الأثر المحتمل والمثبت");
    for (const item of record.trade) {
      const value = node("span", item.product + " · " + (data.members[item.market] || item.market) + " · " + item.explanation + " ");
      value.append(source(record,item.source));
      detail(impacts,item.status === "confirmed_scope" ? "نطاق تجاري موثق" : "انكشاف محتمل",value);
    }
    for (const category of Object.keys(data.labels.impact)) {
      const items = record.impacts.filter(item => item.category === category);
      if (!items.length) detail(impacts,label("impact",category),pending);
      for (const item of items) {
        const value = node("span", [label("direction",item.direction),label("level",item.level),item.basis,
          item.explanation,"الثقة " + label("confidence",item.confidence),item.action].join(" · ") + " ");
        value.append(source(record,item.source));
        detail(impacts,label("impact",category),value);
      }
    }
    const mapping = section(target,"الربط بالأنظمة السعودية");
    if (!record.legal_mappings.length) mapping.append(node("p",pending));
    for (const item of record.legal_mappings) {
      const value = node("span", [item.provision,item.official_text,item.wto_provision,item.findings,item.similarities,
                                item.differences,item.implications,item.confidence,item.verified_on].filter(Boolean).join(" · ") + " ");
      value.append(source(record,item.source));
      detail(mapping,item.instrument,value);
    }
    const entities = section(target,"جهات محتملة للتنسيق");
    if (!record.facets.entities.length) entities.append(node("p",pending));
    for (const id of record.facets.entities) {
      const [name, scope, action, sourceId, reference] = data.entities[id];
      const value = node("span", scope+" · "+ action+" · "+reference+" ");
      value.append(source(record,sourceId));
      detail(entities,name,value);
    }
  }

  function relevant(row) {
    return row.facets.categories.some(value => !["pending","no-identified"].includes(value));
  }
  function matching(records, selection, today, members = {}) {
    return records.filter(row => {
      if (selection.metric === "verified-law" && !row.legal_mappings.length) return false;
      if (selection.metric === "confirmed-export" && !row.trade.some(item =>
          item.status === "confirmed_scope" && item.direction === "export")) return false;
      const tests = Object.entries(selection.filters).filter(([,values]) => values.length)
        .map(([key,values]) => values.some(value => row.facets[key].includes(value)));
      if (selection.query.trim()) {
        const text = [row.ds_number,row.title,...row.primary.map(id => members[id])].join(" ").toLowerCase();
        tests.push(text.includes(selection.query.toLowerCase().trim()));
      }
      if (selection.from || selection.to) tests.push(Boolean(row.latest_date &&
        (!selection.from || row.latest_date >= selection.from) && (!selection.to || row.latest_date <= selection.to)));
      if (selection.min !== "" || selection.max !== "") tests.push(row.sari.score !== null &&
        (selection.min === "" || row.sari.score >= Number(selection.min)) &&
        (selection.max === "" || row.sari.score <= Number(selection.max)));
      if (selection.recentOnly) tests.push(recent(row,today));
      return !tests.length || tests[selection.logic === "OR" ? "some" : "every"](Boolean);
    });
  }
  function recent(row, today) {
    return row.developments.some(item => item.kind === "development" &&
      item.date <= today && Date.parse(today) - Date.parse(item.date) <= 365 * 86400000);
  }
  function sorted(records, order) {
    const priority = ["critical","high","medium","low","limited","pending"];
    const tie = (a,b) => Number(b.ds_number.slice(2)) - Number(a.ds_number.slice(2));
    const comparisons = {
      latest: (a,b) => (b.latest_date || "").localeCompare(a.latest_date || ""),
      date: (a,b) => (b.initial_date || "").localeCompare(a.initial_date || ""),
      score: (a,b) => (b.sari.score ?? -1) - (a.sari.score ?? -1),
      priority: (a,b) => priority.indexOf(a.sari.priority) - priority.indexOf(b.sari.priority),
    };
    return [...records].sort((a,b) => comparisons[order](a,b) || tie(a,b));
  }

  function tab(name, filters = {}, recentOnly = false, metric = null) {
    Object.assign(state, {tab:name, filters, query:"", logic:"AND", page:1, sort:"latest",
      from:"", to:"", min:"", max:"", recentOnly, metric});
    render();
  }
  function indicator(parent, title, filter, count, recentOnly = false, metric = null) {
    const card = button(null, () => tab("relevant",filter,recentOnly,metric), "stat-card sw-metric");
    card.append(node("span",count,"stat-val"),node("span",title,"stat-label"));
    parent.append(card);
  }
  function chart(parent,title,values) {
    const card = section(parent,title);
    const counts = new Map();
    for (const value of values) if (value) counts.set(value,(counts.get(value)||0)+1);
    const items = [...counts].sort((a,b) => b[1] - a[1]).slice(0,8);
    if (!items.length) card.append(node("p",pending));
    for (const [name,value] of items) {
      const row = node("div",null,"sw-chart-row");
      const bar = node("meter");
      bar.min = 0;
      bar.max = items[0][1];
      bar.value = value;
      row.append(node("span",name),bar,node("strong",value));
      card.append(row);
    }
  }
  function overview(target) {
    const metrics = node("div",null,"grid-4");
    target.append(metrics);
    for (const category of ["complainant","respondent","third","gcc","direct","indirect","mandatory","pending"]) {
      indicator(metrics,label("categories",category),{categories:[category]},
                data.records.filter(row => row.facets.categories.includes(category)).length);
    }
    indicator(metrics,"الأولوية الحرجة والعالية",{priority:["critical","high"]},
              data.records.filter(row => ["critical","high"].includes(row.sari.priority)).length);
    indicator(metrics,"ربط قانوني متحقق",{},data.metrics.with_law,false,"verified-law");
    indicator(metrics,"نطاق تدبير موثق على صادرات سعودية",{},data.records.filter(row=>row.trade.some(item=>
      item.status==="confirmed_scope" && item.direction==="export")).length,false,"confirmed-export");
    indicator(metrics,"تطورات خلال 12 شهرًا",{},data.records.filter(row=>recent(row,data.milestones_verified_on)).length,true);
    const charts = node("div",null,"grid-3");
    target.append(charts);
    const rows = data.records.filter(relevant);
    chart(charts,"مشاركة السعودية حسب السنة",rows.filter(row=>row.roles.length).map(row=>row.initial_date?.slice(0,4)));
    for (const [key,title] of [["agreements","اتفاقيات WTO"],["principles","المبادئ القانونية"],["sectors","القطاعات"],
                               ["measures","أنواع التدابير"],["priority","توزيع الأولوية"],
                               ["entities","الجهات المقترحة"],["partners","الشركاء التجاريون"]]) {
      chart(charts,title,rows.flatMap(row=>row.facets[key].map(value=>label(key,value))));
    }
    chart(charts,"التطورات حسب السنة",rows.flatMap(row=>row.developments.filter(e=>e.kind==="development").map(e=>e.date.slice(0,4))));
  }

  function catalogs(target, name) {
    if (name === "principles") {
      const block = section(target,"دليل المبادئ والنصوص");
      detail(block,"إطار القيمة التفسيرية","DSU 3.2, 16, 17, 19.2, 21, 22, 25 · Marrakesh Agreement IX:2");
      for(const id of ["dsu","gatt","ada"])detail(block,"النص الرسمي",source(null,id));
      detail(block,"اتفاق مراكش",source(null,"marrakesh"));
      detail(block,"حدود الاستناد","تُعرض الاستنتاجات في حدود التقرير والإجراء. سلطة التفسير بموجب المادة IX:2 تختلف عن تسوية نزاع معين.");
      for (const [title, provision] of Object.values(data.principles)) detail(block,title,provision);
    }
    if (name === "mapping") {
      group(target,"أنظمة مرشحة للتحقق",data.law_review.map(([,title,ds])=>[
        title, ds ? "مرشح للفحص في " + ds + " · النص النافذ والمقارنة القانونية غير متحقق منهما." : pending,
      ]));
      const accession = section(target,"التزامات الانضمام والجداول");
      for (const [symbol,title,date,id] of data.accession) {
        const value = node("span",[symbol,date].filter(Boolean).join(" · ") + " ");
        value.append(source(null,id));
        detail(accession,title,value);
      }
    }
    if (name === "trade") {
      const block = section(target,"الانكشاف التجاري");
      detail(block,"الشركاء","مصادر ووجهات البضائع الرئيسية في ملف WTO لعام 2021؛ لا تمثل ترتيبًا حاليًا أو انكشافًا على قضية بعينها.");
      detail(block,"المصدر",source(null,"trade"));
      detail(block,"البيانات غير المتحققة","قيم التجارة، الحصص، رموز HS/CPC والأثر الكمي تحتاج مصدرًا يطابق السلعة والسوق والفترة.");
    }
    if (name === "entities") {
      const block = section(target,"مقترحات تنسيق ومتابعة");
      detail(block,"نطاق التحقق","المسؤوليات الواردة في المراجعة التجارية لعام 2021 تاريخية. الإحالة المقترحة لا تقرر الاختصاص القانوني الحالي.");
      for (const [title,scope,action,id,reference] of Object.values(data.entities)) {
        const value = node("span",scope+" · "+action+" · "+reference+" ");
        value.append(source(null,id));
        detail(block,title,value);
      }
    }
  }

  function resultRows(base) {
    return sorted(matching(base,state,data.milestones_verified_on,data.members),state.sort);
  }
  function filterControls(target, base, update) {
    const filter = node("details",null,"card sw-block");
    filter.open = true;
    filter.append(node("summary","بحث متقدم في متابعة السعودية","card-title"));
    const grid = node("div",null,"filter-grid sw-filters");
    filter.append(grid);
    function control(id, title, type, placeholder) {
      const input = node("input",null,"input");
      input.type = type;
      input.value = state[id];
      input.placeholder = placeholder || "";
      if (type === "number") { input.min = 0; input.max = 100; }
      input.oninput = () => { state[id] = input.value; update(); };
      grid.append(labeled(title,input));
    }
    control("query","البحث باسم القضية أو رقمها","search","DS454");
    grid.append(
      labeled("دمج المرشحات",menu([["AND","AND"],["OR","OR"]],state.logic,value=>{state.logic=value;update();})),
      labeled("ترتيب النتائج",menu([["latest","أحدث تطور"],["date","تاريخ طلب المشاورات"],["score","SARI"],["priority","الأولوية"]],
        state.sort,value=>{state.sort=value;update();})),
    );
    control("from","أحدث تاريخ من","date");
    control("to","أحدث تاريخ إلى","date");
    control("min","SARI من","number");
    control("max","SARI إلى","number");
    for (const [key,title] of Object.entries(data.facets)) {
      const available = [...new Set([...base.flatMap(row=>row.facets[key]), ...(state.filters[key] || [])])];
      const options = available.map(value=>[value,label(key,value)]).sort((a,b)=>a[1].localeCompare(b[1],"ar"));
      const select = menu(options,state.filters[key]||[],values=>{state.filters[key]=values;update();},true);
      select.disabled = !options.length;
      select.dataset.facet = key;
      grid.append(labeled(title,select));
    }
    filter.append(button("مسح المرشحات",()=>tab(state.tab)),node("p","الاختيارات داخل المرشح الواحد بدائل. تُدمج المرشحات باستخدام AND أو OR. لا تدخل الدرجات المعلقة في نطاق SARI."));
    target.append(filter);
  }
  function table(target, rows) {
    const wrapper = node("div",null,"tbl-wrapper");
    const table = node("table");
    const head = node("thead");
    const header = node("tr");
    for (const title of ["القضية","دور السعودية","تاريخ آخر حدث","الأولوية","SARI"]) header.append(node("th",title));
    head.append(header);
    const body = node("tbody");
    for (const row of rows) {
      const line = node("tr");
      const id = node("td");
      id.append(button(row.ds_number,()=>openRecord(row)),node("span"," "+row.title));
      line.append(id,
        node("td",row.roles.map(role=>label("roles",role)).join("، ")||label("roles","none")),
        node("td",row.latest_date||pending),
        node("td",label("priority",row.sari.priority)),
        node("td",row.sari.score ?? "—"));
      body.append(line);
    }
    table.append(head,body);
    wrapper.append(table);
    target.append(wrapper);
  }
  function eventRows(target, rows, alerts) {
    const unique = new Map();
    for (const row of rows) for (const event of (alerts ? row.alerts : row.developments)) {
      unique.set([row.ds_number,event.date,event.kind,event.risk||event.code||event.text].join("/"),{row,event});
    }
    const events = [...unique.values()].sort((a,b)=>b.event.date.localeCompare(a.event.date));
    for (const {row,event} of events.slice(0,30)) {
      const item = section(target,row.ds_number+" · "+row.title);
      detail(item,"التاريخ",event.date+" · "+(event.kind==="initiation"?"طلب مشاورات":"تطور إجرائي"));
      detail(item,"الأعضاء",row.primary.map(id=>data.members[id]).join("، "));
      detail(item,"التطور",event.text||event.reason);
      if (alerts) {
        detail(item,"الخطر",event.risk);
        detail(item,"القطاعات",row.facets.sectors.map(value=>label("sectors",value)).join("، "));
        detail(item,"النصوص",row.facets.provisions.join("، "));
        detail(item,"الأولوية",label("priority",row.sari.priority));
        detail(item,"المتابعة",event.action);
      }
      detail(item,"المصدر",source(row,event.source));
      item.append(button("تفاصيل القضية",()=>openRecord(row)));
    }
    if (!events.length) target.append(node("p","لا توجد نتائج لهذه المرشحات."));
    else if (events.length>30) target.append(node("p","عرض أحدث 30 من "+events.length+" حدثًا."));
  }

  function render() {
    panel.replaceChildren();
    const nav = node("nav",null,"sw-tabs");
    nav.setAttribute("aria-label","أقسام متابعة السعودية");
    for (const [name,title] of Object.entries(TABS)) {
      const tabButton = button(title,()=>tab(name),name===state.tab?"btn btn-gold btn-sm":"btn btn-ghost btn-sm");
      tabButton.setAttribute("aria-current",name===state.tab?"page":"false");
      nav.append(tabButton);
    }
    panel.append(nav);
    if (state.tab === "overview") { overview(panel); return; }

    catalogs(panel,state.tab);
    const predicates = {
      saudi: row=>row.roles.length, principles: row=>row.findings.length,
      mapping: row=>row.legal_mappings.length, trade: row=>row.trade.length || row.impacts.length,
      alerts: row=>row.alerts.length, entities: row=>row.facets.entities.length,
      priority: row=>["critical","high"].includes(row.sari.priority)||row.facets.categories.includes("mandatory"),
      recent: row=>row.developments.length,
    };
    const base = predicates[state.tab] ? data.records.filter(predicates[state.tab]) : data.records;
    const results = node("div");
    filterControls(panel,base,()=>{state.page=1;refresh();});
    panel.append(results);
    refresh();

    function refresh() {
      const rows = resultRows(base);
      results.replaceChildren(node("p",rows.length+" قضية","sw-line"));
      if (state.tab === "alerts" || state.tab === "recent") { eventRows(results,rows,state.tab==="alerts"); return; }
      if (!rows.length) { results.append(node("p","لا توجد نتائج لهذه المرشحات.")); return; }
      table(results,rows.slice((state.page-1)*PAGE_SIZE,state.page*PAGE_SIZE));
      const pages = Math.ceil(rows.length/PAGE_SIZE);
      if (pages>1) {
        const pager=node("div",null,"sw-tabs");
        if (state.page>1) pager.append(button("السابق",()=>{state.page--;refresh();}));
        pager.append(node("span",state.page+" / "+pages));
        if (state.page<pages) pager.append(button("التالي",()=>{state.page++;refresh();}));
        results.append(pager);
      }
    }
  }
  async function load(request, open) {
    opening = open;
    panel = document.getElementById("saudi-intelligence");
    if (data) { render(); return; }
    if (inFlight) return inFlight;
    panel.replaceChildren(node("p","جارٍ تحميل سجل متابعة السعودية…"));
    inFlight = (async () => {
      try {
        const response = await request("/api/saudi-intelligence");
        if (!response.ok) throw new Error("HTTP "+response.status);
        data = await response.json();
        if (!Array.isArray(data.records)) throw new Error("Saudi Watch records missing");
        render();
      } catch {
        data = null;
        panel.replaceChildren(node("p","تعذّر تحميل بيانات المتابعة."),button("إعادة المحاولة",()=>load(request,open)));
      } finally {
        inFlight = null;
      }
    })();
    return inFlight;
  }

  return {load, matching, sorted};
})();
