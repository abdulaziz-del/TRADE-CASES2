/* Public, evidence-first services commitments. No inference from missing data. */
(function(root,factory){
  const core=factory();
  if(typeof module==='object' && module.exports) module.exports=core;
  else root.TradeServicesCore=core;
})(typeof globalThis==='object'?globalThis:this,function(){
  'use strict';
  const sectors=[
    ['1','Business services','خدمات الأعمال'],['2','Communication services','خدمات الاتصالات'],
    ['3','Construction and related engineering services','خدمات التشييد والهندسة ذات الصلة'],
    ['4','Distribution services','خدمات التوزيع'],['5','Educational services','الخدمات التعليمية'],
    ['6','Environmental services','الخدمات البيئية'],['7','Financial services','الخدمات المالية'],
    ['8','Health related and social services','الخدمات الصحية والاجتماعية'],
    ['9','Tourism and travel related services','السياحة والسفر'],['10','Recreational, cultural and sporting services','الخدمات الترفيهية والثقافية والرياضية'],
    ['11','Transport services','خدمات النقل'],['12','Other services not included elsewhere','خدمات أخرى']
  ];
  const modes=[['1','Cross-border supply','التوريد عبر الحدود'],['2','Consumption abroad','الاستهلاك في الخارج'],['3','Commercial presence','الوجود التجاري'],['4','Presence of natural persons','وجود الأشخاص الطبيعيين']];
  const obligations=[['market_access','Market access','النفاذ إلى الأسواق'],['national_treatment','National treatment','المعاملة الوطنية'],['additional','Additional commitments','التزامات إضافية'],['mfn','MFN exemptions','استثناءات الدولة الأولى بالرعاية']];
  const labels={none:'None — لا قيود مدرجة',unbound:'Unbound — غير ملتزم',qualified:'Qualified — التزام مقيد أو محدد النطاق',not_scheduled:'Not scheduled — غير مدرج (مثبت)',unknown:'غير متحقق / بيانات غير متاحة',not_applicable:'غير منطبق',conflict:'تعارض يحتاج إلى مراجعة'};
  const allowed=new Set(['none','unbound','qualified','not_scheduled','not_applicable']);
  const safeUrl=value=>{try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password&&['wto.org','www.wto.org','docs.wto.org','www-server1.wto.org','i-tip.wto.org','services.wto.org'].includes(u.hostname);}catch{return false;}};
  const normalize=value=>String(value??'').normalize('NFKC').toLowerCase().trim();
  const inferStatus=text=>{
    const v=normalize(text).replace(/\.$/,'');
    if(v==='none')return 'none';
    if(v==='unbound')return 'unbound';
    return v?'qualified':'unknown';
  };
  function validate(data,members){
    if(data?.schema_version!==1||!Array.isArray(data.documents)||!Array.isArray(data.records))throw Error('Invalid services schema');
    const docs=new Map(), ids=new Set();
    const memberSet=members&&new Set(members.map(m=>m.id));
    for(const d of data.documents){
      if(!d.id||docs.has(d.id)||!d.member_id||memberSet&&!memberSet.has(d.member_id)||!d.symbol||!safeUrl(d.source_url)||!['final','draft','superseded'].includes(d.status)||!['catalog_only','verified_extract','verified_full','pending'].includes(d.verification))throw Error('Invalid document: '+d.id);
      docs.set(d.id,d);
    }
    for(const r of data.records){
      const d=docs.get(r.document_id);
      if(!r.id||ids.has(r.id)||!d||d.member_id!==r.member_id||!['verified_extract','verified_full'].includes(d.verification)||d.status!=='final'||!['verified_extract','verified_full'].includes(r.verification)||!r.original_text?.trim()||!Number.isInteger(r.page)||r.page<1||!allowed.has(r.classification)||!obligations.some(o=>o[0]===r.obligation)||!['ALL','ALL_EXCEPT_7','HORIZONTAL',...sectors.map(s=>s[0])].includes(r.sector)||![null,1,2,3,4].includes(r.mode)||(!r.scope)||!d.document_date||!d.verified_on||d.link_type!=='official_document')throw Error('Invalid evidence: '+r.id);
      if(['market_access','national_treatment'].includes(r.obligation)&&r.mode===null)throw Error('Mode required: '+r.id);
      if(['none','unbound'].includes(r.classification)&&inferStatus(r.original_text)!==r.classification)throw Error('Classification inconsistent with evidence: '+r.id);
      ids.add(r.id);
    }
    return data;
  }
  function search(data,filters={}){
    const q=normalize(filters.query);
    return data.records.filter(r=>
      (!filters.member||r.member_id===filters.member)&&
      (!filters.sector||r.sector===filters.sector||r.sector==='ALL'||r.sector==='HORIZONTAL'||r.sector==='ALL_EXCEPT_7'&&filters.sector!=='7')&&
      (!filters.mode||r.mode===null||r.mode===Number(filters.mode))&&
      (!filters.obligation||r.obligation===filters.obligation)&&
      (!q||normalize([r.id,r.subsector,r.cpc,r.original_text,r.summary_ar,data.documents.find(d=>d.id===r.document_id)?.symbol].join(' ')).includes(q))
    );
  }
  function cell(data,member,sector,mode,obligation,cpc){
    const rows=data.records.filter(r=>r.member_id===member&&r.sector===sector&&r.mode===Number(mode)&&r.obligation===obligation&&(!cpc||r.cpc===cpc));
    const horizontal=data.records.filter(r=>r.member_id===member&&r.sector==='HORIZONTAL'&&r.mode===Number(mode)&&r.obligation===obligation);
    const uniqueScopes=new Set(rows.map(r=>(r.cpc||'')+'|'+r.subsector+'|'+r.scope));
    // Multiple distinct entries cannot be silently collapsed to a sector-level status.
    return {status:!rows.length?'unknown':uniqueScopes.size>1||new Set(rows.map(r=>r.classification)).size>1?'conflict':rows[0].classification,rows,horizontal,qualifiedByHorizontal:horizontal.length>0};
  }
  function compare(data,a,b,sector,mode,obligation,cpc){
    const left=cell(data,a,sector,mode,obligation,cpc),right=cell(data,b,sector,mode,obligation,cpc);
    const incomplete=[left.status,right.status].some(x=>['unknown','conflict'].includes(x));
    // Equal labels are not equivalent legal commitments.
    return {left,right,result:incomplete?'insufficient_evidence':left.status===right.status?'same_label_review_text':'different_label_review_text'};
  }
  function scenario(baseline,request,offer){
    const valid=new Set([...allowed,'unknown']);
    if(![baseline,request,offer].every(s=>valid.has(s)))throw Error('Invalid scenario');
    return {baseline,request,offer,result:[baseline,request,offer].includes('unknown')?'insufficient_evidence':request===offer?'same_label_review_text':'different_label_review_text',isLegalConclusion:false};
  }
  const csvCell=value=>{let v=String(value??'');if(/^[\s]*[=+\-@\t\r]/.test(v))v="'"+v;return '"'+v.replace(/"/g,'""')+'"';};
  function csv(data,rows){return '\uFEFF'+[['member','sector','subsector','CPC','mode','obligation','classification','scope','document','page','source','original_text','verified_on'],...rows.map(r=>{const d=data.documents.find(x=>x.id===r.document_id);return [r.member_id,r.sector,r.subsector,r.cpc,r.mode,r.obligation,r.classification,r.scope,d.symbol,r.page,d.source_url,r.original_text,d.verified_on];})].map(row=>row.map(csvCell).join(',')).join('\r\n');}
  return {sectors,modes,obligations,labels,safeUrl,inferStatus,validate,search,cell,compare,scenario,csv};
});

/* WTO I-TIP database export. Rows retain exact CSV text; never infer a legal
 * obligation from an absent cell, other sector, economy or scheduling scope. */
(function(root,factory){
  const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.TradeItipCore=api;
})(typeof globalThis==='object'?globalThis:this,function(){
  'use strict';
  const G=['member_id','w120_code','source_row','Member','RegimeType','SectorCode','SectorName','Headnote','SectorText','MA1','MA2','MA3','MA4','NT1','NT2','NT3','NT4','AdditionalCommitment','Footnotes'];
  const M=['member_id','w120_code','source_row','Member','Sector','SectorText','MFNExemption','Countries','IntendedDuration','Conditions'];
  const norm=x=>String(x??'').normalize('NFKC').toLowerCase().trim();
  const area=x=>x.split('.')[0];
  const status=x=>{
    const v=norm(x).replace(/\.$/,'');
    if(!v)return 'unknown';
    if(v==='none')return 'none';
    if(v==='unbound')return 'unbound';
    // "Unbound*" and "None except..." need their qualification; never rank them.
    return 'qualified';
  };
  function validate(d,members){
    if(d?.schema_version!==1||d?.source?.url!=='https://itip-services-worldbank.wto.org/Search.aspx'||d.source.verification!=='official_database_export_not_individually_checked_against_legal_schedules'||JSON.stringify(d.commitment_fields)!==JSON.stringify(G)||JSON.stringify(d.mfn_fields)!==JSON.stringify(M))throw Error('Unexpected I-TIP schema or source');
    const ids=new Set([...members.map(m=>m.id),'ITIP-EU25']);
    const code=/^(HORIZONTAL|UNCLASSIFIED|(?:1[0-2]|[1-9])(?:\.[A-Za-z0-9]+)*)$/;
    for(const [key,fields,source] of [['commitments',G,d.source.commitments],['mfn',M,d.source.mfn]]){
      if(!Array.isArray(d[key])||source.rows!==d[key].length||!/^([a-f0-9]{64})$/.test(source.sha256))throw Error('Invalid export metadata');
      for(const [i,r] of d[key].entries())if(!Array.isArray(r)||r.length!==fields.length||!ids.has(r[0])||!code.test(r[1])||r[2]!==i+1||r.slice(3).some(x=>typeof x!=='string')||(key==='commitments'&&r[4]!=='GATS Commitment'))throw Error('Malformed export row '+key+' '+(i+1));
    }
    return d;
  }
  const toObject=(row,fields)=>Object.fromEntries(fields.map((k,i)=>[k,row[i]]));
  function select(d,{member='',sector='',code='',query='',type='commitments',mode='',obligation='',classification=''}={}){
    if(!['commitments','mfn'].includes(type))throw Error('Invalid type');
    const isG=type==='commitments', fields=isG?G:M, q=norm(query);
    return d[type].filter(row=>{
      if(member&&row[0]!==member||sector&&area(row[1])!==sector||code&&row[1]!==code)return false;
      if(q&&!norm(row.join(' ')).includes(q))return false;
      if(isG&&obligation==='additional'&&!row[17].trim())return false;
      if(isG&&classification){
        const keys=obligation==='market_access'?['MA']:obligation==='national_treatment'?['NT']:['MA','NT'];
        const modes=mode?[Number(mode)]:[1,2,3,4];
        if(!keys.some(o=>modes.some(m=>status(row[fields.indexOf(o+m)])===classification)))return false;
      }
      return true;
    }).map(r=>toObject(r,fields));
  }
  function codes(d,memberIds=[],sector=''){
    const map=new Map();
    for(const r of d.commitments){
      if((memberIds.length&&!memberIds.includes(r[0]))||area(r[1])!==sector||r[1]==='UNCLASSIFIED')continue;
      if(!map.has(r[1]))map.set(r[1],r[6]||r[1]);
    }
    return [...map].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true}));
  }
  function cell(d,member,code,mode,obligation){
    if(!code||![1,2,3,4].includes(Number(mode))||!['market_access','national_treatment'].includes(obligation))return {status:'unknown',rows:[],horizontal:[]};
    const key=(obligation==='market_access'?'MA':'NT')+mode;
    const rows=select(d,{member,code}).map(r=>({...r,selected_text:r[key],classification:status(r[key])}));
    const horizontal=select(d,{member,code:'HORIZONTAL'}).map(r=>({...r,selected_text:r[key],classification:status(r[key])}));
    // No aggregation of distinct source rows, even where labels happen to match.
    return {status:rows.length===1?rows[0].classification:rows.length?'conflict':'unknown',rows,horizontal};
  }
  function compare(d,a,b,code,mode,obligation){
    const left=cell(d,a,code,mode,obligation),right=cell(d,b,code,mode,obligation);
    const known=!['unknown','conflict'].includes(left.status)&&!['unknown','conflict'].includes(right.status);
    return {left,right,result:known?'review_exact_scope_and_horizontal':'insufficient_evidence',isLegalConclusion:false};
  }
  const esc=x=>{let s=String(x??'');if(/^[\s]*[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};
  function csv(d,rows,type){
    const fields=type==='mfn'?M:G;
    const extra=['portal_source','retrieved_on','export_sha256'];
    return '\uFEFF'+[[...fields,...extra],...rows.map(r=>[...fields.map(f=>r[f]),d.source.url,d.source.retrieved_on,d.source[type].sha256])].map(r=>r.map(esc).join(',')).join('\r\n');
  }
  return {G,M,validate,select,codes,cell,compare,status,csv};
});

