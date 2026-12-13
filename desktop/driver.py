"""DualSense Drive. Local DirectShow capture and DualSense haptics."""
import os
for key in ('SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS','SDL_JOYSTICK_HIDAPI_PS5','SDL_JOYSTICK_HIDAPI_PS5_RUMBLE',
            'SDL_JOYSTICK_ENHANCED_REPORTS','PYGAME_HIDE_SUPPORT_PROMPT'):
    os.environ[key]='1'
import base64, ctypes, time, threading
import cv2 as cv
import numpy as np
import pygame
import pythoncom
from pygrabber.dshow_graph import FilterGraph

CAMERAS = ('Kinect normalna jakosc','Kinect srednia jakosc','Kinect najwyzsza jakosc','Iriun Webcam')
cv.setNumThreads(2)

from vision import Scene,possible_grip
from iriun import native,desk_frame,DESK_CROP,VIEW_SIZE
from pose import Tracker
from imu import Imu
from bt_wave import Wave,is_wave,LED_PERIOD
from reverse import STEPS
from diagnostics import record_failure

class Camera(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.done=threading.Event()
        self.target=(None,0)
        self.pick=None
        self.latest=None
        self.note=''
        self.api=None
        self.lock=threading.Lock()
        self.config=(0,None,0)
        self.crop=DESK_CROP
        self.epoch=0

    def select(self,quality):
        with self.lock:
            self.latest=None
            self.pick=None
            self.target=(quality,self.target[1]+1)

    def run(self):
        pythoncom.CoInitialize()
        try:
            while not self.done.is_set():
                request=self.target
                quality=request[0]
                if quality is None:
                    self.done.wait(.08)
                    continue
                cap=None
                try:
                    if quality==3:cap=native()
                    else:
                        names=FilterGraph().get_input_devices()
                        idx=[x.casefold() for x in names].index(CAMERAS[quality].casefold())
                        cap=cv.VideoCapture(idx,cv.CAP_DSHOW)
                    if not cap.isOpened():
                        raise IOError()
                    tr=Tracker()
                    self.epoch+=1
                    scene=Scene()
                    previous_shape=None
                    initial_frame=None
                    start=time.perf_counter()
                    count=fps=0
                    while request==self.target and not self.done.is_set():
                        ok,frame=cap.read()
                        stamp=time.perf_counter()
                        if not ok or frame is None: raise IOError()
                        raw_h,raw_w=frame.shape[:2]
                        preview=frame
                        if quality>=3:
                            if previous_shape and previous_shape!=frame.shape:raise IOError('Zmienił się kadr Iriun')
                            previous_shape=frame.shape
                            frame,preview=desk_frame(frame,self.crop)
                            raw_w,raw_h=VIEW_SIZE
                            if frame.size==0 or frame[::4,::4].std()<4:
                                raise IOError('Iriun · czekam na obraz z telefonu')
                        with self.lock:
                            if request!=self.target: break
                            pick,self.pick=self.pick,None
                        observation=None
                        if quality>=3:
                            observation=scene.update(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),self.config,stamp,raw_w)
                            if observation['pad']:
                                observation['pad']['hands']=possible_grip(frame,observation['pad'])
                            if stamp-observation['changed']>.55:raise IOError('Iriun · obraz zatrzymany')
                            if initial_frame is None:initial_frame=stamp
                            if observation['changed']<=initial_frame:continue
                            observation['epoch']=self.epoch
                            pos=tr.observe(scene.prev,observation['pad'],pick)
                        else:
                            pos=tr.update(frame,pick)
                        count+=1
                        now=time.perf_counter()
                        if now-start>=1:
                            fps=round(count/(now-start))
                            count=0
                            start=now
                        h,w=frame.shape[:2]
                        pose=tr.metrics(w,h,self.api.view if self.api else (-1,-1))
                        if self.api:self.api.record(pose,now,w,h)
                        ok,buf=cv.imencode('.jpg',preview,[cv.IMWRITE_JPEG_QUALITY,92])
                        if ok:
                            self.latest=(request,stamp,base64.b64encode(buf).decode('ascii'),w,h,fps,pos,pose,observation,scene.prev)
                except Exception as exc:
                    self.note=str(exc) if isinstance(exc,IOError) and str(exc) else 'Brak obrazu · '+CAMERAS[quality]
                    if request==self.target:
                        self.latest=(request,time.perf_counter(),'',0,0,0,None)
                        for _ in range(35):
                            if self.done.wait(.08) or self.target!=request: break
                finally:
                    if cap is not None: cap.release()
        finally:
            pythoncom.CoUninitialize()

