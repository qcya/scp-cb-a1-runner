// scpcb-mapgen-main/src/rng/blitz_rng.ts
var BlitzRng = class _BlitzRng {
  // Seed depuis un entier, une chaîne (via GenerateSeedNumber), ou le défaut moteur (0x1234).
  constructor(seed = 4660) {
    this.state = 1;
    if (typeof seed === "string") {
      this.seed(_BlitzRng.generateSeedNumber(seed));
    } else {
      this.seed(seed);
    }
  }
  static {
    this.A = 48271;
  }
  static {
    this.M = 2147483647;
  }
  static {
    // 2^31 - 1
    this.Q = 44488;
  }
  static {
    this.R = 3399;
  }
  // Hash de la seed texte, recopié depuis GenerateSeedNumber (Main.bb).
  static generateSeedNumber(seed) {
    let temp = 0;
    let shift = 0;
    for (let i = 0; i < seed.length; i++) {
      temp = temp ^ seed.charCodeAt(i) << shift | 0;
      shift = (shift + 1) % 24;
    }
    return temp;
  }
  // SeedRnd : masque 31 bits ; seul 0 → 1. M (=2147483647) est autorisé
  // (Direct RNG / speedrun mod : SeedRnd Int(RandomSeed), sans hash).
  seed(seed) {
    seed = seed & 2147483647;
    this.state = seed !== 0 ? seed : 1;
  }
  // Avance l'état ; [0,1) float32. SeedRnd(M) → suite collée (« spine »).
  next() {
    this.state = _BlitzRng.A * (this.state % _BlitzRng.Q) - _BlitzRng.R * Math.floor(this.state / _BlitzRng.Q);
    if (this.state < 0) this.state += _BlitzRng.M;
    return Math.fround(
      Math.fround((this.state & 65535) / 65536) + Math.fround(0.5 / 65536)
    );
  }
  // Rand(from, to) : entier, bornes incluses, swap si to < from.
  randInt(from, to = 1) {
    if (to < from) {
      const t = from;
      from = to;
      to = t;
    }
    return Math.trunc(Math.fround(this.next() * (to - from + 1))) + from;
  }
  // Rnd(from, to) : flottant, sémantique float32.
  randFloat(from, to = 0) {
    const f2 = Math.fround(from);
    const t = Math.fround(to);
    return Math.fround(Math.fround(this.next() * Math.fround(t - f2)) + f2);
  }
};

// scpcb-mapgen-main/src/generation/carving.ts
var ZONEAMOUNT = 3;
function getZone(y, mapWidth) {
  const v = Math.fround(Math.fround(Math.fround(mapWidth - y) / mapWidth) * ZONEAMOUNT);
  return Math.min(Math.floor(v), ZONEAMOUNT - 1);
}
var idiv = (a, b) => Math.trunc(a / b);
function carveCorridors(rng, mapSize = 18) {
  const MapWidth = mapSize;
  const MapHeight = mapSize;
  const MapTemp = [];
  for (let i = 0; i <= MapWidth + 1; i++) MapTemp.push(new Array(MapHeight + 2).fill(0));
  let x = Math.floor(MapWidth / 2);
  let y = MapHeight - 2;
  let temp = 0;
  for (let i = y; i <= MapHeight - 1; i++) MapTemp[x][i] = 1;
  do {
    let width = rng.randInt(10, 15);
    if (x > MapWidth * 0.6) {
      width = -width;
    } else if (x > MapWidth * 0.4) {
      x = x - idiv(width, 2);
    }
    if (x + width > MapWidth - 3) {
      width = MapWidth - 3 - x;
    } else if (x + width < 2) {
      width = -x + 2;
    }
    x = Math.min(x, x + width);
    width = Math.abs(width);
    for (let i = x; i <= x + width; i++) MapTemp[Math.min(i, MapWidth)][y] = 1;
    let height = rng.randInt(3, 4);
    if (y - height < 1) height = y - 1;
    const yhallways = rng.randInt(4, 5);
    if (getZone(y - height, MapWidth) !== getZone(y - height + 1, MapWidth)) height = height - 1;
    for (let i = 1; i <= yhallways; i++) {
      let x2 = Math.max(Math.min(rng.randInt(x, x + width - 1), MapWidth - 2), 2);
      while (MapTemp[x2][y - 1] || MapTemp[x2 - 1][y - 1] || MapTemp[x2 + 1][y - 1]) {
        x2 = x2 + 1;
      }
      if (x2 < x + width) {
        let tempheight;
        if (i === 1) {
          tempheight = height;
          if (rng.randInt(2) === 1) x2 = x;
          else x2 = x + width;
        } else {
          tempheight = rng.randInt(1, height);
        }
        for (let y2 = y - tempheight; y2 <= y; y2++) {
          if (getZone(y2, MapWidth) !== getZone(y2 + 1, MapWidth)) {
            MapTemp[x2][y2] = 255;
          } else {
            MapTemp[x2][y2] = 1;
          }
        }
        if (tempheight === height) temp = x2;
      }
    }
    x = temp;
    y = y - height;
  } while (y >= 2);
  return { grid: MapTemp, mapWidth: MapWidth, mapHeight: MapHeight };
}

// scpcb-mapgen-main/src/generation/rooms.ts
var ROOM1 = 1;
var ROOM2 = 2;
var ROOM2C = 3;
var ROOM3 = 4;
var ROOM4 = 5;
var ZONEAMOUNT2 = 3;
function getZone2(y, mapWidth) {
  const v = Math.fround(Math.fround(Math.fround(mapWidth - y) / mapWidth) * ZONEAMOUNT2);
  return Math.min(Math.floor(v), ZONEAMOUNT2 - 1);
}
var clamp1 = (v) => Math.min(v, 1);
var idiv2 = (a, b) => Math.trunc(a / b);
function assignRooms(rng, carve) {
  const M = carve.grid;
  const MapWidth = carve.mapWidth, MapHeight = carve.mapHeight;
  const room1 = [0, 0, 0, 0], room2 = [0, 0, 0, 0];
  const room2c = [0, 0, 0, 0], room3 = [0, 0, 0, 0], room4 = [0, 0, 0, 0];
  for (let y = 1; y <= MapHeight - 1; y++) {
    const zone = getZone2(y, MapWidth);
    for (let x = 1; x <= MapWidth - 1; x++) {
      if (M[x][y] > 0) {
        let t = clamp1(M[x + 1][y]) + clamp1(M[x - 1][y]);
        t = t + clamp1(M[x][y + 1]) + clamp1(M[x][y - 1]);
        if (M[x][y] < 255) M[x][y] = t;
        switch (M[x][y]) {
          case 1:
            room1[zone]++;
            break;
          case 2:
            if (clamp1(M[x + 1][y]) + clamp1(M[x - 1][y]) === 2) room2[zone]++;
            else if (clamp1(M[x][y + 1]) + clamp1(M[x][y - 1]) === 2) room2[zone]++;
            else room2c[zone]++;
            break;
          case 3:
            room3[zone]++;
            break;
          case 4:
            room4[zone]++;
            break;
        }
      }
    }
  }
  for (let i = 0; i <= 2; i++) {
    let need = -room1[i] + 5;
    if (need > 0) {
      const mhza = idiv2(MapHeight, ZONEAMOUNT2);
      const yStart = mhza * (2 - i) + 1;
      const yEnd = mhza * (2 - i + 1) - 2;
      let done = false;
      for (let y = yStart; y <= yEnd && !done; y++) {
        for (let x = 2; x <= MapWidth - 2; x++) {
          if (M[x][y] === 0) {
            if (clamp1(M[x + 1][y]) + clamp1(M[x - 1][y]) + clamp1(M[x][y + 1]) + clamp1(M[x][y - 1]) === 1) {
              let x2 = 0, y2 = 0;
              if (M[x + 1][y]) {
                x2 = x + 1;
                y2 = y;
              } else if (M[x - 1][y]) {
                x2 = x - 1;
                y2 = y;
              } else if (M[x][y + 1]) {
                x2 = x;
                y2 = y + 1;
              } else if (M[x][y - 1]) {
                x2 = x;
                y2 = y - 1;
              }
              let placed = false;
              if (M[x2][y2] > 1 && M[x2][y2] < 4) {
                switch (M[x2][y2]) {
                  case 2:
                    if (clamp1(M[x2 + 1][y2]) + clamp1(M[x2 - 1][y2]) === 2) {
                      room2[i]--;
                      room3[i]++;
                      placed = true;
                    } else if (clamp1(M[x2][y2 + 1]) + clamp1(M[x2][y2 - 1]) === 2) {
                      room2[i]--;
                      room3[i]++;
                      placed = true;
                    }
                    break;
                  case 3:
                    room3[i]--;
                    room4[i]++;
                    placed = true;
                    break;
                }
                if (placed) {
                  M[x2][y2]++;
                  M[x][y] = 1;
                  room1[i]++;
                  need--;
                }
              }
            }
          }
          if (need === 0) {
            done = true;
            break;
          }
        }
      }
    }
  }
  for (let i = 0; i <= 2; i++) {
    let zoneStart, temp2;
    switch (i) {
      case 2:
        zoneStart = 2;
        temp2 = idiv2(MapHeight, 3);
        break;
      case 1:
        zoneStart = idiv2(MapHeight, 3) + 1;
        temp2 = MapHeight * (2 / 3) - 1;
        break;
      default:
        zoneStart = MapHeight * (2 / 3) + 1;
        temp2 = MapHeight - 2;
        break;
    }
    if (room4[i] < 1) {
      let temp = 0, done = false;
      for (let y = zoneStart; y <= temp2 && !done; y++) {
        for (let x = 2; x <= MapWidth - 2; x++) {
          if (M[x][y] === 3) {
            if ((M[x + 1][y] | M[x + 1][y + 1] | M[x + 1][y - 1] | M[x + 2][y]) === 0) {
              M[x + 1][y] = 1;
              temp = 1;
            } else if ((M[x - 1][y] | M[x - 1][y + 1] | M[x - 1][y - 1] | M[x - 2][y]) === 0) {
              M[x - 1][y] = 1;
              temp = 1;
            } else if ((M[x][y + 1] | M[x + 1][y + 1] | M[x - 1][y + 1] | M[x][y + 2]) === 0) {
              M[x][y + 1] = 1;
              temp = 1;
            } else if ((M[x][y - 1] | M[x + 1][y - 1] | M[x - 1][y - 1] | M[x][y - 2]) === 0) {
              M[x][y - 1] = 1;
              temp = 1;
            }
            if (temp === 1) {
              M[x][y] = 4;
              room4[i]++;
              room3[i]--;
              room1[i]++;
            }
          }
          if (temp === 1) {
            done = true;
            break;
          }
        }
      }
    }
    if (room2c[i] < 1) {
      let temp = 0, done = false;
      const zStart = zoneStart + 1;
      const zEnd = temp2 - 1;
      for (let y = zStart; y <= zEnd && !done; y++) {
        for (let x = 3; x <= MapWidth - 3; x++) {
          if (M[x][y] === 1) {
            if (M[x - 1][y] > 0) {
              if (M[x][y - 1] + M[x][y + 1] + M[x + 2][y] === 0) {
                if (M[x + 1][y - 2] + M[x + 2][y - 1] + M[x + 1][y - 1] === 0) {
                  M[x][y] = 2;
                  M[x + 1][y] = 2;
                  M[x + 1][y - 1] = 1;
                  temp = 1;
                } else if (M[x + 1][y + 2] + M[x + 2][y + 1] + M[x + 1][y + 1] === 0) {
                  M[x][y] = 2;
                  M[x + 1][y] = 2;
                  M[x + 1][y + 1] = 1;
                  temp = 1;
                }
              }
            } else if (M[x + 1][y] > 0) {
              if (M[x][y - 1] + M[x][y + 1] + M[x - 2][y] === 0) {
                if (M[x - 1][y - 2] + M[x - 2][y - 1] + M[x - 1][y - 1] === 0) {
                  M[x][y] = 2;
                  M[x - 1][y] = 2;
                  M[x - 1][y - 1] = 1;
                  temp = 1;
                } else if (M[x - 1][y + 2] + M[x - 2][y + 1] + M[x - 1][y + 1] === 0) {
                  M[x][y] = 2;
                  M[x - 1][y] = 2;
                  M[x - 1][y + 1] = 1;
                  temp = 1;
                }
              }
            } else if (M[x][y - 1] > 0) {
              if (M[x - 1][y] + M[x + 1][y] + M[x][y + 2] === 0) {
                if (M[x - 2][y + 1] + M[x - 1][y + 2] + M[x - 1][y + 1] === 0) {
                  M[x][y] = 2;
                  M[x][y + 1] = 2;
                  M[x - 1][y + 1] = 1;
                  temp = 1;
                } else if (M[x + 2][y + 1] + M[x + 1][y + 2] + M[x + 1][y + 1] === 0) {
                  M[x][y] = 2;
                  M[x][y + 1] = 2;
                  M[x + 1][y + 1] = 1;
                  temp = 1;
                }
              }
            } else if (M[x][y + 1] > 0) {
              if (M[x - 1][y] + M[x + 1][y] + M[x][y - 2] === 0) {
                if (M[x - 2][y - 1] + M[x - 1][y - 2] + M[x - 1][y - 1] === 0) {
                  M[x][y] = 2;
                  M[x][y - 1] = 2;
                  M[x - 1][y - 1] = 1;
                  temp = 1;
                } else if (M[x + 2][y - 1] + M[x + 1][y - 2] + M[x + 1][y - 1] === 0) {
                  M[x][y] = 2;
                  M[x][y - 1] = 2;
                  M[x + 1][y - 1] = 1;
                  temp = 1;
                }
              }
            }
            if (temp === 1) {
              room2c[i]++;
              room2[i]++;
            }
          }
          if (temp === 1) {
            done = true;
            break;
          }
        }
      }
    }
  }
  let maxRooms = idiv2(55 * MapWidth, 20);
  maxRooms = Math.max(maxRooms, room1[0] + room1[1] + room1[2] + 1);
  maxRooms = Math.max(maxRooms, room2[0] + room2[1] + room2[2] + 1);
  maxRooms = Math.max(maxRooms, room2c[0] + room2c[1] + room2c[2] + 1);
  maxRooms = Math.max(maxRooms, room3[0] + room3[1] + room3[2] + 1);
  maxRooms = Math.max(maxRooms, room4[0] + room4[1] + room4[2] + 1);
  const mapRoom = [];
  for (let t = 0; t <= ROOM4 + 1; t++) mapRoom.push(new Array(maxRooms + 1).fill(""));
  const setRoom = (name, type, pos, minPos2, maxPos2) => {
    if (maxPos2 < minPos2) return;
    let looped = false;
    while (mapRoom[type][pos] !== "") {
      pos++;
      if (pos > maxPos2) {
        if (!looped) {
          pos = minPos2 + 1;
          looped = true;
        } else return;
      }
    }
    mapRoom[type][pos] = name;
  };
  const floor = Math.floor;
  let minPos = 1, maxPos = room1[0] - 1;
  mapRoom[ROOM1][0] = "start";
  setRoom("roompj", ROOM1, floor(0.1 * room1[0]), minPos, maxPos);
  setRoom("914", ROOM1, floor(0.3 * room1[0]), minPos, maxPos);
  setRoom("room1archive", ROOM1, floor(0.5 * room1[0]), minPos, maxPos);
  setRoom("room205", ROOM1, floor(0.6 * room1[0]), minPos, maxPos);
  mapRoom[ROOM2C][0] = "lockroom";
  minPos = 1;
  maxPos = room2[0] - 1;
  mapRoom[ROOM2][0] = "room2closets";
  setRoom("room2testroom2", ROOM2, floor(0.1 * room2[0]), minPos, maxPos);
  setRoom("room2scps", ROOM2, floor(0.2 * room2[0]), minPos, maxPos);
  setRoom("room2storage", ROOM2, floor(0.3 * room2[0]), minPos, maxPos);
  setRoom("room2gw_b", ROOM2, floor(0.4 * room2[0]), minPos, maxPos);
  setRoom("room2sl", ROOM2, floor(0.5 * room2[0]), minPos, maxPos);
  setRoom("room012", ROOM2, floor(0.55 * room2[0]), minPos, maxPos);
  setRoom("room2scps2", ROOM2, floor(0.6 * room2[0]), minPos, maxPos);
  setRoom("room1123", ROOM2, floor(0.7 * room2[0]), minPos, maxPos);
  setRoom("room2elevator", ROOM2, floor(0.85 * room2[0]), minPos, maxPos);
  mapRoom[ROOM3][floor(Math.fround(rng.randFloat(0.2, 0.8) * room3[0]))] = "room3storage";
  mapRoom[ROOM2C][floor(0.5 * room2c[0])] = "room1162";
  mapRoom[ROOM4][floor(0.3 * room4[0])] = "room4info";
  minPos = room1[0];
  maxPos = room1[0] + room1[1] - 1;
  setRoom("room079", ROOM1, room1[0] + floor(0.15 * room1[1]), minPos, maxPos);
  setRoom("room106", ROOM1, room1[0] + floor(0.3 * room1[1]), minPos, maxPos);
  setRoom("008", ROOM1, room1[0] + floor(0.4 * room1[1]), minPos, maxPos);
  setRoom("room035", ROOM1, room1[0] + floor(0.5 * room1[1]), minPos, maxPos);
  setRoom("coffin", ROOM1, room1[0] + floor(0.7 * room1[1]), minPos, maxPos);
  minPos = room2[0];
  maxPos = room2[0] + room2[1] - 1;
  mapRoom[ROOM2][room2[0] + floor(0.1 * room2[1])] = "room2nuke";
  setRoom("room2tunnel", ROOM2, room2[0] + floor(0.25 * room2[1]), minPos, maxPos);
  setRoom("room049", ROOM2, room2[0] + floor(0.4 * room2[1]), minPos, maxPos);
  setRoom("room2shaft", ROOM2, room2[0] + floor(0.6 * room2[1]), minPos, maxPos);
  setRoom("testroom", ROOM2, room2[0] + floor(0.7 * room2[1]), minPos, maxPos);
  setRoom("room2servers", ROOM2, room2[0] + floor(0.9 * room2[1]), minPos, maxPos);
  mapRoom[ROOM3][room3[0] + floor(0.3 * room3[1])] = "room513";
  mapRoom[ROOM3][room3[0] + floor(0.6 * room3[1])] = "room966";
  mapRoom[ROOM2C][room2c[0] + floor(0.5 * room2c[1])] = "room2cpit";
  mapRoom[ROOM1][room1[0] + room1[1] + room1[2] - 2] = "exit1";
  mapRoom[ROOM1][room1[0] + room1[1] + room1[2] - 1] = "gateaentrance";
  mapRoom[ROOM1][room1[0] + room1[1]] = "room1lifts";
  minPos = room2[0] + room2[1];
  maxPos = room2[0] + room2[1] + room2[2] - 1;
  mapRoom[ROOM2][minPos + floor(0.1 * room2[2])] = "room2poffices";
  setRoom("room2cafeteria", ROOM2, minPos + floor(0.2 * room2[2]), minPos, maxPos);
  setRoom("room2sroom", ROOM2, minPos + floor(0.3 * room2[2]), minPos, maxPos);
  setRoom("room2servers2", ROOM2, minPos + floor(0.4 * room2[2]), minPos, maxPos);
  setRoom("room2offices", ROOM2, minPos + floor(0.45 * room2[2]), minPos, maxPos);
  setRoom("room2offices4", ROOM2, minPos + floor(0.5 * room2[2]), minPos, maxPos);
  setRoom("room860", ROOM2, minPos + floor(0.6 * room2[2]), minPos, maxPos);
  setRoom("medibay", ROOM2, minPos + floor(0.7 * room2[2]), minPos, maxPos);
  setRoom("room2poffices2", ROOM2, minPos + floor(0.8 * room2[2]), minPos, maxPos);
  setRoom("room2offices2", ROOM2, minPos + floor(0.9 * room2[2]), minPos, maxPos);
  mapRoom[ROOM2C][room2c[0] + room2c[1]] = "room2ccont";
  mapRoom[ROOM2C][room2c[0] + room2c[1] + 1] = "lockroom2";
  mapRoom[ROOM3][room3[0] + room3[1] + floor(0.3 * room3[2])] = "room3servers";
  mapRoom[ROOM3][room3[0] + room3[1] + floor(0.7 * room3[2])] = "room3servers2";
  mapRoom[ROOM3][room3[0] + room3[1] + floor(0.5 * room3[2])] = "room3offices";
  return { grid: M, room1, room2, room2c, room3, room4, mapRoom, maxRooms };
}

