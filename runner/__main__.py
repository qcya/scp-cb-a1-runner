"""SCP A1 source application. Python 3.10+, standard library only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

COMMIT = 'ccf7283343c9004a7833910769cc3eefe8190deb'
UPSTREAM = f'https://raw.githubusercontent.com/SCP-CB-CPP/scpcb/{COMMIT}/'
BUNDLE = Path(__file__).resolve().parent


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(65536), b''):
            digest.update(block)
    return digest.hexdigest()


def get_build_inputs(game, cache):
    """Use matching installed source first. Only retrieve pinned build inputs."""
    cache.mkdir(parents=True, exist_ok=True)
    allowed = json.loads((BUNDLE/'build-inputs.json').read_text('utf-8'))
    for name, expected in allowed.items():
        target = cache/name
        if target.is_file() and sha(target) == expected:
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        local = game/name
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as file:
            tmp = Path(file.name)
        try:
            if local.is_file() and sha(local) == expected:
                shutil.copyfile(local, tmp)
            else:
                url = UPSTREAM + urllib.parse.quote(name)
                with urllib.request.urlopen(url, timeout=90) as res, tmp.open('wb') as f:
                    shutil.copyfileobj(res, f)
            if sha(tmp) != expected:
                raise ValueError(f'编译输入校验失败：{name}')
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    return cache


def export_code(archive, directory):
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError(f'请选择空目录导出源码：{directory}')
    with zipfile.ZipFile(archive) as z:
        z.extractall(directory)


def source_digest():
    h = hashlib.sha256()
    for ext in ('*.bb','patch_*.py','steam_build.py','fixed_take.py','input_tape.py','dialogue_integrity.py','build-inputs.json'):
        for p in sorted(BUNDLE.glob(ext)):
            h.update(p.name.encode()); h.update(p.read_bytes())
    return h.hexdigest()

def resolution(value):
    try:
        width,height = map(int,value.lower().split('x'))
    except ValueError as error:
        raise argparse.ArgumentTypeError('分辨率格式为 3840x2160') from error
    if not (640 <= width <= 3840 and 360 <= height <= 2160 and width % 2 == height % 2 == 0):
        raise argparse.ArgumentTypeError('分辨率须为 640x360 至 3840x2160 范围内的偶数宽高')
    return width,height


def main():
    parser = argparse.ArgumentParser(description='使用自己的 Steam 游戏资源，运行 SCP A1 自动通关脚本。')
    parser.add_argument('--export', type=Path, metavar='目录', help='导出可编辑源码到空目录')
    parser.add_argument('--self-test', action='store_true', help='在任意系统上执行离线回归测试')
    parser.add_argument('--last', action='store_true', help='只显示上次实机的结局、阶段和最后三个位置')
    parser.add_argument('--game', type=Path, help='指定 1.3.11 兼容游戏资源目录；默认查找 Steam')
    parser.add_argument('--check', action='store_true', help='只核对已安装资源和版本')
    parser.add_argument('--work', type=Path, help='本地运行目录，默认位于用户的 LocalAppData')
    parser.add_argument('--compare-173',nargs=2,type=Path,metavar=('第一次实录','第二次实录'),help='逐逻辑帧对比两次出场、玩家视角和眨眼')
    parser.add_argument('--first-ticks',type=int,help='配合 --compare-173，仅对比从开局开始的指定帧数')
    parser.add_argument('--early-106-seed', metavar='SEED', help='测试候选缺 008 种子；实机必须确认 008 房间和事件均缺席')
    parser.add_argument('--early-106', action='store_true', help='实验路线：从原生 106 陷坑经口袋隧道解锁轻收容区，再封 008')
    parser.add_argument('--slow-input', action='store_true', help='等待实机采样输入，用于极低帧率诊断')
    parser.add_argument('--background', action='store_true', help='仅向游戏进程发送键鼠输入，不占用 Windows 前台')
    parser.add_argument('--resolution',type=resolution,default=(1280,720),metavar='宽x高',help='游戏窗口客户区的原生分辨率')
    parser.add_argument('--difficulty', choices=('safe','keter'), default='safe',
                        help='Select the stock difficulty for fresh takes')
    parser.add_argument('--log-jobs', type=int, metavar='N',
                        help='并行启动 N 个独立游戏进程，只跑逻辑和日志')
    parser.add_argument('--log-prefix',type=Path,
                        help='从头重放指定 Keter 实跑至已验证的节点，再接手后半程')
    parser.add_argument('--roll-reference',type=Path,
                        help='复用实跑已观测的开局随机种子，在 914 只加工二级卡和面具')
    args = parser.parse_args()
    if args.log_prefix and (not args.log_jobs or args.difficulty!='keter' or not args.early_106_seed):
        parser.error('--log-prefix 需要 --log-jobs、Keter 和对应的 106 陷坑种子')
    if args.roll_reference and (args.log_prefix or not args.log_jobs or args.difficulty!='keter' or not args.early_106_seed):
        parser.error('--roll-reference 需要新开的 Keter 后台日志局')
    if args.log_jobs is not None and args.log_jobs < 1:
        parser.error('--log-jobs 需要正整数')
    if args.first_ticks is not None and (not args.compare_173 or args.first_ticks < 1):
        parser.error('--first-ticks 需要与 --compare-173 同用且必须为正数')
    if sys.version_info < (3,10):
        raise RuntimeError('需要 Python 3.10 或更高版本')
    archive = Path(sys.argv[0]).resolve()
    if archive.is_file() and zipfile.is_zipfile(archive):
        if args.export:
            export_code(archive, args.export); print(args.export.resolve()); return 0
        cache = args.work or Path(os.environ.get('LOCALAPPDATA', tempfile.gettempdir()))/'SCP-A1-Source'
        sources = cache/'source'/sha(archive)[:20]
        if not sources.is_dir():
            sources.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=sources.parent) as temporary:
                temp = Path(temporary)/'new'; export_code(archive,temp)
                try: temp.rename(sources)
                except OSError:
                    if not sources.is_dir(): raise
        return subprocess.call([sys.executable, str(sources/'__main__.py'), *sys.argv[1:]])
    if args.export: raise ValueError('当前已经是导出的源码目录')
    if args.self_test:
        return subprocess.call([sys.executable, '-m','unittest','-v','test_controller','test_one_life','test_evidence','test_tape','test_early_106'],cwd=BUNDLE)
    if args.compare_173:
        from fixed_take import compare
        report=compare(*args.compare_173,first_ticks=args.first_ticks);print(json.dumps(report,ensure_ascii=False,indent=2));return 0 if report['equal'] else 1
    if args.last:
        work=args.work or Path(os.environ.get('LOCALAPPDATA', tempfile.gettempdir()))/'SCP-A1-Source'
        attempts=work/'run'/'attempts'
        recent=sorted(p for p in attempts.glob('*') if p.is_dir())
        if not recent: raise ValueError('这个工作目录还没有实机记录')
        path=recent[-1]; proof=path/'result.json'; log=path/'input.jsonl'
        if proof.is_file(): print(proof.read_text('utf8')); return 0
        events=[]
        if log.is_file():
            for line in log.read_text('utf8').splitlines():
                try: events.append(json.loads(line))
                except ValueError: continue
        positions=[{k:e.get(k) for k in ('seq','stage','room','xyz','intent','inventory','intended_keys','observed_keys')} for e in events if e.get('kind')=='position']
        other=[e for e in events if e.get('kind') not in ('position','waiting')]
        print(json.dumps({'attempt':str(path),'verified_A1':False,'failure':(path/'failure.txt').read_text('utf8') if (path/'failure.txt').is_file() else None,'tape':(path/'CB-tape-status.tsv').read_text('ascii').strip() if (path/'CB-tape-status.tsv').is_file() else None,'latest_events':other[-3:],'latest_positions':positions[-3:]},ensure_ascii=False,indent=2));return 0
    from steam_game import find_game
    from steam_run import run_log_batch, run_steam
    game = find_game(args.game)
    print('游戏资源目录：',game,flush=True)
    if args.check: return 0
    if os.name != 'nt': raise OSError('实机运行需要 Windows；离线检查可在本系统运行')
    work = (args.work or Path(os.environ['LOCALAPPDATA'])/'SCP-A1-Source').resolve()
    if work.is_relative_to(game.resolve()): raise ValueError('工作目录必须放在 Steam 游戏目录之外')
    import steam_build
    import msvcrt
    work.mkdir(parents=True, exist_ok=True)
    with (work/'build.lock').open('a+b') as lock:
        lock.seek(0); msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        output = work/'build'/source_digest()/'SCP-A1.exe'
        if not output.is_file():
            inputs = get_build_inputs(game, work/'upstream'/COMMIT)
            tool = work/'upstream'/'BlitzPRO.Legacy.v2.100.zip'
            if not tool.is_file() or sha(tool)!=steam_build.TOOL_SHA:
                with tempfile.NamedTemporaryFile(dir=tool.parent,delete=False) as tmp:
                    archive_path=Path(tmp.name)
                try:
                    with urllib.request.urlopen(steam_build.TOOL_URL,timeout=90) as response, archive_path.open('wb') as f:
                        shutil.copyfileobj(response,f)
                    if sha(archive_path)!=steam_build.TOOL_SHA: raise ValueError('BlitzPRO 编译器校验失败')
                    archive_path.replace(tool)
                finally: archive_path.unlink(missing_ok=True)
            steam_build.build(inputs,tool,output)
    if args.log_jobs:
        return run_log_batch(game, work/'log-runs', output, args.log_jobs, args.early_106,
                             args.early_106_seed, args.resolution, difficulty=args.difficulty,
                             prefix=args.log_prefix,roll_reference=args.roll_reference)
    return run_steam(game,work/'run',output,args.slow_input,args.early_106,args.early_106_seed,
                     background=args.background,size=args.resolution,difficulty=args.difficulty)


if __name__ == '__main__':
    try: sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        print(str(e),file=sys.stderr); sys.exit(2)
