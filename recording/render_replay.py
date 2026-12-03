"""Render the original game framebuffer during an independent replay."""
import argparse
from bisect import bisect_left
from contextlib import contextmanager, nullcontext
import ctypes
import datetime
import json
import msvcrt
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace
import uuid

from captions import dialogue_intervals, translation, write_ass
from record_media import analyze, duration, native_start, tick_delta
from watch import archived_finish  # Adds the runner directory to the module path.
from runner_core import run_replay


class FrameStream:
    def __init__(self, game, dll, ffmpeg, output, size):
        self.game = game
        self.dll = dll
        self.ffmpeg = ffmpeg
        self.output = output
        self.size = size
        self.marker = game/'CB-render-pipe.txt'
        self.background = game/'CB-background.txt'
        self.remove_background = False
        self.plugin = game/'CBRender.dll'
        self.ready = game/'CB-render-ready.tsv'
        self.done = game/'CB-render-finished.tsv'
        self.key = uuid.uuid4().hex
        self.encoder = None
        self.frames = 0
        self.original_voice = None

    def __enter__(self):
        if self.marker.exists() or self.plugin.exists():
            raise FileExistsError('Use the private staged game directory with no active render')
        self.ready.unlink(missing_ok=True)
        self.done.unlink(missing_ok=True)
        shutil.copyfile(self.dll,self.plugin)
        try:
            self.marker.write_text(f'{self.key}\n{self.size[0]} {self.size[1]}\n',encoding='ascii')
            if not self.background.is_file():
                self.background.touch()
                self.remove_background = True
        except BaseException:
            self.plugin.unlink()
            self.marker.unlink(missing_ok=True)
            raise
        return self

    def prepare_voice(self, difficulty):
        if difficulty!='keter':
            return
        source = self.game/'SFX'/'SCP'/'079'/'Speech.ogg'
        backup = source.with_name(f'Speech.{self.key}.original')
        adjusted = source.with_name(f'Speech.{self.key}.ogg')
        # Lift the quiet phrases within Speech.ogg without turning up the
        # music, alarm, Gate B response, or any other room sound.
        leveling = ('compand=attacks=0.015:decays=0.220:soft-knee=3:'
                    'points=-90/-90|-55/-55|-38/-29|-22/-16|-12/-10|-4/-4|0/-1')
        try:
            subprocess.run([str(self.ffmpeg),'-hide_banner','-loglevel','error','-nostdin',
                            '-i',str(source),'-af',leveling,'-c:a','libvorbis','-q:a','7',str(adjusted)],
                           check=True)
            if abs(duration(self.ffmpeg,source)-duration(self.ffmpeg,adjusted))>.035:
                raise ValueError('Leveling SCP-079 changed the original dialogue duration')
            shutil.copy2(source,backup)
            self.original_voice = source,backup
            adjusted.replace(source)
        finally:
            adjusted.unlink(missing_ok=True)

    def __exit__(self, *_):
        if self.encoder and self.encoder.poll() is None:
            self.encoder.kill()
            self.encoder.wait(timeout=10)
        self.marker.unlink(missing_ok=True)
        self.plugin.unlink(missing_ok=True)
        self.ready.unlink(missing_ok=True)
        self.done.unlink(missing_ok=True)
        if self.remove_background:
            self.background.unlink(missing_ok=True)
            self.remove_background = False
        if self.original_voice:
            source, backup = self.original_voice
            backup.replace(source)
            self.original_voice = None

    def receipt(self):
        try:
            return self.done.read_text('ascii').strip().split('\t')
        except (OSError, UnicodeError):
            return []

    def poll(self):
        receipt = self.receipt()
        if len(receipt)==3 and receipt[-1]!='1':
            raise RuntimeError(f'Game framebuffer transfer failed ({receipt[-1]})')
        if self.encoder:
            if self.encoder.poll() not in (None,0):
                raise RuntimeError(f'Native framebuffer encoder exited ({self.encoder.returncode})')
            return
        try:
            width,height,codec = self.ready.read_text('ascii').split()
            width,height = int(width),int(height)
        except (OSError, ValueError):
            return
        if (width,height)!=self.size:
            raise ValueError(f'Expected framebuffer output {self.size}, got {width}×{height}')
        pipe = rf'\\.\pipe\scp-a1-render-{self.key}'
        if codec=='h264':
            source = ['-f','h264','-framerate','60','-i',pipe]
            encode = ['-c:v','copy']
        elif codec=='bgr0':
            source = ['-f','rawvideo','-pix_fmt','bgr0','-video_size',f'{width}x{height}','-framerate','60','-i',pipe]
            encode = ['-c:v','h264_nvenc','-preset','p3','-cq','15','-bf','0']
        else:
            raise ValueError(f'Unknown game framebuffer format {codec}')
        cmd = [str(self.ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-y',
               *source,'-an',*encode,str(self.output)]
        self.encoder = subprocess.Popen(cmd)

    def finish(self,token,game_process):
        until = time.monotonic()+75
        while time.monotonic()<until and game_process.poll() is None:
            self.poll()
            receipt = self.receipt()
            if len(receipt)==3 and receipt[0]==token and self.encoder:
                self.frames = int(receipt[1])
                return
            time.sleep(.025)
        raise RuntimeError('Verified A1 has no matching final rendered frame')

    def complete(self):
        if not self.frames or not self.encoder or self.encoder.wait(timeout=45):
            raise RuntimeError('The native framebuffer encoder did not finish')
        if abs(duration(self.ffmpeg,self.output)-self.frames/60)>.035:
            raise ValueError('The MP4 does not contain the number of frames sent by the game')


def clock_rows(attempt):
    with (attempt/'CB-frame-clock.tsv').open(encoding='ascii') as source:
        next(source)
        return [tuple(map(int,line.split())) for line in source if line.strip()]


def video_clock(reference,replay,start,elapsed,frames,*,capture_clock=False):
    """Map replay frames onto the original take's audio clock by logic tick."""
    captured = clock_rows(replay)
    native = dict(clock_rows(reference))
    if len(captured)!=frames or not captured or (not capture_clock and len(native)<2):
        raise ValueError('Incomplete game frame clocks')
    ticks = sorted(native)

    def moment(tick):
        i = bisect_left(ticks,tick)
        if i==0:
            return 0
        if i>=len(ticks):
            return elapsed
        a,b = ticks[i-1],ticks[i]
        first,last = tick_delta(native[a],start),tick_delta(native[b],start)
        return min(elapsed,max(0,first+(last-first)*(tick-a)/(b-a)))

    # Map small spans of rendered frames to original timing. The final output
    # stays 60 fps and uses the clean, unretimed recording of the game audio.
    def frame_ms(i):
        return tick_delta(captured[i][1],start) if capture_clock else moment(captured[i][0])

    points = [(0,0),*((i,frame_ms(i)) for i in range(120,frames,120)),(frames,elapsed)]
    def interpolation(first,last):
        if last==first+1:
            x,a = points[first]
            y,b = points[last]
            return f'({a:.3f}+(N-{x})*{(b-a)/(y-x):.8f})/1000/TB'
        middle = (first+last)//2
        return f'if(lt(N,{points[middle][0]}),{interpolation(first,middle)},{interpolation(middle,last)})'

    expression = interpolation(0,len(points)-1)
    return f"settb=1/60000,setpts='{expression}',fps=60"


def whiteout_end(ffmpeg,raw,captured,start,elapsed):
    moments = [tick_delta(stamp,start) for _,stamp in captured]
    first = bisect_left(moments,elapsed)
    result = subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-nostdin',
                             '-ss',f'{first/60:.6f}','-i',str(raw),'-an','-frames:v','60',
                             '-vf','scale=160:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-',
                             '-f','null','-'],capture_output=True,text=True,check=True)
    values = [float(line.rsplit('=',1)[1]) for line in result.stdout.splitlines()
              if line.startswith('lavfi.signalstats.YAVG=')]
    for index,value in enumerate(values):
        if value >= 224 and first+index+1<len(moments):
            return moments[first+index+1]
    raise ValueError('The native A1 white frame was not found after the ending cue')


