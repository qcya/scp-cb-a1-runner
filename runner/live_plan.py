"""Reconcile a seed route with the room crossings in this actual Steam game."""
from collections import defaultdict,deque
from heapq import heappop, heappush
from math import dist

AVOID_TRANSIT={'room049','room860','room2tunnel','room3storage','room2servers','lockroom2','lockroom3','room2gw','room2gw_b','room3gw','room2tesla','room2tesla_lcz','room2tesla_hcz'}


def room_neighbors(graph):
    neighbors = defaultdict(set)
    for way in graph.ways.values():
        for handle in way.neighbors:
            other = graph.ways.get(handle)
            if other and way.room != other.room:
                neighbors[way.room].add(other.room)
    return neighbors


def room_point(graph, room):
    name, (x, _, z) = graph.rooms[room]
    return {'room':name, 'gx':round(x/8), 'gy':round(z/8), 'x':x, 'z':z}


def plan_for_map(graph, original):
    if graph.seed!=original['seed']:raise ValueError('Live seed differs from planned seed')
    neighbors=room_neighbors(graph)
    try:
        for stage in original['stages']:
            hops=[graph.room(h) for h in stage['path']]
            if not all(b in neighbors[a] for a,b in zip(hops,hops[1:])):break
        else:return original
    except ValueError: pass

    here=next((r for r,(name,_) in graph.rooms.items() if name=='start'),None)
    if here is None:raise ValueError('Native graph lacks a start room')
    stages=[];total=0;level=1
    for stage in original['stages']:
        goal=stage['goal'];name=stage['room']
        if goal in ('pickup_key4','contain_008','pickup_key5'):level=max(level,2)
        if goal=='remote_off':level=3
        parent={here:None};queue=deque([here]);end=None
        while queue:
            cur=queue.popleft()
            if graph.rooms[cur][0]==name:end=cur;break
            for new in sorted(neighbors[cur],key=lambda r:(graph.rooms[r][1],graph.rooms[r][0])):
                kind,pos=graph.rooms[new]
                if new in parent or (kind in AVOID_TRANSIT and kind!=name):continue
                if level==1 and (kind=='checkpoint1' or pos[2]<13*8):continue
                if level==2 and (kind=='checkpoint2' or pos[2]<7*8):continue
                parent[new]=cur;queue.append(new)
        if end is None:
            if name=='008' and all(v[0]!='008' for v in graph.rooms.values()):continue
            raise ValueError(f'No real waypoint route from {graph.rooms[here][0]} to {name} for {goal}')
        hops=[];n=end
        while n is not None:hops.append(room_point(graph,n));n=parent[n]
        hops.reverse();count=len(hops)-1;total+=count
        stages.append(dict(stage,**room_point(graph,end),path=hops,crossings=count));here=end
    return dict(original,stages=stages,crossings=total,source='live Steam waypoints')

