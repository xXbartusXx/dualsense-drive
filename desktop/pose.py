import cv2 as cv
import numpy as np
import math

class Tracker:
    """Track a rigid patch against a keyframe to avoid summing stationary jitter."""
    def __init__(self):
        self.state=None
        self.ref=None
        self.angle=0.
        self.count=0
        self.origin=None
        self.heading=None
        self.serial=0
        self.quality=0
        self.automatic=False

    def anchor(self,gray):
        mask=np.zeros_like(gray)
        cv.circle(mask,tuple(self.center.round().astype(int)),self.radius,255,-1)
        self.p=cv.goodFeaturesToTrack(gray,95,.008,5,mask=mask,blockSize=5)
        self.ref=gray
        self.base=self.center.copy()
        self.base_angle=self.angle
        if self.p is None or len(self.p)<6:return False
        return True

    def lose(self):
        self.ref=None
        self.state='lost'
        self.count=0
        return self.state

    def zero(self):
        self.origin=self.center.copy()
        self.zero_angle=self.angle
        self.serial+=1

    def observe(self,gray,pad,pick):
        """Publish the automatic detector through the existing motion telemetry."""
        self.automatic=True
        if not pad:return self.lose()
        self.center=np.array([pad['x'],pad['y']],np.float64)
        self.radius=pad['r']
        if self.ref is None:
            self.angle=0.
            self.heading=pad['a']
            self.zero()
        else:
            self.angle+=(pad['a']-self.heading-self.angle+180)%360-180
            if pick=='zero':self.zero()
        self.ref=gray
        self.quality=pad['score']
        self.count=0
        h,w=gray.shape
        self.state=[pad['x']/w,pad['y']/h]
        return self.state

    def update(self,frame,pick):
        if pick=='off':
            self.ref=self.state=None
            self.serial+=1
            return
        if pick is None and self.ref is None:return self.state
        h,w=frame.shape[:2]
        gray=cv.GaussianBlur(cv.cvtColor(frame,cv.COLOR_BGR2GRAY),(5,5),1)
        if isinstance(pick,tuple):
            self.center=np.array([pick[0]*w,pick[1]*h],np.float64)
            self.radius=round(w*(pick[3] if len(pick)>3 else .076))
            self.angle=0.
            self.heading=pick[2] if len(pick)>2 else None
            self.zero()
            if not self.anchor(gray):return self.lose()
            self.count=len(self.p)
            self.quality=1
        elif self.ref is not None:
            q,ok,err=cv.calcOpticalFlowPyrLK(self.ref,gray,self.p,None,winSize=(17,17),maxLevel=3)
            if q is None:return self.lose()
            good=(ok.ravel()==1)&(err.ravel()<31)
            a,b=self.p[good],q[good]
            if len(a)<5:return self.lose()
            mat,keep=cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=2.5,maxIters=300)
            if mat is None:return self.lose()
            self.count=int(keep.sum())
            self.quality=self.count/len(self.p)
            scale=math.hypot(*mat[0,:2])
            if self.count<5 or self.quality<.40 or not .80<scale<1.20:return self.lose()
            spread=np.linalg.norm(np.std(a[keep.ravel()>0].reshape(-1,2),axis=0))
            if spread<self.radius*.20:return self.lose()
            pos=mat[:,:2]@self.base+mat[:,2]
            turn=math.degrees(math.atan2(mat[1,0],mat[0,0]))
            if np.linalg.norm(pos-self.center)>self.radius*.7 or abs(self.base_angle+turn-self.angle)>22:return self.lose()
            self.center=pos
            self.angle=self.base_angle+turn
            if abs(turn)>4.5 or np.linalg.norm(pos-self.base)>self.radius*.4 or self.quality<.64:
                if not self.anchor(gray):return self.lose()
            if pick=='zero':self.zero()
            if isinstance(pick,dict):
                dx,dy=pick['x']*w-pos[0],pick['y']*h-pos[1]
                if math.hypot(dx,dy)>8:
                    self.heading=math.degrees(math.atan2(dy,dx))-self.angle
                    self.zero()
        else:return self.state
        x,y=self.center
        if not (0<=x<w and 0<=y<h):return self.lose()
        self.state=[float(x/w),float(y/h)]
        return self.state

    def metrics(self,w,h,view):
        if self.ref is None:return dict(id=self.serial,tracked=False,lost=self.state=='lost')
        sx,sy=view
        delta=(self.center-self.origin)*np.array([sx,sy])
        dx,dy=delta
        dist=math.hypot(dx,dy)
        a=math.degrees(math.atan2(dy,dx))
        dirs=['prawo','prawo-dół','dół','lewo-dół','lewo','lewo-góra','góra','prawo-góra']
        def orient(theta):
            t=math.radians(theta)
            return math.degrees(math.atan2(sy*math.sin(t),sx*math.cos(t)))
        head=None if self.heading is None else self.heading+self.angle
        x,y=self.center
        out=dict(id=self.serial,tracked=True,x=round(x if sx>0 else w-x,2),y=round(y if sy>0 else h-y,2),
                 dx=round(dx,2),dy=round(dy,2),distance=round(dist,2),
                 direction=dirs[round(a/45)%8] if dist>=1 else 'postój',
                 rotation=round((self.angle-self.zero_angle)*sx*sy,2),features=self.count,
                 inliers=round(self.quality,2),radius=self.radius,
                 raw_heading=round(self.angle-self.zero_angle if head is None else head,2),
                 heading=None if head is None else round(orient(head)%360,2))
        if self.automatic:out['match_score']=round(self.quality,3)
        if head is not None:
            theta=math.radians(orient(self.heading+self.zero_angle))
            out.update(forward=round(dx*math.cos(theta)+dy*math.sin(theta),2),
                       right=round(-dx*math.sin(theta)+dy*math.cos(theta),2))
        return out
