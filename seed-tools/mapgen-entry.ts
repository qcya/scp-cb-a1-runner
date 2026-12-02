// Adapts Syial/scpcb-mapgen @ e92a7bd458980ea34203b0c9769b19b1040dad8e
export { generateMap } from './scpcb-mapgen-main/src/generation/index';
export { residualOverlaps } from './scpcb-mapgen-main/src/generation/overlap';

import { BlitzRng } from './scpcb-mapgen-main/src/rng/blitz_rng';
import { carveCorridors } from './scpcb-mapgen-main/src/generation/carving';
import { assignRooms } from './scpcb-mapgen-main/src/generation/rooms';
import { placeRooms } from './scpcb-mapgen-main/src/generation/placement';

// 008 is assigned by name. Later generic filler and same-zone swaps cannot add it.
export function placed008(seed: string): boolean {
  const rng = new BlitzRng(BlitzRng.generateSeedNumber(seed));
  const rooms = assignRooms(rng, carveCorridors(rng, 18));
  return placeRooms(rooms, 18, 18, false).some(room => room.name === '008');
}
