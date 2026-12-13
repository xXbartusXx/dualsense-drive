"""DualSense IMU. Only the SDL worker owns and polls the native handles."""
import ctypes as C
import math,os,time,collections
import numpy as np
import pygame

class Imu:
    def __init__(self,index):
        lib=C.CDLL(os.path.join(os.path.dirname(pygame.__file__),'SDL2.dll'))
        self.lib=lib
        self.ptr=None
        self.stamp=C.c_uint64()
        self.vec=(C.c_float*3)()
        self.read=lib.SDL_GameControllerGetSensorDataWithTimestamp
        self.read.argtypes=[C.c_void_p,C.c_int,C.POINTER(C.c_uint64),C.POINTER(C.c_float),C.c_int]
        lib.SDL_GameControllerOpen.restype=C.c_void_p
        if not lib.SDL_WasInit(0x2000) and lib.SDL_InitSubSystem(0x2000):raise IOError()
        if not lib.SDL_IsGameController(index):raise IOError()
        self.ptr=C.c_void_p(lib.SDL_GameControllerOpen(index))
        if not self.ptr or any(lib.SDL_GameControllerSetSensorEnabled(self.ptr,t,1)!=0 for t in (1,2)):
            self.close()
            raise IOError()
        self.still=collections.deque(maxlen=150)
        self.samples=collections.deque(maxlen=120)
        self.rotation=collections.deque()
        self.lift_until=0.
        self.gravity=None
        self.bias=None
        self.last=0
        self.yaw=0.
        self.publish=0.
        self.last_drive=0
        self.packet=None
        self.session=time.monotonic_ns()

    def close(self):
        if self.ptr:
            self.lib.SDL_GameControllerClose(self.ptr)
            self.ptr=None

    def poll(self,now,running):
        data=[]
        for t in (1,2):
            if self.read(self.ptr,t,C.byref(self.stamp),self.vec,3):return
            data.append(np.array(self.vec,dtype=float))
        stamp=self.stamp.value
        if stamp==self.last:return
        dt=(stamp-self.last)*1e-6
        self.last=stamp
        a,g=data
        if not np.all(np.isfinite(data)):return
        if running:self.last_drive=now
        if self.gravity is None:
            self.gravity=a.copy()
        if now-self.last_drive>.35 and abs(np.linalg.norm(a)-9.81)<.55 and np.linalg.norm(g)<.085:
            self.still.append(g)
            self.gravity+=.055*(a-self.gravity)
            if len(self.still)>=35 and now-self.publish>.018:
                self.bias=np.median(np.array(self.still),axis=0)
        elif not running and np.linalg.norm(g)>.1:
            self.still.clear()
        normal=self.gravity/max(1e-5,np.linalg.norm(self.gravity))
        omega=g-(self.bias if self.bias is not None else g)
        # A pulse makes large alternating IMU spikes. Average signed angular
        # velocity over several cycles, and check gravity in the quiet gaps.
        self.rotation.append((now,omega))
        while self.rotation and now-self.rotation[0][0]>.11:self.rotation.popleft()
        rate=-math.degrees(float(np.dot(normal,omega)))
        if 0<dt<.06 and self.bias is not None:
            self.yaw+=rate*dt
        self.samples.append((now,float(np.sum((a-self.gravity)**2)),rate))
        while self.samples and now-self.samples[0][0]>.16:self.samples.popleft()
        if now-self.publish>.019:
            self.publish=now
            if self.bias is not None and now-self.rotation[0][0]>.075:
                gx,gy,gz=np.degrees(np.mean([v for _,v in self.rotation],axis=0))
                if (math.hypot(gx,gz)>16 or abs(gy)>30 or
                        (now-self.last_drive>.20 and math.dist(a,(-.05,9.76,1.63))>1.3)):
                    self.lift_until=now+.25
            rms=math.sqrt(sum(s[1] for s in self.samples)/len(self.samples))
            self.packet=(now,self.session,dict(
                calibrated=self.bias is not None,lifted=now<self.lift_until,
                accel_xyz=[round(float(i),4) for i in a],
                gyro_xyz_dps=[round(math.degrees(float(i)),3) for i in omega] if self.bias is not None else None,
                vibration_rms=round(rms,3),yaw_rate=round(sum(s[2] for s in self.samples)/len(self.samples),2),
                yaw_integral=round(self.yaw,3),sensor_us=stamp))
