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

from navigation import Graph, State, flat, metric, rows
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
    """Both real access cards became Mastercards on Very Fine."""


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

    def stop(self):
        self.io.set_keys([])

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

    def aim(self,s,p,level=False):
        dx,dz = p[0]-s.eye[0],p[2]-s.eye[2]
        yaw=math.degrees(math.atan2(-dx,dz))
        pitch=0.0 if level else clamp(-math.degrees(math.atan2(p[1]-s.eye[1],math.hypot(dx,dz))),-69,69)
        dyaw=(yaw-s.yaw+180)%360-180
        dpitch=pitch-s.pitch
        gain=max(.08,(s.sens+.6)*.30)
        mx=round(clamp(-.48*dyaw/gain,-95,95))
        my=round(clamp(.48*dpitch/gain,-65,65))*(-1 if s.invert else 1)
        if hasattr(s, 'sequence'):
            gameplay = can_probe_look(s)
            change = self.io.observe_look(s.sequence,s.yaw,s.pitch,mx,my,gameplay,s.invert)
            if change is True and self.write:
                method = 'GetCursorPos/SetCursorPos' if self.io.use_cursor_steps else 'SendInput'
                self.write('mouse_transport', method=method, sequence=s.sequence)
            elif isinstance(change,str) and self.write:
                self.write('mouse_axis', axis=change, sequence=s.sequence)
        if mx or my:
            if max(abs(mx),abs(my))>=9:
                self.io.look(mx,my,duration=.070)
            else:
                self.io.mouse_move(mx,my)
        return dyaw,dpitch

    def walk(self,s,p,sprint=True,*,corner=False,look_at=None):
        if sprint and s.crouch and time.monotonic() - self.last_stand > .55:
            # Stock crouch toggles and automatically disables sprint. A low
            # pickup must not leave the rest of the route in crouch mode.
            self.last_stand = time.monotonic()
            self.io.tap('crouch')
        statue = self.testroom_statue(s)
        nearby = [(n,q) for n,q,state,idle,visible in s.npcs
                  if not idle and visible and abs(q[1]-s.pos[1])<2.4 and flat(s.pos,q)<6]
        if statue is None:
            statue = next((q for n,q in nearby if n==1), None)
        if statue is not None or look_at is not None:
            # Choose movement independently of the fixed statue or door gaze.
            if statue is not None:
                self.aim(s,(statue[0],statue[1]+.5,statue[2]))
                dx,dz = p[0]-s.pos[0],p[2]-s.pos[2]
                width = math.hypot(dx,dz)
                if look_at is None and width>.8 and abs(statue[1]-s.pos[1])<.48:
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
            sprinting = (statue is not None and distance > 1.1
                         or corner and statue is None and 'forward' in keys and distance > .45)
            if keys and sprint and sprinting and getattr(s,'stamina',0)>12:
                keys.append('sprint')
            self.io.set_keys(keys)
            return
        if any(n==9 for n,q in nearby):
            # A lowered view avoids the face while following the waypoint heading.
            sight=(p[0],s.eye[1]-1.25*flat(s.pos,p),p[2])
            yaw,_=self.aim(s,sight)
        else:
            yaw,_=self.aim(s,p,True)
        if 0<s.blink<95 and s.room!='room2testroom2' and not self.statue_in_sight(s) and time.monotonic()-self.last_blink>2.2:
            self.last_blink=time.monotonic()
            self.io.tap('blink')
        keys=[]
        turn = abs(yaw)
        if turn<65:
            keys.append('forward')
            distance = flat(s.pos,p)
            fleeing_106 = s.room == 'room966' and any(
                kind == 2 and not idle and state <= -10 and math.dist(s.pos, pos) < 5
                for kind, pos, state, idle, _ in s.npcs)
            if abs(yaw)<22 and s.stamina>12 and (sprint and distance>.9 or fleeing_106 and distance>.47):
                keys.append('sprint')
        if corner and not nearby and 28 <= turn <= 92:
            keys.append('left' if yaw > 0 else 'right')
        self.io.set_keys(keys)

    def testroom_statue(self, s):
        active = next((pos for kind,pos,state,idle,visible in s.npcs
                       if kind == 1 and not idle), None)
        if s.room == 'room2testroom2' and 'key2' in s.inv and active is not None:
            self.remember['testroom_exit_watch'] = True
        if not self.remember.get('testroom_exit_watch'):
            return None
        if active is None:
            # The native observer lists every NPC within 15 world units. An
            # absent statue can also have become idle in a scripted event.
            self.remember.pop('testroom_exit_watch', None)
            return None
        barrier = self.remember.get('testroom_barrier')
        if barrier:
            door_id, axis, sign = barrier
            door = s.doors.get(door_id)
            if (door and not door.open and door.swing <= 0
                    and (s.pos[axis]-door.pos[axis])*sign > .20
                    and (active[axis]-door.pos[axis])*sign < -.20):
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
                            and self.graph.rooms[s.room_id][0] in HALLWAYS and self.graph.rooms[next_room][0] in HALLWAYS)
        if door.swing < 70 or (not watching and not ordinary_hallway and progress < -.45):
            return False
        self.remember['crossing_doorway'] = (door_id,axis,sign)
        return self.cross_open_door(s)

    def wait_for_gate_patrol(self,s,next_room):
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
        patrol = any(kind==8 and not idle and abs(pos[1]-s.pos[1])<1.55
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

    def walk_pocket_exit(self, s):
        if s.room != 'pocketdimension':
            return False
        # Each central hallway is radial. In the Steam Perfect RNG mode,
        # reaching radius 1700/256 triggers the stock exit to the first tunnel.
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
        self.detail = 'walking out through a pocket-dimension hallway'
        self.walk(s,(origin[0],s.pos[1],origin[2]+8))
        return True

    def cross_tesla(self,s,next_room):
        event = s.room_events.get((s.room_id,'room2tesla'))
        if not event:
            return False
        center = self.graph.rooms[s.room_id][1]
        destination = self.graph.rooms[next_room][1]
        axis = max((0,2),key=lambda i:abs(destination[i]-center[i]))
        sign = math.copysign(1,destination[axis]-center[axis])
        progress = (s.pos[axis]-center[axis])*sign
        if progress>=1.34:
            return False
        phase = event[0]
        if self.remember.get('crossing_tesla')==s.room_id:
            far = list(center)
            far[1],far[axis] = s.pos[1],center[axis]+sign*1.70
            self.detail='sprinting across the Tesla gate between discharges'
            self.walk(s,far)
            return True
        approach = list(center)
        approach[1],approach[axis] = s.pos[1],center[axis]-sign*1.12
        if progress < -1.22 or abs(s.pos[2-axis]-center[2-axis])>.14:
            self.detail='approaching the safe edge of the Tesla trigger'
            self.walk(s,approach,False)
            return True
        if 70<=phase<93 and s.stamina>12:
            self.remember['crossing_tesla'] = s.room_id
            return self.cross_tesla(s,next_room)
        self.detail='waiting outside the Tesla arc for discharge'
        self.stop()
        if phase==0 and progress < -1.16:
            yaw,_ = self.aim(s,center,True)
            if abs(yaw)<15:
                self.io.tap('forward',duration=.045)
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
            if -1.65 < progress < .32 and abs(s.pos[along]-door.pos[along]) <= 1.05:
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
                self.walk(s,target,False,look_at=gaze)
                return True
            if (.32 <= progress <= .90 and door.swing >= 160 and not getattr(door,'card',0)
                    and getattr(s,'closest_door',0)==door_id and 0<s.blink
                    and time.monotonic()-self.last_click>.4 and not self.statue_in_sight(s)):
                self.detail = 'closing the door behind the player'
                self.io.click()
                self.last_click=time.monotonic()
                if self.write:
                    self.write('door_close_input', door=door_id, room=s.room)
        self.remember.pop('crossing_doorway')
        self.remember.pop('centered_doorway',None)
        return False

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
            patrol = any(kind==8 and not idle and abs(pos[1]-door.pos[1]) < 1.2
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

    def leave_key2_room(self,s):
        door_id = s.roomdoors.get(0)
        door = s.doors.get(door_id)
        buttons = list(s.buttons.get(door_id,{}).values())
        if not door or not door.open or door.swing<70 or len(buttons)!=2:
            return False
        axis = min((0,2),key=lambda i:abs(buttons[0][i]-buttons[1][i]))
        center = self.graph.rooms[s.room_id][1]
        sign = math.copysign(1,center[axis]-door.pos[axis])
        if -1.28<(s.pos[axis]-door.pos[axis])*sign<.32 and abs(s.pos[2-axis]-door.pos[2-axis])<.70:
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
        if time.monotonic()-self.last_click < .35:
            return False
        self.last_click=time.monotonic()
        if not s.inv_open:
            self.io.tap('inventory')
            return False
        x, y = self.io.inventory_slot(s.inv[item])
        if not self.io.cursor_visible():
            # The telemetry sample precedes DrawGUI and may be one frame behind.
            return False
        self.io.move_cursor(x, y, .11)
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
        if s.closest_door==door_id and ((not force and custom_axis is None) or s.closest_button==b):
            if gaze is not None:
                self.aim(s,gaze)
            # A closed door gives a natural opportunity to blink early. The
            # live line-of-sight observation overrides any rehearsal timing.
            if (not d.open and not force and 0<s.blink<210 and s.room!='room2testroom2'
                    and not self.remember.get('testroom_exit_watch') and not self.statue_in_sight(s)
                    and time.monotonic()-self.last_blink>2.2):
                self.stop()
                self.last_blink=time.monotonic()
                self.io.tap('blink')
                return False
            if (s.blink < 0 or getattr(s, 'menu', False) or getattr(s, 'inv_open', False)
                    or not getattr(s, 'playable', True) or time.monotonic()-self.last_click <= .38):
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
            if getattr(self.io, 'frame_reader', None):
                # Let the door consume the release before another click.
                self.io.frames(2)
            self.last_click=time.monotonic()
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
        pair = self.route[0],self.route[1]
        following = self.graph.ways[pair[1]]
        span = flat(following.pos,way.pos)
        # A stock junction's exit door can be outside the native visibility
        # sample radius. Use the authored center-to-door link and end the
        # arc well inside the junction, before approaching the door itself.
        exit_spoke = (following.door and pair[1] in way.neighbors and 2.0 < span < 4.6
                      and flat(way.pos,self.graph.rooms[s.room_id][1]) < .45)
        visible_lane = not following.door and following.room == s.room_id and pair[1] in s.visible
        if (not (exit_spoke or visible_lane) or abs(following.pos[1]-way.pos[1]) > .20
                or any(not idle and visible for _,_,_,idle,visible in s.npcs)):
            self.remember.pop('hallway_turn',None)
            return None
        if self.remember.get('blocked_turn') == pair:
            return None
        cached = self.remember.get('hallway_turn')
        if cached is None or cached[0] != pair:
            distance = flat(s.pos,way.pos)
            if not .66 < distance < 1.64 or span < .85:
                return None
            incoming = (way.pos[0]-s.pos[0],way.pos[2]-s.pos[2])
            outgoing = (following.pos[0]-way.pos[0],following.pos[2]-way.pos[2])
            cosine = (incoming[0]*outgoing[0]+incoming[1]*outgoing[1])/(distance*span)
            if not -.42 < cosine < .87:
                return None
            # Round the intersection from the lane actually entered. The
            # authored corner shapes the curve without becoming a stop point.
            trim = min(1.48,.54*span)
            end = (way.pos[0]+outgoing[0]*trim/span,way.pos[1],
                   way.pos[2]+outgoing[1]*trim/span)
            samples = []
            for step in range(13):
                fraction = step/12
                weights = (1-fraction)**2, 2*fraction*(1-fraction), fraction**2
                samples.append(tuple(sum(weight*value for weight,value in zip(weights,coords))
                                     for coords in zip(s.pos,way.pos,end)))
            cached = pair,samples
            self.remember['hallway_turn'] = cached

        _,samples = cached
        if flat(s.pos,samples[-1]) < .32:
            self.remember.pop('hallway_turn',None)
            return True
        if time.monotonic()-self.stationary_since > 1.2:
            self.remember.pop('hallway_turn',None)
            self.remember['blocked_turn'] = pair
            return None

        nearest = min(range(len(samples)), key=lambda i:flat(s.pos,samples[i]))
        target = samples[min(nearest+4,len(samples)-1)]
        gaze = samples[nearest+7] if nearest+7 < len(samples) else following.pos
        self.detail = 'following a rounded line through the intersection'
        self.walk(s,target,corner=True,look_at=gaze)
        return False

    def go(self,s,p,room,threshold=.48,visible=False):
        self.intent_target = tuple(round(v,3) for v in p)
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
        if self.route:
            w=self.graph.ways[self.route[0]]
            d=s.doors.get(w.door)
            if (d and not s.can_use(d)) or now-self.stationary_since>self.stall_window:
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
        if (name=='key2' and s.room=='room2testroom2' and s.closest_item!=i
                and self.cross_key2_door(s,p)):
            return False
        nearest_type,nearest_pos=s.items.get(s.closest_item,('',None))
        # Two cards can both become Omni. If the spare physically blocks
        # the mask, take it first while reserving one slot for the mask.
        output_spare=(collecting_output and s.room=='914' and nearest_type in also_needed
                      and nearest_type in s.inv and s.inv_count<9
                      and flat(nearest_pos,anchor)<.75 and flat(p,anchor)<.75)
        if s.closest_item==i or output_spare or (nearest_type in also_needed and nearest_type not in s.inv):
            self.stop()
            if self.remember.get('framed_pickup') != s.closest_item and not self.statue_in_sight(s) and self.testroom_statue(s) is None:
                # Frame the item for the viewer. On the next native sample,
                # use the actual selected item even if it is off the crosshair.
                self.remember['framed_pickup'] = s.closest_item
                self.aim(s,s.items[s.closest_item][1])
                return False
            if time.monotonic()-self.last_click>.28:
                self.last_click=time.monotonic()
                self.io.click_target('item',self.game)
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
            reach = .85 if label in ('key', 'dial') else .57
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

    def refine(self, s, omni=False):
        required = ('key1', 'key2', 'gasmask') if omni else ('key2', 'gasmask')
        wanted = 'key6' if omni else 'key3'
        if wanted in s.inv and 'supergasmask' in s.inv:
            if s.mask != 2:
                self.equip(s, 'supergasmask')
                return False
            if (omni and getattr(s,'seed','')=='PC011100000110T' and 'firstaid' not in s.inv
                    and any(name=='firstaid' and flat(s.pos,pos)<5 for name,pos in s.items.values())):
                now = time.monotonic()
                if now-self.remember.setdefault('firstaid_pickup_started',now)<7:
                    return self.pickup(s,'firstaid',s.room_id,s.pos)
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
            if s.events.get('914', (0,))[0] > 0:
                self.stop()
                return False
            self.phase = 'collect'
        outputs = [name for name, pos in s.items.values() if flat(pos, output_pos) < .75]
        if omni and wanted not in s.inv and wanted not in outputs:
            if outputs.count('mastercard') >= 2 and 'supergasmask' in outputs:
                raise RefinementMiss('Both cards became Mastercards on Very Fine')
        for name in (wanted, 'supergasmask'):
            if name not in s.inv:
                self.pickup(s, name, s.room_id, output_pos, (wanted, 'supergasmask'), True)
                return False
        return False

    def use_first_aid(self,s):
        if 'firstaid' not in s.inv:
            return False
        if s.selected=='firstaid' and not s.inv_open:
            self.detail = 'applying the first aid kit'
            self.stop()
            return True
        if (getattr(s,'injuries',0)<=.55 and getattr(s,'bloodloss',0)<8) or any(
                kind in (1,2) and not idle and math.dist(s.pos,pos)<9
                for kind,pos,state,idle,visible in s.npcs):
            return False
        self.detail = 'using the first aid kit after the pocket dimension'
        self.equip(s,'firstaid')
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
            if flat(s.pos,point) > .16:
                self.detail = 'returning from SCP-079' if leaving else 'approaching SCP-079'
                self.walk(s,point,reader is None and flat(s.pos,point)>1.5)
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
        elif metric(s.pos,d.pos)>2:
            self.go(s,d.pos,s.room_id,.8)
        else:
            self.button(s,d_id,force=True)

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
            self.pickup(s,'key4',room,anchor)
        elif s.targets['powerfeed'][1]>0:
            self.manipulate(s,'powerfeed','y',-1)
        else:
            # When power is restored the first basement car approached opens
            # with 049 inside. Approach the car we took down, then take the far
            # car to emerge on the other side of the top floor's hand scanner.
            bait = self.remember.get('descent_lift', 0) + 1
            alternate = 4 - bait
            if 'escape_lift' not in self.remember:
                occupied = s.targets.get('lift' + str(bait))
                if occupied and any(n == 10 and not idle and state == 2
                                    and metric(pos, occupied[0]) < 2.6
                                    for n, pos, state, idle, visible in s.npcs):
                    self.remember['escape_lift'] = alternate
            self.lift(s, self.remember.get('escape_lift', bait))
        return False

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
        if not exit_door.open and exit_door.swing <= 0:
            # The alarm event has removed the guard and scientist and moved
            # 173 away if the player stayed outside its 2.5-unit danger radius.
            self.remember['start_scene_clear'] = True
            self.stationary_at = None
            return False
        origin = self.graph.rooms[s.room_id][1]
        x, y, z = (v - c for v, c in zip(s.pos, origin))
        # 173_opt.rmesh's actual 173scene_activated trigger advances the
        # scene by itself once entered. It is on the safe upper landing.
        in_trigger = 4.75 < x < 5.5 and 1.46875 < y < 3 and -.75 < z < 1.25
        if in_trigger:
            self.remember['waiting_for_guard'] = True
        if self.remember.get('waiting_for_guard'):
            self.detail = 'waiting on the upper landing for the guard to leave'
            self.stop()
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

    def step(self,s,stage):
        goal=stage['goal']
        if goal == 'early_106':
            result = self.early_106(s,stage)
            if result is not None:
                return result
        if self.walk_pocket_exit(s):
            return False
        if self.remember.pop('left_through_pocket', False):
            self.remember.pop('079_entry_step',None)
            self.remember.pop('079_return_step',None)
            self.leg = self.graph.route_after_pocket(s, self.graph.room(stage))
            if self.write:
                self.write('route_after_pocket', sequence=s.sequence, goal=goal,
                           rooms=[self.graph.rooms[r] for r in self.leg])
        if s.room in ('tunnel','room2pipes2') and goal in ('remote_off','speak_079') and self.use_first_aid(s):
            return False
        if self.continue_door_card(s):
            return False
        if self.cross_open_door(s) or self.close_testroom_exit(s,stage):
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
                self.leg=[]
                for hop in stage['path']:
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
            if s.room == 'room966' and self.cross_966_reader(s,next_room):
                return False
            if goal=='gate_a' and self.wait_for_gate_patrol(s,next_room):
                return False
            if goal not in ('pickup_mask_key1','pickup_key2') and self.watch_corridor(s,next_room):
                return False
            self.go(s,self.graph.rooms[next_room][1],next_room)
            return False
        self.allowed_rooms={room}
        if goal=='pickup_mask_key1':
            return self.pickup(s,'gasmask',room,anchor,('key1',)) and self.pickup(s,'key1',room,anchor)
        if goal in ('pickup_key2','pickup_key5','pickup_hand'):
            return self.pickup(s,goal[7:],room,anchor)
        if goal in ('refine_key2_mask','refine_omni_mask'):
            self.detail='914 '+self.phase
            return self.refine(s,omni=goal=='refine_omni_mask')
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
                if not want or s.events.get('gateaentrance',(0,0,0))[2]>0:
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
                time.sleep(.018)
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
                if s.ending or s.kill<0 or s.contained or s.menu or not s.playable or s.inv_open:
                    raise ValueError('Start with a fresh playable run and menus closed')
                if s.room!='start' or any(key.startswith('key') for key in s.inv):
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
                alive_since=time.monotonic()
                record('start',seed=s.seed,player=s.pos,room=s.room,waypoints=len(graph.ways))
            previous,last_new=s.sequence,now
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
                       intended_keys=sorted(io.held),observed_keys=sorted(io.physical_movement()),
                       game_keys=s.input_keys,contacts=s.contacts,
                       stuck_seconds=round(now-pilot.stationary_since,1),live_rooms=sorted(pilot.allowed_rooms or ()))
                last_log,last_room=now,s.room
            if pilot.step(s,stage):
                record('checkpoint',index=idx,goal=stage['goal'],seq=s.sequence,room=s.room,inventory=list(s.inv))
                if idx+1>=len(plan['stages']):
                    raise ValueError('Route ended without an in-game ending')
                idx+=1
                pilot.stop()
                pilot.reset()
    except RefinementMiss as e:
        record('rng_miss',reason=str(e),goal='refine_omni_mask',outputs=['mastercard','mastercard','supergasmask'])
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
