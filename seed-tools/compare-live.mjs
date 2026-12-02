// Compare each route room with the real game's read-only telemetry once its graph is ready.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const [file, routeFile='best-route.json'] = process.argv.slice(2);
if (!file) throw Error('Usage: node compare-live.mjs CB-map.tsv [best-route.json]');
const route = JSON.parse(readFileSync(routeFile, 'utf8'));
const rows = readFileSync(file, 'utf8').trim().split(/\r?\n/).map(r=>r.split('\t'));
assert.equal(rows[0][0], 'graph');
assert.equal(rows[0][2], route.seed);
assert.equal(rows.at(-1)[0], 'end');
const nameAt = new Map(rows.filter(r=>r[0]==='room').map(r=>[`${Number(r[3])},${Number(r[5])}`,r[2]]));
const checked = new Set();
const differences = [];
for (const stage of route.stages) for (const step of stage.path) {
  const key = `${step.x},${step.z}`;
  if (checked.has(key)) continue;
  checked.add(key);
  const observed = nameAt.get(key);
  if (observed?.toLowerCase() !== step.room.toLowerCase()) differences.push({x:step.x,z:step.z,predicted:step.room,actual:observed??null});
}
console.log(JSON.stringify({seed:route.seed,realRooms:rows.filter(r=>r[0]==='room').length,checkedRouteRooms:checked.size,differences},null,2));
if (differences.length) process.exitCode = 1;
