"""Drive a running SCP-CB 1.3.11 filming build with real Windows inputs."""
import argparse
import ctypes
import configparser
import json
import math
import sys
import time
from collections import deque
from pathlib import Path

from navigation import Graph, HallwayTurn, State, basement_zombies, flat, metric, rows, segment_clearance
from win_input import WinInput


HALLWAYS = {
    'room2', 'room2_2', 'room2c', 'room2c2',
    'room2z2', 'room2cz2', 'room2z3', 'room2cz3',
    'room3', 'room3_2', 'room3z2', 'room3z3',
    'room4', 'room4info', 'room4z2', 'room4z3',
}


def clamp(value, lower, upper):
    return min(upper,max(lower,value))


class RefinementMiss(Exception):
    """The original 914 refinement did not produce a usable access card."""


class PocketRouteMiss(Exception):
    """The random side chamber has no stock exit to this seed's native route."""


def can_probe_look(s):
    dressing = getattr(s,'selected','') in ('hazmatsuit','hazmatsuit2','hazmatsuit3','vest','finevest','veryfinevest')
    return s.playable and not (s.menu or s.inv_open or s.ending or s.kill < 0 or getattr(s,'grab',0) or dressing)


class Pilot:
    def __init__(self, io, game, graph, write):
        self.io,self.game,self.graph,self.write = io,game,graph,write
        self.route,self.route_key,self.blocked = deque(),None,{}
        self.stationary_at,self.stationary_since,self.last_click = None,time.monotonic(),0
        self.detail = ''
        self.phase = ''
        self.remember = {}
        self.stage_time = time.monotonic()
        self.last_path_at = 0
        self.stall_window = max(4.6, getattr(io, "frame_timeout", 0)*4)
        self.last_stand = 0
        self.last_blink = 0
        self.allowed_rooms = None
        self.leg = None
        self.intent_target = None
        self.fast = False
        self.keep_sprint = False
        self.single_card_914 = False
        self.next_burst = (0,0,False)

    def stop(self):
        self.io.set_keys(['sprint'] if self.keep_sprint else [])

    def burst(self, kind, target, opened=False):
        if self.fast:
            self.next_burst = kind,target,opened
            return True
        return False

    def direction_keys(self,yaw):
        keys=[]
        if abs(yaw)<67.5:
            keys.append('forward')
        elif abs(yaw)>112.5:
            keys.append('back')
        if 22.5<abs(yaw)<157.5:
            keys.append('left' if yaw>0 else 'right')
        return keys

    def reset(self):
        self.route.clear()
        self.route_key=None
        self.blocked.clear()
        self.phase=''
        self.remember={}
        self.allowed_rooms=None
        self.leg=None
        self.intent_target=None
        self.stationary_at=None
        self.stage_time=time.monotonic()

    def aim(self,s,p,level=False,*,tracking=False):
        dx,dz = p[0]-s.eye[0],p[2]-s.eye[2]
        yaw=math.degrees(math.atan2(-dx,dz))
        pitch=0.0 if level else clamp(-math.degrees(math.atan2(p[1]-s.eye[1],math.hypot(dx,dz))),-69,69)
        dyaw=(yaw-s.yaw+180)%360-180
        dpitch=pitch-s.pitch
        gain=max(.08,(s.sens+.6)*.30)
        limit = (32 if tracking else 47) if self.fast else (64 if tracking else 95)
        steering = .38 if self.fast else .48
        turn_limit = 84 if self.fast and level and not tracking and abs(dyaw)>60 else limit
        mx=round(clamp(-steering*dyaw/gain,-turn_limit,turn_limit))
        my_limit = limit if self.fast else 65
        my=round(clamp(steering*dpitch/gain,-my_limit,my_limit))*(-1 if s.invert else 1)
        if hasattr(s, 'sequence'):
            gameplay = can_probe_look(s)
            change = self.io.observe_look(s.sequence,s.yaw,s.pitch,mx,my,gameplay,s.invert)
            if change is True and self.write:
                method = 'GetCursorPos/SetCursorPos' if self.io.use_cursor_steps else 'SendInput'
                self.write('mouse_transport', method=method, sequence=s.sequence)
            elif isinstance(change,str) and self.write:
                self.write('mouse_axis', axis=change, sequence=s.sequence)
        if mx or my:
            if not self.fast and not tracking and max(abs(mx),abs(my))>=9:
                self.io.look(mx,my,duration=.070)
            else:
                self.io.mouse_move(mx,my)
        return dyaw,dpitch

    def walk(self,s,p,sprint=True,*,corner=False,look_at=None,watch_statue=True):
        if sprint and s.crouch and time.monotonic() - self.last_stand > .55:
            # Stock crouch toggles and automatically disables sprint. A low
            # pickup must not leave the rest of the route in crouch mode.
            self.last_stand = time.monotonic()
            self.io.tap('crouch')
        statue = self.testroom_statue(s) if watch_statue else None
        nearby = [(n,q) for n,q,state,idle,visible in s.npcs
                  if not idle and visible and abs(q[1]-s.pos[1])<2.4 and flat(s.pos,q)<6]
        if statue is None and watch_statue:
            statue = next((q for n,q in nearby if n==1), None)
        if self.fast and watch_statue and s.room in ('room012','room1162','room2pipes2','room4pit'):
            known = getattr(s,'statue',None)
            reach, height = (12.5,2.4) if s.room=='room012' else (7.5,.65)
            if known and abs(known[1]-s.pos[1])<height and flat(s.pos,known)<reach:
                statue = known
        if self.fast and watch_statue and s.room=='room2ccont':
            known = getattr(s,'statue',None)
            hall_limit = self.graph.rooms[s.room_id][1][2]+4.08
            if known and abs(known[1]-s.pos[1])<.6:
                nearby_upper = s.pos[1]>3.4 and flat(s.pos,known)<4.5
                lower_corridor = (s.pos[1]<.65 and known[2]<hall_limit and .8<known[2]-s.pos[2]<8
                                  and abs(known[0]-s.pos[0])<1.7)
                if nearby_upper or lower_corridor:
                    statue = known
        if self.fast and watch_statue and self.remember.get('closet_retreat'):
            center = self.remember['closet_retreat']
            if s.room not in ('room2closets','room3_2') or flat(s.pos,center)>9.5:
                self.remember.pop('closet_retreat',None)
            else:
                statue = next((q for kind,q,_,idle,_ in s.npcs
                               if kind==1 and not idle and abs(q[1]-s.pos[1])<2.4 and flat(q,s.pos)<5),None)
        if self.fast and self.remember.get('save_closet_sprint') and not self.remember.get('closet_retreat'):
            sprint = False
        if (self.keep_sprint and statue is None and s.room!='room4pit'
                and s.room in (HALLWAYS | {'room2ccont'})):
            old_man = next((q for kind,q,state,idle,_ in s.npcs
                            if kind==2 and state < -10 and not idle
                            and abs(q[1]-s.pos[1])<1.1 and flat(q,s.pos)<3.2),None)
            distance = flat(s.pos,p)
            if old_man and distance>.8:
                ux,uz = (p[0]-s.pos[0])/distance,(p[2]-s.pos[2])/distance
                dx,dz = old_man[0]-s.pos[0],old_man[2]-s.pos[2]
                ahead,side = ux*dx+uz*dz,ux*dz-uz*dx
                if .1<ahead<1.8 and abs(side)<.55:
                    offset = math.copysign(.68,side)
                    p = old_man[0]+uz*offset,s.pos[1],old_man[2]-ux*offset
        if statue is not None or look_at is not None:
            # Choose movement independently of the fixed statue or door gaze.
            if statue is not None:
                gaze = statue[0],statue[1]+.5,statue[2]
                if self.fast and abs(statue[1]-s.pos[1])<.65:
                    self.aim(s,gaze,level=True)
                else:
                    self.aim(s,gaze)
                dx,dz = p[0]-s.pos[0],p[2]-s.pos[2]
                width = math.hypot(dx,dz)
                if (self.fast or look_at is None) and width>.8 and abs(statue[1]-s.pos[1])<.48:
                    ux,uz = dx/width,dz/width
                    sx,sz = statue[0]-s.pos[0],statue[2]-s.pos[2]
                    ahead,side = ux*sx+uz*sz,ux*sz-uz*sx
                    if .05<ahead<1.2 and abs(side)<.55:
                        # Give the statue's collider room while keeping the
                        # camera fixed on it. Go past on the side already open.
                        away = math.copysign(.73,side if abs(side)>.08 else 1)
                        p = (statue[0]+uz*away,s.pos[1],statue[2]-ux*away)
            else:
                self.aim(s,look_at,True)
            wanted=math.degrees(math.atan2(s.pos[0]-p[0],p[2]-s.pos[2]))
            angle=(wanted-s.yaw+180)%360-180
            keys=[]
            if abs(angle)<66:
                keys.append('forward')
            elif abs(angle)>114:
                keys.append('back')
            if 24<abs(angle)<156:
                keys.append('left' if angle>0 else 'right')
            distance = flat(s.pos,p)
            pulling_away = statue is not None and flat(p,statue)>flat(s.pos,statue)+.12
            sprinting = (self.fast and distance>.36
                         or statue is not None and (distance>1.1 or pulling_away and distance>.40)
                         or corner and statue is None and 'forward' in keys and distance>.35)
            if self.keep_sprint or (keys and sprint and sprinting and getattr(s,'stamina',0)>(2.2 if self.fast else 12)):
                keys.append('sprint')
            self.io.set_keys(keys)
            return
        if any(n==9 for n,q in nearby):
            # A lowered view avoids the face while following the waypoint heading.
            sight=(p[0],s.eye[1]-1.25*flat(s.pos,p),p[2])
            yaw,_=self.aim(s,sight)
        else:
            yaw,_=self.aim(s,p,True)
        if (0<s.blink<95 and s.room!='room2testroom2' and (not self.fast or s.room!='room3servers2')
                and not self.statue_in_sight(s) and time.monotonic()-self.last_blink>2.2):
            self.last_blink=time.monotonic()
            self.io.tap('blink')
        if self.fast:
            keys=self.direction_keys(yaw)
            if self.keep_sprint or (sprint and keys and s.stamina>2.2 and flat(s.pos,p)>.42):
                keys.append('sprint')
            self.io.set_keys(keys)
            return
        keys=[]
        turn = abs(yaw)
        if turn<65:
            keys.append('forward')
            distance = flat(s.pos,p)
            fleeing_106 = s.room == 'room966' and any(
                kind == 2 and not idle and state <= -10 and math.dist(s.pos, pos) < 5
                for kind, pos, state, idle, _ in s.npcs)
            enhanced_run = sprint and s.room in HALLWAYS and getattr(s,'mask',0)==2 and turn<54 and distance>.35
            if s.stamina>12 and (enhanced_run or turn<22 and (sprint and distance>.9 or fleeing_106 and distance>.47)):
                keys.append('sprint')
        if corner and not nearby and 28 <= turn <= 92:
            keys.append('left' if yaw > 0 else 'right')
        self.io.set_keys(keys)

    def testroom_statue(self, s):
        active, visible = next(((pos,visible) for kind,pos,state,idle,visible in s.npcs
                                if kind==1 and not idle and (not self.fast or abs(pos[1]-s.pos[1])<2.4)),
                               (None,False))
        if s.room == 'room2testroom2' and 'key2' in s.inv and active is not None:
            self.remember['testroom_exit_watch'] = True
        if not self.remember.get('testroom_exit_watch'):
            return None
        barrier = self.remember.get('testroom_barrier')
        if active is None:
            # The native observer lists every NPC within 15 world units. An
            # absent statue can also have become idle in a scripted event.
            self.remember.pop('testroom_exit_watch', None)
            return None
        if barrier:
            door_id, axis, sign = barrier
            door = s.doors.get(door_id)
            if (door and not door.open and (door.swing < 70 if self.fast else door.swing <= 0)
                    and (s.pos[axis]-door.pos[axis])*sign > .20
                    and (active[axis]-door.pos[axis])*sign < -.20):
                return None
        if self.fast and s.room!='room2testroom2' and flat(s.pos,active)>(6 if visible else 4):
            return None
        if self.fast and s.room=='914' and not visible:
            return None
        return active

    def watch_corridor(self, s, next_room):
        npc = next(((pos,visible) for kind,pos,state,idle,visible in s.npcs
                    if kind==1 and not idle and abs(pos[1]-s.pos[1])<2.4), None)
        origin = self.graph.rooms[s.room_id][1]
        destination = self.graph.rooms[next_room][1]
        axis = 0 if abs(origin[0]-destination[0]) > abs(origin[2]-destination[2]) else 2
        along = 2-axis
        sign = math.copysign(1,destination[axis]-origin[axis])
        midpoint = tuple((v+w)/2 for v,w in zip(origin,destination))
        door_id = next((i for i,d in s.doors.items() if flat(midpoint,d.pos)<.12
                        and abs(d.pos[1]-s.pos[1])<.85), None)
        door = s.doors.get(door_id)
        if npc and npc[1] and math.dist(s.pos,npc[0])<10:
            self.remember['testroom_exit_watch'] = True
        if not door or not door.open:
            return False
        progress = sign*(s.pos[axis]-door.pos[axis])
        if not -1.6 < progress < .32 or abs(s.pos[along]-door.pos[along])>1.0:
            return False
        # At the native room2scps threshold the jamb occluded the camera ray
        # even though the awake statue was within two metres beyond the door.
        if npc and sign*(npc[0][axis]-door.pos[axis])>0 and flat(door.pos,npc[0])<3.0:
            self.remember['testroom_exit_watch'] = True
        watching = self.remember.get('testroom_exit_watch') and self.testroom_statue(s) is not None
        ordinary_hallway = (not getattr(door,'card',0)
                            and self.graph.rooms[s.room_id][0] in (HALLWAYS | {'start'})
                            and self.graph.rooms[next_room][0] in HALLWAYS)
        if self.fast and not getattr(door,'card',0):
            ordinary_hallway |= bool({'room2testroom2','room2closets'} & {
                s.room,self.graph.rooms[next_room][0]})
        if door.swing < 70 or (not watching and not ordinary_hallway and progress < -.45):
            return False
        if ordinary_hallway and not watching and self.leg and next_room in self.leg:
            index = self.leg.index(next_room)+1
            if index < len(self.leg):
                onward = self.graph.rooms[self.leg[index]][1]
                sideways = onward[along]-destination[along]
                if abs(sideways)>1 and abs(onward[axis]-destination[axis])<.5:
                    self.remember['door_exit_turn'] = door_id,math.copysign(.28,sideways)
        self.remember['crossing_doorway'] = (door_id,axis,sign)
        return self.cross_open_door(s)

    def wait_for_gate_patrol(self,s,next_room):
        next_name = self.graph.rooms[next_room][0]
        if self.fast and s.room=='room2ccont' and next_name=='room3servers2':
            server = self.graph.rooms[next_room][1]
            # The lower patrol can shoot across both sides of the server room.
            # Stay on the protected upper floor until the approach is clear.
            patrol_approaching = any(
                kind==8 and state!=2 and (
                    -3.2<pos[1]-server[1]<-.8 and abs(pos[2]-server[2])<4.8 and abs(pos[0]-server[0])<4.3
                    or -.8<pos[1]-server[1]<3.6 and 3.1<pos[0]-server[0]<12.0 and -7.2<pos[2]-server[2]<2.5
                )
                for kind,pos,state,_,_ in s.npcs)
            if patrol_approaching:
                self.remember['last_lower_patrol'] = s.tick
            if s.pos[1]>2.1 and s.tick-self.remember.get('last_lower_patrol',-1000)<55:
                self.detail = 'waiting on the upper control floor for the lower patrol'
                self.stop()
                return True
        if s.room!='room3servers2' or self.graph.rooms[next_room][0]!='room2z3' or s.pos[1]<0:
            return False
        a,b = self.graph.rooms[s.room_id][1],self.graph.rooms[next_room][1]
        axis = max((0,2),key=lambda i:abs(a[i]-b[i]))
        along = 2-axis
        sign = math.copysign(1,b[axis]-a[axis])
        doorway = tuple((u+v)/2 for u,v in zip(a,b))
        to_door = flat(s.pos,doorway)
        if to_door>2.8:
            return False
        patrol = any(kind==8 and state!=2 and not idle and abs(pos[1]-s.pos[1])<1.55
                     and 0<(pos[axis]-doorway[axis])*sign<10
                     and abs(pos[along]-doorway[along])<1.8
                     for kind,pos,state,idle,visible in s.npcs)
        if not patrol:
            return False
        cover = list(doorway)
        cover[1] = s.pos[1]
        cover[axis] -= sign*.68
        cover[along] += math.copysign(1.38,s.pos[along]-doorway[along])
        self.detail = 'waiting behind the server-room corner for the MTF patrol to pass'
        if flat(s.pos,cover)>.15:
            self.walk(s,cover,False,look_at=doorway)
        else:
            self.stop()
        return True

    def blink_before_servers(self,s,next_room):
        if not self.fast or self.graph.rooms[next_room][0]!='room3servers2':
            return False
        key = ('server_blink',next_room)
        issued = self.remember.get(key)
        if issued == -1 or not getattr(s,'statue',None):
            return False
        a,b = self.graph.rooms[s.room_id][1],self.graph.rooms[next_room][1]
        midpoint = tuple((u+v)/2 for u,v in zip(a,b))
        if flat(s.pos,midpoint)>1.65 or self.statue_in_sight(s):
            return False
        if issued is None:
            if s.blink>0:
                self.io.tap('blink')
            self.last_blink=time.monotonic()
            self.remember[key]=s.tick
        elif s.blink>0 and s.tick-issued>=6:
            self.remember[key]=-1
            return False
        self.detail = 'blinking before entering the server stairwell'
        self.stop()
        return True

    def blink_behind_sinkhole_door(self,s):
        statue = s.statue
        if not statue or not 0<s.blink<250 or time.monotonic()-self.last_blink<2.2:
            return
        for door in s.doors.values():
            if (not door.open and door.swing<70 and flat(s.pos,door.pos)>1.15
                    and flat(statue,door.pos)>1.4
                    and self.graph.crosses_door(s.pos,statue,door.pos)):
                self.io.tap('blink')
                self.last_blink = time.monotonic()
                if self.write:
                    self.write('sinkhole_covered_blink',tick=s.tick,room=s.room)
                return

    def walk_pocket_exit(self, s):
        if s.room != 'pocketdimension':
            return False
        # Each central hallway is radial. At this radius the game chooses
        # its next chamber or the exit to the first heavy-containment tunnel.
        self.route.clear()
        self.route_key = None
        self.last_path_at = 0
        self.stationary_at = None
        self.blocked.clear()
        self.remember.pop('crossing_doorway',None)
        self.remember.pop('centered_doorway',None)
        self.remember.pop('door_card',None)
        origin = self.graph.rooms[s.room_id][1]
        self.remember['left_through_pocket'] = True
        chamber = s.events.get('pocketdimension',(0,0,0))[1]
        if 12 <= chamber <= 15:
            self.walk_pocket_tower(s,origin)
            return True
        self.remember.pop('pocket_tower_step',None)
        if chamber==1 and not any(name=='room106' for name,_ in self.graph.rooms.values()):
            raise PocketRouteMiss('The alternate pocket chamber has no direct exit into the planned heavy-containment tunnel')
        self.detail = 'walking out through a pocket-dimension hallway'
        self.walk(s,(origin[0],s.pos[1],origin[2]+8))
        return True

    def walk_pocket_tower(self,s,origin):
        # Relative to the entrance pillar, the native mesh has a bridge
        # five units below it. Its west end turns towards the exit pit.
        points = ((0,-1.00),(-.66,-1.10),(-3.94,-.91),
                  (-3.95,.98),(-4.28,1.39),(-1238/256,381/256))
        step = self.remember.get('pocket_tower_step',0)
        x,z = points[step]
        target = origin[0]+x, s.pos[1]-.55, origin[2]+64+z
        self.detail = 'following the narrow bridge in the pocket-dimension tower'
        if flat(s.pos,target)<.12:
            self.stop()
            if not (step==0 and s.pos[1]>origin[1]-4.55) and step+1<len(points):
                self.remember['pocket_tower_step'] = step+1
            return
        yaw,_ = self.aim(s,target,tracking=True)
        self.io.set_keys(['forward'] if abs(yaw)<18 else [])

    def cross_tesla(self,s,next_room):
        event = s.room_events.get((s.room_id,'room2tesla'))
        if not event:
            return False
        center = self.graph.rooms[s.room_id][1]
        destination = self.graph.rooms[next_room][1]
        axis = max((0,2),key=lambda i:abs(destination[i]-center[i]))
        sign = math.copysign(1,destination[axis]-center[axis])
        progress = (s.pos[axis]-center[axis])*sign
        arc = [(target[0][axis]-center[axis])*sign for name,target in getattr(s,'targets',{}).items()
               if name.startswith('tesla_arc')]
        near_edge = min(arc)-1.10 if arc else -1.48
        far_edge = max(arc)+1.15 if arc else 1.78
        if progress>=far_edge:
            return False
        phase = event[0]
        if self.remember.get('crossing_tesla')==s.room_id:
            far = list(center)
            far[1],far[axis] = s.pos[1],center[axis]+sign*(far_edge+.3)
            self.detail='sprinting across the Tesla gate between discharges'
            self.walk(s,far)
            return True
        approach = list(center)
        approach[1],approach[axis] = s.pos[1],center[axis]+sign*near_edge
        if progress < near_edge-.09 or abs(s.pos[2-axis]-center[2-axis])>.14:
            self.detail='approaching the safe edge of the Tesla trigger'
            self.walk(s,approach,False)
            return True
        if 70<=phase<93 and s.stamina>12:
            self.remember['crossing_tesla'] = s.room_id
            return self.cross_tesla(s,next_room)
        self.detail='waiting outside the Tesla arc for discharge'
        self.stop()
        if phase==0 and progress < near_edge+.02:
            yaw,_ = self.aim(s,center,True)
            if abs(yaw)<15:
                self.io.tap('forward',duration=.045)
        return True

    def repel_106_after_pocket(self,s,stage):
        pursuit = getattr(s,'scp106',None)
        if self.remember.get('tesla_detour_done') or not pursuit:
            return False
        detour = self.remember.get('tesla_detour')
        if detour is None:
            state,idle,repelled = pursuit
            if s.room!='tunnel' or idle or repelled or not -2000 < state <= 275:
                return False
            from live_plan import room_neighbors
            edges = room_neighbors(self.graph)
            home = s.room_id
            gates = [(near,gate,far) for near in edges[home] for gate in edges[near]
                     if self.graph.rooms[gate][0]=='room2tesla_hcz'
                     for far in edges[gate] if far!=near and far!=home]
            if not gates:
                self.remember['tesla_detour_done'] = True
                return False
            near,gate,far = min(gates,key=lambda route: self.graph.rooms[route[1]][1])
            detour = home,near,gate,far
            self.remember['tesla_detour'] = detour
            if self.write:
                self.write('tesla_detour',sequence=s.sequence,rooms=[self.graph.rooms[r] for r in detour])
        home,near,gate,far = detour
        returning = self.remember.get('tesla_detour_returning',False)
        if returning and (s.room_id==home or s.room_id==near and any(
                self.graph.room(point)==near for point in stage['path'])):
            self.remember['tesla_detour_done'] = True
            return False
        if s.room_id==gate:
            center = self.graph.rooms[gate][1]
            far_center = self.graph.rooms[far][1]
            axis = max((0,2),key=lambda i:abs(far_center[i]-center[i]))
            side = math.copysign(1,far_center[axis]-center[axis])
            progress = side*(s.pos[axis]-center[axis])
            old_man = getattr(s,'scp106_pos',None)
            if old_man is None:
                old_man = next((p for kind,p,_,idle,_ in s.npcs if kind==2 and not idle),None)
            repelled = pursuit[2] or pursuit[0]<=-10000
            retreated = pursuit[0]>1000
            if not returning and not (repelled or retreated or self.remember.get('tesla_lure_ready')):
                if progress < -1.34:
                    behind = old_man and side*(old_man[axis]-center[axis]) < progress-.85
                    in_lane = behind and math.dist(s.pos,old_man)<5 and abs(old_man[2-axis]-center[2-axis])<1.6
                    if pursuit[0]>=-10 or not in_lane:
                        safe = list(center)
                        safe[1] = s.pos[1]
                        safe[axis] -= side*2.13
                        self.detail = 'letting SCP-106 approach before crossing the Tesla gate'
                        if flat(s.pos,safe)>.22:
                            self.walk(s,safe,False)
                        else:
                            self.stop()
                            self.aim(s,center,level=True,tracking=True)
                        return True
                    self.remember['tesla_lure_ready'] = True
                    if self.write:
                        self.write('tesla_lure_ready',sequence=s.sequence,player=s.pos,scp106=old_man)
            destination = near if returning else far
            crossing = self.remember.get('crossing_tesla')==gate
            if (returning or not retreated or crossing) and self.cross_tesla(s,destination):
                return True
            if not returning:
                if not (repelled or retreated):
                    on_floor = old_man and abs(s.pos[1]-old_man[1])<2 and flat(s.pos,old_man)<14
                    watch = (old_man[0],old_man[1]+.45,old_man[2]) if on_floor else (center[0],s.eye[1],center[2])
                    self.detail = 'looking back from the safe side of the Tesla gate'
                    self.stop()
                    self.aim(s,watch,tracking=True)
                    if self.write and not self.remember.get('tesla_watch_started'):
                        self.write('tesla_watch_started',sequence=s.sequence,position=s.pos,looking_at=watch)
                        self.remember['tesla_watch_started'] = True
                    return True
                if retreated and not repelled and self.write:
                    self.write('scp106_retreated',sequence=s.sequence,native_state=pursuit[0])
                self.remember['tesla_detour_returning'] = True
                self.remember.pop('crossing_tesla',None)
                return self.repel_106_after_pocket(s,stage)
        elif s.room_id==near:
            destination = home if returning else gate
        elif s.room_id==home:
            destination = near
        else:
            self.remember['tesla_detour_done'] = True
            return False
        self.allowed_rooms = {s.room_id,destination}
        self.detail = 'using the heavy-containment Tesla gate to lose SCP-106'
        # Leave the approach doors open while drawing 106 along the corridor.
        if not returning or not self.watch_corridor(s,destination):
            self.go(s,self.graph.rooms[destination][1],destination)
        return True

    def cross_966_reader(self, s, next_room):
        origin = self.graph.rooms[s.room_id][1]
        destination = self.graph.rooms[next_room][1]
        for door_id, door in s.doors.items():
            if door.room != s.room_id or door.card != 3 or not door.open or door.swing < 70:
                continue
            # The two readers have perpendicular normals. The NPC graph connects
            # them directly, cutting through the wall beside the open first door.
            axis = 0 if abs(door.pos[0]-origin[0]) > abs(door.pos[2]-origin[2]) else 2
            outward = math.copysign(1, door.pos[axis]-origin[axis])
            leaving = (destination[axis]-origin[axis])*outward > 1
            direction = outward if leaving else -outward
            progress = (s.pos[axis]-door.pos[axis])*direction
            if -.60 < progress < .32 and abs(s.pos[2-axis]-door.pos[2-axis]) < .70:
                self.remember['crossing_doorway'] = (door_id,axis,direction)
                return self.cross_open_door(s)
        return False

    def cross_open_door(self, s):
        crossing = self.remember.get('crossing_doorway')
        if crossing is None:
            return False
        door_id,axis,sign = crossing
        door = s.doors.get(door_id)
        along = 2-axis
        if door and door.open and door.swing>=70:
            progress = sign*(s.pos[axis]-door.pos[axis])
            turn = self.remember.get('door_exit_turn',(None,0))
            lateral = turn[1] if turn[0]==door_id and not self.remember.get('testroom_exit_watch') else 0
            self.close_ready_door(s,door_id,progress)
            far_edge = .54 if lateral else .32
            bear_exit = self.fast and s.room=='room2testroom2' and not door.card and (
                self.graph.rooms[s.room_id][1][0]-door.pos[0] < -3.8)
            if bear_exit:
                far_edge = .66
            if -1.65 < progress < far_edge and abs(s.pos[along]-door.pos[along]) <= 1.05:
                # Continue across the panel even after the stock room ID changes,
                # before turning towards a waypoint behind its adjacent wall.
                target = list(door.pos)
                target[1] = s.pos[1]
                offset = abs(s.pos[along]-door.pos[along])
                # Once centered, allow camera bob and turning inertia before
                # asking for lateral movement again. At the 008 inner door the
                # observed offset alternated between .068 and .073 for 100 frames.
                if offset <= .07 or progress >= .1:
                    self.remember['centered_doorway'] = crossing
                elif offset > .16:
                    self.remember.pop('centered_doorway',None)
                align = self.remember.get('centered_doorway') != crossing
                target[axis] = s.pos[axis] if align else door.pos[axis]+sign*.63
                if (align and progress < -.42 and getattr(s,'room',None) in HALLWAYS
                        and not getattr(door,'card',0)):
                    # Move diagonally towards the center while still on the near side.
                    target[axis] = door.pos[axis]-sign*.36
                gaze = list(door.pos)
                gaze[axis] += sign*1.5
                self.detail = 'centering on the open doorway'
                if bear_exit and progress>.12:
                    reader = next((p for p in s.buttons.get(door_id,{}).values()
                                   if sign*(p[axis]-door.pos[axis])>.04),None)
                    if reader:
                        target[axis] = door.pos[axis]+sign*.69
                        target[along] = door.pos[along]+.65*(reader[along]-door.pos[along])
                        self.detail = 'closing the door behind the bear while moving'
                if lateral and progress > .25 and not self.statue_in_sight(s):
                    # Once clear of the jamb, keep moving and bias the exit
                    # towards the side used by the next leg of the route.
                    target[axis] = door.pos[axis]+sign*.83
                    target[along] += lateral
                    gaze[along] += 2*lateral
                    self.detail = 'moving to the next passage immediately after clearing the door'
                if self.remember.get('testroom_exit_watch') and getattr(s,'npcs',()):
                    statue = self.testroom_statue(s)
                    if (statue and offset <= .20 and abs(s.pos[1]-statue[1]) < .5
                            and abs(s.pos[axis]-statue[axis]) < .72
                            and abs(s.pos[along]-statue[along]) > .30):
                        # Keep the clear lateral lane. Re-centering here would
                        # walk into the statue and leave the player in the jamb.
                        target[axis] = door.pos[axis]+sign*.63
                        target[along] = s.pos[along]
                        self.detail = 'sidestepping through the doorway while watching SCP-173'
                keep_running = (getattr(s,'mask',0)==2 and getattr(s,'room',None) in HALLWAYS
                                and not getattr(door,'card',0) and not align
                                and not self.statue_in_sight(s))
                statue = self.testroom_statue(s) if self.remember.get('testroom_exit_watch') else None
                retreating = statue and not align and flat(target,statue)>flat(s.pos,statue)+.13
                if self.fast or keep_running or retreating:
                    self.walk(s,target,True,corner=True,look_at=gaze)
                else:
                    self.walk(s,target,False,look_at=gaze)
                return True
            if (far_edge <= progress <= .90 and not getattr(door,'card',0)
                    and getattr(s,'room',None) in HALLWAYS):
                # Observe the hand for the rest of its range while the next
                # walking action continues past the door.
                return False
        self.remember.pop('crossing_doorway')
        self.remember.pop('centered_doorway',None)
        self.remember.pop('door_exit_turn',None)
        return False

    def close_ready_door(self, s, door_id, progress):
        door = s.doors[door_id]
        if self.fast and s.room=='room2closets' and 'key1' not in s.inv:
            # This dead-end uses the same door on the return trip. Closing
            # it twice keeps the player here for the forced blink sequence.
            return
        if (not .30 <= progress <= .90 or (not self.fast and door.swing < 179.9) or getattr(door,'card',0)
                or (not self.fast and getattr(s,'closest_door',0)!=door_id) or s.blink<=0
                or getattr(s,'inv_open',False) or getattr(s,'menu',False)):
            return
        if any(kind==1 and not idle and visible and flat(s.pos,pos)<4
               for kind,pos,_,idle,visible in s.npcs) and not self.remember.get('testroom_exit_watch'):
            return
        now = time.monotonic()
        previous, sent_at = self.remember.get('door_action',(None,0))
        if previous == (door_id,True) and now-sent_at < .28:
            self.burst(2,door_id,True)
            return
        if not self.burst(2,door_id,True):
            self.io.click()
        self.last_click = time.monotonic()
        self.remember['door_action'] = (door_id,True),self.last_click
        if self.write:
            self.write('door_close_input', door=door_id, room=s.room, sequence=s.sequence)

    def wait_for_control_patrol(self, s):
        center = self.graph.rooms[s.room_id][1]
        for door_id,door in s.doors.items():
            if door.room != s.room_id or door.card != 2 or abs(door.pos[1]-center[1]) > .85:
                continue
            readers = list(s.buttons.get(door_id,{}).values())
            if len(readers)!=2:
                continue
            axis = min((0,2),key=lambda i:abs(readers[0][i]-readers[1][i]))
            along = 2-axis
            direction = math.copysign(1,center[axis]-door.pos[axis])
            depth = (s.pos[axis]-door.pos[axis])*direction
            if depth > .30:
                continue
            patrol = any(kind==8 and state!=2 and not idle and abs(pos[1]-door.pos[1]) < 1.2
                         and -.75 < (pos[axis]-door.pos[axis])*direction < 6.0
                         and abs(pos[along]-door.pos[along]) < 3.45
                         for kind,pos,state,idle,visible in s.npcs)
            if not patrol:
                continue
            self.detail = 'taking cover inside the control room while the MTF passes'
            if depth > -1.45 and abs(s.pos[1]-door.pos[1]) < .70:
                cover = list(s.pos)
                cover[axis] = door.pos[axis]-direction*2.1
                self.walk(s,cover,False,look_at=door.pos)
            else:
                self.stop()
            return True
        return False

    def leave_control_room(self,s):
        center = self.graph.rooms[s.room_id][1]
        for door_id,door in s.doors.items():
            if door.room!=s.room_id or door.card!=2 or not door.open or door.swing<70:
                continue
            buttons = list(s.buttons.get(door_id,{}).values())
            if len(buttons)!=2 or abs(door.pos[1]-s.pos[1])>.8:
                continue
            axis = min((0,2),key=lambda i:abs(buttons[0][i]-buttons[1][i]))
            sign = math.copysign(1,center[axis]-door.pos[axis])
            if -.95<(s.pos[axis]-door.pos[axis])*sign<.32 and abs(s.pos[2-axis]-door.pos[2-axis])<.60:
                self.remember['crossing_doorway'] = (door_id,axis,sign)
                return self.cross_open_door(s)
        return False

    def approach_control_stairs(self,s):
        center = self.graph.rooms[s.room_id][1]
        for door_id,door in s.doors.items():
            if door.room!=s.room_id or door.card!=2 or abs(door.pos[1]-s.pos[1])>.8:
                continue
            readers = list(s.buttons.get(door_id,{}).values())
            if len(readers)!=2:
                continue
            axis = min((0,2),key=lambda i:abs(readers[0][i]-readers[1][i]))
            sign = math.copysign(1,center[axis]-door.pos[axis])
            depth = sign*(s.pos[axis]-door.pos[axis])
            lateral = abs(s.pos[2-axis]-door.pos[2-axis])
            if depth<-.45 and lateral<.30:
                continue
            if not -.65<depth<1.55 or lateral>1.15:
                continue
            self.remember.pop('crossing_doorway',None)
            self.detail = 'aligning with the control room stair door'
            if not door.open:
                self.button(s,door_id)
            else:
                target = list(door.pos)
                target[1] = s.pos[1]
                target[axis] += sign*(.45 if lateral>.13 and depth>-.12 else -.80)
                gaze = list(door.pos)
                gaze[axis] -= sign*2
                self.walk(s,target,look_at=gaze)
            return True
        return False

    def blink_on_control_landing(self,s):
        statue = s.statue
        if (statue and 1.5<s.pos[1]<2.25 and 0<s.blink<360
                and s.pos[1]-statue[1]>1.0 and flat(s.pos,statue)>8
                and not self.remember.get('control_landing_blink')):
            self.io.tap('blink')
            self.remember['control_landing_blink'] = True
            self.last_blink = time.monotonic()
            if self.write:
                self.write('control_landing_blink',tick=s.tick,room=s.room)

    def blink_before_control_hall(self,s):
        if self.remember.get('control_hall_blink') or not 0<s.blink<290:
            return
        if self.statue_in_sight(s) or (s.statue and math.dist(s.pos,s.statue)<8):
            return
        self.io.tap('blink')
        self.last_blink = time.monotonic()
        self.remember['control_hall_blink'] = True
        if self.write:
            self.write('control_hall_blink',tick=s.tick,room=s.room)

    def blink_before_control_descent(self,s):
        statue = s.statue
        if (self.remember.get('control_descent_blink') or not 0<s.blink<290
                or not statue or s.pos[1]-statue[1]<2.5 or flat(s.pos,statue)<6.5
                or self.statue_in_sight(s)):
            return
        self.io.tap('blink')
        self.last_blink = time.monotonic()
        self.remember['control_descent_blink'] = True
        if self.write:
            self.write('control_descent_blink',tick=s.tick,room=s.room)

    def leave_key2_room(self,s):
        outside_id = s.roomdoors.get(0)
        outside = s.doors.get(outside_id)
        if not outside:
            return False

        # The alcove door and its card reader turn at right angles. Returning
        # from the shelf, clear both jambs before aiming at the room waypoint.
        inside = [(i,d,outside.pos) for i,d in s.doors.items()
                  if i!=outside_id and not d.card and d.room==s.room_id
                  and 1.0 < flat(d.pos,outside.pos) < 1.85]
        center = self.graph.rooms[s.room_id][1]
        for door_id,door,destination in [*inside,(outside_id,outside,center)]:
            buttons = list(s.buttons.get(door_id,{}).values())
            if len(buttons)!=2:
                continue
            axis = min((0,2),key=lambda i:abs(buttons[0][i]-buttons[1][i]))
            sign = math.copysign(1,destination[axis]-door.pos[axis])
            depth = (s.pos[axis]-door.pos[axis])*sign
            if not -1.28<depth<.32 or abs(s.pos[2-axis]-door.pos[2-axis])>=.83:
                continue
            if not door.open:
                if door_id==outside_id:
                    return False
                self.button(s,door_id)
                return True
            if door.swing>=70:
                self.remember['crossing_doorway'] = (door_id,axis,sign)
                return self.cross_open_door(s)
        return False

    def approach_far_button(self, s, door_id, axis, sign, statue):
        if getattr(s,'closest_door',0)==door_id:
            return False
        door = s.doors[door_id]
        readers = getattr(s,'buttons',{}).get(door_id,{})
        along = 2-axis
        far = [pos for pos in readers.values() if (pos[axis]-door.pos[axis])*sign > .04]
        depth = (s.pos[axis]-door.pos[axis])*sign
        if not far or not .32 < depth < 1.17:
            return False
        reader = min(far,key=lambda pos:flat(s.pos,pos))
        side = door.pos[along]+.52*(reader[along]-door.pos[along])
        position = list(s.pos)
        if abs(side-s.pos[along]) > .12:
            position[along] = side
        elif depth > .43:
            position[axis] = door.pos[axis]+sign*.38
        else:
            return False
        gaze = (statue[0],statue[1]+.5,statue[2])
        self.walk(s,position,False,look_at=gaze)
        return True

    def close_testroom_exit(self, s, stage):
        if not self.remember.get('testroom_exit_watch') or s.room == 'room2testroom2':
            return False
        statue = self.testroom_statue(s)
        if statue is None and self.fast:
            statue = getattr(s,'statue',None)
        if statue is None:
            return False
        # Look along the generated route for the threshold we just crossed.
        # Only use its button from the far side, with 173 still on the other.
        path = stage['path']
        for previous,current in zip(path,path[1:]):
            a = (8*previous['gx'], 0, 8*previous['gy'])
            b = (8*current['gx'], 0, 8*current['gy'])
            if flat(b, self.graph.rooms[s.room_id][1]) > .5:
                continue
            axis = 0 if a[0] != b[0] else 2
            sign = math.copysign(1, b[axis]-a[axis])
            midpoint = tuple((u+v)/2 for u,v in zip(a,b))
            if flat(s.pos,midpoint) > 1.35:
                continue
            for door_id,door in s.doors.items():
                if (flat(door.pos,midpoint) > .12 or door.card or door.locked
                        or abs(door.pos[1]-s.pos[1]) > .85
                        or (s.pos[axis]-door.pos[axis])*sign <= .22
                        or (statue[axis]-door.pos[axis])*sign >= -.22):
                    continue
                self.remember['testroom_barrier'] = (door_id,axis,sign)
                if self.fast:
                    if door.open:
                        self.close_ready_door(s,door_id,(s.pos[axis]-door.pos[axis])*sign)
                    return False
                self.detail = 'closing the crossed door while watching 173'
                if door.open and door.swing >= 180:
                    if not self.approach_far_button(s,door_id,axis,sign,statue):
                        self.button(s,door_id,close=True)
                else:
                    self.stop()
                    self.aim(s,(statue[0],statue[1]+.5,statue[2]))
                return True
        return False

    def statue_in_sight(self,s):
        return any(kind==1 and visible and not idle for kind,position,state,idle,visible in s.npcs)

    def equip(self,s,item,drop=False):
        if item not in s.inv:
            return False
        if not drop and s.selected==item and not s.inv_open:
            return True
        self.stop()
        if time.monotonic()-self.last_click < (.13 if self.fast and not drop else .35):
            return False
        self.last_click=time.monotonic()
        if not s.inv_open:
            if self.fast and item in ('key2','key6'):
                slot = s.inv[item]
                self.io.move_cursor(*self.io.inventory_slot(slot),0)
                if self.write:
                    self.write('card_inventory_slot',item=item,slot=slot,tick=getattr(s,'tick',None))
            self.io.tap('inventory')
            return False
        x, y = self.io.inventory_slot(s.inv[item])
        if not self.io.cursor_visible():
            # The telemetry sample precedes DrawGUI and may be one frame behind.
            return False
        self.io.move_cursor(x, y, .045 if self.fast and not drop else .11)
        if not self.io.cursor_visible():
            return False
        if drop:
            # DoubleClick uses the previous *global* MouseHit, even across
            # inventory and world interactions. A drag needs a fresh single hit.
            native_age = getattr(s, 'last_hit_age_ms', None)
            age = (time.monotonic() - self.io.last_left_down) * 1000 if native_age is None else native_age
            if age < 850:
                return False
            self.io.mouse_down()
            try:
                self.io.frames()
                self.io.move_cursor(35, 35, .18)
                self.io.frames()
            finally:
                self.io.mouse_up()
        else:
            # A first inventory click can already count as a stock double-click
            # after any recent world hit. Send one click per observed open menu,
            # allowing its next actual state to decide whether another is needed.
            if s.selected != item:
                self.io.click()
        return False

    def continue_door_card(self, s):
        pending = self.remember.get('door_card')
        if pending is None:
            return False
        door_id,item,deadline = pending
        door = s.doors.get(door_id)
        now = time.monotonic()
        self.stop()
        # Selecting a keycard legitimately keeps the player stationary. The
        # room966 waypoint must not expire while its inventory menu is open.
        self.stationary_at,self.stationary_since = s.pos,now
        valid = door is not None and not door.open and not door.locked and item in s.inv
        if valid and (s.selected != item or s.inv_open) and now < deadline:
            self.equip(s,item)
            return True
        if s.inv_open:
            if now >= deadline + max(5,self.stall_window):
                self.remember.pop('door_card')
                raise TimeoutError(f'Could not close the inventory after selecting {item}')
            if now-self.last_click >= .35:
                self.last_click=now
                self.io.tap('inventory')
            return True
        self.remember.pop('door_card')
        if valid and s.selected != item:
            raise TimeoutError(f'Could not select {item} for the door')
        return False

    def reader_axis(self, s, door_id, offsets):
        # Authors moved readers away from the panel in these rooms. Resolve
        # the panel normal in this generated room's actual orientation.
        room = getattr(s, 'room', '')
        if room == 'room2sl' and door_id in (s.roomdoors.get(0), s.roomdoors.get(1)):
            return 0 if offsets[0] < offsets[1] else 2
        if room == '008' and door_id in (s.roomdoors.get(0), s.roomdoors.get(1)):
            outer = s.doors.get(s.roomdoors.get(0))
            inner = s.doors.get(s.roomdoors.get(1))
            if outer and inner:
                return 0 if abs(outer.pos[0]-inner.pos[0]) > abs(outer.pos[2]-inner.pos[2]) else 2
        if room == 'room079' and s.doors[door_id].card in (3, 4):
            entrance = next((d for d in s.doors.values() if d.room == s.room_id and d.card == 4), None)
            if entrance:
                origin = self.graph.rooms[s.room_id][1]
                return 0 if abs(origin[0]-entrance.pos[0]) > abs(origin[2]-entrance.pos[2]) else 2
        return None

    def skirt_door_statue(self,s,door,axis,statue):
        if axis is None or statue is None or abs(statue[1]-s.pos[1])>.48:
            return False
        lateral = 2-axis
        direction = math.copysign(1,door.pos[axis]-s.pos[axis])
        if not -.55 < direction*(statue[axis]-s.pos[axis]) < 2.05:
            return False
        if not .30 < direction*(door.pos[axis]-statue[axis]) < 2.1:
            return False
        center = door.pos[lateral]
        if abs(statue[lateral]-center)>.61:
            return False
        # Use the wider side of the corridor. Following the current player
        # lane can run the collider into the wall beside the statue.
        away = math.copysign(1,center-statue[lateral])
        lane = clamp(statue[lateral]+away*.66,center-.60,center+.60)
        across = abs(s.pos[lateral]-lane)<.13 or direction*(s.pos[axis]-statue[axis])>.12
        target = list(s.pos)
        target[lateral] = lane
        target[axis] = statue[axis]+direction*(.68 if across else -.55)
        gaze = statue[0],statue[1]+.5,statue[2]
        self.detail = 'taking the wider lane around SCP-173 before opening the door'
        self.walk(s,target,True,look_at=gaze,watch_statue=False)
        return True

    def button(self,s,door_id,force=False,close=False):
        d=s.doors.get(door_id)
        if d is None:
            return False
        if d.open and not force and not close:
            return True
        buttons=s.buttons.get(door_id,{})
        if not buttons:
            self.stop()
            return False
        # Prevent an external call button from being pressed from inside an elevator.
        reachable=[(i,p) for i,p in buttons.items() if abs(p[1]-s.eye[1])<1.5]
        if not reachable:
            self.stop()
            return False
        # Stock buttons sit .6 units beside the door and .1 units out from
        # its face. A button on the opposite face can be closer through a wall.
        face = None
        custom_axis = None
        if not force and len(reachable) == 2:
            p0, p1 = (p for _, p in reachable)
            offsets = [abs(p0[i] - p1[i]) for i in (0, 2)]
            custom_axis = self.reader_axis(s, door_id, offsets)
            stock_placement = abs(min(offsets)-.2) < .015 and abs(max(offsets)-1.2) < .015
            if custom_axis is not None or stock_placement:
                axis = custom_axis if custom_axis is not None else (0 if offsets[0] < offsets[1] else 2)
                side = s.pos[axis] - d.pos[axis]
                on_opposite_faces = (p0[axis]-d.pos[axis]) * (p1[axis]-d.pos[axis]) < 0
                if on_opposite_faces and abs(side) > .08:
                    reachable = [(i,p) for i,p in reachable if side*(p[axis]-d.pos[axis])>0]
                    face = axis
        b,p=min(reachable,key=lambda pair:metric(s.eye,pair[1]))
        # The game casts from the camera position toward each nearby reader.
        # This ray is independent of camera yaw; the HUD clamps its hand to
        # the screen even for a reader behind the player.
        if any(kind == 1 and visible and not idle and abs(pos[1]-s.pos[1]) < 2.4
               for kind,pos,state,idle,visible in getattr(s, 'npcs', ())):
            self.remember['testroom_exit_watch'] = True
        statue = self.testroom_statue(s) if self.remember.get('testroom_exit_watch') else None
        gaze = (statue[0],statue[1]+.5,statue[2]) if statue else None
        stand = list(p)
        door_gaze = None
        if face is not None:
            stand[face] += math.copysign(.28, p[face] - d.pos[face])
            if custom_axis is None and not d.card:
                along = 2-face
                stand = [d.pos[0],s.pos[1],d.pos[2]]
                stand[face] += math.copysign(.39,p[face]-d.pos[face])
                # The stock button ray has a 0.6-unit range. Keep a forward
                # view while passing just to the reader side of the center.
                stand[along] += .43 * (p[along]-d.pos[along])
                door_gaze = d.pos
        if (d.card and not force and s.room == 'room2testroom2' and door_id == s.roomdoors.get(0)
                and 'key2' not in s.inv and not self.remember.get('testroom_blink')):
            self.stop()
            if s.blink < 0:
                return False
            if not self.statue_in_sight(s):
                self.io.tap('blink')
                self.last_blink = time.monotonic()
                self.remember['testroom_blink'] = True
                return False
        if d.card and not force and not d.open:
            tool=s.tool(d)
            if tool is None:
                self.stop()
                return False
            if not self.equip(s,tool):
                now=time.monotonic()
                self.remember['door_card'] = (door_id,tool,now+max(20,2*self.stall_window))
                self.stationary_at,self.stationary_since = s.pos,now
                return False
        rush_door = self.fast and not d.card and not force and custom_axis is None and not close
        if rush_door and flat(s.pos,d.pos)<1.72:
            self.burst(2,door_id)
        if rush_door and self.skirt_door_statue(s,d,face,statue):
            return False
        if s.closest_door==door_id and ((not force and custom_axis is None) or s.closest_button==b):
            if rush_door and self.burst(2,door_id):
                if flat(s.pos,d.pos)>.41:
                    self.walk(s,d.pos,True,look_at=door_gaze)
                return False
            if gaze is not None:
                self.aim(s,gaze)
            # Take a fresh blink interval behind a closed, confirmed barrier.
            known = getattr(s,'statue',None)
            behind = (known is not None and face is not None and getattr(d,'swing',0)<5
                      and 3.2 < math.dist(s.pos,known) < 8
                      and (s.pos[face]-d.pos[face])*(known[face]-d.pos[face]) < -.22
                      and not self.remember.get(('blink_before',door_id)))
            if (not d.open and not force and s.blink>0 and (s.blink<210 or behind)
                    and s.room!='room2testroom2' and not self.remember.get('testroom_exit_watch')
                    and (not self.fast or s.room!='room3servers2')
                    and not self.statue_in_sight(s) and time.monotonic()-self.last_blink>2.2):
                self.stop()
                self.last_blink=time.monotonic()
                self.remember['blink_before',door_id] = True
                self.io.tap('blink')
                return False
            now = time.monotonic()
            previous, sent_at = self.remember.get('door_action',(None,0))
            ordinary = not d.card and not force and custom_axis is None
            cooling = now-self.last_click <= .38
            if ordinary:
                cooling = previous == (door_id,d.open) and now-sent_at <= .38
            if (s.blink < 0 or getattr(s, 'menu', False) or getattr(s, 'inv_open', False)
                    or not getattr(s, 'playable', True) or cooling):
                if not ordinary or not cooling:
                    self.stop()
                return False
            walking_up = (door_gaze is not None and gaze is None and not d.open
                          and s.room in HALLWAYS and flat(s.pos,d.pos) > .38)
            if walking_up:
                self.walk(s,d.pos,False,look_at=door_gaze)
            else:
                self.stop()
            # The stock door checks the native interaction target on MouseUp.
            self.io.click()
            if not ordinary and getattr(self.io, 'frame_reader', None):
                # Wait for the card reader or lift to settle before cycling it.
                self.io.frames(2)
            self.last_click=time.monotonic()
            self.remember['door_action'] = (door_id,d.open),self.last_click
            return False
        if s.room=='room2testroom2' and not d.card and face is not None and 'key2' not in s.inv:
            # The two nested doorframes can occlude a stationary button ray.
            # Move a short distance along the open side of the inner frame.
            along = 2-face
            positions = ((.25,.30),(.23,.14),(.40,.38),(.31,.49))
            step, since = self.remember.get('key2_reader_search',(0,time.monotonic()))
            depth,offset = positions[step]
            stand[face] = d.pos[face]+math.copysign(depth,p[face]-d.pos[face])
            stand[along] = d.pos[along]+math.copysign(offset,p[along]-d.pos[along])
            now = time.monotonic()
            if flat(s.pos,stand)<.10 or now-since>1.5:
                step,since = (step+1)%len(positions),now
            self.remember['key2_reader_search'] = step,since
            self.walk(s,stand,False,look_at=d.pos)
            return False
        if door_gaze is not None and flat(s.pos,stand) <= .11:
            self.remember['door_range_offset'] = door_id
        if door_gaze is not None and self.remember.get('door_range_offset')==door_id:
            # Work around an occluded jamb while keeping the same gaze.
            stand[2-face] += .40*(p[2-face]-stand[2-face])
        if flat(s.pos,stand) > (.08 if door_gaze is not None else .16 if face is not None else .32) or abs(p[1]-s.eye[1])>.80:
            if door_gaze is not None:
                self.walk(s,stand,False,look_at=door_gaze)
            else:
                self.walk(s,stand,False)
        else:
            self.stop()
            if gaze is not None:
                self.aim(s,gaze)
        return False

    def server_stair_landing(self,s,way):
        if s.room!='room3servers2' or s.pos[1]<-.45:
            return False
        stairs = [(flat(s.pos,step.pos),node,step) for node,step in self.graph.ways.items()
                  if step.room==s.room_id and -.05<=step.pos[1]<=.50 and flat(s.pos,step.pos)<1.15
                  and any(self.graph.ways[link].pos[1]<-.70 for link in step.neighbors)]
        if not stairs:
            return False
        distance,node,step = min(stairs)
        if self.remember.get('server_landing')==node:
            return False
        if distance<=.16:
            self.remember['server_landing']=node
            return False
        self.detail='clearing the server-room stair landing'
        self.walk(s,step.pos,False,look_at=way.pos)
        return True

    def walk_hallway_turn(self, s, way):
        if s.room not in HALLWAYS or len(self.route) < 2:
            return None
        pair = self.route[0], self.route[1]
        following = self.graph.ways[pair[1]]
        span = flat(following.pos,way.pos)
        # The exit door of a junction can lie beyond the observer's search
        # radius. Its original center-to-door link still describes the passage.
        exit_spoke = (following.door and pair[1] in way.neighbors and 2.0 < span < 4.6
                      and flat(way.pos,self.graph.rooms[s.room_id][1]) < .45)
        visible_lane = not following.door and following.room == s.room_id and pair[1] in s.visible
        needs_care = self.testroom_statue(s) is not None or any(
            kind in (1,8,9) and not idle and visible and flat(s.pos,pos)<6
            for kind,pos,_,idle,visible in s.npcs)
        if not (exit_spoke or visible_lane) or abs(following.pos[1]-way.pos[1]) > .20 or needs_care:
            self.remember.pop('hallway_turn',None)
            return None
        if self.remember.get('blocked_turn') == pair:
            return None
        cached = self.remember.get('hallway_turn')
        if cached is None or cached[0] != pair:
            distance = flat(s.pos,way.pos)
            if not .82 < distance < min(1.88,.65*span):
                return None
            incoming = (way.pos[0]-s.pos[0],way.pos[2]-s.pos[2])
            outgoing = (following.pos[0]-way.pos[0],following.pos[2]-way.pos[2])
            cosine = sum(a*b for a,b in zip(incoming,outgoing))/(distance*span)
            heading = math.degrees(math.atan2(-incoming[0],incoming[1]))
            if not -.42 < cosine < .87 or abs((heading-s.yaw+180)%360-180)>34:
                return None
            curve = HallwayTurn(way.pos,incoming,tuple(v*distance/span for v in outgoing))
            cached = pair,curve
            self.remember['hallway_turn'] = cached
            if self.write:
                self.write('hallway_turn', room=s.room, sequence=s.sequence, entry=s.pos,
                           corner=way.pos, exit=curve.point(1))

        _,curve = cached
        end = curve.point(1)
        exit_along = (s.pos[0]-end[0])*curve.exit[0] + (s.pos[2]-end[2])*curve.exit[1]
        if flat(s.pos,end) < .28 or exit_along >= 0:
            self.remember.pop('hallway_turn',None)
            return True
        if time.monotonic()-self.stationary_since > .8:
            self.remember.pop('hallway_turn',None)
            self.remember['blocked_turn'] = pair
            return None

        t = curve.progress(s.pos)
        tx,tz = curve.tangent(t)
        look = t+.54/math.hypot(tx,tz)
        x,_,z = curve.point(min(look,1))
        # Look through the exit along its tangent when the target is near the
        # end of the curve. This keeps mouse and forward motion connected.
        overshoot = max(0,look-1)*1.25
        self.detail = 'running a continuous curve through the intersection'
        self.aim(s,(x+overshoot*curve.exit[0], s.eye[1], z+overshoot*curve.exit[1]),
                 level=True, tracking=True)
        sprinting = self.keep_sprint or (s.stamina>(2.2 if self.fast else 12) and not s.crouch)
        self.io.set_keys(['forward','sprint'] if sprinting else ['forward'])
        return False

    def go(self,s,p,room,threshold=.48,visible=False):
        self.intent_target = tuple(round(v,3) for v in p)
        if (self.fast and self.graph.rooms[room][0]=='room2closets'
                and 'key1' not in s.inv):
            self.remember['save_closet_sprint'] = True
        if (self.fast and s.room=='room2closets' and room!=s.room_id
                and 'key1' in s.inv and 'gasmask' in s.inv):
            self.remember['closet_retreat'] = self.graph.rooms[s.room_id][1]
            self.remember.pop('save_closet_sprint',None)
        if flat(s.pos,p)<=threshold and abs(s.pos[1]-p[1])<1.05:
            self.stop()
            return True
        if visible and flat(s.pos,p)<3.1 and abs(p[1]-s.pos[1])<1.12:
            self.walk(s,p,False)
            return False
        key=(room,*(round(n,1) for n in p))
        now=time.monotonic()
        if self.stationary_at is None or metric(self.stationary_at,s.pos)>.18:
            self.stationary_at,self.stationary_since=s.pos,now
        self.blocked={i:t for i,t in self.blocked.items() if now<t}
        if key!=self.route_key:
            self.route_key=key
            self.route.clear()
            self.stationary_at,self.stationary_since=s.pos,now
            self.last_path_at=0
        zombies = basement_zombies(s)
        if self.route:
            w=self.graph.ways[self.route[0]]
            d=s.doors.get(w.door)
            occupied = any(segment_clearance(s.pos,w.pos,zombie)<.73 and
                           flat(w.pos,zombie)<flat(s.pos,zombie)+.15 for zombie in zombies)
            if occupied or (d and not s.can_use(d)) or now-self.stationary_since>self.stall_window:
                self.blocked[self.route[0]]=now+5
                self.route.clear()
                self.stationary_since=now
                self.last_path_at=0
        if not self.route and now-self.last_path_at>.6:
            self.route=deque(self.graph.path(s,p,room,self.blocked,self.allowed_rooms))
            self.last_path_at=now
        while self.route:
            w=self.graph.ways[self.route[0]]
            d=s.doors.get(w.door)
            start_door = d and d.open and s.room == 'start' and w.door == s.roomdoors.get(2)
            if start_door and s.pos[0] <= d.pos[0]-.22 and abs(s.pos[2]-d.pos[2]) < .50:
                self.route.popleft()
                continue
            if start_door and -.22 < s.pos[0] - d.pos[0] < 1.75:
                # Opening in the start-room wall is only 0.75 units wide.
                # Center the avatar laterally and cross perpendicular to the frame.
                self.detail = 'aligning with containment doorway'
                center = d.pos[2] - s.pos[2]
                yaw, _ = self.aim(s, (s.pos[0]-2,s.eye[1],s.pos[2]), True)
                if abs(yaw) > 28:
                    self.stop()
                elif abs(center) > .08:
                    self.io.set_keys(['right' if center>0 else 'left'])
                else:
                    self.io.set_keys(['forward'])
                return False
            if d and not d.open and metric(s.pos,w.pos)<2.7:
                self.detail='opening door '+str(w.door)
                self.button(s,w.door)
                return False
            if self.server_stair_landing(s,w):
                return False
            threshold = .46
            if self.fast and s.room=='room2ccont' and 1.75<w.pos[1]<2.2:
                threshold = .18
            if self.fast and s.room=='gatea' and not w.door:
                neighbors = [self.graph.ways[node] for node in w.neighbors]
                # Clear the doorway at the top of a descending flight before
                # turning across the wall beside it.
                if any(step.door for step in neighbors) and any(step.pos[1]<w.pos[1]-.8 for step in neighbors):
                    threshold = .16
            if s.room=='room3servers2' and -.7>w.pos[1]>-1.65:
                # The middle stair waypoint bends around a rail. Reach the
                # actual tread before turning toward the next flight.
                height = [self.graph.ways[node].pos[1] for node in w.neighbors]
                if any(y< -1.7 for y in height) and any(y>-.5 for y in height):
                    threshold = .15
            open_floor = (not w.door and w.room==s.room_id and self.route[0] in s.visible
                          and abs(w.pos[1]-s.pos[1]) < .35)
            if open_floor:
                rounded = self.walk_hallway_turn(s,w)
                if rounded is False:
                    return False
                if rounded is True:
                    self.route.popleft()
                    continue
            distance = flat(s.pos,w.pos)
            if distance < threshold and abs(s.pos[1]-w.pos[1])<1.03:
                self.route.popleft()
                continue
            if open_floor and distance > 1.2:
                self.walk(s,w.pos,corner=True)
            else:
                self.walk(s,w.pos)
            return False
        # Small gaps at the exit of the NPC waypoint graph cover e.g. tabletops,
        # individual switches and the last part of the exterior tunnel.
        if s.room_id==room and (visible or metric(s.pos,p)<4.4):
            self.walk(s,p,False)
        else:
            self.detail='no reachable waypoint; replanning'
            self.stop()
        return False

    def target(self,s,label,threshold=.48):
        v=s.targets.get(label)
        if not v:
            self.detail='waiting for '+label
            self.stop()
            return False
        return self.go(s,v[0],s.room_id,threshold,v[3])

    def pickup(self,s,name,room,anchor,also_needed=(),collecting_output=False):
        if name in s.inv:
            return True
        options=[(i,p) for i,(n,p) in s.items.items() if n==name]
        if not options:
            self.detail='waiting for '+name
            self.stop()
            return False
        i,p=min(options,key=lambda v:metric(v[1],anchor))
        self.detail='picking up '+name
        if self.fast and flat(s.pos,p)<1.8 and not getattr(s,'inv_open',False):
            nearest_type = s.items.get(s.closest_item,('',None))[0]
            paired = s.room=='room2closets' and name in ('gasmask','key1')
            target = s.closest_item if nearest_type in also_needed and nearest_type not in s.inv else i
            self.burst(1,target)
            if s.closest_item==target and not paired:
                self.stop()
                return False
            if paired and flat(s.pos,p)>.48:
                self.walk(s,p,False,look_at=p)
                return False
        if (name=='key2' and s.room=='room2testroom2' and s.closest_item!=i
                and self.cross_key2_door(s,p)):
            return False
        nearest_type,nearest_pos=s.items.get(s.closest_item,('',None))
        output_obstacle = (collecting_output and not self.fast and nearest_pos is not None
                           and nearest_type!='key6' and s.inv_count<9
                           and flat(nearest_pos,anchor)<.75 and flat(p,anchor)<.75)
        if s.closest_item==i or output_obstacle or (nearest_type in also_needed and nearest_type not in s.inv):
            if getattr(s,'inv_open',False):
                return False
            now = time.monotonic()
            previous, pressed = self.remember.get('item_pressed',(None,0))
            if previous!=s.closest_item or now-pressed>.15:
                # UpdateItems already picked the visible in-range item.
                # The mouse position is irrelevant to the engine's click.
                self.io.click()
                self.last_click=now
                self.remember['item_pressed'] = s.closest_item,now
            else:
                self.stop()
        elif self.fast and i in s.item_los and math.dist(s.eye,p)<1.62:
            if math.dist(s.eye,p)<1.05:
                self.aim(s,p)
                self.stop()
            else:
                self.walk(s,p,False,look_at=p)
        elif i in s.item_los and math.dist(s.eye,p)<1.12:
            # The stock hand uses a cached 1.2-unit camera radius. Aim from
            # across the desk and let its normal 700ms distance cache refresh.
            self.stop()
            self.aim(s,p)
        elif self.go(s,p,room,.42,i in s.item_los):
            self.aim(s,p)
            if s.eye[1]-p[1]>.85 and not s.crouch:
                self.io.tap('crouch')
        return False

    def cross_key2_door(self,s,item):
        for door_id,door in s.doors.items():
            if (door.room!=s.room_id or not door.open or door.swing<70
                    or not 1.25<flat(door.pos,item)<2.35):
                continue
            buttons = list(s.buttons.get(door_id, {}).values())
            if len(buttons)!=2:
                continue
            axis = min((0,2),key=lambda i:abs(buttons[0][i]-buttons[1][i]))
            sign = math.copysign(1,item[axis]-door.pos[axis])
            if -1.5 < (s.pos[axis]-door.pos[axis])*sign < .32 and abs(s.pos[2-axis]-door.pos[2-axis])<.85:
                self.remember['crossing_doorway'] = (door_id,axis,sign)
                return self.cross_open_door(s)
        return False

    def manipulate(self,s,label,axis,direction,roll_range=None):
        t=s.targets.get(label)
        if not t:
            self.stop()
            return
        p=t[0]
        if label == 'lid':
            # The target is a pivot inside the physical container. The game's
            # lid handler tests collider distance and camera frustum, not a
            # clear ray to this pivot or contact with its center.
            if math.dist(s.pos, p) >= .95:
                inner = s.doors.get(s.roomdoors.get(1))
                if inner and flat(inner.pos,p) > .72:
                    # The last authored waypoint is the airlock door behind us.
                    # Approach the near face, stopping inside the native reach.
                    fraction = .72 / flat(inner.pos,p)
                    stand = (p[0]+(inner.pos[0]-p[0])*fraction, s.pos[1],
                             p[2]+(inner.pos[2]-p[2])*fraction)
                    self.walk(s,stand,False)
                else:
                    self.target(s,label,.55)
                return
        else:
            reach = .85 if label in ('key','dial') else .63 if label=='powerfeed' else .57
            if (not t[3] or math.dist(s.eye,p)>reach) and not self.target(s,label,.23):
                return
        self.stop()
        yaw,pitch=self.aim(s,p)
        physical_direction = -direction if axis == 'y' and s.invert else direction
        precision=1.25 if label in ('key','dial') else 2.5
        if abs(yaw)>precision or abs(pitch)>precision:
            return
        if time.monotonic()-self.last_click<.27:
            return
        self.last_click=time.monotonic()
        self.io.mouse_down()
        try:
            # Use a short, measured drag for the rotary switch. The game snaps it to
            # one of five detents when the player releases the button.
            time.sleep(.055)
            if getattr(self.io, 'frame_reader', None):
                # A lever accepts at most 30 degrees per simulation update.
                # Hold it across genuine native samples and stop on sensed position.
                current = self.io.frames()
                if label != 'lid' and current.grab != t[4]:
                    return
                for _ in range(16):
                    step = max(4, round(12/(s.sens+.6))) * physical_direction
                    self.io.mouse_move(step if axis=='x' else 0, step if axis=='y' else 0)
                    current = self.io.frames()
                    observed = current.targets.get(label)
                    if observed is None:
                        break
                    if label == 'dial':
                        effective = observed[2] % 360
                        if roll_range and roll_range[0] < effective < roll_range[1]:
                            break
                    elif label == 'key':
                        if current.events.get('914',(0,))[0]>0:
                            break
                    elif label == 'lid':
                        if current.events.get('008',(0,))[0]==2:
                            break
                    elif observed[1] * direction > 8:
                        break
                    if label != 'lid' and current.grab != t[4]:
                        break
                return
            if label=='dial':
                dx=direction*max(4,round(42/(2.5*(s.sens+.6))))
                self.io.look(dx,0,.10)
            else:
                self.io.look(110*direction if axis=='x' else 0,90*physical_direction if axis=='y' else 0,.20)
            time.sleep(.10)
        finally:
            self.io.mouse_up()

    def collect_914_first_aid(self, s):
        center = self.graph.rooms[s.room_id][1]
        nearby = [(item,pos) for item,(name,pos) in s.items.items()
                  if name=='firstaid' and abs(pos[1]-center[1])<1 and flat(pos,center)<5]
        if not nearby:
            return True
        item,kit = min(nearby,key=lambda entry:flat(entry[1],center))
        self.detail = 'walking around the 914 cabinet for the first aid kit'
        distance = math.dist(s.eye,kit)
        if self.fast and distance<1.8:
            self.burst(1,item)
            if s.closest_item==item:
                self.stop()
                return False
            closest_name, closest_pos = s.items.get(s.closest_item,('',None))
            if closest_name=='paper' and flat(closest_pos,kit)<.85:
                self.burst(1,s.closest_item)
                self.stop()
                return False
        elif not self.fast and distance<1.02 and (s.closest_item==item or item in s.item_los):
            return self.pickup(s,'firstaid',s.room_id,kit)

        # Approach from the open aisle beside the output cabinet. A direct
        # line from its tray can catch the cabinet corner before the kit's ray clears.
        axis = max((0,2),key=lambda i:abs(center[i]-kit[i]))
        lateral = 2-axis
        toward_center = math.copysign(1,center[axis]-kit[axis])
        from_tray = math.copysign(1,s.targets['output'][0][lateral]-kit[lateral])
        lane = list(kit)
        lane[1] = s.pos[1]
        lane[axis] += 1.06*toward_center
        lane[lateral] += 1.72*from_tray
        if flat(s.pos,lane)<.22:
            self.remember['first_aid_aisle'] = True
        if self.remember.get('first_aid_aisle'):
            lane[axis] = kit[axis]+.44*toward_center
            lane[lateral] = kit[lateral]+.62*from_tray
        if self.fast and flat(s.pos,lane)<.09:
            self.stop()
            self.aim(s,kit)
        else:
            kit_gaze = kit if self.fast and self.remember.get('first_aid_aisle') else None
            self.walk(s,lane,self.fast,look_at=kit_gaze)
        return False

    def face_914_controls(self, s):
        if not can_probe_look(s):
            return False
        control = s.targets['dial'][0]
        target_yaw = math.degrees(math.atan2(s.eye[0]-control[0], control[2]-s.eye[2]))
        turn = self.remember.get('914_turn')
        if turn is None:
            delta = (target_yaw-s.yaw+180)%360-180
            self.remember['914_turn'] = (getattr(s,'tick',None), target_yaw, delta)
            if abs(delta)>8:
                # The stock smoothing filter keeps its tail after this finite
                # minimum-jerk burst. Its total angle is 0.3*(sensitivity+0.6)
                # degrees per input pixel when no vest is equipped.
                gain = (s.sens+.6)*.30
                self.io.look(round(-delta/gain), 0, duration=.16)
                return False
            turn = self.remember['914_turn']
        start, yaw, delta = turn
        remaining = (yaw-s.yaw+180)%360-180
        tick = getattr(s,'tick',None)
        frames = tick-start if tick is not None and start is not None else None
        if abs(remaining)>8:
            if frames is None or frames>=26:
                self.aim(s,control,tracking=True)
            return False
        if self.write:
            self.write('914_turn', frames=frames, degrees=round(abs(delta),1),
                       remaining=round(abs(remaining),1))
        return True

    def wait_at_914_output(self, s, item=None):
        output = s.targets['output'][0]
        center = self.graph.rooms[s.room_id][1]
        # Doors face out from the wall shared by the input and output booths.
        span = max((0,2),key=lambda i:abs(s.targets['input'][0][i]-output[i]))
        axis = 2-span
        stand = list(output)
        stand[1] = s.pos[1]
        direction = math.copysign(1,center[axis]-output[axis])
        door = s.doors.get(s.roomdoors.get(1))
        if door:
            stand[span] = door.pos[span]
            ready = item is not None and door.open and door.swing>=70
            stand[axis] = door.pos[axis] + direction*.53
            if ready:
                # The tray lies below a lip. At floor height inside the booth
                # that lip can block the item ray even at point-blank range.
                # Search from actual doorway offsets before stepping deeper.
                now = time.monotonic()
                key = round(item[span],2),round(item[axis],2)
                previous, started = self.remember.get('914_pickup_view',(None,now))
                if key!=previous:
                    started = now
                    self.remember['914_pickup_view'] = key,now
                approaches = ((.13,.13),(.27,.10),(.02,.21),(.20,.30),(.18,-.04),(.06,-.12))
                across,depth = approaches[int((now-started)/.58)%len(approaches)]
                stand[span] += math.copysign(across,output[span]-door.pos[span])
                stand[axis] = door.pos[axis]+direction*depth
            else:
                self.remember.pop('914_pickup_view',None)
        else:
            stand[axis] += direction*.98
            ready = False
        self.detail = 'checking the 914 output from the doorway' if ready else 'staging at the 914 output before the machine opens'
        gaze = item if ready else output
        approaching = flat(s.pos,stand)>(.07 if ready else .16)
        if not approaching and self.fast and item is None and 0<s.events.get('914',(0,))[0]<800:
            gaze = s.targets['dial'][0]
        if approaching:
            self.walk(s,stand,False,look_at=gaze)
        else:
            self.stop()
            self.aim(s,gaze,tracking=True)

    def refine(self, s, omni=False, *, level_five=False):
        cycle = self.remember.get('914_cycle',0)
        required = ('key1','key2','gasmask') if omni and not self.single_card_914 else ('key2','gasmask')
        wanted = 'key6' if omni else 'key3'
        fallback = self.remember.get('914_fallback',False)
        if level_five:
            required, wanted = (
                (('key2','key1','gasmask'),'key3'),
                (('key3','key2'),'key3' if fallback else 'key4'),
                (('key3',),'key4'),
                (('key4',),'key5'),
            )[cycle]
        upgrade_kit = level_five and cycle==1 and ('firstaid' in s.inv or self.remember.get('914_kit_in_recipe'))
        if upgrade_kit:
            self.remember['914_kit_in_recipe'] = True
            required += ('firstaid',)
        kit_output = ('finefirstaid',) if upgrade_kit else ()
        needed = (wanted,'supergasmask') + kit_output
        if level_five and cycle==0:
            needed += ('key2',)
        observed = not omni or self.remember.get('914_single_omni')
        if observed and all(name in s.inv for name in needed) and (not level_five or self.phase=='collect'):
            if level_five and cycle<3:
                if self.write and not fallback:
                    self.write('914_native_card', cycle=cycle+1, card=wanted, tick=getattr(s,'tick',None))
                for key in ('914_turn','914_started','item_pressed','914_fallback'):
                    self.remember.pop(key,None)
                self.remember['914_cycle'] = 1 if cycle==0 else 2 if fallback else 3
                self.phase = 'deposit'
                return False
            if s.mask != 2:
                self.equip(s, 'supergasmask')
                return False
            if getattr(s,'seed','')=='PC011100000110T' and not ('firstaid' in s.inv or 'finefirstaid' in s.inv):
                return self.collect_914_first_aid(s)
            return True
        if 'input' not in s.targets:
            return False
        input_pos = s.targets['input'][0]
        output_pos = s.targets['output'][0]
        if not self.phase:
            self.phase = 'deposit'
        if self.phase == 'deposit':
            remaining = next((name for name in required if name in s.inv), None)
            if remaining:
                if self.target(s, 'input', .27):
                    self.equip(s, remaining, drop=True)
                return False
            # Validate the same horizontal test the original machine uses.
            in_booth = {name for name, pos in s.items.values()
                        if flat(pos, input_pos) < 180/256}
            missing = set(required) - in_booth
            if missing:
                # If one floated past the booth after the drop, retrieve it and
                # try again. Never attribute a misplaced card to a failed draw.
                self.pickup(s, sorted(missing)[0], s.room_id, input_pos)
                return False
            self.phase = 'turn' if getattr(s,'tick',None) is not None else 'set'
        if self.phase == 'turn':
            self.detail = 'turning from the intake to the 914 controls'
            if not self.face_914_controls(s):
                return False
            self.phase = 'set'
        if self.phase == 'set':
            roll = s.targets['dial'][2] % 360
            dial_ready = (263 < roll < 292) if omni else (294 < roll < 336)
            if not dial_ready:
                direction = -1 if not omni and 180 < roll <= 294 else 1
                self.manipulate(s, 'dial', 'x', direction, (263,292) if omni else (294,336))
                return False
            self.phase = 'wind'
        if self.phase == 'wind':
            if s.events.get('914', (0,))[0] <= 0:
                self.manipulate(s, 'key', 'x', 1)
                return False
            self.phase = 'running'
        if self.phase == 'running':
            timer = s.events.get('914', (0,))[0]
            if timer > 0:
                if self.write and not self.remember.get('914_started'):
                    self.remember['914_started'] = True
                    self.write('914_started', tick=getattr(s,'tick',None), native_timer=timer)
                if not self.remember.get('first_aid_checked'):
                    has_kit = 'firstaid' in s.inv
                    if not has_kit and timer < 700 and not self.collect_914_first_aid(s):
                        return False
                    self.remember['first_aid_checked'] = True
                    if has_kit and self.write:
                        self.write('914_first_aid', tick=getattr(s,'tick',None), native_timer=timer)
                if self.fast:
                    if 'paper' in s.inv and timer<580:
                        self.equip(s,'paper',drop=True)
                        return False
                    if self.single_card_914 and 'key1' in s.inv and timer<580:
                        self.equip(s,'key1',drop=True)
                        return False
                    if s.inv_open:
                        self.io.tap('inventory')
                        return False
                self.wait_at_914_output(s)
                return False
            self.phase = 'collect'
            if self.write:
                self.write('914_opened', tick=getattr(s,'tick',None), xyz=s.pos,
                           first_aid='firstaid' in s.inv)
        outputs = [name for name, pos in s.items.values() if flat(pos, output_pos) < .75]
        if level_five and cycle in (1,2) and wanted not in outputs and wanted not in s.inv:
            if cycle==1 and 'key3' in outputs:
                self.remember['914_fallback'] = True
                if self.write:
                    self.write('914_stock_miss', tick=getattr(s,'tick',None), spare='key3')
                needed = ('key3','supergasmask') + kit_output
            else:
                raise RefinementMiss('Stock 914 Fine did not roll a level-four card')
        if omni and not observed:
            cards = sorted(name for name in outputs if name in ('key6','mastercard'))
            expected_cards = ['key6'] if self.single_card_914 else ['key6','mastercard']
            if len(cards)<len(expected_cards) or 'supergasmask' not in outputs:
                self.stop()
                return False
            if cards != expected_cards:
                raise RefinementMiss('Very Fine produced '+', '.join(cards))
            self.remember['914_single_omni'] = True
            if self.write:
                self.write('914_single_omni', outputs=[*cards,'supergasmask'], tick=getattr(s,'tick',None))
        for name in needed:
            if name not in s.inv:
                if getattr(s,'tick',None) is not None and flat(s.pos,output_pos)<1.55 and s.roomdoors.get(1) in s.doors:
                    target = next(((handle,pos) for handle,(kind,pos) in s.items.items()
                                   if kind==name and flat(pos,output_pos)<.75),None)
                    if self.fast and target:
                        self.burst(1,target[0])
                    if target and (not s.closest_item or self.fast and s.closest_item!=target[0]):
                        self.wait_at_914_output(s,target[1])
                        return False
                self.pickup(s, name, s.room_id, output_pos, needed, True)
                return False
        return False

    def use_first_aid(self,s,*,after_pocket=False):
        kit = 'finefirstaid' if 'finefirstaid' in s.inv else 'firstaid'
        if kit not in s.inv:
            return False
        if s.selected==kit and not s.inv_open:
            self.detail = 'applying the first aid kit'
            self.stop()
            return True
        if self.fast and (s.room=='tunnel' or (s.scp106 and s.scp106[0]<500)):
            return False
        min_injuries = .25 if self.fast or after_pocket and kit=='finefirstaid' else .5 if after_pocket else 1.
        if (getattr(s,'injuries',0)<=min_injuries and getattr(s,'bloodloss',0)<8) or any(
                kind in (1,2) and not idle and math.dist(s.pos,pos)<9
                for kind,pos,state,idle,visible in s.npcs):
            return False
        self.detail = 'using the first aid kit after the pocket dimension'
        self.equip(s,kit)
        return True

    def walk_079(self, s, leaving=False):
        # The computer's two closest NPC nodes have no neighbors. Follow
        # the physical corridor and the left lane of the stairs instead.
        outer = next(((i,d) for i,d in s.doors.items()
                      if d.room == s.room_id and d.card == 4), None)
        inner_id = s.roomdoors.get(0)
        if not outer or inner_id not in s.doors:
            self.detail = 'waiting for SCP-079 chamber readers'
            self.stop()
            return False
        outer_id, entrance = outer
        origin = self.graph.rooms[s.room_id][1]
        radius = flat(origin, entrance.pos)
        if radius < 1:
            raise ValueError('Invalid SCP-079 outer reader position')
        fx = (entrance.pos[0]-origin[0])/radius
        fz = (entrance.pos[2]-origin[2])/radius
        # Local right/forward coordinates in room079_opt.rmesh. The -1
        # hand scanner is a side branch. Both centerline readers take Omni.
        steps = [(0,3.45,None),(0,4.4375,outer_id),(0,5.3,None),
                 (0,6.35,None),(5.6875,6.35,None),(5.6875,4.7,None),
                 (5.6875,3.8125,inner_id),(5.6875,3.23,None),
                 (5.125,2.70,None),(5.125,-1.15,None)]
        if self.fast:
            # Round both bends inside the measured floor of the lower corridor.
            steps[3:5] = [(right,forward,None) for right,forward in (
                (0,5.80),(.08,6.07),(.25,6.24),(.53,6.35),
                (5.08,6.35),(5.36,6.28),(5.58,6.11),(5.6875,5.80),
            )]
        if leaving:
            steps = steps[-2::-1]
        key = '079_return_step' if leaving else '079_entry_step'
        index = self.remember.get(key,0)
        while index < len(steps):
            right, forward, reader = steps[index]
            point = (origin[0]+fx*forward+fz*right, s.pos[1],
                     origin[2]+fz*forward-fx*right)
            if reader is not None:
                door = s.doors[reader]
                if not door.open:
                    self.detail = 'opening SCP-079 clearance '+str(door.card)+' reader'
                    self.button(s,reader)
                    return False
                if door.swing < 80:
                    self.stop()
                    return False
            reach = .22 if self.fast and reader is None else .16
            if flat(s.pos,point) > reach:
                self.detail = 'returning from SCP-079' if leaving else 'approaching SCP-079'
                self.walk(s,point,self.fast or reader is None and flat(s.pos,point)>1.5)
                return False
            index += 1
            self.remember[key] = index
        if not leaving:
            self.stop()
        return True

    def lift(self,s,slot):
        label='lift'+str(slot)
        d_id=s.roomdoors.get(slot)
        d=s.doors.get(d_id)
        center=s.targets.get(label)
        if not center or not d_id:
            self.stop()
            return
        if not d:
            # Both basement endpoints are reported as room targets, but the
            # door observer deliberately omits doors beyond 19 world units.
            self.go(s,center[0],s.room_id)
            return
        # Call if on the opposite floor. If our car is open, enter before
        # pressing its interior button. elevator=1 is the game's inside test.
        if (d.open and getattr(s,'room',None)=='room049'
                and flat(s.pos,d.pos)<1.6 and self.operate_049_lift(s,d_id,d,center[0])):
            return
        if d.open and d.elevator!=1:
            if getattr(s,'room','')=='gateaentrance':
                axis = max((0,2),key=lambda index:abs(center[0][index]-d.pos[index]))
                along = 2-axis
                sign = math.copysign(1,center[0][axis]-d.pos[axis])
                progress = sign*(s.pos[axis]-d.pos[axis])
                if -1.8 < progress < .55:
                    arrival = list(d.pos)
                    arrival[1] = s.pos[1]
                    arrival[axis] = s.pos[axis] if abs(s.pos[along]-d.pos[along])>.075 else center[0][axis]
                    self.detail = 'boarding the Gate A elevator through its centerline'
                    self.walk(s,arrival,False,look_at=center[0])
                    return
            self.go(s,center[0],s.room_id,.22,center[3])
        elif d.elevator==2:
            self.stop()
            if getattr(s,'room',None)=='room049' and slot in (1,3) and 'key4' in s.inv:
                traveled = abs(s.events.get('room049',(0,0,0))[1 if slot==1 else 2])
                statue = getattr(s,'statue',None)
                if statue and math.dist(s.pos,statue)<4:
                    self.aim(s,(statue[0],statue[1]+.4,statue[2]))
                elif traveled>325 and 0<s.blink<300 and not self.remember.get('049_lift_blink'):
                    self.io.tap('blink')
                    self.remember['049_lift_blink'] = True
                    self.last_blink = time.monotonic()
        elif metric(s.pos,d.pos)>2:
            self.go(s,d.pos,s.room_id,.8)
        else:
            self.button(s,d_id,force=True)

    def operate_049_lift(self,s,door_id,door,center):
        axis = max((0,2),key=lambda i:abs(center[i]-door.pos[i]))
        along = 2-axis
        sign = math.copysign(1,center[axis]-door.pos[axis])
        buttons = [(i,p) for i,p in s.buttons.get(door_id,{}).items()
                   if sign*(p[axis]-door.pos[axis])>.03]
        if not buttons:
            return False
        button_id,panel = min(buttons,key=lambda item:flat(s.pos,item[1]))
        if s.closest_door==door_id and s.closest_button==button_id and door.elevator==1:
            self.detail = 'pressing the interior button of the 049 lift'
            self.button(s,door_id,force=True)
            return True
        # The native inside flag is already true at the threshold. Step past
        # the jamb before moving towards the inside panel on the side wall.
        progress = sign*(s.pos[axis]-door.pos[axis])
        stand = list(door.pos)
        stand[1] = s.pos[1]
        stand[axis] += sign*.55
        if progress>.44:
            stand[along] += .58*(panel[along]-door.pos[along])
        self.detail = 'boarding the 049 lift before pressing the inside panel'
        self.walk(s,stand,False)
        return True

    def find_008_suit(self, s):
        # Older observers list the stock hand target but omit ground suits.
        # Resolve this room's rotation from its two authored airlock doors.
        outer = s.doors.get(s.roomdoors.get(0))
        inner = s.doors.get(s.roomdoors.get(1))
        if not outer or not inner:
            self.stop()
            return
        length = flat(outer.pos, inner.pos)
        if length < .01:
            self.stop()
            return
        zx = (inner.pos[0] - outer.pos[0]) / length
        zz = (inner.pos[2] - outer.pos[2]) / length
        dx, dz = s.pos[0]-outer.pos[0], s.pos[2]-outer.pos[2]
        depth = dx*zx + dz*zz
        lateral = -dx*zz + dz*zx
        # The locker partition ends .875 units inward from the outer door.
        # Pass its end before turning towards the suit. A diagonal from the
        # doorway intersects the wall even though both points are in the airlock.
        if not self.remember.get('008_suit_corner') and depth < 1.31 and lateral < .8:
            corner = (outer.pos[0]+1.45*zx, s.pos[1], outer.pos[2]+1.45*zz)
            self.walk(s,corner,False)
            return
        self.remember['008_suit_corner'] = True
        # Outer door (296,-672) and suit (-76,-396), in room mesh units.
        suit = (outer.pos[0] + (-372*zz + 276*zx)/256,
                outer.pos[1] + .05, outer.pos[2] + (372*zx + 276*zz)/256)
        suit_ids = [i for i,(name,pos) in s.items.items() if name == 'hazmatsuit']
        if suit_ids:
            _, suit = s.items[suit_ids[0]]
        if not self.go(s, suit, s.room_id, .44, True):
            return
        self.aim(s, suit)
        if s.closest_item and (s.closest_item in suit_ids or (not suit_ids and s.closest_item not in s.items)):
            if time.monotonic() - self.last_click > .3:
                self.last_click = time.monotonic()
                self.io.click_target('item', self.game)
        elif not s.crouch and s.eye[1] - suit[1] > .8:
            self.io.tap('crouch')

    def cross_008_airlock(self, s, slot, reverse=False):
        outer = s.doors.get(s.roomdoors.get(0))
        inner = s.doors.get(s.roomdoors.get(1))
        if not outer or not inner:
            return False
        axis = 0 if abs(inner.pos[0]-outer.pos[0]) > abs(inner.pos[2]-outer.pos[2]) else 2
        along = 2-axis
        sign = math.copysign(1,inner.pos[axis]-outer.pos[axis])
        if reverse:
            sign = -sign
        door_id = s.roomdoors[slot]
        door = s.doors[door_id]
        progress = sign*(s.pos[axis]-door.pos[axis])
        if progress >= .32:
            return False
        if not door.open:
            self.button(s,door_id)
            return True
        if door.swing < 70:
            self.stop()
            return True
        if progress <= -1.6 or abs(s.pos[along]-door.pos[along])>1.0:
            # The suit is behind the outer wall. Line up on the approach
            # side before turning through its open sliding panel.
            approach = list(door.pos)
            approach[1] = s.pos[1]
            approach[axis] = door.pos[axis] - sign*.65
            self.walk(s,approach,False)
            return True
        self.remember['crossing_doorway'] = (door_id,axis,sign)
        return self.cross_open_door(s)

    def leave_008(self, s):
        outer = s.doors.get(s.roomdoors.get(0))
        inner = s.doors.get(s.roomdoors.get(1))
        if not outer or not inner:
            return False
        self.detail = 'leaving the sealed 008 chamber'
        if self.cross_008_airlock(s,1,reverse=True):
            return True
        if not outer.open and inner.open:
            # The outer card reader exists only in the lobby. From the
            # changing room, close the inner door to open its linked partner.
            self.detail = 'closing the inner airlock to open the outer door'
            self.button(s,s.roomdoors[1],close=True)
            return True
        return self.cross_008_airlock(s,0,reverse=True)

    def contain_008(self, s):
        suit = 'hazmatsuit'
        event = s.events.get('008')
        if event is not None and event[0] in (0, 1):
            self.remember['008_active'] = True
        # Once sealed, the stock game unlocks the observation door, then
        # deletes the event. An observer can miss the interval at state 2.
        observation_door = s.doors.get(s.roomdoors.get(2))
        sealed = (event is not None and event[0] == 2) or (
            event is None and self.remember.get('008_active')
            and observation_door and not observation_door.locked)
        if sealed:
            if suit in s.inv:
                self.detail = 'removing hazmat suit after sealing 008'
                self.equip(s, suit)
                return False
            if s.mask != 2:
                self.equip(s, 'supergasmask')
                return False
            return True
        if suit not in s.inv:
            self.detail = 'collecting the hazmat suit at the 008 airlock'
            if not self.cross_008_airlock(s,0):
                self.find_008_suit(s)
            return False
        # Picking up a suit selects it and starts the actual donning animation.
        # The stock game clears the previous mask only when dressing completes.
        worn = getattr(s, 'hazmat', None)
        if worn is None:
            worn = s.mask == 0 and s.selected != suit
        if not worn:
            self.detail = 'putting on the hazmat suit'
            self.equip(s, suit)
            return False
        self.detail = 'closing the 008 container in the hazmat suit'
        if not self.cross_008_airlock(s,1):
            self.manipulate(s, 'lid', 'y', 1)
        return False

    def basement(self,s,room,anchor):
        if s.pos[1]>-8:
            if 'key4' in s.inv:
                return True
            choices=[i for i in (0,2) if 'lift'+str(i) in s.targets]
            if choices:
                descent = min(choices,key=lambda i:metric(s.pos,s.targets['lift'+str(i)][0]))
                self.remember['descent_lift'] = descent
                self.lift(s, descent)
            return False
        if 'generator' not in s.targets:
            self.stop()
        elif s.targets['generator'][1]<0:
            self.manipulate(s,'generator','y',1)
        elif 'key4' not in s.inv:
            if not self.approach_049_card(s,anchor):
                self.pickup(s,'key4',room,anchor)
        elif s.targets['powerfeed'][1]>0:
            self.restore_049_elevator_power(s,room,anchor)
        else:
            # When power is restored the first basement car approached opens
            # with 049 inside. Approach the car we took down, then take the far
            # car to emerge on the other side of the top floor's hand scanner.
            # On this map the north car repeatedly brings 173 down when
            # called. Lead 049 towards that side and return via the south car.
            bait = 1 if getattr(s,'seed','')=='PC011100000110T' else self.remember.get('descent_lift',0)+1
            alternate = 4-bait
            if 'escape_lift' not in self.remember:
                occupied = s.targets.get('lift' + str(bait))
                if occupied and any(n == 10 and not idle and state == 2
                                    and metric(pos, occupied[0]) < 2.6
                                    for n, pos, state, idle, visible in s.npcs):
                    self.remember['escape_lift'] = alternate
            slot = self.remember.get('escape_lift',bait)
            if self.cross_049_power_aisle(s):
                return False
            if self.remember.get('escape_lift') and self.statue_in_lift(s,slot):
                other = 4-slot
                car = s.targets.get('lift'+str(other))
                doctor = any(kind==10 and not idle and car and math.dist(pos,car[0])<4
                             for kind,pos,_,idle,_ in s.npcs)
                if car and not doctor and not self.statue_in_lift(s,other):
                    self.remember['escape_lift'] = slot = other
                else:
                    self.detail = 'keeping a clear elevator car for the return'
                    self.stop()
                    return False
            self.lift(s,slot)
        return False

    def cross_049_power_aisle(self, s):
        north = s.doors.get(s.roomdoors.get(4))
        south = s.doors.get(s.roomdoors.get(5))
        if not north or not south:
            return False
        axis = min((0,2),key=lambda i:abs(south.pos[i]-north.pos[i]))
        along = 2-axis
        panel = s.targets['powerfeed'][0]
        outward = math.copysign(1,panel[axis]-south.pos[axis])
        if (s.pos[axis]-south.pos[axis])*outward<-.22:
            return False

        chosen = self.remember.get('049_power_exit')
        zombies = basement_zombies(s)
        doors = {4:north, 5:south}
        blocked = {slot for slot, door in doors.items()
                   if any(flat(door.pos, zombie)<1.75 for zombie in zombies)}
        if chosen is None or chosen in blocked and len(blocked)==1:
            candidates = [slot for slot in doors if slot not in blocked] or list(doors)
            next_slot = min(candidates,key=lambda slot:flat(s.pos,doors[slot].pos))
            if next_slot != chosen:
                self.remember['049_power_exit'] = chosen = next_slot
                if self.write:
                    self.write('049_power_aisle', slot=chosen, occupied=sorted(blocked), xyz=s.pos)
        door = doors[chosen]
        door_id = s.roomdoors[chosen]
        ahead = list(door.pos)
        ahead[1] = s.pos[1]
        progress = (s.pos[axis]-door.pos[axis])*(-outward)
        lane = list(ahead)
        lane[axis] += outward*1.19
        if progress<-.6 and abs(s.pos[along]-door.pos[along])>.27:
            self.detail = 'using the clear power-room aisle around the 049 zombies'
            self.walk(s,lane,True)
            return True
        if not door.open or door.swing<70:
            self.detail = 'opening the clear 049 passage'
            self.button(s,door_id)
            return True
        ahead[axis] += -.68*outward if abs(s.pos[along]-door.pos[along])<.15 or progress>-.06 else .30*outward
        self.detail = 'crossing the clear 049 gate'
        self.walk(s,ahead,True)
        return True

    def statue_in_lift(self,s,slot):
        statue = getattr(s,'statue',None)
        if not statue:
            return False
        return any(abs(statue[1]-target[0][1])<1.55 and
                   max(abs(statue[i]-target[0][i]) for i in (0,2))<1.15
                   for end in (slot-1,slot) if (target:=s.targets.get('lift'+str(end))))

    def restore_049_elevator_power(self,s,room,anchor):
        panel,_,_,visible,_ = s.targets['powerfeed']
        self.detail = 'restoring power to the 049 lifts'
        if visible and math.dist(s.eye,panel)<.63:
            self.manipulate(s,'powerfeed','y',-1)
            return
        generator = s.targets['generator'][0]
        depth = max((0,2),key=lambda i:abs(generator[i]-anchor[i]))
        across = 2-depth
        direction = math.copysign(1,anchor[across]-panel[across])
        stand = list(panel)
        stand[1] = s.pos[1]
        # Line up in the free aisle before approaching the far end of the
        # console. A diagonal from its north end hits the monitor and desk.
        if not self.remember.get('049_powerfeed_aligned'):
            stand[across] += 1.07*direction
            if self.go(s,stand,room,.20):
                self.remember['049_powerfeed_aligned'] = True
            return
        stand[across] += .51*direction
        self.walk(s,stand,False)

    def approach_049_card(self,s,anchor):
        step = self.remember.get('049_card_step',0)
        if step>=3:
            return False
        card = next(((i,p) for i,(name,p) in getattr(s,'items',{}).items()
                     if name=='key4' and abs(p[1]-s.pos[1])<1),None)
        if card is None:
            return False
        item,key = card
        if s.closest_item==item or item in s.item_los and math.dist(s.eye,key)<1.02:
            return False
        axis = max((0,2),key=lambda i:abs(key[i]-anchor[i]))
        along = 2-axis
        side = math.copysign(1,key[axis]-anchor[axis])
        inward = math.copysign(1,anchor[along]-key[along])
        # The generator and card are in adjacent alcoves with a dividing
        # wall. Leave through the far doorway and re-enter by the central
        # aisle. Both doorway approaches are present in the stock graph.
        lane = ((anchor[along],key[axis]+3.78*side),
                (key[along]-.85*inward,anchor[axis]+.875*side),
                (key[along],key[axis]-.72*side))
        target = list(s.pos)
        target[along],target[axis] = lane[step]
        self.detail = 'using the central aisle to reach the level-four card from the other side'
        if step<2:
            arrived = self.go(s,target,s.room_id,.36)
        else:
            arrived = flat(s.pos,target)<.20
            if not arrived:
                self.walk(s,target,False)
        if arrived:
            self.remember['049_card_step'] = step+1
        return True

    def wait_for_surveillance_049(self, s):
        event = s.events.get('room2sl')
        if not event or event[2] != 0 or event[1] < 1:
            return False
        lower = s.doors.get(s.roomdoors.get(0))
        upper = s.doors.get(s.roomdoors.get(1))
        if not lower or not upper or s.pos[1] < upper.pos[1] - .45:
            return False
        doctors = [pos for kind, pos, state, idle, visible in s.npcs if kind == 10 and not idle]
        # Exiting cover can produce footsteps audible through walls. In the
        # real run the doctor was seven units from the stair door but still
        # only five from the player. Stock hearing extends to 8 + 4 on sprint.
        if event[1] >= 6 and all(pos[1] < lower.pos[1] + .8
                and flat(pos, lower.pos) > 11 and flat(pos, s.pos) > 12
                for pos in doctors):
            if not self.remember.get('surveillance_049_clear'):
                self.remember['surveillance_049_clear'] = True
                self.route.clear()
                self.last_path_at = 0
            return False
        origin = self.graph.rooms[s.room_id][1]
        dx, dz = upper.pos[0]-lower.pos[0], upper.pos[2]-lower.pos[2]
        x_axis = 0 if abs(dx) < abs(dz) else 2
        z_axis = 2-x_axis
        x_sign = math.copysign(1, upper.pos[x_axis]-origin[x_axis])
        z_sign = math.copysign(1, upper.pos[z_axis]-lower.pos[z_axis])

        def room_point(x, z):
            p = list(origin)
            p[x_axis] += x_sign*x
            p[z_axis] += z_sign*z
            p[1] = upper.pos[1]+.302
            return p

        cover = room_point(4.6, 3.16)
        if self.remember.get('surveillance_049_clear'):
            # A newly active pursuit can invalidate the prior retreat while
            # still beside the post. Never send someone on the stairs back up.
            if event[1] != 7 or flat(s.pos, cover) > 1.1:
                return False
            self.remember.pop('surveillance_049_clear')
            self.remember['surveillance_cover_path'] = deque([cover])
        local_x = x_sign*(s.pos[x_axis]-origin[x_axis])
        self.detail = 'taking cover while 049 searches surveillance'
        if local_x < 2.45:
            if local_x < 1.3:
                self.go(s, upper.pos, s.room_id, .38)
            else:
                aligned = abs(s.pos[z_axis]-upper.pos[z_axis]) < .10
                self.walk(s, room_point(2.80 if aligned else 1.65, 1.0), False)
            return True
        # The post behind the outer upper hallway occludes the scripted patrol
        # from the stair landing to the monitor room. Enter at the nearest end
        # of the post, then stay quiet until the doctor's return trip is clear.
        if 'surveillance_cover_path' not in self.remember:
            side = 6.0 if local_x > 4.6 else 2.75
            approach = [] if flat(s.pos, cover) < .23 else [
                room_point(side, 1.0), room_point(side, 3.12), cover]
            self.remember['surveillance_cover_path'] = deque(approach)
        path = self.remember['surveillance_cover_path']
        while path and flat(s.pos, path[0]) < .22:
            path.popleft()
        if path:
            self.walk(s, path[0], False)
            return True
        self.stop()
        if not s.crouch and time.monotonic()-self.remember.get('surveillance_crouch_at', 0) > .75:
            self.remember['surveillance_crouch_at'] = time.monotonic()
            self.io.tap('crouch')
        return True

    def cross_surveillance_upper_door(self, s):
        if self.remember.get('crossed_surveillance_upper'):
            return False
        door_id = s.roomdoors.get(1)
        door = s.doors.get(door_id)
        if not door or not door.open or abs(s.pos[1]-door.pos[1]-.3) > .65:
            return False
        buttons = list(s.buttons.get(door_id, {}).values())
        if len(buttons) != 2:
            return False
        axis = 0 if abs(buttons[0][0]-buttons[1][0]) < abs(buttons[0][2]-buttons[1][2]) else 2
        along = 2-axis
        direction = math.copysign(1, s.targets['lockdown'][0][axis]-door.pos[axis])
        crossed = (s.pos[axis]-door.pos[axis])*direction
        if crossed > .32:
            self.remember['crossed_surveillance_upper'] = True
            self.route.clear()
            self.last_path_at = 0
            return False
        if crossed < -1.6 or abs(s.pos[along]-door.pos[along]) > 3.15:
            return False
        if door.swing < 70:
            self.stop()
            return True
        target = list(door.pos)
        target[1] = s.pos[1]
        # The next waypoint is diagonally behind a solid wall. Center on the
        # opening from this side before crossing far enough for the collider.
        aligning = crossed < .07 and abs(s.pos[along]-door.pos[along]) > .10
        target[axis] += direction * (-.48 if aligning else .65)
        self.detail = 'crossing the open upper surveillance doorway'
        self.walk(s, target, False)
        return True

    def wait_for_start_scene(self, s):
        if self.remember.get('start_scene_clear'):
            return False
        exit_door = s.doors.get(s.roomdoors.get(5))
        if exit_door is None:
            return False
        origin = self.graph.rooms[s.room_id][1]
        x, y, z = (v - c for v, c in zip(s.pos, origin))
        if self.fast and y>1.43 and x>5.20:
            self.detail='cutting diagonally across the upper landing'
            x_aim,z_aim = (10.33,2.43) if x>10.50 else (5.08,.29)
            self.walk(s,(origin[0]+x_aim,s.pos[1],origin[2]+z_aim),True,watch_statue=False)
            return True
        if not exit_door.open and (self.fast or exit_door.swing <= 0):
            # The graph's center can be visible behind the observation glass
            # even when the walkable lane bends along its north edge.
            if self.remember.get('waiting_for_guard') and s.pos[1]-origin[1]<.70:
                corner = (origin[0]+.13,s.pos[1],origin[2]+4.04)
                if s.pos[0]-corner[0]>.32:
                    self.detail = 'following the floor lane around the end of the observation glass'
                    self.walk(s,corner)
                    return True
            self.remember['start_scene_clear'] = True
            self.stationary_at = None
            self.route.clear()
            self.route_key = None
            return False
        # 173_opt.rmesh's actual 173scene_activated trigger advances the
        # scene by itself once entered. It is on the safe upper landing.
        in_trigger = 4.75 < x < 5.5 and 1.46875 < y < 3 and -.75 < z < 1.25
        if in_trigger or self.fast and x<=5.20:
            self.remember['waiting_for_guard'] = True
        if self.remember.get('waiting_for_guard'):
            # Descend while the stock scene runs. Stop beside the lower
            # observation desks, outside the native 2.5-unit attack at exit.
            stairs = origin[0]+4.75,s.pos[1],origin[2]+3.91
            cover = origin[0]+(1.61 if self.fast else 2.75),s.pos[1],origin[2]+(4.30 if self.fast else 4.03)
            statue = getattr(s,'statue',None)
            gaze = ((statue[0],min(statue[1]+.45,s.eye[1]),statue[2]) if self.fast and statue
                    else (origin[0]+.23,origin[1]+.45,origin[2]+3.00))
            if y>.62 or z<3.74:
                self.detail = 'descending beside the observation-room wall during the opening'
                if self.fast:
                    self.walk(s,stairs,True,look_at=gaze if y<1.4 else None,watch_statue=y<1.4)
                else:
                    self.walk(s,stairs,self.fast)
            elif flat(s.pos,cover)>.16:
                self.detail = 'moving to the lower observation room cover'
                self.walk(s,cover,self.fast,look_at=gaze if self.fast else None)
            else:
                self.detail = 'watching the opening from the lower observation room'
                if self.fast and self.single_card_914 and 'paper' in s.inv and not self.remember.get('opening_paper_done'):
                    started = self.remember.setdefault('opening_paper_started',getattr(s,'tick',0))
                    if getattr(s,'tick',0)-started < 95:
                        self.equip(s,'paper',drop=True)
                        return True
                    self.remember['opening_paper_done'] = True
                self.stop()
                self.aim(s,gaze,tracking=True)
            return True
        # The open doorway on this landing is centered at local (5.4375, .25).
        # Its perpendicular neighbor is visible from across a solid wall.
        if 5.5 <= x <= 6.5 and 1.46 < y < 2.1 and -.7 < z < 1.8:
            aim_x, aim_z = (6.0, .25) if abs(z-.25) > .24 else (5.16, .25)
            self.detail = 'aligning with the open door on the upper landing'
            self.walk(s, (origin[0]+aim_x, s.pos[1], origin[2]+aim_z), sprint=False)
            return True
        return False

    def early_106(self, s, stage):
        """Return None while the ordinary route is approaching the native sinkhole."""
        room = self.graph.room(stage)
        sink = s.room_events.get((room, '106sinkhole'))
        surveillance = s.events.get('room2sl')
        if '106sinkhole' not in s.capabilities or sink is None or surveillance is None:
            raise ValueError('提前走 106 缺少本局陷坑或监控室的原生事件')
        def mark(event, **fields):
            self.remember[event] = True
            if self.write:
                self.write(event, sequence=s.sequence, room=s.room, **fields)

        if not self.remember.get('early_106_locked'):
            if surveillance[2] != 1:
                raise ValueError('抵达陷坑前未确认轻收容区仍处于封锁')
            mark('early_106_locked', state3=surveillance[2])
        if s.room == 'pocketdimension':
            if not self.remember.get('early_106_sinking'):
                raise ValueError('进入口袋前没有观察到指定陷坑的下沉过程')
            if not self.remember.get('early_106_pocket'):
                mark('early_106_pocket')
            self.walk_pocket_exit(s)
            return False
        if self.remember.get('early_106_pocket'):
            if s.room_id != self.graph.room(stage['exit']) or surveillance[2] != 0:
                raise ValueError('口袋出口与本局原生隧道不符，或轻收容区尚未解锁')
            self.stop()
            mark('early_106_exit', state3=surveillance[2], xyz=s.pos)
            return True
        if surveillance[2] != 1:
            raise ValueError('陷坑进入口袋前轻收容区已解锁')
        if s.room_id != room:
            return None
        center = self.graph.rooms[room][1]
        if flat(s.pos, center) < .5 and sink[1] > 0:
            self.detail = 'waiting for the active SCP-106 sinkhole to finish'
            if sink[1] >= 1.5 and not self.remember.get('early_106_sinking'):
                mark('early_106_sinking', state2=sink[1], xyz=s.pos)
            self.stop()
        else:
            self.detail = 'walking to the native SCP-106 sinkhole'
            self.walk(s, center)
        return False

    def gate_tunnel_door(self, s, tunnel):
        if not tunnel:
            return False
        end = tunnel[0]
        for door_id,door in getattr(s,'doors',{}).items():
            if door.room != s.room_id or door.card or metric(s.pos,door.pos) > 1.9:
                continue
            axis = max((0,2),key=lambda index:abs(end[index]-door.pos[index]))
            if (abs(end[2-axis]-door.pos[2-axis]) > .25
                    or abs(end[1]-door.pos[1]) > .6 or flat(end,door.pos) < 10):
                continue
            sign = math.copysign(1,end[axis]-door.pos[axis])
            progress = sign*(s.pos[axis]-door.pos[axis])
            if progress >= .32:
                continue
            if not door.open:
                self.detail = 'opening the Gate A tunnel door'
                self.button(s,door_id)
                return True
            if door.swing >= 70 and progress > -1.45:
                self.remember['crossing_doorway'] = (door_id,axis,sign)
                return self.cross_open_door(s)
        return False

    def gate_emergence_lane(self,s):
        target = s.targets.get('106_emergence')
        if not target or getattr(s,'seed',None)!='PC011100000110T' or self.remember.get('gate_emergence_clear'):
            return False
        x,y,z = target[0]
        if abs(s.pos[1]-y)>1.0 or not -.8<s.pos[0]-x<1.8 or abs(s.pos[2]-z)>1.7:
            return False
        setback = s.pos[2]<z+.83 and s.pos[0]>x-.32
        if not setback and s.pos[0]<x-.72:
            self.remember['gate_emergence_clear'] = True
            return False
        self.detail = 'passing to the side of the scripted SCP-106 emergence'
        waypoint = x+(.42 if setback else -1.02),s.pos[1],z+.99
        self.walk(s,waypoint)
        return True

    def west_pit_lane(self,s,next_room):
        center = self.graph.rooms[s.room_id][1]
        other = self.graph.rooms[next_room][1]
        if not (abs(center[0]-88)<.1 and abs(center[2]-56)<.1 and other[0]>center[0]
                and abs(other[2]-center[2])<.1):
            return False
        # Follow the exterior of the native diamond-shaped opening rather
        # than cutting through its corner when the runner is at full speed.
        points = ((85.62,55.80),(87.89,53.46),(88.35,53.60),
                  (90.30,55.61),(90.83,55.84))
        key = 'west_pit_lane'
        index = self.remember.get(key,0)
        while index<len(points):
            x,z = points[index]
            target = x,s.pos[1],z
            if flat(s.pos,target)>.20:
                self.detail = 'running around the outside edge of the pit'
                self.walk(s,target)
                return True
            index+=1
            self.remember[key]=index
        return False

    def step(self,s,stage):
        goal=stage['goal']
        self.keep_sprint = self.fast and getattr(s,'mask',0)==2
        self.next_burst=(0,0,False)
        if goal == 'early_106':
            result = self.early_106(s,stage)
            if result is not None:
                return result
            if self.fast and s.room in ('room1123','room2scps2'):
                self.blink_behind_sinkhole_door(s)
        if self.fast and goal!='early_106' and s.room=='pocketdimension':
            raise PocketRouteMiss('SCP-106 caught the runner after the planned pocket exit')
        if self.walk_pocket_exit(s):
            return False
        if self.remember.pop('left_through_pocket', False):
            self.remember.pop('079_entry_step',None)
            self.remember.pop('079_return_step',None)
            self.leg = self.graph.route_after_pocket(s, self.graph.room(stage))
            if self.write:
                self.write('route_after_pocket', sequence=s.sequence, goal=goal,
                           rooms=[self.graph.rooms[r] for r in self.leg])
        aid_rooms = ('tunnel','room2pipes2','room4pit','checkpoint2','room2poffices','room2ccont') if self.fast else ('tunnel','room2pipes2')
        if (s.room in aid_rooms and goal in ('pickup_key4','pickup_key5','remote_off','speak_079')
                and self.use_first_aid(s,after_pocket=s.room=='tunnel' and 'key5' in s.inv)):
            return False
        if self.fast and goal=='gate_a' and s.room=='room2ccont':
            self.blink_before_control_descent(s)
            next_hop=next((hop for hop in stage['path'] if hop['room']=='room3servers2'),None)
            if next_hop and self.wait_for_gate_patrol(s,self.graph.room(next_hop)):
                return False
        if self.continue_door_card(s):
            return False
        if self.fast and goal=='remote_on' and s.room=='room2cafeteria':
            self.blink_before_control_hall(s)
        if self.fast and s.room=='room2ccont' and goal in ('remote_off','remote_on'):
            if self.approach_control_stairs(s):
                return False
            self.blink_on_control_landing(s)
        if self.cross_open_door(s) or self.close_testroom_exit(s,stage):
            return False
        if not self.fast and goal in ('pickup_key4','remote_off') and self.repel_106_after_pocket(s,stage):
            return False
        if s.room == 'room079' and goal == 'remote_on' and not self.walk_079(s,leaving=True):
            return False
        if s.room == '008' and goal == 'remote_off' and self.leave_008(s):
            return False
        if s.room == 'start' and self.wait_for_start_scene(s):
            return False
        if s.room == 'room2sl' and goal != 'release_lcz' and self.wait_for_surveillance_049(s):
            return False
        if s.room=='room2ccont' and goal=='gate_a':
            if self.wait_for_control_patrol(s) or self.leave_control_room(s):
                return False
        if s.room=='room2testroom2' and goal.startswith('refine_') and 'key2' in s.inv and self.leave_key2_room(s):
            return False
        if s.room=='gatea' and goal=='gate_a':
            self.allowed_rooms={s.room_id}
            finale = s.events.get('gatea',(0,0,0))[2]
            tunnel = s.targets.get('tunnel')
            if finale >= 2:
                self.stop()
            elif self.fast and self.gate_emergence_lane(s):
                return False
            elif self.gate_tunnel_door(s,tunnel):
                return False
            elif finale == 1 and tunnel and flat(s.pos,tunnel[0]) < 8.5 and abs(s.pos[1]-tunnel[0][1]) < 1:
                # The last authored waypoint ends 7.69 units from the pivot.
                # Walk another metre down the same open tunnel to cross the game's
                # 7.0-unit trigger, then allow its scripted CI sequence to finish.
                self.walk(s, tunnel[0], sprint=False)
            else:
                self.target(s,'tunnel',1.7)
            return False
        room=self.graph.room(stage)
        anchor=self.graph.rooms[room][1]
        if s.room_id!=room:
            if self.leg is None:
                path = stage['path']
                if s.room=='room049' and stage.get('elevator_exits'):
                    if s.pos[1]<-.65:
                        self.detail = 'waiting for the 049 elevator to reach the upper floor'
                        self.stop()
                        return False
                    center = self.graph.rooms[s.room_id][1]
                    exits = stage['elevator_exits']
                    path = max(exits,key=lambda exit: ((exit[1]['x']-center[0])*(s.pos[0]-center[0])
                                                      +(exit[1]['z']-center[2])*(s.pos[2]-center[2])))
                self.leg=[]
                for hop in path:
                    rid=self.graph.room(hop)
                    expected=(8*hop['gx'],0,8*hop['gy'])
                    if flat(expected,self.graph.rooms[rid][1])>.5:
                        raise ValueError(f"Live room layout differs from scan for {hop['room']} at {expected}")
                    self.leg.append(rid)
            if s.room_id not in self.leg:
                raise ValueError(f"Unexpected room {s.room}: left planned corridor on {goal}")
            current=self.leg.index(s.room_id)
            if current+1>=len(self.leg):
                raise ValueError('Room sequence ends before its requested destination')
            next_room=self.leg[current+1]
            self.allowed_rooms={s.room_id,next_room}
            self.detail='travelling via '+self.graph.rooms[next_room][0]
            if s.room.startswith('room2tesla') and self.cross_tesla(s,next_room):
                return False
            if self.fast and s.room=='room4pit' and self.west_pit_lane(s,next_room):
                return False
            if s.room == 'room966' and self.cross_966_reader(s,next_room):
                return False
            if self.blink_before_servers(s,next_room):
                return False
            if goal=='gate_a' and s.room=='room3servers2' and self.wait_for_gate_patrol(s,next_room):
                return False
            if self.watch_corridor(s,next_room):
                return False
            destination = self.graph.rooms[next_room][1]
            if goal=='pickup_key4' and next_room==room:
                # The upper hand scanner splits the original room's two
                # entrances. Reach the lift lobby on our side first.
                origin = self.graph.rooms[s.room_id][1]
                destination = tuple(a+.60*(b-a) for a,b in zip(origin,destination))
            self.go(s,destination,next_room)
            return False
        self.allowed_rooms={room}
        if goal=='pickup_mask_key1':
            return self.pickup(s,'gasmask',room,anchor,('key1',)) and self.pickup(s,'key1',room,anchor)
        if goal in ('pickup_key2','pickup_key5','pickup_hand'):
            return self.pickup(s,goal[7:],room,anchor)
        if goal in ('refine_omni_mask','refine_key2_mask','refine_level5_mask'):
            self.detail='914 '+self.phase
            return self.refine(s,omni=goal=='refine_omni_mask',level_five=goal=='refine_level5_mask')
        if goal=='pickup_key4':
            return self.basement(s,room,anchor)
        if goal=='release_lcz':
            if s.events.get('room2sl',(0,0,1))[2]==0 and s.targets.get('lockdown',(None,1))[1]<0:
                return True
            # The authored NPC links cross straight through the ground-floor
            # stair door and can skip the reader waypoint at the upper door.
            for slot in (0, 1):
                door_id = s.roomdoors.get(slot)
                door = s.doors.get(door_id)
                if (door and not door.open and not door.locked
                        and abs(s.pos[1] - door.pos[1] - .3) < .75
                        and flat(s.pos, door.pos) < 1.85):
                    self.detail = 'opening surveillance stair door ' + str(slot)
                    self.button(s, door_id)
                    return False
            if self.cross_surveillance_upper_door(s):
                return False
            self.manipulate(s,'lockdown','y',-1)
        elif goal=='contain_008':
            return self.contain_008(s)
        elif goal in ('remote_on','remote_off'):
            want=goal=='remote_on'
            if bool(s.remote)==want:
                lighting = s.events.get('room2ccont')
                if lighting and not lighting[1] and 'secondary_lights' in s.targets:
                    self.detail = 'turning the facility lights back on at the separate lever'
                    if not 0 < lighting[0] < 200:
                        self.manipulate(s,'secondary_lights','y',1)
                    else:
                        self.stop()
                    return False
                if not want:
                    return True
                if s.events.get('gateaentrance',(0,0,0))[2]>0:
                    return True
                self.stop()
            else:
                self.manipulate(s,'remote','y',1 if want else -1)
        elif goal=='speak_079':
            if s.events.get('room079',(0,0))[1]>=1:
                return True
            self.walk_079(s)
        elif goal=='gate_a':
            shutter = s.roomdoors.get(1)
            door = s.doors.get(shutter)
            if door and not door.open:
                self.button(s,shutter)
            elif door and door.swing < 80:
                self.stop()
            else:
                self.lift(s,0)
        else:
            raise ValueError('Unknown route goal '+goal)
        return False


