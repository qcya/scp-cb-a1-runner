"""Observe the actual Gate A CI speech before the game's own A1 branch."""
import csv
from pathlib import Path
import shutil


def apply(src):
    src=Path(src)
    for name,pairs in {
        'Main.bb': [('Include "CBRaceClock.bb"','Include "CBRaceClock.bb"\nInclude "CBGateAudio.bb"')],
        'UpdateEvents.bb': [
            (r'e\SoundCHN = PlaySound_Strict(LoadTempSound("SFX\Ending\GateA\CI.ogg"))',
             'e\\SoundCHN = PlaySound_Strict(LoadTempSound("SFX\\Ending\\GateA\\CI.ogg"))\n                                        CBGateCIStart(e\\SoundCHN)'),
            (r'If ChannelPlaying(e\SoundCHN)=False And SelectedEnding="" Then',
             r'If CBGateCIEnded(e\SoundCHN,ChannelPlaying(e\SoundCHN)) And SelectedEnding="" Then')],
    }.items():
        p=src/name
        original=p.read_bytes()
        text=original.decode('latin1').replace('\r\n','\n')
        for old,new in pairs:
            if new in text:continue
            if text.count(old)!=1:raise ValueError('Unexpected CI speech source in '+name)
            text=text.replace(old,new)
        result=text.replace('\n','\r\n' if b'\r\n' in original else '\n').encode('latin1')
        if result!=original:p.write_bytes(result)
    shutil.copyfile(Path(__file__).with_name('CBGateAudio.bb'),src/'CBGateAudio.bb')


def verify_audio(path, seed, token):
    with Path(path).open(encoding='ascii',newline='') as f:
        reader=csv.DictReader(f,delimiter='\t')
        if reader.fieldnames!='event token seed tick channel winmm_ms elapsed_ms'.split():
            raise ValueError('Invalid Gate A speech record')
        rows=list(reader)
    if [r['event'] for r in rows]!=['requested','playing','ended']:
        raise ValueError('The game did not observe the entire Gate A speech')
    if len(token)!=32 or any(r['token']!=token or r['seed']!=seed for r in rows):
        raise ValueError('Gate A speech belongs to another run')
    channels=[int(r['channel']) for r in rows]
    ticks=[int(r['tick']) for r in rows]
    elapsed=[int(r['elapsed_ms']) for r in rows]
    native=[int(r['winmm_ms'])&0xffffffff for r in rows]
    if channels[0] in (0,-1) or len(set(channels))!=1:
        raise ValueError('The CI playback channel changed')
    if ticks[0]!=ticks[1] or ticks[2]<ticks[1] or elapsed!=sorted(elapsed) or elapsed[0]<0 or elapsed[-1]<4700:
        raise ValueError('CI speech ended prematurely or has invalid timing')
    if any(((n-native[0])&0xffffffff)!=e-elapsed[0] for n,e in zip(native,elapsed)):
        raise ValueError('Inconsistent native CI playback clock')
    return {'clip':'SFX/Ending/GateA/CI.ogg','observed_ms':elapsed[-1],'end_tick':ticks[-1]}
