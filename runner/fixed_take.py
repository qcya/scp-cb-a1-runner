"""Instrument reproducible 173 random decisions and compare two observed takes."""
import csv
from itertools import zip_longest
from pathlib import Path
import shutil


def patch(game):
    from steam_build import rewrite
    src=Path(game)
    rewrite(src/'Main.bb',[
        ('Const OptionDefaultFile$ = "defaults.ini"','Const OptionDefaultFile$ = "defaults.ini"\nGlobal CBTakeSeed%=GetOptionInt("filming","scene seed")'),
        ('Include "CBRaceClock.bb"','Include "CBRaceClock.bb"\nInclude "CBFixedTake.bb"'),
        ('SeedRnd MilliSecs()','SeedRnd CBTakeTimeSeed(1)'),
        ('\n\tFPSfactor2 = FPSfactor\n','\n\tIf CBTakeActive And (Not MainMenuOpen) Then FPSfactor = 70.0/60.0\n\tFPSfactor2 = FPSfactor\n'),
        ('Local WaitingTime% = (1000.0 / Framelimit) - (MilliSecs() - LoopDelay)\n\t\tDelay WaitingTime%',
         'CBPaceFrame(Framelimit)'),
        ('\n\t\tCBRaceFrame()\n','\n\t\tCBRaceFrame()\n\t\tIf CBTakeActive And FPSfactor>0 And Playable Then CBTakeTick=CBTakeTick+1\n'),
        ('\n\t\tCBSnapshot()\n','\n\t\tCBSnapshot()\n\t\tIf CBTakeActive And FPSfactor>0 And Playable Then CBTakeSample()\n'),
        ('Function InitNewGame()\n\tCBRaceArm()', 'Function InitNewGame()\n\tCBRaceArm()\n\tCBTakeBegin()')])
    rewrite(src/'CBTelemetry.bb',[
        ('WriteLine f,"closest"+t+Str(ci)+t+Str(cd)+t+Str(ClosestButton)',
         'WriteLine f,"last_hit_age_ms"+t+Str(CBTakeNow()-LastMouseHit1)\n\tWriteLine f,"closest"+t+Str(ci)+t+Str(cd)+t+Str(ClosestButton)')])
    rewrite(src/'DevilParticleSystem.bb',[('SeedRnd MilliSecs()','SeedRnd CBTakeTimeSeed(2)')])
    p=src/'MapSystem.bb';s=p.read_bytes().decode('latin1').replace('\r\n','\n');old='SeedRnd MilliSecs()'
    if s.count(old)!=2:raise ValueError('Unexpected Steam map seeding')
    a,b,c=s.split(old);p.write_bytes((a+'SeedRnd CBTakeTimeSeed(3)'+b+'SeedRnd CBTakeTimeSeed(4)'+c).replace('\n','\r\n').encode('latin1'))
    p=src/'NPCs.bb';s=p.read_bytes().decode('latin1').replace('\r\n','\n')
    key='\n\t\t\tCase NPCtype173\n';start=s.index(key,s.index('Function UpdateNPCs'));end=s.index('\n\t\t\tCase NPCtype',start+len(key));body=s[start:end]
    # This switch arm has no return or jump out of UpdateNPCs. Its sole active Exit
    # breaks the inner waypoint loop, so the outer random stream is always restored.
    replacement=key+'\t\t\t\tCBTakeNPCStart()\n'+body[len(key):].replace('MilliSecs()', 'CBTakeNow()')+'\n\t\t\t\tCBTakeNPCEnd()\n'
    p.write_bytes((s[:start]+replacement+s[end:]).replace('\n','\r\n').encode('latin1'))
    contact=r'If EntityDistance(Curr173\Collider,Collider)<2.5 And Abs(EntityY(Collider)-EntityY(Curr173\Collider))<1.0 Then'
    rewrite(src/'UpdateEvents.bb',[(contact,'CBIntro173Receipt()\n                                            '+contact),('CBRaceA1()','CBRaceA1()\n                                        CBTakeEnd()')])
    shutil.copy2(Path(__file__).with_name('CBFixedTake.bb'),src/'CBFixedTake.bb')


def compare(left,right,first_ticks=None):
    if first_ticks is not None and first_ticks < 1:
        raise ValueError('对比的起始逻辑帧数必须大于零')
    keys=('tick','take','seed','map','room','px','py','pz','yaw','pitch','blink','x173','y173','z173','idle173','world')
    with Path(left).open(encoding='ascii',newline='') as f,Path(right).open(encoding='ascii',newline='') as g:
        l=csv.DictReader(f,delimiter='\t');r=csv.DictReader(g,delimiter='\t')
        if tuple(l.fieldnames or ())!=keys or tuple(r.fieldnames or ())!=keys:raise ValueError('173 实录表头不匹配')
        previous=None;total=0;tokens=None
        for a,b in zip_longest(l,r):
            if a is None or b is None: return {'equal':False,'matched_ticks':total,'reason':'one recording ends earlier'}
            if not a['tick'] or int(a['tick'])!=(1 if previous is None else previous+1):raise ValueError('173 实录有缺帧或顺序错误')
            pair=(a.get('take'),b.get('take'))
            if pair[0]==pair[1] or not all(v and len(v)==32 for v in pair):raise ValueError('需要两个独立的新局标识')
            if tokens and tokens!=pair:raise ValueError('中途更换了新局标识')
            tokens=pair
            if any(not row['seed'] or int(row['seed'])<1 for row in (a,b)):raise ValueError('实录缺少拍摄用种子')
            for k in keys:
                if k=='take': continue
                if not a.get(k) or not b.get(k):raise ValueError('173 实录不完整')
                if a[k]!=b[k]:return {'equal':False,'matched_ticks':total,'first_difference':k,'tick':a['tick'],'left':a[k],'right':b[k]}
            previous=int(a['tick']);total+=1
            if first_ticks is not None and total == first_ticks:
                return {'equal':True,'matched_ticks':total,'scope':'first playable ticks only'}
        if not total: raise ValueError('没有实际 173 观测帧')
        if first_ticks is not None:
            return {'equal':False,'matched_ticks':total,'reason':'both recordings end before the requested tick count'}
        return {'equal':True,'matched_ticks':total,'scope':'observed interval only'}
