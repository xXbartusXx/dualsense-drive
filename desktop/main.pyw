import sys, time, json, os, math
from pathlib import Path
from PySide6.QtCore import QObject, QUrl, QTimer, Qt, Slot, QLockFile, QDir
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage
from PySide6.QtWebChannel import QWebChannel
from driver import Drive, Camera
from telemetry import Telemetry
from bt_wave import directional,decode,encode,special,unpack,custom,BEEP
from reverse import Reverse,REVERSE
from parking import coords, MAX_ZONE_POINTS
from deskmap import DeskMap,background
from forward import Forward
from course import Course, Turn
from diagnostics import record_failure

ROOT=Path(__file__).parent.resolve()

def turn_direction(mode):
    if not directional(mode):return 0
    hz,phase=decode(mode)
    delta=phase-(21 if hz==62 else 12)
    return 0 if abs(delta)<17 else (1 if delta>0 else -1)


class Link(QObject):
    def __init__(self,window,drive,cam):
        super().__init__(window)
        self.window=window
        self.drive=drive
        self.cam=cam
        self.api=cam.api
        self.map=DeskMap(self.api.root,cam.crop)
        self.signal_file=self.api.root/'signals.json'
        if self.signal_file.exists():
            try:
                options=json.loads(self.signal_file.read_text(encoding='utf8'))
                self.drive.indicators=options.get('indicators') is True
                self.drive.reverse_sound=options.get('sound') is True and bool(BEEP)
            except (OSError,ValueError,AttributeError):pass
        self.direct=True
        self.forward=Forward()
        self.turn=Turn()
        self.adaptive_turn=True
        self.restore_map()
        # Optional recovery preview only. A draft can never replace the guard
        # or write the map until the operator explicitly closes the outline.
        self.zone_draft=None
        raw=os.environ.pop('ASTRA_ZONE_DRAFT','')
        if raw and self.park.view:
            try:
                draft=json.loads(raw)
                coords(draft,*self.park.view)
                if 3<=len(draft)<=MAX_ZONE_POINTS:self.zone_draft=draft
            except (TypeError,ValueError):
                pass
        self.map_epoch=cam.epoch
        self.last_tick=time.perf_counter()
        self.testing=False
        self.reverse=None
        self.reference=None
        self.correction=0
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30)
        self.last=0
        self.seen=0
        self.started=time.perf_counter()

    def recent(self):
        return time.perf_counter()-self.seen<.5

    def wait_for_pad(self,note,held=False):
        self.drive.stop()
        self.forward.reset()
        self.park.hold(note,held)

    def repeat_sensor(self,rec,now,gap):
        # The camera thread and IMU continue publishing while Chromium sleeps.
        imu=self.drive.imu
        packet=imu.packet if imu else None
        if not self.drive.info[0] or not self.drive.wave:
            self.wait_for_pad('Czekam na Bluetooth')
            return
        if not packet or now-packet[0]>.20 or not packet[2].get('calibrated'):
            self.wait_for_pad('Czekam na czujniki pada')
            return
        if gap>.22 or not rec or not rec[8] or now-rec[1]>.22 or now-rec[8]['changed']>.32:
            self.wait_for_pad('Czekam na świeży obraz')
            return
        pad=rec[8]['pad']
        sensor=packet[2]
        if (not pad or pad['score']<.81 or pad.get('hands') or sensor.get('lifted')
                or now<self.drive.input_until):
            self.wait_for_pad('Czekam na odłożenie pada',held=True)
            return
        error=self.park.check(rec,self.cam.config,now,recover=True) or self.park.route_error(pad)
        if error:
            self.wait_for_pad(error)
            return
        return sensor

    def tick(self):
        now=time.perf_counter()
        gap=now-self.last_tick
        self.last_tick=now
        park=self.park
        rec=self.api.current()
        if self.map_epoch!=self.cam.epoch:
            self.map_epoch=self.cam.epoch
            if park.repeat:
                self.wait_for_pad('Sprawdzam kadr po ponownym połączeniu')
                return
            self.halt()
        if park.repeat:
            sensor=self.repeat_sensor(rec,now,gap)
            if sensor is None:return
        elif park.check(rec,self.cam.config,now) or ((park.auto or park.phase) and park.route_error(rec[8]['pad'])):
            if park.auto or park.phase or self.drive.cmd[0]:self.halt()
            return
        if (park.auto or park.phase) and now>=park.manual_until:
            if not park.repeat and (gap>.22 or self.seen<now-.23 or not self.window.isActiveWindow()
                 or self.window.isMinimized() or not self.drive.info[0] or not self.drive.wave
                 or not rec or not rec[7].get('calibrated')):
                self.halt()
                park.note='STOP · sprawdź obraz, BT i czujniki'
                return
            try:
                pad=rec[8]['pad']
                # Use fused yaw for pursuit, while keeping the measured shell
                # at its actual camera location for clearance checks.
                if rec[7].get('calibrated') and rec[7].get('raw_heading') is not None:
                    pad=dict(pad,a=rec[7]['raw_heading'])
                mode=park.step(now,pad,sensor if park.repeat else rec[7],now<self.drive.input_until)
                if mode is None:
                    self.drive.stop()
                    if not park.phase:self.forward.reset()
                else:
                    turn=turn_direction(mode)
                    # Boundary recovery only permits straight travel. An
                    # alternating turn profile would invalidate its prediction.
                    if park.escape:self.forward.reset()
                    else:mode=self.forward.apply(mode,pad,now,pose=rec[7])
                    if mode is None:
                        reason=self.forward.note
                        self.drive.stop()
                        if self.forward.stalled or park.repeat:park.retry(now,reason)
                        else:park.stop(reason)
                        self.forward.reset()
                    else:self.drive.set(park.power*park.gain,park.power*park.gain,mode,turn)
            except Exception as exc:
                self.halt()
                record_failure('parkowanie',exc)
                park.note='STOP · błąd manewru · '+type(exc).__name__
            return
        test=self.api.test if self.api else None
        if not test:
            if self.testing:self.halt()
            return
        l,r,mode,until,serial,assist=test
        rec=self.api.current()
        if (time.perf_counter()>=until or not rec or not self.recent() or not self.window.isActiveWindow()
            or self.window.isMinimized() or not rec[7]['tracked'] or rec[7]['id']!=serial or not self.drive.info[0]
            or rec[7]['distance']>9 or abs(rec[7]['rotation'])>3.5 or rec[7]['inliers']<.52):
            self.halt()
            return
        self.testing=True
        self.steer(l,r,mode,assist)

    def restore_map(self):
        self.park,model,ref=self.map.unpack()
        self.park.direct=self.direct
        self.cam.crop=tuple(self.map.data['crop'])
        rev=self.cam.config[0]+1
        self.cam.config=(rev,model,rev if self.park.guard else 0,ref)

    @Slot(str,str,result=str)
    def parking(self,action,raw):
        self.halt()
        park=self.park
        try:
            data=json.loads(raw)
            if action=='direct':
                self.direct=park.direct=bool(data)
                park.path=[]
                return ''
            if action=='edit':
                park.edit=True
                return ''
            if action=='cancel':
                park.edit=False
                return ''
            if action=='crop':
                l,t,r,b=data
                if not (0<=l<r<=1 and 0<=t<b<=1 and r-l>=.22 and b-t>=.3):
                    raise ValueError('Kadr jest za mały')
                self.map.recrop((l,t,r,b))
                self.restore_map()
                self.camera(self.cam.target[0])
                return ''
            rec=self.api.current()
            if not rec or not rec[8] or time.perf_counter()-rec[8]['changed']>.32:
                raise ValueError('Potrzebny bieżący obraz Iriun')
            v=rec[8]
            pad=v['pad']
            if action=='confirm':
                if park.view!=rec[3:5]:raise ValueError('Przywróć poprzedni format obrazu')
                self.map.write(reference=background(rec[9],pad))
                self.restore_map()
                return ''
            if action in ('zone','dock'):
                pts=coords(data,*rec[3:5])
                if action=='zone':
                    self.map.save_zone(pts,rec[9],pad)
                else:
                    if park.zone is None:raise ValueError('Najpierw ustaw granicę')
                    radius=self.map.data.get('model',{}).get('r')
                    if not pad and not radius:raise ValueError('Czekam na pada')
                    edited=self.map.unpack()[0]
                    edited.set_dock(pts,pad or {'r':radius},save_only=True)
                    self.map.write(dock=edited.dock)
                self.restore_map()
                return ''
            if action in ('auto','home','repeat'):
                repeat=action=='repeat'
                now=time.perf_counter()
                # Arming repeat only requires a verified map. Pose and route
                # are checked again every native tick before motion is allowed.
                if repeat:error=park.check_view(rec,self.cam.config,now)
                else:error=park.check(rec,self.cam.config,now) or park.route_error(pad)
                if error:raise ValueError(error)
                if not self.drive.wave or not self.drive.imu or (not repeat and not rec[7].get('calibrated')):
                    raise ValueError('Potrzebny Bluetooth i kalibracja czujników')
                if not self.window.isActiveWindow():raise ValueError('Aktywuj okno')
                if not repeat and (time.perf_counter()<self.drive.input_until or rec[7]['vibration_rms']>.32):
                    raise ValueError('Odłóż pada i poczekaj na spoczynek')
                park.arm(action=='auto',float(data),repeat=repeat)
                return ''
            raise ValueError('Nieznana akcja')
        except (ValueError,TypeError,KeyError,OSError) as exc:
            return str(exc)

    def steer(self,l,r,mode,assist,straight=False):
        rec=self.api.current() if self.api else None
        pose=rec[7] if rec else {}
        fast=special(mode) and unpack(mode)[2]==48 and not self.testing
        straight=straight or fast
        if not straight:self.forward.reset()
        if straight or mode==REVERSE:self.turn.reset()
        self.correction=0
        if mode==REVERSE:
            self.reference=None
            if self.reverse is None:self.reverse=Reverse()
            signal=self.reverse.update(pose,rec[3] if rec else 960,time.perf_counter())
            if signal is None or not self.drive.wave:
                self.drive.stop()
                reason=self.reverse.reason or 'BRAK BT'
                self.window.page().runJavaScript("window.reverseStop?.("+json.dumps(reason)+")")
                if self.testing:self.halt()
                return
            self.drive.set(l,r,signal)
            return
        self.reverse=None
        if not assist:
            self.reference=None
        elif pose.get('tracked'):
            if self.reference is None:self.reference=Course()
            err,angle_trim=self.reference.measure(pose,self.api.view,rec[3],time.perf_counter())
            if abs(err)>=3:
                self.drive.stop()
                self.window.page().runJavaScript("window.headingStop?.()")
                self.halt()
                return
            # On this desk the left channel turned the pad clockwise.
            rate=max(-8,min(8,pose.get('yaw_rate',0)))
            projected=err+(.10*rate if rate*err>0 and abs(err)>.18 else 0)
            if directional(mode) or special(mode):
                freq,turn=unpack(mode)[:2] if special(mode) else decode(mode)
                self.correction=angle_trim
                adjusted=max(-90,min(90,turn+angle_trim))
                signal=custom(freq,adjusted,unpack(mode)[2]) if special(mode) else encode(freq,adjusted)
                self.manual_signal(l,r,signal,straight,rec)
                return
            trim=min(.53,max(0,abs(projected)-.30)*.245)
            self.correction=round(100*trim)*(1 if err>0 else -1)
            if err>0:l*=1-trim
            else:r*=1-trim
        elif self.reference is not None:
            self.window.page().runJavaScript("window.releaseDrive?.()")
            self.halt()
            return
        self.manual_signal(l,r,mode,straight,rec)

    def manual_signal(self,l,r,mode,straight,rec):
        if straight and rec and rec[8]:
            fast=special(mode) and unpack(mode)[2]==48
            if fast:mode=encode(62,unpack(mode)[1]+9)
            mode=self.forward.apply(mode,rec[8]['pad'],time.perf_counter(),straight=True,pose=rec[7],fast=fast)
            if mode is None:
                reason=self.forward.note
                self.halt()
                self.park.note=reason
                self.window.page().runJavaScript('window.releaseDrive?.()')
                return
        elif rec and rec[8] and not self.testing and not straight:
            mode=self.turn.apply(mode,rec[7],time.perf_counter(),self.adaptive_turn)
            if mode is None:
                reason=self.turn.note
                self.halt()
                self.park.note=reason
                self.window.page().runJavaScript('window.releaseDrive?.()')
                return
        turn=turn_direction(mode)
        if not directional(mode) and not special(mode) and self.reference is None and abs(l-r)>.15*max(l,r):
            turn=1 if l>r else -1
        self.drive.set(l,r,mode,0 if straight else turn)

    @Slot(result=str)
    def signalOptions(self):
        return json.dumps([self.drive.indicators,self.drive.reverse_sound,bool(BEEP)])

    @Slot(bool,bool,bool,result=str)
    def setSignals(self,lights,sound,demo):
        self.halt()
        if sound and not BEEP:return 'Brak pliku dźwięku cofania'
        try:
            self.signal_file.write_text(json.dumps(dict(indicators=lights,sound=sound)),encoding='utf8')
        except OSError:return 'Nie udało się zapisać ustawień'
        self.drive.indicators=lights
        self.drive.reverse_sound=sound
        if demo:
            if not self.drive.wave:return 'Połącz DualSense przez Bluetooth'
            if not (lights or sound):return 'Włącz przynajmniej jeden sygnał'
            self.drive.demo=time.perf_counter()
        return ''

    @Slot(bool,bool)
    def view(self,rot,mirror):
        if self.api:self.api.view=(-1 if rot!=mirror else 1,-1 if rot else 1)

    @Slot()
    def resetTrail(self):
        self.api.pick('zero')

    @Slot(int)
    def camera(self,quality):
        if quality not in (-1,0,1,2,3):return
        self.halt()
        self.park.edit=False
        self.seen=0
        self.started=time.perf_counter()
        self.cam.select(quality if quality>=0 else None)

    @Slot(result=str)
    def frame(self):
        rec=self.cam.latest
        if not rec or rec[0]!=self.cam.target:
            if time.perf_counter()-self.started>7: return json.dumps({'error':'Brak obrazu z kamery.'})
            return ''
        if not rec[2]:return json.dumps({'error':self.cam.note})
        if time.perf_counter()-rec[1]>.6:
            return json.dumps({'error':'Obraz zatrzymany. Sprawdź kamerę.'})
        if self.last==rec[1]:return ''
        self.last=self.seen=rec[1]
        mode=self.drive.playing
        parking=self.park.status()
        if self.zone_draft and rec[8] and self.park.view==rec[3:5]:
            parking['draft']=self.zone_draft
            self.zone_draft=None
        if self.turn.note and self.drive.playing is not None:
            parking['note']=self.turn.note
        if self.forward.note and (self.drive.playing is not None or self.park.phase):
            parking['note']=self.forward.note
        parking['block']=self.park.check(rec,self.cam.config,time.perf_counter(),recover=self.park.repeat)
        if rec[8] and self.park.dock and rec[8]['pad']:
            parking['routeError']=self.park.route_error(rec[8]['pad'])
            if parking['routeError'] and not self.park.edit:parking['block']=parking['routeError']
            parking['route']=[] if parking['block'] else self.park.display_route(rec[8]['pad'],time.perf_counter())
        if self.map.problem:parking['block']=self.map.problem
        parking['crop']=self.cam.crop
        freq=decode(mode)[0] if directional(mode) else unpack(mode)[0] if special(mode) else None
        return json.dumps(dict(parking=parking,scene=rec[8],jpeg=rec[2],w=rec[3],h=rec[4],fps=rec[5],point=rec[6],pose=rec[7],test=self.testing,trim=self.correction,phase=directional(mode) or special(mode),driveHz=freq))

    @Slot(result=str)
    def state(self):
        return json.dumps((*self.drive.info,self.drive.playing,self.drive.wave is not None))

    @Slot(float,float,int,float,bool,bool,bool)
    def motors(self,l,r,hz,issued,assist,straight,adaptive_turn=True):
        self.adaptive_turn=adaptive_turn
        if self.testing:self.halt()
        now=time.perf_counter()
        rec=self.api.current()
        age=time.time()*1000-issued
        if self.park.repeat and (not self.window.isActiveWindow() or self.window.isMinimized()
                                 or not self.recent() or not -30<=age<130):
            self.neutral()
            return
        if (not rec or self.park.check(rec,self.cam.config,now)
                or rec[8] and now-rec[8]['changed']>.32):
            if self.park.repeat:self.wait_for_pad('Sprawdzam pozycję pada')
            else:self.halt()
            return
        self.park.manual(now)
        if (self.drive.info[0] and self.window.isActiveWindow() and not self.window.isMinimized()
            and self.recent() and -30<=age<130):
            try:self.steer(l,r,hz,assist,straight)
            except Exception as exc:
                self.halt()
                record_failure('sterowanie',exc)
                self.park.note='STOP · błąd sterowania · '+type(exc).__name__
                self.window.page().runJavaScript('window.releaseDrive?.()')
        else:self.halt()

    @Slot()
    def halt(self):
        self.drive.demo=0.
        self.park.stop()
        self.neutral()

    @Slot()
    def previewLost(self):
        if not self.park.repeat:
            self.halt()
            self.park.edit=False

    @Slot()
    def neutral(self):
        if self.park.repeat and self.park.phase:return
        self.forward.reset()
        self.turn.reset()
        if self.park.phase:self.park.stop()
        if self.api:self.api.test=None
        self.reverse=None
        self.testing=False
        self.reference=None
        self.correction=0
        self.drive.stop()