// scpcb-mapgen-main/src/generation/room_doors.json
var room_doors_default = {
  "914": [
    {
      keycard: 2
    }
  ],
  "008": [
    {
      keycard: 4
    }
  ],
  checkpoint1: [
    {
      keycard: 3
    },
    {
      code: "GEAR"
    }
  ],
  checkpoint2: [
    {
      keycard: 5
    },
    {
      code: "GEAR"
    }
  ],
  coffin: [
    {
      keycard: 2
    }
  ],
  endroom: [
    {
      keycard: 6
    }
  ],
  exit1: [
    {
      keycard: 5
    },
    {
      code: "ABCD"
    },
    {
      keycard: 3
    }
  ],
  gatea: [
    {
      keycard: 2
    }
  ],
  gateaentrance: [
    {
      keycard: 5
    }
  ],
  medibay: [
    {
      keycard: 3
    }
  ],
  room012: [
    {
      keycard: 3
    }
  ],
  room035: [
    {
      keycard: 5
    },
    {
      code: "5731"
    }
  ],
  room049: [
    {
      keycard: -2
    }
  ],
  room079: [
    {
      keycard: 4
    },
    {
      keycard: 3
    },
    {
      keycard: -1
    }
  ],
  room106: [
    {
      keycard: 4
    }
  ],
  room1123: [
    {
      keycard: 3
    }
  ],
  room1162: [
    {
      keycard: 2
    }
  ],
  room1archive: [
    {
      keycard: 6
    }
  ],
  room205: [
    {
      keycard: 3
    }
  ],
  room2ccont: [
    {
      keycard: 2
    }
  ],
  room2cpit: [
    {
      keycard: 3
    }
  ],
  room2nuke: [
    {
      keycard: 5
    }
  ],
  room2poffices: [
    {
      code: "AccessCode"
    },
    {
      code: "ABCD"
    },
    {
      code: "7816"
    }
  ],
  room2poffices2: [
    {
      keycard: 3
    },
    {
      code: "1234"
    }
  ],
  room2scps: [
    {
      keycard: 3
    }
  ],
  room2scps2: [
    {
      keycard: 3
    },
    {
      keycard: 4
    }
  ],
  room2servers: [
    {
      code: "GEAR"
    }
  ],
  room2servers2: [
    {
      keycard: 3
    }
  ],
  room2shaft: [
    {
      keycard: 2
    }
  ],
  room2sl: [
    {
      keycard: 3
    }
  ],
  room2sroom: [
    {
      keycard: 4
    }
  ],
  room2test1074: [
    {
      keycard: 3
    }
  ],
  room2testroom2: [
    {
      keycard: 1
    }
  ],
  room2tunnel: [
    {
      code: "TunnelsCode"
    }
  ],
  room3gw: [
    {
      keycard: 3
    }
  ],
  room3offices: [
    {
      keycard: 3
    }
  ],
  room513: [
    {
      keycard: 2
    }
  ],
  room860: [
    {
      code: "ABCD"
    },
    {
      keycard: 1
    }
  ],
  room966: [
    {
      keycard: 3
    }
  ],
  roompj: [
    {
      keycard: 2
    }
  ],
  testroom: [
    {
      keycard: -1
    }
  ]
};

// scpcb-mapgen-main/src/generation/placement.ts
var idiv3 = (a, b) => Math.trunc(a / b);
var clamp12 = (v) => Math.min(v, 1);
var DOORS = room_doors_default;
function doorsForRoom(name) {
  const d = DOORS[name];
  return d?.length ? d : void 0;
}
function placeRooms(rooms, mapWidth, mapHeight, introEnabled = true, onPlace) {
  const M = rooms.grid;
  const MapRoom = rooms.mapRoom;
  const MaxRooms = rooms.maxRooms;
  const SPACING2 = 8;
  const id = [0, 0, 0, 0, 0, 0];
  const placed = [];
  const emit = () => onPlace?.(placed);
  const nameFor = (type) => {
    if (id[type] < MaxRooms && MapRoom[type][id[type]]) return MapRoom[type][id[type]];
    return "";
  };
  for (let y = mapHeight - 1; y >= 1; y--) {
    let zone;
    if (y < idiv3(mapHeight, 3) + 1) zone = 3;
    else if (y < mapHeight * (2 / 3)) zone = 2;
    else zone = 1;
    for (let x = 1; x <= mapWidth - 2; x++) {
      if (M[x][y] === 255) {
        const name = y > idiv3(mapHeight, 2) ? "checkpoint1" : "checkpoint2";
        placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM2, zone, name, angle: 0 });
        emit();
      } else if (M[x][y] > 0) {
        const temp = clamp12(M[x + 1][y]) + clamp12(M[x - 1][y]) + clamp12(M[x][y + 1]) + clamp12(M[x][y - 1]);
        switch (temp) {
          case 1: {
            const name = nameFor(ROOM1);
            let angle = 0;
            if (M[x][y + 1]) angle = 180;
            else if (M[x - 1][y]) angle = 270;
            else if (M[x + 1][y]) angle = 90;
            placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM1, zone, name, angle });
            id[ROOM1]++;
            emit();
            break;
          }
          case 2: {
            if (M[x - 1][y] > 0 && M[x + 1][y] > 0) {
              const name = nameFor(ROOM2);
              placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM2, zone, name, angle: null });
              id[ROOM2]++;
              emit();
            } else if (M[x][y - 1] > 0 && M[x][y + 1] > 0) {
              const name = nameFor(ROOM2);
              placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM2, zone, name, angle: null });
              id[ROOM2]++;
              emit();
            } else {
              const name = nameFor(ROOM2C);
              let angle = 0;
              if (M[x - 1][y] > 0 && M[x][y + 1] > 0) angle = 180;
              else if (M[x + 1][y] > 0 && M[x][y + 1] > 0) angle = 90;
              else if (M[x - 1][y] > 0 && M[x][y - 1] > 0) angle = 270;
              placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM2C, zone, name, angle });
              id[ROOM2C]++;
              emit();
            }
            break;
          }
          case 3: {
            const name = nameFor(ROOM3);
            let angle = 0;
            if (!M[x][y - 1]) angle = 180;
            else if (!M[x - 1][y]) angle = 90;
            else if (!M[x + 1][y]) angle = 270;
            placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM3, zone, name, angle });
            id[ROOM3]++;
            emit();
            break;
          }
          case 4: {
            const name = nameFor(ROOM4);
            placed.push({ gx: x, gy: y, x: x * SPACING2, z: y * SPACING2, shape: ROOM4, zone, name, angle: 0 });
            id[ROOM4]++;
            emit();
            break;
          }
        }
      }
    }
  }
  placed.push({ gx: mapWidth - 1, gy: 1, x: (mapWidth - 1) * SPACING2, z: SPACING2, shape: ROOM1, zone: 0, name: "gatea", angle: 0 });
  id[ROOM1]++;
  emit();
  placed.push({ gx: mapWidth - 1, gy: mapHeight - 1, x: (mapWidth - 1) * SPACING2, z: (mapHeight - 1) * SPACING2, shape: ROOM1, zone: 0, name: "pocketdimension", angle: 0 });
  id[ROOM1]++;
  emit();
  if (introEnabled) {
    placed.push({ gx: 1, gy: mapHeight - 1, x: 8, z: (mapHeight - 1) * 8, shape: ROOM1, zone: 0, name: "173", angle: 0 });
    id[ROOM1]++;
    emit();
  }
  placed.push({ gx: 1, gy: 0, x: 8, z: 0, shape: ROOM1, zone: 0, name: "dimension1499", angle: 0 });
  id[ROOM1]++;
  emit();
  return placed;
}

// scpcb-mapgen-main/src/generation/doors.ts
function doorBig(y) {
  if (y < 6) return 0;
  if (y < 12) return 2;
  return 0;
}
function wrapAngle(angle) {
  let a = angle;
  while (a < 0) a += 360;
  while (a >= 360) a -= 360;
  return a;
}
function createDoors(grid, rooms, mapWidth, mapHeight, rng) {
  const spacing = 8;
  const doors = [];
  for (let y = mapHeight; y >= 0; y--) {
    for (let x = mapWidth; x >= 0; x--) {
      if (!(grid[x]?.[y] > 0)) continue;
      let r;
      for (const cand of rooms) {
        if (cand.gx === x && cand.gy === y) {
          r = cand;
          break;
        }
      }
      if (!r) continue;
      const angle = wrapAngle(r.angle ?? 0);
      const big = doorBig(y);
      const pushDoor = (east) => {
        let should = false;
        if (east) {
          switch (r.shape) {
            case ROOM1:
              should = angle === 90;
              break;
            case ROOM2:
              should = angle === 90 || angle === 270;
              break;
            case ROOM2C:
              should = angle === 0 || angle === 90;
              break;
            case ROOM3:
              should = angle === 0 || angle === 180 || angle === 90;
              break;
            default:
              should = true;
          }
          if (!(should && x + 1 < mapWidth + 1 && grid[x + 1][y] > 0)) return;
        } else {
          switch (r.shape) {
            case ROOM1:
              should = angle === 180;
              break;
            case ROOM2:
              should = angle === 0 || angle === 180;
              break;
            case ROOM2C:
              should = angle === 180 || angle === 90;
              break;
            case ROOM3:
              should = angle === 180 || angle === 90 || angle === 270;
              break;
            default:
              should = true;
          }
          if (!(should && y + 1 < mapHeight + 1 && grid[x][y + 1] > 0)) return;
        }
        const open = Math.max(rng.randInt(-3, 1), 0);
        rng.randInt(8);
        void big;
        doors.push({
          x: east ? x * spacing + spacing / 2 : x * spacing,
          z: east ? y * spacing : y * spacing + spacing / 2,
          angle: east ? 90 : 0,
          from: [x, y],
          to: east ? [x + 1, y] : [x, y + 1],
          open
        });
      };
      pushDoor(true);
      pushDoor(false);
    }
  }
  return doors;
}

