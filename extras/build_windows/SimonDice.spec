# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
import os
import sys
from pathlib import Path

# Resolve DLLs from this Python installation and Windows, never from tools
# incidentally present on PATH (e.g. a different ICU shipped with Poppler).
system = Path(os.environ.get('SystemRoot', r'C:\Windows'))
base = Path(sys.base_prefix)
os.environ['PATH'] = os.pathsep.join(str(p) for p in [
    Path(sys.prefix) / 'Scripts', base, base / 'DLLs', base / 'Library' / 'bin',
    system / 'System32', system,
])

datas = [('models/pose_landmarker_full.task', 'models'), ('ui', 'ui'),
         ('assets/cards/tarjetas.pdf', 'assets/cards'), ('calibration/parametros.json', 'calibration'),
         ('extras/voz/grabaciones', 'extras/voz/grabaciones'),
         ('extras/dificultad/sequences', 'extras/dificultad/sequences')]
project = Path(SPECPATH).resolve().parents[1]
datas = [(str(project / source), dest) for source, dest in datas]
binaries = []
hiddenimports = ['extras.dificultad', 'extras.practica', 'extras.sonidos.effects']
tmp_ret = collect_all('mediapipe')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    [str(project / 'extras/build_windows/launch.py')],
    pathex=[str(project)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Qt 6 uses the ICU API supplied by Windows. Bundling an unrelated DLL with
# this name shadows the OS library and causes a missing-procedure startup.
a.binaries = [entry for entry in a.binaries
              if Path(entry[0]).name.lower() not in {'icuuc.dll', 'icuin.dll', 'icu.dll'}]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SimonDice',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='SimonDice',
)
