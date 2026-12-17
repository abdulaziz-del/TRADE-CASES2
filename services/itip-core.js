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
