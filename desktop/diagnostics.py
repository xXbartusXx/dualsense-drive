"""Small local diagnostic log. No camera data or request parameters."""
from pathlib import Path
import os, time, traceback

def record_failure(component,exc):
    try:
        log=Path(os.environ['LOCALAPPDATA'])/'AstraDrive'/'drive-errors.log'
        log.parent.mkdir(exist_ok=True)
        if log.exists() and log.stat().st_size>256000:
            log.replace(log.with_suffix('.previous.log'))
        frames=traceback.extract_tb(exc.__traceback__)[-4:]
        where=' > '.join(f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in frames)
        with log.open('a',encoding='utf8') as stream:
            print(time.strftime('%Y-%m-%d %H:%M:%S'),component,type(exc).__name__,where,file=stream)
    except OSError:
        pass
