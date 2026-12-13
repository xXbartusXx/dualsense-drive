"""Build the portable Windows directory from a clean Python 3.11 venv."""
from pathlib import Path
from importlib import metadata
import os, shutil, sys, subprocess

root = Path(__file__).resolve().parent
os.chdir(root)
dest = root / 'dist' / 'DualSense Drive'
packages = [s.split('==')[0] for s in Path('requirements.txt').read_text().splitlines() if s]
packages += ['shiboken6','PySide6-Essentials','PySide6-Addons']
args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
        '--name', 'DualSense Drive', '--icon', 'app.ico', '--noupx']
for f in ['index.html','app.js','parking.js','style.css','icon.svg','DualSense.npz',
          'DualSenseDesk.npz','reverse-beep.opusframes']:
    args += ['--add-data', f+';.']
for dll in (Path(sys.prefix)/'Lib/site-packages/cv2_enumerate_cameras.libs').glob('*.dll'):
    args += ['--add-binary', str(dll)+';cv2_enumerate_cameras.libs']
subprocess.run(args+['main.pyw'], check=True)
for f in ['API.md','Kalibracja.md','Instrukcja.txt','requirements.txt']:
    shutil.copy(f,dest)
licenses = dest / 'licenses'
licenses.mkdir(exist_ok=True)
shutil.copy(Path(sys.base_prefix)/'LICENSE.txt', licenses/'Python.txt')
with (licenses/'components.txt').open('w',encoding='utf8') as out:
    print('DualSense Drive   https://github.com/xXbartusXx/dualsense-drive',file=out)
    print('Qt for Python   https://code.qt.io/cgit/pyside/pyside-setup.git/',file=out)
    print('Qt   https://download.qt.io/archive/qt/',file=out)
    for name in packages:
        dist=metadata.distribution(name)
        print(name,dist.version,'https://pypi.org/project/'+name+'/'+dist.version+'/',file=out)
        for f in dist.files:
            if any(k in f.name.lower() for k in ('license','copying','notice','copyright')) and f.suffix not in ('.py','.pyc','.pyd'):
                to=licenses/name/f
                if '..' in f.parts: continue
                to.parent.mkdir(exist_ok=True,parents=True)
                shutil.copy(dist.locate_file(f),to)
subprocess.run([str(dest/'DualSense Drive.exe'),'--self-test'],check=True,timeout=45)
shutil.make_archive(str(root/'dist'/'DualSense-Drive-Windows-x64'),'zip',dest.parent,dest.name)
