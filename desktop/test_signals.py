import struct
import unittest
import zlib
from types import SimpleNamespace
from bt_wave import BEEP,Wave,indicator_mask,encode,LED_STEP
from reverse import Reverse,STEPS
from driver import Drive


class Effects(unittest.TestCase):
    def setUp(self):
        self.packets=[]
        def capture(device,data,size):
            self.packets.append(bytes(data))
            return size
        wave=Wave.__new__(Wave)
        wave.device=True
        wave.lib=SimpleNamespace(SDL_hid_write=capture)
        wave.led=wave.direction=wave.blink_until=wave.blink_start=0
        wave.sequence=wave.counter=wave.sent=wave.beep_index=0
        wave.audio_ready=wave.sound=wave.active=False
        self.drive=Drive()
        self.drive.wave=self.wave=wave

    def test_reverse_audio_and_haptics(self):
        self.assertEqual(len(BEEP),64)
        self.drive.reverse_sound=True
        for i,mode in enumerate(STEPS):
            self.drive.signals(i,True,mode)
            self.wave.send(bytes(range(64)))
            p=self.packets[-1]
            self.assertEqual((len(p),p[0],p[77:79]),(398,0x36,b'\x93\xc8'))
            self.assertEqual(p[13:77],bytes(range(64)))
            self.assertEqual(p[79:279],BEEP[i])
        self.drive.signals(7,True,encode(62,21))
        self.wave.send(bytes(64))
        self.assertEqual(self.packets[-1][0],0x32)
        for i,p in enumerate(self.packets):
            self.assertEqual(p[1],(i%16)<<4)
            self.assertEqual(struct.unpack('<I',p[-4:])[0],zlib.crc32(b'\xa2'+p[:-4]))

    def test_indicators(self):
        for sign,masks in [(-1,[16,24,12,6,3,1,0]),(1,[1,3,6,12,24,16,0])]:
            ticks=[(i+.1)*LED_STEP for i in range(len(masks))]
            self.assertEqual([indicator_mask(sign,t) for t in ticks],masks)
            self.drive.turn=sign
            self.drive.indicators=True
            self.packets.clear()
            for t in ticks:self.drive.signals(5+t,t<.12,encode(60,sign*90))
            self.assertEqual([p[46] for p in self.packets],[32|v for v in masks])
            self.assertTrue(all(len(p)==78 and p[0]==49 and p[4]==16 for p in self.packets))
        self.drive.signals(7,False,0)
        self.assertFalse(self.wave.led)

    def test_change_direction_mid_sweep(self):
        for direction,t,mask in [(1,0,1),(1,.12,6),(-1,.13,16),(-1,.26,12)]:
            self.wave.indicate(direction,t)
            self.assertEqual(self.wave.led,mask)
        self.wave.indicate(0,.27,False)
        self.assertFalse(self.wave.led)

    def test_demo_and_disabled(self):
        self.drive.signals(0,True,STEPS[0])
        self.assertFalse(self.wave.sound or self.packets)
        self.drive.demo=1
        self.drive.reverse_sound=self.drive.indicators=True
        for i in range(200):self.drive.signals(1+i*.01,False,0)
        for p in self.packets:
            if p[0]==0x36:self.assertEqual(p[13:77],bytes(64))
            if p[0]==0x32:self.assertEqual(p[10:74],bytes(64))
        self.assertTrue(any(p[0]==0x36 for p in self.packets))
        self.assertFalse(self.wave.sound or self.wave.led or self.drive.demo)

    def test_reverse_distance_independent_of_crop(self):
        for width in (269,356,960):
            pose=dict(tracked=True,heading=0,x=100,y=100,id=1,match_score=.9,rotation=0,inliers=.9,features=0)
            r=Reverse()
            self.assertEqual(r.update(pose,width,0),STEPS[0])
            pose.update(x=95,y=101.2)
            self.assertEqual(r.update(pose,width,1),STEPS[0])
            pose['x']=85
            self.assertIsNone(r.update(pose,width,2))
            self.assertEqual(r.reason,'KONIEC KROKU')
