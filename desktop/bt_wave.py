"""DualSense Bluetooth haptics only. 32 frames at 3000 Hz per 0x32 report.
Packet format: https://github.com/yyusvf/ds5-bt-haptics/blob/HEAD/DS5BtHaptics/Protocol.cs
"""
import ctypes as C
import math,struct,zlib,time
from pathlib import Path


def load_beep():
    try:
        data=Path(__file__).with_name('reverse-beep.opusframes').read_bytes()
    except OSError:return ()
    if len(data)!=64*200:return ()
    return tuple(data[i:i+200] for i in range(0,len(data),200))


BEEP=load_beep()


LED_STEP=.055
SWEEP=(1,3,6,12,24,16)
LED_PERIOD=LED_STEP*(len(SWEEP)+3)

def indicator_mask(direction,elapsed):
    # Two overlapping lights travel across the row, leaving a short dark gap.
    phase=int((elapsed%LED_PERIOD)/LED_STEP)
    if not direction or phase>=len(SWEEP):return 0
    return SWEEP[phase if direction>0 else -1-phase]

def directional(code):
    return isinstance(code,int) and 18000<=code<=34180 and code%200<=180

def encode(freq,turn):
    return 10000+200*int(freq)+90+round(max(-90,min(90,turn)))

def decode(code):
    return (code-10000)//200,code%200-90

def custom(freq,turn,shape):
    return 1000000+shape*100000+int(freq)*400+180+int(turn)

def unpack(code):
    shape,rem=divmod(code-1000000,100000)
    return rem//400,rem%400-180,shape

def special(code):
    if not isinstance(code,int) or code<1000000:return False
    freq,turn,shape=unpack(code)
    return 18<=freq<=200 and -180<=turn<=180 and 0<=shape<=53

def _harmonic(p,i):
    a=(.25,.42,.55,.68)[i%4]
    return math.sin(p)+a*math.sin(2*p+(3 if i<4 else 2)*math.pi/4)

def _balance(i):
    values=[_harmonic(math.tau*j/512,i) for j in range(512)]
    lo,hi=-1.,1.
    for _ in range(18):
        x=(lo+hi)/2
        if sum(math.tanh(3.2*(v-x)) for v in values)>0:lo=x
        else:hi=x
    return (lo+hi)/2

_centers=[_balance(i) for i in range(8)]

