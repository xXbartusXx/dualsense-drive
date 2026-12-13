"""Supervised, camera-guided parking in raw camera pixels."""
import math
import cv2 as cv
import numpy as np
from shapely.geometry import Point,Polygon,box
from shapely.prepared import prep
from bt_wave import encode
from reverse import STEPS,Backoff
from silhouette import SHELL,local_shape,transform
from routing import plan, leg_clear, swept

# Allow time for several pulses and the pauses between them.
DRIVE_TIMEOUT=10.
TURN_TIMEOUT=12.
MAX_ZONE_POINTS=128
SET_DOWN=.65
# Resting acceleration measured on this DualSense on the desk (m/s²).
REST=(-.05,9.76,1.63)


def on_desk(imu):
    a=imu.get('accel_xyz')
    g=imu.get('gyro_xyz_dps')
    return bool(imu.get('calibrated') and a and g and math.dist(a,REST)<.40
                and max(map(abs,g))<1.6 and imu['vibration_rms']<.16
                and abs(imu['yaw_rate'])<.9 and not imu.get('lifted'))


def unit(angle):
    t=math.radians(angle)
    return math.cos(t),math.sin(t)


def angle(dx,dy):
    return math.degrees(math.atan2(dy,dx))


def wrap(a):
    return (a+180)%360-180


def coords(points,w,h):
    if not isinstance(points,list) or len(points)>MAX_ZONE_POINTS:raise ValueError('Za dużo punktów')
    if not all(len(p)==2 and 0<=p[0]<=1 and 0<=p[1]<=1 for p in points):
        raise ValueError('Punkt poza kadrem')
    return [(x*w,y*h) for x,y in points]