def plan_early_106(graph, standard, state):
    """Replace the surveillance trip only after seeing this game's actual sinkhole."""
    absent_008 = standard.get('require_absent_008',False)
    if (not absent_008 and graph.seed != 'QC000101010111H') or state.seed != graph.seed or state.graph_rev != graph.rev or standard['seed'] != graph.seed:
        raise ValueError('提前走 106 需要指定实测种子、本局地图和同一版本的房间图')
    if '106sinkhole' not in state.capabilities:
        raise ValueError('本局观察器不能读取 106sinkhole，请使用当前版本重新编译')
    stages = list(standard['stages'])
    if absent_008 and (any(name == '008' for name, _ in graph.rooms.values())
                       or any(event == '008' for _,event in state.room_events)):
        raise ValueError('此候选的实机房间图或事件含有 008，不能采用缺 008 的路线')
    if absent_008 and [s['goal'] for s in stages] != [
        'pickup_mask_key1','pickup_key2','refine_omni_mask','early_106',
        'remote_off','speak_079','remote_on','gate_a'
    ]:
        raise ValueError('缺 008 候选配置中的阶段次序有误')
    branch = 'early_106' if absent_008 else 'release_lcz'
    index = next((i for i, s in enumerate(stages) if s['goal'] == branch), -1)
    if index < 1 or index+1 >= len(stages) or stages[index-1]['goal'] != 'refine_omni_mask' or stages[index+1]['goal'] != ('remote_off' if absent_008 else 'contain_008'):
        raise ValueError('提前走 106 的前后路线阶段与当前模式不符')
    use_level_five = absent_008 and standard.get('access_card') == 'key5'
    use_914 = use_level_five and standard.get('card_source') == '914'
    if use_914:
        stages[index-1] = dict(stages[index-1],goal='refine_level5_mask')
    elif use_level_five:
        stages[index-1] = dict(stages[index-1],goal='refine_key2_mask')
        stages[index+1:index+1] = [
            {'room':'room049','goal':'pickup_key4','path':[]},
            {'room':'room2sroom','goal':'pickup_key5','path':[]},
        ]
    holes = {room for room, event in state.room_events if event == '106sinkhole'
             and room in graph.rooms and graph.rooms[room][0] in ('room3', 'room3_2', 'room4')
             and graph.rooms[room][1][2] >= 104}
    if not holes:
        raise ValueError('本局没有观察到轻收容区的原生 106sinkhole')
    tunnel = next((room for room, (kind, _) in graph.rooms.items() if kind == 'tunnel'), None)
    if tunnel is None:
        raise ValueError('本局房间图缺少原版口袋出口 tunnel')
    neighbors = room_neighbors(graph)
    statue_airlocks = {room for room,event in state.room_events if event=='lockroom173'}

    def shortest(start, destinations, minimum_z, forbidden, avoid_rooms=(), prefer_without=()):
        # The game exports the connected corridor and stair waypoints. A
        # doorway-to-doorway path scores the actual floor distance, including
        # vertical travel, rather than charging one unit per visited room.
        eligible = {room for room,(name,pos) in graph.rooms.items()
                    if pos[2]>=minimum_z and room not in avoid_rooms
                    and (room in destinations or (name not in forbidden and room not in holes))}
        eligible.add(start)
        origin = graph.rooms[start][1]
        costs, previous, queue = {}, {}, []
        for node, way in graph.ways.items():
            if way.room==start:
                price = dist(origin,way.pos)
                costs[node] = price
                heappush(queue,(price,way.pos,node))
        finish, finish_cost = None, float('inf')
        while queue:
            price, _, node = heappop(queue)
            if price!=costs[node] or price>=finish_cost:
                continue
            way = graph.ways[node]
            if way.room in destinations:
                total = price+dist(way.pos,graph.rooms[way.room][1])
                if total<finish_cost:
                    finish, finish_cost = node,total
            for link in way.neighbors:
                other = graph.ways.get(link)
                if other is None or other.room not in eligible:
                    continue
                distance = dist(way.pos,other.pos) + (.55 if other.door else 0)
                if other.room!=way.room:
                    label = graph.rooms[other.room][0]
                    if label.startswith('room2tesla'):
                        distance += 56
                    if label in prefer_without:
                        distance += 8*len(graph.rooms)
                candidate = price+distance
                if candidate<costs.get(link,float('inf')):
                    costs[link],previous[link] = candidate,node
                    heappush(queue,(candidate,other.pos,link))
        if finish is not None:
            route = []
            while finish is not None:
                room = graph.ways[finish].room
                if not route or room!=route[-1]:
                    route.append(room)
                finish = previous.get(finish)
            return [room_point(graph,room) for room in reversed(route)]
        raise ValueError('本局可通行的原生路点没有连通起点和目标')

    if absent_008:
        # Keep the ranked path if the original game's doors, rooms and sinkholes
        # agree. Rebuild a changed leg from the actual start of that leg.
        forbidden = (AVOID_TRANSIT - {'room2tesla','room2tesla_lcz','room2tesla_hcz'}) | {'room966','testroom'}
        here = graph.room(standard['spawn'])
        for i, stage in enumerate(stages):
            if i == index+1:
                here = tunnel
            destinations = holes if i == index else {r for r,(name,_) in graph.rooms.items()
                                                     if name.casefold() == stage['room'].casefold()}
            minimum_z = 104 if i <= index else 0
            banned = forbidden | ({'checkpoint1'} if i <= index or use_level_five else set())
            if use_level_five and i > index:
                # The west checkpoint via 966 and the straight passage by
                # 860 connect the original storage room to the A route.
                banned -= {'room966','room860'}
            prefer_without = {'room3servers2'} if (not use_level_five or use_914) and stage['goal']=='remote_off' else set()
            avoid_rooms = statue_airlocks if i == index else set()
            try:
                hops = [graph.room(p) for p in stage['path']]
            except ValueError:
                hops = []
            valid = (hops and hops[0] == here and hops[-1] in destinations
                     and all(b in neighbors[a] for a,b in zip(hops,hops[1:]))
                     and all(graph.rooms[r][0] not in banned and graph.rooms[r][1][2] >= minimum_z for r in hops)
                     and not any(graph.rooms[r][0] in prefer_without for r in hops)
                     and not any(r in holes or r in avoid_rooms for r in hops[:-1]))
            try:
                path = shortest(here,destinations,minimum_z,banned,avoid_rooms,prefer_without)
            except ValueError:
                if not valid:
                    raise
                path = [room_point(graph,r) for r in hops]
            added = dict(stage,**path[-1],path=path,crossings=len(path)-1)
            if use_level_five and stage['goal']=='pickup_key5':
                exits = []
                for neighbor in sorted(neighbors[here],key=lambda r:graph.rooms[r][1]):
                    if graph.rooms[neighbor][0] in banned:
                        continue
                    try:
                        onward = shortest(neighbor,destinations,minimum_z,banned,avoid_rooms | {here})
                    except ValueError:
                        continue
                    exits.append([room_point(graph,here),*onward])
                if exits:
                    added['elevator_exits'] = exits
            here = graph.room(path[-1])
            stages[i] = added
            if i == index:
                stages[i]['exit'] = room_point(graph,tunnel)
        return dict(standard, source='live Steam waypoints and native SCP-106 events',
                    native_008_absent=True, stages=stages,crossings=sum(s['crossings'] for s in stages))

    incoming = shortest(graph.room(stages[index-1]), holes, 104, AVOID_TRANSIT | {'checkpoint1'})
    outgoing = shortest(tunnel, {graph.room(stages[index+1])}, 56, AVOID_TRANSIT | {'checkpoint2'})
    stages[index] = dict(incoming[-1], goal='early_106', path=incoming, crossings=len(incoming)-1,
                         exit=room_point(graph, tunnel))
    stages[index+1] = dict(stages[index+1], path=outgoing, crossings=len(outgoing)-1)
    return dict(standard, strategy='early_106', stages=stages,
                crossings=sum(stage['crossings'] for stage in stages))
