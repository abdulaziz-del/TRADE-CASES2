const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const site = path.resolve(process.argv[2]);
const context = vm.createContext({URL, Response,
  document:{currentScript:{src:"https://example.com/TRADE-CASES2/pages.js?v=test"}},
  window:{fetch:async url => {
    assert.ok(url.pathname.startsWith("/TRADE-CASES2/"));
    assert.equal(url.searchParams.get("v"),"test");
    return new Response(fs.readFileSync(path.join(site,path.basename(url.pathname))));
  }},
});
for (const script of ["saudi-watch.js","pages.js"]) {
  vm.runInContext(fs.readFileSync(path.join(site,script),"utf8"),context);
}

(async () => {
  const data = await (await vm.runInContext('tradePages.request("/api/saudi-intelligence")',context)).json();
  const {matching,sorted} = vm.runInContext("SaudiWatch",context);
  const rows = data.records;
  const select = options => matching(rows, {
    filters:{}, query:"", logic:"AND", from:"", to:"", min:"", max:"", metric:null,
    recentOnly:false, ...options,
  },data.milestones_verified_on,data.members);
  assert.equal(rows.length,data.metrics.total);
  assert.equal(select({filters:{roles:["complainant"]}})[0].ds_number,"DS606");
  assert.ok(select({filters:{roles:["original-third"],categories:["partner"]}}).some(row=>row.ds_number==="DS454"));
  assert.ok(!select({filters:{roles:["respondent"]},query:"DS454"}).length);
  assert.ok(select({filters:{roles:["respondent"]},query:"DS454",logic:"OR"}).some(row=>row.ds_number==="DS454"));
  assert.ok(select({filters:{roles:["original-third","compliance-third"]}}).some(row=>row.ds_number==="DS484"));
  assert.ok(!select({min:"1"}).length);
  assert.equal(select({metric:"verified-law"}).length,data.metrics.with_law);
  assert.deepEqual(Array.from(select({metric:"confirmed-export"}),row=>row.ds_number),["DS606"]);
  assert.ok(select({recentOnly:true}).some(row=>row.ds_number==="DS639"));
  assert.ok(select({from:"2026-09-25",to:"2026-09-25"}).some(row=>row.ds_number==="DS639"));
  for (const key of Object.keys(data.facets)) {
    for (const value of new Set(rows.flatMap(row=>row.facets[key]))) {
      const expected = rows.filter(row=>row.facets[key].includes(value));
      assert.deepEqual(Array.from(select({filters:{[key]:[value]}}),row=>row.ds_number),expected.map(row=>row.ds_number));
    }
  }
  const byDate = sorted(rows,"date");
  assert.ok((byDate[0].initial_date||"") >= (byDate.at(-1).initial_date||""));
  assert.equal(rows.find(row=>row.ds_number==="DS95").sari.score,null);
  console.log("Saudi Watch Pages routes, all populated facets, search logic, KPIs, dates and score filters passed");
})().catch(error => { console.error(error); process.exitCode=1; });
