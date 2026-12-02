"""Private WGC client-window capture, actual OS cursor, WASAPI game process audio."""
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

from record_media import SMALL_W, SMALL_H, analyze, duration, export_clip, ffmpeg_for, frameprint, make_master, native_start, tick_delta, wcap_for
from verify_run import result

def winfunc(dll, name, result_type, *args):
    fn=getattr(dll,name)
    fn.argtypes=args
    fn.restype=result_type
    return fn


class Desktop:
    def __init__(self):
        from win_input import _user32
        self.u=_user32()
        self.clock=winfunc(ct.WinDLL('winmm'),'timeGetTime',wt.DWORD)
        self.find=winfunc(self.u,'FindWindowW',wt.HWND,wt.LPCWSTR,wt.LPCWSTR)
        self.post=winfunc(self.u,'PostMessageW',wt.BOOL,wt.HWND,wt.UINT,ct.c_size_t,ct.c_ssize_t)
        self.post_thread=winfunc(self.u,'PostThreadMessageW',wt.BOOL,wt.DWORD,wt.UINT,ct.c_size_t,ct.c_ssize_t)
        self.get_dc=winfunc(self.u,'GetDC',wt.HDC,wt.HWND)
        self.release=winfunc(self.u,'ReleaseDC',ct.c_int,wt.HWND,wt.HDC)
        g=ct.WinDLL('gdi32')
        self.create_dc=winfunc(g,'CreateCompatibleDC',wt.HDC,wt.HDC)
        self.delete_dc=winfunc(g,'DeleteDC',wt.BOOL,wt.HDC)
        self.select=winfunc(g,'SelectObject',wt.HANDLE,wt.HDC,wt.HANDLE)
        self.delete=winfunc(g,'DeleteObject',wt.BOOL,wt.HANDLE)
        self.stretch_mode=winfunc(g,'SetStretchBltMode',ct.c_int,wt.HDC,ct.c_int)
        self.blit=winfunc(g,'StretchBlt',wt.BOOL,wt.HDC,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.HDC,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.DWORD)
        self.dib=winfunc(g,'CreateDIBSection',wt.HANDLE,wt.HDC,ct.c_void_p,wt.UINT,ct.POINTER(ct.c_void_p),wt.HANDLE,wt.DWORD)
        self.flush=winfunc(g,'GdiFlush',wt.BOOL)

    def owner(self, hwnd):
        p=wt.DWORD()
        thread=self.u.GetWindowThreadProcessId(hwnd,ct.byref(p))
        return p.value,thread

    def size(self, hwnd):
        r=wt.RECT()
        if not self.u.GetClientRect(hwnd,ct.byref(r)):
            return 0,0
        return r.right-r.left,r.bottom-r.top

    def message(self, hwnd, msg, arg):
        # WGC calls a COM server and cannot do so inside a synchronous SendMessage.
        if not self.post(hwnd,msg,arg,0):
            raise RuntimeError('Could not send a command to the private recorder')

    def sample(self, hwnd):
        # The master always comes from Windows Graphics Capture. Read a tiny
        # reference image solely to align game time without putting a mark on screen.
        if self.u.GetForegroundWindow()!=hwnd:
            return None
        w,h=self.size(hwnd)
        if w<1 or h<1:
            return None
        import struct
        hdr=ct.create_string_buffer(struct.pack('<IiiHHIIiiII',40,SMALL_W,-SMALL_H,1,32,0,0,0,0,0,0))
        source=self.get_dc(hwnd)
        if not source:
            return None
        dc=bitmap=previous=None
        try:
            dc=self.create_dc(source)
            pixels=ct.c_void_p()
            bitmap=self.dib(source,hdr,0,ct.byref(pixels),None,0)
            if not (dc and bitmap and pixels.value):
                return None
            previous=self.select(dc,bitmap)
            self.stretch_mode(dc,4)
            before=self.clock()
            ok=self.blit(dc,0,0,SMALL_W,SMALL_H,source,0,0,w,h,0x00cc0020)
            self.flush()
            after=self.clock()
            if not ok or tick_delta(after,before)>80:
                return None
            bgra=ct.string_at(pixels,SMALL_W*SMALL_H*4)
            luma=bytes((54*r+183*g+19*b)//256 for b,g,r,_ in struct.iter_unpack('4B',bgra))
            if max(luma)-min(luma)<48:
                return None
            return (before+tick_delta(after,before)//2)&0xffffffff,frameprint(luma)
        finally:
            if dc and previous:
                self.select(dc,previous)
            if bitmap:
                self.delete(bitmap)
            if dc:
                self.delete_dc(dc)
            self.release(hwnd,source)


class Recorder:
    def __init__(self, attempt, game, seed, width, height):
        self.attempt=Path(attempt).resolve()
        self.game=Path(game).resolve()
        self.seed=seed
        self.width,self.height=width,height
        self.proc=self.app=self.desktop=None
        self.hwnd=self.thread_id=self.game_hwnd=None
        self.raw=None
        self.samples=[]
        self.stop_event=threading.Event()
        self.monitor=None
        self.started_tick=self.ready_tick=self.observed_start=self.end_request=None
        self.metadata={'backend':'Windows.Graphics.Capture + game-process WASAPI loopback','cursor':'native Windows',
                       'audio':'target process tree','master':None,'clip':None,'requested_seed':seed,'seed':None}

    def prepare(self):
        if os.name!='nt' or sys.getwindowsversion().build<19041:
            raise RuntimeError('Game-only audio capture needs Windows 10 2004 or newer (Windows 11 supported).')
        self.attempt.mkdir(parents=True,exist_ok=True)
        private=self.attempt/'capture-service'
        private.mkdir(exist_ok=True)
        tools_dir=self.game.parent/'capture-tools'
        binary=wcap_for(tools_dir)
        self.exe=ffmpeg_for(tools_dir)
        self.desktop=Desktop()
        if self.desktop.find('wcap_window_class',None):
            raise RuntimeError('A separate wcap recorder is already running. Its capture and configuration are in use.')
        if len(str(self.attempt))>220:
            raise ValueError('The Windows recording folder is too long for wcap; use a shorter work directory.')
        self.service=private/'wcap.exe'
        shutil.copyfile(binary,self.service)
        settings={'OutputFolder':self.attempt,'MouseCursor':1,'OnlyClientArea':1,'ShowRecordingBorder':0,
                  'IncludeSecondaryWindows':0,'KeepRoundedWindowCorners':0,'OpenFolder':0,'FragmentedOutput':1,
                  'CaptureAudio':1,'ApplicationLocalAudio':1,'AudioChannels':2,'AudioSamplerate':48000,'AudioBitrate':192,
                  'VideoMaxWidth':self.width,'VideoMaxHeight':self.height,'VideoMaxFramerate':60,'VideoBitrate':14000,
                  'ShortcutMonitor':0,'ShortcutWindow':0,'ShortcutRect':0,'HardwareEncoder':1}
        def start_service():
            text='[wcap]\r\n'+''.join(f'{key}={value}\r\n' for key,value in settings.items())
            self.service.with_suffix('.ini').write_bytes(text.encode('utf-16'))
            self.proc=subprocess.Popen([str(self.service)],cwd=private,creationflags=subprocess.CREATE_NO_WINDOW)
            deadline=time.monotonic()+15
            while time.monotonic()<deadline and self.proc.poll() is None:
                wnd=self.desktop.find('wcap_window_class',None)
                if wnd and self.desktop.owner(wnd)[0]==self.proc.pid:
                    self.hwnd=wnd
                    self.thread_id=self.desktop.owner(wnd)[1]
                    return
                time.sleep(.04)
            raise RuntimeError('Windows Graphics Capture failed to initialize')
        self.start_service=start_service
        self.settings=settings
        try:
            start_service()
        except BaseException:
            self._close_service()
            raise

    def _close_service(self, timeout=3):
        if self.proc and self.proc.poll() is None:
            if self.thread_id:
                self.desktop.post_thread(self.thread_id,0x0012,0,0)  # quit the private tray message pump
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait(timeout=4)
        self.hwnd=self.thread_id=None

    def _monitor(self):
        while not self.stop_event.wait(.15):
            if self.observed_start is None:
                try:
                    if any(line.startswith('start\t0\t'+self.seed+'\t') for line in (self.game/'CB-race.tsv').read_text('ascii').splitlines()):
                        self.observed_start=self.desktop.clock()
                except (OSError,UnicodeError):
                    pass
            image=self.desktop.sample(self.game_hwnd)
            if image:
                self.samples.append(image)

    def attach(self, process, timeout=120):
        self.app=process
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline and process.poll() is None:
            hwnd=self.desktop.u.GetForegroundWindow()
            if hwnd and self.desktop.owner(hwnd)[0]==process.pid:
                title=ct.create_unicode_buffer(512)
                self.desktop.u.GetWindowTextW(hwnd,title,len(title))
                w,h=self.desktop.size(hwnd)
                if 'scp - containment breach' in title.value.casefold() and w>=self.width*.85 and h>=self.height*.85 and abs(w/h-self.width/self.height)<.05:
                    self.game_hwnd=hwnd
                    break
            time.sleep(.04)
        if self.game_hwnd is None:
            raise RuntimeError('Could not find the foreground game client before recording')
        for hardware in (1,0):
            if not hardware:
                self._close_service()
                self.settings['HardwareEncoder']=0
                self.start_service()
            if self.desktop.u.GetForegroundWindow()!=self.game_hwnd:
                raise RuntimeError('Game lost focus before capture began')
            before=set(self.attempt.glob('*.mp4'))
            self.started_tick=self.desktop.clock()
            self.desktop.message(self.hwnd,0x0312,1) # private window-capture command
            until=time.monotonic()+8
            while time.monotonic()<until:
                if self.desktop.u.GetForegroundWindow()!=self.game_hwnd:
                    self.desktop.message(self.hwnd,0x0402,0)
                    raise RuntimeError('Focus changed while selecting the capture window')
                created=sorted(set(self.attempt.glob('*.mp4'))-before)
                if created and created[0].stat().st_size>0:
                    self.ready_tick=self.desktop.clock()
                    self.raw=created[0]
                    self.metadata['hardware_encoder']=bool(hardware)
                    self.monitor=threading.Thread(target=self._monitor,daemon=True,name='capture-frame-alignment')
                    self.monitor.start()
                    return
                time.sleep(.08)
            self.desktop.message(self.hwnd,0x0402,0)
        raise RuntimeError('Window/audio capture failed using both GPU and software H.264 encoders')

    def finish(self, verified_ms=None, archived_proof=None):
        """Always preserve the raw capture; recording failure never rewrites the gameplay result."""
        try:
            elapsed=None
            evidence_dir=self.game
            if verified_ms is not None:
                _,elapsed=result(self.game/'CB-race.tsv',self.seed)
                if elapsed!=verified_ms:
                    raise ValueError('Supplied duration disagrees with the native race log')
            if self.raw is None:
                raise RuntimeError('No active game recording')
            self.metadata['fragmented_capture']=self.raw.name
            self.end_request=self.desktop.clock()
            self.desktop.message(self.hwnd,0x0402,0)
            self._close_service(timeout=30)
            self.stop_event.set()
            if self.monitor:
                self.monitor.join(2)
            master=self.attempt/'full.mkv'
            make_master(self.exe,self.raw,master)
            self.metadata['master']=master.name
            self.metadata['master_seconds']=seconds=duration(self.exe,master)
            if archived_proof:
                proof = archived_proof()
                if proof is not None:
                    evidence_dir, elapsed, receipt = proof
                    self.metadata.update(seed=receipt['seed'],run_token=receipt['run_token'],
                                         strategy=receipt.get('strategy','standard'),
                                         verified_replay=bool(receipt.get('verified_replay')))
                    if receipt.get('native_008_absent') is True:
                        self.metadata['native_008_absent']=True
            # MP4 sample timestamps start at zero. The last emitted media timestamp
            # approximates the stop command. Real image matches refine this estimate.
            approx=(self.end_request-round(seconds*1000))&0xffffffff
            if elapsed is None:
                self.metadata['outcome']='unverified attempt'
                from record_media import command
                command(self.exe,['-loglevel','error','-y','-ss',f'{max(0,seconds-1.5):.3f}','-i',master,'-frames:v','1','-vf','scale=out_range=full','-pix_fmt','yuvj420p','-threads','1',self.attempt/'preview.jpg'])
                if (self.attempt/'preview.jpg').is_file():
                    self.metadata['preview']='preview.jpg'
            else:
                checks,match=analyze(self.exe,master,self.samples,approx,required=False)
                self.metadata['master_quality']=checks
                if match:
                    origin,alignment=match
                else:
                    origin,alignment=approx,{'method':'estimated from capture stop and media duration','frame_exact':False}
                    lag=tick_delta(origin,self.ready_tick)
                    alignment['estimated_origin_minus_capture_command_return_ms']=lag
                    if tick_delta(origin,self.started_tick)<-200 or lag>1100:
                        self.metadata['alignment']=alignment
                        raise ValueError('Capture start and end clocks disagree; full recording is preserved without a guessed crop')
                start=native_start(evidence_dir,self.seed,elapsed)
                if start is None:
                    start=self.observed_start
                    alignment['race_start']='observed from file polling'
                else:
                    alignment['race_start']='native winmm clock'
                if start is None:
                    raise ValueError('Missing race-start alignment; full recording is available')
                offset=tick_delta(start,origin)
                alignment['native_duration_ms']=elapsed
                alignment['start_offset_ms']=offset
                self.metadata['alignment']=alignment
                output=self.attempt/'A1.mp4'
                pending=self.attempt/'interval-check.mp4'
                export_clip(self.exe,master,pending,offset,elapsed)
                clip_checks,_=analyze(self.exe,pending,[],0,self.attempt/'preview.jpg')
                self.metadata['clip_quality']=clip_checks
                pending.replace(output)
                self.metadata.update(clip=output.name,preview='preview.jpg',outcome='verified A1',under_8_minutes=elapsed<480000)
            # Only the private intermediate is removed after both streams have been remuxed.
            self.raw.unlink(missing_ok=True)
            self.metadata.pop('fragmented_capture',None)
        except Exception as error:
            self.metadata['error']=str(error)
        finally:
            self.stop_event.set()
            if self.monitor:
                self.monitor.join(2)
            if self.hwnd and self.proc and self.proc.poll() is None:
                try:
                    self.desktop.message(self.hwnd,0x0402,0)
                except RuntimeError:
                    pass
            self._close_service()
            self.attempt.mkdir(parents=True,exist_ok=True)
            (self.attempt/'recording.json').write_text(json.dumps(self.metadata,ensure_ascii=False,indent=2)+'\n','utf-8')
        return self.metadata
