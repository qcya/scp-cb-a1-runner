import json
import tempfile
import unittest
from pathlib import Path
from verify_run import result
from navigation import Graph,rows

class EvidenceTests(unittest.TestCase):
    def test_display_clock_excludes_inventory_time(self):
        from runner_core import confirmed_display_time
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            clock = path/'CB-speedrun-clock.tsv'
            body = ("event\ttoken\twinmm_ms\tactive_ms\n"
                    "start\ttake\t1000\t0\n"
                    "pause\ttake\t1500\t500\n"
                    "resume\ttake\t1900\t500\n"
                    "finish\ttake\t2600\t1200\n")
            clock.write_text(body,'ascii')
            self.assertEqual(confirmed_display_time(path,'take',1600),
                             {'display_ms':1200,'inventory_pause_ms':400})
            clock.write_text(body.replace('1900\t500','1900\t600'),'ascii')
            with self.assertRaises(ValueError):
                confirmed_display_time(path,'take',1600)

    def test_native_steam_guard_exit_in_fixed_one_life_mode(self):
        from runner_core import confirmed_opening, confirmed_settings
        folder=Path(__file__).parent/'observed/steam-opening'
        token='00000000000000000000000000000001'
        seed='QC000101010111H'
        confirmed_settings(folder,seed,token,perfect_rng=True)
        # This actual opening ended in a later death at the test room.
        race=(folder/'CB-race.tsv').read_text('ascii').splitlines()
        self.assertEqual(race[-1].split('\t')[::3], ['invalid','death'])
        with self.assertRaises(ValueError):
            result(folder/'CB-race.tsv',seed)
        self.assertEqual(confirmed_opening(folder,seed,token),
                         {'distance':6.3614755,'height_gap':1.4838333})

    def test_steam_branch_map_has_nine_stages_and_59_room_crossings(self):
        from live_plan import plan_for_map
        root=Path(__file__).parent
        graph=Graph(rows(root/'observed/Steam-branch-CB-map.tsv','graph'))
        self.assertEqual(graph.seed,'QC000101010111H')
        plan=plan_for_map(graph,json.loads((root/'seeds/sprint-route.json').read_text('utf8')))
        expected=[('pickup_mask_key1',2),('pickup_key2',2),('refine_omni_mask',3),
                  ('release_lcz',3),('contain_008',13),('remote_off',19),
                  ('speak_079',7),('remote_on',7),('gate_a',3)]
        crossings={(way.room,graph.ways[neighbor].room) for way in graph.ways.values()
                   for neighbor in way.neighbors if neighbor in graph.ways and graph.ways[neighbor].room!=way.room}
        actual=[]
        previous=None
        for stage in plan['stages']:
            rooms=[graph.room(hop) for hop in stage['path']]
            if previous is None:
                self.assertEqual(graph.rooms[rooms[0]][0],'start')
            else:
                self.assertEqual(rooms[0],previous)
            self.assertEqual(rooms[-1],graph.room(stage))
            for edge in zip(rooms,rooms[1:]):
                self.assertIn(edge,crossings)
            actual.append((stage['goal'],len(rooms)-1))
            previous=rooms[-1]
        self.assertEqual(actual,expected)
        self.assertEqual(sum(count for _,count in actual),59)
        self.assertEqual(graph.rooms[previous][0],'gateaentrance')

    def test_real_map_contains_every_planned_crossing(self):
        root=Path(__file__).parent
        plan=json.loads((root/'seeds'/'best-route.json').read_text('utf8'))
        graph=Graph(rows(root/'observed'/'CB-map.tsv','graph'))
        self.assertEqual(plan['seed'],graph.seed)
        cross={(w.room,graph.ways[n].room) for w in graph.ways.values() for n in w.neighbors if n in graph.ways}
        count=0
        for stage in plan['stages']:
            rooms=[graph.room(step) for step in stage['path']]
            for edge in zip(rooms,rooms[1:]):
                self.assertIn(edge,cross);count+=1
        self.assertGreaterEqual(count,70)

    def test_measured_incomplete_run_is_not_accepted(self):
        p=Path(__file__).parent/'observed'/'CB-race-partial.tsv'
        with self.assertRaisesRegex(ValueError,'No verified A1 finish'):
            result(p,'QCYA11101001016')

class RehearsalTests(unittest.TestCase):
    def test_compare_requires_two_independent_runs_and_finds_first_difference(self):
        from fixed_take import compare
        keys='tick take seed map room px py pz yaw pitch blink x173 y173 z173 idle173 world'.replace(' ','\t')+'\n'
        def sample(token,x): return f'1\t{token}\t173\tQC\tstart\t1.1\t2.2\t3.3\t0\t0\t4\t{x}\t10\t20\t0\t12345\n'
        with tempfile.TemporaryDirectory() as tmp:
            a,b=[Path(tmp)/s for s in ('a.tsv','b.tsv')]; a.write_text(keys+sample('a'*32,'8'))
            with self.assertRaises(ValueError):compare(a,a)
            b.write_text(keys+sample('b'*32,'8'));self.assertTrue(compare(a,b)['equal'])
            b.write_text(keys+sample('b'*32,'9'));self.assertEqual(compare(a,b)['first_difference'],'x173')

    def test_planner_rebuilds_from_observed_map(self):
        from live_plan import plan_for_map
        root=Path(__file__).parent;plan=json.loads((root/'seeds/best-route.json').read_text('utf8'))
        graph=Graph(rows(root/'observed/CB-map.tsv','graph'))
        self.assertIs(plan_for_map(graph,plan),plan)
        plan['stages'][0]['path'][0]['gx']+=5
        fixed=plan_for_map(graph,plan)
        self.assertEqual(fixed['source'],'live Steam waypoints')
        self.assertEqual([s['goal'] for s in fixed['stages']],[s['goal'] for s in plan['stages']])
        self.assertEqual(graph.rooms[graph.room(fixed['stages'][0]['path'][0])][0],'start')
