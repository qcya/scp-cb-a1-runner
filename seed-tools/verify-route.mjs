// Validate every grid-to-world conversion and every planned crossing against a regenerated map.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { generateMap, residualOverlaps } from './mapgen.mjs';

const sprint = process.argv.includes('--sprint');
const plan = JSON.parse(readFileSync(sprint ? 'sprint-route.json' : 'best-route.json', 'utf8'));
const ranking = JSON.parse(readFileSync(sprint ? 'sprint-ranking.json' : 'ranking.json', 'utf8'));
const model = generateMap(plan.seed, 18, false, { aggressiveNPCs: false });
const gridKey = (x, y) => `${x},${y}`;
const edgeKey = (a, b) => [a, b].sort().join('|');
const rooms = new Map(model.rooms.filter(r => r.zone > 0).map(r => [gridKey(r.gx, r.gy), r]));
const doors = new Set(model.doors.map(d => edgeKey(gridKey(...d.from), gridKey(...d.to))));
const requiredItems = {
  pickup_mask_key1: ['gasmask','key1'], pickup_key2: ['key2'],
  pickup_hand: ['hand'], pickup_key4: ['key4'], pickup_key5: ['key5']
};
let last = plan.spawn;
let sum = 0;
assert.equal(plan.seedNumber, model.seedNumber);
assert.equal((sprint ? ranking.top : ranking.ranked)[0].seed, plan.seed);
assert.deepEqual(residualOverlaps(model.rooms), []);
for (const stage of plan.stages) {
  assert.deepEqual(stage.path[0], last);
  const destination = stage.path.at(-1);
  assert.deepEqual(destination, {room:stage.room, gx:stage.gx, gy:stage.gy, x:stage.x, z:stage.z});
  assert.equal(stage.crossings, stage.path.length - 1);
  for (const [i, step] of stage.path.entries()) {
    const key = gridKey(step.gx, step.gy);
    assert.equal(rooms.get(key)?.name, step.room);
    assert.equal(step.x, step.gx * 8);
    assert.equal(step.z, step.gy * 8);
    if (i > 0) {
      const prev = stage.path[i - 1];
      assert.ok(doors.has(edgeKey(gridKey(prev.gx, prev.gy), key)), `Missing door at ${key}`);
    }
  }
  const actual = rooms.get(gridKey(stage.gx, stage.gy));
  for (const item of requiredItems[stage.goal] || []) {
    assert.ok(actual.items.some(i => i.tempname === item), `Missing ${item} in ${actual.name}`);
  }
  sum += stage.crossings;
  last = destination;
}
assert.equal(sum, plan.crossings);
console.log(`Verified seed ${plan.seed}, ${plan.stages.length} objectives and ${sum} room boundaries in regenerated map.`);
