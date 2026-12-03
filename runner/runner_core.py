"""Fresh one-life recording and independent replay of the same logical input tape."""
import argparse
import configparser
import csv
import math
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import struct
import time
from fixed_take import compare
from dialogue_integrity import verify_audio
from start_seed import prepare,wait_for_start
from verify_run import result

EVIDENCE=('CB-newrun-status.tsv','CB-race.tsv','CB-clock.tsv','CB-map.tsv','CB-telemetry.tsv','CB-173-take.tsv','CB-tape-status.tsv','CB-intro173.tsv','CB-gate-audio.tsv','CB-scene.tsv','CB-voice.tsv','CB-frame-clock.tsv','CB-speedrun-clock.tsv','CB-locale-unmapped.tsv','CB-ending.tsv')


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



def confirmed_settings(game, seed, token, *, perfect_rng):
    entry = (game / 'CB-scene.tsv').read_text('ascii').strip().split('\t')
    if type(perfect_rng) is not bool or entry != [token, seed, '173', str(int(perfect_rng)), '0']:
        raise ValueError('游戏实际使用的地图、拍摄种子、Perfect RNG 或开场设置不符')


def confirmed_display_time(game, token, wall_ms):
    path = game/'CB-speedrun-clock.tsv'
    if not path.is_file():
        return None
    with path.open(encoding='ascii', newline='') as source:
        ticks = list(csv.DictReader(source, delimiter='\t'))
    if len(ticks)<2 or ticks[0]['event']!='start' or ticks[-1]['event']!='finish':
        raise ValueError('The on-screen timer did not span the run')
    start = int(ticks[0]['winmm_ms'])
    paused, pause_start, prior = 0, None, -1
    for i, row in enumerate(ticks):
        age = (int(row['winmm_ms'])-start)&0xffffffff
        if row['token']!=token or age<prior:
            raise ValueError('The on-screen timer clock is inconsistent')
        prior = age
        kind = row['event']
        if kind=='pause' and pause_start is None:
            pause_start = age
        elif kind=='resume' and pause_start is not None:
            paused += age-pause_start
            pause_start = None
        elif not (i==0 and kind=='start' or i==len(ticks)-1 and kind=='finish'):
            raise ValueError('Inventory timer transitions are out of order')
        expected = (age if pause_start is None else pause_start)-paused
        if int(row['active_ms'])!=expected:
            raise ValueError('The displayed timer moved while the inventory was open')
    if pause_start is not None or prior!=wall_ms:
        raise ValueError('On-screen timer and native A1 wall clock finished at different times')
    return {'display_ms':wall_ms-paused, 'inventory_pause_ms':paused}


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
    priority = 0
    if background:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 4  # SW_SHOWNOACTIVATE
        if (game/'CB-log-only.txt').is_file():
            priority = subprocess.BELOW_NORMAL_PRIORITY_CLASS
    return subprocess.Popen([str(game/'SCP-A1.exe')],cwd=game,startupinfo=startup,creationflags=priority)


def recorded_prefix(take, seed):
    launch = json.loads((take/'launch.json').read_text('utf-8'))
    route = json.loads((take/'resolved-route.json').read_text('utf-8'))
    outputs = ['key6','supergasmask'] if route.get('single_card_914') else ['key6','mastercard','supergasmask']
    if launch['seed']!=seed or launch['difficulty']!='Keter':
        raise ValueError('The prefix must come from a fresh Keter run on this map seed')
    events = [json.loads(line) for line in (take/'input.jsonl').read_text('utf-8').splitlines()]
    goals = ['pickup_mask_key1','pickup_key2','refine_omni_mask','early_106',
             'remote_off','speak_079','remote_on']
    recorded = []
    candidates = {}
    for event in events:
        kind = event['kind']
        if kind=='checkpoint' or kind.startswith(('914_','early_106_')):
            recorded.append(event)
        if kind!='position':
            continue
        stage,room = event.get('stage'),event.get('room')
        checkpoint_count = {('early_106','914'):3,('gate_a','room2ccont'):7}.get((stage,room))
        if not checkpoint_count or stage in candidates:
            continue
        if {'key6','supergasmask'}<=set(event['inventory']):
            if [e['goal'] for e in recorded if e['kind']=='checkpoint']!=goals[:checkpoint_count]:
                continue
            if [e['outputs'] for e in recorded if e['kind']=='914_single_omni']!=[outputs]:
                continue
            evidence = [e for e in recorded if stage!='early_106' or not e['kind'].startswith('early_106_')]
            candidates[stage] = event['tick'],room,evidence
    if candidates:
        return candidates.get('gate_a',candidates.get('early_106'))
    raise ValueError('The prefix must show native 914 output and all three opening checkpoints')


