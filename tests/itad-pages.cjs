const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const root=path.resolve(process.argv[2]);
const ctx=vm.createContext({
  URL,Response,document:{currentScript:{src:"https://example.org/TRADE-CASES2/pages.js?v=test"}},
  window:{fetch:async url=>{
    assert.ok(url.pathname.startsWith("/TRADE-CASES2/"));
    assert.equal(url.searchParams.get("v"),"test");
    return new Response(fs.readFileSync(path.join(root,path.basename(url.pathname))));
  }},
});
for(const file of ["pages.js","itad.js"])vm.runInContext(fs.readFileSync(path.join(root,file),"utf8"),ctx);
(async()=>{
  const response=await vm.runInContext('tradePages.request("/api/itad")',ctx);
  const snapshot=await response.json();
  const search=vm.runInContext("ITAD.results",ctx);
  const results=filters=>Array.from(search(snapshot.records,
    {q:"",parties:[],types:[],status:"",topic:"",article:"",logic:"AND",region:"",source:"",verification:"",...filters},
    snapshot.topics,snapshot.members),r=>r.id);
  const participantIds = new Set(snapshot.records.flatMap(r=>[...r.parties,...r.signatories].map(p=>p.id)));
  for (const field of ["english_name","arabic_name"]) {
    const names = [...participantIds].map(id=>snapshot.members[id][field].normalize("NFKC").toLowerCase());
    assert.equal(new Set(names).size,names.length);
  }
  for (const [id, name] of [["IIA-countries-3","الجزائر"],["IIA-countries-4","أندورا"],
      ["IIA-countries-14","جزر البهاما"],["KWT","الكويت"],["LBN","لبنان"]]) {
    assert.equal(snapshot.members[id].arabic_name,name);
    const matches = results({parties:[id]});
    assert.ok(matches.some(r=>r.startsWith("RTA-")));
    assert.ok(matches.some(r=>r.startsWith("UNCTAD-")));
  }
  const algeria = snapshot.records.flatMap(r=>r.signatories).find(p=>p.id==="IIA-countries-3");
  assert.equal(algeria.source_name,"Algeria");
  assert.equal(algeria.source_party_id,"RTA-P-d854169a7fa8");
  assert.notEqual(snapshot.members.HKG.english_name,snapshot.members.CHN.english_name);
  assert.notEqual(snapshot.members.EC.english_name,snapshot.members.EU.english_name);
  assert.equal(results({parties:["SAU"]}).length,36);
  const regionalIds=results({source:"https://rtais.wto.org/"});
  assert.equal(regionalIds.length,417);
  assert.equal(results({source:"https://rtais.wto.org/",types:["accession"]}).length,26);
  const cptpp = snapshot.records.find(r=>r.title==="CPTPP - Accession of the United Kingdom");
  assert.ok(results({parties:["JPN","GBR"],types:["accession"]}).includes(cptpp.id));
  assert.ok(!results({parties:["USA"],types:["accession"]}).includes(cptpp.id));
  assert.ok(results({parties:["IIA-countries-194"],types:["accession"]}).some(id=>snapshot.records.find(r=>r.id===id).title==="COMESA - Accession of Tunisia"));
  const eftaGcc = snapshot.records.find(r=>r.id==="RTA-ff4e7c9e2eeec2b6");
  assert.ok(regionalIds.includes(eftaGcc.id));
  assert.equal(eftaGcc.source,"https://rtais.wto.org/UI/PublicShowRTAIDCard.aspx?rtaid=462");
  assert.equal(eftaGcc.document_catalog,"https://www.efta.int/free-trade/free-trade-agreements/gcc");
  const regional = snapshot.records.filter(record=>regionalIds.includes(record.id));
  assert.ok(regional.filter(record=>record.source?.includes("PublicShowRTAIDCard")).length > 1);
  for (const kind of ["text","annex","catalog"]) {
    assert.ok(regional.some(record=>record.document_links?.some(link=>link.kind===kind)));
  }
  assert.ok(results({parties:["SAU"],types:["fta"]}).includes(eftaGcc.id));
  assert.ok(results({q:'"كندا وقطر"',source:"https://investmentpolicy.unctad.org/"}).includes("UNCTAD-5302"));
  assert.ok(results({parties:["SAU"]}).includes("WTO-SAU-ACCESSION"));
  assert.ok(results({parties:["SAU","JPN"]}).every(id=>snapshot.records.find(r=>r.id===id).parties.some(p=>p.id==="JPN")));
  assert.ok(results({parties:["SAU","JPN"],logic:"OR"}).length>5);
  assert.deepEqual(results({parties:["SA"]}),[]);
  assert.ok(results({q:"تسوية المنازعات",types:["dispute-settlement"]}).includes("DSU"));
  assert.ok(results({q:'"general agreement on trade in services"'}).includes("GATS"));
  assert.ok(!results({q:'"general agreement on trade in services" -services'}).length);
  assert.ok(results({article:"II",topic:"mfn"}).includes("GATS"));
  assert.ok(snapshot.records.find(r=>r.id==="ADA").reviewed_dispute_links.some(link=>link.dispute==="DS454"));
  console.log("ITAD static routes, exact parties, Arabic/English search, exclusions and WTO links passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
