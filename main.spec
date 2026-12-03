# -*- mode: python ; coding: utf-8 -*-
# Build:  uv run pyinstaller main.spec --noconfirm
# Ship dist\main.exe with the .env next to it. It is a single file: at each start it unpacks
# itself into %TEMP%\_MEIxxxxx and removes that folder again when the window is closed.
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('mysql.connector.locales')
hiddenimports += collect_submodules('mysql.connector.plugins')


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('equipmon.png', '.')],  # the logo in the header (src/window.py)
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtNetwork',  # never imported; PyInstaller only picks it up from PySide6's module list
        '_mysql_connector',   # MySQL C extension + libmysql.dll; src/db.py connects with use_pure=True
    ],
    noarchive=False,
    optimize=0,
)

# Qt files a Qt Widgets app never loads:
#   opengl32sw.dll   ~20 MB software OpenGL, only used by Qt Quick / OpenGL views
#   translations     ~7 MB of Qt's own dialog texts; the app loads no translations
def _needed(entry):
    dest = entry[0].replace('\\', '/')
    return not (dest.endswith('/opengl32sw.dll') or dest.startswith('PySide6/translations/'))

a.binaries = [b for b in a.binaries if _needed(b)]
a.datas = [d for d in a.datas if _needed(d)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='EquipMon',
    version='version_info.txt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # No UPX: UPX-packed exes are often flagged by antivirus on locked-down PCs,
    # and unpacking at every start slows down weak machines.
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
