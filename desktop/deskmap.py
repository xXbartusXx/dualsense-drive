"""One local desk map per Windows user. Only explicit edits write this file."""
from pathlib import Path
import base64
import json
import math
import cv2 as cv
import numpy as np
from parking import Parking
from vision import PadModel
from iriun import VIEW_SIZE


def encode_image(img):
    return base64.b64encode(cv.imencode('.png',img)[1]).decode('ascii')


def decode_image(text):
    return cv.imdecode(np.frombuffer(base64.b64decode(text),np.uint8),cv.IMREAD_GRAYSCALE)


def background(gray,pad):
    """Keep only sparse desktop details, excluding the moving pad."""
    h,w=gray.shape
    mask=np.zeros_like(gray)
    mask[10:-10,10:-10]=255
    if pad:
        cv.circle(mask,(round(pad['x']),round(pad['y'])),round(pad['r']*1.28),0,-1)
    pts=cv.goodFeaturesToTrack(gray,100,.008,11,mask=mask)
    if pts is None or len(pts)<10:raise ValueError('Za mało stałych szczegółów blatu')
    pts=np.int32(pts.reshape(-1,2))
    patches=np.vstack([gray[y-6:y+7,x-6:x+7] for x,y in pts])
    return dict(shape=[w,h],points=pts.tolist(),patches=encode_image(patches))


def check_view(gray,ref,pad=None):
    """Verify the saved view from this frame alone. Never move or relearn the map."""
    if not ref:return 'missing'
    if tuple(ref['shape'])!=gray.shape[::-1]:return 'size'
    h,w=gray.shape
    pts,patches=ref['points'],ref['tiles']
    valid,precise,offsets=[],[],[]
    visible=0
    for (x,y),tile in zip(pts,patches):
        # A reference saved while the pad was elsewhere may now be covered.
        if pad and pad['score']>=.81 and math.hypot(x-pad['x'],y-pad['y'])<=1.18*pad['r']:
            continue
        visible+=1
        roi=gray[y-10:y+11,x-10:x+11]
        _,score,_,(u,v)=cv.minMaxLoc(cv.matchTemplate(roi,tile,cv.TM_CCOEFF_NORMED))
        if score<=.80:continue
        dx,dy=u-4,v-4
        offsets.append((dx,dy))
        if dx*dx+dy*dy<=5:valid.append((x,y))
        if score>.91 and dx*dx+dy*dy<=1:precise.append((x,y))
    if len(offsets)>=8:
        delta=np.median(offsets,axis=0)
        if delta@delta>5:return 'shift'
    if len(valid)>=max(8,visible*.35) and np.ptp(np.array(valid)[:,0])>.21*w:
        return 'ok'
    # A hand or a moved keyboard can hide a dense group of features.
    # Only accept a smaller set when many near-exact positions agree across
    # the frame, rather than relying on a single object in one corner.
    if len(precise)>=max(12,visible*.18) and len(precise)>=.8*len(offsets):
        points=np.array(precise)
        span=np.ptp(points,axis=0)
        sectors=np.bincount((points[:,0]>=w/2).astype(int)+2*(points[:,1]>=h/2))
        if span[0]>.45*w and span[1]>.40*h and np.count_nonzero(sectors>=2)>=3:
            return 'ok'
    return 'obscured'


def aligned(gray,ref,pad=None):
    return check_view(gray,ref,pad)=='ok'


class DeskMap:
    def __init__(self,root,crop):
        self.file=Path(root)/'desk-map.json'
        self.data=dict(version=1,crop=list(crop))
        self.problem=''
        if self.file.exists():
            try:
                self.data=json.loads(self.file.read_text(encoding='utf8'))
                if self.data['version']!=1:raise ValueError()
                l,t,r,b=self.data['crop']
                if not (0<=l<r<=1 and 0<=t<b<=1):raise ValueError()
                self.unpack()
            except Exception:
                self.data=dict(version=1,crop=list(crop))
                self.problem='Nie można odczytać mapy · jazda zablokowana'

    def unpack(self):
        d=self.data
        park=Parking()
        park.guard=bool(self.problem)
        if 'zone' in d:
            park.set_zone(d['zone'],tuple(d['size']))
            park.dock=d.get('dock')
            if park.dock:
                for p in (park.dock['end'],park.dock['stage']):
                    if len(p)!=2 or not all(map(math.isfinite,p)):raise ValueError()
                if not math.isfinite(park.dock['a']):raise ValueError()
        ref=d.get('reference')
        if ref:
            ref=dict(ref,tiles=decode_image(ref['patches']).reshape(-1,13,13))
        model=d.get('model')
        if model:
            pad,mask=decode_image(model['pad']),decode_image(model['mask'])
            model=PadModel(pad,mask,model['a'])
        return park,model,ref

    def write(self,**changes):
        old=self.data
        self.data={k:v for k,v in {**old,**changes}.items() if v is not None}
        try:
            self.unpack()
            temp=self.file.with_suffix('.tmp')
            temp.write_text(json.dumps(self.data,allow_nan=False),encoding='utf8')
            temp.replace(self.file)
            self.problem=''
        except Exception:
            self.data=old
            raise

    def save_model(self,model):
        self.write(model=dict(pad=encode_image(np.where(model.mask,model.img,0)),
                              mask=encode_image(model.mask),a=model.heading,r=model.r))

    def save_zone(self,vertices,gray,pad):
        test=Parking()
        test.set_zone(vertices,gray.shape[::-1])
        self.write(zone=test.zone.tolist(),size=list(gray.shape[::-1]),reference=background(gray,pad))

    def recrop(self,crop):
        d=self.data
        if 'zone' not in d:
            self.write(crop=crop)
            return
        w,h=d['size']
        l,t,r,b=d['crop']
        x,y,u,v=crop
        sw,sh=VIEW_SIZE
        if (w,h)!=(round(r*sw)-round(l*sw),round(b*sh)-round(t*sh)):
            sw,sh=round(w/(r-l)),round(h/(b-t))
        dx,dy=round(l*sw)-round(x*sw),round(t*sh)-round(y*sh)
        def shift(p):return [p[0]+dx,p[1]+dy]
        size=[round(u*sw)-round(x*sw),round(v*sh)-round(y*sh)]
        zone=list(map(shift,d['zone']))
        if any(not (0<=a<=size[0] and 0<=b<=size[1]) for a,b in zone):
            raise ValueError('Kadr ucina zapisaną granicę. Poszerz go.')
        dock=d.get('dock')
        if dock:dock=dict(dock,end=shift(dock['end']),stage=shift(dock['stage']))
        self.write(crop=crop,size=size,zone=zone,dock=dock,reference=None)
