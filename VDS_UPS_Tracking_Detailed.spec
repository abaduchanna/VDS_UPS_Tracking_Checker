# -*- mode: python ; coding: utf-8 -*-
import datetime as _dt
_year = _dt.date.today().year

SPEC_DOC = f"""PyInstaller spec (PySide6/Qt build)
Developed by www.3SVerse.com © {_year}
Build command: pyinstaller VDS_UPS_Tracking_Detailed.spec
"""


block_cipher = None

a = Analysis(
    ['VDS_UPS_Tracking_Detailed.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('splash.png', '.'),
        ('assets', 'assets'),
        ('VDS_UPS_Tracking_Detailed.ico', '.'),
        ('VDS_Logo.png', '.'),
        ('theme_manager_qt.py', '.'),
        ('header_manager_qt.py', '.'),
        ('native_titlebar_qt.py', '.'),
    ],
    hiddenimports=[
        'boot_splash_qt',
        'PySide6',
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'shiboken6',
        'selenium',
        'selenium.webdriver',
        'selenium.webdriver.edge',
        'selenium.webdriver.edge.options',
        'selenium.webdriver.edge.service',
        'selenium.webdriver.edge.webdriver',
        'selenium.webdriver.common',
        'selenium.webdriver.common.by',
        'selenium.webdriver.common.keys',
        'selenium.webdriver.common.service',
        'selenium.webdriver.support',
        'selenium.webdriver.support.ui',
        'selenium.webdriver.support.expected_conditions',
        'selenium.webdriver.remote',
        'selenium.webdriver.remote.webdriver',
        'selenium.webdriver.remote.command',
        'selenium.webdriver.remote.remote_connection',
        'selenium.common',
        'selenium.common.exceptions',
        'theme_manager_qt',
        'header_manager_qt',
        'native_titlebar_qt',
        'PIL',
        'webdriver_manager',
        'webdriver_manager.microsoft',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludedimports=[
        'doctest',
        'pdb',
        'tkinter',
        '_tkinter',
        'pandas',
        'numpy',
        'pyperclip',
        'requests',
        'matplotlib',
        'matplotlib.pyplot',
        'numba',
        'llvmlite',
        'sympy',
        'scipy',
        'sklearn',
        'scikit-learn',
        'torch',
        'torchvision',
        'torchaudio',
        'tensorflow',
        'gi',
        'pygments',
        'fsspec',
        'tensorboard',
        'IPython',
        'ipython',
        'jupyter',
        'notebook',
        'PyQt6',
        'PyQt5',
        'PySide2',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)


splash = Splash(
    'splash.png',
    binaries=a.binaries,
    datas=a.datas,
    minify_script=True,
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    splash.binaries,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='VDS_UPS_Tracking_Detailed',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='VDS_UPS_Tracking_Detailed.ico',
)
