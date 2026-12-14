# PyInstaller one-folder build configuration.
from PyInstaller.utils.hooks import collect_all
import numpy

datas, binaries, hiddenimports = [], [], []
for package in ("matplotlib", "PySide6"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

# NumPy 2.5 uses this Python helper while initializing its C extensions. It is
# loaded dynamically, so PyInstaller 6.12's NumPy hook does not detect it.
if int(numpy.__version__.split(".", 1)[0]) >= 2:
    hiddenimports.append("numpy._core._exceptions")

a = Analysis(
    ["main.py"], pathex=[], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=[], noarchive=False, optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TimeFlow", debug=False,
          bootloader_ignore_signals=False, strip=False, upx=True, console=False,
          disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
          codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name="TimeFlow")
