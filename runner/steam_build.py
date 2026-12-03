"""Build the instrumented Steam legacy source with the developers' pinned toolchain."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from patch_autostart import apply as patch_menu
from patch_pointer import apply as patch_pointer

HERE=Path(__file__).resolve().parent
TOOL_URL='https://github.com/Euclid-Labs-Studio/BlitzPRO/releases/download/legacy-v2.100/BlitzPRO.Legacy.v2.100.zip'
TOOL_SHA='a509b2380cfed97ba5d194c00816ccdb3b7026552db04614d8581c6992b27738'
STEAM_COMMIT='ccf7283343c9004a7833910769cc3eefe8190deb'


def rewrite(path, replacements):
    src=path.read_bytes().decode('latin1').replace('\r\n','\n')
    for old,new in replacements:
        if src.count(old)!=1: raise ValueError(f'Unexpected Steam source in {path.name}: {old[:66]}')
        src=src.replace(old,new)
    path.write_bytes(src.replace('\n','\r\n').encode('latin1'))


def instrument(src):
    patch_menu(src/'Menu.bb');patch_pointer(src/'Main.bb')
    # These stock readers request a read/write handle even for static content.
    # Explicitly open for reading, including when Steam installs read-only files.
    readonly = 'Local f = ReadFile(file)\n\tIf f=0 Then RuntimeError "Cannot read game data: "+file'
    rewrite(src/'Menu.bb', [('Local f = OpenFile(file)',readonly)])
    rewrite(src/'MapSystem.bb',[
        ('Local mat.Materials = Null\n\tLocal StrTemp$ = ""\n\t\n\tLocal f = OpenFile(file)',
         'Local mat.Materials = Null\n\tLocal StrTemp$ = ""\n\t\n\t'+readonly),
        ('Local rt.RoomTemplates = Null\n\tLocal StrTemp$ = ""\n\t\n\tLocal f = OpenFile(file)',
         'Local rt.RoomTemplates = Null\n\tLocal StrTemp$ = ""\n\t\n\t'+readonly),
    ])
    rewrite(src/'Main.bb', [('Local file% = OpenFile("Credits.txt")',
                             'Local file% = ReadFile("Credits.txt")\n\tIf file=0 Then RuntimeError "Cannot read Credits.txt"')])
    rewrite(src/'Menu.bb',[(
        'Function DrawTiledImageRect(img%, srcX%, srcY%, srcwidth#, srcheight#, x%, y%, width%, height%)\n\t\n\tLocal x2% = x\n\tWhile x2 < x+width\n\t\tLocal y2% = y\n\t\tWhile y2 < y+height\n\t\t\tIf x2 + srcwidth > x + width Then srcwidth = srcwidth - Max((x2 + srcwidth) - (x + width), 1)\n\t\t\tIf y2 + srcheight > y + height Then srcheight = srcheight - Max((y2 + srcheight) - (y + height), 1)\n\t\t\tDrawImageRect(img, x2, y2, srcX, srcY, srcwidth, srcheight)\n\t\t\ty2 = y2 + srcheight\n\t\tWend\n\t\tx2 = x2 + srcwidth\n\tWend\n\t\nEnd Function',
        'Function DrawTiledImageRect(img%, srcX%, srcY%, srcwidth#, srcheight#, x%, y%, width%, height%)\n\t\n\tLocal x2% = x, tileW% = Max(1,Int(srcwidth+0.5)), tileH% = Max(1,Int(srcheight+0.5))\n\tWhile x2 < x+width\n\t\tLocal drawW% = Min(tileW,x+width-x2)\n\t\tLocal y2% = y\n\t\tWhile y2 < y+height\n\t\t\tLocal drawH% = Min(tileH,y+height-y2)\n\t\t\tDrawImageRect(img,x2,y2,srcX,srcY,drawW,drawH)\n\t\t\ty2 = y2+drawH\n\t\tWend\n\t\tx2 = x2+drawW\n\tWend\n\t\nEnd Function')])
    rewrite(src/'Main.bb',[
        ('Global ShowFPS = True ;GetOptionInt("graphics", "show FPS")',
         'Global ShowFPS = GetOptionInt("graphics", "show FPS")'),
        ('Include "UpdateEvents.bb"','Include "UpdateEvents.bb"\nInclude "CBTelemetry.bb"\nInclude "CBRaceClock.bb"\nInclude "CBLocale.bb"'),
        ('\n\t\tRenderWorld2()\n','\n\t\tRenderWorld2()\n\t\tCBSnapshot()\n'),
        ('\n\t\tUpdateStreamSounds()\n','\n\t\tCBRaceFrame()\n\t\tUpdateStreamSounds()\n'),
        ('\n\tFlip Vsync Lor MainMenuOpen',
         '\n\tCBUpdateInventoryTimer()\n\tIf (Not CBLogOnly) Or MainMenuOpen Then\n'
         '\t\tCBDrawRaceTimer()\n\t\tCBRecordPixels()\n\t\tFlip Vsync Lor MainMenuOpen\n\tEndIf'),
        ('Global ShowFPS = GetOptionInt("graphics", "show FPS")',
         'Global ShowFPS = GetOptionInt("graphics", "show FPS")\n'
         'Global CBLogOnly%=FileType("CB-log-only.txt")=1\n'
         'Global CBWorldDraws%, CBGammaApplied#, CBMaskVignette%, CBMaskFrames%\n'
         'Global CBGammaUnderground%, CBGammaSurface%'),
        ('\t\tShowEntity(GasMaskOverlay)',
         '\t\tIf CBMaskVignette And (WearingGasMask>0) And (WearingHazmat=0) And (Wearing1499=0) Then\n'
         '\t\t\tHideEntity(GasMaskOverlay)\n\t\tElse\n\t\t\tShowEntity(GasMaskOverlay)\n\t\tEndIf'),
        ('\n\t\tUpdateBlur(BlurVolume)', '\n\t\tIf Not CBLogOnly Then UpdateBlur(BlurVolume)'),
        ('Max((1.0-SecondaryLightOn)*0.9, darkA)',
         'Max((1.0-SecondaryLightOn)*0.9/Max(ScreenGamma,1.0), darkA)'),
        ('\n\t\tIf (hasBattery) Then\n\t\t\tRenderWorld()\n\t\tEndIf\n\tElse\n\t\tRenderWorld()\n',
         '\n\t\tIf hasBattery Then CBDrawWorld()\n\tElse\n\t\tCBDrawWorld()\n'),
        ('\n\tUpdatePostProcess()\n','\n\tIf Not CBLogOnly Then UpdatePostProcess()\n'),
        ('\n\tCameraProjMode Camera,0\n\tRenderWorld()\n',
         '\n\tCameraProjMode Camera,0\n\tCBDrawWorld()\n'),
        ('Function Graphics3DExt%(width%,height%,depth%=32,mode%=2)',
         'Function Graphics3DExt%(width%,height%,depth%=32,mode%=2)\n'
         '\tIf FileType("CB-render-pipe.txt")=1 Then CallDLL("CBRender.dll","CBInstallRender")'),
        ('Function InitNewGame()', 'Function InitNewGame()\n\tCBRaceArm()'),
        ('Global DataDir$ = InitDataDir()', 'Global DataDir$ = CurrentDir()'),
        ('\t\t\tColor 0,0,0\n\t\t\tText((GraphicWidth / 2)+1, textY + 1, Msg, True, False)',
         '\t\t\tIf Not CBLocaleDraw(Msg,GraphicWidth/2,textY) Then\n'
         '\t\t\tColor 0,0,0\n\t\t\tText((GraphicWidth / 2)+1, textY + 1, Msg, True, False)'),
        ('Text((GraphicWidth / 2), textY, Msg, True, False)',
         'Text((GraphicWidth / 2), textY, Msg, True, False)\n\t\t\tEndIf'),
        ('Text(x + width / 2 + 1, y + height + spacing - 15 + 1, Inventory(n)\\name, True)',
         'If Not CBLocaleDraw("item:"+Inventory(n)\\itemtemplate\\tempname,x+width/2,y+height+spacing-15) Then\n'
         '\t\t\t\t\t\tText(x + width / 2 + 1, y + height + spacing - 15 + 1, Inventory(n)\\name, True)'),
        ('Text(x + width / 2, y + height + spacing - 15, Inventory(n)\\name, True)',
         'Text(x + width / 2, y + height + spacing - 15, Inventory(n)\\name, True)\n\t\t\t\t\t\tEndIf'),
        ('If ShowFPS Then SetFont ConsoleFont : Text 20, 20, "FPS: " + FPS : SetFont Font1', '''If ShowFPS Then
            SetFont ConsoleFont
            Local cbLabel$ = Str(FPS)+" FPS", cbMargin% = Max(8,Int(GraphicHeight*0.014))
            Text GraphicWidth-cbMargin-StringWidth(cbLabel),GraphicHeight-cbMargin-StringHeight(cbLabel),cbLabel
            SetFont Font1
        EndIf''')])
    rewrite(src/'Menu.bb', [
        ('\t\t\tText(GraphicWidth / 2, GraphicHeight / 2 + 80, strtemp, True, True)',
         '\t\t\tIf Not CBLocaleDraw("ui:loading-title",GraphicWidth/2,GraphicHeight/2+80) Then\n'
         '\t\t\t\tText(GraphicWidth / 2, GraphicHeight / 2 + 80, strtemp, True, True)\n\t\t\tEndIf'),
        ('\t\t\tRowText(strtemp, GraphicWidth / 2-200, GraphicHeight / 2 +120,400,300,True)',
         '\t\t\tIf Not CBLocaleReady Then RowText(strtemp, GraphicWidth / 2-200, GraphicHeight / 2 +120,400,300,True)'),
        ('\t\t\tColor 0,0,0\n\t\t\tSetFont Font2\n'
         '\t\t\tText(GraphicWidth / 2 + 1, GraphicHeight / 2 + 80 + 1, SelectedLoadingScreen\\title, True, True)',
         '\t\t\tIf Not CBLocaleDraw("ui:loading-title",GraphicWidth/2,GraphicHeight/2+80) Then\n'
         '\t\t\tColor 0,0,0\n\t\t\tSetFont Font2\n'
         '\t\t\tText(GraphicWidth / 2 + 1, GraphicHeight / 2 + 80 + 1, SelectedLoadingScreen\\title, True, True)'),
        ('\t\t\tRowText(SelectedLoadingScreen\\txt[LoadingScreenText], GraphicWidth / 2-200, GraphicHeight / 2 +120,400,300,True)',
         '\t\t\tRowText(SelectedLoadingScreen\\txt[LoadingScreenText], GraphicWidth / 2-200, GraphicHeight / 2 +120,400,300,True)\n\t\t\tEndIf'),
        ('\t\tColor 0,0,0\n\t\tText(GraphicWidth / 2 + 1, GraphicHeight / 2 - 100 + 1, "LOADING - " + percent + " %", True, True)\n'
         '\t\tColor 255,255,255\n\t\tText(GraphicWidth / 2, GraphicHeight / 2 - 100, "LOADING - " + percent + " %", True, True)',
         '\t\tIf CBLocaleDraw("ui:loading",GraphicWidth/2-28,GraphicHeight/2-110) Then\n'
         '\t\t\tColor 255,255,255\n\t\t\tText GraphicWidth/2+2,GraphicHeight/2-110,Str(percent)+"%"\n'
         '\t\tElse\n\t\t\tColor 255,255,255\n'
         '\t\t\tText(GraphicWidth / 2, GraphicHeight / 2 - 100, "LOADING - " + percent + " %", True, True)\n\t\tEndIf'),
        ('\t\t\tText(GraphicWidth / 2, GraphicHeight - 50, "PRESS ANY KEY TO CONTINUE", True, True)',
         '\t\t\tIf Not CBLocaleDraw("ui:continue",GraphicWidth/2,GraphicHeight-60) Then\n'
         '\t\t\t\tText(GraphicWidth / 2, GraphicHeight - 50, "PRESS ANY KEY TO CONTINUE", True, True)\n\t\t\tEndIf'),
        ('\t\tText GraphicWidth-100,GraphicHeight-90,"LOADING: "+QuickLoadPercent+"%",1',
         '\t\tIf CBLocaleDraw("ui:loading",GraphicWidth-116,GraphicHeight-91) Then\n'
         '\t\t\tText GraphicWidth-97,GraphicHeight-90,Str(QuickLoadPercent)+"%"\n'
         '\t\tElse\n\t\t\tText GraphicWidth-100,GraphicHeight-90,"LOADING: "+QuickLoadPercent+"%",1\n\t\tEndIf'),
    ])
    rewrite(src/'Effects.bb',[
        ('GammaEffect = LoadEffect_Strict("GFX\\shaders\\Gamma.fx")',
         'CBMaskVignette=(FileType("GFX\\shaders\\CBGamma.fx")=1)\n'
         '\tIf CBMaskVignette Then\n\t\tGammaEffect=LoadEffect_Strict("GFX\\shaders\\CBGamma.fx")\n'
         '\tElse\n\t\tGammaEffect=LoadEffect_Strict("GFX\\shaders\\Gamma.fx")\n\tEndIf'),
        ('Function ProcessGammaEffect(gamma#)',
         'Function ProcessGammaEffect(gamma#)\n'
         '\tIf FilmLaunchDifficulty=KETER And PlayerRoom<>Null Then\n'
         '\t\tIf PlayerRoom\\RoomTemplate\\Name="gatea" Then\n'
         '\t\t\tgamma=1.5 : CBGammaSurface=CBGammaSurface+1\n'
         '\t\tElseIf gamma=2.0 Then\n\t\t\tCBGammaUnderground=CBGammaUnderground+1\n'
         '\t\tEndIf\n\tEndIf\n\tCBGammaApplied=gamma\n'
         '\tIf CBMaskVignette Then\n\t\tLocal amount#=0.0\n'
         '\t\tIf (WearingGasMask>0) And (WearingHazmat=0) And (Wearing1499=0) Then amount=0.26 : CBMaskFrames=CBMaskFrames+1\n'
         '\t\tEffectFloat(GammaEffect,"MaskVignette",amount)\n\tEndIf'),
    ])
    rewrite(src/'UpdateEvents.bb',[('SelectedEnding = "A1"','SelectedEnding = "A1"\n                                        CBRaceA1()')])
    rewrite(src/'Save.bb',[(f'Function {func}(file$)',f'Function {func}(file$)\n    CBRaceArmed=False') for func in ('LoadGame','LoadGameQuick')])
    for name in ('CBTelemetry.bb','CBRaceClock.bb','CBLocale.bb'):
        shutil.copyfile(HERE/name,src/name)
    from patch_one_life import apply as enforce_one_life
    from input_tape import apply as record_replay
    from dialogue_integrity import apply as guard_dialogue
    from fixed_take import patch as add_rehearsal
    enforce_one_life(src)
    add_rehearsal(src)
    guard_dialogue(src)
    record_replay(src)
    from patch_background import apply as patch_background
    patch_background(src,HERE)
    rewrite(src/'Main.bb', [
        ('PlaySound_Strict LoadTempSound("SFX\\Ending\\GateA\\Ending"+SelectedEnding+".ogg")',
         'CBEndingVoice=PlaySound_Strict(LoadTempSound("SFX\\Ending\\GateA\\Ending"+SelectedEnding+".ogg"))'),
        ('Text(x + width / 2 + 40*MenuScale, y + 20*MenuScale, "THE END", True)',
         'If Not CBLocaleDraw("ending:title",x+width/2+40*MenuScale,y+20*MenuScale) Then '
         'Text(x + width / 2 + 40*MenuScale, y + 20*MenuScale, "THE END", True)'),
        ('Text x, y, "Ending: " + Upper(SelectedEnding)',
         'CBEndingLine("result","Ending: ",Upper(SelectedEnding),x,y)'),
        ('Text x, y+20*MenuScale, "Time played: " +FormatDuration(PlayTime, SpeedRunMode)',
         'If SelectedEnding="A1" And CBTimerFinal>=0 Then\n'
         '\t\t\t\t\t\tIf CBEndingStatMs=0 Then CBEndingStatMs=MilliSecs()\n'
         '\t\t\t\t\t\tCBEndingLine("time","Time played: ",CBTimerLabel(CBTimerFinal),x,y+20*MenuScale)\n'
         '\t\t\t\t\tElse\n'
         '\t\t\t\t\t\tCBEndingLine("time","Time played: ",FormatDuration(PlayTime,SpeedRunMode),x,y+20*MenuScale)\n'
         '\t\t\t\t\tEndIf'),
        ('Text x, y+40*MenuScale, GetSeedString()',
         'CBEndingLine("seed","Map seed: ",RandomSeed,x,y+40*MenuScale)'),
        ('Text x, y+60*MenuScale, "SCPs encountered: " +scpsEncountered',
         'CBEndingLine("encountered","SCPs encountered: ",Str(scpsEncountered),x,y+60*MenuScale)'),
        ('Text x, y+80*MenuScale, "Achievements unlocked: " + achievementsUnlocked+"/"+(MAXACHIEVEMENTS)',
         'CBEndingLine("unlocked","Achievements unlocked: ",Str(achievementsUnlocked)+"/"+Str(MAXACHIEVEMENTS),x,y+80*MenuScale)'),
        ('Text x, y+100*MenuScale, "Rooms found: " + roomsfound+"/"+roomamount',
         'CBEndingLine("rooms","Rooms found: ",Str(roomsfound)+"/"+Str(roomamount),x,y+100*MenuScale)'),
        ('Text x, y+120*MenuScale, "Documents discovered: " +docsfound+"/"+docamount',
         'CBEndingLine("documents","Documents discovered: ",Str(docsfound)+"/"+Str(docamount),x,y+120*MenuScale)'),
        ('Text x, y+140*MenuScale, "Items refined in SCP-914: " +RefinedItems',
         'CBEndingLine("refined","Items refined in SCP-914: ",Str(RefinedItems),x,y+140*MenuScale)'),
        ('If DrawButton(x-145*MenuScale,y-200*MenuScale,390*MenuScale,60*MenuScale,"ACHIEVEMENTS", True) Then',
         'Local cbAchievements$="ACHIEVEMENTS" : If CBLocaleReady Then cbAchievements=""\n'
         '\t\t\t\t\tIf DrawButton(x-145*MenuScale,y-200*MenuScale,390*MenuScale,60*MenuScale,cbAchievements, True) Then'),
        ('AchievementsMenu = 1\n\t\t\t\t\tEndIf\n\t\t\t\t\t\n;',
         'AchievementsMenu = 1\n\t\t\t\t\tEndIf\n'
         '\t\t\t\t\tIf CBLocaleReady Then CBLocaleDraw("ending:achievements",x+50*MenuScale,y-177*MenuScale)\n\t\t\t\t\t\n;'),
        ('If DrawButton(x-145*MenuScale,y-100*MenuScale,390*MenuScale,60*MenuScale,"MAIN MENU", True)\n',
         'Local cbMenu$="MAIN MENU" : If CBLocaleReady Then cbMenu=""\n'
         '\t\t\t\t\tLocal cbReturn%=DrawButton(x-145*MenuScale,y-100*MenuScale,390*MenuScale,60*MenuScale,cbMenu, True)\n'
         '\t\t\t\t\tIf CBLocaleReady Then CBLocaleDraw("ending:menu",x+50*MenuScale,y-77*MenuScale)\n'
         '\t\t\t\t\tIf cbReturn\n'),
    ])
    rewrite(src/'Main.bb',[('Include "CBBackground.bb"','Include "CBBackground.bb"\nInclude "CBVoice.bb"')])
    loads=src/'StrictLoads.bb'
    body=loads.read_bytes()
    for anchor, voice in (
        (b'Return snd\\channels[i]', b'CBVoiceStart(snd\\name,snd\\channels[i])'),
        (b'Return Handle(st)', b'CBVoiceStart(file$,st\\chn)'),
    ):
        if body.count(anchor)!=(2 if anchor.startswith(b'Return snd') else 1):
            raise ValueError('Unexpected audio playback source')
        body=body.replace(anchor,voice+b'\r\n\t\t\t'+anchor)
    loads.write_bytes(body)
    shutil.copy2(HERE/'CBVoice.bb',src/'CBVoice.bb')


def build(source,toolzip,out,ci_command=None):
    out=Path(out).resolve();out.parent.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(Path(toolzip).read_bytes()).hexdigest()!=TOOL_SHA: raise ValueError('BlitzPRO 工具链校验失败')
    with tempfile.TemporaryDirectory(prefix='SCP-A1-build-') as temporary:
        tmp=Path(temporary);src=tmp/'src';src.mkdir();dist=tmp/'compiler'
        for file in Path(source).glob('*.bb'): shutil.copy2(file,src/file.name)
        with zipfile.ZipFile(toolzip) as z:
            for member in z.infolist():
                if not member.is_dir() and member.filename.split('/')[0] in ('bin','cfg','userlibs'):
                    z.extract(member,dist)
        exe=dist/'bin'/'blitzcc.exe'
        if not exe.exists():raise ValueError('Unknown BlitzPRO package layout')
        for item in (Path(source)/'Userlibs').glob('*.decls'): shutil.copyfile(item,dist/'userlibs'/item.name)
        instrument(src)
        target=src/'SCP-A1.exe';entry=src/'Main.bb'
        if ci_command: ci_command(exe,entry,target,dist)
        else:
            env=dict(os.environ,blitzpath=str(dist))
            subprocess.run([str(exe),'-o',str(target),str(entry)],cwd=src,env=env,check=True)
        data=target.read_bytes()
        if not data.startswith(b'MZ') or not all(name in data for name in (b'CB-race.tsv',b'CB-telemetry.tsv',b'CB-newrun-status.tsv',b'CB-hand.tsv')):
            raise RuntimeError('编译产物缺少实机观测或结局记录')
        with tempfile.NamedTemporaryFile(dir=out.parent,delete=False) as f:
            f.write(data);file=Path(f.name)
        try: file.replace(out)
        finally: file.unlink(missing_ok=True)