PROFILES=(20,21,6,22,10,23,0)

class ClassicOutput:
    """Standard DS5 compatible-vibration report. SDL supplies transport and CRC."""
    def __init__(self,j):
        self.dll=ctypes.CDLL(os.path.join(os.path.dirname(pygame.__file__),'SDL2.dll'))
        self.dll.SDL_JoystickFromInstanceID.restype=ctypes.c_void_p
        self.ptr=self.dll.SDL_JoystickFromInstanceID(j.get_instance_id())
        self.send=self.dll.SDL_JoystickSendEffect
        self.send.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int]
        self.send.restype=ctypes.c_int
        if not self.ptr: raise IOError()

    def write(self,l,r):
        packet=bytes([0x03,0,round(r*255),round(l*255)])+bytes(43)
        if self.send(self.ptr,packet,len(packet))!=0:
            raise IOError()

def pattern(mode,t,l,r):
    """Envelope only. No overdrive. t is measured from the first drive command."""
    if mode==99:
        mode=PROFILES[int(t/1.65)%len(PROFILES)]
        t=t%1.65
    if mode==20:
        # Alternate both sides. A one-sided command stays on that side.
        phase=(t*4)%1
        a,b=phase<.44,.50<=phase<.94
    elif mode==21:
        # Brief kick on both sides followed by a left-dominant push.
        phase=(t*3)%1
        a,b=phase<.76,phase<.36
    elif mode==22:
        phase=(t*3)%1
        a,b=phase<.36,phase<.76
    elif mode==23:
        phase=(t*8)%1
        a,b=phase<.48,phase>=.5
    elif mode in (3,6,10):
        a=b=(t*mode)%1<.63
    else:
        a=b=True
    return mode,l if a else 0.,r if b else 0.

