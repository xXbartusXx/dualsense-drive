"""Forward-only anti-stall control. Distances are measured along the pad axis."""
import math
from bt_wave import custom,decode,directional,encode

# Local calibration runs, using the existing BT synthesizer and power limit.
PROFILES=(
    ('Precyzyjny',61,12,49),
    ('Harmoniczny 62',62,12,49),
    ('Harmoniczny',61,12,48),
    ('Naprzemienny',60,0,'alternate'),
    ('Prostokąt',62,21,3),
    ('Równoległy',60,0,3),
    ('Harmoniczny II',61,12,46),
    ('Kierunkowy',62,21,None),
)


class Forward:
    def __init__(self):
        self.reset()

    def reset(self):
        self.start=None
        self.trial=None
        self.index=0
        self.misses=0
        self.note=''
        self.failed=False
        self.stalled=False
        self.active_time=0.
        self.last_tick=None
        self.scores={}
        self.locked=False

    def anchor(self,now,pad):
        self.start=(now,pad['x'],pad['y'],math.radians(pad['a']))

    def apply(self,mode,pad,now,*,straight=False,pose=None,fast=False):
        if not pad or not directional(mode):
            self.reset()
            return mode
        hz,turn=decode(mode)
        # A manual heading correction can briefly reach full steering. Keep the
        # trial running while W is still held; actual A/D commands bypass it.
        if hz!=62 or (not straight and not -24<=turn<=56):
            self.reset()
            return mode
        if self.failed:return
        if self.last_tick is not None and 0<now-self.last_tick<.13:
            self.active_time+=now-self.last_tick
        self.last_tick=now
        if self.start is None:
            self.anchor(now,pad)
            self.trial=self.start
        t,x,y,a=self.start
        dx,dy=pad['x']-x,pad['y']-y
        progress=dx*math.cos(a)+dy*math.sin(a)
        side=dy*math.cos(a)-dx*math.sin(a)
        if progress < -1.35 or abs(side)>max(3.,abs(progress)*1.5):
            self.note='STOP · znoszenie'
            self.failed=True
            return
        # A low reading after startup means the command is not exciting
        # the pad. High vibration alone never counts as forward motion.
        quiet=(pose is not None and pose.get('calibrated') and
               pose.get('vibration_rms',1.)<.30 and self.active_time>.32)
        if now-t>=(.48 if quiet else .64 if straight and fast else .78 if straight else 1.05):
            # A slow pad may advance less than a pixel per rhythm. Keep
            # the accumulated forward travel across rhythm changes.
            _,tx,ty,ta=self.trial
            total=(pad['x']-tx)*math.cos(ta)+(pad['y']-ty)*math.sin(ta)
            threshold=max(.47,.011*pad['r'])
            if straight and self.index<3:
                # Score actual translation, not motor power. Discount drift
                # and the starting delay before the camera sees the movement.
                elapsed=max(.30,now-t-(.17 if not self.scores else 0))
                self.scores[self.index]=(progress-1.6*abs(side))/elapsed
            if total<threshold:
                self.misses+=1
                self.active_time=0.
                if self.misses>=len(PROFILES):
                    self.note=f'STOP · brak przesuwu po {len(PROFILES)} rytmach'
                    self.stalled=True
                    self.failed=True
                    return
                self.index=(self.index+1)%len(PROFILES)
            elif straight and self.index<3 and not self.locked and (
                    self.scores[self.index]<(2.9 if fast else 1.8) or len(self.scores)>1):
                # Compare up to three measured profiles, then keep the best
                # for this key press until a real stall invalidates it.
                if self.index==0 or (self.index==1 and max(self.scores.values())<1.8):
                    self.index+=1
                else:
                    self.index=max(self.scores,key=self.scores.get)
                    self.locked=True
                self.misses=0
            else:
                self.misses=0
            self.anchor(now,pad)
            if total>=threshold:self.trial=self.start
        # Both start with the most consistent measured waveform. Fast
        # searches earlier and asks for more longitudinal travel.
        label,freq,base,shape=PROFILES[self.index]
        if fast:label='Fast · '+label
        adjusted=max(-90,min(90,round(base+turn-21)))
        self.note=f'Przód · {label} {freq} Hz'
        if shape=='alternate':
            # Alternate the two steering signals without cutting motor power.
            duty=max(.32,min(.68,.5+adjusted/180))
            return encode(freq,90 if self.active_time%.44<duty*.44 else -90)
        return encode(freq,adjusted) if shape is None else custom(freq,adjusted,shape)
