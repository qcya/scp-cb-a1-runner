import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { generateMap,placed008 } from './mapgen.mjs';
import { predict } from './scan-early-106.mjs';

for(const seed of ['PC011100000110T','PC110111001110z','QC011001000111H']){
  const stored=JSON.parse(readFileSync(new URL('../runner/seeds/early-106-'+seed+'.json',import.meta.url)));
  const model=generateMap(seed);
  assert.equal(placed008(seed),false);
  assert.deepEqual(predict(model),stored);
  const first=model.rooms.find(r=>r.name==='tunnel');
  assert.deepEqual([stored.stages[3].exit.gx,stored.stages[3].exit.gy],[first.gx,first.gy]);
  const holes=model.rooms.filter(r=>r.event==='106sinkhole');
  for(const s of stored.stages.slice(0,3)){
    assert(s.path.every(p=>!holes.some(r=>r.gx===p.gx&&r.gy===p.gy)));
  }
}
const chosen=generateMap('PC011100000110T');
const opening=predict(chosen).stages.slice(0,3);
assert.deepEqual(opening.map(s=>s.goal),['pickup_mask_key1','pickup_key2','refine_omni_mask']);
assert.deepEqual(opening.map(s=>s.crossings),[6,2,2]);
const firstTest=opening[0].path.findIndex(p=>p.room==='room2testroom2');
assert(firstTest>0 && firstTest<opening[0].path.length-1);
assert.deepEqual(opening[0].path.slice(firstTest-1,firstTest+2).map(p=>[p.x,p.z]),[[56,128],[48,128],[40,128]]);
const closets=chosen.rooms.find(r=>r.name==='room2closets');
const test=chosen.rooms.find(r=>r.name==='room2testroom2');
const machine=chosen.rooms.find(r=>r.name==='914');
assert(['gasmask','key1'].every(item=>closets.items.some(i=>i.tempname===item)));
assert(test.items.some(i=>i.tempname==='key2'));
assert.deepEqual(test.doorMeta.map(d=>d.keycard),[1]);
assert.deepEqual(machine.doorMeta.map(d=>d.keycard),[2]);
assert.equal(placed008('QC000101010111H'),true);
assert.equal(predict(generateMap('QC000101010111H')),null);
for(let i=0;i<256;i++){
  const seed='native'+String(i*7919);
  assert.equal(placed008(seed),generateMap(seed).rooms.some(r=>r.name==='008'));
}
console.log('Three published candidate routes match the generator; fast prefilter cross-checked on 256 more seeds.');