// scpcb-mapgen-main/src/generation/room_extents.json
var room_extents_default = { roomScale: 390625e-8, templates: { "173": { ext: [-8705, -768, -3808, 1792, 1016, 1536], shape: "1", commonness: 0, disableOverlap: false }, "914": { ext: [-1024.0001220703125, -0.5627050399780273, -1024, 1024.0001220703125, 816, 1024.0001220703125], shape: "1", commonness: 0, disableOverlap: false }, lockroom: { ext: [-864, 0, -1024, 1024, 640, 864], shape: "2C", commonness: 30, disableOverlap: false }, start: { ext: [-672, -28, -1024, 5504, 1400, 2848], shape: "1", commonness: 0, disableOverlap: false }, room1123: { ext: [-928, -6103515625e-14, -1024, 1024, 980.85107421875, 1024], shape: "2", commonness: 0, disableOverlap: false }, room1archive: { ext: [-768, -16, -1024, 288, 600.2386474609375, 752.0000610351562], shape: "1", commonness: 80, disableOverlap: false }, room2storage: { ext: [-1328.0001220703125, -1, -1024, 1328.0001220703125, 708, 1024], shape: "2", commonness: 0, disableOverlap: false }, room3storage: { ext: [-1024, -6528, -1936, 6144, 850.455, 6704], shape: "3", commonness: 0, disableOverlap: true }, room2tesla_lcz: { ext: [-304.0001220703125, -64, -1024, 304.0000915527344, 714.83056640625, 1024], shape: "2", commonness: 100, disableOverlap: false }, endroom: { ext: [-720, -1, -1024, 784, 708, 1240], shape: "1", commonness: 100, disableOverlap: false }, room012: { ext: [-1024, -800, -1024, 816.0000610351562, 708, 1024], shape: "2", commonness: 0, disableOverlap: false }, room205: { ext: [-1792, -160, -1024, 800, 1184, 864], shape: "1", commonness: 0, disableOverlap: false }, room2: { ext: [-304, -1, -1024, 304.0000915527344, 726.83056640625, 1024], shape: "2", commonness: 45, disableOverlap: false }, room2_2: { ext: [-800, -1, -1024, 304.0000915527344, 726.83056640625, 1024], shape: "2", commonness: 40, disableOverlap: false }, room2_3: { ext: [-416.0000305175781, -20, -1024, 416, 596.2386474609375, 1024], shape: "2", commonness: 35, disableOverlap: false }, room2_4: { ext: [-304, -1, -1024, 772, 706.8681640625, 1024], shape: "2", commonness: 30, disableOverlap: false }, room2_5: { ext: [-304, -1, -1024, 320, 386.8681335449219, 1024], shape: "2", commonness: 35, disableOverlap: false }, room2C: { ext: [-320, 0, -1024, 1024, 726.83056640625, 320], shape: "2C", commonness: 40, disableOverlap: false }, room2c2: { ext: [-320, 0, -1024, 1024, 800.8681030273438, 1023.9999389648438], shape: "2C", commonness: 30, disableOverlap: false }, room2closets: { ext: [-1972, -416, -1024, 816, 708, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2elevator: { ext: [-304.00006103515625, -32, -1024, 1056.000244140625, 854.83056640625, 1024.000244140625], shape: "2", commonness: 20, disableOverlap: false }, room2doors: { ext: [-1024, 0, -1024, 256, 640, 1024], shape: "2", commonness: 30, disableOverlap: false }, room2scps: { ext: [-816.0001220703125, -1, -1024, 816.0001831054688, 714, 1024], shape: "2", commonness: 0, disableOverlap: false }, room860: { ext: [-304, -32, -1024, 1280, 726.83056640625, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2testroom2: { ext: [-1024.000244140625, -48, -1024, 352, 640, 1024], shape: "2", commonness: 0, disableOverlap: false }, room3: { ext: [-1024, 0, -1024, 1024, 854.83056640625, 1023.9999389648438], shape: "3", commonness: 100, disableOverlap: false }, room3_2: { ext: [-1024, 0, -1024, 1024, 854.83056640625, 448.0000915527344], shape: "3", commonness: 100, disableOverlap: false }, room4: { ext: [-1024, 0, -1024, 1024, 850.4554443359375, 1024], shape: "4", commonness: 100, disableOverlap: false }, room4_2: { ext: [-1024, -3814697265625e-18, -1024, 1024, 784.85107421875, 1024], shape: "4", commonness: 80, disableOverlap: false }, roompj: { ext: [-1024, -0.5627050399780273, -1024, 1024, 960, 1280], shape: "1", commonness: 0, disableOverlap: false }, room2gw: { ext: [-544, -18, -1035.999755859375, 544, 575, 1024], shape: "2", commonness: 10, disableOverlap: false }, room2gw_b: { ext: [-482.0000305175781, -18, -1034, 485, 575, 1024], shape: "2", commonness: 0, disableOverlap: false }, room1162: { ext: [-320, -32, -1027.8018798828125, 1024, 752.85107421875, 320.00006103515625], shape: "2c", commonness: 0, disableOverlap: false }, room2scps2: { ext: [-304, -9.599998474121094, -1024, 1264, 706.8681030273438, 1026.300048828125], shape: "2", commonness: 0, disableOverlap: false }, room2sl: { ext: [-304, -64, -1024.0001220703125, 1792, 960, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, lockroom3: { ext: [-832, 0, -1030, 1024, 384, 864], shape: "2c", commonness: 15, disableOverlap: false }, room4info: { ext: [-1024, -20, -1024, 1024, 596.2386474609375, 1024.0001220703125], shape: "4", commonness: 0, disableOverlap: false }, room3_3: { ext: [-1024, -24, -1024.0682373046875, 1024.818115234375, 596.2386474609375, 416.0000305175781], shape: "3", commonness: 20, disableOverlap: false }, checkpoint1: { ext: [-1104, 0, -1024.0001220703125, 1102, 708, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, "008": { ext: [-608, -32, -1024, 784, 1152, 832], shape: "1", commonness: 0, disableOverlap: false }, room035: { ext: [-736, -32, -1024, 1248, 498.45538330078125, 912], shape: "1", commonness: 0, disableOverlap: false }, room049: { ext: [-3070, -3584, -2097.312, 3512, 512, 2128], shape: "2", commonness: 0, disableOverlap: true }, room106: { ext: [-1304, -1296, -1024, 2256, 1687.9998779296875, 3120], shape: "1", commonness: 0, disableOverlap: false }, room513: { ext: [-1024, -1.0000321865081787, -1024, 1024, 470.8305358886719, 1024], shape: "3", commonness: 0, disableOverlap: false }, coffin: { ext: [-960, -1537, -1024, 464, 704, 2560], shape: "1", commonness: 0, disableOverlap: false }, room966: { ext: [-1664, -3552, -1024, 1024, 512, 928], shape: "3", commonness: 0, disableOverlap: true }, endroom2: { ext: [-480.0000305175781, -0.5627050399780273, -1024, 464, 1056, 376], shape: "1", commonness: 100, disableOverlap: false }, testroom: { ext: [-1024, -1281, -1024, 1024, 800, 1024], shape: "2", commonness: 0, disableOverlap: false }, tunnel: { ext: [-288, -0.9999923706054688, -1024, 288, 449, 1024], shape: "2", commonness: 100, disableOverlap: false }, tunnel2: { ext: [-336, -0.94927978515625, -1024, 528, 696, 1024], shape: "2", commonness: 70, disableOverlap: false }, room2Ctunnel: { ext: [-384, -762939453125e-17, -1024, 1024, 448.0000305175781, 402.4637756347656], shape: "2C", commonness: 40, disableOverlap: false }, room2nuke: { ext: [-1024, -32, -1024, 1808, 2016, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room2pipes: { ext: [-312.09503173828125, -449, -1026, 256, 1024, 1024], shape: "2", commonness: 50, disableOverlap: false }, room2pit: { ext: [-1024.0001220703125, -448, -1024.0001220703125, 768.0000610351562, 448, 1024.0001220703125], shape: "2", commonness: 75, disableOverlap: false }, room3pit: { ext: [-1024, -960.9999389648438, -1024, 1024, 385, 352], shape: "3", commonness: 100, disableOverlap: false }, room4pit: { ext: [-1024, -960.9999389648438, -1024, 1024, 385, 1024.0001220703125], shape: "4", commonness: 100, disableOverlap: false }, room2servers: { ext: [-1664, -0.0218505859375, -1024, 224.0001220703125, 385.00006103515625, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2shaft: { ext: [-256, -1504, -1024, 2016, 1775, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2tunnel: { ext: [-880, -32, -1024, 880, 512, 1024], shape: "2", commonness: 0, disableOverlap: false }, room3tunnel: { ext: [-1024, -762939453125e-17, -1024, 1024, 758.83056640625, 416.0000305175781], shape: "3", commonness: 100, disableOverlap: false }, room4tunnels: { ext: [-1024, -64, -1024, 1024, 738.8681030273438, 1024], shape: "4", commonness: 100, disableOverlap: false }, room2tesla_hcz: { ext: [-304, -64, -1024, 304.0000305175781, 708, 1024], shape: "2", commonness: 100, disableOverlap: false }, room3z2: { ext: [-1024, -32, -1024.000244140625, 1024.000244140625, 416.0000305175781, 255.99984741210938], shape: "3", commonness: 100, disableOverlap: false }, room2cpit: { ext: [-568.0001220703125, -960.9999389648438, -1024, 1024, 874.8626708984375, 960], shape: "2c", commonness: 0, disableOverlap: false }, room2pipes2: { ext: [-256, -448, -1026, 671.5, 788, 1024], shape: "2", commonness: 70, disableOverlap: false }, checkpoint2: { ext: [-1102, 0, -1024.000244140625, 1104, 708, 1026], shape: "2", commonness: 0, disableOverlap: false }, room079: { ext: [-416.0000305175781, -705, -1055.9998779296875, 2240, 708, 2048], shape: "1", commonness: 0, disableOverlap: false }, lockroom2: { ext: [-864, -1, -1024, 1024, 434.8305358886719, 864], shape: "2C", commonness: 0, disableOverlap: false }, exit1: { ext: [-8702, -32, -8097, 8450, 14752, 7104], shape: "1", commonness: 0, disableOverlap: true }, gateaentrance: { ext: [-720, -32, -1136, 1360, 1328, 1240], shape: "1", commonness: 0, disableOverlap: false }, gatea: { ext: [-6752, -1792, -1152, 6208, 2720, 7642], shape: "1", commonness: 0, disableOverlap: true }, medibay: { ext: [-1024.000244140625, -1.8437232971191406, -1025, 288, 386.8681335449219, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2z3: { ext: [-256, -1, -1024, 256, 438.8305358886719, 1024.0001220703125], shape: "2", commonness: 75, disableOverlap: false }, room2cafeteria: { ext: [-1792, -384.02178955078125, -1040, 1952, 708, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room2Cz3: { ext: [-576, -1, -1024, 1024, 438.8305358886719, 576], shape: "2C", commonness: 100, disableOverlap: false }, room2ccont: { ext: [-2272, -64, -1024, 1024, 1344, 1824], shape: "2C", commonness: 0, disableOverlap: false }, room2offices: { ext: [-608, 0, -1024, 1024, 422.4554443359375, 1024], shape: "2", commonness: 30, disableOverlap: false }, room2offices2: { ext: [-1024, -192, -1024, 288, 386.8681335449219, 1024], shape: "2", commonness: 20, disableOverlap: false }, room2offices3: { ext: [-1600.000244140625, -29060416636639275e-21, -1024, 768, 832, 1024.000244140625], shape: "2", commonness: 20, disableOverlap: false }, room2offices4: { ext: [-1568, -416, -1024, 596, 708, 1024], shape: "2", commonness: 0, disableOverlap: false }, room2poffices: { ext: [-512, -30517578125e-15, -1024.0001220703125, 976.0001220703125, 438.83056640625, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room2poffices2: { ext: [-1184, -1.4324226379394531, -1024.000244140625, 1216, 438.83056640625, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room2sroom: { ext: [-304, -30517578125e-15, -1024.0001220703125, 2304, 640, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room2toilets: { ext: [-320, 0, -1024, 1568, 386.8681335449219, 1024], shape: "2", commonness: 30, disableOverlap: false }, room2tesla: { ext: [-304.0001220703125, -64, -1024, 304.0000915527344, 722.4554443359375, 1024], shape: "2", commonness: 100, disableOverlap: false }, room3servers: { ext: [-1024, -1536, -1024, 1024, 385.00006103515625, 1032], shape: "3", commonness: 0, disableOverlap: false }, room3servers2: { ext: [-1024, -1536, -1024, 1024, 385.00006103515625, 1032], shape: "3", commonness: 0, disableOverlap: false }, room3z3: { ext: [-1024, 0, -1024, 1024, 438.8305358886719, 576], shape: "3", commonness: 100, disableOverlap: false }, room4z3: { ext: [-1024, -1, -1024, 1024, 1440, 1024], shape: "4", commonness: 100, disableOverlap: false }, room1lifts: { ext: [-464, -36.01808166503906, -1024.0001220703125, 448, 466.85107421875, 105.69403076171875], shape: "1", commonness: 0, disableOverlap: false }, room3gw: { ext: [-1024, -18, -1031, 1038.99951171875, 535, 547.5521240234375], shape: "3", commonness: 10, disableOverlap: false }, room2servers2: { ext: [-1081.500244140625, -800.0218505859375, -1048.99755859375, 816.0000610351562, 464.85107421875, 1024.0001220703125], shape: "2", commonness: 0, disableOverlap: false }, room3offices: { ext: [-1024, -19073486328125e-19, -1024, 1024, 464.85107421875, 1036], shape: "3", commonness: 0, disableOverlap: false }, room2z3_2: { ext: [-304, -1, -1024, 304.00018310546875, 416, 1024], shape: "2", commonness: 25, disableOverlap: false }, pocketdimension: { ext: [-512, -32, -512, 512, 1024, 512], shape: "1", commonness: 0, disableOverlap: false }, dimension1499: { ext: [-7509, -672.0001220703125, -4207.30810546875, 7509.28173828125, 8928, 4207], shape: "1", commonness: 0, disableOverlap: false } }, disableOverlap: ["exit1", "gatea", "room049", "room3storage", "room966"] };

// scpcb-mapgen-main/src/generation/templates.json
var templates_default = [{ name: "lockroom", shape: 3, commonness: 30, zones: [1, 3, 0, 0, 0] }, { name: "173", shape: 1, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "start", shape: 1, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "room1123", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room1archive", shape: 1, commonness: 80, zones: [1, 0, 0, 0, 0] }, { name: "room2storage", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room3storage", shape: 4, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2tesla_lcz", shape: 2, commonness: 100, zones: [1, 0, 0, 0, 0] }, { name: "endroom", shape: 1, commonness: 100, zones: [1, 0, 3, 0, 0] }, { name: "room012", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room205", shape: 1, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2", shape: 2, commonness: 45, zones: [1, 0, 0, 0, 0] }, { name: "room2_2", shape: 2, commonness: 40, zones: [1, 0, 0, 0, 0] }, { name: "room2_3", shape: 2, commonness: 35, zones: [1, 0, 0, 0, 0] }, { name: "room2_4", shape: 2, commonness: 30, zones: [1, 0, 0, 0, 0] }, { name: "room2_5", shape: 2, commonness: 35, zones: [1, 0, 0, 0, 0] }, { name: "room2C", shape: 3, commonness: 40, zones: [1, 0, 0, 0, 0] }, { name: "room2c2", shape: 3, commonness: 30, zones: [1, 0, 0, 0, 0] }, { name: "room2closets", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2elevator", shape: 2, commonness: 20, zones: [1, 0, 0, 0, 0] }, { name: "room2doors", shape: 2, commonness: 30, zones: [1, 0, 0, 0, 0] }, { name: "room2scps", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room860", shape: 2, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "room2testroom2", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room3", shape: 4, commonness: 100, zones: [1, 0, 0, 0, 0] }, { name: "room3_2", shape: 4, commonness: 100, zones: [1, 0, 0, 0, 0] }, { name: "room4", shape: 5, commonness: 100, zones: [1, 0, 0, 0, 0] }, { name: "room4_2", shape: 5, commonness: 80, zones: [1, 0, 0, 0, 0] }, { name: "roompj", shape: 1, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "914", shape: 1, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2gw", shape: 2, commonness: 10, zones: [1, 0, 0, 0, 0] }, { name: "room2gw_b", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room1162", shape: 3, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2scps2", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room2sl", shape: 2, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "lockroom3", shape: 3, commonness: 15, zones: [1, 0, 0, 0, 0] }, { name: "room4info", shape: 5, commonness: 0, zones: [1, 0, 0, 0, 0] }, { name: "room3_3", shape: 4, commonness: 20, zones: [1, 0, 0, 0, 0] }, { name: "checkpoint1", shape: 2, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "008", shape: 1, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room035", shape: 1, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room049", shape: 2, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room106", shape: 1, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room513", shape: 4, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "coffin", shape: 1, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room966", shape: 4, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "endroom2", shape: 1, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "testroom", shape: 2, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "tunnel", shape: 2, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "tunnel2", shape: 2, commonness: 70, zones: [2, 0, 0, 0, 0] }, { name: "room2Ctunnel", shape: 3, commonness: 40, zones: [2, 0, 0, 0, 0] }, { name: "room2nuke", shape: 2, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room2pipes", shape: 2, commonness: 50, zones: [2, 0, 0, 0, 0] }, { name: "room2pit", shape: 2, commonness: 75, zones: [2, 0, 0, 0, 0] }, { name: "room3pit", shape: 4, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room4pit", shape: 5, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room2servers", shape: 2, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room2shaft", shape: 2, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "room2tunnel", shape: 2, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room3tunnel", shape: 4, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room4tunnels", shape: 5, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room2tesla_hcz", shape: 2, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room3z2", shape: 4, commonness: 100, zones: [2, 0, 0, 0, 0] }, { name: "room2cpit", shape: 3, commonness: 0, zones: [2, 0, 0, 0, 0] }, { name: "room2pipes2", shape: 2, commonness: 70, zones: [2, 0, 0, 0, 0] }, { name: "checkpoint2", shape: 2, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "room079", shape: 1, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "lockroom2", shape: 3, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "exit1", shape: 1, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "gateaentrance", shape: 1, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "gatea", shape: 1, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "medibay", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2z3", shape: 2, commonness: 75, zones: [3, 0, 0, 0, 0] }, { name: "room2cafeteria", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2Cz3", shape: 3, commonness: 100, zones: [3, 0, 0, 0, 0] }, { name: "room2ccont", shape: 3, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2offices", shape: 2, commonness: 30, zones: [3, 0, 0, 0, 0] }, { name: "room2offices2", shape: 2, commonness: 20, zones: [3, 0, 0, 0, 0] }, { name: "room2offices3", shape: 2, commonness: 20, zones: [3, 0, 0, 0, 0] }, { name: "room2offices4", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2poffices", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2poffices2", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2sroom", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2toilets", shape: 2, commonness: 30, zones: [3, 0, 0, 0, 0] }, { name: "room2tesla", shape: 2, commonness: 100, zones: [3, 0, 0, 0, 0] }, { name: "room3servers", shape: 4, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room3servers2", shape: 4, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room3z3", shape: 4, commonness: 100, zones: [3, 0, 0, 0, 0] }, { name: "room4z3", shape: 5, commonness: 100, zones: [3, 0, 0, 0, 0] }, { name: "room1lifts", shape: 1, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room3gw", shape: 4, commonness: 10, zones: [3, 0, 0, 0, 0] }, { name: "room2servers2", shape: 2, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room3offices", shape: 4, commonness: 0, zones: [3, 0, 0, 0, 0] }, { name: "room2z3_2", shape: 2, commonness: 25, zones: [3, 0, 0, 0, 0] }, { name: "pocketdimension", shape: 1, commonness: 0, zones: [0, 0, 0, 0, 0] }, { name: "dimension1499", shape: 1, commonness: 0, zones: [0, 0, 0, 0, 0] }];

// scpcb-mapgen-main/src/generation/selection.ts
var templates = templates_default;
function selectTemplate(rng, zone, shape) {
  let temp = 0;
  for (const rt of templates) {
    for (let i = 0; i <= 4; i++) {
      if (rt.zones[i] === zone) {
        if (rt.shape === shape) {
          temp += rt.commonness;
          break;
        }
      }
    }
  }
  const randomRoom = rng.randInt(temp);
  let acc = 0;
  for (const rt of templates) {
    for (let i = 0; i <= 4; i++) {
      if (rt.zones[i] === zone && rt.shape === shape) {
        acc += rt.commonness;
        if (randomRoom > acc - rt.commonness && randomRoom <= acc) return rt;
      }
    }
  }
  return null;
}

// scpcb-mapgen-main/src/generation/forest_heightmaps.json
var forest_heightmaps_default = { "1": { w: 30, h: 30, px: [162, 154, 155, 161, 167, 169, 169, 174, 185, 186, 175, 163, 160, 152, 141, 141, 152, 160, 163, 175, 186, 185, 174, 169, 169, 167, 161, 156, 153, 161, 163, 159, 154, 158, 159, 158, 157, 162, 171, 174, 174, 172, 169, 159, 148, 148, 159, 169, 172, 174, 174, 171, 162, 157, 158, 159, 158, 154, 159, 163, 168, 165, 160, 154, 150, 142, 141, 144, 147, 157, 167, 168, 166, 156, 152, 151, 155, 165, 168, 165, 155, 147, 144, 141, 142, 150, 154, 160, 165, 168, 178, 172, 163, 155, 146, 133, 131, 138, 141, 149, 161, 163, 164, 154, 156, 156, 154, 162, 161, 158, 149, 141, 136, 131, 133, 146, 155, 164, 172, 178, 184, 175, 166, 157, 146, 132, 128, 129, 132, 141, 152, 161, 162, 156, 157, 155, 154, 160, 156, 148, 136, 130, 129, 128, 132, 146, 156, 164, 175, 184, 187, 176, 166, 155, 143, 134, 125, 119, 120, 135, 146, 154, 162, 162, 157, 156, 157, 158, 146, 139, 127, 115, 115, 123, 134, 142, 153, 164, 176, 187, 191, 177, 164, 154, 143, 135, 122, 115, 120, 136, 143, 149, 159, 160, 155, 152, 150, 147, 138, 131, 125, 110, 108, 119, 132, 143, 154, 164, 177, 191, 194, 181, 163, 155, 146, 132, 124, 123, 127, 132, 140, 146, 150, 142, 134, 124, 120, 127, 123, 120, 118, 114, 113, 116, 128, 144, 157, 164, 182, 194, 201, 185, 163, 154, 144, 135, 130, 130, 131, 135, 136, 137, 134, 117, 90, 67, 68, 87, 101, 111, 116, 118, 122, 122, 130, 144, 156, 165, 185, 201, 200, 188, 169, 159, 146, 140, 142, 139, 141, 143, 141, 130, 112, 79, 38, 15, 18, 45, 81, 103, 114, 118, 127, 135, 139, 146, 159, 170, 189, 203, 190, 186, 175, 167, 158, 154, 149, 146, 145, 149, 138, 114, 88, 48, 13, 0, 1, 19, 56, 91, 109, 119, 133, 144, 148, 158, 169, 178, 188, 194, 178, 183, 176, 171, 167, 162, 158, 156, 153, 149, 131, 104, 70, 28, 4, 0, 0, 8, 37, 74, 105, 127, 142, 151, 158, 167, 171, 179, 186, 185, 172, 179, 174, 170, 171, 171, 171, 170, 159, 147, 126, 98, 58, 19, 1, 0, 0, 3, 23, 63, 102, 136, 158, 163, 167, 169, 172, 176, 182, 182, 161, 168, 163, 161, 165, 173, 176, 173, 162, 146, 124, 93, 51, 14, 1, 0, 0, 1, 17, 55, 99, 138, 161, 169, 169, 163, 162, 166, 171, 173, 150, 156, 159, 163, 168, 173, 178, 177, 166, 145, 123, 91, 48, 14, 1, 0, 0, 0, 12, 50, 95, 134, 161, 169, 167, 166, 165, 161, 160, 165, 151, 156, 159, 163, 168, 172, 178, 179, 169, 152, 124, 88, 47, 13, 1, 0, 0, 0, 12, 46, 90, 130, 160, 168, 167, 164, 165, 161, 160, 164, 162, 168, 163, 161, 165, 173, 177, 176, 170, 153, 126, 89, 43, 10, 0, 0, 0, 0, 12, 46, 90, 126, 156, 167, 167, 163, 162, 167, 170, 173, 173, 179, 172, 170, 169, 171, 173, 171, 164, 147, 127, 89, 38, 6, 0, 0, 0, 1, 14, 50, 87, 118, 150, 160, 166, 168, 170, 176, 180, 180, 179, 182, 176, 169, 167, 162, 159, 156, 152, 144, 123, 85, 33, 3, 0, 0, 0, 2, 21, 58, 87, 109, 134, 146, 156, 165, 171, 178, 185, 183, 191, 185, 175, 167, 156, 151, 148, 145, 138, 135, 120, 88, 35, 3, 0, 0, 0, 5, 29, 63, 85, 102, 122, 137, 146, 156, 167, 177, 188, 193, 201, 187, 167, 157, 145, 138, 138, 135, 132, 128, 114, 88, 42, 6, 0, 0, 1, 11, 36, 64, 85, 102, 117, 130, 135, 144, 159, 170, 188, 202, 199, 182, 160, 150, 137, 125, 120, 120, 123, 117, 104, 83, 49, 10, 0, 0, 2, 16, 43, 66, 85, 99, 112, 120, 128, 142, 154, 163, 185, 201, 192, 179, 158, 145, 137, 120, 111, 115, 116, 110, 97, 82, 52, 12, 0, 0, 3, 20, 47, 69, 85, 94, 103, 114, 125, 143, 153, 161, 180, 193, 188, 172, 153, 141, 136, 126, 118, 114, 113, 108, 95, 80, 52, 12, 0, 0, 4, 23, 51, 74, 87, 91, 97, 114, 129, 142, 154, 164, 177, 188, 185, 171, 154, 140, 137, 134, 129, 121, 112, 105, 94, 79, 51, 10, 0, 0, 4, 25, 56, 77, 88, 92, 103, 117, 132, 142, 156, 166, 176, 186, 179, 170, 157, 150, 146, 140, 136, 133, 123, 109, 100, 83, 46, 8, 0, 0, 4, 25, 59, 84, 96, 106, 118, 125, 132, 146, 159, 167, 176, 184, 172, 169, 163, 161, 161, 156, 152, 150, 139, 131, 111, 81, 38, 6, 0, 0, 4, 26, 65, 100, 121, 131, 137, 140, 144, 154, 161, 165, 173, 177, 168, 166, 168, 171, 173, 172, 169, 165, 161, 152, 120, 78, 30, 5, 1, 1, 5, 26, 71, 114, 147, 156, 159, 163, 165, 169, 169, 167, 169, 171, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173] }, "2": { w: 30, h: 30, px: [173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173, 173, 172, 170, 172, 172, 168, 165, 162, 159, 149, 114, 68, 25, 4, 1, 1, 5, 28, 75, 120, 154, 164, 168, 174, 176, 177, 175, 171, 169, 171, 179, 174, 167, 162, 156, 146, 144, 141, 133, 122, 99, 64, 25, 4, 0, 0, 5, 36, 80, 111, 133, 144, 157, 162, 164, 168, 168, 167, 171, 176, 185, 177, 167, 159, 146, 135, 127, 120, 108, 96, 83, 57, 25, 4, 0, 0, 8, 45, 83, 101, 114, 132, 145, 151, 157, 162, 162, 167, 176, 182, 186, 176, 166, 156, 142, 132, 117, 104, 93, 88, 77, 54, 24, 4, 0, 0, 10, 50, 81, 99, 114, 127, 142, 155, 162, 163, 161, 168, 178, 187, 188, 177, 164, 154, 142, 128, 114, 97, 91, 87, 74, 50, 22, 4, 0, 0, 11, 53, 82, 103, 121, 134, 147, 162, 171, 177, 174, 174, 182, 192, 193, 181, 162, 152, 142, 123, 113, 102, 93, 86, 69, 47, 20, 3, 0, 0, 12, 54, 86, 108, 127, 146, 159, 171, 184, 190, 187, 184, 190, 198, 201, 184, 162, 152, 139, 124, 117, 107, 95, 82, 64, 43, 16, 2, 0, 0, 10, 50, 89, 112, 137, 153, 169, 183, 193, 198, 195, 189, 196, 205, 201, 187, 167, 153, 136, 126, 119, 110, 95, 81, 63, 37, 10, 1, 0, 0, 6, 43, 92, 126, 147, 161, 176, 192, 198, 201, 198, 193, 199, 207, 192, 185, 171, 156, 141, 128, 118, 107, 92, 80, 60, 27, 5, 0, 0, 0, 3, 35, 92, 130, 150, 161, 178, 189, 196, 198, 198, 196, 196, 196, 180, 179, 167, 153, 138, 122, 109, 101, 88, 75, 52, 19, 2, 0, 0, 0, 3, 33, 88, 130, 154, 165, 178, 186, 191, 194, 192, 191, 191, 184, 176, 171, 158, 141, 123, 109, 101, 97, 86, 70, 44, 13, 1, 0, 0, 0, 6, 37, 88, 127, 153, 170, 182, 187, 188, 185, 184, 182, 184, 176, 168, 159, 143, 121, 104, 93, 88, 86, 82, 67, 38, 9, 0, 0, 0, 0, 9, 40, 85, 124, 152, 172, 182, 185, 182, 175, 170, 168, 172, 164, 157, 145, 133, 118, 97, 85, 80, 82, 78, 64, 35, 7, 0, 0, 0, 0, 10, 40, 82, 117, 149, 169, 180, 182, 177, 174, 168, 164, 159, 153, 159, 146, 135, 121, 102, 88, 84, 86, 83, 67, 35, 7, 0, 0, 0, 0, 8, 38, 78, 112, 140, 165, 176, 180, 177, 172, 168, 165, 161, 152, 169, 160, 144, 127, 113, 105, 100, 97, 92, 72, 38, 7, 0, 0, 0, 0, 5, 33, 74, 110, 136, 158, 173, 180, 180, 176, 171, 172, 175, 165, 179, 175, 162, 149, 136, 124, 117, 113, 101, 80, 44, 11, 0, 0, 0, 0, 4, 29, 71, 105, 131, 154, 171, 180, 185, 186, 188, 190, 190, 181, 183, 182, 171, 158, 149, 133, 122, 115, 104, 84, 53, 17, 1, 0, 0, 0, 3, 24, 65, 99, 129, 147, 161, 172, 186, 195, 199, 200, 200, 190, 193, 185, 174, 163, 146, 136, 128, 116, 100, 86, 64, 27, 3, 0, 0, 0, 3, 22, 59, 98, 126, 139, 154, 172, 186, 199, 207, 208, 208, 204, 202, 188, 169, 156, 141, 132, 128, 114, 102, 90, 69, 40, 9, 0, 0, 0, 3, 21, 57, 90, 115, 132, 148, 170, 186, 200, 209, 210, 213, 214, 201, 185, 164, 155, 142, 128, 117, 113, 100, 90, 71, 49, 19, 2, 0, 0, 3, 21, 53, 80, 104, 121, 140, 161, 181, 200, 208, 207, 211, 215, 194, 181, 164, 156, 143, 125, 112, 105, 98, 89, 75, 57, 27, 3, 0, 0, 2, 20, 50, 77, 95, 109, 126, 148, 172, 192, 202, 201, 204, 207, 191, 178, 166, 156, 143, 130, 112, 99, 92, 89, 78, 61, 30, 3, 0, 0, 2, 17, 46, 75, 94, 100, 113, 139, 164, 180, 190, 194, 197, 201, 187, 176, 164, 153, 142, 132, 118, 106, 96, 94, 82, 63, 32, 4, 0, 0, 1, 16, 47, 77, 90, 98, 113, 132, 154, 166, 177, 184, 189, 194, 185, 177, 168, 160, 148, 135, 128, 121, 110, 99, 88, 71, 37, 4, 0, 0, 2, 19, 54, 80, 95, 108, 121, 135, 146, 160, 172, 179, 184, 190, 178, 174, 169, 165, 158, 147, 143, 142, 135, 125, 105, 74, 33, 4, 0, 0, 3, 23, 61, 99, 121, 132, 141, 145, 150, 162, 169, 171, 176, 179, 173, 171, 169, 171, 171, 167, 165, 163, 159, 150, 116, 72, 27, 4, 1, 1, 4, 24, 67, 112, 147, 158, 162, 165, 168, 172, 172, 170, 172, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 180, 173, 172, 173] }, "3": { w: 30, h: 30, px: [168, 163, 165, 173, 181, 185, 187, 192, 201, 202, 193, 183, 182, 176, 165, 165, 175, 182, 185, 194, 203, 201, 194, 190, 188, 185, 175, 173, 173, 173, 167, 167, 161, 166, 172, 172, 172, 177, 184, 187, 188, 185, 182, 171, 160, 160, 171, 182, 186, 188, 189, 186, 181, 177, 176, 177, 172, 170, 172, 172, 167, 168, 164, 160, 159, 154, 154, 156, 161, 169, 177, 179, 176, 167, 162, 163, 167, 177, 179, 178, 170, 165, 163, 166, 168, 169, 166, 169, 173, 173, 173, 171, 163, 157, 151, 140, 141, 145, 150, 159, 167, 171, 172, 164, 167, 167, 164, 173, 172, 169, 159, 155, 156, 156, 155, 161, 162, 171, 180, 180, 181, 175, 165, 158, 148, 138, 136, 137, 138, 145, 158, 168, 171, 167, 170, 170, 169, 172, 170, 160, 148, 144, 144, 143, 143, 148, 156, 170, 184, 184, 181, 171, 164, 154, 143, 136, 128, 119, 125, 139, 151, 163, 174, 176, 175, 175, 176, 173, 163, 153, 140, 133, 128, 131, 132, 132, 145, 165, 185, 185, 181, 172, 161, 152, 143, 133, 123, 113, 122, 140, 150, 161, 175, 182, 182, 182, 182, 174, 159, 148, 139, 125, 114, 112, 117, 123, 140, 163, 185, 185, 185, 175, 159, 152, 144, 130, 123, 121, 129, 140, 148, 162, 177, 183, 186, 185, 181, 174, 157, 143, 131, 120, 106, 96, 100, 114, 136, 159, 183, 183, 193, 179, 159, 153, 144, 135, 131, 132, 134, 141, 149, 162, 174, 182, 185, 184, 176, 165, 152, 138, 124, 107, 94, 87, 87, 100, 125, 153, 185, 185, 195, 183, 167, 157, 146, 140, 142, 139, 141, 145, 152, 162, 171, 179, 183, 180, 170, 159, 145, 127, 110, 94, 85, 83, 80, 86, 113, 142, 176, 176, 186, 182, 174, 166, 158, 151, 149, 146, 144, 148, 159, 161, 165, 171, 172, 165, 155, 138, 120, 101, 85, 72, 67, 65, 64, 69, 87, 106, 125, 125, 177, 181, 175, 167, 167, 162, 160, 156, 152, 155, 158, 159, 155, 157, 153, 131, 115, 93, 72, 56, 42, 36, 34, 32, 31, 34, 45, 59, 71, 71, 174, 177, 172, 168, 171, 171, 173, 171, 165, 156, 154, 148, 144, 139, 124, 100, 70, 41, 22, 12, 8, 6, 7, 7, 5, 5, 11, 19, 25, 25, 167, 168, 163, 161, 167, 173, 179, 177, 171, 160, 148, 138, 131, 115, 92, 61, 27, 7, 1, 0, 0, 0, 0, 0, 0, 0, 1, 3, 5, 5, 159, 155, 159, 163, 168, 173, 180, 179, 175, 160, 143, 133, 115, 91, 61, 28, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 159, 155, 159, 163, 168, 173, 180, 180, 175, 161, 143, 125, 101, 72, 38, 10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 168, 167, 162, 161, 167, 175, 179, 178, 173, 159, 137, 118, 93, 61, 27, 4, 0, 0, 0, 0, 0, 1, 2, 2, 1, 0, 2, 3, 5, 5, 175, 177, 174, 168, 171, 171, 172, 172, 166, 152, 131, 108, 87, 56, 22, 3, 0, 0, 0, 0, 3, 9, 14, 16, 17, 18, 22, 24, 25, 25, 178, 181, 176, 169, 168, 163, 159, 157, 154, 144, 124, 104, 81, 49, 16, 2, 0, 0, 0, 1, 9, 21, 32, 41, 47, 56, 63, 70, 71, 71, 187, 182, 174, 166, 158, 152, 151, 144, 138, 134, 120, 100, 73, 39, 11, 1, 0, 0, 0, 4, 17, 33, 47, 58, 68, 82, 98, 115, 125, 125, 198, 183, 167, 157, 148, 140, 141, 133, 128, 125, 111, 91, 60, 27, 5, 0, 0, 0, 0, 6, 25, 45, 59, 71, 81, 91, 122, 149, 176, 176, 194, 181, 159, 153, 144, 132, 127, 124, 118, 112, 98, 79, 48, 15, 1, 0, 0, 0, 1, 9, 32, 52, 67, 77, 91, 107, 134, 160, 185, 185, 187, 175, 158, 154, 144, 128, 116, 111, 108, 103, 90, 70, 37, 7, 0, 0, 0, 0, 1, 14, 39, 57, 72, 86, 102, 122, 145, 164, 183, 183, 183, 171, 159, 150, 141, 129, 115, 102, 98, 98, 87, 63, 27, 3, 0, 0, 0, 0, 3, 21, 47, 62, 73, 92, 112, 128, 151, 170, 185, 185, 181, 170, 158, 145, 138, 134, 124, 112, 101, 95, 88, 61, 23, 1, 0, 0, 0, 1, 10, 34, 57, 71, 84, 101, 122, 134, 155, 173, 185, 185, 177, 167, 157, 149, 146, 140, 133, 128, 114, 100, 88, 63, 22, 1, 0, 0, 0, 3, 21, 50, 71, 86, 102, 112, 124, 141, 160, 173, 184, 184, 170, 166, 160, 159, 161, 155, 151, 145, 135, 123, 103, 69, 24, 2, 0, 0, 1, 12, 44, 80, 106, 116, 128, 134, 139, 151, 162, 172, 180, 180, 167, 164, 166, 170, 172, 170, 168, 162, 157, 149, 117, 73, 25, 3, 1, 1, 3, 20, 62, 106, 139, 149, 154, 159, 162, 166, 168, 170, 173, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 178, 172, 172, 172, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 179, 173, 173, 173] }, "4": { w: 30, h: 30, px: [173, 173, 172, 175, 181, 184, 187, 192, 199, 201, 190, 179, 172, 161, 150, 150, 161, 172, 180, 191, 202, 201, 193, 190, 186, 185, 179, 173, 173, 173, 172, 172, 169, 170, 172, 172, 172, 177, 182, 187, 185, 182, 179, 168, 158, 158, 168, 181, 183, 186, 188, 185, 181, 176, 176, 178, 174, 171, 172, 172, 173, 173, 170, 165, 159, 154, 153, 156, 161, 167, 174, 177, 173, 163, 158, 159, 165, 175, 179, 177, 170, 165, 163, 166, 168, 169, 166, 169, 173, 173, 180, 180, 174, 164, 151, 140, 141, 145, 150, 157, 167, 169, 170, 161, 163, 165, 162, 172, 171, 169, 159, 155, 156, 156, 155, 161, 162, 171, 180, 180, 184, 184, 176, 164, 148, 137, 134, 135, 137, 143, 156, 166, 169, 165, 168, 168, 167, 171, 168, 158, 148, 144, 144, 143, 143, 148, 156, 169, 184, 184, 185, 185, 175, 160, 142, 132, 123, 117, 120, 135, 146, 158, 170, 171, 171, 171, 173, 171, 162, 151, 140, 133, 128, 131, 132, 132, 145, 165, 185, 185, 185, 185, 172, 155, 136, 125, 114, 106, 111, 130, 142, 153, 166, 173, 175, 176, 175, 168, 154, 145, 135, 123, 114, 112, 117, 125, 140, 163, 185, 185, 183, 183, 166, 149, 129, 115, 106, 105, 110, 120, 130, 144, 161, 168, 172, 172, 170, 164, 149, 136, 128, 116, 106, 96, 102, 114, 136, 158, 183, 183, 185, 185, 162, 140, 117, 104, 101, 101, 104, 107, 114, 128, 144, 153, 161, 163, 159, 146, 135, 125, 115, 104, 94, 87, 89, 101, 127, 153, 185, 185, 176, 176, 151, 126, 102, 95, 92, 90, 88, 91, 95, 105, 115, 125, 134, 135, 128, 121, 117, 109, 100, 89, 83, 82, 82, 87, 116, 142, 176, 176, 125, 125, 117, 103, 89, 82, 77, 72, 67, 68, 72, 75, 79, 85, 89, 87, 84, 82, 81, 78, 73, 67, 65, 65, 67, 74, 88, 108, 125, 125, 71, 71, 73, 72, 68, 61, 55, 48, 39, 35, 34, 35, 35, 37, 38, 33, 30, 28, 29, 33, 34, 34, 35, 35, 37, 42, 50, 62, 71, 71, 25, 25, 26, 30, 30, 31, 27, 20, 13, 8, 7, 7, 7, 7, 6, 4, 2, 2, 2, 4, 6, 7, 8, 9, 8, 10, 15, 20, 25, 25, 5, 5, 4, 3, 3, 6, 6, 3, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 5, 5, 2, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 2, 2, 1, 0, 0, 0, 0, 1, 2, 4, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 5, 5, 4, 2, 1, 2, 6, 11, 15, 17, 14, 8, 2, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 2, 3, 5, 5, 25, 25, 23, 19, 16, 18, 29, 37, 39, 37, 30, 18, 7, 1, 0, 0, 0, 1, 4, 8, 12, 15, 17, 16, 15, 18, 21, 24, 25, 25, 71, 71, 67, 59, 53, 53, 57, 62, 60, 54, 43, 29, 12, 2, 0, 0, 1, 6, 17, 28, 37, 42, 46, 47, 50, 57, 64, 69, 71, 71, 125, 125, 113, 98, 84, 80, 80, 77, 72, 67, 56, 38, 15, 2, 0, 0, 4, 16, 32, 48, 59, 63, 68, 72, 75, 85, 100, 113, 125, 125, 176, 176, 148, 122, 97, 92, 93, 88, 84, 77, 67, 44, 16, 2, 0, 1, 8, 25, 45, 58, 71, 77, 82, 86, 90, 97, 123, 149, 176, 176, 185, 185, 159, 133, 108, 96, 96, 95, 90, 84, 70, 48, 19, 3, 0, 1, 8, 27, 50, 65, 76, 83, 91, 93, 101, 113, 135, 159, 185, 185, 183, 183, 162, 139, 120, 106, 99, 97, 93, 87, 75, 55, 26, 5, 0, 0, 5, 23, 48, 68, 79, 86, 93, 98, 111, 126, 146, 164, 183, 183, 185, 185, 166, 144, 127, 118, 109, 97, 92, 91, 80, 60, 32, 8, 1, 0, 1, 14, 41, 69, 84, 85, 92, 107, 122, 134, 153, 170, 185, 185, 185, 185, 168, 146, 132, 130, 122, 111, 99, 95, 84, 66, 34, 7, 0, 0, 0, 9, 39, 70, 85, 91, 101, 114, 128, 138, 156, 173, 185, 185, 184, 184, 172, 158, 148, 142, 136, 130, 116, 102, 90, 71, 34, 4, 0, 0, 0, 8, 42, 75, 90, 102, 115, 122, 130, 145, 162, 175, 184, 184, 180, 180, 173, 167, 164, 158, 155, 150, 139, 126, 105, 73, 31, 3, 0, 0, 1, 15, 52, 93, 118, 128, 137, 140, 145, 156, 165, 173, 180, 180, 173, 173, 171, 173, 175, 173, 171, 165, 160, 151, 117, 72, 26, 4, 1, 1, 4, 22, 64, 110, 145, 156, 160, 164, 167, 170, 171, 171, 173, 173, 172, 172, 172, 178, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 178, 172, 172, 172, 173, 173, 173, 179, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 179, 173, 173, 173] }, "5": { w: 30, h: 30, px: [173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 179, 173, 173, 173, 173, 172, 173, 180, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 178, 172, 172, 172, 173, 172, 172, 173, 172, 168, 164, 161, 157, 145, 109, 64, 21, 3, 1, 1, 4, 25, 72, 117, 152, 162, 166, 173, 176, 176, 172, 171, 173, 173, 179, 178, 174, 166, 156, 146, 140, 137, 128, 116, 92, 53, 17, 2, 0, 0, 3, 28, 73, 107, 130, 141, 150, 155, 159, 164, 166, 172, 180, 180, 184, 184, 176, 164, 146, 132, 123, 114, 101, 87, 72, 43, 12, 1, 0, 0, 3, 31, 74, 97, 107, 123, 131, 138, 142, 148, 156, 169, 184, 184, 185, 185, 175, 159, 140, 128, 113, 96, 84, 77, 63, 38, 11, 1, 0, 0, 7, 37, 73, 92, 104, 110, 117, 125, 130, 132, 146, 165, 185, 185, 185, 185, 172, 155, 134, 121, 103, 85, 77, 71, 57, 32, 10, 1, 0, 2, 15, 46, 74, 91, 101, 105, 106, 110, 117, 125, 140, 163, 185, 185, 183, 183, 166, 148, 126, 107, 95, 83, 72, 63, 47, 24, 6, 0, 0, 4, 22, 53, 74, 87, 98, 103, 100, 94, 102, 116, 137, 159, 183, 183, 185, 185, 161, 139, 113, 98, 88, 78, 67, 53, 36, 16, 3, 0, 0, 6, 25, 50, 70, 83, 92, 95, 91, 89, 91, 102, 128, 154, 185, 185, 176, 176, 151, 123, 97, 86, 78, 66, 55, 42, 26, 9, 1, 0, 1, 5, 20, 44, 62, 77, 84, 83, 85, 85, 85, 90, 118, 144, 176, 176, 125, 125, 116, 100, 83, 71, 62, 51, 39, 28, 15, 4, 0, 0, 0, 2, 10, 28, 47, 61, 67, 68, 70, 69, 69, 77, 91, 109, 125, 125, 71, 71, 71, 69, 61, 48, 38, 29, 19, 12, 5, 1, 0, 0, 0, 0, 2, 10, 24, 37, 42, 45, 45, 42, 41, 43, 52, 63, 71, 71, 25, 25, 27, 29, 27, 19, 13, 8, 5, 2, 0, 0, 0, 0, 0, 0, 0, 2, 7, 13, 16, 17, 17, 15, 10, 10, 15, 21, 25, 25, 5, 5, 4, 3, 3, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 2, 2, 2, 0, 0, 1, 3, 5, 5, 2, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 2, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 2, 2, 0, 0, 0, 1, 2, 2, 5, 5, 4, 3, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 2, 6, 9, 13, 16, 16, 9, 4, 3, 4, 5, 5, 25, 25, 23, 21, 15, 12, 10, 8, 7, 7, 6, 2, 0, 0, 0, 0, 0, 2, 10, 21, 30, 38, 45, 46, 41, 35, 30, 26, 25, 25, 71, 71, 66, 58, 49, 41, 36, 32, 29, 27, 20, 9, 1, 0, 0, 0, 0, 6, 21, 39, 53, 60, 67, 70, 71, 77, 75, 73, 71, 71, 125, 125, 111, 95, 76, 69, 65, 58, 53, 48, 38, 22, 7, 1, 0, 0, 2, 13, 33, 55, 68, 74, 81, 86, 89, 95, 107, 118, 125, 125, 176, 176, 147, 118, 90, 84, 83, 75, 70, 63, 54, 37, 16, 3, 0, 0, 4, 19, 42, 63, 76, 86, 91, 97, 100, 106, 127, 152, 176, 176, 185, 185, 158, 131, 104, 91, 89, 87, 81, 76, 64, 49, 27, 8, 1, 0, 3, 19, 45, 65, 80, 89, 98, 102, 108, 121, 140, 161, 185, 185, 183, 183, 162, 139, 118, 103, 96, 92, 88, 84, 75, 60, 38, 13, 2, 0, 2, 17, 45, 68, 82, 90, 97, 104, 115, 131, 149, 165, 183, 183, 185, 185, 165, 143, 125, 118, 107, 97, 92, 91, 82, 66, 42, 15, 2, 0, 2, 14, 42, 70, 85, 89, 94, 107, 124, 136, 155, 170, 185, 185, 185, 185, 168, 146, 132, 130, 122, 111, 101, 96, 87, 70, 40, 10, 1, 0, 1, 11, 41, 71, 87, 92, 101, 116, 130, 140, 158, 173, 185, 185, 184, 184, 172, 156, 146, 140, 136, 130, 120, 106, 92, 74, 36, 5, 0, 0, 0, 11, 44, 77, 92, 104, 117, 124, 135, 146, 163, 175, 184, 184, 180, 180, 173, 166, 164, 158, 155, 150, 142, 130, 107, 75, 32, 3, 0, 0, 2, 16, 54, 94, 118, 131, 137, 143, 146, 156, 166, 173, 180, 180, 173, 173, 172, 174, 176, 175, 172, 166, 162, 152, 118, 74, 27, 4, 1, 1, 4, 22, 65, 111, 146, 157, 161, 165, 168, 172, 171, 171, 173, 173, 172, 172, 172, 178, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 178, 172, 172, 172, 173, 173, 173, 179, 184, 185, 185, 183, 185, 176, 125, 71, 25, 5, 2, 2, 5, 25, 71, 125, 176, 185, 183, 185, 185, 184, 179, 173, 173, 173] } };

// scpcb-mapgen-main/src/generation/forest.ts
var GRIDSIZE = 10;
var DEVIATION_CHANCE = 40;
var RETURN_CHANCE = 27;
var MAX_DEVIATION = 3;
var CENTER = 5;
var BRANCH_CHANCE = 65;
var COBBLE_CHANCE = 50;
var BRANCH_DIE_CHANCE = 18;
var BRANCH_MAX_LIFE = 4;
function chance(rng, c) {
  return rng.randInt(0, 100) <= c;
}
function moveForward(dir, pathx, pathy, retval = 0) {
  if (dir === 1) return retval === 0 ? pathx : pathy + 1;
  return retval === 0 ? pathx - 1 + dir : pathy;
}
function turnIfDeviating(maxDev, pathx, center, dir, retval = 0) {
  const currentDeviation = center - pathx;
  let deviated = false;
  let d = dir;
  if (dir === 0 && currentDeviation >= maxDev || dir === 2 && currentDeviation <= -maxDev) {
    d = (dir + 2) % 4;
    deviated = true;
  }
  return retval === 0 ? d : deviated ? 1 : 0;
}
function genForestGrid(rng) {
  const grid = new Array(GRIDSIZE * GRIDSIZE + 11).fill(0);
  const idx = (x, y) => (GRIDSIZE - 1 - y) * GRIDSIZE + x;
  const get = (i) => i >= 0 && i < grid.length ? grid[i] : 0;
  const set = (i, v) => {
    if (i >= 0 && i < grid.length) grid[i] = v;
  };
  const door1_pos = rng.randInt(3, 7);
  const door2_pos = rng.randInt(3, 7);
  set(door1_pos, 3);
  set((GRIDSIZE - 1) * GRIDSIZE + door2_pos, 3);
  let pathx = door2_pos;
  let pathy = 1;
  let dir = 1;
  set(idx(pathx, pathy), 1);
  let deviated = 0;
  while (pathy < GRIDSIZE - 4) {
    if (dir === 1) {
      if (chance(rng, DEVIATION_CHANCE)) {
        dir = 2 * rng.randInt(0, 1);
        dir = turnIfDeviating(MAX_DEVIATION, pathx, CENTER, dir);
        deviated = turnIfDeviating(MAX_DEVIATION, pathx, CENTER, dir, 1);
        if (deviated) set(idx(pathx, pathy), 1);
        pathx = moveForward(dir, pathx, pathy);
        pathy = moveForward(dir, pathx, pathy, 1);
      }
    } else {
      dir = turnIfDeviating(MAX_DEVIATION, pathx, CENTER, dir);
      deviated = turnIfDeviating(MAX_DEVIATION, pathx, CENTER, dir, 1);
      const ret = chance(rng, RETURN_CHANCE) ? 1 : 0;
      if (deviated || ret) dir = 1;
      pathx = moveForward(dir, pathx, pathy);
      pathy = moveForward(dir, pathx, pathy, 1);
      if (dir === 1) {
        set(idx(pathx, pathy), 1);
        pathx = moveForward(dir, pathx, pathy);
        pathy = moveForward(dir, pathx, pathy, 1);
      }
    }
    set(idx(pathx, pathy), 1);
  }
  dir = 1;
  while (pathy < GRIDSIZE - 2) {
    pathx = moveForward(dir, pathx, pathy);
    pathy = moveForward(dir, pathx, pathy, 1);
    set(idx(pathx, pathy), 1);
  }
  if (pathx !== door1_pos) {
    dir = 0;
    if (door1_pos > pathx) dir = 2;
    while (pathx !== door1_pos) {
      pathx = moveForward(dir, pathx, pathy);
      pathy = moveForward(dir, pathx, pathy, 1);
      set(idx(pathx, pathy), 1);
    }
  }
  let new_y = -3;
  while (new_y < GRIDSIZE - 6) {
    new_y += 4;
    let temp_y = new_y;
    let new_x = 0;
    if (chance(rng, BRANCH_CHANCE)) {
      let branch_type = -1;
      if (chance(rng, COBBLE_CHANCE)) branch_type = -2;
      const branch_pos = 2 * rng.randInt(0, 1);
      let leftmost = GRIDSIZE;
      let rightmost = 0;
      for (let i2 = 0; i2 <= GRIDSIZE; i2++) {
        if (get(idx(i2, new_y)) === 1) {
          if (i2 < leftmost) leftmost = i2;
          if (i2 > rightmost) rightmost = i2;
        }
      }
      new_x = branch_pos === 0 ? leftmost - 1 : rightmost + 1;
      const above = temp_y !== 0 && get(idx(new_x, temp_y - 1)) === 1;
      const below = get(idx(new_x, temp_y + 1)) === 1;
      if (above || below) break;
      set(idx(new_x, temp_y), branch_type);
      new_x = branch_pos === 0 ? leftmost - 2 : rightmost + 2;
      set(idx(new_x, temp_y), branch_type);
      let i = 2;
      while (i < BRANCH_MAX_LIFE) {
        i++;
        if (chance(rng, BRANCH_DIE_CHANCE)) break;
        if (rng.randInt(0, 3) === 0) {
          new_x = branch_pos === 0 ? new_x - 1 : new_x + 1;
        } else {
          temp_y = temp_y + 1;
        }
        let n = (GRIDSIZE - 1 - temp_y + 1) * GRIDSIZE + new_x;
        if (n < GRIDSIZE - 1) {
          if (temp_y !== 0 && get(n) === 1) break;
        }
        n = (GRIDSIZE - 1 - temp_y - 1) * GRIDSIZE + new_x;
        if (n > 0) {
          if (get(n) === 1) break;
        }
        set(idx(new_x, temp_y), branch_type);
        if (temp_y >= GRIDSIZE - 2) break;
      }
    }
  }
  for (let i = 0; i < grid.length; i++) if (grid[i] === -1 || grid[i] === -2) grid[i] = 1;
  return grid;
}
var HM = forest_heightmaps_default;
function placeForestRng(rng, grid) {
  const GS = 10;
  const g = (i) => i >= 0 && i < grid.length ? grid[i] : 0;
  const itemPlaced = [false, false, false, false];
  const logs = [];
  for (let tx = 1; tx <= GS - 1; tx++) {
    for (let ty = 1; ty <= GS - 1; ty++) {
      if (g(ty * GS + tx) === 1) {
        let nt = 0;
        if (tx + 1 < GS) nt = g(ty * GS + tx + 1) > 0 ? 1 : 0;
        if (tx - 1 >= 0) nt += g(ty * GS + tx - 1) > 0 ? 1 : 0;
        if (ty + 1 < GS) nt += g((ty + 1) * GS + tx) > 0 ? 1 : 0;
        if (ty - 1 >= 0) nt += g((ty - 1) * GS + tx) > 0 ? 1 : 0;
        let tileType = 0;
        switch (nt) {
          case 1:
            tileType = ROOM1;
            break;
          case 2:
            if (g((ty - 1) * GS + tx) > 0 && g((ty + 1) * GS + tx) > 0) tileType = ROOM2;
            else if (g(ty * GS + tx + 1) > 0 && g(ty * GS + tx - 1) > 0) tileType = ROOM2;
            else tileType = ROOM2C;
            break;
          case 3:
            tileType = ROOM3;
            break;
          case 4:
            tileType = ROOM4;
            break;
          default:
            tileType = 0;
        }
        if (tileType > 0) {
          if (ty % 3 === 2 && !itemPlaced[Math.floor(ty / 3)]) {
            itemPlaced[Math.floor(ty / 3)] = true;
            rng.next();
            logs.push({
              name: "Log #" + (Math.floor(ty / 3) + 1),
              tempname: "paper",
              x: tx,
              y: ty
            });
          }
          const hm = HM[String(tileType)];
          const width = hm.w;
          for (let lx = 3; lx <= width - 2; lx++) {
            for (let ly = 3; ly <= width - 2; ly++) {
              const pixel = hm.px[(width - ly) * width + lx];
              const threshold = rng.randInt(100, 260);
              if (pixel > threshold) {
                const sel = rng.randInt(0, 7);
                const body = sel <= 6 ? 8 : 2;
                for (let k = 0; k < body; k++) rng.next();
              }
            }
          }
        }
      }
    }
  }
  return logs;
}

// scpcb-mapgen-main/src/generation/light_counts.json
var light_counts_default = { lockroom: 4, "173": 29, start: 9, room1123: 20, room1archive: 2, room2storage: 10, room3storage: 33, room2tesla_lcz: 8, endroom: 3, room012: 4, room205: 5, room2: 2, room2_2: 4, room2_3: 0, room2_4: 3, room2_5: 3, room2C: 3, room2c2: 3, room2closets: 6, room2elevator: 3, room2doors: 5, room2scps: 6, room860: 4, room2testroom2: 6, room3: 4, room3_2: 3, room4: 4, room4_2: 4, roompj: 8, "914": 9, room2gw: 2, room2gw_b: 2, room1162: 5, room2scps2: 6, room2sl: 7, lockroom3: 3, room4info: 5, room3_3: 5, checkpoint1: 2, "008": 5, room035: 5, room049: 26, room106: 14, room513: 6, coffin: 9, room966: 5, endroom2: 4, testroom: 23, tunnel: 4, tunnel2: 5, room2Ctunnel: 3, room2nuke: 14, room2pipes: 6, room2pit: 6, room3pit: 12, room4pit: 16, room2servers: 5, room2shaft: 5, room2tunnel: 4, room3tunnel: 5, room4tunnels: 6, room2tesla_hcz: 10, room3z2: 3, room2cpit: 10, room2pipes2: 6, checkpoint2: 2, room079: 6, lockroom2: 6, exit1: 15, gateaentrance: 4, gatea: 12, medibay: 6, room2z3: 0, room2cafeteria: 7, room2Cz3: 4, room2ccont: 9, room2offices: 4, room2offices2: 6, room2offices3: 6, room2offices4: 5, room2poffices: 5, room2poffices2: 4, room2sroom: 4, room2toilets: 5, room2tesla: 8, room3servers: 6, room3servers2: 6, room3z3: 1, room4z3: 2, room1lifts: 1, room3gw: 1, room2servers2: 4, room3offices: 1, room2z3_2: 0, pocketdimension: 1, dimension1499: 0 };

// scpcb-mapgen-main/src/generation/filler_template_draws.json
var filler_template_draws_default = {
  room860: 0,
  lockroom: 2,
  lockroom2: 108,
  gatea: 5,
  gateaentrance: 2,
  exit1: 7,
  roompj: 3,
  room079: 4,
  checkpoint1: 0,
  checkpoint2: 0,
  room2pit: 0,
  room2testroom2: 4,
  room3tunnel: 0,
  room2toilets: 0,
  room2storage: 10,
  room2sroom: 6,
  room2shaft: 8,
  room2poffices: 8,
  room2poffices2: 8,
  room2elevator: 1,
  room2cafeteria: 5,
  room2nuke: 6,
  room2tunnel: 5,
  "008": 5,
  room035: 9,
  room513: 4,
  room966: 3,
  room3storage: 12,
  room049: 14,
  room2_2: 0,
  room012: 5,
  tunnel2: 0,
  room2pipes: 0,
  room3pit: 0,
  room2servers: 4,
  room3servers: 0,
  room3servers2: 2,
  testroom: 3,
  room2closets: 0,
  room2offices: 4,
  room2offices2: 0,
  room2offices3: 0,
  start: 8,
  room2scps: 56,
  room205: 2,
  endroom: 1,
  endroomc: 1,
  coffin: 4,
  room2tesla: 0,
  room2tesla_lcz: 0,
  room2tesla_hcz: 0,
  room2doors: 2,
  "914": 6,
  "173": 22,
  room2ccont: 2,
  room106: 6,
  room1archive: 0,
  room2test1074: 5,
  room1123: 7,
  pocketdimension: 9,
  room3z3: 0,
  room2_3: 0,
  room3_3: 0,
  room1lifts: 0,
  room2servers2: 5,
  room2gw: 3,
  room2gw_b: 3,
  room3gw: 4,
  room1162: 2,
  room2scps2: 7,
  room3offices: 1,
  room2offices4: 2,
  room2sl: 3,
  room2_4: 0,
  room3z2: 0,
  lockroom3: 2,
  medibay: 4,
  room2cpit: 2,
  dimension1499: 0
};

// scpcb-mapgen-main/src/generation/filler_items.json
var filler_items_default = {
  "173": [
    {
      name: "Class D Orientation Leaflet",
      tempname: "paper"
    }
  ],
  "914": [
    {
      name: "Addendum: 5/14 Test Log",
      tempname: "paper"
    },
    {
      name: "First Aid Kit",
      tempname: "firstaid"
    },
    {
      name: "Dr. L's Note",
      tempname: "paper"
    }
  ],
  roompj: [
    {
      name: "Document SCP-372",
      tempname: "paper"
    },
    {
      name: "Radio Transceiver",
      tempname: "radio",
      state: 80
    }
  ],
  room2testroom2: [
    {
      name: "Level 2 Key Card",
      tempname: "key2"
    },
    {
      name: "S-NAV 300 Navigator",
      tempname: "nav",
      state: 20
    }
  ],
  room2storage: [
    {
      name: "Document SCP-939",
      tempname: "paper"
    },
    {
      name: "9V Battery",
      tempname: "bat"
    },
    {
      name: "Empty Cup",
      tempname: "emptycup"
    },
    {
      name: "Level 1 Key Card",
      tempname: "key1"
    }
  ],
  room2sroom: [
    {
      name: "Some SCP-420-J",
      tempname: "420"
    },
    {
      name: "Some SCP-420-J",
      tempname: "420"
    },
    {
      name: "Level 5 Key Card",
      tempname: "key5"
    },
    {
      name: "Nuclear Device Document",
      tempname: "paper"
    },
    {
      name: "Radio Transceiver",
      tempname: "radio"
    }
  ],
  room2shaft: [
    {
      name: "Level 3 Key Card",
      tempname: "key3"
    },
    {
      name: "First Aid Kit",
      tempname: "firstaid"
    },
    {
      name: "9V Battery",
      tempname: "bat"
    },
    {
      name: "9V Battery",
      tempname: "bat"
    },
    {
      name: "ReVision Eyedrops",
      tempname: "eyedrops"
    }
  ],
  room2poffices: [
    {
      name: "Mysterious Note",
      tempname: "paper"
    },
    {
      name: "Ballistic Vest",
      tempname: "vest"
    },
    {
      name: "Incident Report SCP-106-0204",
      tempname: "paper"
    },
    {
      name: "Journal Page",
      tempname: "paper"
    },
    {
      name: "First Aid Kit",
      tempname: "firstaid"
    }
  ],
  room2poffices2: [
    {
      name: "Dr. L's Burnt Note",
      tempname: "paper"
    },
    {
      name: "Dr L's Burnt Note",
      tempname: "paper"
    },
    {
      name: "The Modular Site Project",
      tempname: "paper"
    }
  ],
  room2cafeteria: [
    {
      name: "Cup of Orange Juice",
      tempname: "cup"
    },
    {
      name: "Cup of Coffee",
      tempname: "cup"
    },
    {
      name: "Empty Cup",
      tempname: "emptycup"
    },
    {
      name: "Quarter",
      tempname: "25ct"
    },
    {
      name: "Quarter",
      tempname: "25ct"
    }
  ],
  room2nuke: [
    {
      name: "Nuclear Device Document",
      tempname: "paper"
    },
    {
      name: "Ballistic Vest",
      tempname: "vest"
    }
  ],
  room2tunnel: [
    {
      name: "Scorched Note",
      tempname: "paper"
    }
  ],
  "008": [
    {
      name: "Hazmat Suit",
      tempname: "hazmatsuit"
    },
    {
      name: "Document SCP-008",
      tempname: "paper"
    }
  ],
  room035: [
    {
      name: "SCP-035 Addendum",
      tempname: "paper"
    },
    {
      name: "Radio Transceiver",
      tempname: "radio"
    },
    {
      name: "SCP-500-01",
      tempname: "scp500"
    },
    {
      name: "Metal Panel",
      tempname: "scp148"
    },
    {
      name: "Document SCP-035",
      tempname: "paper"
    }
  ],
  room513: [
    {
      name: "SCP-513",
      tempname: "scp513"
    },
    {
      name: "Blood-stained Note",
      tempname: "paper"
    },
    {
      name: "Document SCP-513",
      tempname: "paper"
    }
  ],
  room966: [
    {
      name: "Night Vision Goggles",
      tempname: "nvgoggles",
      state: 300
    }
  ],
  room3storage: [
    {
      name: "Black Severed Hand",
      tempname: "hand2"
    },
    {
      name: "Night Vision Goggles",
      tempname: "nvgoggles",
      state: 450
    }
  ],
  room049: [
    {
      name: "Document SCP-049",
      tempname: "paper"
    },
    {
      name: "Level 4 Key Card",
      tempname: "key4"
    },
    {
      name: "First Aid Kit",
      tempname: "firstaid"
    }
  ],
  room012: [
    {
      name: "Document SCP-012",
      tempname: "paper"
    },
    {
      name: "Severed Hand",
      tempname: "hand"
    }
  ],
  room3servers2: [
    {
      name: "Document SCP-970",
      tempname: "paper"
    },
    {
      name: "Gas Mask",
      tempname: "gasmask"
    }
  ],
  testroom: [
    {
      name: "Document SCP-682",
      tempname: "paper"
    }
  ],
  room2offices: [
    {
      name: "Document SCP-106",
      tempname: "paper"
    },
    {
      name: "Level 2 Key Card",
      tempname: "key2"
    },
    {
      name: "S-NAV 300 Navigator",
      tempname: "nav",
      state: 20
    },
    {
      name: "Notification",
      tempname: "paper"
    }
  ],
  room2scps: [
    {
      name: "SCP-714",
      tempname: "scp714"
    },
    {
      name: "SCP-1025",
      tempname: "scp1025"
    },
    {
      name: "SCP-860",
      tempname: "scp860"
    },
    {
      name: "Document SCP-714",
      tempname: "paper"
    },
    {
      name: "Document SCP-427",
      tempname: "paper"
    }
  ],
  coffin: [
    {
      name: "Document SCP-895",
      tempname: "paper"
    },
    {
      name: "Level 3 Key Card",
      tempname: "key3"
    },
    {
      name: "Night Vision Goggles",
      tempname: "nvgoggles",
      state: 400
    }
  ],
  room2ccont: [
    {
      name: "Note from Daniel",
      tempname: "paper"
    }
  ],
  room106: [
    {
      name: "Level 5 Key Card",
      tempname: "key5"
    },
    {
      name: "Dr. Allok's Note",
      tempname: "paper"
    },
    {
      name: "Recall Protocol RP-106-N",
      tempname: "paper"
    }
  ],
  room2test1074: [
    {
      name: "Document SCP-1074",
      tempname: "paper"
    }
  ],
  room1123: [
    {
      name: "Document SCP-1123",
      tempname: "paper"
    },
    {
      name: "SCP-1123",
      tempname: "1123"
    },
    {
      name: "Leaflet",
      tempname: "paper"
    },
    {
      name: "Gas Mask",
      tempname: "gasmask"
    }
  ],
  pocketdimension: [
    {
      name: "Burnt Note",
      tempname: "paper"
    }
  ],
  room2servers2: [
    {
      name: "Night Vision Goggles",
      tempname: "nvgoggles",
      state: 200
    }
  ],
  room1162: [
    {
      name: "Document SCP-1162",
      tempname: "paper"
    }
  ],
  room2scps2: [
    {
      name: "SCP-1499",
      tempname: "scp1499"
    },
    {
      name: "Document SCP-1499",
      tempname: "paper"
    },
    {
      name: "Document SCP-500",
      tempname: "paper"
    },
    {
      name: "Emily Ross' Badge",
      tempname: "badge"
    }
  ],
  room2offices4: [
    {
      name: "Sticky Note",
      tempname: "paper"
    }
  ],
  medibay: [
    {
      name: "First Aid Kit",
      tempname: "firstaid"
    },
    {
      name: "Syringe",
      tempname: "syringe"
    },
    {
      name: "Syringe",
      tempname: "syringe"
    }
  ],
  room2cpit: [
    {
      name: "Dr L's Note",
      tempname: "paper"
    }
  ]
};

// scpcb-mapgen-main/src/generation/filler.ts
var LIGHTS = light_counts_default;
var DRAWS = filler_template_draws_default;
var CATALOG = filler_items_default;
function pushItem(out, name, tempname, opts = {}) {
  out.push({
    name,
    tempname,
    ...opts.inventory ? { inventory: true } : {},
    ...opts.state !== void 0 ? { state: opts.state } : {}
  });
}
function createItem(rng, out, name, tempname, state) {
  rng.next();
  pushItem(out, name, tempname, state !== void 0 ? { state } : {});
}
function room1archive(rng, out) {
  const docs = ["1123", "1048", "939", "682", "079", "096"];
  for (let xtemp = 0; xtemp <= 1; xtemp++) {
    for (let ytemp = 0; ytemp <= 2; ytemp++) {
      for (let ztemp = 0; ztemp <= 2; ztemp++) {
        const chance2 = rng.randInt(-10, 100);
        if (chance2 < 0) break;
        let name = "9V Battery";
        let temp = "bat";
        if (chance2 < 40) {
          const d = rng.randInt(1, 6);
          name = "Document SCP-" + docs[d - 1];
          temp = "paper";
        } else if (chance2 < 45) {
          const lvl = rng.randInt(1, 2);
          name = "Level " + lvl + " Key Card";
          temp = "key" + lvl;
        } else if (chance2 < 50) {
          name = "First Aid Kit";
          temp = "firstaid";
        } else if (chance2 < 60) {
          name = "9V Battery";
          temp = "bat";
        } else if (chance2 < 70) {
          name = "S-NAV 300 Navigator";
          temp = "nav";
        } else if (chance2 < 85) {
          name = "Radio Transceiver";
          temp = "radio";
        } else if (chance2 < 95) {
          name = "Clipboard";
          temp = "clipboard";
        } else {
          const misc = rng.randInt(1, 3);
          name = misc === 1 ? "Playing Card" : misc === 2 ? "Mastercard" : "Origami";
          temp = "misc";
        }
        rng.next();
        createItem(rng, out, name, temp);
      }
    }
  }
  rng.next();
}
function room2closets(rng, out) {
  createItem(rng, out, "Document SCP-1048", "paper");
  createItem(rng, out, "Gas Mask", "gasmask");
  createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  createItem(rng, out, "Level 1 Key Card", "key1");
  createItem(rng, out, "Clipboard", "clipboard");
  createItem(rng, out, "Incident Report SCP-1048-A", "paper");
  rng.next();
}
function room3servers(rng, out) {
  createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  createItem(rng, out, "S-NAV 300 Navigator", "nav", 20);
}
function room2offices2(rng, out) {
  createItem(rng, out, "Level 1 Key Card", "key1");
  createItem(rng, out, "Document SCP-895", "paper");
  if (rng.randInt(2) === 1) createItem(rng, out, "Document SCP-860", "paper");
  else createItem(rng, out, "SCP-093 Recovered Materials", "paper");
  createItem(rng, out, "S-NAV 300 Navigator", "nav", 28);
  rng.randInt(1, 4);
}
function room2offices3(rng, out) {
  if (rng.randInt(2) === 1) createItem(rng, out, "Mobile Task Forces", "paper");
  else createItem(rng, out, "Security Clearance Levels", "paper");
  createItem(rng, out, "Object Classes", "paper");
  createItem(rng, out, "Document", "paper");
  createItem(rng, out, "Radio Transceiver", "radio");
  let i = 0;
  for (; ; ) {
    const bound = rng.randInt(0, 1);
    if (i > bound) break;
    createItem(rng, out, "ReVision Eyedrops", "eyedrops");
    i++;
  }
  createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  if (rng.randInt(2) === 1) createItem(rng, out, "9V Battery", "bat");
  rng.next();
}
function room860(rng, out) {
  rng.next();
  rng.next();
  rng.next();
  rng.next();
  const grid = genForestGrid(rng);
  const logs = placeForestRng(rng, grid);
  for (const log of logs) pushItem(out, log.name, log.tempname);
  createItem(rng, out, "Document SCP-860-1", "paper");
  createItem(rng, out, "Document SCP-860", "paper");
  return { grid, logs };
}
function consumeFiller(rng, name, grid, gx, gy) {
  const items = [];
  let forest;
  if (name === "room860") {
    forest = room860(rng, items);
  } else if (name === "room1archive") {
    room1archive(rng, items);
  } else if (name === "room2closets") {
    room2closets(rng, items);
  } else if (name === "room3servers") {
    room3servers(rng, items);
  } else if (name === "room2offices2") {
    room2offices2(rng, items);
  } else if (name === "room2offices3") {
    room2offices3(rng, items);
  } else if (name === "checkpoint1" || name === "checkpoint2") {
    rng.next();
    rng.next();
    if (grid && gx !== void 0 && gy !== void 0) {
      const above = gy - 1 >= 0 ? grid[gx][gy - 1] : 0;
      if (above === 0) rng.next();
    }
  } else {
    const n = DRAWS[name] ?? 0;
    for (let k = 0; k < n; k++) rng.next();
    const cat = CATALOG[name];
    if (cat) for (const it of cat) pushItem(items, it.name, it.tempname, { state: it.state });
  }
  const lightDraws = 2 * Math.min(LIGHTS[name] ?? 0, 32);
  for (let k = 0; k < lightDraws; k++) rng.next();
  return { forest, items };
}

// scpcb-mapgen-main/src/generation/overlap.ts
var SHRINK = Math.fround(0.05);
var SPACING = 8;
var DATA = room_extents_default;
var TMPL = DATA.templates;
var f = Math.fround;
var _dv = new DataView(new ArrayBuffer(4));
var MAT_BITS = {
  0: [998244352, 0, 0, 0, 998244352, 0, 0, 0, 998244352],
  90: [-1342177280, 0, 998244353, 0, 998244352, 0, -1149239295, 0, -1342177280],
  180: [-1149239296, 0, -1346650834, 0, 998244352, 0, 800832814, 0, -1149239296],
  270: [-1342177280, 0, -1149239295, 0, 998244352, 0, 998244353, 0, -1342177280],
  360: [998244352, 0, 809221422, -2147483648, 998244352, 0, -1338262226, -2147483648, 998244352],
  450: [809500672, 0, 998244351, -2147483648, 998244352, 0, -1149239297, -2147483648, 809500672]
};
function bitsToF32(b) {
  _dv.setInt32(0, b | 0);
  return _dv.getFloat32(0);
}
var MAT = {};
for (const a in MAT_BITS) MAT[a] = MAT_BITS[a].map(bitsToF32);
function calcExtentsRaw(r, angle, opts = {}) {
  const t = TMPL[r.name];
  if (!t) return null;
  if (t.disableOverlap && !opts.forDisplay) return null;
  const e = t.ext;
  const A = MAT[angle] !== void 0 ? angle : (angle % 360 + 360) % 360;
  const m = MAT[A] ?? MAT[0];
  const rx = f(r.gx * SPACING), rz = f(r.gy * SPACING), sh = SHRINK;
  const tf = (qx, qy, qz, a, b, c) => f(f(f(a * qx) + f(b * qy)) + f(c * qz));
  const tMinX = tf(e[0], e[1], e[2], m[0], m[3], m[6]);
  const tMinY = tf(e[0], e[1], e[2], m[1], m[4], m[7]);
  const tMinZ = tf(e[0], e[1], e[2], m[2], m[5], m[8]);
  const tMaxX = tf(e[3], e[4], e[5], m[0], m[3], m[6]);
  const tMaxY = tf(e[3], e[4], e[5], m[1], m[4], m[7]);
  const tMaxZ = tf(e[3], e[4], e[5], m[2], m[5], m[8]);
  let minX = f(f(tMinX + sh) + rx);
  const minY = f(tMinY + sh);
  let minZ = f(f(tMinZ + sh) + rz);
  let maxX = f(f(tMaxX - sh) + rx);
  const maxY = f(tMaxY - sh);
  let maxZ = f(f(tMaxZ - sh) + rz);
  if (minX > maxX) {
    const tmp = maxX;
    maxX = minX;
    minX = tmp;
  }
  if (minZ > maxZ) {
    const tmp = maxZ;
    maxZ = minZ;
    minZ = tmp;
  }
  return { minX, minY, minZ, maxX, maxY, maxZ };
}
function calculateRoomExtents(r, angle, opts = {}) {
  return calcExtentsRaw(r, angle, opts);
}
function overlaps(a, b) {
  if (a.maxX <= b.minX || a.maxY <= b.minY || a.maxZ <= b.minZ) return false;
  if (a.minX >= b.maxX || a.minY >= b.maxY || a.minZ >= b.maxZ) return false;
  return true;
}
function isSkipped(r) {
  const t = TMPL[r.name];
  return !t || t.disableOverlap || r.name === "checkpoint1" || r.name === "checkpoint2" || r.name === "start";
}
function preventRoomOverlap(rooms, onExtent, onStep) {
  const ext = /* @__PURE__ */ new Map();
  let trace;
  const setExt = (r, angle) => {
    const a = calcExtentsRaw(r, angle);
    if (a) {
      ext.set(r, a);
      trace?.(r, a);
    } else ext.delete(r);
  };
  for (const r of rooms) {
    setExt(r, 0);
  }
  trace = onExtent;
  const anyOverlap = (r, skip, skip2) => {
    const er = ext.get(r);
    if (!er) return false;
    for (const r2 of rooms) {
      if (r2 === r || r2 === skip || r2 === skip2) continue;
      const e2 = ext.get(r2);
      if (e2 && overlaps(er, e2)) return true;
    }
    return false;
  };
  const firstOverlap = (r) => {
    const er = ext.get(r);
    if (!er) return null;
    for (const r2 of rooms) {
      if (r2 === r) continue;
      const e2 = ext.get(r2);
      if (e2 && overlaps(er, e2)) return r2;
    }
    return null;
  };
  for (const r of rooms) {
    if (isSkipped(r)) continue;
    if (!anyOverlap(r)) continue;
    if (r.shape === ROOM2) {
      const orig = r.angle ?? 0;
      r.angle = orig + 180;
      setExt(r, r.angle ?? 0);
      if (!anyOverlap(r)) {
        onStep?.("rotate");
        continue;
      }
      r.angle = orig;
      setExt(r, r.angle ?? 0);
    }
    for (const r2 of rooms) {
      if (r2 === r || isSkipped(r2)) continue;
      if (r.shape !== r2.shape || r.zone !== r2.zone) continue;
      if (r2.name === "checkpoint1" || r2.name === "checkpoint2" || r2.name === "start") continue;
      const rG = [r.gx, r.gy, r.angle];
      const r2G = [r2.gx, r2.gy, r2.angle];
      r.gx = r2G[0];
      r.gy = r2G[1];
      r.angle = r2G[2];
      r2.gx = rG[0];
      r2.gy = rG[1];
      r2.angle = rG[2];
      setExt(r, r.angle ?? 0);
      setExt(r2, r2.angle ?? 0);
      if (firstOverlap(r) || firstOverlap(r2)) {
        r.gx = rG[0];
        r.gy = rG[1];
        r.angle = rG[2];
        r2.gx = r2G[0];
        r2.gy = r2G[1];
        r2.angle = r2G[2];
        setExt(r, r.angle ?? 0);
        setExt(r2, r2.angle ?? 0);
      } else {
        onStep?.("swap");
      }
    }
  }
}
function residualOverlaps(rooms) {
  const ext = rooms.filter((r) => r.zone > 0).map((r) => ({ r, e: calculateRoomExtents(r, r.angle ?? 0) })).filter((x) => x.e !== null);
  const out = [];
  for (let i = 0; i < ext.length; i++)
    for (let j = i + 1; j < ext.length; j++) {
      const a = ext[i].e, b = ext[j].e;
      const ox = Math.min(a.maxX, b.maxX) - Math.max(a.minX, b.minX);
      const oz = Math.min(a.maxZ, b.maxZ) - Math.max(a.minZ, b.minZ);
      if (ox > 0.5 && oz > 0.5 && ox * oz > 50) out.push([ext[i].r.name, ext[j].r.name]);
    }
  return out;
}

// scpcb-mapgen-main/src/generation/tunnels.ts
var GRIDSZ = 19;
function at(g, x, y) {
  if (x < 0 || x >= GRIDSZ || y < 0 || y >= GRIDSZ) return 0;
  return g[x + y * GRIDSZ];
}
function generateTunnels(seedNumber) {
  const rng = new BlitzRng(seedNumber);
  const g = new Array(GRIDSZ * GRIDSZ).fill(0);
  let dir = rng.randInt(0, 1) << 1;
  let ix = Math.floor(GRIDSZ / 2) + rng.randInt(-2, 2);
  let iy = Math.floor(GRIDSZ / 2) + rng.randInt(-2, 2);
  g[ix + iy * GRIDSZ] = 1;
  if (dir === 2) g[ix + 1 + iy * GRIDSZ] = 1;
  else g[ix - 1 + iy * GRIDSZ] = 1;
  let count = 2;
  let stalled = 0;
  let walkAborted = false;
  while (count < 100) {
    const before = count;
    const tempInt = rng.randInt(1, 5) << rng.randInt(1, 2);
    for (let i = 1; i <= tempInt; i++) {
      let advanced = true;
      switch (dir) {
        case 0:
          if (ix < GRIDSZ - 2 - i % 2) ix++;
          else advanced = false;
          break;
        case 1:
          if (iy < GRIDSZ - 2 - i % 2) iy++;
          else advanced = false;
          break;
        case 2:
          if (ix > 1 + i % 2) ix--;
          else advanced = false;
          break;
        case 3:
          if (iy > 1 + i % 2) iy--;
          else advanced = false;
          break;
      }
      if (advanced) {
        if (g[ix + iy * GRIDSZ] === 0) {
          g[ix + iy * GRIDSZ] = 1;
          count++;
        }
      } else break;
    }
    dir = dir + ((rng.randInt(0, 1) << 1) - 1);
    while (dir < 0) dir += 4;
    while (dir > 3) dir -= 4;
    if (count === before) {
      if (++stalled >= 256) {
        walkAborted = true;
        break;
      }
    } else {
      stalled = 0;
    }
  }
  const walk = g.slice();
  for (let y = 0; y < GRIDSZ; y++)
    for (let x = 0; x < GRIDSZ; x++)
      if (walk[x + y * GRIDSZ] > 0)
        g[x + y * GRIDSZ] = (at(walk, x, y + 1) > 0 ? 1 : 0) + (at(walk, x, y - 1) > 0 ? 1 : 0) + (at(walk, x + 1, y) > 0 ? 1 : 0) + (at(walk, x - 1, y) > 0 ? 1 : 0);
  let maxX = GRIDSZ - 1;
  let genPlaced = false;
  let genAborted = walkAborted;
  if (!genAborted) {
    let genStall = 0;
    for (let x = 0; x <= maxX; x++) {
      let canRetry = 0;
      for (let y = 0; y < GRIDSZ; y++) {
        if (at(g, x + 1, y) > 0) {
          maxX = x;
          if (at(g, x + 1, y + 1) < 3 && at(g, x + 1, y - 1) < 3) {
            canRetry = 1;
            if (rng.randInt(0, 1) === 1) {
              g[x + 1 + y * GRIDSZ] += 1;
              g[x + y * GRIDSZ] = 7;
              canRetry = 0;
              genPlaced = true;
              break;
            }
          }
        }
      }
      if (canRetry) {
        if (++genStall >= 256) {
          genAborted = true;
          break;
        }
        x--;
      } else {
        genStall = 0;
      }
    }
  }
  const genOk = genPlaced && !genAborted;
  let firstX = -1, firstY = -1, lastX = -1, lastY = -1;
  const isolated = (x, y) => at(g, x - 1, y) < 3 && at(g, x + 1, y) < 3 && at(g, x, y - 1) < 3 && at(g, x, y + 1) < 3 && at(g, x - 1, y - 1) < 1 && at(g, x + 1, y - 1) < 1 && at(g, x - 1, y + 1) < 1;
  for (let y = 0; y < GRIDSZ; y++)
    for (let x = 0; x < GRIDSZ; x++) {
      if (g[x + y * GRIDSZ] !== 2) continue;
      const horiz = at(g, x + 1, y) > 0 && at(g, x - 1, y) > 0;
      const vert = at(g, x, y + 1) > 0 && at(g, x, y - 1) > 0;
      if (!horiz && !vert) continue;
      if ((firstX === -1 || firstY === -1) && isolated(x, y)) {
        firstX = x;
        firstY = y;
      }
      if (isolated(x, y)) {
        lastX = x;
        lastY = y;
      }
    }
  const ok = genOk && !(firstX === lastX && firstY === lastY);
  const items = [];
  for (let y = 0; y < GRIDSZ; y++)
    for (let x = 0; x < GRIDSZ; x++)
      if (g[x + y * GRIDSZ] === 7) {
        items.push(
          { name: "SCP-500-01", tempname: "scp500", x, y },
          { name: "Night Vision Goggles", tempname: "nvgoggles", x, y }
        );
      }
  return {
    size: GRIDSZ,
    cells: g,
    entrance: firstX >= 0 ? [firstX, firstY] : null,
    exit: lastX >= 0 ? [lastX, lastY] : null,
    ok,
    items
  };
}

// scpcb-mapgen-main/src/generation/events.ts
var DISABLE_DECALS = /* @__PURE__ */ new Set([
  "173",
  "start",
  "room1123",
  "room2storage",
  "room012",
  "room2closets",
  "roompj",
  "008",
  "room049",
  "room106",
  "coffin",
  "testroom",
  "room2pipes",
  "room2pit",
  "room3pit",
  "room2shaft",
  "room2tunnel",
  "room2cpit",
  "room2pipes2",
  "room079",
  "room2cafeteria",
  "room2offices2",
  "room3servers",
  "room3servers2",
  "dimension1499"
]);
function createEvent(rng, rooms, eventName, roomName, id, prob = 0) {
  const p = Math.fround(prob);
  if (p === 0) {
    let i = 0;
    for (const r of rooms) {
      if (roomName !== "" && r.name !== roomName) continue;
      const taken = r.event !== void 0;
      i++;
      if (i >= id && !taken) {
        r.event = eventName;
        return;
      }
    }
    return;
  }
  for (const r of rooms) {
    if (roomName !== "" && r.name !== roomName) continue;
    const taken = r.event !== void 0;
    const roll = rng.randFloat(0, 1);
    if (roll < p && !taken) r.event = eventName;
  }
}
function consumeLoadingRng(rng, rooms, introEnabled = false) {
  rng.randInt(12, 17);
  for (const r of rooms) {
    if (!DISABLE_DECALS.has(r.name)) {
      if (rng.randInt(4) === 1) {
        rng.randInt(2, 3);
        rng.randFloat(-2, 2);
        rng.randFloat(-2, 2);
        rng.randInt(360);
        rng.randFloat(0.1, 0.4);
        rng.randFloat(0.85, 0.95);
      }
      if (rng.randInt(4) === 1) {
        rng.randFloat(-2, 2);
        rng.randFloat(-2, 2);
        rng.randInt(360);
        rng.randFloat(0.5, 0.7);
        rng.randFloat(0.7, 0.85);
      }
    }
    if (r.name === "start" && !introEnabled) {
      rng.randInt(360);
      rng.randInt(360);
      const inv = [
        { name: "Class D Orientation Leaflet", tempname: "paper", inventory: true },
        { name: "Document SCP-173", tempname: "paper", inventory: true }
      ];
      r.items = [...r.items ?? [], ...inv];
    }
  }
  rng.randInt(160, 200);
}
function initEvents(rng, rooms, aggressiveNPCs = false) {
  for (const r of rooms) delete r.event;
  const agg = aggressiveNPCs ? 1 : 0;
  const f2 = Math.fround;
  const ce = (name, room, id, prob = 0) => createEvent(rng, rooms, name, room, id, prob);
  ce("173", "173", 0);
  ce("alarm", "start", 0);
  ce("pocketdimension", "pocketdimension", 0);
  ce("tunnel106", "tunnel", 0, f2(0.07 + 0.1 * agg));
  if (rng.randInt(3) < 3) ce("lockroom173", "lockroom", 0);
  ce("lockroom173", "lockroom", 0, f2(0.3 + 0.5 * agg));
  ce("room2trick", "room2", 0, 0.15);
  ce("1048a", "room2", 0, 1);
  ce("room2storage", "room2storage", 0);
  ce("lockroom096", "lockroom2", 0);
  ce("endroom106", "endroom", rng.randInt(0, 1));
  ce("room2poffices2", "room2poffices2", 0);
  ce("room2fan", "room2_2", 0, 1);
  ce("room2elevator2", "room2elevator", 0);
  ce("room2elevator", "room2elevator", rng.randInt(1, 2));
  ce("room3storage", "room3storage", 0, 0);
  ce("tunnel2smoke", "tunnel2", 0, 0.2);
  ce("tunnel2", "tunnel2", rng.randInt(0, 2), 0);
  ce("tunnel2", "tunnel2", 0, f2(0.2 * agg));
  ce("room2doors173", "room2doors", 0, f2(0.5 + 0.4 * agg));
  ce("room2offices2", "room2offices2", 0, 0.7);
  ce("room2closets", "room2closets", 0);
  ce("room2cafeteria", "room2cafeteria", 0);
  ce("room3pitduck", "room3pit", 0);
  ce("room3pit1048", "room3pit", 1);
  ce("room2offices3", "room2offices3", 0, 1);
  ce("room2servers", "room2servers", 0);
  ce("room3servers", "room3servers", 0);
  ce("room3servers", "room3servers2", 0);
  ce("room3tunnel", "room3tunnel", 0, 0.08);
  ce("room4", "room4", 0);
  if (rng.randInt(5) < 5) {
    switch (rng.randInt(3)) {
      case 1:
        ce("682roar", "tunnel", rng.randInt(0, 2), 0);
        break;
      case 2:
        ce("682roar", "room3pit", rng.randInt(0, 2), 0);
        break;
      case 3:
        ce("682roar", "room2z3", 0, 0);
        break;
    }
  }
  ce("testroom173", "room2testroom2", 0, 1);
  ce("room2tesla", "room2tesla", 0, 0.9);
  ce("room2nuke", "room2nuke", 0, 0);
  if (rng.randInt(5) < 5) ce("coffin106", "coffin", 0, 0);
  else ce("coffin", "coffin", 0, 0);
  ce("checkpoint", "checkpoint1", 0, 1);
  ce("checkpoint", "checkpoint2", 0, 1);
  ce("room3door", "room3", 0, 0.1);
  ce("room3door", "room3tunnel", 0, 0.1);
  if (rng.randInt(2) === 1) {
    ce("106victim", "room3", rng.randInt(1, 2));
    ce("106sinkhole", "room3_2", rng.randInt(2, 3));
  } else {
    ce("106victim", "room3_2", rng.randInt(1, 2));
    ce("106sinkhole", "room3", rng.randInt(2, 3));
  }
  ce("106sinkhole", "room4", rng.randInt(1, 2));
  ce("room079", "room079", 0, 0);
  ce("room049", "room049", 0, 0);
  ce("room012", "room012", 0, 0);
  ce("room035", "room035", 0, 0);
  ce("008", "008", 0, 0);
  ce("room106", "room106", 0, 0);
  ce("pj", "roompj", 0, 0);
  ce("914", "914", 0, 0);
  ce("buttghost", "room2toilets", 0, 0);
  ce("toiletguard", "room2toilets", 1, 0);
  ce("room2pipes106", "room2pipes", rng.randInt(0, 3));
  ce("room2pit", "room2pit", 0, f2(0.4 + 0.4 * agg));
  ce("testroom", "testroom", 0);
  ce("room2tunnel", "room2tunnel", 0);
  ce("room2ccont", "room2ccont", 0);
  ce("gateaentrance", "gateaentrance", 0);
  ce("gatea", "gatea", 0);
  ce("exit1", "exit1", 0);
  ce("room205", "room205", 0);
  ce("room860", "room860", 0);
  ce("room966", "room966", 0);
  ce("room1123", "room1123", 0, 0);
  ce("room2tesla", "room2tesla_lcz", 0, 0.9);
  ce("room2tesla", "room2tesla_hcz", 0, 0.9);
  ce("room4tunnels", "room4tunnels", 0);
  ce("room_gw", "room2gw", 0, 1);
  ce("dimension1499", "dimension1499", 0);
  ce("room1162", "room1162", 0);
  ce("room2scps2", "room2scps2", 0);
  ce("room_gw", "room3gw", 0, 1);
  ce("room2sl", "room2sl", 0);
  ce("medibay", "medibay", 0);
  ce("room2shaft", "room2shaft", 0);
  ce("room1lifts", "room1lifts", 0);
  ce("room2gw_b", "room2gw_b", rng.randInt(0, 1));
  ce("096spawn", "room4pit", 0, f2(0.6 + 0.2 * agg));
  ce("096spawn", "room3pit", 0, f2(0.6 + 0.2 * agg));
  ce("096spawn", "room2pipes", 0, f2(0.4 + 0.2 * agg));
  ce("096spawn", "room2pit", 0, f2(0.5 + 0.2 * agg));
  ce("096spawn", "room3tunnel", 0, f2(0.6 + 0.2 * agg));
  ce("096spawn", "room4tunnels", 0, f2(0.7 + 0.2 * agg));
  ce("096spawn", "tunnel", 0, f2(0.6 + 0.2 * agg));
  ce("096spawn", "tunnel2", 0, f2(0.4 + 0.2 * agg));
  ce("096spawn", "room3z2", 0, f2(0.7 + 0.2 * agg));
  ce("room2pit", "room2_4", 0, f2(0.4 + 0.4 * agg));
  ce("room2offices035", "room2offices", 0);
  ce("room2pit106", "room2pit", 0, f2(0.07 + 0.1 * agg));
  ce("room1archive", "room1archive", 0, 1);
}

// scpcb-mapgen-main/src/generation/timeline.ts
function snapshotRoom(r) {
  return {
    gx: r.gx,
    gy: r.gy,
    x: r.x,
    z: r.z,
    shape: r.shape,
    zone: r.zone,
    name: r.name,
    angle: r.angle
  };
}
function snapshotRooms(rooms) {
  return rooms.map(snapshotRoom);
}

// scpcb-mapgen-main/src/generation/index.ts
function identifyGenericRooms(rng, grid, placed, onIdentify) {
  let forest;
  for (let i = 0; i < placed.length; i++) {
    const p = placed[i];
    let templateName = p.name;
    if (templateName === "" && p.zone > 0) {
      const t = selectTemplate(rng, p.zone, p.shape);
      templateName = t ? t.name : "";
      p.name = templateName;
    }
    const filled = consumeFiller(rng, templateName, grid, p.gx, p.gy);
    if (filled.forest) forest = filled.forest;
    if (filled.items.length) p.items = filled.items;
    const dm = doorsForRoom(templateName);
    if (dm?.length) p.doorMeta = dm;
    if (p.shape === ROOM2 && p.angle === null) {
      const horizontal = grid[p.gx - 1][p.gy] > 0 && grid[p.gx + 1][p.gy] > 0;
      const roll = rng.randInt(2);
      p.angle = horizontal ? roll === 1 ? 90 : 270 : roll === 1 ? 180 : 0;
    }
    onIdentify?.(placed, i);
  }
  return forest;
}
function generateMap(seed, mapSize = 18, introEnabled = false, opts = {}) {
  return generateMapFromNumber(BlitzRng.generateSeedNumber(seed), seed, mapSize, introEnabled, opts);
}
function generateMapFromNumber(seedNumber, seedLabel, mapSize = 18, introEnabled = false, opts = {}) {
  const rng = new BlitzRng(seedNumber);
  const onStep = opts.onStep;
  const emit = (step) => onStep?.(step);
  const carve = carveCorridors(rng, mapSize);
  const rooms = assignRooms(rng, carve);
  const placed = placeRooms(rooms, mapSize, mapSize, introEnabled, (p) => {
    emit({ phase: "place", room: snapshotRoom(p[p.length - 1]) });
  });
  const forest = identifyGenericRooms(rng, carve.grid, placed, (_p, index) => {
    emit({ phase: "identify", index, room: snapshotRoom(placed[index]) });
  });
  preventRoomOverlap(placed, void 0, (kind) => {
    emit({ phase: "overlap", kind, rooms: snapshotRooms(placed) });
  });
  const doors = createDoors(carve.grid, placed, mapSize, mapSize, rng);
  consumeLoadingRng(rng, placed, introEnabled);
  initEvents(rng, placed, opts.aggressiveNPCs ?? false);
  const tunnels = generateTunnels(seedNumber);
  return { seed: seedLabel, seedNumber, mapSize, grid: carve.grid, rooms: placed, doors, tunnels, forest };
}

// mapgen-entry.ts
function placed008(seed) {
  const rng = new BlitzRng(BlitzRng.generateSeedNumber(seed));
  const rooms = assignRooms(rng, carveCorridors(rng, 18));
  return placeRooms(rooms, 18, 18, false).some((room) => room.name === "008");
}
export {
  generateMap,
  placed008,
  residualOverlaps
};