class Parking:
    def __init__(self):
        self.zone=None
        self.shell=SHELL
        self.dock=None
        self.path=[]
        self.guard=False
        self.auto=False
        self.repeat=False
        self.held=False
        self.escape=None
        self.retries=0
        self.phase=''
        self.note=''
        self.wait=None
        self.last=None
        self.manual_until=0
        self.view=None
        self.power=1.
        self.direct=True
        self.gain=1.
        self.edit=False
        self.preview=[]
        self.route=[]
        self.cached_plan=None

    def stop(self,note='',keep=False):
        self.auto=self.auto and keep
        self.held=False
        self.escape=None
        if not keep:
            self.repeat=False
            self.retries=0
        self.phase=''
        self.preview=[]
        self.route=[]
        self.note=note
        self.wait=None
        self.last=None

    def retry(self,now,note):
        if not self.repeat:
            self.stop(note)
            return
        # Re-arm on the next verified resting pose, without a cooldown.
        self.stop(note.removeprefix('STOP · '),keep=True)
        self.retries+=1

    def hold(self,note='Czekam na odłożenie pada',held=True):
        self.stop(note,keep=True)
        self.held=held
        if held:
            self.retries=0

    def set_zone(self,vertices,shape):
        poly=np.float32(vertices)
        if (not 3<=len(poly)<=MAX_ZONE_POINTS or poly.shape!=(len(poly),2) or not np.isfinite(poly).all()
                or (poly<0).any() or (poly>shape).any()):
            raise ValueError(f'Zaznacz od 3 do {MAX_ZONE_POINTS} punktów w kadrze')
        area=Polygon(poly)
        if not area.is_valid or area.area<100 or len(set(map(tuple,poly)))!=len(poly):
            raise ValueError('Obrys przecina się lub jest za mały · cofnij punkt')
        self.area=prep(area)
        self.convex=area.equals(area.convex_hull)
        self.route=[]
        self.cached_plan=None
        self.frame=box(0,0,*shape)
        self.recovery_limit=area.buffer(8)
        self.zone=poly
        self.guard=True
        self.view=shape
        self.path=[]

    def clear(self,pos,r,a=0):
        """Check the full rotated outline, including edges spanning a notch."""
        if self.zone is None:return False
        return self.area.covers(Polygon(transform(pos,r,a,self.shell)))

    def set_dock(self,points,pad,save_only=False):
        if len(points)!=2 or math.dist(*points)<10:raise ValueError('Wskaż kierunek przodu dalej od celu')
        self.shell=local_shape(pad)
        (x,y),(fx,fy)=points
        a=angle(fx-x,fy-y)
        u,v=unit(a)
        r=pad['r']
        stage=(x+u*r*.43,y+v*r*.43)
        if not self.clear(stage,r,a):
            stage=(x+u*r*.32,y+v*r*.32)
        if not save_only and not all(self.clear(p,r,a) for p in [(x,y),stage]):
            raise ValueError('Przesuń dok i dojazd dalej od granicy')
        self.dock=dict(end=(x,y),stage=stage,a=a)
        self.route=[]
        self.cached_plan=None
        self.path=[]

    def footprint(self,pad):
        if 'outline' in pad:return Polygon(pad['outline'])
        return Polygon(transform((pad['x'],pad['y']),pad['r'],pad['a'],self.shell))

    def recoverable(self,pad,body):
        # A small protrusion may only be driven back in, never used as extra road.
        return (self.frame.covers(body) and self.area.covers(Point(pad['x'],pad['y']))
                and self.recovery_limit.covers(body)
                and body.difference(self.area.context).area<=.10*body.area)

    def check_view(self,rec,config,now):
        if self.edit:return 'Dokończ ustawianie mapy'
        if not self.guard:return ''
        if self.zone is None:return 'Zaznacz granicę'
        if not rec or rec[3:5]!=self.view or now-rec[1]>.22:return 'Brak świeżego obrazu'
        scene=rec[8]
        if not scene or (scene['rev'],scene['anchor'])!=(config[0],config[2]):return 'Czekam na mapę'
        if now-scene['changed']>.32:return 'Obraz zatrzymany'
        if not scene['stable']:
            if scene.get('view')=='missing':return 'Granica zapisana · potwierdź nowy kadr'
            if scene.get('view')=='size':return 'Zmieniony rozmiar obrazu · przywróć poprzedni kadr'
            if scene.get('view')=='shift':return 'Obraz przesunięty względem granicy · ustaw kamerę'
            return 'Za mało punktów blatu · odsłoń biurko' if scene.get('confirm') else 'Porównuję obraz z zapisanym kadrem…'
        return ''

    def check(self,rec,config,now,*,recover=False):
        error=self.check_view(rec,config,now)
        if error or not self.guard:return error
        pad=rec[8]['pad']
        if not pad or pad['score']<.81:return 'Nie widzę całego pada'
        self.shell=local_shape(pad)
        body=self.footprint(pad)
        if not self.area.covers(body):
            if not recover:return 'STOP · część pada poza granicą'
            if not self.recoverable(pad,body):return 'Za daleko za linią · przesuń pad na blat'
        return ''

    def route_error(self,pad):
        if not self.dock:return 'Ustaw dok'
        if not pad:return 'Czekam na pada'
        if self.direct:
            if self.zone is None or cv.pointPolygonTest(self.zone,tuple(self.dock['end']),False)<0:
                return 'Dok poza granicą'
            return ''
        if not all(self.clear(self.dock[k],pad['r'],self.dock['a']) for k in ('end','stage')):
            return 'Dok poza bezpieczną strefą · przesuń dok'
        return ''

    def itinerary(self,p,a,r):
        end=self.dock['end']
        goal=end if self.direct else self.dock['stage']
        if not self.direct and not swept(self.area.context,goal,end,r,self.shell,self.dock['a']):
            return None
        # A convex desk has no inset corners. Preserve the existing checked
        # back-off manoeuvre when the pad starts flush against an outer edge.
        if self.convex:
            return [goal] if self.area.covers(Point(goal)) else None
        return plan(self.area.context,p,goal,r,self.shell,a)

    def display_route(self,pad,now):
        """A stationary preview cannot authorize motion. Replan on arming."""
        if self.edit or self.escape or not self.dock or self.zone is None:return []
        if self.phase:
            if self.phase in ('align','back'):return [self.dock['end']]
            points=self.route
        else:
            p=(pad['x'],pad['y'])
            if math.dist(p,self.dock['end'])<=1:return []
            cached=self.cached_plan
            if (not cached or cached[1]!=self.direct or now-cached[0]>.4
                    or math.dist(p,cached[2])>2 or abs(wrap(pad['a']-cached[3]))>5):
                points=self.itinerary(p,pad['a'],pad['r'])
                self.cached_plan=(now,self.direct,p,pad['a'],points)
            else:points=cached[4]
        if not points:return []
        return points+([] if self.direct else [self.dock['end']])

    def change_leg(self,now,p):
        self.best=math.dist(p,self.route[0])
        self.improved=now
        self.sample=p
        self.correction=0.
        self.maneuver=self.reversing=False
        self.setup_origin=self.retreat=self.turn_sample=self.turn_best=None
        self.reverse_sample=self.last_move=None
        self.setup_turn_until=0.
        self.pulse_end,self.resume=now,now+.24
        self.preview=[]

    def follow_route(self,now,p,a,r):
        if not self.route:
            self.route=self.itinerary(p,a,r) or []
            if not self.route:
                self.retry(now,'STOP · brak przejazdu do doku')
                return
            self.best=math.dist(p,self.route[0])
        area=self.area.context
        stuck_at_corner=False
        if len(self.route)>1 and math.dist(p,self.route[0])<=max(2.,.13*r):
            # Advance only if the next leg already clears the inside corner.
            if leg_clear(area,p,self.route[1],r,self.shell,a,len(self.route)==2):
                self.route.pop(0)
                self.change_leg(now,p)
                self.note='Zakręt · następny odcinek'
                return
            stuck_at_corner=math.dist(p,self.route[0])<=1
        if stuck_at_corner or (not self.convex and not leg_clear(area,p,self.route[0],r,self.shell,a,len(self.route)==1)):
            # Displacement, drift or a new outline invalidated the active leg.
            new=self.itinerary(p,a,r)
            if not new or (len(new)>1 and math.dist(p,new[0])<=1):
                self.retry(now,'STOP · brak przejazdu do doku')
                return
            self.route=new
            self.change_leg(now,p)
            self.note='Korekta trasy'
            return
        target=self.route[0]
        mode=self.pursue(now,p,a,r,target,math.dist(p,target))
        if len(self.route)>1 and not self.retreat:
            self.note='Do zakrętu · '+str(round(math.dist(p,target)))+' px'
        return mode

    def arm(self,auto,power,repeat=False):
        if not self.guard or not self.dock:raise ValueError('Ustaw granicę i dok')
        if not .1<=power<=1:raise ValueError('Ustaw moc wibracji')
        self.stop()
        self.power=power
        self.repeat=repeat
        self.auto=auto or repeat
        if not self.auto:self.phase='start'

    def manual(self,now):
        self.stop('Sterowanie ręczne',keep=True)
        self.manual_until=now+.25

    def step(self,now,pad,imu,busy):
        x,y,a,r=pad['x'],pad['y'],pad['a'],pad['r']
        p=(x,y)
        stage,end,goal=self.dock['stage'],self.dock['end'],self.dock['a']
        tol=1.0
        approach_tol=max(2.2,.056*r)
        self.gain=1.
        self.held=False
        err=wrap(goal-a)
        if self.repeat and (busy or pad.get('hands') or imu.get('lifted')):
            self.hold()
            return
        if busy:
            if self.phase:self.stop('STOP · używasz pada')
            else:self.wait=None;self.note='Pad w użyciu'
            return
        outside=False
        if self.repeat:
            self.shell=local_shape(pad)
            body=self.footprint(pad)
            outside=not self.area.covers(body)
            if outside and not self.recoverable(pad,body):
                self.hold('Za daleko za linią · przesuń pad na blat',False)
                return
        if not self.phase:
            if not self.auto:return
            if self.repeat and not on_desk(imu):
                self.wait=None
                self.held=True
                self.note='Czekam na odłożenie pada'
                return
            if not outside and math.dist(p,end)<=tol and (self.direct or abs(err)<7):
                self.note='Zaparkowany'
                self.wait=None
                self.retries=0
                return
            if (imu['vibration_rms']>.32 or abs(imu['yaw_rate'])>1.8
                    or max(map(abs,imu['gyro_xyz_dps']))>4):
                self.wait=None
                self.note='Wykryto ruch'
                return
            if not self.wait or math.dist(p,self.wait[1])>max(1.25,r*.025) or abs(wrap(a-self.wait[2]))>1.8:
                self.wait=(now,p,a)
            remaining=(SET_DOWN if self.repeat else 10)-(now-self.wait[0])
            if remaining>0:
                self.note='Sprawdzam położenie pada' if self.repeat else f'Powrót za {math.ceil(remaining)} s'
                return
            self.phase='start'
        starting=self.phase=='start'
        if starting:
            self.started=now
            self.pulse_end=self.resume=now
            self.path=[p]
            self.phase='go'
            self.sample=p
            self.correction=0.
            self.best=math.dist(p,end if self.direct else stage)
            self.improved=now
            self.turn_best=None
            self.reversing=False
            self.setup_origin=None
            self.setup_turn_until=0.
            self.maneuver=False
            self.turn_sample=None
            self.turn_hz=62 if self.retries%2 else 60
            self.retreat=None
            self.reverse_sample=None
            self.reverse_speed=3.6
            self.backoff=Backoff(self.retries)
            self.last_move=None
            self.motion=(now,p,a)
            self.settling=None
            self.progress=None
            self.last=None
            self.wait=None
        if now-self.started>180:
            self.retry(now,'STOP · przekroczono czas manewru')
            return
        if self.last:
            prev,pa=self.last
            if math.dist(prev,p)>max(4,r*.10) or abs(wrap(pa-a))>6:
                if self.repeat:self.hold()
                else:self.stop('STOP · nagła zmiana pozycji')
                return
        self.last=(p,a)
        if math.dist(self.path[-1],p)>.7:self.path.append(p)
        if outside:
            return self.recover_edge(now,p,a,r,body)
        if self.escape:
            self.hold('W granicy · sprawdzam pozycję',False)
            return
        if self.reverse_sample and now>=self.resume:
            origin,axis,start=self.reverse_sample
            seconds=self.pulse_end-start
            travel=sum((x-y)*d for x,y,d in zip(origin,p,axis))
            if travel>.35 and seconds>=.09:
                measured=max(1.,min(14.,travel/seconds))
                self.reverse_speed=.5*(self.reverse_speed+measured)
            self.reverse_sample=None
        remaining=math.dist(p,end)
        if remaining<=tol and (self.direct or ((starting or self.phase=='back' or self.settling is not None) and abs(err)<=5)):
            if self.settling is None:
                self.settling=now
                self.pulse_end,self.resume=now,now+.24
                self.preview=[]
            self.note='Na celu · sprawdzam pozycję'
            if now-self.settling>=.2:self.stop('Zaparkowany',keep=True)
            return
        self.settling=None
        if self.direct or len(self.route)>1:
            return self.follow_route(now,p,a,r)
        if not swept(self.area.context,stage,end,r,self.shell,goal):
            self.retry(now,'STOP · brak miejsca na cofanie do doku')
            return
        distance=math.dist(p,stage)
        u,v=unit(goal)
        along=(x-end[0])*u+(y-end[1])*v
        side=(y-end[1])*u-(x-end[0])*v
        if self.phase=='go' and (distance<=approach_tol or (starting and abs(side)<=tol and 0<=along<=r*.43 and abs(err)<=5)):
            self.phase='align'
            self.retreat=self.turn_sample=None
            self.turn_hz=60
            self.pulse_end,self.resume=now,now+.32
            self.progress=None
        if self.phase=='align':
            if distance>r*.55 and not (abs(side)<=tol and 0<=along<=r*.43 and abs(err)<=5):
                self.retry(now,'STOP · znoszenie przy obrocie')
                return
            if abs(err)<=4:
                self.phase='back'
                self.pulse_end,self.resume=now,now+.32
                self.progress=None
        if self.phase=='back' and (abs(err)>7 or abs(side)>tol*1.2 or along<=0):
            self.retry(now,'STOP · poza osią cofania')
            return
        if self.phase=='go':
            return self.follow_route(now,p,a,r)
        elif self.phase=='align':
            # Reverse short forward excursions while retaining the same target heading.
            drift=(x-stage[0])*math.cos(math.radians(a))+(y-stage[1])*math.sin(math.radians(a))
            mode=STEPS[0] if drift>.055*r else self.turn_signal(now,a,err)
            if mode is None:return
            label='Obrót przy doku'
            duration=.20 if mode==STEPS[0] else .24
            metric=abs(err)
        else:
            mode=STEPS[0]
            label='Parkowanie tyłem'
            duration=self.reverse_duration(along)
            metric=along
        if not self.progress or self.progress[0]!=label or metric<self.progress[1]-.45:
            self.progress=(label,metric,now)
        turning=self.phase=='align'
        if metric>self.progress[1]+(12 if turning else max(3,.09*r)):
            self.retry(now,'STOP · obrót w złą stronę' if turning else 'STOP · cofanie oddala od doku')
            return
        if now-self.progress[2]>(TURN_TIMEOUT if turning else DRIVE_TIMEOUT):
            self.retry(now,'STOP · brak poprawy kąta przez 12 s' if turning else 'STOP · brak postępu przy cofaniu przez 10 s')
            return
        self.note=label
        return self.safe_pulse(now,p,a,r,mode,duration,err if turning else 0)

    def recover_edge(self,now,p,a,r,body):
        """Check both ways along the pad axis. No steering while over the line."""
        spill=body.difference(self.area.context)
        if self.escape is None:
            self.escape=(spill.area,None)
            self.pulse_end=now
            self.resume=now+.24
            self.turn_sample=self.retreat=None
        best,previous=self.escape
        # Ignore subpixel contour jitter. Always compare with the best frame
        # so repeated small losses cannot accumulate unnoticed.
        if spill.area>best+max(2.,.012*body.area):
            # Keep the best reading across frames. Do not treat outward slip
            # as a new starting position or resume an interrupted pulse.
            self.pulse_end,self.resume=now,now+.24
            self.preview=[]
            self.note='Pad przesuwa się za linię · przesuń go w głąb blatu'
            return
        # Reject a move that trades one protruding corner for another. Allow
        # a little lateral slip and yaw, even during a nominally straight pulse.
        allowed=spill.buffer(.85)
        u,v=unit(a)
        choices=[]
        for sign in (-1,1):
            if previous is not None and sign!=previous:continue
            for step,side,yaw in ((.8,0,0),(2.6,0,0),(2.6,-.35,-.7),(2.6,.35,.7),
                                  (2.6,-.35,.7),(2.6,.35,-.7)):
                q=(p[0]+sign*step*u-side*v,p[1]+sign*step*v+side*u)
                hull=Polygon(transform(q,r,a+yaw,self.shell))
                rest=hull.difference(self.area.context)
                if (not self.frame.covers(hull) or rest.area>=spill.area
                        or (not rest.is_empty and not allowed.covers(rest))):break
            else:
                choices.append((rest.area,sign))
        if not choices:
            self.retry(now,'Brak drogi do środka')
            return
        _,sign=min(choices)
        self.escape=(min(best,spill.area),sign)
        self.preview=[(p[0]+sign*2.6*u,p[1]+sign*2.6*v)]
        self.note='Wracam za linię · '+('tyłem' if sign<0 else 'przodem')
        mode=self.pulse(now,STEPS[0] if sign<0 else encode(62,21),.15 if sign<0 else .12)
        if mode and sign<0:return self.backoff.signal(now,p,a)
        return mode

    def reverse_duration(self,remaining,limit=.54):
        # 4.81 px per 1.35 s on this desk initially. Budget for camera lag
        # and glide, then refine the estimate from actual settled pulses.
        return max(.10,min(limit,(remaining-.65)/self.reverse_speed-.10))

    def projected(self,p,a,r,reverse,bend,extra=0.,scale=1.):
        # A steering pulse advances the pad as well as turning it. Check the
        # swept outline, including lateral slip and a little travel after STOP.
        u,v=unit(a)
        step=r*(.075 if reverse else .11)*scale+extra
        sign=-1 if reverse else 1
        spread=r*(.025 if reverse or not bend else .075)*scale
        for part in (.5,1.):
            for side in (-spread,0.,spread):
                q=(p[0]+part*(sign*step*u-side*v),p[1]+part*(sign*step*v+side*u))
                for yaw in (-1.,0.,1.):
                    if not self.clear(q,r,a+part*yaw*(3 if bend else 1)*scale):return False
        return True

    def safe_pulse(self,now,p,a,r,mode,duration,bend=0):
        back=mode==STEPS[0]
        scale=max(.55,min(1.,duration/.32)) if math.dist(p,self.dock['end'])<.2*r else 1.
        if self.retreat is not None:
            origin,since=self.retreat
            if now-since>7 and math.dist(origin,p)<.04*r and self.projected(p,a,r,True,False):
                self.retry(now,'STOP · brak ruchu przy cofaniu')
                return
            if now-since>7 or math.dist(origin,p)>.35*r:
                self.retry(now,'STOP · brak miejsca na nawrót')
                return
            if self.projected(p,a,r,False,bend,.035*r,scale):
                self.retreat=None
            else:back=True
        if not back and not self.projected(p,a,r,False,bend,scale=scale):
            self.retreat=(p,now)
            self.maneuver=True
            back=True
        if back:
            if not self.projected(p,a,r,True,False,scale=scale):
                self.retry(now,'STOP · brak miejsca za padem')
                return
            if self.retreat is not None:
                self.note='Granica · cofam przed skrętem'
                duration=.22
                mode=STEPS[0]
            self.sample=p
            self.correction=0.
            self.turn_sample=None
        if self.last_move is not None and back!=self.last_move and now<self.pulse_end:
            self.pulse_end,self.resume=now,now+.24
        self.last_move=back
        u,v=unit(a)
        lead=min(.22*r,math.dist(p,self.dock['end'])) if not back else -duration*self.reverse_speed
        lateral=0 if back else lead*max(-.6,min(.6,bend/45))
        self.preview=[(p[0]+lead*u-lateral*v,p[1]+lead*v+lateral*u)] if bend or back else []
        if back and now>=self.resume:
            self.reverse_sample=(p,(u,v),now)
        elif back and now<self.pulse_end and self.reverse_sample:
            # Cut an active pulse short if the latest observation shrinks the budget.
            self.pulse_end=min(self.pulse_end,now+duration)
            self.resume=self.pulse_end+.24
        signal=self.pulse(now,mode,duration)
        if signal is not None and back:
            signal=self.backoff.signal(now,p,a)
            if self.backoff.stalls>=len(STEPS):
                self.retry(now,'STOP · brak ruchu przy cofaniu')
                return
            if self.backoff.stalls:self.note=f'Cofanie · rytm {self.backoff.index+1}/{len(STEPS)}'
        return signal

    def turn_signal(self,now,a,bearing):
        # The same phase can respond differently on different parts of a desk.
        sign=1 if bearing>0 else -1
        if self.turn_sample is None or self.turn_sample[0]!=sign:
            self.turn_sample=(sign,now,a,abs(bearing))
        _,since,heading,error=self.turn_sample
        yaw=sign*wrap(a-heading)
        if yaw>=1.5 or abs(bearing)<error-2:
            self.turn_sample=(sign,now,a,abs(bearing))
        elif now-since>=1.2 and (yaw<-1.8 or (yaw<.5 and abs(bearing)>error+4)):
            if self.turn_hz==62:
                self.retry(now,'STOP · skręt w złą stronę')
                return
            self.turn_hz=62
            self.turn_sample=(sign,now,a,abs(bearing))
        elif self.turn_hz==60 and now-since>=2.2 and yaw<.8 and abs(bearing)>=error-.8:
            # A stalled turn gets one alternate calibrated rhythm before timeout.
            self.turn_hz=62
            self.turn_sample=(sign,now,a,abs(bearing))
        if sign<0 and self.turn_hz==60:return encode(61,-58)
        return encode(self.turn_hz,sign*90)

    def pulse(self,now,mode,duration):
        # Gate only motor output. Pose checks and steering still run in the pause.
        if now>=self.pulse_end:
            if now<self.resume:return None
            self.pulse_end=now+duration
            self.resume=self.pulse_end+.24
        return mode

    def pursue(self,now,p,a,r,end,distance):
        # Correct the measured direction of travel independently of orientation.
        x,y=p
        target=angle(end[0]-x,end[1]-y)
        bearing=wrap(target-a)
        u,v=unit(a)
        along=(end[0]-x)*u+(end[1]-y)*v
        side=abs((end[1]-y)*u-(end[0]-x)*v)
        near=distance<.25*r
        aligned_back=along<0 and (side<=.8 or (not near and abs(bearing)>(152 if self.reversing else 165)))
        # If gentle steering has not gained distance in several pulses, try
        # the full steering phase at the same power before declaring a stall.
        stronger=self.maneuver or now-self.improved>=2.4
        arc=not aligned_back and side>.8 and abs(bearing)>(9 if stronger else 18)
        if arc or self.retreat is not None:self.maneuver=True
        if not arc and self.retreat is None and distance<=self.best+1:
            self.maneuver=False
        # Count cumulative improvement, including rotation with an almost
        # stationary centre. Keep the best reading so jitter cannot add up.
        if self.best-distance>=.35:
            self.best=distance
            self.improved=now
        if not self.maneuver:
            self.turn_best=None
        elif arc:
            if self.turn_best is None:
                self.turn_best=abs(bearing)
            elif self.turn_best-abs(bearing)>=.8:
                self.turn_best=abs(bearing)
                self.improved=now
        _,origin,heading=self.motion
        if math.dist(origin,p)>.7 or abs(wrap(a-heading))>1.5:self.motion=(now,p,a)
        allowance=r*(.65 if self.maneuver else .08)
        if distance>self.best+max(2.5,allowance):
            self.retry(now,'STOP · zbyt duże oddalenie od celu')
            return
        # The independent motion check must never veto a recent improvement.
        # During a multi-point turn allow temporary motion away from the dock.
        if self.maneuver and now-max(self.improved,self.motion[0])>TURN_TIMEOUT:
            self.retry(now,'STOP · brak ruchu przy skręcie przez 12 s')
            return
        if now-self.improved>(40 if self.maneuver else DRIVE_TIMEOUT):
            self.retry(now,'STOP · brak poprawy kursu lub odległości przez 40 s' if self.maneuver
                      else 'STOP · brak zbliżenia do celu przez 10 s')
            return
        # Keep room for the forward component of a turn. Back up in short
        # strokes, re-measuring the remaining lateral error after each one.
        room=min(.10*r,.032*r+.19*side)
        make_room=arc and along<(room if self.reversing else room*.28)
        # A diagonal goal far behind can otherwise request a whole desk's
        # worth of backing. Interleave a checked arc after a short retreat.
        if now<self.setup_turn_until:make_room=False
        if not make_room:
            self.setup_origin=None
        elif self.setup_origin is None:
            self.setup_origin=p
        elif math.dist(self.setup_origin,p)>=.07*r:
            self.setup_origin=None
            self.setup_turn_until=now+.24+.32
            make_room=False
        if make_room and not self.projected(p,a,r,True,False):
            # With the tail at the edge, only a checked forward arc is viable.
            make_room=False
        self.reversing=aligned_back or make_room
        if self.reversing:
            self.note='Cofam przed skrętem' if make_room else 'Dojazd tyłem'
            duration=(self.reverse_duration(room-along,.26) if make_room
                      else self.reverse_duration(-along,.26 if near else .54))
            return self.safe_pulse(now,p,a,r,STEPS[0],duration)
        if arc:
            self.sample=p
            self.correction=0.
            mode=self.turn_signal(now,a,bearing)
            if mode is None:return
            self.note='Korekta przy doku' if near else 'Skręt po łuku'
            return self.safe_pulse(now,p,a,r,mode,.12 if distance<4 else .18 if near else .32,bearing)
        self.turn_sample=None
        self.turn_hz=60
        if distance<6:self.gain=.80+.20*distance/6
        if math.dist(p,self.sample)>=max(1.25,r*.035):
            course=angle(x-self.sample[0],y-self.sample[1])
            error=wrap(target-course)
            self.correction=max(-32,min(32,.68*self.correction+.62*error))
            self.sample=p
        # Retain the calibrated straight offset and blend toward full turn.
        command=2.1*bearing+self.correction
        turn=command+21*max(0,1-abs(command)/90)
        hz=62 if abs(command)<36 else 61 if abs(command)<65 else 60
        self.note='Korekta przy doku' if near else 'Dojazd do punktu'
        duration=.10 if distance<3 else .18 if near else .32 if abs(bearing)>12 else .42
        # A longer pulse is only for a clear, aligned stretch. Recheck
        # the extended footprint on each camera update, including coast.
        cruise=(distance>1.3*r and abs(bearing)<6 and abs(command)<18
                and self.retreat is None and self.projected(p,a,r,False,False,.14*r))
        if cruise:
            duration=.68
        elif self.last_move is False and now<self.pulse_end:
            self.pulse_end=min(self.pulse_end,now+duration)
            self.resume=self.pulse_end+.24
        return self.safe_pulse(now,p,a,r,encode(hz,turn),duration)

    def status(self):
        return dict(auto=self.auto,repeat=self.repeat,held=self.held,phase=self.phase,note=self.note,guard=self.guard,direct=self.direct,
                    zone=self.zone.tolist() if self.zone is not None else [],dock=self.dock,
                    path=self.path[-500:],preview=self.preview,route=self.route)