def form(p,shape):
    s=math.sin(p)
    if shape==0:return s
    if shape==1:return math.tanh(2.4*s)
    if shape==2:return math.tanh(5*s)
    if shape==3:return 1 if s>=0 else -1
    if shape<=11:
        # Harmonic excitation with a variable relative phase.
        return math.tanh(2.6*(s+.68*math.sin(2*p+(shape-4)*math.pi/4)))
    if shape==12:return math.tanh(3*(s+.55*math.sin(3*p)))
    if shape==13:return math.tanh(3*(s-.55*math.sin(3*p)))
    if shape==14:return math.tanh(3*(s+.65*math.sin(3*p+.5*math.pi)))
    u=(p/math.tau)%1
    if shape<=22:
        width=(.125,.19,.25,.375)[(shape-15)//2]
        sign=1 if shape%2 else -1
        return sign*(1 if u<width else -1 if u<2*width else 0)
    if shape<=24:
        return (1 if shape==23 else -1)*(1 if u<.25 else -1/3)
    if shape<=28:
        count=(2,2,3,3)[shape-25]
        return math.tanh(4*math.sin(count*p)) if u<(.5,.75,1/3,2/3)[shape-25] else 0.
    if shape<=30:return math.tanh(4*s)
    if shape<=40:
        width=.09+.01*(shape-31)
        return -1 if u<width else 1 if u<2*width else 0
    if shape>=46:
        i=shape-46
        return math.tanh(3.2*(_harmonic(p,i)-_centers[i]))
    # Vary the balance of a single impulse without introducing a DC offset.
    width=.125
    factor=(.55,.7,.85,1.2,1.4)[shape-41]
    return -min(1,factor) if u<width else min(1,1/factor) if u<(1+factor)*width else 0

def is_wave(code):
    return directional(code) or special(code) or (isinstance(code,int) and 1000<=code<=5200 and 30<=code%1000<=200)

class Wave:
    def __init__(self,classic):
        self.lib=lib=classic.dll
        lib.SDL_JoystickPath.argtypes=[C.c_void_p]
        lib.SDL_JoystickPath.restype=C.c_char_p
        path=lib.SDL_JoystickPath(classic.ptr)
        if not path or b'00001124-' not in path.lower():raise IOError('Bluetooth required')
        lib.SDL_hid_open_path.argtypes=[C.c_char_p,C.c_int]
        lib.SDL_hid_open_path.restype=C.c_void_p
        lib.SDL_hid_write.argtypes=[C.c_void_p,C.c_char_p,C.c_size_t]
        lib.SDL_hid_close.argtypes=[C.c_void_p]
        self.device=lib.SDL_hid_open_path(path,0)
        if not self.device:raise IOError('HID unavailable')
        self.counter=0
        self.sequence=0
        self.led=0
        self.direction=0
        self.blink_start=self.blink_until=0.
        self.sound=False
        self.beep_index=0
        self.audio_ready=False
        self.phase=0.
        self.due=0.
        self.active=False
        self.sent=0
        self.offset=0.

    def write(self,raw):
        raw=bytes([raw[0],(self.sequence%16)<<4])+raw[2:]
        packet=raw+struct.pack('<I',zlib.crc32(b'\xa2'+raw))
        if self.lib.SDL_hid_write(self.device,packet,len(packet))<0:raise IOError('HID write')
        self.sequence+=1

    def state(self,fields):
        raw=bytearray(74)
        raw[0],raw[2]=0x31,0x10
        for index,value in fields.items():raw[3+index]=value
        self.write(bytes(raw))

    def indicate(self,direction,now,enabled=True):
        if direction and enabled:
            if self.direction!=direction or now>=self.blink_until:self.blink_start=now
            self.direction=direction
            # Finish the current sweep even on a very short steering pulse.
            cycle=math.floor((now-self.blink_start)/LED_PERIOD)
            self.blink_until=self.blink_start+(cycle+1)*LED_PERIOD
        elif not enabled or now>=self.blink_until:self.direction=0
        mask=indicator_mask(self.direction,now-self.blink_start)
        if self.led!=mask:
            self.state({1:0x10,43:0x20|mask})
            self.led=mask

    def send(self,samples):
        k=self.counter%256
        if self.sound and BEEP:
            if not self.audio_ready:
                # Speaker volume and audio routing only. No microphone stream.
                self.state({0:0xa0,1:2,5:86,7:8,9:0})
                self.audio_ready=True
            # One 480-sample Opus packet shares each 32-sample haptic tick.
            raw=bytes((0x36,0,0x91,7,0xfe,48,48,48,48,48,k,0x92,64))
            raw+=samples+bytes((0x93,200))+BEEP[self.beep_index]
            self.beep_index=(self.beep_index+1)%len(BEEP)
            self.write(raw.ljust(394,b'\0'))
        else:
            self.beep_index=0
            self.write(bytes((0x32,0,0x91,4,0x66,48,48,k,0x92,64))+samples+bytes(64))
        self.counter+=1

    def play(self,code,l,r,now):
        if not self.active:
            self.phase=self.due=0.
            self.active=True
        if now<self.due:return
        phase=self.phase
        freq,turn=decode(code) if directional(code) else (code%1000,0)
        custom_wave=special(code)
        if custom_wave:freq,turn,shape=unpack(code)
        theta=-math.radians(turn)
        if self.due==0:self.offset=theta
        increment=(theta-self.offset)/32
        step=math.tau*freq/3000
        kind=code//1000
        buf=bytearray(64)
        for i in range(32):
            a=math.sin(phase)
            b=a
            if kind==2:b=-a
            if kind==3:b=math.cos(phase)
            if kind==4:b=-math.cos(phase)
            if kind==5:a=b=math.tanh(2.4*a)
            if custom_wave:
                self.offset+=increment
                a=form(phase*(2 if shape==29 else 1),shape)
                b=form(phase*(2 if shape==30 else 1)+self.offset,shape)
            elif kind>=10:
                # With a positive steering angle, the right channel lags the left.
                self.offset+=increment
                b=math.sin(phase+self.offset)
                shape=1-abs(turn)/90
                a+=shape*(math.tanh(2.4*a)-a)
                b+=shape*(math.tanh(2.4*b)-b)
            buf[2*i]=round(125*l*a)&255
            buf[2*i+1]=round(125*r*b)&255
            phase+=step
        self.send(bytes(buf))
        self.phase=phase%math.tau
        self.sent+=1
        self.due=max(self.due+32/3000,now+32/3000 if now-self.due>.018 else now+.001)

    def stop(self):
        self.sound=False
        self.beep_index=0
        if self.active:
            self.active=False
            self.send(bytes(64))
            self.send(bytes(64))

    def close(self):
        if self.device:
            try:
                self.stop()
                self.indicate(0,0,False)
            finally:
                self.lib.SDL_hid_close(self.device)
                self.device=None