def observed_omni_seed(take, seed):
    recorded_prefix(take,seed)
    tape = take/'CB-take.bin'
    if not tape.is_file():
        tape = take.parent/'game'/'CB-take.bin'
    data = tape.read_bytes()
    magic, first_site, initial_seed = struct.unpack_from('<iii',data)
    if magic!=0x43425432 or first_site!=-9:
        raise ValueError('The original tape does not carry the native startup RNG seed')
    # This stable query is the Keter Very Fine keycard draw in the pinned build.
    draws = (value for site,value in struct.iter_unpack('<ii',memoryview(data)[4:len(data)-(len(data)-4)%8])
             if site==436)
    if next(draws,None)!=0:
        raise ValueError('The original first stock draw did not produce an Omni')
    return initial_seed


def archive_take(game,attempt,resolved,seed,token,log_only,difficulty,early_106,*,prefix=None,prefix_tick=0):
    from navigation import State, rows
    real_seed,elapsed=result(game/'CB-race.tsv',seed)
    audit=tape_status(game)
    if audit[:2]!=['finished',token] or int(audit[-1])<=0:raise ValueError('参考输入带未由本局 A1 分支完整封口')
    goals=[s['goal'] for s in resolved['stages']][:-1]
    events=[json.loads(r) for r in (attempt/'input.jsonl').read_text('utf8').splitlines()]
    checkpoints=[e for e in events if e.get('kind')=='checkpoint']
    if [e['goal'] for e in checkpoints]!=goals:raise ValueError('缺少本局的必经阶段记录')
    access_card = resolved.get('access_card','key6')
    card_from_914 = resolved.get('card_source') == '914'
    refinement_card = ('key5' if card_from_914 else 'key3') if access_card=='key5' else 'key6'
    if not any(e['goal'].startswith('refine_') and {'supergasmask',refinement_card}<=set(e['inventory']) for e in checkpoints):
        raise ValueError('缺少本局 914 强化面具或原版门卡的实物记录')
    if access_card == 'key5' and not card_from_914 and not any(
            e['goal']=='pickup_key5' and 'key5' in e['inventory'] for e in checkpoints):
        raise ValueError('缺少本局原版五级卡的拾取记录')
    if events[-1].get('outcome')!='A1' or not events[-1].get('verified'):raise ValueError('缺少实时控制器的 A1 记录')
    receipt={'seed':real_seed,'scene_seed':173,'difficulty':difficulty,'perfect_rng':False,'ending':'A1','one_life':True,'loaded_saves':0,'wall_ms':elapsed,'under_8_min':elapsed<480000,'checkpoints':goals,'native_ticks':int(audit[2]),'native_queries':int(audit[4]),'run_token':token}
    if prefix:
        trace_ticks = next((e['trace_ticks'] for e in events if e['kind']=='prefix_handoff'),0)
        if not 0 < trace_ticks <= prefix_tick:
            raise ValueError('Missing the number of native gameplay frames before the handoff')
        match = compare(prefix/'CB-173-take.tsv',game/'CB-173-take.tsv',first_ticks=trace_ticks)
        if not match['equal']:
            raise ValueError(f'Fresh prefix diverged from the original route: {match}')
        receipt['replayed_opening_ticks'] = match['matched_ticks']
    if log_only:
        sample = rows(game/'CB-telemetry.tsv','sample')
        graphics = State(sample).graphics if sample else next((
            e['graphics'] for e in reversed(events) if e['kind']=='position' and e.get('graphics')
            and 0 <= receipt['native_ticks'] - e['tick'] <= 180), None)
        if not graphics or not graphics['log_only'] or graphics['world_draws'] or graphics['applied_gamma']:
            raise ValueError('Log-only A1 lacks the native no-render receipt')
        receipt['graphics'] = graphics
    receipt['under_10_min'] = elapsed < 600_000
    receipt['access_card'] = access_card
    if 'refine_omni_mask' in goals:
        mixes = [e['outputs'] for e in events if e.get('kind')=='914_single_omni']
        expected = ['key6','supergasmask'] if resolved.get('single_card_914') else ['key6','mastercard','supergasmask']
        if mixes != [expected]:
            raise ValueError('Very Fine lacks a receipt for exactly one stock Omni')
        receipt['refinement_outputs'] = mixes[0]
        if resolved.get('single_card_914'):
            receipt['refinement_input_card'] = 'key2'
    if card_from_914:
        upgrades = [e['card'] for e in events if e.get('kind')=='914_native_card']
        if upgrades != ['key3','key4']:
            raise ValueError('Missing the native level-three and level-four refinement receipts')
        receipt['card_source'] = '914'
        receipt['card_upgrades'] = [*upgrades, 'key5']
    receipt['pocket_rng'] = 'map-and-scene-seed'
    if early_106:
        expected=['early_106_locked','early_106_sinking','early_106_pocket','early_106_exit']
        resumed_before_pocket = any(e['kind']=='prefix_handoff' and e['room']=='914' for e in events)
        transitions=[e for e in events if e.get('kind') in expected
                     and not (resumed_before_pocket and e.get('replayed_prefix'))]
        if [e['kind'] for e in transitions] != expected:
            raise ValueError('缺少本局陷坑、口袋维度和隧道解锁的连续实录')
        receipt.update(strategy='early_106', sinkhole_events=transitions)
        with (game/'CB-race.tsv').open(encoding='ascii',newline='') as source:
            pocket_entries = sum(row['event']=='room' and row['value']=='pocketdimension'
                                 for row in csv.DictReader(source,delimiter='\t'))
        if resolved.get('single_card_914') and pocket_entries!=1:
            raise ValueError('This route must pass through the pocket dimension exactly once')
        receipt['pocket_entries'] = pocket_entries
        if resolved.get('native_008_absent'):
            receipt['native_008_absent']=True
    receipt['opening_guard_exit']=confirmed_opening(game,seed,token)
    receipt['ci_audio']=verify_audio(game/'CB-gate-audio.tsv',seed,token)
    display = confirmed_display_time(game,token,elapsed)
    if display is not None:
        receipt['speedrun_clock'] = display
    shutil.copy2(game/'CB-take.bin',attempt/'CB-take.bin')
    receipt['tape_sha256']=file_hash(attempt/'CB-take.bin')
    receipt['trace_sha256']=file_hash(game/'CB-173-take.tsv')
    (attempt/'reference-candidate.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    return elapsed


def try_run(game,route,seed,attempt,timeout,slow,early_106=False,*,background=False,difficulty="safe",prefix=None,roll_reference=None):
    from controller import run
    from navigation import rows,Graph,State
    from live_plan import plan_for_map, plan_early_106
    attempt.mkdir(parents=True);clean(game)
    roll_file = game/'CB-roll-seed.txt'
    roll_file.unlink(missing_ok=True)
    if roll_reference:
        roll_file.write_text(f'{observed_omni_seed(roll_reference,seed)}\n',encoding='ascii')
    prefix_tick,prefix_room,prefix_events = 0,'',[]
    if prefix:
        if not (background and early_106 and difficulty=='keter'):
            raise ValueError('Use a 914 prefix for the Keter background sinkhole route')
        prefix_tick,prefix_room,prefix_events = recorded_prefix(prefix,seed)
        shutil.copyfile(prefix.parent/'game'/'CB-take.bin',game/'CB-reference.bin')
        (game/'CB-prefix.txt').write_text(f'{prefix_tick}\n',encoding='ascii')
    token=prepare(game,seed,difficulty=difficulty)
    log_only = (game/'CB-log-only.txt').is_file()
    proc=launch_game(game,background)
    try:
        ack=wait_for_start(game,token,seed,timeout,process=proc,difficulty=difficulty)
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
        confirmed_settings(game,seed,token,perfect_rng=False)
        graph=Graph(native_map)
        requested=json.loads(route.read_text('utf8'))
        requested['difficulty']=difficulty
        if roll_reference or (prefix and json.loads((prefix/'resolved-route.json').read_text('utf-8')).get('single_card_914')):
            requested['single_card_914']=True
        resolved=requested if requested.get('require_absent_008') else plan_for_map(graph,requested)
        if early_106:
            resolved=plan_early_106(graph,resolved,State(sample))
        route=attempt/'resolved-route.json';route.write_text(json.dumps(resolved,indent=2),encoding='utf8')
        log=attempt/'input.jsonl'
        status=run(argparse.Namespace(game=game,route=route,log=log,stage_timeout=7200 if slow else 210,stale=30,pid=proc.pid,slow_input=slow,background_process=proc if background else None,
                                      run_token=token,prefix_tick=prefix_tick,prefix_room=prefix_room,prefix_events=prefix_events))
        if status:return status,None,proc
        elapsed = archive_take(game,attempt,resolved,seed,token,log_only,difficulty,early_106,
                               prefix=prefix,prefix_tick=prefix_tick)
        return 0,elapsed,proc
    except (OSError,ValueError,RuntimeError) as error:
        (attempt/'failure.txt').write_text(str(error),encoding='utf8');raise
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)
        evidence(game,attempt)
        roll_file.unlink(missing_ok=True)
        if prefix:
            (game/'CB-prefix.txt').unlink(missing_ok=True)
            (game/'CB-reference.bin').unlink(missing_ok=True)


