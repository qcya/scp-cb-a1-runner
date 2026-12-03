"""A recording can only be cropped against its own finished game."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from watch import active_token, archived_finish, launch_command
from steam_run import reference_directory, route_file
from record_media import wcap_for


class RecordingReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = Path(temp.name) / 'game'
        self.game.mkdir()
        self.take = self.game.parent / 'attempts' / 'example'
        self.take.mkdir(parents=True)
        self.token = 'a' * 32
        self.seed = 'example'
        proof = dict(run_token=self.token, seed=self.seed, ending='A1', one_life=True, loaded_saves=0, wall_ms=6000)
        (self.take / 'launch.json').write_text(json.dumps({'run_token': self.token}))
        (self.take / 'reference-candidate.json').write_text(json.dumps(proof))
        (self.game / 'CB-newrun-status.tsv').write_text(f'{self.token}\texample\t0\tSafe\tstart\n')
        (self.take / 'CB-race.tsv').write_text('event\twall_ms\tseed\tvalue\nstart\t0\texample\tstart\nroom\t1\texample\tgatea\nfinish\t6000\texample\tA1\n')
        (self.take / 'CB-clock.tsv').write_text('event\tseed\twinmm_ms\nstart\texample\t1000\nfinish\texample\t7000\n')
        (self.take / 'CB-scene.tsv').write_text(f'{self.token}\texample\t173\t1\t0\n')
        (self.take / 'CB-tape-status.tsv').write_text(f'finished\t{self.token}\t360\t0\t5000\n')
        (self.take / 'CB-intro173.tsv').write_text('event\trun\tmap\twinmm_ms\tdistance\theight_gap\taction\n'
                                                   f'guard_exit\t{self.token}\texample\t1100\t6.3\t1.48\tclear\n')
        speech = 'event\ttoken\tseed\ttick\tchannel\twinmm_ms\telapsed_ms\n'
        for event, tick, ms in [('requested', 60, 2000), ('playing', 60, 2000), ('ended', 359, 6942)]:
            speech += f'{event}\t{self.token}\texample\t{tick}\t7\t{ms}\t{ms-2000}\n'
        (self.take / 'CB-gate-audio.tsv').write_text(speech)

    def test_only_matching_complete_archive_exports(self):
        self.assertEqual(active_token(self.game, self.seed), self.token)
        self.assertEqual(archived_finish(self.game, self.seed, self.token, 0)[:2], (self.take, 6000))
        self.assertIsNone(archived_finish(self.game, self.seed, 'b'*32, 0))
        (self.take / 'CB-gate-audio.tsv').unlink()
        self.assertIsNone(archived_finish(self.game, self.seed, self.token, 0))

    def test_experimental_command_forwards_the_requested_strategy(self):
        game = Path('work/run/game')
        command = launch_command(game, None, True, 'PC011100000110T')
        self.assertEqual(command[-2:], ['--early-106-seed','PC011100000110T'])
        configured = json.loads(route_file(command[-1]).read_text('utf8'))
        self.assertEqual(configured['seed'],'PC011100000110T')
        self.assertEqual(launch_command(game,None,True,None)[-1], '--early-106')
        self.assertNotIn('--early-106',launch_command(game,None,False,None))

    def test_clips_are_matched_to_seed_and_mode_for_reference_and_replay(self):
        path = self.take/'reference-candidate.json'
        data = json.loads(path.read_text())
        data.update(strategy='early_106',native_008_absent=True)
        path.write_text(json.dumps(data))
        kwargs = dict(early_106=True,without_008=True)
        self.assertEqual(archived_finish(self.game,self.seed,self.token,0,**kwargs)[:2],(self.take,6000))
        self.assertIsNone(archived_finish(self.game,'other-seed',self.token,0,**kwargs))
        self.assertIsNone(archived_finish(self.game,self.seed,self.token,0,early_106=True))
        path.rename(self.take/'result.json')
        self.assertEqual(archived_finish(self.game,self.seed,self.token,0,**kwargs)[:2],(self.take,6000))
        data.pop('native_008_absent')
        (self.take/'result.json').write_text(json.dumps(data))
        self.assertIsNone(archived_finish(self.game,self.seed,self.token,0))
        self.assertEqual(archived_finish(self.game,self.seed,self.token,0,early_106=True)[:2],(self.take,6000))

    def test_reference_storage_separates_standard_original_shortcut_and_candidates(self):
        root=Path('work')
        standard=reference_directory(root,'abc')
        early=reference_directory(root,'abc',True)
        a=reference_directory(root,'abc',True,'PC011100000110T')
        b=reference_directory(root,'abc',True,'QC011001000111H')
        self.assertEqual(standard,root/'references'/'abc')
        self.assertEqual(len({standard,early,a,b}),4)

    def test_failed_attempt_cannot_be_cropped(self):
        (self.take / 'failure.txt').write_text('death')
        self.assertIsNone(archived_finish(self.game, self.seed, self.token, 0))

    def test_pinned_recorder_rejects_changed_download(self):
        import io
        with patch('record_media.__file__', str(self.game / 'module.py')):
            with patch('record_media.urllib.request.urlopen', return_value=io.BytesIO(b'not the recorder')):
                with self.assertRaisesRegex(ValueError, 'pinned'):
                    wcap_for(self.game)
        self.assertFalse((self.game / 'wcap-x64.exe').exists())

    @unittest.skipUnless(sys.platform=='win32','Native rendering is Windows-only')
    def test_epilogue_frames_stay_on_their_audio_clock_after_the_logic_tape_stops(self):
        from render_replay import video_clock
        stamps = ['tick\twinmm_ms']
        stamps.extend(f'{min(frame,60)}\t{1000+round(frame*1000/60)}' for frame in range(240))
        (self.take/'CB-frame-clock.tsv').write_text('\n'.join(stamps)+'\n',encoding='ascii')
        expression = video_clock(self.take,self.take,1000,4000,240,capture_clock=True)
        self.assertIn('2000.000+(N-120)',expression)
        self.assertNotIn('4000.000+(N-120)',expression)



class InteractiveDialogueTests(unittest.TestCase):

    def test_scripted_broadcast_does_not_caption_the_static_gap(self):
        from captions import dialogue_intervals, translation
        asset = r'sfx\room\intro\pa\scripted\scripted6.ogg'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pack = root/'subtitles.ini'
            pack.write_text(
                '[SFX\\Room\\Intro\\PA\\scripted\\scripted6.ogg]\n'
                'Person=0\nLinesAmount=1\nTimer1=7.37\nTxt1=old text\n',
                encoding='utf-8',
            )
            receipts = root/'voice.tsv'
            receipts.write_text(
                f'token\t2000\t{asset}\ntoken\t3000\tsfx\\alarm\\alarm2_8.ogg\n',
                encoding='ascii',
            )
            cues = dialogue_intervals(receipts,'token',1000,12000,translation(pack))
        self.assertEqual([(a,b) for a,b,_ in cues],[(3200,6600),(8650,10350)])
        self.assertTrue(all(text.startswith('\u3010\u5e7f\u64ad\u3011') for _,_,text in cues))

    def test_079_stops_the_old_captions_when_the_chamber_switches_responses(self):
        from captions import dialogue_intervals
        speech = r'sfx\scp\079\speech.ogg'
        gate = r'sfx\scp\079\gateb.ogg'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'voice.tsv'
            path.write_text(f'token\t1000\t{speech}\ntoken\t3500\t{gate}\n',encoding='ascii')
            lines = {speech:[(0,3000,'speech'),(3000,5000,'interrupted')],gate:[(500,1500,'gate')]}
            self.assertEqual(dialogue_intervals(path,'token',1000,6000,lines),
                             [(0,2500,'speech'),(3000,4000,'gate')])

if __name__ == '__main__':
    unittest.main()
