// Predict a naturally 008-free route. Native map and events decide whether it can run.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
import { generateMap, placed008, residualOverlaps } from './mapgen.mjs';

const blocked = new Set([
  'room049','room860','room2tunnel','room3storage','room2servers','lockroom2',
  'lockroom3','room2gw','room2gw_b','room3gw','room966','testroom'
]);
// Additional route costs are ranking heuristics in room-crossing units.
// Fixed action times at 914, in the pocket, at remote power, 079 and Gate A
// apply to all candidates; these scores do not predict a wall-clock time.
const roomCost = new Map([
  ['room2testroom2',2],['room2doors',2],['lockroom',3],['room2nuke',2],
  ['room2tesla',7],['room2tesla_lcz',7],['room2tesla_hcz',7],['room3pit',1],['room4pit',1],['room2shaft',1]
]);
const eventCost = new Map([['tunnel2',4],['lockroom173',3],['room2doors173',3],['096spawn',5]]);
const point = room => ({room:room.name,gx:room.gx,gy:room.gy,x:8*room.gx,z:8*room.gy});
const gridKey = (x,y) => x+','+y;
const goals = [
  ['pickup_mask_key1','room2closets'],['pickup_key2','room2testroom2'],
  ['refine_omni_mask','914'],['early_106',null],['remote_off','room2ccont'],
  ['speak_079','room079'],['remote_on','room2ccont'],['gate_a','gateaentrance']
];
export function predict(model) {
  const rooms = model.rooms.filter(r=>r.zone>0);
  if(rooms.some(r=>r.name==='008') || residualOverlaps(model.rooms).length)return null;
  const start=rooms.find(r=>r.name==='start'), tunnel=rooms.find(r=>r.name==='tunnel');
  const holes=rooms.filter(r=>r.zone===1 && r.event==='106sinkhole');
  if(!start || start.angle!==0 || !tunnel || !holes.length)return null;
  const at=new Map(rooms.map(r=>[gridKey(r.gx,r.gy),r]));
  const links=new Map(rooms.map(r=>[r,[]]));
  for(const d of model.doors){
    const a=at.get(gridKey(...d.from)), b=at.get(gridKey(...d.to));
    if(a && b){links.get(a).push(b);links.get(b).push(a);}
  }
  function path(from,target,lcz){
    const queue=[[0,from]], cost=new Map([[from,0]]), previous=new Map([[from,null]]);
    while(queue.length){
      queue.sort((a,b)=>b[0]-a[0] || b[1].gy-a[1].gy || b[1].gx-a[1].gx);
      const [distance,room]=queue.pop();
      if(cost.get(room)!==distance)continue;
      if(target(room)){
        const result=[];
        for(let r=room;r;r=previous.get(r))result.push(r);
        return [result.reverse(),distance];
      }
      for(const next of links.get(room)){
        if(blocked.has(next.name) || (lcz && (next.zone!==1 || next.name==='checkpoint1')))continue;
        if(holes.includes(next) && !target(next))continue;
        const extra=(roomCost.get(next.name)??0)+(eventCost.get(next.event)??0);
        const score=distance+1+extra;
        if(score >= (cost.get(next)??Infinity))continue;
        cost.set(next,score);previous.set(next,room);queue.push([score,next]);
      }
    }
    return null;
  }

  const stages=[];
  let here=start, crossings=0, cost=0, opening=0, openingCost=0, teslaCrossings=0;
  for(const [goal,name] of goals){
    // Stock Perfect RNG case 16 always scans from the first native tunnel.
    if(goal==='remote_off')here=tunnel;
    const selected=path(here,r=>name ? r.name===name : holes.includes(r),stages.length<4);
    if(!selected)return null;
    const [hops,legCost]=selected;
    here=hops.at(-1);
    const stage={goal,...point(here),crossings:hops.length-1,path:hops.map(point)};
    if(goal==='early_106')stage.exit=point(tunnel);
    stages.push(stage);
    cost+=legCost;crossings+=stage.crossings;
    teslaCrossings+=hops.slice(1).filter(r=>r.name.startsWith('room2tesla')).length;
    if(goal==='refine_omni_mask'){opening=crossings;openingCost=cost;}
  }
  return {seed:model.seed,seedNumber:model.seedNumber,profile:'omni',strategy:'early_106',
    require_absent_008:true,source:'map-generator prediction; requires native validation',
    opening,crossings,teslaCrossings,weightedRoute:cost,score:cost+openingCost,spawn:point(start),
    predictedSinkholes:holes.map(point),stages};
}

function main(){
  const [first='0', amount='65536', file='early-106-ranking.json']=process.argv.slice(2);
  const seeds=first==='--seeds' ? JSON.parse(readFileSync(amount,'utf8')).eligible : null;
  const begin=seeds?0:Number(first), count=seeds?seeds.length:Number(amount);
  if(!Number.isInteger(begin)||!Number.isInteger(count)||begin<0||count<1||begin+count>1048576)throw Error('Invalid seed range');
  const top=[];let absent=0,eligible=0;
  for(let n=begin;n<begin+count;n++){
    const prefix=['QC','PC','QB','PB'][(n>>>16)&3];
    const suffix='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'[(n>>>18)*16+((n>>>12)&15)];
    const seed=seeds?seeds[n]:prefix+(n&4095).toString(2).padStart(12,'0')+suffix;
    if(placed008(seed))continue;
    const model=generateMap(seed,18,false,{aggressiveNPCs:false});
    if(model.rooms.some(r=>r.name==='008'))continue;
    absent++;
    const route=predict(model);
    if(!route)continue;
    eligible++;
    top.push(route);top.sort((a,b)=>a.score-b.score||a.crossings-b.crossings||a.opening-b.opening||a.seed.localeCompare(b.seed));
    if(top.length>5)top.pop();
  }
  const report={scope:'predicted; no game launched',begin,count,naturallyMissing008:absent,eligible,
    score:'weighted crossings + weighted opening crossings; room966/testroom/gated special transits excluded',top};
  writeFileSync(file,JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify({count,absent,eligible,top:top.map(({seed,opening,crossings,score,stages})=>({seed,opening,crossings,score,legs:stages.map(s=>s.crossings)}))}));
}
if(process.argv[1] && resolve(process.argv[1])===fileURLToPath(import.meta.url))main();
