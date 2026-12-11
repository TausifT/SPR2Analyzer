"""Where things live: bundled resources (also when frozen by PyInstaller) and per-user data."""
from __future__ import annotations

import os
import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def package_dir() -> str:
    """Folder of the spr2analyzer package (inside the PyInstaller bundle when frozen)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, "spr2analyzer")
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(*parts) -> str:
    return os.path.join(package_dir(), *parts)


def icon_path() -> str | None:
    """assets/icon.ico (Windows) or icon.png; None when the assets are not there."""
    names = ("icon.ico", "icon.png") if sys.platform.startswith("win") else ("icon.png", "icon.ico", "icon.icns")
    for n in names:
        p = resource_path("assets", n)
        if os.path.isfile(p):
            return p
    return None


def logo_path() -> str | None:
    for n in ("logo.svg", "logo.png", "icon.png"):
        p = resource_path("assets", n)
        if os.path.isfile(p):
            return p
    return None


def data_dir() -> str:
    """Per-user writable folder (%LOCALAPPDATA%\\SPR2Analyzer, ~/Library/Application Support/SPR2Analyzer)."""
    if os.environ.get("SPR2_DATA_DIR"):
        d = os.environ["SPR2_DATA_DIR"]
    elif sys.platform == "darwin":
        d = os.path.expanduser("~/Library/Application Support/SPR2Analyzer")
    else:
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SPR2Analyzer")
    os.makedirs(d, exist_ok=True)
    return d


def cache_dir() -> str:
    if os.environ.get("SPR2_CACHE_DIR"):
        d = os.environ["SPR2_CACHE_DIR"]
    elif sys.platform == "darwin":
        d = os.path.expanduser("~/Library/Caches/SPR2Analyzer")
    else:
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SPR2Analyzer", "cache")
    os.makedirs(d, exist_ok=True)
    return d


def default_data_folder() -> str | None:
    """BioNavis default measurement folder when it exists."""
    for d in (r"C:\SPR-Navi\Measured Data", r"C:\SPR-Navi\Measured data"):
        if os.path.isdir(d):
            return d
    return None


def doc_path(name: str) -> str | None:
    """README.md / docs/MANUAL.md: next to the package (source) or in the bundle root (frozen)."""
    roots = [os.path.dirname(package_dir())]
    if is_frozen():
        roots.append(os.path.dirname(sys.executable))
    for r in roots:
        p = os.path.join(r, *name.split("/"))
        if os.path.isfile(p):
            return p
    return None
