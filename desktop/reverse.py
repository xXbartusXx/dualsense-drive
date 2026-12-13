"""Manual reverse, with direction checks when the nose is marked."""
import math
from bt_wave import custom

REVERSE=6000
STEPS=tuple(custom(hz,phase,shape) for hz,phase,shape in
            ((27,9,35),(27,0,16),(27,-9,35),(28,0,35),(27,18,35),(28,0,16)))


class Backoff:
    """Evaluate every reverse pulse in camera coordinates along the pad axis."""
    def __init__(self,index=0):
        self.index=index%len(STEPS)
        self.anchor=None
        self.last=None
        self.stalls=0

    def signal(self,now,p,a):
        if self.last is None or now-self.last>.6:
            self.anchor=(now,p,math.radians(a))
        self.last=now
        since,(x,y),theta=self.anchor
        if now-since>=.92:
            back=(x-p[0])*math.cos(theta)+(y-p[1])*math.sin(theta)
            if back<.32:
                self.index=(self.index+1)%len(STEPS)
                self.stalls+=1
            else:self.stalls=0
            self.anchor=(now,p,math.radians(a))
        return STEPS[self.index]

class Reverse:
    def __init__(self):
        self.origin=None
        self.manual=None
        self.index=0
        self.bias=0.
        self.reason=''

    def stop(self,reason):
        self.reason=reason
        return None

    def update(self,pose,width,now):
        if self.reason:return None
        if not pose:return self.stop('BRAK OBRAZU')
        guided=pose.get('tracked') and pose.get('heading') is not None
        if self.origin is None and self.manual is None and not guided:
            self.manual=(now,pose.get('yaw_integral'),pose.get('id'),pose.get('tracked'))
        if self.manual is not None:
            start,yaw,serial,tracked=self.manual
            if tracked and not pose.get('tracked'):return self.stop('BRAK ŚLADU')
            if pose.get('id')!=serial or guided:return self.stop('NOWY PUNKT')
            if now-start>=5:return self.stop('KONIEC KROKU')
            if yaw is not None and abs(pose.get('yaw_integral',yaw)-yaw)>=3:
                return self.stop('ZNOSZENIE')
            return STEPS[0]
        if not guided:return self.stop('BRAK ŚLADU')
        if pose['inliers']<.52 or (pose['features']<10 and pose.get('match_score',0)<.81):
            return self.stop('BRAK ŚLADU')
        angle=pose.get('fused_turn',pose['rotation'])
        if self.origin is None:
            self.origin=(pose['id'],pose['x'],pose['y'],math.radians(pose['heading']),angle,now)
            self.since=now
            self.best=self.checkpoint=0.
        serial,x,y,t,a,start=self.origin
        if pose['id']!=serial:return self.stop('NOWY PUNKT')
        # Iriun coordinates already use the 960-wide tracking canvas. A crop
        # changes the origin, not the physical distance represented by a pixel.
        scale=1 if 'match_score' in pose else 960/width
        dx,dy=(pose['x']-x)*scale,(pose['y']-y)*scale
        back=-dx*math.cos(t)-dy*math.sin(t)
        side=dy*math.cos(t)-dx*math.sin(t)
        self.best=max(self.best,back)
        if back<self.best-1.25:return self.stop('ZŁY KIERUNEK')
        if abs(angle-a)>=3 or abs(side)>4:return self.stop('ZNOSZENIE')
        if back>=14 or now-start>=5:return self.stop('KONIEC KROKU')
        if now-self.since>=.68:
            if back-self.checkpoint<.30:
                self.index+=1
                if self.index==len(STEPS):return self.stop('BRAK RUCHU')
            self.since,self.checkpoint=now,back
        if pose.get('calibrated') and self.index==0:
            sign=pose.get('view_sign',1)
            rate=max(-5,min(5,pose.get('yaw_rate',0)))
            self.bias=.8*self.bias+.2*((angle-a)*sign+.07*rate)
            if self.bias>.42:return STEPS[2]
            if self.bias<-.42:return STEPS[4]
        return STEPS[self.index]
