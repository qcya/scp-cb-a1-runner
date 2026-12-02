import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from controller import Pilot
from live_plan import plan_early_106, plan_for_map
from navigation import Graph, State, rows


BUNDLE = Path(__file__).resolve().parent


class Early106Tests(unittest.TestCase):
    def setUp(self):
        self.graph = Graph(rows(BUNDLE/'observed'/'Steam-branch-CB-map.tsv','graph'))
        base = json.loads((BUNDLE/'seeds'/'sprint-route.json').read_text('utf8'))
        self.standard = plan_for_map(self.graph,base)
        self.hole = self.graph.room(dict(room='room3_2',gx=12,gy=16))
        # Inject only the event for planner tests. The map is a real Steam export.
        self.state = State([['sample','1',self.graph.seed,str(self.graph.rev)],
                            ['capability','106sinkhole'],
                            ['event','106sinkhole',str(self.hole),'1','0','0'],
                            ['event','room2sl','5','0','0','1'],['end','1']])

    def plan(self):
        return plan_early_106(self.graph,self.standard,self.state)

    def test_shortcut_requires_a_native_event_and_preserves_standard_plan(self):
        before = copy.deepcopy(self.standard)
        plan = self.plan()
        self.assertEqual(self.standard,before)
        self.assertEqual(plan['stages'][:3],before['stages'][:3])
        self.assertEqual(plan['stages'][5:],before['stages'][5:])
        self.assertEqual(plan['stages'][3]['goal'],'early_106')
        self.assertEqual(self.graph.room(plan['stages'][3]),self.hole)
        exit = plan['stages'][3]['exit']
        self.assertEqual((exit['room'],exit['x'],exit['z']),('tunnel',72,88))
        onward = plan['stages'][4]['path']
        self.assertEqual(onward[0],exit)
        self.assertEqual([(p['room'],p['x'],p['z']) for p in onward[1:]],
                         [('checkpoint1',72,96),('room3',72,104),('room3_2',80,104),
                          ('room3_2',88,104),('checkpoint1',88,96),('008',88,88)])
        self.assertEqual(plan['stages'][4]['crossings'],6)
        self.assertEqual(plan['crossings'],sum(i['crossings'] for i in plan['stages']))

    def test_missing_capability_or_only_an_event_outside_lcz_fails(self):
        self.state.capabilities.clear()
        with self.assertRaisesRegex(ValueError,'观察器'):
            self.plan()
        self.state.capabilities.add('106sinkhole')
        outside = self.graph.room(dict(room='tunnel',gx=9,gy=11))
        self.state.room_events = {(outside,'106sinkhole'):(1,0,0)}
        with self.assertRaisesRegex(ValueError,'轻收容区'):
            self.plan()

    def test_nearest_of_two_real_supported_sinks_is_selected(self):
        nearer = self.graph.room(dict(room='room3_2',gx=9,gy=16))
        self.state.room_events[nearer,'106sinkhole'] = (1,0,0)
        self.assertEqual(self.graph.room(self.plan()['stages'][3]),nearer)

    def test_require_sinking_pocket_tunnel_and_lock_transition_in_order(self):
        stage = self.plan()['stages'][3]
        p = Pilot(SimpleNamespace(),None,self.graph,Mock())
        p.walk = Mock()
        p.stop = Mock()
        state = self.state
        state.room_id = self.graph.room(self.standard['stages'][2])
        state.room = '914'
        self.assertIsNone(p.early_106(state,stage))
        state.room_id = self.hole
        state.room, state.pos = self.graph.rooms[self.hole]
        state.pos = (state.pos[0]+1,.3,state.pos[2])
        self.assertFalse(p.early_106(state,stage))
        p.walk.assert_called_once_with(state,self.graph.rooms[self.hole][1])
        state.pos = self.graph.rooms[self.hole][1]
        state.room_events[self.hole,'106sinkhole'] = (1,1.65,0)
        self.assertFalse(p.early_106(state,stage))
        state.room_id = next(r for r,(n,_) in self.graph.rooms.items() if n=='pocketdimension')
        state.room, state.pos = self.graph.rooms[state.room_id]
        self.assertFalse(p.early_106(state,stage))
        state.room_id = self.graph.room(stage['exit'])
        state.room, state.pos = self.graph.rooms[state.room_id]
        with self.assertRaisesRegex(ValueError,'尚未解锁'):
            p.early_106(state,stage)
        state.events['room2sl'] = (0,0,0)
        self.assertTrue(p.early_106(state,stage))
        self.assertEqual([call.args[0] for call in p.write.call_args_list],
                         ['early_106_locked','early_106_sinking','early_106_pocket','early_106_exit'])

    def test_already_open_lock_or_unrelated_pocket_capture_is_refused(self):
        stage = self.plan()['stages'][3]
        p = Pilot(SimpleNamespace(),None,self.graph,None)
        s = self.state
        s.room = 'pocketdimension'
        s.events['room2sl'] = (0,0,0)
        with self.assertRaisesRegex(ValueError,'仍处于封锁'):
            p.early_106(s,stage)
        s.events['room2sl'] = (0,0,1)
        with self.assertRaisesRegex(ValueError,'下沉过程'):
            p.early_106(s,stage)
