import {createHash} from "node:crypto";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";
const checkout=resolve(process.env.MUSICOPS_APP_CHECKOUT);
const {default:worker}=await import(pathToFileURL(resolve(checkout,"dist/server/index.js")).href);
const owner="fixture-owner";
const hash=x=>createHash("sha256").update(x).digest("hex");
const env={MUSICOPS_CHATGPT_TOKEN:"ab".repeat(32),MUSICOPS_OWNER_SUBJECT_SHA256:hash(owner)};
const mode=process.env.FIXTURE_MODE;
const realFetch=globalThis.fetch;
globalThis.fetch=async(url,init)=>{
  assert.ok(url.startsWith("https://musicops.senyao.org/"));
  return realFetch(url.replace("https://musicops.senyao.org","http://127.0.0.1:18781"),init);
};
async function call(name,args={},expectError=false){
  const body={jsonrpc:"2.0",id:1,method:"tools/call",params:{name,arguments:args}};
  const r=await worker.fetch(new Request("https://fixture/mcp",{method:"POST",headers:{"oai-authenticated-user-id":owner},body:JSON.stringify(body)}),env);
  const envelope=(await r.json()).result;
  const data=JSON.parse(envelope.content[0].text);
  assert.equal(envelope.isError,expectError,JSON.stringify(data));
  return data;
}
const probe=await call("musicops_connection_probe");
assert.ok(probe.credential_probe.authenticated);
assert.ok(probe.credential_probe.action_set_matches);
const catalog=await call("musicops_contract",{view:"full"});
const contracts=JSON.parse(readFileSync(resolve(checkout,"src/contracts.json"),"utf8"));
for(const a of contracts.actions) assert.deepEqual(a.input_schema,catalog.actions.find(x=>x.name===a.name).input_schema);
const read=async (file,include=["lyrics_text"],suffix="")=>{
  const r=await call("musicops_library_read",{file_path:file,include,request_id:"m31-read-"+mode+"-"+file+"-"+suffix});
  assert.equal(r.operation.status,"succeeded");
  return r.operation.result.lyrics;
};
const source=await read("source.mp3");
assert.equal(source.source,"TXXX:lyrics");
assert.equal(source.sha256,hash(source.text));
assert.ok(source.text.length>500);
assert.equal(source.choices.find(c=>c.tag===source.source).sha256,source.sha256);
assert.equal(source.choices.length,2);
assert.notEqual(source.choices[0].sha256,source.choices[1].sha256);
const summary=await read("source.mp3",["lyrics_summary"],"summary");
assert.equal(summary.text,undefined);
assert.equal(summary.sha256,source.sha256);
console.log("PASS "+mode+": full MP3 read, exact selected digest, alternatives, summary no text");
async function copy(file,lyrics_source,suffix){
  let r=await call("musicops_library_update_lyrics",{items:[{file_path:file,lyrics_source}],request_id:"m31-copy-"+mode+"-"+suffix});
  if(mode==="strict"){
    assert.equal(r.gateway_state,"approval_required");
    const a=r.approval.approval_id;
    const review=await call("musicops_approval_read",{approval_id:a,full:true});
    assert.equal(review.approval.preview.items[0].file_path,file);
    r=await call("musicops_approval_execute",{approval_id:a,request_id:"m31-approve-"+mode+"-"+suffix,actor:"fixture-owner",reason:"synthetic fixture approval",approved_at:Date.now()/1000});
  }
  assert.equal(r.operation.status,"succeeded",JSON.stringify(r));
  return r.operation.result.results[0];
}
const ref={type:"library_file",file_path:"source.mp3",tag:source.source,expected_sha256:source.sha256};
for(const target of ["target.mp3","target.flac"]){
  const result=await copy(target,ref,target);
  assert.equal(result.resource_source.sha256,source.sha256);
  const after=await read(target,["lyrics_text"],"after");
  assert.equal(after.text,source.text);
  assert.equal(after.sha256,source.sha256);
  assert.ok(after.choices.every(c=>c.sha256===source.sha256));
}
console.log("PASS "+mode+": exact reference MP3→MP3 / MP3→FLAC, selected readback equals source");
const fetch=await call("musicops_lyrics_fetch",{provider:"lrclib",provider_id:"synthetic-test-fixture",request_id:"m31-fetch-"+mode});
const lyrics=fetch.operation.result;
for(const key of ["canonical_lrc","translated_lrc"]){
  assert.ok(lyrics[key].length>500);
  assert.equal(hash(lyrics[key]),lyrics[key+"_sha256"]);
}
const update=await copy("target.mp3",{type:"lyrics_fetch",operation_id:fetch.operation.operation_id,variant:"translated"},"translated");
assert.equal(update.resource_source.sha256,lyrics.translated_lrc_sha256);
const exact=await read("target.mp3",["lyrics_text"],"translated");
assert.equal(exact.text,lyrics.translated_lrc);
assert.equal(exact.sha256,lyrics.translated_lrc_sha256);
const unchanged=await read("source.mp3",["lyrics_text"],"unchanged");
assert.deepEqual(unchanged,source);
console.log("PASS "+mode+": full original+translation fetch, reference write, intact source, all 26 schemas agree");
