"""Decode and validate a captured run, and export a frame-trimmed viewing copy."""
import hashlib
import json
from array import array
from math import ceil, log10, sqrt
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile
import urllib.request
import zipfile


WHEEL_URL = ('https://files.pythonhosted.org/packages/2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/'
             'imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl')
WHEEL_SHA = '02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a'
FFMPEG_SHA = '2ce797a0f88d7f067180338fb227f7b1928ea727bd9a4d7a1d022f7c52af71a3'
WCAP_URL = 'https://raw.githubusercontent.com/wiki/mmozeiko/wcap/wcap-x64.exe'
WCAP_SHA = '4bd124febf537f0f569bd5cb7486ddbb9e664b509f39e421e6949767829b6be6'
SMALL_W, SMALL_H, SAMPLE_RATE = 32, 18, 30


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def wcap_for(directory):
    bundled = Path(__file__).resolve().parent / 'capture' / 'wcap-x64.exe'
    cached = directory / 'wcap-x64.exe'
    for existing in (bundled, cached):
        if existing.is_file() and digest(existing) == WCAP_SHA:
            return existing
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        partial = Path(temporary) / cached.name
        with urllib.request.urlopen(WCAP_URL, timeout=90) as source, partial.open('wb') as dest:
            shutil.copyfileobj(source, dest)
        if digest(partial) != WCAP_SHA:
            raise ValueError('Downloaded wcap does not match the pinned Windows recorder')
        partial.replace(cached)
    return cached


def ffmpeg_for(directory):
    bundled = Path(__file__).resolve().parent/'capture'/'ffmpeg.exe'
    if bundled.is_file():
        if digest(bundled) != FFMPEG_SHA:
            raise ValueError('Bundled FFmpeg checksum mismatch')
        return bundled
    directory.mkdir(parents=True, exist_ok=True)
    exe = directory / 'ffmpeg.exe'
    if exe.exists() and digest(exe) == FFMPEG_SHA:
        return exe
    print('Preparing portable FFmpeg for video export (31 MB)...', flush=True)
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        temp = Path(temporary)
        with urllib.request.urlopen(WHEEL_URL, timeout=120) as source, (temp/'export.whl').open('wb') as dest:
            shutil.copyfileobj(source, dest)
        if digest(temp/'export.whl') != WHEEL_SHA:
            raise ValueError('FFmpeg download checksum mismatch')
        with zipfile.ZipFile(temp/'export.whl') as z, z.open('imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe') as src, (temp/'codec.exe').open('wb') as out:
            shutil.copyfileobj(src, out)
        if digest(temp/'codec.exe') != FFMPEG_SHA:
            raise ValueError('FFmpeg binary checksum mismatch')
        (temp/'codec.exe').replace(exe)
    return exe


def tick_delta(a, b):
    return ((int(a)-int(b)+(1 << 31)) % (1 << 32)) - (1 << 31)


def native_start(game, seed, duration_ms):
    try:
        lines = (game/'CB-clock.tsv').read_text('ascii').splitlines()
        data = [line.split('\t') for line in lines[1:]]
        if len(data) == 2 and [r[:2] for r in data] == [['start',seed],['finish',seed]]:
            start, finish = int(data[0][2]), int(data[1][2])
            if abs(tick_delta(finish,start)-duration_ms) <= 2:
                return start & 0xffffffff
    except (OSError, ValueError, IndexError):
        pass
    return None


