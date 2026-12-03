"""Render the original game framebuffer during an independent replay."""
import argparse
from bisect import bisect_left
import datetime
import json
import msvcrt
from pathlib import Path
import shutil
import subprocess
import time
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
        self.plugin = game/'CBRender.dll'
        self.ready = game/'CB-render-ready.tsv'
        self.done = game/'CB-render-finished.tsv'
        self.key = uuid.uuid4().hex
        self.encoder = None
        self.frames = 0

    def __enter__(self):
        if self.marker.exists() or self.plugin.exists():
            raise FileExistsError('Use the private staged game directory with no active render')
        self.ready.unlink(missing_ok=True)
        self.done.unlink(missing_ok=True)
        shutil.copyfile(self.dll,self.plugin)
        try:
            self.marker.write_text(f'{self.key}\n{self.size[0]} {self.size[1]}\n',encoding='ascii')
        except BaseException:
            self.plugin.unlink()
            raise
        return self

    def __exit__(self, *_):
        if self.encoder and self.encoder.poll() is None:
            self.encoder.kill()
            self.encoder.wait(timeout=10)
        self.marker.unlink(missing_ok=True)
        self.plugin.unlink(missing_ok=True)
        self.ready.unlink(missing_ok=True)
        self.done.unlink(missing_ok=True)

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
        until = time.monotonic()+15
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


def video_clock(reference,replay,start,elapsed,frames):
    """Map replay frames onto the original take's audio clock by logic tick."""
    captured = clock_rows(replay)
    native = dict(clock_rows(reference))
    if len(captured)!=frames or len(native)<2 or not captured:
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
    points = [(0,0),*((i,moment(captured[i][0])) for i in range(120,frames,120)),(frames,elapsed)]
    def interpolation(first,last):
        if last==first+1:
            x,a = points[first]
            y,b = points[last]
            return f'({a:.3f}+(N-{x})*{(b-a)/(y-x):.8f})/1000/TB'
        middle = (first+last)//2
        return f'if(lt(N,{points[middle][0]}),{interpolation(first,middle)},{interpolation(middle,last)})'

    expression = interpolation(0,len(points)-1)
    return f"settb=1/60000,setpts='{expression}',fps=60"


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
    audit = json.loads(args.audio.with_suffix('.json').read_text('utf-8'))
    offset = tick_delta(start,audit['start_tick'])
    if offset<0 or duration(args.ffmpeg,args.audio)+.05<(offset+elapsed)/1000:
        raise ValueError('The original process audio does not cover the whole A1 run')
    lengths = []
    filters = [video_clock(audio_attempt,attempt,start,elapsed,frames)]
    subtitle_source = args.translation or args.game/'Data'/'subtitles.ini'
    if args.translation or subtitle_source.is_file():
        lengths = dialogue_intervals(audio_attempt/'CB-voice.tsv',token,start,elapsed,translation(subtitle_source))
        if not any('混沌分裂者' in text for _,_,text in lengths):
            raise ValueError('Missing Chinese subtitles for the original ending dialogue')
        write_ass(args.out/'A1.ass',lengths)
        filters.append('ass=A1.ass')
    pending = args.out/'A1.partial.mp4'
    output = args.out/('A1-preview.mp4' if args.draft else 'A1.mp4')
    command = [str(args.ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-y','-i',str(raw),
               '-ss',f'{offset/1000:.3f}','-i',str(args.audio),'-t',f'{elapsed/1000:.3f}',
               '-map','0:v:0','-map','1:a:0','-vf',','.join(filters),
               '-c:v','h264_nvenc','-preset','p3','-cq','17','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',
               '-movflags','+faststart',pending.name]
    subprocess.run(command,cwd=args.out,check=True)
    if abs(duration(args.ffmpeg,pending)-elapsed/1000)>.12:
        raise ValueError('The export duration differs from the native A1 clock')
    quality,_ = analyze(args.ffmpeg,pending,[],0,args.out/'preview.jpg')
    pending.replace(output)
    receipt = {'reference':str(args.reference),'rendered_replay':str(attempt),'clip':str(output),
               'audio_attempt':str(audio_attempt),
               'recorded_wall_ms':elapsed,'replay_wall_ms':proof['wall_ms'],'rendered_frames':frames,
               'verified_replay':True,'draft':args.draft,'dialogue_captions':len(lengths),'quality':quality}
    (args.out/'recording.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return receipt


def render(args):
    base = json.loads((args.reference/'reference-candidate.json').read_text('utf-8'))
    if base.get('ending')!='A1' or not base.get('one_life'):
        raise ValueError('A qualifying native one-life A1 take is required')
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
            run_replay(args.game,base['seed'],args.reference,path,False,background=True,render=capture)
            capture.complete()
        proof = json.loads((path/'result.json').read_text('utf-8'))
    return export(args,path,raw,capture.frames,proof)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('game','ffmpeg','dll','reference','audio','out'):
        parser.add_argument('--'+flag,required=True,type=lambda name:Path(name).resolve())
    parser.add_argument('--translation',type=lambda name:Path(name).resolve())
    parser.add_argument('--draft',action='store_true',help='Render a 1080p60 review copy before final 4K')
    print(json.dumps(render(parser.parse_args()),ensure_ascii=False,indent=2))
