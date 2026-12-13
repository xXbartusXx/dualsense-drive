import math
import unittest
import cv2 as cv
import numpy as np
from parking import Parking,wrap,coords,SET_DOWN
from reverse import STEPS
from bt_wave import decode,encode,unpack
from forward import Forward,PROFILES
from vision import PadModel,Scene,possible_grip
from iriun import desk_frame,DESK_CROP
from deskmap import DeskMap,aligned,check_view
from silhouette import SHELL,transform,fit_shell,local_shape
from tempfile import TemporaryDirectory

STILL=dict(vibration_rms=.05,yaw_rate=.1,gyro_xyz_dps=[0,.1,0])
RESTING=dict(STILL,calibrated=True,accel_xyz=[-.05,9.76,1.63],lifted=False)


class DockTests(unittest.TestCase):
    def setUp(self):
        self.p=Parking()
        self.pad=dict(x=100.,y=100.,a=0.,r=42,score=.98)
        self.p.set_zone([(0,0),(300,0),(300,200),(0,200)],(300,200))
        self.p.set_dock([(150,100),(180,100)],self.pad)

    def test_idle(self):
        p=self.p
        p.arm(True,1)
        for t in (0,5,9.999):self.assertIsNone(p.step(t,self.pad,STILL,False))
        self.pad['x']+=3
        self.assertIsNone(p.step(10,self.pad,STILL,False))
        self.assertIsNone(p.step(19.99,self.pad,STILL,False))
        self.assertIsNone(p.step(20,self.pad,STILL,True))
        self.assertIsNone(p.step(21,self.pad,STILL,False))
        self.assertIsNone(p.step(30.9,self.pad,STILL,False))
        self.assertIsNotNone(p.step(31,self.pad,STILL,False))
        self.assertIsNone(p.step(31.1,self.pad,STILL,True))
        self.assertFalse(p.auto or p.phase)

    def test_repeat_waits_for_release_and_stable_pose(self):
        p=self.p
        p.arm(True,.7,repeat=True)
        for i in range(25):
            self.assertIsNone(p.step(i,self.pad,RESTING,True))
        for i,imu in enumerate((dict(RESTING,accel_xyz=[0,9,4]),dict(RESTING,lifted=True),
                                dict(RESTING,gyro_xyz_dps=[0,5,0]),dict(RESTING,vibration_rms=.55),
                                dict(RESTING,calibrated=False))):
            self.assertIsNone(p.step(26+i,self.pad,imu,False))
        self.pad['hands']=True
        for t in (31,40,52):self.assertIsNone(p.step(t,self.pad,RESTING,False))
        self.pad['hands']=False
        for t in (53,53.61):self.assertIsNone(p.step(t,self.pad,RESTING,False))
        self.assertIsNotNone(p.step(53.66,self.pad,RESTING,False))
        self.assertIsNone(p.step(53.7,self.pad,RESTING,True))
        self.assertTrue(p.repeat and not p.phase)
        self.assertIsNone(p.step(54,self.pad,RESTING,False))
        self.assertIsNotNone(p.step(54.7,self.pad,RESTING,False))
        self.assertIsNone(p.step(54.8,self.pad,dict(RESTING,lifted=True),False))
        self.assertTrue(p.repeat and not p.phase)

    def test_repeat_retries_as_soon_as_resting_until_stop(self):
        p=self.p
        p.arm(True,.55,repeat=True)
        self.assertIsNone(p.step(0,self.pad,RESTING,False))
        t=.7
        for i in range(8):
            self.assertIsNotNone(p.step(t,self.pad,RESTING,False))
            t+=10.1
            self.assertIsNone(p.step(t,self.pad,RESTING,False))
            self.assertEqual(p.retries,i+1)
            self.assertNotIn('ponowię za',p.note)
            for delay in (.03,SET_DOWN):
                self.assertIsNone(p.step(t+delay,self.pad,RESTING,False))
                self.assertNotIn('ponowię za',p.note)
            t+=SET_DOWN+.06
        p.stop()
        self.assertFalse(p.repeat or p.auto)
        self.assertIsNone(p.step(t+30,self.pad,RESTING,False))

    def test_repeat_docked_stays_still_and_wakes_when_moved(self):
        p=self.p
        p.arm(True,.8,repeat=True)
        self.pad['x']=150
        for t in (0,10,20,45):self.assertIsNone(p.step(t,self.pad,RESTING,False))
        self.pad['x']=120
        self.assertIsNone(p.step(46,self.pad,RESTING,False))
        self.assertIsNotNone(p.step(46.7,self.pad,RESTING,False))
        p.retry(47,'stall')
        self.assertIsNone(p.step(48,self.pad,RESTING,True))
        self.assertIsNone(p.step(49,self.pad,RESTING,False))
        self.assertIsNotNone(p.step(49.7,self.pad,RESTING,False))

    def test_grip_veto_is_local_to_shell(self):
        self.pad['outline']=transform((100,100),42,0).tolist()
        frame=np.full((220,230,3),(120,150,160),np.uint8)
        frame[:40,:40]=(65,118,194)
        self.assertFalse(possible_grip(frame,self.pad))
        frame[60:90,68:93]=(65,118,194)
        self.assertTrue(possible_grip(frame,self.pad))

    def test_camera_only_publishes_desk(self):
        for h,w in ((480,640),(720,1280),(1080,1920)):
            full=np.zeros((h,w,3),np.uint8)
            full[:int(.38*h),:]=255
            track,preview=desk_frame(full,DESK_CROP)
            self.assertEqual(track.shape,(240,269,3))
            self.assertFalse(track.any() or preview.any())
        self.assertEqual(preview.shape,(480,538,3))

    def test_home(self):
        p=self.p
        p.direct=False
        p.arm(False,1)
        phases=[]
        for i in range(1500):
            if p.phase=='go' and self.pad['x']>=165.8:self.pad['a']=6
            mode=p.step(i*.04,self.pad,STILL,False)
            if not phases or p.phase!=phases[-1]:phases.append(p.phase)
            if not p.phase:break
            if mode==STEPS[0]:self.pad['x']-=.14
            elif mode:
                hz,turn=decode(mode)
                if hz==62:self.pad['x']+=.32
                else:self.pad['a']+=math.copysign(.13,turn)
        self.assertEqual(phases,['go','align','back',''])
        self.assertEqual(p.note,'Zaparkowany')
        self.assertLess(abs(self.pad['x']-150),2.5)

    def test_parked_then_moved(self):
        self.pad['x']=150
        self.p.arm(True,.8)
        for t in (0,20):self.assertIsNone(self.p.step(t,self.pad,STILL,False))
        self.pad['x']=110
        self.assertIsNone(self.p.step(21,self.pad,STILL,False))
        self.assertIsNotNone(self.p.step(31,self.pad,STILL,False))

    def test_edge(self):
        p=self.p
        self.assertTrue(p.clear((50,110),42))
        self.assertTrue(p.clear((29,110),42))
        self.assertFalse(p.clear((25,110),42))
        self.assertTrue(p.clear((33,110),42,0))
        self.assertFalse(p.clear((33,110),42,90))
        with self.assertRaises(ValueError):p.set_dock([(269,100),(290,100)],self.pad)
        with self.assertRaises(ValueError):p.set_zone([(0,0),(300,0),(0,200),(300,200)],(300,200))
        scene=dict(stable=True,changed=1,pad=self.pad,anchor=1,rev=0)
        rec=(None,1,True,300,200,None,None,None,scene)
        check=lambda:p.check(rec,(0,None,1),1.04)
        self.assertFalse(check())
        for field,value in [('pad',None),('stable',False),('changed',0),('anchor',0)]:
            old=scene[field]
            scene[field]=value
            self.assertTrue(check())
            scene[field]=old
        self.assertTrue(p.check(None,(0,None,1),1))
        self.assertTrue(p.check(rec,(0,None,1),1.3))
        self.pad['x']=25
        self.assertTrue(check())

    def test_notch_between_grips_and_real_overlap(self):
        zone=[(0,0),(200,0),(200,200),(106,200),(106,114),(94,114),(94,200),(0,200)]
        p=self.p
        p.set_zone(zone,(200,200))
        pad=self.pad
        pad.update(a=270,r=47)
        scene=dict(stable=True,changed=1,pad=pad,anchor=1,rev=0)
        rec=(None,1,True,200,200,None,None,None,scene)
        def place(x):
            pad['x']=x
            pad['outline']=transform((x,100),47,270).tolist()
            return p.check(rec,(0,None,1),1.01)
        self.assertFalse(place(100))
        self.assertIn('poza granicą',place(126))
        self.assertTrue(p.clear((100,100),47,270))
        self.assertFalse(p.clear((126,100),47,270))

    def test_fitted_shell_is_used_for_future_poses(self):
        frame=np.full((220,230),45,np.uint8)
        for a in range(0,360,30):
            frame.fill(45)
            actual=transform((102,101),47,a)
            cv.fillPoly(frame,[np.int32(np.rint(actual))],220)
            pad=dict(x=100,y=100,r=47,a=a)
            fit=fit_shell(frame,pad)
            fitted=transform((100,100),47,a,fit)
            pad['outline']=fitted.tolist()
            np.testing.assert_allclose(local_shape(pad),fit,atol=1e-6)
            baseline=transform((100,100),47,a,SHELL)
            self.assertLess(np.linalg.norm(fitted-actual),np.linalg.norm(baseline-actual))
            self.assertTrue(cv.contourArea(fitted.astype(np.float32))>2000)

    def test_notch_between_outline_vertices(self):
        zone=[(0,0),(95,0),(95,85),(105,85),(105,0),(300,0),(300,200),(0,200)]
        self.p.set_zone(zone,(300,200))
        # The narrow cutout crosses the top edge between two sampled points.
        self.assertFalse(self.p.clear((100,100),42))
        self.assertTrue(self.p.clear((100,140),42))
        self.assertTrue(self.p.clear((155,80),42))
        with TemporaryDirectory() as root:
            m=DeskMap(root,(0,0,1,1))
            m.write(zone=zone,size=[300,200])
            restored=m.unpack()[0]
            self.assertFalse(restored.clear((100,100),42))

    def test_long_zone_closes_and_persists(self):
        points=[[.5+.45*math.cos(i*math.tau/128),.5+.45*math.sin(i*math.tau/128)] for i in range(128)]
        zone=coords(points,300,200)
        with TemporaryDirectory() as root:
            m=DeskMap(root,(0,0,1,1))
            m.write(zone=zone,size=[300,200],dock=self.p.dock)
            p=DeskMap(root,(0,0,1,1)).unpack()[0]
            self.assertEqual(len(p.zone),128)
            self.assertEqual(p.dock['end'],[150,100])
            self.assertTrue(p.clear((150,100),42))
            with self.assertRaises(ValueError):coords(points+[[0,0]],300,200)
            with self.assertRaises(ValueError):p.set_zone(zone+[(0,0)],(300,200))
            self.assertEqual(len(p.zone),128)

    def test_no_progress(self):
        self.p.arm(False,1)
        for t in range(10):self.p.step(t,self.pad,STILL,False)
        self.assertTrue(self.p.phase)
        self.p.step(10.1,self.pad,STILL,False)
        self.assertFalse(self.p.phase)
        self.assertIn('10 s',self.p.note)

    def test_slow_turn_counts_even_if_centre_is_still(self):
        self.p.arm(False,1)
        for i in range(501):
            self.pad['a']=45-i*.011
            self.p.step(i*.1,self.pad,STILL,False)
            self.assertTrue(self.p.phase)
        self.assertAlmostEqual(self.p.best,50)

    def test_slow_approach_overrides_motion_timeout(self):
        self.p.arm(False,1)
        self.pad['a']=30
        for i in range(280):
            self.pad['x']=100+i*.005
            self.p.step(i*.1,self.pad,STILL,False)
            self.assertTrue(self.p.phase)

    def test_stalled_turn_noise_does_not_count_as_progress(self):
        self.p.arm(False,1)
        for i in range(125):
            self.pad.update(a=30+.2*(-1)**i,x=100+.09*(-1)**i)
            self.p.step(i*.1,self.pad,STILL,False)
        self.assertFalse(self.p.phase)
        self.assertIn('12 s',self.p.note)

    def test_stalled_gentle_turn_uses_stronger_phase_then_alternate(self):
        self.pad['a']=-17.3
        self.p.arm(False,.65)
        signals=[]
        for i in range(430):
            mode=self.p.step(i*.03,self.pad,STILL,False)
            if mode:signals.append(decode(mode))
            self.assertEqual(self.p.power,.65)
        self.assertEqual(signals[0],(61,49))
        self.assertIn((60,90),signals)
        self.assertIn((62,90),signals)
        self.assertFalse(self.p.phase)

    def test_gentle_steering_stays_when_working(self):
        self.pad['a']=-17
        self.p.arm(False,.65)
        for i in range(150):
            self.pad['x']+=.02
            mode=self.p.step(i*.03,self.pad,STILL,False)
            if mode:self.assertLess(decode(mode)[1],90)
        self.assertTrue(self.p.phase)

    def test_slow_straight_travel_across_profiles(self):
        f=Forward()
        self.p.arm(False,1)
        for i in range(800):
            t=i*.04
            self.pad['x']=100+t*.14
            mode=self.p.step(t,self.pad,STILL,False)
            self.assertTrue(self.p.phase)
            if mode:self.assertIsNotNone(f.apply(mode,self.pad,t))

    def test_moving_away_is_distinct_from_stalling(self):
        self.p.arm(False,1)
        self.p.step(0,self.pad,STILL,False)
        self.pad['x']-=3.9
        self.p.step(.2,self.pad,STILL,False)
        self.assertFalse(self.p.phase)
        self.assertIn('oddalenie',self.p.note)

    def test_pulsed_direct(self):
        self.p.arm(False,1)
        for t in (0,.2,.41,.42,.55,.65,.67):
            mode=self.p.step(t,self.pad,STILL,False)
            if .42<=t<.66:self.assertIsNone(mode)
            else:self.assertEqual(decode(mode),(62,21))
            self.assertEqual(self.p.phase,'go')
        for i in range(1,600):
            mode=self.p.step(.67+i*.04,self.pad,STILL,False)
            if mode:self.pad['x']+=.32
            if not self.p.phase:break
        self.assertEqual(self.p.note,'Zaparkowany')
        self.assertLessEqual(abs(self.pad['x']-150),1)

    def test_auto_pulse_near_target(self):
        self.pad['x']=144
        self.p.arm(True,1)
        self.assertIsNone(self.p.step(0,self.pad,STILL,False))
        self.assertIsNotNone(self.p.step(10,self.pad,STILL,False))
        self.assertIsNone(self.p.step(10.19,self.pad,STILL,False))
        self.assertIsNone(self.p.step(10.41,self.pad,STILL,False))
        self.assertIsNotNone(self.p.step(10.43,self.pad,STILL,False))

    def test_direct_steering(self):
        self.p.arm(False,1)
        self.pad['y']=110
        first=self.p.step(0,self.pad,STILL,False)
        self.assertLess(decode(first)[1],21)
        self.pad.update(x=102,y=111)
        corrected=self.p.step(.25,self.pad,STILL,False)
        self.assertLess(decode(corrected)[1],decode(first)[1])
        self.pad.update(x=112)
        self.assertIsNone(self.p.step(.3,self.pad,STILL,False))
        self.assertIn('STOP',self.p.note)

    def test_direct_target_behind(self):
        self.pad['a']=180
        self.p.arm(False,1)
        self.assertEqual(self.p.step(0,self.pad,STILL,False),STEPS[0])
        self.pad['x']=101
        self.assertEqual(self.p.step(.5,self.pad,STILL,False),STEPS[0])

    def test_turn_can_lose_distance_without_losing_safety(self):
        self.pad['a']=55
        self.p.arm(False,1)
        self.assertEqual(decode(self.p.step(0,self.pad,STILL,False)),(61,-58))
        for i in range(1,6):
            self.pad.update(x=100-i*2,a=55-i*2)
            self.p.step(i*.35,self.pad,STILL,False)
        self.assertEqual(self.p.phase,'go')
        for i in range(6,16):
            self.pad.update(x=100-i*2,a=55-i*2)
            self.p.step(i*.35,self.pad,STILL,False)
        self.assertFalse(self.p.phase)
        self.assertIn('STOP',self.p.note)

    def test_reverse_for_front_edge_and_pause_before_turn(self):
        p=self.p
        p.set_dock([(260,145),(270,145)],self.pad,save_only=True)
        self.pad.update(x=271,y=100,a=20)
        p.arm(False,1)
        self.assertEqual(p.step(0,self.pad,STILL,False),STEPS[0])
        self.assertIsNotNone(p.retreat)
        self.assertLess(p.preview[0][0],271)
        for i in range(1,4):
            self.pad['x']-=3
            p.step(i*.11,self.pad,STILL,False)
        self.assertTrue(p.phase)
        self.assertIsNone(p.step(.43,self.pad,STILL,False))
        self.assertGreater(decode(p.step(.7,self.pad,STILL,False))[1],0)

    def test_both_directions_blocked(self):
        p=self.p
        p.set_zone([(72,0),(122,0),(122,200),(72,200)],(300,200))
        p.set_dock([(102,135),(102,150)],self.pad,save_only=True)
        self.assertTrue(p.clear((100,100),42))
        p.arm(False,1)
        self.assertIsNone(p.step(0,self.pad,STILL,False))
        self.assertFalse(p.phase)
        self.assertIn('STOP',p.note)

    def test_stalled_escape_rotates_profiles_and_retries_only_with_room(self):
        p=self.p
        p.set_dock([(260,145),(270,145)],self.pad,save_only=True)
        self.pad.update(x=271,y=100,a=20)
        p.arm(True,1,repeat=True)
        signals=set()
        for i in range(280):
            mode=p.step(i*.03,self.pad,RESTING,False)
            if mode:signals.add(mode)
            if p.retries:break
        self.assertEqual(signals,set(STEPS))
        self.assertEqual(p.retries,1)
        self.assertTrue(p.repeat and not p.phase)
        t=i*.03+.03
        self.assertIsNone(p.step(t,self.pad,RESTING,False))
        self.assertIsNone(p.step(t+SET_DOWN-.01,self.pad,RESTING,False))
        self.assertEqual(p.step(t+SET_DOWN+.01,self.pad,RESTING,False),STEPS[1])

    def test_wrong_yaw_changes_frequency_then_stops(self):
        self.pad['a']=45
        self.p.arm(False,1)
        for i,expected in enumerate(((61,-58),(62,-90),None)):
            self.pad['a']+=2
            mode=self.p.step(i*1.25,self.pad,STILL,False)
            if expected:self.assertEqual(decode(mode),expected)
            else:self.assertFalse(mode or self.p.phase)

    def test_small_overshoot_and_settle(self):
        self.pad['x']=148
        self.p.arm(False,1)
        self.assertIsNotNone(self.p.step(0,self.pad,STILL,False))
        self.assertIsNone(self.p.step(.11,self.pad,STILL,False))
        self.pad['x']=151.4
        self.assertEqual(self.p.step(.35,self.pad,STILL,False),STEPS[0])
        self.pad['x']=150.6
        self.assertIsNone(self.p.step(.4,self.pad,STILL,False))
        self.assertIsNone(self.p.step(.61,self.pad,STILL,False))
        self.assertEqual(self.p.note,'Zaparkowany')

    def test_arc_with_forward_slip_reaches_dot(self):
        for offset in (-11,11):
            self.pad.update(x=150.,y=100.+offset,a=0.)
            self.p.arm(False,1)
            backed=turned=False
            for i in range(1300):
                mode=self.p.step(i*.04,self.pad,STILL,False)
                if not self.p.phase:break
                if not mode:continue
                if mode==STEPS[0]:
                    forward,side,yaw=-.14,0,0
                    backed=True
                else:
                    _,phase=decode(mode)
                    k=(phase-21)/(111 if phase<21 else 69)
                    forward,side,yaw=.32,.14*k,.165*k
                    turned|=abs(phase)==90
                a=math.radians(self.pad['a'])
                self.pad['x']+=forward*math.cos(a)-side*math.sin(a)
                self.pad['y']+=forward*math.sin(a)+side*math.cos(a)
                self.pad['a']+=yaw
                self.assertTrue(self.p.clear((self.pad['x'],self.pad['y']),42,self.pad['a']))
            self.assertTrue(backed and turned)
            self.assertEqual(self.p.note,'Zaparkowany')
            self.assertLessEqual(math.hypot(self.pad['x']-150,self.pad['y']-100),1)

    def test_direct_ignores_unused_stage(self):
        self.p.set_dock([(269,100),(290,100)],self.pad,save_only=True)
        self.assertFalse(self.p.route_error(self.pad))
        self.p.direct=False
        self.assertTrue(self.p.route_error(self.pad))

    def test_model(self):
        m=PadModel.default(696)
        bg=np.random.default_rng(42).integers(90,115,(200,250),dtype=np.uint8)
        self.assertIsNone(m.locate(bg))
        src=bg.copy()
        np.copyto(src[58:142,68:152],m.img,where=m.mask>0)
        for a in range(0,360,15):
            m.last=None
            img=cv.warpAffine(src,cv.getRotationMatrix2D((110,100),-a,1),(250,200))
            pos=m.locate(img)
            self.assertIsNotNone(pos,a)
            self.assertLess(abs(wrap(pos['a']-a+10)),3)
            self.assertLess(math.dist([pos['x'],pos['y']],[110,100]),2)
        self.assertIsNone(m.locate(bg))
        self.assertIsNotNone(m.locate(src))

    def test_forward_stall_switch_and_stop(self):
        f=Forward()
        base=encode(62,21)
        self.assertEqual(unpack(f.apply(base,self.pad,0)),(61,12,49))
        self.assertEqual(unpack(f.apply(base,self.pad,1.16)),(62,12,49))
        self.assertEqual(unpack(f.apply(base,self.pad,2.32)),(61,12,48))
        turns={decode(f.apply(base,self.pad,3.48+i*.04)) for i in range(10)}
        self.assertEqual(turns,{(60,-90),(60,90)})
        for i in range(4,len(PROFILES)):
            self.assertIsNotNone(f.apply(base,self.pad,i*1.16))
        self.assertIsNone(f.apply(base,self.pad,len(PROFILES)*1.16))
        self.assertTrue(f.failed)

    def test_forward_measured_progress(self):
        f=Forward()
        self.pad['a']=180
        for i in range(6):
            self.pad['x']-=1.4
            mode=f.apply(encode(62,21),self.pad,i*1.2)
            self.assertEqual(unpack(mode),(61,12,49))
        for mode in (encode(60,-90),encode(60,90),STEPS[0],encode(70,12)):
            self.assertEqual(f.apply(mode,self.pad,9),mode)

    def test_forward_wrong_direction(self):
        f=Forward()
        f.apply(encode(62,21),self.pad,0)
        self.pad['x']-=2
        self.assertIsNone(f.apply(encode(62,21),self.pad,.5))
        self.assertTrue(f.failed)

    def test_manual_heading_trim_keeps_trial(self):
        f=Forward()
        f.apply(encode(62,21),self.pad,0,straight=True)
        f.apply(encode(62,67),self.pad,.9,straight=True)
        f.apply(encode(62,21),self.pad,1.14,straight=True)
        self.assertEqual(f.index,1)
        self.assertEqual(f.apply(encode(60,-90),self.pad,1.2),encode(60,-90))
        self.assertEqual(f.index,0)

    def test_home_changes_profile_during_pulsed_motion(self):
        f=Forward()
        self.p.arm(False,1)
        profiles=set()
        pauses=0
        for i in range(150):
            now=i*.03
            mode=self.p.step(now,self.pad,STILL,False)
            if mode is None:
                pauses+=1
                continue
            signal=f.apply(mode,self.pad,now)
            self.assertIsNotNone(signal)
            profiles.add(f.index)
        self.assertGreater(pauses,0)
        self.assertTrue({0,1,2}.issubset(profiles))

    def test_view_matches_separated_details_after_occlusion(self):
        rng=np.random.default_rng(42)
        frame=rng.integers(10,240,(300,400),dtype=np.uint8)
        points=[(x,y) for x in range(20,400,40) for y in range(15,300,30)]
        tiles=np.array([frame[y-6:y+7,x-6:x+7] for x,y in points])
        ref=dict(points=points,tiles=tiles,shape=[400,300])
        hidden=np.zeros_like(frame)
        for x,y in points:
            if x in (20,60,340,380) and (y<90 or y>210):
                hidden[y-6:y+7,x-6:x+7]=frame[y-6:y+7,x-6:x+7]
        self.assertEqual(check_view(hidden,ref),'ok')
        hidden[:,200:]=0
        self.assertEqual(check_view(hidden,ref),'obscured')
        self.assertEqual(check_view(np.roll(frame,3,axis=1),ref),'shift')
        self.assertEqual(check_view(np.roll(frame,20,axis=1),ref),'obscured')
        self.assertEqual(check_view(frame[:-2],ref),'size')
        self.assertEqual(check_view(frame,None),'missing')

    def test_points_under_pad_are_not_used_as_desk(self):
        frame=np.random.default_rng(3).integers(10,240,(200,300),dtype=np.uint8)
        points=[(x,y) for x in range(110,191,20) for y in (90,110)]
        ref=dict(shape=[300,200],points=points,
                 tiles=[frame[y-6:y+7,x-6:x+7] for x,y in points])
        self.assertTrue(aligned(frame,ref))
        self.assertFalse(aligned(frame,ref,dict(x=150,y=100,score=.94,r=42)))

    def test_prompt_waits_but_motion_blocks_immediately(self):
        from unittest.mock import patch
        scene=Scene()
        frame=np.zeros((200,300),np.uint8)
        config=(1,None,1,None)
        with patch('deskmap.check_view',side_effect=['obscured','obscured','ok','obscured','shift']):
            first=scene.update(frame,config,0,696)
            self.assertFalse(first['stable'] or first['confirm'])
            self.assertTrue(scene.update(frame,config,2.1,696)['confirm'])
            recovered=scene.update(frame,config,2.2,696)
            self.assertTrue(recovered['stable'])
            self.assertFalse(recovered['confirm'])
            self.assertFalse(scene.update(frame,config,3,696)['confirm'])
            self.assertTrue(scene.update(frame,config,3.1,696)['confirm'])

    def test_map_survives_restart(self):
        with TemporaryDirectory() as root:
            crop=(.1,.1,.9,.9)
            d=DeskMap(root,crop)
            frame=np.random.default_rng(42).integers(0,255,(200,300),dtype=np.uint8)
            d.save_zone(self.p.zone.tolist(),frame,self.pad)
            d.write(dock=self.p.dock)
            d.save_model(PadModel.default(696))
            d.save_zone([(2,2),(298,2),(298,198),(2,198)],frame,None)
            saved=DeskMap(root,(0,0,1,1))
            p,model,ref=saved.unpack()
            self.assertTrue(p.guard)
            self.assertFalse(p.phase or p.auto)
            self.assertEqual(p.zone[0].tolist(),[2,2])
            self.assertEqual(p.dock['end'],[150,100])
            self.assertEqual(model.r,42)
            self.assertTrue(aligned(frame,ref))
            self.assertFalse(aligned(np.roll(frame,10,axis=1),ref))
            self.assertEqual(tuple(saved.data['crop']),crop)
            saved.recrop((0,0,1,1))
            self.assertIn('dock',saved.data)
            self.assertIsNone(saved.unpack()[2])
            with self.assertRaises(ValueError):saved.recrop((.35,.35,.65,.65))


if __name__=='__main__':unittest.main()
