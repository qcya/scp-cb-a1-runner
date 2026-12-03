"""Read completed 1.3.11 telemetry and plan over the game's actual NPC waypoints."""
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import combinations
from math import dist, hypot
from pathlib import Path


def rows(path: Path, header: str):
    try:
        body = path.read_bytes()
    except OSError:
        return None
    if not body.endswith(b'\n'):
        return None
    records = [line.split('\t') for line in body.decode('latin-1').splitlines()]
    if len(records) < 2 or records[0][0] != header or records[-1][:2] != ['end', records[0][1]]:
        return None
    return records


def xyz(record, start=0):
    return tuple(float(elem) for elem in record[start:start+3])


def flat(a, b):
    return hypot(a[0]-b[0], a[2]-b[2])


def basement_zombies(state):
    if getattr(state,'room','')!='room049' or state.pos[1]>-8:
        return ()
    return tuple(pos for kind,pos,phase,idle,_ in state.npcs
                 if kind==11 and not idle and phase in (1,2,3) and abs(state.pos[1]-pos[1])<1.2)


def segment_clearance(start, end, obstacle):
    dx, dz = end[0]-start[0], end[2]-start[2]
    squared = dx*dx + dz*dz
    if squared == 0:
        return flat(start,obstacle)
    progress = ((obstacle[0]-start[0])*dx+(obstacle[2]-start[2])*dz)/squared
    t = max(0., min(1.,progress))
    return hypot(start[0]+t*dx-obstacle[0], start[2]+t*dz-obstacle[2])


def metric(a, b):
    return hypot(flat(a, b), 1.55*(a[1]-b[1]))


@dataclass(frozen=True)
class HallwayTurn:
    """A finite curve whose ends are tangent to the two straight corridors."""
    corner: tuple
    entry: tuple
    exit: tuple

    @staticmethod
    def taper(t):
        # Quintic Bezier weights for the incoming direction. The first three
        # control points are equally spaced along the entry ray. The exit uses
        # the reflected weights. Curvature is zero where we join the straights.
        u = 1-t
        return u**3 * (u*u + 3.75*t*u + 5*t*t)

    @staticmethod
    def slope(t):
        u = 1-t
        return 1.25*u**2 * (u*u + 4*t*u + 12*t*t)

    def point(self, t):
        before, after = self.taper(t), self.taper(1-t)
        return (self.corner[0] - before*self.entry[0] + after*self.exit[0],
                self.corner[1],
                self.corner[2] - before*self.entry[1] + after*self.exit[1])

    def tangent(self, t):
        before, after = self.slope(t), self.slope(1-t)
        return (before*self.entry[0] + after*self.exit[0],
                before*self.entry[1] + after*self.exit[1])

    def progress(self, pos):
        # Project onto the sum of the two equal-length rays. This coordinate
        # increases through the whole bend, so it can be inverted by bisection.
        dx, dz = (a+b for a,b in zip(self.entry,self.exit))
        target = (pos[0]-self.corner[0])*dx + (pos[2]-self.corner[2])*dz
        lower, upper = 0.0, 1.0
        for _ in range(10):
            t = (lower+upper)/2
            x, _, z = self.point(t)
            if (x-self.corner[0])*dx + (z-self.corner[2])*dz < target:
                lower = t
            else:
                upper = t
        return (lower+upper)/2


@dataclass
class Way:
    room: int
    door: int
    pos: tuple
    neighbors: list