class Drive(threading.Thread):
    # Manual commands and the native parking timer both have a short lease.
    def __init__(self):
        super().__init__(daemon=True)
        self.done=threading.Event()
        self.cmd=(0.,0.,0.,0)
        self.info=(False,'','Szukam pada…')
        self.pair=None
        self.playing=None
        self.classic=None
        self.imu=None
        self.imu_retry=0.
        self.imu_since=0.
        self.wave=None
        self.input_until=0
        self.turn=0
        self.indicators=False
        self.reverse_sound=False
        self.demo=0.
        self.demo_due=0.
        self.demo_frames=0

    def stop(self):
        self.cmd=(0.,0.,0.,0)
        self.turn=0

    def set(self,left,right,hz,turn=0):
        self.demo=0.
        self.turn=turn
        self.cmd=(time.perf_counter(),max(0.,min(1.,left)),max(0.,min(1.,right)),hz if hz in (*PROFILES,3,99,40,41,42) or is_wave(hz) else 0)

    def signals(self,now,running,mode):
        wave=self.wave
        turn=self.turn if running else 0
        if self.demo and not running:
            elapsed=now-self.demo
            start=2*LED_PERIOD if self.indicators else 0.
            if elapsed<start:turn=-1 if elapsed<LED_PERIOD else 1
            elif self.reverse_sound and elapsed<start+.36:
                if now>=self.demo_due:
                    wave.sound=True
                    wave.send(bytes(64))
                    self.demo_due=now+32/3000
                    self.demo_frames+=1
            else:self.demo=0.
        if not self.demo and self.demo_frames:
            self.demo_frames=0
            wave.sound=False
            wave.send(bytes(64))
        wave.indicate(turn,now,self.indicators)
        wave.sound=bool(self.reverse_sound and running and mode in STEPS)

    def find(self):
        for i in range(pygame.joystick.get_count()):
            j=pygame.joystick.Joystick(i)
            guid=j.get_guid().lower()
            if guid[8:12]!='4c05' or guid[16:20] not in ('e60c','f20d'):
                continue
            if j.rumble(0,0,25):
                self.stop()
                self.pair=j
                try:self.classic=ClassicOutput(j)
                except Exception:self.classic=None
                try:
                    self.imu=Imu(i)
                    self.imu_since=time.perf_counter()
                except Exception as exc:
                    self.imu=None
                    self.imu_retry=time.perf_counter()+2.
                    record_failure('IMU',exc)
                try:self.wave=Wave(self.classic)
                except Exception:self.wave=None
                self.info=(True,j.get_power_level(),'Bluetooth' if guid.startswith('05') or guid.endswith('6800') else 'HID')
                return
        self.info=(False,'','Połącz DualSense')

    def run(self):
        try:
            pygame.display.init()
            pygame.joystick.init()
            retry=refresh=sent=0
            active=False
            last=None
            while not self.done.wait(.0015 if self.wave and (self.wave.active or self.demo) else .004 if self.imu else .012):
                try:
                    now=time.perf_counter()
                    for event in pygame.event.get():
                        if event.type==pygame.JOYDEVICEREMOVED and self.pair and self.pair.get_instance_id()==event.instance_id:
                            self.drop()
                    if self.pair is None:
                        active=False
                        if now>=retry:
                            retry=now+1.4
                            self.find()
                        continue
                    if now>=refresh:
                        self.info=(True,self.pair.get_power_level(),self.info[2])
                        refresh=now+1
                    if (any(self.pair.get_button(i) for i in range(self.pair.get_numbuttons()))
                        or any(abs(self.pair.get_axis(i))>.25 for i in range(min(4,self.pair.get_numaxes())))
                        or any(self.pair.get_axis(i)>-.7 for i in range(4,min(6,self.pair.get_numaxes())))
                        or any(self.pair.get_hat(i)!=(0,0) for i in range(self.pair.get_numhats()))):
                        self.input_until=now+.25
                    ts,l,r,hz=self.cmd
                    if self.wave:self.signals(now,now-ts<=.16 and (l or r),hz)
                    running=bool(now-ts<=.16 and (l or r))
                    if self.imu is None and not running and now>=self.imu_retry:
                        self.imu_retry=now+3.
                        for idx in range(pygame.joystick.get_count()):
                            if pygame.joystick.Joystick(idx).get_instance_id()==self.pair.get_instance_id():
                                try:
                                    self.imu=Imu(idx)
                                    self.imu_since=time.perf_counter()
                                except Exception as exc:record_failure('IMU reconnect',exc)
                                break
                    if self.imu:
                        try:
                            self.imu.poll(now,running)
                            last_packet=self.imu.packet[0] if self.imu.packet else self.imu_since
                            if now-last_packet>1.5:raise TimeoutError('IMU')
                        except Exception as exc:
                            self.stop()
                            record_failure('IMU poll',exc)
                            self.imu.close()
                            self.imu=None
                            self.imu_retry=now+1.
                            continue
                    if now-ts>.16 or not (l or r):
                        if active:
                            if self.wave:self.wave.stop()
                            if self.playing in (40,41,42) and self.classic:
                                self.classic.write(0,0)
                            self.pair.stop_rumble()
                            active=False
                            self.playing=None
                        continue
                    if not active or hz!=prev:
                        if active and not (is_wave(prev) and is_wave(hz)):
                            if self.wave:self.wave.stop()
                            self.pair.stop_rumble()
                        start=now
                        sent=0
                        prev=hz
                    if is_wave(hz):
                        if self.wave:
                            self.wave.play(hz,l,r,now)
                            self.playing=hz
                            active=True
                        continue
                    mode,x,y=pattern(hz,now-start,l,r)
                    if hz==41:
                        phase=((now-start)*5)%1
                        x=l if phase<.88 else 0.
                        y=r if (phase+.5)%1<.88 else 0.
                    if hz==42:
                        # Repeated starts with the right side held through the pause.
                        phase=(now-start)%.39
                        x=l if phase<.33 else 0.
                        y=r
                    if not active or (x,y)!=last or now-sent>=.045:
                        # Arm SDL's timed stop before sending a custom report.
                        if not self.pair.rumble(x,y,115):
                            raise IOError()
                        if hz in (40,41,42) and self.classic:
                            self.classic.write(x,y)
                        sent=now
                        last=(x,y)
                        self.playing=mode
                    active=True
                except Exception as exc:
                    self.drop()
                    active=False
                    self.info=(False,'','Błąd połączenia · ponawiam')
                    record_failure('napęd',exc)
                    self.done.wait(.35)
        finally:
            self.drop()
            if pygame.joystick.get_init():
                ctypes.CDLL(os.path.join(os.path.dirname(pygame.__file__),'SDL2.dll')).SDL_QuitSubSystem(0x2000)
            pygame.joystick.quit()
            pygame.display.quit()

    def drop(self):
        self.stop()
        self.demo=0.
        self.demo_frames=0
        if self.wave:
            try:self.wave.close()
            except Exception:pass
        self.wave=None
        if self.imu:
            try:self.imu.close()
            except Exception as exc:record_failure('IMU close',exc)
        self.imu=None
        self.playing=None
        self.info=(False,'','Połącz DualSense')
        if self.pair:
            try: self.pair.stop_rumble()
            except Exception: pass
        self.pair=None
        self.classic=None


