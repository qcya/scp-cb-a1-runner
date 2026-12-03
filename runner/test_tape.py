import tempfile
import unittest
from pathlib import Path
from input_tape import wrap_line
from fixed_take import compare

class NativeInputPatching(unittest.TestCase):
    def test_prefix_comparison_requires_the_whole_requested_interval_from_start(self):
        header='tick take seed map room px py pz yaw pitch blink x173 y173 z173 idle173 world'.replace(' ','\t')+'\n'
        def trace(token, values, start=1):
            return header+''.join(f'{i}\t{token}\t173\tseed\tstart\t1\t2\t3\t0\t0\t100\t1\t2\t3\t0\t{world}\n'
                                  for i,world in enumerate(values, start))
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a.tsv', Path(tmp)/'b.tsv'
            a.write_text(trace('a'*32,[9,8,7])); b.write_text(trace('b'*32,[9,8,0]))
            self.assertTrue(compare(a,b,first_ticks=2)['equal'])
            self.assertEqual(compare(a,b)['first_difference'],'world')
            b.write_text(trace('b'*32,[9,8,7]))
            self.assertFalse(compare(a,b,first_ticks=4)['equal'])
            a.write_text(trace('a'*32,[9,8],start=4))
            with self.assertRaises(ValueError): compare(a,b,first_ticks=2)

    def test_nested_rng_and_input_keep_their_bounds(self):
        result,n=wrap_line('If KeyDown(Rand(5)) Then x=Rnd(0.5, 1.0)',240)
        self.assertEqual(result,'If CBTapeInt(241,KeyDown(CBGameRand(242,5))) Then x=CBGameRnd(243,0.5, 1.0)')
        self.assertEqual(n,243)

    def test_native_914_randomness_is_recorded_without_resampling(self):
        result,n=wrap_line('If Rand(0, 150)=0 Then x=Rnd(0.5, 1.0)',240,use_native_rng=True)
        self.assertEqual(result,'If CBTapeInt(241,Rand(0, 150))=0 Then x=CBTapeFloat(242,Rnd(0.5, 1.0))')
        self.assertEqual(n,242)

    def test_text_and_comments_are_preserved(self):
        src='Msg="Rand(8)" ; If KeyDown(5) Then Rnd(9)'
        self.assertEqual(wrap_line(src,5),(src,5))

    def test_actual_audio_query_is_inside_wrapper(self):
        s,n=wrap_line('If CBGateCIEnded(ch, ChannelPlaying(ch)) Then',110)
        self.assertEqual(s,'If CBGateCIEnded(ch, CBTapeInt(111,ChannelPlaying(ch))) Then')

    def test_native_settings_and_guard_exit_belong_to_this_attempt(self):
        from runner_core import confirmed_settings, confirmed_opening
        token='a'*32
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            config=root/'CB-scene.tsv'
            config.write_text(f'{token}\tseed\t173\t1\t0\n')
            confirmed_settings(root,'seed',token,perfect_rng=True)
            config.write_text(f'{token}\tseed\t173\t0\t0\n')
            confirmed_settings(root,'seed',token,perfect_rng=False)
            with self.assertRaises(ValueError): confirmed_settings(root,'seed',token,perfect_rng=True)
            header='event run map winmm_ms distance height_gap action'.replace(' ','\t')+'\n'
            path=root/'CB-intro173.tsv'
            path.write_text(header+f'guard_exit\t{token}\tseed\t10\t3.0\t0.9\tclear\n')
            self.assertEqual(confirmed_opening(root,'seed',token)['distance'],3.0)
            with self.assertRaises(ValueError): confirmed_opening(root,'seed','b'*32)
            path.write_text(header+f'guard_exit\t{token}\tseed\t10\t1.0\t0.9\tclear\n')
            with self.assertRaises(ValueError): confirmed_opening(root,'seed',token)