class Graph:
    def __init__(self, records):
        self.rev = int(records[0][1])
        self.seed = records[0][2]
        self.rooms, self.ways = {}, {}
        for row in records[1:-1]:
            if row[0] == 'room':
                self.rooms[int(row[1])] = row[2], xyz(row, 3)
            elif row[0] == 'way':
                self.ways[int(row[1])] = Way(int(row[2]), int(row[3]), xyz(row, 4), list(map(int,row[7:])))

        self.reader_crossings = {}
        for door_node, door in self.ways.items():
            if not door.door:
                continue
            for left, right in combinations(door.neighbors, 2):
                if left not in self.ways or right not in self.ways:
                    continue
                a, b = self.ways[left], self.ways[right]
                if right not in a.neighbors and left not in b.neighbors:
                    continue
                # Some NPC links run straight across the closed door, beside a
                # second available link through its own interaction waypoint.
                if self.crosses_door(a.pos, b.pos, door.pos):
                    if right in a.neighbors and door_node in a.neighbors:
                        self.reader_crossings[left, right] = door.door
                    if left in b.neighbors and door_node in b.neighbors:
                        self.reader_crossings[right, left] = door.door

    @staticmethod
    def crosses_door(start, end, door):
        dx, dy, dz = (b-a for a, b in zip(start, end))
        length_squared = dx*dx + dz*dz
        if length_squared < .09:
            return False
        along = ((door[0]-start[0])*dx + (door[2]-start[2])*dz) / length_squared
        if not .06 < along < .94 or abs(start[1]+along*dy-door[1]) >= .85:
            return False
        return hypot(start[0]+along*dx-door[0], start[2]+along*dz-door[2]) < .38

    def room(self, stage):
        matching = [r for r, (label, _) in self.rooms.items() if label.casefold() == stage['room'].casefold()]
        if not matching:
            raise ValueError(f"Room {stage['room']} was not generated in the live map")
        target = stage.get('gx', 0)*8, 0, stage.get('gy', 0)*8
        closest = min(matching, key=lambda r: flat(self.rooms[r][1],target))
        if flat(self.rooms[closest][1], target) > .5:
            raise ValueError(f"Live {stage['room']} is missing at scan location {target}")
        return closest

    def route_after_pocket(self, state, destination):
        """Rejoin the objective from the native pocket exit in this game."""
        from collections import deque
        from live_plan import AVOID_TRANSIT, room_neighbors

        tunnel = next((room for room, (name, _) in self.rooms.items() if name == 'tunnel'), None)
        if tunnel is None or state.room_id != tunnel:
            raise ValueError('口袋出口与本局的第一条重收容区隧道不符')
        exclusions = set(AVOID_TRANSIT)
        if any(name == '008' for name, _ in self.rooms.values()) and state.events.get('008', (0,))[0] != 2:
            exclusions.add('checkpoint2')
        if state.events.get('room2sl', (0, 0, 0))[2] != 0:
            exclusions.add('checkpoint1')
        neighbors = room_neighbors(self)
        # The short western route crosses two readers and a narrow stair
        # hairpin. A longer open passage lets a player escape a pursuing 106.
        for forbidden in (exclusions | {'room966', 'testroom'}, exclusions):
            previous = {tunnel: None}
            queue = deque([tunnel])
            while queue:
                here = queue.popleft()
                if here == destination:
                    path = []
                    while here is not None:
                        path.append(here)
                        here = previous[here]
                    return path[::-1]
                for other in sorted(neighbors[here], key=lambda r: self.rooms[r][1]):
                    if other in previous or self.rooms[other][0] in forbidden and other!=destination:
                        continue
                    previous[other] = here
                    queue.append(other)
        raise ValueError('当前门禁状态下，没有从真实口袋出口返回目标的已知路线')

    def path(self, state, target, room, blocked, allowed_rooms=None):
        # Prefer a graph entry that the player can actually see, avoiding the
        # opposite side of a wall and nodes on a different floor.
        entries = [i for i in state.visible if i in self.ways
                   and abs(self.ways[i].pos[1]-state.pos[1]) < 1.15 and i not in blocked
                   and (allowed_rooms is None or self.ways[i].room in allowed_rooms)]
        if not entries:
            entries = sorted((i for i,w in self.ways.items() if w.room == state.room_id and i not in blocked),
                             key=lambda i: metric(state.pos,self.ways[i].pos))[:1]
        goals = [i for i,w in self.ways.items() if w.room == room and i not in blocked]
        if not entries or not goals:
            return []
        goals = sorted(goals,key=lambda i: metric(target,self.ways[i].pos))
        best_goal = metric(target,self.ways[goals[0]].pos)
        candidates = {i for i in goals[:8] if metric(target,self.ways[i].pos) < best_goal+1.1}
        zombies = basement_zombies(state)

        def obstacle_cost(start, end):
            return sum(15*max(0,1.6-segment_clearance(start,end,zombie))
                       for zombie in zombies if flat(end,zombie)<flat(start,zombie)+.15)

        queue = []
        cost, prev = {}, {}
        for i in entries:
            end = self.ways[i].pos
            cost[i] = metric(state.pos,end) + obstacle_cost(state.pos,end)
            heappush(queue,(cost[i],i))
        found, total = None, float('inf')
        while queue:
            price, i = heappop(queue)
            if price != cost[i] or price >= total:
                continue
            w = self.ways[i]
            if i in candidates:
                expense = price + metric(w.pos,target)
                if expense < total:
                    found,total = i,expense
            for j in w.neighbors:
                if j not in self.ways or j in blocked:
                    continue
                crossing = state.doors.get(self.reader_crossings.get((i,j)))
                if crossing and not crossing.open:
                    # A direct NPC link can pass through the shut panel. Route
                    # through its interaction waypoint even for ordinary doors.
                    continue
                dw = self.ways[j]
                if allowed_rooms is not None and dw.room not in allowed_rooms:
                    continue
                door = state.doors.get(dw.door)
                if door and not door.open and not state.can_use(door):
                    continue
                new = price + dist(w.pos,dw.pos) + (0.85 if dw.door else 0) + obstacle_cost(w.pos,dw.pos)
                if new < cost.get(j,float('inf')):
                    prev[j],cost[j] = i,new
                    heappush(queue,(new,j))
        route = []
        while found is not None:
            route.append(found)
            found=prev.get(found)
        return route[::-1]