def run(args):
    plan=json.loads(args.route.read_text(encoding='utf-8'))
    game=args.game.resolve()
    if not plan.get('stages') or plan['stages'][-1]['goal']!='gate_a':
        raise ValueError('Route must finish at gate_a')
    args.log.parent.mkdir(parents=True,exist_ok=True)
    path=game/'CB-telemetry.tsv'
    slow_input=getattr(args,'slow_input',False)
    background=getattr(args,'background_process',None)
    prefix_tick=getattr(args,'prefix_tick',0)
    prefix_events=getattr(args,'prefix_events',())
    frame_timeout=getattr(args,'frame_timeout',20.0) if slow_input else 0
    if slow_input and frame_timeout<=0:
        raise ValueError('Frame timeout must be positive')
    fresh_age=max(2.0,frame_timeout)
    input_release=max(.6,frame_timeout)
    stale_after=max(args.stale,frame_timeout*3)
    started=time.monotonic()
    log=args.log.open('a',encoding='utf-8',buffering=1)
    def record(kind,**data):
        line=dict(kind=kind,elapsed=round(time.monotonic()-started,3),**data)
        log.write(json.dumps(line,ensure_ascii=False)+'\n')
        if kind!='position':
            print(json.dumps(line,ensure_ascii=False),flush=True)
    io,pilot=None,None
    previous=None
    graph=None
    idx=0
    last_new=time.monotonic()
    last_log=0
    last_room=''
    alive_since=None
    foreground_error=None
    tesla_seen=False
    try:
        record('waiting',seed=plan['seed'])
        while True:
            now=time.monotonic()
            if io is not None and not io.foreground():
                raise InterruptedError('Background game exited' if background else 'Game lost keyboard focus')
            if background and io is not None and now-last_new >= .16:
                prompt = io.continue_loading(getattr(args,'run_token',None))
                if prompt is not None:
                    last_new = time.monotonic()
                    record('loading_continue', tick=prompt, key='space')
            if now-last_new>stale_after:
                if foreground_error is not None:
                    raise InterruptedError(str(foreground_error))
                raise TimeoutError('No fresh complete telemetry: confirm the instrumented EXE is in a loaded game')
            parsed=rows(path,'sample')
            if not parsed or (time.time()-path.stat().st_mtime)>fresh_age:
                if io is not None and now-last_new>input_release:
                    io.release_all()
                time.sleep(.025)
                continue
            s=State(parsed)
            if previous is not None and s.sequence==previous:
                if io is not None and now-last_new>input_release:
                    io.release_all()
                time.sleep(.007 if plan.get('difficulty')=='keter' and background else .018)
                continue
            if previous is not None and s.sequence<previous:
                raise ValueError('Game restarted during attempt')
            if s.seed!=plan['seed']:
                raise ValueError(f'Live seed {s.seed!r} differs from route seed {plan["seed"]!r}')
            if graph is None or graph.rev!=s.graph_rev:
                compiled=rows(game/'CB-map.tsv','graph')
                if not compiled or int(compiled[0][1])!=s.graph_rev:
                    time.sleep(.025)
                    continue
                graph=Graph(compiled)
                if graph.seed!=s.seed:
                    raise ValueError('Live graph and telemetry seed differ')
                if pilot:
                    pilot.graph=graph
                    pilot.blocked.clear()
                    pilot.route.clear()
                    pilot.route_key=None
            if s.one_life_invalid:
                raise ValueError('One-life attempt invalidated: ' + s.one_life_invalid)
            if s.god or s.noclip:
                raise ValueError('God mode / noclip active')
            if io is None:
                if prefix_tick:
                    from runner_core import tape_status
                    status=tape_status(game)
                    if status[0:2]==['diverged',args.run_token]:
                        raise ValueError(f'The fresh 914 prefix diverged at tick {status[2]}, query {status[3]}')
                    if status[0:2]!=['handoff',args.run_token] or s.tick < prefix_tick:
                        previous,last_new=s.sequence,now
                        continue
                if s.ending or s.kill<0 or s.contained or s.menu or not s.playable or s.inv_open:
                    raise ValueError('Start with a fresh playable run and menus closed')
                if prefix_tick:
                    if s.room!=args.prefix_room or s.mask!=2 or not {'key6','supergasmask'}<=s.inv.keys():
                        raise ValueError('The fresh replay did not reproduce the handoff room, mask and Omni')
                    if s.room=='914' and 'firstaid' not in s.inv:
                        raise ValueError('The fresh 914 replay did not reproduce the first aid pickup')
                    if s.room=='room2ccont' and (not s.remote or not s.events.get('gateaentrance',(0,0,0))[2]):
                        raise ValueError('The fresh replay did not restore the remote controls for Gate A')
                elif s.room!='start' or any(key.startswith('key') for key in s.inv):
                    raise ValueError('A fresh post-intro start without access cards is required')
                try:
                    def read_frame():
                        snapshot=rows(path,'sample')
                        return State(snapshot) if snapshot else None

                    if background:
                        from background_input import BackgroundInput
                        candidate=BackgroundInput(game,s.display,read_frame,lambda: background.poll() is None)
                    else:
                        candidate=WinInput()
                    # Until the first native hand icon reveals GraphicWidth and
                    # GraphicHeight, scale inventory using the configured mode.
                    cfg=configparser.ConfigParser(strict=False, interpolation=None)
                    try:
                        cfg.read(game/'options.ini', encoding='latin-1')
                        width=cfg.getint('options','width')
                        height=cfg.getint('options','height')
                        if width>0 and height>0:
                            candidate.world_render_size=(width,height)
                    except (ValueError,configparser.Error):
                        pass
                    if s.display:
                        candidate.world_render_size=s.display
                    if slow_input and not background:
                        candidate.frame_reader=read_frame
                        candidate.frame_timeout=frame_timeout
                        candidate.hand_timeout=frame_timeout*2
                    if not background and getattr(args,'pid',None) is not None:
                        owner=ctypes.c_ulong(0)
                        candidate.u.GetWindowThreadProcessId(candidate.hwnd,ctypes.byref(owner))
                        if owner.value!=args.pid:
                            raise RuntimeError(f'Foreground game PID {owner.value} differs from launched PID {args.pid}')
                    io=candidate
                except RuntimeError as focus_error:
                    foreground_error=focus_error
                    if now-started>args.stale:
                        raise InterruptedError(str(focus_error)) from focus_error
                    time.sleep(.08)
                    continue
                pilot=Pilot(io,game,graph,record)
                pilot.fast = plan.get('difficulty')=='keter' and bool(background)
                pilot.single_card_914 = bool(plan.get('single_card_914'))
                alive_since=time.monotonic()
                if prefix_tick:
                    for event in prefix_events:
                        log.write(json.dumps(dict(event,replayed_prefix=True),ensure_ascii=False)+'\n')
                        idx+=event['kind']=='checkpoint'
                    record('prefix_handoff',tick=s.tick,room=s.room,inventory=list(s.inv),
                           prefix_ticks=prefix_tick,trace_ticks=int(status[3]))
                else:
                    record('start',seed=s.seed,player=s.pos,room=s.room,waypoints=len(graph.ways),
                           graphics=s.graphics)
            previous,last_new=s.sequence,now
            if (s.scp106 and not tesla_seen
                    and (s.scp106[2] or s.room.startswith('room2tesla') and s.scp106[0]<=-10000)):
                tesla_seen=True
                record('tesla_repels_106',sequence=s.sequence,room=s.room,
                       native_state=s.scp106[0],contained=bool(s.contained))
            stage=plan['stages'][idx]
            if s.ending:
                passed=s.ending=='A1' and idx==len(plan['stages'])-1 and s.room=='gatea' and not s.contained
                record('end',outcome=s.ending,verified=passed,wall_seconds=round(now-alive_since,3),sequence=s.sequence)
                return 0 if passed else 2
            if s.kill<0:
                raise RuntimeError('Player died before A1')
            if not can_probe_look(s):
                io.look_probe = io.cursor_probe = None
            if s.menu:
                raise InterruptedError('Game paused')
            stage_limit = args.stage_timeout + (150 if stage['goal']=='gate_a' else 0)
            if now-pilot.stage_time>stage_limit:
                raise TimeoutError(f"Stage {stage['goal']} timed out at {s.room} {s.pos}; {pilot.detail}")
            if now-last_log>=1.0 or last_room!=s.room:
                record('position',stage=stage['goal'],room=s.room,xyz=s.pos,seq=s.sequence,
                       inventory=list(s.inv),intent=pilot.detail,phase=pilot.phase,
                       target=pilot.intent_target,next_waypoint=pilot.route[0] if pilot.route else None,
                       heading=s.yaw,pitch=s.pitch,closest_door=s.closest_door,closest_item=s.closest_item,
                       injuries=s.injuries,bloodloss=s.bloodloss,
                       graphics=s.graphics,tick=s.tick,
                       secondary_lights=s.events.get('room2ccont',(0,None))[1],
                       scp106=s.scp106, scp106_pos=s.scp106_pos, statue=s.statue, pocket_event=s.events.get('pocketdimension') if s.room=='pocketdimension' else None,
                       patrols=[(pos,state) for kind,pos,state,_,_ in s.npcs if kind==8],
                       intended_keys=sorted(io.held),observed_keys=sorted(io.physical_movement()),
                       game_keys=s.input_keys,contacts=s.contacts,
                       stuck_seconds=round(now-pilot.stationary_since,1),live_rooms=sorted(pilot.allowed_rooms or ()))
                last_log,last_room=now,s.room
            step_done=pilot.step(s,stage)
            if pilot.fast:
                io.world_burst(*pilot.next_burst)
            if step_done:
                record('checkpoint',index=idx,goal=stage['goal'],seq=s.sequence,room=s.room,inventory=list(s.inv))
                if idx+1>=len(plan['stages']):
                    raise ValueError('Route ended without an in-game ending')
                idx+=1
                pilot.stop()
                pilot.reset()
    except RefinementMiss as e:
        record('rng_miss',reason=str(e),goal=plan['stages'][idx]['goal'])
        return 4
    except PocketRouteMiss as e:
        record('pocket_route_miss',reason=str(e),goal=plan['stages'][idx]['goal'])
        return 4
    except (ValueError,RuntimeError,TimeoutError,InterruptedError,OSError,KeyboardInterrupt) as e:
        cancelled=isinstance(e,(InterruptedError,KeyboardInterrupt))
        record('stopped',reason=str(e) or 'Interrupted',stage=plan['stages'][idx]['goal'],
               cancelled=cancelled,exception=type(e).__name__)
        return 3 if cancelled else 2
    finally:
        if io:
            io.release_all()
        log.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',type=Path,required=True)
    parser.add_argument('--slow-input',action='store_true',help='Wait for actual simulated input frames, for very slow machines')
    parser.add_argument('--frame-timeout',type=float,default=20,help='Seconds per frame in slow-input mode')
    parser.add_argument('--pid',type=int,help='Only send input to this Windows game process')
    parser.add_argument('--route',type=Path,required=True)
    parser.add_argument('--log',type=Path,default=Path('attempt.jsonl'))
    parser.add_argument('--stage-timeout',type=float,default=210)
    parser.add_argument('--stale',type=float,default=25)
    sys.exit(run(parser.parse_args()))
