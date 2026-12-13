"""Exercise the native timer and motion planner without opening BT or a camera."""
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from PySide6.QtCore import QObject,Qt
from driver import Drive
from forward import Forward
from parking import Parking,SET_DOWN
from reverse import STEPS
from test_parking import RESTING


app=runpy.run_path(str(Path(__file__).with_name('main.pyw')))
Link=app['Link']


class RepeatTests(unittest.TestCase):
    def setUp(self):
        self.pad=dict(x=100.,y=100.,a=0.,r=42,score=.98)
        p=self.park=Parking()
        p.set_zone([(40,10),(260,10),(260,190),(40,190)],(300,200))
        p.set_dock([(150,100),(180,100)],self.pad)
        p.arm(True,.7,repeat=True)
        link=self.link=Link.__new__(Link)
        QObject.__init__(link)
        link.park=p
        link.forward=Forward()
        link.turn=app['Turn']()
        link.adaptive_turn=True
        link.drive=self.drive=Drive()
        self.drive.info=(True,'','Bluetooth')
        self.drive.wave=object()
        self.drive.imu=SimpleNamespace(packet=None)
        self.scene=dict(stable=True,rev=1,anchor=1,pad=self.pad)
        link.cam=SimpleNamespace(epoch=1,config=(1,None,1))
        link.map_epoch=1
        link.last_tick=10.
        link.seen=0
        link.testing=False
        link.reference=None
        link.window=Mock()
        link.window.isActiveWindow.return_value=False
        link.window.isMinimized.return_value=True
        link.window.link=link
        link.api=SimpleNamespace(test=None,current=lambda:self.rec)
        self.now=10.

    def tick(self,n=1,*,imu=RESTING,delay=0.,offline=False):
        for _ in range(n):
            self.now+=.03
            self.scene['changed']=self.now-delay
            self.rec=None if offline else (None,self.now,True,300,200,None,None,imu,self.scene)
            self.drive.imu.packet=(self.now,1,imu)
            with patch('time.perf_counter',return_value=self.now):
                self.link.tick()
        return self.drive.cmd[3]

    def test_background_without_preview_and_explicit_stop(self):
        self.assertTrue(self.tick(24))
        app['Window'].focus_change(self.link.window,Qt.ApplicationInactive)
        self.link.neutral()
        self.link.previewLost()
        self.assertTrue(self.drive.cmd[0] and self.park.repeat and self.park.phase)
        self.assertTrue(self.tick())
        self.link.halt()
        self.assertFalse(self.tick(40) or self.park.repeat)

    def test_manual_bluetooth_indicators_follow_turn(self):
        for l,r,mode,sign in ((1,0,40,1),(0,1,40,-1),(1,1,40,0),
                              (1,1,app['encode'](60,90),1),(1,1,app['encode'](60,-90),-1)):
            self.link.manual_signal(l,r,mode,False,None)
            self.assertEqual(self.drive.turn,sign)

    def test_foreground_only_modes_still_stop(self):
        for auto in (False,True):
            self.park.arm(auto,.7)
            self.link.seen=self.now
            self.assertFalse(self.tick() or self.park.auto or self.park.phase)

    def test_playing_occlusion_and_put_down(self):
        self.assertTrue(self.tick(24))
        self.scene.update(pad=None,stable=False)
        self.assertFalse(self.tick(60))
        self.assertTrue(self.park.repeat and self.park.status()['held'])
        self.scene.update(pad=self.pad,stable=True)
        self.pad['hands']=True
        self.assertFalse(self.tick(30))
        self.pad['hands']=False
        self.assertFalse(self.tick(30,imu=dict(RESTING,lifted=True)))
        self.drive.input_until=self.now+.45
        self.assertFalse(self.tick(10))
        self.drive.input_until=0
        self.assertFalse(self.tick(int(SET_DOWN/.03)))
        self.assertTrue(self.tick(3))
        self.assertFalse(self.park.held)

    def test_arm_while_playing_and_resume_when_visible(self):
        self.link.window.isActiveWindow.return_value=True
        self.scene['pad']=None
        self.tick()
        with patch('time.perf_counter',return_value=self.now):
            self.assertEqual(self.link.parking('repeat','0.7'),'')
        self.assertFalse(self.tick(40))
        self.scene['pad']=self.pad
        self.assertTrue(self.tick(24))

    def test_camera_and_bt_loss_require_fresh_readings(self):
        self.assertTrue(self.tick(24))
        self.assertFalse(self.tick(delay=.4))
        self.assertFalse(self.tick(3,offline=True))
        self.link.cam.epoch+=1
        self.assertFalse(self.tick())
        self.scene.update(stable=False,view='shift')
        self.assertFalse(self.tick(30))
        self.scene['stable']=True
        self.drive.wave=None
        self.assertFalse(self.tick(40))
        self.drive.wave=object()
        self.assertFalse(self.tick(20))
        self.assertTrue(self.tick(4))

    def test_small_overhang_recovers_inward_then_replans(self):
        for x,dx in ((245,-.12),(62,.15)):
            self.park.arm(True,.7,repeat=True)
            self.pad['x']=x
            self.assertFalse(self.tick())
            self.assertTrue(self.park.check(self.rec,self.link.cam.config,self.now))
            for i in range(160):
                mode=self.tick()
                if mode:
                    self.assertEqual(mode in STEPS,dx<0)
                    self.pad['x']+=dx
                if self.park.clear((self.pad['x'],100),42):break
            else:self.fail('did not return inside')
            self.assertFalse(self.tick())
            self.assertTrue(self.park.repeat)
            self.assertTrue(self.tick(24))

    def test_large_overhang_or_parallel_to_edge_waits(self):
        for x,a in ((252,0),(69,90)):
            self.pad.update(x=x,a=a)
            self.park.arm(True,.7,repeat=True)
            for _ in range(50):self.assertFalse(self.tick())
            self.assertTrue(self.park.repeat)

    def test_wrong_way_recovery_brakes(self):
        self.pad['x']=243.5
        self.assertIn(self.tick(32),STEPS)
        self.pad['x']+=.2
        self.assertIn(self.tick(),STEPS)
        self.pad['x']+=1.2
        self.assertFalse(self.tick())
        self.assertTrue(self.park.repeat)
        self.assertIn('za linię',self.park.note)
        for _ in range(40):self.assertFalse(self.tick())
        self.pad['x']=243.5
        self.assertFalse(self.tick())
        self.assertIn(self.tick(9),STEPS)

    def test_edge_recovery_keeps_pulsing_past_seven_seconds(self):
        for start,delta in ((245,-.004),(62,.004)):
            self.park.arm(True,.7,repeat=True)
            self.pad.update(x=start,a=0)
            late=[]
            for i in range(450):
                mode=self.tick()
                if mode:
                    self.assertEqual(mode in STEPS,delta<0)
                    self.pad['x']+=delta
                    if i>300:late.append(i)
                self.assertNotIn('ponowię za',self.park.note)
                self.assertNotIn('Brak poprawy przy granicy',self.park.note)
                self.assertEqual(self.park.retries,0)
            self.assertTrue(late)
            self.assertTrue(self.park.escape)
            self.link.halt()
            self.assertFalse(self.tick(40) or self.park.repeat)

    def test_reverse_near_dock_and_short_setup(self):
        for x,y,limit in ((152,100,.26),(150,111,.26),(185,100,.54)):
            self.pad.update(x=x,y=y)
            self.park.arm(True,.7,repeat=True)
            self.assertIn(self.tick(23),STEPS)
            self.assertLessEqual(self.park.pulse_end-self.now,limit+.001)
        self.pad['x']-=3.9
        self.tick(28)
        self.assertGreater(self.park.reverse_speed,4.)
        self.assertLess(self.park.reverse_duration(2),.24)

    def test_diagonal_goal_breaks_up_long_runs_of_backing(self):
        self.pad.update(x=180,y=135)
        for _ in range(150):
            mode=self.tick()
            if mode in STEPS:self.pad['x']-=.12
            elif mode:break
        else:self.fail('expected a turn')
        self.assertAlmostEqual(180-self.pad['x'],.07*self.pad['r'],delta=.15)


if __name__=='__main__':unittest.main()
