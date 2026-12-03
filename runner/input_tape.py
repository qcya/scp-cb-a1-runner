"""Wrap original environment queries with ordered, typed capture/replay calls."""
import re
import shutil
from pathlib import Path

# Calls are evaluated normally on the reference take. During replay the engine
# consumes the results observed at that specific call site, in the same order.
INT={'rand','keydown','keyhit','getkey','mousedown','mousehit','mousex','mousey','mousez','mousexspeed','mouseyspeed','mousezspeed','getmouse','channelplaying','streamplaying','isstreamplaying_strict'}
FLOAT={'rnd'}
WORDS=re.compile(r'\b([a-zA-Z_][a-zA-Z_0-9]*)\s*\(')


def mask_line(s):
    mask=list(s);quoted=False
    for i,c in enumerate(s):
        if c=='"':quoted=not quoted;mask[i]=' '
        elif quoted:mask[i]=' '
        elif c==';':mask[i:]=[' ']*(len(s)-i);break
    return ''.join(mask)


def wrap_line(text,number,*,use_native_rng=False):
    mask=mask_line(text);insert={};replaced={}
    if mask.lstrip().lower().startswith('function '):return text,number
    for m in WORDS.finditer(mask):
        func=m.group(1).lower()
        if func not in INT|FLOAT:continue
        depth=1;p=m.end()
        while p<len(mask) and depth:
            depth+=(mask[p]=='(')-(mask[p]==')');p+=1
        if depth:raise ValueError(f'Unsupported multi-line input call: {text.strip()}')
        kind='CBTapeInt' if func in INT else 'CBTapeFloat';number+=1
        if func in ('rand','rnd') and not use_native_rng:
            name='CBGameRand' if func=='rand' else 'CBGameRnd'
            replaced[m.start()]=(m.end(),f'{name}({number},')
            continue
        insert.setdefault(m.start(),[]).append(f'{kind}({number},')
        insert.setdefault(p,[]).insert(0,')')
    if not insert and not replaced:return text,number
    result=[];i=0
    while i<len(text):
        result.extend(insert.get(i,()))
        if i in replaced:
            i,part=replaced[i];result.append(part)
        else:
            result.append(text[i]);i+=1
    result.extend(insert.get(len(text),()))
    return ''.join(result),number


def apply(directory):
    from steam_build import rewrite
    root=Path(directory);n=100
    for p in sorted(root.glob('*.bb')):
        if p.name.startswith('CB'):continue
        body=p.read_bytes().decode('latin1').replace('\r\n','\n');lines=[]
        recipe = False
        for line in body.split('\n'):
            statement = line.strip().lower()
            if statement.startswith('function '):
                recipe = p.name == 'Main.bb' and statement.startswith('function use914(')
            elif statement == 'end function':
                recipe = False
            if p.name in ('NPCs.bb','UpdateEvents.bb','MapSystem.bb','Items.bb','Main.bb','Particles.bb','StrictLoads.bb') and 'MilliSecs()' in line:
                # Frame pacing, wall-clock FPS and process bookkeeping stay native.
                if not any(x in line for x in ('CurTime =','LoopDelay','CheckFPS','PrevTime =','DiscordCooldown','DebugLog','temper =')):
                    line=line.replace('MilliSecs()','CBTakeNow()')
            if p.name=='NPCs.bb' and 'Left(CurrentDate(), 7)' in line:
                line=line.replace('CurrentDate()','"01 Jan 2000"')
            line,n=wrap_line(line,n,use_native_rng=recipe)
            if p.name=='UpdateEvents.bb' and statement=='local picked% = rand(25)':
                line=line.replace('CBGameRand(', 'CBPocketRand(', 1)
            lines.append(line)
        p.write_bytes('\r\n'.join(lines).encode('latin1'))
    if n>8192:raise ValueError('The native deterministic call-site table is too small')
    rewrite(root/'Main.bb',[
        ('Include "CBFixedTake.bb"','Include "CBFixedTake.bb"\nInclude "CBInputTape.bb"'),
        ('\n\tCurTime = MilliSecs()\n','\n\tCBIOStep()\n\tCurTime = MilliSecs()\n')])
    # Arm just after the normal game has initialized, before its first input poll.
    # The new-game screen has consumed the unique token but hasn't yielded control.
    rewrite(root/'Menu.bb',[('FilmLaunchPending = False','CBIOBegin()\n                        FilmLaunchPending = False')])
    rewrite(root/'UpdateEvents.bb',[('CBRaceA1()', 'CBIOFinish()\n                                        CBRaceA1()')])
    shutil.copy2(Path(__file__).with_name('CBInputTape.bb'),root/'CBInputTape.bb')