def export(args,attempt,raw,frames,proof,*,audio_from_replay=False):
    audio_attempt = attempt if audio_from_replay else args.reference
    seed = proof['seed']
    token = proof['run_token'] if audio_from_replay else proof['reference_token']
    finish = archived_finish(args.game,seed,token,0,early_106=proof.get('strategy')=='early_106',
                             without_008=proof.get('native_008_absent',False))
    if finish is None or finish[0].resolve()!=audio_attempt.resolve():
        raise ValueError('The audio take is missing its matching native A1 receipt')
    _,elapsed,_ = finish
    start = native_start(audio_attempt,seed,elapsed)
    media_ms = elapsed
    render_ms = elapsed
    has_epilogue = 'ending_screen' in proof
    if has_epilogue:
        if not audio_from_replay:
            raise ValueError('Record the native A1 epilogue audio on the same pass as the picture')
        captured = clock_rows(attempt)
        render_ms = tick_delta(captured[-1][1],start)+round(1000/60)
        if render_ms<=elapsed:
            raise ValueError('The native A1 epilogue is missing from the recording')
        media_ms = render_ms
    whiteout = getattr(args,'end_on_whiteout',False)
    if whiteout:
        if not has_epilogue:
            raise ValueError('The complete rendered A1 ending is required to locate the native white frame')
        media_ms = whiteout_end(args.ffmpeg,raw,captured,start,elapsed)
    audit = json.loads(args.audio.with_suffix('.json').read_text('utf-8'))
    offset = tick_delta(start,audit['start_tick'])
    audio_ms = duration(args.ffmpeg,args.audio)*1000
    if offset<0 or audio_ms+50<offset+media_ms:
        raise ValueError('The original process audio does not cover the whole A1 run')
    audio_advance = getattr(args,'audio_advance_ms',0)
    offset += audio_advance
    if audio_ms+50<offset+elapsed:
        raise ValueError('The audio timing correction extends past the gameplay recording')
    lengths = []
    filters = [video_clock(audio_attempt,attempt,start,render_ms,frames,capture_clock=has_epilogue)]
    subtitle_source = args.translation or args.game/'Data'/'subtitles.ini'
    if args.translation or subtitle_source.is_file():
        lengths = dialogue_intervals(audio_attempt/'CB-voice.tsv',token,start,media_ms,translation(subtitle_source))
        if not any('混沌分裂者' in text for _,_,text in lengths):
            raise ValueError('Missing Chinese subtitles for the original ending dialogue')
        write_ass(args.out/'A1.ass',lengths)
        filters.append('ass=A1.ass')
    pending = args.out/'A1.partial.mp4'
    output = args.out/('A1-preview.mp4' if args.draft else 'A1.mp4')
    command = [str(args.ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(raw),
               '-ss',f'{offset/1000:.3f}','-i',str(args.audio),'-t',f'{media_ms/1000:.3f}',
               '-map','0:v:0','-map','1:a:0','-vf',','.join(filters),
               '-c:v','h264_nvenc','-preset','p3','-cq','17','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-af','apad',
               '-movflags','+faststart',pending.name]
    subprocess.run(command,cwd=args.out,check=True)
    if abs(duration(args.ffmpeg,pending)-media_ms/1000)>.12:
        raise ValueError('The export duration differs from the native A1 clock')
    quality,_ = analyze(args.ffmpeg,pending,[],0,args.out/'preview.jpg')
    pending.replace(output)
    receipt = {'reference':str(args.reference),'rendered_replay':str(attempt),'clip':str(output),
               'audio_attempt':str(audio_attempt),
               'recorded_wall_ms':elapsed,'replay_wall_ms':proof['wall_ms'],'rendered_frames':frames,
               'video_ms':media_ms,'audio_advance_ms':audio_advance,
               'ending_cut':'whiteout' if whiteout else 'full',
               'verified_replay':True,'draft':args.draft,'dialogue_captions':len(lengths),'quality':quality}
    (args.out/'recording.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return receipt


@contextmanager
def capture_obs(control):
    state = control/'obs-state.txt'
    request = control/'obs-request.txt'
    takes = control/'obs-takes'
    if state.read_text('ascii')!='stopped' or not takes.is_dir():
        raise RuntimeError('The dedicated SCP OBS capture must be ready and stopped')
    clock = ctypes.WinDLL('winmm').timeGetTime
    clock.restype = ctypes.c_uint32

    def send(command, expected):
        stamp = state.stat().st_mtime_ns
        pending = request.with_suffix('.new')
        pending.write_text(command+'\n',encoding='ascii')
        pending.replace(request)
        until = time.monotonic()+20
        while time.monotonic()<until:
            if state.stat().st_mtime_ns>stamp and state.read_text('ascii')==expected:
                return clock()
            time.sleep(.05)
        raise RuntimeError(f'The dedicated SCP OBS capture did not confirm {expected}')

    before = set(takes.glob('*.mkv'))
    captured = SimpleNamespace(path=None)
    start = send('start','recording')
    try:
        yield captured
    finally:
        stop = send('stop','stopped')
        candidates = set(takes.glob('*.mkv'))-before
        if len(candidates)!=1:
            raise RuntimeError(f'Expected one dedicated SCP OBS capture, got {len(candidates)}')
        captured.path = candidates.pop()
        captured.path.with_suffix('.json').write_text(
            json.dumps(dict(start_tick=start,stop_tick=stop),indent=2)+'\n',encoding='ascii')


def render(args):
    base = json.loads((args.reference/'reference-candidate.json').read_text('utf-8'))
    if base.get('ending')!='A1' or not base.get('one_life'):
        raise ValueError('A qualifying native one-life A1 take is required')
    if base.get('difficulty')=='keter' and not args.obs_control:
        raise ValueError('Use --obs-control to capture the Keter gameplay and epilogue audio on the rendered replay')
    args.out.mkdir(parents=True,exist_ok=True)
    if any((args.out/name).exists() for name in ('A1.mp4','A1-preview.mp4')):
        raise FileExistsError('Choose a new destination for this take')
    work = args.game.parent
    path = work/'attempts'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    raw = args.out/'game-frames.mp4'
    with (work/'run.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        size = (1920,1080) if args.draft else (3840,2160)
        with FrameStream(args.game,args.dll,args.ffmpeg,raw,size) as capture:
            audio = capture_obs(args.obs_control) if args.obs_control else nullcontext()
            with audio as recorded:
                run_replay(args.game,base['seed'],args.reference,path,False,background=True,render=capture)
            capture.complete()
        proof = json.loads((path/'result.json').read_text('utf-8'))
    if recorded:
        args.audio = recorded.path
    return export(args,path,raw,capture.frames,proof,audio_from_replay=bool(recorded))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('game','ffmpeg','dll','reference','out'):
        parser.add_argument('--'+flag,required=True,type=lambda name:Path(name).resolve())
    audio = parser.add_mutually_exclusive_group(required=True)
    audio.add_argument('--audio',type=lambda name:Path(name).resolve())
    audio.add_argument('--obs-control',type=lambda name:Path(name).resolve(),
                       help='Directory of the dedicated SCP OBS control files and obs-takes folder')
    parser.add_argument('--translation',type=lambda name:Path(name).resolve())
    parser.add_argument('--audio-advance-ms',type=int,default=0,
                        help='Advance process audio by the measured capture delay')
    parser.add_argument('--end-on-whiteout',action='store_true',
                        help='Cut the preview at the original A1 white frame')
    parser.add_argument('--draft',action='store_true',help='Render a 1080p60 review copy before final 4K')
    args = parser.parse_args()
    if args.audio_advance_ms<0:
        parser.error('--audio-advance-ms must be non-negative')
    print(json.dumps(render(args),ensure_ascii=False,indent=2))
