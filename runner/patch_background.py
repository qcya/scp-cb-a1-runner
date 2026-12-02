"""Route existing game input queries through the optional local controls."""
import re
import shutil

from input_tape import mask_line


INPUT = re.compile(r'\b(KeyDown|KeyHit|MouseDown|MouseHit|MouseX|MouseY|MouseXSpeed|'
                   r'MouseYSpeed|MouseZ|MouseZSpeed|GetMouse|GetKey|MoveMouse|ShowPointer|'
                   r'HidePointer)\b', re.IGNORECASE)


def redirect(line):
    for call in reversed(list(INPUT.finditer(mask_line(line)))):
        pos = call.start()
        line = line[:pos] + 'CBInput' + line[pos:]
    return line


def apply(root, source):
    from steam_build import rewrite

    for path in root.glob('*.bb'):
        if path.name.startswith('CB'):
            continue
        lines = path.read_bytes().decode('latin1').splitlines(keepends=True)
        path.write_bytes(''.join(map(redirect, lines)).encode('latin1'))
    rewrite(root/'Menu.bb', [
        ('If FilmLaunchPending Or FileType("CB-newrun.txt") = 1 Then Exit',
         'If FilmLaunchPending Or FileType("CB-newrun.txt") = 1 Then Exit\n'
         '\t\tCBBackgroundLoadingPoll()'),
        ('\tCls\nEnd Function\n\nFunction RandomDefaultWidthChar$',
         '\tCBBackgroundLoadingDone()\n\tCls\nEnd Function\n\nFunction RandomDefaultWidthChar$'),
    ])
    rewrite(root/'Main.bb', [
        ('Include "CBInputTape.bb"', 'Include "CBInputTape.bb"\nInclude "CBBackground.bb"'),
        ('If api_GetFocus() = 0 Lor steamOverlayActive Then',
         'If ((Not CBBackground) And api_GetFocus() = 0) Lor steamOverlayActive Then'),
        ('\n\t\tDrawGUI()\n', '\n\t\tDrawGUI()\n\t\tCBBackgroundDrawPointer()\n'),
    ])
    shutil.copy2(source/'CBBackground.bb', root/'CBBackground.bb')
