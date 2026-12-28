# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks import collect_dynamic_libs

datas = [('assets/HoshiRadio.ico','assets'), ('assets/rainbow-feather.png','assets'), ('assets/terms.json','assets'), ('assets/ja-zh.sqlite3','assets'), ('assets/日中词典.txt','assets'), ('assets/LICENSE-DATA','assets'), ('assets/ch_PP-OCRv4_det_infer.onnx','assets'), ('assets/ch_PP-OCRv4_rec_infer.onnx','assets')] + collect_data_files('sudachipy') + collect_data_files('sudachidict_core')
datas += [('scripts/models.json','scripts'), ('scripts/gpu.json','scripts'),
          ('notices','notices'), ('LICENSE','.'), ('src/RoseSI-LICENSE.txt','src')]
binaries = []
datas += collect_data_files('faster_whisper')
datas += collect_data_files('playwright')
datas += collect_data_files('cv2')
binaries += collect_dynamic_libs('ctranslate2')


a = Analysis(
    ['src/Hasu.py'],
    pathex=['scripts'],
    binaries=binaries,
    datas=datas,
    hiddenimports=['sudachidict_core'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='HoshiRadio',
    icon='assets/HoshiRadio.ico',
    version='scripts/windows-version.txt',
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
    contents_directory='.',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='HoshiRadio',
)
