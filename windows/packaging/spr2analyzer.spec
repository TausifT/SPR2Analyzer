# PyInstaller spec for the standalone Windows app "dist\SPR2 Analyzer\SPR2 Analyzer.exe" (onedir, windowed).
# Run through windows\build.bat.
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
sys.path.insert(0, ROOT)
from spr2analyzer import __version__  # noqa: E402

ASSETS = os.path.join(ROOT, "spr2analyzer", "assets")
ICON = os.path.join(ASSETS, "icon.ico")
datas = [(ASSETS, os.path.join("spr2analyzer", "assets"))] if os.path.isdir(ASSETS) else []
for doc, dst in (("README.md", "."), ("CHANGELOG.md", "."), ("docs/MANUAL.md", "docs"), ("docs/EXPLAINER.md", "docs")):
    if os.path.isfile(os.path.join(ROOT, doc)):
        datas.append((os.path.join(ROOT, doc), dst))

# Windows version resource (Explorer ▸ Properties ▸ Details)
VERFILE = os.path.join(SPECPATH, "_version_info.txt")
v = tuple(int(x) for x in (__version__.split(".") + ["0", "0", "0"])[:4])
with open(VERFILE, "w", encoding="utf-8") as f:
    f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('FileDescription', 'SPR2 Analyzer - BioNavis MP-SPR data viewer and analysis'),
    StringStruct('FileVersion', '{__version__}'), StringStruct('InternalName', 'SPR2 Analyzer'),
    StringStruct('OriginalFilename', 'SPR2 Analyzer.exe'), StringStruct('ProductName', 'SPR2 Analyzer'),
    StringStruct('ProductVersion', '{__version__}')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")

# Conda-based Python keeps the DLLs of its extension modules (pyexpat -> libexpat, _ctypes -> ffi,
# _bz2, _lzma, _ssl, sqlite3 ...) in <base>\Library\bin; make them visible to the dependency scan
# and add them explicitly (a python.org Python has none of this and is unaffected).
binaries = []
_libbin = os.path.join(sys.base_prefix, "Library", "bin")
if os.path.isdir(_libbin):
    os.environ["PATH"] = _libbin + os.pathsep + os.environ.get("PATH", "")
    for _dll in ("libexpat.dll", "ffi-8.dll", "ffi-7.dll", "ffi.dll", "libbz2.dll", "liblzma.dll", "zlib.dll",
                 "libcrypto-3-x64.dll", "libssl-3-x64.dll", "sqlite3.dll", "libmpdec-4.dll", "tcl86t.dll"):
        if os.path.isfile(os.path.join(_libbin, _dll)) and not _dll.startswith("tcl"):
            binaries.append((os.path.join(_libbin, _dll), "."))

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=["openpyxl", "scipy.optimize", "scipy.signal", "scipy.interpolate",
                   "pyqtgraph.exporters", "PySide6.QtSvg"],
    excludes=["pkg_resources", "setuptools", "tkinter", "matplotlib", "IPython", "PyQt5", "PyQt6", "PySide2", "pytest",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick",
              "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)
# trim: software OpenGL fallback and Qt translations are not used (pyqtgraph draws with QPainter)
_DROP = ("opengl32sw.dll", os.sep + "translations" + os.sep, "/translations/")
a.binaries = [b for b in a.binaries if not any(d in b[0] or d in b[1] for d in _DROP)]
a.datas = [d for d in a.datas if not any(x in d[0] for x in _DROP)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SPR2 Analyzer",
          console=False, upx=False, icon=ICON if os.path.isfile(ICON) else None, version=VERFILE)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="SPR2 Analyzer")
