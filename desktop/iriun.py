"""Open only the system camera selected by its Media Foundation name."""
from pathlib import Path
import sys
import cv2 as cv

DESK_CROP=(.345,.43,.625,.875)
VIEW_SIZE=(960,540)


def desk_frame(frame,crop):
    """Crop before publishing or processing. Keep tracking in 960x540 units."""
    h,w=frame.shape[:2]
    width,height=VIEW_SIZE
    scale=min(w/width,h/height)
    if scale<=0:raise ValueError('Brak obrazu Iriun')
    ox,oy=(w-width*scale)/2,(h-height*scale)/2
    x,y,u,v=(round(n*f) for n,f in zip(crop,VIEW_SIZE*2))
    preview=frame[round(oy+y*scale):round(oy+v*scale),round(ox+x*scale):round(ox+u*scale)]
    if preview.size==0:raise ValueError('Pusty kadr Iriun')
    tracking=cv.resize(preview,(u-x,v-y),interpolation=cv.INTER_AREA if scale>=1 else cv.INTER_LINEAR)
    return tracking,preview


def native():
    sys.path.insert(0,str(Path(__file__).resolve().parent/'vendor'))
    try:
        from cv2_enumerate_cameras import enumerate_cameras
    finally:
        sys.path.pop(0)
    idx=next(c.index for c in enumerate_cameras(cv.CAP_MSMF) if c.name=='Iriun Webcam')
    cap=cv.VideoCapture(idx,cv.CAP_MSMF)
    if cap.isOpened():
        cap.set(cv.CAP_PROP_FRAME_WIDTH,1920)
        cap.set(cv.CAP_PROP_FRAME_HEIGHT,1080)
    return cap
