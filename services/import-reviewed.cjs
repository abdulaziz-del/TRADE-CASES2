/* Offline reviewed-evidence intake. Never downloads, deploys, or changes disputes. */
const fs=require('node:fs');
const path=require('node:path');
const C=require('./core.js');
const root=__dirname;
const target=path.join(root,'commitments.json');
const registry=JSON.parse(fs.readFileSync(path.join(root,'../data/wto_members.json')));
function merge(existing,incoming){
  C.validate(existing,registry);
  C.validate(incoming,registry);
  const merged=structuredClone(existing);
  for(const [kind,rows] of [['documents',incoming.documents],['records',incoming.records]]){
    const byId=new Map(merged[kind].map(r=>[r.id,r]));
    for(const item of rows){
      if(byId.has(item.id)){
        // Revisions require a new immutable ID; no silent overwrites.
        if(JSON.stringify(byId.get(item.id))!==JSON.stringify(item))throw Error('Existing evidence differs: '+item.id);
      }else{merged[kind].push(item);byId.set(item.id,item);}
    }
  }
  return C.validate(merged,registry);
}
if(require.main===module){
  try{
    const input=process.argv[2];
    if(!input)throw Error('Usage: node services/import-reviewed.cjs reviewed.json [--write]');
    if(process.argv.slice(3).some(x=>x!=='--write'))throw Error('Unknown argument');
    const existing=JSON.parse(fs.readFileSync(target));
    const incoming=JSON.parse(fs.readFileSync(input));
    const merged=merge(existing,incoming);
    console.log(JSON.stringify({documents_before:existing.documents.length,documents_after:merged.documents.length,records_before:existing.records.length,records_after:merged.records.length,mode:process.argv.includes('--write')?'local-write':'dry-run'},null,2));
    if(process.argv.includes('--write')){
      const tmp=target+'.tmp';fs.writeFileSync(tmp,JSON.stringify(merged,null,2)+'\n',{flag:'wx'});fs.renameSync(tmp,target);
      console.log('Local public data updated. Review the diff and rebuild Pages before any approved deployment.');
    }
  }catch(e){console.error(e.message);process.exitCode=1;}
}
module.exports={merge};
