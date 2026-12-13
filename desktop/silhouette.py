"""DualSense shell in camera coordinates. Local axes are right and rear."""
import math
import cv2 as cv
import numpy as np


# Profile measured in a rectified Iriun view, facing up, at a 47 px radius.
# Follow one grip around the tip and back to the recess between the sticks.
_LEFT=[(-12,-21),(-19,-21.6),(-23,-21.4),(-26,-20.3),(-29.5,-16.5),
       (-31.5,-11),(-34.5,-3),(-36.5,6),(-37,14),(-36.5,20),
       (-35,25),(-33,28),(-30,29.3),(-28,29.3),(-26.5,28),
       (-24,22),(-20,14),(-18,11),(-16,10),(-11,10)]
SHELL=np.array(_LEFT+[(-x,y) for x,y in reversed(_LEFT)],np.float64)


def transform(pos,r,a,shape=SHELL):
    t=math.radians(a)
    c,s=math.cos(t)*r/47,math.sin(t)*r/47
    return shape@np.array([[-s,c],[-c,-s]])+pos


def local_shape(pad):
    """Keep the same fitted contour for proposed future poses."""
    if 'outline' not in pad:return SHELL
    relative=np.asarray(pad['outline'])-[pad['x'],pad['y']]
    return transform((0,0),47**2/pad['r'],180-pad['a'],relative)


def _samples():
    points=[]
    for p,q in zip(SHELL,np.roll(SHELL,-1,axis=0)):
        count=math.ceil(np.linalg.norm(q-p)/2)
        points.extend(p+(q-p)*((i+.5)/count) for i in range(count))
    pts=np.asarray(points)
    tangent=np.roll(pts,-1,axis=0)-np.roll(pts,1,axis=0)
    normals=tangent[:,::-1]*[-1,1]/np.linalg.norm(tangent,axis=1)[:,None]
    return pts,normals


_PTS,_NORMALS=_samples()
_DIST=np.arange(-4,4.1,.5)
_PROFILE=_PTS[:,None,:]+_NORMALS[:,None,:]*_DIST[None,:,None]
_DESIGN=np.column_stack((_NORMALS,(_NORMALS*_PTS).sum(axis=1),
                         _PTS[:,0]*_NORMALS[:,1]-_PTS[:,1]*_NORMALS[:,0]))


def fit_shell(gray,pad,tight=False):
    """Fit a bounded similarity transform to visible edges, keeping the
    rigid shape when highlights or shadows obscure individual sections."""
    # The saved stick-only template has a different origin from the full
    # shell template. Keep the tracking point unchanged for navigation.
    offset=np.array([-3.2,-2.6]) if tight else np.zeros(2)
    theta=math.radians(3 if tight else 0)
    c,s=math.cos(theta),math.sin(theta)
    prior=np.array([[c,s],[-s,c]])
    xy=transform((pad['x'],pad['y']),pad['r'],pad['a'],_PROFILE@prior+offset)
    values=cv.remap(gray,xy.astype(np.float32),None,
                    cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE).astype(np.float32)
    strength=np.abs(values[:,3:]-values[:,:-3])
    # Prefer the nearest distinct edge, not the strongest distant shadow.
    distances=(_DIST[3:]+_DIST[:-3])*.5
    peaks=strength*np.exp(-.09*distances**2)
    idx=peaks.argmax(axis=1)
    weight=np.clip((peaks.max(axis=1)-12)/40,0,1)
    if weight.sum()<len(weight)*.22:return SHELL@prior+offset
    target=distances[idx]
    for _ in range(2):
        mat=_DESIGN.T*weight
        fit=np.linalg.solve(mat@_DESIGN+np.diag([2,2,3500,3500]),mat@target)
        weight*=np.clip(1-((_DESIGN@fit-target)/2.8)**2,0,1)
    dx,dy,scale,turn=np.clip(fit,[-2,-2,-.04,-.045],[2,2,.04,.045])
    return (SHELL@np.array([[1+scale,turn],[-turn,1+scale]])+[dx,dy])@prior+offset
