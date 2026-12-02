"""Run a staged copy of the Steam legacy data. The Steam install stays read-only."""
import configparser
import datetime
import os
from pathlib import Path
import shutil
import tempfile
from runner_core import try_run, run_replay, startup_timeout
from steam_game import find_game


def prepare_steam(source, work, binary, width=1280, height=720):
    work.mkdir(parents=True,exist_ok=True)
    source=source.resolve(); target=work/'game'
    if target.resolve().is_relative_to(source): raise ValueError('请把工作目录放在 Steam 安装路径外面')
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=work,prefix='new-') as temp:
            dest=Path(temp)/'game';dest.mkdir()
            for name in ('Data','GFX','SFX','Loadingscreens'):
                shutil.copytree(source/name, dest/name)
            for item in source.iterdir():
                if item.is_file() and (item.suffix.lower()=='.dll' or item.name.lower() in ('credits.txt','logo.ico','defaults.ini')):
                    shutil.copy2(item,dest/item.name)
            (dest/'Saves').mkdir(exist_ok=True);(dest/'Maps').mkdir(exist_ok=True)
            find_game(dest);dest.rename(target)
    find_game(target)
    dest_bin=target/'SCP-A1.exe'
    if not dest_bin.is_file() or dest_bin.read_bytes()!=binary.read_bytes():
        stage=dest_bin.with_suffix('.new');shutil.copy2(binary,stage);os.replace(stage,dest_bin)
    ini=configparser.ConfigParser(interpolation=None);ini.read(target/'defaults.ini',encoding='latin1')
    settings={'filming':{'scene seed':173},'graphics':{'width':width,'height':height,'fullscreen':0,'borderless windowed':0,'show FPS':1,'framelimit':60,'vsync':0,'HUD enabled':1},
              'general':{'intro enabled':0,'achievement popup enabled':0,'numeric seeds':0,'speed run mode':0,'perfect rng':1,'beatable check':0,'play startup video':0,'enable steam':0},
              'controls':{'mouse sensitivity':0.0,'invert mouse y':0,'mouse smoothing':1.0},
              'launcher':{'launcher enabled':0},'console':{'enabled':0,'auto opening':0}}
    for section,options in settings.items():
        if not ini.has_section(section):ini.add_section(section)
        for key,value in options.items():ini.set(section,key,str(value))
    with (target/'options.ini').open('w',encoding='latin1') as handle:ini.write(handle)
    return target


def early_seed_route(seed):
    assets = Path(__file__).parent/'seeds'
    available = {p.stem.removeprefix('early-106-'):p for p in assets.glob('early-106-*.json')}
    if seed not in available:
        raise ValueError('未收录的缺 008 实验种子。候选为 '+', '.join(sorted(available)))
    return available[seed]


def route_file(early_seed=None):
    return early_seed_route(early_seed) if early_seed else Path(__file__).parent/'seeds'/'sprint-route.json'


def reference_directory(work, code_hash, early_106=False, early_seed=None, *, background=False,size=(1280,720)):
    suffix = '-early-106-'+early_seed if early_seed else ('-early-106' if early_106 else '')
    if background:
        suffix += '-background'
    if size!=(1280,720):
        suffix += f'-{size[0]}x{size[1]}'
    return work/'references'/(code_hash+suffix)


def run_steam(game,work,binary,slow,early_106=False,early_seed=None,*,background=False,size=(1280,720)):
    import hashlib,json,msvcrt
    work.mkdir(parents=True,exist_ok=True)
    route=route_file(early_seed)
    early_106=early_106 or bool(early_seed)
    seed=json.loads(route.read_text(encoding='utf8'))['seed']
    code_hash=hashlib.sha256(binary.read_bytes()).hexdigest()
    reference=reference_directory(work,code_hash,early_106,early_seed,background=background,size=size)
    def new_attempt():
        tag=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        return work/'attempts'/tag
    with (work/'run.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        target=prepare_steam(game,work,binary,*size)
        marker=target/'CB-background.txt'
        if background:
            marker.touch()
        else:
            marker.unlink(missing_ok=True)
        if reference.is_dir():
            return run_replay(target,seed,reference,new_attempt(),slow,background=background)
        (target/'CB-reference.bin').unlink(missing_ok=True)
        first=new_attempt()
        status,elapsed,proc=try_run(target,route,seed,first,startup_timeout(slow),slow,early_106,background=background)
        if status:return status
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)
        second=new_attempt(); status=run_replay(target,seed,first,second,slow,background=background)
        if status:return status
        reference.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=reference.parent) as tmp:
            new=Path(tmp)/'ref';new.mkdir()
            for name in ('CB-take.bin','CB-173-take.tsv','reference-candidate.json'):
                shutil.copyfile(first/name,new/name)
            new.rename(reference)
        return 0
