"""Reconcile a seed route with the room crossings in this actual Steam game."""
from collections import defaultdict,deque
from navigation import flat

AVOID_TRANSIT={'room049','room860','room2tunnel','room3storage','room2servers','lockroom2','lockroom3','room2gw','room2gw_b','room3gw','room2tesla','room2tesla_lcz','room2tesla_hcz'}


def plan_for_map(graph, original):
    if graph.seed!=original['seed']:raise ValueError('Live seed differs from planned seed')
    neighbors=defaultdict(set)
    for way in graph.ways.values():
        for handle in way.neighbors:
            other=graph.ways.get(handle)
            if other and way.room!=other.room: neighbors[way.room].add(other.room)
    try:
        for stage in original['stages']:
            hops=[graph.room(h) for h in stage['path']]
            if not all(b in neighbors[a] for a,b in zip(hops,hops[1:])):break
        else:return original
    except ValueError: pass

    def point(r):
        name,pos=graph.rooms[r];x,z=pos[0],pos[2]
        return {'room':name,'gx':round(x/8),'gy':round(z/8),'x':x,'z':z}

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
        while n is not None:hops.append(point(n));n=parent[n]
        hops.reverse();count=len(hops)-1;total+=count
        stages.append(dict(stage,**point(end),path=hops,crossings=count));here=end
    return dict(original,stages=stages,crossings=total,source='live Steam waypoints')