def run_replay(game,seed,reference,attempt,slow,*,background=False,render=None):
    from navigation import rows,State
    attempt.mkdir(parents=True);clean(game)
    base=json.loads((reference/'reference-candidate.json').read_text('utf8'))
    if file_hash(reference/'CB-take.bin')!=base['tape_sha256'] or file_hash(reference/'CB-173-take.tsv')!=base['trace_sha256']:
        raise ValueError('参考局文件与 A1 记录的校验值不同')
    configured = game/'options.ini'
    options = configparser.ConfigParser(interpolation=None)
    options.read(configured, encoding='latin1')
    difficulty = base.get('difficulty','safe')
    options.set('general','perfect rng',str(int(base['perfect_rng'])))
    options.set('controls','mouse sensitivity', '0.5' if difficulty=='keter' else '0.0')
    with configured.open('w',encoding='latin1') as output:
        options.write(output)
    if render:
        render.prepare_voice(difficulty)
    shutil.copyfile(reference/'CB-take.bin',game/'CB-reference.bin')
    token=prepare(game,seed,difficulty=difficulty)
    proc=launch_game(game,background)
    try:
        ack=wait_for_start(game,token,seed,startup_timeout(slow),process=proc,difficulty=difficulty)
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
        confirmed_settings(game,seed,token,perfect_rng=base['perfect_rng'])
        _,elapsed=result(game/'CB-race.tsv',seed)
        if int(status[2])!=base['native_ticks'] or int(status[4])!=base['native_queries']:
            raise ValueError('两次 A1 的逻辑帧数或观察调用总数不同')
        identical=compare(reference/'CB-173-take.tsv',game/'CB-173-take.tsv')
        if not identical['equal']:raise ValueError(f'173 或玩家的实际轨迹不同：{identical}')
        proof=dict(base,run_token=token,reference_token=base['run_token'],verified_replay=True,matched_ticks=identical['matched_ticks'],wall_ms=elapsed,under_8_min=elapsed<480000)
        proof['under_10_min'] = elapsed < 600_000
        opening=confirmed_opening(game,seed,token)
        if opening!=base['opening_guard_exit']:
            raise ValueError('两次守卫退场时的 173 距离或高度差不同')
        proof['ci_audio']=verify_audio(game/'CB-gate-audio.tsv',seed,token)
        display = confirmed_display_time(game,token,elapsed)
        if display is not None:
            proof['speedrun_clock'] = display
        if render:
            graphics = st.graphics
            if graphics is None or graphics['log_only'] or graphics['world_draws']<=0:
                raise ValueError('Rendered proof is missing the native world render')
            if difficulty=='keter':
                if not graphics.get('underground_gamma_frames') or not graphics.get('surface_gamma_frames'):
                    raise ValueError('Rendered proof must cover both underground Gamma 2.0 and surface Gamma 1.5')
                ending = (game/'CB-ending.tsv').read_text('ascii').strip().split('\t')
                shown_ms = int(ending[1])
                minutes, remainder = divmod(shown_ms,60_000)
                label = f'{minutes:02d}:{remainder//1_000:02d}.{remainder%1_000:03d}'
                if ending[:3]!=[token,str(display['display_ms']),label] or int(ending[4])-int(ending[3])<2_000:
                    raise ValueError('The native A1 statistics did not display the frozen race clock')
                proof['ending_screen'] = dict(time=label,active_ms=shown_ms,dialogue_complete=True)
            elif graphics['applied_gamma']!=2.0:
                raise ValueError('Rendered proof is missing the real-time Gamma 2.0 pass')
            proof['graphics'] = graphics
        (attempt/'result.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8');print(json.dumps(proof),flush=True)
        return 0
    except (OSError,ValueError,RuntimeError) as error:
        (attempt/'failure.txt').write_text(str(error),encoding='utf8');raise
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)
        evidence(game,attempt)
        (game/'CB-reference.bin').unlink(missing_ok=True)
