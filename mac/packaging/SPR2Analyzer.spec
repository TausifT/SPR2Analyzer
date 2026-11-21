# PyInstaller spec for "SPR2 Analyzer.app". Run through mac/packaging/build_app.sh.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(SPECPATH, "..", "..")))
from spr2analyzer import __version__  # noqa: E402

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
ICON = os.path.join(SPECPATH, "SPR2Analyzer.icns")

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[ROOT],
    hiddenimports=["openpyxl", "scipy.optimize", "scipy.signal", "scipy.interpolate"],
    excludes=["tkinter", "matplotlib", "IPython", "PyQt5", "PyQt6", "PySide2", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SPR2 Analyzer",
          console=False, argv_emulation=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="SPR2 Analyzer")
app = BUNDLE(
    coll,
    name="SPR2 Analyzer.app",
    icon=ICON if os.path.exists(ICON) else None,
    bundle_identifier="local.spr2analyzer",
    version=__version__,
    info_plist={
        "CFBundleDisplayName": "SPR2 Analyzer",
        "CFBundleShortVersionString": __version__,
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "LSMinimumSystemVersion": "11.0",
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "BioNavis SPR2 measurement",
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Owner",
            "LSItemContentTypes": ["local.spr2analyzer.spr2"],
            "CFBundleTypeExtensions": ["spr2"],
        }],
        "UTExportedTypeDeclarations": [{
            "UTTypeIdentifier": "local.spr2analyzer.spr2",
            "UTTypeDescription": "BioNavis SPR2 measurement",
            "UTTypeConformsTo": ["public.data"],
            "UTTypeTagSpecification": {"public.filename-extension": ["spr2"]},
        }],
    },
)
