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

class NaturallyMissing008Tests(unittest.TestCase):
    def setUp(self):
        from steam_run import early_seed_route
        self.plan = json.loads(early_seed_route('PC011100000110T').read_text('utf8'))
        # These fixtures exercise the original plan before loading the extra
        # rooms needed to obtain a stock level-five card.
        self.plan.pop('access_card')
        # Convert the candidate to a synthetic room-link fixture. These records
        # exercise the native-input contract and are not evidence of a Steam run.
        self.seed = self.plan['seed']
        locations = {}
        neighbors = {}
        for stage in self.plan['stages']:
            last = None
            for p in stage['path']:
                key = p['x'],p['z']
                locations[key] = p['room']
                neighbors.setdefault(key,set())
                if last is not None:
                    neighbors[last].add(key)
                    neighbors[key].add(last)
                last = key
        ids = {p:n+1 for n,p in enumerate(locations)}
        graph = [['graph','1',self.seed]]
        for (x,z),name in locations.items():
            handle = ids[x,z]
            graph.append(['room',str(handle),name,str(x),'0',str(z)])
            graph.append(['way',str(handle+100),str(handle),'0',str(x),'0',str(z),
                          *(str(ids[n]+100) for n in neighbors[x,z])])
        self.graph = Graph(graph+[['end','1']])
        self.hole = self.graph.room(self.plan['stages'][3])
        self.state = State([['sample','11',self.seed,'1'],['capability','106sinkhole'],
                            ['event','106sinkhole',str(self.hole),'1','0','0'],
                            ['event','room2sl','900','0','0','1'],['end','11']])

    def test_fixture_confirms_actual_room_absence_and_first_tunnel(self):
        p = plan_early_106(self.graph,self.plan,self.state)
        self.assertTrue(p['native_008_absent'])
        self.assertEqual(p['crossings'],34)
        self.assertEqual(p['stages'][3]['exit'],p['stages'][4]['path'][0])
        self.assertEqual([s['goal'] for s in p['stages'][-4:]],
                         ['remote_off','speak_079','remote_on','gate_a'])
        self.assertNotIn('contain_008',[s['goal'] for s in p['stages']])

    def test_914_five_card_route_does_not_require_crossing_a_level_five_reader_early(self):
        self.plan['access_card'] = 'key5'
        self.plan['card_source'] = '914'
        stages = plan_early_106(self.graph,self.plan,self.state)['stages']
        self.assertEqual([s['goal'] for s in stages[2:]],
                         ['refine_level5_mask','early_106','remote_off','speak_079','remote_on','gate_a'])
        self.assertEqual(stages[4]['path'][0],stages[3]['exit'])

    def test_five_card_route_adds_real_storage_after_the_native_tunnel(self):
        from navigation import Way
        tunnel = self.graph.room(plan_early_106(self.graph,self.plan,self.state)['stages'][3]['exit'])
        control = self.graph.room(self.plan['stages'][-4])
        handles = {way.room: i for i,way in self.graph.ways.items()}
        self.graph.rooms.update({777:('room049',(72,0,48)), 778:('room2sroom',(80,0,48))})
        self.graph.ways.update({
            877:Way(777,0,(72,0,48),[handles[tunnel],878]),
            878:Way(778,0,(80,0,48),[877,handles[control]]),
        })
        self.graph.ways[handles[tunnel]].neighbors.append(877)
        self.graph.ways[handles[control]].neighbors.append(878)
        self.plan['access_card'] = 'key5'
        self.plan.pop('card_source',None)
        stages = plan_early_106(self.graph,self.plan,self.state)['stages']
        self.assertEqual([s['goal'] for s in stages[2:7]],
                         ['refine_key2_mask','early_106','pickup_key4','pickup_key5','remote_off'])
        self.assertEqual(stages[4]['path'][0],stages[3]['exit'])
        self.assertEqual(self.graph.room(stages[4]),777)
        self.assertEqual(self.graph.room(stages[5]),778)
        self.assertEqual([s['goal'] for s in stages[-3:]],['speak_079','remote_on','gate_a'])

    def test_native_008_room_and_event_each_veto_candidate(self):
        self.graph.rooms[777] = ('008',(8,0,64))
        with self.assertRaisesRegex(ValueError,'含有 008'):
            plan_early_106(self.graph,self.plan,self.state)
        del self.graph.rooms[777]
        self.state.room_events[777,'008'] = (0,0,0)
        with self.assertRaisesRegex(ValueError,'含有 008'):
            plan_early_106(self.graph,self.plan,self.state)

    def test_native_opening_cannot_cross_an_unexpected_active_sinkhole(self):
        key_room = self.graph.room(self.plan['stages'][1])
        choke = next(room for room,(name,_) in self.graph.rooms.items()
                     if name=='room3_2' and room != self.hole)
        self.assertNotEqual(key_room,choke)
        self.state.room_events[choke,'106sinkhole'] = (1,0,0)
        with self.assertRaisesRegex(ValueError,'没有连通'):
            plan_early_106(self.graph,self.plan,self.state)

    def test_route_to_hole_avoids_native_173_airlock_when_another_path_exists(self):
        stage = self.plan['stages'][3]
        entrance = self.graph.room(stage['path'][0])
        trapped = next(self.graph.room(hop) for hop in stage['path'] if hop['room']=='lockroom')
        existing = {way.room: node for node,way in self.graph.ways.items()}
        self.state.room_events[trapped,'lockroom173'] = (0,0,0)
        from navigation import Way
        self.graph.rooms[778] = ('room2',(8,0,104))
        self.graph.ways[779] = Way(778,0,(8,0,104),[existing[entrance],existing[self.hole]])
        self.graph.ways[existing[entrance]].neighbors.append(779)
        self.graph.ways[existing[self.hole]].neighbors.append(779)
        new_stage = plan_early_106(self.graph,self.plan,self.state)['stages'][3]
        self.assertEqual([h['room'] for h in new_stage['path']], ['914','room2',stage['room']])

    def test_unknown_seed_cannot_select_an_unlisted_route(self):
        from steam_run import early_seed_route
        with self.assertRaisesRegex(ValueError,'未收录'):
            early_seed_route('../sprint-route')
