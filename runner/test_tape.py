import tempfile
import unittest
from pathlib import Path
from input_tape import wrap_line
from fixed_take import compare

class NativeInputPatching(unittest.TestCase):
    def test_nested_rng_and_input_keep_their_bounds(self):
        result,n=wrap_line('If KeyDown(Rand(5)) Then x=Rnd(0.5, 1.0)',240)
        self.assertEqual(result,'If CBTapeInt(241,KeyDown(CBGameRand(242,5))) Then x=CBGameRnd(243,0.5, 1.0)')
        self.assertEqual(n,243)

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
            confirmed_settings(root,'seed',token)
            config.write_text(f'{token}\tseed\t173\t0\t0\n')
            with self.assertRaises(ValueError): confirmed_settings(root,'seed',token)
            header='event run map winmm_ms distance height_gap action'.replace(' ','\t')+'\n'
            path=root/'CB-intro173.tsv'
            path.write_text(header+f'guard_exit\t{token}\tseed\t10\t3.0\t0.9\tclear\n')
            self.assertEqual(confirmed_opening(root,'seed',token)['distance'],3.0)
            with self.assertRaises(ValueError): confirmed_opening(root,'seed','b'*32)
            path.write_text(header+f'guard_exit\t{token}\tseed\t10\t1.0\t0.9\tclear\n')
            with self.assertRaises(ValueError): confirmed_opening(root,'seed',token)
