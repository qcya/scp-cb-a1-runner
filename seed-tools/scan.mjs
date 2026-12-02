// Offline room-graph route benchmark for the original SCP-CB 1.3.11.
// Requires mapgen.mjs from the pinned Syial port. Run: node scan.mjs 8192
import { writeFileSync } from 'node:fs';
import { generateMap, residualOverlaps } from './mapgen.mjs';

const count = Number(process.argv[2] ?? 8192);
if (!Number.isInteger(count) || count < 1 || count > 8192) throw Error('Count must be 1 to 8192.');
const noTransit = new Set(['room049', 'room860', 'room2tunnel', 'room3storage', 'room2servers', 'lockroom2', 'lockroom3', 'room2gw', 'room2gw_b','room3gw','room2tesla','room2tesla_lcz','room2tesla_hcz']);
const nodes = {pickup_mask_key1:'room2closets',pickup_key2:'room2testroom2',refine_key2_mask:'914',release_lcz:'room2sl',pickup_key4:'room049',pickup_key5:'room106',contain_008:'008',remote_off:'room2ccont',speak_079:'room079',remote_on:'room2ccont',gate_a:'gateaentrance'};
const pack = r => ({room:r.name,gx:r.gx,gy:r.gy,x:8*r.gx,z:8*r.gy});
const id = (x,y) => x + ',' + y;

function plan(model) {
  const rooms = model.rooms.filter(r=>r.zone > 0);
  const byId = new Map(rooms.map(r=>[id(r.gx,r.gy), r]));
  const adjacent = new Map(rooms.map(r=>[r,[]]));
  for (const d of model.doors) {
    const p=byId.get(id(...d.from)), q=byId.get(id(...d.to));
    if (p && q) { adjacent.get(p).push(q); adjacent.get(q).push(p); }
  }
  const roomByName = name => rooms.find(r=>r.name===name);
  if (!roomByName('start') || Object.values(nodes).some(n=>n!=='008' && !roomByName(n))) return null;
  function path(start, end, allowed) {
    const queue=[start], parent=new Map([[start,null]]);
    for (let i=0; i<queue.length; i++) {
      const room=queue[i];
      if (room === end) {
        const steps=[];
        for(let r=room; r; r=parent.get(r)) steps.push(r);
        return steps.reverse();
      }
      for(const n of adjacent.get(room)) {
        if(parent.has(n) || !allowed(n) || (noTransit.has(n.name) && n!==end)) continue;
        parent.set(n,room); queue.push(n);
      }
    }
    return null;
  }
  // The main passage to SCP-079 uses a key card. The hand scanner guards a side room.
  // 008, when present, needs a level 4 card and may be handled on either side of the 106 pickup.
  const combos=[];
  {
    const heavyOrders=roomByName('008') ? [['contain_008','pickup_key5'],['pickup_key5','contain_008']] : [['pickup_key5']];
    for(const heavy of heavyOrders) combos.push(['pickup_mask_key1','pickup_key2','refine_key2_mask','release_lcz','pickup_key4',...heavy,'remote_off','speak_079','remote_on','gate_a']);
  }
  let best=null;
  for(const actions of combos) {
    let current=roomByName('start'), level=1, total=0;
    const stages=[];
    for(const goal of actions) {
      if(goal==='pickup_key4') level=2;
      if(goal==='remote_off') level=3;
      const target=roomByName(nodes[goal]);
      const steps=path(current,target,r=> {
        if(level===1) return r.gy>=13 && r.name!=='checkpoint1';
        if(level===2) return r.gy>=7 && r.name!=='checkpoint2';
        return true;
      });
      if(!steps) break;
      const crossings=steps.length-1;
      stages.push({goal,...pack(target),crossings,path:steps.map(pack)});
      total+=crossings;
      current=target;
    }
    if(stages.length===actions.length && (!best || total<best.crossings)) best={seed:model.seed,seedNumber:model.seedNumber,crossings:total,spawn:pack(roomByName('start')),stages};
  }
  return best;
}

const ranked=[], seen=new Set();
for(let n=0;n<count;n++) {
  const tenBits=((n >> 1) & 1023).toString(2).padStart(10,'0');
  const finalDigit=(n & 1) + 2*(n >> 11);
  const seed='QCYA'+tenBits+finalDigit;
  const model=generateMap(seed,18,false,{aggressiveNPCs:false});
  if(seen.has(model.seedNumber)) throw Error('Unexpected seed hash collision');
  seen.add(model.seedNumber);
  const p=plan(model);
  if(p && residualOverlaps(model.rooms).length===0) ranked.push(p);
}
ranked.sort((a,b)=>a.crossings-b.crossings||a.seed.localeCompare(b.seed));
if (!ranked.length) throw Error('No complete candidate under the selected transit restrictions.');
const comparison=ranked.map(p=>({seed:p.seed,seedNumber:p.seedNumber,crossings:p.crossings,has008:p.stages.some(s=>s.goal==='contain_008')}));
const details={settings:{version:'1.3.11',difficulty:'Safe',intro:false,aggressiveNPCs:false},metric:'Room boundaries crossed; excludes within-room travel, cycles, waiting and Gate A surface.',limit:count,seedsWithDistinctHashes:seen.size,matched:ranked.length,blockedTransit:[...noTransit],ranked:comparison};
writeFileSync('ranking.json',JSON.stringify(details,null,2)+'\n');
writeFileSync('best-route.json',JSON.stringify(ranked[0],null,2)+'\n');
console.log(JSON.stringify({tried:count,matched:ranked.length,top:comparison.slice(0,5),route:ranked[0].stages.map(s=>[s.goal,s.room,s.gx,s.gy,s.crossings])},null,2));
