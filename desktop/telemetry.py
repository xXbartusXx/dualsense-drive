import json,time,threading,os,secrets,math,base64
import collections
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import cv2 as cv
import numpy as np
from bt_wave import is_wave,directional,decode,special,unpack
from reverse import REVERSE

class Telemetry:
    def __init__(self,cam,drive,testing=False):
        self.cam,self.drive=cam,drive
        self.view=(-1,-1)
        self.samples=collections.deque(maxlen=3600)
        self.lock=threading.Lock()
        self.last=0
        self.test_until=time.perf_counter()+600 if testing else 0
        self.test=None
        self.busy=False
        self.root=Path(os.environ['LOCALAPPDATA'])/'AstraDrive'
        self.root.mkdir(parents=True,exist_ok=True)
        self.log=self.root/'motion.jsonl'
        self.addr=self.root/'api.json'
        self.token=secrets.token_urlsafe(32)
        self.fault=None
        self.fresh=0
        self.baseline=None
        self.yaw_history=collections.deque(maxlen=32)
        self.session=secrets.token_hex(4)

    def record(self,pose,now,w,h):
        sensor=getattr(self.drive,'imu',None)
        packet=sensor.packet if sensor else None
        if packet and abs(now-packet[0])<.20:
            stamp,serial,data=packet
            pose.update(data)
            if pose['tracked'] and data['calibrated']:
                sign=self.view[0]*self.view[1]
                key=(serial,pose['id'],self.view)
                yaw=data['yaw_integral']*sign
                if not self.baseline or self.baseline[0]!=key:
                    self.baseline=(key,yaw-pose['rotation'])
                    self.yaw_history.clear()
                    self.last_yaw=yaw
                    self.fused=pose['rotation']
                pred=self.fused+yaw-self.last_yaw
                self.last_yaw=yaw
                # Vibration blurs individual frames. Trust the integrated gyro
                # more while moving, and re-anchor to the camera at rest.
                weight=.87 if data['vibration_rms']>1. else .66
                observed=pose['rotation']
                if 'match_score' in pose:
                    # The wireless camera trails the IMU. Extrapolate by
                    # the measured signed rotation, never by acceleration.
                    history=self.yaw_history
                    if history and stamp-history[-1][0]>.15:history.clear()
                    history.append((stamp,yaw))
                    while len(history)>1 and history[1][0]<=stamp-.16:history.popleft()
                    observed+=max(-1.2,min(1.2,yaw-history[0][1]))
                self.fused=observed+weight*max(-1.5,min(1.5,pred-observed))
                pose['view_sign']=sign
                pose['gyro_turn']=round(yaw-self.baseline[1],2)
                pose['fused_turn']=round(self.fused,2)
                pose['raw_heading']+=sign*(pose['fused_turn']-pose['rotation'])
                if pose.get('heading') is not None:
                    pose['heading']=round((pose['heading']+pose['fused_turn']-pose['rotation'])%360,2)
        ts,l,r,mode=self.drive.cmd
        if now-ts>.16:l=r=0
        active=bool(l or r)
        if pose['tracked'] and (now-self.last>=(.047 if active or now-self.fresh<1 else .25) or active!=self.busy):
            self.last=now
            if active:self.fresh=now
            self.busy=active
            row=dict(t=round(time.time(),3),session=self.session,width=w,height=h,L=round(l,3),R=round(r,3),
                     profile=self.drive.playing if active else None,**pose)
            if directional(row['profile']):
                row['hz'],row['steering_deg']=decode(row['profile'])
            elif special(row['profile']):
                row['hz'],row['steering_deg'],row['shape']=unpack(row['profile'])
            elif is_wave(row['profile']):
                row['hz']=row['profile']%1000
            with self.lock:
                self.samples.append(row)
                try:
                    if self.log.exists() and self.log.stat().st_size>8_000_000:
                        self.log.replace(self.root/'motion.previous.jsonl')
                    with self.log.open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
                except OSError:self.fault='Zapis logu niedostępny'

    def current(self):
        rec=self.cam.latest
        if not rec or rec[0]!=self.cam.target or not rec[2] or time.perf_counter()-rec[1]>.55:return None
        return rec

    def status(self):
        rec=self.current()
        data=dict(camera=bool(rec),connected=self.drive.info[0],classic=self.drive.classic is not None,
                  active=self.drive.playing is not None,view=self.view,log_error=self.fault,
                  wave=self.drive.wave is not None,blocks=self.drive.wave.sent if self.drive.wave else 0)
        if rec:data.update(width=rec[3],height=rec[4],fps=rec[5],**rec[7])
        return data

    def pick(self,p):
        with self.cam.lock:self.cam.pick=p

    def route(self,method,path,body):
        if method=='GET':
            if path=='/status':return self.status()
            if path=='/logs':
                with self.lock:return list(self.samples)
            if path=='/frame.jpg':
                rec=self.current()
                if not rec:raise ValueError('offline')
                img=cv.imdecode(np.frombuffer(base64.b64decode(rec[2]),np.uint8),1)
                sx,sy=self.view
                return cv.imencode('.jpg',img[::sy,::sx])[1].tobytes()
        if method=='POST':
            rec=self.current()
            if path=='/end-test':
                self.test_until=0
                self.test=None
                return {'ok':True}
            if not rec:raise ValueError('offline')
            if path=='/mark':
                if rec[0][0]==3:raise ValueError('automatic tracking')
                w,h=rec[3:5]
                sx,sy=self.view
                def coords(x,y):
                    if not (0<x<w and 0<y<h):raise ValueError('outside image')
                    return (x/w if sx>0 else 1-x/w,y/h if sy>0 else 1-y/h)
                x,y=coords(body['x'],body['y'])
                angle=None
                if 'front' in body:
                    a,b=coords(*body['front'])
                    if math.hypot((b-y)*h,(a-x)*w)<9:raise ValueError('front too close')
                    angle=math.degrees(math.atan2((b-y)*h,(a-x)*w))
                radius=float(body.get('radius',w*.076))
                if not .035*w<=radius<=.16*w:raise ValueError('radius out of bounds')
                self.pick((x,y,angle,radius/w))
                return {'queued':True}
            if path=='/reset' and rec[7]['tracked']:
                self.pick('zero')
                return {'queued':True}
            if path=='/pulse' and time.perf_counter()<self.test_until:
                l,r,ms=body['L'],body['R'],body['ms']
                profile=body.get('profile',40)
                if self.test or self.drive.playing is not None or not rec[7]['tracked']:raise ValueError('busy or untracked')
                if not(0<=l<=1 and 0<=r<=1 and 50<=ms<=1400 and (profile in (40,41,42) or (self.drive.wave and (profile==REVERSE or is_wave(profile))))):raise ValueError('limits')
                self.test=(l,r,profile,time.perf_counter()+ms/1000,rec[7]['id'],bool(body.get('assist',l==r)))
                return {'queued':True}
        raise ValueError('unknown route')

    def start(self):
        api=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def handle_one(self):
                if self.headers.get('Origin') or not secrets.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+api.token).encode()):
                    self.send_error(403)
                    return
                try:
                    n=int(self.headers.get('Content-Length',0))
                    if not 0<=n<=1200:raise ValueError()
                    result=api.route(self.command,self.path,json.loads(self.rfile.read(n) or '{}'))
                except Exception:
                    self.send_error(400)
                    return
                pic=isinstance(result,bytes)
                data=result if pic else json.dumps(result,ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Type','image/jpeg' if pic else 'application/json; charset=utf-8')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET=do_POST=handle_one
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.addr.write_text(json.dumps(dict(url='http://127.0.0.1:'+str(self.server.server_port),token=self.token)),encoding='utf8')
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.addr.unlink(missing_ok=True)

