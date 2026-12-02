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
        ('Include "UpdateEvents.bb"','Include "UpdateEvents.bb"\nInclude "CBTelemetry.bb"\nInclude "CBRaceClock.bb"\nInclude "CBLocale.bb"'),
        ('\n\t\tRenderWorld2()\n','\n\t\tRenderWorld2()\n\t\tCBSnapshot()\n'),
        ('\n\t\tUpdateStreamSounds()\n','\n\t\tCBRaceFrame()\n\t\tUpdateStreamSounds()\n'),
        ('\n\tFlip Vsync Lor MainMenuOpen','\n\tCBRecordPixels()\n\tFlip Vsync Lor MainMenuOpen'),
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
