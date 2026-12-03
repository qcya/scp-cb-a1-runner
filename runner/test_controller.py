import time
"""Regression checks for observation, path choice and interrupted attempts."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch as mockpatch

import ctypes as ct
from ctypes import wintypes
from win_input import WinInput
from controller import Pilot, RefinementMiss
from navigation import Door, Graph, State, Way, rows
from patch_telemetry import patch


def fixture(door_open, key=''):
    record=[
        ['sample','52','TEST','1'],
        ['player','0','0.3','0','0','0','3','start','0','.9','0'],
        ['status','80','500','0','','0','','1','0','0','0','0','0','1','0','0','0.1','0'],
        ['closest','0','0','0'],
        ['door','21','1','.2','0',str(int(door_open)),'0','0','2','0','3','0'],
        ['visible','1'],['npc','1','1','0','0','0','0','1']]
    if key:
        record.append(['inv','4',key])
    return State(record+[['end','52']])


class Checks(unittest.TestCase):
    def test_normal_pilot_aim_records_one_switch_after_native_yaw_stalls(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = False, None, set(), set()
        io.look = Mock()
        io.frame_timeout = 0
        record = Mock()
        pilot = Pilot(io, None, None, record)
        state = SimpleNamespace(eye=(0,.6,0), yaw=0, pitch=0, sens=0, invert=False,
                                playable=True, menu=False, inv_open=False, ending='', kill=0)
        with mockpatch('win_input.time.monotonic', side_effect=[i*.3 for i in range(8)]):
            for seq in range(8):
                state.sequence = seq
                pilot.aim(state, (1,.6,0))
        self.assertEqual(io.look.call_count, 8)
        self.assertTrue(io.use_cursor_steps)
        record.assert_called_once_with('mouse_transport', method='GetCursorPos/SetCursorPos', sequence=5)

    def test_mouselook_falls_back_only_after_fresh_unresponsive_game_frames(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = False, None, set(), set()
        with mockpatch('win_input.time.monotonic', return_value=0):
            self.assertFalse(io.observe_look(8, 120, 0, 45, 0, True))
        with mockpatch('win_input.time.monotonic', return_value=4):
            for _ in range(20):
                self.assertFalse(io.observe_look(8, 120, 0, 45, 0, True))
            for seq in range(9,15):
                self.assertFalse(io.observe_look(seq, 120, 0, 45, 0, True))
        with mockpatch('win_input.time.monotonic', side_effect=(4.22, 4.44, 4.66, 4.88)):
            self.assertFalse(io.observe_look(15, 120, 0, 45, 0, True))
            self.assertFalse(io.observe_look(16, 120, 0, 45, 0, True))
            self.assertTrue(io.observe_look(17, 120, 0, 45, 0, True))
            self.assertFalse(io.observe_look(18, 120, 0, 45, 0, True))
        self.assertTrue(io.use_cursor_steps)

    def test_responsive_motion_inventory_and_pointer_reset_mouselook_observation(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = False, None, set(), set()
        with mockpatch('win_input.time.monotonic', side_effect=range(200)):
            for seq in range(20):
                self.assertFalse(io.observe_look(seq, (178 + seq) % 360, 0, -35, 0, True))
            for valid, held, buttons in ((False,set(),set()), (True,{'f8'},set()), (True,set(),{'left'})):
                io.held, io.buttons = held, buttons
                for seq in range(20,40):
                    self.assertFalse(io.observe_look(seq, 120, 0, 40, 0, valid))
                self.assertIsNone(io.look_probe)

    def test_wrong_way_cursor_yaw_from_native_take_reverses_only_horizontal_steps(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = True, None, set(), set()
        # Observed initial yaw in the Steam reference run, four native ticks apart.
        headings = (162,157.0802,143.7431,130.32118,114.04262,95.94796,73.18671)
        with mockpatch('win_input.time.monotonic', side_effect=[i*.2 for i in range(7)]):
            changes = [io.observe_look(i,a,0,-95,0,True) for i,a in enumerate(headings)]
        self.assertEqual(changes, [False]*6 + ['yaw'])
        self.assertEqual((io.cursor_x_sign,io.cursor_y_sign), (-1,1))

    def test_inverted_pitch_does_not_flip_when_already_turning_toward_target(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = True,None,set(),set()
        with mockpatch('win_input.time.monotonic', side_effect=[i*.2 for i in range(9)]):
            for i in range(9):
                self.assertFalse(io.observe_look(i,0,-i*5,0,45,True,invert_y=True))
        self.assertEqual(io.cursor_y_sign,1)

    def test_clamped_native_pitch_reverses_only_for_sustained_inward_requests(self):
        # The native camera stayed at +70 while repeatedly aiming back at a
        # gas mask at +18.7. There is no extra wrong-way angular travel here.
        for angle, dy, invert, should_reverse in ((70,-65,False,True),(-70,-65,True,True),
                                                  (70,65,False,False),(67,-65,False,False)):
            io = WinInput.__new__(WinInput)
            io.use_cursor_steps, io.look_probe, io.buttons, io.held = True, None, set(), set()
            with mockpatch('win_input.time.monotonic', side_effect=[i*.2 for i in range(12)]):
                observed = [io.observe_look(i,170,angle,0,dy,True,invert) for i in range(12)]
            self.assertEqual('pitch' in observed, should_reverse)
            self.assertEqual(io.cursor_y_sign,-1 if should_reverse else 1)
            self.assertEqual(io.cursor_x_sign,1)

    def test_stalled_cursor_recovers_relative_input_without_repeated_switches(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = False,None,set(),set()
        with mockpatch('win_input.time.monotonic', side_effect=[.21*i for i in range(240)]):
            transitions=[]
            for seq in range(120):
                if io.observe_look(seq,-80.60148,69.47583,-95,-65,True) is True:
                    transitions.append(io.use_cursor_steps)
            self.assertEqual(transitions,[True,False])
            # The native relative packet finally caused a real turn. A later
            # independent loss can recover, with the same bounded retry count.
            io.observe_look(120,-73,65,-95,-65,True)
            for seq in range(121,141):
                if io.observe_look(seq,-73,65,-95,-65,True) is True:
                    transitions.append(io.use_cursor_steps)
            self.assertEqual(transitions,[True,False,True])

    def test_cursor_recovery_excludes_dressing_pointer_and_grab_frames(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io.look_probe, io.buttons, io.held = True,None,set(),set()
        io.look=Mock()
        io.frame_timeout=0
        pilot=Pilot(io,None,None,Mock())
        s=SimpleNamespace(eye=(0,.6,0),yaw=0,pitch=0,sens=0,invert=False,playable=True,
                          menu=False,inv_open=False,ending='',kill=0,selected='',grab=0)
        seq=0
        with mockpatch('win_input.time.monotonic', side_effect=[.21*i for i in range(260)]):
            for selected,grab,held in [('hazmatsuit',0,set()),('vest',0,set()),('',1,set()),('',0,{'f8'})]:
                s.selected,s.grab,io.held=selected,grab,held
                for _ in range(32):
                    seq+=1;s.sequence=seq;pilot.aim(s,(1,.6,0))
                self.assertTrue(io.use_cursor_steps)
                self.assertIsNone(io.look_probe)
            s.selected,s.grab,io.held='',0,set()
            for _ in range(25):
                seq+=1;s.sequence=seq;pilot.aim(s,(1,.6,0))
            pilot.write.assert_called_once()
            self.assertEqual(pilot.write.call_args.kwargs['method'],'SendInput')

    def test_cursor_mouselook_reads_physical_position_for_every_step(self):
        io = WinInput.__new__(WinInput)
        io.use_cursor_steps, io._ready, io.u = True, Mock(), Mock()
        positions = iter([(-480,200),(-500,210)])
        def point(out):
            value = ct.cast(out,ct.POINTER(wintypes.POINT)).contents
            value.x, value.y = next(positions)
            return True
        io.u.GetCursorPos.side_effect = point
        io.mouse_move(13,-2)
        io.mouse_move(8,3)
        self.assertEqual([c.args for c in io.u.SetCursorPos.call_args_list], [(-467,198),(-492,213)])
        io.u.SendInput.assert_not_called()

    def test_back_out_while_watching_173_across_testroom_doorframe(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.aim = Mock(return_value=(0, 0))
        # Native tick 5083, one update before the fatal turn through the jamb.
        state = SimpleNamespace(room='room2testroom2', inv={'key2'}, crouch=False,
                                pos=(38.49651, .302, 125.87736), yaw=-166.37,
                                npcs=[(1, (38.82475, .321, 124.75), 0, 0, False)])
        pilot.walk(state, (37.5, .18, 127.0625))
        pilot.aim.assert_called_once_with(state, (38.82475, .821, 124.75))
        pilot.io.set_keys.assert_called_once_with(['back', 'right'])
        pilot.io.tap.assert_not_called()

    def test_keep_watching_173_beyond_old_distance_limit_and_through_the_exit(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.aim = Mock(return_value=(0, 0))
        statue = (38.825, .32, 124.747)
        state = SimpleNamespace(room='room2testroom2', inv={'key2'}, crouch=False,
                                pos=(36.692,.302,127.618), yaw=-147,
                                npcs=[(1, statue, 0, 0, False)])
        # Native tick 7084 from the independent fatal retreat outside 3.5 units.
        pilot.walk(state, (32, .18, 128))
        pilot.aim.assert_called_with(state, (statue[0], statue[1]+.5, statue[2]))
        state.room = 'room4info'
        state.pos = (35.95, .302, 128)
        pilot.walk(state, (32, .18, 128))
        pilot.aim.assert_called_with(state, (statue[0], statue[1]+.5, statue[2]))
        self.assertTrue(pilot.remember['testroom_exit_watch'])

    def test_watch_the_open_corridor_on_fatal_tick_11101(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.aim = Mock(return_value=(0, 0))
        pilot.remember['testroom_exit_watch'] = True
        statue = (37.420387,.321,126.76252)
        # In the observed Steam run, turning at x=29.50444 let 173 cover
        # the entire open corridor before the still-open eyes could turn back.
        state = SimpleNamespace(room='room4info', inv={'key2'}, pos=(29.50444,.302,128.34193),
                                crouch=False, yaw=-101.5, npcs=[(1,statue,0,0,False)])
        pilot.walk(state, (28,.18,128))
        pilot.aim.assert_called_with(state,(37.420387,.821,126.76252))
        self.assertIn('back',pilot.io.set_keys.call_args.args[0])
        pilot.io.tap.assert_not_called()

    def test_watch_through_actual_door_closure_and_reacquire_if_it_reopens(self):
        graph = SimpleNamespace(rooms={8:('room4info',(32,0,128))})
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        pilot.remember['testroom_exit_watch'] = True
        pilot.button = Mock()
        pilot.aim = Mock()
        door = SimpleNamespace(pos=(36,0,128),open=True,swing=180,locked=False,card=0)
        statue = (37.420387,.321,126.76252)
        state = SimpleNamespace(room='room4info',room_id=8,inv={'key2'},
                                pos=(35.70,.302,127.64), npcs=[(1,statue,0,0,False)],
                                doors={7:door})
        stage = {'path':[{'gx':5,'gy':16},{'gx':4,'gy':16}]}
        self.assertTrue(pilot.close_testroom_exit(state,stage))
        pilot.button.assert_called_once_with(state,7,close=True)
        door.open,door.swing=False,85
        self.assertTrue(pilot.close_testroom_exit(state,stage))
        pilot.aim.assert_called_with(state,(37.420387,.821,126.76252))
        self.assertEqual(pilot.testroom_statue(state),statue)
        door.swing=0
        self.assertFalse(pilot.close_testroom_exit(state,stage))
        self.assertIsNone(pilot.testroom_statue(state))
        door.open=True
        self.assertEqual(pilot.testroom_statue(state),statue)
        state.npcs=[(1,(35.3,.321,127.66),0,0,False)]
        self.assertFalse(pilot.close_testroom_exit(state,stage))
        self.assertEqual(pilot.testroom_statue(state),(35.3,.321,127.66))

    def test_real_door_hand_can_be_clicked_while_looking_at_173(self):
        pilot = Pilot(Mock(frame_timeout=0,frame_reader=None), None, None, None)
        pilot.remember['testroom_exit_watch'] = True
        pilot.aim = Mock()
        pilot.last_click=0
        door = SimpleNamespace(pos=(36,0,128),open=True,swing=180,locked=False,card=0)
        statue=(37.420387,.321,126.76252)
        state = SimpleNamespace(room='room4info',roomdoors={},inv={'key2'},doors={7:door},
                                pos=(35.70,.302,127.64),eye=(35.70,.9,127.64),
                                buttons={7:{70:(36.1,.7,128.6),71:(35.9,.7,127.4)}},
                                closest_door=7,closest_button=71,blink=450,
                                npcs=[(1,statue,0,0,False)])
        self.assertFalse(pilot.button(state,7,close=True))
        pilot.aim.assert_called_once_with(state,(37.420387,.821,126.76252))
        pilot.io.click.assert_called_once_with()
        pilot.io.click_target.assert_not_called()

    def test_keter_releases_the_camera_after_closing_the_door_on_173(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.fast = True
        pilot.remember.update(testroom_exit_watch=True, testroom_barrier=(7,0,-1))
        door = SimpleNamespace(pos=(44,0,128),open=True,swing=180)
        statue = (47.0,.32,128.1)
        state = SimpleNamespace(room='room3_2',pos=(43.45,.302,128),statue=statue,
                                doors={7:door},npcs=[(1,statue,0,0,False)])
        self.assertEqual(pilot.testroom_statue(state),statue)
        door.open,door.swing = False,60
        self.assertIsNone(pilot.testroom_statue(state))
        state.room,state.pos,state.doors = '914',(40,.302,120),{}
        self.assertIsNone(pilot.testroom_statue(state))
        approaching = (41,.32,120)
        state.statue,state.npcs = approaching,[(1,approaching,0,0,False)]
        self.assertIsNone(pilot.testroom_statue(state))
        state.statue,state.npcs = approaching,[(1,approaching,0,0,True)]
        self.assertEqual(pilot.testroom_statue(state),approaching)

    def test_keter_uses_larger_mouse_steps_for_a_large_level_turn(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.fast = True
        state = SimpleNamespace(eye=(0,.9,0),yaw=0,pitch=0,sens=.5,invert=False)
        pilot.aim(state,(0,.9,-3),level=True)
        dx,dy = pilot.io.mouse_move.call_args.args
        self.assertGreater(abs(dx),47)
        self.assertEqual(dy,0)

    def test_keter_centers_before_entering_the_control_stair_door(self):
        graph = SimpleNamespace(rooms={8:('room2ccont',(104,0,32))})
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        pilot.fast = True
        pilot.walk = Mock()
        door = SimpleNamespace(pos=(103.75,0,30.5625),room=8,card=2,open=True,swing=180)
        state = SimpleNamespace(room='room2ccont',room_id=8,pos=(104.42,.302,30.78),
                                doors={7:door},buttons={7:{70:(104.35,.7,30.4625),71:(103.15,.7,30.6625)}})
        self.assertTrue(pilot.approach_control_stairs(state))
        target = pilot.walk.call_args.args[1]
        self.assertAlmostEqual(target[0],103.75)
        self.assertGreater(target[2],door.pos[2])
        state.pos = (103.75,.302,30.93)
        self.assertTrue(pilot.approach_control_stairs(state))
        self.assertLess(pilot.walk.call_args.args[1][2],door.pos[2])
        state.pos = (103.91,.302,30.07)
        pilot.walk.reset_mock()
        self.assertFalse(pilot.approach_control_stairs(state))
        pilot.walk.assert_not_called()

    def test_keter_clears_the_gate_a_wall_before_turning_down_the_stairs(self):
        landing = (130.15625,498.4375,26.9375)
        stairs = (124.625,495.4375,26.9375)
        graph = SimpleNamespace(rooms={3:('gatea',(128,500,16))},ways={
            1:Way(3,21,(130.375,498.305,25),[2]),
            2:Way(3,0,landing,[1,3]),
            3:Way(3,0,stairs,[2]),
        })
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        pilot.fast = True
        pilot.walk = Mock()
        pilot.route_key = (3,124.6,495.4,26.9)
        pilot.route.extend([2,3])
        state = fixture(True,'key6')
        state.room,state.pos = 'gatea',(130.16,498.427,26.53)
        self.assertFalse(pilot.go(state,stairs,3))
        pilot.walk.assert_called_with(state,landing)
        state.pos = (130.16,498.427,26.82)
        self.assertFalse(pilot.go(state,stairs,3))
        pilot.walk.assert_called_with(state,stairs)

    def test_door_card_selection_finishes_before_replanning_a_stalled_waypoint(self):
        pilot=Pilot(Mock(frame_timeout=0),None,None,None)
        s=fixture(False,'key6')
        s.buttons[21][91]=(1.1,.7,.5)
        pilot.equip=Mock(return_value=False)
        with mockpatch('controller.time.monotonic',return_value=100):
            pilot.button(s,21)
        self.assertIn('door_card',pilot.remember)
        s.inv_open=1
        with mockpatch('controller.time.monotonic',return_value=110):
            self.assertFalse(pilot.step(s,{'goal':'remote_off'}))
        pilot.equip.assert_called_with(s,'key6')
        pilot.io.set_keys.assert_called_with([])
        self.assertEqual(pilot.stationary_since,110)
        s.inv_open,s.selected=0,'key6'
        with mockpatch('controller.time.monotonic',return_value=111):
            self.assertFalse(pilot.continue_door_card(s))
        self.assertNotIn('door_card',pilot.remember)

    def test_door_card_selection_cancels_when_the_door_disappears_and_bounds_failed_selection(self):
        pilot=Pilot(Mock(frame_timeout=0),None,None,None)
        s=fixture(False,'key6')
        pilot.remember['door_card']=(21,'key6',50)
        s.inv_open=1
        door=s.doors.pop(21)
        with mockpatch('controller.time.monotonic',return_value=20):
            self.assertTrue(pilot.continue_door_card(s))
        pilot.io.tap.assert_called_with('inventory')
        s.inv_open=0
        self.assertFalse(pilot.continue_door_card(s))
        self.assertNotIn('door_card',pilot.remember)
        s.doors[21]=door
        pilot.remember['door_card']=(21,'key6',50)
        with mockpatch('controller.time.monotonic',return_value=55):
            with self.assertRaisesRegex(TimeoutError,'key6'):
                pilot.continue_door_card(s)

    def test_use_a_door_behind_the_player_without_turning_or_releasing_mouselook(self):
        pilot = Pilot(Mock(frame_timeout=0,frame_reader=None), None, None, None)
        pilot.aim = Mock()
        door = SimpleNamespace(pos=(36,0,128),open=False,card=0)
        s = SimpleNamespace(room='room4info', roomdoors={}, inv={}, doors={7:door},
                            pos=(35.7,.302,127.6), eye=(35.7,.9,127.6), yaw=90,
                            buttons={7:{71:(35.9,.7,127.4)}}, closest_door=7,
                            closest_button=71, blink=450, npcs=[], inv_open=False, menu=False)
        pilot.button(s,7)
        pilot.aim.assert_not_called()
        pilot.io.click.assert_called_once_with()
        pilot.io.click_target.assert_not_called()
        pilot.io.click.reset_mock()
        pilot.last_click = 0
        s.inv_open = True
        pilot.button(s,7)
        pilot.io.click.assert_not_called()

    def test_use_a_door_while_an_untracked_active_statue_is_in_sight(self):
        pilot = Pilot(Mock(frame_timeout=0,frame_reader=None), None, None, None)
        pilot.aim = Mock()
        statue = (62.6,.32,128.7)
        s = SimpleNamespace(room='room3_2',roomdoors={},inv={'key6':2},
                            pos=(68.327,.302,128.283),eye=(68.327,.9,128.283),
                            doors={7:SimpleNamespace(pos=(68,0,128),open=True,card=0)},
                            buttons={7:{71:(68.1,.7,128.6)}},closest_door=7,closest_button=71,
                            blink=450,npcs=[(1,statue,0,0,True)])
        pilot.button(s,7,close=True)
        pilot.aim.assert_called_once_with(s,(statue[0],statue[1]+.5,statue[2]))
        pilot.io.click.assert_called_once_with()
        pilot.io.click_target.assert_not_called()

    def test_click_the_native_reachable_item_without_waiting_to_center_it(self):
        pilot = Pilot(Mock(frame_timeout=0,frame_reader=None), None, None, None)
        pilot.aim = Mock(return_value=(14,8))
        mask, card = (24.4,.5,129.1),(24.8,.6,129.0)
        s = SimpleNamespace(room='room2closets', inv={}, items={41:('gasmask',mask),42:('key1',card)},
                            closest_item=42,npcs=[])
        for _ in range(2):
            pilot.pickup(s,'gasmask',1,mask,also_needed=('key1',))
        pilot.aim.assert_not_called()
        pilot.io.click.assert_called_once_with()

    def test_914_picks_up_the_spare_card_blocking_the_refined_medkit(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        anchor = (37.15625,.5,117.5)
        kit = (37.192772,.042249996,117.65819)
        spare = (37.000694,.042249996,117.47261)
        state = SimpleNamespace(room='914',inv={'key4':2,'supergasmask':3},inv_count=3,
                                closest_item=1,items={1:('key3',spare),2:('finefirstaid',kit)})
        self.assertFalse(pilot.pickup(state,'finefirstaid',1,anchor,collecting_output=True))
        pilot.io.click.assert_called_once_with()

    def test_914_preserves_last_slot_and_ignores_targets_outside_its_booth(self):
        pilot=Pilot(Mock(frame_timeout=0,frame_reader=None),None,None,None)
        pilot.aim=Mock()
        center=(13.5,.5,130.84375)
        mask=(13.422899,.04225,130.66557)
        def attempt(count,card):
            state=SimpleNamespace(room='914',inv={'key6':2},inv_count=count,items={41:('supergasmask',mask),42:('key6',card)},
                                  closest_item=42,item_los={41},eye=(14.034832,.8860178,130.96582),npcs=[])
            for _ in range(2):pilot.pickup(state,'supergasmask',1,center,('key6','supergasmask'),collecting_output=True)
        attempt(9,(13.667535,.04225,130.94551))
        attempt(2,(14.5,.04225,130.94551))
        pilot.io.click_target.assert_not_called()

    def test_take_an_available_item_without_turning_off_a_visible_173(self):
        pilot = Pilot(Mock(frame_timeout=0,frame_reader=None), None, None, None)
        pilot.aim = Mock()
        p = (38.5,.7,125.4)
        s = SimpleNamespace(room='room2testroom2',inv={},items={41:('key2',p)},closest_item=41,
                            npcs=[(1,(37.5,.3,126),0,0,True)])
        pilot.pickup(s,'key2',1,p)
        pilot.aim.assert_not_called()
        pilot.io.click.assert_called_once_with()

    def test_transit_door_tracks_the_statue_with_an_omni_and_an_occluded_camera(self):
        # Native samples 16158 and 16439 at the x60 doorway.
        graph=SimpleNamespace(rooms={1:('room2scps',(56,0,128)),2:('room2_4',(64,0,128))})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        door=SimpleNamespace(pos=(60,0,128),open=True,swing=180)
        state=SimpleNamespace(room='room2scps',room_id=1,pos=(59.724,.302,127.62527),doors={7:door},
                              inv={'key6'},npcs=[(1,(61.151817,.3213913,126.22754),0,0,False)])
        self.assertTrue(pilot.watch_corridor(state,2))
        self.assertTrue(pilot.remember['testroom_exit_watch'])
        pilot.walk.assert_called_with(state,[59.724,.302,128],False,look_at=[61.5,0,128])
        state.pos=(59.724,.302,127.98)
        self.assertTrue(pilot.watch_corridor(state,2))
        pilot.walk.assert_called_with(state,[60.63,.302,128],False,look_at=[61.5,0,128])
        pilot.remember.clear()
        door.open=False
        self.assertFalse(pilot.watch_corridor(state,2))
        self.assertFalse(pilot.remember.get('testroom_exit_watch'))

    def test_transit_door_alignment_uses_the_rotated_room_pair(self):
        graph=SimpleNamespace(rooms={1:('a',(40,0,96)),2:('b',(40,0,88))})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        door=SimpleNamespace(pos=(40,0,92),open=True,swing=180)
        state=SimpleNamespace(room='a',room_id=1,pos=(40.38,.302,92.28),doors={7:door},
                              npcs=[(1,(41.2,.32,90.9),0,0,False)])
        self.assertTrue(pilot.watch_corridor(state,2))
        pilot.walk.assert_called_with(state,[40,.302,92.28],False,look_at=[40,0,90.5])

    def test_cross_open_checkpoint_jamb_before_turning_into_008(self):
        # Seq19097: the waypoint inside 008 is behind the wall to the west.
        graph=SimpleNamespace(rooms={1:('checkpoint1',(88,0,96)),2:('008',(88,0,88))})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        door=SimpleNamespace(pos=(88,0,92),open=True,swing=180)
        state=SimpleNamespace(room_id=1,pos=(87.21349,.302,92.276),doors={7:door},npcs=[])
        self.assertTrue(pilot.watch_corridor(state,2))
        pilot.walk.assert_called_with(state,[88,.302,92.276],False,look_at=[88,0,90.5])
        state.room_id=2
        state.pos=(87.99,.302,91.98)
        self.assertTrue(pilot.cross_open_door(state))
        pilot.walk.assert_called_with(state,[88,.302,91.37],False,look_at=[88,0,90.5])
        state.pos=(87.99,.302,91.65)
        self.assertFalse(pilot.cross_open_door(state))
        self.assertNotIn('crossing_doorway',pilot.remember)

    def test_966_crosses_both_inner_frames_before_turning_for_the_next_room(self):
        # 26216: the next reader was chosen while the player was still west
        # of the first door. The second door's normal is perpendicular.
        graph=SimpleNamespace(rooms={1:('room966',(88,0,72)), 2:('testroom',(88,0,64)),
                                     3:('tunnel',(80,0,72))})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        entry=SimpleNamespace(pos=(86.4375,0,72),room=1,card=3,open=True,swing=180)
        leave=SimpleNamespace(pos=(88,0,70.125),room=1,card=3,open=True,swing=180)
        state=SimpleNamespace(room_id=1,pos=(86.06936,.302,71.739105),doors={7:entry,8:leave})
        self.assertTrue(pilot.cross_966_reader(state,2))
        self.assertEqual(pilot.remember['crossing_doorway'],(7,0,1))
        pilot.walk.assert_called_with(state,[86.06936,.302,72],False,look_at=[87.9375,0,72])
        state.pos=(86.7878,.302,71.96064)
        self.assertFalse(pilot.cross_966_reader(state,2))
        state.pos=(87.935,.302,70.44)
        self.assertTrue(pilot.cross_966_reader(state,2))
        self.assertEqual(pilot.remember['crossing_doorway'],(8,2,-1))
        state.pos=(88.01,.302,69.81)
        self.assertTrue(pilot.cross_966_reader(state,3))
        self.assertEqual(pilot.remember['crossing_doorway'],(8,2,1))

    def test_pocket_exit_walks_the_radial_corridor_and_replans_from_the_native_tunnel(self):
        graph=SimpleNamespace(rooms={9:('pocketdimension',(136,0,136)),8:('tunnel',(72,0,88))})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        pocket=SimpleNamespace(room_id=9,room='pocketdimension',pos=(136,.8,136),events={})
        pilot.route.extend([3,4])
        pilot.blocked[3]=200
        pilot.route_key=(3,88)
        pilot.stationary_at=(85,.3,67)
        self.assertTrue(pilot.walk_pocket_exit(pocket))
        pilot.walk.assert_called_once_with(pocket,(136,.8,144))
        self.assertEqual(list(pilot.route),[])
        self.assertFalse(pilot.blocked)
        self.assertIsNone(pilot.route_key)
        self.assertIsNone(pilot.stationary_at)
        tunnel=SimpleNamespace(room_id=8,room='tunnel',pos=(72,.4,88))
        self.assertFalse(pilot.walk_pocket_exit(tunnel))
        pilot.walk.assert_called_once()

    def test_tower_in_the_pocket_stops_over_the_bridge_before_advancing(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.aim = Mock(return_value=(0,0))
        origin = (136,0,136)
        s = SimpleNamespace(pos=(136,.302,200.12))
        pilot.walk_pocket_tower(s,origin)
        self.assertEqual(pilot.aim.call_args.args[1][2],199)
        s.pos=(136,-3.75,199)
        pilot.walk_pocket_tower(s,origin)
        pilot.io.set_keys.assert_called_with([])
        self.assertNotIn('pocket_tower_step',pilot.remember)
        s.pos=(136,-4.75,199)
        pilot.walk_pocket_tower(s,origin)
        self.assertEqual(pilot.remember['pocket_tower_step'],1)

    def test_unplanned_pocket_visit_replaces_its_stale_room_leg_once(self):
        graph = Mock()
        graph.room.return_value = 31
        graph.route_after_pocket.return_value = [5, 11, 31]
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        pilot.leg = [19, 31]
        pilot.remember['left_through_pocket'] = True
        pilot.continue_door_card = Mock(return_value=True)
        tunnel = SimpleNamespace(room_id=5, room='tunnel',inv={})
        stage = {'goal': 'remote_off'}
        for _ in range(2):
            self.assertFalse(pilot.step(tunnel, stage))
        self.assertEqual(pilot.leg, [5, 11, 31])
        graph.route_after_pocket.assert_called_once_with(tunnel, 31)

    def test_real_pocket_exit_rejoins_remote_off_without_the_two_western_reader_rooms(self):
        graph = Graph(rows(Path(__file__).parent/'observed'/'Steam-branch-CB-map.tsv', 'graph'))
        tunnel = next(r for r, (name, _) in graph.rooms.items() if name == 'tunnel')
        destination = next(r for r, (name, _) in graph.rooms.items() if name == 'room2ccont')
        state = SimpleNamespace(room_id=tunnel, events={'008': (2, 0, 0), 'room2sl': (1, 0, 0)})
        route = graph.route_after_pocket(state, destination)
        self.assertEqual((route[0], route[-1], len(route)-1), (tunnel, destination, 17))
        names = {graph.rooms[r][0] for r in route}
        self.assertIn('checkpoint2', names)
        self.assertTrue(names.isdisjoint({'room966', 'testroom'}))
        state.events['008'] = (1, 0, 0)
        with self.assertRaisesRegex(ValueError, '门禁'):
            graph.route_after_pocket(state, destination)
        state.room_id = next(r for r, (name, _) in graph.rooms.items() if name == 'tunnel' and r != tunnel)
        with self.assertRaisesRegex(ValueError, '出口'):
            graph.route_after_pocket(state, destination)

    def test_966_uses_normal_sprint_for_a_nearby_pursuing_106(self):
        pilot=Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.aim=Mock(return_value=(0,0))
        s=SimpleNamespace(room='room966',pos=(86.40393,.302,71.96597),
                          eye=(86.388,.91,71.967),npcs=[(2,(84.30227,.187,71.84226),-204.83,0,False)],
                          crouch=0,blink=400,stamina=98,inv={})
        pilot.walk(s,(86.4375+.63,.302,72),False)
        pilot.io.set_keys.assert_called_with(['forward','sprint'])
        s.npcs[0]=(2,s.npcs[0][1],10,0,False)
        pilot.walk(s,(86.4375+.63,.302,72),False)
        pilot.io.set_keys.assert_called_with(['forward'])

    def test_doorway_keeps_clear_lateral_lane_when_173_blocks_the_center(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.walk = Mock()
        pilot.remember.update(crossing_doorway=(7,2,-1),testroom_exit_watch=True)
        state = SimpleNamespace(room='room012',pos=(71.8343,.301,108.289),
                                npcs=((1,(72.2152,.320,108.2918),0,False,True),),
                                doors={7:SimpleNamespace(pos=(72,0,108),open=True,swing=180,card=0)})
        self.assertTrue(pilot.cross_open_door(state))
        _,target,sprint = pilot.walk.call_args.args
        self.assertEqual(target,[71.8343,.301,107.37])
        self.assertFalse(sprint)
        self.assertIn('while watching SCP-173',pilot.detail)

    def test_keycard_alcove_uses_the_jamb_lane_on_the_way_back(self):
        io = Mock(frame_timeout=0)
        pilot = Pilot(io,None,SimpleNamespace(rooms={4:('room2testroom2',(48,0,128))}),None)
        pilot.walk = Mock()
        inner = SimpleNamespace(pos=(46.5,0,126),card=0,room=4,open=True,swing=180)
        reader = SimpleNamespace(pos=(45.5,0,127.0625),card=1,room=4,open=True,swing=180)
        state = SimpleNamespace(room='room2testroom2',room_id=4,pos=(46.72175,.302,126.29491),
                                roomdoors={0:7},doors={7:reader,8:inner},
                                buttons={8:{11:(46.6,.7,126.6),12:(46.4,.7,125.4)}},
                                npcs=[(1,(51.628,.341,126.691),0,False,True)])
        self.assertTrue(pilot.leave_key2_room(state))
        self.assertEqual(pilot.remember['crossing_doorway'],(8,0,-1))
        self.assertEqual(pilot.walk.call_args.args[1],[46.72175,.302,126])

    def test_008_inner_airlock_does_not_toggle_alignment_with_turning_inertia(self):
        pilot=Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.walk=Mock()
        pilot.remember['crossing_doorway']=(5,2,-1)
        door=SimpleNamespace(pos=(86.84375,0,88.5625),open=True,swing=180)
        state=SimpleNamespace(pos=(86.911934,.302,89.778786),doors={5:door})
        self.assertTrue(pilot.cross_open_door(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,87.9325],False,look_at=[86.84375,0,87.0625])
        # Actual next frames straddled the old .07-unit tolerance.
        state.pos=(86.91507,.302,89.77733)
        self.assertTrue(pilot.cross_open_door(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,87.9325],False,look_at=[86.84375,0,87.0625])
        state.pos=(87.10,.302,89.8)
        self.assertTrue(pilot.cross_open_door(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,89.8],False,look_at=[86.84375,0,87.0625])

    def test_blink_before_opening_the_testroom_reader(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        door = SimpleNamespace(pos=(37.5, 0, 127.0625), card=1, open=False)
        state = SimpleNamespace(room='room2testroom2', roomdoors={0: 7}, doors={7: door},
                                inv={'key1'}, blink=222, npcs=[], pos=(37.0, .3, 127.7),
                                eye=(37, .9, 127.7), buttons={7: {3: (36.9, .7, 127.16)}})
        self.assertFalse(pilot.button(state, 7))
        pilot.io.tap.assert_called_once_with('blink')
        self.assertTrue(pilot.remember['testroom_blink'])

    def test_button_cooldown_starts_after_a_slow_physical_click(self):
        # Native seq5137 and 5142 both observed the same closed door. The
        # first physical click took .484s, the next sample arrived .037s later.
        for slow in (False, True):
            with self.subTest(slow=slow):
                io = Mock(frame_timeout=20 if slow else 0, frame_reader=Mock() if slow else None)
                pilot = Pilot(io,None,None,None)
                pilot.aim = Mock()
                s = SimpleNamespace(pos=(38.07,.302,125.53),eye=(38.07,.90,125.53),
                                    room='room2testroom2',blink=400, closest_door=7,
                                    closest_button=4,doors={7: SimpleNamespace(open=False,card=0,pos=(38.5,0,126))},
                                    buttons={7:{4:(38.4,.7,125.4)}})
                with mockpatch('controller.time.monotonic',side_effect=[1605.488,1605.972,1606.009]):
                    pilot.button(s,7)
                    pilot.button(s,7)
                io.click.assert_called_once_with()
                io.frames.assert_not_called()
                self.assertEqual(pilot.last_click,1605.972)

    def test_ordinary_door_approach_uses_the_center_of_the_players_side(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk = Mock()
        door = SimpleNamespace(pos=(38.5, 0.0, 126.0), open=False, card=0)
        state = SimpleNamespace(room='room2', pos=(38.25525, .302, 126.64834),
                                eye=(38.25525, .9, 126.64834), doors={7: door},
                                buttons={7: {3: (38.6, .7, 126.6), 4: (38.4, .7, 125.4)}},
                                closest_door=6)
        self.assertFalse(pilot.button(state, 7))
        state_arg, standing_position, sprint = pilot.walk.call_args.args
        self.assertIs(state_arg, state)
        self.assertFalse(sprint)
        self.assertAlmostEqual(standing_position[0], 38.11)
        self.assertAlmostEqual(standing_position[2], 125.742)
        self.assertEqual(pilot.walk.call_args.kwargs['look_at'],door.pos)

    def test_tesla_turns_the_camera_back_without_recrossing_until_native_repel(self):
        io = Mock(frame_timeout=0)
        graph = SimpleNamespace(rooms={1:('tunnel',(72,0,56)),2:('room3pit',(64,0,56)),
                                       3:('room2tesla_hcz',(64,0,64)),4:('room2pipes2',(64,0,72))})
        pilot = Pilot(io,None,graph,None)
        pilot.remember['tesla_detour'] = (1,2,3,4)
        pilot.aim = Mock()
        pilot.cross_tesla = Mock(side_effect=[False,False,True])
        s = SimpleNamespace(room_id=3,pos=(64,.302,65.42),eye=(64,.9,65.42),
                            scp106=(-700,False,False),npcs=())
        self.assertTrue(pilot.repel_106_after_pocket(s,{}))
        pilot.aim.assert_called_with(s,(64,.9,64),tracking=True)
        io.set_keys.assert_called_with([])
        s.npcs = [(2,(64,.302,61.01),-750,False,True)]
        self.assertTrue(pilot.repel_106_after_pocket(s,{}))
        self.assertAlmostEqual(pilot.aim.call_args.args[1][2],61.01)
        self.assertNotIn('tesla_detour_returning',pilot.remember)
        s.scp106=(42000,False,True)
        self.assertTrue(pilot.repel_106_after_pocket(s,{}))
        pilot.cross_tesla.assert_called_with(s,2)
        self.assertTrue(pilot.remember['tesla_detour_returning'])

    def test_open_corridor_movement_can_blend_a_diagonal_turn(self):
        io = Mock(frame_timeout=0)
        pilot = Pilot(io, None, None, None)
        pilot.aim = Mock(return_value=(42,0))
        state = SimpleNamespace(pos=(0,.3,0), eye=(0,.9,0), yaw=0, npcs=(),
                                crouch=False, blink=500, room='room2', stamina=100)
        pilot.walk(state,(-2,.3,2),corner=True)
        io.set_keys.assert_called_once_with(['forward','left'])

    def test_intersection_rounds_the_actual_path_before_its_center(self):
        from navigation import Way
        bend = Way(4,0,(0,.3,1.5),[12])
        exit_reader = Way(5,37,(-4,.3,1.5),[11])
        graph = SimpleNamespace(ways={11:bend,12:exit_reader},rooms={4:('room4info',(0,0,1.5))})
        pilot = Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.aim = Mock()
        pilot.route.extend((11,12))
        state = SimpleNamespace(room='room4info',room_id=4,pos=(0,.3,0),eye=(0,.9,0),
                                yaw=0,visible={11},npcs=(),crouch=False,stamina=100)
        self.assertIs(pilot.walk_hallway_turn(state,bend),False)
        curve = pilot.remember['hallway_turn'][1]
        self.assertEqual(curve.point(0),state.pos)
        self.assertEqual(curve.point(1),(-1.5,.3,1.5))
        self.assertEqual(curve.tangent(0)[0],0)
        self.assertEqual(curve.tangent(1)[1],0)
        x, _, z = curve.point(.5)
        self.assertLess(x,-.4)
        self.assertLess(z,bend.pos[2]-.4)
        for progress in (.25,.5,.75):
            state.pos = curve.point(progress)
            self.assertIs(pilot.walk_hallway_turn(state,bend),False)
            pilot.io.set_keys.assert_called_with(['forward','sprint'])
            self.assertTrue(pilot.aim.call_args.kwargs['tracking'])
        state.pos = curve.point(1)
        self.assertIs(pilot.walk_hallway_turn(state,bend),True)
        state.pos = (0,.3,0)
        graph.ways[12] = Way(4,0,exit_reader.pos,[11])
        self.assertIsNone(pilot.walk_hallway_turn(state,bend))

    def test_normal_door_closes_as_soon_as_the_far_hand_is_in_range(self):
        io = Mock(frame_timeout=0)
        pilot = Pilot(io,None,None,None)
        pilot.walk = Mock()
        pilot.last_click = time.monotonic()
        pilot.remember.update(crossing_doorway=(7,2,1),door_exit_turn=(7,-.28))
        door = SimpleNamespace(pos=(0,0,0),open=True,swing=180,card=0)
        s = SimpleNamespace(pos=(0,.3,.34),room='room4info',doors={7:door},
                            closest_door=7,blink=350,npcs=(),mask=2)
        self.assertTrue(pilot.cross_open_door(s))
        io.click.assert_called_once_with()
        self.assertTrue(pilot.walk.call_args.args[2])
        self.assertTrue(pilot.cross_open_door(s))
        io.click.assert_called_once_with()

    def test_pursuit_door_steps_sideways_then_back_before_closing(self):
        door = SimpleNamespace(pos=(0,0,0),open=True)
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.walk = Mock()
        state = SimpleNamespace(pos=(0,.3,.86),closest_door=0,doors={7:door},
                                buttons={7:{1:(-.6,.7,.10),2:(.6,.7,-.10)}})
        statue = (0,.3,-.72)
        self.assertTrue(pilot.approach_far_button(state,7,2,1,statue))
        self.assertEqual(pilot.walk.call_args.args[1],[-.312,.3,.86])
        state.pos=(-.312,.3,.86)
        self.assertTrue(pilot.approach_far_button(state,7,2,1,statue))
        self.assertEqual(pilot.walk.call_args.args[1],[-.312,.3,.38])
        self.assertEqual(pilot.walk.call_args.kwargs['look_at'],(0,.8,-.72))
        state.closest_door=7
        self.assertFalse(pilot.approach_far_button(state,7,2,1,statue))

    def test_background_sends_one_space_for_the_current_loading_prompt(self):
        from background_input import BackgroundInput
        with tempfile.TemporaryDirectory() as directory:
            io = BackgroundInput.__new__(BackgroundInput)
            io.loading_prompt = Path(directory)/'CB-loading.tsv'
            io.last_loading_tick = -1
            io.release_all,io.tap = Mock(),Mock()
            self.assertIsNone(io.continue_loading('take'))
            io.loading_prompt.write_text('old\t270\n',encoding='ascii')
            self.assertIsNone(io.continue_loading('take'))
            io.loading_prompt.write_text('take\t270\n',encoding='ascii')
            self.assertEqual(io.continue_loading('take'),270)
            self.assertIsNone(io.continue_loading('take'))
            io.release_all.assert_called_once_with()
            io.tap.assert_called_once_with('space')

    def test_entrance_zone_server_stairs_finish_the_landing_before_turning(self):
        from navigation import Way
        graph = SimpleNamespace(ways={
            10: Way(4,0,(92.625,.1875,35.5586),[11,12]),
            11: Way(4,0,(96.25,-1.3125,35.5586),[10]),
            12: Way(4,0,(92.5,.1875,32.0586),[10]),
        })
        pilot = Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk = Mock()
        state = SimpleNamespace(room='room3servers2',room_id=4,pos=(93.15,.25,35.41))
        self.assertTrue(pilot.server_stair_landing(state,graph.ways[12]))
        pilot.walk.assert_called_once_with(state,graph.ways[10].pos,False,look_at=graph.ways[12].pos)
        state.pos = (92.67,.30,35.56)
        self.assertFalse(pilot.server_stair_landing(state,graph.ways[12]))

    def test_upper_landing_faces_the_open_door_before_crossing_the_trigger(self):
        origin = (32.0, 0.0, 136.0)
        pilot = Pilot(Mock(frame_timeout=0), None, SimpleNamespace(rooms={3: ('start', origin)}), None)
        pilot.walk = Mock()
        state = SimpleNamespace(pos=(37.7135, 1.802, 137.21875), room_id=3,
                                doors={7: SimpleNamespace(open=True, swing=180)}, roomdoors={5: 7})
        self.assertTrue(pilot.wait_for_start_scene(state))
        pilot.walk.assert_called_with(state, (38.0, 1.802, 136.25), sprint=False)
        state.pos = (37.9, 1.802, 136.39)
        self.assertTrue(pilot.wait_for_start_scene(state))
        pilot.walk.assert_called_with(state, (37.16, 1.802, 136.25), sprint=False)
        state.pos = (37.487408, 1.802, 136.33797)
        self.assertTrue(pilot.wait_for_start_scene(state))
        self.assertTrue(pilot.remember['waiting_for_guard'])
        self.assertEqual(pilot.walk.call_count, 3)
        rail = pilot.walk.call_args.args[1]
        self.assertAlmostEqual(rail[0],36.75)
        self.assertAlmostEqual(rail[2],139.91)
        state.pos = (34.75,.302,140.03)
        pilot.aim = Mock()
        self.assertTrue(pilot.wait_for_start_scene(state))
        pilot.aim.assert_called_once_with(state,(32.23,.45,139.0),tracking=True)

    def test_wait_on_173_landing_until_real_exit_closes(self):
        io = Mock(frame_timeout=0)
        g = SimpleNamespace(rooms={3: ('start', (72, 0, 136))})
        p = Pilot(io, None, g, None)
        p.walk, p.aim = Mock(), Mock()
        d = SimpleNamespace(open=True, swing=180)
        s = SimpleNamespace(pos=(82.5, 1.8, 138), doors={5:d}, roomdoors={5:5}, room_id=3)
        self.assertFalse(p.wait_for_start_scene(s))
        s.pos = (77.4, 1.8, 136.25)
        self.assertTrue(p.wait_for_start_scene(s))
        s.pos = (77.55, 1.8, 136.25)
        d.open = False
        d.swing = 40
        self.assertTrue(p.wait_for_start_scene(s))
        d.swing = 0
        self.assertFalse(p.wait_for_start_scene(s))
        d.open = True
        self.assertFalse(p.wait_for_start_scene(s))

    def test_control_room_exit_waits_under_cover_for_mtf_at_the_reader(self):
        room,door_id = 3,7
        door = SimpleNamespace(room=room,card=2,pos=(103.75,0,30.5625))
        graph = SimpleNamespace(rooms={room:('room2ccont',(104,0,32))})
        pilot = Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk,pilot.stop = Mock(),Mock()
        state = SimpleNamespace(room_id=room,pos=(104.05,.302,27.81),doors={door_id:door},
                                buttons={door_id:{1:(103.15,.7,30.66),2:(104.35,.7,30.46)}},
                                npcs=((8,(103.36,.201,30.826),1,False,False),))
        self.assertTrue(pilot.wait_for_control_patrol(state))
        pilot.stop.assert_called_once_with()
        state.pos=(103.87,.302,29.42)
        self.assertTrue(pilot.wait_for_control_patrol(state))
        self.assertEqual(pilot.walk.call_args.args[1],[103.87,.302,28.4625])
        state.npcs=()
        self.assertFalse(pilot.wait_for_control_patrol(state))

    def test_gate_a_route_visits_the_reader_of_the_closed_tunnel_door(self):
        graph = Graph([
            ['graph','1','test'],
            ['room','1','gatea','136','500','8'],
            ['way','11','1','0','120.125','495.438','26.938','12','13'],
            ['way','12','1','0','120.125','495.438','21.062','11','13'],
            ['way','13','1','7','120.125','495.180','23.438','11','12'],
            ['end','1'],
        ])
        door = SimpleNamespace(pos=(120.125,495,23.438),open=False,card=0,locked=False)
        state = SimpleNamespace(pos=(120.125,495.427,23.649),visible={11},
                                room_id=1,doors={7:door},can_use=lambda d:True)
        self.assertEqual(graph.path(state,graph.ways[12].pos,1,{}),[11,13,12])
        door.open = True
        self.assertEqual(graph.path(state,graph.ways[12].pos,1,{}),[11,12])

    def test_card_door_on_actual_surveillance_shortcut_stays_in_route_until_open(self):
        graph = Graph([['graph','1','TEST'],['room','3','room2sl','32','0','120'],
            ['way','1','3','0','32','.25','117.5','2','3'],
            ['way','2','3','21','33.875','.18','117.5','1','3'],
            ['way','3','3','0','36','1.375','117.5','1','2'], ['end','1']])
        goal = (36,1.375,117.5)
        for open_door, expected in ((False,[1,2,3]),(True,[1,3])):
            state = fixture(open_door, 'key6')
            state.pos = (32,.302,117.5)
            self.assertEqual(graph.path(state,goal,3,set()),expected)
        self.assertFalse(graph.crosses_door((32,.25,117.5),goal,(33.875,2,117.5)))
        self.assertFalse(graph.crosses_door((32,.25,117.5),goal,(33.875,.18,118.5)))

    def test_lock(self):
        g=Graph([['graph','1','TEST'],['room','3','start','0','0','0'],
                 ['room','4','exit','2','0','0'],['way','1','3','0','0','0','0','2'],
                 ['way','2','3','21','1','0','0','3'],['way','3','4','0','2','0','0'],
                 ['end','1']])
        self.assertEqual(g.path(fixture(False),(2,0,0),4,set()),[])
        self.assertEqual(g.path(fixture(False,'key2'),(2,0,0),4,set()),[1,2,3])
        self.assertEqual(g.path(fixture(True),(2,0,0),4,set()),[1,2,3])
        self.assertEqual(g.path(fixture(True),(2,0,0),4,{2}),[])
        self.assertEqual(fixture(False).npcs[0][-1],True)

    def test_914_medkit_approaches_from_the_open_side_of_the_cabinet(self):
        graph = SimpleNamespace(rooms={3:('914',(40,0,120))})
        pilot = Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk,pilot.pickup = Mock(),Mock(return_value=False)
        kit = (36.25,.292,120.15625)
        state = SimpleNamespace(room_id=3,pos=(37.0317,.302,118.1522),eye=(37.03,.9,118.15),
                                items={56:('firstaid',kit)},closest_item=0,item_los=set(),
                                targets={'output':((37.15,0,117.52),)})
        self.assertFalse(pilot.collect_914_first_aid(state))
        _,aisle,fast = pilot.walk.call_args.args
        self.assertAlmostEqual(aisle[0],37.31)
        self.assertAlmostEqual(aisle[2],118.43625)
        self.assertFalse(fast)
        state.pos=tuple(aisle)
        self.assertFalse(pilot.collect_914_first_aid(state))
        _,approach,_ = pilot.walk.call_args.args
        self.assertAlmostEqual(approach[0],36.69)
        self.assertAlmostEqual(approach[2],119.53625)
        state.eye = (36.68,.925,119.54)
        state.closest_item = 56
        self.assertFalse(pilot.collect_914_first_aid(state))
        pilot.pickup.assert_called_once_with(state,'firstaid',3,kit)

    def test_medkit_is_saved_until_bleeding_and_used_away_from_106(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.equip = Mock()
        s = SimpleNamespace(pos=(0,.3,0),inv=['firstaid'],selected='',inv_open=False,
                            injuries=.58,bloodloss=0,npcs=())
        self.assertFalse(pilot.use_first_aid(s))
        s.injuries = 1.07
        s.npcs = ((2,(2,.3,0),-10,False,True),)
        self.assertFalse(pilot.use_first_aid(s))
        s.npcs = ()
        self.assertTrue(pilot.use_first_aid(s))
        pilot.equip.assert_called_once_with(s,'firstaid')

    def test_refinement_miss_requires_two_confirmed_draws(self):
        write = Mock()
        p=Pilot(Mock(frame_timeout=0),None,None,write)
        p.phase='collect'
        p.pickup=lambda *a: False
        state=SimpleNamespace(targets={'input':((0,0,0),),'output':((10,0,0),)},inv={},items={
            1:('mastercard',(10,0,0)), 2:('mastercard',(10.1,0,0)),
            3:('supergasmask',(10,.2,0)), 4:('key6',(100,0,0))},room_id=1)
        with self.assertRaises(RefinementMiss):
            p.refine(state,omni=True)
        del state.items[2]
        self.assertFalse(p.refine(state,omni=True))
        state.items[1] = state.items[2] = ('key6',(10,0,0))
        with self.assertRaises(RefinementMiss):
            p.refine(state,omni=True)
        state.items[1]=('mastercard',(10,0,0))
        self.assertFalse(p.refine(state,omni=True))
        write.assert_called_once_with('914_single_omni',outputs=['key6','mastercard','supergasmask'],tick=None)
        state.inv={'key6':1,'supergasmask':2}
        state.mask=2
        self.assertTrue(p.refine(state,omni=True))

    def test_surface_finishes_only_after_engine_event(self):
        class IO:
            def set_keys(self, keys):
                self.keys = list(keys)

        io = IO()
        pilot = Pilot(io, None, None, None)
        movement = []
        pilot.walk = lambda state, target, sprint: movement.append((target,sprint))
        # Gate A's final authored marker from the native map is 7.69 units
        # from the CI tunnel pivot. The ending sequence arms below 7.0.
        state = SimpleNamespace(room='gatea',room_id=9,pos=(0,.30,7.69),
                                targets={'tunnel':((0,0,0),0,0,False,999)},
                                events={'gatea':(500,0,1)})
        self.assertFalse(pilot.step(state,{'goal':'gate_a'}))
        self.assertEqual(pilot.allowed_rooms,{9})
        self.assertEqual(movement,[((0,0,0),False)])
        state.events['gatea']=(600,0,2)
        self.assertFalse(pilot.step(state,{'goal':'gate_a'}))
        self.assertEqual(io.keys,[])

    def test_casefold_and_exact_cell_for_duplicate_rooms(self):
        graph=Graph([['graph','1','test'],['room','2','room2ctunnel','40','0','72'],
                     ['room','3','room2ctunnel','80','0','72'],['end','1']])
        self.assertEqual(graph.room({'room':'room2Ctunnel','gx':5,'gy':9}),2)
        with self.assertRaises(ValueError):
            graph.room({'room':'room2Ctunnel','gx':6,'gy':9})

    def test_inventory_uses_each_open_menu_observation_once(self):
        io = Mock(frame_timeout=0)
        io.inventory_slot.return_value = (210, 120)
        io.cursor_visible.return_value = True
        pilot = Pilot(io, None, None, None)
        state = SimpleNamespace(inv={'key2': 3}, inv_open=True, selected='')
        with mockpatch('controller.time.monotonic', return_value=100):
            self.assertFalse(pilot.equip(state, 'key2'))
        self.assertEqual(io.click.call_count, 1)
        # A world hit already inside the stock 800 ms window let the first
        # click close the menu and select the card. Never click the world again.
        state.inv_open, state.selected = False, 'key2'
        with mockpatch('controller.time.monotonic', return_value=100.5):
            self.assertTrue(pilot.equip(state, 'key2'))
        self.assertEqual(io.click.call_count, 1)

    def test_slow_game_waits_for_native_double_click_window_to_expire(self):
        io = Mock(frame_timeout=0)
        io.inventory_slot.return_value = (210, 120)
        io.cursor_visible.return_value = True
        io.last_left_down = 0
        pilot = Pilot(io, None, None, None)
        state = SimpleNamespace(inv={'key2': 3}, inv_open=True, selected='', last_hit_age_ms=90)
        with mockpatch('controller.time.monotonic', return_value=900):
            self.assertFalse(pilot.equip(state, 'key2', drop=True))
        io.mouse_down.assert_not_called()
        state.last_hit_age_ms = 900
        with mockpatch('controller.time.monotonic', return_value=901):
            self.assertFalse(pilot.equip(state, 'key2', drop=True))
        io.mouse_down.assert_called_once()

    def test_914_drop_waits_for_global_double_click_window(self):
        io = Mock(frame_timeout=0)
        io.inventory_slot.return_value = (210, 120)
        io.cursor_visible.return_value = True
        io.last_left_down = 100
        pilot = Pilot(io, None, None, None)
        state = SimpleNamespace(inv={'key2': 3}, inv_open=True, selected='')
        with mockpatch('controller.time.monotonic', return_value=100.6):
            self.assertFalse(pilot.equip(state, 'key2', drop=True))
        io.mouse_down.assert_not_called()
        with mockpatch('controller.time.monotonic', return_value=101.1):
            self.assertFalse(pilot.equip(state, 'key2', drop=True))
        io.mouse_down.assert_called_once()
        io.mouse_up.assert_called_once()

    def test_049_lift_does_not_send_a_player_at_the_threshold_to_the_outer_button(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.walk,pilot.button = Mock(),Mock()
        door = SimpleNamespace(pos=(37.375,0,70.40625),open=True,elevator=1)
        state = SimpleNamespace(pos=(37.599,.302,70.53),room='room049',roomdoors={2:9},
                                doors={9:door},targets={'lift2':((37.375,.9375,71.6367),0,0,True)},
                                closest_door=0,closest_button=0,
                                buttons={9:{12:(38.09765,.7,70.2539),13:(36.65234,.7,70.55859)}})
        pilot.lift(state,2)
        self.assertEqual(pilot.walk.call_args.args[1],[37.375,.302,70.95625])
        pilot.button.assert_not_called()
        state.pos=(37.04,.302,70.95625)
        state.closest_door,state.closest_button=9,13
        pilot.lift(state,2)
        pilot.button.assert_called_once_with(state,9,force=True)

    def test_049_return_lift_blinks_once_before_the_upper_door_can_open(self):
        io = Mock(frame_timeout=0)
        pilot = Pilot(io,None,None,None)
        car = SimpleNamespace(open=False,elevator=2)
        s = SimpleNamespace(room='room049',roomdoors={1:7},doors={7:car},
                            targets={'lift1':((52.54,-12.81,79.125),)},inv={'key4':5},
                            blink=203,events={'room049':(16870,309,1)})
        pilot.lift(s,1)
        io.tap.assert_not_called()
        s.events['room049']=(16870,355,1)
        pilot.lift(s,1)
        pilot.lift(s,1)
        io.tap.assert_called_once_with('blink')

    def test_closed_lift_on_other_floor_uses_navigation(self):
        io = Mock(frame_timeout=0)
        pilot = Pilot(io, None, None, None)
        pilot.button, pilot.go = Mock(), Mock()
        door = SimpleNamespace(pos=(12, 0, 1), open=False, elevator=1)
        state = SimpleNamespace(pos=(4, .3, 1),room_id=5, roomdoors={1: 11},
                                doors={11: door}, targets={'lift1': ((13,0,1),0,0,False)})
        pilot.lift(state, 1)
        pilot.button.assert_not_called()
        pilot.go.assert_called_once_with(state, door.pos, 5, .8)

    def test_surveillance_stair_doors_override_native_waypoint_links_on_both_floors(self):
        graph = Mock()
        graph.room.return_value = 100
        graph.rooms = {100:('room2sl',(32,0,120))}
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        pilot.button, pilot.manipulate = Mock(), Mock()
        lower = SimpleNamespace(open=False, locked=False, pos=(33.875,0,117.5))
        upper = SimpleNamespace(open=False, locked=False, pos=(34.125,1.875,121))
        state = SimpleNamespace(room='room2sl',room_id=100,pos=(33.663,.302,117.506),
                                roomdoors={0:5,1:6},doors={5:lower,6:upper},
                                targets={'lockdown':((31.809,2.691,123.562),80)},
                                events={'room2sl':(1,-350,1)})
        self.assertFalse(pilot.step(state,{'goal':'release_lcz'}))
        pilot.button.assert_called_with(state,5)
        lower.open = True
        state.pos = (34.73,2.11,121)
        self.assertFalse(pilot.step(state,{'goal':'release_lcz'}))
        pilot.button.assert_called_with(state,6)
        upper.open = True
        state.buttons = {}
        self.assertFalse(pilot.step(state,{'goal':'release_lcz'}))
        pilot.manipulate.assert_called_once_with(state,'lockdown','y',-1)

    def test_049_cover_wait_tracks_actual_doctor_in_addition_to_room_event(self):
        pilot = Pilot(Mock(frame_timeout=0), None,
                      SimpleNamespace(rooms={3:('room2sl',(32,0,120))}), None)
        pilot.walk = Mock()
        lower = SimpleNamespace(pos=(33.875,0,117.5))
        upper = SimpleNamespace(pos=(34.125,1.875,121.0))
        state = SimpleNamespace(pos=(36.774,2.177,123.138),room_id=3,crouch=False,
            roomdoors={0:5,1:6},doors={5:lower,6:upper},events={'room2sl':(1,2,0)},
            npcs=[(10,(35.436,.855,117.50),5,0,False)])
        self.assertTrue(pilot.wait_for_surveillance_049(state))
        pilot.walk.assert_not_called()
        pilot.io.tap.assert_called_once_with('crouch')
        # State 7 can mean the doctor saw the player and began a live pursuit.
        state.crouch = True
        state.events['room2sl'] = (1,7,0)
        state.npcs = [(10,(34.73,2.076,121),2,0,False)]
        self.assertTrue(pilot.wait_for_surveillance_049(state))
        state.npcs = []
        self.assertFalse(pilot.wait_for_surveillance_049(state))
        self.assertTrue(pilot.remember['surveillance_049_clear'])

    def test_049_retreat_must_clear_footstep_range_and_can_be_revoked_by_the_pillar(self):
        pilot = Pilot(Mock(frame_timeout=0), None,
                      SimpleNamespace(rooms={3:('room2sl',(32,0,120))}), None)
        pilot.walk = Mock()
        lower = SimpleNamespace(pos=(33.875,0,117.5))
        upper = SimpleNamespace(pos=(34.125,1.875,121))
        state = SimpleNamespace(pos=(36.774,2.177,123.138), room_id=3, crouch=True,
            roomdoors={0:5,1:6}, doors={5:lower,6:upper}, events={'room2sl':(1,6,0)},
            npcs=[(10,(32.02,.201,124.51),2,0,False)])
        self.assertTrue(pilot.wait_for_surveillance_049(state))
        self.assertNotIn('surveillance_049_clear',pilot.remember)
        state.npcs=[]
        self.assertFalse(pilot.wait_for_surveillance_049(state))
        state.pos=(37.30,2.177,123.12)
        state.events['room2sl']=(1,7,0)
        state.npcs=[(10,(32.02,.201,124.96),2,0,False)]
        self.assertTrue(pilot.wait_for_surveillance_049(state))
        self.assertNotIn('surveillance_049_clear',pilot.remember)
        pilot.walk.assert_called_with(state,[36.6,2.177,123.16],False)
        pilot.remember['surveillance_049_clear']=True
        state.pos=(37.99,2.177,119.15)
        self.assertFalse(pilot.wait_for_surveillance_049(state))

    def test_049_cover_approach_uses_two_ends_of_the_post_in_rotated_room(self):
        def world(x, y, z):
            return [80+z,y,80-x]
        for local_x, side in ((5.66,6.0),(2.80,2.75)):
            pilot = Pilot(Mock(frame_timeout=0), None,
                          SimpleNamespace(rooms={3:('room2sl',(80,0,80))}), None)
            pilot.walk = Mock()
            state = SimpleNamespace(pos=world(local_x,2.177,.45),room_id=3,crouch=False,
                roomdoors={0:5,1:6},doors={5:SimpleNamespace(pos=world(1.875,0,-2.5)),
                                          6:SimpleNamespace(pos=world(2.125,1.875,1.0))},
                events={'room2sl':(1,2,0)},npcs=[(10,world(0,.201,-2.02),5,0,False)])
            self.assertTrue(pilot.wait_for_surveillance_049(state))
            self.assertEqual(pilot.walk.call_args.args[1],world(side,2.177,1.0))
            for x,z in ((side,1.0),(side,3.12),(4.6,3.16)):
                state.pos=world(x,2.177,z)
                self.assertTrue(pilot.wait_for_surveillance_049(state))
            pilot.io.tap.assert_called_once_with('crouch')

    def test_open_surveillance_upper_door_centers_the_player_before_crossing(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk = Mock()
        # Actual collision persisted from seq9406 through seq9564 after the real reader had opened.
        door = SimpleNamespace(open=True,swing=180,pos=(34.125,1.875,121.0))
        state = SimpleNamespace(pos=(34.401,2.177,123.166),roomdoors={1:6},doors={6:door},
            buttons={6:{1:(34.025,2.575,120.4),2:(34.225,2.575,121.6)}},
            targets={'lockdown':((31.808594,2.6914062,123.5625),80)})
        self.assertTrue(pilot.cross_surveillance_upper_door(state))
        pilot.walk.assert_called_with(state,[34.605,2.177,121.0],False)
        state.pos = (34.605,2.177,121.075)
        self.assertTrue(pilot.cross_surveillance_upper_door(state))
        pilot.walk.assert_called_with(state,[33.475,2.177,121.0],False)
        state.pos = (33.78,2.177,121.02)
        self.assertFalse(pilot.cross_surveillance_upper_door(state))
        self.assertTrue(pilot.remember['crossed_surveillance_upper'])

    def test_surveillance_moved_reader_uses_actual_side_of_closed_lower_door(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk = Mock()
        pilot.equip = Mock(return_value=True)
        door = SimpleNamespace(open=False,pos=(33.875,0,117.5),card=3)
        state = SimpleNamespace(room='room2sl',pos=(33.67,.302,117.82),eye=(33.67,.88,117.82),
                                roomdoors={0:5,1:6},doors={5:door},tool=lambda _: 'key6',
                                buttons={5:{1:(34.25,.7,118.125),2:(33.775,.7,116.9)}},
                                closest_door=5,closest_button=1)
        pilot.button(state,5)
        pilot.equip.assert_called_once_with(state,'key6')
        pilot.io.click.assert_not_called()
        stand = pilot.walk.call_args.args[1]
        self.assertAlmostEqual(stand[0],33.495)
        self.assertAlmostEqual(stand[2],116.9)

    def test_008_airlock_button_is_chosen_from_suit_side_despite_distance(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk = Mock()
        # Steam room at (88,88) rotated 180 degrees. The reader beyond the
        # airlock is closer to the player standing beside the suit.
        far_side = (88-164/256,.7,88+128/256)
        suit_side = (88-432/256,.7,88+480/256)
        state = SimpleNamespace(room='008',roomdoors={0:4,1:5},
            doors={4:SimpleNamespace(pos=(86.84375,0,90.625)),
                   5:SimpleNamespace(pos=(86.84375,0,88.5625),open=False,card=0)},
            pos=(88.297,.302,89.547),eye=(88.297,.9,89.547),
            buttons={5:{1:far_side,2:suit_side}},closest_door=5,closest_button=1)
        pilot.button(state,5)
        pilot.io.click.assert_not_called()
        stand = pilot.walk.call_args.args[1]
        self.assertEqual(stand[0],suit_side[0])
        self.assertAlmostEqual(stand[2],suit_side[2]+.28)

    def test_079_chamber_follows_both_readers_and_the_walkable_stair_lane(self):
        graph=Graph(rows(Path(__file__).parent/'observed'/'Steam-branch-CB-map.tsv','graph'))
        room=graph.room({'room':'room079','gx':15,'gy':7})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.walk=Mock()
        pilot.button=Mock()
        pilot.stop=Mock()
        doors={w.door:SimpleNamespace(room=room,pos=w.pos,card=card,open=False,swing=0,locked=False)
               for w in graph.ways.values() if w.room==room and w.door
               for card in [{944:4,945:3,946:-1}[w.door]]}
        s=SimpleNamespace(room_id=room,pos=(120,.302,56),doors=doors,roomdoors={0:945},visible={356})
        s.can_use=lambda door:door.card in (3,4)
        computer=(117.375,-2.1875,48.75)
        self.assertEqual(graph.path(s,computer,room,{},{room}),[])
        visited=[]
        def drive(leaving):
            for _ in range(40):
                pilot.walk.reset_mock()
                pilot.button.reset_mock()
                if pilot.walk_079(s,leaving):
                    return
                if pilot.button.called:
                    handle=pilot.button.call_args.args[1]
                    doors[handle].open=True
                    doors[handle].swing=180
                    visited.append(handle)
                else:
                    s.pos=pilot.walk.call_args.args[1]
                    visited.append((s.pos[0],s.pos[2]))
            self.fail('did not traverse the chamber')
        drive(False)
        self.assertEqual([handle for handle in visited if isinstance(handle,int)],[944,945])
        self.assertIn((122.7,50.875),visited)
        self.assertLess(((s.pos[0]-computer[0])**2+(s.pos[2]-computer[2])**2)**.5,2.8)
        for door in doors.values():
            door.open=False
        visited.clear()
        drive(True)
        self.assertEqual([handle for handle in visited if isinstance(handle,int)],[945,944])
        self.assertEqual((s.pos[0],s.pos[2]),(123.45,56.0))

    def test_079_rotated_room_keeps_the_first_approach_before_the_outer_reader(self):
        pilot=Pilot(Mock(frame_timeout=0),None,SimpleNamespace(rooms={6:('room079',(16,0,72))}),None)
        pilot.walk=Mock()
        s=SimpleNamespace(room_id=6,pos=(16,.3,72),roomdoors={0:8},doors={
            7:SimpleNamespace(room=6,pos=(16,-1.75,67.5625),card=4),
            8:SimpleNamespace(room=6,pos=(10.3125,-1.75,68.1875),card=3)})
        self.assertFalse(pilot.walk_079(s))
        self.assertEqual(pilot.walk.call_args.args[1],(16.0,.3,68.55))

    def test_gatea_outer_grade_five_shutter_precedes_the_elevator(self):
        graph=Graph(rows(Path(__file__).parent/'observed'/'Steam-branch-CB-map.tsv','graph'))
        room=graph.room({'room':'gateaentrance','gx':15,'gy':1})
        pilot=Pilot(Mock(frame_timeout=0),None,graph,None)
        pilot.button=Mock()
        pilot.lift=Mock()
        door=SimpleNamespace(open=False,swing=0,card=5)
        s=SimpleNamespace(room_id=room,room='gateaentrance',doors={1021:door},
                          roomdoors={1:1021},pos=(120,.301,11.7),visible={792})
        s.can_use=lambda door:True
        self.assertNotIn(826,graph.path(s,(115.90625,0,6),room,{},{room}))
        stage={'room':'gateaentrance','gx':15,'gy':1,'goal':'gate_a'}
        pilot.step(s,stage)
        pilot.button.assert_called_once_with(s,1021)
        pilot.lift.assert_not_called()
        door.open,door.swing=True,180
        pilot.step(s,stage)
        pilot.lift.assert_called_once_with(s,0)

    def test_079_panel_normal_comes_from_entrance_even_when_readers_line_up(self):
        graph = SimpleNamespace(rooms={3:('room079',(120,0,56))})
        pilot = Pilot(Mock(frame_timeout=0), None, graph, None)
        state = SimpleNamespace(room='room079',room_id=3,
            doors={4:SimpleNamespace(room=3,card=4,pos=(124.4375,-1.75,56)),
                   5:SimpleNamespace(room=3,card=3,pos=(123.8125,-1.75,50.3125))})
        self.assertEqual(pilot.reader_axis(state,5,[1.94,0]),0)

    def test_008_collects_the_suit_from_inside_the_open_airlock(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk, pilot.find_008_suit = Mock(), Mock()
        outer = SimpleNamespace(pos=(86.84375,0,90.625),open=True,swing=180)
        inner = SimpleNamespace(pos=(86.84375,0,88.5625),open=False,swing=0)
        state = SimpleNamespace(pos=(87.2122,.302,90.90088),roomdoors={0:10,1:11},doors={10:outer,11:inner},
                                events={'008':(1,0,0)},inv={'key6':2},mask=2,selected='')
        self.assertFalse(pilot.contain_008(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,90.90088],False,look_at=[86.84375,0,89.125])
        pilot.find_008_suit.assert_not_called()
        state.pos = (86.85,.302,90.145)
        self.assertFalse(pilot.contain_008(state))
        pilot.find_008_suit.assert_called_once_with(state)

    def test_008_inner_airlock_button_is_used_before_approaching_the_lid(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.button, pilot.manipulate, pilot.walk = Mock(), Mock(), Mock()
        outer = SimpleNamespace(pos=(0,0,0),open=True,swing=180)
        inner = SimpleNamespace(pos=(2.0625,0,0),open=False,swing=0)
        state = SimpleNamespace(pos=(1,.302,.6),roomdoors={0:10,1:11},doors={10:outer,11:inner},
                                events={'008':(1,0,0)},inv={'hazmatsuit':4},mask=0,hazmat=1)
        self.assertFalse(pilot.contain_008(state))
        pilot.button.assert_called_once_with(state,11)
        pilot.manipulate.assert_not_called()
        inner.open, inner.swing = True, 180
        state.pos = (1.95,.302,.02)
        self.assertFalse(pilot.contain_008(state))
        pilot.walk.assert_called_with(state,[2.6925,.302,0],False,look_at=[3.5625,0,0])
        state.pos = (2.5,.302,.02)
        self.assertFalse(pilot.contain_008(state))
        pilot.manipulate.assert_called_once_with(state,'lid','y',1)

    def test_008_returns_through_the_interlocked_airlock_from_the_chamber_side(self):
        pilot=Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.walk, pilot.button=Mock(),Mock()
        outer=SimpleNamespace(pos=(86.84375,0,90.625),open=False,swing=0)
        inner=SimpleNamespace(pos=(86.84375,0,88.5625),open=True,swing=180)
        state=SimpleNamespace(pos=(86.85,.302,88.16),doors={10:outer,11:inner},roomdoors={0:10,1:11})
        self.assertTrue(pilot.leave_008(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,89.1925],False,look_at=[86.84375,0,90.0625])
        state.pos=(86.85,.302,89.04)
        self.assertTrue(pilot.leave_008(state))
        pilot.button.assert_called_once_with(state,11,close=True)
        outer.open,outer.swing,inner.open,inner.swing=True,180,False,0
        state.pos=(86.85,.302,90.28)
        self.assertTrue(pilot.leave_008(state))
        pilot.walk.assert_called_with(state,[86.84375,.302,91.255],False,look_at=[86.84375,0,92.125])
        state.pos=(86.85,.302,91.1)
        self.assertFalse(pilot.leave_008(state))

    def test_008_suit_is_worn_before_lid_and_removed_before_selecting_a_card(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.find_008_suit, pilot.equip, pilot.manipulate = Mock(), Mock(), Mock()
        state = SimpleNamespace(events={'008': (1,0,0)}, doors={}, roomdoors={},
                                inv={'supergasmask': 3}, selected='', mask=2, hazmat=0)
        self.assertFalse(pilot.contain_008(state))
        pilot.find_008_suit.assert_called_once_with(state)
        state.inv['hazmatsuit'] = 4
        state.selected = 'hazmatsuit'
        self.assertFalse(pilot.contain_008(state))
        pilot.equip.assert_called_with(state, 'hazmatsuit')
        pilot.manipulate.assert_not_called()
        state.mask, state.hazmat, state.selected = 0, 1, ''
        self.assertFalse(pilot.contain_008(state))
        pilot.manipulate.assert_called_once_with(state, 'lid', 'y', 1)
        state.events['008'] = (2,1,0)
        self.assertFalse(pilot.contain_008(state))
        pilot.equip.assert_called_with(state, 'hazmatsuit')
        # At the end of the removal animation the game drops the suit.
        del state.inv['hazmatsuit']
        state.hazmat = 0
        self.assertFalse(pilot.contain_008(state))
        pilot.equip.assert_called_with(state, 'supergasmask')
        state.mask = 2
        self.assertTrue(pilot.contain_008(state))

    def test_008_old_observer_requires_unlock_when_it_misses_sealed_event(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.find_008_suit, pilot.equip, pilot.manipulate = Mock(), Mock(), Mock()
        door = SimpleNamespace(locked=True)
        state = SimpleNamespace(events={'008': (1,0,0)}, doors={5:door},roomdoors={2:5},
                                inv={'hazmatsuit':2},selected='',mask=0)
        self.assertFalse(pilot.contain_008(state))
        pilot.manipulate.assert_called_once_with(state,'lid','y',1)
        del state.events['008']
        del state.inv['hazmatsuit']
        state.mask = 2
        self.assertFalse(pilot.contain_008(state))
        door.locked = False
        self.assertTrue(pilot.contain_008(state))

    def test_008_passes_the_locker_partition_before_approaching_a_visible_suit(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk, pilot.go = Mock(), Mock(return_value=False)
        suit = (88.297,.05,89.547)
        state = SimpleNamespace(items={13:('hazmatsuit',suit)},roomdoors={0:4,1:5},room_id=100,
                                doors={4:SimpleNamespace(pos=(86.84375,0,90.625)),
                                       5:SimpleNamespace(pos=(86.84375,0,88.5625))},
                                pos=(87.055916,.302,90.220116))
        pilot.find_008_suit(state)
        pilot.walk.assert_called_with(state,(86.84375,.302,89.175),False)
        pilot.go.assert_not_called()
        state.pos=(86.9,.302,89.3)
        pilot.find_008_suit(state)
        pilot.go.assert_called_with(state,suit,100,.44,True)
        # Once rounding the end, walking towards the suit makes depth decrease.
        state.pos=(87.17,.302,89.36)
        pilot.find_008_suit(state)
        self.assertEqual(pilot.go.call_count,2)

    def test_008_old_ground_suit_is_located_from_rotated_airlock(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.go, pilot.aim = Mock(return_value=True), Mock()
        # Approaching a room rotated 90 degrees: local +Z points east.
        state = SimpleNamespace(items={},roomdoors={0:4,1:5},room_id=100,
                                doors={4:SimpleNamespace(pos=(1,0,2)),
                                       5:SimpleNamespace(pos=(3.0625,0,2))},
                                closest_item=123,crouch=True,eye=(0,.5,0),pos=(2.34,.3,2.8))
        pilot.find_008_suit(state)
        pilot.go.assert_called_once_with(state,(1+276/256,.05,2+372/256),100,.44,True)
        pilot.io.click_target.assert_called_once_with('item', None)

    def test_008_approaches_the_near_side_of_the_container_beyond_the_last_waypoint(self):
        pilot = Pilot(Mock(frame_timeout=0), None, None, None)
        pilot.walk, pilot.target = Mock(), Mock()
        inner = SimpleNamespace(pos=(86.84375,0,88.5625))
        lid = (86.859375,.5078125,85.984375)
        s = SimpleNamespace(pos=(86.85536,.302,88.097664),roomdoors={1:7},doors={7:inner},
                            targets={'lid':(lid,0,0,False,1)})
        pilot.manipulate(s,'lid','y',1)
        stand = pilot.walk.call_args.args[1]
        self.assertAlmostEqual(stand[2],86.70436,places=4)
        self.assertLess(abs(stand[0]-lid[0]),.01)
        pilot.target.assert_not_called()

    def test_drag_respects_inverted_mouse_for_stock_008(self):
        for invert, movement in ((0,90),(1,-90)):
            io = Mock(frame_timeout=0)
            io.frame_reader = None
            pilot = Pilot(io, None, None, None)
            pilot.aim = Mock(return_value=(0, 0))
            at = (1, .8, 1)
            # The pivot is behind solid container geometry. The stock game
            # still accepts a drag within one unit, using the camera frustum.
            state = SimpleNamespace(pos=(1,.3,.35),eye=at,invert=invert,
                                    targets={'lid':(at,0,0,False,1)})
            pilot.target = Mock(side_effect=AssertionError('walked into 008 container'))
            with mockpatch('controller.time.sleep'):
                pilot.manipulate(state, 'lid', 'y', 1)
            io.look.assert_called_once_with(0, movement, .20)

    def test_914_collects_first_aid_and_stages_while_running(self):
        write = Mock()
        pilot = Pilot(Mock(frame_timeout=0),None,None,write)
        pilot.phase = 'running'
        pilot.collect_914_first_aid = Mock(return_value=False)
        pilot.wait_at_914_output = Mock()
        pilot.pickup = Mock()
        target = ((0,0,0),0,0,True,1)
        state = SimpleNamespace(room_id=1, pos=(1,.3,1), inv={}, items={}, tick=25, closest_item=0,
                                doors={},roomdoors={},
                                events={'914': (600,)}, targets={'input': target,'output': target})
        self.assertFalse(pilot.refine(state))
        pilot.collect_914_first_aid.assert_called_once_with(state)
        pilot.wait_at_914_output.assert_not_called()
        state.inv['firstaid'] = 1
        self.assertFalse(pilot.refine(state))
        pilot.wait_at_914_output.assert_called_once_with(state)
        write.assert_any_call('914_first_aid',tick=25,native_timer=600)
        state.events['914'] = (0,)
        self.assertFalse(pilot.refine(state))
        pilot.pickup.assert_called_once_with(state,'key3',1,(0,0,0),('key3','supergasmask'),True)

    def test_914_submits_one_fast_smoothed_camera_turn(self):
        io, write = Mock(frame_timeout=0), Mock()
        pilot = Pilot(io,None,None,write)
        control = ((0,1,1),0,0,True,1)
        state = SimpleNamespace(eye=(0,1,0),yaw=180,sens=0.,tick=10,playable=1,menu=0,
                                inv_open=0,ending='',kill=0,targets={'dial':control})
        self.assertFalse(pilot.face_914_controls(state))
        io.look.assert_called_once_with(1000,0,duration=.16)
        state.yaw, state.tick = 5, 38
        self.assertTrue(pilot.face_914_controls(state))
        write.assert_called_once_with('914_turn',frames=28,degrees=180.,remaining=5)

    def test_049_uses_the_south_aisle_when_zombies_block_north(self):
        write = Mock()
        pilot = Pilot(Mock(frame_timeout=0),None,None,write)
        pilot.walk = Mock()
        north = Door((41,-13.57,72.4),True,180,False,0,0,1,False)
        south = Door((41,-13.57,64.9),True,180,False,0,0,1,False)
        state = SimpleNamespace(room='room049',pos=(42.8,-13.57,68.7),
            roomdoors={4:1,5:2},doors={1:north,2:south},targets={'powerfeed': ((43,-13,68.6),)},
            npcs=[(11,(41.1,-13.6,72.7),2,0,True),(11,(41.4,-13.6,72.1),3,0,True)])
        self.assertTrue(pilot.cross_049_power_aisle(state))
        write.assert_called_once_with('049_power_aisle',slot=5,occupied=[4],xyz=state.pos)
        pilot.walk.assert_called_once_with(state,[42.19,-13.57,64.9],True)

    def test_049_uses_other_car_after_real_ambush(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.lift = Mock()
        pilot.remember['descent_lift'] = 2
        pos = (10,-13,10)
        state = SimpleNamespace(pos=(10,-13,13), inv={'key4':3}, npcs=[], doors={}, roomdoors={},
            targets={'lift1':((30,-13,30),), 'lift3':(pos,),
                     'powerfeed':(None,-80), 'generator':(None,80)})
        self.assertFalse(pilot.basement(state, 1, (0,0,0)))
        pilot.lift.assert_called_with(state,3)
        state.npcs = [(10,pos,2,0,False)]
        self.assertFalse(pilot.basement(state, 1, (0,0,0)))
        pilot.lift.assert_called_with(state,1)
        state.npcs = []
        self.assertFalse(pilot.basement(state, 1, (0,0,0)))
        pilot.lift.assert_called_with(state,1)

    def test_out_of_range_elevator_uses_reported_target(self):
        pilot = Pilot(Mock(frame_timeout=0),None,None,None)
        pilot.go = Mock()
        p = (30,-13,30)
        state = SimpleNamespace(room_id=5,roomdoors={1:11},doors={},targets={'lift1':(p,)})
        pilot.lift(state,1)
        pilot.go.assert_called_once_with(state,p,5)

    def test_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'CB-telemetry.tsv'
            for data in ('sample\t1\n','sample\t1\nend\t2\n','sample\t1\nend\t1'):
                path.write_text(data)
                self.assertIsNone(rows(path,'sample'))
            path.write_text('sample\t1\nend\t1\n')
            self.assertEqual(len(rows(path,'sample')),2)

    def test_patcher(self):
        raw=('Global VersionNumber$ = "1.3.11"\r\nInclude "UpdateEvents.bb"\r\n'
             '\t\tRenderWorld2()\r\n').encode('ascii')
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            (root/'Main.bb').write_bytes(raw)
            patch(root)
            expected=(root/'Main.bb').read_bytes()
            patch(root)
            self.assertEqual((root/'Main.bb').read_bytes(),expected)
            self.assertEqual(expected.count(b'CBSnapshot()'),1)
            self.assertEqual(expected.count(b'\r\n'),5)


if __name__=='__main__':
    unittest.main()
