"""Add a passive TSV reporter to a working copy of original v1.3.11 sources."""
import argparse
from pathlib import Path

INCLUDE = 'Include "CBTelemetry.bb"'
CALL = 'CBSnapshot() ; CB observer'


def patch(game):
    main = game / 'Main.bb'
    raw = main.read_bytes()
    newline = '\r\n' if b'\r\n' in raw else '\n'
    source = raw.decode('latin-1').replace('\r\n', '\n')
    if 'Global VersionNumber$ = "1.3.11"' not in source:
        raise ValueError('Expected the original 1.3.11 Main.bb')
    for old, new, addition in [
        ('Include "UpdateEvents.bb"', 'Include "UpdateEvents.bb"\n' + INCLUDE, INCLUDE),
        ('\n\t\tRenderWorld2()\n', '\n\t\tRenderWorld2()\n\t\t' + CALL + '\n', CALL),
    ]:
        if addition not in source:
            if source.count(old) != 1:
                raise ValueError('Unexpected source layout at ' + old.strip())
            source = source.replace(old, new)
    body = Path(__file__).with_name('CBTelemetry.bb').read_bytes()
    (game / 'CBTelemetry.bb').write_bytes(body.replace(b'\r\n', b'\n').replace(b'\n', newline.encode()))
    if main.read_bytes() != source.replace('\n', newline).encode('latin-1'):
        temp = main.with_suffix('.cbtmp')
        temp.write_bytes(source.replace('\n', newline).encode('latin-1'))
        temp.replace(main)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    patch(parser.parse_args().game)
