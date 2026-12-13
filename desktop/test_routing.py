import unittest
import math
from shapely.geometry import LineString
from parking import Parking, unit
from reverse import STEPS
from bt_wave import decode
from routing import radius_of
from test_parking import RESTING

L = [(0,0),(300,0),(300,280),(190,280),(190,110),(0,110)]
U = [(0,0),(300,0),(300,280),(190,280),(190,110),(110,110),(110,280),(0,280)]


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.p = Parking()
        self.pad = dict(x=60.,y=55.,a=0.,r=47,score=.98)
        self.p.set_zone(L,(300,280))
        self.p.set_dock([(245,215),(245,242)],self.pad)

    def verify_legs(self,start,legs):
        area=self.p.area.context
        self.assertFalse(area.covers(LineString([start,legs[-1]])))
        radius=radius_of(self.p.shell,self.pad['r'])
        for target in legs:
            line=LineString([start,target])
            self.assertTrue(area.covers(line))
            self.assertGreaterEqual(line.distance(area.boundary),radius)
            start=target

    def test_preview_and_motion_use_same_elbow(self):
        p=self.p
        for auto,repeat in ((False,False),(True,False),(True,True)):
            p.stop()
            path=p.display_route(self.pad,1.)
            self.verify_legs((60,55),path)
            self.assertEqual(len(path),2)
            p.arm(auto,1,repeat)
            mode=p.step(1.,self.pad,RESTING,False)
            if auto:
                self.assertIsNone(mode)
                mode=p.step(11.1,self.pad,RESTING,False)
            self.assertTrue(mode)
            self.assertEqual(path,p.route)
            self.assertLess(abs(decode(mode)[1]-21),10)

    def test_two_turns(self):
        self.p.set_zone(U,(300,280))
        self.pad.update(y=225,a=-90)
        path=self.p.display_route(self.pad,1.)
        self.assertGreaterEqual(len(path),3)
        self.verify_legs((60,225),path)

    def test_notch_hits_grip_but_not_centre(self):
        zone=[(0,0),(300,0),(300,240),(160,240),(160,115),(140,115),(140,240),(0,240)]
        self.p.set_zone(zone,(300,240))
        self.pad.update(y=105)
        self.p.set_dock([(245,105),(265,105)],self.pad)
        path=self.p.display_route(self.pad,1.)
        self.assertGreater(len(path),1)
        for a,b in zip([(60,105),*path],path):
            self.assertGreaterEqual(LineString([a,b]).distance(self.p.area.context.boundary),43)

    def test_no_passage_no_output(self):
        zone=[(0,0),(300,0),(300,280),(190,280),(190,60),(110,60),(110,280),(0,280)]
        self.p.set_zone(zone,(300,280))
        self.pad.update(y=210,a=-90)
        self.assertFalse(self.p.display_route(self.pad,0))
        self.p.arm(False,1)
        self.assertIsNone(self.p.step(1.,self.pad,RESTING,False))
        self.assertFalse(self.p.phase)
        self.assertIn('brak przejazdu',self.p.note)

    def test_reverse_docking_keeps_stage(self):
        self.p.direct=False
        route=self.p.display_route(self.pad,0)
        self.assertGreaterEqual(len(route),3)
        self.assertEqual(route[-2:],[self.p.dock['stage'],self.p.dock['end']])
        self.verify_legs((60,55),route)

    def test_full_elbow_with_slip(self):
        # Same forward-slip model as the existing steering tests.
        pad=self.pad
        self.p.arm(False,1.)
        for i in range(4500):
            mode=self.p.step(i*.04,pad,RESTING,False)
            if not self.p.phase:break
            if mode is None:continue
            if mode in STEPS:
                f,side,yaw=-.14,0,0
            else:
                _,phase=decode(mode)
                k=(phase-21)/(111 if phase<21 else 69)
                f,side,yaw=.32,.14*k,.165*k
            u,v=unit(pad['a'])
            pad['x']+=f*u-side*v
            pad['y']+=f*v+side*u
            pad['a']+=yaw
            self.assertTrue(self.p.clear((pad['x'],pad['y']),47,pad['a']))
        self.assertEqual(self.p.note,'Zaparkowany')
        self.assertLessEqual(math.dist((pad['x'],pad['y']),self.p.dock['end']),1)
