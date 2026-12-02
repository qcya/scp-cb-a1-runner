"""Reconcile a seed route with the room crossings in this actual Steam game."""
from collections import defaultdict,deque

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
    if graph.seed != 'QC000101010111H' or state.seed != graph.seed or state.graph_rev != graph.rev or standard['seed'] != graph.seed:
        raise ValueError('提前走 106 需要指定实测种子、本局地图和同一版本的房间图')
    if '106sinkhole' not in state.capabilities:
        raise ValueError('本局观察器不能读取 106sinkhole，请使用当前版本重新编译')
    stages = list(standard['stages'])
    index = next((i for i, s in enumerate(stages) if s['goal'] == 'release_lcz'), -1)
    if index < 1 or index+1 >= len(stages) or stages[index-1]['goal'] != 'refine_omni_mask' or stages[index+1]['goal'] != 'contain_008':
        raise ValueError('提前走 106 需要原路线依次经过 914、解除封锁和 008')
    holes = {room for room, event in state.room_events if event == '106sinkhole'
             and room in graph.rooms and graph.rooms[room][0] in ('room3', 'room3_2', 'room4')
             and graph.rooms[room][1][2] >= 104}
    if not holes:
        raise ValueError('本局没有观察到轻收容区的原生 106sinkhole')
    tunnel = next((room for room, (kind, _) in graph.rooms.items() if kind == 'tunnel'), None)
    if tunnel is None:
        raise ValueError('本局房间图缺少原版口袋出口 tunnel')
    neighbors = room_neighbors(graph)

    def shortest(start, destinations, minimum_z, forbidden):
        previous = {start: None}
        queue = deque([start])
        while queue:
            room = queue.popleft()
            if room in destinations:
                path = []
                while room is not None:
                    path.append(room_point(graph, room))
                    room = previous[room]
                return path[::-1]
            for other in sorted(neighbors[room], key=lambda r: graph.rooms[r][1]):
                name, pos = graph.rooms[other]
                if other in previous or pos[2] < minimum_z or name in forbidden:
                    continue
                previous[other] = room
                queue.append(other)
        raise ValueError('实机路点没有连通提前走 106 所需的房间')

    incoming = shortest(graph.room(stages[index-1]), holes, 104, AVOID_TRANSIT | {'checkpoint1'})
    outgoing = shortest(tunnel, {graph.room(stages[index+1])}, 56, AVOID_TRANSIT | {'checkpoint2'})
    stages[index] = dict(incoming[-1], goal='early_106', path=incoming, crossings=len(incoming)-1,
                         exit=room_point(graph, tunnel))
    stages[index+1] = dict(stages[index+1], path=outgoing, crossings=len(outgoing)-1)
    return dict(standard, strategy='early_106', stages=stages,
                crossings=sum(stage['crossings'] for stage in stages))
