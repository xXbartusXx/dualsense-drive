"""Straight-line and turn feedback in camera coordinates."""
import math
from bt_wave import decode, directional, encode


def limit(v, maximum):
    return min(maximum, max(-maximum, v))


class Course:
    def __init__(self):
        self.origin=None
        self.last=None
        self.trim=0.
        self.drift=0.
        self.angle=0.

    def measure(self,pose,view,width,now):
        sign=view[0]*view[1]
        heading=pose.get('heading')
        angle=pose.get('fused_turn',pose['rotation'])*sign
        key=(pose['id'],view)
        if self.origin is None or self.origin[0]!=key:
            self.origin=(key,angle,pose['x'],pose['y'],heading)
            self.last=now
            self.trim=self.drift=self.angle=0.
        _,zero,x,y,initial=self.origin
        err=angle-zero
        side=0.
        if initial is not None:
            th=math.radians(initial)
            # Iriun has already cropped a 960-wide tracking canvas.
            scale=1 if 'match_score' in pose else 960/max(1,width)
            side=((pose['y']-y)*math.cos(th)-(pose['x']-x)*math.sin(th))*scale*sign
        dt=max(0.,min(.12,now-self.last))
        self.last=now
        # Reject centroid jitter during vibration. Gyro rates are already
        # measured in the physical pad frame, independent of screen flips.
        vibrating=pose.get('vibration_rms',0)>1.
        rate=limit(pose.get('yaw_rate',0),6) if pose.get('calibrated') else 0
        self.drift+=(side-self.drift)*(1-math.exp(-dt/(.16 if vibrating else .09)))
        self.angle+=(err-self.angle)*(1-math.exp(-dt/.08))
        prediction=self.angle+.085*rate
        desired=limit(-18*prediction-10*self.drift,54)
        self.trim+=limit(desired-self.trim,dt*138)
        return err,round(self.trim)


class Turn:
    """Compare measured yaw to commanded direction during a sustained turn."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.start=None
        self.index=0
        self.note=''

    def apply(self,mode,pose,now,enabled=True):
        if not enabled or not directional(mode) or not pose.get('tracked'):
            self.reset()
            return mode
        hz,phase=decode(mode)
        if abs(phase)<86 or hz!=60:
            self.reset()
            return mode
        sign=1 if phase>0 else -1
        # The two handles do not produce symmetric yaw on this desk.
        variants=((60,90),(61,75),(62,90)) if sign>0 else ((61,-58),(62,-90),(60,-90))
        angle=pose.get('raw_heading')
        if angle is None:return mode
        key=(sign,pose['id'])
        if self.start is None or self.start[0]!=key:
            self.index=0
            self.start=(key,now,angle)
        _,t,base=self.start
        progress=sign*((angle-base+180)%360-180)
        if now-t>=.78 or (now-t>.32 and progress < -1.25):
            if progress<.45:
                self.index+=1
                if self.index>=len(variants):
                    self.note='STOP · brak obrotu w zadanym kierunku'
                    return None
            self.start=(key,now,angle)
        freq,steering=variants[self.index]
        self.note=('Prawo' if sign>0 else 'Lewo')+f' · {freq} Hz'
        return encode(freq,steering)