/* Isolated public UI; never sends or stores negotiating positions. */
const TradeServices = (() => {
  'use strict';
  const C=TradeServicesCore, I=TradeItipCore, assetBase=new URL('.',document.currentScript.src);
  const version=new URL(document.currentScript.src).searchParams.get('v');
  let cached, members=[], model=null, itip=null, currentMember='SAU', tab='browse', fetcher, caseOpener, revision=0, presetSector='', presetType='commitments';
  const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;return x;};
  const add=(parent,...nodes)=>{parent.append(...nodes);return parent;};
  const para=(text)=>el('p',text,'ts-note');
  const button=(text,fn)=>{const b=el('button',text,'btn btn-ghost');b.type='button';b.addEventListener('click',fn);return b;};
  const link=(text,url)=>{const a=el('a',text);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;};
  const section=(parent,title)=>{const card=el('div',null,'card ts-card');add(card,el('h3',title,'card-title'));parent.append(card);return card;};
  const toolbar=()=>el('div',null,'ts-toolbar');
  function field(parent,label,options,value){
    const wrapper=el('label',null,'ts-field'), select=el('select',null,'input');
    for(const [id,name] of options){const option=el('option',name);option.value=id;select.append(option);}
    select.value=value??'';add(wrapper,el('span',label),select);parent.append(wrapper);return select;
  }
  const memberOptions=()=>members.map(m=>[m.id,m.arabic_name+' · '+m.english_name]).concat([['ITIP-EU25','الاتحاد الأوروبي (نطاق EU-25 في المصدر) · European Union 25']]);
  const memberName=id=>id==='ITIP-EU25'?'الاتحاد الأوروبي (نطاق EU-25 في المصدر وليس الاتحاد الحالي)':members.find(m=>m.id===id)?.arabic_name||id;
  const sectorOptions=()=>C.sectors.map(x=>[x[0],x[2]+' · '+x[1]]);
  const modeOptions=()=>C.modes.map(x=>[x[0],x[2]+' · Mode '+x[0]]);
  const label=k=>C.labels[k]||k;
  async function data(){
    if(!cached){
      const url=new URL('services-data.json',assetBase);if(version)url.searchParams.set('v',version);
      const exportUrl=new URL('services-itip.json',assetBase);if(version)exportUrl.searchParams.set('v',version);
      cached=Promise.all([window.fetch(url,{cache:'no-cache'}),fetcher('/api/parties'),window.fetch(exportUrl,{cache:'no-cache'})]).then(async ([raw,registry,exported])=>{
        if(!raw.ok||!registry.ok||!exported.ok)throw Error('Data unavailable');
        const r=await registry.json();members=r.members;model=C.validate(await raw.json(),members);itip=I.validate(await exported.json(),members);return model;
      }).catch(error=>{cached=null;throw error;});
    }
    return cached;
  }
  function documentLink(d){
    const div=el('div',null,'ts-source');
    add(div,el('strong',d.symbol+' — '+d.title),para((d.document_date||'التاريخ غير متحقق')+' | '+(d.verification==='catalog_only'?'فهرس رسمي فقط؛ النص غير متحقق':'مقتطف رسمي متحقق')+' | '+(d.note_ar||'')),link(d.link_type==='official_directory'?'دليل الجداول الرسمي — بحث برمز الوثيقة':'الوثيقة الرسمية — WTO',d.source_url));
    return div;
  }
  function evidence(row){
    const d=model.documents.find(x=>x.id===row.document_id), box=el('article',null,'ts-evidence');
    add(box,el('strong',row.summary_ar||row.subsector),para(memberName(row.member_id)+' | '+(C.obligations.find(x=>x[0]===row.obligation)?.[2]||row.obligation)+' | '+(row.mode?'Mode '+row.mode:'التزام غير مقيّد بنمط في النص المستخرج')+' | '+label(row.classification)),para('النطاق: '+row.subsector+(row.cpc?' | CPC '+row.cpc:'')));
    const details=el('details');const original=el('blockquote',row.original_text);original.dir='ltr';add(details,el('summary','النص الإنجليزي الأصلي والمصدر'),original,para(d.symbol+' | ص. '+row.page+' | تاريخ التحقق: '+d.verified_on),link('فتح الوثيقة الرسمية',d.source_url));box.append(details);
    return box;
  }
  function exportRows(rows){
    const a=el('a');a.href=URL.createObjectURL(new Blob([C.csv(model,rows)],{type:'text/csv;charset=utf-8'}));a.download='trade-services-verified.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  const exportNotice=()=>para('المصدر: تصدير WTO / World Bank I-TIP الرسمي بتاريخ '+itip.source.retrieved_on+'؛ بيانات القاعدة ليست تدقيقاً مستقلاً لكل وثيقة ملزمة. راجع الجدول الأصلي وملاحقه والقيود الأفقية والحواشي. الخانة الفارغة أو غياب الصف لا يفيدان عدم الالتزام.');
  function exportSource(root,type,row){
    const src=itip.source[type];
    add(root,para('مرجع المصدر: '+src.file+' | سجل رقم '+row.source_row+' (رقم سجل CSV لا رقم صفحة) | تحميل '+itip.source.retrieved_on),link('قاعدة I-TIP الرسمية',itip.source.url),el('span',' · '),link('دليل الوثائق الأصلية',itip.source.documents_url));
  }
  const english=(parent,title,txt)=>{
    const box=el('div',null,'ts-original');const value=el('p',txt||'— بيانات غير متاحة');value.dir=txt?'ltr':'rtl';
    add(box,el('strong',title),value);parent.append(box);
  };
  function rowCard(r,type='commitments',mode='',obligation=''){
    const card=el('article',null,'ts-evidence');
    const title=r.w120_code==='HORIZONTAL'?'الالتزامات / الاستثناءات الأفقية':r.w120_code==='UNCLASSIFIED'?'صف بلا رمز قطاع في المصدر':r.SectorName||r.Sector||r.w120_code;
    const heading=el('strong',memberName(r.member_id)+' | ');const name=el('bdi',title);name.dir=r.w120_code==='HORIZONTAL'||r.w120_code==='UNCLASSIFIED'?'rtl':'ltr';heading.append(name);
    add(card,heading,para('نطاق المصدر: '+(r.SectorText||'غير محدد في الصف')));
    if(type==='mfn'){
      english(card,'التدبير / MFN exemption',r.MFNExemption);
      const block=el('details');add(block,el('summary','الدول، المدة المقصودة، الشروط والمصدر'));english(block,'Countries',r.Countries);english(block,'Intended duration',r.IntendedDuration);english(block,'Conditions',r.Conditions);exportSource(block,type,r);card.append(block);return card;
    }
    const block=el('details');block.open=Boolean(mode);
    const modes=mode?[Number(mode)]:[1,2,3,4], types=obligation==='market_access'?['MA']:obligation==='national_treatment'?['NT']:obligation==='additional'?[]:['MA','NT'];
    const chips=el('div',null,'ts-chips');
    for(const key of types)for(const n of modes){const v=r[key+n];chips.append(el('span',key+n+' · '+label(I.status(v)),'ts-chip'));}
    if(types.length)card.append(chips);
    add(block,el('summary','النص الأصلي للجدول والقيود والحواشي'));
    if(r.Headnote)english(block,'Headnote',r.Headnote);
    for(const key of types)for(const n of modes)english(block,key+n+' · '+label(I.status(r[key+n])),r[key+n]);
    if(r.AdditionalCommitment)english(block,'Additional commitments',r.AdditionalCommitment);
    if(r.Footnotes)english(block,'Footnotes',r.Footnotes);
    exportSource(block,type,r);card.append(block);return card;
  }
  function exportItip(rows,type){
    const a=el('a');a.href=URL.createObjectURL(new Blob([I.csv(itip,rows,type)],{type:'text/csv;charset=utf-8'}));a.download=type==='mfn'?'GATS-MFN-results.csv':'GATS-commitments-results.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  const sectorList=()=>[['','كل القطاعات'],['HORIZONTAL','الالتزامات والاستثناءات الأفقية'],...sectorOptions(),['UNCLASSIFIED','رمز غير محدد في المصدر']];
  function browse(root){
    const card=section(root,'مستكشف التزامات الخدمات | Services commitments');
    add(card,para(itip.coverage.commitment_economies+' نطاقاً اقتصادياً | '+itip.commitments.length.toLocaleString('en-US')+' صف التزامات | '+itip.mfn.length.toLocaleString('en-US')+' صف استثناءات MFN'),exportNotice());
    const controls=toolbar();card.append(controls);
    const member=field(controls,'عضو / نطاق اقتصادي',[['','جميع النطاقات'],...memberOptions()],currentMember);
    const type=field(controls,'نوع البيانات',[['commitments','التزامات GATS'],['mfn','استثناءات MFN']],presetType);
    const sector=field(controls,'القطاع (W/120)',sectorList(),presetSector);
    const detail=field(controls,'الخدمة الفرعية (W/120)',[['','كل الخدمات الفرعية']]);
    const mode=field(controls,'نمط التوريد',[['','جميع الأنماط'],...modeOptions()]);
    const obligation=field(controls,'نوع الالتزام',[['','جميع الالتزامات'],...C.obligations.slice(0,3).map(x=>[x[0],x[2]])]);
    const classification=field(controls,'تصنيف الخانة',[['','جميع التصنيفات'],...['none','unbound','qualified','unknown'].map(k=>[k,label(k)])]);
    const search=el('input',null,'input');search.placeholder='ابحث بالنص الأصلي أو اسم الخدمة أو رمز W/120/CPC إن ورد';search.setAttribute('aria-label','بحث التزامات الخدمات');card.append(search);
    const result=el('div');result.setAttribute('aria-live','polite');card.append(result);
    const docs=section(root,'وثائق المصدر التي تم التحقق منها مستقلاً');
    let page=0, timer=null;
    function render(reset=true){
      if(reset)page=0;currentMember=member.value;
      const mfn=type.value==='mfn';mode.disabled=mfn;obligation.disabled=mfn;classification.disabled=mfn||obligation.value==='additional';
      const rows=I.select(itip,{member:member.value,sector:sector.value,code:detail.value,query:search.value,type:type.value,mode:mfn?'':mode.value,obligation:mfn?'':obligation.value,classification:classification.disabled?'':classification.value});
      const count=rows.length,pageSize=20,max=Math.max(0,Math.ceil(count/pageSize)-1);page=Math.min(page,max);
      result.replaceChildren(para(count.toLocaleString('en-US')+' صف مطابق من التصدير الرسمي. '+(count?'عرض '+(page*pageSize+1)+'–'+Math.min(count,(page+1)*pageSize)+'':'لا توجد بيانات مطابقة بهذا الاختيار، ولا يفيد ذلك أن العضو غير ملتزم أو بلا استثناءات.')));
      if(member.value==='ITIP-EU25'||member.value==='EU'||member.value==='GBR')result.append(para('تنبيه: يُعرض نطاق EU-25 كما ورد في المصدر ولا يُعامل كجدول الاتحاد الأوروبي الحالي أو جدول المملكة المتحدة.'));
      if(count){const tools=toolbar();add(tools,button('تصدير النتائج CSV',()=>exportItip(rows,type.value)));
        const prev=button('السابق',()=>{page--;render(false);});prev.disabled=page===0;const next=button('التالي',()=>{page++;render(false);});next.disabled=page>=max;add(tools,prev,next,para('صفحة '+(page+1)+' / '+(max+1)));result.append(tools);
        for(const r of rows.slice(page*pageSize,(page+1)*pageSize))result.append(rowCard(r,type.value,mfn?'':mode.value,mfn?'':obligation.value));}
      const found=model.documents.filter(d=>!member.value||d.member_id===member.value);
      docs.replaceChildren(el('h3','وثائق المصدر التي تم التحقق منها مستقلاً','card-title'),...found.map(documentLink));
      for(const r of C.search(model,{member:member.value,sector:sector.value,mode:mode.value,obligation:obligation.value,query:search.value}))if(!mfn)docs.append(evidence(r));
      docs.append(link('دليل الجداول والملاحق الأصلية لجميع الأعضاء',itip.source.documents_url));
    }
    function updateDetails(){
      const options=new Map();for(const r of I.select(itip,{member:member.value,sector:sector.value,type:type.value}))options.set(r.w120_code,r.SectorName||r.Sector||r.w120_code);
      setOptions(detail,[['','كل الخدمات الفرعية'],...[...options].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true}))],detail.value);render();
    }
    for(const control of [member,type,sector])control.addEventListener('change',()=>{detail.value='';updateDetails();});
    for(const control of [detail,mode,obligation,classification])control.addEventListener('change',()=>render());
    search.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>render(),150);});updateDetails();
  }
  function setOptions(select,options,preferred){
    select.replaceChildren();for(const [id,name] of options){const o=el('option',name);o.value=id;select.append(o);}
    select.value=options.some(([id])=>id===preferred)?preferred:(options[0]?.[0]||'');
  }
  function renderSide(grid,id,side,mode,obligation){
    const box=section(grid,memberName(id));box.append(el('strong',side.status==='conflict'?'صفوف متعددة — يلزم تطابق النطاق':label(side.status)));
    for(const row of side.rows)box.append(rowCard(row,'commitments',mode,obligation));
    if(!side.rows.length)box.append(para('لا توجد خانة مطابقة في هذا التصدير.'));
    const h=el('details');add(h,el('summary','القيود الأفقية ('+side.horizontal.length+')'));
    for(const r of side.horizontal)h.append(rowCard(r,'commitments',mode,obligation));
    if(!side.horizontal.length)h.append(para('لا تظهر قيود أفقية لهذا العضو في التصدير. لا يعني عدم وجودها.'));
    box.append(h);
  }
  function comparison(root){
    const card=section(root,'مقارنة الالتزامات | Commitment comparison'), controls=toolbar();add(card,exportNotice(),controls);
    const a=field(controls,'العضو الأول',memberOptions(),currentMember||'SAU');
    const b=field(controls,'العضو الثاني',memberOptions(),'CHN');
    const sector=field(controls,'القطاع',sectorOptions(),'1');
    const code=field(controls,'الخدمة / رمز W/120',[],'');
    const mode=field(controls,'نمط التوريد',modeOptions(),'3');
    const obligation=field(controls,'الالتزام',C.obligations.slice(0,2).map(x=>[x[0],x[2]]),'market_access');
    const result=el('div');result.setAttribute('aria-live','polite');card.append(result);
    function render(){
      const comparison=I.compare(itip,a.value,b.value,code.value,mode.value,obligation.value);
      const grid=el('div',null,'grid-2');
      result.replaceChildren(para(comparison.result==='insufficient_evidence'?'لا تتوافر أدلة كافية لاستخلاص مقارنة قانونية موحدة. راجع النصوص الفردية.':'تظهر النصوص من المصدر جنباً إلى جنب. لا يعني تطابق الرمز أو التصنيف تكافؤ الالتزام؛ راجع نطاق الخدمة والحواشي والقيود الأفقية.'));
      renderSide(grid,a.value,comparison.left,mode.value,obligation.value);renderSide(grid,b.value,comparison.right,mode.value,obligation.value);result.append(grid);
      const selected=[...comparison.left.rows,...comparison.left.horizontal,...comparison.right.rows,...comparison.right.horizontal];
      if(selected.length)result.append(button('تصدير نطاق المقارنة والقيود الأفقية CSV',()=>exportItip(selected,'commitments')));
      if(a.value==='ITIP-EU25'||b.value==='ITIP-EU25'||a.value==='GBR'||b.value==='GBR')result.append(para('لا يجوز استخدام جدول EU-25 بدلاً من جدول المملكة المتحدة أو الاتحاد الأوروبي الحالي.'));
    }
    function scopes(){setOptions(code,I.codes(itip,[a.value,b.value],sector.value).map(([id,name])=>[id,name]),code.value||'1.A.a');render();}
    for(const control of [a,b,sector])control.addEventListener('change',scopes);for(const control of [code,mode,obligation])control.addEventListener('change',render);scopes();
  }
  function negotiation(root){
    const card=section(root,'مركز دعم المفاوضات | Negotiation intelligence');
    add(card,para('منطقة عامة: أداة عمل وصفية للبيانات المنشورة فقط. لا تُدخل أي عروض أو وثائق أو بيانات تفاوضية سرية. لا تخزين ولا إرسال للاختيارات.'),exportNotice());
    const controls=toolbar();card.append(controls);
    const partner=field(controls,'الشريك المقارن',memberOptions(),'CHN');
    const sector=field(controls,'القطاع',sectorOptions(),'1'),code=field(controls,'الخدمة / رمز W/120',[]);
    const mode=field(controls,'نمط التوريد',modeOptions(),'3');
    const obligation=field(controls,'الالتزام',C.obligations.slice(0,2).map(x=>[x[0],x[2]]),'market_access');
    const opts=['unknown','none','qualified','unbound','not_scheduled'].map(x=>[x,label(x)]);
    const request=field(controls,'طلب افتراضي',opts,'unknown'),offer=field(controls,'عرض افتراضي',opts,'unknown');
    const result=el('div');result.setAttribute('aria-live','polite');card.append(result);
    function render(){
      const compared=I.compare(itip,'SAU',partner.value,code.value,mode.value,obligation.value),initial=compared.left;
      const s=C.scenario(initial.status==='conflict'?'unknown':initial.status,request.value,offer.value);
      result.replaceChildren(el('h4','خط الأساس السعودي (حسب صف التصدير): '+(initial.status==='conflict'?'نطاق متعدد':label(initial.status))),para(s.result==='insufficient_evidence'?'لا يمكن تقييم الفجوة: يلزم استكمال الأدلة والطلب والعرض.':s.result==='same_label_review_text'?'تطابق وصفي، لا يعني اتفاقاً قانونياً.':'اختلاف وصفي يستلزم مراجعة النص والنطاق.'));
      const grid=el('div',null,'grid-2');renderSide(grid,'SAU',initial,mode.value,obligation.value);renderSide(grid,partner.value,compared.right,mode.value,obligation.value);
      result.append(grid,para('قائمة المراجعة: المواد XVI وXVII وXVIII من GATS، الالتزامات الأفقية، تعريف الخدمة، CPC إن ورد، القيود الكمية، التراخيص، الاستثناءات، الأنظمة السعودية والمشاورات مع الجهات المختصة. هذه ليست توصية تفاوضية معتمدة.'),button('مراجعة ملف المملكة في الخدمات',()=>open('saudi','SAU')));
    }
    function scopes(){setOptions(code,I.codes(itip,['SAU',partner.value],sector.value).map(([id,name])=>[id,name]),code.value||'1.A.a');render();}
    for(const x of [partner,sector])x.addEventListener('change',scopes);for(const x of [code,mode,obligation,request,offer])x.addEventListener('change',render);scopes();
  }
  function saudi(root){
    const card=section(root,'Saudi Services Profile | ملف المملكة في الخدمات');
    const counts=itip.coverage.counts.SAU||{commitments:0,mfn:0};
    add(card,para(counts.commitments+' صف التزامات GATS و'+counts.mfn+' صف استثناء MFN في التصدير الرسمي؛ تشمل الصفوف الأفقية والمتكررة بحسب نطاق المصدر.'),exportNotice());
    const actions=toolbar();add(actions,button('استعراض جميع صفوف المملكة',()=>open('browse','SAU')),button('مقارنة المملكة بالدول',()=>open('compare','SAU')),button('الاتفاقيات السعودية والخليجية',()=>openItad('saudi')),button('منازعات GATS',()=>related(root,'SAU')),button('Saudi Watch',()=>showSec('saudi')));card.append(actions);
    const matrix=section(root,'التغطية القطاعية في جدول المملكة');
    matrix.append(para('عدد صفوف المصدر حسب القطاع، وليس مؤشراً لكمية الالتزامات أو درجة الانفتاح.'));
    const table=el('table',null,'ts-matrix'), head=el('thead'),tr=el('tr');for(const t of ['القطاع','صفوف GATS','صفوف MFN'])tr.append(el('th',t));head.append(tr);table.append(head);
    const tbody=el('tbody');for(const [id,en,ar] of C.sectors){const tr=el('tr');tr.append(el('td',ar+' · '+id));for(const key of ['commitments','mfn']){const td=el('td');const n=I.select(itip,{member:'SAU',sector:id,type:key}).length;td.append(button(String(n),()=>open('browse','SAU',id,key)));tr.append(td);}tbody.append(tr);}table.append(tbody);matrix.append(table);
    const horizontal=section(root,'القيود والالتزامات الأفقية للمملكة');for(const r of I.select(itip,{member:'SAU',code:'HORIZONTAL'}))horizontal.append(rowCard(r));
    const mfn=section(root,'استثناءات الدولة الأولى بالرعاية — MFN');for(const r of I.select(itip,{member:'SAU',type:'mfn'}))mfn.append(rowCard(r,'mfn'));
    const docs=section(root,'الوثائق الأصلية والمقتطفات المتحققة');for(const d of model.documents.filter(x=>x.member_id==='SAU'))docs.append(documentLink(d));for(const r of C.search(model,{member:'SAU'}))docs.append(evidence(r));
  }
  async function related(root,member){
    const old=root.querySelector('.ts-related');if(old)old.remove();
    const box=section(root,'منازعات GATS ذات الصلة بالعضو');box.classList.add('ts-related');
    box.append(para('الترشيح حسب اتفاقية GATS ومشاركة العضو؛ لا يعني تطابقاً مع التزام محدد.'));
    try{
      const q=new URLSearchParams({agreements:'GATS',participant_id:member,per_page:'30'});
      const raw=await fetcher('/api/disputes?'+q);if(!raw.ok)throw Error();
      const data=await raw.json();box.append(para(data.total+' قضية؛ تعرض حتى 30 نتيجة.'));
      for(const ds of data.disputes)box.append(button(ds.ds_number+' — '+(ds.short_title||ds.title),()=>caseOpener(ds.ds_number)));
    }catch{box.append(para('تعذر تحميل المنازعات؛ حاول مجدداً.'));}
  }
  function unified(root){
    const card=section(root,'البحث الموحد | Unified public search');
    const query=el('input',null,'input');query.placeholder='رمز الوثيقة، رقم القضية، الاسم أو عبارة';query.setAttribute('aria-label','البحث الموحد');
    const results=el('div');results.setAttribute('aria-live','polite');
    let ticket=0;
    async function run(){
      const q=query.value.trim(),t=++ticket;results.replaceChildren();
      if(!q){results.append(para('أدخل عبارة البحث.'));return;}
      const svc=C.search(model,{query:q});
      const docs=model.documents.filter(d=>[d.symbol,d.title,d.note_ar].some(x=>String(x||'').toLowerCase().includes(q.toLowerCase())));
      const memberMatch=members.find(m=>[m.arabic_name,m.english_name].some(n=>String(n||'').toLowerCase()===q.toLowerCase()));
      const exportRows=I.select(itip,memberMatch?{member:memberMatch.id}:{query:q});
      const sb=section(results,'الخدمات: '+exportRows.length+' صف من I-TIP، '+svc.length+' مقتطفات متحققة، '+docs.length+' وثائق');for(const r of exportRows.slice(0,10))sb.append(rowCard(r));for(const r of svc)sb.append(evidence(r));for(const d of docs)sb.append(documentLink(d));
      const requests=[fetcher('/api/disputes?'+new URLSearchParams({q,per_page:'15'})),fetcher('/api/itad')];
      const found=await Promise.allSettled(requests.map(async p=>{const r=await p;if(!r.ok)throw Error();return r.json();}));if(t!==ticket)return;
      const db=section(results,'المنازعات');if(found[0].status==='fulfilled'){let ds=found[0].value;db.append(para(ds.total+' نتيجة (أول 15)'));for(const d of ds.disputes)db.append(button(d.ds_number+' — '+(d.short_title||d.title),()=>caseOpener(d.ds_number)));}else db.append(para('تعذر تحميل المنازعات.'));
      const ab=section(results,'الاتفاقيات الدولية');
      if(found[1].status==='fulfilled'){
        const rec=found[1].value.records||[];const needle=q.toLowerCase();
        const matches=rec.filter(r=>[r.title,r.name,r.title_en,r.title_ar,r.short_title,r.short_name,r.id].some(v=>String(v??'').toLowerCase().includes(needle)));
        ab.append(para(matches.length+' نتيجة بالعنوان أو المعرّف (أول 15)'));
        for(const r of matches.slice(0,15))ab.append(para(r.title_ar||r.title||r.title_en||r.name||r.id));
        ab.append(button('فتح مستكشف الاتفاقيات',()=>showSec('itad')));
      }else ab.append(para('تعذر تحميل الاتفاقيات.'));
    }
    query.addEventListener('keydown',e=>{if(e.key==='Enter')run();});add(card,query,button('بحث',run),results);
  }
  function render(){
    const root=document.getElementById('trade-services');if(!root||!model)return;
    root.replaceChildren();
    const hero=el('div',null,'sec-head');add(hero,el('h2','التزامات تجارة الخدمات ودعم المفاوضات','sec-title'),el('div','WTO/GATS · قاعدة I-TIP الرسمية · التحقق من الوثائق الأصلية مطلوب','sec-sub'));root.append(hero);
    const tabs=toolbar();for(const [id,name] of [['browse','مستكشف الخدمات'],['compare','المقارنة'],['negotiation','دعم المفاوضات'],['saudi','ملف المملكة'],['unified','البحث الموحد']]){const b=button(name,()=>{tab=id;render();});b.setAttribute('aria-pressed',String(tab===id));tabs.append(b);}root.append(tabs);
    ({browse,compare:comparison,negotiation,saudi,unified}[tab]||browse)(root);
  }
  async function load(f,c){
    fetcher=f;caseOpener=c;const ticket=++revision;
    const root=document.getElementById('trade-services');root.replaceChildren(para('جارٍ تحميل سجل الخدمات…'));
    try{await data();if(ticket===revision)render();}catch{if(ticket===revision)root.replaceChildren(para('تعذر تحميل سجل الخدمات الموثق.'),button('إعادة المحاولة',()=>load(f,c)));}
  }
  function open(view='browse',member='SAU',sector='',type='commitments'){tab=view;currentMember=member;presetSector=sector;presetType=type;showSec('services');}
  function mountLinks(){
    for(const [id,title,view] of [['services-dashboard','التزامات الخدمات ودعم المفاوضات','browse'],['services-saudi','Saudi Services Watch — التزامات المملكة','saudi']]){
      const target=document.getElementById(id);if(!target)continue;
      target.replaceChildren(el('h3',title,'card-title'),para('تصدير WTO I-TIP لالتزامات GATS واستثناءات MFN، مع روابط الأدلة الأصلية وتنبيهات نطاق البيانات.'),button('عرض سجل الخدمات',()=>open(view)),button('مركز دعم المفاوضات (عام)',()=>open('negotiation')));
    }
  }
  function country(id){const target=document.getElementById('services-country');if(target)target.replaceChildren(button('التزامات الخدمات لهذا العضو',()=>open('browse',id)));}
  document.addEventListener('DOMContentLoaded',mountLinks);
  return {load,open,country};
})();
