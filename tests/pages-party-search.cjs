const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const vm = require("node:vm");

(async () => {
  const files = path.resolve(process.argv[2]);
  const context = vm.createContext({
    URL, Response, structuredClone,
    document: {currentScript:{src:"https://example.test/TRADE-CASES2/pages.js"}},
    window: {fetch: async url => {
      assert.match(url.pathname, /^\/TRADE-CASES2\//);
      return new Response(await fs.readFile(path.join(files, path.basename(url.pathname))));
    }},
  });
  vm.runInContext(await fs.readFile(path.join(files,"pages.js"),"utf-8"),context);
  const request = vm.runInContext("tradePages.request",context);
  const ids = async query => {
    const response = await request("/api/disputes?per_page=999&"+query);
    return new Set((await response.json()).disputes.map(record => record.ds_number));
  };
  const get = async route => (await request("/api/"+route)).json();
  const original = (await get("disputes/DS454")).parties.original_third_parties;
  assert.equal(original.length,7);
  assert.equal(original.find(party=>party.member_id==="SAU").source_name,"Saudi Arabia, Kingdom of");
  const third = await ids("third_party_id=SAU");
  assert.ok(third.has("DS454") && third.has("DS484"));
  assert.deepEqual(third,await ids("third_party=Saudi+Arabia%2C+Kingdom+of"));
  assert.equal((await ids("third_party=Saudi")).size,0);
  assert.ok(!(await ids("complainant_id=SAU")).has("DS454"));
  assert.ok(!(await ids("respondent_id=SAU")).has("DS454"));
  assert.ok((await ids("participant_id=SAU")).has("DS454"));
  assert.ok((await ids("complainant_id=BRA&complainant_id=JPN&respondent_id=CHN&third_party_id=SAU")).has("DS454"));
  assert.ok(!(await ids("complainant_id=BRA&third_party_id=SAU&logic=AND")).has("DS454"));
  assert.ok((await ids("complainant_id=BRA&third_party_id=SAU&logic=OR")).has("DS454"));
  assert.ok((await ids("respondent_id=FRA")).has("DS316"));
  assert.ok(!(await ids("third_party_id=EC")).has("DS454"));
  assert.ok((await ids("third_party_id=EU-EC")).has("DS454"));
  const profile = await get("country/Saudi%20Arabia%2C%20Kingdom%20of");
  assert.ok(profile.as_third_party.cases.some(record=>record.ds_number==="DS454"));
  const watch = await get("saudi-watch");
  assert.equal(watch.disputes.find(record=>record.ds_number==="DS454")._sa_role,"third_party");
  console.log("GitHub Pages party search, registry aliases, profiles and Saudi Watch passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
