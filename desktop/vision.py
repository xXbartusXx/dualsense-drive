"""One-shot DualSense appearance model. Camera coordinates throughout."""
from pathlib import Path
import math
import cv2 as cv
import numpy as np
from silhouette import fit_shell,transform


def possible_grip(frame,pad):
    """Extra veto for a visible hand touching the controller silhouette."""
    contour=np.rint(pad['outline']).astype(np.int32)
    x,y,w,h=cv.boundingRect(contour)
    margin=max(4,round(pad['r']*.16))
    l,t=max(0,x-margin),max(0,y-margin)
    roi=frame[t:y+h+margin,l:x+w+margin]
    if not roi.size:return True
    ring=np.zeros(roi.shape[:2],np.uint8)
    cv.polylines(ring,[contour-[l,t]],True,255,margin*2)
    hsv=cv.cvtColor(roi,cv.COLOR_BGR2HSV)
    warm=cv.inRange(hsv,(0,70,55),(19,225,255))
    contact=cv.morphologyEx(warm & ring,cv.MORPH_OPEN,np.ones((3,3),np.uint8))
    return bool(cv.countNonZero(contact)>.045*pad['r']**2)


def rotate(img, a, scale=1, fill=0):
    h,w=img.shape
    mat=cv.getRotationMatrix2D((w/2,h/2),-a,scale)
    return cv.warpAffine(img,mat,(w,h),borderValue=fill)


class PadModel:
    def __init__(self,pad,mask,heading):
        self.r=len(pad)//2
        self.heading=heading
        self.mask=mask
        self.mean=float(pad[mask>0].mean())
        self.contrast=float(pad[mask>0].std())
        if self.contrast<19:raise ValueError('Za mały kontrast pada')
        self.img=np.where(mask,pad,round(self.mean)).astype(np.uint8)
        self.last=None
        self.bank=[(a,cv.resize(rotate(self.img,a,fill=self.mean),(26,26),interpolation=cv.INTER_AREA),
                    np.uint8(cv.resize(rotate(mask,a),(26,26),interpolation=cv.INTER_AREA)>165))
                   for a in range(0,360,15)]

    @classmethod
    def default(cls,w,file='DualSense.npz'):
        with np.load(Path(__file__).with_name(file)) as d:
            n=2*round(len(d['pad'])*w/float(d['width'])/2)
            return cls(cv.resize(d['pad'],(n,n)),cv.resize(d['mask'],(n,n),interpolation=0),float(d['heading']))

    @classmethod
    def learn(cls,gray,points):
        (x,y),front,edge=points
        x,y=round(x),round(y)
        r=round(math.dist((x,y),edge))
        h,w=gray.shape
        if not 22<=r<=min(w,h)*.35 or min(x,y,w-x,h-y)<r:raise ValueError('Sprawdź rozmiar pada')
        if not .22*r<=math.dist((x,y),front)<=r:raise ValueError('Wskaż przód przy USB')
        heading=math.degrees(math.atan2(front[1]-y,front[0]-x))
        mask=np.zeros((r*2,r*2),np.uint8)
        cv.ellipse(mask,(r,r),(round(.41*r),round(.78*r)),heading,0,360,255,-1)
        return cls(gray[y-r:y+r,x-r:x+r],mask,heading)

    def locate(self,gray):
        h,w=gray.shape
        r=self.r
        if self.last is None:
            factor=13/r
            small=cv.resize(gray,None,fx=factor,fy=factor,interpolation=cv.INTER_AREA)
            candidates=[]
            for a,patch,mask in self.bank:
                res=cv.matchTemplate(small,patch,cv.TM_CCOEFF_NORMED,mask=mask)
                res[~np.isfinite(res)|(res>1.001)]=-1
                _,score,_,(x,y)=cv.minMaxLoc(res)
                if score>.56:candidates.append((score,(x+13)/factor,(y+13)/factor,a))
            candidates.sort(reverse=True)
            for _,x,y,a in candidates[:6]:
                hit=self.refine(gray,x,y,range(a-12,a+13,3))
                if hit and hit['score']>=.83:return hit
                self.last=None
            return None
        x,y,a=self.last
        self.last=None
        return self.refine(gray,x,y,(a-3,a-1.5,a,a+1.5,a+3))

    def refine(self,gray,x,y,angles):
        h,w=gray.shape
        r=self.r
        margin=max(6,round(.20*r))
        i,j=round(x)-r-margin,round(y)-r-margin
        if i<0 or j<0 or i+2*(r+margin)>w or j+2*(r+margin)>h:return None
        roi=gray[j:j+2*(r+margin),i:i+2*(r+margin)]
        best=-1
        for angle in angles:
            tpl=rotate(self.img,angle,fill=self.mean)
            res=cv.matchTemplate(roi,tpl,cv.TM_CCOEFF_NORMED,mask=np.uint8(rotate(self.mask,angle)>160))
            res[~np.isfinite(res)|(res>1.001)]=-1
            _,score,_,(u,v)=cv.minMaxLoc(res)
            if score>best:
                best=score
                hit=(i+r+u,j+r+v,angle)
        if best<.68:return None
        # Refine the masked rigid registration using the actual pad pixels.
        x,y,a=hit
        t=math.radians(a)
        c,s=math.cos(t),math.sin(t)
        mat=np.float32([[c,-s,x-i-r*(c-s)],[s,c,y-j-r*(s+c)]])
        flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP
        aligned=cv.warpAffine(roi,mat,self.img.shape[::-1],flags=flags)
        try:
            _,delta=cv.findTransformECC(self.img,aligned,np.eye(2,3,dtype=np.float32),cv.MOTION_EUCLIDEAN,
                (cv.TERM_CRITERIA_EPS|cv.TERM_CRITERIA_COUNT,8,.0001),self.mask,3)
            mat=mat@np.vstack((delta,[0,0,1]))
        except cv.error:return None
        preview=cv.warpAffine(roi,mat,self.img.shape[::-1],flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)
        use=self.mask>0
        if preview[use].std()<self.contrast*.52:return None
        score=float(cv.matchTemplate(preview[use],self.img[use],cv.TM_CCOEFF_NORMED)[0,0])
        if not .81<=score<=1.001:return None
        x,y=map(float,mat@np.float32([r,r,1])+[i,j])
        a=math.degrees(math.atan2(mat[1,0],mat[0,0]))
        self.last=(x,y,a)
        return dict(x=x,y=y,a=(a+self.heading)%360,r=r,score=round(score,3))


