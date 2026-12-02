from pathlib import Path
import re
import shutil
import tempfile
import unittest

from patch_one_life import apply


class OneLifeTests(unittest.TestCase):
    def test_block_precedes_every_stock_file_operation(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            funcs=('SaveGame','LoadGame','LoadGameQuick')
            (root/'Save.bb').write_text(''.join('Function '+f+'(file$)\n\t'+
                ('CBRaceArmed = False\n\t' if f!='SaveGame' else '')+
                ('WriteFile' if f=='SaveGame' else 'ReadFile')+'(file)\nEnd Function\n' for f in funcs))
            load='If DrawButton(x, y, w, h, "Load Game") Then\nEndIf\n'
            (root/'Main.bb').write_text('If KeyHit(KEY_SAVE) And (Not ConsoleOpen) Then\nEndIf\n'+
                load+load+'If DrawButton(x,y,w,h,"Save & Quit") Then\nEndIf\n')
            (root/'Menu.bb').write_text('If DrawButton(x,y,w,h,"Load", False) Then\n\tLoadEntities()\nEndIf\n')
            apply(root)
            before={p.name:p.read_bytes() for p in root.glob('*.bb')}
            apply(root)
            self.assertEqual(before,{p.name:p.read_bytes() for p in root.glob('*.bb')})
            for name in funcs:
                body=re.search(r'Function '+name+r'\(file\$\)(.*?)End Function',(root/'Save.bb').read_text(),re.S)[1]
                statements=[s.strip() for s in body.splitlines() if s.strip()]
                self.assertTrue(statements[0].startswith('CBOneLifeReject('))
                self.assertEqual(statements[1:3],['CBRaceArmed=False','Return'])
            self.assertNotIn('KeyHit(KEY_SAVE)',(root/'Main.bb').read_text())
            self.assertIn('CBOneLifeReject("load slot") : Return',(root/'Menu.bb').read_text())
