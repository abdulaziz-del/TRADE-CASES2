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
