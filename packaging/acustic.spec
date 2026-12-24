# -*- mode: python ; coding: utf-8 -*-
# Сборка переносимой папки приложения: pyinstaller packaging/acustic.spec --noconfirm

import os

block_cipher = None

root = os.path.dirname(os.path.dirname(os.path.abspath(SPEC)))

a = Analysis(
    [os.path.join(root, 'run.py')],
    pathex=[root],
    binaries=[],
    datas=[
        (os.path.join(root, 'simulators'), 'simulators'),
        (os.path.join(root, 'demo_assets'), 'demo_assets'),
    ],
    hiddenimports=[
        'numpy', 'pyqtgraph', 'pyroomacoustics', 'scipy.signal',
        'core', 'core.types', 'core.acoustic_simulator', 'core.wall', 'core.patch',
        'scene', 'scene.room', 'scene.trajectory',
        'precomputation', 'precomputation.precomputer', 'precomputation.precomputer_numpy',
        'precomputation.hash_map',
        'ism_custom', 'ism_custom.simulator', 'ism_custom.precompute', 'ism_custom.online',
        'ism_custom.geometry', 'ism_custom.fused', 'ism_custom.table', 'ism_custom.config',
        'utils', 'utils.cuda_setup',
        'simulators.pyroomacoustics_simulator', 'simulators.ism_custom_simulator',
        'simulators.gpurir_simulator', 'simulators.ism_custom_gpu_simulator',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'pytest', 'tests', 'examples', 'Тестовый проект'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='acustic',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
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
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='acustic',
)