class Scene:
    def __init__(self):
        self.model=None
        self.fixed=None
        self.prev=None
        self.message=''
        self.rev=-1
        self.anchor=-1
        self.unverified=None

    def update(self,gray,config,now,source_width=None):
        rev,points,anchor=config[:3]
        h,w=gray.shape
        if self.prev is None or not np.array_equal(gray[h//6:],self.prev[h//6:]):
            self.changed=now
        self.prev=gray
        if rev!=self.rev:
            self.rev=rev
            self.unverified=None
            self.message=''
            try:
                self.model=points if isinstance(points,PadModel) else PadModel.learn(gray,points) if points else PadModel.default((source_width or w)*.925,'DualSenseDesk.npz')
                self.model.last=None
                self.user_model=self.model if points else None
                if points:
                    # A tight user selection may contain only the sticks. Use a
                    # wider reference for reacquisition at a different angle.
                    radius=max(self.model.r,round((source_width or w)*.049))
                    self.alternate=PadModel.default(round(radius*696/66),'DualSenseDesk.npz')
                else:self.alternate=PadModel.default(source_width or w)
            except ValueError as exc:
                self.model=None
                self.message=str(exc)
        pad=None
        if self.model:
            border=round(max(self.model.r,self.alternate.r)*.42)
            enlarged=cv.copyMakeBorder(gray,border,border,border,border,cv.BORDER_REPLICATE)
            acquiring=self.model.last is None
            pad=self.model.locate(enlarged)
            if not pad or (acquiring and pad['score']<.92):
                other=self.alternate.locate(enlarged)
                if other and (not pad or other['score']>pad['score']):
                    pad=other
                    self.model,self.alternate=self.alternate,self.model
                self.alternate.last=None
            if pad:
                pad['x']-=border
                pad['y']-=border
                if self.user_model:
                    pad['r']=max(self.user_model.r,round((source_width or w)*.049))
                else:pad['r']=round(pad['r']*1.08)
                tight=self.model is self.user_model and self.model.r<.8*pad['r']
                shell=fit_shell(gray,pad,tight)
                pad['outline']=transform((pad['x'],pad['y']),pad['r'],pad['a'],shell).tolist()
        from deskmap import check_view
        view=check_view(gray,config[3] if len(config)>3 else None,pad)
        stable=view=='ok'
        if stable:self.unverified=None
        elif self.unverified is None:self.unverified=now
        # Stop on the first unverified frame. Only delay the prompt to save a
        # new reference, so a passing hand doesn't cause a calibration prompt.
        prompt=view in ('missing','shift') or (not stable and now-self.unverified>=2.)
        return dict(pad=pad,stable=stable,view=view,confirm=prompt and view!='size',
                    changed=self.changed,rev=rev,anchor=anchor,error=self.message)
