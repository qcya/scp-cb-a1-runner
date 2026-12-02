"""Fresh one-life recording and independent replay of the same logical input tape."""
import argparse
import csv
import math
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
from fixed_take import compare
from dialogue_integrity import verify_audio
from start_seed import prepare,wait_for_start
from verify_run import result

EVIDENCE=('CB-newrun-status.tsv','CB-race.tsv','CB-clock.tsv','CB-map.tsv','CB-telemetry.tsv','CB-173-take.tsv','CB-tape-status.tsv','CB-intro173.tsv','CB-gate-audio.tsv','CB-scene.tsv','CB-voice.tsv','CB-frame-clock.tsv')


def startup_timeout(slow):
    return 1800 if slow else 900


def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def clean(game):
    for name in (*EVIDENCE,'CB-take.bin','CB-hand.tsv','CB-live-input.bin','CB-live-input.new','CB-live-ack.txt','CB-loading.tsv'):
        (game/name).unlink(missing_ok=True)


def evidence(game,attempt):
    for name in EVIDENCE:
        if (game/name).is_file():
            try:shutil.copy2(game/name,attempt/name)
            except PermissionError:
                # A crashed/unfinished trial may still hold its trace open.
                if name!='CB-173-take.tsv':raise
    print('本局记录：',attempt,flush=True)


def tape_status(game):
    try:
        parts=(game/'CB-tape-status.tsv').read_text('ascii').strip().split('\t')
        return parts if len(parts)==5 else []
    except (OSError,UnicodeError):return []



def confirmed_settings(game, seed, token):
    entry = (game / 'CB-scene.tsv').read_text('ascii').strip().split('\t')
    if entry != [token, seed, '173', '1', '0']:
        raise ValueError('游戏实际使用的地图、拍摄种子、Perfect RNG 或开场设置不符')


def confirmed_opening(game, seed, token):
    with (game / 'CB-intro173.tsv').open(encoding='ascii', newline='') as source:
        matched = list(csv.DictReader(source, delimiter='\t'))
    if len(matched) != 1:
        raise ValueError('缺少守卫退场的单局游戏记录')
    event = matched[0]
    if (event.get('event'), event.get('run'), event.get('map'), event.get('action')) != ('guard_exit', token, seed, 'clear'):
        raise ValueError('开场实录没有确认本局安全避开 173')
    distance, height = float(event['distance']), float(event['height_gap'])
    if not all(math.isfinite(v) and v >= 0 for v in (distance, height)) or (distance < 2.5 and height < 1):
        raise ValueError('守卫退场时的实测距离与生存判定不符')
    return {'distance': distance, 'height_gap': height}


def launch_game(game, background):
    startup = None
    if background:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 4  # SW_SHOWNOACTIVATE
    return subprocess.Popen([str(game/'SCP-A1.exe')],cwd=game,startupinfo=startup)


def try_run(game,route,seed,attempt,timeout,slow,early_106=False,*,background=False):
    from controller import run
    from navigation import rows,Graph,State
    from live_plan import plan_for_map, plan_early_106
    attempt.mkdir(parents=True);clean(game)
    token=prepare(game,seed)
    proc=launch_game(game,background)
    try:
        ack=wait_for_start(game,token,seed,timeout,process=proc)
        (attempt/'launch.json').write_text(json.dumps(dict(ack,run_token=token),indent=2),encoding='utf8')
        deadline=time.monotonic()+timeout
        while True:
            native_map=rows(game/'CB-map.tsv','graph')
            if native_map:
                if not early_106:
                    break
                sample=rows(game/'CB-telemetry.tsv','sample')
                if sample and sample[0][2]==native_map[0][2] and sample[0][3]==native_map[0][1]:
                    break
            if proc.poll() is not None or time.monotonic()>=deadline:raise RuntimeError('实机未给出本次规划所需的完整地图和观测')
            time.sleep(.05)
        confirmed_settings(game,seed,token)
        graph=Graph(native_map)
        requested=json.loads(route.read_text('utf8'))
        resolved=requested if requested.get('require_absent_008') else plan_for_map(graph,requested)
        if early_106:
            resolved=plan_early_106(graph,resolved,State(sample))
        route=attempt/'resolved-route.json';route.write_text(json.dumps(resolved,indent=2),encoding='utf8')
        log=attempt/'input.jsonl'
        status=run(argparse.Namespace(game=game,route=route,log=log,stage_timeout=7200 if slow else 210,stale=30,pid=proc.pid,slow_input=slow,background_process=proc if background else None,
                                      run_token=token))
        if status:return status,None,proc
        real_seed,elapsed=result(game/'CB-race.tsv',seed)
        audit=tape_status(game)
        if audit[:2]!=['finished',token] or int(audit[-1])<=0:raise ValueError('参考输入带未由本局 A1 分支完整封口')
        goals=[s['goal'] for s in resolved['stages']][:-1]
        events=[json.loads(r) for r in log.read_text('utf8').splitlines()]
        checkpoints=[e for e in events if e.get('kind')=='checkpoint']
        if [e['goal'] for e in checkpoints]!=goals:raise ValueError('缺少本局的必经阶段记录')
        if not any(e['goal'].startswith('refine_') and {'supergasmask','key6'}<=set(e['inventory']) for e in checkpoints):
            raise ValueError('缺少本局 914 强化面具或 Omni 卡实物记录')
        if events[-1].get('outcome')!='A1' or not events[-1].get('verified'):raise ValueError('缺少实时控制器的 A1 记录')
        receipt={'seed':real_seed,'scene_seed':173,'perfect_rng':True,'ending':'A1','one_life':True,'loaded_saves':0,'wall_ms':elapsed,'under_8_min':elapsed<480000,'checkpoints':goals,'native_ticks':int(audit[2]),'native_queries':int(audit[4]),'run_token':token}
        if early_106:
            expected=['early_106_locked','early_106_sinking','early_106_pocket','early_106_exit']
            transitions=[e for e in events if e.get('kind') in expected]
            if [e['kind'] for e in transitions] != expected:
                raise ValueError('缺少本局陷坑、口袋维度和隧道解锁的连续实录')
            receipt.update(strategy='early_106', sinkhole_events=transitions)
            if resolved.get('native_008_absent'):
                receipt['native_008_absent']=True
        receipt['opening_guard_exit']=confirmed_opening(game,seed,token)
        receipt['ci_audio']=verify_audio(game/'CB-gate-audio.tsv',seed,token)
        shutil.copy2(game/'CB-take.bin',attempt/'CB-take.bin')
        receipt['tape_sha256']=file_hash(attempt/'CB-take.bin')
        receipt['trace_sha256']=file_hash(game/'CB-173-take.tsv')
        (attempt/'reference-candidate.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
        return 0,elapsed,proc
    except (OSError,ValueError,RuntimeError) as error:
        (attempt/'failure.txt').write_text(str(error),encoding='utf8');raise
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)
        evidence(game,attempt)


