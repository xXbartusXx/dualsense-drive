import unittest
from types import SimpleNamespace
from course import Course, Turn
from bt_wave import encode, decode, unpack
from forward import Forward
from reverse import Reverse, STEPS
from parking import Parking
from telemetry import Telemetry
from test_parking import STILL


def reading(**kw):
    d=dict(id=1,x=100.,y=100.,tracked=True,heading=0.,raw_heading=0.,rotation=0.,
           fused_turn=0.,calibrated=True,match_score=.9,features=0,inliers=.9,
           yaw_rate=0.,vibration_rms=0.)
    d.update(kw)
    return d


class FeedbackTests(unittest.TestCase):
    def test_crop_and_mirror(self):
        for width,view,side in [(269,(1,1),1.),(960,(1,1),1.),(269,(1,-1),-1.)]:
            c=Course()
            c.measure(reading(),view,width,0.)
            for i in range(1,21):
                err,trim=c.measure(reading(y=100+side),view,width,.04*i)
            self.assertEqual(trim,-10)
            self.assertEqual(err,0.)

    def test_rate_and_jitter(self):
        c=Course()
        c.measure(reading(),(1,1),269,0.)
        _,change=c.measure(reading(y=100.25,fused_turn=.9,vibration_rms=6),(1,1),269,.03)
        self.assertLessEqual(abs(change),4)
        for i in range(2,20):
            _,change=c.measure(reading(fused_turn=-1.,yaw_rate=-2.),(1,1),269,.03*i)
        self.assertGreater(change,15)
        self.assertEqual(c.measure(reading(id=3,fused_turn=7.),(1,1),269,1.),(0,0))

    def test_turn_fallback_and_reversal(self):
        t=Turn()
        left,right=encode(60,-90),encode(60,90)
        self.assertEqual(decode(t.apply(left,reading(),0)),(61,-58))
        self.assertEqual(decode(t.apply(left,reading(raw_heading=358),1)),(61,-58))
        self.assertEqual(decode(t.apply(left,reading(raw_heading=358),2)),(62,-90))
        self.assertEqual(t.apply(right,reading(),2.1),right)
        t.apply(right,reading(),3)
        t.apply(right,reading(),4)
        self.assertIsNone(t.apply(right,reading(),5))
        self.assertEqual(t.apply(left,reading(),5.1,False),left)

    def test_fast_stuck_and_accelerometer(self):
        pad=dict(x=100.,y=100.,a=0.,r=47)
        base=encode(62,21)
        f=Forward()
        for i in range(16):
            m=f.apply(base,pad,i*.04,straight=True,fast=True,pose=reading())
        self.assertEqual(f.index,1)
        self.assertEqual(unpack(m),(62,12,49))
        f.reset()
        for i in range(24):
            f.apply(base,pad,i*.04,straight=True,pose=reading(vibration_rms=14))
        self.assertEqual(f.index,1)

    def test_fast_profile_selects_best_measured_progress(self):
        f=Forward()
        pad=dict(x=100.,y=100.,a=0.,r=47)
        for i in range(69):
            pad['x']=100+min(i,16)*.04*1.1+max(0,i-16)*.04*3.4
            mode=f.apply(encode(62,21),pad,i*.04,straight=True,fast=True,pose=reading(vibration_rms=12))
            if not i:self.assertEqual(unpack(mode),(61,12,49))
        self.assertEqual(unpack(mode),(62,12,49))
        self.assertFalse(f.failed)
        self.assertEqual(f.misses,0)

    def test_reverse_corrects_yaw(self):
        for sign in (-1,1):
            r=Reverse()
            self.assertEqual(r.update(reading(view_sign=sign),269,0),STEPS[0])
            for i in range(1,10):
                out=r.update(reading(x=100-i*.1,fused_turn=sign,view_sign=sign),269,i*.04)
            self.assertEqual(out,STEPS[2])

    def test_long_pulse_only_when_aligned_and_clear(self):
        for distance,angle,limit in [(110,0,.68),(35,0,.42),(6,0,.18),(110,15,.32)]:
            p=Parking()
            p.set_zone([(0,0),(400,0),(400,300),(0,300)],(400,300))
            pad=dict(x=100.,y=150.,a=angle,r=47)
            p.set_dock([(100+distance,150),(135+distance,150)],pad)
            p.arm(False,1)
            self.assertIsNotNone(p.step(0,pad,STILL,False))
            self.assertAlmostEqual(p.pulse_end,limit)

    def test_gyro_bridges_delayed_frames_and_resets(self):
        sensor=SimpleNamespace(packet=None)
        drv=SimpleNamespace(imu=sensor,cmd=(0.,0.,0.,0))
        api=Telemetry(None,drv)
        api.last=100.
        for i in range(6):
            sensor.packet=(1+i*.03,1,dict(calibrated=True,yaw_integral=.15*i,vibration_rms=10))
            pose=reading()
            api.record(pose,1+i*.03,269,240)
        self.assertAlmostEqual(pose['fused_turn'],.75,places=2)
        sensor.packet=(2.,2,dict(calibrated=True,yaw_integral=18,vibration_rms=0))
        pose=reading()
        api.record(pose,2.,269,240)
        self.assertEqual(pose['fused_turn'],0.)