def command(exe, args, check=True):
    p = subprocess.run([str(exe), '-hide_banner','-nostdin',*map(str,args)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if check and p.returncode:
        raise RuntimeError(p.stderr.decode('utf-8','replace')[-1500:])
    return p


def duration(exe, video):
    data = command(exe, ['-i',video], False).stderr.decode('utf-8','replace')
    m = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)',data)
    if not m:
        raise ValueError('Media duration unavailable')
    return 3600*int(m[1])+60*int(m[2])+float(m[3])


def frameprint(frame):
    # Low-frequency image detail survives different GPU resize filters and YUV conversion.
    mean = sum(frame)//len(frame)
    bits = int.from_bytes(bytes(p>mean for p in frame),'little')
    return bits, mean


def compare_origin(frames, samples, approx_origin):
    """Match timestamped game-client pixels to raw capture, without drawing markers."""
    if not samples:
        return None
    # Spread out examples so a repeated picture or one animated button cannot establish the clock.
    count = min(len(samples), 70)
    examples = [samples[round(i*(len(samples)-1)/max(1,count-1))] for i in range(count)]
    offsets = []
    for tick, ref in examples:
        predicted = tick_delta(tick,approx_origin)*SAMPLE_RATE/1000
        if predicted < 0 or predicted > len(frames):
            continue
        raw, level = ref
        distances = []
        for j in range(max(0,round(predicted)-75), min(len(frames),round(predicted)+76)):
            bits, mean = frames[j]
            distances.append(((bits^raw).bit_count()+abs(mean-level)*2,j))
        if not distances:
            continue
        cost, match = min(distances)
        second = min((d for d,j in distances if abs(j-match)>=4), default=10000)
        if cost>40 or second-cost<10:
            continue
        offsets.append((tick_delta(tick,approx_origin)-1000*match/SAMPLE_RATE,tick))
    if len(offsets)<3:
        return None
    # Use the densest agreement interval to reject slow refresh and stale desktop reads.
    ordered=sorted(offsets)
    group=max(([v for v in ordered if abs(v[0]-x[0])<=65] for x in ordered), key=len)
    if len(group)<3 or max(tick_delta(t,group[0][1]) for _,t in group)-min(tick_delta(t,group[0][1]) for _,t in group)<1300:
        return None
    center=statistics.median(x for x,_ in group)
    return ((approx_origin+round(center))&0xffffffff,
            {'method':'matched game-client frames','matches':len(group),'sample_fps':SAMPLE_RATE,
             'match_spread_ms':round(max(x for x,_ in group)-min(x for x,_ in group),1)})


def analyze(exe, master, samples, approx_origin, preview=None, required=True):
    args=['-loglevel','error','-i',master,'-an','-vf',f'fps={SAMPLE_RATE},scale={SMALL_W}:{SMALL_H}:flags=area,format=gray',
          '-f','rawvideo','-pix_fmt','gray','-threads','1','pipe:1']
    raw=command(exe,args).stdout
    stride=SMALL_W*SMALL_H
    size=len(raw)//stride
    if not size:
        raise ValueError('No decoded video frames')
    frames=[]
    varied=0
    shots=[]
    for n in range(size):
        img=raw[n*stride:(n+1)*stride]
        fp=frameprint(img)
        frames.append(fp)
        if max(img)-min(img)>38 and 5<fp[1]<246:
            varied+=1
            if not shots or n-shots[-1]>SAMPLE_RATE*2:
                shots.append(n)
    bins=min(8,max(1,size//SAMPLE_RATE))
    moving=[0]*bins
    for i in range(8,size,8):
        previous,now=frames[i-8],frames[i]
        if (previous[0]^now[0]).bit_count()>=8 or abs(previous[1]-now[1])>=6:
            moving[min(bins-1,i*bins//size)]+=1
    # Decode exactly these audio samples. App-sound presence must span the
    # timeline, so a loud click in front of otherwise silent footage fails.
    audio=command(exe,['-loglevel','error','-i',master,'-map','0:a:0','-vn','-ar','2000','-ac','1','-f','s16le','pipe:1']).stdout
    pcm=array('h');pcm.frombytes(audio)
    if not pcm:
        raise ValueError('No decoded game audio in the recording')
    max_amplitude=max(abs(x) for x in pcm)
    energy=sum(x*x for x in pcm)
    mean_db=20*log10(max(1,sqrt(energy/len(pcm)))/32768)
    peak_db=20*log10(max(1,max_amplitude)/32768)
    intervals=[pcm[i*len(pcm)//bins:(i+1)*len(pcm)//bins] for i in range(bins)]
    audible=sum(bool(block) and sum(x*x for x in block)/len(block)>16 for block in intervals)
    info={'decoded_samples_30fps':size,'contrasting_samples':varied,'motion_intervals':sum(bool(v) for v in moving),
          'intervals_tested':bins,'audible_intervals':audible,'audio_peak_dbfs':round(peak_db,2),'audio_mean_dbfs':round(mean_db,2)}
    if shots and preview is not None:
        selected=shots[min(len(shots)-1,max(0,len(shots)//2))]/SAMPLE_RATE
        command(exe,['-loglevel','error','-y','-ss',f'{selected:.3f}','-i',master,'-frames:v','1','-vf','scale=out_range=full','-pix_fmt','yuvj420p','-threads','1',preview])
    if required and (varied<min(20,ceil(size*.45)) or sum(bool(v) for v in moving)<ceil(bins/2)):
        raise ValueError('Too little moving, visibly contrasting footage across the recording')
    if required and (peak_db < -66 or mean_db < -85 or audible<ceil(bins/2)):
        raise ValueError('Missing or silent game audio across the recording')
    return info,compare_origin(frames,samples,approx_origin)


def make_master(exe, source, output):
    temp=output.with_suffix('.partial.mkv')
    command(exe,['-loglevel','error','-y','-i',source,'-map','0:v:0','-map','0:a:0','-c','copy',temp])
    temp.replace(output)


def export_clip(exe, master, output, offset_ms, elapsed_ms):
    temp=output.with_suffix('.partial.mp4')
    if offset_ms<0 or elapsed_ms<=0:
        raise ValueError('Recording does not cover the race start')
    if duration(exe,master)+.05<(offset_ms+elapsed_ms)/1000:
        raise ValueError('Recording does not cover the race finish')
    command(exe,['-loglevel','error','-y','-ss',f'{offset_ms/1000:.3f}','-i',master,'-t',f'{elapsed_ms/1000:.3f}',
                 '-map','0:v:0','-map','0:a:0','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',
                 '-fps_mode','vfr','-c:a','aac','-b:a','192k','-movflags','+faststart',temp])
    if abs(duration(exe,temp)-elapsed_ms/1000)>.12:
        raise ValueError('Export duration diverges from the native race clock')
    temp.replace(output)