def run_replay(game,seed,reference,attempt,slow,*,background=False,render=None):
    from navigation import rows,State
    attempt.mkdir(parents=True);clean(game)
    base=json.loads((reference/'reference-candidate.json').read_text('utf8'))
    if file_hash(reference/'CB-take.bin')!=base['tape_sha256'] or file_hash(reference/'CB-173-take.tsv')!=base['trace_sha256']:
        raise ValueError('参考局文件与 A1 记录的校验值不同')
    shutil.copyfile(reference/'CB-take.bin',game/'CB-reference.bin')
    token=prepare(game,seed)
    proc=launch_game(game,background)
    try:
        ack=wait_for_start(game,token,seed,startup_timeout(slow),process=proc)
        (attempt/'launch.json').write_text(json.dumps(dict(ack,run_token=token),indent=2),encoding='utf8')
        last_seq=None;last_update=time.monotonic()
        while True:
            if proc.poll() is not None:raise RuntimeError('原生进程在重放结束前退出')
            status=tape_status(game)
            if status[:2]==['diverged',token]:raise ValueError(f'重放分歧，逻辑步 {status[2]}，调用点 {status[3]}')
            rs=rows(game/'CB-telemetry.tsv','sample')
            if rs:
                st=State(rs)
                if st.one_life_invalid or st.contained or st.god or st.noclip or st.seed!=seed:raise ValueError('重放越过本局一命或种子约束')
                if st.kill<0 and st.ending!='A1':raise ValueError('重放在 A1 前死亡')
                if st.ending and st.ending!='A1':raise ValueError('重放进入其他结局')
                if st.sequence!=last_seq:last_seq=st.sequence;last_update=time.monotonic()
                if st.ending=='A1' and status[:2]==['finished',token]:
                    if render:
                        render.finish(token,proc)
                    break
            if render:
                render.poll()
            if time.monotonic()-last_update>(180 if slow else 45):raise TimeoutError('重放未取得新的游戏帧')
            time.sleep(.025)
        confirmed_settings(game,seed,token)
        _,elapsed=result(game/'CB-race.tsv',seed)
        if int(status[2])!=base['native_ticks'] or int(status[4])!=base['native_queries']:
            raise ValueError('两次 A1 的逻辑帧数或观察调用总数不同')
        identical=compare(reference/'CB-173-take.tsv',game/'CB-173-take.tsv')
        if not identical['equal']:raise ValueError(f'173 或玩家的实际轨迹不同：{identical}')
        proof=dict(base,run_token=token,reference_token=base['run_token'],verified_replay=True,matched_ticks=identical['matched_ticks'],wall_ms=elapsed,under_8_min=elapsed<480000)
        opening=confirmed_opening(game,seed,token)
        if opening!=base['opening_guard_exit']:
            raise ValueError('两次守卫退场时的 173 距离或高度差不同')
        proof['ci_audio']=verify_audio(game/'CB-gate-audio.tsv',seed,token)
        (attempt/'result.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8');print(json.dumps(proof),flush=True)
        return 0
    except (OSError,ValueError,RuntimeError) as error:
        (attempt/'failure.txt').write_text(str(error),encoding='utf8');raise
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)
        evidence(game,attempt)
        (game/'CB-reference.bin').unlink(missing_ok=True)
