// Run with node scan-sprint.mjs [offset] [count] [output.json] in this directory.
// Geometric estimates only. The real Very Fine draw is checked in the game.
import { writeFileSync } from 'node:fs';
import { generateMap, residualOverlaps } from './mapgen.mjs';
const start = Number(process.argv[2] ?? 0);
const count = Number(process.argv[3] ?? 65536);
if (!Number.isInteger(start) || !Number.isInteger(count) || start<0 || count<1 || start+count>65536) throw Error('Invalid seed range');
const file = process.argv[4] ?? 'sprint-ranking.json';
const exclude = new Set(['room049','room860','room2tunnel','room3storage','room2servers','lockroom2','lockroom3','room2gw','room2gw_b','room3gw','room2tesla','room2tesla_lcz','room2tesla_hcz']);
const common = [['pickup_mask_key1','room2closets'],['pickup_key2','room2testroom2'],['refine_omni_mask','914'],['release_lcz','room2sl']];
const tail = [['remote_off','room2ccont'],['speak_079','room079'],['remote_on','room2ccont'],['gate_a','gateaentrance']];
const pack=r=>({room:r.name,gx:r.gx,gy:r.gy,x:r.gx*8,z:r.gy*8});
const key=(x,y)=>`${x},${y}`;
function route(model) {
  const rooms = model.rooms.filter(r=>r.zone>0);
  const startRoom = rooms.find(r=>r.name==='start');
  if (!startRoom) return null;
  const byGrid = new Map(rooms.map(r=>[key(r.gx,r.gy),r]));
  const graph = new Map(rooms.map(r=>[r,[]]));
  for(const door of model.doors){
    const a=byGrid.get(key(...door.from)), b=byGrid.get(key(...door.to));
    if(a&&b){graph.get(a).push(b);graph.get(b).push(a);}
  }
  const actions=common.concat(rooms.some(r=>r.name==='008')?[['contain_008','008']]:[],tail);
  let here=startRoom,total=0,opening=0;
  const stages=[];
  for(const [goal,label] of actions){
    const parent=new Map([[here,null]]), queue=[here];
    let result;
    for(let i=0;i<queue.length;i++){
      const r=queue[i];
      if(r.name===label){result=r;break;}
      for(const next of graph.get(r)){
        if(parent.has(next) || exclude.has(next.name)) continue;
        if(stages.length<4 && (next.gy<13 || next.name==='checkpoint1')) continue;
        if(goal==='contain_008' && (next.gy<7 || next.name==='checkpoint2')) continue;
        parent.set(next,r);queue.push(next);
      }
    }
    if(!result)return null;
    const path=[];
    for(let node=result;node;node=parent.get(node))path.push(pack(node));
    path.reverse();
    const crossings=path.length-1;
    total+=crossings;
    if(goal==='refine_omni_mask') opening=total;
    stages.push({goal,...pack(result),crossings,path});
    here=result;
  }
  return {seed:model.seed,seedNumber:model.seedNumber,profile:'omni',opening,crossings:total,spawn:pack(startRoom),stages};
}
function score(p){return p.crossings + 3*p.opening;}
const top=[]; let matched=0;
for(let i=start; i<start+count; i++){
  const seed='QC'+(i&4095).toString(2).padStart(12,'0')+String.fromCharCode(65+(i>>>12));
  const model=generateMap(seed,18,false,{aggressiveNPCs:false});
  const p=route(model);
  if(!p||residualOverlaps(model.rooms).length)continue;
  matched++;
  top.push(p);top.sort((a,b)=>score(a)-score(b)||a.opening-b.opening||a.seed.localeCompare(b.seed));
  if(top.length>12)top.pop();
}
writeFileSync(file,JSON.stringify({start,count,matched,metric:'total room crossings + 3 * crossings to first 914',top},null,2));
console.log(JSON.stringify({start,count,matched,best:top[0]&&[top[0].seed,top[0].opening,top[0].crossings]}));