class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self,url,kind,main):
        return url==QUrl.fromLocalFile(str(ROOT/'index.html'))

class Window(QWebEngineView):
    def __init__(self,drive,cam):
        super().__init__()
        self.setWindowTitle('DualSense Drive')
        self.setWindowIcon(QIcon(str(ROOT/'icon.svg')))
        self.setMinimumSize(820,570)
        size=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1200,int(size.width()*.91)),min(850,int(size.height()*.91)))
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setPage(LocalPage(self))
        self.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
        self.channel=QWebChannel(self)
        self.link=Link(self,drive,cam)
        self.channel.registerObject('bridge',self.link)
        self.page().setWebChannel(self.channel)
        self.load(QUrl.fromLocalFile(str(ROOT/'index.html')))
        QApplication.instance().applicationStateChanged.connect(self.focus_change)
        self.renderProcessTerminated.connect(lambda *_: self.link.halt())

    def focus_change(self,state):
        if state!=Qt.ApplicationActive:
            if self.link.park.repeat:self.link.neutral()
            else:self.link.halt()
            self.page().runJavaScript('window.releaseDrive?.()')

    def closeEvent(self,event):
        self.link.halt()
        super().closeEvent(event)

def self_test():
    """Check resources and Qt startup without opening hardware or the API."""
    from tempfile import TemporaryDirectory
    import ctypes, pygame
    from cv2_enumerate_cameras import enumerate_cameras
    from vision import PadModel
    ctypes.CDLL(str(Path(pygame.__file__).with_name('SDL2.dll')))
    for model in ('DualSense.npz','DualSenseDesk.npz'):
        PadModel.default(696,model)
    if len(BEEP)!=64: return 2
    with TemporaryDirectory() as temp:
        os.environ['LOCALAPPDATA']=temp
        app=QApplication(sys.argv)
        drive,cam=Drive(),Camera()
        cam.api=Telemetry(cam,drive)
        win=Window(drive,cam)
        def loaded(ok):
            if not ok: return app.exit(3)
            win.page().runJavaScript(
                "typeof drawParking==='function' && typeof mix==='function' && !!bridge",
                lambda ready:app.exit(0 if ready else 4))
        win.loadFinished.connect(lambda ok: QTimer.singleShot(800,lambda:loaded(ok)))
        QTimer.singleShot(20000,lambda:app.exit(5))
        return app.exec()

if __name__=='__main__':
    if '--self-test' in sys.argv: sys.exit(self_test())
    app=QApplication(sys.argv)
    app.setApplicationName('DualSense Drive')
    lock=QLockFile(QDir.tempPath()+'/AstraDrive_local.lock')
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.information(None,'DualSense Drive','Panel jest już otwarty. Przejdź do niego przez Alt+Tab.')
        sys.exit(0)
    drive=Drive()
    cam=Camera()
    cam.api=Telemetry(cam,drive,'--calibrate' in sys.argv)
    cam.api.start()
    win=Window(drive,cam)
    cam.start()
    drive.start()
    win.showMaximized()
    try:app.exec()
    finally:
        drive.stop()
        drive.done.set()
        cam.done.set()
        drive.join(2)
        cam.join(2)
        cam.api.close()
        lock.unlock()