@dataclass
class Door:
    pos: tuple
    open: bool
    swing: float
    locked: bool
    card: int
    elevator: int
    room: int
    code: bool


class State:
    def __init__(self, records):
        self.sequence,self.seed,self.graph_rev = int(records[0][1]),records[0][2],int(records[0][3])
        self.inv,self.doors,self.items,self.roomdoors,self.targets = {},{},{},{},{}
        self.buttons,self.events = defaultdict(dict),{}
        self.visible,self.npcs,self.item_los,self.room_events = set(),[],set(),{}
        self.display,self.input_keys,self.contacts = None,None,[]
        self.capabilities = set()
        self.one_life_invalid = None
        self.inv_count = 0
        self.last_hit_age_ms = None
        self.hazmat = None
        self.injuries,self.bloodloss = 0.,0.
        self.scp106,self.scp106_pos = None,None
        self.statue = None
        self.graphics,self.tick = None,None
        for u in records[1:-1]:
            kind = u[0]
            if kind=='capability':
                self.capabilities.add(u[1])
            elif kind=='one_life_invalid':
                self.one_life_invalid = u[1]
            elif kind=='player':
                self.pos,self.yaw,self.pitch,self.room_id,self.room,self.eye = xyz(u,1),float(u[4]),float(u[5]),int(u[6]),u[7],xyz(u,8)
            elif kind=='status':
                self.stamina,self.blink,self.kill=map(float,u[1:4])
                self.ending,self.inv_open,self.selected=u[4],int(u[5]),u[6]
                self.remote,self.mask,self.contained,self.menu,self.god,self.noclip,self.playable,self.grab,self.crouch=map(int,u[7:16])
                self.sens,self.invert = float(u[16]),int(u[17])
            elif kind=='hazmat':
                self.hazmat = int(u[1])
            elif kind=='health':
                self.injuries,self.bloodloss = float(u[1]),float(u[2])
            elif kind=='graphics':
                self.graphics = dict(log_only=bool(int(u[1])), gamma=float(u[2]),
                                     applied_gamma=float(u[3]), secondary_lights=float(u[4]),
                                     world_draws=int(u[5]))
                self.tick = int(u[6])
                if len(u)>7:
                    self.graphics['mask_vignette_frames'] = int(u[7])
                if len(u)>9:
                    self.graphics['underground_gamma_frames'] = int(u[8])
                    self.graphics['surface_gamma_frames'] = int(u[9])
            elif kind=='scp106':
                self.scp106 = float(u[1]), bool(int(u[2])), bool(int(u[3]))
                if len(u)>=7:
                    self.scp106_pos = xyz(u,4)
            elif kind=='statue':
                if not int(u[4]):
                    self.statue = xyz(u,1)
            elif kind=='last_hit_age_ms':
                self.last_hit_age_ms=int(u[1])
            elif kind=='closest':
                self.closest_item,self.closest_door,self.closest_button = map(int,u[1:4])
            elif kind=='display':
                self.display=tuple(map(int,u[1:3]))
            elif kind=='input':
                self.input_keys=dict(zip(('w','a','s','d','shift','mouse'),map(int,u[1:7])))
            elif kind=='contact':
                self.contacts.append((int(u[1]),xyz(u,2),xyz(u,5)))
            elif kind=='inv':
                self.inv[u[2]] = int(u[1])
                self.inv_count += 1
            elif kind=='door':
                self.doors[int(u[1])] = Door(xyz(u,2),bool(int(u[5])),float(u[6]),bool(int(u[7])),int(u[8]),int(u[9]),int(u[10]),bool(int(u[11])))
            elif kind=='button':
                self.buttons[int(u[1])][int(u[2])] = xyz(u,3)
            elif kind=='roomdoor':
                self.roomdoors[int(u[1])] = int(u[2])
            elif kind=='event':
                self.events[u[1]] = tuple(map(float,u[3:6]))
                self.room_events[(int(u[2]),u[1])] = self.events[u[1]]
            elif kind=='visible':
                self.visible.add(int(u[1]))
            elif kind=='item':
                self.items[int(u[1])] = u[2], xyz(u,3)
                if len(u)>6 and int(u[6]):
                    self.item_los.add(int(u[1]))
            elif kind=='target':
                self.targets[u[1]] = (xyz(u,2),float(u[5]),float(u[6]),bool(int(u[7])),int(u[8]))
            elif kind=='npc':
                self.npcs.append((int(u[1]),xyz(u,2),float(u[5]),float(u[6]),len(u)>7 and bool(int(u[7]))))

    def tool(self, door):
        if door.card<0:
            return {-1:'hand',-2:'hand2'}.get(door.card)
        choices=[name for name in self.inv if name=='keyomni' or name.startswith('key') and name[3:].isdigit() and int(name[3:])>=door.card]
        return min(choices) if choices else None

    def can_use(self, door):
        return bool(door.open or door.elevator or (not door.locked and not door.code and (not door.card or self.tool(door) in self.inv)))
